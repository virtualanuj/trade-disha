"""Paper trades: opened only by the trader, tracked tick by tick to an exit. Spec §8.

A trade opens at the price prevailing when the trader clicks (not the signal's entry
price) and closes at target, stop, the square-off time, or by hand. It buys at the ask
and sells at the bid. Nothing here places a real order, and nothing here opens a trade on its
own.

The trader can also open a trade by hand, with no signal (E23): any option in the chain
window, or a metal's near-month future either way. Its `signal_id` is `MANUAL_SIGNAL_ID`.
It takes the signal rule's target and stop at the fill, or levels the trader typed, and is
held to the same gates plus the signal cut-off. The target and stop of any open trade can
be changed; every set of levels a trade has had is kept in `paper_trade_levels`.

Index options are always bought. A bullion future (spec §26) is bought or sold, so P&L and
the target/stop checks take the trade's side. Each manager runs one market's rules (its
clock, square-off, lots, charges) and owns only that market's trades, so the index manager and
the bullion manager share the `paper_trades` table without touching each other's rows. Each
trader has managers of their own (`trade:book.py`, §8.11).

A trade is intraday, squared off on its day, or carried (E82.4, §8.10): held overnight to its
contract's last day. A carried future is settled in cash every evening and closed on a margin
call not met; an option held to its expiry is settled against the index. What falls due while
the app is off or asleep is done in order when it is back (`_settle_up`).
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, astuple, dataclass, fields, replace
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Literal

from tradedisha.core.clock import IST, MarketClock, ist_to_ms, ms_to_ist
from tradedisha.core.engine.aggregator import Label
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import (
    OPTION_DIRECTIONS,
    Direction,
    ManualContract,
    round_to_tick,
)
from tradedisha.core.engine.trading import Price, SignalSource, TradeRules
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.store.db import transaction
from tradedisha.core.store.users import OWNER_ID
from tradedisha.trade.charges import (
    OrderCharges,
    Rates,
    charge_lines,
    exercise_charges,
    exit_terms,
    order_charges,
    rates_for,
)
from tradedisha.trade.hints import HintInputs, HintKind, trade_hint
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.payments import Opening, closing, opening
from tradedisha.trade.settlement import Mark, evening, payoff

if TYPE_CHECKING:
    from tradedisha.trade.bank import PaperBank

log = logging.getLogger(__name__)

TradeStatus = Literal["open", "closed"]
ExitReason = Literal["TARGET", "STOP", "SQUARE_OFF", "MANUAL", "EXPIRY", "DELIVERY", "MARGIN_CALL"]
# closed by the app because the trader had not: the broker charges for it
CLOSED_FOR_TRADER: frozenset[ExitReason | None] = frozenset(
    {"SQUARE_OFF", "DELIVERY", "MARGIN_CALL"}
)
Product = Literal["INTRADAY", "CARRY"]
FillQuality = Literal["live", "after_gap", "stale"]
Warning = Literal["bias_reversed"]

LevelSource = Literal["entry", "edit"]

# The `signal_id` of every trade opened by hand. Signal ids are twelve hex digits, so no
# signal can ever have this one.
MANUAL_SIGNAL_ID = "manual"


MAX_LOTS = 100

# An expired option is settled a minute after its close, once the index's last minute is in, and
# without the index's price waits this long for it, then closes at its own last price.
EXPIRY_GRACE_MS = 60_000
EXPIRY_WAIT_MS = 15 * 60_000


def _lots_refusal(lots: int | None) -> str | None:
    """Lots typed on a ticket must be 1 to 100; None takes the contract's default."""
    return None if lots is None or 1 <= lots <= MAX_LOTS else f"lots must be 1 to {MAX_LOTS}"


