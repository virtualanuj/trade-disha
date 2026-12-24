"""A random-walk market-data source for development and tests.

Spot indices follow a mean-reverting random walk; futures track spot plus a small basis;
options are priced from intrinsic value plus a time-value term that shrinks with
moneyness, so the chain looks plausible on screen. A universe with no spot (an MCX metal,
a currency future) walks on its first future, and its other futures follow it with a
carry. A share walks alone, on its own price step and with five levels of book, and acts out
its auctions where its sessions are given. Nothing here is a model of the market.

The provider knows the whole listed chain at the resolved expiry (not just the subscribed
window) so re-centring can subscribe strikes that were not in the initial window.
"""

from __future__ import annotations

import asyncio
import math
import random
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.share_sessions import Phase
from tradedisha.core.feed.provider import FeedHealth, FeedState, Tick
from tradedisha.core.indicators.greeks import black76_greeks
from tradedisha.core.instruments.models import Instrument, ResolvedIndex

# the time to expiry the options' greeks are worked out at, whatever their expiry
OPTION_YEARS = 5 / 365


@dataclass(frozen=True)
class SyntheticUniverse:
    """Everything the generator needs to know about one underlying: an index, a metal, a
    currency. With no `spot_key`, the walk steps on `fut_key`'s ticks."""

    index: str
    spot_key: str | None
    fut_key: str
    anchor: float
    step: float
    options: tuple[tuple[str, float, str], ...] = ()  # (key, strike, CE|PE)
    # More futures on the same walk: (key, premium over it as a fraction), e.g. the next
    # month, or a mini that trades at the same quote. Spotless universes only.
    linked: tuple[tuple[str, float], ...] = ()
    fut_oi: bool = False  # the futures carry open interest (bullion's OI vote reads it)
    is_open: Callable[[int], bool] | None = None  # ticks only while this is true; None: always
    # A share (its key as `fut_key`, `anchor` its previous close): its price step.
    tick_size: float | None = None
    # A share's session at a moment (spec §8.16), in place of `is_open`; None: always trading.
    session: Callable[[int], Phase] | None = None

    @classmethod
    def from_master(cls, master: list[Instrument], r: ResolvedIndex) -> SyntheticUniverse:
        """Every listed CE and PE at the resolved options expiry and the one after it, so
        re-centring and the next expiry's chain can subscribe."""
        later = sorted(
            {
                i.expiry
                for i in master
                if i.name == r.index
                and i.instrument_type in ("CE", "PE")
                and i.expiry is not None
                and i.expiry > r.options_expiry
            }
        )
        expiries = {r.options_expiry, *later[:1]}
        opts = tuple(
            (i.instrument_key, float(i.strike), i.instrument_type)
            for i in master
            if i.name == r.index
            and i.instrument_type in ("CE", "PE")
            and i.expiry in expiries
            and i.strike is not None
        )
        return cls(
            r.index, r.spot.instrument_key, r.future.instrument_key, r.atm, r.strike_step, opts
        )

    @classmethod
    def from_resolved(cls, r: ResolvedIndex) -> SyntheticUniverse:
        """Window-only universe; enough for tests that never re-centre."""
        opts = tuple(
            (leg.instrument_key, p.strike, kind)
            for p in r.strikes
            for leg, kind in ((p.ce, "CE"), (p.pe, "PE"))
        )
        return cls(
            r.index, r.spot.instrument_key, r.future.instrument_key, r.atm, r.strike_step, opts
        )


@dataclass
class _Underlying:
    """One index's walk state, shared by its spot, future and options."""

    price: float
    anchor: float
    vol_per_tick: float
    drift: float = 0.0
    volume: dict[str, int] = field(default_factory=dict)  # per future
    turnover: dict[str, float] = field(default_factory=dict)  # traded value, for its average
    lean: float = 0.0  # smoothed recent move in units of per-tick volatility; tilts the books
    oi: dict[str, int] = field(default_factory=dict)
    day: tuple[float, float, float] | None = None  # a share's open, high and low
    auction: tuple[float, int] | None = None  # what a share's would trade now: price, shares
    last: float | None = None  # a share's last trade


def _ticking(session: Callable[[int], Phase]) -> Callable[[int], bool]:
    """Whether a share has anything to say in its session."""
    return lambda ts: session(ts) not in ("overnight", "closed")


