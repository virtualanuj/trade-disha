"""The MCX options chain of each metal, read as evidence for the bullion bias.

Spec §23.1. MCX options are written on a future, not on a spot index, and each series
expires days to weeks before its future, sometimes on a later future than the near month.
So the chain is its own: the series in use is the nearest expiring more than
`bullion.option_roll_days` days ahead; strikes are read on the series' own future
(`underlying_key`), ATM ± `option_strike_window`; the window re-centres when that future
moves `option_recenter_strikes` strikes; and at each minute's end the window's OI, IV and
price are kept as a `ChainMinute` for the votes (`indicators/options.py`).

GOLD and SILVER have a chain each; GOLDM and SILVERM read their metal's. Display and
evidence only: nothing here places or tracks an order.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from itertools import pairwise

from tradedisha.bullion.market.tracker import _recent_run, family
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import IST, ms_to_ist
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.indicators.greeks import black76_iv, iv_percent, years_between_ms
from tradedisha.core.instruments.models import Instrument, StrikePair
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.core.market.quotes import merge_tick

CHAIN_METALS = ("GOLD", "SILVER")
EXPIRY_TIME = time(23, 30)  # MCX options expire at the session's close
# minutes kept: the longest window (`option_window_minutes` <= 120) plus the minute compared
HISTORY = 121


@dataclass(frozen=True)
class OptionSeries:
    """One expiry of a metal's MCX options."""

    metal: str  # GOLD or SILVER
    expiry: date
    underlying_key: str  # the future the series is written on
    step: float  # the smallest gap between its strikes
    pairs: tuple[StrikePair, ...]  # every strike with both a call and a put, ascending


@dataclass(frozen=True)
class StrikeMinute:
    """One strike of the window at a minute's end: each side's last OI, IV (percent) and
    premium, None where that side has had no tick or the tick did not say."""

    strike: float
    call_oi: int | None
    put_oi: int | None
    call_iv: float | None
    put_iv: float | None
    call_ltp: float | None
    put_ltp: float | None


@dataclass(frozen=True)
class ChainMinute:
    """The chain's window as it stood at a minute's end: what the options votes compare."""

    minute_ts: int
    price: float  # the series' future at the minute's end
    step: float
    strikes: tuple[StrikeMinute, ...]  # the window, ascending


def pick_series(
    options: list[Instrument], metal: str, today: date, roll_days: int
) -> OptionSeries | None:
    """The nearest series of `metal` expiring more than `roll_days` days after `today`."""
    expiries = sorted(
        {
            o.expiry
            for o in options
            if o.name == metal and o.expiry and (o.expiry - today).days > roll_days
        }
    )
    if not expiries:
        return None
    expiry = expiries[0]
    legs = [o for o in options if o.name == metal and o.expiry == expiry and o.strike]
    calls = {o.strike: o for o in legs if o.instrument_type == "CE"}
    puts = {o.strike: o for o in legs if o.instrument_type == "PE"}
    strikes = sorted(s for s in calls.keys() & puts.keys() if s is not None)
    if not strikes:
        return None
    pairs = tuple(StrikePair(s, calls[s], puts[s]) for s in strikes)
    gaps = [b - a for a, b in pairwise(strikes)]
    underlying = Counter(o.underlying_key for o in legs if o.underlying_key).most_common(1)
    if not underlying:
        return None
    return OptionSeries(metal, expiry, underlying[0][0], min(gaps) if gaps else 0.0, pairs)


def _nearest(series: OptionSeries, price: float) -> int:
    return min(range(len(series.pairs)), key=lambda i: abs(series.pairs[i].strike - price))


def strike_window(series: OptionSeries, price: float, n: int) -> list[StrikePair]:
    """The strike nearest `price` and `n` either side, fewer at the series' ends."""
    i = _nearest(series, price)
    return list(series.pairs[max(0, i - n) : i + n + 1])


