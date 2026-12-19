"""MCX options in the running app (E53): the votes the contracts read, and the `bullion_chain`
frame for the panel."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.bullion.market.chain import BullionChains
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.testsupport.app import app_state, next_frame, publish, read_hello
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.bullion_options import silver_chain
from tradedisha.testsupport.mcx_options import T0, opt_tick, option_key

VOTES = ("option_pcr", "option_walls", "option_skew")


def test_goldm_and_silverm_read_their_metal_s_options(client: TestClient) -> None:
    td = app_state(client)
    s = td.session
    assert bullion_of(s).option_votes("SILVERM", T0) == []  # no chains loaded
    bullion_of(s).chains = BullionChains({"SILVER": silver_chain(31)})
    upto = T0 + 30 * MINUTE_MS
    rows = bullion_of(s).option_votes("SILVERM", upto)
    assert [r.name for r in rows] == list(VOTES)
    assert rows[0].quality == "ok"  # 31 minutes recorded: the 30-minute window reads
    assert all(r.info is not None and r.info.source.startswith("SILVER options") for r in rows)
    assert bullion_of(s).option_votes("GOLD", upto) == []  # no GOLD chain


def test_hello_carries_the_chains_and_an_option_tick_pushes_a_frame(client: TestClient) -> None:
    td = app_state(client)
    assert client.portal is not None
    chains = BullionChains({"SILVER": silver_chain()})

    def attach() -> None:
        bullion_of(td.session).attach_options(chains)

    client.portal.call(attach)
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        [sent] = hello["payload"]["bullion_chains"]
        assert sent["metal"] == "SILVER"
        tick = opt_tick(T0 + 40 * MINUTE_MS, "CE", 240_000.0, 5_100.0, oi=140)
        publish(client, tick, T0)
        frame = next_frame(ws, "bullion_chain")
    [silver] = frame["payload"]
    atm = next(r for r in silver["rows"] if r["strike"] == 240_000.0)
    assert atm["call"]["ltp"] == 5_100.0
    assert option_key("CE", 240_000.0) in chains.keys
