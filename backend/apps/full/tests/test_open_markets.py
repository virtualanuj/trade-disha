"""`/up` names every market that is open, not the app's first alone (spec §2.4): what puts a new
bundle in place waits for all of them."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import IST, DrivenClock
from tradedisha.core.config import CoreSettings


@pytest.mark.parametrize(
    ("now", "open_markets"),
    [
        (datetime(2026, 11, 17, 8, 30, tzinfo=IST), []),
        (datetime(2026, 11, 17, 9, 5, tzinfo=IST), ["nse", "shares", "bullion"]),  # NSE's pre-open
        (datetime(2026, 11, 17, 11, 0, tzinfo=IST), ["nse", "shares", "bullion"]),
        (datetime(2026, 11, 17, 18, 0, tzinfo=IST), ["bullion"]),  # MCX trades on into the night
        (datetime(2026, 11, 17, 23, 58, tzinfo=IST), []),
        (datetime(2026, 11, 21, 11, 0, tzinfo=IST), []),  # a Saturday
    ],
)
def test_every_open_market_is_named(
    settings: CoreSettings,
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
    open_markets: list[str],
) -> None:
    then = DrivenClock(now)
    clocks = main.market_clocks
    monkeypatch.setattr(
        main, "market_clocks", lambda cfg, mods, _, days: clocks(cfg, mods, then, days)
    )
    with TestClient(main.create_app(settings)) as client:
        assert sorted(client.get("/api/up").json()["open_markets"]) == sorted(open_markets)
