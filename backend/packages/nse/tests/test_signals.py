"""Signal lifecycle: fire, lapse, reversal, hours, feed gate, expiry-day points, re-arm."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tradedisha.core.engine.signal_common import Signal, round_to_tick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.greeks import bs_delta
from tradedisha.core.market.candles import Candle
from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse_params import nse_params
from tradedisha.testsupport.signals import ATR, EXPIRY, TODAY, IndexSignalHarness, at, spot_bars


def test_fires_buy_ce_with_pct_target_and_stop() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    assert s.direction == "BUY_CE"
    assert s.strike == 25_000
    assert s.trading_symbol.endswith("25000CE")
    assert (s.entry_price, s.target_price, s.stop_price) == (150.0, 195.0, 127.5)
    assert s.target_basis == "pct"
    assert s.expires_at == s.ts_fired + 300_000
    assert h.engine.store.get(s.id) is not None
    assert h.engine.gates["NIFTY"].fired is True


def test_below_threshold_and_active_exists_gates() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.3)
    assert "NIFTY" not in h.engine.active
    assert h.reason() == "below_threshold"
    h.minute(10, 1, 0.7)
    first = h.engine.active["NIFTY"]
    h.minute(10, 2, 0.8)
    assert h.engine.active["NIFTY"] is first
    assert h.reason() == "active_exists"


def test_lapses_after_ttl_then_refires_if_still_strong() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.7)
    first = h.engine.active["NIFTY"]
    h.engine.tick(first.expires_at - 1)
    assert h.engine.active["NIFTY"] is first
    h.engine.tick(first.expires_at)
    assert "NIFTY" not in h.engine.active
    assert h.events[-1].status == "lapsed"
    h.minute(10, 6, 0.7)
    second = h.engine.active["NIFTY"]
    assert second.id != first.id  # fresh signal at the next qualifying minute


def test_reversal_on_sign_flip_and_on_neutral() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.7)
    h.minute(10, 1, -0.65)  # flips: ends the CE signal and fires a PE one in the same minute
    statuses = [e.status for e in h.events]
    assert statuses == ["active", "reversed", "active"]
    assert h.engine.active["NIFTY"].direction == "BUY_PE"
    h.minute(10, 2, 0.1)  # neutral band: reversed, nothing fires
    assert "NIFTY" not in h.engine.active
    assert h.events[-1].status == "reversed"


def test_outside_hours_and_feed_down() -> None:
    h = IndexSignalHarness()
    h.minute(15, 1, 0.9)  # after last_signal_time 15:00
    assert h.reason() == "outside_hours"
    h.minute(9, 14, 0.9)  # before open
    assert h.reason() == "outside_hours"
    h.feed_live = False
    h.minute(10, 0, 0.9)
    assert h.reason() == "feed_down"


@pytest.mark.parametrize(
    ("late_s", "reason"),
    [(0, None), (4, None), (6, "feed_down"), (240, "feed_down")],
)
def test_a_minute_closed_long_after_its_time_fires_nothing(late_s: int, reason: str | None) -> None:
    """After an outage the first tick closes every minute missed at once (spec §5.3). The feed
    is live again by then, but those minutes' biases are of prices minutes old: none fires."""
    h = IndexSignalHarness()
    h.minute(10, 0, 0.9, late_s=late_s)
    assert h.reason() == reason
    assert [e.status for e in h.events] == ([] if reason else ["active"])


def test_a_minute_the_index_did_not_tick_in_fires_nothing() -> None:
    """The last minute of an outage can close just as the prices come back: on time by the
    clock, but its candle is the one before carried forward."""
    h = IndexSignalHarness()
    h.spot = [Candle("S", at(TODAY, 10, 0) - M, 25_000, 25_000, 25_000, 25_000, 0, True)]
    h.minute(10, 0, 0.9)
    assert h.reason() == "feed_down"
    assert h.events == []
    h.spot.append(Candle("S", at(TODAY, 10, 0), 25_000, 25_010, 24_990, 25_005, 0, False))
    h.minute(10, 1, 0.9)
    assert h.reason() is None


