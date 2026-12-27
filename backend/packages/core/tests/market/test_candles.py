"""Candle builder: minute boundaries, gap fill, volume deltas, VWAP, stale flush."""

import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import Candle, CandleBuilder, CandleStore, trade_side
from tradedisha.core.store.db import connect
from tradedisha.testsupport.clock import M

T0 = 1_700_000_000_000 // M * M  # aligned minute start


def forming(b: CandleBuilder, key: str = "F") -> Candle:
    """The bar in progress, which the test expects there to be."""
    bar = b.current(key)
    assert bar is not None
    return bar


def tick(ts: int, ltp: float, vol: int | None = None) -> Tick:
    return Tick(key="F", ts=ts, ltp=ltp, volume=vol)


def test_builds_ohlc_and_closes_on_next_minute() -> None:
    b = CandleBuilder()
    assert b.apply(tick(T0 + 1_000, 100.0)) == []
    assert b.apply(tick(T0 + 20_000, 103.0)) == []
    assert b.apply(tick(T0 + 40_000, 99.0)) == []
    closed = b.apply(tick(T0 + M + 500, 101.0))
    assert len(closed) == 1
    c = closed[0]
    assert (c.open, c.high, c.low, c.close, c.ticks) == (100.0, 103.0, 99.0, 99.0, 3)
    assert c.minute_ts == T0
    assert forming(b).open == 101.0


def test_gap_minutes_are_synthetic_carry_forward() -> None:
    b = CandleBuilder()
    b.apply(tick(T0, 100.0))
    closed = b.apply(tick(T0 + 3 * M, 110.0))
    assert [c.minute_ts for c in closed] == [T0, T0 + M, T0 + 2 * M]
    assert [c.synthetic for c in closed] == [False, True, True]
    assert closed[2].close == 100.0


def test_volume_is_delta_of_cumulative_and_vwap_accumulates() -> None:
    b = CandleBuilder()
    b.apply(tick(T0, 100.0, vol=1_000))
    b.apply(tick(T0 + 10_000, 102.0, vol=1_300))  # +300
    b.apply(tick(T0 + M, 104.0, vol=1_400))  # closes minute 1 with volume 300
    b.apply(tick(T0 + 2 * M, 106.0, vol=1_600))  # closes minute 2: +100 at open tick only
    closed = b.closed("F")
    assert [c.volume for c in closed] == [300, 100]
    # VWAP = (102*300 + 104*100) / 400
    assert b.vwap("F") == (102 * 300 + 104 * 100) / 400


def _three_minutes_and_one_open() -> CandleBuilder:
    """Minutes 0 to 2 closed (volumes 300, 100, 200) and minute 3 open with 400 so far."""
    b = CandleBuilder()
    b.apply(tick(T0, 100.0, vol=1_000))
    b.apply(tick(T0 + 10_000, 102.0, vol=1_300))
    b.apply(tick(T0 + M, 104.0, vol=1_400))
    b.apply(tick(T0 + 2 * M, 106.0, vol=1_600))
    b.apply(tick(T0 + 3 * M, 108.0, vol=1_800))
    b.apply(tick(T0 + 3 * M + 5_000, 110.0, vol=2_000))
    return b


def test_bars_up_to_a_minute_leave_the_later_ones_out() -> None:
    b = _three_minutes_and_one_open()
    assert [c.minute_ts for c in b.upto("F", T0 + M)] == [T0, T0 + M]
    assert b.upto("F", T0 - M) == []
    assert b.upto("unknown", T0) == []


def test_bars_up_to_the_minute_still_open_include_it_as_it_stands() -> None:
    """A key whose next minute has not ticked yet: its bar of the minute asked for is the
    open one, and it is that minute's all the same."""
    b = _three_minutes_and_one_open()
    bars = b.upto("F", T0 + 3 * M)
    assert [(c.minute_ts, c.close) for c in bars] == [
        (T0, 102.0),
        (T0 + M, 104.0),
        (T0 + 2 * M, 106.0),
        (T0 + 3 * M, 110.0),
    ]
    assert [c.minute_ts for c in b.upto("F", T0 + 2 * M)][-1] == T0 + 2 * M  # not the open one


