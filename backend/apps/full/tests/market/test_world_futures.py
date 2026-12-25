"""The world's gold and silver futures from Coinbase in the running app: found and
streamed beside the spot prices, a side market, on the page, and read by the bias only when
asked to be."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.market import part as part_mod
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.world import WorldTracker
from tradedisha.bullion.parameters import BullionParams
from tradedisha.coinbase.connection import CoinbaseConnection
from tradedisha.coinbase.rest import CoinbaseRest
from tradedisha.core.connections import METAL_FUTURES, FuturesContract, bindings
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.core.market.session import Session
from tradedisha.macro.market.tracker import MacroTracker
from tradedisha.nse.config import NseSettings
from tradedisha.testsupport.app import app_state, on_loop, publish, wait_until
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.coinbase import FakeSocket, Rest, candle, product, ticker
from tradedisha.testsupport.macro import macro_contracts, macro_of
from tradedisha.testsupport.mcx import with_bullion
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.replay import replay_recorded
from tradedisha.testsupport.settings import FullSettings

GOLD, SILVER = "CB|GOL-27JAN27", "CB|SLR-24FEB27"
MCX_GOLD, USDINR = "MCX_FO|495213", "NCD_FO|1"
CONTRACTS = {
    "gold": FuturesContract("GOL-27JAN27", date(2027, 1, 27), 3607.5),
    "silver": FuturesContract("SLR-24FEB27", date(2027, 2, 24), None),
}


def _session(client: TestClient) -> Session:
    return app_state(client).session


def _attach(client: TestClient) -> WorldTracker:
    assert client.portal is not None
    b = bullion_of(_session(client))
    client.portal.call(b.attach_futures, CONTRACTS, "Coinbase")
    assert b.futures is not None
    return b.futures


def _attach_spot(client: TestClient) -> WorldTracker:
    assert client.portal is not None
    spot = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, "cTrader (demo)")
    client.portal.call(bullion_of(_session(client)).attach_world, spot)
    return spot


def _quotes(client: TestClient) -> dict[str, dict[str, Any]]:
    return {q["name"]: q for q in client.get("/api/quotes").json()}


def _coinbase(client: TestClient, server: Rest, sockets: list[FakeSocket]) -> CoinbaseConnection:
    """The app's Coinbase on a fake server, bound beside the synthetic feed."""
    s = _session(client)
    conn = s.connections["coinbase"]
    assert isinstance(conn, CoinbaseConnection)
    conn.rest = CoinbaseRest(transport=server.transport)

    async def factory(_: str) -> FakeSocket:
        return sockets.pop(0) if sockets else FakeSocket(hold=True)

    conn.socket_factory = factory
    s.bind(METAL_FUTURES, conn)
    return conn


# -- finding the contracts and streaming them -----------------------------------------


def _far(code: str, volume: str) -> dict[str, Any]:
    return product(code, "27JAN99", "2099-01-27T18:30:00Z", volume, settlement="3607.5")


def test_the_contracts_are_found_backfilled_and_streamed(client: TestClient) -> None:
    b = bullion_of(_session(client))
    now = _session(client).clock.now_ms()
    minute = now - now % MINUTE_MS
    server = Rest(
        products=[_far("GOL", "15"), _far("SLR", "9")],
        candles=[candle(minute - i * MINUTE_MS, 3600) for i in range(1, 30)],
    )
    live = FakeSocket([ticker("GOL-27JAN99", "3604", "3605")], hold=True)
    conn = _coinbase(client, server, [live])
    assert client.portal is not None
    client.portal.call(b.find_futures, conn)
    wait_until(lambda: _quotes(client).get("GOL-27JAN99", {}).get("ltp") == 3604.5)

    assert b.futures is not None
    assert len(b.futures.candles.closed("CB|GOL-27JAN99")) >= 29
    quote = _quotes(client)["GOL-27JAN99"]
    assert (quote["prev_close"], quote["change"]) == (3607.5, -3.0)
    assert live.sent[0]["product_ids"] == ["GOL-27JAN99-CDE", "SLR-27JAN99-CDE"]
    connections = {c["name"]: c for c in client.get("/api/health").json()["connections"]}
    assert connections["coinbase"]["state"] == "connected"
    assert connections["coinbase"]["roles"] == ["metal_futures"]


