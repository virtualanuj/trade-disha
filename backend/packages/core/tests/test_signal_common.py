"""Target and stop in whole rupees (E24): half a rupee rounds up, and a level never lands on
the entry."""

from __future__ import annotations

import pytest

from tradedisha.core.engine.signal_common import Direction, round_levels, round_rupee


@pytest.mark.parametrize(
    ("value", "want"),
    [
        (86.28, 86.0),
        (131.95, 132.0),
        (127.5, 128.0),
        (2.5, 3.0),
        (0.49, 0.0),
        (134_459.6, 134_460.0),
    ],
)
def test_half_a_rupee_rounds_up(value: float, want: float) -> None:
    assert round_rupee(value) == want


@pytest.mark.parametrize(
    ("direction", "entry", "target", "stop", "want"),
    [
        ("BUY_CE", 101.5, 131.95, 86.28, (132.0, 86.0)),
        ("BUY_CE", 2.0, 2.6, 1.7, (3.0, 1.0)),  # the stop would round onto the entry
        ("BUY_CE", 2.3, 2.4, 1.96, (3.0, 2.0)),  # and here the target
        ("BUY_CE", 0.5, 0.65, 0.43, (1.0, 0.05)),  # below a rupee: the 0.05 floor
        ("BUY_FUT", 135_000.0, 135_540.0, 134_730.0, (135_540.0, 134_730.0)),
        ("SELL_FUT", 135_000.4, 134_460.4, 135_270.6, (134_460.0, 135_271.0)),
        ("SELL_FUT", 100.0, 99.7, 100.2, (99.0, 101.0)),  # both would round onto the entry
    ],
)
def test_levels_round_to_whole_rupees_either_side_of_the_entry(
    direction: Direction,
    entry: float,
    target: float,
    stop: float,
    want: tuple[float, float],
) -> None:
    assert round_levels(direction, entry, target, stop) == want
