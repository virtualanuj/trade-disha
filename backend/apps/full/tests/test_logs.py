"""The Logs drawer over every app: the log and the feed events of one app, or of all of them."""

from fastapi.testclient import TestClient

from tradedisha.core.logs import log_file
from tradedisha.core.store.feed_events import FeedEventLog
from tradedisha.testsupport.app import app_state, on_loop
from tradedisha.testsupport.logs import log_entry, write_log
from tradedisha.testsupport.settings import FullSettings

LOG_FILE = log_file("full")


# --- feed events, as the drawer shows them


T = 1_796_978_000_000  # a moment on 11/12/2026


# --- the API


def test_the_log_endpoint_reads_the_settings_folder(
    client: TestClient, settings: FullSettings
) -> None:
    write_log(
        settings.log_dir / LOG_FILE,
        log_entry(1, "WARNING", "feed gap"),
        {**log_entry(2, "ERROR", "boom"), "exc": "Traceback"},
        log_entry(3, "INFO", "started"),
    )
    body = client.get("/api/logs").json()
    assert body["path"] == str(settings.log_dir / LOG_FILE)
    assert body["more"] is False
    assert body["entries"] == [
        {
            "t": 2,
            "level": "ERROR",
            "logger": "tradedisha.x",
            "msg": "boom",
            "exc": "Traceback",
            "app": "full",
            "pkg": "x",
        },
        {
            "t": 1,
            "level": "WARNING",
            "logger": "tradedisha.x",
            "msg": "feed gap",
            "exc": None,
            "app": "full",
            "pkg": "x",
        },
    ]
    body = client.get("/api/logs", params={"level": "INFO", "q": "start", "limit": 5}).json()
    assert [e["msg"] for e in body["entries"]] == ["started"]


def test_the_log_endpoint_filters_by_package_and_reads_every_app(
    client: TestClient, settings: FullSettings
) -> None:
    write_log(settings.log_dir / LOG_FILE, log_entry(1, "ERROR", "mine", logger="tradedisha.nse.a"))
    write_log(settings.log_dir / log_file("bullion"), log_entry(2, "ERROR", "theirs"))
    body = client.get("/api/logs").json()
    assert [e["msg"] for e in body["entries"]] == ["mine"]
    body = client.get("/api/logs", params={"all_apps": True}).json()
    assert [(e["app"], e["msg"]) for e in body["entries"]] == [
        ("bullion", "theirs"),
        ("full", "mine"),
    ]
    body = client.get("/api/logs", params={"pkg": "nse", "all_apps": True}).json()
    assert [e["msg"] for e in body["entries"]] == ["mine"]


def test_the_feed_events_endpoint_shows_this_apps_own_unless_asked_for_all(
    client: TestClient,
) -> None:
    td = app_state(client)
    for app, kind, detail, source in (
        ("bullion", "session_start", "the bullion app's", "core"),
        ("bullion", "recentre", "GOLD +4 -4", "bullion"),
        ("elsewhere", "odd", "a package not here", "zzz"),
    ):
        on_loop(client, FeedEventLog(td.conn, app).write, T, kind, detail, source=source)
    every = client.get("/api/logs/feed-events", params={"problems": False}).json()
    details = [r["detail"] for r in every]
    assert "GOLD +4 -4" in details  # bullion is one of the full app's markets
    assert "the bullion app's" not in details  # another app's core row
    assert "a package not here" not in details
    everything = client.get(
        "/api/logs/feed-events", params={"problems": False, "all_apps": True}
    ).json()
    odd = next(r for r in everything if r["kind"] == "odd")
    assert odd["label"] == "odd"  # declared nowhere: shown as it is
    assert "the bullion app's" in [r["detail"] for r in everything]
