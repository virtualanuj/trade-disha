"""The bullion bias (spec §26): what each group weighs, what the votes read, and when each
minute is evaluated."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.parameters import BullionParams, bullion_weights
from tradedisha.core.engine.aggregator import BULLION_IDLE, aggregate
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.store.db import connect
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    GOLDM_KEY,
    SILVER_KEY,
    BiasHarness,
    at,
    bullion_contracts,
    rising_candles,
)
from tradedisha.testsupport.bullion_params import bullion_params
from tradedisha.testsupport.clock import M


def _trend(score: float, name: str = "ema_cross") -> IndicatorResult:
    return IndicatorResult(name, "trend", score, "")


def test_trend_only_weights_let_a_full_trend_reach_the_ends() -> None:
    p = bullion_params()
    results = [_trend(1.0), _trend(1.0, "vwap_position"), _trend(1.0, "supertrend")]
    b = aggregate(
        results,
        weights=bullion_weights(p),
        neutral_band=0.15,
        idle_groups=BULLION_IDLE,
    )
    assert b.bias == pytest.approx(1.0)  # no OI, flow or macro reading: trend carries it all
    assert b.label == "Bullish"
    assert b.group_weights == pytest.approx(
        {"trend": 1.0, "oi": 0.0, "premium": 0.0, "flow": 0.0, "macro": 0.0, "options": 0.0}
    )


def test_a_warming_group_gives_its_share_to_the_live_ones() -> None:
    p = bullion_params()
    results = [
        _trend(1.0),
        IndicatorResult("futures_oi", "oi", -1.0, ""),
        IndicatorResult("net_volume", "flow", 0.0, "", "warming"),
        IndicatorResult("usd_inr", "macro", 0.0, "", "warming"),
    ]
    b = aggregate(
        results,
        weights=bullion_weights(p),
        neutral_band=p.bullion.neutral_band,
        idle_groups=BULLION_IDLE,
    )
    # flow's 0.15, macro's 0.10 and the options' 0.15 go to trend and OI in proportion
    # (0.45 : 0.15)
    assert b.group_weights == pytest.approx(
        {"trend": 0.75, "oi": 0.25, "premium": 0.0, "flow": 0.0, "macro": 0.0, "options": 0.0}
    )
    assert b.bias == pytest.approx(0.75 - 0.25)


def test_the_neutral_band_override_sets_the_label() -> None:
    b = aggregate(
        [_trend(0.3)],
        weights=bullion_weights(bullion_params()),
        neutral_band=0.35,
    )
    assert b.label == "Neutral"


@given(st.lists(st.floats(-1, 1), min_size=0, max_size=3))
def test_trend_only_bias_stays_in_bounds(scores: list[float]) -> None:
    b = aggregate(
        [_trend(s) for s in scores],
        weights=bullion_weights(bullion_params()),
        neutral_band=0.2,
    )
    assert -1.0 <= b.bias <= 1.0
    assert 0 <= b.strength <= 100


def test_bullion_bias_adds_the_rupee_when_there_is_a_reading(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    h.engine = BullionBiasEngine(
        tracker=h.tracker,
        params=lambda: h.params,
        conn=h.conn,
        macro=lambda _m: [IndicatorResult("usd_inr", "macro", -1.0, "USD/INR -0.20%")],
    )
    b = h.engine.evaluate("GOLD", h.seed("GOLD", GOLD_KEY)).bias
    # OI and flow warming, no options: their 0.45 goes to trend and macro in proportion
    # (0.45 : 0.10)
    assert b.group_weights["macro"] == pytest.approx(0.10 / 0.55)
    assert b.group_weights["trend"] == pytest.approx(0.45 / 0.55)
    weighted = [c.result.name for c in b.contributions if c.weight > 0]
    assert weighted[-1] == "usd_inr"


def test_backfilled_bullion_bias_is_trend_only_and_stored_per_metal(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    last = h.seed("GOLD", GOLD_KEY)  # backfilled candles: no OI, book or trade sides
    b = h.engine.evaluate("GOLD", last)
    assert b.index == "GOLD"
    assert [(c.result.name, c.result.quality) for c in b.bias.contributions] == [
        ("ema_cross", "ok"),
        ("vwap_position", "ok"),
        ("supertrend", "ok"),
        ("futures_oi", "warming"),
        ("net_volume", "warming"),
        ("book_imbalance", "warming"),
        ("peer_metal", "warming"),  # no SILVER candles
    ]
    assert b.bias.bias > 0.6  # a steady climb: every trend vote is bullish
    assert b.bias.group_weights == pytest.approx(
        {"trend": 1.0, "oi": 0.0, "premium": 0.0, "flow": 0.0, "macro": 0.0, "options": 0.0}
    )
    rows = h.conn.execute("SELECT idx, minute_ts FROM bias_minutes").fetchall()
    assert [(r["idx"], r["minute_ts"]) for r in rows] == [("GOLD", last)]


def _live_minutes(h: BiasHarness, key: str, n: int, *, base: float, ease_at: int) -> None:
    """n minutes of ticks: price and OI climbing, every trade at the ask, a book leaning to
    the sell side until minute `ease_at`, when it turns to the buy side."""
    for i in range(n):
        t, px = at(19, 0) + i * M, base + i * 20
        tbq, tsq = (6000, 4000) if i == ease_at else (4000, 6000)
        quoted = Tick(
            key,
            t + 1000,
            px,
            volume=20 * i,
            oi=10_000 + 20 * i,
            bid=px - 1,
            ask=px + 1,
            tbq=tbq,
            tsq=tsq,
        )
        h.tracker.on_tick(StampedTick(quoted, t))
        h.tracker.on_tick(StampedTick(Tick(key, t + 30_000, px + 1, volume=20 * i + 10), t))


def test_live_bullion_bias_reads_positioning_flow_and_the_other_metal(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    _live_minutes(h, GOLD_KEY, 40, base=135_000.0, ease_at=38)
    _live_minutes(h, SILVER_KEY, 40, base=170_000.0, ease_at=38)
    b = h.engine.evaluate("GOLD", at(19, 38)).bias  # minute 39 is still open
    by = {c.result.name: c for c in b.contributions}
    assert list(by) == [
        "ema_cross", "vwap_position", "supertrend", "futures_oi",
        "net_volume", "book_imbalance", "peer_metal",
    ]  # fmt: skip
    assert {c.result.quality for c in b.contributions} == {"ok"}
    # every group live but the options (no chain here): their share spread over the rest
    full = bullion_weights(h.params)
    rest = 1 - full["options"]
    expected = {g: (0.0 if g == "options" else w / rest) for g, w in full.items()}
    assert b.group_weights == pytest.approx(expected)
    assert by["futures_oi"].result.note.startswith("long build-up")
    assert by["futures_oi"].result.score == pytest.approx(1.0)
    assert by["net_volume"].result.score == pytest.approx(1.0)  # every trade at the ask
    assert by["book_imbalance"].result.score == pytest.approx(1.0)  # the lean turned
    assert by["peer_metal"].result.note.startswith("SILVER trend +")
    assert b.bias > 0.8


def test_bullion_bias_warms_up_on_few_candles(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    last = h.seed("SILVER", SILVER_KEY, n=3)
    b = h.engine.evaluate("SILVER", last)
    assert {c.result.quality for c in b.bias.contributions} >= {"warming"}
    assert abs(b.bias.bias) < 0.6


def test_a_candle_close_is_evaluated_only_after_the_offset(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=20)
    last = h.seed("GOLD", GOLD_KEY)
    close = last + M  # the instant that minute closed
    h.engine.queue("GOLD", last)

    assert h.engine.run_due(close + 500) == []
    assert h.engine.run_due(close + 19_999) == []
    done = h.engine.run_due(close + 20_000)
    assert [(b.index, b.minute_ts) for b in done] == [("GOLD", last)]
    assert h.out == done
    assert h.engine.run_due(close + 25_000) == []  # each minute is evaluated once


def test_offset_zero_runs_on_the_next_pass_and_a_change_applies_next_minute(
    tmp_path: Path,
) -> None:
    h = BiasHarness(tmp_path, offset=0)
    last = h.seed("GOLD", GOLD_KEY)
    h.engine.queue("GOLD", last)
    assert len(h.engine.run_due(last + M)) == 1

    h.engine.queue("SILVER", last)  # queued under offset 0 ...
    h.params = h.params.model_copy(
        update={"bullion": h.params.bullion.model_copy(update={"eval_offset_seconds": 30})}
    )
    assert len(h.engine.run_due(last + M)) == 1  # ... so it keeps that due time
    h.engine.queue("GOLD", last + M)  # the next minute takes the new offset
    assert h.engine.run_due(last + 2 * M + 29_000) == []
    assert len(h.engine.run_due(last + 2 * M + 30_000)) == 1


def test_each_evaluated_minute_adds_its_chart_lines(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    last = h.seed("GOLD", GOLD_KEY)
    for minute in (last - M, last):
        h.engine.evaluate("GOLD", minute)
    assert [line.minute_ts for line in h.engine.overlays["GOLD"]] == [last - M, last]


def test_bullion_candle_closes_reach_the_queue(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    h.engine.attach()  # listens to the tracker's own candle builder
    t0 = at(20, 0)
    h.tracker.on_tick(StampedTick(Tick(key=GOLD_KEY, ts=t0, ltp=135_000.0, volume=1), t0))
    h.tracker.on_tick(StampedTick(Tick(key=GOLD_KEY, ts=t0 + M, ltp=135_010.0, volume=2), t0))
    assert [(b.index, b.minute_ts) for b in h.engine.run_due(t0 + M)] == [("GOLD", t0)]


def test_a_mini_has_its_own_view_and_reads_the_other_metals_full_future(tmp_path: Path) -> None:
    t = BullionTracker(bullion_contracts())
    t0 = at(20, 1)
    t.seed("GOLDM", rising_candles(GOLDM_KEY, t0, 30))
    t.seed("SILVER", rising_candles(SILVER_KEY, t0, 30))
    seen: list[BiasComputed] = []
    engine = BullionBiasEngine(
        tracker=t, params=BullionParams, conn=connect(tmp_path / "b.sqlite"), on_bias=seen.append
    )
    b = engine.evaluate("GOLDM", t0 + 29 * M)
    assert b.index == "GOLDM"
    assert b.bias.bias > 0  # GOLDM's own climb
    names = [c.result.name for c in b.bias.contributions]
    assert "peer_metal" in names
    peer = next(c.result for c in b.bias.contributions if c.result.name == "peer_metal")
    assert peer.note.startswith("SILVER trend")  # the full future, not SILVERM
    assert peer.score > 0
