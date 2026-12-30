"""The closing chain of a past expiry (spec §18.5): as the app recorded it (`chain_minutes`), or as
fetched from the broker's history (`expiry_closes`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.core.store.db import transaction
from tradedisha.nse.instruments.resolve import infer_strike_step
from tradedisha.nse.market.chain import GREEKS, ChainState, LegState, StrikeRow


def _chain(
    index: str, expiry: date, atm: float, rows: Iterable[StrikeRow], updated_ts: int
) -> ChainState:
    by_strike = {r.strike: r for r in rows}
    return ChainState(
        index=index,
        expiry=expiry,
        step=infer_strike_step(by_strike),
        rows=by_strike,
        atm=atm,
        updated_ts=updated_ts,
    )


class PastChainStore:
    """Past closing chains in the database, each as a `ChainState` nothing will move."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def first_minute(self, index: str) -> int | None:
        """The first minute an index's chain was recorded at, epoch ms."""
        row = self._conn.execute(
            "SELECT MIN(minute_ts) FROM chain_minutes WHERE idx = ?", (index,)
        ).fetchone()
        return None if row[0] is None else int(row[0])

    def recorded(self, index: str, expiry: date, open_ms: int, end_ms: int) -> ChainState | None:
        """The last chain recorded between the expiry day's open and `end_ms`, each price's change
        from the first one recorded since the open."""
        span = (index, open_ms, end_ms)
        where = "idx = ? AND minute_ts >= ? AND minute_ts < ?"
        rows = self._conn.execute(
            f"SELECT * FROM chain_minutes WHERE {where} AND minute_ts ="
            f" (SELECT MAX(minute_ts) FROM chain_minutes WHERE {where}) ORDER BY strike",
            (*span, *span),
        ).fetchall()
        if not rows:
            return None
        first = {
            side: {
                float(r["strike"]): float(r["ltp"])
                # SQLite takes the other columns from the row with the minimum
                for r in self._conn.execute(
                    f"SELECT strike, MIN(minute_ts), {side}_ltp AS ltp FROM chain_minutes"
                    f" WHERE {where} AND {side}_ltp IS NOT NULL GROUP BY strike",
                    span,
                )
            }
            for side in ("ce", "pe")
        }

        def leg(r: sqlite3.Row, side: str) -> LegState:
            oi, change = r[f"{side}_oi"], r[f"{side}_oi_chg_open"]
            return LegState(
                key="",
                ltp=r[f"{side}_ltp"],
                open_ltp=first[side].get(r["strike"]),
                oi=oi,
                oi_open=None if oi is None or change is None else oi - change,
                iv=r[f"{side}_iv"],
                buildup=r[f"{side}_buildup"] or "none",
                **{g: r[f"{side}_{g}"] for g in GREEKS},
            )

        strikes = [StrikeRow(r["strike"], leg(r, "ce"), leg(r, "pe")) for r in rows]
        closed = int(rows[0]["minute_ts"]) + MINUTE_MS
        return _chain(index, expiry, rows[0]["atm"], strikes, closed)

    def fetched(self, index: str, expiry: date) -> ChainState | None:
        rows = self._conn.execute(
            "SELECT * FROM expiry_closes WHERE idx = ? AND expiry = ? ORDER BY strike, side",
            (index, expiry.isoformat()),
        ).fetchall()
        if not rows:
            return None
        legs = {
            (r["strike"], r["side"]): LegState(
                key="",
                ltp=r["ltp"],
                open_ltp=r["open_ltp"],
                oi=r["oi"],
                oi_open=r["oi_open"],
                buildup=r["buildup"],
            )
            for r in rows
        }
        strikes = [
            StrikeRow(k, legs[(k, "CE")], legs[(k, "PE")]) for k in sorted({k for k, _ in legs})
        ]
        return _chain(index, expiry, rows[0]["atm"], strikes, rows[0]["closed_ts"])

    def save(self, chain: ChainState, *, now_ms: int) -> None:
        """A fetched closing chain, whole."""
        with transaction(self._conn):
            self._conn.executemany(
                "INSERT OR REPLACE INTO expiry_closes (idx, expiry, strike, side, ltp, open_ltp,"
                " oi, oi_open, buildup, atm, closed_ts, fetched_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        *(chain.index, chain.expiry.isoformat(), row.strike, side),
                        *(leg.ltp, leg.open_ltp, leg.oi, leg.oi_open, leg.buildup),
                        *(chain.atm, chain.updated_ts, now_ms),
                    )
                    for row in chain.rows.values()
                    for side, leg in (("CE", row.ce), ("PE", row.pe))
                ],
            )
