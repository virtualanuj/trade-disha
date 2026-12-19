"""Gold and silver contracts read from Upstox's MCX file (`mcx_files.py`), and an app with a
bullion tracker on them attached (needs `tradedisha.bullion` and `tradedisha.upstox`)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.core.app_state import AppState
from tradedisha.core.connections import Quote
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.months import resolve_commodity_months
from tradedisha.core.market.candles import Candle
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.mcx_files import REAL_QUOTE, TODAY, mcx_master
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
