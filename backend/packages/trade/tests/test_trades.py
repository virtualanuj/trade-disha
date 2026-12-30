"""What a paper trade is checked against: its id, and its target and stop either side of the
price (spec §28)."""

from __future__ import annotations

import string

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.signal_common import Direction, round_levels
from tradedisha.trade.paper_trade import MANUAL_SIGNAL_ID, check_levels


def test_the_manual_id_can_never_be_a_signal_id() -> None:
    # signal ids are uuid4().hex[:12]: twelve hex digits
    assert len(MANUAL_SIGNAL_ID) != 12 or set(MANUAL_SIGNAL_ID) - set(string.hexdigits)
    assert set(MANUAL_SIGNAL_ID) - set(string.hexdigits)


@pytest.mark.parametrize(
    ("direction", "price", "target", "stop", "ok"),
    [
        ("BUY_CE", 100.0, 120.0, 90.0, True),
        ("BUY_CE", 100.0, 100.0, 90.0, False),
        ("BUY_CE", 100.0, 120.0, 100.0, False),
        ("BUY_FUT", 1000.0, 1010.0, 990.0, True),
        ("SELL_FUT", 1000.0, 990.0, 1010.0, True),
        ("SELL_FUT", 1000.0, 1010.0, 990.0, False),
    ],
)
def test_check_levels(
    direction: Direction, price: float, target: float, stop: float, ok: bool
) -> None:
    assert (check_levels(direction, price, target, stop) is None) == ok


@given(
    entry=st.floats(min_value=0.1, max_value=500_000.0),
    up=st.floats(min_value=0.0, max_value=1_000.0),
    down=st.floats(min_value=0.0, max_value=1_000.0),
    direction=st.sampled_from(["BUY_CE", "BUY_PE", "BUY_FUT", "SELL_FUT"]),
)
def test_rounded_levels_are_on_the_tick_and_bracket_the_entry(
    entry: float, up: float, down: float, direction: Direction
) -> None:
    entry = round(entry, 2)
    tick = 0.05
    if direction in {"BUY_FUT", "SELL_FUT"}:
        tick = 1.0
        # a future is priced in thousands (an option can be paise); above the largest move,
        # so a short's target stays above zero
        entry = max(entry, 2_000.0)
    short = direction == "SELL_FUT"
    target = entry - up if short else entry + up
    stop = entry + down if short else max(0.05, entry - down)
    t, s = round_levels(direction, entry, target, stop, tick)
    for level in (t, s):
        assert level / tick == pytest.approx(round(level / tick), abs=1e-6)
        assert level == round(level, 2)
    assert check_levels(direction, entry, t, s) is None
