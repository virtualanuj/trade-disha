"""The Live Feeds drawer's raw feed: every tick, all fields, on `/ws/raw`."""

import json

from fastapi.testclient import TestClient

from tradedisha.core.api.schemas import RawTickOut
from tradedisha.testsupport.app import app_state, raw_ticks
from tradedisha.testsupport.nse import nse_of

GROUPS = ["NIFTY", "Shares", "MCX", "Macro", "cTrader", "Coinbase", "Other"]


def test_hello_names_the_groups_then_ticks_stream_with_every_field(client: TestClient) -> None:
    td = app_state(client)
    nifty = nse_of(td.session).resolved["NIFTY"]
    with client.websocket_connect("/ws/raw") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "raw_hello"
        assert hello["payload"]["groups"] == GROUPS
        assert hello["payload"]["provider"] == "synthetic"
        rows = raw_ticks(ws, 200)

    assert set(rows[0]) == set(RawTickOut.model_fields)
    assert all(r["t_in"] >= r["ts"] - 60_000 for r in rows)
    assert {r["source"] for r in rows} == {"synthetic"}  # one stand-in serves every feed
    by_key = {r["key"]: r for r in rows}
    spot = by_key.get(nifty.spot.instrument_key)
    if spot is not None:  # the synthetic feed ticks every key, but not every 250 ms
        assert (spot["name"], spot["group"]) == (nifty.spot.trading_symbol, "NIFTY")
    options = [r for r in rows if r["key"] in {p.ce.instrument_key for p in nifty.strikes}]
    assert all(r["group"] == "NIFTY" for r in options)
    assert {r["group"] for r in rows} <= set(GROUPS)
