"""A day of the portfolio and the return over several (spec §30.7). Worked out by hand."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.shares.lots import Lot, Product, close
from tradedisha.trade.shares.performance import PortfolioDay, day_of, held_on, performance
from tradedisha.trade.shares.store import ShareEvent, ShareEventKind

D1, D2, D3, D4 = "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"
A, B = "NSE_EQ|A", "NSE_EQ|B"


def lot(
    ident: str,
    day: str,
    qty: int,
    price: float,
    *,
    key: str = A,
    product: Product = "DELIVERY",
    charges: float = 0.0,
    borrowed: float = 0.0,
) -> Lot:
    return Lot(
        id=ident,
        symbol=key[-1],
        key=key,
        product=product,
        order_id=f"o-{ident}",
        day=day,
        settles_on=day,
        ts=0,
        qty=qty,
        price=price,
        charges=charges,
        borrowed=borrowed,
    )


def sold(x: Lot, day: str, price: float, charges: float) -> Lot:
    done = close(x, sale_id="s", day=day, ts=1, price=price, reason="hand")
    return replace(done, sale_charges=charges)


def event(
    kind: ShareEventKind,
    *,
    gross: float = 0.0,
    tax: float = 0.0,
    cost: float = 0.0,
    bought: float = 0.0,
) -> ShareEvent:
    return ShareEvent(
        symbol="A",
        kind=kind,
        ex_day=D2,
        label="",
        note="",
        state="applied",
        seen_ts=0,
        gross=gross,
        tax=tax,
        cost=cost,
        bought=bought,
    )


KEPT = lot("a", D1, 10, 100.0, charges=10.0)
FUNDED = lot("b", D2, 5, 200.0, key=B, product="MTF", charges=5.0, borrowed=600.0)
GONE = sold(lot("d", D1, 4, 100.0, charges=4.0), D2, 110.0, 3.0)
INTRADAY = lot("c", D2, 7, 50.0, product="INTRADAY")
SHORT = replace(lot("e", D2, 3, 50.0, product="INTRADAY"), short=True)
LOTS = [KEPT, FUNDED, GONE, INTRADAY, SHORT]
CLOSES = {A: 120.0, B: 190.0}


def test_what_is_held_on_a_day_is_what_was_bought_by_then_and_sold_after() -> None:
    assert [x.id for x in held_on(LOTS, D1)] == ["a", "d"]
    assert [x.id for x in held_on(LOTS, D2)] == ["a", "b"]  # sold that day: not held at its close
    assert held_on(LOTS, "2026-12-11") == []


def test_a_day_is_the_kept_shares_at_the_close_and_the_money_in_and_out() -> None:
    paid = [event("DIVIDEND", gross=10.0, tax=1.0), event("BONUS", gross=2.5)]
    day = day_of(LOTS, D2, lambda x: CLOSES.get(x.key), events=paid, benchmark=25_000.0)
    assert day == PortfolioDay(
        day=D2,
        worth=10 * 120.0 + 5 * 190.0,
        cost=1_000.0 + 1_000.0,
        borrowed=600.0,
        bought=1_005.0,  # the funded five, with their charges
        sold=437.0,  # four at 110, less the sale's charges
        dividends=12.5,  # before tax
        realised=33.0,  # 40 made, less 4 and 3
        benchmark=25_000.0,
    )
    first = day_of(LOTS, D1, lambda x: CLOSES.get(x.key))
    assert first is not None
    assert (first.worth, first.bought, first.sold, first.realised) == (14 * 120.0, 1_414.0, 0, 0)


def test_a_corrections_money_is_a_purchases_or_a_sales() -> None:
    """One brought 300 and took 280 off the cost; one was paid 50, on shares bought that day for
    1,005 that now count as held since the day before."""
    by_hand = [
        event("HAND", gross=300.0, cost=-280.0),
        event("HAND", gross=-50.0, cost=45.0, bought=1_005.0),
    ]
    since = replace(FUNDED, product="DELIVERY", borrowed=0.0, day=D1, order_id="event-2")
    day = day_of([KEPT, since, GONE], D2, lambda x: CLOSES.get(x.key), events=by_hand)
    assert day is not None
    assert (day.bought, day.sold) == (1_055.0, 437.0 + 300.0)
    assert (day.realised, day.dividends) == (33.0 + 20.0 - 5.0, 0.0)
    before = day_of([KEPT, since, GONE], D1, lambda x: CLOSES.get(x.key))
    assert before is not None
    assert before.bought == 1_414.0  # not what came by hand, which no order bought


def test_a_day_with_a_closing_price_missing_is_not_worked_out() -> None:
    assert day_of(LOTS, D2, lambda x: CLOSES.get(x.key) if x.key == A else None) is None
    # nothing held: nothing to price
    nothing = day_of([GONE], D2, lambda _: None)
    assert nothing is not None
    assert (nothing.worth, nothing.sold) == (0.0, 437.0)


def day(
    d: str,
    worth: float,
    *,
    bought: float = 0.0,
    sold: float = 0.0,
    dividends: float = 0.0,
    realised: float = 0.0,
    benchmark: float | None = None,
    cost: float = 0.0,
) -> PortfolioDay:
    return PortfolioDay(d, worth, cost, 0.0, bought, sold, dividends, realised, benchmark)


DAYS = [
    day(D1, 1_000.0, bought=1_010.0, benchmark=100.0, cost=1_000.0),
    day(D2, 1_100.0, benchmark=110.0, cost=1_000.0),
    day(D3, 560.0, sold=545.0, dividends=10.0, realised=41.0, cost=500.0),
    day(D4, 504.0, benchmark=99.0, cost=500.0),
]


def test_the_return_leaves_out_the_money_put_in_and_taken_out() -> None:
    p = performance(DAYS)
    r1 = 1.0  # the first evening: where the line starts
    r2 = 1_100 / 1_000
    r3 = (560 + 545 + 10) / 1_100  # what is left, what was sold, and the dividend
    r4 = 504 / 560
    want = [r1, r1 * r2, r1 * r2 * r3, r1 * r2 * r3 * r4]
    assert [x.pct for x in p.points] == pytest.approx([100 * (w - 1) for w in want])
    assert [x.day for x in p.points] == [D1, D2, D3, D4]
    assert p.pct == pytest.approx(100 * (want[-1] - 1))
    assert p.largest_fall_pct == pytest.approx(10.0)  # the last day's, from the highest
    assert (p.worth, p.cost, p.unrealised) == (504.0, 500.0, 4.0)
    assert (p.put_in, p.realised, p.dividends) == (1_010.0 - 545.0, 41.0, 10.0)


def test_the_index_is_measured_over_the_same_days_a_missing_close_as_the_one_before() -> None:
    p = performance(DAYS)
    assert [x.benchmark_pct for x in p.points] == pytest.approx([0.0, 10.0, 10.0, -1.0])
    assert p.benchmark_pct == pytest.approx(-1.0)
    none = performance([replace(d, benchmark=None) for d in DAYS])
    assert none.benchmark_pct is None
    assert [x.benchmark_pct for x in none.points] == [None] * 4


def test_a_range_starts_from_the_evening_before_it() -> None:
    p = performance(DAYS[1:], before=DAYS[0])
    assert p.points[0].pct == pytest.approx(10.0)
    assert p.points[0].benchmark_pct == pytest.approx(10.0)
    assert p.put_in == -545.0  # only the range's own


def test_the_first_evening_is_where_the_lines_start() -> None:
    first = day(D1, 5_000.0, cost=4_000.0, bought=700.0)  # some held before, some bought
    p = performance([first, day(D2, 5_500.0, cost=4_000.0)])
    assert [x.pct for x in p.points] == pytest.approx([0.0, 10.0])
    assert p.unrealised == 1_500.0


def test_no_days_is_nothing() -> None:
    p = performance([])
    assert (p.points, p.pct, p.benchmark_pct, p.largest_fall_pct, p.worth) == (
        [],
        0.0,
        None,
        0.0,
        0,
    )


def test_everything_sold_and_bought_again_carries_the_return_on() -> None:
    days = [
        day(D1, 1_000.0, bought=1_000.0),
        day(D2, 0.0, sold=1_200.0),  # up a fifth, and out
        day(D3, 0.0),  # nothing held: nothing made or lost
        day(D4, 550.0, bought=500.0),
    ]
    assert [x.pct for x in performance(days).points] == pytest.approx([0.0, 20.0, 20.0, 32.0])


worths = st.floats(min_value=0.0, max_value=1e7, allow_nan=False)


@given(st.lists(st.tuples(worths, worths, worths), max_size=30))
def test_the_figures_stay_within_bounds(rows: list[tuple[float, float, float]]) -> None:
    days = [
        day(f"2026-01-{i + 1:02d}", worth, bought=bought, sold=sold_)
        for i, (worth, bought, sold_) in enumerate(rows)
    ]
    p = performance(days)
    assert 0.0 <= p.largest_fall_pct <= 100.0
    assert all(x.pct >= -100.0 for x in p.points)
    assert len(p.points) == len(days)
