"""Bullion: the MCX gold and silver futures and their minis, each a market of its own.
Spec §6.6, §9a.

The tracker keeps the latest tick per contract, the day's range, the near contracts'
1-minute candles in their own builder (the shared one drives the index bias engine) and,
for the bullion bias, one open-interest and order-book reading per minute (Milestone E13).
GOLD, GOLDM, SILVER and SILVERM are all markets: each has its candles, book, bias and
signals (E29). Their ticks go to `bullion_ticks`, never to `ticks`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields, replace
from datetime import date
from pathlib import Path

import httpx

from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick
from tradedisha.feed.upstox import FullQuote, fetch_quotes
from tradedisha.indicators.futures import MinuteBook
from tradedisha.instruments.models import Instrument
from tradedisha.instruments.resolve import resolve_commodity_months
from tradedisha.instruments.upstox_master import load_mcx_master
from tradedisha.market.backfill import fetch_52w_range, fetch_intraday_candles
from tradedisha.market.candles import MINUTE_MS, Candle, CandleBuilder

log = logging.getLogger(__name__)

METALS: tuple[str, ...] = ("GOLD", "SILVER")
# Each metal's mini (E28): the same quote in smaller lots, a market of its own (E29).
MINIS: dict[str, str] = {"GOLD": "GOLDM", "SILVER": "SILVERM"}
CONTRACTS: tuple[str, ...] = (*METALS, *MINIS.values())  # what the MCX file is read for
# the markets in tab order: each metal, then its mini
MARKETS: tuple[str, ...] = ("GOLD", "GOLDM", "SILVER", "SILVERM")
_FAMILY: dict[str, str] = {**{m: m for m in METALS}, **{v: k for k, v in MINIS.items()}}


def family(name: str) -> str:
    """The metal a contract is of: GOLDM is GOLD's. Its margin rate, peer and ratio follow."""
    return _FAMILY.get(name, name)


GOLD_PER_KG = 100  # GOLD is quoted per 10 g, SILVER per kg
CANDLE_HISTORY = 900  # minutes: MCX runs 09:00 to 23:30


@dataclass(frozen=True)
class BullionContract:
    """One metal's near and next futures, with what is fetched once at start."""

    metal: str
    near: Instrument
    next: Instrument | None
    quote: FullQuote | None = None  # near contract, at start
    range_high: float | None = None  # the contract's high over the last year, to yesterday
    range_low: float | None = None


@dataclass(frozen=True)
class MetalSnapshot:
    """One market's card on its MCX tab: the near future's latest tick, or the start-of-day
    quote before the first one, with the next month's price for the calendar spread.
    `metal` is the market's name, so a mini's is GOLDM or SILVERM."""

    metal: str
    trading_symbol: str
    expiry: date | None
    lot_size: int
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
    range_pos: float | None  # 0 at the day's low, 1 at the high
    atp: float | None
    volume: int | None
    oi: int | None
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    spread: float | None  # ask minus bid
    tbq: int | None
    tsq: int | None
    buy_sell_ratio: float | None  # total buy over total sell quantity
    range_high: float | None
    range_low: float | None
    lower_circuit: float | None
    upper_circuit: float | None
    next_symbol: str | None
    next_expiry: date | None
    next_ltp: float | None
    calendar_spread: float | None  # next minus near
    calendar_spread_pct: float | None
    updated_ts: int | None
    point_value: int = 0  # rupees per point per lot (the file's qty multiplier)


@dataclass(frozen=True)
class BullionSnapshot:
    metals: list[MetalSnapshot]
    ratio: float | None  # gold per kg over silver per kg


# -- pure maths -------------------------------------------------------------------


def pct(value: float | None, base: float | None) -> float | None:
    if value is None or not base:
        return None
    return round((value - base) / base * 100, 2)


