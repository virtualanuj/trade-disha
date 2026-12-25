"""Why an order for shares cannot be placed, or its levels cannot stand (spec §8.12, §8.14 to
§8.16). Each check is a plain function of the order and the share, given what the book has looked
up for it, and returns the reason as the trader reads it, or None."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import date, time
from typing import TYPE_CHECKING

from tradedisha.core.engine.signal_common import round_to_tick
from tradedisha.trade.shares.auctions import CLOSING, closing_band, no_orders, not_this_kind
from tradedisha.trade.shares.lots import KEPT, Lot
from tradedisha.trade.shares.orders import Order, OrderRequest
from tradedisha.trade.shares.store import Levels

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import ShareQuote, ShareTerms
    from tradedisha.core.engine.share_sessions import Phase, ShareDay


def _dmy(day: str) -> str:
    return f"{date.fromisoformat(day):%d/%m/%Y}"


def _price(p: float) -> str:
    """₹1,099.9, as the refusals write a price."""
    return f"₹{p:,.2f}".rstrip("0").rstrip(".")


def rounded(target: float | None, stop: float | None, tick: float) -> Levels:
    """Typed levels on the exchange's price step."""
    return Levels(
        None if target is None else round_to_tick(target, tick),
        None if stop is None else round_to_tick(stop, tick),
    )


# -- the order ----------------------------------------------------------------------------


def when_refusal(
    r: OrderRequest,
    phase: Phase,
    day: ShareDay,
    now: int,
    *,
    replay: bool,
    live: Callable[[], bool],
) -> str | None:
    """An order at this moment. `live`: whether there are prices to trade it at."""
    if replay and r.product in KEPT:
        return "a replay's day is over: its shares can only be traded intraday"
    if phase == "overnight":
        return "a replay has no next day to place an order for" if replay else None
    on = day.order_day(now)
    refusal = no_orders(phase, day, on) or not_this_kind(phase, r.limit, day, on)
    if refusal is not None:
        return refusal
    return None if live() else "feed is not live"


def size_refusal(
    r: OrderRequest, terms: ShareTerms, q: ShareQuote | None, phase: Phase, *, band_pct: float
) -> str | None:
    """Its quantity and its limit. `band_pct` is how far from its reference price the closing
    auction takes orders."""
    if r.qty < 1:
        return "the quantity must be at least 1"
    if r.qty % terms.lot:
        return f"{terms.symbol} trades in multiples of {terms.lot:,}"
    if r.limit is None:
        return None
    whose = "today's"
    low, high = (q.lower_circuit, q.upper_circuit) if q else (None, None)
    if phase == "overnight":  # the limits of its day are not known yet
        low = high = None
    elif phase in CLOSING and q is not None:
        whose = "the closing auction's"
        low, high = closing_band(q, terms.tick, band_pct)
    if r.limit <= 0 or (low and r.limit < low) or (high and r.limit > high):
        band = f", {_price(low)} to {_price(high)}" if low and high else ""
        return f"{_price(r.limit)} is outside {whose} limits{band}"
    if abs(round_to_tick(r.limit, terms.tick) - r.limit) > 1e-6:
        return f"{terms.symbol}'s prices move in steps of {_price(terms.tick)}"
    return None


def product_refusal(r: OrderRequest, terms: ShareTerms, *, ended: time | None) -> str | None:
    """A share that cannot be bought this way. `ended`: when new intraday orders stopped today,
    if they have."""
    if r.product == "DELIVERY":
        return None
    if r.product == "MTF":
        if terms.mtf_pct is not None:
            return None
        return f"no margin funding in {terms.symbol}: {terms.no_mtf or 'not on the list'}"
    if terms.margin_pct is None:
        return f"no intraday in {terms.symbol}: {terms.no_intraday or 'not on the list'}"
    return None if ended is None else f"no new intraday order after {ended:%H:%M}"


