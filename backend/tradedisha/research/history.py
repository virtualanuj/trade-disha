"""NIFTY's 1-minute history from Upstox, for the bias research (E76).

Listed contracts come from the v3 historical candles; expired ones (last month's weekly
options and futures) from the expired-instruments API, whose keys carry the expiry
(`NSE_FO|42755|08-12-2026`). Candles are stored under the live key, so they match the day's
instrument master. Requests are paced and retried on 429. The token goes in the header
only: it is never logged or put in an error.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from tradedisha.store.ticks import day_bounds_ms

log = logging.getLogger(__name__)

UPSTOX = "https://api.upstox.com"
V3_MINUTES = UPSTOX + "/v3/historical-candle/{key}/minutes/1/{to}/{frm}"
V3_INTRADAY = UPSTOX + "/v3/historical-candle/intraday/{key}/minutes/1"
EXPIRED_MINUTES = UPSTOX + "/v2/expired-instruments/historical-candle/{key}/1minute/{to}/{frm}"
MAX_RETRIES = 5
FIRST_BACKOFF_S = 1.0
UPSTOX_MAX_DAYS = 28  # a 1-minute request may span at most a month


class HistoryError(RuntimeError):
    """A request Upstox refused; names the contract and the status, never the token."""


class LoginNeededError(HistoryError):
    """The app's Upstox login has expired."""


@dataclass(frozen=True)
class HistCandle:
    key: str
    minute_ts: int  # the minute's start, epoch ms
    o: float
    h: float
    l: float  # noqa: E741 - the candle's low, as everywhere else
    c: float
    v: int  # traded in the minute (0 for an index)
    oi: int | None  # open interest at the minute's end; None for an index


def live_key(key: str) -> str:
    """An expired key back to the live one: `NSE_FO|42755|08-12-2026` -> `NSE_FO|42755`."""
    return "|".join(key.split("|")[:2])


def expired_key(key: str, expiry: date) -> str:
    return f"{key}|{expiry:%d-%m-%Y}"


def parse_rows(key: str, rows: Iterable[Sequence[Any]]) -> list[HistCandle]:
    """Upstox rows `[iso time, o, h, l, c, volume, oi]` -> candles, oldest first."""
    out = []
    for r in rows:
        ts = int(datetime.fromisoformat(str(r[0])).timestamp() * 1000)
        oi = int(r[6]) if len(r) > 6 and r[6] else None
        o, h, lo, c = (float(x) for x in r[1:5])
        out.append(HistCandle(key, ts - ts % 60_000, o, h, lo, c, int(r[5] or 0), oi))
    return sorted(out, key=lambda c: c.minute_ts)


def trading_days(first: date, last: date, holidays: frozenset[date]) -> list[date]:
    """Weekdays from `first` to `last`, both included, that are not holidays."""
    out = []
    d = first
    while d <= last:
        if d.weekday() < 5 and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out


def chunks(first: date, last: date, max_days: int = UPSTOX_MAX_DAYS) -> list[tuple[date, date]]:
    """[first, last] cut into ranges of at most `max_days` days."""
    out = []
    start = first
    while start <= last:
        end = min(last, start + timedelta(days=max_days - 1))
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


