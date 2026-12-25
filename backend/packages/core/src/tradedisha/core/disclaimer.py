"""The disclaimer the user accepts each day before using the app (spec §10.5).

The day is the IST date by the wall clock, even in a replay: it is the user's own day. The table
is read each time, with nothing kept in memory, so what the command line or another app on the
same database accepted counts at once.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal

from tradedisha.core.clock import epoch_ms_now, ms_to_ist

Via = Literal["web", "cli"]

TITLE = "Before you use TradeDisha today"
POINTS = (
    "TradeDisha is a tool for information, study and paper trading. Its signals, scores, hints "
    "and prices are not investment advice, nor a recommendation to buy or sell anything.",
    "Trading in shares, futures and options is risky. You can lose all the money you put in, and "
    "more than that with futures or when selling short.",
    "Prices and signals can be wrong, late or missing, and paper results do not predict real ones.",
    "You alone decide what to trade, and you alone bear the result. Consult a SEBI-registered "
    "adviser if you need advice.",
    "TradeDisha comes as is, without any warranty. As far as the law allows, its author, Anuj "
    "Jain, is not liable for any loss or damage arising from its use.",
)
# what is recorded as accepted; other words are asked again, the same day too
TEXT = "\n".join((TITLE, *POINTS))

REFUSAL = "Accept today's disclaimer first"


class Disclaimer:
    """`disclaimer_acceptances`: whether today is accepted, and the row that says so."""

    def __init__(self, conn: sqlite3.Connection, app: str) -> None:
        self._conn = conn
        self._app = app

    def today(self) -> date:
        return ms_to_ist(epoch_ms_now()).date()

    def accepted(self) -> bool:
        """Whether today's disclaimer, as it is worded now, has been accepted."""
        row = self._conn.execute(
            "SELECT 1 FROM disclaimer_acceptances WHERE day = ? AND text = ? LIMIT 1",
            (self.today().isoformat(), TEXT),
        ).fetchone()
        return row is not None

    def accept(self, via: Via) -> None:
        """Record today as accepted; a day that already is keeps its one row."""
        now = epoch_ms_now()
        day = ms_to_ist(now).date().isoformat()
        self._conn.execute(
            "INSERT INTO disclaimer_acceptances (day, accepted_ts, app, via, text)"
            " SELECT ?, ?, ?, ?, ? WHERE NOT EXISTS"
            " (SELECT 1 FROM disclaimer_acceptances WHERE day = ? AND text = ?)",
            (day, now, self._app, via, TEXT, day, TEXT),
        )
