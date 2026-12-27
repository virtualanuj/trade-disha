"""The MCX options votes: PCR change, OI walls, call/put IV skew."""

from __future__ import annotations

from typing import TypedDict

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.bullion.indicators.options import (
    bullion_option_indicators,
    option_pcr,
    option_skew,
    option_walls,
    pcr_at,
    skew_at,
    walls_at,
)
from tradedisha.bullion.market.chain import ChainMinute, StrikeMinute
from tradedisha.bullion.parameters import Bullion
from tradedisha.core.market.candles import MINUTE_MS

P = Bullion()  # window 30 min, PCR ± 5 strikes, full: PCR 0.15, walls 2 strikes, skew 1.5 pts
STEP = 1_000.0
STRIKES = [float(s) for s in range(230_000, 251_000, 1_000)]


class Readings(TypedDict, total=False):
    """A minute's readings by strike, as `_minute` takes them; one left out has none."""

    call_oi: dict[float, int]
    put_oi: dict[float, int]
    call_iv: dict[float, float]
    put_iv: dict[float, float]


def _minute(
    i: int,
    price: float = 240_000.0,
    call_oi: dict[float, int] | None = None,
    put_oi: dict[float, int] | None = None,
    call_iv: dict[float, float] | None = None,
    put_iv: dict[float, float] | None = None,
) -> ChainMinute:
    """Minute `i` of the window; strikes missing from a map have no reading."""
    return ChainMinute(
        i * MINUTE_MS,
        price,
        STEP,
        tuple(
            StrikeMinute(
                s,
                (call_oi or {}).get(s),
                (put_oi or {}).get(s),
                (call_iv or {}).get(s),
                (put_iv or {}).get(s),
                None,
                None,
            )
            for s in STRIKES
        ),
    )


def _even(oi: int) -> dict[float, int]:
    return dict.fromkeys(STRIKES, oi)


def _span(
    first: Readings, last: Readings, call_oi: dict[float, int] | None = None
) -> list[ChainMinute]:
    """31 minutes: `first` at minute 0, `last` from minute 1 to 30; `call_oi` in all of them."""
    same: Readings = {} if call_oi is None else {"call_oi": call_oi}
    start: Readings = {**same, **first}
    rest: Readings = {**same, **last}
    return [_minute(0, **start)] + [_minute(i, **rest) for i in range(1, 31)]


# -- PCR ------------------------------------------------------------------------------


def test_warming_until_the_window_is_recorded() -> None:
    short = [_minute(i, call_oi=_even(100), put_oi=_even(100)) for i in range(30)]
    for vote in bullion_option_indicators(short, P):
        assert vote.quality == "warming"
        assert vote.group == "options"
    assert {v.quality for v in bullion_option_indicators([], P)} == {"warming"}


def test_rising_pcr_reads_bullish_and_falling_bearish() -> None:
    up = _span({"put_oi": _even(100)}, {"put_oi": _even(115)}, call_oi=_even(100))
    r = option_pcr(up, P)
    assert r.quality == "ok"
    assert r.score == pytest.approx(1.0)  # +0.15: the full change
    assert r.note == "PCR 1.15, up 0.15 in 30 min"
    assert r.value == {"pcr": 1.15, "pcr_change": 0.15}
    down = _span({"put_oi": _even(100)}, {"put_oi": _even(95)}, call_oi=_even(100))
    assert option_pcr(down, P).score == pytest.approx(-1 / 3)


def test_pcr_reads_only_strikes_near_atm() -> None:
    far = {s: (100 if abs(s - 240_000.0) <= 5 * STEP else 10_000) for s in STRIKES}
    assert pcr_at(_minute(0, call_oi=_even(100), put_oi=far), 5) == 1.0


def test_pcr_ignores_strikes_with_no_oi_and_is_none_without_call_oi() -> None:
    some = {240_000.0: 100, 241_000.0: 300}
    assert pcr_at(_minute(0, call_oi={240_000.0: 100}, put_oi=some), 5) == 4.0
    assert pcr_at(_minute(0, put_oi=some), 5) is None
    quiet = _span({}, {})
    r = option_pcr(quiet, P)
    assert r.quality == "warming"
    assert r.score == 0.0


