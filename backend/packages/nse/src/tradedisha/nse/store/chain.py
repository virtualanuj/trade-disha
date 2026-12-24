"""Per-strike per-minute chain snapshots, for replay and tuning."""

from __future__ import annotations

import sqlite3

from tradedisha.core.store.db import transaction
from tradedisha.nse.market.chain import GREEKS, ChainSnapshotMinute, ChainState

# a leg's fields, stored for the call as `ce_*` and for the put as `pe_*`
LEG = ("ltp", "oi", "oi_chg_open", "iv", "buildup", *GREEKS)
COLS = (
    *("idx", "minute_ts", "strike"),
    *(f"{side}_{f}" for side in ("ce", "pe") for f in LEG),
    *("atm", "pcr", "max_pain"),
)
INSERT = (
    f"INSERT OR REPLACE INTO chain_minutes ({', '.join(COLS)})"
    f" VALUES ({', '.join('?' * len(COLS))})"
)


class ChainMinuteStore:
    """`chain_minutes`: one row per strike of an index's chain at each closed minute."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def write(self, chain: ChainState, snap: ChainSnapshotMinute) -> int:
        """Every strike now in the chain, with the minute's ATM, PCR and max pain on each row;
        a minute written again replaces its rows. Returns the rows written."""
        rows = [
            (
                chain.index,
                snap.minute_ts,
                r.strike,
                *(getattr(leg, f) for leg in (r.ce, r.pe) for f in LEG),
                snap.atm,
                snap.pcr,
                snap.max_pain,
            )
            for r in chain.rows.values()
        ]
        with transaction(self._conn):
            self._conn.executemany(INSERT, rows)
        return len(rows)

    def count(self, index: str | None = None) -> int:
        """Rows stored, for one index or (None) all of them."""
        if index is None:
            return int(self._conn.execute("SELECT COUNT(*) FROM chain_minutes").fetchone()[0])
        return int(
            self._conn.execute(
                "SELECT COUNT(*) FROM chain_minutes WHERE idx = ?", (index,)
            ).fetchone()[0]
        )