def test_a_minute_closed_long_after_its_time_sets_no_side_up() -> None:
    h = trig()
    h.minute(10, 0, 0.40, late_s=240)
    assert h.reason() == "feed_down"
    h.flow(10, 4, 10, 0.5)
    h.flow(10, 4, 20, 0.5)
    assert h.events == []


def test_an_active_signal_still_lapses_through_minutes_closed_late() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.9)
    for m in range(1, 7):  # the outage's minutes, all closed at 10:07
        h.minute(10, m, 0.9, late_s=(7 - m) * 60)
    assert [e.status for e in h.events] == ["active", "lapsed"]
    assert "NIFTY" not in h.engine.active


def test_the_hours_gate_judges_the_day_of_the_moment_given() -> None:
    """The clock reads a Thursday; a moment on the Saturday after is out of hours."""
    h = IndexSignalHarness()
    saturday = TODAY + timedelta(days=2)
    assert h.engine.within_hours(at(TODAY, 10, 0), "NIFTY", h.params)
    assert not h.engine.within_hours(at(saturday, 10, 0), "NIFTY", h.params)


@pytest.mark.parametrize("enforce_hours", [True, False], ids=["hours kept", "any hour"])
@pytest.mark.parametrize("mode", ["minute_close", "trigger"])
def test_an_option_past_its_expiry_is_not_signalled(mode: str, *, enforce_hours: bool) -> None:
    """A session left running overnight still has the expired contracts on its chain, at their
    last price, while the index ticks (spec §20.1)."""
    h = IndexSignalHarness(day=EXPIRY, entry_mode=mode, enforce_hours=enforce_hours)
    h.quote(ce=(149.8, 150.2), pe=(139.8, 140.2))
    h.day = EXPIRY + timedelta(days=1)
    h.minute(9, 16, 0.9, day=h.day)
    if mode == "trigger":
        for s in (10, 20):
            h.now = at(h.day, 9, 16) + s * 1000
            h.engine.on_flow("NIFTY", h.now, 0.5)
    assert h.reason() == "expired"
    assert h.events == []


@pytest.mark.parametrize("enforce_hours", [True, False], ids=["hours kept", "any hour"])
def test_an_option_is_signalled_on_its_expiry_day(*, enforce_hours: bool) -> None:
    h = IndexSignalHarness(day=EXPIRY, enforce_hours=enforce_hours)
    h.minute(10, 0, 0.9, day=EXPIRY)
    assert [e.status for e in h.events] == ["active"]


@pytest.mark.parametrize("day", [TODAY, EXPIRY])
def test_signals_stop_when_the_intraday_day_ends(day: date) -> None:
    """15:25 on the shipped times, an expiry day too: five minutes before its options stop
    (spec §28.1). The square-off decides when it is before the signal cut-off."""
    h = IndexSignalHarness(day=day)
    shipped = NseParams()
    assert h.engine.within_hours(at(day, 15, 25) - 1, "NIFTY", shipped)
    assert not h.engine.within_hours(at(day, 15, 25), "NIFTY", shipped)
    early = nse_params({"paper": {"square_off_time": "12:00"}})
    assert h.engine.within_hours(at(day, 11, 59), "NIFTY", early)
    assert not h.engine.within_hours(at(day, 12, 0), "NIFTY", early)


def test_hours_not_enforced_for_dev_feeds() -> None:
    h = IndexSignalHarness(enforce_hours=False)
    h.minute(22, 0, 0.9)
    assert "NIFTY" in h.engine.active


def test_expiry_day_uses_points_via_delta_and_13_00_cutoff() -> None:
    h = IndexSignalHarness(day=EXPIRY)
    assert h.r.is_expiry_day
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    assert s.target_basis == "points"
    assert (s.target_points, s.stop_points) == (40, 20)
    assert s.delta_used is not None
    assert 0.3 < s.delta_used < 0.7  # ATM call
    assert s.target_price == round_to_tick(150 + s.delta_used * 40, OPTION_TICK)
    assert s.stop_price == round_to_tick(150 - s.delta_used * 20, OPTION_TICK)
    h.engine.mark_traded(s.id, s.ts_fired + 1000)
    h.minute(13, 1, 0.9, day=EXPIRY)
    assert h.reason() == "outside_hours"


