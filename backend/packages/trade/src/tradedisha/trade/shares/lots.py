"""The shares a trader holds, purchase by purchase (spec §30.1). Pure.

Each purchase is a lot at its price. A sale takes whole lots or splits one, so the profit, the
tax and the date a share was bought are always known. Holdings and positions are the open lots
added up; they are never stored.

Intraday, shares may be sold first and bought after (spec §30.3). Such a lot is `short`: the sale
opens it and the purchase closes it, so what is said of buying and selling here is the other way
round.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from tradedisha.trade.shares.charges import share_out

# DELIVERY: paid in full and kept as long as wanted. MTF: kept too, with a part of the price
# borrowed (margin trading facility, spec §30.4). INTRADAY: bought on a margin, and sold the
# same day, or the other way round
Traded = Literal["DELIVERY", "MTF", "INTRADAY"]  # what an order can ask for
# AUCTION: sold intraday and not bought back; the exchange buys them in
Product = Literal["DELIVERY", "MTF", "INTRADAY", "AUCTION"]
KEPT: tuple[Product, ...] = ("DELIVERY", "MTF")  # those held from day to day
EVENT_ORDER = "event-"  # and the event's id, as the order of what no order brought
# why shares were sold: by the trader, at the target or the stop, by the app at the square-off
# time, by the exchange, in the auction, or by the broker, for want of margin
Reason = Literal["hand", "target", "stop", "square_off", "auction", "margin_call"]


@dataclass(frozen=True)
class Lot:
    """Shares bought at one price by one order; the sale's fields are None while it is open. Of a
    `short` lot the first are the sale's, and the others the purchase's."""

    id: str
    symbol: str
    key: str  # the instrument's, when it was bought
    product: Product
    order_id: str
    day: str  # the day it was bought, ISO
    settles_on: str  # the day the shares are in the account, or a short's are due, ISO
    ts: int
    qty: int
    price: float
    charges: float  # its part of the purchase's
    margin: float = 0.0  # held in the bank while an intraday or a funded lot is open
    sale_id: str | None = None  # the order that sold it
    sold_day: str | None = None
    sold_ts: int | None = None
    sold_price: float | None = None
    sale_charges: float = 0.0
    reason: Reason | None = None
    event_id: int | None = None  # the bonus that gave them (spec §30.2)
    short: bool = False
    borrowed: float = 0.0  # the broker's part of the cost (spec §30.4)
    interest: float = 0.0  # what borrowing it has cost so far
    marked: str | None = None  # the evening its margin was last worked out for, ISO
    call_due: str | None = None  # the day it is sold unless more margin is put in, ISO
    # what a tax return counts each as having cost, once a bonus makes it another sum than the
    # price (spec §30.8)
    tax_price: float | None = None

    @property
    def by_hand(self) -> bool:
        """Set by a correction, not bought by an order (spec §30.2)."""
        return self.order_id.startswith(EVENT_ORDER)

    def locked(self, today: str) -> bool:
        """Bonus shares are listed, and can be sold, only from the day they settle."""
        return self.event_id is not None and self.settles_on > today

    @property
    def cost(self) -> float:
        return round(self.price * self.qty, 2)

    @property
    def tax_cost(self) -> float:
        """The cost as a tax return counts it: the shares a bonus gave cost nothing, and those
        they came from the whole of what was paid."""
        return self.cost if self.tax_price is None else round(self.tax_price * self.qty, 2)

    @property
    def proceeds(self) -> float:
        return round((self.sold_price or 0.0) * self.qty, 2)

    @property
    def gross(self) -> float:
        """The profit or loss on a closed lot, before charges."""
        made = self.proceeds - self.cost
        return round(-made if self.short else made, 2) + 0.0  # never -0.0

    @property
    def net(self) -> float:
        return round(self.gross - self.charges - self.sale_charges - self.interest, 2)

    @property
    def intraday(self) -> bool:
        """Charged and taxed as intraday: it never reached the account."""
        return self.product == "INTRADAY" or self.sold_day == self.day


def arrival(x: Lot) -> tuple[str, bool, str, int]:
    """Sorts lots as they came into the account, which gives them up in that order: a purchase on
    the day it settles, and the shares a bonus gave on the day they are listed, after what else
    came that day."""
    return x.settles_on, x.event_id is not None, x.day, x.ts


def take(
    lots: Iterable[Lot], qty: int, today: str, *, settled_only: bool = False
) -> list[tuple[Lot, int]]:
    """The open lots a sale of `qty` is filled from, and how many of each: those bought today,
    as a contract note nets them, then the first into the account. `settled_only` leaves out
    shares not in it yet (a trade-to-trade share); bonus shares not listed yet always wait."""
    pool = [x for x in lots if not x.locked(today) and (not settled_only or x.settles_on <= today)]
    pool.sort(key=lambda x: (x.day != today, arrival(x)))
    out, left = [], qty
    for x in pool:
        if left <= 0:
            break
        n = min(left, x.qty)
        out.append((x, n))
        left -= n
    if left > 0:
        raise ValueError(f"{qty} shares to sell, {qty - left} held")
    return out


def split(lot: Lot, qty: int, new_id: str) -> tuple[Lot, Lot | None]:
    """(`qty` shares of the lot, the rest), the charges, the margin and the loan shared between
    them."""
    if qty == lot.qty:
        return lot, None
    by = (qty, lot.qty - qty)
    charges, margin = share_out(lot.charges, by), share_out(lot.margin, by)
    borrowed, interest = share_out(lot.borrowed, by), share_out(lot.interest, by)
    part, rest = (
        replace(lot, qty=q, charges=c, margin=m, borrowed=b, interest=i)
        for q, c, m, b, i in zip(by, charges, margin, borrowed, interest, strict=True)
    )
    return replace(part, id=new_id), rest


def close(lot: Lot, *, sale_id: str, day: str, ts: int, price: float, reason: Reason) -> Lot:
    """The lot sold. Its margin stays on it, as what the sale frees."""
    return replace(lot, sale_id=sale_id, sold_day=day, sold_ts=ts, sold_price=price, reason=reason)
