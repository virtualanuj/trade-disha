"""A trade opened on its contract's expiry day, or the trading day before it, for the Trade
page's analytics (enhancement 87, spec §8.3)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.market.days import MarketDay
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.trade import closed_trade
from tradedisha.trade.trades import PaperTradeStore

EXPIRY = date(2026, 11, 17)  # a Tuesday
MONDAY = date(2026, 11, 16)
FRIDAY = date(2026, 11, 13)


def _when(client: TestClient, index: str, entered: date) -> str | None:
    PaperTradeStore(app_state(client).conn).upsert(
        closed_trade(10.0, index=index, entry_ts=ist_ms(entered, 11), expiry=EXPIRY.isoformat())
    )
    (trade,) = client.get("/api/paper-trades").json()
    when: str | None = trade["expiry_when"]
    return when


@pytest.mark.parametrize("index", ["NIFTY", "SILVER"])
@pytest.mark.parametrize(
    ("entered", "when"),
    [(EXPIRY, "expiry_day"), (MONDAY, "day_before"), (FRIDAY, None), (date(2026, 11, 18), None)],
)
def test_the_entry_day_against_the_expiry(
    mcx_client: TestClient, index: str, entered: date, when: str | None
) -> None:
    assert _when(mcx_client, index, entered) == when


@pytest.mark.parametrize(("index", "when"), [("NIFTY", "day_before"), ("SILVER", None)])
def test_a_holiday_moves_the_day_before_for_its_own_market(
    mcx_client: TestClient, index: str, when: str | None
) -> None:
    """Monday is shut on NSE alone: a NIFTY trade of Friday was on the day before expiry."""
    days = [MarketDay("NSE", MONDAY, None, None, "A holiday")]
    app_state(mcx_client).session.market_days.save(days, 0)
    assert _when(mcx_client, index, FRIDAY) == when
