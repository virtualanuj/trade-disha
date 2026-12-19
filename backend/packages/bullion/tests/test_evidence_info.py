"""Each row of the metals' evidence says where its data comes from and what of it there was
(E48)."""

from __future__ import annotations

from pathlib import Path

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.indicators.metals import world_bullion_indicators
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.market.world import WORLD_HOURS, WorldTracker
from tradedisha.bullion.parameters import Bullion, BullionParams
from tradedisha.core.store.db import connect
from tradedisha.macro.market.tracker import MacroTracker, build_info
from tradedisha.testsupport.bias import info_of
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    SILVER_KEY,
    at,
    bullion_contracts,
    metal_contract,
    rising_candles,
)
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.macro import T0, macro_tick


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
    ema = info_of(b, "ema_cross")
    assert ema.source.startswith(own)
    assert ema.hours == "09:00 to 23:30 IST"
    assert (ema.data_from, ema.data_to) == (t0, t0 + 29 * M)
    assert info_of(b, "futures_oi").source.startswith(own)
    peer = info_of(b, "peer_metal")
    assert peer.source.startswith(t.contracts["GOLD"].near.trading_symbol)
    assert {c.result.info is not None for c in b.bias.contributions} == {True}
