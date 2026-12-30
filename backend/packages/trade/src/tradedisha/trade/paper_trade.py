"""One paper trade and its records (spec §28): what it is, its levels and hints, and what makes a
request refused. `trades.py` runs them, `trade_store.py` keeps them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from tradedisha.core.engine.signal_common import OPTION_DIRECTIONS, Direction
from tradedisha.trade.charges import (
    OrderCharges,
    Rates,
    charge_lines,
    exercise_charges,
    exit_terms,
    order_charges,
)
from tradedisha.trade.hints import HintKind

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
    # the round trip's charges (spec §29.2): while open, as if it closed at its entry price;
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
    # the margin held in the paper bank while open, 0 for an option (§29.3). A trade from before
    # the payments held its premium or margin plus its charges.
    blocked: float = 0.0
    banked: bool = False  # funded by the paper bank, so its money moves there
    levels_edited: bool = False  # target or stop changed after it opened
    # the hint in force: Book profit, Cut loss or Hold, why, and since when; a closed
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
    # the ISO day that arrives (§29.3); all None before the payments, or with no bank
    opening_cash: float | None = None
    closing_cash: float | None = None
    arriving: float | None = None
    arrives_on: str | None = None
    # held overnight or not (§28.7); the ISO day a trade switched back from CARRY is squared off
    # (None: its entry day); and when a margin call closes it unless the bank is funded
    product: Product = "INTRADAY"
    square_off_day: str | None = None
    call_due: int | None = None

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    @property
    def is_manual(self) -> bool:
        """Opened by hand, with no signal."""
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


@dataclass(frozen=True)
class HintChange:
    """A trade's hint changed: a `paper_trade_hints` row."""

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
