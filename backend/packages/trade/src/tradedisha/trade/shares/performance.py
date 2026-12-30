"""How the shares kept from day to day have done (spec §30.7). Pure.

Each evening is one `PortfolioDay`: what the shares held are worth at the close, and the money
that went into shares and came out of them that day. The return chains the days, each measured
on what was at work in it, so putting money in or taking it out is not read as a gain or a
loss. Intraday shares and short sales are not part of it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tradedisha.trade.shares.lots import KEPT, Lot

if TYPE_CHECKING:
    from tradedisha.trade.shares.store import ShareEvent


@dataclass(frozen=True)
class PortfolioDay:
    """One evening of the shares kept from day to day."""

    day: str  # ISO
    worth: float  # those held at the close, at its price
    cost: float  # what they were bought for, before charges
    borrowed: float  # the broker's part of that (spec §30.4)
    bought: float  # what the day's purchases cost, charges included, and corrections
    sold: float  # what the day's sales brought, after charges, and corrections
    dividends: float  # the money of the company events counted that day, before tax
    realised: float  # the net profit of the lots sold that day, and of corrections
    benchmark: float | None  # the index's close; None: not known


@dataclass(frozen=True)
class Point:
    """A day on the two lines: what was made from the start to its close, in per cent."""

    day: str
    worth: float
    pct: float
    benchmark_pct: float | None


@dataclass(frozen=True)
class Performance:
    points: list[Point]
    worth: float  # at the last close
    cost: float
    borrowed: float
    put_in: float  # bought less sold over the days
    realised: float
    unrealised: float  # the last worth less its cost, before the charges of selling
    dividends: float
    pct: float
    benchmark_pct: float | None
    largest_fall_pct: float  # from a highest point to the lowest after it, 0 to 100


def _kept(x: Lot) -> bool:
    return x.product in KEPT and not x.short


def held_on(lots: Iterable[Lot], day: str) -> list[Lot]:
    """The kept lots, open or sold since, that were held at the close of `day`."""
    return [
        x for x in lots if _kept(x) and x.day <= day and (x.sold_day is None or x.sold_day > day)
    ]


def day_of(
    lots: Iterable[Lot],
    day: str,
    close: Callable[[Lot], float | None],
    *,
    events: Sequence[ShareEvent] = (),
    benchmark: float | None = None,
) -> PortfolioDay | None:
    """The evening of `day` from every lot there is, open and sold. `close` gives a lot's
    closing price of that day, in the shares the lot counts now. None: one is not known.
    `events` are those whose money this evening counts. A correction's is not a dividend: cash
    it cost, or brought, was put into shares or taken out of them."""
    kept = [x for x in lots if _kept(x)]
    worth = 0.0
    held = held_on(kept, day)
    for x in held:
        price = close(x)
        if price is None:
            return None
        worth += price * x.qty
    bought = [x for x in kept if x.day == day and not x.by_hand]
    sold = [x for x in kept if x.sold_day == day]
    paid = [e for e in events if e.kind != "HAND"]
    by_hand = [e for e in events if e.kind == "HAND"]
    put_in = sum(x.cost + x.charges for x in bought)
    put_in += sum(e.bought + max(-e.gross, 0.0) for e in by_hand)
    taken_out = sum(x.proceeds - x.sale_charges for x in sold)
    taken_out += sum(max(e.gross, 0.0) for e in by_hand)
    return PortfolioDay(
        day=day,
        worth=round(worth, 2),
        cost=round(sum(x.cost for x in held), 2),
        borrowed=round(sum(x.borrowed for x in held), 2),
        bought=round(put_in, 2),
        sold=round(taken_out, 2),
        dividends=round(sum(e.gross for e in paid), 2),
        realised=round(sum(x.net for x in sold) + sum(e.net for e in by_hand), 2),
        benchmark=benchmark,
    )


def _growth(day: PortfolioDay, before: float) -> float:
    """What a rupee at work that day became: the purchases count from its start, the sales and
    the dividends to its end. Nothing at work: it stays a rupee."""
    at_work = before + day.bought
    if at_work <= 0:
        return 1.0
    return max((day.worth + day.sold + day.dividends) / at_work, 0.0)


def performance(days: Sequence[PortfolioDay], before: PortfolioDay | None = None) -> Performance:
    """The days' return, the index's over the same days, and the largest fall. `before` is
    the evening the first day is measured from; without it the first day is where the lines
    start, at nothing made: what was held before it is not known."""
    points: list[Point] = []
    grown, highest, fall = 1.0, 1.0, 0.0
    worth = before.worth if before else None
    base = before.benchmark if before else None
    index: float | None = base
    for d in days:
        if worth is not None:
            grown *= _growth(d, worth)
        worth = d.worth
        highest = max(highest, grown)
        fall = max(fall, 1 - grown / highest)
        index = d.benchmark if d.benchmark is not None else index
        base = base if base is not None else index
        points.append(
            Point(
                day=d.day,
                worth=d.worth,
                pct=100 * (grown - 1),
                benchmark_pct=None if index is None or not base else 100 * (index / base - 1),
            )
        )
    last = days[-1] if days else None
    return Performance(
        points=points,
        worth=last.worth if last else 0.0,
        cost=last.cost if last else 0.0,
        borrowed=last.borrowed if last else 0.0,
        put_in=round(sum(d.bought - d.sold for d in days), 2),
        realised=round(sum(d.realised for d in days), 2),
        unrealised=round(last.worth - last.cost, 2) if last else 0.0,
        dividends=round(sum(d.dividends for d in days), 2),
        pct=points[-1].pct if points else 0.0,
        benchmark_pct=points[-1].benchmark_pct if points else None,
        largest_fall_pct=100 * fall,
    )