def test_an_expiry_day_option_with_no_delta_gets_percentage_levels() -> None:
    """The feed says a delta of 0 (a far strike in its last hours): the index's points through
    it are no distance at all, and the levels would sit one tick either side of the entry."""
    h = IndexSignalHarness(day=EXPIRY)
    row = h.chain.rows[h.chain.atm]
    h.chain.apply(Tick(key=row.ce.key, ts=3, ltp=150.0, delta=0.0))
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    sg = h.params.signal
    assert s.target_basis == "pct"
    assert s.target_price == round_to_tick(150 * (1 + sg.target_pct / 100), OPTION_TICK)
    assert s.stop_price == round_to_tick(150 * (1 + sg.stop_pct / 100), OPTION_TICK)


def test_an_expiry_day_delta_worked_out_here_uses_the_feeds_iv() -> None:
    """With no delta from the feed, its IV (0.28 for 28 %) goes into Black-Scholes. Spot is
    50 points under the strike, where the delta depends on the volatility."""
    h = IndexSignalHarness(day=EXPIRY)
    h.price_atm(ce=150.0, pe=140.0, iv=0.28)
    h.chain.set_spot(24_950)
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    t_years = 5.5 / 24 / 365  # 10:00 to the 15:30 close
    assert s.delta_used == pytest.approx(
        bs_delta(24_950, 25_000, t_years, 28.0, 0.065, call=True), abs=0.001
    )


def test_a_signal_trade_contract_says_whether_it_is_expiry_day() -> None:
    for day, expiry in ((TODAY, False), (EXPIRY, True)):
        h = IndexSignalHarness(day=day)
        h.minute(10, 0, 0.7, day=day)
        c = h.engine.trade_contract(h.engine.active["NIFTY"])
        assert c is not None
        assert c.is_expiry_day is expiry


def test_rearm_hysteresis_when_enabled() -> None:
    h = IndexSignalHarness()
    h.params = nse_params({"bias": {"rearm_hysteresis": 0.1}})
    h.minute(10, 0, 0.7)
    s = h.engine.active["NIFTY"]
    h.engine.mark_traded(s.id, s.ts_fired + 1000)
    h.minute(10, 1, 0.7)  # same direction, has not dipped below 0.4
    assert h.reason() == "rearm"
    h.minute(10, 2, 0.3)  # dips below threshold - h
    h.minute(10, 3, 0.7)
    assert "NIFTY" in h.engine.active


def test_traded_signal_frees_index_next_minute() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.7)
    s = h.engine.active["NIFTY"]
    assert h.engine.mark_traded(s.id, s.ts_fired + 5000) is not None
    assert h.events[-1].status == "traded"
    h.minute(10, 1, 0.7)
    assert h.engine.active["NIFTY"].id != s.id


def test_params_reload_mid_session_changes_targets() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.7)
    first = h.engine.active["NIFTY"]
    h.params = nse_params({"signal": {"target_pct": 50, "stop_pct": -10}})
    h.engine.mark_traded(first.id, first.ts_fired + 1)
    h.minute(10, 1, 0.7)
    second = h.engine.active["NIFTY"]
    assert (second.target_price, second.stop_price) == (225.0, 135.0)


def test_a_signal_records_the_config_version_in_force_when_it_fired() -> None:
    h = IndexSignalHarness(config_version=1)
    for version in (1, 2):
        h.conn.execute(
            "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
            " VALUES (?, 't', 1, 'edit', '{}')",
            (version,),
        )
    h.minute(10, 0, 0.7)
    first = h.engine.active["NIFTY"]
    assert first.config_version == 1
    h.engine.mark_traded(first.id, first.ts_fired + 1)
    h.version = 2
    h.minute(10, 1, 0.7)
    second = h.engine.active["NIFTY"]
    assert second.config_version == 2
    # ending the first signal did not move it to the newer version
    stored = h.engine.store.get(first.id)
    assert stored is not None
    assert (stored.status, stored.config_version) == ("traded", 1)


def test_a_signal_fired_with_no_version_known_has_none() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.7)
    assert h.engine.active["NIFTY"].config_version is None


