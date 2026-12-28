"""Macro data: USD/INR (an NSE currency future), MCX crude, and the MCX gold and silver
near futures. Spec §16.1.

Read by the macro group of the index and bullion bias (spec §16.2). Like bullion these are
side markets: their ticks have their own candle builder and never reach the shared one
(which drives the index bias) or index liveness, and they are recorded with the MCX ticks
in `bullion_ticks` (currency trades to 17:00, MCX to 23:30). Gold and silver are tracked
here too, on the same near future bullion trades (`resolve_commodity_months`), so NIFTY's
gold vote needs no bullion tracker; with bullion loaded, the key is subscribed once.
Loading never stops the index feed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from datetime import date

from tradedisha.core.connections.sources import CandleSource, InstrumentSource, futures
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.instruments.months import resolve_commodity_months
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder
from tradedisha.macro.indicators.votes import MacroSeries

log = logging.getLogger(__name__)

# macro name -> Upstox underlying symbol
CURRENCIES: dict[str, str] = {"usdinr": "USDINR"}
COMMODITIES: dict[str, str] = {"crude": "CRUDEOIL", "gold": "GOLD", "silver": "SILVER"}
NAMES = ("usdinr", "crude", "gold", "silver")  # the view's names, in evidence order
CANDLE_HISTORY = 900  # minutes: MCX runs 09:00 to 23:30


class MacroTracker:
    """Latest tick time and 1-minute candles of each macro contract (near month)."""

    def __init__(self, contracts: dict[str, Instrument]) -> None:
        self.contracts = contracts
        self.candles = CandleBuilder(max_history=CANDLE_HISTORY)
        self._name_of = {c.instrument_key: n for n, c in contracts.items()}
        self.keys: frozenset[str] = frozenset(self._name_of)
        self._last_ts: dict[str, int] = {}

    def on_tick(self, st: StampedTick) -> None:
        """Any other key is ignored. The latest tick time per contract, never moved back by
        a late tick, is what `build_view` judges freshness by."""
        t = st.tick
        name = self._name_of.get(t.key)
        if name is None:
            return
        if t.ts > self._last_ts.get(name, 0):
            self._last_ts[name] = t.ts
        self.candles.apply(t)

    def seed(self, name: str, candles: list[Candle]) -> None:
        self.candles.seed(self.contracts[name].instrument_key, candles)

    def last_tick_ts(self, name: str) -> int | None:
        return self._last_ts.get(name)

    def last_price(self, name: str) -> tuple[float, int] | None:
        """The latest price and when it came, epoch ms: its last tick, or before the first
        one the backfill's last minute."""
        c = self.contracts.get(name)
        if c is None:
            return None
        bar = self.candles.current(c.instrument_key)
        if bar is None:
            closed = self.candles.closed(c.instrument_key)
            if not closed:
                return None
            bar = closed[-1]
        return bar.close, self._last_ts.get(name, bar.minute_ts)

    def minute_closes(self, name: str, upto_minute_ts: int) -> list[tuple[int, float]]:
        c = self.contracts.get(name)
        return [] if c is None else minute_closes(self.candles, c.instrument_key, upto_minute_ts)


def minute_closes(builder: CandleBuilder, key: str, upto_minute_ts: int) -> list[tuple[int, float]]:
    """(minute, close) up to and including `upto_minute_ts`, the forming minute too."""
    out = [(c.minute_ts, c.close) for c in builder.closed(key) if c.minute_ts <= upto_minute_ts]
    forming = builder.current(key)
    if forming is not None and forming.minute_ts <= upto_minute_ts:
        if out and out[-1][0] == forming.minute_ts:
            out[-1] = (forming.minute_ts, forming.close)
        else:
            out.append((forming.minute_ts, forming.close))
    return out


def build_view(
    macro: MacroTracker | None,
    *,
    upto_minute_ts: int,
    now_ms: int,
    max_age_ms: int,
) -> dict[str, MacroSeries]:
    """The evidence each macro indicator reads, as of `upto_minute_ts`.

    Names: usdinr, crude, gold and silver. A name with no price yet is left out.
    """
    view: dict[str, MacroSeries] = {}
    if macro is None:
        return view
    for name in NAMES:
        closes = macro.minute_closes(name, upto_minute_ts)
        if closes:
            last = macro.last_tick_ts(name)
            fresh = last is not None and now_ms - last <= max_age_ms
            view[name] = MacroSeries(tuple(c for _, c in closes), fresh)
    return view


