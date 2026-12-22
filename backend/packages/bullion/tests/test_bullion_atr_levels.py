"""ATR-sized target and stop for the bullion futures (E55): long and short, the floor and
cap, the fallback while warming, and a fill at another price."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.bullion.engine.signals import FUTURE_TICK
from tradedisha.core.engine.signal_common import Signal, rescale_levels
from tradedisha.core.market.candles import Candle
from tradedisha.testsupport.bullion import GOLD_KEY, SILVER_KEY, SignalHarness, at
from tradedisha.testsupport.clock import M


def _bars(key: str, n: int, price: float, rng: float) -> list[Candle]:
    """`n` flat closed minutes from 19:00, each `rng` rupees high to low: ATR = `rng`."""
    base = at(19, 0)
    return [
        Candle(key, base + i * M, price, price + rng / 2, price - rng / 2, price) for i in range(n)
    ]


def _fire(
    tmp_path: Path, key: str, metal: str, price: float, rng: float, bias: float, n: int = 20
) -> tuple[SignalHarness, Signal]:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    # pinned, so the arithmetic below does not move with the defaults (10 x, 0.4-1.2 %)
    h.bullion(atr_stop_mult=3.0, reward_risk=2.0, atr_min_stop_pct=0.15, atr_max_stop_pct=1.0)
    h.tracker.candles.seed(key, _bars(key, n, price, rng))
    h.price(key, price)
    h.evaluate(metal, bias, minute_ts=at(20, 0))
    return h, h.engine.active[metal]


def test_a_long_gold_stops_three_atrs_below_and_targets_twice_that(tmp_path: Path) -> None:
    _, s = _fire(tmp_path, GOLD_KEY, "GOLD", 135_000.0, 150.0, 0.7)  # ATR ₹150: stop ₹450
    assert s.target_basis == "atr"
    assert (s.stop_points, s.target_points, s.delta_used) == (450.0, 900.0, None)
    assert (s.stop_price, s.target_price) == (134_550.0, 135_900.0)


def test_a_short_silver_is_mirrored(tmp_path: Path) -> None:
    _, s = _fire(tmp_path, SILVER_KEY, "SILVER", 170_000.0, 160.0, -0.65)  # stop ₹480
    assert s.direction == "SELL_FUT"
    assert (s.stop_price, s.target_price) == (170_480.0, 169_040.0)


@pytest.mark.parametrize(
    ("rng", "dist"),
    [
        (20.0, 202.5),  # 3 x 20 = 60 is under 0.15 % of 135,000
        (900.0, 1_350.0),  # 3 x 900 = 2,700 is over 1 %
    ],
)
def test_the_stop_is_held_between_its_floor_and_cap(
    tmp_path: Path, rng: float, dist: float
) -> None:
    _, s = _fire(tmp_path, GOLD_KEY, "GOLD", 135_000.0, rng, 0.7)
    assert s.stop_points == pytest.approx(dist)
    assert s.target_points == pytest.approx(2 * dist)


def test_while_the_atr_warms_up_the_percentage_rule_applies(tmp_path: Path) -> None:
    _, s = _fire(tmp_path, GOLD_KEY, "GOLD", 135_000.0, 150.0, 0.7, n=5)
    assert (s.target_basis, s.target_price, s.stop_price) == ("pct", 135_540.0, 134_730.0)


def test_a_short_filled_at_another_price_keeps_its_rupee_distances(tmp_path: Path) -> None:
    _, s = _fire(tmp_path, SILVER_KEY, "SILVER", 170_000.0, 160.0, -0.65)
    assert rescale_levels(s, 169_900.0, None, FUTURE_TICK) == (168_940.0, 170_380.0)


def test_a_trade_by_hand_takes_the_atr_rule_too(tmp_path: Path) -> None:
    h, s = _fire(tmp_path, GOLD_KEY, "GOLD", 135_000.0, 150.0, 0.7)
    c = h.engine.manual_contract("GOLD", "SELL_FUT", None)
    assert c is not None
    assert h.engine.default_levels(c, 135_000.0) == (134_100.0, 135_450.0)
    assert s.stop_price == 134_550.0