def test_bs_delta_sanity() -> None:
    assert 0.45 < bs_delta(25_000, 25_000, 5 / 365, 14, 0.065, call=True) < 0.6
    assert -0.6 < bs_delta(25_000, 25_000, 5 / 365, 14, 0.065, call=False) < -0.4
    assert bs_delta(25_100, 25_000, 0, 14, 0.065, call=True) == 1.0
    assert bs_delta(24_900, 25_000, 0, 14, 0.065, call=True) == 0.0


def test_signal_records_the_ask_and_spread_at_firing() -> None:
    h = IndexSignalHarness()
    row = h.chain.rows[h.chain.atm]
    h.chain.apply(Tick(key=row.ce.key, ts=2, ltp=150.0, bid=149.0, ask=152.0))

    h.minute(10, 0, 0.62)

    s = h.engine.active["NIFTY"]
    assert s.entry_price == 150.0  # still the last traded price in this entry mode
    assert s.entry_ask == 152.0
    assert s.spread_pct == pytest.approx(3 / 150.5 * 100)
    stored = h.engine.store.get(s.id)
    assert stored is not None
    assert (stored.entry_ask, stored.spread_pct) == (s.entry_ask, s.spread_pct)


def test_signal_without_a_quote_has_no_ask_or_spread() -> None:
    h = IndexSignalHarness()

    h.minute(10, 0, 0.62)

    s = h.engine.active["NIFTY"]
    assert (s.entry_ask, s.spread_pct) == (None, None)


# -- trigger mode: setup at minute close, then order flow (spec §20.4) -----------------


def trig(*, feed_live: bool = True) -> IndexSignalHarness:
    h = IndexSignalHarness(entry_mode="trigger", feed_live=feed_live)
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    return h


def test_trigger_waits_for_order_flow_then_fires_at_the_ask() -> None:
    h = trig()
    h.minute(10, 0, 0.40)  # a setup: below the 0.50 that the minute-close rule needs
    assert "NIFTY" not in h.engine.active
    assert h.reason() == "flow_not_confirmed"

    h.flow(10, 0, 10, 0.30)  # agrees, but has not held yet
    assert "NIFTY" not in h.engine.active
    h.flow(10, 0, 14, 0.32)
    assert "NIFTY" not in h.engine.active
    h.flow(10, 0, 15, 0.31)  # five seconds of agreement

    s = h.engine.active["NIFTY"]
    assert s.direction == "BUY_CE"
    assert s.ts_fired == at(TODAY, 10, 0) + 15_000
    assert s.minute_ts == at(TODAY, 10, 0) - M  # the minute whose bias set it up
    assert (s.entry_price, s.entry_ask) == (150.1, 150.1)
    assert s.target_price == round_to_tick(150.1 * 1.30, OPTION_TICK)
    assert (s.entry_mode, s.shadow, s.flow_score) == ("trigger", False, 0.31)
    assert s.bias == 0.40
    assert h.engine.gates["NIFTY"].fired is True
    stored = h.engine.store.get(s.id)
    assert stored == s


def test_trigger_needs_a_setup() -> None:
    h = trig()
    h.minute(10, 0, 0.30)  # under the setup threshold
    assert h.reason() == "no_setup"

    h.flow(10, 0, 10, 0.9)
    h.flow(10, 0, 20, 0.9)

    assert "NIFTY" not in h.engine.active
    assert h.reason() == "no_setup"


def test_trigger_setup_ends_when_the_bias_fades() -> None:
    h = trig()
    h.minute(10, 0, 0.40)
    h.minute(10, 1, 0.25)

    h.flow(10, 1, 10, 0.9)
    h.flow(10, 1, 20, 0.9)

    assert "NIFTY" not in h.engine.active


@pytest.mark.parametrize("score", [0.2, -0.6, None])
def test_trigger_does_not_fire_on_weak_opposite_or_unknown_flow(score: float | None) -> None:
    h = trig()
    h.minute(10, 0, 0.40)

    h.flow(10, 0, 10, score)
    h.flow(10, 0, 20, score)

    assert "NIFTY" not in h.engine.active
    assert h.reason() == "flow_not_confirmed"


