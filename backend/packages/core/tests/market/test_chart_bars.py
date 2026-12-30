"""The chart's 10 s, 30 s and 5 m bars: display only, beside the 1-minute candles."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pytest

from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.chart import ChartPoint, overlay_series
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.market.chart_bars import INTERVALS, ChartBar, ChartBars
from tradedisha.core.parameters.model import Trend
from tradedisha.testsupport.clock import M

T0 = 1_700_000_100_000 // (5 * M) * (5 * M)
SPOT, FUT, GOLD = "NSE_INDEX|Nifty 50", "NSE_FO|FUT", "MCX_FO|GOLD"


class Rig:
    def __init__(self, session: Callable[[str, int], bool] | None = None) -> None:
        self.minutes = CandleBuilder()  # the 1-minute candles the 5 m bars come from
        self.seen: list[ChartBar] = []
        self.chart = ChartBars(
            self.minutes.closed,
            self.seen.append,
            session=session,
            current=self.minutes.current,
        )
        self.chart.add("NIFTY", SPOT, FUT, trend=Trend)
        self.chart.add("GOLD", GOLD, GOLD, trend=Trend)
        self.minutes.on_close(self.chart.on_minute_close)

    def tick(self, key: str, ts: int, ltp: float, vol: int | None = None) -> None:
        t = Tick(key=key, ts=ts, ltp=ltp, volume=vol)
        self.minutes.apply(t)
        self.chart.on_tick(StampedTick(t, ts))


def test_intervals() -> None:
    assert INTERVALS == {"10s": 10_000, "30s": 30_000, "1m": M, "5m": 5 * M}


def test_a_ten_second_close_is_sent_with_its_role_and_the_line_at_that_bar() -> None:
    r = Rig()
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.tick(FUT, T0 + 2_000, 101.0, vol=1_000)
    r.tick(FUT, T0 + 3_000, 101.5, vol=1_100)
    r.tick(SPOT, T0 + 10_500, 100.5)
    r.tick(FUT, T0 + 10_600, 102.0, vol=1_200)
    tens = [b for b in r.seen if b.interval == "10s"]
    assert [(b.name, b.role, b.candle.minute_ts) for b in tens] == [
        ("NIFTY", "price", T0),
        ("NIFTY", "vol", T0),
    ]
    price, vol = tens
    assert price.overlay is not None
    assert price.overlay.minute_ts == T0
    assert vol.overlay is None
    assert vol.candle.volume == 100


def test_a_metal_is_its_own_price_and_volume() -> None:
    r = Rig()
    r.tick(GOLD, T0, 135_000.0, vol=10)
    r.tick(GOLD, T0 + 10_000, 135_010.0, vol=12)
    roles = [(b.name, b.role) for b in r.seen if b.interval == "10s"]
    assert roles == [("GOLD", "price"), ("GOLD", "vol")]


def test_other_keys_are_ignored() -> None:
    r = Rig()
    r.chart.on_tick(StampedTick(Tick(key="NSE_FO|OPTION", ts=T0, ltp=1.0), T0))
    r.chart.on_tick(StampedTick(Tick(key="NSE_FO|OPTION", ts=T0 + M, ltp=1.0), T0 + M))
    assert r.seen == []
    with pytest.raises(KeyError):
        r.chart.bars("FINNIFTY", "10s")


def test_a_five_minute_bar_is_sent_when_its_last_minute_closes() -> None:
    r = Rig()
    for i in range(6):
        r.tick(SPOT, T0 + i * M + 1, 100.0 + i)
    fives = [b for b in r.seen if b.interval == "5m"]
    assert [(b.role, b.candle.minute_ts, b.candle.open, b.candle.close) for b in fives] == [
        ("price", T0, 100.0, 104.0)
    ]


def test_a_chart_with_minute_frames_sends_its_one_minute_bars() -> None:
    """A spot chart has no `candle` frame of its own, so its 1 m closes come as bars."""
    r = Rig()
    spot = "CT|XAUUSD"
    r.chart.add("XAUUSD", spot, spot, trend=Trend, minute_frames=True)
    for i in range(6):
        r.tick(spot, T0 + i * M + 1, 2_600.0 + i)
    ones = [(b.name, b.role, b.candle.minute_ts) for b in r.seen if b.interval == "1m"]
    assert ones == [("XAUUSD", role, T0 + i * M) for i in range(5) for role in ("price", "vol")]
    fives = [b for b in r.seen if b.interval == "5m"]
    assert [(b.role, b.candle.open, b.candle.close) for b in fives] == [
        ("price", 2_600.0, 2_604.0),
        ("vol", 2_600.0, 2_604.0),
    ]
    price = next(b for b in r.seen if b.interval == "1m" and b.role == "price")
    assert price.overlay is not None
    assert price.overlay.minute_ts == T0


def test_an_ordinary_chart_sends_no_one_minute_bars() -> None:
    r = Rig()
    for i in range(3):
        r.tick(SPOT, T0 + i * M + 1, 100.0 + i)
        r.tick(GOLD, T0 + i * M + 2, 135_000.0 + i, vol=10 * (i + 1))
    assert [b for b in r.seen if b.interval == "1m"] == []


def test_bars_for_each_interval_and_the_lines_over_them() -> None:
    r = Rig()
    for i in range(12):
        r.tick(SPOT, T0 + i * 30_000 + 1, 100.0 + i)
        r.tick(FUT, T0 + i * 30_000 + 2, 100.0 + i, vol=100 * (i + 1))
    for interval, n in [("10s", 33), ("30s", 11), ("1m", 5), ("5m", 1)]:
        price, vol, lines = r.chart.bars("NIFTY", interval)
        assert len(price) == n, interval
        assert len(lines) == n
        assert vol, interval
    _, _, lines = r.chart.bars("NIFTY", "30s")
    assert lines[-1].vwap is not None


def test_seeding_replays_stored_ticks_without_sending_frames() -> None:
    r = Rig()
    stored = [Tick(key=SPOT, ts=T0 + i * 5_000, ltp=100.0 + i) for i in range(10)]
    r.chart.seed(stored)
    assert r.seen == []
    price, _, _ = r.chart.bars("NIFTY", "10s")
    assert [c.minute_ts for c in price] == [T0 + i * 10_000 for i in range(4)]
    r.tick(SPOT, T0 + 50_000, 120.0)  # live again: the seeded bar closes and is sent
    assert [b.candle.minute_ts for b in r.seen if b.interval == "10s"] == [T0 + 40_000]


def test_a_day_read_in_apart_gives_the_bars_a_seed_would_and_the_ticks_meanwhile() -> None:
    """The stored day is read while the app runs: the held keys' live ticks wait, then follow
    the stored ones, and the result is as if every tick had come in order."""
    stored = [Tick(key=SPOT, ts=T0 + i * 5_000, ltp=100.0 + i, volume=i) for i in range(10)]
    stored += [
        Tick(key=FUT, ts=T0 + i * 5_000 + 1, ltp=200.0 + i, volume=10 * i) for i in range(10)
    ]
    live = [(SPOT, T0 + 50_000, 120.0), (FUT, T0 + 50_001, 220.0), (SPOT, T0 + 61_000, 121.0)]

    plain = Rig()
    plain.chart.seed(stored)
    for key, ts, ltp in live:
        plain.tick(key, ts, ltp)

    r = Rig()
    r.chart.hold([SPOT, FUT])
    r.tick(GOLD, T0 + 1_000, 5.0)  # a key not held goes on as ever
    r.tick(GOLD, T0 + 11_000, 6.0)
    for key, ts, ltp in live[:2]:
        r.tick(key, ts, ltp)
    assert [b.name for b in r.seen] == ["GOLD", "GOLD"]  # price and volume: one key is both
    assert r.chart.bars("NIFTY", "10s")[0] == []
    filled = r.chart.seeded(stored)
    r.chart.release([SPOT, FUT], filled)
    r.tick(*live[2])

    for interval in ("10s", "30s"):
        assert r.chart.bars("NIFTY", interval) == plain.chart.bars("NIFTY", interval), interval
    sent = [(b.name, b.interval, b.role, b.candle) for b in r.seen if b.name == "NIFTY"]
    assert sent == [(b.name, b.interval, b.role, b.candle) for b in plain.seen]


def test_a_read_that_failed_lets_the_waiting_ticks_through() -> None:
    r = Rig()
    r.chart.hold([SPOT])
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.tick(SPOT, T0 + 12_000, 101.0)
    assert r.seen == []
    r.chart.release([SPOT])
    assert [b.candle.minute_ts for b in r.seen if b.interval == "10s"] == [T0]
    r.tick(SPOT, T0 + 21_000, 102.0)  # and it is live again
    assert [b.candle.minute_ts for b in r.seen if b.interval == "10s"] == [T0, T0 + 10_000]


def test_flush_closes_a_quiet_bar() -> None:
    r = Rig()
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.chart.flush_stale(T0 + 13_000)
    assert [b.candle.minute_ts for b in r.seen if b.interval == "10s"] == [T0]


def test_the_bars_after_a_long_silence_are_worked_out_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lines at a bar come from where the chart's had got to, never from the whole day's
    bars again: done for each bar carried over hours of silence (a Mac asleep), that would
    stop the app for as long as it took."""
    r = Rig()
    for i in range(20):
        r.tick(GOLD, T0 + i * 10_000, 100.0 + i % 3, vol=100 * i)
    r.seen.clear()
    runs: list[int] = []

    def counted(
        price: Sequence[Candle], volume: Sequence[Candle], trend: Trend
    ) -> list[ChartPoint]:
        runs.append(len(price))
        return overlay_series(price, volume, trend)

    monkeypatch.setattr("tradedisha.core.market.chart_bars.overlay_series", counted)
    t = Tick(key=GOLD, ts=T0 + 60 * M, ltp=105.0, volume=5_000)
    r.chart.on_tick(StampedTick(t, t.ts))
    assert runs == []  # nothing ran over the day again, at 10 s or at 30 s
    # the bar open when it went quiet (at 190 s), then one for each step of the hour
    for interval, bars in (("10s", 341), ("30s", 114)):
        sent = [b for b in r.seen if b.interval == interval]
        assert [b.role for b in sent] == ["price", "vol"] * bars
        closed, _, lines = r.chart.bars("GOLD", interval)
        # oldest first, each with the line a reload of the chart would give it
        assert [(b.candle, b.overlay) for b in sent if b.role == "price"] == list(
            zip(closed, lines, strict=True)
        )[-bars:]


