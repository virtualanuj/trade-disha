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
    Schema,
    connect,
    installed_schemas,
    schema_versions,
)
from tradedisha.core.store.users import OWNER_ID
from tradedisha.testsupport.apps import declaration
from tradedisha.trade.trades import PaperTradeStore

LEGACY = Path(__file__).parent / "fixtures" / "legacy_018.sql"
DROPPED = {"app_state", "instruments"}
# the files that stand for the legacy chain: each package's baseline, and core's drop of the
# two unused tables (trade had none); every later file changes the schema on purpose
BASELINE = {"core": 2, "trade": 0}
NSE_TABLES = {"ticks", "chain_minutes", "signal_outcomes", "gift_nifty"}

type Shape = dict[str, tuple[object, ...]]


def _schemas_of(app: str) -> list[Schema]:
    """The schemas an app makes its database with: core's and its own packages'."""
    declared = declaration(app)
    return installed_schemas([*declared.connectors, *declared.modules])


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


def _baselines(tmp_path: Path) -> list[Schema]:
    """Every installed package's schema cut at its baseline (copies of those files)."""
    out = []
    for schema in installed_schemas():
        folder = tmp_path / "baselines" / schema.name
        folder.mkdir(parents=True)
        for f in schema.files.glob("*.sql"):
            if int(f.name.split("_", 1)[0]) <= BASELINE.get(schema.name, 1):
                (folder / f.name).write_text(f.read_text())
        out.append(Schema(schema.name, folder))
    return out


def _rows(conn: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def test_the_baselines_build_the_legacy_schema(tmp_path: Path) -> None:
    _legacy(tmp_path / "legacy.sqlite")
    legacy = sqlite3.connect(tmp_path / "legacy.sqlite")
    legacy.row_factory = sqlite3.Row
    fresh = connect(tmp_path / "fresh.sqlite", _baselines(tmp_path))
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
        INSERT INTO paper_trades (id, signal_id, idx, instrument_key, trading_symbol, direction,
            strike, expiry, lots, qty, signal_entry, entry_price, entry_ts, slippage, target_price,
            stop_price, cost, status, banked, blocked)
        VALUES ('t1', 's1', 'NIFTY', 'NSE_FO|1', 'NIFTY CE', 'BUY_CE', 24000, '2026-12-24', 1, 75,
            100, 101, 60002, 1, 130, 85, 60, 'open', 1, 7635);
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
        )
    }
    raw.close()

    conn = connect(db, _schemas_of("full"))
    assert {t: _rows(conn, t) for t in before} == before
    # what trades and money there were are the owner's
    trade = PaperTradeStore(conn, OWNER_ID).get("t1")
    assert trade is not None
    assert (trade.qty, trade.blocked, trade.user_id) == (75, 7635.0, OWNER_ID)
    assert PaperTradeStore(conn, 2).read() == []
    assert _rows(conn, "bank_ledger") == [(1, 1, "OPEN", 1e5, 1e5, None, OWNER_ID)]
    assert schema_versions(conn) == {"core": 11, "ctrader": 1, "nse": 2, "trade": 2, "upstox": 2}
    conn.row_factory = sqlite3.Row
    fresh = connect(tmp_path / "fresh.sqlite")
    assert _shape(conn, leave_out=set()) == _shape(fresh, leave_out=set())
    assert conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION


def test_the_bullion_app_makes_no_nse_tables_and_the_full_app_adds_them(
    tmp_path: Path,
) -> None:
    db = tmp_path / "shared.sqlite"
    bullion = connect(db, _schemas_of("bullion"))
    tables = {str(r[0]) for r in bullion.execute("SELECT name FROM sqlite_master")}
    assert not NSE_TABLES & tables
    assert {"bullion_ticks", "sessions", "ctrader_credentials"} <= tables
    assert "nse" not in schema_versions(bullion)
    bullion.execute(
        "INSERT INTO feed_events (ts, kind, detail) VALUES (1, 'session_start', 'bullion')"
    )
    bullion.close()

    full = connect(db, _schemas_of("full"))
    tables = {str(r[0]) for r in full.execute("SELECT name FROM sqlite_master")}
    assert tables >= NSE_TABLES
    assert schema_versions(full)["nse"] == 2
    assert _rows(full, "feed_events") == [(1, "session_start", "bullion", "core", None)]


