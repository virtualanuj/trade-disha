"""A restart rebuilds today's per-minute book and buy/sell split from recorded ticks."""

from __future__ import annotations

from dataclasses import fields, replace
from typing import Any

from tradedisha.bullion.indicators.futures import MinuteBook, futures_oi_buildup, net_volume
from tradedisha.bullion.market.tracker import RESTORE_COLS, BullionTracker
from tradedisha.bullion.parameters import Bullion
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx import quoted_tracker, stamped
from tradedisha.testsupport.mcx_files import TODAY

GOLD, GOLD_NEXT = "MCX_FO|495213", "MCX_FO|559933"


T0 = ist_ms(TODAY, 9, 5)


def _t(ts: int, ltp: float, **kw: Any) -> Tick:  # noqa: ANN401
    return Tick(key=GOLD, ts=ts, ltp=ltp, **kw)


def _seeded(t: BullionTracker, minutes: int) -> None:
    """Upstox's backfill: OHLCV, no buy/sell split."""
    t.seed(
        "GOLD",
        [Candle(GOLD, T0 + i * MINUTE_MS, 100.0, 101.0, 99.0, 100.0, 50) for i in range(minutes)],
    )


def test_the_book_is_rebuilt_from_recorded_ticks_merged_as_live() -> None:
    t = quoted_tracker()
    ticks = [
        _t(T0, 136000.0, oi=1000, tbq=50, tsq=70, bid_qty5=5, ask_qty5=6),
        _t(T0 + 30_000, 136010.0, tbq=55),  # the rest unchanged, carried over
        Tick(key=GOLD_NEXT, ts=T0 + 40_000, ltp=138000.0, oi=9),  # next month: not read
        _t(T0 + MINUTE_MS, 136020.0, oi=1010),
        _t(T0 + 2 * MINUTE_MS, 1.0, oi=1),  # the minute in progress at the restart: left out
    ]
    assert t.restore(ticks, before_ms=T0 + 2 * MINUTE_MS) == 2
    assert t.minute_book("GOLD", T0 + 2 * MINUTE_MS) == [
        MinuteBook(T0, 136010.0, 1000, 55, 70, 5, 6),
        MinuteBook(T0 + MINUTE_MS, 136020.0, 1010, 55, 70, 5, 6),
    ]


def test_recorded_trades_give_the_backfilled_minutes_their_buy_sell_split() -> None:
    t = quoted_tracker()
    _seeded(t, 3)
    ticks = [
        _t(T0, 100.0, volume=1000, bid=99.0, ask=100.0),
        _t(T0 + 10_000, 100.0, volume=1010, bid=99.0, ask=100.0),  # at the ask: 10 bought
        _t(T0 + 35_000, 99.0, volume=1014, bid=99.0, ask=100.0),  # at the bid: 4 sold
        _t(T0 + MINUTE_MS + 5_000, 100.0, volume=1020, bid=99.0, ask=100.0),  # 6 bought
    ]  # nothing recorded in the third minute: the app was off
    t.restore(ticks, before_ms=T0 + 3 * MINUTE_MS)
    got = [(c.buy_volume, c.sell_volume) for c in t.closed_candles("GOLD")]
    assert got == [(10, 4), (6, 0), (None, None)]
    assert [c.volume for c in t.closed_candles("GOLD")] == [50, 50, 50]  # Upstox's, kept


def test_after_a_restore_the_votes_read_at_once() -> None:
    p = Bullion()
    n = max(p.oi_window_minutes, p.flow_window_minutes) + 1
    t = quoted_tracker()
    _seeded(t, n)
    ticks = []
    for i in range(n):
        m = T0 + i * MINUTE_MS
        ticks += [
            _t(m, 100.0 + i, volume=1000 + 20 * i, oi=1000 + 10 * i, bid=99.0 + i, ask=100.0 + i),
            _t(m + 30_000, 100.0 + i, volume=1010 + 20 * i, bid=99.0 + i, ask=100.0 + i),
        ]
    t.restore(ticks, before_ms=T0 + n * MINUTE_MS)
    upto = T0 + (n - 1) * MINUTE_MS
    assert futures_oi_buildup(t.minute_book("GOLD", upto), p).quality == "ok"
    assert net_volume(t.closed_candles("GOLD"), p).quality == "ok"