def test_no_index_bars_after_the_close_and_the_metals_carry_on() -> None:
    """The chart's NSE bars keep to the session, like the 1-minute ones."""
    closes = T0 + M

    def session(key: str, bar_ts: int) -> bool:
        return key == GOLD or bar_ts < closes

    r = Rig(session)
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.tick(SPOT, T0 + 30 * M, 100.5)  # a snapshot long after the close
    r.tick(GOLD, T0 + 1_000, 135_000.0, vol=10)
    r.tick(GOLD, T0 + 30 * M, 135_010.0, vol=12)
    nifty = [b.candle.minute_ts for b in r.seen if b.name == "NIFTY" and b.interval == "10s"]
    # the last bar closed and carried to the close, as the 1-minute candles are; nothing
    # over the evening
    assert nifty == [T0 + i * 10_000 for i in range(6)]
    gold = [b for b in r.seen if b.name == "GOLD" and b.interval == "10s"]
    assert len(gold) > 100  # MCX bars are carried forward as before


# -- the bar still forming -------------------------------------------------------


def _forming(r: Rig, name: str) -> dict[tuple[str, str], tuple[int, float, float, float, float]]:
    return {
        (f.interval, f.role): (
            f.candle.minute_ts,
            f.candle.open,
            f.candle.high,
            f.candle.low,
            f.candle.close,
        )
        for f in r.chart.forming(name)
    }


