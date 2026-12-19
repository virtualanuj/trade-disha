"""The rates strip's market-wide quotes (SENSEX): the keys, the API and the `quotes` frame."""

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.market.stats import SENSEX_KEY, market_wide_keys
from tradedisha.testsupport.app import next_frame, publish, read_hello
from tradedisha.testsupport.settings import FullSettings


def test_sensex_is_a_market_wide_key_on_the_live_feed() -> None:
    assert SENSEX_KEY == "BSE_INDEX|SENSEX"
    assert SENSEX_KEY in market_wide_keys(FullSettings(_env_file=None, feed_provider="upstox"))
    assert SENSEX_KEY in market_wide_keys(FullSettings(_env_file=None, feed_provider="replay"))


def test_quotes_api_follows_the_ticks(client: TestClient) -> None:
    assert client.get("/api/quotes").json() == [
        {
            "name": "SENSEX",
            "ltp": None,
            "prev_close": None,
            "change": None,
            "change_pct": None,
            "updated_ts": None,
            "day_high": None,
            "day_low": None,
            "ago_5m": None,
        }
    ]
    now = epoch_ms_now()
    publish(client, Tick(key=SENSEX_KEY, ts=now, ltp=80_911.05, close_prev=80_605.95))
    [q] = client.get("/api/quotes").json()
    assert (q["ltp"], q["change_pct"], q["updated_ts"]) == (80_911.05, 0.38, now)


def test_a_sensex_tick_sends_a_quotes_frame(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        assert [q["name"] for q in hello["payload"]["quotes"]] == ["SENSEX"]
        publish(client, Tick(key=SENSEX_KEY, ts=epoch_ms_now(), ltp=80_911.05))
        frame = next_frame(ws, "quotes")

    assert frame["payload"][0]["ltp"] == 80_911.05
    assert isinstance(frame["t_src"], int)
