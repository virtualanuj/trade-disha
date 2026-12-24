"""What a share order is charged (spec §8.12), against contract notes worked out by hand."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.parameters import Charges, ShareCharges
from tradedisha.trade.shares.charges import (
    order_charges,
    share_out,
    share_rates,
)

RATES = share_rates(Charges(), ShareCharges())


def test_a_delivery_purchase() -> None:
    """10 x ₹2,960 = ₹29,600."""
    c = order_charges(RATES, sale=False, delivery=29_600.0)
    assert (c.brokerage, c.tax, c.stamp) == (20.0, 29.6, 4.44)  # 0.1 %, 0.015 %
    assert (c.exchange, c.sebi, c.dp) == (0.91, 0.03, 0.0)  # 0.00307 %, ₹10 a crore
    assert c.gst == 3.77  # 18 % of 20.94
    assert c.total == 58.75


def test_a_holding_sold_pays_the_depository_and_no_stamp() -> None:
    c = order_charges(RATES, sale=True, delivery=30_000.0, dp=True)
    assert (c.brokerage, c.tax, c.stamp, c.dp) == (20.0, 30.0, 0.0, 20.0)
    assert c.gst == 7.37  # 18 % of 20 + 0.92 + 0.03 + 20
    assert c.total == 78.32


def test_intraday_is_a_tenth_of_a_percent_at_most_20() -> None:
    small = order_charges(RATES, sale=False, intraday=5_000.0)
    assert (small.brokerage, small.tax, small.stamp) == (5.0, 0.0, 0.15)
    big = order_charges(RATES, sale=True, intraday=100_000.0)
    assert (big.brokerage, big.tax, big.stamp) == (20.0, 25.0, 0.0)  # 0.025 %, selling only


def test_an_order_part_netted_the_same_day_pays_each_part_its_own_tax() -> None:
    c = order_charges(RATES, sale=False, delivery=6_000.0, intraday=4_000.0)
    assert c.brokerage == 20.0  # some of it stays delivery
    assert c.tax == 6.0
    assert c.stamp == 1.02  # 0.90 + 0.12


def test_the_fee_for_a_square_off() -> None:
    c = order_charges(RATES, sale=True, intraday=1_000.0, squared_off=True)
    assert c.square_off == 50.0
    assert c.gst == 9.19  # 18 % of 1 + 0.03 + 0 + 50


def test_nothing_filled_is_charged_nothing() -> None:
    assert order_charges(RATES, sale=False).total == 0.0


def test_the_rates_are_kept_as_text_and_read_back() -> None:
    assert type(RATES).from_json(RATES.to_json()) == RATES


@given(
    st.integers(0, 10_000_000).map(lambda p: p / 100),
    st.lists(st.floats(0, 1e6), min_size=1, max_size=12),
)
def test_a_total_shared_out_adds_up_to_the_paisa(total: float, weights: list[float]) -> None:
    parts = share_out(total, weights)
    assert len(parts) == len(weights)
    assert round(sum(parts), 2) == total
    assert all(p >= 0 for p in parts)
