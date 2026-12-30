"""What an order for shares is charged (spec §30.1). Pure sums over the rates the order was
placed with, so a later change of the parameters never alters it.

One order can be part delivery and part intraday: shares bought for delivery and sold the same
day never reach the account, so that part is taxed as intraday on both orders. Every line is
rounded to the paisa.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from tradedisha.trade.charges import CRORE, OrderCharges

if TYPE_CHECKING:
    from tradedisha.trade.parameters import Charges, ShareCharges


@dataclass(frozen=True)
class ShareRates:
    """The rates one order is charged at. Percentages are of its value."""

    delivery_brokerage: float  # rupees an order
    intraday_brokerage_pct: float
    intraday_brokerage_max: float  # rupees
    delivery_tax_pct: float  # buying and selling
    intraday_sale_tax_pct: float
    exchange_pct: float
    delivery_stamp_pct: float  # buying only, as is the next
    intraday_stamp_pct: float
    dp_charge: float  # rupees, once a day for each share sold out of the account
    sebi_per_crore: float
    gst_pct: float  # on the brokerage and the fees, not on the tax or the stamp duty
    square_off_fee: float  # rupees, when the app sells for the trader
    auction_penalty_pct: float = 0.0  # on shares the exchange bought in; none in older orders
    # rupees, once a day for each share bought with borrowed money, and again when sold
    pledge_fee: float = 0.0

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> ShareRates:
        return cls(**json.loads(text))


def share_rates(common: Charges, shares: ShareCharges) -> ShareRates:
    """The rates in force."""
    return ShareRates(
        **shares.model_dump(),
        sebi_per_crore=common.sebi_per_crore,
        gst_pct=common.gst_pct,
        square_off_fee=common.square_off_fee,
    )


def order_charges(
    r: ShareRates,
    *,
    sale: bool,
    delivery: float = 0.0,
    intraday: float = 0.0,
    dp: bool = False,
    squared_off: bool = False,
    pledge: bool = False,
) -> OrderCharges:
    """What an order is charged for what has filled: `delivery` and `intraday` are the two parts
    of its value. `dp` when it is the day's first to take this share out of the account, `pledge`
    when it is the first to pledge it to the broker, or to free it."""
    value = delivery + intraday
    if value <= 0:
        return OrderCharges(brokerage=0.0, tax=0.0, exchange=0.0, sebi=0.0, stamp=0.0, gst=0.0)
    if delivery > 0:
        brokerage = r.delivery_brokerage
    else:
        by_value = r.intraday_brokerage_pct / 100 * intraday
        brokerage = round(min(by_value, r.intraday_brokerage_max), 2)
    exchange = round(r.exchange_pct / 100 * value, 2)
    sebi = round(r.sebi_per_crore * value / CRORE, 2)
    square_off = r.square_off_fee if squared_off else 0.0
    dp_charge = r.dp_charge if dp else 0.0
    pledge_fee = r.pledge_fee if pledge and delivery > 0 else 0.0
    fees = brokerage + exchange + sebi + square_off + dp_charge + pledge_fee
    tax, stamp = _tax(r, sale=sale, delivery=delivery, intraday=intraday)
    return OrderCharges(
        brokerage=brokerage,
        tax=round(tax, 2),
        exchange=exchange,
        sebi=sebi,
        stamp=round(stamp, 2),
        gst=round(r.gst_pct / 100 * fees, 2),
        square_off=square_off,
        dp=dp_charge,
        pledge=pledge_fee,
    )


def auction_charges(r: ShareRates, value: float) -> OrderCharges:
    """What shares bought in at the auction are charged (spec §30.3): no order was placed, so
    the exchange's penalty and its GST."""
    penalty = round(r.auction_penalty_pct / 100 * value, 2)
    gst = round(r.gst_pct / 100 * penalty, 2)
    return OrderCharges(
        brokerage=0.0, tax=0.0, exchange=0.0, sebi=0.0, stamp=0.0, gst=gst, penalty=penalty
    )


def _tax(r: ShareRates, *, sale: bool, delivery: float, intraday: float) -> tuple[float, float]:
    """(transaction tax, stamp duty), before rounding."""
    tax = r.delivery_tax_pct * delivery
    if sale:
        return (tax + r.intraday_sale_tax_pct * intraday) / 100, 0.0
    stamp = r.delivery_stamp_pct * delivery + r.intraday_stamp_pct * intraday
    return tax / 100, stamp / 100


def transaction_tax(r: ShareRates, *, sale: bool, value: float, intraday: bool) -> float:
    """The transaction tax on shares worth `value`, bought or sold, to the paisa: what of an
    order's charges a tax return does not take off (spec §30.8)."""
    parts = (
        {"delivery": 0.0, "intraday": value} if intraday else {"delivery": value, "intraday": 0.0}
    )
    return round(_tax(r, sale=sale, **parts)[0], 2)


def share_out(total: float, weights: Sequence[float]) -> list[float]:
    """`total` split in proportion to `weights`, to the paisa, adding up to it exactly."""
    left, weight = round(total * 100), sum(weights)
    parts = []
    for w in weights:
        part = min(left, round(left * w / weight)) if weight > 0 else left
        parts.append(part / 100)
        left -= part
        weight -= w
    parts[-1] = round(parts[-1] + left / 100, 2)
    return parts


def lot_weights(
    r: ShareRates, charged: OrderCharges, *, sale: bool, values: Sequence[tuple[float, bool]]
) -> list[float]:
    """How an order's charges fall on its lots, for `share_out`: each carries its own tax, and
    the rest by value. `values` is each lot's value and whether it is charged as intraday."""
    value = sum(v for v, _ in values)
    rest = max(charged.total - charged.tax - charged.stamp, 0.0)
    weights = []
    for v, intraday in values:
        parts = {"delivery": 0.0, "intraday": v} if intraday else {"delivery": v, "intraday": 0.0}
        weights.append(sum(_tax(r, sale=sale, **parts)) + (rest * v / value if value else 0.0))
    return weights