def test_the_vwap_as_it_stood_at_a_minute() -> None:
    b = _three_minutes_and_one_open()
    assert b.vwap("F") == (102 * 300 + 104 * 100 + 106 * 200) / 600  # closed bars only
    assert b.vwap("F", upto=T0 + 2 * M) == b.vwap("F")
    assert b.vwap("F", upto=T0 + M) == pytest.approx((102 * 300 + 104 * 100) / 400)
    assert b.vwap("F", upto=T0) == pytest.approx(102.0)
    assert b.vwap("F", upto=T0 - M) is None  # nothing traded by then
    # the open bar counts when it is the minute asked for
    assert b.vwap("F", upto=T0 + 3 * M) == pytest.approx(
        (102 * 300 + 104 * 100 + 106 * 200 + 110 * 400) / 1_000
    )
    assert b.vwap("unknown", upto=T0) is None


def test_late_tick_is_ignored_and_listener_fires() -> None:
    b = CandleBuilder()
    seen: list[int] = []
    b.on_close(lambda c: seen.append(c.minute_ts))
    b.apply(tick(T0 + M, 100.0))
    assert b.apply(tick(T0 + 10, 50.0)) == []  # earlier minute than current
    b.apply(tick(T0 + 2 * M, 101.0))
    assert seen == [T0 + M]


def test_flush_stale_closes_after_grace() -> None:
    b = CandleBuilder()
    b.apply(tick(T0 + 5_000, 100.0))
    assert b.flush_stale(T0 + M + 1_000) == []
    out = b.flush_stale(T0 + M + 2_500)
    assert len(out) == 1
    assert b.current("F") is None


def _flushed(b: CandleBuilder, seen: list[tuple[int, bool]]) -> None:
    """Minute T0 traded and was closed by the wall-clock flush."""
    b.on_close(lambda c: seen.append((c.minute_ts, c.synthetic)))
    b.apply(tick(T0 + 5_000, 100.0))
    b.flush_stale(T0 + M + 2_500)
    assert seen == [(T0, False)]


@pytest.mark.parametrize(
    ("ts", "closed_after", "current"),
    [
        # a late tick for the flushed minute: dropped, never a second T0
        (T0 + 59_900, [(T0, False)], None),
        # the next minute: opens normally
        (T0 + M + 3_000, [(T0, False)], T0 + M),
        # after a silence: the missed minutes are carried forward, as replay does
        (T0 + 3 * M + 5_000, [(T0, False), (T0 + M, True), (T0 + 2 * M, True)], T0 + 3 * M),
    ],
)
def test_after_a_flush(ts: int, closed_after: list[tuple[int, bool]], current: int | None) -> None:
    b = CandleBuilder()
    seen: list[tuple[int, bool]] = []
    _flushed(b, seen)
    b.apply(tick(ts, 101.0))
    assert seen == closed_after
    assert [c.minute_ts for c in b.closed("F")] == [m for m, _ in closed_after]
    cur = b.current("F")
    assert (cur.minute_ts if cur else None) == current
    assert all(c.close == 100.0 for c in b.closed("F"))  # carried forward from T0


def test_live_and_replay_close_the_same_minutes_across_an_outage() -> None:
    """Live, the flush closes T0 during the silence; replay's clock waits for the next tick."""
    ticks = [tick(T0 + 5_000, 100.0), tick(T0 + 3 * M + 10_000, 101.0), tick(T0 + 4 * M, 102.0)]
    live, replay = CandleBuilder(), CandleBuilder()
    live.apply(ticks[0])
    live.flush_stale(T0 + M + 2_500)  # the half-second timer, early in the silence
    for t in ticks[1:]:
        live.apply(t)
    for t in ticks:
        replay.apply(t)
    expected = [(T0, False), (T0 + M, True), (T0 + 2 * M, True), (T0 + 3 * M, False)]
    assert [(c.minute_ts, c.synthetic) for c in live.closed("F")] == expected
    assert [(c.minute_ts, c.synthetic) for c in replay.closed("F")] == expected


def test_seeded_candles_are_not_carried_forward() -> None:
    """A backfill that ends early must not turn into a burst of synthetic minutes at start."""
    b = CandleBuilder()
    seen: list[int] = []
    b.on_close(lambda c: seen.append(c.minute_ts))
    b.seed("F", [Candle("F", T0, 100, 100, 100, 100)])
    b.apply(tick(T0 + 30 * M, 101.0))
    assert seen == []
    assert b.apply(tick(T0 + 10, 99.0)) == []  # older than the seeded minute: dropped
    assert forming(b).minute_ts == T0 + 30 * M


