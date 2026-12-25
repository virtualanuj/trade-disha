"""MCX and spot prices measured like NSE's (spec §13): the same hops, suffixed by market, from the
tick bus to the page's frame."""

from fastapi.testclient import TestClient

from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, frame_after, publish
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.mcx import with_bullion

GOLD = "MCX_FO|495213"  # the near GOLD future in the bullion test master


def _with_spot(client: TestClient) -> None:
    assert client.portal is not None
    client.portal.call(
        bullion_of(app_state(client).session).attach_world,
        WorldTracker({"gold": "XAUUSD"}, "cTrader (demo)"),
    )


def _n(client: TestClient, name: str) -> int:
    return app_state(client).latency.summary(name).n


def test_mcx_and_spot_ticks_record_their_own_source_delay(client: TestClient) -> None:
    with_bullion(client)
    _with_spot(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD, ts=now - 30, ltp=134_914.0), t_in=now)
    publish(client, Tick(key="CT|XAUUSD", ts=now - 400, ltp=2600.0), t_in=now)
    publish(client, Tick(key="NCD_FO|1", ts=now - 5, ltp=83.2), t_in=now)  # macro: not measured

    lat = app_state(client).latency
    assert lat.summary("src_to_in_mcx").p50 == 30
    assert lat.summary("src_to_in_spot").p50 == 400
    assert lat.summary("src_to_in_mcx").n == 1  # the currency tick is in neither


def test_an_mcx_tick_tags_its_bullion_frame_and_times_it(client: TestClient) -> None:
    with_bullion(client)
    frame = frame_after(client, Tick(key=GOLD, ts=epoch_ms_now(), ltp=134_914.0), "bullion")
    assert frame["lat"] == "mcx"
    assert _n(client, "in_to_out_mcx") == 1


def test_a_spot_tick_tags_its_quotes_frame_and_times_it(client: TestClient) -> None:
    _with_spot(client)
    frame = frame_after(client, Tick(key="CT|XAUUSD", ts=epoch_ms_now(), ltp=2600.0), "quotes")
    assert frame["lat"] == "spot"
    assert _n(client, "in_to_out_spot") == 1