def test_nothing_forms_before_the_first_tick() -> None:
    assert Rig().chart.forming("NIFTY") == []


def test_the_forming_bar_at_each_interval() -> None:
    r = Rig()
    for i in range(2):  # two closed minutes of the 5-minute block
        r.tick(SPOT, T0 + i * M + 1, 100.0 + i)
    r.tick(SPOT, T0 + 2 * M + 1_000, 103.0)
    r.tick(SPOT, T0 + 2 * M + 12_000, 99.0)
    r.tick(SPOT, T0 + 2 * M + 25_000, 101.5)
    got = _forming(r, "NIFTY")
    assert got[("1m", "price")] == (T0 + 2 * M, 103.0, 103.0, 99.0, 101.5)
    assert got[("5m", "price")] == (T0, 100.0, 103.0, 99.0, 101.5)
    assert got[("30s", "price")] == (T0 + 2 * M, 103.0, 103.0, 99.0, 101.5)
    assert got[("10s", "price")] == (T0 + 2 * M + 20_000, 101.5, 101.5, 101.5, 101.5)


def test_an_index_forms_its_volume_bars_from_the_future() -> None:
    r = Rig()
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.tick(FUT, T0 + 2_000, 101.0, vol=1_000)
    r.tick(FUT, T0 + 3_000, 101.5, vol=1_100)
    vol = {f.interval: f for f in r.chart.forming("NIFTY") if f.role == "vol"}
    assert vol["1m"].candle.key == FUT
    assert vol["1m"].candle.volume == 100
    assert vol["5m"].candle.volume == 100


