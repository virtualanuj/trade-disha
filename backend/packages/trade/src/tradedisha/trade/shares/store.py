"""The share book's tables (spec §8.12): `paper_orders`, `paper_fills`, `share_lots`,
`share_levels` and `bank_moves`. Nothing here commits: a fill changes several of them at once,
so the book writes inside one transaction."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import asdict, astuple, dataclass, fields
from typing import Literal

from tradedisha.trade.shares.charges import ShareRates
from tradedisha.trade.shares.fills import Fill
from tradedisha.trade.shares.lots import Lot, Product
from tradedisha.trade.shares.money import Move
from tradedisha.trade.shares.orders import Order

# BUY and SELL are paid in full; MARGIN and RELEASE are an intraday purchase and its sale
MoveKind = Literal["BUY", "SELL", "MARGIN", "RELEASE"]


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


_LOT = [f.name for f in fields(Lot)]
_MOVE = [f.name for f in fields(BankMove)]
_ORDER = {f.name: "limit_price" if f.name == "limit" else f.name for f in fields(Order)}


class ShareStore:
    """Reads and writes the share book's rows."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -- orders -------------------------------------------------------------------------

    def put_order(self, o: Order) -> None:
        row = {**asdict(o), "rates": o.rates.to_json(), "dp": int(o.dp)}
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
        """The shares held, first bought first."""
        return self._lots("sale_id IS NULL")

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
            f"SELECT {', '.join(_LOT)} FROM share_lots WHERE {where} ORDER BY ts, id", args
        )
        return [Lot(*r) for r in rows]

    # -- targets and stops ----------------------------------------------------------------

    def levels(self) -> dict[tuple[str, Product], Levels]:
        rows = self.conn.execute("SELECT symbol, product, target, stop FROM share_levels")
        return {(symbol, product): Levels(target, stop) for symbol, product, target, stop in rows}

    def put_levels(self, symbol: str, product: Product, levels: Levels) -> None:
        self.conn.execute(
            "DELETE FROM share_levels WHERE symbol = ? AND product = ?", (symbol, product)
        )
        if levels != Levels():
            self.conn.execute(
                "INSERT INTO share_levels (symbol, product, target, stop) VALUES (?, ?, ?, ?)",
                (symbol, product, levels.target, levels.stop),
            )

    # -- money ----------------------------------------------------------------------------

    def add_move(self, m: BankMove) -> None:
        self.conn.execute(
            f"INSERT INTO bank_moves ({', '.join(_MOVE)}) VALUES ({','.join('?' * len(_MOVE))})",
            astuple(m),
        )

    def moves(self) -> list[BankMove]:
        """Oldest first."""
        rows = self.conn.execute(f"SELECT {', '.join(_MOVE)} FROM bank_moves ORDER BY ts, id")
        return [BankMove(*r) for r in rows]

    @staticmethod
    def _order(r: sqlite3.Row) -> Order:
        row = {name: r[column] for name, column in _ORDER.items()}
        row["dp"] = bool(row["dp"])
        row["rates"] = ShareRates.from_json(row["rates"])
        return Order(**row)