class PaperError(Exception):
    """The request cannot be honoured right now; `reason` is shown to the trader."""

    def __init__(self, reason: str, *, not_found: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.not_found = not_found


@dataclass(frozen=True)
class PaperTrade:
    """One paper trade, open or closed: a `paper_trades` row. Prices are the traded
    instrument's (option premium or future), in rupees; times are epoch ms."""

    id: str
    signal_id: str
    index: str
    instrument_key: str
    trading_symbol: str
    direction: Direction
    strike: float
    expiry: str
    lots: int
    qty: int
    signal_entry: float  # the signal's entry price; by hand, the price the ticket showed
    entry_price: float
    entry_ts: int
    slippage: float  # fill minus `signal_entry`
    target_price: float
    stop_price: float
    # the round trip's charges (spec §8.8): while open, as if it closed at its entry price;
    # closed, what it paid. A trade from before the charges has one flat figure.
    cost: float
    status: TradeStatus = "open"
    exit_price: float | None = None
    exit_ts: int | None = None
    exit_reason: ExitReason | None = None
    exit_fill_quality: FillQuality | None = None
    exit_price_age_ms: int | None = None
    gross: float | None = None
    net: float | None = None
    warning: Warning | None = None
    # the margin held in the paper bank while open, 0 for an option (§8.9). A trade from before
    # the payments held its premium or margin plus its charges.
    blocked: float = 0.0
    banked: bool = False  # funded by the paper bank, so its money moves there
    levels_edited: bool = False  # target or stop changed after it opened (E23)
    # the hint in force (E64): Book profit, Cut loss or Hold, why, and since when; a closed
    # trade keeps the one it closed under
    hint: HintKind | None = None
    hint_reason: str | None = None
    hint_ts: int | None = None
    best_price: float | None = None  # the most favourable price since entry
    # the first Book profit or Cut loss, and the price then: what following it would have made
    first_exit_hint: HintKind | None = None
    first_exit_hint_ts: int | None = None
    first_exit_hint_price: float | None = None
    rates: Rates | None = None  # what its orders are charged; None before the charges
    # what opening and closing it moved in the bank at once, what its close brings in later and
    # the ISO day that arrives (§8.9); all None before the payments, or with no bank
    opening_cash: float | None = None
    closing_cash: float | None = None
    arriving: float | None = None
    arrives_on: str | None = None
    # held overnight or not (§8.10); the ISO day a trade switched back from CARRY is squared off
    # (None: its entry day); and when a margin call closes it unless the bank is funded
    product: Product = "INTRADAY"
    square_off_day: str | None = None
    call_due: int | None = None
    user_id: int = OWNER_ID  # whose it is (§8.11)

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    @property
    def is_manual(self) -> bool:
        """Opened by hand, with no signal (E23)."""
        return self.signal_id == MANUAL_SIGNAL_ID

    @property
    def is_option(self) -> bool:
        return self.direction in OPTION_DIRECTIONS

    @property
    def bullish(self) -> bool:
        """Backs a rise: a call or a long future (a bought put backs a fall)."""
        return self.direction in ("BUY_CE", "BUY_FUT")

    @property
    def side(self) -> int:
        """+1 for a bought option or future, -1 for a sold (short) future."""
        return side_of(self.direction)

    def _orders(
        self, rates: Rates, price: float, reason: ExitReason | None
    ) -> tuple[OrderCharges, OrderCharges]:
        """The charges of the order that opened it, and of closing it at `price` for `reason`:
        by an order, or at an option's expiry without one."""
        bought = self.side > 0
        value = price * self.qty
        return (
            order_charges(rates, self.entry_price * self.qty, sale=not bought),
            exercise_charges(rates, value)
            if reason == "EXPIRY"
            else order_charges(rates, value, sale=bought, squared_off=reason in CLOSED_FOR_TRADER),
        )

    def cost_at(self, price: float, reason: ExitReason | None = None) -> float:
        """The round trip's charges if the trade closed at `price`; `reason` when the app closes
        it, None for an order of the trader's."""
        if self.rates is None:
            return self.cost
        return round(sum(o.total for o in self._orders(self.rates, price, reason)), 2)

    def charge_lines(self, price: float | None = None) -> list[tuple[str, float]]:
        """The charges by name: what a closed trade paid; an open one's if it closed at
        `price`, or at its entry price when there is none."""
        if self.rates is None:
            return [("Flat cost", self.cost)]
        at = self.exit_price if self.exit_price is not None else price
        return charge_lines(
            *self._orders(self.rates, self.entry_price if at is None else at, self.exit_reason)
        )

    def charge_terms(self) -> tuple[float, float, float]:
        """(what opening it cost, the closing order's flat part, its % of the value): the page
        works out the net at any price from these."""
        if self.rates is None:
            return self.cost, 0.0, 0.0
        opening, _ = self._orders(self.rates, self.entry_price, None)
        return opening.total, *exit_terms(self.rates, sale=self.side > 0)

    def pnl_at(self, price: float) -> tuple[float, float]:
        """(gross, net) if the trade were closed at `price`."""
        gross = round(self.side * (price - self.entry_price) * self.qty, 2)
        return gross, round(gross - self.cost_at(price), 2)

    def hit_target(self, price: float) -> bool:
        return self.side * (price - self.target_price) >= 0

    def hit_stop(self, price: float) -> bool:
        return self.side * (price - self.stop_price) <= 0


_COLS = [f.name for f in fields(PaperTrade)]
_DB_COLS = ["idx" if c == "index" else c for c in _COLS]


@dataclass(frozen=True)
class HintChange:
    """A trade's hint changed (E64): a `paper_trade_hints` row."""

    trade_id: str
    ts: int
    hint: HintKind
    reason: str
    price: float


@dataclass(frozen=True)
class LevelChange:
    """One set of levels a trade has had: at entry, then after each edit."""

    trade_id: str
    ts: int
    target: float
    stop: float
    ltp: float  # the price when they were set
    source: LevelSource


def side_of(direction: Direction) -> int:
    """+1 for a bought option or future, -1 for a sold (short) future."""
    return -1 if direction == "SELL_FUT" else 1


def check_levels(direction: Direction, price: float, target: float, stop: float) -> str | None:
    """Why `target` and `stop` cannot stand at `price`, if they cannot: the target must be
    on the trade's side of the price and the stop on the other (mirrored for a short)."""
    if target <= 0 or stop <= 0:
        return "target and stop must be above zero"
    side = side_of(direction)
    short = side < 0
    if side * (target - price) <= 0:
        where = "below" if short else "above"
        return f"the target {target:g} must be {where} the price {price:g}"
    if side * (price - stop) <= 0:
        where = "above" if short else "below"
        return f"the stop {stop:g} must be {where} the price {price:g}"
    return None


def _levels_refusal(
    direction: Direction, price: Price, at: float, target: float, stop: float
) -> str | None:
    """`check_levels` at the price the trade opens or would close at, and at the last price,
    which triggers the stop."""
    return check_levels(direction, at, target, stop) or check_levels(
        direction, price.ltp, target, stop
    )


class PaperTradeStore:
    """One trader's `paper_trades`, over every market, with their `paper_trade_levels`,
    `paper_trade_hints` and `paper_trade_marks`. Another trader's trade is not there; a trade's
    levels and hints are read by the id of one that is."""

    def __init__(self, conn: sqlite3.Connection, user_id: int = OWNER_ID) -> None:
        self._conn = conn
        self._user_id = user_id

    @staticmethod
    def holders(conn: sqlite3.Connection) -> list[tuple[int, str]]:
        """(user, index) of everyone's open trades."""
        rows = conn.execute("SELECT DISTINCT user_id, idx FROM paper_trades WHERE status = 'open'")
        return [(int(u), str(i)) for u, i in rows]

    def taken(self, signal_id: str) -> int | None:
        """When the trader took this signal, if they did."""
        r = self._conn.execute(
            "SELECT MIN(entry_ts) FROM paper_trades WHERE user_id = ? AND signal_id = ?",
            (self._user_id, signal_id),
        ).fetchone()
        return r[0] if r[0] is None else int(r[0])

    def upsert(self, t: PaperTrade) -> None:
        """Write the trade's whole row, replacing any earlier state of it."""
        with self._conn:
            self._put(t)

    def settle_evening(self, mark: Mark, t: PaperTrade) -> None:
        """Record an evening's settlement with the trade as it left it, both or neither."""
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO paper_trade_marks"
                " (trade_id, day, ts, price, gross, cash, arriving, arrives_on, held)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                astuple(mark),
            )
            self._put(t)

    def marks(self, trade_id: str | None = None) -> list[Mark]:
        """The evening settlements of a trade, or of the trader's every one, oldest first."""
        rows = self._conn.execute(
            "SELECT m.trade_id, m.day, m.ts, m.price, m.gross, m.cash, m.arriving, m.arrives_on,"
            " m.held FROM paper_trade_marks m JOIN paper_trades t ON t.id = m.trade_id"
            " WHERE t.user_id = ? AND (? IS NULL OR m.trade_id = ?) ORDER BY m.day, m.trade_id",
            (self._user_id, trade_id, trade_id),
        )
        return [Mark(*r) for r in rows]

    def _put(self, t: PaperTrade) -> None:
        row = {**asdict(t), "rates": t.rates.to_json() if t.rates else None}
        self._conn.execute(
            f"INSERT OR REPLACE INTO paper_trades ({', '.join(_DB_COLS)})"
            f" VALUES ({','.join('?' * len(_COLS))})",
            [row[c] for c in _COLS],
        )

    def get(self, trade_id: str) -> PaperTrade | None:
        r = self._conn.execute(
            "SELECT * FROM paper_trades WHERE id = ? AND user_id = ?", (trade_id, self._user_id)
        ).fetchone()
        return self._row(r) if r else None

    def read(
        self,
        *,
        start_ms: int | None = None,
        end_ms: int | None = None,
        index: str | None = None,
        status: str | None = None,
    ) -> list[PaperTrade]:
        """Trades by entry time, newest first."""
        where = ["user_id = ?"]
        args: list[object] = [self._user_id]
        for clause, value in (
            ("entry_ts >= ?", start_ms),
            ("entry_ts < ?", end_ms),
            ("idx = ?", index),
            ("status = ?", status),
        ):
            if value is not None:
                where.append(clause)
                args.append(value)
        sql = f"SELECT * FROM paper_trades WHERE {' AND '.join(where)} ORDER BY entry_ts DESC"
        return [self._row(r) for r in self._conn.execute(sql, args)]

    def add_levels(self, change: LevelChange) -> None:
        """Append a set of levels to the trade's history; rows are never changed."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO paper_trade_levels (trade_id, ts, target, stop, ltp, source)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                astuple(change),
            )

    def levels(self, trade_id: str) -> list[LevelChange]:
        """Every set of levels the trade has had, oldest first."""
        rows = self._conn.execute(
            "SELECT trade_id, ts, target, stop, ltp, source FROM paper_trade_levels"
            " WHERE trade_id = ? ORDER BY id",
            (trade_id,),
        )
        return [LevelChange(*r) for r in rows]

    def add_hint(self, change: HintChange) -> None:
        """Append a hint change to the trade's history; rows are never changed."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO paper_trade_hints (trade_id, ts, hint, reason, price)"
                " VALUES (?, ?, ?, ?, ?)",
                astuple(change),
            )

    def hints(self, trade_id: str) -> list[HintChange]:
        """Every hint the trade has had, oldest first."""
        rows = self._conn.execute(
            "SELECT trade_id, ts, hint, reason, price FROM paper_trade_hints"
            " WHERE trade_id = ? ORDER BY id",
            (trade_id,),
        )
        return [HintChange(*r) for r in rows]

    @staticmethod
    def _row(r: sqlite3.Row) -> PaperTrade:
        row = {c: r[d] for c, d in zip(_COLS, _DB_COLS, strict=True)}
        row["banked"] = bool(row["banked"])
        row["levels_edited"] = bool(row["levels_edited"])
        row["rates"] = Rates.from_json(row["rates"]) if row["rates"] else None
        return PaperTrade(**row)


