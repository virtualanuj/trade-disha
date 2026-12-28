"""1-minute OHLCV candles per instrument, built from ticks. Spec §5.2.

Minute boundaries are driven by exchange timestamps. A wall-clock fallback (`flush_stale`)
closes a candle when no tick arrives for a while. Minutes with no ticks produce a
carry-forward candle flagged synthetic so indicator windows stay aligned, whether the
minute before them was closed by the next tick or by the flush (so a live day and its
replay close the same minutes), but only within one IST day and never from a seeded
(backfilled) candle.

A builder may be given the trading session (`session(key, bar_start_ms)`):
outside it no candle opens, none is carried forward and none is seeded, so the snapshot a
reconnect brings after the close cannot fill the evening with copies of the last minute.
A tick outside the session still closes the candle in progress, carries the last candle
over the quiet minutes left before the close (as an in-session tick would have) and still
moves the volume and quote state; the NSE builder is given NSE hours, the metals' builders
keep their own.

Net volume: Upstox does not say which side started a trade, so each tick's
volume is signed here. A print at or above the ask, as it stood before the tick, is a buy;
at or below the bid, a sell; in between, the tick rule decides (`trade_side`). Candles keep
`buy_volume` and `sell_volume`; `None` means no side information (an index has no volume,
and backfilled minutes come without trades). After a silence of more than `SIDE_GAP_MS`
the first tick's volume is every trade missed, so it is counted in the volume but has no
side.

Other bar sizes: a builder can make bars of `bar_ms` instead of a minute, for the
chart's 10 s and 30 s intervals only. Everything above holds per bar; `Candle.minute_ts`
is then the bar's start.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import transaction

MINUTE_MS = 60_000
SIDE_GAP_MS = 30_000  # a volume jump after a longer silence is not one trade: no side


def trade_side(
    ltp: float, bid: float | None, ask: float | None, prev_ltp: float | None, prev_side: int
) -> int:
    """+1 if the trade was buyer-initiated, -1 seller-initiated, 0 if it cannot be told.

    Quote rule first, against the quote standing before the trade; for a print between bid
    and ask, the tick rule: up from the last trade is a buy, down a sell, unchanged takes
    the last trade's side.
    """
    if ask is not None and ltp >= ask:
        return 1
    if bid is not None and ltp <= bid:
        return -1
    if prev_ltp is None:
        return 0
    if ltp > prev_ltp:
        return 1
    if ltp < prev_ltp:
        return -1
    return prev_side


@dataclass
class Candle:
    """One bar of one key. A `synthetic` bar is a carried-forward minute with no ticks:
    every price the last close, no volume. The bar in progress is updated in place."""

    key: str
    minute_ts: int  # start of the minute (or of the bar, for another bar size), epoch ms
    open: float
    high: float
    low: float
    close: float
    volume: int = 0
    synthetic: bool = False
    ticks: int = 0
    buy_volume: int | None = None  # buyer-initiated volume; None = no side information
    sell_volume: int | None = None

    def update(self, ltp: float, dvol: int) -> None:
        self.high = max(self.high, ltp)
        self.low = min(self.low, ltp)
        self.close = ltp
        self.volume += dvol
        self.ticks += 1

    def add_trade(self, side: int, qty: int) -> None:
        """Count `qty` on `side` (+1 buy, -1 sell, 0 unknown) once sides are tracked."""
        if self.buy_volume is None or self.sell_volume is None:
            self.buy_volume = self.sell_volume = 0
        if side > 0:
            self.buy_volume += qty
        elif side < 0:
            self.sell_volume += qty


@dataclass
class _Series:
    """One key's state in a builder: the bar in progress, the closed bars kept, the running
    VWAP sums and what signing the next tick's volume needs."""

    current: Candle | None = None
    closed: list[Candle] = field(default_factory=list)
    last_cum_volume: int | None = None
    # sum of close x volume over every candle closed or seeded, for VWAP: not trimmed with
    # `closed`, so the VWAP covers more than the history kept
    pv_sum: float = 0.0
    v_sum: int = 0
    # The quote standing before the next tick, and the last trade, for `trade_side`.
    bid: float | None = None
    ask: float | None = None
    last_ltp: float | None = None
    last_side: int = 0
    last_ts: int | None = None  # the previous tick, to tell a feed gap
    # The last candle this builder closed itself (never a seeded one): after the wall-clock
    # flush there is no current candle, and the next tick is judged against this.
    last_live: Candle | None = None

    @property
    def vwap(self) -> float | None:
        return self.pv_sum / self.v_sum if self.v_sum else None


