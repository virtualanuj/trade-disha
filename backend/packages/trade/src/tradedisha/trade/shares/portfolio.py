"""The evenings of the shares kept from day to day, written as they end (spec §30.7).

Each trading day that is over gets one row of `share_portfolio_days`, once: what was held at
its close, at the closing price, and the day's money in and out. The first is the first evening
there is something held; nothing is worked out for the days before it. A day the app missed is
written at the next start, from the shares' daily closes. The money of a company event, or of a
correction, that was not known when its evening was written is in the next one.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.store.db import transaction
from tradedisha.trade.shares.lots import KEPT
from tradedisha.trade.shares.performance import PortfolioDay, day_of, held_on

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import ShareBookSpec
    from tradedisha.trade.shares.events import EventDesk
    from tradedisha.trade.shares.lots import Lot
    from tradedisha.trade.shares.store import ShareEvent, ShareStore

log = logging.getLogger(__name__)

AGAIN_MS = 60_000  # an evening that could not be written, or measured, is tried again this often
MEASURED_BACK = 10  # the evenings whose index close is still asked for


@dataclass
class PortfolioDesk:
    """The evenings of one session's share book. `held` is its open lots."""

    store: ShareStore
    spec: ShareBookSpec
    events: EventDesk
    held: Callable[[], Sequence[Lot]]
    _written: date | None = None  # the last evening there is a row for
    _settled: date | None = None  # the last evening with nothing left to do for it
    _tried: int = 0  # when the evenings were last looked at
    # each share's last recorded price of a day, looked up once; None: there is none
    _ticks: dict[tuple[str, date], float | None] = field(default_factory=dict)

    def _over(self, day: date) -> int:
        return self.spec.day.over(day)

    def _last_over(self, now: int) -> date:
        """The last trading day that is over, its last session included."""
        clock, day = self.spec.clock, ms_to_ist(now).date()
        if not clock.is_trading_day(day) or now < self._over(day):
            day = clock.trading_day_before(day)
        return day

    def record(self, now: int) -> bool:
        """Write the evenings that are over and have no row yet, oldest first, and the index's
        close of those that wait for it. Called before the next day's company events are done,
        so an evening is of the shares as they were. What cannot be written yet is tried again
        a minute later. True: a row was written."""
        day = self._last_over(now)
        if self._settled == day or now - self._tried < AGAIN_MS:
            return False
        self._tried = now
        waiting = self._measure()
        if self._written is None:
            last = self.store.last_portfolio_day()
            self._written = date.fromisoformat(last) if last else None
        did = False
        if self._written is None or self._written < day:
            did = self._write(day)
            waiting = waiting or did  # a new row's index close may come later
        if self._written is not None and self._written >= day and not waiting:
            self._settled = day
        return did

    def _write(self, day: date) -> bool:
        if self._written is None and not any(x.product in KEPT for x in self.held()):
            return False  # nothing held yet: the record has not begun
        lots = [*self.store.open_lots(), *self.store.closed_lots()]
        if self._written is None:
            if not held_on(lots, day.isoformat()):
                return False
            due = [day]
        else:
            due = self._days_between(self._written, day)
        did = False
        for d in due:
            events = self._uncounted(d.isoformat())
            row = self._row(lots, d, events, latest=d == day)
            if row is None:
                break
            with transaction(self.store.conn):
                self.store.add_portfolio_day(row)
                self.store.count_events(events, row.day)
            self._written, did = d, True
            log.info("paper shares: the evening of %s, worth %.2f", row.day, row.worth)
        return did

    def _days_between(self, after: date, until: date) -> list[date]:
        """The trading days after one, up to another."""
        clock, out = self.spec.clock, []
        d = after + timedelta(days=1)
        while d <= until:
            if clock.is_trading_day(d):
                out.append(d)
            d += timedelta(days=1)
        return out

    def _uncounted(self, iso: str) -> list[ShareEvent]:
        """The events done whose money no evening has, and that of `iso` is to have: those of its
        day or before, and every correction. A correction changed the lots this evening is worked
        out from, though it may have been made on a later day, while the evening waited."""
        return [
            e
            for e in self.store.events(("applied",))
            if e.evening is None and (e.kind == "HAND" or e.ex_day <= iso)
        ]

    def _row(
        self, lots: list[Lot], day: date, events: Sequence[ShareEvent], *, latest: bool
    ) -> PortfolioDay | None:
        """The evening of `day`; None while a closing price is missing, or a company event of
        that day or before is still to be done on a share held then."""
        iso = day.isoformat()
        for symbol in {x.symbol for x in held_on(lots, iso)}:
            if self.events.expected(symbol, day) or self.events.paused(symbol):
                return None
        done = self.store.events(("applied",))
        # the shares a split or a bonus has changed since: their lots count the new shares
        changed = {e.symbol for e in done if e.kind in ("SPLIT", "BONUS") and e.ex_day > iso}
        return day_of(
            lots,
            iso,
            lambda x: self._close(x, day, latest=latest, changed=x.symbol in changed),
            events=events,
            benchmark=self.spec.benchmark(day),
        )

    def _close(self, x: Lot, day: date, *, latest: bool, changed: bool) -> float | None:
        """A lot's closing price of `day`, in the shares the lot counts. As they were that day:
        the last price while it is still the day's, else the day's last recorded tick, else the
        daily close. Changed by a split or a bonus since: the daily close alone, which the
        broker restates; and while such an event is due and not done, the daily close may be
        restated before the lot is, so it waits."""
        if changed:
            return self.spec.close(x.key, day)
        if latest:
            q = self.spec.quote(x.key)
            if q is not None and ms_to_ist(q.ts).date() == day:
                return q.ltp
        if (x.key, day) not in self._ticks:
            tick = self.spec.last_recorded(x.key, self._over(day))
            of_day = tick is not None and ms_to_ist(tick.ts).date() == day
            self._ticks[(x.key, day)] = tick.ltp if tick is not None and of_day else None
        price = self._ticks[(x.key, day)]
        if price is not None or self.events.expected(x.symbol, self.spec.clock.today()):
            return price
        return self.spec.close(x.key, day)

    def _measure(self) -> bool:
        """Give the last evenings written before the index's close was known that close. True:
        some still wait for it."""
        if not self.spec.benchmark_name:
            return False
        waiting = False
        for iso in self.store.unmeasured_days()[-MEASURED_BACK:]:
            close = self.spec.benchmark(date.fromisoformat(iso))
            if close is None:
                waiting = True
            else:
                self.store.set_benchmark(iso, close)
        return waiting
