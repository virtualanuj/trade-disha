"""Synthetic and replay providers honour the provider contract."""

from datetime import date, datetime

import pytest

from tradedisha.core.clock import IST, DrivenClock
from tradedisha.core.feed.provider import Tick
from tradedisha.core.feed.replay import ReplayProvider
from tradedisha.core.feed.synthetic import SyntheticProvider, SyntheticUniverse
from tradedisha.core.instruments.models import ResolvedIndex
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.clock import ist_ms

TODAY = date(2026, 11, 12)


def _resolved() -> list[ResolvedIndex]:
    master = build_synthetic_master(TODAY)
    return [
        resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=2),
    ]


def _universes() -> list[SyntheticUniverse]:
    return [SyntheticUniverse.from_resolved(r) for r in _resolved()]


async def test_synthetic_emits_only_subscribed_keys_with_plausible_prices() -> None:
    resolved = _resolved()
    nifty = resolved[0]
    p = SyntheticProvider(_universes(), ticks_per_second=2000, seed=1)
    await p.connect()
    await p.subscribe([nifty.spot.instrument_key, nifty.future.instrument_key])
    assert p.health().state == "connected"
    assert p.health().subscribed == 2

    seen: list[Tick] = []
    async for t in p.ticks():
        seen.append(t)
        if len(seen) >= 20:
            break
    await p.close()

    keys = {t.key for t in seen}
    assert keys == {nifty.spot.instrument_key, nifty.future.instrument_key}
    spots = [t.ltp for t in seen if t.key == nifty.spot.instrument_key]
    assert all(24_000 < x < 26_000 for x in spots)
    futs = [t for t in seen if t.key == nifty.future.instrument_key]
    assert all(t.volume is not None for t in futs)
    assert p.health().state == "disconnected"


async def test_synthetic_option_ticks_carry_oi_and_iv() -> None:
    resolved = _resolved()
    nifty = resolved[0]
    p = SyntheticProvider(_universes(), ticks_per_second=2000, seed=2)
    await p.connect()
    await p.subscribe(nifty.option_keys)
    first: Tick | None = None
    async for t in p.ticks():
        first = t
        break
    await p.close()
    assert first is not None
    assert first.oi is not None
    assert first.oi > 0
    assert first.iv is not None
    assert 0 < first.iv < 1  # a fraction, as Upstox sends it
    assert first.delta is not None
    assert 0 < abs(first.delta) < 1
    assert first.theta is not None
    assert first.theta < 0  # an option loses value with time
    assert None not in (first.gamma, first.vega, first.rho)
    assert first.ltp >= 0.05


async def test_replay_emits_recorded_ticks_in_order_and_drives_clock() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(TODAY, 9, 15)
    for i in range(5):
        store.add(Tick(key="A" if i % 2 == 0 else "B", ts=t0 + i * 1000, ltp=float(i)))
    store.flush()

    clock = DrivenClock(datetime(2026, 11, 12, 9, 0, tzinfo=IST))
    p = ReplayProvider([store], TODAY, speed=0, clock=clock, drop_ranges=[(t0 + 2000, t0 + 3000)])
    await p.connect()
    await p.subscribe(["A", "B"])

    out = [t async for t in p.ticks()]

    assert [t.ltp for t in out] == [0.0, 1.0, 3.0, 4.0]  # tick at t0+2000 dropped
    assert clock().hour == 9
    assert clock().second == 4
    assert p.health().state == "disconnected"
    assert p.emitted == 4


async def test_replay_plays_flat_out_to_its_first_minute_and_then_at_its_speed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(TODAY, 9, 15)
    for i in range(5):
        store.add(Tick(key="A", ts=t0 + i * 60_000, ltp=float(i)))
    store.flush()
    waits: list[float] = []

    async def noted(seconds: float) -> None:
        if seconds > 0:
            waits.append(seconds)

    monkeypatch.setattr("tradedisha.core.feed.replay.asyncio.sleep", noted)
    p = ReplayProvider([store], TODAY, speed=10, from_ms=t0 + 150_000)
    out = [t async for t in p.ticks()]

    assert [t.ltp for t in out] == [0.0, 1.0, 2.0, 3.0, 4.0]  # nothing is left out
    assert waits == [3.0, 6.0]  # half a minute from 09:17:30, then a whole one, at 10x


