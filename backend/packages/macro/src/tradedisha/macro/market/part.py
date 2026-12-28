"""Macro's market part: the currency, crude, gold and silver tracker in the session (§16.1).

Loaded on the live feed, on the synthetic feed with `synthetic_mcx`, and in a replay that
plays the side markets (`Session.replays_side_markets`); every step fails soft. NSE and
bullion read the macro group's series through `view` and `info`, never the tracker itself.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from tradedisha.core.clock import MarketClock, load_calendar, ms_to_ist
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import EXCHANGE_FEED, Role
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.core.market.days import MCX, MarketDays
from tradedisha.core.modules import GapBuilder, MarketPart
from tradedisha.core.store.ticks import TickTable
from tradedisha.macro.config import MacroSettings
from tradedisha.macro.indicators.votes import MacroSeries
from tradedisha.macro.instruments import synthetic_master as macro_synthetic
from tradedisha.macro.market import tracker as macro_mod
from tradedisha.macro.market.tracker import MacroTracker, build_info, build_view

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session

log = logging.getLogger(__name__)

GROUP_MACRO = "Macro"  # the Live Feeds drawer's group


def mcx_clock(settings: MacroSettings, clock: MarketClock, days: MarketDays) -> MarketClock:
    """MCX hours and holidays on `clock`'s time source, so a replay drives both."""
    return clock.with_hours(
        market_open=settings.mcx_open,
        market_close=settings.mcx_close,
        calendar=days.source(MCX, settings.mcx_holidays_file),
    )


def mcx_clock_on(
    settings: MacroSettings, source: Callable[[], datetime] | None, days: MarketDays
) -> MarketClock:
    """MCX's clock on a time source, for an app whose first market trades on MCX."""
    return MarketClock(
        market_open=settings.mcx_open,
        market_close=settings.mcx_close,
        pre_open_start=settings.mcx_open,  # no pre-open window
        calendar=days.source(MCX, settings.mcx_holidays_file),
        source=source,
    )


