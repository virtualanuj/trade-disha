"""Bullion signals and paper trades (Milestone E6): MCX GOLD/SILVER futures, long or short."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BULLION_SECTION, Bullion, BullionParams, bullion_weights
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.engine.aggregator import BULLION_IDLE, aggregate
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.main import create_app
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.parameters.schema import FieldSpec, describe
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.parameters import NseParams, effective_group_weights
from tradedisha.testsupport.app import publish
from tradedisha.testsupport.bullion import (
    CPI,
    GOLD_KEY,
    SILVER_KEY,
    BiasHarness,
    M,
    SignalHarness,
    at,
    attach_desk,
    bullion_bias,
    bullion_of,
)
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings
from tradedisha.testsupport.trade import manager_of
from tradedisha.trade.parameters import Hints
from tradedisha.trade.trades import (
    PaperError,
    PaperTrade,
    PaperTradeManager,
    journal_stats,
)

# -- parameters ----------------------------------------------------------------------------


def _specs() -> dict[str, FieldSpec]:
    """Bullion's fields in the editor, by path."""
    p = ParameterSet({"bullion": BullionParams()})
    return {s.path: s for s in describe(p, [BULLION_SECTION])}


def test_bullion_parameters_have_mcx_session_defaults() -> None:
    b = BullionParams().bullion
    assert b.signals == "on"
    assert (b.first_signal_time, b.last_signal_time, b.square_off_time) == (
        time(9, 15),
        time(22, 45),
        time(23, 0),
    )
    assert b.eval_offset_seconds == 20
    assert b.target_pct > b.stop_pct > 0


def test_a_stored_version_without_bullion_still_loads() -> None:
    stored = BullionParams().model_dump(mode="json")
    del stored["bullion"]
    assert BullionParams.model_validate(stored).bullion == Bullion()


