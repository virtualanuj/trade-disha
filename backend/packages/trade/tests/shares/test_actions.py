"""What a company event does to the shares held (spec §30.2): the pure sums."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.shares.actions import (
    dividend_tax,
    entitled,
    rescale,
    restate,
    year_start,
)
from tradedisha.trade.shares.lots import Lot, close, split

EX_DAY = "2026-12-23"
UNLOCKED = "2026-12-28"


def lot(qty: int = 10, price: float = 54_735.0, *, day: str = "2026-12-10", id_: str = "a") -> Lot:
    return Lot(
        id=id_,
        symbol="BOSCHLTD",
        key="NSE_EQ|INE323A01026",
        product="DELIVERY",
        order_id="o1",
        day=day,
        settles_on="2026-12-11",
        ts=1,
        qty=qty,
        price=price,
        charges=100.0,
    )


def ids() -> Callable[[], str]:
    return iter(f"n{i}" for i in range(1000)).__next__


def sold(x: Lot, day: str) -> Lot:
    return close(x, sale_id="s1", day=day, ts=5, price=2_800.0, reason="hand")


def test_those_held_the_evening_before_are_entitled() -> None:
    before = lot()
    on_the_day = lot(day=EX_DAY, id_="b")
    sold_before = sold(lot(id_="c"), "2026-12-22")
    sold_on_it = sold(lot(id_="d"), EX_DAY)
    intraday = replace(lot(id_="e"), product="INTRADAY")
    got = entitled([before, on_the_day, sold_before, sold_on_it, intraday], EX_DAY)
    assert [x.id for x in got] == ["a", "d"]


def test_a_split_keeps_the_cost_and_the_purchase() -> None:
    [x], left = rescale([lot()], 5, 1, new_id=ids())
    assert (x.qty, x.price, x.cost, x.day, x.charges) == (50, 10_947.0, 547_350.0, lot().day, 100.0)
    assert left == 0.0


def test_a_bonus_comes_as_shares_that_cannot_be_sold_yet() -> None:
    got, _ = rescale([lot()], 4, 1, new_id=ids(), event_id=7, unlocks_on=UNLOCKED)
    [own, bonus] = sorted(got, key=lambda x: x.qty)
    assert (own.id, own.qty, own.price, own.event_id) == ("a", 10, 13_683.75, None)
    assert (bonus.qty, bonus.price, bonus.event_id, bonus.settles_on) == (
        30,
        13_683.75,
        7,
        UNLOCKED,
    )
    assert own.cost + bonus.cost == lot().cost
    assert round(own.charges + bonus.charges, 2) == 100.0
    assert bonus.locked("2026-12-24")
    assert not bonus.locked(UNLOCKED)
    assert not own.locked("2026-12-24")


def bonus_of(lots: list[Lot], gives: int, per: int, event_id: int = 7) -> list[Lot]:
    got, _ = rescale(
        lots, gives, per, new_id=lambda: f"b{event_id}", event_id=event_id, unlocks_on=UNLOCKED
    )
    return got


def tax_costs(lots: list[Lot]) -> list[tuple[int, int | None, float]]:
    return [(x.qty, x.event_id, x.tax_cost) for x in lots]


def test_a_tax_return_counts_the_whole_purchase_on_the_shares_it_bought() -> None:
    """In the holding the cost is spread; in a return the bonus shares cost nothing (§30.8)."""
    [own, bonus] = bonus_of([lot(10, 1_000.0)], 2, 1)
    assert (own.cost, bonus.cost) == (5_000.0, 5_000.0)
    assert (own.tax_cost, bonus.tax_cost) == (10_000.0, 0.0)
    assert (own.charges, bonus.charges) == (100.0, 0.0)  # paid for the shares bought


def test_without_a_bonus_a_return_counts_what_the_shares_cost() -> None:
    [x], _ = rescale([lot(10, 1_000.0)], 5, 1, new_id=ids())
    assert (x.tax_price, x.tax_cost) == (None, 10_000.0)


def test_later_splits_and_bonuses_keep_what_a_return_counts() -> None:
    lots = bonus_of([lot(10, 1_000.0)], 2, 1)
    lots, _ = rescale(lots, 5, 1, new_id=ids())
    assert tax_costs(lots) == [(50, None, 10_000.0), (50, 7, 0.0)]
    lots = bonus_of(lots, 3, 2, event_id=8)
    assert tax_costs(lots) == [(50, None, 10_000.0), (25, 8, 0.0), (50, 7, 0.0), (25, 8, 0.0)]
    assert sum(x.cost for x in lots) == pytest.approx(10_000.0)
    part, rest = split(lots[0], 20, "p")
    assert rest is not None
    assert (part.tax_cost, rest.tax_cost) == (4_000.0, 6_000.0)


def test_shares_sold_before_the_bonus_was_known_cost_what_was_paid_for_them() -> None:
    [gone, kept] = bonus_of([sold(lot(10, 1_000.0), EX_DAY)], 2, 1)
    assert (gone.sale_id, gone.tax_cost, gone.charges) == ("s1", 10_000.0, 100.0)
    assert (kept.sale_id, kept.tax_cost, kept.charges) == (None, 0.0, 0.0)


def test_a_correction_leaves_bonus_shares_costing_nothing() -> None:
    """The trader gives an average over all the shares, as the holding shows it."""
    lots = [*bonus_of([lot(10, 1_000.0)], 2, 1), lot(20, 700.0, id_="later")]
    after = restate(lots, 40, 550.0)
    assert [x.cost for x in after] == [5_500.0, 5_500.0, 11_000.0]
    assert [x.tax_cost for x in after] == [11_000.0, 0.0, 11_000.0]


def test_a_correction_of_shares_given_for_nothing_stands() -> None:
    [x] = restate([lot(10, 0.0)], 10, 50.0)
    assert (x.cost, x.tax_cost) == (500.0, 500.0)
    [own, bonus] = restate(bonus_of([lot(10, 0.0)], 2, 1), 20, 50.0)
    assert (own.cost, own.tax_cost) == (500.0, 500.0)
    assert (bonus.cost, bonus.tax_cost) == (500.0, 0.0)


def test_a_fraction_is_left_over_to_be_paid_in_cash() -> None:
    """1 for 2 on 3 + 4 shares: 10.5 in all, so 10 and half a share."""
    got, left = rescale([lot(3), lot(4, id_="b")], 3, 2, new_id=ids())
    assert sum(x.qty for x in got) == 10
    assert left == 0.5


def test_shares_sold_before_the_split_was_known_give_back_the_rest() -> None:
    """Ten sold on the day at the new price were ten of the fifty."""
    got, _ = rescale([sold(lot(), EX_DAY)], 5, 1, new_id=ids())
    [gone, kept] = got
    assert (gone.id, gone.qty, gone.sale_id, gone.price) == ("a", 10, "s1", 10_947.0)
    assert (kept.qty, kept.sale_id, kept.sold_day, kept.sale_charges) == (40, None, None, 0.0)
    assert gone.cost + kept.cost == lot().cost


@given(
    st.lists(st.tuples(st.integers(1, 5000), st.integers(1, 200_000)), min_size=1, max_size=6),
    st.sampled_from([(5, 1), (2, 1), (4, 1), (3, 2), (11, 10), (6, 5), (20, 1)]),
    st.booleans(),
)
def test_no_share_and_no_rupee_is_lost(
    held: list[tuple[int, int]], by: tuple[int, int], bonus: bool
) -> None:
    lots = [lot(q, p / 20, id_=str(i)) for i, (q, p) in enumerate(held)]
    got, left = rescale(
        lots,
        *by,
        new_id=ids(),
        event_id=1 if bonus else None,
        unlocks_on=UNLOCKED if bonus else None,
    )
    total = sum(x.qty for x in lots) * by[0] / by[1]
    assert sum(x.qty for x in got) + left == pytest.approx(total)
    assert 0 <= left < 1
    assert sum(x.price * x.qty for x in got) == pytest.approx(sum(x.cost for x in lots), abs=0.01)
    assert sum(x.tax_cost for x in got) == pytest.approx(sum(x.cost for x in lots), abs=0.05)
    assert all(x.tax_cost == 0 for x in got if x.event_id is not None)
    assert sum(x.charges for x in got) == pytest.approx(100.0 * len(lots), abs=0.01)
    assert all(x.qty > 0 for x in got)


@pytest.mark.parametrize(
    ("before", "taxed", "gross", "tax"),
    [
        (0.0, 0.0, 10_000.0, 0.0),  # up to the limit nothing is held back
        (0.0, 0.0, 10_000.01, 1_000.0),
        (6_000.0, 0.0, 5_000.0, 1_100.0),  # past it, on the year's whole
        (11_000.0, 1_100.0, 5_000.0, 500.0),
    ],
)
def test_tax_is_held_back_once_a_company_pays_enough_in_a_year(
    before: float, taxed: float, gross: float, tax: float
) -> None:
    assert dividend_tax(before, taxed, gross, pct=10.0, above=10_000.0) == tax


@pytest.mark.parametrize(
    ("day", "start"), [("2026-03-31", "2025-04-01"), ("2026-04-01", "2026-04-01")]
)
def test_the_tax_year_starts_in_april(day: str, start: str) -> None:
    assert year_start(day) == start