class MacroMarket(MarketPart):
    """The other markets both biases read: USD/INR, crude, and the near gold and silver futures.
    It has no signals and no tab of its own."""

    name = "macro"
    owners = ("macro",)
    table: TickTable | None = "bullion_ticks"

    @property
    def settings(self) -> MacroSettings:
        return settings_as(self.session.settings, MacroSettings)

    def __init__(self, session: Session) -> None:
        self.session = session
        self.tracker: MacroTracker | None = None
        self.mcx_clock = mcx_clock(self.settings, session.clock, session.market_days)

    @classmethod
    def of(cls, session: Session) -> MacroMarket | None:
        part = session.market(cls.name)
        return part if isinstance(part, MacroMarket) else None

    @functools.cached_property
    def currency_clock(self) -> MarketClock:
        """USD/INR's hours, 09:00 to 17:00 on NSE's trading days: the synthetic currency
        walk keeps them when hours are enforced."""
        return self.session.clock.with_hours(
            market_open=time(9, 0),
            market_close=time(17, 0),
            calendar=load_calendar(self.settings.currency_holidays_file),
        )

    # -- start ------------------------------------------------------------------------

    async def load(self, today: date) -> None:
        s = self.settings
        tracker: MacroTracker | None = None
        if s.feed_provider == "upstox":
            tracker = await self._load_live(today)
        elif self.session.replays_side_markets():
            tracker = await self._load_recorded(self.session.recorded_day())
        elif s.feed_provider == "synthetic" and s.synthetic_mcx:
            tracker = MacroTracker(macro_synthetic.synthetic_contracts(today))
        if tracker is not None:
            self.attach(tracker)

    async def _load_live(self, today: date) -> MacroTracker | None:
        """Currency, crude, gold and silver contracts and today's candles; every step fails
        soft."""
        rest = self.session.rest()
        if rest is None:
            return None
        contracts = await macro_mod.load_macro_contracts(rest, today)
        if not contracts:
            return None
        tracker = MacroTracker(contracts)
        try:
            await macro_mod.backfill(rest, tracker, self.session.clock.now_ms())
        except Exception as exc:
            log.warning("macro backfill failed: %s", type(exc).__name__)
        return tracker

    async def _load_recorded(self, day: date) -> MacroTracker | None:
        files = self.session.files()
        if files is None:
            return None
        contracts = await macro_mod.recorded_macro_contracts(files, day)
        return MacroTracker(contracts) if contracts else None

    def attach(self, tracker: MacroTracker) -> None:
        self.tracker = tracker
        self.session.tick_bus.subscribe(tracker.on_tick)

    def undo(self) -> None:
        self.tracker = None

    # -- keys and ticks ---------------------------------------------------------------

    @property
    def keys(self) -> frozenset[str]:
        return self.tracker.keys if self.tracker is not None else frozenset()

    def starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        return [("macro", EXCHANGE_FEED, sorted(self.keys))]

    def side_key(self, key: str) -> bool:
        return key in self.keys

    def uses_side_ticks(self) -> bool:
        return self.tracker is not None

    def universes(self, walked: set[str]) -> list[SyntheticUniverse]:
        """One walk per contract, but none for a key another market walks already (the
        gold and silver near futures when bullion is loaded). With hours enforced, each is
        quiet outside its market's hours."""
        if self.tracker is None:
            return []
        enforce = self.session.enforce_hours
        out = macro_synthetic.universes(
            self.tracker.contracts,
            skip=walked,
            mcx_open=self.mcx_clock.in_session if enforce else None,
            currency_open=self.currency_clock.in_session if enforce else None,
        )
        walked.update(self.keys)
        return out

    # -- housekeeping -----------------------------------------------------------------

    def close_minutes(self, now_ms: int) -> None:
        if self.tracker is not None:
            self.tracker.candles.flush_stale(now_ms)

    def gap_builders(self, gap_market: str) -> list[GapBuilder]:
        """Currency and crude share the socket with both markets, so either gap repairs
        them."""
        if self.tracker is None:
            return []
        return [("macro", self.tracker.candles, sorted(self.tracker.keys), False)]

    # -- the macro group (spec §16.1, §16.2) --------------------------------------------

    def info(self, minute_ts: int) -> dict[str, EvidenceInfo]:
        """Where each macro series comes from and the minutes it holds, for the evidence
        ."""
        return build_info(
            self.tracker, upto_minute_ts=minute_ts, mcx_hours=self.mcx_clock.hours_text()
        )

    def view(self, minute_ts: int, max_age_seconds: int) -> dict[str, MacroSeries]:
        """The macro series to `minute_ts`; one is fresh only if its last tick is within
        `max_age_seconds` (the reading market's `macro.max_age_seconds`) of market time
        now."""
        return build_view(
            self.tracker,
            upto_minute_ts=minute_ts,
            now_ms=self.session.clock.now_ms(),
            max_age_ms=max_age_seconds * 1000,
        )

    def usdinr(self) -> tuple[float, int] | None:
        """USD/INR's latest rate and when it was traded, epoch ms. Upstox sends the day's
        last rate again after the close, stamped with the time it sent it, so a rate that
        came outside the currency market's hours is dated its last close."""
        last = self.tracker.last_price("usdinr") if self.tracker is not None else None
        if last is None or not self.session.enforce_hours:
            return last
        rate, ts = last
        clock = self.currency_clock
        if clock.in_session(ts):
            return last
        day = ms_to_ist(ts).date()
        if not clock.is_trading_day(day) or ts < clock.session_bounds(day)[0]:
            day = clock.trading_day_before(day)
        return rate, clock.session_bounds(day)[1]

    # -- the Live Feeds drawer --------------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        if self.tracker is None:
            return {}
        return {i.instrument_key: i.trading_symbol for i in self.tracker.contracts.values()}

    def instrument_groups(self) -> dict[str, str]:
        return dict.fromkeys(self.keys, GROUP_MACRO)

    def group_names(self) -> list[str]:
        return [GROUP_MACRO]
