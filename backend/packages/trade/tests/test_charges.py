"""What a broker and the exchange charge (spec §29.2), against notes worked out by hand."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.trading import ChargeSchedule
from tradedisha.trade.charges import exit_terms, order_charges, rates_for
from tradedisha.trade.parameters import Charges

OPTION = rates_for(Charges(), "option")
FUTURE = rates_for(Charges(), "future")


def test_an_option_purchase() -> None:
    """65 x ₹120 = ₹7,800 of premium."""
    c = order_charges(OPTION, 7_800.0, sale=False)
    assert (c.brokerage, c.tax, c.exchange, c.sebi, c.stamp) == (20.0, 0.0, 2.77, 0.01, 0.23)
    assert c.gst == 4.10  # 18 % of 20 + 2.77 + 0.01
    assert c.total == 27.11


def test_an_option_sale_pays_the_tax_and_no_stamp() -> None:
    """65 x ₹152 = ₹9,880 of premium."""
    c = order_charges(OPTION, 9_880.0, sale=True)
    assert (c.brokerage, c.tax, c.exchange, c.sebi, c.stamp) == (20.0, 14.82, 3.51, 0.01, 0.0)
    assert c.gst == 4.23
    assert c.total == 42.57


def test_a_gold_future_bought_and_sold() -> None:
    """A lot of 100 at ₹1,35,000, then at ₹1,36,000."""
    buy = order_charges(FUTURE, 13_500_000.0, sale=False)
    assert (buy.exchange, buy.sebi, buy.stamp, buy.gst) == (283.5, 13.5, 270.0, 57.06)
    assert buy.total == 644.06
    sale = order_charges(FUTURE, 13_600_000.0, sale=True)
    assert (sale.tax, sale.exchange, sale.sebi, sale.gst) == (1360.0, 285.6, 13.6, 57.46)
    assert sale.total == 1736.66


def test_the_broker_charges_for_squaring_a_trade_off() -> None:
    by_hand = order_charges(OPTION, 9_880.0, sale=True)
    squared = order_charges(OPTION, 9_880.0, sale=True, squared_off=True)
    assert squared.square_off == 50.0
    assert round(squared.total - by_hand.total, 2) == 59.0  # ₹50 and its GST


def test_the_rates_are_parameters() -> None:
    free = Charges(
        brokerage_per_order=0, option_sale_tax_pct=0.2, option_exchange_pct=0, sebi_per_crore=0
    )
    c = order_charges(rates_for(free, "option"), 10_000.0, sale=True)
    assert c.total == 20.0


@given(
    value=st.floats(1, 5e8),
    sale=st.booleans(),
    schedule=st.sampled_from(["option", "future"]),
)
def test_the_page_can_work_an_exit_out_from_a_flat_part_and_a_share(
    value: float, sale: bool, schedule: ChargeSchedule
) -> None:
    """The page's `netAt` uses `exit_terms`; only each line's rounding may differ."""
    rates = rates_for(Charges(), schedule)
    fixed, pct = exit_terms(rates, sale=sale)
    exact = order_charges(rates, value, sale=sale).total
    assert fixed + pct / 100 * value == pytest.approx(exact, abs=0.04)
