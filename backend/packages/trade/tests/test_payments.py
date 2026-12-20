"""What a paper trade's orders do to the bank's money (enhancement 82, spec §8.9)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.payments import closing, opening

RUPEES = st.integers(min_value=0, max_value=10_000_000_00).map(lambda paise: paise / 100)
PNL = st.integers(min_value=-5_000_000_00, max_value=5_000_000_00).map(lambda paise: paise / 100)


def test_an_option_is_paid_for_in_full_when_it_is_bought() -> None:
    o = opening(value=6_500.0, charges=26.53, margin=None)
    assert (o.needed, o.held, o.cash) == (6_526.53, 0.0, -6_526.53)


def test_a_future_holds_its_margin_and_pays_only_its_charges() -> None:
    o = opening(value=13_500_000.0, charges=644.06, margin=1_350_000.0)
    assert (o.needed, o.held, o.cash) == (1_350_644.06, 1_350_000.0, -644.06)


@pytest.mark.parametrize(
    ("gross", "charges", "paid", "cash", "arriving"),
    [
        # an option bought for ₹6,500: all its sale money, less charges, arrives later
        (1_300.0, 38.58, 6_500.0, 0.0, 7_761.42),
        (-2_600.0, 30.0, 6_500.0, 0.0, 3_870.0),
        # sold for less than its charges: nothing arrives, the rest is paid now
        (-6_496.25, 23.6, 6_500.0, -19.85, 0.0),
        # a future: a profit arrives later, its charges and a loss are paid now
        (50_000.0, 1_724.06, None, -1_724.06, 50_000.0),
        (-50_000.0, 1_724.06, None, -51_724.06, 0.0),
        (0.0, 1_724.06, None, -1_724.06, 0.0),
    ],
)
def test_closing_pays_losses_now_and_gains_later(
    gross: float, charges: float, paid: float | None, cash: float, arriving: float
) -> None:
    c = closing(gross=gross, charges=charges, paid=paid)
    assert (c.cash, c.arriving) == (cash, arriving)


@given(value=RUPEES, entry=RUPEES, out=RUPEES, pnl=PNL, margin=st.none() | RUPEES)
def test_the_moves_of_a_trade_add_up_to_its_net(
    value: float, entry: float, out: float, pnl: float, margin: float | None
) -> None:
    gross = pnl if margin is not None else max(pnl, -value)  # an option cannot lose more
    o = opening(value=value, charges=entry, margin=margin)
    c = closing(gross=gross, charges=out, paid=value if margin is None else None)
    assert c.arriving >= 0
    assert c.cash <= 0
    assert o.cash + c.cash + c.arriving == pytest.approx(gross - entry - out, abs=0.005)