@dataclass(frozen=True)
class ManualQuote:
    """What the ticket shows before a trade is opened by hand. Nothing is opened. The
    price-dependent fields are None until the instrument has a price, and `refusal` says
    why the trade would be refused now, if it would be."""

    index: str
    direction: Direction
    instrument_key: str
    trading_symbol: str
    strike: float
    expiry: str
    lots: int
    qty: int
    tick: float  # the exchange's price step: the levels are rounded to it
    available: float | None  # the bank's money free for this kind of contract
    ltp: float | None = None
    ltp_ts: int | None = None
    fill: float | None = None  # the price it would open at: the ask, or a seller's bid
    target: float | None = None
    stop: float | None = None
    cost: float | None = None  # the round trip's charges, closing at the same price
    charges: tuple[tuple[str, float], ...] = ()  # line by line
    entry_charges: float | None = None  # with the two below, `PaperTrade.charge_terms`
    exit_fixed: float | None = None
    exit_pct: float | None = None
    needed: float | None = None  # what must be free in the bank to open it
    refusal: str | None = None
    carry_until: str | None = None  # the last day it may be carried to, ISO
    carry_refusal: str | None = None  # why it cannot be held overnight


@dataclass(frozen=True)
class _Money:
    """What a trade opened now is charged, and what it takes from the bank."""

    rates: Rates
    orders: tuple[OrderCharges, OrderCharges]  # in, and out at the same price
    opening: Opening

    @property
    def cost(self) -> float:
        return round(sum(o.total for o in self.orders), 2)


