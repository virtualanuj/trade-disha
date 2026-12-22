"""Target and stop on the exchange's tick (E92): half a tick rounds up, and a level never
lands on the entry."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.signal_common import Direction, round_levels, round_to_tick


@pytest.mark.parametrize(
    ("value", "tick", "want"),
    [
        (95.45, 0.05, 95.45),  # on the tick: kept
        (95.43, 0.05, 95.45),
        (95.42, 0.05, 95.4),
        (86.275, 0.05, 86.3),  # half a tick rounds up
        (100.325, 0.05, 100.35),  # 2006.4999... ticks in floating point
        (100.35, 0.05, 100.35),
        (0.02, 0.05, 0.0),
        (86.28, 1.0, 86.0),
        (127.5, 1.0, 128.0),
        (134_459.6, 1.0, 134_460.0),
    ],
)
def test_half_a_tick_rounds_up(value: float, tick: float, want: float) -> None:
    assert round_to_tick(value, tick) == want


@given(ticks=st.integers(min_value=0, max_value=200_000))
def test_a_price_on_the_tick_is_kept(ticks: int) -> None:
    price = round(ticks * 0.05, 2)
    assert round_to_tick(price, 0.05) == price


@pytest.mark.parametrize(
    ("direction", "entry", "target", "stop", "tick", "want"),
    [
        ("BUY_CE", 101.5, 131.95, 86.28, 0.05, (131.95, 86.3)),
        ("BUY_CE", 2.0, 2.6, 1.7, 0.05, (2.6, 1.7)),
        ("BUY_CE", 100.35, 100.36, 100.34, 0.05, (100.4, 100.3)),  # both onto the entry
        ("BUY_PE", 0.1, 0.12, 0.09, 0.05, (0.15, 0.05)),
        ("BUY_CE", 0.5, 0.65, 0.01, 0.05, (0.65, 0.05)),  # the 0.05 floor
        ("BUY_FUT", 135_000.0, 135_540.0, 134_730.0, 1.0, (135_540.0, 134_730.0)),
        ("SELL_FUT", 135_000.4, 134_460.4, 135_270.6, 1.0, (134_460.0, 135_271.0)),
        ("SELL_FUT", 100.0, 99.7, 100.2, 1.0, (99.0, 101.0)),  # both onto the entry
        ("BUY_FUT", 100.6, 100.7, 100.5, 1.0, (101.0, 100.0)),  # an entry between ticks
    ],
)
def test_levels_are_on_the_tick_either_side_of_the_entry(
    direction: Direction,
    entry: float,
    target: float,
    stop: float,
    tick: float,
    want: tuple[float, float],
) -> None:
    assert round_levels(direction, entry, target, stop, tick) == want
