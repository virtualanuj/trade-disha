"""BiasEngine evaluates on spot-candle close and persists; params are read per evaluation."""

import json
from datetime import date

import pytest

from tradedisha.core.engine.bias_common import BiasComputed, breakdown_json, compute_overlays
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.store.db import connect
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse_params import nse_params

TODAY = date(2026, 11, 12)


def test_engine_runs_on_spot_close_and_uses_latest_params() -> None:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    chains = {"NIFTY": ChainState.from_resolved(r)}
    conn = connect(":memory:")
    params = nse_params()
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
    params = nse_params(
        {"bias": {"neutral_band": 0.99, "setup_threshold": 0.995, "entry_threshold": 0.995}}
    )
    candles.apply(Tick(key=spot, ts=31 * M, ltp=25_200.0))
    assert seen[-1].bias.label == "Neutral"


def _future_read(seen: list[BiasComputed]) -> dict[int, tuple[float, float] | None]:
    """The future's close and the day's VWAP each minute's bias read, from its VWAP vote's
    evidence; None while the day has no VWAP (the future's first minute has no volume of its
    own: the feed's volume is the day's total)."""
    votes = {
        b.minute_ts // M: c.result.value
        for b in seen
        for c in b.bias.contributions
        if c.result.name == "vwap_position"
    }
    return {m: (v["close"], v["vwap"]) if "close" in v else None for m, v in votes.items()}


# what every order of arrival must read: the minute's own close, the VWAP up to that minute
OWN_MINUTES = {
    0: None,
    1: (25_045.0, 25_045.0),
    2: (25_050.0, 25_047.5),
    3: (25_055.0, 25_050.0),
}


def _engine(seen: list[BiasComputed]) -> tuple[CandleBuilder, str, str]:
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=nse_params,
        conn=connect(":memory:"),
        on_bias=seen.append,
    )
    return candles, r.spot.instrument_key, r.future.instrument_key


@pytest.mark.parametrize("first", ["future", "spot"])
def test_a_minutes_bias_reads_the_futures_own_minute_whichever_ticks_first(first: str) -> None:
    """The spot's first tick of the next minute starts the evaluation. When it arrives before
    the future's, the future's candle of the minute is still open: it is that minute's all the
    same, and the one before is a minute old."""
    seen: list[BiasComputed] = []
    candles, spot, fut = _engine(seen)
    order = (fut, spot) if first == "future" else (spot, fut)
    for i in range(5):
        for key in order:
            ltp = 25_040.0 + i * 5 if key == fut else 25_000.0 + i * 5
            candles.apply(Tick(key=key, ts=i * M, ltp=ltp, volume=1_000 * (i + 1)))

    assert _future_read(seen) == OWN_MINUTES


def test_minutes_closed_together_each_read_the_futures_own_minute() -> None:
    """The index stood still at its source for three minutes while the future traded; its next
    tick closes them together, and each is evaluated on the future as it stood at that minute,
    not on the future's latest close and VWAP."""
    seen: list[BiasComputed] = []
    candles, spot, fut = _engine(seen)
    candles.apply(Tick(key=spot, ts=0, ltp=25_000.0))
    for i in range(5):
        candles.apply(Tick(key=fut, ts=i * M, ltp=25_040.0 + i * 5, volume=1_000 * (i + 1)))
    candles.apply(Tick(key=spot, ts=4 * M + 1_000, ltp=25_020.0))

    assert _future_read(seen) == OWN_MINUTES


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
        params=nse_params,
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
    params = nse_params({"factors": {"crude": "off"}})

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
    """After a gap's carried-forward minutes are replaced, the lines from the gap on
    are drawn again from the real candles; each point keeps its VWAP."""
    master = build_synthetic_master(TODAY)
    r = resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)
    candles = CandleBuilder()
    engine = BiasEngine(
        candles=candles,
        chains={"NIFTY": ChainState.from_resolved(r)},
        resolved={"NIFTY": r},
        params=nse_params,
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
        want = compute_overlays(upto, before[i * M].vwap, nse_params().trend)
        assert after[i * M] == want
    assert after[22 * M] != before[22 * M]
