"""Today's signals in `hello` come without their evidence (enhancement 46).

The page reads a signal's evidence only for the one on offer (the signal card, from
`signals_active`); the "Signals today" list and the chart markers never do. The evidence was
a fifth of a 1.5 MB `hello`, built on the event loop at every connect.
"""

import json

from fastapi.testclient import TestClient

from tradedisha.core.api.signals import SignalBriefOut, SignalOut
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.bullion import GOLD_KEY, M, attach_desk, bullion_bias


def _hello_with_a_signal(client: TestClient) -> dict[str, list[dict[str, object]]]:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    assert client.portal is not None
    tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
    client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
    desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
    with client.websocket_connect("/ws") as ws:
        payload: dict[str, list[dict[str, object]]] = json.loads(ws.receive_text())["payload"]
    return payload


def test_the_signal_on_offer_keeps_its_evidence(client: TestClient) -> None:
    hello = _hello_with_a_signal(client)
    active = {s["index"]: s for s in hello["signals_active"]}
    assert isinstance(active["GOLD"]["breakdown"], dict)


def test_todays_list_has_no_evidence(client: TestClient) -> None:
    hello = _hello_with_a_signal(client)
    today = [s for s in hello["signals_today"] if s["index"] == "GOLD"]
    assert len(today) == 1
    assert "breakdown" not in today[0]
    # everything else the list and the markers read is still there
    active = next(s for s in hello["signals_active"] if s["index"] == "GOLD")
    assert {k: v for k, v in active.items() if k != "breakdown"} == today[0]


def test_the_brief_is_the_signal_less_its_evidence() -> None:
    assert set(SignalOut.model_fields) - set(SignalBriefOut.model_fields) == {"breakdown"}
