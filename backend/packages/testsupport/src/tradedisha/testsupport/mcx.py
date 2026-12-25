"""Gold and silver contracts read from Upstox's MCX file (`mcx_files.py`), and an app with a
bullion tracker on them attached (needs `tradedisha.bullion` and `tradedisha.upstox`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import DrivenClock
from tradedisha.core.connections.sources import Quote
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.instruments.months import resolve_commodity_months
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.session import Session
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.mcx_files import REAL_QUOTE, TODAY, mcx_master
from tradedisha.testsupport.session import make_session
from tradedisha.upstox.feed.client import parse_full_quote


def bullion_contract(metal: str, quote: Quote | None = None) -> BullionContract:
    months = resolve_commodity_months(mcx_master(), metal, TODAY)
    assert months is not None
    return BullionContract(metal, months[0], months[1], quote=quote)


def quoted_tracker(closed: list[tuple[str, Candle]] | None = None) -> BullionTracker:
    contracts = {
        "GOLD": bullion_contract("GOLD", parse_full_quote(REAL_QUOTE)),
        "SILVER": bullion_contract("SILVER"),
    }
    sink = closed if closed is not None else []
    return BullionTracker(contracts, on_candle=lambda m, c: sink.append((m, c)))


def stamped(key: str, ts: int, ltp: float, **kw: Any) -> StampedTick:  # noqa: ANN401
    return StampedTick(Tick(key=key, ts=ts, ltp=ltp, **kw), ts)


def with_bullion(client: TestClient) -> tuple[AppState, BullionTracker]:
    td = app_state(client)
    tracker = BullionTracker(
        {"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")},
        on_candle=bullion_of(td.session).on_candle,
    )
    bullion_of(td.session).tracker = tracker
    td.session.tick_bus.subscribe(tracker.on_tick)
    return td, tracker


class _Connected:
    """A provider stub: only `health()` matters to the liveness checks."""

    name = "upstox"

    def health(self) -> FeedHealth:
        return FeedHealth("connected", None, 0, 0, self.name)


def hours_session(tmp_path: Path, start_ms: int, app: str) -> tuple[Session, DrivenClock]:
    """`app`'s session with market hours in force (MCX opens at 17:00 on 25/12/2026), its feed
    connected and a gold and silver tracker wired, not started; and its clock."""
    mcx_file = tmp_path / "mcx.txt"
    mcx_file.write_text("2026-12-25 17:00\n")
    session, driven = make_session(
        tmp_path, start_ms, app=app, enforce_signal_hours=True, mcx_holidays_file=mcx_file
    )
    session.health = _Connected().health  # type: ignore[method-assign]
    tracker = BullionTracker(
        {"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")}
    )
    bullion_of(session).tracker = tracker
    session.tick_bus.subscribe(session._on_tick)  # as `_start` wires them
    session.tick_bus.subscribe(tracker.on_tick)
    return session, driven
