"""What a paper trade's orders are charged: the broker's fee, the tax and the exchange's fees
(spec §29.2). Pure sums over the rates a trade opened with, so a later change of the parameters
never alters a trade already open or closed.

A trade has two orders, a purchase and a sale. The transaction tax falls on the sale and the
stamp duty on the purchase, whichever comes first. Every line is rounded to the paisa.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tradedisha.core.engine.trading import ChargeSchedule
    from tradedisha.trade.parameters import Charges

CRORE = 10_000_000


@dataclass(frozen=True)
class Rates:
    """The rates one trade is charged at. Percentages are of an order's value: an option's
    premium, a future's full value."""

    brokerage: float  # rupees an order
    sale_tax_pct: float
    exchange_pct: float
    stamp_pct: float
    sebi_per_crore: float
    gst_pct: float  # on the brokerage and the fees, not on the tax or the stamp duty
    square_off_fee: float  # rupees, when the app closes the trade for the trader
    exercise_tax_pct: float = 0.15  # of what an option pays at its expiry (spec §28.7)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> Rates:
        return cls(**json.loads(text))


@dataclass(frozen=True)
class OrderCharges:
    """One order's charges, line by line, in rupees."""

    brokerage: float
    tax: float
    exchange: float
    sebi: float
    stamp: float
    gst: float
    square_off: float = 0.0
    dp: float = 0.0  # the depository's, for shares leaving the account (spec §30.1)
    penalty: float = 0.0  # the exchange's, for shares sold and not delivered (spec §30.3)
    pledge: float = 0.0  # for pledging funded shares to the broker, or freeing them (spec §30.4)

    @property
    def total(self) -> float:
        fees = self.brokerage + self.exchange + self.sebi + self.square_off + self.dp
        fees += self.penalty + self.pledge
        return round(fees + self.gst + self.tax + self.stamp, 2)


LINE_NAMES = {
    "brokerage": "Brokerage",
    "tax": "Transaction tax",
    "exchange": "Exchange fee",
    "sebi": "SEBI fee",
    "stamp": "Stamp duty",
    "square_off": "Square-off fee",
    "dp": "Depository charge",
    "pledge": "Pledge fee",
    "penalty": "Auction penalty",
    "gst": "GST",
}


def rates_for(p: Charges, schedule: ChargeSchedule) -> Rates:
    """The rates in force for a kind of contract."""
    option = schedule == "option"
    return Rates(
        brokerage=p.brokerage_per_order,
        sale_tax_pct=p.option_sale_tax_pct if option else p.future_sale_tax_pct,
        exchange_pct=p.option_exchange_pct if option else p.future_exchange_pct,
        stamp_pct=p.option_stamp_pct if option else p.future_stamp_pct,
        sebi_per_crore=p.sebi_per_crore,
        gst_pct=p.gst_pct,
        square_off_fee=p.square_off_fee,
        exercise_tax_pct=p.exercise_tax_pct,
    )


def order_charges(r: Rates, value: float, *, sale: bool, squared_off: bool = False) -> OrderCharges:
    """What one order worth `value` is charged; `squared_off` when the app placed it because
    the trader had not closed the trade in time."""
    exchange = round(r.exchange_pct / 100 * value, 2)
    sebi = round(r.sebi_per_crore * value / CRORE, 2)
    square_off = r.square_off_fee if squared_off else 0.0
    return OrderCharges(
        brokerage=r.brokerage,
        tax=round(r.sale_tax_pct / 100 * value, 2) if sale else 0.0,
        exchange=exchange,
        sebi=sebi,
        stamp=0.0 if sale else round(r.stamp_pct / 100 * value, 2),
        gst=round(r.gst_pct / 100 * (r.brokerage + exchange + sebi + square_off), 2),
        square_off=square_off,
    )


def exercise_charges(r: Rates, payout: float) -> OrderCharges:
    """What an option held to its expiry is charged: no order is placed, so only the tax on
    what it pays."""
    tax = round(r.exercise_tax_pct / 100 * payout, 2)
    return OrderCharges(brokerage=0.0, tax=tax, exchange=0.0, sebi=0.0, stamp=0.0, gst=0.0)


def exit_terms(r: Rates, *, sale: bool) -> tuple[float, float]:
    """The closing order's charges as a flat part in rupees and a percentage of its value, so
    the page can work out the net at any price."""
    gst = 1 + r.gst_pct / 100
    fees_pct = (r.exchange_pct + r.sebi_per_crore / CRORE * 100) * gst
    return r.brokerage * gst, fees_pct + (r.sale_tax_pct if sale else r.stamp_pct)


def charge_lines(*orders: OrderCharges) -> list[tuple[str, float]]:
    """The orders' charges added up line by line; those that few orders have only when there is
    one."""
    rare = ("square_off", "dp", "penalty", "pledge")
    sums = {k: round(sum(getattr(o, k) for o in orders), 2) for k in LINE_NAMES}
    return [(LINE_NAMES[k], v) for k, v in sums.items() if v or k not in rare]
