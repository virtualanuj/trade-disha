"""The greeks in the index signals (spec §21.5): the decay limit, and target and stop from
gamma and decay as well as delta. Both are off until switched on."""

from __future__ import annotations

import pytest

from tradedisha.core.engine.signal_common import Signal, round_to_tick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.greeks import black76_greeks, premium_move
from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.testsupport.nse_params import nse_params
from tradedisha.testsupport.signals import ATR, EXPIRY, TODAY, IndexSignalHarness, at, spot_bars

GREEKS = {"delta": 0.5, "gamma": 0.004, "theta": -96.0}  # ₹2 of decay in 30 minutes


def _harness(signal: dict[str, object], *, expiry: bool = False) -> IndexSignalHarness:
    h = IndexSignalHarness(day=EXPIRY if expiry else TODAY)
    h.params = nse_params({"signal": {**ATR, **signal}})
    h.spot = spot_bars(20, 10.0)  # ATR 10: the stop 30 points, the target 60
    return h


def _greeks(
    h: IndexSignalHarness, *, delta: float = 0.5, gamma: float = 0.004, theta: float = -96.0
) -> None:
    """The at-the-money call's greeks; by default ₹2 of decay in 30 minutes."""
    ce = h.chain.rows[h.chain.atm].ce
    h.chain.apply(Tick(key=ce.key, ts=3, ltp=150.0, delta=delta, gamma=gamma, theta=theta))


def _fired(h: IndexSignalHarness, *, expiry: bool = False) -> Signal:
    h.minute(10, 0, 0.7, day=EXPIRY if expiry else TODAY)
    return h.engine.active["NIFTY"]


def _tick(price: float) -> float:
    return round_to_tick(price, OPTION_TICK)


# -- the decay limit --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "theta", "fires"),
    [
        (0.0, -5000.0, True),  # off, the default
        (2.0, -96.0, True),  # ₹2 of ₹150 is 1.33 %
        (1.3, -96.0, False),
        (2.0, -160.0, False),  # ₹3.33, 2.2 %
    ],
)
def test_an_option_that_decays_too_fast_does_not_fire(
    limit: float, theta: float, fires: bool
) -> None:
    h = _harness({"max_decay_pct": limit})
    _greeks(h, theta=theta)
    h.minute(10, 0, 0.7)
    assert ("NIFTY" in h.engine.active) is fires
    assert h.reason() == (None if fires else "decay_fast")


def test_the_limit_reads_the_side_the_bias_favours() -> None:
    h = _harness({"max_decay_pct": 2.0})
    _greeks(h, theta=-500.0)  # the call decays fast, the put as its IV says
    h.minute(10, 0, -0.7)
    assert h.engine.active["NIFTY"].direction == "BUY_PE"


def test_the_limit_holds_a_trigger_signal_too() -> None:
    h = _harness({"max_decay_pct": 1.0, "entry_mode": "trigger"})
    _greeks(h)
    h.quote(ce=(149.9, 150.1), pe=(139.9, 140.1))
    h.minute(10, 0, 0.7)
    for s in range(0, 8):
        h.flow(10, 0, s, 0.9)
    assert h.reason() == "decay_fast"


def test_the_minutes_the_limit_counts_are_a_parameter() -> None:
    h = _harness({"max_decay_pct": 2.0, "decay_minutes": 60})
    _greeks(h)  # ₹4 in an hour, 2.7 %
    h.minute(10, 0, 0.7)
    assert h.reason() == "decay_fast"


def test_an_option_with_no_price_says_so_with_the_limit_on() -> None:
    h = _harness({"max_decay_pct": 1.0})
    h.chain.rows[h.chain.atm].ce.ltp = None
    h.minute(10, 0, 0.7)
    assert h.reason() == "no_price"


def test_decay_is_worked_out_when_the_feed_sends_none() -> None:
    """Spot 25,000 at the strike, IV 14 %, 5.5 hours to the close on expiry day."""
    worked = black76_greeks(25_000, 25_000, 5.5 / 24 / 365, 14.0, call=True)
    assert worked is not None
    share = -worked.theta * 30 / 1440 / 150 * 100
    for limit, reason in ((share * 1.01, None), (share * 0.99, "decay_fast")):
        h = _harness({"max_decay_pct": limit}, expiry=True)
        h.minute(10, 0, 0.7, day=EXPIRY)
        assert h.reason() == reason


def test_decay_stops_at_the_options_last_minute() -> None:
    """At 14:50 on expiry day a 60-minute horizon has only 40 minutes to lose."""
    for limit, reason in ((1.8, None), (1.7, "decay_fast")):
        h = _harness(
            {"max_decay_pct": limit, "decay_minutes": 60, "last_signal_time_expiry": "15:30"},
            expiry=True,
        )
        _greeks(h)  # ₹96 a day: ₹2.67 in 40 minutes, 1.78 %
        h.minute(14, 50, 0.7, day=EXPIRY)
        assert h.reason() == reason


# -- target and stop --------------------------------------------------------------------


def test_levels_stay_on_delta_alone_until_switched_on() -> None:
    h = _harness({})
    _greeks(h)
    s = _fired(h)
    assert (s.target_price, s.stop_price) == (180.0, 135.0)
    assert (s.gamma_used, s.decay_used) == (None, None)


