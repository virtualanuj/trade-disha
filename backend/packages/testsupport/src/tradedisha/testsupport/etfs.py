"""An app with the NSE ETFs (GOLDBEES, SILVERBEES) attached."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.app_state import AppState
from tradedisha.core.config import Settings
from tradedisha.nse.market.etfs import (
    EtfTracker,
    etfs_from,
)
from tradedisha.testsupport.app import app_state


def with_etfs(client: TestClient) -> AppState:
    td = app_state(client)
    td.session.attach_etfs(EtfTracker(etfs_from(Settings(feed_provider="upstox"))))
    return td