# -- the walls ---------------------------------------------------------------------------


def _walls(put: float, call: float) -> Readings:
    return {
        "put_oi": {**_even(100), put: 900},
        "call_oi": {**_even(100), call: 800},
    }


def test_walls_are_the_most_oi_below_and_above_the_price() -> None:
    w = walls_at(_minute(0, **_walls(237_000.0, 243_000.0)))
    assert (w.put, w.put_oi, w.call, w.call_oi) == (237_000.0, 900, 243_000.0, 800)


def test_walls_moving_up_read_bullish() -> None:
    r = option_walls(_span(_walls(237_000.0, 243_000.0), _walls(238_000.0, 244_000.0)), P)
    assert r.quality == "ok"
    assert r.score == 0.5  # two strikes of move over 2 x 2 strikes
    assert r.note == (
        "support 238,000 (put OI 900), resistance 244,000 (call OI 800) · walls up 1 strike"
    )
    down = option_walls(_span(_walls(237_000.0, 243_000.0), _walls(235_000.0, 241_000.0)), P)
    assert down.score == -1.0


def test_a_close_beyond_the_call_wall_is_a_full_bullish_vote() -> None:
    walls = _walls(237_000.0, 243_000.0)
    history = [_minute(0, **walls)] + [
        _minute(i, price=243_600.0, **_walls(240_000.0, 246_000.0)) for i in range(1, 31)
    ]
    r = option_walls(history, P)
    assert r.score == 1.0
    assert r.note.endswith("· broke above 243,000")
    below = [_minute(0, **walls)] + [
        _minute(i, price=236_400.0, **_walls(232_000.0, 238_000.0)) for i in range(1, 31)
    ]
    assert option_walls(below, P).score == -1.0


def test_without_a_wall_either_side_the_vote_waits() -> None:
    r = option_walls(_span({}, {}), P)
    assert r.quality == "warming"


# -- the skew ----------------------------------------------------------------------------


def _ivs(call: float, put: float) -> Readings:
    return {"call_iv": dict.fromkeys(STRIKES, call), "put_iv": dict.fromkeys(STRIKES, put)}


def test_calls_bid_over_puts_read_bullish() -> None:
    r = option_skew(_span(_ivs(22.0, 22.0), _ivs(22.8, 22.0)), P)
    assert r.quality == "ok"
    assert r.score == pytest.approx(0.8 / 1.5)
    assert r.note == "call IV 0.8 pts over put, +0.8 in 30 min"
    puts = option_skew(_span(_ivs(22.0, 22.0), _ivs(22.0, 24.0)), P)
    assert puts.score == -1.0
    assert puts.note == "put IV 2.0 pts over call, -2.0 in 30 min"


def test_skew_needs_both_ivs_at_a_strike() -> None:
    m = _minute(0, call_iv={240_000.0: 23.0, 241_000.0: 25.0}, put_iv={240_000.0: 22.0})
    assert skew_at(m) == 1.0  # 241,000 has no put IV: left out
    assert skew_at(_minute(0, call_iv={240_000.0: 23.0})) is None
    assert option_skew(_span({}, {}), P).quality == "warming"


# -- bounds ------------------------------------------------------------------------------

_oi = st.dictionaries(st.sampled_from(STRIKES), st.integers(0, 100_000), max_size=21)
_iv = st.dictionaries(st.sampled_from(STRIKES), st.floats(1, 200), max_size=21)
_m = st.builds(
    _minute,
    st.integers(0, 0),
    st.floats(225_000, 255_000),
    _oi,
    _oi,
    _iv,
    _iv,
)


@settings(max_examples=150, deadline=None)
@given(first=_m, last=_m)
def test_scores_stay_within_one(first: ChainMinute, last: ChainMinute) -> None:
    history = [first] + [
        ChainMinute(i * MINUTE_MS, last.price, STEP, last.strikes) for i in range(1, 31)
    ]
    for r in bullion_option_indicators(history, P):
        assert -1.0 <= r.score <= 1.0
