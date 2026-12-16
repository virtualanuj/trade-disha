"""BiasEngine evaluates on spot-candle close and persists; params are read per evaluation."""

import json
from datetime import date

import pytest

from tradedisha.core.engine.bias_common import BiasComputed, breakdown_json, compute_overlays
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.db import connect
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState

M = 60_000
TODAY = date(2026, 11, 12)


def test_engine_runs_on_spot_close_and_uses_latest_params() -> None:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    chains = {"NIFTY": ChainState.from_resolved(r)}
    conn = connect(":memory:")
    params = ParameterSet()
    seen: list[BiasComputed] = []
    engine = BiasEngine(
        candles=candles,
        chains=chains,
        resolved={"NIFTY": r},
        params=lambda: params,
        conn=conn,
        on_bias=seen.append,
    )
    spot, fut = r.spot.instrument_key, r.future.instrument_key

    # 30 rising minutes of spot and futures
    for i in range(31):
        candles.apply(Tick(key=fut, ts=i * M, ltp=25_040.0 + i * 5, volume=1_000 * (i + 1)))
        candles.apply(Tick(key=spot, ts=i * M, ltp=25_000.0 + i * 5))

    assert engine.evaluations == 30
    last = seen[-1]
    assert last.index == "NIFTY"
    assert last.bias.label == "Bullish"
    names = {c.result.name for c in last.bias.contributions}
    assert len(names) == 9
    ok = {c.result.name for c in last.bias.contributions if c.result.quality == "ok"}
    assert {"ema_cross", "vwap_position", "supertrend"} <= ok  # trend group has data
    assert last.overlays.ema_fast is not None
    assert len(engine.overlays["NIFTY"]) == 30
    assert len(engine.history("NIFTY", 0, 100 * M)) == 30

    # a parameter change is picked up at the next evaluation
    params = ParameterSet.model_validate(
        {"bias": {"neutral_band": 0.99, "setup_threshold": 0.995, "entry_threshold": 0.995}}
    )
    candles.apply(Tick(key=spot, ts=31 * M, ltp=25_200.0))
    assert seen[-1].bias.label == "Neutral"


def test_macro_evidence_joins_the_bias_with_its_share() -> None:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    asked: list[tuple[str, int]] = []

    def macro(index: str, minute_ts: int) -> list[IndicatorResult]:
        asked.append((index, minute_ts))
        return [IndicatorResult("crude", "macro", -1.0, "Crude +0.80% in 30 min")]

    seen: list[BiasComputed] = []
    BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=ParameterSet,
        conn=connect(":memory:"),
        on_bias=seen.append,
        macro=macro,
    )
    spot = r.spot.instrument_key
    candles.apply(Tick(key=spot, ts=0, ltp=25_000.0))
    candles.apply(Tick(key=spot, ts=M, ltp=25_005.0))

    b = seen[-1].bias
    assert asked == [("NIFTY", 0)]  # asked for the index and minute being evaluated
    crude = next(c for c in b.contributions if c.result.name == "crude")
    assert crude.weight == pytest.approx(0.10)
    assert b.group_scores["macro"] == -1.0
    assert '"crude"' in breakdown_json(b)  # stored with the bias and with any signal


def test_a_factor_switched_off_in_config_weighs_nothing_and_is_marked() -> None:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    conn = connect(":memory:")
    params = ParameterSet.model_validate({"factors": {"nifty": {"crude": "off"}}})

    def macro(_index: str, _minute_ts: int) -> list[IndicatorResult]:
        return [
            IndicatorResult("crude", "macro", -1.0, "Crude +0.80% in 30 min"),
            IndicatorResult("gold", "macro", 0.5, "Gold -0.20% in 30 min"),
        ]

    seen: list[BiasComputed] = []
    BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=lambda: params,
        conn=conn,
        on_bias=seen.append,
        macro=macro,
    )
    spot = r.spot.instrument_key
    candles.apply(Tick(key=spot, ts=0, ltp=25_000.0))
    candles.apply(Tick(key=spot, ts=M, ltp=25_005.0))

    b = seen[-1].bias
    by = {c.result.name: c for c in b.contributions}
    assert (by["crude"].enabled, by["crude"].weight) == (False, 0.0)
    assert by["gold"].weight == pytest.approx(0.10)  # gold carries the whole macro share
    assert b.group_scores["macro"] == 0.5
    stored = json.loads(conn.execute("SELECT breakdown_json FROM bias_minutes").fetchone()[0])
    flags = {i["name"]: i["enabled"] for i in stored["indicators"]}
    assert flags["crude"] is False
    assert flags["gold"] is True


def test_redraw_recomputes_the_overlays_from_a_repaired_minute_on() -> None:
    """E69: after a gap's carried-forward minutes are replaced, the lines from the gap on
    are drawn again from the real candles; each point keeps its VWAP."""
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    engine = BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=ParameterSet,
        conn=connect(":memory:"),
        on_bias=lambda _b: None,
    )
    spot, fut = r.spot.instrument_key, r.future.instrument_key
    for i in [*range(20), 25, 26, 27]:  # 20..24 carried forward
        candles.apply(Tick(key=fut, ts=i * M, ltp=25_040.0 + i * 5, volume=1_000 * (i + 1)))
        candles.apply(Tick(key=spot, ts=i * M, ltp=25_000.0 + i * 5))
    before = {p.minute_ts: p for p in engine.overlays["NIFTY"]}
    real = [Candle(spot, i * M, *(25_000.0 + i * 5,) * 4) for i in range(20, 25)]
    candles.fill(spot, real)

    assert engine.redraw("NIFTY", 20 * M) == 7  # 20..26
    after = {p.minute_ts: p for p in engine.overlays["NIFTY"]}
    assert after[19 * M] == before[19 * M]
    closed = candles.closed(spot)
    for i in range(20, 27):
        upto = [c for c in closed if c.minute_ts <= i * M]
        want = compute_overlays(upto, before[i * M].vwap, ParameterSet().trend)
        assert after[i * M] == want
    assert after[22 * M] != before[22 * M]
