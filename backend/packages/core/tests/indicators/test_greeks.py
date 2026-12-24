"""Black-76: implied volatility of an option on a future (MCX options)."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.indicators.greeks import (
    black76_greeks,
    black76_iv,
    black76_price,
    iv_percent,
    premium_move,
    time_decay,
)

T = 20 / 365


@pytest.mark.parametrize(("sent", "percent"), [(0.22, 22.0), (0.0, None), (None, None)])
def test_the_feeds_iv_is_a_fraction_and_reads_in_percent(
    sent: float | None, percent: float | None
) -> None:
    """0 is Upstox's "not sent"."""
    assert iv_percent(sent) == (None if percent is None else pytest.approx(percent))


@pytest.mark.parametrize(
    ("future", "strike", "t", "vol", "call", "premium"),
    [
        # Hull's put on a crude oil future: 1.12 once discounted four months at 9 %
        (20.0, 20.0, 4 / 12, 25.0, False, 1.1506),
        # the option's payoff averaged over the lognormal prices by numerical integration
        (110.0, 100.0, 0.25, 30.0, True, 12.5002),
        (110.0, 100.0, 0.25, 30.0, False, 2.5002),
        (100.0, 110.0, 0.50, 40.0, True, 7.4677),
    ],
)
def test_black76_prices_match_figures_worked_out_another_way(
    future: float, strike: float, t: float, vol: float, call: bool, premium: float
) -> None:
    """The volatility tests below price and read back through the same formula, so they
    hold for a wrong one too."""
    assert black76_price(future, strike, t, vol, call=call) == pytest.approx(premium, abs=1e-4)


@pytest.mark.parametrize("vol", [10.0, 25.0, 60.0])
@pytest.mark.parametrize("strike", [97.0, 100.0, 103.0])
@pytest.mark.parametrize("call", [True, False])
def test_black76_iv_recovers_the_volatility_it_priced(
    vol: float, strike: float, call: bool
) -> None:
    premium = black76_price(100.0, strike, T, vol, call=call)
    iv = black76_iv(premium, 100.0, strike, T, call=call)
    assert iv == pytest.approx(vol, abs=0.05)


@pytest.mark.parametrize(
    ("premium", "future", "strike", "t", "call"),
    [
        (0.0, 100.0, 100.0, T, True),  # nothing paid
        (4.0, 105.0, 100.0, T, True),  # below intrinsic (5)
        (2.0, 100.0, 100.0, 0.0, True),  # expired
        (2.0, 0.0, 100.0, T, False),  # no future price
        (99.0, 100.0, 100.0, T, True),  # more than any volatility explains
    ],
)
def test_black76_iv_is_none_where_no_volatility_fits(
    premium: float, future: float, strike: float, t: float, call: bool
) -> None:
    assert black76_iv(premium, future, strike, t, call=call) is None


def test_call_and_put_at_the_same_strike_give_the_same_iv() -> None:
    call = black76_price(100.0, 98.0, T, 30.0, call=True)
    put = black76_price(100.0, 98.0, T, 30.0, call=False)
    assert call - put == pytest.approx(100.0 - 98.0)  # parity on a future, undiscounted
    assert black76_iv(call, 100.0, 98.0, T, call=True) == pytest.approx(
        black76_iv(put, 100.0, 98.0, T, call=False), abs=0.02
    )


@pytest.mark.parametrize("call", [True, False])
@pytest.mark.parametrize("strike", [97.0, 100.0, 104.0])
def test_the_greeks_are_the_slopes_of_the_price(strike: float, call: bool) -> None:
    """Each against the price nudged by a little, in the feed's units (spec §19.2): per point
    of the underlying, per calendar day, per point of IV and per point of the rate."""
    f, vol, h = 100.0, 20.0, 1e-3

    def price(*, df: float = 0, days: float = 0, dv: float = 0, r: float = 0) -> float:
        t = T + days / 365
        carried = (f + df) * math.exp(r * t)  # a rate lifts the forward and discounts
        return math.exp(-r * t) * black76_price(carried, strike, t, vol + dv, call=call)

    g = black76_greeks(f, strike, T, vol, call=call)
    assert g is not None
    assert g.delta == pytest.approx((price(df=h) - price(df=-h)) / (2 * h), abs=1e-5)
    assert g.gamma == pytest.approx((price(df=h) - 2 * price() + price(df=-h)) / h**2, abs=1e-3)
    assert g.theta == pytest.approx((price(days=-h) - price(days=h)) / (2 * h), abs=1e-5)
    assert g.vega == pytest.approx((price(dv=h) - price(dv=-h)) / (2 * h), abs=1e-5)
    assert g.rho == pytest.approx((price(r=1e-5) - price(r=-1e-5)) / 2e-5 / 100, abs=1e-5)


@pytest.mark.parametrize(
    ("future", "t", "vol"), [(0.0, T, 20.0), (100.0, 0.0, 20.0), (100.0, T, 0.0)]
)
def test_there_are_no_greeks_without_a_price_time_or_volatility(
    future: float, t: float, vol: float
) -> None:
    assert black76_greeks(future, 100.0, t, vol, call=True) is None


# -- a move of the underlying, and time, as premium ------------------------------------


def test_a_move_is_worth_delta_and_half_gamma_times_its_square() -> None:
    assert premium_move(0.5, 0.002, 40) == pytest.approx(0.5 * 40 + 0.5 * 0.002 * 1600)
    assert premium_move(0.5, 0.002, -20) == pytest.approx(-(0.5 * 20 - 0.5 * 0.002 * 400))
    assert premium_move(-0.5, 0.002, 40) == premium_move(0.5, 0.002, 40)  # a put's delta


def test_without_gamma_a_move_is_worth_delta_alone() -> None:
    assert premium_move(0.4, 0.0, 50) == pytest.approx(20)
    assert premium_move(0.4, 0.0, -50) == pytest.approx(-20)


def test_delta_grows_to_one_and_shrinks_to_nothing_and_no_further() -> None:
    # gamma 0.02: delta 0.5 is 1 after 25 points and 0 after 25 the other way
    assert premium_move(0.5, 0.02, 40) == pytest.approx(0.75 * 25 + 15)
    assert premium_move(0.5, 0.02, -40) == pytest.approx(-0.25 * 25)


@given(
    delta=st.floats(-1, 1),
    gamma=st.floats(0, 0.1),
    points=st.floats(0, 500),
    more=st.floats(0, 100),
)
def test_a_move_is_worth_between_nothing_and_itself(
    delta: float, gamma: float, points: float, more: float
) -> None:
    up, down = premium_move(delta, gamma, points), premium_move(delta, gamma, -points)
    slack = 1e-6
    assert -slack <= up <= points + slack
    assert -points - slack <= down <= slack
    assert up >= -down - slack  # gamma is on the holder's side both ways
    assert premium_move(delta, gamma, points + more) >= up - slack
    assert premium_move(delta, gamma, -points - more) <= down + slack


def test_decay_is_thetas_share_of_the_day() -> None:
    assert time_decay(-14.4, 30) == pytest.approx(0.3)
    assert time_decay(-14.4, 0) == 0
    assert time_decay(0.2, 30) == 0  # nothing is lost
