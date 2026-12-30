"""GOLDM and SILVERM as markets of their own: own candles, bias, signals and trades."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, on_loop, publish, stand_in
from tradedisha.testsupport.bullion import (
    EXPIRY,
    GOLD_KEY,
    GOLDM_KEY,
    ahead,
    at,
    bullion_bias,
    bullion_contracts,
    bullion_of,
)
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.trade.paper_trade import PaperError


def _tracker(*, minis: bool = True, expiry: date = EXPIRY) -> BullionTracker:
    return BullionTracker(bullion_contracts(minis=minis, expiry=expiry))


def _harness(tmp_path: Path, *, minis: bool = True) -> PaperHarness:
    return PaperHarness(tmp_path, now=at(20, 1, 20), tracker=_tracker(minis=minis))


# -- signals and trades ----------------------------------------------------------------------


def test_a_gold_mini_signal_trades_the_mini_with_its_lots_at_golds_margin(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path)
    h.bullion(goldm_lots=3)
    h.quote(GOLDM_KEY, 135_010.0)
    h.evaluate("GOLDM", 0.7)
    s = h.engine.active["GOLDM"]
    assert (s.index, s.instrument_key, s.lot_size, s.entry_price) == (
        "GOLDM",
        GOLDM_KEY,
        10,
        135_010.0,
    )
    t = h.paper.open(s.id)
    assert (t.index, t.instrument_key, t.lots, t.qty) == ("GOLDM", GOLDM_KEY, 3, 30)
    assert t.slippage == 0.0
    h.now += 5_000
    h.tick(GOLD_KEY, 136_000.0)  # the full contract plays no part
    assert t.id in h.paper.open_trades
    h.tick(GOLDM_KEY, t.target_price)
    assert h.trades[-1].exit_reason == "TARGET"


def test_gold_and_its_mini_can_hold_opposite_signals(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.quote(GOLD_KEY, 135_000.0)
    h.quote(GOLDM_KEY, 135_010.0)
    h.evaluate("GOLD", 0.7)
    h.evaluate("GOLDM", -0.7)
    assert h.engine.active["GOLD"].direction == "BUY_FUT"
    assert h.engine.active["GOLDM"].direction == "SELL_FUT"
    gold = h.paper.open(h.engine.active["GOLD"].id)
    mini = h.paper.open(h.engine.active["GOLDM"].id)
    assert (gold.instrument_key, mini.instrument_key) == (GOLD_KEY, GOLDM_KEY)


def test_without_its_mini_a_metal_has_no_mini_market(tmp_path: Path) -> None:
    h = _harness(tmp_path, minis=False)
    with pytest.raises(PaperError) as e:
        h.paper.quote_manual("GOLDM", "BUY_FUT", None)
    assert e.value.not_found


def test_a_mini_by_hand_defaults_to_its_lots_and_blocks_its_metals_margin(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path)
    h.bullion(goldm_lots=3)
    h.quote(GOLDM_KEY, 135_000.0)
    q = h.paper.quote_manual("GOLDM", "SELL_FUT", None)
    assert (q.instrument_key, q.lots, q.qty, q.refusal) == (GOLDM_KEY, 3, 30, None)
    assert q.cost is not None
    # GOLD's 10 %, and the charges going in
    assert q.needed == pytest.approx(0.10 * 135_000.0 * 30 + (q.entry_charges or 0.0))
    t = h.paper.open_manual("GOLDM", "SELL_FUT", None, lots=5)
    assert (t.index, t.instrument_key, t.lots, t.qty) == ("GOLDM", GOLDM_KEY, 5, 50)
    assert t.is_manual


@pytest.mark.parametrize(
    ("index", "contract", "found"),
    [
        ("GOLDM", None, True),
        ("GOLDM", "GOLDM", True),
        ("GOLD", None, True),
        ("GOLD", "GOLDM", False),  # a mini is its own market now
        ("SILVER", "GOLDM", False),
    ],
)
def test_the_contract_is_the_index(
    tmp_path: Path, index: str, contract: str | None, found: bool
) -> None:
    h = _harness(tmp_path)
    if found:
        assert h.paper.quote_manual(index, "BUY_FUT", None, contract=contract).index == index
    else:
        with pytest.raises(PaperError) as e:
            h.paper.quote_manual(index, "BUY_FUT", None, contract=contract)
        assert e.value.not_found


@pytest.mark.parametrize("lots", [0, 101])
def test_lots_outside_one_to_a_hundred_are_refused(tmp_path: Path, lots: int) -> None:
    h = _harness(tmp_path)
    h.quote(GOLDM_KEY, 135_000.0)
    q = h.paper.quote_manual("GOLDM", "BUY_FUT", None, lots=lots)
    assert q.refusal == "lots must be 1 to 100"


# -- through the API ---------------------------------------------------------------------


def test_minis_through_the_api(client: TestClient) -> None:
    td = app_state(client)
    stand_in(bullion_of(td.session), "live", lambda: True)
    expiry = ahead(td)
    bullion_of(td.session).attach(_tracker(expiry=expiry))
    desk = bullion_of(td.session).desk
    assert desk is not None
    cur = td.params.current.params
    b = cur.section(BullionParams)
    more = b.model_copy(update={"bullion": b.bullion.model_copy(update={"goldm_lots": 3})})
    on_loop(client, td.params.save, cur.with_section("bullion", more), "minis")
    publish(client, Tick(key=GOLDM_KEY, ts=epoch_ms_now(), ltp=135_010.0))

    metals = client.get("/api/bullion").json()["metals"]
    assert [m["metal"] for m in metals] == ["GOLD", "GOLDM", "SILVER", "SILVERM"]
    assert (metals[1]["ltp"], metals[1]["point_value"]) == (135_010.0, 10)

    q = client.get("/api/paper-trades/ticket?index=GOLDM&direction=BUY_FUT&lots=2")
    assert q.status_code == 200, q.text
    assert (q.json()["instrument_key"], q.json()["lots"], q.json()["qty"]) == (GOLDM_KEY, 2, 20)

    now = epoch_ms_now()
    on_loop(client, desk.signals.on_bias, bullion_bias("GOLDM", now - 60_000, 0.8), now)
    active = {s["index"]: s for s in client.get("/api/signals/active").json()}
    assert active["GOLDM"]["trade"] == {
        "contract": "GOLDM",
        "trading_symbol": f"GOLDM FUT {expiry:%d %b %y}".upper(),
        "lots": 3,
        "qty": 30,
    }
    t = client.post("/api/paper-trades", json={"signal_id": active["GOLDM"]["id"]})
    assert t.status_code == 201, t.text
    assert (t.json()["index"], t.json()["instrument_key"], t.json()["lots"]) == (
        "GOLDM",
        GOLDM_KEY,
        3,
    )
    assert client.get("/api/chart/GOLDM", params={"interval": "1m"}).status_code == 200
