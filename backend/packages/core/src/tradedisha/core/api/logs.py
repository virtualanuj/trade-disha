"""The Logs drawer (enhancement 60): the app's log file, and the feed's events made readable."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.logs import log_file, read_entries
from tradedisha.core.store.ticks import FeedEventLog

router = APIRouter()

Level = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
Market = Literal["NSE", "MCX"]
Ended = Literal["feed_back", "market_closed", "app_stopped"]

# gap events: (market, whether it opens the gap)
GAP_EDGES: dict[str, tuple[Market, bool]] = {
    "feed_gap_start": ("NSE", True),
    "feed_gap_end": ("NSE", False),
    "bullion_gap_start": ("MCX", True),
    "bullion_gap_end": ("MCX", False),
}
PROBLEMS = frozenset({"gap", "feed_gap", "logout"})
# A running app notes a gap within seconds of the last tick (the liveness limit, 5 s for
# NSE and 15 s for MCX, plus the half-second housekeeping). One noted later than this was
# noted when the app ran again: the computer was asleep, or the process stopped.
NOTED_LATE_MS = 30_000
# no gap inside one market session lasts longer than this (MCX runs about 15 hours)
MAX_TIMED_MS = 24 * 3_600_000
# feed events read to build the rows: enough that a gap's start is in hand for its end
RAW_ROWS = 2_000


class LogEntryOut(BaseModel):
    t: int
    level: str
    logger: str
    msg: str
    exc: str | None
    app: str  # the app that wrote it
    pkg: str  # the package that wrote it (`tradedisha.<pkg>`, else the library: httpx)


class LogsOut(BaseModel):
    """The newest entries that match, newest first; `more` when older ones also match.
    `path` is this app's current file."""

    path: str
    entries: list[LogEntryOut]
    more: bool


class FeedEventOut(BaseModel):
    """A feed event as the drawer shows it. A gap's start and end are one row (`gap`), at
    the time it ended (or started, while it lasts), from its last tick for `duration_ms`."""

    t: int
    kind: str
    detail: str
    market: Market | None = None
    from_ms: int | None = None
    duration_ms: int | None = None
    ended: Ended | None = None  # None on a gap: it has not ended
    asleep: bool = False  # the gap was noted long after its last tick: the app was not running
    problem: bool = False


