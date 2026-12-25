"""Cleanup per app (spec §9.2): each app lists and prunes its own markets' tick stores, a
shared row goes when its last owner lets go, and a day's instrument files go with the
last ticks of their exchange."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.core.modules import tick_stores
from tradedisha.core.store.db import connect, installed_schemas
from tradedisha.testsupport.app import (
    accept_disclaimer,
    app_state,
    feed_session,
    on_loop,
    wait_until,
)
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.settings import FullSettings

OLD = date(2026, 11, 10)
GOLD, OPT, CRUDE = "MCX_FO|9001", "MCX_FO|9002", "MCX_FO|9003"  # old days' keys
NIFTY = "NSE_INDEX|Nifty 50"


def _record_old_day(client: TestClient, day: date = OLD) -> None:
    """One recorded day: NSE's, a shared gold future, bullion's option, macro's crude."""
    on_loop(client, _write_day, app_state(client).conn, day)


def _write_day(conn: sqlite3.Connection, day: date) -> None:
    conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES (?, ?, 1)", (NIFTY, ist_ms(day, 12)))
    for key, n in ((GOLD, 3), (OPT, 2), (CRUDE, 4)):
        conn.executemany(
            "INSERT INTO bullion_ticks (key, ts, ltp) VALUES (?, ?, 1)",
            [(key, ist_ms(day, 12) + i) for i in range(n)],
        )
    conn.executemany(
        "INSERT INTO tick_owners (day, key, market) VALUES (?, ?, ?)",
        [
            (day.isoformat(), GOLD, "bullion"),
            (day.isoformat(), GOLD, "macro"),
            (day.isoformat(), OPT, "bullion"),
            (day.isoformat(), CRUDE, "macro"),
        ],
    )


def _keys(conn: sqlite3.Connection, table: str, day: date = OLD) -> dict[str, int]:
    start, end = ist_ms(day, 0), ist_ms(day, 0) + 86_400_000
    rows = conn.execute(
        f"SELECT key, COUNT(*) FROM {table} WHERE ts >= ? AND ts < ? GROUP BY key", (start, end)
    )
    return {str(r[0]): int(r[1]) for r in rows}


@pytest.fixture
def bullion_client(settings: FullSettings) -> Iterator[TestClient]:
    # a file the full app has opened before: NSE's tables are there, its ticks not its own
    connect(settings.db_path, installed_schemas()).close()
    with TestClient(create_app(settings.model_copy(update={"app": "bullion"}))) as c:
        accept_disclaimer(c)
        yield c


def test_side_ticks_are_recorded_as_needed_by_the_markets_that_want_them(
    mcx_client: TestClient,
) -> None:
    s = feed_session(mcx_client)
    b, m = bullion_of(s), macro_of(s)
    assert b.tracker is not None
    gold = b.tracker.near_key("GOLD")
    crude = m.tracker.contracts["crude"].instrument_key if m.tracker is not None else ""
    wait_until(lambda: bool(b.option_keys - b.keys), what="the gold options")
    option = sorted(b.option_keys - b.keys)[0]  # an option, not the future it is written on
    conn = app_state(mcx_client).conn

    def owners(key: str) -> set[str]:
        rows = conn.execute("SELECT market FROM tick_owners WHERE key = ?", (key,))
        return {str(r[0]) for r in rows}

    wait_until(lambda: all(owners(k) for k in (gold, crude, option)), what="owners")
    assert owners(gold) == {"bullion", "macro"}  # the near future: both read it
    assert owners(crude) == {"macro"}
    assert owners(option) == {"bullion"}


def test_every_hub_owner_belongs_to_one_market(mcx_client: TestClient) -> None:
    s = feed_session(mcx_client)
    assert s.hub is not None
    used = {o for k in s.hub.wanted(s.hub.roles["exchange_feed"]) for o in s.hub.owners(k)}
    declared = [o for p in s.parts for o in p.owners]
    assert len(declared) == len(set(declared))
    assert used <= set(declared)


def test_the_bullion_app_lists_and_prunes_only_its_own_stores(
    bullion_client: TestClient,
) -> None:
    conn = app_state(bullion_client).conn
    _record_old_day(bullion_client)

    usage = bullion_client.get(f"/api/data/usage?until_date={OLD}&stores=bullion").json()
    by_id = {s["id"]: s for s in usage["stores"]}
    assert set(by_id) == {"bullion", "spot", "futures", "macro"}  # no NSE ticks in this app
    assert by_id["bullion"]["prune_rows"] == 2  # the option; the gold waits for macro
    assert by_id["bullion"]["kept"] == [{"market": "macro", "rows": 3}]
    assert by_id["macro"]["prune_rows"] == 0  # not ticked

    done = bullion_client.post(
        "/api/data/prune-ticks", json={"until_date": OLD.isoformat(), "stores": ["bullion"]}
    ).json()
    assert done["stores"] == ["bullion"]
    assert done["rows_deleted"] == 2
    assert _keys(conn, "ticks") == {NIFTY: 1}  # nse's: not this app's to delete
    assert _keys(conn, "bullion_ticks") == {GOLD: 3, CRUDE: 4}

    # macro lets go too: the shared gold goes, as the last owner has let go
    bullion_client.post(
        "/api/data/prune-ticks", json={"until_date": OLD.isoformat(), "stores": ["macro"]}
    )
    assert _keys(conn, "bullion_ticks") == {}
    assert _keys(conn, "ticks") == {NIFTY: 1}
    marks = dict(conn.execute("SELECT store, until_day FROM prune_marks").fetchall())
    assert marks == {"bullion": OLD.isoformat(), "macro": OLD.isoformat()}
    detail = conn.execute(
        "SELECT detail FROM feed_events WHERE kind = 'ticks_pruned' ORDER BY rowid"
    ).fetchall()
    assert [str(r[0]) for r in detail] == [
        f"until={OLD} stores=bullion rows=2 files=0",
        f"until={OLD} stores=macro rows=7 files=0",
    ]


