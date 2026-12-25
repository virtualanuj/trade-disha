"""A session on the live feed whose broker has the minutes of a gap (needs
`tradedisha.upstox`), for the repairs of spec §4."""

from __future__ import annotations

from datetime import date
from functools import partial
from pathlib import Path
from urllib.parse import unquote

import httpx

from tradedisha.core.clock import DrivenClock
from tradedisha.core.market.session import Session
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session
from tradedisha.testsupport.upstox import upstox_rest

DAY = date(2026, 11, 13)
at = partial(ist_ms, DAY)


def _rows(minutes: range) -> list[list[object]]:
    return [
        [f"2026-11-13T10:{m:02d}:00+05:30", 100 + m, 102 + m, 98 + m, 101 + m, 7, 0]
        for m in reversed(minutes)
    ]


def session_with_minutes(tmp_path: Path, app: str) -> tuple[Session, DrivenClock, list[str]]:
    """`app`'s session at 10:00, its clock, and the paths its broker is asked for: the broker
    has 10:00 to 10:05 of every key."""
    session, driven = make_session(tmp_path, at(10, 0), app=app, feed_provider="upstox")
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(unquote(request.url.raw_path.decode()))
        candles = {"candles": _rows(range(6))}
        return httpx.Response(200, json={"status": "success", "data": candles})

    session.connections = {"upstox": upstox_rest(handle, tmp_path)}
    session.gap_repairs.wait_s = 0
    session.gap_repairs.retry_s = 0
    return session, driven, asked
