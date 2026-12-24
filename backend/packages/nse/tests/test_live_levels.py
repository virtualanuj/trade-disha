"""A waiting NIFTY signal's entry, target and stop at the option's current price, by the rule it
fired under: its ratios, or its index points through the current delta."""

from __future__ import annotations

from dataclasses import replace

from tradedisha.core.engine.signal_common import rescale_levels, round_to_tick
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.testsupport.nse_params import nse_params
from tradedisha.testsupport.signals import ATR, EXPIRY, IndexSignalHarness, spot_bars


def test_a_pct_signal_keeps_its_ratios_at_a_new_price() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]  # 150 / 195 / 127.50: +30 %, -15 %
    assert rescale_levels(s, 160.0, None, OPTION_TICK) == (208.0, 136.0)
    assert rescale_levels(s, 150.0, None, OPTION_TICK) == (s.target_price, s.stop_price)


def test_a_stop_never_falls_below_five_paise() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    assert rescale_levels(h.engine.active["NIFTY"], 0.04, None, OPTION_TICK)[1] == 0.05


def test_an_expiry_day_signal_reapplies_its_points_through_live_delta() -> None:
    h = IndexSignalHarness(day=EXPIRY)
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    assert rescale_levels(s, 170.0, 0.6, OPTION_TICK) == (
        round(170 + 0.6 * 40, 2),
        round(170 - 0.6 * 20, 2),
    )
    assert rescale_levels(s, 170.0, -0.6, OPTION_TICK) == rescale_levels(
        s, 170.0, 0.6, OPTION_TICK
    )  # a put's delta


def test_an_atr_signal_reapplies_its_points_through_live_delta() -> None:
    h = IndexSignalHarness()
    h.params = nse_params({"signal": ATR})
    h.spot = spot_bars(20, 10.0)  # ATR 10: stop 30 points, target 60
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    assert s.target_basis == "atr"
    assert rescale_levels(s, 170.0, 0.6, OPTION_TICK) == (
        round_to_tick(170 + 0.6 * 60, OPTION_TICK),
        round_to_tick(170 - 0.6 * 30, OPTION_TICK),
    )


def test_the_index_engine_reads_live_levels_from_the_chain() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    row = h.chain.rows[h.chain.atm]
    h.chain.apply(Tick(key=row.ce.key, ts=5, ltp=160.0))

    live = h.engine.live(s)
    assert live is not None
    assert (live.ltp, live.target, live.stop) == (160.0, 208.0, 136.0)
    assert h.engine.levels_at(s, 140.0) == (182.0, 119.0)


def test_an_expiry_day_live_level_uses_the_chain_delta_when_upstox_sends_one() -> None:
    h = IndexSignalHarness(day=EXPIRY)
    h.minute(10, 0, 0.7, day=EXPIRY)
    s = h.engine.active["NIFTY"]
    row = h.chain.rows[h.chain.atm]
    h.chain.apply(Tick(key=row.ce.key, ts=5, ltp=170.0, delta=0.62))
    live = h.engine.live(s)
    assert live is not None
    assert (live.target, live.stop) == (
        round_to_tick(170 + 0.62 * 40, OPTION_TICK),
        round_to_tick(170 - 0.62 * 20, OPTION_TICK),
    )


def test_live_levels_carry_the_options_delta_and_decay() -> None:
    """What the signal card's line shows: the feed's, None until it sends them."""
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    live = h.engine.live(s)
    assert live is not None
    assert (live.delta, live.theta) == (None, None)
    row = h.chain.rows[h.chain.atm]
    h.chain.apply(Tick(key=row.ce.key, ts=5, ltp=151.0, delta=0.48, theta=-11.34))
    live = h.engine.live(s)
    assert live is not None
    assert (live.delta, live.theta) == (0.48, -11.34)


def test_no_live_levels_without_a_price() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    assert h.engine.live(replace(s, strike=99_999.0)) is None  # no such row in the chain
