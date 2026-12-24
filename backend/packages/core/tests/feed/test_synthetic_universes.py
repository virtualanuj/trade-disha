"""The synthetic provider's universes without a spot: a metal or a currency walks on its
first future, its other futures follow, and a universe can keep its market's hours."""

from __future__ import annotations

import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.core.feed.synthetic import SyntheticProvider, SyntheticUniverse

NEAR, NEXT, MINI = "MCX_FO|GOLD FUT 05 FEB 27", "MCX_FO|GOLD FUT 05 APR 27", "MCX_FO|GOLDM"
CALL = "MCX_FO|GOLD 127000 CE 29 JAN 27"


def gold(*, is_open: object = None, fut_oi: bool = True) -> SyntheticUniverse:
    return SyntheticUniverse(
        index="GOLD",
        spot_key=None,
        fut_key=NEAR,
        anchor=127_000.0,
        step=500.0,
        options=((CALL, 127_000.0, "CE"),),
        linked=((NEXT, 0.01), (MINI, 0.0)),
        fut_oi=fut_oi,
        is_open=is_open,  # type: ignore[arg-type]
    )


class Clock:
    def __init__(self) -> None:
        self.ms = 1_797_000_000_000

    def __call__(self) -> int:
        self.ms += 50
        return self.ms


async def collect(provider: SyntheticProvider, keys: list[str], n: int) -> list[Tick]:
    await provider.connect()
    await provider.subscribe(keys)
    out: list[Tick] = []
    async for t in provider.ticks():
        out.append(t)
        if len(out) == n:
            await provider.close()
    return out


async def test_the_walk_steps_on_the_first_future_and_the_others_follow() -> None:
    p = SyntheticProvider([gold()], ticks_per_second=1e6, seed=3, clock_ms=Clock())
    ticks = await collect(p, [NEAR, NEXT, MINI, CALL], 400)
    by: dict[str, list[Tick]] = {}
    for t in ticks:
        by.setdefault(t.key, []).append(t)
    assert set(by) == {NEAR, NEXT, MINI, CALL}
    for key in (NEAR, NEXT, MINI):
        for t in by[key]:
            assert t.bid is not None
            assert t.ask is not None
            assert t.bid < t.ltp < t.ask
            assert t.oi is not None
            assert t.oi > 0
            assert t.tbq is not None
            assert t.bid_qty5 is not None
            assert t.volume is not None
            assert t.atp is not None
            assert t.ltq is not None
    near = sum(t.ltp for t in by[NEAR]) / len(by[NEAR])
    later = sum(t.ltp for t in by[NEXT]) / len(by[NEXT])
    mini = sum(t.ltp for t in by[MINI]) / len(by[MINI])
    assert later == pytest.approx(near * 1.01, rel=0.002)  # its premium, within the walk's drift
    assert mini == pytest.approx(near, rel=0.002)
    assert all(abs(t.ltp - 127_000) < 5_000 for t in by[NEAR])  # a walk near its anchor
    assert by[CALL][0].oi is not None
    assert by[CALL][0].iv is not None


async def test_volume_is_kept_per_future() -> None:
    p = SyntheticProvider([gold()], ticks_per_second=1e6, seed=5, clock_ms=Clock())
    ticks = await collect(p, [NEAR, MINI], 200)
    for key in (NEAR, MINI):
        own = [t for t in ticks if t.key == key]
        assert own[-1].volume == sum(t.ltq or 0 for t in own)


async def test_no_open_interest_unless_asked() -> None:
    p = SyntheticProvider([gold(fut_oi=False)], ticks_per_second=1e6, seed=5, clock_ms=Clock())
    ticks = await collect(p, [NEAR], 20)
    assert {t.oi for t in ticks} == {None}


async def test_a_universe_outside_its_hours_stays_quiet() -> None:
    clock = Clock()
    usd = SyntheticUniverse("USDINR", None, "NCD_FO|USDINR", 90.5, 0.25)
    closed = SyntheticProvider(
        [gold(is_open=lambda _: False), usd], ticks_per_second=1e6, seed=1, clock_ms=clock
    )
    ticks = await collect(closed, [NEAR, NEXT, "NCD_FO|USDINR"], 50)
    assert {t.key for t in ticks} == {"NCD_FO|USDINR"}
    # a currency prices in fractions of a paisa
    assert any(round(t.ltp, 2) != t.ltp for t in ticks)


async def test_hours_are_read_at_each_round() -> None:
    clock = Clock()
    opens_at = clock.ms + 2_000
    p = SyntheticProvider(
        [gold(is_open=lambda ms: ms >= opens_at)], ticks_per_second=1e6, seed=1, clock_ms=clock
    )
    ticks = await collect(p, [NEAR], 5)
    assert all(t.ts >= opens_at for t in ticks)


async def test_a_share_walks_on_its_price_step_with_five_levels_of_book() -> None:
    share = SyntheticUniverse("RELIANCE", None, "NSE_EQ|S1", 2_950.0, 30.0, tick_size=0.1)
    p = SyntheticProvider([share], ticks_per_second=2_000, seed=3)
    await p.connect()
    await p.subscribe(["NSE_EQ|S1"])
    got = []
    async for t in p.ticks():
        got.append(t)
        if len(got) == 50:
            break
    await p.close()

    for t in got:
        assert t.depth is not None
        assert len(t.depth) == 5
        prices = [x for bid, _, ask, _ in t.depth for x in (bid, ask)]
        assert all(abs(x / 0.1 - round(x / 0.1)) < 1e-6 for x in (t.ltp, *prices))
        assert [b for b, *_ in t.depth] == sorted((b for b, *_ in t.depth), reverse=True)
        assert (t.bid, t.bid_qty, t.ask, t.ask_qty) == t.depth[0]
        assert t.bid is not None
        assert t.ask is not None
        assert t.bid < t.ask
        assert t.bid_qty5 == sum(q for _, q, _, _ in t.depth)
        assert t.close_prev == 2_950.0
        assert t.day_low is not None
        assert t.day_high is not None
        assert t.day_low <= t.ltp <= t.day_high
    assert got[-1].volume == sum(t.ltq or 0 for t in got)
