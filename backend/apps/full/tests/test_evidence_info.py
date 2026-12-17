"""Each evidence row says where its data comes from and what of it there was (E48)."""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.indicators.metals import world_bullion_indicators
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.market.world import WORLD_HOURS, WorldTracker
from tradedisha.bullion.parameters import Bullion, BullionParams
from tradedisha.core.api.analysis import bias_out
from tradedisha.core.clock import MarketClock
from tradedisha.core.engine.bias_common import BiasComputed, breakdown_json
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.core.market.candles import CandleBuilder
from tradedisha.core.store.db import connect
from tradedisha.macro.indicators.votes import index_macro_indicators, macro_move
from tradedisha.macro.market.tracker import CURRENCY_HOURS, MacroTracker, build_info, build_view
from tradedisha.macro.parameters import IndexMacro
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    SILVER_KEY,
    M,
    at,
    bullion_contracts,
    metal_contract,
    rising_candles,
)
from tradedisha.testsupport.macro import T0, fed_macro_tracker, macro_tick

TODAY = date(2026, 11, 12)
NSE = "09:15 to 15:30 IST"


def _index_bias(macro_info: EvidenceInfo | None = None) -> BiasComputed:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    seen: list[BiasComputed] = []

    def macro(index: str, minute_ts: int) -> list[IndicatorResult]:
        return [
            IndicatorResult("crude", "macro", 0.0, "Crude: no price", "warming", info=macro_info)
        ]

    BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=NseParams,
        conn=connect(":memory:"),
        on_bias=seen.append,
        macro=macro,
        hours=NSE,
    )
    for i in range(6):
        candles.apply(Tick(key=r.future.instrument_key, ts=i * M, ltp=25_040.0, volume=10 * i))
        candles.apply(Tick(key=r.spot.instrument_key, ts=i * M, ltp=25_000.0 + i))
    return seen[-1]


def _info(b: BiasComputed, name: str) -> EvidenceInfo:
    info = next(c.result.info for c in b.bias.contributions if c.result.name == name)
    assert info is not None, name
    return info


def test_the_clock_states_its_hours() -> None:
    clock = MarketClock(
        market_open=time(9, 15), market_close=time(15, 30), pre_open_start=time(9, 0)
    )
    assert clock.hours_text(TODAY) == NSE


def test_index_rows_name_their_instrument_hours_and_the_minutes_they_had() -> None:
    b = _index_bias()
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    ema = _info(b, "ema_cross")
    assert r.spot.trading_symbol in ema.source
    assert ema.hours == NSE
    assert (ema.data_from, ema.data_to) == (0, 4 * M)  # the closed minutes
    assert r.future.trading_symbol in _info(b, "vwap_position").source
    pcr = _info(b, "pcr")
    assert "NIFTY options expiring" in pcr.source
    assert pcr.hours == NSE
    own = [c.result for c in b.bias.contributions if c.result.group != "macro"]
    assert {r.info is not None for r in own} == {True}


def test_a_row_that_brings_its_own_info_keeps_it() -> None:
    own = EvidenceInfo("CRUDEOIL FUT 17 DEC 26 · Upstox market feed", "09:00 to 23:30 IST")
    assert _info(_index_bias(own), "crude") == own


def test_the_info_is_stored_with_the_bias_and_sent_with_it() -> None:
    b = _index_bias()
    stored = json.loads(breakdown_json(b.bias))
    row = next(i for i in stored["indicators"] if i["name"] == "ema_cross")
    assert row["info"]["hours"] == NSE
    out = bias_out(b)
    sent = next(i for i in out.indicators if i.name == "ema_cross")
    assert sent.info is not None
    assert sent.info.data_to == 4 * M


