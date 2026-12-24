"""Black-76: implied volatility of an option on a future (MCX options)."""

from __future__ import annotations

import pytest

from tradedisha.core.indicators.greeks import black76_iv, black76_price, iv_percent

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