def test_a_store_the_app_does_not_load_is_refused(bullion_client: TestClient) -> None:
    body = {"until_date": OLD.isoformat(), "stores": ["nse"]}
    assert bullion_client.post("/api/data/prune-ticks", json=body).status_code == 422
    assert bullion_client.get("/api/data/usage?stores=nse").status_code == 422


def test_the_full_app_prunes_every_owner_at_once(client: TestClient) -> None:
    """Every store ticked: exactly what a prune did before stores."""
    conn = app_state(client).conn
    _record_old_day(client)
    _record_old_day(client, date(2026, 11, 11))

    usage = client.get(f"/api/data/usage?until_date={OLD}").json()
    assert [s["id"] for s in usage["stores"]] == [
        "nse",
        "shares",
        "bullion",
        "spot",
        "futures",
        "macro",
    ]
    assert usage["prune_rows"] == 1 + 3 + 2 + 4  # a shared row counted once
    assert all(s["kept"] == [] for s in usage["stores"])

    done = client.post("/api/data/prune-ticks", json={"until_date": OLD.isoformat()}).json()
    assert done["rows_deleted"] == 10
    assert _keys(conn, "ticks") == {}
    assert _keys(conn, "bullion_ticks") == {}
    assert _keys(conn, "bullion_ticks", date(2026, 11, 11)) == {GOLD: 3, OPT: 2, CRUDE: 4}


def _file_client(settings: FullSettings, files: Path) -> TestClient:
    return TestClient(create_app(settings.model_copy(update={"data_dir": files})))


def _kept_files(files: Path, *days: date) -> None:
    files.mkdir(exist_ok=True)
    for d in days:
        for name in (f"instruments-{d}.json.gz", f"mcx-instruments-{d}.json.gz"):
            (files / name).write_bytes(b"")


def test_a_days_instrument_file_goes_with_its_exchanges_last_ticks(
    settings: FullSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = tmp_path / "files"
    day2 = date(2026, 11, 11)
    with _file_client(settings, files) as c:
        accept_disclaimer(c)
        session = feed_session(c)
        today = session.clock.today()
        _kept_files(files, OLD, day2, today)
        conn = app_state(c).conn
        _record_old_day(c)
        for table, key in (("ticks", NIFTY), ("bullion_ticks", OPT)):
            insert = f"INSERT INTO {table} (key, ts, ltp) VALUES (?, ?, 1)"
            on_loop(c, conn.execute, insert, (key, ist_ms(day2, 12)))
        # a feed with files of its own (the synthetic one never deletes any, below)
        monkeypatch.setattr(session.settings, "feed_provider", "upstox")

        # bullion's MCX ticks alone go on day 2: its MCX file goes, the NSE file stays
        done = c.post(
            "/api/data/prune-ticks", json={"until_date": day2.isoformat(), "stores": ["bullion"]}
        ).json()
        assert done["files_removed"] == [f"mcx-instruments-{day2}.json.gz"]
        assert (files / f"instruments-{day2}.json.gz").exists()

        # everything: every past day's files go, today's stay whatever is pruned
        done = c.post("/api/data/prune-ticks", json={"until_date": today.isoformat()}).json()
        assert sorted(done["files_removed"]) == [
            f"instruments-{OLD}.json.gz",
            f"instruments-{day2}.json.gz",
            f"mcx-instruments-{OLD}.json.gz",
        ]
        assert sorted(p.name for p in files.iterdir()) == [
            f"instruments-{today}.json.gz",
            f"mcx-instruments-{today}.json.gz",
        ]


def test_the_synthetic_feed_never_deletes_instrument_files(
    settings: FullSettings, tmp_path: Path
) -> None:
    """Its database shares `data/` with the live one, whose files are not its own."""
    files = tmp_path / "files"
    with _file_client(settings, files) as c:
        accept_disclaimer(c)
        _kept_files(files, OLD)
        _record_old_day(c)
        done = c.post("/api/data/prune-ticks", json={"until_date": OLD.isoformat()}).json()
        assert done["rows_deleted"] == 10
        assert done["files_removed"] == []
        assert len(list(files.iterdir())) == 2


def test_the_installed_stores_are_each_declared_once() -> None:
    got = [(k.id, k.market, k.table) for k in tick_stores()]
    assert sorted(got) == [
        ("bullion", "bullion", "bullion_ticks"),
        ("futures", "bullion", "bullion_ticks"),
        ("macro", "macro", "bullion_ticks"),
        ("nse", "nse", "ticks"),
        ("shares", "shares", "share_ticks"),
        ("spot", "bullion", "bullion_ticks"),
    ]
