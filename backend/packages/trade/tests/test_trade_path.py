"""How coarse a trade's chart is (E74)."""

from __future__ import annotations

import pytest

from tradedisha.trade.api.trade_path import path_step


@pytest.mark.parametrize(
    ("span_ms", "step_ms"),
    [
        (0, 1_000),
        (60_000, 1_000),
        (1_200_000, 1_000),  # 20 minutes at 1 s is 1,200 points
        (1_200_001, 2_000),
        (3_600_000, 5_000),
        (6 * 3_600_000, 30_000),
        (14 * 3_600_000, 60_000),
        (30 * 3_600_000, 120_000),
        (400 * 3_600_000, 300_000),  # never coarser than 5 minutes
    ],
)
def test_the_step_keeps_a_window_under_twelve_hundred_points(span_ms: int, step_ms: int) -> None:
    assert path_step(span_ms) == step_ms
