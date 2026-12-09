"""US prices in the bullion bias (E30): the metal's US ETF and the US dollar ETF."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from tradedisha.indicators.macro import MacroSeries, us_bullion_indicators
from tradedisha.parameters.model import Macro

P = Macro(
    us_window_minutes=5,
    us_metal_full_pct=0.30,
    us_dollar_full_pct=0.10,
    us_real_yield_full_pct=0.20,
    us_miners_full_pct=0.60,
)


def _series(start: float, end: float, *, fresh: bool = True, n: int = 6) -> MacroSeries:
    step = (end - start) / (n - 1)
    return MacroSeries(tuple(start + i * step for i in range(n)), fresh)


def _by_name(metal: MacroSeries | None, dollar: MacroSeries | None) -> dict[str, tuple[str, float]]:
    out = us_bullion_indicators(metal, "GLD", dollar, P)
    return {r.name: (r.quality, r.score) for r in out}


def test_a_rising_us_metal_is_bullish_and_a_rising_dollar_bearish() -> None:
    got = _by_name(_series(100, 100.15), _series(28, 28.014))  # +0.15 %, +0.05 %
    assert got["us_metal"][0] == "ok"
    assert abs(got["us_metal"][1] - 0.5) < 1e-9
    assert got["us_dollar"][0] == "ok"
    assert abs(got["us_dollar"][1] + 0.5) < 1e-9


def test_full_strength_clamps_at_one() -> None:
    got = _by_name(_series(100, 99), _series(28, 27))
    assert got["us_metal"][1] == -1.0
    assert got["us_dollar"][1] == 1.0


def test_no_price_a_stale_price_or_short_history_carries_no_weight() -> None:
    assert _by_name(None, None) == {
        "us_metal": ("warming", 0.0),
        "us_dollar": ("warming", 0.0),
        "us_real_yield": ("warming", 0.0),
        "us_miners": ("warming", 0.0),
    }
    stale = _by_name(_series(100, 101, fresh=False), _series(28, 28, fresh=False))
    assert stale["us_metal"][0] == "warming"
    assert stale["us_dollar"][0] == "warming"
    short = _by_name(_series(100, 101, n=3), None)
    assert short["us_metal"][0] == "warming"


def test_the_note_names_the_symbol() -> None:
    out = us_bullion_indicators(_series(100, 100.1), "SLV", None, P)
    assert out[0].note.startswith("US SLV +0.10%")
    assert out[1].note.startswith("US dollar (UUP)")


@given(
    st.lists(st.floats(min_value=1, max_value=1e4), min_size=6, max_size=40),
    st.lists(st.floats(min_value=1, max_value=1e3), min_size=6, max_size=40),
)
def test_scores_stay_within_one(metal: list[float], dollar: list[float]) -> None:
    out = us_bullion_indicators(
        MacroSeries(tuple(metal), True), "GLD", MacroSeries(tuple(dollar), True), P
    )
    assert all(-1.0 <= r.score <= 1.0 for r in out)


def test_tip_rising_means_real_yields_falling_and_miners_rising_are_bullish() -> None:
    out = us_bullion_indicators(
        None,
        "GLD",
        None,
        P,
        real_yield=_series(100, 100.1),  # TIP +0.10 %: half of full strength
        miners=_series(40, 39.76),  # GDX -0.60 %: full strength, bearish
        miners_symbol="GDX",
    )
    got = {r.name: r for r in out}
    assert abs(got["us_real_yield"].score - 0.5) < 1e-9
    assert got["us_real_yield"].note.startswith("US real yields (TIP) +0.10%")
    assert abs(got["us_miners"].score + 1.0) < 1e-9
    assert got["us_miners"].note.startswith("US miners (GDX) -0.60%")


@given(
    st.lists(st.floats(min_value=1, max_value=1e3), min_size=6, max_size=40),
    st.lists(st.floats(min_value=1, max_value=1e3), min_size=6, max_size=40),
)
def test_the_real_yield_and_miners_scores_stay_within_one(
    tip: list[float], gdx: list[float]
) -> None:
    out = us_bullion_indicators(
        None,
        "GLD",
        None,
        P,
        real_yield=MacroSeries(tuple(tip), True),
        miners=MacroSeries(tuple(gdx), True),
        miners_symbol="GDX",
    )
    assert all(-1.0 <= r.score <= 1.0 for r in out)
