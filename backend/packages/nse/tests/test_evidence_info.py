"""Each row of NIFTY's evidence says where its data comes from and what of it there was (E48)."""

from __future__ import annotations

import json
from datetime import date

from tradedisha.core.api.analysis import bias_out
from tradedisha.core.engine.bias_common import BiasComputed, breakdown_json
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.core.market.candles import CandleBuilder
from tradedisha.core.store.db import connect
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.bias import info_of
from tradedisha.testsupport.clock import M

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


def test_index_rows_name_their_instrument_hours_and_the_minutes_they_had() -> None:
    b = _index_bias()
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    ema = info_of(b, "ema_cross")
    assert r.spot.trading_symbol in ema.source
    assert ema.hours == NSE
    assert (ema.data_from, ema.data_to) == (0, 4 * M)  # the closed minutes
    assert r.future.trading_symbol in info_of(b, "vwap_position").source
    pcr = info_of(b, "pcr")
    assert "NIFTY options expiring" in pcr.source
    assert pcr.hours == NSE
    own = [c.result for c in b.bias.contributions if c.result.group != "macro"]
    assert {r.info is not None for r in own} == {True}


def test_a_row_that_brings_its_own_info_keeps_it() -> None:
    own = EvidenceInfo("CRUDEOIL FUT 17 DEC 26 · Upstox market feed", "09:00 to 23:30 IST")
    assert info_of(_index_bias(own), "crude") == own


def test_the_info_is_stored_with_the_bias_and_sent_with_it() -> None:
    b = _index_bias()
    stored = json.loads(breakdown_json(b.bias))
    row = next(i for i in stored["indicators"] if i["name"] == "ema_cross")
    assert row["info"]["hours"] == NSE
    out = bias_out(b)
    sent = next(i for i in out.indicators if i.name == "ema_cross")
    assert sent.info is not None
    assert sent.info.data_to == 4 * M