class PaperTradeManager[P]:
    """One trader's paper trades in one market: opens them on the trader's request, closes them
    at target, stop, square-off or by hand, and publishes every change through `on_trade`."""

    def __init__(  # noqa: PLR0913 -- injected collaborators
        self,
        *,
        clock: MarketClock,
        params: Callable[[], P],
        trade_params: Callable[[], TradeParams],
        rules: TradeRules[P],
        conn: sqlite3.Connection,
        signals: SignalSource,
        price: Callable[[str], Price | None],
        feed_live: Callable[[], bool],
        enforce_hours: bool,
        last_recorded: Callable[[str, int], Price | None] | None = None,
        on_trade: Callable[[PaperTrade], None] | None = None,
        bank: PaperBank | None = None,
        hold: Callable[[SubscriptionChange], None] | None = None,
        carry: bool = True,
        user_id: int = OWNER_ID,
    ) -> None:
        """`user_id` is the trader. `price` is an instrument's latest tick;
        `last_recorded(key, ms)` its last stored tick at or before `ms`, for squaring off a
        trade left open on an earlier day.
        `enforce_hours` False (the synthetic feed, by default) drops the market-hours entry
        checks and the square-off on time. No `bank`: trades are not funded and nothing is
        blocked. `hold` keeps an open trade's contract on the feed. `carry` False (a replay):
        no trade is held overnight, and the stored carried trades are left alone. Open trades
        are restored here, and what fell due while the app was off is done."""
        self._clock = clock
        self._params = params
        self._trade_params = trade_params
        self.user_id = user_id
        self.store = PaperTradeStore(conn, user_id)
        self._signals = signals
        self._price = price
        self._feed_live = feed_live
        self._enforce_hours = enforce_hours
        self._last_recorded = last_recorded
        self._on_trade = on_trade
        self._hold = hold
        self._carry = carry
        self.rules = rules
        self.bank = bank
        self.open_trades: dict[str, PaperTrade] = {}
        self._gap: set[str] = set()  # open trades that lived through a feed outage
        self._labels: dict[str, Label] = {}  # each market's latest bias label, for hints
        self._best_unsaved: set[str] = set()  # open trades whose best price is not stored
        self._marks: dict[str, Mark] = {}  # each open trade's last evening settlement
        self._next_day: dict[str, date] = {}  # ...and the first day not yet over for it
        self._waiting: dict[str, int] = {}  # expired options, since when they wait for a price
        self._restore()

    # -- trader actions --------------------------------------------------------

    def open(
        self, signal_id: str, *, lots: int | None = None, product: Product = "INTRADAY"
    ) -> PaperTrade:
        """Open a trade from an active signal at the current price. `lots` overrides the
        contract's default (E73); outside 1 to 100 it is refused and the signal stays."""
        bad_lots = _lots_refusal(lots)
        if bad_lots:
            raise PaperError(bad_lots)
        if signal_id == MANUAL_SIGNAL_ID:
            raise PaperError("not a signal: use the manual ticket to open a trade by hand")
        now = self._clock.now_ms()
        signal = next((s for s in self._signals.active.values() if s.id == signal_id), None)
        if signal is None:
            known = self._signals.store.get(signal_id)
            if known is None:
                raise PaperError("unknown signal", not_found=True)
            if known.shadow:
                raise PaperError("this is a shadow signal, recorded for comparison only")
            raise PaperError(f"signal is no longer active ({known.status})")
        p = self._params()
        c = self._signals.trade_contract(signal)  # a metal's may be its mini (E28)
        if c is None:
            raise PaperError("the contract this signal trades is not loaded")
        refusal = self._entry_gate(now, p, c, cutoff=None) or self._product_refusal(product, c, now)
        if refusal:
            raise PaperError(refusal)
        price = self._price(c.instrument_key)
        if price is None:
            raise PaperError("no price for this instrument yet")

        lots = self.rules.lots(p, c) if lots is None else lots
        qty = c.lot_size * lots
        fill = price.to_open(side_of(signal.direction))
        # the signal's own rule, at the fill
        target, stop = self._signals.levels_at(signal, fill)
        money = self._money(p, signal.index, signal.direction, fill * qty)
        if self.bank:
            self.bank.reserve(money.opening.needed, option=self._in_full)
        trade = PaperTrade(
            id=uuid.uuid4().hex[:12],
            signal_id=signal.id,
            index=signal.index,
            instrument_key=c.instrument_key,
            trading_symbol=c.trading_symbol,
            direction=signal.direction,
            strike=c.strike,
            expiry=c.expiry,
            lots=lots,
            qty=qty,
            signal_entry=signal.entry_price,
            entry_price=fill,
            entry_ts=now,
            slippage=round(fill - signal.entry_price, 2),
            target_price=target,
            stop_price=stop,
            cost=money.cost,
            rates=money.rates,
            blocked=money.opening.held if self.bank else 0.0,
            banked=self.bank is not None,
            opening_cash=money.opening.cash if self.bank else None,
            product=product,
            user_id=self.user_id,
        )
        self._signals.mark_traded(signal.id, now)
        self._opened(trade)
        return trade

    def quote_manual(
        self,
        index: str,
        direction: Direction,
        strike: float | None,
        *,
        contract: str | None = None,
        lots: int | None = None,
    ) -> ManualQuote:
        """The ticket for a trade opened by hand: the contract, its price, the signal
        rule's target and stop there, the money it would take, and any refusal. `contract`
        picks a metal's mini; `lots` overrides the contract's default (E28)."""
        c = self._contract(index, direction, strike, contract)
        p = self._params()
        bad_lots = _lots_refusal(lots)
        # bad lots still get a priced ticket, at the default lots, with the refusal shown
        lots = self.rules.lots(p, c) if lots is None or bad_lots else lots
        qty = c.lot_size * lots
        available = self.bank.summary().free_for(option=self._in_full) if self.bank else None
        now = self._clock.now_ms()
        carry_refusal = self.carry_refusal(c.expiry, now)
        head = ManualQuote(
            index=c.index,
            direction=c.direction,
            instrument_key=c.instrument_key,
            trading_symbol=c.trading_symbol,
            strike=c.strike,
            expiry=c.expiry,
            lots=lots,
            qty=qty,
            tick=self.rules.tick,
            available=available,
            carry_until=None if carry_refusal else self._carry_limit(c.expiry).isoformat(),
            carry_refusal=carry_refusal,
        )
        refusal = bad_lots or self._entry_gate(now, p, c, cutoff=self._cutoff(c, p))
        price = self._price(c.instrument_key)
        if price is None:
            return replace(head, refusal=refusal or "no price for this instrument yet")
        fill = price.to_open(side_of(c.direction))
        target, stop = self._signals.default_levels(c, fill)
        money = self._money(p, c.index, c.direction, fill * qty)
        exit_fixed, exit_pct = exit_terms(money.rates, sale=side_of(c.direction) > 0)
        refusal = refusal or _levels_refusal(c.direction, price, fill, target, stop)
        if refusal is None and self.bank:
            try:
                # only checks: no money moves until the open
                self.bank.reserve(money.opening.needed, option=self._in_full)
            except PaperError as exc:
                refusal = exc.reason
        return replace(
            head,
            ltp=price.ltp,
            ltp_ts=price.ts,
            fill=fill,
            target=target,
            stop=stop,
            cost=money.cost,
            charges=tuple(charge_lines(*money.orders)),
            entry_charges=money.orders[0].total,
            exit_fixed=exit_fixed,
            exit_pct=exit_pct,
            needed=money.opening.needed,
            refusal=refusal,
        )

    def open_manual(  # noqa: PLR0913 -- what a ticket can say
        self,
        index: str,
        direction: Direction,
        strike: float | None,
        *,
        quoted: float | None = None,
        target: float | None = None,
        stop: float | None = None,
        contract: str | None = None,
        lots: int | None = None,
        product: Product = "INTRADAY",
    ) -> PaperTrade:
        """Open a trade by hand, with no signal, at the current price (E23).

        A level left out is the signal rule's at the fill; a typed one is kept, rounded to
        the exchange's tick like every level (E92). Both must stand at the fill
        (`check_levels`). `quoted` is the price the ticket
        showed: the trade records how far the fill was from it. `contract` picks a metal's
        mini and `lots` overrides the contract's default lots (E28).
        """
        c = self._contract(index, direction, strike, contract)
        bad_lots = _lots_refusal(lots)
        if bad_lots:
            raise PaperError(bad_lots)
        now = self._clock.now_ms()
        p = self._params()
        refusal = self._entry_gate(now, p, c, cutoff=self._cutoff(c, p)) or self._product_refusal(
            product, c, now
        )
        if refusal:
            raise PaperError(refusal)
        price = self._price(c.instrument_key)
        if price is None:
            raise PaperError("no price for this instrument yet")
        fill = price.to_open(side_of(c.direction))
        tick = self.rules.tick
        if target is None or stop is None:
            default_target, default_stop = self._signals.default_levels(c, fill)
            target = default_target if target is None else round_to_tick(target, tick)
            stop = default_stop if stop is None else round_to_tick(stop, tick)
        else:
            target, stop = round_to_tick(target, tick), round_to_tick(stop, tick)
        bad = _levels_refusal(c.direction, price, fill, target, stop)
        if bad:
            raise PaperError(bad)
        lots = self.rules.lots(p, c) if lots is None else lots
        qty = c.lot_size * lots
        money = self._money(p, c.index, c.direction, fill * qty)
        if self.bank:
            self.bank.reserve(money.opening.needed, option=self._in_full)
        shown = fill if quoted is None else quoted
        trade = PaperTrade(
            id=uuid.uuid4().hex[:12],
            signal_id=MANUAL_SIGNAL_ID,
            index=c.index,
            instrument_key=c.instrument_key,
            trading_symbol=c.trading_symbol,
            direction=c.direction,
            strike=c.strike,
            expiry=c.expiry,
            lots=lots,
            qty=qty,
            signal_entry=shown,
            entry_price=fill,
            entry_ts=now,
            slippage=round(fill - shown, 2),
            target_price=target,
            stop_price=stop,
            cost=money.cost,
            rates=money.rates,
            blocked=money.opening.held if self.bank else 0.0,
            banked=self.bank is not None,
            opening_cash=money.opening.cash if self.bank else None,
            product=product,
            user_id=self.user_id,
        )
        self._opened(trade)
        return trade

    def set_levels(self, trade_id: str, *, target: float, stop: float) -> PaperTrade:
        """Change an open trade's target and stop (E23), rounded to the
        exchange's tick (E92). They must stand at the current price, so a live feed is
        needed. The next tick is checked against them."""
        trade = self._find_open(trade_id)
        if not self._feed_live():
            raise PaperError("feed is not live, so there is no price to check the levels at")
        price = self._price(trade.instrument_key)
        if price is None:
            raise PaperError("no price for this instrument yet")
        tick = self.rules.tick
        target, stop = round_to_tick(target, tick), round_to_tick(stop, tick)
        bad = _levels_refusal(trade.direction, price, price.to_close(trade.side), target, stop)
        if bad:
            raise PaperError(bad)
        now = self._clock.now_ms()
        edited = replace(trade, target_price=target, stop_price=stop, levels_edited=True)
        self.open_trades[trade.id] = edited
        self.store.add_levels(LevelChange(trade.id, now, target, stop, price.ltp, "edit"))
        self._save(edited)
        log.info("paper trade %s levels now target %.2f stop %.2f", trade.id, target, stop)
        return edited

    def close_manual(self, trade_id: str) -> PaperTrade:
        """Close an open trade by hand at the current price. Refused while the feed is not
        live (spec §4): there would be no fair price to close at. A carried trade waits for its
        market to open."""
        trade = self._find_open(trade_id)
        now = self._clock.now_ms()
        if self._enforce_hours and not self._trading_at(trade.expiry, now):
            raise PaperError("market is not open")
        if not self._feed_live():
            raise PaperError("feed is not live, so there is no price to close at")
        price = self._price(trade.instrument_key)
        # a carried trade's contract may not have traded yet today
        if price is None or ms_to_ist(price.ts).date() < ms_to_ist(now).date():
            raise PaperError("no price for this instrument yet")
        exit_price = price.to_close(trade.side)
        return self._close(trade, exit_price, now, "MANUAL", "live", None)

    def set_product(self, trade_id: str, product: Product) -> PaperTrade:
        """Carry an intraday trade, until its square-off; or have a carried one squared off, the
        same day or, once that day's square-off is past, on the next working day (§8.10)."""
        trade = self._find_open(trade_id)
        if trade.product == product:
            return trade
        now = self._clock.now_ms()
        today = ms_to_ist(now).date()
        day: date | None = None
        if product == "CARRY":
            if trade.banked and trade.opening_cash is None:
                raise PaperError("this trade was opened before trades could be carried")
            refusal = self.carry_refusal(trade.expiry, now)
            if refusal:
                raise PaperError(refusal)
        else:
            day = today
            if self._enforce_hours and (
                not self._clock.is_trading_day(today)
                or now >= self._square_off_ms(trade.expiry, today)
            ):
                day = self._clock.next_trading_day(today)
            if day > self._carry_limit(trade.expiry):
                raise PaperError("past the square-off time of its last day")
        switched = replace(trade, product=product, square_off_day=day.isoformat() if day else None)
        self.open_trades[trade.id] = switched
        self._save(switched)
        log.info("paper trade %s is now %s", trade.id, product)
        return switched

    def carry_refusal(self, expiry: str, now: int) -> str | None:
        """Why a trade in a contract of that expiry cannot be held overnight, if it cannot."""
        if not self._carry:
            return "a replay's trades cannot be carried"
        if self.rules.last_carry:
            if ms_to_ist(now).date() >= self._carry_limit(expiry):
                return "too near the contract's delivery period to be carried"
        elif now >= self._closes_ms(expiry, date.fromisoformat(expiry)):
            return "the contract has stopped trading"
        return None

    def last_day(self, trade: PaperTrade) -> date:
        """The day the trade ends at the latest: an intraday one's square-off, a carried
        option's expiry, or a carried future's last day before its delivery period. Never a day
        already settled, which a change of the parameters could otherwise make it."""
        entry_day = ms_to_ist(trade.entry_ts).date()
        if trade.product == "INTRADAY":
            chosen = trade.square_off_day
            return date.fromisoformat(chosen) if chosen else entry_day
        last = max(self._carry_limit(trade.expiry), entry_day)
        mark = self._marks.get(trade.id)
        if mark is not None:
            last = max(last, self._clock.next_trading_day(date.fromisoformat(mark.day)))
        return last

    # -- market inputs ---------------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        """Target and stop, on every tick of an open trade's contract. A target is a resting
        limit order: met once the price the trade can close at reaches it. A stop is
        triggered by the last price, then closes at that price. A price sent outside the
        contract's hours is not one to trade at."""
        if not self.open_trades:
            return
        t = st.tick
        price = Price.of(t)
        for trade in [x for x in self.open_trades.values() if x.instrument_key == t.key]:
            if self._enforce_hours and not self._trading_at(trade.expiry, t.ts):
                continue
            exit_price = price.to_close(trade.side)
            best = trade.best_price
            if best is None or trade.side * (exit_price - best) > 0:
                trade = replace(trade, best_price=exit_price)  # noqa: PLW2901 -- the newer state
                self.open_trades[trade.id] = trade
                self._best_unsaved.add(trade.id)
            quality: FillQuality = "after_gap" if trade.id in self._gap else "live"
            self._gap.discard(trade.id)  # only the first tick after an outage is "after gap"
            if trade.hit_target(exit_price):
                self._close(trade, exit_price, t.ts, "TARGET", quality, None)
            elif trade.hit_stop(t.ltp):
                self._close(trade, exit_price, t.ts, "STOP", quality, None)

    def on_bias(self, b: BiasComputed) -> None:
        """Flag open trades the current view opposes; clear the flag when it no longer does.
        Then hint that market's trades with the new label."""
        self._labels[b.index] = b.bias.label
        opposing = {
            "Bearish": {"BUY_CE", "BUY_FUT"},
            "Bullish": {"BUY_PE", "SELL_FUT"},
        }.get(b.bias.label, set())
        for trade in [x for x in self.open_trades.values() if x.index == b.index]:
            warning: Warning | None = "bias_reversed" if trade.direction in opposing else None
            if warning != trade.warning:
                updated = replace(trade, warning=warning)
                self.open_trades[trade.id] = updated
                self._save(updated)
        if self._feed_live():
            now = self._clock.now_ms()
            for trade in [x for x in self.open_trades.values() if x.index == b.index]:
                self._hint(trade, now)

    def mark_gap(self) -> None:
        """The feed was silent for a while: the next tick of each open trade is `after_gap`."""
        self._gap.update(self.open_trades)

    def held_keys(self) -> list[str]:
        """The contracts of the open trades, whose prices the feed must keep sending."""
        return list(dict.fromkeys(t.instrument_key for t in self.open_trades.values()))

    def expired(self) -> list[tuple[str, date]]:
        """(index, expiry day) of the carried options waiting for what they settle at."""
        return list(
            dict.fromkeys(
                (t.index, self.last_day(t))
                for t in self.open_trades.values()
                if t.id in self._waiting
            )
        )

    def tick(self, now_ms: int) -> None:
        """Housekeeping twice a second: note feed outages, hint each trade, store new best
        prices, then whatever has fallen due: the square-off, the evening settlement, an expiry
        or a margin call."""
        if not self.open_trades:
            return
        live = self._feed_live()
        if not live:
            self._gap.update(self.open_trades)
        else:
            for trade in list(self.open_trades.values()):
                self._hint(trade, now_ms)
        for trade_id in self._best_unsaved & self.open_trades.keys():
            self.store.upsert(self.open_trades[trade_id])  # nothing to tell the page
        self._best_unsaved.clear()
        self._settle_up(now_ms, live=live)
        self._answer_calls(now_ms, live=live)

    # -- what falls due ----------------------------------------------------------

    def _settle_up(self, now: int, *, live: bool, starting: bool = False) -> None:
        """Every day not yet over for an open trade, in order up to today: first the trades that
        end on it, then the evening's settlement of those held on, then whether the bank still
        covers them. A day missed while the app was off or asleep is done from what was
        recorded; done twice, nothing happens the second time."""
        today = ms_to_ist(now).date()
        day = min(self._next_day.values(), default=today)
        while day <= today and self.open_trades:
            here = [t for t in self.open_trades.values() if self._next_day[t.id] <= day]
            for trade in here:
                if self.last_day(trade) <= day:
                    self._end(trade, now, live=live, starting=starting)
            settled = [self._settle_evening(t, day, now) for t in here if t.id in self.open_trades]
            if any(settled):
                self._call_margin(day)
            if day < today:
                for trade_id in self._next_day.keys() & {t.id for t in here}:
                    self._next_day[trade_id] = day + timedelta(days=1)
            day += timedelta(days=1)

    def _end(self, trade: PaperTrade, now: int, *, live: bool, starting: bool) -> None:
        """Close a trade whose last day has come, once its time has: at the price now, or, for a
        day missed, at the last one recorded on it."""
        last = self.last_day(trade)
        carried = trade.product == "CARRY"
        if carried and trade.is_option:
            self._expire(trade, last, now)
            return
        today = ms_to_ist(now).date()
        if not carried and not self._enforce_hours and not (starting and last < today):
            return  # no square-off on time
        at = self._square_off_ms(trade.expiry, last)
        if now < at:
            return
        reason: ExitReason = "DELIVERY" if carried else "SQUARE_OFF"
        if last < today:
            self._close_stale(trade, at, None, reason)
            return
        price = self._price(trade.instrument_key)
        if price is not None and live and trade.id not in self._gap:
            self._close(trade, price.to_close(trade.side), now, reason, "live", None)
        else:
            self._close_stale(trade, now, price, reason)

    def _expire(self, trade: PaperTrade, day: date, now: int) -> None:
        """Settle an option held to its expiry: it pays how far the index's price is past its
        strike. Without that price it waits a while, then closes at its own last one."""
        closes = self._closes_ms(trade.expiry, day)
        if now < closes + EXPIRY_GRACE_MS:
            return
        index_price = self.rules.expiry_price(trade.index, day) if self.rules.expiry_price else None
        if index_price is not None:
            worth = payoff(
                call=trade.direction == "BUY_CE", strike=trade.strike, index_price=index_price
            )
            self._close(trade, worth, closes, "EXPIRY", "live", None)
        elif now - self._waiting.setdefault(trade.id, now) >= EXPIRY_WAIT_MS:
            self._close_stale(trade, closes, None, "EXPIRY")

    def _settle_evening(self, trade: PaperTrade, day: date, now: int) -> bool:
        """A future held past `day`: its change in P&L paid at the day's closing price, and its
        margin worked out again there. With no price recorded that day, the change is left to the
        next evening."""
        closes = self._closes_ms(trade.expiry, day)
        if (
            self.rules.margin is None
            or trade.opening_cash is None
            or self.last_day(trade) <= day
            or not self._clock.is_trading_day(day)
            or not trade.entry_ts < closes <= now
        ):
            return False
        mark = self._marks.get(trade.id)
        if mark is not None and mark.day >= day.isoformat():
            return False
        price = self._closing_price(trade.instrument_key, day, closes)
        if price is None:
            return False
        margin = round(self.rules.margin(self._params(), trade.index, price * trade.qty), 2)
        mark = evening(
            trade_id=trade.id,
            day=day.isoformat(),
            ts=closes,
            price=price,
            gross=trade.pnl_at(price)[0],
            so_far=mark.gross if mark else 0.0,
            margin_before=trade.blocked,
            margin=margin,
            arrives_on=self._clock.next_trading_day(day).isoformat(),
        )
        updated = replace(trade, blocked=margin)
        self.store.settle_evening(mark, updated)
        self._marks[trade.id] = mark
        self.open_trades[trade.id] = updated
        self._best_unsaved.discard(trade.id)
        self._publish(updated)
        log.info(
            "paper trade %s settled for %s @ %.2f: %.2f",
            trade.id,
            mark.day,
            price,
            mark.cash + mark.arriving,
        )
        return True

    def _closing_price(self, key: str, day: date, closes: int) -> float | None:
        """The contract's last price on `day`; None when there is none."""
        live = self._price(key)
        if live is not None and ms_to_ist(live.ts).date() == day:
            return live.ltp
        last = self._last_recorded(key, closes) if self._last_recorded else None
        return last.ltp if last and ms_to_ist(last.ts).date() == day else None

    def _call_margin(self, day: date) -> None:
        """After an evening's settlement: if the bank will not cover the margins at the next
        open, with the money due in by then, the futures held are called."""
        if self.bank is None:
            return
        opens_on = self._clock.next_trading_day(day)
        if self.bank.shortfall(opens_on) <= 0:
            self._set_calls(None)
            return
        opens = datetime.combine(opens_on, self._clock.open_time(opens_on), tzinfo=IST)
        wait = timedelta(minutes=self._trade_params().settlement.margin_call_minutes)
        self._set_calls(ist_to_ms(opens + wait))

    def _set_calls(self, due: int | None) -> None:
        """Call every future held overnight, or clear the calls. One already called keeps its
        time."""
        for trade in list(self.open_trades.values()):
            new = due if due is None or trade.call_due is None else trade.call_due
            if new == trade.call_due or (new is not None and trade.id not in self._marks):
                continue
            updated = replace(trade, call_due=new)
            self.open_trades[trade.id] = updated
            self._save(updated)
            log.info("paper trade %s margin call: %s", trade.id, "met" if new is None else "made")

    def _answer_calls(self, now: int, *, live: bool) -> None:
        """Clear the margin calls once the bank covers them. Past their time, close futures at
        the price now, the largest margin first, until it does."""
        called = [t for t in self.open_trades.values() if t.call_due is not None]
        if not called or self.bank is None:
            return
        due = min(t.call_due for t in called if t.call_due is not None)
        day = max(ms_to_ist(now).date(), ms_to_ist(due).date())
        for trade in sorted(called, key=lambda t: t.blocked, reverse=True):
            if self.bank.shortfall(day) <= 0:
                break
            price = self._price(trade.instrument_key)
            if (
                now < due
                or not live
                or price is None
                or trade.id in self._gap
                or (self._enforce_hours and not self._trading_at(trade.expiry, now))
            ):
                return
            self._close(trade, price.to_close(trade.side), now, "MARGIN_CALL", "live", None)
        if self.bank.shortfall(day) <= 0:
            self._set_calls(None)

    # -- internals -------------------------------------------------------------

    @property
    def _in_full(self) -> bool:
        """This market's contracts are paid for in full, as options are."""
        return self.rules.margin is None

    def _money(self, p: P, index: str, direction: Direction, value: float) -> _Money:
        """The charges and the bank's moves of a trade opened now at `value`, the opening
        order's worth."""
        rates = rates_for(self._trade_params().charges, self.rules.charges)
        bought = side_of(direction) > 0
        orders = (
            order_charges(rates, value, sale=not bought),
            order_charges(rates, value, sale=bought),
        )
        margin = round(self.rules.margin(p, index, value), 2) if self.rules.margin else None
        return _Money(
            rates, orders, opening(value=round(value, 2), charges=orders[0].total, margin=margin)
        )

    def _paid(self, t: PaperTrade, gross: float, cost: float, exit_ts: int) -> PaperTrade:
        """The trade with the money its close moves, for one whose opening moved any: what its
        evenings have not settled yet; a gain arrives on its market's next working day."""
        if t.opening_cash is None:
            return t
        mark = self._marks.get(t.id)
        c = closing(
            gross=round(gross - (mark.gross if mark else 0.0), 2),
            charges=round(cost - t.charge_terms()[0], 2),
            paid=round(t.entry_price * t.qty, 2) if t.is_option else None,
        )
        arrives = self._clock.next_trading_day(ms_to_ist(exit_ts).date()).isoformat()
        return replace(
            t,
            closing_cash=c.cash,
            arriving=c.arriving,
            arrives_on=arrives if c.arriving > 0 else None,
        )

    def _find_open(self, trade_id: str) -> PaperTrade:
        trade = self.open_trades.get(trade_id)
        if trade is None:
            if self.store.get(trade_id) is None:
                raise PaperError("unknown paper trade", not_found=True)
            raise PaperError("paper trade is already closed")
        return trade

    def _product_refusal(self, product: Product, c: ManualContract, now: int) -> str | None:
        return self.carry_refusal(c.expiry, now) if product == "CARRY" else None

    def _carry_limit(self, expiry: str) -> date:
        """The last day a trade in a contract of that expiry may be carried to."""
        if self.rules.last_carry:
            return self.rules.last_carry(self._params(), expiry, self._clock)
        return date.fromisoformat(expiry)

    def _stops_at(self, expiry: str, day: date) -> time:
        """When a contract of that expiry stops trading on `day`: with the market, on a day the
        market closes at another time than usual."""
        return self._clock.other_close(day) or self.rules.closes(expiry, day)

    def _closes_ms(self, expiry: str, day: date) -> int:
        """When a contract of that expiry stops trading on `day`."""
        return ist_to_ms(datetime.combine(day, self._stops_at(expiry, day), tzinfo=IST))

    def _trading_at(self, expiry: str, ts: int) -> bool:
        """Whether a contract of that expiry trades at `ts`. The hours are its own: an index
        option trades on after the index closes."""
        at = ms_to_ist(ts)
        day = at.date()
        return self._clock.is_trading_day(day) and self._clock.open_time(
            day
        ) <= at.time() < self._stops_at(expiry, day)

    def _square_off_ms(self, expiry: str, day: date) -> int:
        """When a trade in a contract of that expiry is squared off on `day`: the market's
        square-off time, but at the latest `square_off_before_close` minutes before the
        contract stops trading, while there is still a price to close at."""
        margin = timedelta(minutes=self._trade_params().settlement.square_off_before_close)
        closes = datetime.combine(day, self._stops_at(expiry, day), tzinfo=IST)
        wanted = datetime.combine(day, self.rules.square_off(self._params()), tzinfo=IST)
        return ist_to_ms(min(wanted, closes - margin))

    def _close_stale(
        self, trade: PaperTrade, at_ms: int, last: Price | None, reason: ExitReason
    ) -> None:
        """Close as of `at_ms` with no live price: at `last`, else at the last price recorded
        since the entry, else at the entry."""
        if last is None and self._last_recorded:
            last = self._last_recorded(trade.instrument_key, at_ms)
        if last is None or last.ts < trade.entry_ts:
            self._close(trade, trade.entry_price, at_ms, reason, "stale", None)
            return
        age = max(0, at_ms - last.ts)
        self._close(trade, last.to_close(trade.side), at_ms, reason, "stale", age)

    def _hint(self, trade: PaperTrade, now: int) -> None:
        """Work out the trade's hint at its latest price; a change is recorded and published
        (E64). Advice only: the trade is not touched otherwise."""
        price = self._price(trade.instrument_key)
        if price is None:
            return
        exit_price = price.to_close(trade.side)
        ends_ms, ends = self._ends(trade, ms_to_ist(now).date())
        h = trade_hint(
            HintInputs(
                side=trade.side,
                bullish=trade.bullish,
                entry=trade.entry_price,
                price=exit_price,
                target=trade.target_price,
                stop=trade.stop_price,
                best=trade.best_price if trade.best_price is not None else trade.entry_price,
                cost_per_unit=trade.cost_at(exit_price) / trade.qty if trade.qty else 0.0,
                bias_label=self._labels.get(trade.index),
                minutes_left=None if ends_ms is None else (ends_ms - now) / 60_000,
                ends=ends,
            ),
            self._trade_params().hints,
        )
        if (h.kind, h.reason) == (trade.hint, trade.hint_reason):
            return
        updated = replace(trade, hint=h.kind, hint_reason=h.reason, hint_ts=now)
        if trade.first_exit_hint is None and h.kind != "HOLD":
            updated = replace(
                updated,
                first_exit_hint=h.kind,
                first_exit_hint_ts=now,
                first_exit_hint_price=exit_price,
            )
        self.open_trades[trade.id] = updated
        self.store.add_hint(HintChange(trade.id, now, h.kind, h.reason, exit_price))
        self._best_unsaved.discard(trade.id)
        self._save(updated)

    def _ends(self, trade: PaperTrade, today: date) -> tuple[int | None, str]:
        """When the app ends the trade today and how the hint words it; None on any other day,
        or when the square-off is not enforced."""
        expires = trade.product == "CARRY" and trade.is_option
        if not self._enforce_hours or self.last_day(trade) != today:
            return None, ""
        if expires:
            ms = self._closes_ms(trade.expiry, today)
            return ms, f"Expires at {ms_to_ist(ms):%H:%M}"
        ms = self._square_off_ms(trade.expiry, today)
        return ms, f"Square-off at {ms_to_ist(ms):%H:%M}"

    def _entry_gate(self, now: int, p: P, c: ManualContract, *, cutoff: time | None) -> str | None:
        """Why no trade may be opened in `c` now, if anything. `cutoff` is the signal cut-off
        a trade opened by hand is held to."""
        if self._enforce_hours:
            day, t = ms_to_ist(now).date(), ms_to_ist(now).time()
            if not self._trading_at(c.expiry, now):
                return "market is not open"
            if now >= self._square_off_ms(c.expiry, day):
                return "past the square-off time"
            if cutoff is not None and t >= cutoff:
                return f"no new trades after {cutoff:%H:%M}"
        blocked_by = self.rules.entry_block(now, p) if self.rules.entry_block else None
        if blocked_by:
            return blocked_by
        if not self._feed_live():
            return "feed is not live, so there is no price to trade at"
        return None

    def _cutoff(self, c: ManualContract, p: P) -> time | None:
        return self.rules.last_entry(p, c.is_expiry_day) if self.rules.last_entry else None

    def _contract(
        self, index: str, direction: Direction, strike: float | None, contract: str | None
    ) -> ManualContract:
        """The contract a manual ticket names, if this manager trades it; else not found."""
        c = self._signals.manual_contract(index, direction, strike, contract)
        if c is None or not self.rules.owns(c.index):
            raise PaperError("no such contract to trade here", not_found=True)
        return c

    def _opened(self, trade: PaperTrade) -> None:
        """Track a new trade, hold its contract on the feed, record its entry levels and
        publish it."""
        if self._hold and trade.instrument_key not in self.held_keys():
            self._hold(SubscriptionChange(trade.index, add=[trade.instrument_key], remove=[]))
        self._track(trade)
        t = trade
        self.store.add_levels(
            LevelChange(t.id, t.entry_ts, t.target_price, t.stop_price, t.entry_price, "entry")
        )
        self._save(trade)
        log.info(
            "paper trade %s opened%s %s @ %.2f",
            trade.id,
            " by hand" if trade.is_manual else "",
            trade.trading_symbol,
            trade.entry_price,
        )

    def _track(self, trade: PaperTrade, mark: Mark | None = None) -> None:
        self.open_trades[trade.id] = trade
        self._next_day[trade.id] = ms_to_ist(trade.entry_ts).date()
        if mark is not None:
            self._marks[trade.id] = mark
            self._next_day[trade.id] = date.fromisoformat(mark.day) + timedelta(days=1)

    def _restore(self) -> None:
        """Pick up trades left open by a restart. The app was away, so that is a gap; what it
        missed is done now (`_settle_up`)."""
        for trade in self.store.read(status="open"):
            if not self.rules.owns(trade.index):
                continue  # another market's manager restores it
            if trade.product == "CARRY" and not self._carry:
                continue
            marks = self.store.marks(trade.id)
            self._track(trade, marks[-1] if marks else None)
            self._gap.add(trade.id)
        self._settle_up(self._clock.now_ms(), live=False, starting=True)

    def _close(
        self,
        trade: PaperTrade,
        price: float,
        ts: int,
        reason: ExitReason,
        quality: FillQuality,
        age_ms: int | None,
    ) -> PaperTrade:
        """Close at `price`, stamped `ts`; `age_ms` is how old a stale exit price was. The
        bank settles from the stored row, so saving it is the settlement."""
        gross, _ = trade.pnl_at(price)
        cost = trade.cost_at(price, reason)
        net = round(gross - cost, 2)
        # never before entry: a square-off time or tick stamp can be earlier
        exit_ts = max(ts, trade.entry_ts)
        closed = replace(
            self._paid(trade, gross, cost, exit_ts),
            status="closed",
            cost=cost,
            exit_price=price,
            exit_ts=exit_ts,
            exit_reason=reason,
            exit_fill_quality=quality,
            exit_price_age_ms=age_ms,
            gross=gross,
            net=net,
            warning=None,
            call_due=None,
        )
        self.open_trades.pop(trade.id, None)
        self._gap.discard(trade.id)
        for of_open in (self._marks, self._next_day, self._waiting):
            of_open.pop(trade.id, None)
        if self._hold and trade.instrument_key not in self.held_keys():
            self._hold(SubscriptionChange(trade.index, add=[], remove=[trade.instrument_key]))
        self._save(closed)
        log.info(
            "paper trade %s closed %s @ %.2f net %.2f (%s)", trade.id, reason, price, net, quality
        )
        return closed

    def _save(self, trade: PaperTrade) -> None:
        self.store.upsert(trade)
        self._publish(trade)

    def _publish(self, trade: PaperTrade) -> None:
        if self._on_trade:
            self._on_trade(trade)