def test_trigger_hold_starts_again_if_the_flow_lets_go() -> None:
    h = trig()
    h.minute(10, 0, 0.40)

    h.flow(10, 0, 10, 0.3)
    h.flow(10, 0, 13, 0.1)  # lets go
    h.flow(10, 0, 14, 0.3)
    h.flow(10, 0, 16, 0.3)  # six seconds after the first, only two after the restart
    assert "NIFTY" not in h.engine.active

    h.flow(10, 0, 19, 0.3)
    assert "NIFTY" in h.engine.active


def test_trigger_hold_carries_over_a_minute_that_keeps_the_side() -> None:
    h = trig()
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 57, 0.3)
    h.minute(10, 1, 0.45)  # the same side again
    h.flow(10, 1, 2, 0.3)  # five seconds in all
    assert h.engine.active["NIFTY"].direction == "BUY_CE"


def test_trigger_hold_starts_again_when_the_setup_changes_side() -> None:
    h = trig()
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 57, 0.3)  # buying, for the call
    h.minute(10, 1, -0.45)
    h.flow(10, 1, 2, -0.5)  # selling, for the put: its first second, not its fifth
    assert "NIFTY" not in h.engine.active
    assert h.reason() == "flow_not_confirmed"

    h.flow(10, 1, 7, -0.5)
    assert h.engine.active["NIFTY"].direction == "BUY_PE"


def test_trigger_hold_starts_again_after_the_setup_was_lost() -> None:
    h = trig()
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 58, 0.3)
    h.minute(10, 1, 0.25)  # the bias fades: no setup
    h.minute(10, 2, 0.40)  # and is back, with no flow reading in between
    h.flow(10, 2, 1, 0.3)
    assert "NIFTY" not in h.engine.active

    h.flow(10, 2, 6, 0.3)
    assert "NIFTY" in h.engine.active


def test_trigger_bearish_setup_needs_selling_and_buys_the_put() -> None:
    h = trig()
    h.minute(10, 0, -0.45)

    h.flow(10, 0, 10, 0.5)
    h.flow(10, 0, 20, 0.5)
    assert "NIFTY" not in h.engine.active

    h.flow(10, 0, 21, -0.5)
    h.flow(10, 0, 26, -0.5)

    s = h.engine.active["NIFTY"]
    assert (s.direction, s.entry_price) == ("BUY_PE", 140.1)


def test_trigger_refuses_a_wide_or_missing_quote() -> None:
    h = trig()
    h.quote(ce=(148.0, 152.0), pe=(139.9, 140.1))  # 2.7 % wide against a 1 % limit
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 10, 0.5)
    h.flow(10, 0, 20, 0.5)
    assert "NIFTY" not in h.engine.active
    assert h.reason() == "spread_wide"

    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.flow(10, 0, 21, 0.5)  # the flow held all along; only the quote was in the way
    assert "NIFTY" in h.engine.active

    bare = IndexSignalHarness(entry_mode="trigger")  # no bid or ask seen at all
    bare.minute(10, 0, 0.40)
    bare.flow(10, 0, 10, 0.5)
    bare.flow(10, 0, 20, 0.5)
    assert bare.reason() == "spread_wide"


def test_trigger_respects_hours_and_the_feed() -> None:
    h = trig()
    h.minute(15, 0, 0.40)
    h.flow(15, 0, 10, 0.5)
    h.flow(15, 0, 20, 0.5)
    assert h.reason() == "outside_hours"

    down = trig(feed_live=False)
    down.minute(10, 0, 0.40)
    down.flow(10, 0, 10, 0.5)
    down.flow(10, 0, 20, 0.5)
    assert down.reason() == "feed_down"


def test_trigger_signal_lapses_reverses_and_blocks_a_second_one_as_before() -> None:
    h = trig()
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 10, 0.5)
    h.flow(10, 0, 15, 0.5)
    first = h.engine.active["NIFTY"]

    h.flow(10, 0, 30, 0.5)
    assert h.engine.active["NIFTY"] is first
    h.minute(10, 1, 0.45)
    assert h.reason() == "active_exists"

    h.minute(10, 2, 0.1)  # into the neutral band
    assert h.events[-1].status == "reversed"
    assert h.reason() == "no_setup"


