"""FII and DII figures, fetched once a day for NIFTY's two institution votes. Spec §19.6.

The exchange publishes a day's figures in the evening, so a trading day reads those of the
trading day before. They are asked for from the morning until they come, and kept, so a
replay of the day reads the same rows. Every failure leaves the votes warming; the index
feed never waits on it.
"""

from __future__ import annotations

import logging
from datetime import date
from statistics import fmean

from tradedisha.core.clock import MarketClock, epoch_ms_now, ms_to_ist
from tradedisha.core.connections.sources import InstitutionSource
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.nse.indicators.institutions import InstitutionSnapshot
from tradedisha.nse.store.institutions import InstitutionStore

log = logging.getLogger(__name__)

RETRY_MS = 600_000
USUAL_DAYS = 20  # trading days in the DIIs' usual: about a month
HISTORY_FROM = date(2026, 4, 1)  # the first day Upstox has


class Institutions:
    """The figures a trading day reads: from the store, filled from the broker."""

    def __init__(self, store: InstitutionStore, clock: MarketClock) -> None:
        self._store = store
        self._clock = clock
        self._cache: dict[date, InstitutionSnapshot] = {}
        self._last_try_ms: int | None = None

    def snapshot(self, day: date) -> InstitutionSnapshot:
        """What `day` reads, cached once whole; until then the store is read again, so late
        figures count from the next minute."""
        if day in self._cache:
            return self._cache[day]
        read = self._clock.trading_day_before(day)
        rows = {(r.investor, r.segment): r for r in self._store.day(read)}
        snap = InstitutionSnapshot(
            read,
            rows.get(("FII", "index_futures")),
            rows.get(("FII", "cash")),
            rows.get(("DII", "cash")),
            self._dii_usual(read),
        )
        if snap.whole:
            self._cache[day] = snap
        return snap

    def _dii_usual(self, day: date) -> float | None:
        pcts = [
            pct
            for d in self._store.dii_cash_before(day, USUAL_DAYS)
            if (pct := d.net_pct_of_turnover) is not None
        ]
        return fmean(pcts) if len(pcts) == USUAL_DAYS else None

    def due(self, now_ms: int) -> bool:
        """Before a trading day's close, with figures still missing, not tried lately."""
        if self._last_try_ms is not None and now_ms - self._last_try_ms < RETRY_MS:
            return False
        day = ms_to_ist(now_ms).date()
        if not self._clock.is_trading_day(day) or now_ms >= self._clock.session_bounds(day)[1]:
            return False
        return not self.snapshot(day).whole

    async def fetch(self, source: InstitutionSource) -> list[InstitutionDay]:
        """Fetch and store everything since the last whole day held (all of the history the
        first time), up to the day before today's."""
        now = self._clock.now_ms()
        self._last_try_ms = now
        last = self._clock.trading_day_before(ms_to_ist(now).date())
        first = min(self._store.last_whole_day() or HISTORY_FROM, last)
        days = await source.institution_days(first, last)
        self._store.put(days, epoch_ms_now())
        have = {(d.investor, d.segment) for d in days if d.day == last}
        log.info("FII and DII figures: %d rows, %d of 3 for %s", len(days), len(have), last)
        return days
