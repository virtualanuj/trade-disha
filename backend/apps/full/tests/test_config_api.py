"""The config over the API: read, edit into a new version, history, revert."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.app import app_state, next_frame, read_hello


def _values(client: TestClient) -> dict[str, Any]:
    params: dict[str, Any] = client.get("/api/parameters").json()["params"]
    return params


def test_parameters_start_at_version_one(client: TestClient) -> None:
    body = client.get("/api/parameters").json()
    assert (body["version"], body["tag"]) == (1, "initial")
    assert body["params"]["nse"]["weights"]["trend"] == 0.5
    assert body["created_ts"] > 0
    assert body["sections"] == [
        {"name": "core", "label": "Shared", "shared": True},
        {"name": "nse", "label": "NIFTY", "shared": False},
        {"name": "shares", "label": "Shares", "shared": False},
        {"name": "bullion", "label": "Bullion", "shared": False},
        {"name": "trade", "label": "Trades", "shared": True},
    ]


def test_schema_lists_every_field_with_help_and_limits(client: TestClient) -> None:
    fields = {f["path"]: f for f in client.get("/api/parameters/schema").json()}
    f = fields["nse.bias.entry_threshold"]
    assert (f["group"], f["key"], f["kind"]) == ("nse.bias", "entry_threshold", "number")
    assert f["label"] == "NIFTY · bias"
    assert (f["gt"], f["le"]) == (0, 1)
    assert f["help"]
    assert fields["nse.signal.entry_mode"]["choices"] == ["minute_close", "trigger"]
    assert fields["nse.signal.expiry_points.NIFTY.target"]["key"] == "expiry_points.NIFTY.target"


def test_schema_carries_the_guide_and_the_seed_default(client: TestClient) -> None:
    values = _values(client)
    values["nse"]["bias"].update({"entry_threshold": 0.7})
    assert client.put("/api/parameters", json={"tag": "t", "params": values}).status_code == 200
    fields = {f["path"]: f for f in client.get("/api/parameters/schema").json()}
    f = fields["nse.bias.entry_threshold"]
    assert f["default"] == 0.65  # the seed's value, not the 0.7 in force
    assert f["higher"]
    assert f["lower"]
    assert f["doc"] == "signal.md §7.2"
    assert fields["nse.signal.entry_mode"]["higher"] is None
    assert fields["nse.signal.last_signal_time"]["default"] == "15:30"


def test_schema_without_a_seed_file_has_no_defaults(client: TestClient) -> None:
    state = app_state(client)
    state.params.seeds = {k: p.with_name("missing.toml") for k, p in state.params.seeds.items()}
    fields = client.get("/api/parameters/schema").json()
    assert fields
    assert all(f["default"] is None for f in fields)


def test_saving_creates_a_version_and_takes_effect(client: TestClient) -> None:
    values = _values(client)
    values["nse"]["weights"].update({"trend": 0.6, "oi": 0.2, "premium": 0.2})
    r = client.put("/api/parameters", json={"tag": "more trend", "params": values})
    assert r.status_code == 200
    assert (r.json()["version"], r.json()["tag"]) == (2, "more trend")
    assert client.get("/api/parameters").json()["params"]["nse"]["weights"]["trend"] == 0.6
    state = app_state(client)
    assert state.params.params.section(NseParams).weights.trend == 0.6
    assert state.session.config_version() == 2


def test_an_invalid_or_untagged_save_is_refused_and_nothing_changes(client: TestClient) -> None:
    values = _values(client)
    weights = {**values["nse"]["weights"], "trend": 0.9}
    bad = {**values, "nse": {**values["nse"], "weights": weights}}
    r = client.put("/api/parameters", json={"tag": "broken", "params": bad})
    assert r.status_code == 422
    assert r.json()["detail"][0]["field"] == "nse.weights"

    nse = {**values["nse"], "bias": {**values["nse"]["bias"], "entry_threshold": 0.7}}
    changed = {**values, "nse": nse}
    r = client.put("/api/parameters", json={"tag": " ", "params": changed})
    assert r.status_code == 422
    assert r.json()["detail"][0]["field"] == "tag"

    r = client.put("/api/parameters", json={"tag": "same", "params": values})
    assert r.status_code == 422
    assert client.get("/api/parameters").json()["version"] == 1


def test_history_and_revert(client: TestClient) -> None:
    values = _values(client)
    values["nse"]["bias"].update({"entry_threshold": 0.7})
    client.put("/api/parameters", json={"tag": "higher bar", "params": values})

    history = client.get("/api/parameters/versions").json()
    assert [(v["version"], v["tag"], v["source"], v["active"]) for v in history] == [
        (2, "higher bar", "edit", True),
        (1, "initial", "seed", False),
    ]
    one = client.get("/api/parameters/versions/1").json()
    assert one["params"]["nse"]["bias"]["entry_threshold"] == 0.65
    assert client.get("/api/parameters/versions/9").status_code == 404

    r = client.post("/api/parameters/versions/1/revert", json={})
    assert r.status_code == 200
    assert (r.json()["version"], r.json()["tag"]) == (3, "Revert to v1")
    assert r.json()["params"]["nse"]["bias"]["entry_threshold"] == 0.65
    newest = client.get("/api/parameters/versions").json()[0]
    assert (newest["source"], newest["reverted_from"], newest["active"]) == ("revert", 1, True)

    r = client.post("/api/parameters/versions/2/revert", json={"tag": "back to 0.7"})
    assert r.json()["tag"] == "back to 0.7"
    assert client.post("/api/parameters/versions/9/revert", json={}).status_code == 422


def test_a_save_is_announced_on_the_websocket(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        assert hello["payload"]["parameters"]["version"] == 1
        values = _values(client)
        values["nse"]["bias"].update({"entry_threshold": 0.7})
        client.put("/api/parameters", json={"tag": "higher bar", "params": values})
        frame = next_frame(ws, "parameters")
        assert (frame["payload"]["version"], frame["payload"]["tag"]) == (2, "higher bar")
        assert frame["payload"]["effective_from_minute_ts"] % 60_000 == 0


def test_a_save_applies_from_the_market_clocks_next_minute(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parameters apply at the next minute close of the market clock (in replay, the
    recorded day's), so that is the minute announced."""
    replayed = 1_795_000_012_345
    td = app_state(client)
    monkeypatch.setattr(td.clock, "now_ms", lambda: replayed)
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        values = _values(client)
        values["nse"]["bias"].update({"entry_threshold": 0.7})
        client.put("/api/parameters", json={"tag": "higher bar", "params": values})
        frame = next_frame(ws, "parameters")
    assert frame["payload"]["effective_from_minute_ts"] == (replayed // 60_000 + 1) * 60_000


def test_each_version_lists_what_it_changed_and_a_revert_asks_for_the_shared_settings(
    client: TestClient,
) -> None:
    values = _values(client)
    values["nse"]["bias"].update({"entry_threshold": 0.7})
    values["trade"]["bank"].update({"opening_balance": 1_000_000})
    client.put("/api/parameters", json={"tag": "higher, richer", "params": values})
    names = {v["version"]: [c["name"] for c in v["changed"]] for v in _history(client)}
    assert names == {2: ["nse", "trade"], 1: ["core", "nse", "shares", "bullion", "trade"]}
    assert _history(client)[0]["changed"] == [
        {"name": "nse", "label": "NIFTY", "shared": False},
        {"name": "trade", "label": "Trades", "shared": True},
    ]

    r = client.post("/api/parameters/versions/1/revert", json={})
    assert r.json()["params"]["nse"]["bias"]["entry_threshold"] == 0.65
    assert r.json()["params"]["trade"]["bank"]["opening_balance"] == 1_000_000  # not asked
    assert [c["name"] for c in _history(client)[0]["changed"]] == ["nse"]
    assert client.post("/api/parameters/versions/1/revert", json={}).status_code == 422

    r = client.post("/api/parameters/versions/1/revert", json={"shared": True})
    assert r.json()["params"]["trade"]["bank"]["opening_balance"] != 1_000_000
    one = client.get("/api/parameters/versions/4").json()
    assert [c["name"] for c in one["changed"]] == ["trade"]


def _history(client: TestClient) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = client.get("/api/parameters/versions").json()
    return rows