@pytest.mark.parametrize(
    "change",
    [
        {"neutral_band": 0.7, "entry_threshold": 0.6},
        {"last_signal_time": "23:10"},  # after the square-off
        {"first_signal_time": "23:00", "last_signal_time": "22:45"},
        {"eval_offset_seconds": 55},
    ],
)
def test_bullion_parameters_reject_inconsistent_values(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Bullion.model_validate({**Bullion().model_dump(mode="json"), **change})


def test_bullion_fields_reach_the_editor() -> None:
    specs = _specs()
    assert specs["bullion.bullion.signals"].kind == "choice"
    assert specs["bullion.bullion.square_off_time"].kind == "time"
    assert specs["bullion.bullion.eval_offset_seconds"].kind == "integer"
    assert all(s.help for s in specs.values() if s.group == "bullion.bullion")


# -- aggregator ----------------------------------------------------------------------------


def _trend(score: float, name: str = "ema_cross") -> IndicatorResult:
    return IndicatorResult(name, "trend", score, "")


def test_trend_only_weights_let_a_full_trend_reach_the_ends() -> None:
    p = BullionParams()
    results = [_trend(1.0), _trend(1.0, "vwap_position"), _trend(1.0, "supertrend")]
    index = effective_group_weights(NseParams(), is_expiry_day=False)
    assert aggregate(results, weights=index, neutral_band=0.2).bias == pytest.approx(0.4)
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


def test_bullion_weights_share_the_bias_out() -> None:
    p = BullionParams()
    assert bullion_weights(p) == pytest.approx(
        {"trend": 0.45, "oi": 0.15, "premium": 0.0, "flow": 0.15, "macro": 0.10, "options": 0.15}
    )


def test_a_warming_group_gives_its_share_to_the_live_ones() -> None:
    p = BullionParams()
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


def test_bullion_weights_must_leave_trend_a_share() -> None:
    with pytest.raises(ValidationError, match="leave trend a share"):
        Bullion(oi_weight=0.5, flow_weight=0.4, macro_weight=0.1)


def test_the_neutral_band_override_sets_the_label() -> None:
    b = aggregate(
        [_trend(0.3)],
        weights=bullion_weights(BullionParams()),
        neutral_band=0.35,
    )
    assert b.label == "Neutral"


@given(st.lists(st.floats(-1, 1), min_size=0, max_size=3))
def test_trend_only_bias_stays_in_bounds(scores: list[float]) -> None:
    b = aggregate(
        [_trend(s) for s in scores],
        weights=bullion_weights(BullionParams()),
        neutral_band=0.2,
    )
    assert -1.0 <= b.bias <= 1.0
    assert 0 <= b.strength <= 100


# -- bias engine and its offset -------------------------------------------------------------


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


# -- signals -----------------------------------------------------------------------------------


def test_a_bullish_gold_bias_fires_a_long_future(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7, minute_ts=at(20, 0))

    s = h.engine.active["GOLD"]
    assert (s.direction, s.instrument_key, s.trading_symbol) == (
        "BUY_FUT",
        GOLD_KEY,
        "GOLD FUT 04 DEC 26",
    )
    assert (s.minute_ts, s.ts_fired) == (at(20, 0), at(20, 1, 20))  # fired at evaluation time
    assert s.entry_price == 135_000.0
    assert (s.target_price, s.stop_price) == (135_540.0, 134_730.0)  # +0.40 %, -0.20 %
    assert (s.strike, s.expiry, s.lot_size) == (0.0, "2026-12-04", 100)  # ₹ per point per lot
    assert s.expires_at == at(20, 1, 20) + 300_000
    assert s.config_version == 1
    assert h.engine.gates["GOLD"].fired
    assert h.fired == [s]


def test_a_bearish_silver_bias_fires_a_short_with_target_below(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.price(SILVER_KEY, 170_000.0)
    h.evaluate("SILVER", -0.65)

    s = h.engine.active["SILVER"]
    assert s.direction == "SELL_FUT"
    assert (s.target_price, s.stop_price) == (169_320.0, 170_340.0)
    assert s.lot_size == 30


def test_a_signal_records_the_spread_and_the_side_of_the_quote_it_would_cross(
    tmp_path: Path,
) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    quoted = Tick(key=GOLD_KEY, ts=h.now, ltp=135_000.0, bid=134_973.0, ask=135_027.0)
    h.tracker.on_tick(StampedTick(quoted, h.now))
    h.evaluate("GOLD", 0.7)
    long = h.engine.active["GOLD"]
    assert (long.entry_ask, long.spread_pct) == (135_027.0, 0.04)  # 54 on 1,35,000

    h.price(SILVER_KEY, 170_000.0)  # no quote: nothing to record
    h.evaluate("SILVER", 0.7)
    assert (h.engine.active["SILVER"].entry_ask, h.engine.active["SILVER"].spread_pct) == (
        None,
        None,
    )


@pytest.mark.parametrize(
    ("now", "value", "live", "signals", "reason"),
    [
        (at(20, 1, 20), 0.55, True, "on", "below_threshold"),
        (at(9, 10), 0.8, True, "on", "outside_hours"),  # MCX open, before 09:15
        (at(22, 45), 0.8, True, "on", "outside_hours"),  # the last-signal cut-off
        (at(23, 40), 0.8, True, "on", "outside_hours"),  # MCX closed
        (at(12, 0, day=date(2026, 11, 14)), 0.8, True, "on", "outside_hours"),  # Saturday
        (at(20, 1, 20), 0.8, False, "on", "feed_down"),  # bullion prices stale
        (at(20, 1, 20), 0.8, True, "off", "disabled"),
    ],
)
def test_bullion_gates(
    tmp_path: Path, now: int, value: float, live: bool, signals: str, reason: str
) -> None:
    h = SignalHarness(tmp_path, now=now)
    h.live = live
    h.params = h.params.model_copy(
        update={"bullion": h.params.bullion.model_copy(update={"signals": signals})}
    )
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", value)
    assert "GOLD" not in h.engine.active
    assert h.engine.gates["GOLD"].reason == reason


def test_the_hours_gate_judges_the_moment_it_is_given(tmp_path: Path) -> None:
    """Not the clock's own now: a moment in hours is in hours whatever the clock reads."""
    h = SignalHarness(tmp_path, now=at(23, 40))  # the clock reads MCX closed
    assert h.engine.within_hours(at(20, 1, 20), h.params)
    h.now = at(20, 1, 20)  # the clock reads MCX open
    assert not h.engine.within_hours(at(23, 40), h.params)


def test_no_price_yet_means_no_signal(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.evaluate("GOLD", 0.8)
    assert h.engine.gates["GOLD"].reason == "no_price"


def test_one_active_signal_per_metal_then_lapse_and_reversal(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.price(GOLD_KEY, 135_000.0)
    h.price(SILVER_KEY, 170_000.0)
    h.evaluate("GOLD", 0.7)
    h.now += M
    h.evaluate("SILVER", 0.7)  # the other metal is independent
    h.evaluate("GOLD", 0.8)
    assert set(h.engine.active) == {"GOLD", "SILVER"}
    assert h.engine.gates["GOLD"].reason == "active_exists"

    h.now = h.engine.active["GOLD"].expires_at  # GOLD's TTL is up; SILVER's is not
    h.engine.tick(h.now)
    assert set(h.engine.active) == {"SILVER"}
    assert h.fired[-1].status == "lapsed"
    assert h.fired[-1].index == "GOLD"

    h.evaluate("SILVER", 0.1)  # inside the neutral band: reversed
    assert "SILVER" not in h.engine.active
    ended = h.fired[-1]
    assert (ended.index, ended.status) == ("SILVER", "reversed")


def test_rearm_needs_a_dip_before_the_same_side_fires_again(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.params = h.params.model_copy(
        update={"bullion": h.params.bullion.model_copy(update={"rearm_hysteresis": 0.2})}
    )
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    h.engine.mark_traded(h.engine.active["GOLD"].id, h.now)
    h.now += M
    h.evaluate("GOLD", 0.7)
    assert h.engine.gates["GOLD"].reason == "rearm"
    h.now += M
    h.evaluate("GOLD", 0.3)  # below 0.6 - 0.2
    h.now += M
    h.evaluate("GOLD", 0.7)
    assert h.engine.active["GOLD"].direction == "BUY_FUT"


# -- the US data-release pause (E18) -----------------------------------------------------------


def test_event_pause_parameters_default_to_signals_only() -> None:
    b = BullionParams().bullion
    assert (b.event_pause_before_minutes, b.event_pause_after_minutes) == (15, 15)
    assert (b.event_end_waiting, b.event_block_trades) == ("off", "off")
    specs = _specs()
    assert specs["bullion.bullion.event_end_waiting"].kind == "choice"
    assert specs["bullion.bullion.event_pause_before_minutes"].kind == "integer"


def test_a_stored_version_without_the_event_fields_loads_with_the_defaults() -> None:
    stored = BullionParams().model_dump(mode="json")
    for name in (
        "event_pause_before_minutes",
        "event_pause_after_minutes",
        "event_end_waiting",
        "event_block_trades",
    ):
        del stored["bullion"][name]
    assert BullionParams.model_validate(stored).bullion == Bullion()


@pytest.mark.parametrize(
    ("now", "before", "after", "reason"),
    [
        (at(19, 44, 59), 15, 15, None),  # fires: the window opens at 19:45
        (at(19, 45), 15, 15, "event_pause"),
        (at(20, 14, 59), 15, 15, "event_pause"),
        (at(20, 15), 15, 15, None),  # the window has closed
        (at(20, 0), 0, 0, None),  # both zero: no pause
        (at(20, 5), 0, 30, "event_pause"),
    ],
)
def test_a_us_release_pauses_bullion_signals(
    tmp_path: Path, now: int, before: int, after: int, reason: str | None
) -> None:
    h = SignalHarness(tmp_path, now=now, events=(CPI,))
    h.bullion(event_pause_before_minutes=before, event_pause_after_minutes=after)
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.8)
    assert h.engine.gates["GOLD"].reason == reason
    assert ("GOLD" in h.engine.active) is (reason is None)


def test_the_event_pause_sits_between_hours_and_the_feed(tmp_path: Path) -> None:
    late = UsEvent(at(22, 50), "Late release")
    h = SignalHarness(tmp_path, now=at(22, 46), events=(late,))
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.8)
    assert h.engine.gates["GOLD"].reason == "outside_hours"  # past 22:45, pause or not

    h = SignalHarness(tmp_path, now=at(20, 1), events=(CPI,))
    h.live = False
    h.evaluate("GOLD", 0.8)
    assert h.engine.gates["GOLD"].reason == "event_pause"  # named before the stale feed


@pytest.mark.parametrize(("end_waiting", "kept"), [("off", True), ("on", False)])
def test_a_waiting_signal_ends_at_the_window_only_when_switched_on(
    tmp_path: Path, end_waiting: str, kept: bool
) -> None:
    h = SignalHarness(tmp_path, now=at(19, 42), events=(CPI,))
    h.bullion(event_end_waiting=end_waiting)
    h.price(GOLD_KEY, 135_000.0)
    h.price(SILVER_KEY, 170_000.0)
    h.evaluate("GOLD", 0.8)
    h.evaluate("SILVER", -0.8)
    h.now = at(19, 44, 59)
    h.engine.tick(h.now)
    assert set(h.engine.active) == {"GOLD", "SILVER"}  # not yet

    h.now = at(19, 45)
    h.engine.tick(h.now)
    assert ("GOLD" in h.engine.active) is kept
    assert ("SILVER" in h.engine.active) is kept
    if not kept:
        assert {(s.index, s.status, s.status_ts) for s in h.fired[-2:]} == {
            ("GOLD", "lapsed", at(19, 45)),
            ("SILVER", "lapsed", at(19, 45)),
        }


def test_an_evaluation_in_the_window_also_ends_a_waiting_signal(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(19, 42), events=(CPI,))
    h.bullion(event_end_waiting="on")
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.8)
    h.now = at(19, 45, 20)
    h.evaluate("GOLD", 0.8)
    assert "GOLD" not in h.engine.active
    assert h.fired[-1].status == "lapsed"
    assert h.engine.gates["GOLD"].reason == "event_pause"  # and nothing new fires


# -- paper trades ------------------------------------------------------------------------------


def test_a_short_future_profits_when_the_price_falls(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    t = h.short_silver()
    assert (t.direction, t.qty, t.lots) == ("SELL_FUT", 30, 1)  # ₹30 per point per lot
    assert t.pnl_at(169_900.0)[0] == 3_000.0
    assert t.pnl_at(170_100.0)[0] == -3_000.0

    h.now += 5_000
    h.tick(SILVER_KEY, 169_800.0)  # moving its way, short of the target
    assert t.id in h.paper.open_trades
    h.tick(SILVER_KEY, 169_320.0)  # the target is below the entry for a short
    closed = h.trades[-1]
    assert (closed.exit_reason, closed.exit_price, closed.gross) == ("TARGET", 169_320.0, 20_400.0)


def test_a_short_future_stops_out_above_entry(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 170_340.0)
    assert (h.trades[-1].exit_reason, h.trades[-1].gross) == ("STOP", -10_200.0)


def test_gold_point_value_and_a_cost_that_scales_with_value(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    t = h.paper.open(h.engine.active["GOLD"].id)
    assert t.qty == 100
    # ₹60 fixed + 0.012 % of the round trip (135,000 x 100 x 2 = ₹2.7 Cr) = 60 + 3,240
    assert t.cost == 3_300.0
    h.now += 5_000
    h.tick(GOLD_KEY, 135_540.0)
    assert (h.trades[-1].exit_reason, h.trades[-1].gross, h.trades[-1].net) == (
        "TARGET",
        54_000.0,
        50_700.0,
    )


def test_bullion_trades_square_off_at_23_00_on_mcx_time(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(22, 40))
    t = h.short_silver()
    h.now = at(22, 59, 59)
    h.paper.tick(h.now)
    assert t.id in h.paper.open_trades  # NSE has been closed for hours; MCX has not
    h.now = at(23, 0)
    h.paper.tick(h.now)
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


def test_no_bullion_entry_after_the_bullion_square_off(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(22, 44))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    h.now = at(23, 0)
    with pytest.raises(PaperError, match="square-off"):
        h.paper.open(h.engine.active["GOLD"].id)


def test_each_manager_restores_only_its_own_trades(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(14, 0))
    gold = h.short_silver()  # a bullion trade, open, from 14:00
    nse_like = replace(gold, id="nse1", index="NIFTY", direction="BUY_CE", signal_id="x")
    h.paper.store.upsert(nse_like)

    assert set(h._manager().open_trades) == {gold.id}  # a restart of the bullion manager
    nse = PaperTradeManager(
        clock=h.mcx,
        params=NseParams,
        hints=Hints,
        rules=index_rules(),
        conn=h.conn,
        signals=h.engine,
        price=h.prices.get,
        feed_live=lambda: True,
        enforce_hours=True,
    )
    assert set(nse.open_trades) == {"nse1"}


def test_an_opposing_bullion_bias_flags_the_trade(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    t = h.short_silver()
    h.paper.on_bias(bullion_bias("SILVER", at(20, 2), 0.5))
    assert h.paper.open_trades[t.id].warning == "bias_reversed"
    h.paper.on_bias(bullion_bias("GOLD", at(20, 2), -0.5))  # the other metal: no effect
    h.paper.on_bias(bullion_bias("SILVER", at(20, 3), -0.5))
    assert h.paper.open_trades[t.id].warning is None


@pytest.mark.parametrize("block", ["off", "on"])
def test_opening_a_trade_in_the_window_is_refused_only_when_switched_on(
    tmp_path: Path, block: str
) -> None:
    h = PaperHarness(tmp_path, now=at(19, 40), events=(CPI,))
    h.bullion(event_block_trades=block, signal_ttl_seconds=3600)  # it waits to 20:40
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    signal_id = h.engine.active["GOLD"].id
    h.now = at(19, 50)
    if block == "on":
        with pytest.raises(PaperError, match="paused around US data: CPI 20:00"):
            h.paper.open(signal_id)
        h.now = at(20, 15)  # the window has closed
    assert h.paper.open(signal_id).index == "GOLD"


def test_an_open_trade_runs_to_its_target_inside_the_window(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(19, 40), events=(CPI,))
    h.bullion(event_end_waiting="on", event_block_trades="on")
    t = h.short_silver()
    h.now = at(20, 0)
    h.paper.tick(h.now)
    h.tick(SILVER_KEY, 169_320.0)
    closed = h.trades[-1]
    assert (closed.id, closed.exit_reason) == (t.id, "TARGET")


# -- journal -----------------------------------------------------------------------------------


def _closed(index: str, net: float) -> PaperTrade:
    base = PaperTrade(
        id=f"{index}{net}",
        signal_id="s",
        index=index,
        instrument_key="k",
        trading_symbol="t",
        direction="BUY_FUT" if index in {"GOLD", "SILVER"} else "BUY_CE",
        strike=0.0,
        expiry="2026-12-04",
        lots=1,
        qty=1,
        signal_entry=1.0,
        entry_price=1.0,
        entry_ts=0,
        slippage=0.0,
        target_price=2.0,
        stop_price=0.5,
        cost=0.0,
    )
    return replace(base, status="closed", exit_ts=60_000, gross=net, net=net, exit_reason="TARGET")


def test_journal_keeps_bullion_out_of_overall() -> None:
    trades = [_closed("NIFTY", 500.0), _closed("GOLD", 9_000.0), _closed("SILVER", -2_000.0)]
    stats = {s.scope: s for s in journal_stats(trades)}
    assert list(stats) == ["overall", "NIFTY", "bullion", "GOLD", "SILVER"]
    assert (stats["overall"].trades, stats["overall"].net_total) == (1, 500.0)
    assert (stats["bullion"].trades, stats["bullion"].net_total) == (2, 7_000.0)


# -- through the API ---------------------------------------------------------------------------


def test_a_bullion_signal_is_traded_and_closed_through_the_api(client: TestClient) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    assert client.portal is not None
    tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
    client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
    desk.signals.on_bias(
        bullion_bias("GOLD", now - M, 0.8), now
    )  # synthetic feed: hours not enforced

    active = {s["index"]: s for s in client.get("/api/signals/active").json()}
    assert active["GOLD"]["direction"] == "BUY_FUT"
    gates = {g["index"]: g for g in client.get("/api/signals/gates").json()}
    assert gates["GOLD"]["fired"] is True

    r = client.post("/api/paper-trades", json={"signal_id": active["GOLD"]["id"]})
    assert r.status_code == 201, r.text
    trade = r.json()
    assert (trade["direction"], trade["qty"], trade["index"]) == ("BUY_FUT", 100, "GOLD")
    assert trade["id"] in manager_of(desk.book).open_trades
    index_paper = manager_of(nse_of(td.session).book)
    assert trade["id"] not in index_paper.open_trades

    closed = client.post(f"/api/paper-trades/{trade['id']}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["exit_reason"] == "MANUAL"

    scopes = [s["scope"] for s in client.get("/api/journal/stats").json()["stats"]]
    assert scopes[0] == "overall"
    assert scopes[-2:] == ["bullion", "GOLD"]
    assert all(r["index"] != "GOLD" for r in client.get("/api/signals/scorecard").json())


def test_bullion_ticks_and_candles_are_recorded_apart_from_nse(client: TestClient) -> None:
    td, _ = attach_desk(client)
    assert client.portal is not None
    day = td.clock.today()
    t0 = at(12, 0, day=day)  # noon: both minutes are in this day whenever the test runs
    for ts, ltp in ((t0, 135_000.0), (t0 + M, 135_010.0)):  # the second closes a minute
        tick = Tick(key=GOLD_KEY, ts=ts, ltp=ltp, volume=1, day_open=134_000.0)
        client.portal.call(td.session.tick_bus.publish, StampedTick(tick, ts))
    client.portal.call(td.session.bullion_tick_store.flush)
    client.portal.call(td.session.tick_store.flush)

    recorded = td.session.bullion_tick_store.read_day(day, [GOLD_KEY])
    assert [(t.ltp, t.day_open) for t in recorded] == [
        (135_000.0, 134_000.0),
        (135_010.0, 134_000.0),
    ]
    assert td.session.tick_store.read_day(day, [GOLD_KEY]) == []
    stored = td.session.candle_store.read(GOLD_KEY, t0, t0 + M)
    assert [c.close for c in stored] == [135_000.0]

    before = client.get("/api/data/usage").json()["tick_rows"]
    assert before >= 2  # the Data panel counts bullion ticks too


def test_hello_carries_bullion_bias_and_signals(client: TestClient) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    assert client.portal is not None
    tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
    client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
    desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
    desk.bias.latest["GOLD"] = bullion_bias("GOLD", now - M, 0.8)

    with client.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())["payload"]
    assert "GOLD" in {b["index"] for b in hello["bias"]}
    assert "GOLD" in {s["index"] for s in hello["signals_active"]}
    assert "GOLD" in {g["index"] for g in hello["gates"]}


def test_a_closed_minute_reaches_the_sessions_bias_listeners(client: TestClient) -> None:
    """Candle close, the desk's evaluation, then out to the page, which listens there."""
    td, desk = attach_desk(client)
    assert client.portal is not None
    heard: list[tuple[str, int]] = []
    td.session.bias_listeners.append(lambda b: heard.append((b.index, b.minute_ts)))
    t0 = at(12, 0, day=td.clock.today())
    for ts, ltp in ((t0, 135_000.0), (t0 + M, 135_010.0)):  # the second closes a minute
        publish(client, Tick(key=GOLD_KEY, ts=ts, ltp=ltp, volume=1))
    client.portal.call(desk.housekeeping, t0 + 3 * M)  # past any evaluation offset
    assert heard == [("GOLD", t0)]


def test_the_desks_timer_lapses_a_signal_whose_time_is_up(client: TestClient) -> None:
    _, desk = attach_desk(client)
    assert client.portal is not None
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0))
    desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
    signal = desk.signals.active["GOLD"]

    client.portal.call(desk.housekeeping, signal.expires_at - 1)
    assert "GOLD" in desk.signals.active
    client.portal.call(desk.housekeeping, signal.expires_at)
    assert "GOLD" not in desk.signals.active
    assert client.get(f"/api/signals/{signal.id}").json()["status"] == "lapsed"


def test_index_engines_ignore_bullion_bias(client: TestClient) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
    assert client.portal is not None
    client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
    desk._on_bias(bullion_bias("GOLD", now - M, 0.9))  # reaches every bias listener, as live

    for engine in (nse_of(td.session).signals, nse_of(td.session).shadow_signals):
        assert engine is not None
        assert "GOLD" not in engine.gates
        assert "GOLD" not in engine.active
    gates = [g["index"] for g in client.get("/api/signals/gates").json()]
    assert gates.count("GOLD") == 1


def _events_client(settings: FullSettings, tmp_path: Path, text: str) -> TestClient:
    f = tmp_path / "us-events.txt"
    f.write_text(text)
    return TestClient(create_app(settings.model_copy(update={"us_events_file": f})))


def test_the_session_reads_the_us_events_file(settings: FullSettings, tmp_path: Path) -> None:
    now = epoch_ms_now()
    release = ms_to_ist(now).strftime("%Y-%m-%d %H:%M")
    with _events_client(settings, tmp_path, f"{release}  CPI\n") as client:
        td, desk = attach_desk(client)
        assert [e.label for e in bullion_of(td.session).us_events] == ["CPI"]
        assert client.portal is not None
        tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
        client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
        desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
        assert desk.signals.gates["GOLD"].reason == "event_pause"


def test_a_bad_us_events_file_leaves_bullion_running_without_a_pause(
    settings: FullSettings, tmp_path: Path
) -> None:
    with _events_client(settings, tmp_path, "tomorrow at seven: CPI\n") as client:
        td, desk = attach_desk(client)
        assert bullion_of(td.session).us_events == ()
        now = epoch_ms_now()
        assert client.portal is not None
        tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
        client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
        desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
        assert desk.signals.gates["GOLD"].fired