CandleListener = Callable[[Candle], None]
# whether a key's bar starting at a time falls inside its trading session
SessionTest = Callable[[str, int], bool]


class CandleBuilder:
    """Ticks -> bars per key. Listeners get each bar as it closes, carried-forward ones
    included, synchronously and in time order; seeded bars reach no listener."""

    def __init__(
        self,
        *,
        max_history: int = 400,
        bar_ms: int = MINUTE_MS,
        session: SessionTest | None = None,
    ) -> None:
        """`bar_ms` must divide a minute or be whole minutes; `max_history` closed bars are
        kept per key; with no `session`, every bar is in session."""
        if bar_ms <= 0 or (MINUTE_MS % bar_ms and bar_ms % MINUTE_MS):
            raise ValueError(f"a bar of {bar_ms} ms does not fit the minute")
        self._series: dict[str, _Series] = {}
        self._listeners: list[CandleListener] = []
        self._max = max_history
        self.bar_ms = bar_ms
        self._session = session

    def _in_session(self, key: str, bar_ts: int) -> bool:
        return self._session is None or self._session(key, bar_ts)

    def on_close(self, fn: CandleListener) -> None:
        self._listeners.append(fn)

    # -- input ---------------------------------------------------------------

    def apply(self, t: Tick) -> list[Candle]:
        """Apply a tick; returns any candles closed as a result (usually 0 or 1)."""
        s = self._series.setdefault(t.key, _Series())
        minute = t.ts // self.bar_ms * self.bar_ms
        dvol = 0
        if t.volume is not None:
            if s.last_cum_volume is not None:
                dvol = max(0, t.volume - s.last_cum_volume)
            s.last_cum_volume = t.volume

        side = self._side(s, t, dvol)
        closed: list[Candle] = []
        cur = s.current
        if not self._in_session(t.key, minute):
            # outside the session: end the candle in progress and carry the last one to the
            # close; open nothing
            if cur is not None and minute > cur.minute_ts:
                closed.append(self._close(s, cur))
                s.current = None
            if s.current is None and s.last_live is not None:
                closed += self._fill_to_close(s, s.last_live, minute)
            return closed
        if cur is None:
            if s.closed and minute <= s.closed[-1].minute_ts:
                return closed  # late tick for a minute already closed (flushed or seeded)
            if s.last_live is not None:
                closed += self._fill_gap(s, s.last_live, minute)
            s.current = self._open(t, minute, dvol, side)
            return closed
        if minute < cur.minute_ts:
            return closed  # late tick for an already-closed minute; ignore
        if minute > cur.minute_ts:
            closed.append(self._close(s, cur))
            closed += self._fill_gap(s, cur, minute)
            s.current = self._open(t, minute, dvol, side)
            return closed
        cur.update(t.ltp, dvol)
        if t.volume is not None:
            cur.add_trade(side, dvol)
        return closed

    def _fill_gap(self, s: _Series, last: Candle, minute: int) -> list[Candle]:
        """Carry `last` forward over the minutes with no ticks before `minute`, within the
        same IST day (left running overnight, the morning starts afresh)."""
        if ms_to_ist(last.minute_ts).date() != ms_to_ist(minute).date():
            return []
        sides = 0 if last.buy_volume is not None else None
        out: list[Candle] = []
        m = last.minute_ts + self.bar_ms
        while m < minute:
            if self._in_session(last.key, m):
                p = last.close
                gap = Candle(last.key, m, p, p, p, p, 0, True, buy_volume=sides, sell_volume=sides)
                out.append(self._close(s, gap))
            m += self.bar_ms
        return out

    def _fill_to_close(self, s: _Series, last: Candle, minute: int) -> list[Candle]:
        """Carry `last` over the quiet minutes left in its session before `minute`, a tick
        outside the session. The scan stops at the session's end, so the ticks after the
        close cost one test each."""
        end = last.minute_ts + self.bar_ms
        while end < minute and self._in_session(last.key, end):
            end += self.bar_ms
        return self._fill_gap(s, last, end)

    @staticmethod
    def _side(s: _Series, t: Tick, dvol: int) -> int:
        """Sign this tick's trade against the quote before it, then remember the new quote."""
        side = 0
        gap = s.last_ts is not None and t.ts - s.last_ts > SIDE_GAP_MS
        if dvol > 0 and not gap:
            side = trade_side(t.ltp, s.bid, s.ask, s.last_ltp, s.last_side)
            if side:
                s.last_side = side
        s.last_ltp = t.ltp
        s.last_ts = t.ts
        if t.bid is not None:
            s.bid = t.bid
        if t.ask is not None:
            s.ask = t.ask
        return side

    @staticmethod
    def _open(t: Tick, minute: int, dvol: int, side: int) -> Candle:
        c = Candle(t.key, minute, t.ltp, t.ltp, t.ltp, t.ltp, dvol, ticks=1)
        if t.volume is not None:  # a traded instrument: sides are tracked from here
            c.add_trade(side, dvol)
        return c

    def flush_stale(self, now_ms: int, *, grace_ms: int = 2_000) -> list[Candle]:
        """Close any current candle whose minute ended more than `grace_ms` ago."""
        out: list[Candle] = []
        for s in self._series.values():
            cur = s.current
            if cur is not None and now_ms >= cur.minute_ts + self.bar_ms + grace_ms:
                out.append(self._close(s, cur))
                s.current = None
        return out

    def _close(self, s: _Series, c: Candle) -> Candle:
        """Every bar the builder closes passes here, a carried-forward one too: kept, added
        to the VWAP if it traded, remembered as `last_live` and sent to the listeners."""
        s.closed.append(c)
        s.last_live = c
        if len(s.closed) > self._max:
            del s.closed[: len(s.closed) - self._max]
        if c.volume:
            s.pv_sum += c.close * c.volume
            s.v_sum += c.volume
        for fn in self._listeners:
            fn(c)
        return c

    # -- queries -------------------------------------------------------------

    def adopt(self, other: CandleBuilder, key: str) -> None:
        """Take `key`'s bars, and all that the next tick is applied to, from a builder of the
        same bars that was filled apart (a day's recorded ticks, read in a thread); `other`
        must not be used for that key again. Nothing is taken for a key it never saw."""
        series = other._series.get(key)
        if series is not None:
            self._series[key] = series

    def seed(self, key: str, candles: list[Candle]) -> None:
        """Pre-load closed candles (backfill); no listeners fire. A candle outside the
        session (one stored before the session rule) is left out."""
        s = self._series.setdefault(key, _Series())
        for c in candles:
            if not self._in_session(key, c.minute_ts):
                continue
            s.closed.append(c)
            if c.volume:
                s.pv_sum += c.close * c.volume
                s.v_sum += c.volume

    def fill(self, key: str, candles: list[Candle]) -> list[Candle]:
        """Put fetched minutes in for those a feed gap missed; no listener fires.

        A fetched candle replaces a closed carried-forward (synthetic) one of its minute, or
        is added after the last closed candle when the gap's minutes were never made (the
        stream came back before a tick did). A live candle, the bar in progress and anything
        from its minute on, and minutes outside the session are left alone. The fetched
        volume goes into the VWAP, and the newest filled candle becomes the one a later gap
        is carried from. Returns the candles put in, oldest first."""
        s = self._series.get(key)
        if s is None:
            return []
        stop = s.current.minute_ts if s.current is not None else None
        index = {c.minute_ts: i for i, c in enumerate(s.closed)}
        out: list[Candle] = []
        for c in sorted(candles, key=lambda x: x.minute_ts):
            if (stop is not None and c.minute_ts >= stop) or not self._in_session(key, c.minute_ts):
                continue
            i = index.get(c.minute_ts)
            if i is not None:
                old = s.closed[i]
                if not old.synthetic:
                    continue
                s.closed[i] = c
                if s.last_live is old:
                    s.last_live = c
            elif not s.closed or c.minute_ts > s.closed[-1].minute_ts:
                s.closed.append(c)
                if s.last_live is not None and c.minute_ts > s.last_live.minute_ts:
                    s.last_live = c
            else:
                continue  # older than the history kept, or a minute never made: not a gap
            if c.volume:
                s.pv_sum += c.close * c.volume
                s.v_sum += c.volume
            out.append(c)
        if len(s.closed) > self._max:
            del s.closed[: len(s.closed) - self._max]
        return out

    def set_sides(self, key: str, sides: Mapping[int, tuple[int, int]]) -> int:
        """Give closed candles their buy and sell volume, by minute, where they have none
        (backfilled minutes, from recorded trades). Returns how many were set."""
        s = self._series.get(key)
        if s is None:
            return 0
        n = 0
        for c in s.closed:
            got = sides.get(c.minute_ts)
            if got is not None and c.buy_volume is None:
                c.buy_volume, c.sell_volume = got
                n += 1
        return n

    def closed(self, key: str) -> list[Candle]:
        s = self._series.get(key)
        return list(s.closed) if s else []

    def current(self, key: str) -> Candle | None:
        s = self._series.get(key)
        return s.current if s else None

    def upto(self, key: str, minute_ts: int) -> list[Candle]:
        """A key's bars up to and including the one starting at `minute_ts`: the closed ones,
        and the bar still open when it is that one. A key closes a bar at its own next tick, so
        when another key's tick is what ends the minute, this key's bar of it is still open,
        and when several minutes close together the closed bars run past the one asked for."""
        s = self._series.get(key)
        if s is None:
            return []
        out = s.closed[: len(s.closed) - self._later(s, minute_ts)]
        cur = s.current
        if cur is not None and cur.minute_ts == minute_ts:
            out.append(cur)
        return out

    def vwap(self, key: str, upto: int | None = None) -> float | None:
        """The day's VWAP over the bars closed; with `upto`, as it stood at the end of the bar
        starting then: later bars taken out, and the open bar counted when it is that one."""
        s = self._series.get(key)
        if s is None:
            return None
        if upto is None:
            return s.vwap
        pv, v = s.pv_sum, s.v_sum
        later = self._later(s, upto)
        for c in s.closed[len(s.closed) - later :] if later else ():
            pv -= c.close * c.volume
            v -= c.volume
        cur = s.current
        if cur is not None and cur.minute_ts == upto:
            pv += cur.close * cur.volume
            v += cur.volume
        return pv / v if v > 0 else None

    @staticmethod
    def _later(s: _Series, minute_ts: int) -> int:
        """How many of a key's closed bars start after `minute_ts` (they are in time order)."""
        n = 0
        for c in reversed(s.closed):
            if c.minute_ts <= minute_ts:
                break
            n += 1
        return n


