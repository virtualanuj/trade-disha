"""The synthetic feed plays MCX bullion and macro too (enhancement 77, E77.3), so the MCX
tabs and NIFTY's macro group work without the market, at any hour."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from datetime import time

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.market.chain import feed_iv_pct
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import feed_session, wait_until
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings

MARKETS = ("GOLD", "GOLDM", "SILVER", "SILVERM")


@pytest.fixture
def mcx_client(settings: FullSettings) -> Iterator[TestClient]:
    with TestClient(create_app(settings.model_copy(update={"synthetic_mcx": True}))) as c:
        yield c


def test_bullion_and_macro_load_from_generated_contracts(mcx_client: TestClient) -> None:
    s = feed_session(mcx_client)
    b, m, chains = bullion_of(s).tracker, macro_of(s).tracker, bullion_of(s).chains
    assert b is not None
    assert m is not None
    assert tuple(b.contracts) == MARKETS
    assert set(m.contracts) == {"usdinr", "crude", "gold", "silver"}
    assert m.contracts["gold"].instrument_key == b.near_key("GOLD")
    assert chains is not None
    assert set(chains.chains) == {"GOLD", "SILVER"}
    assert nse_of(s).gift is None  # GIFT Nifty is fetched live only
    keys = s.subscription_keys()
    assert len(keys) == len(set(keys))


def test_one_key_has_one_walk(mcx_client: TestClient) -> None:
    """The gold and silver near futures are bullion's walk, never also macro's."""
    s = feed_session(mcx_client)
    walked: set[str] = set()
    universes = [*bullion_of(s).universes(walked), *macro_of(s).universes(walked)]
    sources: Counter[str] = Counter()
    for u in universes:
        sources.update([u.fut_key, *(k for k, _ in u.linked)])
    assert max(sources.values()) == 1
    assert {u.index for u in universes} == {"GOLD", "SILVER", "USDINR", "CRUDEOIL"}


def test_every_market_prices_and_bullion_is_live_at_any_hour(mcx_client: TestClient) -> None:
    s = feed_session(mcx_client)
    b, m = bullion_of(s).tracker, macro_of(s).tracker
    assert b is not None
    assert m is not None
    wait_until(lambda: all(b.ltp(x) is not None for x in MARKETS), what="every MCX market")
    wait_until(lambda: all(m.last_tick_ts(n) is not None for n in m.contracts), what="macro")
    status = bullion_of(s).status()
    assert status is not None
    assert status[0] == "live"  # hours are not enforced on the synthetic feed
    assert bullion_of(s).live()
    r = mcx_client.get("/api/bullion")
    assert r.status_code == 200
    assert [x["metal"] for x in r.json()["metals"]] == list(MARKETS)


def test_the_options_send_iv_as_the_live_mcx_feed_does(mcx_client: TestClient) -> None:
    """Upstox sends an MCX option's IV as a fraction (0.22 for 22 %), and the chain reads
    it so: a synthetic option's IV must come out as a plausible percentage."""
    s = feed_session(mcx_client)
    chains = bullion_of(s).chains
    assert chains is not None
    gold = chains.chains["GOLD"]
    assert gold.series is not None
    keys = [i.instrument_key for p in gold.series.pairs for i in (p.ce, p.pe)]
    wait_until(lambda: any(gold.latest(k) is not None for k in keys), what="a GOLD option")
    ivs = [iv for k in keys if (iv := feed_iv_pct(gold.latest(k))) is not None]
    assert ivs
    assert all(5 < iv < 100 for iv in ivs)


def test_a_gold_future_opens_by_hand(mcx_client: TestClient) -> None:
    b = bullion_of(feed_session(mcx_client)).tracker
    assert b is not None
    wait_until(lambda: b.ltp("GOLD") is not None, what="a GOLD price")
    q = mcx_client.get("/api/paper-trades/ticket?index=GOLD&direction=BUY_FUT").json()
    assert q["refusal"] is None
    r = mcx_client.post("/api/paper-trades/manual", json={"index": "GOLD", "direction": "BUY_FUT"})
    assert r.status_code == 201, r.text
    assert r.json()["manual"] is True


def test_with_hours_enforced_mcx_is_quiet_outside_them(settings: FullSettings) -> None:
    """MCX never opens (open = close), so its walks stay quiet while NIFTY ticks."""
    shut = settings.model_copy(
        update={
            "synthetic_mcx": True,
            "enforce_signal_hours": True,
            "mcx_open": time(0, 0),
            "mcx_close": time(0, 0),
        }
    )
    with TestClient(create_app(shut)) as c:
        s = feed_session(c)
        b = bullion_of(s).tracker
        assert b is not None
        wait_until(lambda: nse_of(s).last_index_tick_ts is not None, what="NIFTY ticks")
        first = nse_of(s).last_index_tick_ts
        wait_until(
            lambda: (nse_of(s).last_index_tick_ts or 0) > (first or 0) + 200, what="more ticks"
        )
        assert b.last_tick_ts is None
        status = bullion_of(s).status()
        assert status is not None
        assert status[0] in ("closed", "holiday")


def test_off_the_synthetic_feed_is_nifty_alone(client: TestClient) -> None:
    s = feed_session(client)
    assert bullion_of(s).tracker is None
    assert macro_of(s).tracker is None
