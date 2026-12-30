"""What every market's bias engine shares: the computed bias, its chart lines and the
`bias_minutes` table. Spec §7.

Each engine (the index's in `bias_engine.py`, bullion's in `bullion_bias.py`) passes its
own parameters in; nothing here reads a market's settings.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.indicators.series import ema, supertrend
from tradedisha.core.market.candles import Candle
from tradedisha.core.parameters.model import Trend
from tradedisha.core.store.day_files import DayFiles, day_span, each_day, sqlite_days


@dataclass(frozen=True)
class BiasComputed:
    """One minute's bias for one market, with the chart lines of the same minute."""

    index: str
    minute_ts: int
    bias: Bias
    overlays: OverlayPoint


@dataclass(frozen=True)
class OverlayPoint:
    """The chart's indicator lines at one minute close; None (or a 0 direction) while
    there are too few candles. `vwap` is the future's day VWAP, drawn on the spot chart."""

    minute_ts: int
    ema_fast: float | None
    ema_slow: float | None
    vwap: float | None
    supertrend: float | None
    supertrend_dir: int


def breakdown_json(b: Bias) -> str:
    """The bias's full evidence, compact, for `breakdown_json` in `bias_minutes`."""
    return json.dumps(
        {
            "group_scores": b.group_scores,
            "group_weights": b.group_weights,
            "is_expiry_day": b.is_expiry_day,
            "indicators": [
                {
                    **asdict(c.result),
                    "weight": c.weight,
                    "contribution": c.contribution,
                    "enabled": c.enabled,
                }
                for c in b.contributions
            ],
        },
        separators=(",", ":"),
    )


@dataclass(frozen=True)
class BiasMinute:
    """One stored minute of a market's bias, without its evidence."""

    minute_ts: int
    bias: float
    label: str
    strength: int


TABLE = "bias_minutes"
_POINT = ("minute_ts", "bias", "label", "strength")
_EVIDENCE = ("minute_ts", "bias", "breakdown_json")


class BiasStore:
    """`bias_minutes`: one row per market and minute, shared by the index and bullion
    engines (a metal's name is its `idx`). A finished day's minutes are moved to a day file
    (spec §8.4) and read from there; a minute of a moved day that is written again (a
    replay of it) is in SQLite until the next move, and is the one read."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._days = DayFiles.of(conn, TABLE)

    def write(self, index: str, minute_ts: int, b: Bias) -> None:
        """Store a minute's bias; a re-evaluated minute replaces the earlier row."""
        self._conn.execute(
            "INSERT OR REPLACE INTO bias_minutes (idx, minute_ts, bias, label, strength,"
            " breakdown_json) VALUES (?,?,?,?,?,?)",
            (index, minute_ts, b.bias, b.label, b.strength, breakdown_json(b)),
        )

    def read_day(self, index: str, start_ms: int, end_ms: int) -> list[BiasMinute]:
        """The bias history in [start_ms, end_ms), oldest first, without the breakdown."""
        found = self._read(index, start_ms, end_ms, _POINT)
        return [BiasMinute(int(ts), float(b), str(label), int(s)) for ts, b, label, s in found]

    def read_evidence(self, index: str) -> Iterator[tuple[int, float, str]]:
        """Every stored minute of a market as (minute, bias, breakdown JSON), oldest first,
        a day at a time."""
        today = date.max
        for day in sorted({*sqlite_days(self._conn, TABLE, today), *self._days.days()}):
            for ts, bias, raw in self._read(index, *day_span(day), _EVIDENCE):
                yield int(ts), float(bias), str(raw)

    def _read(
        self, index: str, start_ms: int, end_ms: int, cols: tuple[str, ...]
    ) -> list[tuple[Any, ...]]:
        """The columns of the minutes in [start_ms, end_ms), oldest first: the moved days'
        from their files, and SQLite's, which win a minute both have."""
        picked = ", ".join(cols)
        where = "idx = ? AND minute_ts >= ? AND minute_ts < ?"
        found: dict[int, tuple[Any, ...]] = {}
        for day, lo, hi in each_day(start_ms, end_ms):
            if self._days.has(day):
                rows = self._days.select(
                    day,
                    ("idx", *cols),
                    f"SELECT {picked} FROM {{t}} WHERE {where}",
                    (index, lo, hi),
                )
                found.update((int(r[0]), r) for r in rows.fetchall())
        cur = self._conn.cursor()
        cur.row_factory = None
        rows_here = cur.execute(
            f"SELECT {picked} FROM {TABLE} WHERE {where}", (index, start_ms, end_ms)
        )
        found.update((int(r[0]), tuple(r)) for r in rows_here)
        return [found[ts] for ts in sorted(found)]


def compute_overlays(spot: list[Candle], fut_vwap: float | None, trend: Trend) -> OverlayPoint:
    """The lines as of the last candle in `spot`, with the same periods as the market's
    trend votes (`trend` is the calling market's section)."""
    closes = [c.close for c in spot]
    ef = ema(closes, trend.ema_fast)[-1] if closes else None
    es = ema(closes, trend.ema_slow)[-1] if closes else None
    st_line: float | None = None
    st_dir = 0
    if len(spot) >= trend.supertrend_period + 1:
        line, direction = supertrend(spot, trend.supertrend_period, trend.supertrend_mult)
        st_line, st_dir = line[-1], direction[-1]
    return OverlayPoint(spot[-1].minute_ts if spot else 0, ef, es, fut_vwap, st_line, st_dir)