def test_old_feed_events_get_the_package_that_wrote_them(tmp_path: Path) -> None:
    """Rows from before the packages, given their package by kind and detail."""
    db = tmp_path / "live.sqlite"
    _legacy(db)
    old = [
        ("session_start", "provider=upstox keys=197", "core"),
        ("session_stop", "ticks_written=5", "core"),
        ("ticks_pruned", "until=2026-11-30 rows=9", "core"),
        ("feed_gap", "gap_ms=31000", "nse"),
        ("feed_gap_start", "last_tick_ts=1", "nse"),
        ("feed_gap_end", "gap_ms=9000", "nse"),
        ("backfill", "NIFTY candles=221/221", "nse"),
        ("next_chain", "NIFTY next +42 -0", "nse"),
        ("recentre", "NIFTY +4 -4", "nse"),
        ("recentre", "BANKNIFTY +4 -4", "nse"),
        ("recentre", "GOLD options +6 -6", "bullion"),
        ("recentre", "SILVERM +4 -4", "bullion"),
        ("gap_backfill", "nse: nse minutes=9", "nse"),
        ("gap_backfill", "mcx: bullion minutes=20", "bullion"),
        ("gap_backfill", "spot: XAUUSD minutes=8", "bullion"),
        ("bullion_gap_start", "last_tick_ts=1", "bullion"),
        ("bullion_gap_end", "market_closed", "bullion"),
        ("logout", "socket closed until the next login", "upstox"),
    ]
    raw = sqlite3.connect(db)
    raw.executemany(
        "INSERT INTO feed_events (ts, kind, detail) VALUES (?, ?, ?)",
        [(i, kind, detail) for i, (kind, detail, _) in enumerate(old)],
    )
    raw.execute("INSERT INTO latency_samples VALUES (1, 'loop_lag', 1, 2, 3, 4)")
    raw.commit()
    raw.close()

    conn = connect(db, _schemas_of("full"))
    got = conn.execute("SELECT kind, detail, source, app FROM feed_events ORDER BY ts")
    assert [tuple(r) for r in got] == [(k, d, s, None) for k, d, s in old]
    assert conn.execute("SELECT app FROM latency_samples").fetchone()[0] is None


def test_old_side_market_ticks_get_owners_by_segment(tmp_path: Path) -> None:
    """Recorded before owners were (the owner's call): an MCX key counts as both macro's
    and bullion's, a currency future as macro's, a spot price as bullion's; per IST day."""
    db = tmp_path / "live.sqlite"
    _legacy(db)
    day1 = 1_765_500_000_000  # 12/12/2025 06:10 IST
    late = day1 + 18 * 3_600_000  # 13/12 00:10 IST: the next IST day
    raw = sqlite3.connect(db)
    raw.executemany(
        "INSERT INTO bullion_ticks (key, ts, ltp) VALUES (?, ?, 1)",
        [
            ("MCX_FO|1", day1),
            ("MCX_FO|1", day1 + 1),
            ("MCX_FO|1", late),
            ("NCD_FO|2", day1),
            ("CT|XAUUSD", day1),
            ("US|GLD", day1),
        ],
    )
    raw.execute("INSERT INTO ticks (key, ts, ltp) VALUES ('NSE_INDEX|Nifty 50', ?, 1)", (day1,))
    raw.commit()
    raw.close()

    conn = connect(db, _schemas_of("full"))
    got = conn.execute("SELECT day, key, market FROM tick_owners ORDER BY day, key, market")
    assert [tuple(r) for r in got] == [
        ("2025-12-12", "CT|XAUUSD", "bullion"),
        ("2025-12-12", "MCX_FO|1", "bullion"),
        ("2025-12-12", "MCX_FO|1", "macro"),
        ("2025-12-12", "NCD_FO|2", "macro"),
        ("2025-12-12", "US|GLD", "bullion"),
        ("2025-12-13", "MCX_FO|1", "bullion"),
        ("2025-12-13", "MCX_FO|1", "macro"),
    ]
    assert conn.execute("SELECT COUNT(*) FROM prune_marks").fetchone()[0] == 0
