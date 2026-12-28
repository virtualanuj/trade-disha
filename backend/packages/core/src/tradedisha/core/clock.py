"""The single source of time and market status for the backend.

No other module reads the system clock directly. In live and synthetic modes the clock
follows the wall clock; in replay mode it is driven by replayed tick timestamps so a
session replayed in the evening still sees 09:15 to 15:30.
"""

from __future__ import annotations

import time as _time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

MarketStatus = Literal["pre_open", "live", "closed", "holiday"]


def epoch_ms_now() -> int:
    """Wall-clock epoch milliseconds. Used only for latency stamping."""
    return _time.time_ns() // 1_000_000


def ms_to_ist(ms: int) -> datetime:
    """Convert epoch milliseconds to an aware IST datetime."""
    return datetime.fromtimestamp(ms / 1000, tz=UTC).astimezone(IST)


def ist_to_ms(dt: datetime) -> int:
    """Convert an aware datetime to epoch milliseconds."""
    return int(dt.timestamp() * 1000)


@dataclass(frozen=True)
class MarketCalendar:
    """Where an exchange's days differ from its usual ones: shut all day, or trading from or
    to another time (an evening alone, a morning alone). A weekend day with a time of its own
    is a special session, such as Diwali's."""

    holidays: frozenset[date] = frozenset()
    opens: Mapping[date, time] = field(default_factory=dict)
    closes: Mapping[date, time] = field(default_factory=dict)
    # days the banks are shut and the exchange is not: it trades, and nothing settles
    banks_shut: frozenset[date] = frozenset()


def load_calendar(path: Path) -> MarketCalendar:
    """Parse the lines of a holiday file: `YYYY-MM-DD` (shut all day), `YYYY-MM-DD HH:MM`
    (opens then) or `YYYY-MM-DD HH:MM-HH:MM` (trades between them); '#' starts a comment."""
    if not path.exists():
        return MarketCalendar()
    shut: set[date] = set()
    opens: dict[date, time] = {}
    closes: dict[date, time] = {}
    for raw in path.read_text().splitlines():
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        day = date.fromisoformat(parts[0])
        if len(parts) == 1:
            shut.add(day)
            continue
        start, _, end = parts[1].partition("-")
        opens[day] = time.fromisoformat(start)
        if end:
            closes[day] = time.fromisoformat(end)
    return MarketCalendar(frozenset(shut), opens, closes)


_USUAL = MarketCalendar()
_MORNING = time(9, 0)


def _always(calendar: MarketCalendar) -> Callable[[], MarketCalendar]:
    return lambda: calendar


@dataclass(frozen=True, slots=True)
class _DayHours:
    """One IST day's hours on one calendar, in epoch ms: what `status` and `in_session` read."""

    calendar: MarketCalendar
    midnight: int
    next_day: int
    trading: bool
    pre_open: int | None  # None: the day has no pre-open
    start: int
    end: int


