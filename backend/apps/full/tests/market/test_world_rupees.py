"""An MCX contract against its metal's world price in rupees (E98, spec §24.3)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.feed.provider import Tick
from tradedisha.macro.market.tracker import MacroTracker
from tradedisha.testsupport.app import app_state, publish
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.macro import macro_contracts, macro_of
from tradedisha.testsupport.mcx import with_bullion

GOLD, USDINR = "MCX_FO|495213", "NCD_FO|1"
DAY = date(2026, 11, 18)  # a Wednesday


def _gold(client: TestClient) -> dict[str, Any]:
    metals = {m["metal"]: m for m in client.get("/api/bullion").json()["metals"]}
    return dict(metals["GOLD"])


def _attach_world(client: TestClient) -> None:
    td, _ = with_bullion(client)
    assert client.portal is not None
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, "cTrader (demo)")
    client.portal.call(bullion_of(td.session).attach_world, world)


def _attach_rupee(client: TestClient) -> None:
    td = app_state(client)
    assert client.portal is not None
    client.portal.call(macro_of(td.session).attach, MacroTracker(macro_contracts()))


def test_the_card_compares_mcx_with_the_world_price_in_rupees(client: TestClient) -> None:
    _attach_world(client)
    _attach_rupee(client)
    now = app_state(client).clock.now_ms()
    publish(client, Tick(GOLD, now, 116_150.0))
    publish(client, Tick("CT|XAUUSD", now, 3110.34768))
    assert _gold(client)["world"] is None  # no rupee rate yet
    publish(client, Tick(USDINR, now, 100.0))
    world = _gold(client)["world"]
    assert world == {
        "symbol": "XAUUSD",
        "usd": 3110.34768,
        "usd_ts": now,
        "usdinr": 100.0,
        "usdinr_ts": now,
        "duty_pct": 15.0,
        "rupees": 115_000.0,
        "premium_pct": 1.0,
    }


def test_no_comparison_without_the_world_price(client: TestClient) -> None:
    with_bullion(client)
    _attach_rupee(client)
    now = app_state(client).clock.now_ms()
    publish(client, Tick(GOLD, now, 116_150.0))
    publish(client, Tick(USDINR, now, 100.0))
    assert _gold(client)["world"] is None  # no cTrader
    _attach_world(client)
    assert _gold(client)["world"] is None  # cTrader, not priced yet


@pytest.mark.parametrize(
    ("came", "traded"),
    [
        (ist_ms(DAY, 11, 0), ist_ms(DAY, 11, 0)),  # while the currency market is open
        (ist_ms(DAY, 19, 41), ist_ms(DAY, 17, 0)),  # sent again in the evening
        (ist_ms(DAY, 8, 50), ist_ms(date(2026, 11, 17), 17, 0)),  # before the open
        (ist_ms(date(2026, 11, 22), 12, 0), ist_ms(date(2026, 11, 20), 17, 0)),  # a Sunday
    ],
)
def test_a_rupee_rate_sent_again_after_hours_is_dated_its_close(
    client: TestClient, came: int, traded: int
) -> None:
    session = app_state(client).session
    _attach_rupee(client)
    session.enforce_hours = True
    publish(client, Tick(USDINR, came, 92.92))
    assert macro_of(session).usdinr() == (92.92, traded)
