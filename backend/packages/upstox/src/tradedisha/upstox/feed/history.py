"""Upstox's minute history: the `HistorySource` behind the bias research.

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
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.feed.history import HistCandle, HistoryError
from tradedisha.upstox.auth import valid_token

log = logging.getLogger(__name__)

UPSTOX = "https://api.upstox.com"
V3_MINUTES = UPSTOX + "/v3/historical-candle/{key}/minutes/1/{to}/{frm}"
V3_INTRADAY = UPSTOX + "/v3/historical-candle/intraday/{key}/minutes/1"
EXPIRED_MINUTES = UPSTOX + "/v2/expired-instruments/historical-candle/{key}/1minute/{to}/{frm}"
MAX_RETRIES = 5
FIRST_BACKOFF_S = 1.0


def expired_key(key: str, expiry: date) -> str:
    """The key of a contract that has expired: `NSE_FO|42755` -> `NSE_FO|42755|08-12-2026`."""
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


class UpstoxHistory:
    """Upstox's 1-minute candles for one contract, paced to `per_second` (a
    `HistorySource`)."""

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
        """One GET, paced; waits and tries again while Upstox asks to slow down (429)."""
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

    @classmethod
    def from_database(
        cls, db: Path, *, now_ms: int | None = None, per_second: float = 5.0
    ) -> UpstoxHistory:
        """With the app's current Upstox login, read from its database (read-only). The
        token is never printed or logged; without a valid one this exits with a message."""
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            token = valid_token(conn, epoch_ms_now() if now_ms is None else now_ms)
        finally:
            conn.close()
        if token is None:
            raise SystemExit("no valid Upstox login: log in in the app, then rerun")
        return cls(token, per_second=per_second)
