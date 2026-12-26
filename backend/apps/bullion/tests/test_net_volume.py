"""Net volume per candle of the MCX futures."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.testsupport.app import publish
from tradedisha.testsupport.bullion import GOLD_KEY, attach_desk, bullion_of
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.volume import minute_of_trades


def test_bullion_candles_carry_net_volume(client: TestClient) -> None:
    td, _ = attach_desk(client)
    assert bullion_of(td.session).tracker is not None
    # a minute still to come: one the clock has passed is closed at once, as it is live by the
    # housekeeping, and the rest of its trades would be late
    t0 = (epoch_ms_now() // M + 2) * M
    for t in minute_of_trades(GOLD_KEY, t0):
        publish(client, t, t.ts)
    (c,) = client.get("/api/bullion/GOLD/candles").json()["candles"]
    assert (c["v"], c["bv"], c["sv"]) == (65, 40, 25)
