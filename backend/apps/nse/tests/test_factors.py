"""Factor switches over the API: a flip is a new version, and the next bias follows it."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.parameters.model import switched_off
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.app import app_state, next_frame, on_loop, read_hello
from tradedisha.testsupport.nse import nse_of

# -- the model -----------------------------------------------------------------------


OFF_AT_FIRST = {"iv_change", "fii_activity", "dii_activity"}  # NIFTY's


# -- over the API and into the bias ----------------------------------------------------


def test_the_api_flips_a_factor_and_announces_the_version(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        r = client.put("/api/parameters/factors/NIFTY/ema_cross", json={"enabled": False})
        assert r.status_code == 200
        assert (r.json()["version"], r.json()["tag"]) == (2, "Factor NIFTY.ema_cross: off")
        assert r.json()["params"]["nse"]["factors"]["ema_cross"] == "off"
        frame = next_frame(ws, "parameters")
    assert frame["payload"]["version"] == 2
    td = app_state(client)
    assert (
        switched_off(td.session.params().section(NseParams).factors) == {"ema_cross"} | OFF_AT_FIRST
    )


def test_the_next_bias_leaves_out_a_factor_switched_off(client: TestClient) -> None:
    client.put("/api/parameters/factors/NIFTY/pcr", json={"enabled": False})
    td = app_state(client)
    engine = nse_of(td.session).bias
    assert engine is not None
    on_loop(client, engine.evaluate, "NIFTY", 0)
    nifty = {c.result.name: c for c in engine.latest["NIFTY"].bias.contributions}
    assert (nifty["pcr"].enabled, nifty["pcr"].weight) == (False, 0.0)
    assert nifty["ema_cross"].enabled
