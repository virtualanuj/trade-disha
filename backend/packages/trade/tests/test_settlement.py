"""The sums behind a carried trade (spec §8.10): an evening's settlement and what an option
pays at expiry."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.settlement import evening, payoff


@pytest.mark.parametrize(
    ("gross", "so_far", "cash", "arriving"),
    [
        (9_000.0, 0.0, 0.0, 9_000.0),  # a gain comes in later
        (-4_500.0, 0.0, -4_500.0, 0.0),  # a loss leaves at once
        (5_000.0, 9_000.0, -4_000.0, 0.0),  # still in profit, but less than last evening
        (-1_000.0, -4_500.0, 0.0, 3_500.0),
        (9_000.0, 9_000.0, 0.0, 0.0),
    ],
)
def test_an_evening_pays_the_change_since_the_last_one(
    gross: float, so_far: float, cash: float, arriving: float
) -> None:
    mark = evening(
        trade_id="t",
        day="2026-11-16",
        ts=1,
        price=100.0,
        gross=gross,
        so_far=so_far,
        margin_before=600.0,
        margin=650.0,
        arrives_on="2026-11-17",
    )
    assert (mark.cash, mark.arriving, mark.gross) == (cash, arriving, gross)
    assert mark.arrives_on == ("2026-11-17" if arriving else None)
    assert mark.held == 50.0


@given(st.lists(st.floats(-1e7, 1e7).map(lambda x: round(x, 2)), min_size=1, max_size=20))
def test_the_evenings_add_up_to_the_whole(totals: list[float]) -> None:
    so_far = paid = 0.0
    for gross in totals:
        mark = evening(
            trade_id="t",
            day="2026-11-16",
            ts=1,
            price=1.0,
            gross=gross,
            so_far=so_far,
            margin_before=0.0,
            margin=0.0,
            arrives_on="2026-11-17",
        )
        assert mark.cash <= 0 <= mark.arriving
        paid = round(paid + mark.cash + mark.arriving, 2)
        so_far = mark.gross
    assert paid == pytest.approx(totals[-1], abs=0.01)


@pytest.mark.parametrize(
    ("call", "strike", "index", "worth"),
    [
        (True, 25_000.0, 25_120.456, 120.46),
        (True, 25_000.0, 24_900.0, 0.0),
        (True, 25_000.0, 25_000.0, 0.0),
        (False, 25_000.0, 24_900.0, 100.0),
        (False, 25_000.0, 25_120.0, 0.0),
    ],
)
def test_an_option_is_worth_what_it_is_in_the_money(
    call: bool, strike: float, index: float, worth: float
) -> None:
    assert payoff(call=call, strike=strike, index_price=index) == worth