# -- journal ----------------------------------------------------------------------


@dataclass(frozen=True)
class JournalStats:
    """The trades summary for one scope, over closed trades; money in rupees, net of cost."""

    scope: str  # "overall" (index options), an index, "bullion", a metal, or "manual"
    trades: int
    hits: int
    hit_rate: float | None  # share of closed trades with net > 0
    avg_win: float | None
    avg_loss: float | None
    net_total: float
    gross_total: float
    avg_duration_s: float | None
    by_reason: dict[str, int]
    non_live_fills: int


def _stats(scope: str, closed: list[PaperTrade]) -> JournalStats:
    """A scope's figures over `closed`; a break-even trade counts as a loss. The averages
    and hit rate are None with no trades to average."""
    nets = [t.net or 0.0 for t in closed]
    wins = [n for n in nets if n > 0]
    losses = [n for n in nets if n <= 0]
    durations = [(t.exit_ts or t.entry_ts) - t.entry_ts for t in closed]
    by_reason: dict[str, int] = {}
    for t in closed:
        key = t.exit_reason or "UNKNOWN"
        by_reason[key] = by_reason.get(key, 0) + 1
    n = len(closed)
    return JournalStats(
        scope=scope,
        trades=n,
        hits=len(wins),
        hit_rate=round(len(wins) / n, 4) if n else None,
        avg_win=round(sum(wins) / len(wins), 2) if wins else None,
        avg_loss=round(sum(losses) / len(losses), 2) if losses else None,
        net_total=round(sum(nets), 2),
        gross_total=round(sum(t.gross or 0.0 for t in closed), 2),
        avg_duration_s=round(sum(durations) / n / 1000, 1) if n else None,
        by_reason=by_reason,
        non_live_fills=sum(1 for t in closed if t.exit_fill_quality != "live"),
    )


def journal_stats(trades: Iterable[PaperTrade]) -> list[JournalStats]:
    """Overall (index options only) first, then one entry per index; then, when there are
    bullion trades, a `bullion` total and one entry per metal; last, when there are any,
    `manual`: every trade opened by hand, kept out of the others so they measure the
    signals alone (E23). Only closed trades count. An option or a future is told by its
    direction, so the trades of a market this app does not load count where they belong."""
    closed = [t for t in trades if not t.is_open]
    manual = [t for t in closed if t.is_manual]
    signalled = [t for t in closed if not t.is_manual]
    options = [t for t in signalled if t.direction in OPTION_DIRECTIONS]
    bullion = [t for t in signalled if t.direction not in OPTION_DIRECTIONS]
    out = [_stats("overall", options)]
    for index in sorted({t.index for t in options}):
        out.append(_stats(index, [t for t in options if t.index == index]))
    if bullion:
        out.append(_stats("bullion", bullion))
        for metal in sorted({t.index for t in bullion}):
            out.append(_stats(metal, [t for t in bullion if t.index == metal]))
    if manual:
        out.append(_stats("manual", manual))
    return out
