"""The disclaimer the user accepts each day before using the app (spec §10.5).

The day is the IST date by the wall clock, even in a replay: it is the user's own day. The table
is read each time, with nothing kept in memory, so what the command line or another app on the
same database accepted counts at once.

Where people sign in (spec §10.6) each accepts for themselves: `user_id` is who, and None where
nobody signs in.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal

from tradedisha.core.clock import epoch_ms_now, ms_to_ist

Via = Literal["web", "cli"]

TITLE = "Disclaimer"
# said first, above the points, in the owner's own words; the points say some of it again
INTRO = (
    "Shared for personal study and informational discussion only. The author, Anuj Jain, is not a "
    "SEBI-registered Investment Adviser or Research Analyst, and this is not a buy/sell "
    "recommendation or signal. Securities market investments are subject to market risks; past "
    "performance does not guarantee future results. Do your own research or consult a "
    "SEBI-registered professional before trading."
)
# each point's title, and what it means
POINTS = (
    (
        "Not investment advice",
        "TradeDisha is shared for personal study and informational discussion only. Nothing it "
        "shows, its signals and hints included, is a recommendation to buy or sell.",
    ),
    (
        "Market risk",
        "Investments in the securities market are subject to market risks. You can lose "
        "everything you put in, and more than that with futures or short selling. Past "
        "performance, real or on paper, does not guarantee future results.",
    ),
    (
        "Your trades are your own",
        "Do your own research, or consult a SEBI-registered professional, before trading. You "
        "alone decide what to trade, and you alone bear the result.",
    ),
    (
        "No liability",
        "TradeDisha comes as is, without any warranty: its prices and signals may be wrong, "
        "late or missing. As far as the law allows, the author is not liable for any loss or "
        "damage arising from its use.",
    ),
)
# what is recorded as accepted; other words are asked again, the same day too
TEXT = "\n".join((TITLE, INTRO, *(f"{title}. {text}" for title, text in POINTS)))

REFUSAL = "Accept today's disclaimer first"


class Disclaimer:
    """`disclaimer_acceptances`: whether today is accepted, and the row that says so."""

    def __init__(self, conn: sqlite3.Connection, app: str) -> None:
        self._conn = conn
        self._app = app

    def today(self) -> date:
        return ms_to_ist(epoch_ms_now()).date()

    def accepted(self, user_id: int | None = None) -> bool:
        """Whether this user has accepted today's disclaimer, as it is worded now."""
        row = self._conn.execute(
            "SELECT 1 FROM disclaimer_acceptances WHERE day = ? AND text = ? AND user_id IS ?"
            " LIMIT 1",
            (self.today().isoformat(), TEXT, user_id),
        ).fetchone()
        return row is not None

    def accept(self, via: Via, user_id: int | None = None) -> None:
        """Record today as accepted by this user; a day that already is keeps its one row."""
        now = epoch_ms_now()
        day = ms_to_ist(now).date().isoformat()
        self._conn.execute(
            "INSERT INTO disclaimer_acceptances (day, accepted_ts, app, via, text, user_id)"
            " SELECT ?, ?, ?, ?, ?, ? WHERE NOT EXISTS"
            " (SELECT 1 FROM disclaimer_acceptances WHERE day = ? AND text = ? AND user_id IS ?)",
            (day, now, self._app, via, TEXT, user_id, day, TEXT, user_id),
        )
