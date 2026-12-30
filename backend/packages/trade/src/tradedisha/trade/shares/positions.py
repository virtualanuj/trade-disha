"""What is held of a share in one product, as the page shows it (spec §30.1): its open lots added
up, then at the price it has now."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from tradedisha.trade.shares.lots import Lot, Product, arrival
from tradedisha.trade.shares.store import Levels

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import ShareQuote, ShareTerms


@dataclass(frozen=True)
class Position:
    """A share held in one product: its open lots added up, at the price it has now. The live
    figures are None until it has one. Of a `short` one, `average` and `cost` are what it was
    sold for, `value` and `close_price` what buying it back takes, and those that wait for the
    auction have no `value`: what it will cost is not known."""

    symbol: str
    key: str
    name: str
    product: Product
    qty: int
    settled: int  # in the account
    sellable: int  # less what is on a sale already, or cannot be sold yet
    average: float
    cost: float
    charges: float  # the purchases'
    margin: float  # held in the bank (intraday, or behind a loan)
    target: float | None
    stop: float | None
    lots: tuple[Lot, ...]  # as they came into the account: the order they are sold in
    ltp: float | None = None
    ltp_ts: int | None = None
    # what a sale gets now, the bid, or buying back takes, the ask; None: nobody is there
    close_price: float | None = None
    value: float | None = None
    gross: float | None = None
    net: float | None = None  # had it all been sold now
    day_gross: float | None = None  # since yesterday's close, or since bought today
    locked: int = 0  # bonus shares, not on sale yet
    paused: str | None = None  # why nothing is sold: a company event is suspected
    short: bool = False
    borrowed: float = 0.0  # the broker's part of the cost (spec §30.4)
    interest: float = 0.0  # what borrowing it has cost so far
    call_due: str | None = None  # sold on this day unless more margin is put in, ISO
    call_short: float | None = 0.0  # what is missing at the price now; None: it has none


def closes_at(q: ShareQuote, short: bool) -> float:
    """What a share held sells at now, or what one sold short is bought back at."""
    return (q.ask if short else q.bid) or q.ltp


def held_position(
    symbol: str,
    product: Product,
    lots: Sequence[Lot],
    *,
    terms: ShareTerms | None,
    levels: Levels,
    today: str,
    sellable: int,
    paused: str | None,
) -> Position:
    """The lots added up, with no price yet."""
    qty = sum(x.qty for x in lots)
    cost = round(sum(x.cost for x in lots), 2)
    return Position(
        symbol=symbol,
        key=terms.key if terms else lots[0].key,
        name=terms.name if terms else symbol,
        product=product,
        qty=qty,
        settled=sum(x.qty for x in lots if x.settles_on <= today and not x.short),
        sellable=sellable,
        average=round(cost / qty, 2),
        cost=cost,
        charges=round(sum(x.charges for x in lots), 2),
        margin=round(sum(x.margin for x in lots), 2),
        target=levels.target,
        stop=levels.stop,
        lots=tuple(sorted(lots, key=arrival)),
        locked=sum(x.qty for x in lots if x.locked(today)),
        paused=paused,
        short=lots[0].short,
        borrowed=round(sum(x.borrowed for x in lots), 2),
        interest=round(sum(x.interest for x in lots), 2),
        call_due=min((x.call_due for x in lots if x.call_due), default=None),
    )


def priced(
    pos: Position,
    q: ShareQuote,
    *,
    at: float,
    trading: bool,
    selling: float,
    yesterday: float | None,
    today: str,
) -> Position:
    """The position at a quote: closed at the price `at`, for charges of `selling`. `yesterday`
    is the close its change today is counted from."""
    value = round(at * pos.qty, 2)
    way = -1 if pos.short else 1
    gross = round(way * (value - pos.cost), 2) + 0.0  # never -0.0
    since = [(x.price if x.day == today else yesterday or x.price, x.qty) for x in pos.lots]
    return replace(
        pos,
        ltp=q.ltp,
        ltp_ts=q.ts,
        close_price=(q.ask if pos.short else q.bid) if trading else q.ltp,
        value=value,
        gross=gross,
        net=round(gross - pos.charges - selling - pos.interest, 2),
        day_gross=round(way * sum((at - was) * n for was, n in since), 2) + 0.0,
    )
