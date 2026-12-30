"""The share book's tables (spec §30.1): `paper_orders`, `paper_fills`, `share_lots`,
`share_levels`, `bank_moves` and `share_events` (spec §30.2). Nothing here commits: a fill
changes several of them at once, so the book writes inside one transaction."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, astuple, dataclass, fields
from typing import Literal

from tradedisha.trade.shares.charges import ShareRates
from tradedisha.trade.shares.fills import Fill, Side
from tradedisha.trade.shares.lots import KEPT, Lot, Product
from tradedisha.trade.shares.money import Move
from tradedisha.trade.shares.orders import Order
from tradedisha.trade.shares.performance import PortfolioDay

# BUY and SELL are paid in full; MARGIN and RELEASE open and close intraday shares. SHORTAGE keeps
# aside what the auction may cost, and AUCTION is what it did (spec §30.3)
# FUNDED and REPAID open and close shares bought with borrowed money, INTEREST is a day's on all
# that is borrowed, TOPUP an evening's change of their margin and PAYOFF a loan repaid (spec §30.4)
# DIVIDEND, FRACTION (of a share, paid in cash) and CORRECTION are company events' (spec §30.2)
MoveKind = Literal[
    "BUY",
    "SELL",
    "MARGIN",
    "RELEASE",
    "SHORTAGE",
    "AUCTION",
    "FUNDED",
    "REPAID",
    "INTEREST",
    "TOPUP",
    "PAYOFF",
    "DIVIDEND",
    "FRACTION",
    "CORRECTION",
]
# SUSPECT: a price or an ISIN that does not fit yesterday's. HAND: the trader's correction
ShareEventKind = Literal["DIVIDEND", "BONUS", "SPLIT", "OTHER", "SUSPECT", "HAND"]
ShareEventState = Literal["coming", "applied", "by_hand", "cleared", "corrected", "dismissed"]

_DAY = tuple(f.name for f in fields(PortfolioDay))  # `share_portfolio_days`' columns


@dataclass(frozen=True)
class BankMove:
    """A `bank_moves` row."""

    ts: int
    kind: MoveKind
    order_id: str
    symbol: str
    qty: int
    cash: float
    held: float
    due: float
    usable: float
    due_on: str | None
    charges: float

    @property
    def money(self) -> Move:
        return Move(self.cash, self.held, self.due, self.usable)


@dataclass(frozen=True)
class Levels:
    """The target and the stop on a share held."""

    target: float | None = None
    stop: float | None = None


@dataclass(frozen=True)
class ShareEvent:
    """A `share_events` row. `id` 0: not stored yet."""

    symbol: str
    kind: ShareEventKind
    ex_day: str
    label: str
    note: str
    state: ShareEventState
    seen_ts: int
    id: int = 0
    amount: float = 0.0
    gives: int = 1
    per: int = 1
    qty: int = 0
    added: int = 0
    gross: float = 0.0
    tax: float = 0.0
    cost: float = 0.0
    pays_on: str | None = None
    evening: str | None = None  # the one whose row counted its money (spec §30.7); None: none yet
    bought: float = 0.0  # what a correction's shares bought the same day had cost, with charges

    @property
    def net(self) -> float:
        """What it made: its money less the tax, and what a correction did to the cost."""
        return round(self.gross - self.tax + self.cost, 2)


INTEREST_ID = "interest-"  # and the day, as an INTEREST move's order
# the products held from day to day, as SQL writes a list: the names are this code's own
_KEPT = "(" + ", ".join(f"'{product}'" for product in KEPT) + ")"
_EVENT = [f.name for f in fields(ShareEvent)]
_LOT = [f.name for f in fields(Lot)]
_MOVE = [f.name for f in fields(BankMove)]
_FLAGS = ("dp", "short", "pledge", "entered")
_ORDER = {f.name: "limit_price" if f.name == "limit" else f.name for f in fields(Order)}


class ShareStore:
    """Reads and writes the share book's rows."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -- orders -------------------------------------------------------------------------

    def put_order(self, o: Order) -> None:
        flags = {name: int(getattr(o, name)) for name in _FLAGS}
        row = {**asdict(o), "rates": o.rates.to_json(), **flags}
        self.conn.execute(
            f"INSERT OR REPLACE INTO paper_orders ({', '.join(_ORDER.values())})"
            f" VALUES ({','.join('?' * len(_ORDER))})",
            [row[c] for c in _ORDER],
        )

    def order(self, order_id: str) -> Order | None:
        r = self.conn.execute("SELECT * FROM paper_orders WHERE id = ?", (order_id,)).fetchone()
        return self._order(r) if r else None

    def open_orders(self) -> list[Order]:
        """Oldest first."""
        rows = self.conn.execute(
            "SELECT * FROM paper_orders WHERE state = 'open' ORDER BY placed_ts, id"
        )
        return [self._order(r) for r in rows]

    def orders(self, first: str | None = None, last: str | None = None) -> list[Order]:
        """Those of the days from `first` to `last` (ISO), newest first."""
        rows = self.conn.execute(
            "SELECT * FROM paper_orders WHERE day >= ? AND day <= ? ORDER BY placed_ts DESC, id",
            (first or "", last or "9999"),
        )
        return [self._order(r) for r in rows]

    def dp_charged(self, symbol: str, day: str) -> bool:
        """Whether an order of that day carries the share's depository charge."""
        return (
            self.conn.execute(
                "SELECT 1 FROM paper_orders WHERE day = ? AND symbol = ? AND dp = 1",
                (day, symbol),
            ).fetchone()
            is not None
        )

    def pledge_charged(self, symbol: str, day: str, side: Side) -> bool:
        """Whether an order of that day carries the fee for pledging the share (BUY), or for
        freeing it (SELL). A purchase sold the same day pledged nothing."""
        return (
            self.conn.execute(
                "SELECT 1 FROM paper_orders WHERE day = ? AND symbol = ? AND side = ?"
                " AND pledge = 1 AND value > netted",
                (day, symbol, side),
            ).fetchone()
            is not None
        )

    def square_off_tried(self, symbol: str, day: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM paper_orders WHERE day = ? AND symbol = ? AND reason = 'square_off'",
                (day, symbol),
            ).fetchone()
            is not None
        )

    def add_fills(self, order_id: str, ts: int, fills: Iterable[Fill]) -> None:
        self.conn.executemany(
            "INSERT INTO paper_fills (order_id, ts, price, qty) VALUES (?, ?, ?, ?)",
            [(order_id, ts, f.price, f.qty) for f in fills],
        )

    def fills(self, order_id: str) -> list[tuple[int, Fill]]:
        """(when, what), oldest first."""
        rows = self.conn.execute(
            "SELECT ts, price, qty FROM paper_fills WHERE order_id = ? ORDER BY id", (order_id,)
        )
        return [(int(ts), Fill(price, qty)) for ts, price, qty in rows]

    def fills_of(self, order_ids: Sequence[str]) -> dict[str, list[tuple[int, Fill]]]:
        """Each order's fills, as `fills` gives them; one with none is left out."""
        out: dict[str, list[tuple[int, Fill]]] = {}
        if not order_ids:
            return out
        rows = self.conn.execute(
            "SELECT order_id, ts, price, qty FROM paper_fills"
            f" WHERE order_id IN ({','.join('?' * len(order_ids))}) ORDER BY id",
            list(order_ids),
        )
        for order_id, ts, price, qty in rows:
            out.setdefault(order_id, []).append((int(ts), Fill(price, qty)))
        return out

    # -- lots ---------------------------------------------------------------------------

    def put_lot(self, x: Lot) -> None:
        self.conn.execute(
            f"INSERT OR REPLACE INTO share_lots ({', '.join(_LOT)})"
            f" VALUES ({','.join('?' * len(_LOT))})",
            astuple(x),
        )

    def drop_lot(self, lot_id: str) -> None:
        """One joined into another."""
        self.conn.execute("DELETE FROM share_lots WHERE id = ?", (lot_id,))

    def open_lots(self) -> list[Lot]:
        """The shares held, and those sold short, oldest first."""
        return self._lots("sale_id IS NULL")

    def kept_lots(self, symbol: str) -> list[Lot]:
        """A share's lots that were bought to keep, held and sold."""
        return self._lots(f"symbol = ? AND product IN {_KEPT}", symbol)

    def funded_lots(self) -> list[Lot]:
        """Every lot bought with borrowed money, held and sold; not those paid off."""
        return self._lots("product = 'MTF'")

    def sold_since(self, day: str) -> list[str]:
        """The symbols of shares sold out of the account on that day (ISO) or later."""
        rows = self.conn.execute(
            f"SELECT DISTINCT symbol FROM share_lots WHERE product IN {_KEPT}"
            " AND sold_day >= ? AND day < sold_day ORDER BY symbol",
            (day,),
        )
        return [r[0] for r in rows]

    def rekey(self, symbol: str, key: str) -> None:
        """The shares held have a new instrument key: a split gives a new ISIN."""
        self.conn.execute(
            "UPDATE share_lots SET key = ? WHERE symbol = ? AND sale_id IS NULL", (key, symbol)
        )

    def rename(self, symbol: str, new: str) -> None:
        """The company has a new symbol: what is held of it, and its events, follow."""
        for table in ("share_lots", "share_levels", "share_events"):
            self.conn.execute(f"UPDATE {table} SET symbol = ? WHERE symbol = ?", (new, symbol))

    def lots_of(self, order_id: str) -> list[Lot]:
        """Every lot an order bought, or sold."""
        return self._lots("order_id = ? OR sale_id = ?", order_id, order_id)

    def closed_lots(self, start_ms: int | None = None, end_ms: int | None = None) -> list[Lot]:
        """The lots sold from `start_ms` until `end_ms` (left out)."""
        return self._lots(
            "sale_id IS NOT NULL AND sold_ts >= ? AND sold_ts < ?",
            start_ms if start_ms is not None else 0,
            end_ms if end_ms is not None else 1 << 62,
        )

    def _lots(self, where: str, *args: object) -> list[Lot]:
        rows = self.conn.execute(
            f"SELECT {', '.join(_LOT)} FROM share_lots WHERE {where}"
            " ORDER BY ts, event_id IS NOT NULL, id",
            args,
        )
        lots = [dict(zip(_LOT, r, strict=True)) for r in rows]
        return [Lot(**{**x, "short": bool(x["short"])}) for x in lots]

    # -- targets and stops ----------------------------------------------------------------

    def levels(self) -> dict[tuple[str, Product], Levels]:
        rows = self.conn.execute("SELECT symbol, product, target, stop FROM share_levels")
        return {(symbol, product): Levels(target, stop) for symbol, product, target, stop in rows}

    def put_levels(self, symbol: str, product: Product, levels: Levels, day: str) -> None:
        """`day` (ISO) is kept with each of the two that changed; the other keeps its own."""
        was = self.conn.execute(
            "SELECT target, stop, target_day, stop_day FROM share_levels"
            " WHERE symbol = ? AND product = ?",
            (symbol, product),
        ).fetchone()
        self.drop_levels(symbol, product)
        if levels == Levels():
            return
        target, stop, target_day, stop_day = was or (None, None, None, None)
        self.conn.execute(
            "INSERT INTO share_levels (symbol, product, target, stop, target_day, stop_day)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                symbol,
                product,
                levels.target,
                levels.stop,
                target_day if levels.target == target else day,
                stop_day if levels.stop == stop else day,
            ),
        )

    def drop_levels(self, symbol: str, product: Product) -> None:
        self.conn.execute(
            "DELETE FROM share_levels WHERE symbol = ? AND product = ?", (symbol, product)
        )

    def divide_levels(self, symbol: str, ex_day: str, divided: Callable[[float], float]) -> None:
        """Change the levels on the shares kept that were set before `ex_day`. Those set since are
        at the new price already. Their days stay, as another event may have the same ex-date."""
        for level in ("target", "stop"):
            rows = self.conn.execute(
                f"SELECT product, {level} FROM share_levels WHERE symbol = ?"
                f" AND product IN {_KEPT} AND {level} IS NOT NULL"
                f" AND ({level}_day IS NULL OR {level}_day < ?)",
                (symbol, ex_day),
            ).fetchall()
            for product, price in rows:
                self.conn.execute(
                    f"UPDATE share_levels SET {level} = ? WHERE symbol = ? AND product = ?",
                    (divided(price), symbol, product),
                )

    def levels_paid_off(self, symbol: str) -> None:
        """The loan on a share is repaid: its levels go to the delivery holding, unless that has
        its own."""
        self.conn.execute(
            "UPDATE OR IGNORE share_levels SET product = 'DELIVERY'"
            " WHERE symbol = ? AND product = 'MTF'",
            (symbol,),
        )
        self.drop_levels(symbol, "MTF")

    # -- company events ---------------------------------------------------------------------

    def add_event(self, e: ShareEvent) -> int:
        """Its id; one kept already stays as it is."""
        names = [n for n in _EVENT if n != "id"]
        self.conn.execute(
            f"INSERT OR IGNORE INTO share_events ({', '.join(names)})"
            f" VALUES ({','.join('?' * len(names))})",
            [getattr(e, n) for n in names],
        )
        row = self.conn.execute(
            "SELECT id FROM share_events WHERE symbol = ? AND kind = ? AND ex_day = ?"
            " AND label = ?",
            (e.symbol, e.kind, e.ex_day, e.label),
        ).fetchone()
        return int(row[0])

    def put_event(self, e: ShareEvent) -> None:
        """Change a stored one."""
        self.conn.execute(
            f"UPDATE share_events SET {', '.join(f'{n} = ?' for n in _EVENT)} WHERE id = ?",
            [*(getattr(e, n) for n in _EVENT), e.id],
        )

    def drop_event(self, event_id: int) -> None:
        self.conn.execute("DELETE FROM share_events WHERE id = ?", (event_id,))

    def has_event(self, symbol: str, label: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM share_events WHERE symbol = ? AND label = ?", (symbol, label)
            ).fetchone()
            is not None
        )

    def events(
        self, states: Sequence[ShareEventState] = (), *, symbol: str | None = None
    ) -> list[ShareEvent]:
        """Those in these states (any, without), of one share or all; the latest ex-date first."""
        rows = self.conn.execute(
            f"SELECT {', '.join(_EVENT)} FROM share_events"
            f" WHERE (? OR state IN ({','.join('?' * len(states))}))"
            " AND (? IS NULL OR symbol = ?) ORDER BY ex_day DESC, id DESC",
            (not states, *states, symbol, symbol),
        )
        return [ShareEvent(*r) for r in rows]

    def events_done(self, first: str | None, last: str | None) -> list[ShareEvent]:
        """Those done whose ex-date is from `first` to `last` (ISO), the latest first."""
        return [
            e
            for e in self.events(("applied",))
            if (first is None or e.ex_day >= first) and (last is None or e.ex_day <= last)
        ]

    # -- the portfolio's evenings (spec §30.7) -------------------------------------------

    def add_portfolio_day(self, d: PortfolioDay) -> None:
        """An evening, once: a second writing of a day changes nothing."""
        self.conn.execute(
            f"INSERT OR IGNORE INTO share_portfolio_days ({', '.join(_DAY)})"
            f" VALUES ({', '.join('?' * len(_DAY))})",
            astuple(d),
        )

    def count_events(self, events: Iterable[ShareEvent], evening: str) -> None:
        """The row of that evening has these events' money."""
        self.conn.executemany(
            "UPDATE share_events SET evening = ? WHERE id = ?", [(evening, e.id) for e in events]
        )

    def portfolio_days(
        self, first: str | None = None, last: str | None = None
    ) -> list[PortfolioDay]:
        """The evenings from `first` to `last` (ISO), oldest first."""
        rows = self.conn.execute(
            f"SELECT {', '.join(_DAY)} FROM share_portfolio_days"
            " WHERE day >= ? AND day <= ? ORDER BY day",
            (first or "", last or "9999"),
        )
        return [PortfolioDay(*r) for r in rows]

    def portfolio_day_before(self, day: str) -> PortfolioDay | None:
        row = self.conn.execute(
            f"SELECT {', '.join(_DAY)} FROM share_portfolio_days"
            " WHERE day < ? ORDER BY day DESC LIMIT 1",
            (day,),
        ).fetchone()
        return None if row is None else PortfolioDay(*row)

    def last_portfolio_day(self) -> str | None:
        row = self.conn.execute("SELECT MAX(day) FROM share_portfolio_days").fetchone()
        return None if row[0] is None else str(row[0])

    def first_portfolio_day(self) -> str | None:
        row = self.conn.execute("SELECT MIN(day) FROM share_portfolio_days").fetchone()
        return None if row[0] is None else str(row[0])

    def unmeasured_days(self) -> list[str]:
        """The evenings whose index close is not known yet, oldest first."""
        rows = self.conn.execute(
            "SELECT day FROM share_portfolio_days WHERE benchmark IS NULL ORDER BY day"
        )
        return [str(r[0]) for r in rows]

    def set_benchmark(self, day: str, close: float) -> None:
        self.conn.execute(
            "UPDATE share_portfolio_days SET benchmark = ? WHERE day = ? AND benchmark IS NULL",
            (close, day),
        )

    # -- money ----------------------------------------------------------------------------

    def add_move(self, m: BankMove) -> None:
        self.conn.execute(
            f"INSERT INTO bank_moves ({', '.join(_MOVE)}) VALUES ({','.join('?' * len(_MOVE))})",
            astuple(m),
        )

    def last_interest(self) -> str | None:
        """The last day whose interest was charged, ISO."""
        row = self.conn.execute(
            "SELECT MAX(order_id) FROM bank_moves WHERE kind = 'INTEREST'"
        ).fetchone()
        return None if row[0] is None else str(row[0]).removeprefix(INTEREST_ID)

    def moves(self) -> list[BankMove]:
        """Oldest first."""
        rows = self.conn.execute(f"SELECT {', '.join(_MOVE)} FROM bank_moves ORDER BY ts, id")
        return [BankMove(*r) for r in rows]

    @staticmethod
    def _order(r: sqlite3.Row) -> Order:
        row = {name: r[column] for name, column in _ORDER.items()}
        row.update({name: bool(row[name]) for name in _FLAGS})
        row["rates"] = ShareRates.from_json(row["rates"])
        return Order(**row)