class MarketClock:
    """Answers "what time is it" and "what is the market doing" from one time source."""

    def __init__(
        self,
        *,
        market_open: time,
        market_close: time,
        pre_open_start: time,
        calendar: MarketCalendar | Callable[[], MarketCalendar] = _USUAL,
        source: Callable[[], datetime] | None = None,
    ) -> None:
        """Times are IST; `source` defaults to the wall clock (replay passes a DrivenClock).
        A `calendar` that is a function is read each time, so a new list counts at once."""
        self._open = market_open
        self._close = market_close
        self._pre_open = pre_open_start
        self._calendar: Callable[[], MarketCalendar] = (
            _always(calendar) if isinstance(calendar, MarketCalendar) else calendar
        )
        self._source = source or (lambda: datetime.now(tz=IST))
        self._hours: _DayHours | None = None  # the last day asked about, as `_day` left it

    def _day(self, ts_ms: int) -> _DayHours:
        """The hours of the IST day `ts_ms` falls on. Every tick asks whether its market is
        open, so the day last asked about is kept: until the moment is another day's, or the
        calendar another list (a save counts at once)."""
        kept, cal = self._hours, self._calendar()
        if kept is not None and kept.calendar is cal and kept.midnight <= ts_ms < kept.next_day:
            return kept
        day = ms_to_ist(ts_ms).date()
        midnight = ist_to_ms(datetime.combine(day, time(0, 0), tzinfo=IST))
        start, end = self.session_bounds(day)
        self._hours = _DayHours(
            calendar=cal,
            midnight=midnight,
            next_day=midnight + 86_400_000,
            trading=self.is_trading_day(day),
            pre_open=self.pre_open_ms(day),
            start=start,
            end=end,
        )
        return self._hours

    def with_hours(
        self,
        *,
        market_open: time,
        market_close: time,
        calendar: MarketCalendar | Callable[[], MarketCalendar],
        pre_open_start: time | None = None,
    ) -> MarketClock:
        """Another exchange's hours on the same time source (so replay drives both). Without a
        `pre_open_start` it has no pre-open."""
        return MarketClock(
            market_open=market_open,
            market_close=market_close,
            pre_open_start=pre_open_start or market_open,
            calendar=calendar,
            source=self._source,
        )

    def now(self) -> datetime:
        """Current time as an aware IST datetime."""
        return self._source().astimezone(IST)

    def now_ms(self) -> int:
        return ist_to_ms(self.now())

    def today(self) -> date:
        return self.now().date()

    def is_trading_day(self, day: date | None = None) -> bool:
        d = day or self.today()
        cal = self._calendar()
        if d in cal.holidays:
            return False
        return d.weekday() < 5 or d in cal.opens or d in cal.closes

    def next_trading_day(self, after: date) -> date:
        """The first day after `after` that the market opens on."""
        day = after + timedelta(days=1)
        while not self.is_trading_day(day):
            day += timedelta(days=1)
        return day

    def settlement_day(self, after: date) -> date:
        """The first day after `after` on which shares and money change hands: a weekday the
        exchange keeps its usual morning on, with the banks open. A holiday evening's special
        session settles nothing."""
        day = after + timedelta(days=1)
        cal = self._calendar()
        while (
            day.weekday() > 4
            or day in cal.banks_shut
            or not self.is_trading_day(day)
            or cal.opens.get(day, _MORNING) >= time(12, 0)
        ):
            day += timedelta(days=1)
        return day

    def trading_day_before(self, day: date) -> date:
        """The last day before `day` that the market opened on."""
        day -= timedelta(days=1)
        while not self.is_trading_day(day):
            day -= timedelta(days=1)
        return day

    def open_time(self, day: date | None = None) -> time:
        """When the session opens on a day: the usual time, or that day's own."""
        return self._calendar().opens.get(day or self.today(), self._open)

    def other_close(self, day: date) -> time | None:
        """When the session ends on a day it ends at another time than usual; else None."""
        close = self._calendar().closes.get(day)
        return None if close == self._close else close

    def status(self) -> MarketStatus:
        """The market's state now; a weekend with no special session counts as "holiday"."""
        now = self.now_ms()
        day = self._day(now)
        if not day.trading:
            return "holiday"
        if day.pre_open is not None and day.pre_open <= now < day.start:
            return "pre_open"
        if day.start <= now < day.end:
            return "live"
        return "closed"

    def _has_pre_open(self, day: date) -> bool:
        """A late-open day has none: it reads "closed" until the late open."""
        return self._pre_open < self.open_time(day) == self._open

    def pre_open_ms(self, day: date) -> int | None:
        """When a day's pre-open starts, epoch ms; None where it has none."""
        if not self._has_pre_open(day):
            return None
        return ist_to_ms(datetime.combine(day, self._pre_open, tzinfo=IST))

    @property
    def close_time(self) -> time:
        """When the session usually ends (`other_close`: on a day that differs)."""
        return self._close

    def hours_text(self, day: date | None = None) -> str:
        """The day's session as shown with the evidence, e.g. "09:15 to 15:30 IST"."""
        d = day or self.today()
        return f"{self.open_time(d):%H:%M} to {self.other_close(d) or self._close:%H:%M} IST"

    def session_bounds(self, day: date | None = None) -> tuple[int, int]:
        """Epoch-ms start and end of the trading session on a day."""
        d = day or self.today()
        start = datetime.combine(d, self.open_time(d), tzinfo=IST)
        end = datetime.combine(d, self.other_close(d) or self._close, tzinfo=IST)
        return ist_to_ms(start), ist_to_ms(end)

    def in_session(self, ts_ms: int) -> bool:
        """Whether a moment falls inside its day's trading session (not the pre-open)."""
        day = self._day(ts_ms)
        return day.trading and day.start <= ts_ms < day.end


class DrivenClock:
    """A time source advanced explicitly, used by the replay provider."""

    def __init__(self, start: datetime) -> None:
        self._now = start.astimezone(IST)

    def __call__(self) -> datetime:
        return self._now

    def set_ms(self, ms: int) -> None:
        self._now = ms_to_ist(ms)

    def advance(self, delta: timedelta) -> None:
        self._now += delta
