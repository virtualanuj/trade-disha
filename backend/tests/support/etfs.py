"""An app with the NSE ETFs (GOLDBEES, SILVERBEES) attached."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.support.app import app_state
from tradedisha.app_state import AppState
from tradedisha.config import Settings
from tradedisha.market.etfs import (
    EtfTracker,
    etfs_from,
)


def with_etfs(client: TestClient) -> AppState:
    td = app_state(client)
    td.session.attach_etfs(EtfTracker(etfs_from(Settings(feed_provider="upstox"))))
    return td