def test_minute_close_mode_ignores_order_flow() -> None:
    h = IndexSignalHarness()
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.minute(10, 0, 0.40)

    h.flow(10, 0, 10, 0.9)
    h.flow(10, 0, 20, 0.9)

    assert "NIFTY" not in h.engine.active
    assert h.reason() == "below_threshold"
    h.minute(10, 1, 0.6)
    s = h.engine.active["NIFTY"]
    assert (s.entry_mode, s.shadow, s.flow_score) == ("minute_close", False, None)


def test_shadow_engine_runs_the_rule_that_is_not_live_and_marks_its_signals() -> None:
    h = IndexSignalHarness(shadow=True)  # live rule is minute_close, so the shadow runs the trigger
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.minute(10, 0, 0.40)
    h.flow(10, 0, 10, 0.5)
    h.flow(10, 0, 15, 0.5)

    s = h.engine.active["NIFTY"]
    assert (s.entry_mode, s.shadow) == ("trigger", True)

    other = IndexSignalHarness(shadow=True, entry_mode="trigger")
    other.minute(10, 0, 0.6)
    s2 = other.engine.active["NIFTY"]
    assert (s2.entry_mode, s2.shadow) == ("minute_close", True)


# -- ATR-sized target and stop -----------------------------------------------------


def _atr_signal(rng: float, **signal: object) -> Signal:
    h = IndexSignalHarness()
    h.params = nse_params({"signal": {**ATR, **signal}})
    h.spot = spot_bars(20, rng)
    h.minute(10, 0, 0.62)
    return h.engine.active["NIFTY"]


def test_an_atr_signal_stops_three_atrs_away_through_delta_and_targets_twice_that() -> None:
    s = _atr_signal(10.0)  # NIFTY's ATR 10 points: the stop 30 points, the target 60
    assert s.target_basis == "atr"
    d = s.delta_used
    assert d is not None
    assert 0.3 < d < 0.7  # ATM call
    assert (s.stop_points, s.target_points) == pytest.approx((30.0, 60.0))
    assert s.stop_price == round_to_tick(150 - d * 30, OPTION_TICK)
    assert s.target_price == round_to_tick(150 + d * 60, OPTION_TICK)


@pytest.mark.parametrize(
    ("rng", "dist", "stop", "target"),
    [
        (2.0, 12.0, 138.0, 174.0),  # 6 points x delta is under 8 % of 150: ₹12 away
        (50.0, 37.5, 112.5, 225.0),  # 150 points x delta is over 25 %: ₹37.50
    ],
)
def test_an_atr_stop_is_held_between_its_floor_and_cap(
    rng: float, dist: float, stop: float, target: float
) -> None:
    s = _atr_signal(rng)
    assert (s.stop_price, s.target_price) == (stop, target)
    d = s.delta_used
    assert d is not None
    assert s.stop_points is not None
    assert s.stop_points * d == pytest.approx(dist)  # the points give back the clamped distance
    assert s.target_points == pytest.approx(2 * s.stop_points)


@pytest.mark.parametrize(
    ("bars", "signal"),
    [
        (5, {}),  # warming: fewer candles than the ATR's period
        (20, {"levels": "pct"}),  # switched off
    ],
)
def test_without_an_atr_the_percentage_rule_applies(bars: int, signal: dict[str, object]) -> None:
    h = IndexSignalHarness()
    h.params = nse_params({"signal": signal})
    h.spot = spot_bars(bars, 10.0)
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    assert (s.target_basis, s.target_price, s.stop_price) == ("pct", 195.0, 127.5)


def test_expiry_day_keeps_its_index_points_with_atr_on() -> None:
    h = IndexSignalHarness(day=EXPIRY)
    h.spot = spot_bars(20, 10.0)
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    assert (s.target_basis, s.target_points, s.stop_points) == ("points", 40, 20)


def test_a_trade_by_hand_takes_the_atr_rule_too() -> None:
    h = IndexSignalHarness()
    h.spot = spot_bars(20, 10.0)
    c = h.engine.manual_contract("NIFTY", "BUY_CE", h.chain.atm)
    assert c is not None
    target, stop = h.engine.default_levels(c, 150.0)
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    assert (target, stop) == (s.target_price, s.stop_price)


