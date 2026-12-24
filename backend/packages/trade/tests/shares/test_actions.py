"""What a company event does to the shares held (spec §8.13): the pure sums."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.shares.actions import dividend_tax, entitled, rescale, year_start
from tradedisha.trade.shares.lots import Lot, close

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