def test_no_carry_forward_overnight() -> None:
    """Left running overnight, the first tick of the morning opens a fresh minute."""
    b = CandleBuilder()
    seen: list[tuple[int, bool]] = []
    _flushed(b, seen)
    b.apply(tick(T0 + 24 * 60 * M, 101.0))  # the next IST day
    assert seen == [(T0, False)]


def test_store_roundtrip() -> None:
    conn = connect(":memory:")
    store = CandleStore(conn)
    b = CandleBuilder()
    b.on_close(store.write)
    b.apply(tick(T0, 100.0))
    b.apply(tick(T0 + M, 101.0))
    rows = store.read("F", T0, T0 + 10 * M)
    assert len(rows) == 1
    assert rows[0].close == 100.0
    assert store.count() == 1


# -- net volume: which side initiated each trade -------------------------------


@pytest.mark.parametrize(
    ("ltp", "bid", "ask", "prev_ltp", "prev_side", "side"),
    [
        (101.0, 100.0, 101.0, None, 0, 1),  # at the ask: a buyer paid up
        (101.5, 100.0, 101.0, None, 0, 1),  # through the ask
        (100.0, 100.0, 101.0, None, 0, -1),  # at the bid: a seller hit it
        (99.5, 100.0, 101.0, None, 0, -1),
        (100.5, 100.0, 101.0, 100.2, 0, 1),  # between: tick rule, up from the last trade
        (100.5, 100.0, 101.0, 100.8, 0, -1),  # between, down
        (100.5, 100.0, 101.0, 100.5, -1, -1),  # between, unchanged: keeps the last side
        (100.5, None, None, 100.0, 0, 1),  # no quote yet: tick rule alone
        (100.5, None, None, None, 0, 0),  # nothing known
        (100.5, 100.0, 101.0, None, 0, 0),  # between with no previous trade
    ],
)
def test_trade_side(
    ltp: float,
    bid: float | None,
    ask: float | None,
    prev_ltp: float | None,
    prev_side: int,
    side: int,
) -> None:
    assert trade_side(ltp, bid, ask, prev_ltp, prev_side) == side


def fq(ts: int, ltp: float, vol: int, bid: float, ask: float) -> Tick:
    return Tick(key="F", ts=ts, ltp=ltp, volume=vol, bid=bid, ask=ask)


def test_trades_are_signed_against_the_quote_before_the_tick() -> None:
    b = CandleBuilder()
    b.apply(fq(T0, 100.0, 1_000, 99.5, 100.0))  # first: no trade to sign yet
    # Printed at 100.0, the ask as it stood; the tick's own quote has moved up after it.
    b.apply(fq(T0 + 1_000, 100.0, 1_050, 100.0, 100.5))
    # Printed at 100.0, now the bid (from the last tick): a sell.
    b.apply(fq(T0 + 2_000, 100.0, 1_080, 99.5, 100.0))
    # Between 99.5 and 100.0, up from 100.0? No, down to 99.8: a sell by the tick rule.
    b.apply(fq(T0 + 3_000, 99.8, 1_100, 99.5, 100.0))
    c = b.current("F")
    assert c is not None
    assert (c.volume, c.buy_volume, c.sell_volume) == (100, 50, 50)


def test_net_volume_resets_each_minute_and_gaps_are_zero() -> None:
    b = CandleBuilder()
    b.apply(fq(T0, 100.0, 1_000, 99.5, 100.0))
    b.apply(fq(T0 + 1_000, 100.0, 1_040, 99.5, 100.0))  # 40 bought
    closed = b.apply(fq(T0 + 3 * M, 99.5, 1_040, 99.5, 100.0))  # quiet for two minutes
    b.apply(fq(T0 + 3 * M + 1_000, 99.5, 1_060, 99.5, 100.0))  # 20 sold
    assert [(c.buy_volume, c.sell_volume) for c in closed] == [(40, 0), (0, 0), (0, 0)]
    cur = b.current("F")
    assert cur is not None
    assert (cur.buy_volume, cur.sell_volume) == (0, 20)


def test_no_volume_means_no_side_information() -> None:
    b = CandleBuilder()
    b.apply(tick(T0, 25_000.0))  # an index: no volume field
    closed = b.apply(tick(T0 + 2 * M, 25_010.0))
    assert [(c.buy_volume, c.sell_volume) for c in closed] == [(None, None), (None, None)]


