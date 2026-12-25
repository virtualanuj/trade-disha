"""Factor switches over the API: a scope or a factor the app does not have."""

from __future__ import annotations

from fastapi.testclient import TestClient

# -- over the API and into the bias ----------------------------------------------------


def test_the_api_refuses_an_unknown_scope_or_factor(client: TestClient) -> None:
    put = client.put
    unknown = put("/api/parameters/factors/FINNIFTY/pcr", json={"enabled": False})
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == [
        {"field": "factors", "message": "FINNIFTY is not a market of this app"}
    ]
    bad = put("/api/parameters/factors/GOLD/gift_nifty", json={"enabled": False})
    assert bad.status_code == 422
    assert bad.json()["detail"] == [
        {"field": "factors", "message": "GOLD has no factor gift_nifty"}
    ]
    assert client.get("/api/parameters").json()["version"] == 1
