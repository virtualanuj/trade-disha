"""Spot gold and silver from cTrader in the bullion bias (E65): the `world_metal` vote."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.bullion.indicators.metals import world_bullion_indicators
from tradedisha.bullion.parameters import Bullion
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.macro.indicators.votes import MacroSeries

P = Bullion(world_window_minutes=5, world_metal_full_pct=0.25)


def _series(start: float, end: float, *, fresh: bool = True, n: int = 6) -> MacroSeries:
    step = (end - start) / (n - 1)
    return MacroSeries(tuple(start + i * step for i in range(n)), fresh)


@pytest.mark.parametrize(
    ("series", "quality", "score", "note"),
    [
        (_series(2600.0, 2603.25), "ok", 0.5, "Spot XAUUSD +0.12% in 5 min"),  # half of full
        (_series(2600.0, 2590.0), "ok", -1.0, "Spot XAUUSD -0.38% in 5 min"),  # past full
        (_series(2600.0, 2600.0), "ok", 0.0, "Spot XAUUSD +0.00% in 5 min"),
        (None, "warming", 0.0, "Spot XAUUSD: no price"),
        (_series(2600.0, 2610.0, fresh=False), "warming", 0.0, "Spot XAUUSD: price not live"),
        (_series(2600.0, 2610.0, n=3), "warming", 0.0, None),  # under the window
    ],
)
def test_spot_rising_is_bullish_and_it_warms_without_a_live_window(
    series: MacroSeries | None, quality: str, score: float, note: str | None
) -> None:
    (r,) = world_bullion_indicators(series, "XAUUSD", P)
    assert (r.name, r.group, r.quality) == ("world_metal", "macro", quality)
    assert r.score == pytest.approx(score)
    if note is not None:
        assert r.note == note


def test_the_vote_carries_where_its_price_comes_from() -> None:
    info = EvidenceInfo(source="XAUUSD spot · cTrader (demo)", hours="about 23 h a day")
    (r,) = world_bullion_indicators(_series(1.0, 1.0), "XAUUSD", P, info=info)
    assert r.info == info


@given(
    start=st.floats(min_value=1.0, max_value=10_000.0),
    move=st.floats(min_value=-0.2, max_value=0.2),
    full=st.floats(min_value=0.01, max_value=10.0),
)
def test_the_score_stays_within_bounds_and_follows_the_move(
    start: float, move: float, full: float
) -> None:
    p = Bullion(world_window_minutes=5, world_metal_full_pct=full)
    (r,) = world_bullion_indicators(_series(start, start * (1 + move)), "XAGUSD", p)
    assert -1.0 <= r.score <= 1.0
    if move > 1e-9:
        assert r.score >= 0
    if move < -1e-9:
        assert r.score <= 0