def test_atr_levels_count_gamma_and_decay() -> None:
    h = _harness({"level_greeks": "all"})
    _greeks(h)
    s = _fired(h)
    # 60 points up: 30 + 7.2 of gamma - 2 of decay; 30 down: 15 - 1.8 + 2
    assert (s.target_price, s.stop_price) == (_tick(185.2), _tick(134.8))
    assert (s.target_basis, s.target_points, s.stop_points) == ("atr", 60, 30)
    assert (s.delta_used, s.gamma_used) == (0.5, 0.004)
    assert s.decay_used == pytest.approx(2.0)


def test_the_atr_stop_stays_inside_its_floor_and_cap() -> None:
    fast = _harness({"level_greeks": "all"})
    fast.spot = spot_bars(20, 25.0)  # 75 points, ₹37.50 at delta 0.5: the 25 % cap already
    _greeks(fast, gamma=0.0005)
    s = _fired(fast)
    assert (s.stop_price, s.decay_used) == (112.5, 2.0)
    near = _harness({"level_greeks": "all"})
    _greeks(near, gamma=0.016, theta=0.0)  # the fall is 15 - 7.2 = 7.8, under 8 %
    assert _fired(near).stop_price == 138.0


def test_expiry_day_points_count_gamma_and_decay() -> None:
    h = _harness({"level_greeks": "all"}, expiry=True)
    _greeks(h)
    s = _fired(h, expiry=True)
    assert s.target_basis == "points"
    assert s.target_price == _tick(150 + 0.5 * 40 + 0.002 * 1600 - 2)
    assert s.stop_price == _tick(150 - 0.5 * 20 + 0.002 * 400 - 2)


def test_levels_work_the_greeks_out_when_the_feed_sends_none() -> None:
    h = _harness({"level_greeks": "all"}, expiry=True)
    s = _fired(h, expiry=True)
    worked = black76_greeks(25_000, 25_000, 5.5 / 24 / 365, 14.0, call=True)
    assert worked is not None
    assert s.gamma_used == pytest.approx(worked.gamma)
    assert s.decay_used == pytest.approx(-worked.theta * 30 / 1440)
    assert s.delta_used is not None
    rise = premium_move(s.delta_used, worked.gamma, 40) + worked.theta * 30 / 1440
    assert s.target_price == _tick(150 + rise)


@pytest.mark.parametrize(
    "theta",
    [
        -1440.0,  # ₹30 of decay against a rise of ₹23.20: no target left
        -480.0,  # ₹10: the target ₹13.20 away, the stop ₹19.20
    ],
)
def test_levels_stay_on_delta_where_decay_puts_the_target_nearer_than_the_stop(
    theta: float,
) -> None:
    h = _harness({"level_greeks": "all"}, expiry=True)
    _greeks(h, theta=theta)
    s = _fired(h, expiry=True)
    assert (s.target_price, s.stop_price) == (170.0, 140.0)
    assert (s.gamma_used, s.decay_used) == (None, None)


def test_percentage_levels_have_no_greeks() -> None:
    h = _harness({"level_greeks": "all", "levels": "pct"})
    _greeks(h)
    s = _fired(h)
    assert (s.target_basis, s.target_price, s.stop_price) == ("pct", 195.0, 127.5)
    assert s.gamma_used is None


def test_a_signal_keeps_the_rule_it_fired_under() -> None:
    """Switching the levels after it fired moves neither its live levels nor a trade's."""
    for expiry in (False, True):
        on = _harness({"level_greeks": "all"}, expiry=expiry)
        _greeks(on)
        s = _fired(on, expiry=expiry)
        on.params = nse_params({"signal": {**ATR, "decay_minutes": 300}})
        assert on.engine.levels_at(s, 150.0) == (s.target_price, s.stop_price)
        t, st = on.engine.levels_at(s, 160.0)
        assert (t - 160, st - 160) == pytest.approx((s.target_price - 150, s.stop_price - 150))


def test_an_expiry_day_signals_live_levels_follow_its_delta() -> None:
    h = _harness({"level_greeks": "all"}, expiry=True)
    _greeks(h)
    s = _fired(h, expiry=True)
    _greeks(h, delta=0.6)
    assert h.engine.levels_at(s, 160.0) == (
        _tick(160 + 0.6 * 40 + 0.002 * 1600 - 2),
        _tick(160 - 0.6 * 20 + 0.002 * 400 - 2),
    )


def test_a_trade_by_hand_takes_the_greeks_too() -> None:
    h = _harness({"level_greeks": "all"})
    _greeks(h)
    c = h.engine.manual_contract("NIFTY", "BUY_CE", h.chain.atm)
    assert c is not None
    levels = h.engine.default_levels(c, 150.0)
    s = _fired(h)
    assert levels == (s.target_price, s.stop_price)


def test_the_greeks_used_are_stored_with_the_signal() -> None:
    h = _harness({"level_greeks": "all"})
    _greeks(h)
    s = _fired(h)
    stored = h.engine.store.get(s.id)
    assert stored == s
    assert at(TODAY, 10, 0) == s.ts_fired