@router.get("/logs", response_model=LogsOut)
async def logs(
    state: State,
    level: Level = "WARNING",
    q: str = "",
    pkg: str = "",
    all_apps: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> LogsOut:
    """This app's log's newest entries (every app's, merged by time, with `all_apps`) at
    `level` and up, of package `pkg` if given, containing `q`. The files are read in a
    worker thread: they can be tens of MB, and they are nothing the event loop changes."""
    cfg = state.settings
    entries, more = await asyncio.to_thread(
        read_entries,
        cfg.log_dir,
        cfg.app,
        all_apps=all_apps,
        pkg=pkg.strip(),
        min_level=level,
        text=q.strip(),
        limit=limit,
    )
    return LogsOut(
        path=str(cfg.log_dir / log_file(cfg.app)),
        entries=[
            LogEntryOut(
                t=e.t, level=e.level, logger=e.logger, msg=e.msg, exc=e.exc, app=e.app, pkg=e.pkg
            )
            for e in entries
        ],
        more=more,
    )


@router.get("/logs/feed-events", response_model=list[FeedEventOut])
async def feed_events(
    state: State,
    problems: bool = True,
    limit: Annotated[int, Query(ge=1, le=1000)] = 300,
) -> list[FeedEventOut]:
    """`feed_events` newest first, gaps paired; with `problems`, gaps and logouts only."""
    rows = feed_events_out(FeedEventLog(state.conn).recent(RAW_ROWS))
    if problems:
        rows = [r for r in rows if r.problem]
    return rows[:limit]


def _field(detail: str, name: str) -> int | None:
    """The whole number after `name=` in a detail such as `gap_ms=536066`; None if absent."""
    for token in detail.replace(";", " ").split():
        key, _, value = token.partition("=")
        if key == name:
            try:
                return int(value)
            except ValueError:
                return None
    return None


def _gap(
    t: int,
    market: Market,
    start: tuple[int, int | None] | None,
    *,
    detail: str,
    ended: Ended | None,
    duration: int | None = None,
    timed: bool = False,
) -> FeedEventOut:
    """One gap row at `t`. `start` is the start event's (time noted, last tick), if it was
    read; the gap runs from that last tick. `duration` is the length the end event gave;
    with `timed` and none given, the length is from the gap's start to `t`."""
    noted, last = start if start is not None else (None, None)
    frm = last if last is not None else t - duration if duration is not None else noted
    if duration is None and timed and frm is not None and 0 <= t - frm <= MAX_TIMED_MS:
        duration = t - frm  # longer: a replay's recorded tick time against today's clock
    # noted late, and still inside the gap: a replay's recorded tick times are days older
    # than the wall-clock time a gap is noted at, so they never pass the second test
    asleep = (
        noted is not None
        and last is not None
        and noted - last > NOTED_LATE_MS
        and (duration is None or noted - last <= duration + NOTED_LATE_MS)
    )
    return FeedEventOut(
        t=t,
        kind="gap",
        detail=detail,
        market=market,
        from_ms=frm,
        duration_ms=duration,
        ended=ended,
        asleep=asleep,
        problem=True,
    )


def feed_events_out(rows: Sequence[tuple[int, str, str]]) -> list[FeedEventOut]:
    """Feed events (oldest first) as the drawer's rows, newest first.

    A gap's start and end become one row. A gap ends when the feed comes back (its
    `gap_ms` is the length), when the market closes, or when the app stops (a
    `session_stop`; a `session_start` with the gap still open means the app ended without
    one, and the length is not known). A gap with no end yet is still going on.
    """
    out: list[FeedEventOut] = []
    # market -> (time noted, last tick, detail) of the gap still open
    open_gaps: dict[Market, tuple[int, int | None, str]] = {}

    def close_all(t: int, *, timed: bool) -> None:
        """The app stopped: every open gap ends here (its length known only from a stop)."""
        for market, (noted, last, detail) in open_gaps.items():
            out.append(
                _gap(t, market, (noted, last), detail=detail, ended="app_stopped", timed=timed)
            )
        open_gaps.clear()

    for t, kind, detail in rows:
        edge = GAP_EDGES.get(kind)
        if edge is not None:
            market, opens = edge
            if opens:
                open_gaps[market] = (t, _field(detail, "last_tick_ts"), detail)
                continue
            began = open_gaps.pop(market, None)
            start = (began[0], began[1]) if began is not None else None
            gap_ms = _field(detail, "gap_ms")
            if gap_ms is not None:
                row = _gap(t, market, start, detail=detail, ended="feed_back", duration=gap_ms)
            else:  # the market closed during the gap
                row = _gap(t, market, start, detail=detail, ended="market_closed", timed=True)
            out.append(row)
            continue
        if kind == "session_stop":
            close_all(t, timed=True)
        elif kind == "session_start":  # with a gap still open, the app ended without a stop
            close_all(t, timed=False)
        gap_ms = _field(detail, "gap_ms") if kind == "feed_gap" else None
        out.append(
            FeedEventOut(
                t=t,
                kind=kind,
                detail=detail,
                market="NSE" if kind == "feed_gap" else None,
                from_ms=t - gap_ms if gap_ms is not None else None,
                duration_ms=gap_ms,
                problem=kind in PROBLEMS,
            )
        )
    for market, (noted, last, detail) in open_gaps.items():  # still going on
        out.append(_gap(noted, market, (noted, last), detail=detail, ended=None))
    out.sort(key=lambda r: r.t, reverse=True)
    return out
