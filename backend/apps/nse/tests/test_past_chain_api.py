"""The past expiries' routes (spec §17.5): a view reads the database, only `fetch` asks the
broker."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainSnapshotMinute
from tradedisha.nse.market.past_chain import LIVE_ONLY, PastChains
from tradedisha.nse.store.chain import ChainMinuteStore
from tradedisha.testsupport.app import on_loop
from tradedisha.testsupport.nse import nse, wait_for_chain


class History:
    """The history of an expired expiry: one minute of everything, at 15:29."""

    def __init__(self) -> None:
        self.asked = 0
        self.fails = False

    def _ask(self) -> None:
        self.asked += 1
        if self.fails:
            raise RuntimeError("HTTP 500")

    async def day(self, key: str, day: date) -> list[Candle]:
        self._ask()
        return [Candle(key, _ms(day, 15, 29), 25_000, 25_000, 25_000, 25_000)]

    async def expired_options(self, underlying_key: str, expiry: date) -> list[Instrument]:
        self._ask()
        return [i for i in build_synthetic_master(expiry) if i.instrument_type in ("CE", "PE")]

    async def expired_minutes(
        self, key: str, expiry: date, first: date, last: date
    ) -> list[HistCandle]:
        self._ask()
        return [HistCandle(key, _ms(last, 15, 29), 10, 11, 9, 10, 65, 1_000)]

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        raise NotImplementedError

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        raise NotImplementedError

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        raise NotImplementedError


def _ms(day: date, hh: int, mm: int) -> int:
    return ist_to_ms(datetime.combine(day, time(hh, mm), tzinfo=IST))


def _record(client: TestClient, day: date, hh: int, mm: int) -> None:
    """The chain on the page, stored as that minute's."""
    part = nse(client)
    assert part.chains is not None
    chain = part.chains.chains["NIFTY"]
    snap = ChainSnapshotMinute(_ms(day, hh, mm), chain.atm, chain.pcr(), chain.max_pain())
    on_loop(client, ChainMinuteStore(part.session.conn).write, chain, snap)


@pytest.fixture
def expiries(client: TestClient) -> tuple[date, date]:
    """The last two past expiries: the newer recorded to its close, the older to the morning."""
    wait_for_chain(client)
    start = nse(client).clock.today() - timedelta(days=30)
    _record(client, start, 10, 0)
    newer, older = on_loop(client, nse(client).past_chains.expiries, "NIFTY")[:2]
    _record(client, older, 11, 0)
    _record(client, newer, 15, 29)
    return newer, older


def _fetches_from(client: TestClient, rest: History) -> None:
    part = nse(client)
    part.__dict__["past_chains"] = PastChains(
        conn=part.session.conn,
        clock=part.clock,
        rest=lambda: rest,
        master=lambda: part.master,
        current=lambda index: part.resolved[index].options_expiry,
        index_key=lambda index: part.resolved[index].spot.instrument_key,
        strike_window=lambda: 2,
        live_feed=True,
    )


def test_the_past_expiries_are_listed_and_a_recorded_one_shows_its_chain(
    client: TestClient, expiries: tuple[date, date]
) -> None:
    newer, older = expiries
    listed = client.get("/api/past-chains/nifty").json()
    assert listed[:2] == [
        {"expiry": newer.isoformat(), "chart": False},
        {"expiry": older.isoformat(), "chart": False},
    ]
    body = client.get(f"/api/past-chains/NIFTY/{newer}").json()
    assert body["blocked"] is None
    assert body["chain"]["expiry"] == newer.isoformat()
    now = client.get("/api/chain/NIFTY").json()
    assert body["chain"].keys() == now.keys()


def test_a_close_not_recorded_says_why_it_cannot_be_fetched(
    client: TestClient, expiries: tuple[date, date]
) -> None:
    path = f"/api/past-chains/NIFTY/{expiries[1]}"
    assert client.get(path).json() == {"chain": None, "blocked": LIVE_ONLY}  # the synthetic feed
    refused = client.post(f"{path}/fetch")
    assert (refused.status_code, refused.json()["detail"]) == (409, LIVE_ONLY)


def test_only_the_fetch_asks_the_broker_and_the_view_then_shows_it(
    client: TestClient, expiries: tuple[date, date]
) -> None:
    rest = History()
    _fetches_from(client, rest)
    path = f"/api/past-chains/NIFTY/{expiries[1]}"
    assert client.get(path).json() == {"chain": None, "blocked": None}
    assert rest.asked == 0
    rest.fails = True
    assert client.post(f"{path}/fetch").status_code == 502
    rest.fails = False
    got = client.post(f"{path}/fetch")
    assert got.status_code == 200, got.text
    assert len(got.json()["chain"]["rows"]) == 5
    asked = rest.asked
    assert client.get(path).json() == got.json()
    assert rest.asked == asked


def test_what_is_no_past_expiry_is_a_404(client: TestClient, expiries: tuple[date, date]) -> None:
    current = nse(client).resolved["NIFTY"].options_expiry
    assert client.get("/api/past-chains/GOLD").status_code == 404
    assert client.get(f"/api/past-chains/NIFTY/{current}").status_code == 404
    assert client.post(f"/api/past-chains/NIFTY/{current}/fetch").status_code == 404
