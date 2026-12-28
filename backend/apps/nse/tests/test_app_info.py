"""The App pane's routes (spec §2.6): the app, its updates as its deployment tells them, and
the requests the page leaves."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.main import updates_stamp
from tradedisha.testsupport.app import app_state


def _told(client: TestClient, **over: Any) -> Path:  # noqa: ANN401 -- the file's keys
    """The deployment's file, as an updater that has just looked would write it."""
    file = app_state(client).settings.updates_file
    body: dict[str, Any] = {
        "checked_ms": epoch_ms_now(),
        "running": {"release": "r2", "commit": "a1", "at_ms": 5, "version": "2.1.1 + 1 commit"},
        "available": [{"commit": "b2", "title": "Milestone E9", "author": "A", "at_ms": 9}],
        "target": "b2b2b2b2",
        "history": [{"release": "r2", "commit": "a1", "at_ms": 5, "titles": ["one"]}],
        "changelog": [{"name": "Unreleased", "text": "- a line"}],
        "rollback": {"release": "r1", "commit": "a0"},
    }
    file.write_text(json.dumps(body | over))
    return file


def test_with_no_word_of_updates_the_pane_has_the_app_alone(client: TestClient) -> None:
    body = client.get("/api/app").json()
    assert (body["app"], body["markets"], body["features"]) == ("nse", ["nse", "macro"], ["trade"])
    assert body["connectors"] == ["upstox"]
    assert (body["build"], body["updates"], body["pending"]) == ("", None, None)
    assert "not set up" in body["upgrade_refusal"]
    assert client.get("/api/health").json()["update"] == "none"
    assert client.post("/api/app/upgrade", json={"commit": "b2b2b2b2"}).status_code == 409


def test_an_update_that_waits_is_told_and_asked_for(client: TestClient) -> None:
    state = app_state(client)
    before = updates_stamp(state.settings)
    _told(client)
    assert updates_stamp(state.settings) != before  # the health frame follows the file
    body = client.get("/api/app").json()
    assert body["updates"]["available"][0]["title"] == "Milestone E9"
    assert body["updates"]["running"]["version"] == "2.1.1 + 1 commit"
    assert (body["upgrade_refusal"], body["rollback_refusal"]) == (None, None)
    assert client.get("/api/health").json()["update"] == "available"

    # the update moved on since the pane was read: not that one
    moved = client.post("/api/app/upgrade", json={"commit": "c3c3c3c3"})
    assert (moved.status_code, "changed" in moved.json()["detail"]) == (409, True)

    asked = client.post("/api/app/upgrade", json={"commit": "b2b2b2b2"})
    assert asked.status_code == 202
    assert asked.json()["pending"]["kind"] == "upgrade"
    left = json.loads((state.settings.requests_dir / "upgrade.json").read_text())
    assert (left["kind"], left["commit"]) == ("upgrade", "b2b2b2b2")
    assert client.get("/api/health").json()["update"] == "upgrading"
    # one at a time
    again = client.post("/api/app/rollback", json={"release": "r1"})
    assert (again.status_code, "under way" in again.json()["detail"]) == (409, True)


def test_a_rollback_is_asked_for_by_its_release(client: TestClient) -> None:
    _told(client, available=[], target=None)
    assert client.post("/api/app/rollback", json={"release": "r0"}).status_code == 409
    assert client.post("/api/app/rollback", json={"release": "r1"}).status_code == 202
    left = json.loads((app_state(client).settings.requests_dir / "rollback.json").read_text())
    assert left["release"] == "r1"


def test_an_updater_that_stopped_looking_is_asked_nothing(client: TestClient) -> None:
    _told(client, checked_ms=epoch_ms_now() - 16 * 60_000)
    refused = client.post("/api/app/upgrade", json={"commit": "b2b2b2b2"})
    assert (refused.status_code, "not running" in refused.json()["detail"]) == (409, True)


def test_a_failed_upgrade_is_said_and_may_be_tried_again(client: TestClient) -> None:
    failed = {"kind": "upgrade", "state": "failed", "at_ms": 7, "message": "it did not start"}
    _told(client, action=failed)
    assert client.get("/api/health").json()["update"] == "failed"
    body = client.get("/api/app").json()
    assert body["updates"]["action"]["message"] == "it did not start"
    assert body["upgrade_refusal"] is None
