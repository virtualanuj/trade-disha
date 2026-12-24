"""An order for shares (spec §8.12), and what it is charged and keeps free in the bank."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from tradedisha.trade.charges import OrderCharges
from tradedisha.trade.shares.charges import ShareRates, auction_charges, order_charges
from tradedisha.trade.shares.fills import Side
from tradedisha.trade.shares.lots import Product, Reason

OrderState = Literal["open", "filled", "lapsed", "withdrawn"]
Quality = Literal["live", "after_gap", "stale"]


@dataclass(frozen=True)
class OrderRequest:
    """What the trader asks for. `limit` None is a market order; the target and the stop are
    set on the shares bought, or sold short."""

    symbol: str
    side: Side
    product: Product
    qty: int
    limit: float | None = None
    target: float | None = None
    stop: float | None = None


@dataclass(frozen=True)
class Order:
    """One order as it stands: a `paper_orders` row."""

    id: str
    symbol: str
    key: str
    side: Side
    product: Product
    qty: int
    limit: float | None
    reason: Reason
    day: str  # ISO: good for this day only
    placed_ts: int
    rates: ShareRates
    estimate: float  # the price the waiting part is reckoned at
    margin_pct: float | None = None
    target: float | None = None
    stop: float | None = None
    state: OrderState = "open"
    done_ts: int | None = None
    quality: Quality = "live"
    filled: int = 0
    value: float = 0.0
    netted: float = 0.0  # the part of `value` charged as intraday
    charged: float = 0.0
    dp: bool = False
    reserved: float = 0.0
    short: bool = False  # it sells shares short, or buys them back
    note: str | None = None  # why it lapsed, where that is not just the end of its day
    entered: bool = True  # False: it waits for its day's opening auction (spec §8.16)
    pledge: bool = False  # it carries the day's fee for pledging the share, or freeing it

    @property
    def opens(self) -> bool:
        """It adds to what is held, or to what is sold short; else it closes it."""
        return (self.side == "BUY") != self.short

    @property
    def left(self) -> int:
        return self.qty - self.filled

    @property
    def average(self) -> float | None:
        return round(self.value / self.filled, 4) if self.filled else None

    def charges(self) -> OrderCharges:
        """For what has filled so far."""
        return self._charges(self.value - self.netted, self.netted)

    def all_charges(self) -> OrderCharges:
        """As if the waiting part had filled too, at the price it is reckoned at."""
        waiting = self.estimate * self.left
        if self.product == "INTRADAY":
            return self._charges(self.value - self.netted, self.netted + waiting)
        return self._charges(self.value - self.netted + waiting, self.netted)

    def _charges(self, delivery: float, intraday: float) -> OrderCharges:
        if self.reason == "auction":
            return auction_charges(self.rates, round(delivery + intraday, 2))
        return order_charges(
            self.rates,
            sale=self.side == "SELL",
            delivery=round(delivery, 2),
            intraday=round(intraday, 2),
            dp=self.dp,
            squared_off=self.reason in ("square_off", "margin_call"),
            pledge=self.pledge,
        )

    def needed(self) -> float:
        """The money the waiting part takes: a purchase's price, or the margin of an intraday or a
        funded one, and the charges."""
        if not self.opens or self.left <= 0:
            return 0.0
        value = self.estimate * self.left
        if self.product != "DELIVERY":
            value *= (self.margin_pct or 100.0) / 100
        return round(value + max(self.all_charges().total - self.charged, 0.0), 2)