def test_seeded_candles_keep_unknown_sides() -> None:
    b = CandleBuilder()
    b.seed("F", [Candle("F", T0, 1, 1, 1, 1, volume=500)])
    assert b.closed("F")[0].buy_volume is None


def test_store_roundtrip_with_and_without_sides() -> None:
    conn = connect(":memory:")
    store = CandleStore(conn)
    store.write(Candle("F", T0, 1, 2, 0.5, 1.5, 100, buy_volume=60, sell_volume=30))
    store.write_many([Candle("F", T0 + M, 1, 1, 1, 1, 10)])
    got = store.read("F", T0, T0 + 2 * M)
    assert [(c.buy_volume, c.sell_volume) for c in got] == [(60, 30), (None, None)]


# -- other bar sizes, for the chart intervals ----------------------------------------

S10 = 10_000


def test_ten_second_bars_close_on_their_own_boundary() -> None:
    b = CandleBuilder(bar_ms=S10)
    b.apply(tick(T0 + 1_000, 100.0))
    b.apply(tick(T0 + 9_000, 102.0))
    closed = b.apply(tick(T0 + S10 + 100, 101.0))
    assert [(c.minute_ts, c.open, c.high, c.close) for c in closed] == [(T0, 100.0, 102.0, 102.0)]
    assert forming(b).minute_ts == T0 + S10


def test_ten_second_gaps_are_carried_forward_bar_by_bar() -> None:
    b = CandleBuilder(bar_ms=S10)
    b.apply(tick(T0, 100.0))
    closed = b.apply(tick(T0 + 4 * S10 + 1, 110.0))
    assert [c.minute_ts for c in closed] == [T0, T0 + S10, T0 + 2 * S10, T0 + 3 * S10]
    assert [c.synthetic for c in closed] == [False, True, True, True]


def test_ten_second_flush_waits_for_the_bar_end_plus_grace() -> None:
    b = CandleBuilder(bar_ms=S10)
    b.apply(tick(T0 + 1_000, 100.0))
    assert b.flush_stale(T0 + S10 + 1_000) == []
    assert len(b.flush_stale(T0 + S10 + 2_500)) == 1


def test_ten_second_bars_split_volume_and_sides_per_bar() -> None:
    b = CandleBuilder(bar_ms=S10)
    b.apply(Tick(key="F", ts=T0, ltp=100.0, volume=1_000, bid=99.5, ask=100.0))
    b.apply(Tick(key="F", ts=T0 + 5_000, ltp=100.0, volume=1_200, bid=99.5, ask=100.0))  # buy 200
    b.apply(Tick(key="F", ts=T0 + S10, ltp=99.5, volume=1_250, bid=99.5, ask=100.0))  # sell 50
    b.apply(Tick(key="F", ts=T0 + 2 * S10, ltp=99.5, volume=1_250))
    first, second = b.closed("F")
    assert (first.volume, first.buy_volume, first.sell_volume) == (200, 200, 0)
    assert (second.volume, second.buy_volume, second.sell_volume) == (50, 0, 50)


@pytest.mark.parametrize("bar_ms", [M, S10, 30_000])
def test_a_bar_size_must_divide_a_day(bar_ms: int) -> None:
    assert CandleBuilder(bar_ms=bar_ms).bar_ms == bar_ms


def test_a_bar_size_that_does_not_divide_a_minute_is_refused() -> None:
    with pytest.raises(ValueError, match="bar"):
        CandleBuilder(bar_ms=7_000)


# -- the trading session ------------------------------------------------
# Outside the session no candle opens and none is carried forward: after the close, a
# snapshot from a reconnect must not fill the evening with copies of the last minute.


def _session(key: str, minute_ts: int) -> bool:
    """A session of three minutes, T0 to T0 + 3 min, for key "F"; other keys always."""
    return key != "F" or T0 <= minute_ts < T0 + 3 * M


def test_a_tick_after_the_close_closes_the_last_minute_and_opens_nothing() -> None:
    b = CandleBuilder(session=_session)
    b.apply(tick(T0 + 2 * M + 10_000, 100.0))  # the session's last minute
    closed = b.apply(tick(T0 + 40 * M, 101.0))  # a snapshot long after the close
    assert [(c.minute_ts, c.synthetic) for c in closed] == [(T0 + 2 * M, False)]
    assert b.current("F") is None
    assert b.apply(tick(T0 + 41 * M, 102.0)) == []
    assert b.flush_stale(T0 + 50 * M) == []
    assert [c.minute_ts for c in b.closed("F")] == [T0 + 2 * M]


