"""Black-76: implied volatility of an option on a future (E53, MCX options)."""

from __future__ import annotations

import pytest

from tradedisha.core.indicators.greeks import black76_iv, black76_price

T = 20 / 365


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
