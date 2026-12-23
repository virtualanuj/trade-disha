"""The stored charts of an expiry week's middle strikes (spec §18.4): `option_contracts`,
`option_candles` and `option_charts`."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from tradedisha.core.instruments.models import StrikePair
from tradedisha.core.market.candles import Candle
from tradedisha.core.store.db import transaction

INDEX_SIDE = "IDX"  # the row of the index itself, which is charted with its strikes


@dataclass(frozen=True)
class Contract:
    """One option contract whose candles are kept, or the index (strike 0, `INDEX_SIDE`)."""

    id: int
    strike: float
    side: str  # CE, PE, IDX
    key: str
    done_to: date | None  # its days up to this one are stored whole
    fetched_at: int | None


@dataclass(frozen=True)
class StoredChart:
    """What an expiry's chart shows since it was last fetched."""

    expiry: date
    start: date
    strikes: tuple[float, ...]
    fetched_at: int


def _day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


class OptionChartStore:
    """The expiry week's chart in the database: the charts, their contracts and their candles."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def chart(self, index: str, expiry: date) -> StoredChart | None:
        r = self._conn.execute(
            "SELECT start_day, strikes, fetched_at FROM option_charts WHERE idx = ? AND expiry = ?",
            (index, expiry.isoformat()),
        ).fetchone()
        if r is None:
            return None
        start = date.fromisoformat(r["start_day"])
        return StoredChart(expiry, start, tuple(json.loads(r["strikes"])), int(r["fetched_at"]))

    def expiries(self, index: str) -> list[date]:
        """The expiries with a stored chart, oldest first."""
        rows = self._conn.execute(
            "SELECT expiry FROM option_charts WHERE idx = ? ORDER BY expiry", (index,)
        )
        return [date.fromisoformat(r["expiry"]) for r in rows]

    def contracts(self, index: str, expiry: date, strikes: Sequence[float]) -> list[Contract]:
        """The calls and puts of these strikes that are known, by strike, calls first."""
        known = self._known(index, expiry)
        return [c for c in known if c.side != INDEX_SIDE and c.strike in strikes]

    def index(self, index: str, expiry: date) -> Contract | None:
        """The index's own row on this chart; None: it has not been fetched for it."""
        return next((c for c in self._known(index, expiry) if c.side == INDEX_SIDE), None)

    def _known(self, index: str, expiry: date) -> list[Contract]:
        rows = self._conn.execute(
            "SELECT id, strike, side, key, done_to, fetched_at FROM option_contracts"
            " WHERE idx = ? AND expiry = ? ORDER BY strike, side",
            (index, expiry.isoformat()),
        )
        return [
            Contract(r["id"], r["strike"], r["side"], r["key"], _day(r["done_to"]), r["fetched_at"])
            for r in rows
        ]

    def add(self, index: str, expiry: date, pairs: Sequence[StrikePair]) -> None:
        """Make sure both contracts of each strike are known; those that are keep their days."""
        legs = [
            (p.strike, s, i.instrument_key) for p in pairs for s, i in (("CE", p.ce), ("PE", p.pe))
        ]
        self._add(index, expiry, legs)

    def add_index(self, index: str, expiry: date, key: str) -> None:
        """The same for the index itself."""
        self._add(index, expiry, [(0.0, INDEX_SIDE, key)])

    def _add(self, index: str, expiry: date, rows: Sequence[tuple[float, str, str]]) -> None:
        """`rows`: (strike, side, key)."""
        with transaction(self._conn):
            self._conn.executemany(
                "INSERT OR IGNORE INTO option_contracts (idx, expiry, strike, side, key)"
                " VALUES (?, ?, ?, ?, ?)",
                [(index, expiry.isoformat(), *row) for row in rows],
            )

    def save_candles(
        self, contract: Contract, candles: Sequence[Candle], *, done_to: date | None, now_ms: int
    ) -> None:
        """A contract's fetched candles, how far its days are whole, and when it was fetched."""
        with transaction(self._conn):
            self._conn.executemany(
                "INSERT OR REPLACE INTO option_candles (contract_id, minute_ts, o, h, l, c, v)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (contract.id, c.minute_ts, c.open, c.high, c.low, c.close, c.volume)
                    for c in candles
                ],
            )
            self._conn.execute(
                "UPDATE option_contracts SET done_to = ?, fetched_at = ? WHERE id = ?",
                (done_to.isoformat() if done_to else None, now_ms, contract.id),
            )

    def save_chart(self, index: str, chart: StoredChart) -> None:
        with transaction(self._conn):
            self._conn.execute(
                "INSERT OR REPLACE INTO option_charts (idx, expiry, start_day, strikes, fetched_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    index,
                    chart.expiry.isoformat(),
                    chart.start.isoformat(),
                    json.dumps(chart.strikes),
                    chart.fetched_at,
                ),
            )

    def candles(self, contract: Contract, from_ms: int) -> list[Candle]:
        """A contract's stored candles from `from_ms`, oldest first."""
        rows = self._conn.execute(
            "SELECT minute_ts, o, h, l, c, v FROM option_candles"
            " WHERE contract_id = ? AND minute_ts >= ? ORDER BY minute_ts",
            (contract.id, from_ms),
        )
        return [Candle(contract.key, *r) for r in rows]
