"""Outcomes reach the API: on each signal, and summed up in the scorecard."""

from typing import Any

from fastapi.testclient import TestClient

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import feed_session, publish, wait_until
from tradedisha.testsupport.nse import fire_index_signal, fire_shadow_signal, hold_option_prices


def test_signal_carries_its_outcome_and_the_scorecard_counts_it(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)

    fresh = client.get(f"/api/signals/{sid}").json()
    assert fresh["outcome"]["result"] == "open"
    assert fresh["outcome"]["final"] is False

    target = fresh["target_price"] + 1
    now = feed_session(client).clock.now_ms()
    publish(client, Tick(key=fresh["instrument_key"], ts=now, ltp=target))

    hit = client.get(f"/api/signals/{sid}").json()["outcome"]
    assert hit["result"] == "target"
    assert hit["best_price"] == target
    assert hit["best_pct"] > 0
    listed = client.get("/api/signals").json()
    assert [s["outcome"]["result"] for s in listed if s["id"] == sid] == ["target"]

    rows = {r["scope"]: r for r in client.get("/api/signals/scorecard").json()}
    assert (rows["all"]["rule"], rows["all"]["shadow"]) == ("minute_close", False)
    assert rows["all"]["signals"] >= 1
    assert rows["NIFTY"]["target_pct"] == 100.0
    assert client.get("/api/signals/scorecard?index=finnifty").json() == []


def test_scorecard_takes_a_date_range(client: TestClient) -> None:
    assert client.get("/api/signals/scorecard?from=2020-01-01&to=2020-01-31").json() == []
    assert client.get("/api/signals/scorecard?from=2020-02-01&to=2020-01-01").status_code == 422


def test_shadow_signal_is_listed_and_scored_but_never_active_or_tradable(
    client: TestClient,
) -> None:
    hold_option_prices(client)
    sid = fire_shadow_signal(client)

    assert all(s["id"] != sid for s in client.get("/api/signals/active").json())
    listed = next(s for s in client.get("/api/signals").json() if s["id"] == sid)
    assert (listed["shadow"], listed["entry_mode"]) == (True, "trigger")
    assert listed["flow_score"] == 0.9
    assert listed["entry_price"] == listed["entry_ask"]
    assert listed["outcome"]["result"] == "open"

    refused = client.post("/api/paper-trades", json={"signal_id": sid})
    assert refused.status_code == 409
    assert "shadow" in refused.json()["detail"]

    rows = client.get("/api/signals/scorecard").json()
    assert ("trigger", True, "all") in {(r["rule"], r["shadow"], r["scope"]) for r in rows}


def test_flow_readings_are_served(client: TestClient) -> None:
    def readings() -> dict[str, Any]:
        return {f["index"]: f for f in client.get("/api/flow").json()}

    # readings are taken once a second; the first sees almost nothing of the book
    wait_until(lambda: readings().get("NIFTY", {}).get("fut_book") is not None, what="a book")
    flow = readings()

    assert set(flow) == {"NIFTY"}
    assert -1 <= flow["NIFTY"]["score"] <= 1
    assert flow["NIFTY"]["fut_book"] is not None
    assert flow["NIFTY"]["live"] is False  # the trigger is the shadow rule by default


def test_an_index_signal_carries_both_market_keys(client: TestClient) -> None:
    """Each market fills its own field (E77.1); every signal still carries both keys."""
    hold_option_prices(client)
    sid = fire_index_signal(client)
    got = client.get(f"/api/signals/{sid}").json()
    assert got["outcome"] is not None
    assert "trade" in got
    assert got["trade"] is None
    assert got["live"] is not None  # active: the index part's live levels


def test_fixed_signal_paths_are_not_read_as_an_id(client: TestClient) -> None:
    """The markets' fixed paths are registered before `/signals/{signal_id}`."""
    assert isinstance(client.get("/api/signals/scorecard").json(), list)
    assert isinstance(client.get("/api/flow").json(), list)
    assert client.get("/api/signals/no-such-id").status_code == 404
