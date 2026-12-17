"""The schema per package against the legacy chain it replaced (docs/tdv2.md "Database").

`fixtures/legacy_018.sql` is what migrations 001-018 left in an empty database. The
packages' baselines must build exactly that, less the two tables nothing read; a database
the chain built must be adopted with nothing lost; and an app creates only its own
packages' tables.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from tradedisha.core.store.db import (
    LEGACY_VERSION,
    connect,
    installed_schemas,
    schema_versions,
)

LEGACY = Path(__file__).parent / "fixtures" / "legacy_018.sql"
DROPPED = {"app_state", "instruments"}
NSE_TABLES = {"ticks", "chain_minutes", "signal_outcomes", "gift_nifty"}
BULLION_APP = ["core", "upstox", "ctrader", "macro", "bullion"]
FULL_APP = ["core", "upstox", "ctrader", "macro", "nse", "bullion"]

type Shape = dict[str, tuple[object, ...]]


def _shape(conn: sqlite3.Connection, *, leave_out: set[str]) -> Shape:
    """Every table's columns, indexes and foreign keys, normalised (no SQL text)."""
    out: Shape = {}
    names = [
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if r[0] not in leave_out
    ]
    for t in sorted(names):
        cols = tuple(
            (r["name"], r["type"].upper(), r["notnull"], r["dflt_value"], r["pk"])
            for r in conn.execute(f"PRAGMA table_info({t})")
        )
        indexes = tuple(
            sorted(
                (
                    r["name"],
                    r["unique"],
                    r["origin"],
                    tuple(i["name"] for i in conn.execute(f"PRAGMA index_info('{r['name']}')")),
                )
                for r in conn.execute(f"PRAGMA index_list({t})")
            )
        )
        fks = tuple(
            sorted(
                (r["table"], r["from"], r["to"])
                for r in conn.execute(f"PRAGMA foreign_key_list({t})")
            )
        )
        out[t] = (cols, indexes, fks)
    return out


def _legacy(path: Path) -> None:
    raw = sqlite3.connect(path)
    raw.executescript(LEGACY.read_text())
    raw.execute(f"PRAGMA user_version = {LEGACY_VERSION}")
    raw.commit()
    raw.close()


def _rows(conn: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def test_the_baselines_build_the_legacy_schema(tmp_path: Path) -> None:
    _legacy(tmp_path / "legacy.sqlite")
    legacy = sqlite3.connect(tmp_path / "legacy.sqlite")
    legacy.row_factory = sqlite3.Row
    fresh = connect(tmp_path / "fresh.sqlite")
    want = _shape(legacy, leave_out=DROPPED)
    got = _shape(fresh, leave_out={"schema_versions"})
    assert got == want


def test_a_database_the_chain_built_is_adopted_with_nothing_lost(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _legacy(db)
    raw = sqlite3.connect(db)
    raw.executescript(
        """
        INSERT INTO config_versions VALUES (1, 'seed', 1, 'seed', NULL, '{}');
        INSERT INTO signals (id, idx, minute_ts, ts_fired, direction, instrument_key,
            trading_symbol, strike, expiry, lot_size, entry_price, target_price, stop_price,
            target_basis, bias, strength, breakdown_json, expires_at, status, status_ts,
            config_version)
        VALUES ('s1', 'NIFTY', 60000, 60001, 'BUY_CE', 'NSE_FO|1', 'NIFTY CE', 24000,
            '2026-12-24', 75, 100, 130, 85, 'points', 0.5, 3, '{}', 120000, 'ENDED', 1, 1);
        INSERT INTO ticks (key, ts, ltp, close_prev, ltq) VALUES ('NSE_INDEX|Nifty 50', 1,
            24000.5, 23900, 0);
        INSERT INTO bullion_ticks (key, ts, ltp, day_open) VALUES ('MCX_FO|1', 2, 76000, 75500);
        INSERT INTO sessions (token, obtained_at, expires_at) VALUES ('tok', 1, 2);
        INSERT INTO ctrader_credentials (client_id, saved_at, source) VALUES ('id', 1, 'saved');
        INSERT INTO bank_ledger (ts, kind, amount, opening_balance) VALUES (1, 'OPEN', 1e5, 1e5);
        """
    )
    raw.commit()
    before = {
        t: _rows(raw, t)
        for t in (
            "config_versions",
            "signals",
            "ticks",
            "bullion_ticks",
            "sessions",
            "ctrader_credentials",
            "bank_ledger",
        )
    }
    raw.close()

    conn = connect(db, installed_schemas(FULL_APP))
    assert {t: _rows(conn, t) for t in before} == before
    assert schema_versions(conn) == {"core": 2, "ctrader": 1, "nse": 1, "upstox": 1}
    conn.row_factory = sqlite3.Row
    fresh = connect(tmp_path / "fresh.sqlite")
    assert _shape(conn, leave_out=set()) == _shape(fresh, leave_out=set())
    assert conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION


def test_the_bullion_app_makes_no_nse_tables_and_the_full_app_adds_them(
    tmp_path: Path,
) -> None:
    db = tmp_path / "shared.sqlite"
    bullion = connect(db, installed_schemas(BULLION_APP))
    tables = {str(r[0]) for r in bullion.execute("SELECT name FROM sqlite_master")}
    assert not NSE_TABLES & tables
    assert {"bullion_ticks", "sessions", "ctrader_credentials"} <= tables
    assert "nse" not in schema_versions(bullion)
    bullion.execute("INSERT INTO feed_events VALUES (1, 'session_start', 'bullion')")
    bullion.close()

    full = connect(db, installed_schemas(FULL_APP))
    tables = {str(r[0]) for r in full.execute("SELECT name FROM sqlite_master")}
    assert tables >= NSE_TABLES
    assert schema_versions(full)["nse"] == 1
    assert _rows(full, "feed_events") == [(1, "session_start", "bullion")]
