"""The session loads, subscribes, re-centres, records and restores the MCX options (E53)."""

from __future__ import annotations

import gzip
import json
import random
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tradedisha.bullion.market import tracker as bullion_mod
from tradedisha.bullion.market.chain import MetalChain
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import IST, DrivenClock, MarketClock
from tradedisha.core.events import EventBus
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.macro.market.tracker import MacroTracker
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.mcx import expiry_ms, fut_record, mcx_records
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.params import app_parameters
from tradedisha.testsupport.settings import FullSettings, full_params
from tradedisha.upstox.instruments.master import mcx_master_path, read_commodities

DAY = date(2026, 11, 12)
GOLD = "MCX_FO|495213"  # the near GOLD future that day; the options are written on it
EXPIRY = date(2026, 11, 26)
STRIKES = [134_000.0 + 500 * i for i in range(9)]  # 134,000 to 138,000


def at(h: int, m: int, s: int = 0) -> int:
    return ist_ms(DAY, h, m, s)


def okey(side: str, strike: float) -> str:
    return f"MCX_FO|9{int(strike)}{1 if side == 'CE' else 2}"


def _option(side: str, strike: float) -> dict[str, Any]:
    return {
        **fut_record("GOLD", "GOLD", EXPIRY, 0),
        "instrument_type": side,
        "instrument_key": okey(side, strike),
        "strike_price": strike,
        "underlying_key": GOLD,
        "trading_symbol": f"GOLD {strike:.0f} {side} 26 NOV 26",
        "expiry": expiry_ms(EXPIRY),
    }


def _file(tmp_path: Path, *, options: bool = True) -> None:
    rows = mcx_records()
    if options:
        rows += [_option(side, s) for s in STRIKES for side in ("CE", "PE")]
    with gzip.open(mcx_master_path(tmp_path, DAY), "wt", encoding="utf-8") as fh:
        json.dump(rows, fh)


def _session(tmp_path: Path, provider: str = "synthetic", **kw: Any) -> Session:  # noqa: ANN401
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "live.sqlite",
        data_dir=tmp_path,
        feed_provider=provider,
        indices=["NIFTY"],
        strike_window=2,
        **kw,
    )
    conn = connect(settings.db_path)
    driven = DrivenClock(datetime(2026, 11, 12, 19, 0, tzinfo=IST))
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        source=driven,
    )
    params = app_parameters(conn, settings)
    params.load()
    return Session(
        settings,
        conn,
        clock,
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        driven_clock=driven,
    )


def _tracker(tmp_path: Path) -> BullionTracker:
    master = read_commodities(mcx_master_path(tmp_path, DAY), bullion_mod.CONTRACTS)
    return BullionTracker(bullion_mod.contracts_from(master, DAY))


async def test_without_an_mcx_file_bullion_starts_with_no_options(tmp_path: Path) -> None:
    s = _session(tmp_path)
    assert await bullion_of(s).load_options(DAY, BullionTracker({}), price=None) is None
    _file(tmp_path, options=False)
    assert await bullion_of(s).load_options(DAY, _tracker(tmp_path), price=None) is None


async def test_the_option_and_underlying_keys_are_subscribed_at_start(tmp_path: Path) -> None:
    _file(tmp_path)
    s = _session(tmp_path)
    tracker = _tracker(tmp_path)
    bullion_of(s).attach(tracker)
    chains = await bullion_of(s).load_options(DAY, tracker, price={"GOLD": 136_100.0})
    assert chains is not None
    bullion_of(s).attach_options(chains)
    macro_of(s).attach(MacroTracker({"gold": tracker.contracts["GOLD"].near}))
    keys = s.subscription_keys()
    assert okey("CE", 136_000.0) in keys
    assert okey("PE", 134_000.0) in keys
    # the near future: a bullion key, an options underlying and macro's gold, once
    assert keys.count(GOLD) == 1
    assert len(keys) == len(set(keys))
    assert chains.for_market("GOLDM") is chains.for_market("GOLD")
    assert chains.for_market("SILVER") is None  # no SILVER options in this file


async def test_option_ticks_are_recorded_and_never_reach_the_index_pipeline(
    tmp_path: Path,
) -> None:
    _file(tmp_path)
    s = _session(tmp_path)
    tracker = _tracker(tmp_path)
    bullion_of(s).attach(tracker)
    chains = await bullion_of(s).load_options(DAY, tracker, price={"GOLD": 136_100.0})
    assert chains is not None
    bullion_of(s).attach_options(chains)
    tick = Tick(key=okey("CE", 136_000.0), ts=at(19, 0, 5), ltp=900.0, oi=50)
    assert s.is_side_market(tick.key)
    s.tick_bus.publish(StampedTick(tick, at(19, 0, 5)))
    s.bullion_tick_store.flush()
    assert TickStore(s._conn, table="bullion_ticks").count() == 1
    assert TickStore(s._conn).count() == 0
    assert nse_of(s).candles.closed(tick.key) == []
    assert tracker.ltp("GOLD") is None  # the futures' tracker ignores it
    assert chains.for_market("GOLD").latest(tick.key) is not None  # type: ignore[union-attr]