def test_after_the_closing_flush_a_later_tick_fills_nothing() -> None:
    b = CandleBuilder(session=_session)
    b.apply(tick(T0 + 2 * M + 1_000, 100.0))
    assert [c.minute_ts for c in b.flush_stale(T0 + 3 * M + 2_000)] == [T0 + 2 * M]
    assert b.apply(tick(T0 + 10 * M, 100.0)) == []
    assert [c.minute_ts for c in b.closed("F")] == [T0 + 2 * M]


def test_a_tick_after_the_close_carries_the_quiet_minutes_up_to_the_close() -> None:
    """Silent from the first minute (closed by the flush), the next tick comes after the
    close: the minutes left before the close are carried forward, as an in-session tick
    would have done, so the day has no hole."""
    b = CandleBuilder(session=_session)
    b.apply(tick(T0 + 1_000, 100.0))
    assert [c.minute_ts for c in b.flush_stale(T0 + M + 2_000)] == [T0]
    closed = b.apply(tick(T0 + 40 * M, 101.0))  # the snapshot after the close
    assert [(c.minute_ts, c.synthetic, c.close) for c in closed] == [
        (T0 + M, True, 100.0),
        (T0 + 2 * M, True, 100.0),
    ]
    assert b.current("F") is None
    assert b.apply(tick(T0 + 41 * M, 102.0)) == []  # carried once, never past the close
    assert [c.minute_ts for c in b.closed("F")] == [T0, T0 + M, T0 + 2 * M]


def test_a_candle_open_at_a_quiet_close_is_carried_to_the_close() -> None:
    b = CandleBuilder(session=_session)
    b.apply(tick(T0 + 1_000, 100.0))
    closed = b.apply(tick(T0 + 40 * M, 101.0))  # no flush ran: the first minute is open
    assert [(c.minute_ts, c.synthetic) for c in closed] == [
        (T0, False),
        (T0 + M, True),
        (T0 + 2 * M, True),
    ]


def test_no_candle_before_the_open() -> None:
    b = CandleBuilder(session=_session)
    assert b.apply(tick(T0 - 5 * M, 99.0, vol=1_000)) == []  # pre-open
    assert b.current("F") is None
    b.apply(tick(T0 + 1_000, 100.0, vol=1_200))
    closed = b.apply(tick(T0 + M + 1_000, 101.0, vol=1_300))
    assert [c.minute_ts for c in closed] == [T0]  # nothing filled back to the pre-open tick
    assert closed[0].volume == 200  # the volume baseline still followed the pre-open tick


def test_gaps_inside_the_session_are_still_carried_forward() -> None:
    b = CandleBuilder(session=_session)
    b.apply(tick(T0, 100.0))
    closed = b.apply(tick(T0 + 2 * M, 110.0))
    assert [(c.minute_ts, c.synthetic) for c in closed] == [(T0, False), (T0 + M, True)]


def test_the_session_is_asked_per_key() -> None:
    b = CandleBuilder(session=_session)
    b.apply(Tick(key="G", ts=T0 + 40 * M, ltp=5.0))
    assert b.current("G") is not None


def test_seeded_candles_outside_the_session_are_left_out() -> None:
    b = CandleBuilder(session=_session)
    inside = Candle("F", T0 + M, 1.0, 1.0, 1.0, 1.0)
    evening = Candle("F", T0 + 30 * M, 1.0, 1.0, 1.0, 1.0, synthetic=True)
    b.seed("F", [inside, evening])
    assert [c.minute_ts for c in b.closed("F")] == [T0 + M]


# -- fill: the minutes a feed gap missed ----------------------------------------


def real(minute: int, close: float, vol: int = 10) -> Candle:
    return Candle("F", minute, close - 1, close + 1, close - 2, close, vol)


def _gapped() -> tuple[CandleBuilder, list[int]]:
    """T0 live, T0+1 and T0+2 carried forward, T0+3 in progress."""
    b = CandleBuilder()
    seen: list[int] = []
    b.on_close(lambda c: seen.append(c.minute_ts))
    b.apply(tick(T0, 100.0, vol=1_000))
    b.apply(tick(T0 + 10_000, 100.0, vol=1_100))
    b.apply(tick(T0 + 3 * M, 105.0, vol=1_400))
    return b, seen