def test_a_metal_forms_one_bar_per_interval_for_price_and_volume() -> None:
    r = Rig()
    r.tick(GOLD, T0 + 1_000, 135_000.0, vol=10)
    got = r.chart.forming("GOLD")
    assert sorted((f.interval, f.role) for f in got) == sorted(
        (i, role) for i in ("10s", "30s", "1m", "5m") for role in ("price", "vol")
    )


def test_a_closed_minute_leaves_only_the_next_one_forming() -> None:
    r = Rig()
    r.tick(SPOT, T0 + 1_000, 100.0)
    r.chart.flush_stale(T0 + M + 5_000)
    r.minutes.flush_stale(T0 + M + 5_000)
    got = _forming(r, "NIFTY")
    assert ("1m", "price") not in got
    assert ("5m", "price") not in got  # no minute forming: the 5 m bar waits for one


def test_without_the_minute_source_only_the_tick_bars_form() -> None:
    seen: list[ChartBar] = []
    minutes = CandleBuilder()
    chart = ChartBars(minutes.closed, seen.append)
    chart.add("NIFTY", SPOT, FUT, trend=Trend)
    t = Tick(key=SPOT, ts=T0 + 1_000, ltp=100.0)
    minutes.apply(t)
    chart.on_tick(StampedTick(t, t.ts))
    assert sorted(f.interval for f in chart.forming("NIFTY")) == ["10s", "30s"]


def test_each_chart_draws_its_lines_with_its_own_markets_trend() -> None:
    """NIFTY's lines follow the NIFTY trend settings, a metal's the metals'."""
    minutes = CandleBuilder()
    chart = ChartBars(minutes.closed, lambda _bar: None)
    chart.add("NIFTY", SPOT, FUT, trend=lambda: Trend(ema_fast=2, ema_slow=3))
    chart.add("GOLD", GOLD, GOLD, trend=Trend)
    for i in range(4):
        for key in (SPOT, FUT, GOLD):
            minutes.apply(Tick(key=key, ts=T0 + i * M + 1, ltp=100.0 + i, volume=10 * i))
    minutes.apply(Tick(key=SPOT, ts=T0 + 4 * M + 1, ltp=104.0))
    minutes.apply(Tick(key=GOLD, ts=T0 + 4 * M + 1, ltp=104.0))
    _, _, nifty = chart.bars("NIFTY", "1m")
    _, _, gold = chart.bars("GOLD", "1m")
    assert nifty[-1].ema_fast is not None  # two bars seed a 2-bar line
    assert gold[-1].ema_fast is None  # the default 9-bar line needs more