class MetalChain:
    """One metal's options: the series in use, its window and its closed minutes."""

    def __init__(
        self, metal: str, options: list[Instrument], *, params: Callable[[], BullionParams]
    ) -> None:
        """`options` may be every MCX option: only this metal's are kept. No series or
        window until `start`."""
        self.metal = metal
        self._options = [o for o in options if o.name == metal]
        self._params = params
        self.series: OptionSeries | None = None
        self.window: list[StrikePair] = []
        self._centre: int | None = None  # index in series.pairs the window is centred on
        self._today: date | None = None
        self._latest: dict[str, Tick] = {}
        self._open_minute: int | None = None
        self._history: deque[ChainMinute] = deque(maxlen=HISTORY)
        self.last_tick_ts: int | None = None  # the last option tick, for the evidence info
        self._reported: frozenset[str] = frozenset()  # the keys the session was last told of
        # `keys` as last worked out, and the series and window they are of: every tick asks
        self._keys: frozenset[str] = frozenset()
        self._keys_of: tuple[OptionSeries | None, list[StrikePair] | None] = (None, None)

    # -- what is read --------------------------------------------------------------

    @property
    def keys(self) -> frozenset[str]:
        """The window's calls and puts, and the future the series is written on. Worked out
        when the series or the window is another (each is replaced, never changed in place)."""
        if self.series is None:
            return frozenset()
        series, window = self._keys_of
        if series is not self.series or window is not self.window:
            out = {self.series.underlying_key}
            for p in self.window:
                out.update((p.ce.instrument_key, p.pe.instrument_key))
            self._keys, self._keys_of = frozenset(out), (self.series, self.window)
        return self._keys

    @property
    def series_keys(self) -> frozenset[str]:
        """Every option of the series in use, and its future: what a restore may read."""
        if self.series is None:
            return frozenset()
        out = {self.series.underlying_key}
        for p in self.series.pairs:
            out.update((p.ce.instrument_key, p.pe.instrument_key))
        return frozenset(out)

    @property
    def price(self) -> float | None:
        """The series' future, last traded."""
        if self.series is None:
            return None
        t = self._latest.get(self.series.underlying_key)
        return t.ltp if t is not None else None

    def latest(self, key: str) -> Tick | None:
        return self._latest.get(key)

    def history(self, upto_minute_ts: int) -> list[ChainMinute]:
        return [m for m in self._history if m.minute_ts <= upto_minute_ts]

    # -- set-up and ticks --------------------------------------------------------------

    def start(self, today: date, price: float | None) -> None:
        """Pick the series and, with a price for its future, the window."""
        self._today = today
        self.series = pick_series(
            self._options, self.metal, today, self._params().bullion.option_roll_days
        )
        if self.series is not None and price is not None and self.series.pairs:
            self._centre_on(price)
        self._reported = self.keys

    def on_tick(self, t: Tick) -> None:
        """Only the window's options and the series' future are read. The first tick of a
        later minute closes the one before; a quiet window waits for `close_through`."""
        if t.key not in self.keys:
            return
        minute = t.ts - t.ts % MINUTE_MS
        if self._open_minute is not None and minute > self._open_minute:
            self._close(self._open_minute)
            self._adjust(t.ts)  # the window as it stood at the minute's end, then moved
        if self._open_minute is None or minute > self._open_minute:
            self._open_minute = minute
        self._latest[t.key] = merge_tick(self._latest.get(t.key), t)
        if self.series is not None and t.key != self.series.underlying_key:
            self.last_tick_ts = max(self.last_tick_ts or 0, t.ts)
        elif self._centre is None:
            self._adjust(t.ts)  # the future's first price places the window at once

    def close_through(self, now_ms: int) -> SubscriptionChange | None:
        """Close the minute in progress once it has ended, then roll or re-centre. Returns
        the keys to subscribe and drop since the last report (or since `start`), if any:
        a flat-out replay may move the window on ticks alone, between two reports."""
        if self._open_minute is not None and self._open_minute + MINUTE_MS <= now_ms:
            self._close(self._open_minute)
            self._open_minute = None
        self._adjust(now_ms)
        before, after = self._reported, self.keys
        self._reported = after
        if after == before:
            return None
        return SubscriptionChange(
            f"{self.metal} options", sorted(after - before), sorted(before - after)
        )

    def mark_subscribed(self) -> None:
        """The session has subscribed every key as it stands: report changes from here."""
        self._reported = self.keys

    def restore(
        self, ticks: Iterable[Tick], *, before_ms: int, max_gap_ms: int | None = None
    ) -> int:
        """After a restart: today's recorded ticks of the series rebuild its minutes, as
        the futures' book is rebuilt. The recording is judged as a whole: only one
        that runs up to the restart, since its last silence longer than `max_gap_ms`.
        Returns the minutes rebuilt."""
        known = self.series_keys
        if not known:
            return 0
        mine = sorted((t for t in ticks if t.key in known and t.ts < before_ms), key=lambda t: t.ts)
        run = mine if max_gap_ms is None else _recent_run(mine, before_ms, max_gap_ms)
        for t in run:
            self.on_tick(t)
        if self._open_minute is not None and self._open_minute + MINUTE_MS <= before_ms:
            self._close(self._open_minute)
            self._open_minute = None
        self._adjust(before_ms)
        return len(self._history)

    # -- inside ----------------------------------------------------------------------

    def _adjust(self, now_ms: int) -> None:
        """Roll on a new day; place the window on the future's price, or re-centre it."""
        day = ms_to_ist(now_ms).date()
        if self._today is not None and day != self._today:
            self._roll(day)
        price = self.price
        if self.series is None or not self.series.pairs or price is None:
            return
        if self._centre is None:
            self._centre_on(price)
            return
        moved = abs(_nearest(self.series, price) - self._centre)
        if moved >= self._params().bullion.option_recenter_strikes:
            self._centre_on(price)

    def _centre_on(self, price: float) -> None:
        assert self.series is not None
        self._centre = _nearest(self.series, price)
        n = self._params().bullion.option_strike_window
        self.window = strike_window(self.series, price, n)

    def _roll(self, day: date) -> None:
        """A new day: a series inside the roll days gives way to the next. Its history
        is another expiry's, so it goes."""
        self._today = day
        series = pick_series(
            self._options, self.metal, day, self._params().bullion.option_roll_days
        )
        if series == self.series:
            return
        old_future = self.series.underlying_key if self.series else None
        self.series = series
        self.window = []
        self._centre = None
        self._history.clear()
        self._latest = {k: t for k, t in self._latest.items() if k == old_future}

    def _close(self, minute_ts: int) -> None:
        """The window's last readings into the history as `minute_ts`'s `ChainMinute`;
        nothing without a future price or a window. IV's time to expiry runs from the
        minute's end to 23:30 IST on the expiry day."""
        price = self.price
        if self.series is None or price is None or not self.window:
            return
        end_ms = minute_ts + MINUTE_MS
        expiry_ms = int(
            datetime.combine(self.series.expiry, EXPIRY_TIME, tzinfo=IST).timestamp() * 1000
        )
        years = years_between_ms(end_ms, expiry_ms)
        rows = []
        for p in self.window:
            ce, pe = self._latest.get(p.ce.instrument_key), self._latest.get(p.pe.instrument_key)
            rows.append(
                StrikeMinute(
                    p.strike,
                    ce.oi if ce else None,
                    pe.oi if pe else None,
                    _iv(ce, price, p.strike, years, call=True),
                    _iv(pe, price, p.strike, years, call=False),
                    ce.ltp if ce else None,
                    pe.ltp if pe else None,
                )
            )
        self._history.append(ChainMinute(minute_ts, price, self.series.step, tuple(rows)))