class HistoryClient:
    """Upstox's 1-minute candles for one contract, paced to `per_second`."""

    def __init__(
        self,
        token: str,
        *,
        transport: httpx.BaseTransport | None = None,
        per_second: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = httpx.Client(timeout=60, transport=transport)
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self._gap = 1.0 / per_second
        self._sleep = sleep
        self._now = now
        self._last: float | None = None
        self.requests = 0

    def candles(
        self, key: str, frm: date, to: date, *, today: date, expiry: date | None = None
    ) -> list[HistCandle]:
        """A contract's candles from `frm` to `to`, oldest first. One that expired before
        `today` comes from the expired-instruments API; the historical candles stop at
        yesterday, so `today` itself comes from the intraday ones."""
        if expiry is not None and expiry < today:
            key_q = quote(expired_key(key, expiry), safe="")
            return self._rows(key, EXPIRED_MINUTES.format(key=key_q, to=to, frm=frm))
        key_q = quote(key, safe="")
        out: list[HistCandle] = []
        if frm < today:
            last = min(to, today - timedelta(days=1))
            out += self._rows(key, V3_MINUTES.format(key=key_q, to=last, frm=frm))
        if to >= today:
            out += self._rows(key, V3_INTRADAY.format(key=key_q))
        return sorted({c.minute_ts: c for c in out}.values(), key=lambda c: c.minute_ts)

    def _rows(self, key: str, url: str) -> list[HistCandle]:
        data = self._get(url, key)
        return parse_rows(key, (data or {}).get("candles") or [])

    def _get(self, url: str, key: str) -> Any:  # noqa: ANN401 - decoded JSON
        backoff = FIRST_BACKOFF_S
        for _ in range(MAX_RETRIES):
            self._pace()
            resp = self._http.get(url, headers=self._headers)
            self.requests += 1
            if resp.status_code == 429:
                log.info("upstox asked to slow down; waiting %.0f s", backoff)
                self._sleep(backoff)
                backoff *= 2
                continue
            if resp.status_code == 401:
                raise LoginNeededError(
                    "the Upstox login has expired: log in in the app, then rerun"
                )
            if resp.status_code != 200:
                raise HistoryError(f"{key}: HTTP {resp.status_code} {resp.text[:120]}")
            return resp.json().get("data")
        raise HistoryError(f"{key}: still refused after {MAX_RETRIES} tries")

    def _pace(self) -> None:
        t = self._now()
        if self._last is not None and t - self._last < self._gap:
            self._sleep(self._gap - (t - self._last))
            t = self._last + self._gap
        self._last = t


SCHEMA = """
CREATE TABLE IF NOT EXISTS hist_candles (
    key TEXT NOT NULL, minute_ts INTEGER NOT NULL,
    o REAL NOT NULL, h REAL NOT NULL, l REAL NOT NULL, c REAL NOT NULL,
    v INTEGER NOT NULL, oi INTEGER,
    PRIMARY KEY (key, minute_ts)
);
CREATE TABLE IF NOT EXISTS hist_pulled (
    key TEXT NOT NULL, frm TEXT NOT NULL, upto TEXT NOT NULL, rows INTEGER NOT NULL,
    PRIMARY KEY (key, frm, upto)
);
"""


class HistoryStore:
    """The research database's candles, and which (contract, range) pulls are done."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        conn.executescript(SCHEMA)

    def pulled(self, key: str, frm: date, to: date) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM hist_pulled WHERE key = ? AND frm = ? AND upto = ?",
                (key, frm.isoformat(), to.isoformat()),
            ).fetchone()
            is not None
        )

    def add(self, key: str, frm: date, to: date, rows: Sequence[HistCandle]) -> None:
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO hist_candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(c.key, c.minute_ts, c.o, c.h, c.l, c.c, c.v, c.oi) for c in rows],
            )
            self.conn.execute(
                "INSERT OR REPLACE INTO hist_pulled VALUES (?, ?, ?, ?)",
                (key, frm.isoformat(), to.isoformat(), len(rows)),
            )

    def days(self, key: str) -> list[date]:
        """The IST days `key` has candles on, oldest first."""
        rows = self.conn.execute(
            "SELECT DISTINCT date(minute_ts / 1000, 'unixepoch', '+5 hours', '+30 minutes')"
            " FROM hist_candles WHERE key = ?",
            (key,),
        ).fetchall()
        return sorted(date.fromisoformat(r[0]) for r in rows)

    def day_candles(self, key: str, day: date) -> list[HistCandle]:
        start, end = day_bounds_ms(day)
        rows = self.conn.execute(
            "SELECT key, minute_ts, o, h, l, c, v, oi FROM hist_candles"
            " WHERE key = ? AND minute_ts >= ? AND minute_ts < ? ORDER BY minute_ts",
            (key, start, end),
        ).fetchall()
        return [HistCandle(*r) for r in rows]