# -- the entry ceiling -------------------------------------------------------------


@pytest.mark.parametrize(
    ("bias", "reason"),
    [
        (0.49, "below_threshold"),
        (0.50, None),  # the threshold itself fires
        (0.80, None),  # and so does the ceiling itself
        (-0.80, None),
        (0.81, "above_ceiling"),
        (-0.95, "above_ceiling"),
    ],
)
def test_a_signal_fires_only_with_the_bias_inside_its_range(
    bias: float, reason: str | None
) -> None:
    h = IndexSignalHarness(ceiling=0.80)
    h.minute(10, 0, bias)
    assert h.reason() == reason
    assert ("NIFTY" in h.engine.active) == (reason is None)


def test_with_no_ceiling_set_the_strongest_bias_still_fires() -> None:
    h = IndexSignalHarness()
    assert h.params.bias.entry_ceiling == 1.0
    h.minute(10, 0, 1.0)
    s = h.engine.active["NIFTY"]
    assert (s.shadow, s.above_ceiling) == (False, False)


def test_a_signal_already_active_stays_when_the_bias_climbs_past_the_ceiling() -> None:
    h = IndexSignalHarness(ceiling=0.80)
    h.minute(10, 0, 0.7)
    first = h.engine.active["NIFTY"]
    h.minute(10, 1, 0.9)
    assert h.engine.active["NIFTY"] is first  # stronger is not a reversal
    assert h.reason() == "above_ceiling"


def test_the_trigger_rule_sets_nothing_up_above_the_ceiling() -> None:
    h = IndexSignalHarness(entry_mode="trigger", ceiling=0.80)
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.minute(10, 0, 0.9)
    assert h.reason() == "above_ceiling"
    h.flow(10, 0, 10, 0.9)
    h.flow(10, 0, 15, 0.9)
    assert "NIFTY" not in h.engine.active
    h.minute(10, 1, 0.6)  # back inside the range: a setup again
    assert h.reason() == "flow_not_confirmed"


def test_the_ceilings_own_engine_fires_only_above_it_and_marks_its_signals() -> None:
    h = IndexSignalHarness(above_ceiling=True, ceiling=0.80)
    h.minute(10, 0, 0.7)  # the live engine's to fire
    assert "NIFTY" not in h.engine.active

    h.minute(10, 1, 0.9)
    s = h.engine.active["NIFTY"]
    assert (s.shadow, s.above_ceiling, s.entry_mode, s.direction) == (
        True,
        True,
        "minute_close",
        "BUY_CE",
    )
    assert (s.entry_price, s.target_price, s.stop_price) == (150.0, 195.0, 127.5)  # real levels
    stored = h.engine.store.get(s.id)
    assert stored is not None
    assert (stored.shadow, stored.above_ceiling) == (True, True)

    h.minute(10, 2, 0.95)  # one at a time, as for any signal
    assert h.engine.active["NIFTY"] is s
    h.minute(10, 3, -0.9)  # the bias turned: reversed, and the other side is above it too
    assert h.events[-2].status == "reversed"
    assert h.engine.active["NIFTY"].direction == "BUY_PE"
    h.minute(10, 9, 0.7)  # five minutes on it has lapsed, and nothing above the ceiling now
    assert "NIFTY" not in h.engine.active


def test_with_no_ceiling_set_its_engine_never_fires() -> None:
    h = IndexSignalHarness(above_ceiling=True)
    h.minute(10, 0, 1.0)
    assert "NIFTY" not in h.engine.active
    assert h.events == []


def test_the_ceilings_engine_runs_the_rule_that_is_live() -> None:
    h = IndexSignalHarness(above_ceiling=True, entry_mode="trigger", ceiling=0.80)
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.minute(10, 0, 0.6)  # inside the range: not this engine's
    h.flow(10, 0, 10, 0.9)
    h.flow(10, 0, 15, 0.9)
    assert "NIFTY" not in h.engine.active

    h.minute(10, 1, 0.9)
    h.flow(10, 1, 10, 0.9)
    h.flow(10, 1, 15, 0.9)
    s = h.engine.active["NIFTY"]
    assert (s.entry_mode, s.shadow, s.above_ceiling) == ("trigger", True, True)
