"""A recorded day replayed flat out through a whole session, for the replay tests."""

from __future__ import annotations

import gzip
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx_files import mcx_records
from tradedisha.testsupport.session import make_session, play_out, record
from tradedisha.upstox.instruments.master import mcx_master_path


async def replay_recorded(
    tmp_path: Path,
    day: date,
    *,
    nse: Sequence[Tick] = (),
    side: Sequence[Tick] = (),
    app: str = "full",
    replay_bullion: bool = False,
    replay_date: date | None = None,
) -> Session:
    """Record `nse` in `ticks` and `side` in `bullion_ticks` (the MCX instrument file for
    `day` beside them), then replay as `app` would and return the stopped session.
    `replay_date` None leaves the day to the session."""
    with gzip.open(mcx_master_path(tmp_path, day), "wt", encoding="utf-8") as fh:
        json.dump(mcx_records(), fh)
    session, _ = make_session(
        tmp_path,
        ist_ms(date(2026, 12, 1), 9),  # some later morning
        app=app,
        feed_provider="replay",
        replay_date=replay_date.isoformat() if replay_date is not None else None,
        replay_bullion=replay_bullion,
    )
    record(session, nse)
    record(session, side, table="bullion_ticks")
    await play_out(session)
    return session