def test_no_bar_and_no_line_is_worked_out_while_nobody_takes_them() -> None:
    """A replay that scores signals has no page: its bars would be sent to nobody, and the
    lines over the day worked out at every close for nothing."""
    asked: list[str] = []
    seen: list[ChartBar] = []
    listening = [False]

    def trend() -> Trend:
        asked.append("trend")
        return Trend()

    minutes = CandleBuilder()
    chart = ChartBars(minutes.closed, seen.append, wanted=lambda: listening[0])
    chart.add("NIFTY", SPOT, SPOT, trend=trend)
    for i in range(3):
        chart.on_tick(StampedTick(Tick(key=SPOT, ts=T0 + i * 10_000, ltp=100.0 + i), 0))
    assert (seen, asked) == ([], [])

    listening[0] = True  # a page opens: the bars from now on are sent, lines and all
    chart.on_tick(StampedTick(Tick(key=SPOT, ts=T0 + 30_000, ltp=104.0), 0))
    tens = [b for b in seen if (b.interval, b.role) == ("10s", "price")]
    assert [b.candle.minute_ts for b in tens] == [T0 + 20_000]  # none of the earlier ones
    assert tens[0].overlay is not None
    assert asked
    assert len(chart.bars("NIFTY", "10s")[0]) == 3  # the bars kept meanwhile are all there


def test_each_bar_as_it_closes_has_the_line_a_reload_would_give_it() -> None:
    """The lines are carried on from bar to bar (spec §12.3); at every close, at every interval,
    the bar sent has the point the whole series gives it at that moment."""
    checked: list[ChartBar] = []

    def check(b: ChartBar) -> None:
        """As the bar is sent: a reload at this moment has the same bar and line last."""
        if b.role == "price":
            closed, _, lines = chart.bars(b.name, b.interval)
            assert (closed[-1], lines[-1]) == (b.candle, b.overlay)
            checked.append(b)

    minutes = CandleBuilder()
    chart = ChartBars(minutes.closed, check, current=minutes.current)
    chart.add("NIFTY", SPOT, FUT, trend=Trend)
    chart.add("GOLD", GOLD, GOLD, trend=Trend)
    chart.add(
        "QUICK",
        GOLD,
        GOLD,
        trend=lambda: Trend(ema_fast=2, ema_slow=3, supertrend_period=3),
        minute_frames=True,
    )
    minutes.on_close(chart.on_minute_close)

    def tick(key: str, ts: int, ltp: float, vol: int | None = None) -> None:
        t = Tick(key=key, ts=ts, ltp=ltp, volume=vol)
        minutes.apply(t)
        chart.on_tick(StampedTick(t, ts))

    for i in range(140):  # 23 minutes of a tick each ten seconds
        tick(GOLD, T0 + i * 10_000 + 1, 100.0 + (i * 7) % 11, vol=100 * i)
        # an index's VWAP is its future's, whose bar closes after the spot's: the line at the
        # spot's bar is from the future's bars closed by then
        tick(SPOT, T0 + i * 10_000 + 2, 200.0 + (i * 5) % 7)
        tick(FUT, T0 + i * 10_000 + 4_000, 201.0 + (i * 3) % 5, vol=50 * i)
    assert len(checked) > 600  # three charts at 10 s, 30 s and 5 m, QUICK at 1 m too
    assert {b.name for b in checked} == {"NIFTY", "GOLD", "QUICK"}
    assert any(b.overlay and b.overlay.supertrend is not None for b in checked)
    assert any(b.name == "NIFTY" and b.overlay and b.overlay.vwap is not None for b in checked)


def test_bars_read_in_again_start_the_lines_again() -> None:
    """A day read in apart replaces the bars the lines were carried on from: the next bar's
    line is the whole new series', not the old one's with a bar added."""
    r = Rig()
    for i in range(30):
        r.tick(GOLD, T0 + 600_000 + i * 10_000, 100.0 + i % 4, vol=100 * i)
    earlier = [
        Tick(key=GOLD, ts=T0 + i * 10_000, ltp=90.0 + i % 5, volume=10 * i) for i in range(60)
    ]
    r.chart.hold([GOLD])
    r.chart.release([GOLD], r.chart.seeded(earlier))
    r.seen.clear()
    r.tick(GOLD, T0 + 600_000 + 30 * 10_000, 104.0, vol=9_000)
    sent = [b for b in r.seen if (b.interval, b.role) == ("10s", "price")]
    closed, _, lines = r.chart.bars("GOLD", "10s")
    assert sent
    assert (sent[-1].candle, sent[-1].overlay) == (closed[-1], lines[-1])
