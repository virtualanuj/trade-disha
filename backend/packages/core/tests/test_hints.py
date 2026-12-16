"""Trade hints: book profit, cut loss or hold an open paper trade (enhancement 64)."""

from __future__ import annotations

from datetime import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.aggregator import Label
from tradedisha.core.engine.hints import HintInputs, HintKind, trade_hint
from tradedisha.core.parameters.model import Hints

P = Hints()  # target_share 0.8, stop_share 0.6, giveback_share 0.5, giveback_min_share 0.4,
# square_off_minutes 10


def _long(
    price: float,
    *,
    best: float | None = None,
    label: Label | None = "Bullish",
    minutes_left: float | None = None,
    cost: float = 0.0,
) -> HintInputs:
    """A bought call: entry 100, target 130, stop 85 (or a long future: same numbers)."""
    return HintInputs(
        side=1,
        bullish=True,
        entry=100.0,
        price=price,
        target=130.0,
        stop=85.0,
        best=max(price, 100.0) if best is None else best,
        cost_per_unit=cost,
        bias_label=label,
        minutes_left=minutes_left,
    )


@pytest.mark.parametrize(
    ("inputs", "kind", "reason"),
    [
        # in profit
        (_long(110), "HOLD", "In profit; bias still Bullish"),
        (_long(124), "BOOK_PROFIT", "Past 80% of the way to target"),
        (_long(108, best=120), "BOOK_PROFIT", "Gave back 50%+ of its best move"),
        (_long(116, best=120), "HOLD", "In profit; bias still Bullish"),  # gave back 20%
        (_long(104, best=110), "HOLD", "In profit; bias still Bullish"),  # best too small
        (_long(110, label="Neutral"), "BOOK_PROFIT", "Bias turned Neutral"),
        (_long(110, label="Bearish"), "BOOK_PROFIT", "Bias reversed to Bearish"),
        (_long(110, label=None), "HOLD", "In profit"),  # no bias yet
        (_long(110, minutes_left=8), "BOOK_PROFIT", "Square-off near"),
        (_long(110, minutes_left=11), "HOLD", "In profit; bias still Bullish"),
        # the cost decides "in profit": 102 less 3 a unit is a loss
        (_long(102, cost=3.0, label="Bearish"), "CUT_LOSS", "Bias reversed to Bearish"),
        # in loss
        (_long(95), "HOLD", "Bias still Bullish; stop 85"),
        (_long(91), "CUT_LOSS", "Past 60% of the way to stop"),
        (_long(95, label="Bearish"), "CUT_LOSS", "Bias reversed to Bearish"),
        (_long(95, label="Neutral"), "HOLD", "Bias Neutral; stop 85"),
        (_long(95, label="Neutral", minutes_left=5), "CUT_LOSS", "Square-off near"),
        (_long(95, minutes_left=5), "HOLD", "Bias still Bullish; stop 85"),
        (_long(95, label=None), "HOLD", "Stop 85"),
    ],
)
def test_the_hint_for_a_long_trade(inputs: HintInputs, kind: HintKind, reason: str) -> None:
    h = trade_hint(inputs, P)
    assert (h.kind, h.reason) == (kind, reason)


def test_the_square_off_reason_names_its_time() -> None:
    x = _long(110, minutes_left=8)._replace(square_off_at=time(15, 15))
    assert trade_hint(x, P).reason == "Square-off at 15:15"


def test_a_bought_put_is_backed_by_a_bearish_bias() -> None:
    # a put is bought (side +1) on a bearish view
    put = HintInputs(
        side=1,
        bullish=False,
        entry=100.0,
        price=110.0,
        target=130.0,
        stop=85.0,
        best=110.0,
        cost_per_unit=0.0,
        bias_label="Bearish",
        minutes_left=None,
    )
    assert trade_hint(put, P).kind == "HOLD"
    assert trade_hint(put._replace(bias_label="Bullish"), P).reason == "Bias reversed to Bullish"


def test_a_short_future_profits_as_the_price_falls() -> None:
    short = HintInputs(
        side=-1,
        bullish=False,
        entry=100.0,
        price=76.0,  # 24 of 30 down to the target
        target=70.0,
        stop=115.0,
        best=76.0,
        cost_per_unit=0.0,
        bias_label="Bearish",
        minutes_left=None,
    )
    assert trade_hint(short, P).reason == "Past 80% of the way to target"
    assert trade_hint(short._replace(price=109.0, best=100.0), P).reason == (
        "Past 60% of the way to stop"
    )
    assert trade_hint(short._replace(price=92.0, best=80.0), P).reason == (
        "Gave back 50%+ of its best move"
    )


@given(
    price=st.floats(50, 200),
    best=st.floats(50, 200),
    label=st.sampled_from(["Bullish", "Neutral", "Bearish", None]),
    minutes_left=st.one_of(st.none(), st.floats(0, 400)),
    side=st.sampled_from([1, -1]),
)
def test_every_input_gets_a_hint_with_a_reason(
    price: float, best: float, label: Label | None, minutes_left: float | None, side: int
) -> None:
    target, stop = (130.0, 85.0) if side == 1 else (70.0, 115.0)
    h = trade_hint(
        HintInputs(side, side == 1, 100.0, price, target, stop, best, 0.0, label, minutes_left),
        P,
    )
    assert h.kind in ("BOOK_PROFIT", "CUT_LOSS", "HOLD")
    assert h.reason