def other_way_refusal(
    r: OrderRequest, symbol: str, waiting: Iterable[Order], *, short: bool
) -> str | None:
    """A share is held one way at a time, and an order that waits may still fill."""
    for o in waiting:
        if o.symbol == symbol and o.product == r.product and o.opens and o.short != short:
            what = "short sale" if o.short else "purchase"
            return f"withdraw the {what} of {symbol} waiting first"
    return None


def closing_refusal(
    terms: ShareTerms, held: Sequence[Lot], *, wanted: int, free: int, day: str, short: bool
) -> str | None:
    """A sale of what is held, or a purchase of what was sold short: `wanted` shares on `day`,
    with `free` of them on no other order."""
    qty = sum(x.qty for x in held)
    if not qty:
        return f"no {terms.symbol} is held"
    if wanted <= free:
        return None
    if short:
        return _bought_back_refusal(terms.symbol, qty, free)
    coming = [x for x in held if x.settles_on > day]
    if terms.delivery_only and coming:
        n = sum(x.qty for x in coming)
        return (
            f"{terms.symbol} is delivery only: {n:,} of the {qty:,} held settle on"
            f" {_dmy(coming[-1].settles_on)} and cannot be sold before"
        )
    locked = [x for x in held if x.locked(day)]
    why = f"only {qty:,} {terms.symbol} are held"
    if locked:
        n = sum(x.qty for x in locked)
        why = (
            f"of the {qty:,} {terms.symbol} held {n:,} are bonus shares, on sale from"
            f" {_dmy(locked[-1].settles_on)}"
        )
    elif free < qty:
        why = f"{qty - free:,} of the {qty:,} {terms.symbol} held are already on a sale"
    return why


def _bought_back_refusal(symbol: str, qty: int, free: int) -> str:
    """Why more shares cannot be bought back than the `free` of the `qty` sold short."""
    if free < qty:
        return f"{qty - free:,} of the {qty:,} {symbol} sold are already on a purchase"
    return f"only {qty:,} {symbol} were sold: buy those back first"


# -- its target and stop --------------------------------------------------------------------


def entry_levels_refusal(
    r: OrderRequest, terms: ShareTerms, q: ShareQuote | None, phase: Phase, *, short: bool
) -> str | None:
    """A target or a stop on the wrong side of the order's limit, or of the price it would
    get now, at which it would be sold again at once."""
    levels = rounded(r.target, r.stop, terms.tick)
    if q is None or levels == Levels():
        return None
    better = max if short else min
    at = last = q.iep or q.ltp
    if phase == "open":
        at = (q.bid if short else q.ask) or q.ltp
        last = better(at, q.ltp)
    if r.limit is None:
        return levels_refusal(levels, at, last, short=short)
    return levels_refusal(levels, r.limit, r.limit, short=short) or levels_refusal(
        levels, better(r.limit, at), better(r.limit, last), short=short
    )


def own_levels_refusal(order: Order, price: float) -> str | None:
    """Why an order gets nothing in an auction that came to `price`: past its own target or stop
    already, it would be closed again at once."""
    if not order.opens or order.filled:
        return None
    if order.limit is not None:
        price = max(order.limit, price) if order.short else min(order.limit, price)
    return levels_refusal(Levels(order.target, order.stop), price, price, short=order.short)


def levels_refusal(levels: Levels, closes_at: float, last: float, *, short: bool) -> str | None:
    """A target is where it earns, above the price, and a stop below; a short's the other way
    round."""
    way = -1 if short else 1
    gains, loses = ("below", "above") if short else ("above", "below")
    if levels.target is not None and way * (levels.target - closes_at) <= 0:
        return f"the target {_price(levels.target)} must be {gains} the price {_price(closes_at)}"
    if levels.stop is not None and way * (levels.stop - last) >= 0:
        return f"the stop {_price(levels.stop)} must be {loses} the price {_price(last)}"
    return None