class SyntheticProvider:
    """Emits ticks for every subscribed key at roughly `ticks_per_second` per instrument."""

    name = "synthetic"

    def __init__(
        self,
        universes: list[SyntheticUniverse],
        *,
        ticks_per_second: float = 2.0,
        seed: int | None = None,
        clock_ms: Callable[[], int] = epoch_ms_now,
        trend_per_tick: float = 0.0,
    ) -> None:
        """`seed` makes a run repeatable; `trend_per_tick` is a drift in strike steps per spot
        tick, and a non-zero one turns off the pull back to the anchor.
        """
        self._rng = random.Random(seed)
        self._interval = 1.0 / max(ticks_per_second, 0.01)
        self._clock_ms = clock_ms
        self._subscribed: set[str] = set()
        self._state: FeedState = "disconnected"
        self._last_ts: int | None = None
        self._closed = False
        self._under: dict[str, _Underlying] = {}
        self._key_owner: dict[str, tuple[str, str]] = {}  # key -> (index, role)
        self._opt_meta: dict[str, tuple[float, str]] = {}  # key -> (strike, kind)
        self._premium: dict[str, float] = {}  # a spotless universe's future -> its premium
        self._fut_oi: set[str] = set()  # the universes whose futures carry OI
        self._steps: dict[str, float] = {}  # a share -> its price step
        self._open: dict[str, Callable[[int], bool]] = {}  # index -> its hours, when given
        self._sessions: dict[str, Callable[[int], Phase]] = {}  # a share -> its sessions
        for u in universes:
            under = _Underlying(
                price=u.anchor,
                anchor=u.anchor,
                vol_per_tick=u.step * 0.004,  # 0.4% of a strike step per spot tick
                drift=trend_per_tick * u.step,
            )
            if u.spot_key is not None:
                self._key_owner[u.spot_key] = (u.index, "spot")
                self._key_owner[u.fut_key] = (u.index, "fut")
            elif u.tick_size is not None:
                self._key_owner[u.fut_key] = (u.index, "share")
                self._steps[u.index] = u.tick_size
            else:  # the walk steps on the first future; the others follow it
                self._key_owner[u.fut_key] = (u.index, "walk")
                self._premium[u.fut_key] = 0.0
                for key, premium in u.linked:
                    self._key_owner[key] = (u.index, "linked")
                    self._premium[key] = premium
            if u.fut_oi:
                self._fut_oi.add(u.index)
            if u.is_open is not None:
                self._open[u.index] = u.is_open
            if u.session is not None:
                self._sessions[u.index] = u.session
                self._open[u.index] = _ticking(u.session)
            for key, strike, kind in u.options:
                self._key_owner[key] = (u.index, "opt")
                self._opt_meta[key] = (strike, kind)
                under.oi[key] = self._rng.randint(50_000, 2_000_000)
            self._under[u.index] = under

    # -- provider protocol -------------------------------------------------

    async def connect(self) -> None:
        self._state = "connected"

    async def subscribe(self, keys: list[str]) -> None:
        unknown = [k for k in keys if k not in self._key_owner]
        if unknown:
            raise KeyError(f"unknown instrument keys: {unknown[:3]}")
        self._subscribed.update(keys)

    async def unsubscribe(self, keys: list[str]) -> None:
        self._subscribed.difference_update(keys)

    async def close(self) -> None:
        self._closed = True
        self._state = "disconnected"

    def health(self) -> FeedHealth:
        return FeedHealth(self._state, self._last_ts, 0, len(self._subscribed), self.name)

    def _is_closed(self) -> bool:
        return self._closed

    async def ticks(self) -> AsyncIterator[Tick]:
        """Rounds over the subscribed keys in shuffled order, each key once per interval,
        stamped by `clock_ms`; runs until `close()`.
        """
        while not self._is_closed():
            if not self._subscribed:
                await asyncio.sleep(self._interval)
                continue
            keys = list(self._subscribed)
            if self._open:  # a universe outside its hours stays quiet
                now = int(self._clock_ms())
                keys = [k for k in keys if self._is_open(k, now)]
                if not keys:
                    await asyncio.sleep(self._interval)
                    continue
            self._rng.shuffle(keys)
            gap = self._interval / len(keys)
            for key in keys:
                if key not in self._subscribed:
                    continue  # unsubscribed mid-round
                yield self._make_tick(key)
                await asyncio.sleep(gap)
                if self._is_closed():
                    return

    # -- internals ---------------------------------------------------------

    def _is_open(self, key: str, now_ms: int) -> bool:
        check = self._open.get(self._key_owner[key][0])
        return check is None or check(now_ms)

    def _make_tick(self, key: str) -> Tick:
        """The key's next tick: only a spot tick steps the walk; futures and options price
        from the index's current level.
        """
        index, role = self._key_owner[key]
        u = self._under[index]
        ts = int(self._clock_ms())
        self._last_ts = ts
        if role == "spot":
            u.price = self._step(u)
            return Tick(key=key, ts=ts, ltp=round(u.price, 2))
        if role == "fut":
            # a fixed 0.15% premium over spot; `atp` is the running volume-weighted price
            basis = u.anchor * 0.0015
            ltq = self._rng.randint(50, 400)
            ltp = round(u.price + basis + self._rng.uniform(-1, 1), 2)
            volume, atp = self._trade(u, key, ltp, ltq)
            return Tick(
                key=key,
                ts=ts,
                ltp=ltp,
                volume=volume,
                bid=round(ltp - 0.5, 2),
                ask=round(ltp + 0.5, 2),
                atp=atp,
                ltq=ltq,
                **self._book(u.lean, 2_000),
            )
        if role == "share":
            session = self._sessions.get(index)
            phase = session(ts) if session is not None else "open"
            if phase != "open":
                return self._auction_tick(u, key, ts, self._steps[index], phase)
            u.price, u.auction = self._step(u), None
            return self._share_tick(u, key, ts, self._steps[index])
        if role in ("walk", "linked"):
            if role == "walk":
                u.price = self._step(u)
            return self._future_tick(index, u, key, ts)
        strike, kind = self._opt_meta[key]
        ltp = self._option_price(u.price, strike, kind, u.anchor)
        u.oi[key] = max(0, u.oi[key] + self._rng.randint(-2_000, 2_500))
        # a smile around spot; a fraction (0.12 for 12 %), as Upstox sends it
        iv = round(0.12 + 6 * abs(strike - u.price) / u.anchor, 4)
        g = black76_greeks(u.price, strike, OPTION_YEARS, iv * 100, call=kind == "CE")
        return Tick(
            key=key,
            ts=ts,
            ltp=ltp,
            oi=u.oi[key],
            bid=round(ltp - 0.05, 2),
            ask=round(ltp + 0.05, 2),
            iv=iv,
            delta=round(g.delta, 4) if g else None,
            gamma=round(g.gamma, 4) if g else None,
            theta=round(g.theta, 4) if g else None,
            vega=round(g.vega, 4) if g else None,
            rho=round(g.rho, 4) if g else None,
            ltq=self._rng.randint(1, 8) * 75,
            # a rising index tilts the call's book to the bid and the put's to the offer
            **self._book(u.lean if kind == "CE" else -u.lean, 5_000),
        )

    def _trade(self, u: _Underlying, key: str, ltp: float, ltq: int) -> tuple[int, float]:
        """Add a trade to the future's day: its volume and volume-weighted average."""
        u.volume[key] = u.volume.get(key, 0) + ltq
        u.turnover[key] = u.turnover.get(key, 0.0) + ltp * ltq
        return u.volume[key], round(u.turnover[key] / u.volume[key], 2)

    def _future_tick(self, index: str, u: _Underlying, key: str, ts: int) -> Tick:
        """A spotless universe's future: the walk's price plus its premium, with a spread
        and noise in proportion to the price scale, and open interest when asked for."""
        scale = u.vol_per_tick  # 0.4% of a step
        places = 2 if scale >= 0.05 else 4  # a currency moves in fractions of a paisa
        ltp = round(u.price * (1 + self._premium[key]) + self._rng.uniform(-1, 1) * scale, places)
        ltq = self._rng.randint(1, 20)
        volume, atp = self._trade(u, key, ltp, ltq)
        half = round(scale / 2, places)
        oi = None
        if index in self._fut_oi:
            if key not in u.oi:
                u.oi[key] = self._rng.randint(5_000, 20_000)
            oi = u.oi[key] = max(0, u.oi[key] + self._rng.randint(-40, 50))
        return Tick(
            key=key,
            ts=ts,
            ltp=ltp,
            volume=volume,
            oi=oi,
            bid=round(ltp - half, 2),
            ask=round(ltp + half, 2),
            atp=atp,
            ltq=ltq,
            **self._book(u.lean, 200),
        )

    def _share_tick(self, u: _Underlying, key: str, ts: int, step: float) -> Tick:
        """A share's trade: the walk's price on the share's step, five levels either side of
        it, and the day's candle so far."""

        def at(steps: int) -> float:
            return round(round(u.price / step) * step + steps * step, 2)

        ltp = u.last = at(0)
        u.day = _day_with(u.day, ltp)
        ltq = self._rng.randint(1, 200)
        volume, atp = self._trade(u, key, ltp, ltq)
        tilt = 0.5 * math.tanh(u.lean)

        def qty(side: float) -> int:
            return max(1, int(400 * (1 + side * tilt) * self._rng.uniform(0.2, 1.8)))

        book = tuple((at(-i), qty(1), at(i), qty(-1)) for i in range(1, 6))
        bids, asks = sum(b[1] for b in book), sum(b[3] for b in book)
        return Tick(
            key=key,
            ts=ts,
            ltp=ltp,
            volume=volume,
            bid=book[0][0],
            ask=book[0][2],
            close_prev=u.anchor,
            bid_qty=book[0][1],
            ask_qty=book[0][3],
            bid_qty5=bids,
            ask_qty5=asks,
            tbq=bids * 20,
            tsq=asks * 20,
            atp=atp,
            ltq=ltq,
            day_open=u.day[0],
            day_high=u.day[1],
            day_low=u.day[2],
            depth=book,
        )

    def _auction_tick(self, u: _Underlying, key: str, ts: int, step: float, phase: Phase) -> Tick:
        """A share outside continuous trading. While an auction gathers orders, its price walks
        near the last one, which stays, and before the open the volume is what it would trade.
        Then all of that trades at once, and after the close more does at the same price."""
        early = phase.startswith("opening")
        last = u.last or u.anchor
        if phase in ("opening", "opening_limits", "closing", "closing_limits"):
            moved = last * (1 + 0.02 * math.tanh(self._rng.gauss(0, 0.3)))
            price = round(round(moved / step) * step, 2)
            shares = (u.auction[1] if u.auction else 0) + self._rng.randint(100, 2_000)
            u.auction = (price, shares)
            return Tick(
                key=key,
                ts=ts,
                ltp=last,
                volume=shares if early else u.volume.get(key),
                close_prev=u.anchor,
                iep=price,
                ieq=shares,
                ref_price=None if early else last,
            )
        atp = None
        if phase in ("opening_match", "closing_match") and u.auction is not None:
            (last, shares), u.auction = u.auction, None
            u.price = u.last = last
            u.day = _day_with(u.day, last)  # the day opens at the opening auction's price
            _, atp = self._trade(u, key, last, shares)
        elif phase == "post_close":
            _, atp = self._trade(u, key, last, self._rng.randint(1, 200))
        elif key in u.volume:
            atp = round(u.turnover[key] / u.volume[key], 2)
        o, h, low = u.day or (None, None, None)
        return Tick(
            key=key,
            ts=ts,
            ltp=last,
            volume=u.volume.get(key),
            close_prev=u.anchor,
            atp=atp,
            day_open=o,
            day_high=h,
            day_low=low,
        )

    def _book(self, lean: float, depth: int) -> dict[str, Any]:
        """Resting quantities, heavier on the bid when `lean` is positive."""
        tilt = 0.5 * math.tanh(lean)

        def qty(side: float, scale: float) -> int:
            return max(1, int(depth * scale * (1 + side * tilt) * self._rng.uniform(0.7, 1.3)))

        bid5, ask5 = qty(1, 1), qty(-1, 1)
        return {
            "bid_qty": max(1, bid5 // 5),
            "ask_qty": max(1, ask5 // 5),
            "bid_qty5": bid5,
            "ask_qty5": ask5,
            "tbq": qty(1, 20),
            "tsq": qty(-1, 20),
        }

    def _step(self, u: _Underlying) -> float:
        pull = (u.anchor - u.price) * 0.002 if u.drift == 0 else 0.0
        move = pull + u.drift + self._rng.gauss(0, u.vol_per_tick)
        u.lean = 0.9 * u.lean + 0.1 * move / u.vol_per_tick
        return u.price + move

    def _option_price(self, spot: float, strike: float, kind: str, anchor: float) -> float:
        intrinsic = max(0.0, spot - strike) if kind == "CE" else max(0.0, strike - spot)
        dist = abs(spot - strike) / anchor
        time_value = anchor * 0.006 * math.exp(-((dist * 100) ** 2) / 2)
        noise = self._rng.uniform(-0.5, 0.5)
        return round(max(0.05, intrinsic + time_value + noise) * 20) / 20


def _day_with(day: tuple[float, float, float] | None, price: float) -> tuple[float, float, float]:
    """A share's open, high and low once it has traded at this price."""
    o, h, low = day or (price, price, price)
    return o, max(h, price), min(low, price)
