"""The tax report's rows and totals (spec §30.8). Worked out by hand."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tradedisha.trade.shares.actions import rescale
from tradedisha.trade.shares.lots import Lot, Product, close
from tradedisha.trade.shares.store import ShareEvent, ShareEventKind, ShareEventState
from tradedisha.trade.shares.tax import (
    group_of,
    held_from,
    long_term,
    tax_report,
    tax_years,
    year_of,
)


def lot(
    ident: str,
    bought: str,
    sold: str | None,
    *,
    qty: int = 10,
    price: float = 100.0,
    sold_at: float = 120.0,
    product: Product = "DELIVERY",
    symbol: str = "RELIANCE",
) -> Lot:
    x = Lot(
        id=ident,
        symbol=symbol,
        key="NSE_EQ|INE1",
        product=product,
        order_id=f"o-{ident}",
        day=bought,
        settles_on=bought,
        ts=0,
        qty=qty,
        price=price,
        charges=6.0,
    )
    if sold is None:
        return x
    done = close(x, sale_id=f"s-{ident}", day=sold, ts=1, price=sold_at, reason="hand")
    return replace(done, sale_charges=9.0)


def event(  # noqa: PLR0913
    kind: ShareEventKind,
    ex_day: str,
    *,
    gross: float = 0.0,
    tax: float = 0.0,
    cost: float = 0.0,
    qty: int = 0,
    pays_on: str | None = None,
    label: str = "Final",
    note: str = "",
    state: ShareEventState = "applied",
) -> ShareEvent:
    return ShareEvent(
        "RELIANCE",
        kind,
        ex_day,
        label,
        note,
        state,
        0,
        qty=qty,
        gross=gross,
        tax=tax,
        cost=cost,
        pays_on=pays_on,
    )


@pytest.mark.parametrize(
    ("bought", "sold", "want"),
    [
        ("2025-06-10", "2026-06-10", False),  # twelve months to the day: not more than twelve
        ("2025-06-10", "2026-06-11", True),
        ("2024-02-29", "2025-02-28", False),
        ("2024-02-29", "2025-03-01", True),
        ("2026-06-10", "2026-06-10", False),
    ],
)
def test_long_term_is_more_than_twelve_months(bought: str, sold: str, want: bool) -> None:
    assert long_term(bought, sold) is want


def test_each_sale_is_intraday_short_term_or_long_term() -> None:
    assert group_of(lot("a", "2026-06-10", "2026-06-10")) == "INTRADAY"  # the same day
    assert group_of(lot("b", "2026-06-10", "2026-06-11", product="INTRADAY")) == "INTRADAY"
    short = replace(lot("c", "2026-06-10", "2026-06-10", product="INTRADAY"), short=True)
    assert group_of(short) == "INTRADAY"
    assert group_of(lot("d", "2026-06-10", "2026-06-12", product="AUCTION")) == "INTRADAY"
    assert group_of(lot("e", "2026-06-10", "2026-12-10")) == "SHORT_TERM"
    assert group_of(lot("f", "2025-06-10", "2026-06-11", product="MTF")) == "LONG_TERM"


def test_bonus_shares_cost_nothing_and_are_held_from_their_allotment() -> None:
    """Ten at 1,000 with one more for each, all sold at 600: the ten carry the whole purchase and
    are long-term, the ten given cost nothing and are short-term."""
    bought = lot("g", "2025-01-10", None, price=1_000.0)
    lots, _ = rescale([bought], 2, 1, new_id=lambda: "b", event_id=7, unlocks_on="2026-01-20")
    sale = [close(x, sale_id="s", day="2026-06-11", ts=1, price=600.0, reason="hand") for x in lots]
    assert [held_from(x) for x in sale] == ["2025-01-10", "2026-01-20"]

    report = tax_report(sale, [], "2026-04-01", lambda _: 0.0)

    given, own = report.rows
    assert (given.group, given.bonus, given.bought) == ("SHORT_TERM", True, "2026-01-20")
    assert (given.cost, given.charges, given.gain) == (0.0, 0.0, 6_000.0)
    assert (own.group, own.bonus, own.bought) == ("LONG_TERM", False, "2025-01-10")
    assert (own.cost, own.charges, own.gain) == (10_000.0, 6.0, -4_006.0)
    assert [(t.group, t.cost) for t in report.totals[1:]] == [
        ("SHORT_TERM", 0.0),
        ("LONG_TERM", 10_000.0),
    ]


def test_the_tax_year_runs_from_april() -> None:
    assert year_of("2026-03-31") == 2025
    assert year_of("2026-04-01") == 2026
    lots = [lot("a", "2024-01-01", "2024-05-05"), lot("b", "2026-01-01", None)]
    events = [event("DIVIDEND", "2023-03-30", pays_on="2023-04-03")]
    assert tax_years(lots, events, "2026-12-30") == [2026, 2025, 2024, 2023]
    assert tax_years([], [], "2026-02-01") == [2025]


LOTS = [
    lot("in", "2026-06-10", "2026-06-10", sold_at=101.0),
    lot("st", "2026-05-10", "2026-12-10"),
    lot("lt", "2024-05-10", "2026-12-10", sold_at=150.0),
    lot("before", "2025-05-10", "2026-03-31"),  # the year before
    lot("after", "2026-05-10", "2027-04-01"),  # the year after
    lot("open", "2026-05-10", None),
]


def test_a_row_takes_the_charges_off_and_shows_the_transaction_tax_apart() -> None:
    report = tax_report(LOTS, [], "2026-04-01", lambda _: 2.5)
    assert [r.group for r in report.rows] == ["INTRADAY", "SHORT_TERM", "LONG_TERM"]
    st = report.rows[1]
    assert (st.symbol, st.qty, st.bought, st.sold) == ("RELIANCE", 10, "2026-05-10", "2026-12-10")
    assert (st.cost, st.proceeds) == (1_000.0, 1_200.0)
    assert st.transaction_tax == 2.5
    assert st.charges == 12.5  # 6 and 9, less the transaction tax
    assert st.gain == 187.5  # 200 less the charges allowed
    assert st.days == 214


def test_each_group_has_its_totals() -> None:
    report = tax_report(LOTS, [], "2026-04-01", lambda _: 2.5)
    by = {t.group: t for t in report.totals}
    assert list(by) == ["INTRADAY", "SHORT_TERM", "LONG_TERM"]
    assert (by["INTRADAY"].sales, by["INTRADAY"].gain) == (1, -2.5)  # 10 made, 12.5 charged
    assert (by["LONG_TERM"].proceeds, by["LONG_TERM"].gain) == (1_500.0, 487.5)
    assert by["SHORT_TERM"].transaction_tax == 2.5
    none = tax_report([], [], "2026-04-01", lambda _: 0.0)
    assert [(t.group, t.sales, t.gain) for t in none.totals] == [
        ("INTRADAY", 0, 0.0),
        ("SHORT_TERM", 0, 0.0),
        ("LONG_TERM", 0, 0.0),
    ]


def test_a_short_sale_gains_when_it_is_bought_back_lower() -> None:
    short = replace(
        lot("s", "2026-06-10", "2026-06-10", price=100.0, sold_at=95.0, product="INTRADAY"),
        short=True,
    )
    [row] = tax_report([short], [], "2026-04-01", lambda _: 1.0).rows
    assert (row.short, row.gain) == (True, 50.0 - 14.0)
    assert (row.cost, row.proceeds) == (950.0, 1_000.0)  # bought back for, sold for


def test_interest_on_borrowed_money_is_shown_and_not_taken_off() -> None:
    funded = replace(lot("m", "2026-05-10", "2026-12-10", product="MTF"), interest=40.0)
    report = tax_report([funded], [], "2026-04-01", lambda _: 0.0)
    assert (report.rows[0].interest, report.rows[0].gain) == (40.0, 185.0)
    assert report.totals[1].interest == 40.0


def test_the_transaction_tax_is_never_more_than_the_charges() -> None:
    [row] = tax_report(LOTS[1:2], [], "2026-04-01", lambda _: 99.0).rows
    assert (row.transaction_tax, row.charges) == (15.0, 0.0)


def test_dividends_are_of_the_year_they_are_paid_in_with_the_tax_held_back() -> None:
    events = [
        event("DIVIDEND", "2026-03-27", gross=500.0, tax=50.0, pays_on="2026-04-02", qty=100),
        event("DIVIDEND", "2026-08-01", gross=200.0, label="Interim", qty=100),  # no day yet
        event("DIVIDEND", "2027-03-30", gross=900.0, pays_on="2027-04-05"),  # the year after
        event("DIVIDEND", "2026-09-01", gross=70.0, state="coming"),  # not done
        event("SPLIT", "2026-10-01", gross=12.5, pays_on="2026-10-05"),  # cash for a part
        event("HAND", "2026-11-01", cost=-300.0, note="put right"),
    ]
    report = tax_report([], events, "2026-04-01", lambda _: 0.0)
    assert [(d.paid, d.gross, d.tax, d.net) for d in report.dividends] == [
        ("2026-04-02", 500.0, 50.0, 450.0),
        ("2026-08-01", 200.0, 0.0, 200.0),
    ]
    assert (report.dividend_gross, report.dividend_tax) == (700.0, 50.0)
    assert [(o.kind, o.day, o.amount) for o in report.others] == [
        ("SPLIT", "2026-10-05", 12.5),
        ("HAND", "2026-11-01", -300.0),
    ]
