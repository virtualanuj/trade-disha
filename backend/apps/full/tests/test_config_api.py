"""The config over the API with every market's section: the first version, what each version
changed, and a revert that asks about the shared settings."""

from typing import Any

from fastapi.testclient import TestClient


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
