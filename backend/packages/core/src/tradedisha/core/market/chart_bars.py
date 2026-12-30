"""The chart's other intervals: 10 s and 30 s bars built from ticks, 5 m bars from the
1-minute candles, and the chart's lines over each. Display only: the bias, signals and
paper trades read the 1-minute candles alone (spec §5.2).

Each chart is a name (an index, a metal or a spot symbol) with a price key and a volume key:
an index's spot and its near future (whose VWAP and net volume the chart shows), a metal's
near future for both, cTrader's spot quote for both (it has no volume). Only those keys
are read, so side markets never reach the index candles. A spot chart's 1-minute closes are
sent as bars too (`minute_frames`): an index's and a metal's come in frames of their own.

The bars still open are read, not sent: `forming` gives each chart's bar in progress
at every interval, and the socket hub polls it on its own cadence. Nothing here is built
for them; they are the builders' current candles (the 1-minute one from the index or
metal builder through `current`), so a forming bar and the bar that closes are the same
candle seen at two times.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.chart import ChartPoint, LineRun, aggregate, overlay_series
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder, SessionTest
from tradedisha.core.parameters.model import Trend

Interval = Literal["10s", "30s", "1m", "5m"]
Role = Literal["price", "vol"]
INTERVALS: dict[str, int] = {"10s": 10_000, "30s": 30_000, "1m": MINUTE_MS, "5m": 5 * MINUTE_MS}
FIVE_MIN = INTERVALS["5m"]
# a full MCX day (09:00 to 23:30) of each
_CAPS = {"10s": 5_400, "30s": 1_800}


@dataclass(frozen=True)
class ChartBar:
    """One closed bar, for the `chart_bar` frame; `overlay` on price bars only."""

    name: str
    interval: Interval
    role: Role
    candle: Candle
    overlay: ChartPoint | None


@dataclass(frozen=True)
class FormingBar:
    """A bar still open: the chart draws it as the last bar until it closes."""

    name: str
    interval: Interval
    role: Role
    candle: Candle


@dataclass(frozen=True)
class _Chart:
    price_key: str
    vol_key: str
    trend: Callable[[], Trend]  # the owning market's trend settings, for the lines


class ChartBars:
    """Every chart's bars by interval: 10 s and 30 s from tick builders of their own, 1 m
    read from the index, metal or spot builder, 5 m aggregated from those minutes."""

    def __init__(
        self,
        minutes: Callable[[str], list[Candle]],
        emit: Callable[[ChartBar], None],
        *,
        session: SessionTest | None = None,
        current: Callable[[str], Candle | None] | None = None,
        wanted: Callable[[], bool] | None = None,
    ) -> None:
        """`minutes` and `current` read a key's 1-minute candles from the builder that owns
        it (the session sends a metal's to the bullion builder); `emit` gets each closed bar
        at 10 s, 30 s and 5 m (and 1 m for `minute_frames` charts), never one from `seed`.
        `wanted` says whether anyone takes the bars now: while nobody does (a replay that
        scores signals has no page) the bars are still built and kept, and none is sent."""
        self._wanted = wanted
        self._session = session  # each key's trading session
        self._current = current  # a key's 1-minute candle in progress
        self._minutes = minutes  # a key's closed 1-minute candles
        self._emit = emit
        self._charts: dict[str, _Chart] = {}
        self._roles: dict[str, list[tuple[str, Role]]] = {}
        self._minute_keys: set[str] = set()  # keys whose 1 m closes are sent as bars
        self._builders = self._new_builders()
        # each chart's lines so far, by interval: the next bar's come from them (spec §12.3)
        self._runs: dict[tuple[str, str], LineRun] = {}
        # keys whose day is being read in apart (`hold`), and their ticks meanwhile, as they came
        self._held: set[str] = set()
        self._waiting: list[StampedTick] = []

    def _new_builders(self) -> dict[Interval, CandleBuilder]:
        return {"10s": self._builder("10s"), "30s": self._builder("30s")}

    def _builder(self, interval: Interval) -> CandleBuilder:
        return CandleBuilder(
            bar_ms=INTERVALS[interval], max_history=_CAPS[interval], session=self._session
        )

    def add(
        self,
        name: str,
        price_key: str,
        vol_key: str,
        *,
        trend: Callable[[], Trend],
        minute_frames: bool = False,
    ) -> None:
        """`trend` is the owning market's trend settings, for the chart's lines.
        `minute_frames`: send this chart's 1-minute closes as `1m` bars (a spot chart's;
        an index's and a metal's come in `candle` and `bullion_candle` frames)."""
        self._charts[name] = _Chart(price_key, vol_key, trend)
        if minute_frames:
            self._minute_keys.update((price_key, vol_key))
        for key, role in ((price_key, "price"), (vol_key, "vol")):
            self._roles.setdefault(key, []).append((name, role))  # type: ignore[arg-type]

    def drop(self, name: str) -> None:
        """Take a chart off again: the market that added it did not load."""
        if self._charts.pop(name, None) is None:
            return
        for held in [k for k in self._runs if k[0] == name]:
            del self._runs[held]
        for key in list(self._roles):
            self._roles[key] = [(n, role) for n, role in self._roles[key] if n != name]
            if not self._roles[key]:
                del self._roles[key]
                self._minute_keys.discard(key)

    @property
    def names(self) -> tuple[str, ...]:
        """Every chart, in the order added: the indices, then the metals once loaded."""
        return tuple(self._charts)

    @property
    def keys(self) -> frozenset[str]:
        return frozenset(self._roles)

    # -- input -----------------------------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        key = st.tick.key
        if key in self._held:
            self._waiting.append(st)
        elif key in self._roles:
            for interval, b in self._builders.items():
                self._send(interval, b.apply(st.tick))

    def seed(self, ticks: Iterable[Tick]) -> None:
        """Replay stored ticks (each key's oldest first) so a restart keeps the day; nothing
        is sent."""
        _fill(self._builders, ticks, self._roles)

    # The same, without holding up the app (spec §12.3): `hold` the keys, fill builders of
    # their own from the stored ticks in a thread (`seeded`), then `release` on the loop.

    def hold(self, keys: Iterable[str]) -> None:
        """From now each of these keys' ticks waits, until `release`."""
        self._held.update(keys)

    def seeded(self, ticks: Iterable[Tick]) -> dict[Interval, CandleBuilder]:
        """Builders of their own filled from stored ticks (each key's oldest first). Touches
        nothing the live ticks do, so a thread may run it."""
        return _fill(self._new_builders(), ticks, None)

    def release(
        self, keys: Sequence[str], seeded: dict[Interval, CandleBuilder] | None = None
    ) -> None:
        """The held keys go live again: first their bars from `seeded` (None: the read
        failed, and they start from here), then the ticks that waited, in the order they
        came; the bars those close are sent."""
        if seeded is not None:
            for interval, b in self._builders.items():
                for key in keys:
                    b.adopt(seeded[interval], key)
        self._held.difference_update(keys)
        waited, self._waiting = self._waiting, []
        for st in waited:
            self.on_tick(st)  # one still held (another read) waits again

    def flush_stale(self, now_ms: int) -> None:
        for interval, b in self._builders.items():
            self._send(interval, b.flush_stale(now_ms))

    def on_minute_close(self, c: Candle) -> None:
        """A 1-minute candle closed: send it if its chart wants that, then the
        5-minute bar it completes, if it does."""
        if c.key not in self._roles:
            return
        if c.key in self._minute_keys:
            self._send("1m", [c])
        if (c.minute_ts + MINUTE_MS) % FIVE_MIN:
            return
        block = [
            m for m in self._minutes(c.key) if m.minute_ts // FIVE_MIN == c.minute_ts // FIVE_MIN
        ]
        if block:
            self._send("5m", aggregate(block, FIVE_MIN)[-1:])

    # -- queries -----------------------------------------------------------------------

    def bars(self, name: str, interval: str) -> tuple[list[Candle], list[Candle], list[ChartPoint]]:
        """Closed price bars, closed volume bars and the lines at each price bar."""
        price, vol, trend = self.series(name, interval)
        return price, vol, overlay_series(price, vol, trend)

    def series(self, name: str, interval: str) -> tuple[list[Candle], list[Candle], Trend]:
        """A chart's closed price and volume bars, as lists of the caller's own, and the
        settings its lines are drawn with: for a caller that works the lines out elsewhere."""
        chart = self._charts[name]
        price = self._series(chart.price_key, interval)
        vol = price if chart.vol_key == chart.price_key else self._series(chart.vol_key, interval)
        return price, vol, chart.trend()

    def _new_lines(self, name: str, interval: str) -> dict[int, ChartPoint]:
        """The lines at the chart's bars since they were last asked for, by bar: carried on
        from the bars before (`LineRun`), so a bar's close costs one bar's working out, not
        the day's. A chart whose bars are not the ones carried on from (read in again at a
        start, an earlier one changed, the oldest dropped, other settings) starts again from
        its first bar, and gets what `bars` would give."""
        chart = self._charts[name]
        price = self._series(chart.price_key, interval)
        vol = price if chart.vol_key == chart.price_key else self._series(chart.vol_key, interval)
        trend = chart.trend()
        run = self._runs.get((name, interval))
        if run is None or not run.follows(price, vol, trend):
            run = self._runs[name, interval] = LineRun(trend)
        return run.extend(price, vol)

    def _series(self, key: str, interval: str) -> list[Candle]:
        """A key's closed bars at `interval`; the 5 m ones are aggregated anew on each call."""
        if interval in self._builders:
            return self._builders[interval].closed(key)
        minutes = self._minutes(key)
        if interval == "1m" or not minutes:
            return minutes
        # only whole 5-minute blocks: the last one is still forming until its fifth minute
        end = (minutes[-1].minute_ts + MINUTE_MS) // FIVE_MIN * FIVE_MIN
        return aggregate([m for m in minutes if m.minute_ts < end], FIVE_MIN)

    def forming(self, name: str) -> list[FormingBar]:
        """The bars still open at each interval, price and volume. The 5 m bar is
        its block's closed minutes plus the minute in progress; with no minute in progress
        nothing is forming at 1 m or 5 m."""
        chart = self._charts[name]
        out: list[FormingBar] = []
        roles: tuple[tuple[str, Role], ...] = ((chart.price_key, "price"), (chart.vol_key, "vol"))
        for key, role in roles:
            out += [FormingBar(name, i, role, c) for i, c in self._forming(key).items()]
        return out

    def _forming(self, key: str) -> dict[Interval, Candle]:
        """One key's open bars by interval. The candles are the builders' own (live
        objects, not copies): read them now, do not keep them."""
        out: dict[Interval, Candle] = {}
        for interval, b in self._builders.items():
            c = b.current(key)
            if c is not None:
                out[interval] = c
        minute = self._current(key) if self._current else None
        # The 5 m bar is built from minutes alone, never ticks, so it matches the 5 m bar
        # `on_minute_close` sends; between a minute's close and the next tick there is
        # no minute in progress, and the block's bar waits for one rather than showing
        # the closed minutes as if the block had ended.
        if minute is not None:
            out["1m"] = minute
            block = minute.minute_ts // FIVE_MIN
            done = [m for m in self._minutes(key) if m.minute_ts // FIVE_MIN == block]
            out["5m"] = aggregate([*done, minute], FIVE_MIN)[-1]
        return out

    # -- output ------------------------------------------------------------------------

    def _send(self, interval: Interval, bars: list[Candle]) -> None:
        """Send bars that closed together, each once per (chart, role) reading its key: a
        metal's key is its price and volume both, so twice. A price bar carries the lines at
        that bar, if any: worked out once for the batch, from where the chart's lines had got
        to (after a long silence it is every bar carried over it)."""
        if not bars or (self._wanted is not None and not self._wanted()):
            return  # nobody takes them: the lines catch up when somebody does
        lines: dict[str, dict[int, ChartPoint]] = {}
        for c in bars:
            for name, role in self._roles.get(c.key, []):
                overlay = None
                if role == "price":
                    if name not in lines:
                        lines[name] = self._new_lines(name, interval)
                    overlay = lines[name].get(c.minute_ts)
                self._emit(ChartBar(name, interval, role, c, overlay))


def _fill(
    builders: dict[Interval, CandleBuilder], ticks: Iterable[Tick], only: Iterable[str] | None
) -> dict[Interval, CandleBuilder]:
    """Stored ticks through the builders, none of their bars sent."""
    for t in ticks:
        if only is None or t.key in only:
            for b in builders.values():
                b.apply(t)
    return builders