def diff(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(a - b, 2)


def day_position(ltp: float | None, day: tuple[float, float, float]) -> float | None:
    """Where `ltp` sits in the day's (open, high, low): 0 at the low, 1 at the high."""
    _, d_high, d_low = day
    span = d_high - d_low if d_high and d_low else 0
    return round((ltp - d_low) / span, 3) if ltp is not None and span > 0 else None


def year_range(
    high: float | None, low: float | None, day: tuple[float, float, float]
) -> tuple[float | None, float | None]:
    """A range to yesterday, widened by today's (open, high, low)."""
    _, d_high, d_low = day
    hi = max(high, d_high) if high else None
    lo = min(low, d_low) if low and d_low else low
    return hi, lo


def widen_day(day: tuple[float, float, float], t: Tick) -> tuple[float, float, float]:
    """The day's (open, high, low) after `t`: the feed's day candle, else widened by price."""
    o, h, low = day
    return (
        t.day_open or o or t.ltp,
        t.day_high or max(h, t.ltp),
        t.day_low or (min(low, t.ltp) if low else t.ltp),
    )


def merge_tick(old: Tick | None, new: Tick) -> Tick:
    """`new` with every field it leaves as None ("unchanged") carried over from `old`."""
    if old is None:
        return new
    carried = {f.name: getattr(old, f.name) for f in fields(Tick) if getattr(new, f.name) is None}
    return replace(new, **carried)


def metal_snapshot(
    c: BullionContract, near: Tick | None, next_: Tick | None, day: tuple[float, float, float]
) -> MetalSnapshot:
    """One metal's view; `day` is (open, high, low) as tracked so far."""
    q = c.quote
    ltp = near.ltp if near else (q.ltp if q else None)
    prev = (near.close_prev if near else None) or (q.prev_close if q else None)
    d_open, d_high, d_low = day
    pos = day_position(ltp, day)
    tbq, tsq = (near.tbq, near.tsq) if near else (None, None)
    hi, lo = year_range(c.range_high, c.range_low, day)
    next_ltp = next_.ltp if next_ else None
    return MetalSnapshot(
        metal=c.metal,
        trading_symbol=c.near.trading_symbol,
        expiry=c.near.expiry,
        lot_size=c.near.lot_size,
        ltp=ltp,
        prev_close=prev,
        change=diff(ltp, prev),
        change_pct=pct(ltp, prev),
        day_open=d_open or None,
        day_high=d_high or None,
        day_low=d_low or None,
        range_pos=pos,
        atp=near.atp if near else None,
        volume=near.volume if near else None,
        oi=near.oi if near else None,
        bid=near.bid if near else None,
        ask=near.ask if near else None,
        bid_qty=near.bid_qty if near else None,
        ask_qty=near.ask_qty if near else None,
        spread=diff(near.ask, near.bid) if near else None,
        tbq=tbq,
        tsq=tsq,
        buy_sell_ratio=round(tbq / tsq, 2) if tbq and tsq else None,
        range_high=hi,
        range_low=lo,
        lower_circuit=q.lower_circuit if q else None,
        upper_circuit=q.upper_circuit if q else None,
        next_symbol=c.next.trading_symbol if c.next else None,
        next_expiry=c.next.expiry if c.next else None,
        next_ltp=next_ltp,
        calendar_spread=diff(next_ltp, ltp),
        calendar_spread_pct=pct(next_ltp, ltp),
        updated_ts=near.ts if near else None,
        point_value=round(c.near.qty_multiplier),
    )


def gold_silver_ratio(gold: float | None, silver: float | None) -> float | None:
    """How many kilograms of silver one kilogram of gold buys."""
    if not gold or not silver:
        return None
    return round(gold * GOLD_PER_KG / silver, 2)


# -- live state -------------------------------------------------------------------


def _recent_run(ticks: list[Tick], before_ms: int, max_gap_ms: int) -> list[Tick]:
    """The ticks since the last silence longer than `max_gap_ms`, if they run to within
    `max_gap_ms` of `before_ms`; otherwise none (E49)."""
    if not ticks or before_ms - ticks[-1].ts > max_gap_ms:
        return []
    i = len(ticks) - 1
    while i > 0 and ticks[i].ts - ticks[i - 1].ts <= max_gap_ms:
        i -= 1
    return ticks[i:]


class BullionTracker:
    """Latest tick per bullion contract, the day's range, and the near contracts' candles."""

    def __init__(
        self,
        contracts: dict[str, BullionContract],
        on_candle: Callable[[str, Candle], None] | None = None,
    ) -> None:
        """`on_candle` gets (market, candle) at each near contract's 1-minute close. The
        day's range starts from the start-of-day quote, so a start mid-session has the
        morning's open, high and low."""
        self.contracts = contracts
        self.candles = CandleBuilder(max_history=CANDLE_HISTORY)
        self._latest: dict[str, Tick] = {}
        self._day: dict[str, tuple[float, float, float]] = {}
        # near key -> minute -> the contract as it stood at the end of that minute
        self._book: dict[str, dict[int, MinuteBook]] = {}
        self._metal_of_near = {c.near.instrument_key: m for m, c in contracts.items()}
        keys = set(self._metal_of_near)
        keys.update(c.next.instrument_key for c in contracts.values() if c.next)
        self.keys: frozenset[str] = frozenset(keys)
        # Liveness, judged by FeedSession against MCX hours; display only.
        self.last_tick_ts: int | None = None
        self.gap_since: int | None = None  # start of an MCX outage in progress
        self.was_live = False
        for c in contracts.values():
            q = c.quote
            if q is not None:
                self._day[c.metal] = (q.day_open or 0.0, q.day_high or 0.0, q.day_low or 0.0)
        if on_candle is not None:
            self.candles.on_close(lambda cd: on_candle(self._metal_of_near[cd.key], cd))

    def near_key(self, metal: str) -> str:
        return self.contracts[metal].near.instrument_key

    def instrument(self, name: str, contract: str | None = None) -> Instrument | None:
        """A market's tradable near future. `contract`, when given, must be the market
        itself: a mini is its own market (E29)."""
        c = self.contracts.get(name)
        if c is None or (contract is not None and contract != name):
            return None
        return c.near

    def metal_of(self, key: str) -> str | None:
        """The metal whose near contract this is; None for a next-month or other key."""
        return self._metal_of_near.get(key)

    def ltp(self, metal: str) -> Tick | None:
        """The near contract's latest tick."""
        return self._latest.get(self.near_key(metal))

    def on_tick(self, st: StampedTick) -> None:
        """Any other key is ignored. Both months keep their latest tick; only the near
        contract widens the day's range, records the minute's book and builds candles."""
        t = st.tick
        if t.key not in self.keys:
            return
        if self.last_tick_ts is None or t.ts > self.last_tick_ts:
            self.last_tick_ts = t.ts
        self._latest[t.key] = merge_tick(self._latest.get(t.key), t)
        metal = self._metal_of_near.get(t.key)
        if metal is None:
            return  # a next-month contract: price only
        self._day[metal] = widen_day(self._day.get(metal, (0.0, 0.0, 0.0)), t)
        self._record_book(self._latest[t.key])
        self.candles.apply(t)

    def _record_book(self, t: Tick) -> None:
        """The latest reading of the minute replaces earlier ones; a late tick is ignored."""
        minutes = self._book.setdefault(t.key, {})
        minute = t.ts - t.ts % MINUTE_MS
        if minutes and minute < next(reversed(minutes)):
            return
        minutes[minute] = MinuteBook(minute, t.ltp, t.oi, t.tbq, t.tsq, t.bid_qty5, t.ask_qty5)
        while len(minutes) > CANDLE_HISTORY:
            del minutes[next(iter(minutes))]

    def restore(
        self, ticks: Iterable[Tick], *, before_ms: int, max_gap_ms: int | None = None
    ) -> int:
        """Today's recorded ticks before `before_ms` (the minute in progress at a restart),
        in time order: the near contracts' per-minute book as live built it, and the buy and
        sell volume of the backfilled minutes they traded in (E49). Only the book and the
        split are taken: the candles stay Upstox's, and the live state starts afresh.

        With `max_gap_ms`, each contract's recording counts only if it runs up to the
        restart: its last tick no more than that before `before_ms`, and only the unbroken
        stretch since its last silence longer than that, so a vote never reads readings from
        before a gap as if they were recent. Returns the number of book minutes rebuilt."""
        runs: dict[str, list[Tick]] = {k: [] for k in self._metal_of_near}
        for t in ticks:
            if t.ts < before_ms and t.key in runs:
                runs[t.key].append(t)
        sides = CandleBuilder(max_history=CANDLE_HISTORY)
        for recorded in runs.values():
            run = recorded if max_gap_ms is None else _recent_run(recorded, before_ms, max_gap_ms)
            latest: Tick | None = None
            for t in run:
                latest = merge_tick(latest, t)
                self._record_book(latest)
                sides.apply(t)
        sides.flush_stale(before_ms, grace_ms=0)
        for key in self._metal_of_near:
            split: dict[int, tuple[int, int]] = {}
            for c in sides.closed(key):
                if not c.synthetic and c.buy_volume is not None and c.sell_volume is not None:
                    split[c.minute_ts] = (c.buy_volume, c.sell_volume)
            self.candles.set_sides(key, split)
        return sum(len(self._book.get(k, {})) for k in self._metal_of_near)

    def minute_book(self, metal: str, upto_minute_ts: int) -> list[MinuteBook]:
        """The near contract's per-minute readings up to and including `upto_minute_ts`."""
        minutes = self._book.get(self.near_key(metal), {})
        return [b for m, b in minutes.items() if m <= upto_minute_ts]

    def seed(self, metal: str, candles: list[Candle]) -> None:
        self.candles.seed(self.contracts[metal].near.instrument_key, candles)

    def closed_candles(self, metal: str) -> list[Candle]:
        c = self.contracts.get(metal)
        return self.candles.closed(c.near.instrument_key) if c else []

    def _contract_snapshot(self, c: BullionContract) -> MetalSnapshot:
        nxt = self._latest.get(c.next.instrument_key) if c.next else None
        day = self._day.get(c.metal, (0.0, 0.0, 0.0))
        return metal_snapshot(c, self._latest.get(c.near.instrument_key), nxt, day)

    def snapshot(self) -> BullionSnapshot:
        metals = [self._contract_snapshot(c) for c in self.contracts.values()]
        by = {s.metal: s.ltp for s in metals}
        return BullionSnapshot(metals, gold_silver_ratio(by.get("GOLD"), by.get("SILVER")))


# -- start ------------------------------------------------------------------------


async def load_contracts(
    data_dir: Path, today: date, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, BullionContract]:
    """Metal -> near and next futures. Never raises: the NSE feed must start without it."""
    try:
        master = await load_mcx_master(data_dir, today, CONTRACTS, transport=transport)
    except Exception as exc:
        log.warning("MCX instrument file unavailable, no bullion: %s", type(exc).__name__)
        return {}
    return contracts_from(master, today)


def contracts_from(master: list[Instrument], today: date) -> dict[str, BullionContract]:
    """Market -> its near and next futures, in tab order (GOLD, GOLDM, SILVER, SILVERM).
    A contract with no future after today is left out, and so is a mini whose metal is."""
    out: dict[str, BullionContract] = {}
    for name in MARKETS:
        if name in MINIS.values() and family(name) not in out:
            continue
        months = resolve_commodity_months(master, name, today)
        if months is None:
            log.warning("no MCX %s future after %s", name, today)
            continue
        out[name] = BullionContract(name, months[0], months[1])
    return out


async def enrich(
    client: httpx.AsyncClient, token: str, contracts: dict[str, BullionContract], today: date
) -> dict[str, BullionContract]:
    """Add the start-of-day quote and the one-year range to each contract; each fails soft."""
    try:
        keys = [c.near.instrument_key for c in contracts.values()]
        quotes = await fetch_quotes(client, token, keys)
    except Exception as exc:
        log.warning("bullion quote failed: %s", type(exc).__name__)
        quotes = {}

    async def one(c: BullionContract) -> BullionContract:
        """The contract with its quote and its year range over traded days only (untraded
        days carry placeholder prices, see `parse_range`); a failed range stays None."""
        rng: tuple[float, float] | None = None
        try:
            rng = await fetch_52w_range(
                client, token, c.near.instrument_key, today, traded_only=True
            )
        except Exception as exc:
            log.warning("bullion range failed for %s: %s", c.metal, type(exc).__name__)
        return replace(
            c,
            quote=quotes.get(c.near.instrument_key),
            range_high=rng[0] if rng else None,
            range_low=rng[1] if rng else None,
        )

    return {m: await one(c) for m, c in contracts.items()}


async def backfill(
    client: httpx.AsyncClient, token: str, tracker: BullionTracker, now_ms: int
) -> None:
    """Today's closed 1-minute candles of each near contract, so the chart starts full."""
    this_minute = now_ms - now_ms % MINUTE_MS
    for m, c in tracker.contracts.items():
        try:
            got = await fetch_intraday_candles(
                client, token, c.near.instrument_key, before_ms=this_minute
            )
        except Exception as exc:
            log.warning("bullion candle backfill failed for %s: %s", m, type(exc).__name__)
            continue
        tracker.seed(m, got)
