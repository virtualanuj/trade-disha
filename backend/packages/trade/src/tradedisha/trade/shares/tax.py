"""What a tax year's sales of shares come to, as a return asks for them (spec §30.8). Pure.

Every lot sold in the year is one row, in one of three groups: intraday (bought and sold the
same day, or sold first: income of a business), short-term (held twelve months or less) and
long-term. The figures are the ones a return is filled in from; no tax is worked out.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from tradedisha.trade.shares.actions import year_start
from tradedisha.trade.shares.lots import Lot
from tradedisha.trade.shares.store import ShareEvent

Group = Literal["INTRADAY", "SHORT_TERM", "LONG_TERM"]
GROUPS: tuple[Group, ...] = ("INTRADAY", "SHORT_TERM", "LONG_TERM")


@dataclass(frozen=True)
class TaxRow:
    """One lot sold. Of a short sale `bought` and `cost` are still the purchase's, which came
    after."""

    group: Group
    symbol: str
    qty: int
    bought: str  # the day the holding counts from, ISO
    sold: str
    days: int  # from the one to the other
    cost: float
    proceeds: float
    charges: float  # those a return takes off: all but the transaction tax
    transaction_tax: float  # not taken off
    interest: float  # on borrowed money (spec §30.4); not taken off
    gain: float  # the proceeds less the cost and those charges
    bonus: bool  # shares a bonus gave: they cost nothing
    short: bool  # sold first


@dataclass(frozen=True)
class GroupTotal:
    group: Group
    sales: int
    cost: float
    proceeds: float
    charges: float
    transaction_tax: float
    interest: float
    gain: float


@dataclass(frozen=True)
class Dividend:
    symbol: str
    label: str
    ex_day: str
    paid: str  # the day the money arrives, else the ex-date
    qty: int
    gross: float
    tax: float  # held back
    net: float


@dataclass(frozen=True)
class Other:
    """Money or a change of cost with no sale behind it: cash for a part of a share, or a
    holding put right by hand."""

    symbol: str
    kind: str
    day: str
    note: str
    amount: float


@dataclass(frozen=True)
class TaxReport:
    year: int  # the year its April is in
    first: str  # ISO
    last: str
    rows: list[TaxRow]  # by group, then by the day sold
    totals: list[GroupTotal]  # one a group, in `GROUPS`' order
    dividends: list[Dividend]
    dividend_gross: float
    dividend_tax: float
    others: list[Other]


def year_of(day: str) -> int:
    """The tax year a day is in, by the year of its April."""
    return int(year_start(day)[:4])


def held_from(x: Lot) -> str:
    """The day a lot's holding counts from: its purchase, or for the shares a bonus gave the
    day they were allotted."""
    return x.settles_on if x.event_id is not None else x.day


def long_term(bought: str, sold: str) -> bool:
    """Held for more than twelve months: sold after the same date a year on."""
    b = date.fromisoformat(bought)
    try:
        year_on = b.replace(year=b.year + 1)
    except ValueError:  # the 29th of February
        year_on = date(b.year + 1, 2, 28)
    return date.fromisoformat(sold) > year_on


def group_of(x: Lot) -> Group:
    """A sold lot's group. Intraday: it never reached the account, was sold first, or was
    bought in by the exchange."""
    if x.intraday or x.short or x.product == "AUCTION":
        return "INTRADAY"
    return "LONG_TERM" if long_term(held_from(x), x.sold_day or x.day) else "SHORT_TERM"


def _row(x: Lot, transaction_tax: float) -> TaxRow:
    charged = round(x.charges + x.sale_charges, 2)
    tax = round(min(max(transaction_tax, 0.0), charged), 2)
    allowed = round(charged - tax, 2)
    bought, sold = held_from(x), x.sold_day or x.day
    # of a short sale the lot's own price is the sale's, and its `sold_` the purchase's
    cost, proceeds = (x.proceeds, x.cost) if x.short else (x.tax_cost, x.proceeds)
    return TaxRow(
        group=group_of(x),
        symbol=x.symbol,
        qty=x.qty,
        bought=x.sold_day or x.day if x.short else bought,
        sold=x.day if x.short else sold,
        days=0 if x.short else (date.fromisoformat(sold) - date.fromisoformat(bought)).days,
        cost=cost,
        proceeds=proceeds,
        charges=allowed,
        transaction_tax=tax,
        interest=round(x.interest, 2),
        gain=round(proceeds - cost - allowed, 2),
        bonus=x.event_id is not None,
        short=x.short,
    )


def _total(group: Group, rows: list[TaxRow]) -> GroupTotal:
    mine = [r for r in rows if r.group == group]
    return GroupTotal(
        group=group,
        sales=len(mine),
        cost=round(sum(r.cost for r in mine), 2),
        proceeds=round(sum(r.proceeds for r in mine), 2),
        charges=round(sum(r.charges for r in mine), 2),
        transaction_tax=round(sum(r.transaction_tax for r in mine), 2),
        interest=round(sum(r.interest for r in mine), 2),
        gain=round(sum(r.gain for r in mine), 2),
    )


def tax_report(
    lots: Iterable[Lot],
    events: Iterable[ShareEvent],
    first: str,
    transaction_tax: Callable[[Lot], float],
) -> TaxReport:
    """The year that begins on `first` (an April the 1st, ISO): the lots sold in it, the
    dividends paid in it, and what else the company events brought. `transaction_tax` gives
    what of a lot's charges, both ways, was that tax."""
    year = int(first[:4])
    last = date(year + 1, 3, 31).isoformat()

    def within(day: str | None) -> bool:
        return day is not None and first <= day <= last

    sold = [x for x in lots if x.sale_id is not None and within(x.sold_day)]
    rows = [_row(x, transaction_tax(x)) for x in sold]
    rows.sort(key=lambda r: (GROUPS.index(r.group), r.sold, r.symbol, r.bought))
    done = [e for e in events if e.state == "applied"]
    dividends = [
        Dividend(
            symbol=e.symbol,
            label=e.label,
            ex_day=e.ex_day,
            paid=e.pays_on or e.ex_day,
            qty=e.qty,
            gross=e.gross,
            tax=e.tax,
            net=round(e.gross - e.tax, 2),
        )
        for e in done
        if e.kind == "DIVIDEND" and within(e.pays_on or e.ex_day)
    ]
    dividends.sort(key=lambda d: (d.paid, d.symbol))
    others = [
        Other(
            e.symbol, e.kind, e.pays_on or e.ex_day, e.note or e.label, round(e.gross + e.cost, 2)
        )
        for e in done
        if e.kind != "DIVIDEND" and (e.gross or e.cost) and within(e.pays_on or e.ex_day)
    ]
    others.sort(key=lambda o: (o.day, o.symbol))
    return TaxReport(
        year=year,
        first=first,
        last=last,
        rows=rows,
        totals=[_total(g, rows) for g in GROUPS],
        dividends=dividends,
        dividend_gross=round(sum(d.gross for d in dividends), 2),
        dividend_tax=round(sum(d.tax for d in dividends), 2),
        others=others,
    )


def tax_years(lots: Iterable[Lot], events: Iterable[ShareEvent], today: str) -> list[int]:
    """The tax years there is anything for, the latest first: from the first sale or event's
    to today's."""
    days = [x.sold_day for x in lots if x.sold_day is not None]
    days += [e.pays_on or e.ex_day for e in events if e.state == "applied"]
    now = year_of(today)
    return list(range(now, min([year_of(d) for d in days] + [now]) - 1, -1))
