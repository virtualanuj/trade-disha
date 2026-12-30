"""What a company event does to the shares held (spec §30.2). Pure sums.

Who holds a share on the evening before the ex-date is entitled, a share sold on the ex-date
or later included. A split or a bonus changes how many shares there are and what each cost, never
what they cost together.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from datetime import date

from tradedisha.trade.shares.lots import KEPT, Lot, split


def entitled(lots: Iterable[Lot], ex_day: str) -> list[Lot]:
    """The lots kept from day to day that were held on the evening before `ex_day`."""
    return [
        x
        for x in lots
        if x.product in KEPT and x.day < ex_day and (x.sold_day is None or x.sold_day >= ex_day)
    ]


def rescale(
    lots: Sequence[Lot],
    gives: int,
    per: int,
    *,
    new_id: Callable[[], str],
    event_id: int | None = None,
    unlocks_on: str | None = None,
) -> tuple[list[Lot], float]:
    """(the lots with `gives` shares for every `per`, the fraction of a share left over).

    A bonus (`event_id`) keeps the shares held as they are and adds its own beside them, which
    can be sold from `unlocks_on`. The cost is spread over both; the purchase's charges, and what
    a tax return counts as the cost (spec §30.8), stay with the shares that were bought. Of a lot
    sold before the event was known, the shares it still has coming are a lot of their own, held,
    and paid for: the sale repaid any loan on them.
    """
    out: list[Lot] = []
    held = given = 0
    for x in lots:
        held += x.qty
        qty = held * gives // per - given
        given += qty
        taxed = None if x.tax_price is None else x.tax_cost / qty
        grown = replace(x, qty=qty, price=x.cost / qty, tax_price=taxed)
        more = qty - x.qty
        if more == 0 or (event_id is None and x.sale_id is None):
            out.append(grown)
            continue
        extra, own = split(grown, more, new_id())
        if own is None:
            raise ValueError(f"{gives} for {per} leaves nothing of a lot")
        if x.sale_id is not None:
            own = replace(own, margin=x.margin, borrowed=x.borrowed, interest=x.interest)
            extra = replace(extra, product="DELIVERY", margin=0.0, borrowed=0.0, interest=0.0)
        extra = replace(
            extra,
            sale_id=None,
            sold_day=None,
            sold_ts=None,
            sold_price=None,
            sale_charges=0.0,
            reason=None,
        )
        if event_id is not None and unlocks_on is not None:
            own = replace(own, charges=x.charges, tax_price=x.tax_cost / x.qty)
            extra = replace(
                extra, event_id=event_id, settles_on=unlocks_on, charges=0.0, tax_price=0.0
            )
        out += [own, extra]
    return out, (held * gives % per) / per


def as_they_were(lots: Sequence[Lot], since: Iterable[tuple[str, int, int]]) -> int:
    """How many shares the lots were before the splits and bonuses `since`: (ex-date, gives, per),
    the last first. A lot sold before one of them was not changed by it."""
    qty, rest = 0, list(lots)
    for ex_day, gives, per in since:
        changed = entitled(rest, ex_day)
        rest = [x for x in rest if x not in changed]
        after = qty + sum(x.qty for x in changed)
        qty = -(-after * per // gives)  # up: a part of a share was paid in cash
    return qty + sum(x.qty for x in rest)


def restate(lots: Sequence[Lot], qty: int, average: float) -> list[Lot]:
    """The lots as the trader says they are: `qty` shares at `average`, shared over them as they
    were. One left with nothing goes. What a tax return counts moves as the price does, so bonus
    shares still cost nothing."""
    total, held, given = sum(x.qty for x in lots), 0, 0
    out = []
    for x in lots:
        held += x.qty
        n = held * qty // total - given
        given += n
        if n:
            taxed = x.tax_price * average / x.price if x.tax_price else None
            if x.event_id is not None:
                taxed = 0.0
            out.append(replace(x, qty=n, price=average, tax_price=taxed))
    return out


def dividend_tax(before: float, taxed: float, gross: float, *, pct: float, above: float) -> float:
    """What is held back from a dividend. Once a company has paid more than `above` in a tax
    year, all it paid in the year is taxed: `before` it had paid, `taxed` of it held back."""
    total = before + gross
    if total <= above:
        return 0.0
    return max(round(total * pct / 100 - taxed, 2), 0.0)


def year_start(day: str) -> str:
    """The first day of the tax year a day is in, ISO."""
    d = date.fromisoformat(day)
    return date(d.year if d.month > 3 else d.year - 1, 4, 1).isoformat()
