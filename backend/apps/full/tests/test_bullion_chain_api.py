"""The `bullion_chain` frame: a metal's MCX options for the panel (E53)."""

from __future__ import annotations

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.api.chain import bullion_chain_out
from tradedisha.bullion.market.chain import BullionChains, MetalChain
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.api.ws import WsHub
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.mcx_options import (
    FUT,
    OPTIONS,
    T0,
    T0_DAY,
    fut_tick,
    opt_tick,
    option_key,
)

P = BullionParams()


def _chain() -> MetalChain:
    """31 minutes: call OI 100 -> 130 and put OI 120 -> 150 at 240,000; a put wall at
    238,000 and a call wall at 243,000 from the start."""
    c = MetalChain("SILVER", OPTIONS, params=lambda: P)
    c.start(T0_DAY, 240_000.0)
    for i in range(31):
        t = T0 + i * MINUTE_MS
        c.on_tick(fut_tick(t, 240_200.0))
        c.on_tick(opt_tick(t + 1_000, "CE", 240_000.0, 5_000.0, oi=100 + i, iv=0.22))
        c.on_tick(opt_tick(t + 2_000, "PE", 240_000.0, 4_900.0, oi=120 + i, iv=0.215))
        c.on_tick(opt_tick(t + 3_000, "PE", 238_000.0, 3_900.0, oi=900))
        c.on_tick(opt_tick(t + 4_000, "CE", 243_000.0, 3_000.0, oi=800, iv=0.23))
    c.close_through(T0 + 31 * MINUTE_MS)
    return c


def test_the_frame_marks_atm_walls_and_window_change() -> None:
    out = bullion_chain_out(_chain(), P, "SILVER FUT 05 MAR 27")
    assert (out.metal, out.underlying_symbol, out.price, out.atm, out.step) == (
        "SILVER", "SILVER FUT 05 MAR 27", 240_200.0, 240_000.0, 1_000.0
    )  # fmt: skip
    assert out.expiry == date(2026, 12, 28)
    assert (out.put_wall, out.call_wall) == (238_000.0, 243_000.0)
    assert out.minute_ts == T0 + 30 * MINUTE_MS
    assert out.window_minutes == 30
    assert out.rows[0].strike == 230_000.0
    assert len(out.rows) == 21
    atm = next(r for r in out.rows if r.strike == 240_000.0)
    assert (atm.call.ltp, atm.call.oi, atm.call.oi_chg) == (5_000.0, 130, 30)
    assert (atm.put.oi, atm.put.oi_chg) == (150, 30)
    assert [atm.call.iv, atm.put.iv] == pytest.approx([22.0, 21.5])  # percent
    wall = next(r for r in out.rows if r.strike == 238_000.0)
    assert wall.put.iv is not None  # none sent: worked out from the premium
    quiet = next(r for r in out.rows if r.strike == 249_000.0)
    assert (quiet.call.ltp, quiet.call.oi, quiet.call.oi_chg) == (None, None, None)
    assert out.pcr == pytest.approx((150 + 900) / (130 + 800))
    assert out.pcr_change == pytest.approx((150 + 900) / (130 + 800) - (120 + 900) / (100 + 800))
    assert out.skew == pytest.approx(0.5)  # 240,000 only: the others have no pair of IVs
    assert out.updated_ts == T0 + 30 * MINUTE_MS + 4_000


def test_a_chain_with_no_window_yet_sends_its_series_and_no_rows() -> None:
    c = MetalChain("SILVER", OPTIONS, params=lambda: P)
    c.start(T0_DAY, None)
    out = bullion_chain_out(c, P, None)
    assert out.rows == []
    assert out.price is None
    assert out.pcr is None
    assert out.underlying_symbol == FUT  # its key when no tab trades that future


def test_hello_carries_the_chains_and_an_option_tick_pushes_a_frame(client: TestClient) -> None:
    td = app_state(client)
    hub: WsHub = client.app.state.ws_hub  # type: ignore[attr-defined]
    assert client.portal is not None
    chains = BullionChains({"SILVER": _chain()})

    def attach() -> None:
        bullion_of(td.session).attach_options(chains)

    client.portal.call(attach)
    with client.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello"
        [sent] = hello["payload"]["bullion_chains"]
        assert sent["metal"] == "SILVER"
        tick = opt_tick(T0 + 40 * MINUTE_MS, "CE", 240_000.0, 5_100.0, oi=140)
        client.portal.call(td.session.tick_bus.publish, StampedTick(tick, T0))
        for _ in range(600):
            frame = json.loads(ws.receive_text())
            if frame["type"] == "bullion_chain":
                break
        else:
            raise AssertionError("no bullion_chain frame after an option tick")
    [silver] = frame["payload"]
    atm = next(r for r in silver["rows"] if r["strike"] == 240_000.0)
    assert atm["call"]["ltp"] == 5_100.0
    assert option_key("CE", 240_000.0) in chains.keys
    assert hub is not None