class CandleStore:
    """The `candles_1m` table: the index and bullion builders' closed 1-minute candles and
    the backfill, one row per key and minute (a second write of a minute replaces it)."""

    INSERT = (
        "INSERT OR REPLACE INTO candles_1m (key, minute_ts, o, h, l, c, v, synthetic, bv, sv)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)"
    )

    @staticmethod
    def _row(c: Candle) -> tuple[object, ...]:
        """In `INSERT`'s column order; unknown sides stay NULL."""
        return (
            c.key,
            c.minute_ts,
            c.open,
            c.high,
            c.low,
            c.close,
            c.volume,
            int(c.synthetic),
            c.buy_volume,
            c.sell_volume,
        )

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def write(self, c: Candle) -> None:
        self._conn.execute(self.INSERT, self._row(c))

    def write_many(self, candles: list[Candle]) -> None:
        """Backfilled candles, in one transaction."""
        with transaction(self._conn):
            self._conn.executemany(self.INSERT, [self._row(c) for c in candles])

    def read(self, key: str, start_ms: int, end_ms: int) -> list[Candle]:
        """`key`'s stored candles starting in [start_ms, end_ms), oldest first: the fallback
        when the candle backfill fails."""
        rows = self._conn.execute(
            "SELECT * FROM candles_1m WHERE key = ? AND minute_ts >= ? AND minute_ts < ?"
            " ORDER BY minute_ts",
            (key, start_ms, end_ms),
        )
        return [
            Candle(
                r["key"],
                r["minute_ts"],
                r["o"],
                r["h"],
                r["l"],
                r["c"],
                r["v"],
                bool(r["synthetic"]),
                buy_volume=r["bv"],
                sell_volume=r["sv"],
            )
            for r in rows
        ]

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM candles_1m").fetchone()[0])
