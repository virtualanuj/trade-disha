"""The option chart's routes (spec §18.4): a view reads the database, a refresh fetches."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import IST, DrivenClock, MarketClock
from tradedisha.core.connections.sources import CandleSource
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.nse.market.option_chart import LIVE_ONLY, OptionCharts
from tradedisha.testsupport.nse import nse, wait_for_chain


class History:
    """One candle a minute before the time asked for, nothing for the past days."""

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        return [Candle(key, before_ms - MINUTE_MS, 100.0, 102.0, 99.0, 101.0, 65)]

    async def day(self, key: str, day: date) -> list[Candle]:
        return []

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        return []

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        return None


@pytest.fixture
def path(client: TestClient) -> str:
    wait_for_chain(client)
    return "/api/option-chart/NIFTY"


def _fetches_from(client: TestClient, rest: CandleSource | None) -> None:
    """The live feed's charts on the synthetic session's instruments, at 11:00 on a trading day:
    today's candles count from the open alone, and the test may run at night."""
    part = nse(client)
    day, hours = part.clock.today(), part.settings
    if not part.clock.is_trading_day(day):
        day = part.clock.next_trading_day(day)
    clock = MarketClock(
        market_open=hours.market_open,
        market_close=hours.market_close,
        pre_open_start=hours.pre_open_start,
        source=DrivenClock(datetime.combine(day, time(11), tzinfo=IST)),
    )
    part.__dict__["option_charts"] = OptionCharts(
        conn=part.session.conn,
        clock=clock,
        closes=part.settings.derivatives_close,
        rest=lambda: rest,
        master=lambda: part.master,
        spot=lambda index: part.resolved[index].atm,
        index_key=lambda index: part.resolved[index].spot.instrument_key,
        live_feed=True,
    )


def test_a_view_of_an_expiry_never_fetched_is_empty_and_says_so(
    client: TestClient, path: str
) -> None:
    body = client.get(path).json()
    current = nse(client).resolved["NIFTY"].options_expiry.isoformat()
    assert (body["expiry"], body["expiries"][0], len(body["expiries"])) == (current, current, 2)
    assert (body["fetched"], body["data_to"], body["lines"]) == (False, None, [])
    assert body["index_line"] is None
    assert body["refresh_block"] == LIVE_ONLY  # the synthetic feed
    refused = client.post(f"{path}/refresh")
    assert (refused.status_code, refused.json()["detail"]) == (409, LIVE_ONLY)


def test_a_refresh_answers_with_the_chart_and_a_view_shows_the_same(
    client: TestClient, path: str
) -> None:
    _fetches_from(client, History())
    got = client.post(f"{path}/refresh", params={"side": "PE"})
    assert got.status_code == 200, got.text
    body = got.json()
    assert (body["fetched"], body["side"], len(body["lines"])) == (True, "PE", 10)
    assert body["index_line"]["c"] == [101.0]
    assert client.get(path, params={"side": "PE"}).json() == body


def test_what_does_not_exist_is_a_404(client: TestClient, path: str) -> None:
    assert client.get("/api/option-chart/GOLD").status_code == 404
    far = (date.today() + timedelta(days=900)).isoformat()
    assert client.get(path, params={"expiry": far}).status_code == 404
    assert client.post(f"{path}/refresh", params={"expiry": far}).status_code == 404
