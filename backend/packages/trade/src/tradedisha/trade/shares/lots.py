"""The shares a trader holds, purchase by purchase (spec §8.12). Pure.

Each purchase is a lot at its price. A sale takes whole lots or splits one, so the profit, the
tax and the date a share was bought are always known. Holdings and positions are the open lots
added up; they are never stored.

Intraday, shares may be sold first and bought after (spec §8.14). Such a lot is `short`: the sale
opens it and the purchase closes it, so what is said of buying and selling here is the other way
round.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from tradedisha.trade.shares.charges import share_out

# DELIVERY: paid in full and kept as long as wanted. INTRADAY: bought on a margin, and sold
# the same day, or the other way round
Traded = Literal["DELIVERY", "INTRADAY"]  # what an order can ask for
# AUCTION: sold intraday and not bought back; the exchange buys them in
Product = Literal["DELIVERY", "INTRADAY", "AUCTION"]
# why shares were sold: by the trader, at the target or the stop, by the app at the square-off
# time, or by the exchange, in the auction
Reason = Literal["hand", "target", "stop", "square_off", "auction"]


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
    margin: float = 0.0  # held in the bank while an intraday lot is open
    sale_id: str | None = None  # the order that sold it
    sold_day: str | None = None
    sold_ts: int | None = None
    sold_price: float | None = None
    sale_charges: float = 0.0
    reason: Reason | None = None
    event_id: int | None = None  # the bonus that gave them (spec §8.13)
    short: bool = False

    def locked(self, today: str) -> bool:
        """Bonus shares are listed, and can be sold, only from the day they settle."""
        return self.event_id is not None and self.settles_on > today

    @property
    def cost(self) -> float:
        return round(self.price * self.qty, 2)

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
        return round(self.gross - self.charges - self.sale_charges, 2)

    @property
    def intraday(self) -> bool:
        """Charged and taxed as intraday: it never reached the account."""
        return self.product == "INTRADAY" or self.sold_day == self.day


def take(
    lots: Iterable[Lot], qty: int, today: str, *, settled_only: bool = False
) -> list[tuple[Lot, int]]:
    """The open lots a sale of `qty` is filled from, and how many of each: those bought today,
    as a contract note nets them, then the first bought. `settled_only` leaves out shares not
    in the account yet (a trade-to-trade share); bonus shares not listed yet always wait."""
    pool = [x for x in lots if not x.locked(today) and (not settled_only or x.settles_on <= today)]
    pool.sort(key=lambda x: (x.day != today, x.day, x.ts))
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
    """(`qty` shares of the lot, the rest), the charges and margin shared between them."""
    if qty == lot.qty:
        return lot, None
    by = (qty, lot.qty - qty)
    charges, margin = share_out(lot.charges, by), share_out(lot.margin, by)
    part = replace(lot, id=new_id, qty=by[0], charges=charges[0], margin=margin[0])
    return part, replace(lot, qty=by[1], charges=charges[1], margin=margin[1])


def close(lot: Lot, *, sale_id: str, day: str, ts: int, price: float, reason: Reason) -> Lot:
    """The lot sold. Its margin stays on it, as what the sale frees."""
    return replace(lot, sale_id=sale_id, sold_day=day, sold_ts=ts, sold_price=price, reason=reason)