async def test_a_recentre_queues_a_subscription_change_that_keeps_the_futures(
    tmp_path: Path,
) -> None:
    _file(tmp_path)
    s = _session(tmp_path)
    tracker = _tracker(tmp_path)
    bullion_of(s).attach(tracker)
    narrow = full_params(
        bullion=BullionParams.model_validate(
            {"bullion": {"option_strike_window": 4, "option_pcr_strikes": 1}}
        )
    )
    s.params = lambda: narrow  # ATM ± 4 of the nine strikes, so a move swaps some
    chains = await bullion_of(s).load_options(DAY, tracker, price={"GOLD": 134_000.0})
    assert chains is not None
    bullion_of(s).attach_options(chains)
    s.subscription_keys()  # what start subscribes
    s.tick_bus.publish(StampedTick(Tick(key=GOLD, ts=at(19, 0, 1), ltp=138_000.0), 0))
    bullion_of(s).close_option_minutes(at(19, 1))
    owner, change = s._sub_changes.get_nowait()
    assert (owner, change.index) == ("bullion_options", "GOLD options")
    assert GOLD not in change.add
    assert GOLD not in change.remove  # a futures key is never dropped by the options


async def test_a_restart_restores_today_s_option_minutes(tmp_path: Path) -> None:
    _file(tmp_path)
    s = _session(tmp_path)
    store = s.bullion_tick_store
    for i in range(5):
        store.add(Tick(key=GOLD, ts=at(19, i), ltp=136_000.0))
        store.add(Tick(key=okey("CE", 136_000.0), ts=at(19, i, 5), ltp=900.0, oi=50 + i))
    store.flush()
    tracker = _tracker(tmp_path)
    chains = await bullion_of(s).load_options(DAY, tracker, price={"GOLD": 136_000.0})
    assert chains is not None
    assert bullion_of(s).restore_options(chains, DAY, before_ms=at(19, 5)) == 5
    gold = chains.for_market("GOLD")
    assert gold is not None
    assert len(gold.history(at(19, 5))) == 5


@pytest.mark.parametrize("price", [{"GOLD": 136_000.0}, {}], ids=["placed", "not placed"])
async def test_a_restart_rebuilds_what_every_tick_would_have(
    tmp_path: Path, price: dict[str, float]
) -> None:
    """Only each minute's last ticks are read (79.2); the chain is the one the whole
    recording gives: across a silence, a move that re-centres the window, strikes that are
    quiet for minutes, and a window its future's first price places."""
    _file(tmp_path)
    s = _session(tmp_path)
    narrow = full_params(
        bullion=BullionParams.model_validate(
            {"bullion": {"option_strike_window": 4, "option_pcr_strikes": 1}}
        )
    )
    s.params = lambda: narrow
    rng = random.Random(7)
    ticks = []
    for sec in range(0, 40 * 60, 4):
        if 10 * 60 <= sec < 16 * 60:
            continue  # six minutes of silence: what came before is not read
        ts = at(19, 0) + sec * 1000 + rng.randrange(4000)
        if rng.random() < 0.2:  # the future climbs from 134,000 to 138,000
            ticks.append(Tick(key=GOLD, ts=ts, ltp=134_000.0 + 4_000 * sec / 2400))
            continue
        key = okey(rng.choice(("CE", "PE")), rng.choice(STRIKES))
        iv = rng.choice((None, rng.uniform(0.1, 0.3)))  # None: unchanged
        ltp, oi = rng.uniform(500, 900), rng.randrange(1, 99)
        ticks.append(Tick(key=key, ts=ts, ltp=ltp, oi=oi, iv=iv))
    store = s.bullion_tick_store
    for t in ticks:
        store.add(t)
    store.flush()
    before = at(19, 40)

    async def chain() -> MetalChain:
        chains = await bullion_of(s).load_options(DAY, _tracker(tmp_path), price=price)
        assert chains is not None
        gold = chains.for_market("GOLD")
        assert gold is not None
        if built_by_the_session:
            assert bullion_of(s).restore_options(chains, DAY, before_ms=before) == 24
        else:
            gold.restore(ticks, before_ms=before, max_gap_ms=5 * MINUTE_MS)
        return gold

    built_by_the_session = False
    every = await chain()
    built_by_the_session = True
    ends = await chain()
    assert ends.history(before) == every.history(before)
    assert (ends.window, ends.price) == (every.window, every.price)
    assert ends.last_tick_ts == every.last_tick_ts
    assert [ends.latest(k) for k in ends.keys] == [every.latest(k) for k in ends.keys]


async def test_replay_rebuilds_the_chain_from_recorded_option_ticks(tmp_path: Path) -> None:
    _file(tmp_path)
    s = _session(
        tmp_path,
        "replay",
        replay_speed=0,
        replay_date=DAY.isoformat(),
        replay_bullion=True,
    )
    store = TickStore(s._conn, table="bullion_ticks")
    for i in range(40):
        t = at(19, 0) + i * MINUTE_MS
        store.add(Tick(key=GOLD, ts=t, ltp=136_000.0 + i * 10))
        store.add(Tick(key=okey("CE", 136_000.0), ts=t + 5_000, ltp=900.0, oi=50 + i))
        store.add(Tick(key=okey("PE", 136_000.0), ts=t + 6_000, ltp=880.0, oi=70 + i))
    store.flush()
    nse = TickStore(s._conn)
    nse.add(Tick(key="NSE_INDEX|Nifty 50", ts=at(15, 29), ltp=25_000.0))
    nse.flush()
    await s.start()
    await s.feed_ended.wait()  # set when the recording ends
    await s.stop()
    chains = bullion_of(s).chains
    assert chains is not None
    gold = chains.for_market("GOLD")
    assert gold is not None
    assert len(gold.history(at(19, 40))) >= 35
    rows = s._conn.execute(
        "SELECT breakdown_json FROM bias_minutes WHERE idx = 'GOLD' ORDER BY minute_ts DESC"
    ).fetchall()
    assert rows
    last = json.loads(rows[0]["breakdown_json"])
    pcr = next(i for i in last["indicators"] if i["name"] == "option_pcr")
    assert pcr["quality"] == "ok"