def feed_iv_pct(t: Tick | None) -> float | None:
    """The IV the feed sent on this tick, in percent; None when it sent none."""
    return iv_percent(t.iv) if t is not None else None


def _iv(t: Tick | None, future: float, strike: float, years: float, *, call: bool) -> float | None:
    """The feed's IV when it sent one; else Black-76 from the last premium. Percent both."""
    if t is None:
        return None
    sent = feed_iv_pct(t)
    if sent is not None:
        return sent
    return black76_iv(t.ltp, future, strike, years, call=call)


class BullionChains:
    """The chains of GOLD and SILVER; a mini reads its metal's."""

    def __init__(self, chains: dict[str, MetalChain]) -> None:
        self.chains = chains
        self._keys: frozenset[str] = frozenset()
        self._keys_of: tuple[frozenset[str], ...] = ()  # each chain's keys they are the union of

    @property
    def keys(self) -> frozenset[str]:
        """Every chain's keys; joined again only when a chain's are another set."""
        each = tuple(c.keys for c in self.chains.values())
        if len(each) != len(self._keys_of) or any(
            a is not b for a, b in zip(each, self._keys_of, strict=True)
        ):
            self._keys, self._keys_of = frozenset().union(*each), each
        return self._keys

    @property
    def series_keys(self) -> frozenset[str]:
        out: set[str] = set()
        for c in self.chains.values():
            out |= c.series_keys
        return frozenset(out)

    def for_market(self, market: str) -> MetalChain | None:
        return self.chains.get(family(market))

    def on_tick(self, st: StampedTick) -> None:
        for c in self.chains.values():
            c.on_tick(st.tick)

    def close_through(self, now_ms: int) -> list[SubscriptionChange]:
        return [ch for c in self.chains.values() if (ch := c.close_through(now_ms)) is not None]