def test_a_macro_row_carries_its_info_with_a_price_or_without() -> None:
    info = EvidenceInfo("USDINR FUT 29 DEC 26 · Upstox market feed", CURRENCY_HOURS)
    none = macro_move("usd_inr", "USD/INR", None, sign=-1, full_pct=0.2, window=30, info=info)
    assert none.quality == "warming"
    assert none.info == info
    rows = index_macro_indicators({}, IndexMacro(), {"usdinr": info})
    assert next(r for r in rows if r.name == "usd_inr").info == info
    assert next(r for r in rows if r.name == "crude").info is None


def test_macro_info_names_each_contract_and_the_minutes_it_has() -> None:
    tracker = fed_macro_tracker({"usdinr": [88.0, 88.1, 88.2]})
    info = build_info(tracker, upto_minute_ts=T0 + 2 * M, mcx_hours="09:00 to 23:30 IST")
    usd = info["usdinr"]
    assert usd.source.startswith(tracker.contracts["usdinr"].trading_symbol)
    assert usd.hours == CURRENCY_HOURS
    assert (usd.data_from, usd.data_to) == (T0, T0 + 2 * M)
    assert usd.last_tick_ts == tracker.last_tick_ts("usdinr")
    assert "dollar" not in info  # retired (E50)
    crude = info["crude"]  # loaded, never ticked: the source, no span
    assert crude.hours == "09:00 to 23:30 IST"
    assert (crude.data_from, crude.data_to, crude.last_tick_ts) == (None, None, None)
    assert "crude" not in build_view(
        tracker, upto_minute_ts=T0 + 2 * M, now_ms=T0 + 3 * M, max_age_ms=180_000
    )


def test_gold_and_silver_info_name_their_near_futures() -> None:
    macro = MacroTracker(
        {
            "gold": metal_contract("GOLD", "MCX_FO|1").near,
            "silver": metal_contract("SILVER", "MCX_FO|2").near,
        }
    )
    macro.on_tick(macro_tick("MCX_FO|1", 0, 1000.0))
    info = build_info(macro, upto_minute_ts=T0, mcx_hours="09:00 to 23:30 IST")
    assert info["gold"].hours == "09:00 to 23:30 IST"
    assert info["gold"].source.startswith("GOLD FUT")
    assert info["gold"].data_from == T0
    assert info["silver"].data_from is None


def test_spot_rows_name_the_symbol_and_the_feed() -> None:
    world = WorldTracker({"silver": "XAGUSD"}, "cTrader (demo)")
    xag = world.info("silver", upto_minute_ts=T0)
    assert xag is not None
    assert xag.source == "XAGUSD spot · cTrader (demo)"
    assert xag.hours == WORLD_HOURS
    assert world.info("gold", upto_minute_ts=T0) is None  # not configured
    (row,) = world_bullion_indicators(None, "XAGUSD", Bullion(), info=xag)
    assert row.info == xag


def test_bullion_rows_name_their_contract_and_the_peer_its_own(tmp_path: Path) -> None:
    t = BullionTracker(bullion_contracts(minis=False))
    t0 = at(20, 1)
    t.seed("GOLD", rising_candles(GOLD_KEY, t0, 30))
    t.seed("SILVER", rising_candles(SILVER_KEY, t0, 30))
    engine = BullionBiasEngine(
        tracker=t,
        params=BullionParams,
        conn=connect(tmp_path / "b.sqlite"),
        hours="09:00 to 23:30 IST",
    )
    b = engine.evaluate("SILVER", t0 + 29 * M)
    own = t.contracts["SILVER"].near.trading_symbol
    ema = _info(b, "ema_cross")
    assert ema.source.startswith(own)
    assert ema.hours == "09:00 to 23:30 IST"
    assert (ema.data_from, ema.data_to) == (t0, t0 + 29 * M)
    assert _info(b, "futures_oi").source.startswith(own)
    peer = _info(b, "peer_metal")
    assert peer.source.startswith(t.contracts["GOLD"].near.trading_symbol)
    assert {c.result.info is not None for c in b.bias.contributions} == {True}
