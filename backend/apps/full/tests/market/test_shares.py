"""Shares beside NIFTY in one session (spec §32): a failed list and a replay leave NIFTY alone.
The shares market itself: `apps/shares/tests/market/test_shares.py`."""

from __future__ import annotations

from pathlib import Path

import httpx

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.session import record
from tradedisha.testsupport.share_market import (
    DAY,
    at,
    live_session,
    recorded_session,
)
from tradedisha.testsupport.shares import shares_of
from tradedisha.testsupport.upstox import upstox_rest


async def test_beside_nifty_a_failed_list_leaves_only_shares_out(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path, app="nse,shares")
    session.connections = {"upstox": upstox_rest(lambda _: httpx.Response(500), tmp_path)}
    await shares_of(session).load(DAY)
    assert shares_of(session).tracker is None
    assert shares_of(session).reason == "the list of shares could not be read"
    assert shares_of(session).starting_keys() == []


async def test_beside_nifty_shares_are_replayed_only_when_asked(tmp_path: Path) -> None:
    session = recorded_session(tmp_path, "nse,shares")
    record(session, [Tick(key="NSE_INDEX|Nifty 50", ts=at(10), ltp=25_000.0)])
    assert not shares_of(session).plays()
    assert session._played() == [session.tick_store]
    await shares_of(session).load(DAY)
    assert shares_of(session).reason == "shares are not played in this replay"
