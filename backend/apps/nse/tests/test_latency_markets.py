"""What counts as a measure of the NIFTY price's delay to the page (spec §13)."""

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.market.stats import SENSEX_KEY
from tradedisha.testsupport.app import app_state, frame_after


def _n(client: TestClient, name: str) -> int:
    return app_state(client).latency.summary(name).n


def test_a_sensex_only_quotes_frame_is_not_a_spot_measure(client: TestClient) -> None:
    frame = frame_after(client, Tick(key=SENSEX_KEY, ts=epoch_ms_now(), ltp=80_911.05), "quotes")
    assert "lat" not in frame
    assert _n(client, "in_to_out_spot") == 0