def test_recorded_data_too_old_at_the_restart_is_not_used() -> None:
    t = quoted_tracker()
    _seeded(t, 20)
    ticks = [_t(T0 + i * MINUTE_MS, 100.0, oi=1000, volume=1000 + i) for i in range(10)]
    # the app was off from minute 10; the restart comes at minute 20, 10 minutes later
    assert t.restore(ticks, before_ms=T0 + 20 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS) == 0
    assert t.minute_book("GOLD", T0 + 20 * MINUTE_MS) == []
    assert {c.buy_volume for c in t.closed_candles("GOLD")} == {None}


def test_only_the_unbroken_run_up_to_the_restart_is_used() -> None:
    t = quoted_tracker()
    early = [_t(T0 + i * MINUTE_MS, 100.0, oi=900) for i in range(3)]  # then 10 minutes silent
    late = [_t(T0 + (13 + i) * MINUTE_MS, 100.0, oi=1000) for i in range(4)]
    restored = t.restore(early + late, before_ms=T0 + 18 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS)
    assert restored == 4
    assert [b.oi for b in t.minute_book("GOLD", T0 + 18 * MINUTE_MS)] == [1000] * 4


def test_each_contract_is_judged_on_its_own_recording() -> None:
    t = quoted_tracker()
    silver = t.near_key("SILVER")
    ticks = [
        _t(T0, 100.0, oi=1000),  # gold: last recorded 10 minutes before the restart
        Tick(key=silver, ts=T0 + 8 * MINUTE_MS, ltp=90.0, oi=500),
    ]
    assert t.restore(ticks, before_ms=T0 + 10 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS) == 1
    assert t.minute_book("GOLD", T0 + 10 * MINUTE_MS) == []
    assert [b.oi for b in t.minute_book("SILVER", T0 + 10 * MINUTE_MS)] == [500]


def test_live_ticks_carry_on_after_the_restored_minutes() -> None:
    t = quoted_tracker()
    t.restore([_t(T0, 100.0, oi=1000)], before_ms=T0 + MINUTE_MS)
    t.on_tick(stamped(GOLD, T0 + MINUTE_MS + 1_000, 101.0, oi=1001))
    assert [b.oi for b in t.minute_book("GOLD", T0 + MINUTE_MS)] == [1000, 1001]


def test_a_restore_reads_no_more_of_a_tick_than_the_columns_it_names() -> None:
    """The start reads only `RESTORE_COLS` of each recorded tick (spec §12.3): a tick with
    every other field left out restores what the whole tick does."""
    whole = [
        Tick(
            key=GOLD,
            ts=T0 + i * 20_000,
            ltp=100.0 + i % 3,
            volume=1000 + 7 * i,
            oi=5000 + i,
            bid=99.5 + i % 2,
            ask=100.5 + i % 2,
            iv=12.0,
            delta=0.5,
            close_prev=98.0,
            bid_qty=3 + i,
            ask_qty=4 + i,
            bid_qty5=30 + i,
            ask_qty5=40 + i,
            tbq=500 + i,
            tsq=600 + i,
            atp=100.1,
            ltq=7,
            day_open=99.0,
            day_high=103.0,
            day_low=97.0,
        )
        for i in range(12)
    ]
    kept = {"key", "ts", "ltp", *RESTORE_COLS}
    blank: dict[str, Any] = {f.name: None for f in fields(Tick) if f.name not in kept}
    narrow = [replace(t, **blank) for t in whole]

    def restored(ticks: list[Tick]) -> tuple[object, object]:
        t = quoted_tracker()
        _seeded(t, 4)
        t.restore(ticks, before_ms=T0 + 4 * MINUTE_MS)
        return t.minute_book("GOLD", T0 + 4 * MINUTE_MS), t.closed_candles("GOLD")

    assert restored(narrow) == restored(whole)
    assert restored(whole)[0]  # and there is something to compare