def test_it_asks_again_until_coinbase_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Rest(products=[_far("GOL", "15")])
    server.failing = True
    waits: list[float] = []

    async def sleep(s: float) -> None:
        waits.append(s)
        server.failing = len(waits) < 3

    monkeypatch.setattr(part_mod, "_pause", sleep)
    conn = _coinbase(client, server, [])
    b = bullion_of(_session(client))
    assert client.portal is not None
    client.portal.call(b.find_futures, conn)
    assert waits == [60.0, 60.0, 60.0]
    assert b.futures is not None
    assert b.futures.symbols == {"gold": "GOL-27JAN99"}


def test_the_role_is_bound_by_a_setting(tmp_path: Path) -> None:
    s = NseSettings(_env_file=None, data_dir=tmp_path)
    assert bindings(s, ["upstox", "ctrader", "coinbase"])[METAL_FUTURES] == "coinbase"
    off = s.model_copy(update={"metal_futures": ""})
    assert METAL_FUTURES not in bindings(off, ["upstox", "ctrader", "coinbase"])


def test_only_the_live_feed_looks_for_futures(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = _session(client)
    b = bullion_of(s)
    assert b.tasks() == []  # synthetic
    monkeypatch.setattr(s.settings, "feed_provider", "upstox")
    (task,) = b.tasks()
    task.close()
    monkeypatch.setattr(s.settings, "metal_futures", "")
    assert b.tasks() == []


# -- a side market ---------------------------------------------------------------------


def test_the_ticks_are_recorded_with_bullion_and_never_reach_the_index(client: TestClient) -> None:
    s = _session(client)
    _attach(client)
    assert s.is_side_market(GOLD)
    now = s.clock.now_ms()
    publish(client, Tick(GOLD, now, 3604.5), now)
    assert client.portal is not None
    client.portal.call(s.bullion_tick_store.flush)
    n = s._conn.execute("SELECT COUNT(*) FROM bullion_ticks WHERE key = ?", (GOLD,)).fetchone()
    assert n[0] == 1
    assert nse_of(s).candles.current(GOLD) is None
    assert bullion_of(s).latency_market(GOLD) is None  # the spot figures stay spot's


def test_the_data_drawer_names_and_groups_them(client: TestClient) -> None:
    from tradedisha.core.api.raw import instrument_groups, instrument_names  # noqa: PLC0415

    _attach_spot(client)
    _attach(client)
    s = _session(client)
    assert instrument_names(s)[GOLD] == "GOL-27JAN27"
    groups = instrument_groups(s)
    assert (groups[GOLD], groups["CT|XAUUSD"]) == ("Coinbase", "cTrader")


# -- on the page -------------------------------------------------------------------------


def test_spot_and_futures_are_quoted_side_by_side(client: TestClient) -> None:
    with_bullion(client)
    _attach_spot(client)
    assert client.get("/api/bullion").json()["futures"] == {}
    _attach(client)
    now = _session(client).clock.now_ms()
    publish(client, Tick("CT|XAUUSD", now, 3590.0), now)
    publish(client, Tick(GOLD, now, 3604.5), now)
    quotes = _quotes(client)
    assert (quotes["XAUUSD"]["ltp"], quotes["GOL-27JAN27"]["ltp"]) == (3590.0, 3604.5)
    assert client.get("/api/bullion").json()["futures"] == {
        "gold": "GOL-27JAN27",
        "silver": "SLR-24FEB27",
    }


def test_mcx_is_compared_with_the_spot_price_and_with_the_future(client: TestClient) -> None:
    with_bullion(client)
    _attach_spot(client)
    _attach(client)
    assert client.portal is not None
    client.portal.call(macro_of(_session(client)).attach, MacroTracker(macro_contracts()))
    now = app_state(client).clock.now_ms()
    publish(client, Tick(MCX_GOLD, now, 116_150.0))
    publish(client, Tick(USDINR, now, 100.0))
    publish(client, Tick("CT|XAUUSD", now, 3110.34768))

    def gold() -> dict[str, Any]:
        rows = client.get("/api/bullion").json()["metals"]
        return next(dict(m) for m in rows if m["metal"] == "GOLD")

    assert gold()["world_future"] is None  # not priced yet
    publish(client, Tick(GOLD, now, 3141.4511568))  # 1 % over spot
    card = gold()
    assert (card["world"]["symbol"], card["world"]["premium_pct"]) == ("XAUUSD", 1.0)
    future = card["world_future"]
    assert (future["symbol"], future["rupees"]) == ("GOL-27JAN27", 116_150.0)
    assert future["premium_pct"] == 0.0


def test_the_future_has_a_chart_with_the_days_recorded_bars(client: TestClient) -> None:
    """Attached after the start, so the day's stored ticks are played into it then."""
    s = _session(client)
    now = s.clock.now_ms()
    ten = now // 10_000 * 10_000 - 20_000
    s.bullion_tick_store.add(Tick(GOLD, ten, 3600.0))
    s.bullion_tick_store.add(Tick(GOLD, ten + 10_000, 3601.0))
    on_loop(client, s.bullion_tick_store.flush)
    assert client.get("/api/chart/GOL-27JAN27").status_code == 404
    _attach(client)
    body = client.get("/api/chart/GOL-27JAN27", params={"interval": "10s"}).json()
    assert ten in [c["t"] for c in body["candles"]]


# -- the vote -------------------------------------------------------------------------------


def _bars(key: str, minute: int, close: float) -> list[Candle]:
    return [
        Candle(key, minute - (20 - i) * MINUTE_MS, close, close, close, close, 0) for i in range(20)
    ]


def _read_the_future(b: BullionMarket, monkeypatch: pytest.MonkeyPatch) -> None:
    p = b.params()
    chosen = p.model_copy(
        update={"bullion": p.bullion.model_copy(update={"world_price": "future"})}
    )
    monkeypatch.setattr(b, "params", lambda: chosen)


def test_the_vote_stays_on_spot_until_the_parameter_says_future(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = bullion_of(_session(client))
    spot, futures = _attach_spot(client), _attach(client)
    now = _session(client).clock.now_ms()
    minute = now - now % MINUTE_MS
    spot.seed("gold", _bars("CT|XAUUSD", minute, 2600.0))
    futures.seed("gold", _bars(GOLD, minute, 2600.0))
    publish(client, Tick("CT|XAUUSD", now, 2603.25), now)  # up 0.125 %: half of full
    publish(client, Tick(GOLD, now, 2574.0), now)  # down 1 %

    assert BullionParams().bullion.world_price == "spot"
    (vote,) = b.world_votes("GOLDM", minute)
    assert vote.name == "world_metal"
    assert vote.score == pytest.approx(0.5)
    assert vote.note.startswith("Spot XAUUSD")

    _read_the_future(b, monkeypatch)
    (vote,) = b.world_votes("GOLDM", minute)
    assert (vote.name, vote.score) == ("world_metal", -1.0)
    assert vote.note.startswith("Future GOL-27JAN27")
    assert vote.info is not None
    assert vote.info.source == "GOL-27JAN27 future · Coinbase"


def test_with_the_future_chosen_and_none_the_vote_warms_up_and_never_reads_spot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = bullion_of(_session(client))
    spot = _attach_spot(client)
    now = _session(client).clock.now_ms()
    minute = now - now % MINUTE_MS
    spot.seed("gold", _bars("CT|XAUUSD", minute, 2600.0))
    publish(client, Tick("CT|XAUUSD", now, 2700.0), now)
    _read_the_future(b, monkeypatch)
    (vote,) = b.world_votes("GOLD", minute)
    assert (vote.quality, vote.score, vote.note) == ("warming", 0.0, "World gold future: no price")


# -- replay ------------------------------------------------------------------------------------


async def test_a_replay_plays_the_contract_recorded_most_that_day(tmp_path: Path) -> None:
    day = date(2026, 11, 12)
    at = ist_ms(day, 19, 0)
    old = [Tick("CB|GOL-27NOV26", at + i * 1_000, 3500.0) for i in range(3)]
    new = [Tick(GOLD, at + i * 10_000, 3600.0 + i) for i in range(30)]
    mcx = [Tick(MCX_GOLD, at + i * 10_000, 135_000.0 + i, volume=i + 1) for i in range(30)]
    session = await replay_recorded(
        tmp_path,
        day,
        nse=[Tick("NSE_INDEX|Nifty 50", ist_ms(day, 15, 29), 25_000.0)],
        side=[*old, *new, *mcx],
        replay_bullion=True,
        replay_date=day,
    )
    futures = bullion_of(session).futures
    assert futures is not None
    assert futures.symbols == {"gold": "GOL-27JAN27"}
    assert futures.last_tick_ts("gold") == new[-1].ts


def test_the_settings_name_each_metals_contracts() -> None:
    codes = FullSettings(_env_file=None).coinbase_codes
    assert codes == {"gold": "GOL", "silver": "SLR"}