# NSE currency derivatives trade 09:00 to 17:00 (spec §16.1)
CURRENCY_HOURS = "09:00 to 17:00 IST"
UPSTOX = "Upstox market feed"


def series_info(
    source: str, hours: str, closes: list[tuple[int, float]], last_tick_ts: int | None
) -> EvidenceInfo:
    """A macro series' info: the minutes it has, and its latest tick."""
    if not closes:
        return EvidenceInfo(source, hours, last_tick_ts=last_tick_ts)
    return EvidenceInfo(source, hours, closes[0][0], closes[-1][0], last_tick_ts)


def build_info(
    macro: MacroTracker | None, *, upto_minute_ts: int, mcx_hours: str
) -> dict[str, EvidenceInfo]:
    """Where each name of `build_view` comes from, for every contract loaded, with a price
    or not."""
    out: dict[str, EvidenceInfo] = {}
    if macro is None:
        return out
    for name in NAMES:
        c = macro.contracts.get(name)
        if c is not None:
            out[name] = series_info(
                f"{c.trading_symbol} · {UPSTOX}",
                CURRENCY_HOURS if name in CURRENCIES else mcx_hours,
                macro.minute_closes(name, upto_minute_ts),
                macro.last_tick_ts(name),
            )
    return out


# -- start ------------------------------------------------------------------------


def macro_contracts_from(
    currencies: Iterable[Instrument], commodities: Iterable[Instrument], today: date
) -> dict[str, Instrument]:
    """Macro name -> its near-month future; a name without one is left out (logged)."""
    master = [*currencies, *commodities]
    out: dict[str, Instrument] = {}
    for name, symbol in {**CURRENCIES, **COMMODITIES}.items():
        months = resolve_commodity_months(master, symbol, today)
        if months is None:
            log.warning("no %s future after %s: macro %s left out", symbol, today, name)
        else:
            out[name] = months[0]
    return out


async def load_macro_contracts(instruments: InstrumentSource, today: date) -> dict[str, Instrument]:
    """Live: today's contracts, fetching the instrument files if needed. Never raises."""
    currencies: list[Instrument] = []
    commodities: list[Instrument] = []
    try:
        currencies = await instruments.instruments(today, [futures("NCD_FO", CURRENCIES.values())])
    except Exception as exc:
        log.warning("NSE currency futures unavailable: %s", type(exc).__name__)
    try:
        commodities = await instruments.instruments(
            today, [futures("MCX_FO", COMMODITIES.values())]
        )
    except Exception as exc:
        log.warning("MCX crude, gold and silver unavailable: %s", type(exc).__name__)
    return macro_contracts_from(currencies, commodities, today)


async def recorded_macro_contracts(
    instruments: InstrumentSource, day: date
) -> dict[str, Instrument]:
    """Replay: that day's contracts from its kept instrument files; no network."""
    currencies = await asyncio.to_thread(
        instruments.recorded, day, [futures("NCD_FO", CURRENCIES.values())]
    )
    commodities = await asyncio.to_thread(
        instruments.recorded, day, [futures("MCX_FO", COMMODITIES.values())]
    )
    return macro_contracts_from(currencies or [], commodities or [], day)


async def backfill(candles: CandleSource, tracker: MacroTracker, now_ms: int) -> None:
    """Today's closed 1-minute candles of each contract, so the window is full at once."""
    this_minute = now_ms - now_ms % MINUTE_MS

    async def one(name: str, c: Instrument) -> list[Candle] | None:
        try:
            return await candles.intraday(c.instrument_key, before_ms=this_minute)
        except Exception as exc:
            log.warning("macro candle backfill failed for %s: %s", name, type(exc).__name__)
            return None

    # asked for together, taken in the contracts' order
    fetched = await asyncio.gather(*(one(n, c) for n, c in tracker.contracts.items()))
    for name, got in zip(tracker.contracts, fetched, strict=True):
        if got is not None:
            tracker.seed(name, got)
