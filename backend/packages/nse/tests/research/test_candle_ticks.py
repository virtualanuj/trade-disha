"""Pulled 1-minute candles as the ticks a live feed would have sent (E76)."""

from __future__ import annotations

import pytest

from tradedisha.core.feed.history import HistCandle
from tradedisha.core.indicators.greeks import black76_price, years_between_ms
from tradedisha.core.market.candles import CandleBuilder
from tradedisha.nse.research.candle_ticks import (
    TICK_OFFSETS_MS,
    OptionLeg,
    candle_path,
    key_ticks,
    merge_keys,
)
from tradedisha.testsupport.clock import M

M0 = 1_796_701_500_000  # 08/12/2026 09:15 IST
FUT = "NSE_FO|58875"
SPOT = "NSE_INDEX|Nifty 50"
CALL = "NSE_FO|40001"
EXPIRY_MS = M0 + 6 * 24 * 3600_000  # six days out


def candle(
    key: str, i: int, o: float, h: float, lo: float, c: float, v: int = 0, oi: int | None = None
) -> HistCandle:
    return HistCandle(key, M0 + i * M, o, h, lo, c, v, oi)


def test_a_rising_candle_dips_first_and_a_falling_one_rises_first() -> None:
    assert candle_path(candle(FUT, 0, 100, 105, 98, 104)) == (100, 98, 105, 104)
    assert candle_path(candle(FUT, 0, 100, 105, 98, 99)) == (100, 105, 98, 99)


def test_four_ticks_per_minute_at_fixed_offsets() -> None:
    ticks = key_ticks([candle(FUT, 0, 100, 105, 98, 104, v=90, oi=500)], traded=True)
    assert [t.ts - M0 for t in ticks] == list(TICK_OFFSETS_MS)
    assert [t.ltp for t in ticks] == [100, 98, 105, 104]
    assert all(t.key == FUT for t in ticks)


def test_a_candle_builder_gets_the_candles_back() -> None:
    candles = [
        candle(FUT, 0, 100, 105, 98, 104, v=90, oi=500),
        candle(FUT, 1, 104, 104, 101, 102, v=31, oi=520),
        candle(FUT, 3, 102, 110, 102, 109, v=1, oi=530),  # minute 2 had no trade
    ]
    builder = CandleBuilder()
    for t in key_ticks(candles, traded=True):
        builder.apply(t)
    builder.flush_stale(M0 + 10 * M)
    got = [(c.minute_ts, c.open, c.high, c.low, c.close, c.volume) for c in builder.closed(FUT)]
    assert got == [
        (M0, 100, 105, 98, 104, 90),
        (M0 + M, 104, 104, 101, 102, 31),
        (M0 + 2 * M, 102, 102, 102, 102, 0),  # carried forward, as live
        (M0 + 3 * M, 102, 110, 102, 109, 1),
    ]


def test_volume_is_cumulative_and_open_interest_moves_at_the_minute() -> None:
    candles = [
        candle(FUT, 0, 100, 101, 99, 100, v=10, oi=500),
        candle(FUT, 1, 100, 101, 99, 100, v=20, oi=520),
    ]
    ticks = key_ticks(candles, traded=True)
    assert [t.volume for t in ticks] == [0, 3, 6, 10, 10, 16, 22, 30]
    # the open tick carries the OI as it stood before the minute; the first one has no before
    assert [t.oi for t in ticks] == [500, 500, 500, 500, 500, 520, 520, 520]


def test_an_index_has_no_volume_or_open_interest() -> None:
    ticks = key_ticks([candle(SPOT, 0, 25000, 25010, 24990, 25005)], traded=False)
    assert {(t.volume, t.oi) for t in ticks} == {(None, None)}


def test_an_option_carries_the_iv_that_prices_it_against_the_future() -> None:
    fut = {M0: 25_050.0}
    leg = OptionLeg(strike=25_000, call=True, expiry_ms=EXPIRY_MS)
    ticks = key_ticks(
        [candle(CALL, 0, 160, 170, 150, 165, v=75, oi=900)], traded=True, leg=leg, future=fut
    )
    last = ticks[-1]
    assert last.iv is not None
    assert last.delta is not None
    assert 0.5 < last.delta < 1.0  # in the money
    t_years = years_between_ms(last.ts, EXPIRY_MS)
    assert black76_price(25_050, 25_000, t_years, last.iv * 100, call=True) == pytest.approx(
        165,
        abs=0.2,  # the solver stops within 0.01 IV points: about 0.13 here
    )


def test_an_option_below_intrinsic_has_no_iv() -> None:
    leg = OptionLeg(strike=25_000, call=True, expiry_ms=EXPIRY_MS)
    ticks = key_ticks(
        [candle(CALL, 0, 20, 20, 20, 20, v=1, oi=1)], traded=True, leg=leg, future={M0: 25_100.0}
    )
    assert {(t.iv, t.delta) for t in ticks} == {(None, None)}


def test_an_option_uses_the_latest_future_close_at_or_before_its_minute() -> None:
    leg = OptionLeg(strike=25_000, call=True, expiry_ms=EXPIRY_MS)
    fut = {M0: 25_050.0}
    late = key_ticks(
        [candle(CALL, 2, 165, 165, 165, 165, v=1, oi=1)], traded=True, leg=leg, future=fut
    )
    now = key_ticks(
        [candle(CALL, 0, 165, 165, 165, 165, v=1, oi=1)], traded=True, leg=leg, future=fut
    )
    assert late[-1].iv == pytest.approx(now[-1].iv, abs=0.002)
    early = key_ticks(
        [candle(CALL, 0, 165, 165, 165, 165, v=1, oi=1)],
        traded=True,
        leg=leg,
        future={M0 + M: 25_050.0},
    )
    assert early[-1].iv is None  # no future price yet


def test_merged_keys_are_in_time_order_with_the_spot_last_at_each_instant() -> None:
    fut = key_ticks([candle(FUT, 0, 1, 1, 1, 1, v=1, oi=1)], traded=True)
    spot = key_ticks([candle(SPOT, 0, 2, 2, 2, 2)], traded=False)
    merged = merge_keys({SPOT: spot, FUT: fut}, last=SPOT)
    assert [(t.ts - M0, t.key) for t in merged[:2]] == [(0, FUT), (0, SPOT)]
    assert [t.ts for t in merged] == sorted(t.ts for t in merged)
