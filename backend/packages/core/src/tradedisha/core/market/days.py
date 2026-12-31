"""The exchanges' holidays and special sessions (spec §4.1): the list the exchange feed's
broker publishes, kept in `market_days`, under the home's own holiday files.

The app fetches the list as it runs (`AppState.refresh_market_days`), so nobody types it in
each year. A line in a file wins for its day, to correct the list or to do without it.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

from tradedisha.core.clock import MarketCalendar, load_calendar
from tradedisha.core.store.db import tables, transaction

log = logging.getLogger(__name__)

NSE = "NSE"
MCX = "MCX"
# the days the banks are shut while NSE and MCX trade: no shares or money change hands
BANKS = "BANKS"

_Written = tuple[int, int]  # a file as it was read: when last written, and how long


@dataclass(frozen=True)
class MarketDay:
    """One day an exchange is shut (no times), or trades between other times."""

    exchange: str  # NSE, MCX; BANKS for a day only the banks are shut
    day: date
    opens: time | None
    closes: time | None
    note: str  # "Christmas"


class MarketDays:
    """The fetched days, and each exchange's calendar made of them and its file."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._calendars: dict[tuple[str, str], MarketCalendar] = {}  # by exchange and file
        self._seen: dict[tuple[str, str], _Written | None] = {}  # each file as last looked at

    def save(self, days: Sequence[MarketDay], now_ms: int) -> bool:
        """Keep a fetched list in place of what was kept for its years. True when that
        changed anything; an empty list never does."""
        years = {d.day.year for d in days}
        kept = {d for d in self.read() if d.day.year in years}
        if kept == set(days):
            return False
        with transaction(self._conn):
            self._conn.executemany(
                "DELETE FROM market_days WHERE day LIKE ?", [(f"{y:04d}-%",) for y in years]
            )
            self._conn.executemany(
                "INSERT INTO market_days (exchange, day, opens, closes, note, fetched_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (d.exchange, d.day.isoformat(), _text(d.opens), _text(d.closes), d.note, now_ms)
                    for d in days
                ],
            )
        for key in self._calendars:
            self._make(key)
        return True

    def look_again(self) -> None:
        """Take in the holiday files changed since they were read. Nothing in a file that is
        as it was: the clocks then keep the day they have worked out."""
        for key, seen in list(self._seen.items()):
            if _written(Path(key[1])) != seen:
                self._make(key)

    def read(self) -> list[MarketDay]:
        """Every day kept, oldest first; none in a database from before the table."""
        if "market_days" not in tables(self._conn):
            return []
        rows = self._conn.execute(
            "SELECT exchange, day, opens, closes, note FROM market_days ORDER BY day, exchange"
        )
        return [
            MarketDay(str(ex), date.fromisoformat(day), _time(opens), _time(closes), str(note))
            for ex, day, opens, closes, note in rows
        ]

    def source(self, exchange: str, file: Path) -> Callable[[], MarketCalendar]:
        """The exchange's calendar, for a clock that reads it each time: a save counts at
        once, and a changed `file` from the next `look_again`."""

        key = (exchange, str(file))  # a clock asks at every tick: a path is slow to compare

        def calendar() -> MarketCalendar:
            cal = self._calendars.get(key)
            if cal is None:
                self._seen[key] = _written(file)
                cal = self._calendars[key] = self._merged(exchange, file)
            return cal

        return calendar

    def _make(self, key: tuple[str, str]) -> None:
        """A calendar already handed out, made again. Its file may be half written by now: the
        calendar then stays as it is, as a clock asks for it at every tick."""
        exchange, name = key
        file = Path(name)
        self._seen[key] = _written(file)
        try:
            self._calendars[key] = self._merged(exchange, file)
        except (OSError, ValueError) as exc:
            log.error("%s not read, so %s's days stay as they were: %s", file.name, exchange, exc)

    def _merged(self, exchange: str, file: Path) -> MarketCalendar:
        """The exchange's own list with the trader's `file` on top: the file wins for every day it
        names, and a day where the two disagree is logged."""
        shut: set[date] = set()
        opens: dict[date, time] = {}
        closes: dict[date, time] = {}
        listed: dict[date, tuple[bool, time | None, time | None]] = {}
        banks = set()
        for d in self.read():
            if d.exchange == BANKS:
                banks.add(d.day)
            if d.exchange != exchange:
                continue
            listed[d.day] = (d.opens is None, d.opens, d.closes)
            if d.opens is None or d.closes is None:
                shut.add(d.day)
            else:
                opens[d.day], closes[d.day] = d.opens, d.closes
        own = load_calendar(file)
        for day in own.holidays:
            shut.add(day)
            opens.pop(day, None)
            closes.pop(day, None)
        for day, at in own.opens.items():
            shut.discard(day)
            opens[day] = at
        closes.update(own.closes)
        for day, was in listed.items():
            if (day in shut, opens.get(day), closes.get(day)) != was:
                log.warning(
                    "%s differs from %s's own list for %s; the file is used",
                    file.name,
                    exchange,
                    f"{day:%d/%m/%Y}",
                )
        return MarketCalendar(frozenset(shut), opens, closes, frozenset(banks))


def _written(file: Path) -> _Written | None:
    """When a file was last written and how long it is; None where there is none."""
    try:
        s = file.stat()
    except OSError:
        return None
    return s.st_mtime_ns, s.st_size


def _text(t: time | None) -> str | None:
    return None if t is None else f"{t:%H:%M}"


def _time(text: str | None) -> time | None:
    return None if text is None else time.fromisoformat(text)