def test_fill_replaces_the_carried_forward_minutes() -> None:
    b, seen = _gapped()
    before = list(seen)
    got = b.fill("F", [real(T0, 1.0), real(T0 + M, 102.0), real(T0 + 2 * M, 104.0)])
    assert [c.minute_ts for c in got] == [T0 + M, T0 + 2 * M]  # the live T0 is kept
    closed = b.closed("F")
    assert [(c.minute_ts, c.synthetic, c.close) for c in closed] == [
        (T0, False, 100.0),
        (T0 + M, False, 102.0),
        (T0 + 2 * M, False, 104.0),
    ]
    assert seen == before  # no listener fires
    assert forming(b).minute_ts == T0 + 3 * M


def test_fill_never_touches_the_minute_in_progress() -> None:
    b, _ = _gapped()
    assert b.fill("F", [real(T0 + 3 * M, 1.0)]) == []
    cur = b.current("F")
    assert cur is not None
    assert cur.close == 105.0


def test_fill_adds_the_volume_to_the_vwap() -> None:
    b, _ = _gapped()
    b.fill("F", [real(T0 + M, 102.0, vol=100), real(T0 + 2 * M, 104.0, vol=300)])
    assert b.vwap("F") == (100.0 * 100 + 102 * 100 + 104 * 300) / 500


def test_fill_appends_missed_minutes_after_the_last_closed() -> None:
    """cTrader's case: the stream came back before a tick made the gap's minutes."""
    b = CandleBuilder()
    b.apply(tick(T0, 100.0))
    b.flush_stale(T0 + M + 2_500)
    got = b.fill("F", [real(T0 + M, 101.0), real(T0 + 2 * M, 102.0)])
    assert [c.minute_ts for c in got] == [T0 + M, T0 + 2 * M]
    # the next tick carries the filled close, not the old one, over a later gap
    b.apply(tick(T0 + 4 * M, 110.0))
    closed = b.closed("F")
    assert [(c.minute_ts, c.synthetic, c.close) for c in closed] == [
        (T0, False, 100.0),
        (T0 + M, False, 101.0),
        (T0 + 2 * M, False, 102.0),
        (T0 + 3 * M, True, 102.0),
    ]


def test_fill_appends_nothing_past_the_minute_in_progress() -> None:
    b = CandleBuilder()
    b.apply(tick(T0, 100.0))
    assert b.fill("F", [real(T0 + M, 101.0)]) == []  # T0 still in progress
    assert b.closed("F") == []


def test_fill_skips_minutes_outside_the_session() -> None:
    b = CandleBuilder(session=lambda _k, m: m < T0 + 2 * M)
    b.apply(tick(T0, 100.0))
    b.flush_stale(T0 + M + 2_500)
    got = b.fill("F", [real(T0 + M, 101.0), real(T0 + 2 * M, 102.0)])
    assert [c.minute_ts for c in got] == [T0 + M]


def test_fill_of_an_unknown_key_does_nothing() -> None:
    assert CandleBuilder().fill("F", [real(T0, 1.0)]) == []


def test_volume_across_a_feed_gap_is_counted_but_not_signed() -> None:
    """After a silence the first tick's volume is every trade missed, not one trade: it
    cannot be given a side (seen in the recorded MCX gaps of 18/11/2026)."""
    b = CandleBuilder()
    for t in (
        Tick(key="K", ts=T0, ltp=100.0, volume=1_000, bid=99.5, ask=100.0),
        Tick(key="K", ts=T0 + 1_000, ltp=100.0, volume=1_010, bid=99.5, ask=100.0),  # buy 10
        Tick(key="K", ts=T0 + 45_000, ltp=99.0, volume=2_910, bid=98.5, ask=99.5),  # 44 s gap
        Tick(key="K", ts=T0 + 46_000, ltp=98.5, volume=2_915, bid=98.5, ask=99.0),  # sell 5
        Tick(key="K", ts=T0 + M, ltp=98.5, volume=2_915),
    ):
        b.apply(t)
    [c] = b.closed("K")
    assert (c.volume, c.buy_volume, c.sell_volume) == (1_915, 10, 5)