async def test_a_followed_day_goes_on_as_it_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = connect(":memory:")
    ticks, side = TickStore(conn), TickStore(conn, table="bullion_ticks")
    t0 = ist_ms(TODAY, 9, 15)

    def recorded(store: TickStore, at: int, ltp: float) -> None:
        store.add(Tick(key="A", ts=t0 + at, ltp=ltp))
        store.flush()

    recorded(ticks, 0, 1.0)
    recorded(ticks, 60_000, 2.0)
    wall = [t0 + 120_000]
    turns = 0

    async def turn(seconds: float) -> None:
        """Between two reads: what the other app records meanwhile."""
        nonlocal turns
        if seconds == 0:
            return
        turns += 1
        wall[0] += 1_000
        if turns == 1:
            recorded(side, 121_500, 5.0)
            recorded(ticks, 121_000, 4.0)
        elif turns == 6:
            await p.close()

    monkeypatch.setattr("tradedisha.core.feed.replay.asyncio.sleep", turn)
    monkeypatch.setattr("tradedisha.core.feed.replay.epoch_ms_now", lambda: wall[0])
    clock = DrivenClock(datetime(2026, 11, 12, 8, 0, tzinfo=IST))
    p = ReplayProvider([ticks, side], TODAY, speed=1, clock=clock, follow=True)
    out: list[float] = []
    times: list[datetime] = []
    async for t in p.ticks():
        if t.ltp == 1.0:  # recorded while the morning is played
            recorded(ticks, 119_000, 3.0)
        out.append(t.ltp)
        times.append(clock())
    times.append(clock())

    assert out == [1.0, 2.0, 3.0, 4.0, 5.0]  # each once, both tables by time
    assert times == sorted(times)
    assert times[-1] > times[-2]  # it goes on while no tick comes


async def test_a_followed_day_ends_with_the_day(monkeypatch: pytest.MonkeyPatch) -> None:
    store = TickStore(connect(":memory:"))
    monkeypatch.setattr(
        "tradedisha.core.feed.replay.epoch_ms_now", lambda: ist_ms(TODAY, 23, 59) + 61_000
    )
    p = ReplayProvider([store], TODAY, follow=True)
    assert [t async for t in p.ticks()] == []


async def test_replay_filters_to_subscribed_keys() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(TODAY, 10)
    store.add(Tick(key="A", ts=t0, ltp=1.0))
    store.add(Tick(key="B", ts=t0 + 1, ltp=2.0))
    store.flush()
    p = ReplayProvider([store], TODAY, speed=0)
    await p.subscribe(["B"])
    out = [t async for t in p.ticks()]
    assert [t.key for t in out] == ["B"]


async def test_synthetic_health_reports_last_tick() -> None:
    p = SyntheticProvider(_universes(), ticks_per_second=2000, seed=3)
    await p.connect()
    await p.subscribe(["NSE_INDEX|Nifty 50"])
    assert p.health().last_tick_ts is None
    async for _ in p.ticks():
        break
    await p.close()
    assert p.health().last_tick_ts is not None


async def _collect(p: SyntheticProvider, keys: list[str], n: int) -> list[Tick]:
    await p.connect()
    await p.subscribe(keys)
    seen: list[Tick] = []
    async for t in p.ticks():
        seen.append(t)
        if len(seen) >= n:
            break
    await p.close()
    return seen


async def test_synthetic_futures_and_options_carry_order_flow_fields() -> None:
    nifty = _resolved()[0]
    p = SyntheticProvider(_universes(), ticks_per_second=5000, seed=3)
    keys = [nifty.spot.instrument_key, nifty.future.instrument_key, *nifty.option_keys]

    seen = await _collect(p, keys, 60)

    traded = [t for t in seen if t.key != nifty.spot.instrument_key]
    assert traded
    for t in traded:
        assert t.bid is not None
        assert t.ask is not None
        assert t.bid < t.ask
        assert all((t.bid_qty, t.ask_qty, t.bid_qty5, t.ask_qty5, t.tbq, t.tsq, t.ltq))
        assert (t.bid_qty5 or 0) >= (t.bid_qty or 0)
    assert all(t.atp for t in traded if t.key == nifty.future.instrument_key)
    spot = next(t for t in seen if t.key == nifty.spot.instrument_key)
    assert spot.bid_qty5 is None  # an index has no order book


async def test_synthetic_book_leans_with_a_rising_market() -> None:
    nifty = _resolved()[0]
    p = SyntheticProvider(_universes(), ticks_per_second=5000, seed=4, trend_per_tick=0.004)
    row = next(s for s in nifty.strikes if s.strike == nifty.atm)
    keys = [
        nifty.spot.instrument_key,
        nifty.future.instrument_key,
        row.ce.instrument_key,
        row.pe.instrument_key,
    ]

    seen = (await _collect(p, keys, 400))[100:]  # after the lean has built up

    def lean(key: str) -> float:
        ticks = [t for t in seen if t.key == key]
        bids = sum(t.bid_qty5 or 0 for t in ticks)
        asks = sum(t.ask_qty5 or 0 for t in ticks)
        return (bids - asks) / (bids + asks)

    assert lean(nifty.future.instrument_key) > 0.1
    assert lean(row.ce.instrument_key) > 0.1
    assert lean(row.pe.instrument_key) < -0.1
