"""Bullion signals (spec §25): a long or short MCX future, its gates, its life, and the pause
around US data releases."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tradedisha.bullion.engine.signals import future_levels
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.bullion import CPI, GOLD_KEY, SILVER_KEY, SignalHarness, at
from tradedisha.testsupport.bullion_params import bullion_params
from tradedisha.testsupport.clock import M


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


@pytest.mark.parametrize(
    ("late_s", "reason"),
    [(0, None), (14, None), (16, "feed_down"), (300, "feed_down")],
)
def test_a_minute_evaluated_long_after_it_was_due_fires_nothing(
    tmp_path: Path, late_s: int, reason: str | None
) -> None:
    """After an outage the first tick closes every minute missed at once, and each is then
    evaluated (spec §5.3). MCX is live again, but those biases are of prices minutes old."""
    due = at(20, 1, 20)  # the minute from 20:00, at the tests' offset of 20 s
    h = SignalHarness(tmp_path, now=due + late_s * 1000)
    assert h.params.bullion.eval_offset_seconds == 20
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7, minute_ts=at(20, 0))
    assert h.engine.gates["GOLD"].reason == reason
    assert ("GOLD" in h.engine.active) == (reason is None)


def test_a_waiting_signal_is_not_reversed_by_a_minute_evaluated_late(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7, minute_ts=at(20, 0))
    h.now = at(20, 4, 30)
    h.evaluate("GOLD", -0.7, minute_ts=at(20, 1))  # due at 20:02:20, closed in a catch-up
    assert h.engine.active["GOLD"].direction == "BUY_FUT"
    assert [s.status for s in h.fired] == ["active"]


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


def test_signals_stop_when_the_intraday_day_ends(tmp_path: Path) -> None:
    """Half an hour before MCX closes on the shipped times (23:30 here), spec §28.1."""
    h = SignalHarness(tmp_path, now=at(20, 0))
    shipped = BullionParams()
    assert h.engine.within_hours(at(22, 59, 59), shipped)
    assert not h.engine.within_hours(at(23, 0), shipped)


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


def test_bullion_levels_are_whole_rupees() -> None:
    p = bullion_params()
    assert future_levels("SELL_FUT", 135_000.4, p) == (134_460.0, 135_270.0)  # .398, .401


def test_a_bullion_short_follows_the_future(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.price(SILVER_KEY, 170_000.0)
    h.evaluate("SILVER", -0.7)
    s = h.engine.active["SILVER"]  # 170,000 / 169,320 / 170,340
    h.price(SILVER_KEY, 169_000.0)
    live = h.engine.live(s)
    assert live is not None
    assert (live.ltp, live.target, live.stop) == (169_000.0, 168_324.0, 169_338.0)


# -- the entry ceiling -------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        (0.59, "below_threshold"),
        (0.60, None),
        (-0.80, None),  # the ceiling itself fires
        (0.81, "above_ceiling"),
        (-0.90, "above_ceiling"),
    ],
)
def test_a_bullion_signal_fires_only_with_the_bias_inside_its_range(
    tmp_path: Path, value: float, reason: str | None
) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    h.bullion(entry_ceiling=0.80)
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", value)
    assert h.engine.gates["GOLD"].reason == reason
    assert ("GOLD" in h.engine.active) == (reason is None)


def test_with_no_ceiling_set_the_strongest_bullion_bias_still_fires(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20))
    assert h.params.bullion.entry_ceiling == 1.0
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 1.0)
    s = h.engine.active["GOLD"]
    assert (s.shadow, s.above_ceiling) == (False, False)


def test_the_ceilings_own_bullion_engine_fires_only_above_it(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20), above_ceiling=True)
    h.bullion(entry_ceiling=0.80)
    h.price(GOLD_KEY, 135_000.0)
    h.price(SILVER_KEY, 170_000.0)
    h.evaluate("GOLD", 0.7)  # the live engine's to fire
    assert "GOLD" not in h.engine.active

    h.evaluate("GOLD", 0.9)
    h.evaluate("SILVER", -0.85)
    long, short = h.engine.active["GOLD"], h.engine.active["SILVER"]
    assert (long.direction, long.shadow, long.above_ceiling) == ("BUY_FUT", True, True)
    assert (short.direction, short.shadow, short.above_ceiling) == ("SELL_FUT", True, True)
    assert (long.target_price, long.stop_price) == (135_540.0, 134_730.0)  # the real levels

    h.now = long.expires_at  # it lapses like any other
    h.engine.tick(h.now)
    assert h.engine.active == {}
    assert {s.status for s in h.fired[-2:]} == {"lapsed"}


def test_with_no_ceiling_set_its_bullion_engine_never_fires(tmp_path: Path) -> None:
    h = SignalHarness(tmp_path, now=at(20, 1, 20), above_ceiling=True)
    h.price(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 1.0)
    assert h.engine.active == {}
    assert h.fired == []
