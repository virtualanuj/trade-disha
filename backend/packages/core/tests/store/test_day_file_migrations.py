"""A migration that changes rows already stored reaches only the days still in SQLite: the
day files stay as written (spec §9.4). So each such migration of a moved table is named in
`ROW_CHANGES` with the step that rewrites the day files, or the reason they need none."""

import re

import pytest

from tradedisha.core.store.day_files import MOVED, ROW_CHANGES, STEPS, VERSIONS
from tradedisha.core.store.db import installed_schemas
from tradedisha.testsupport.apps import PACKAGES

_TABLES = "|".join(MOVED)
_NAMES_ONE = re.compile(rf"\b(?:recorded\.)?({_TABLES})\b", re.IGNORECASE)
# what leaves the stored rows as they are: a new table, an index, a column added empty
_HARMLESS = re.compile(
    r"^\s*(?:CREATE\s+(?:UNIQUE\s+)?INDEX\b|CREATE\s+TABLE\b(?!.*\bSELECT\b)"
    r"|ALTER\s+TABLE\s+\S+\s+ADD\s+(?:COLUMN\s+)?\w+(?!.*\bDEFAULT\b))",
    re.IGNORECASE | re.DOTALL,
)
_WRITES_IN_PYTHON = re.compile(rf"\bUPDATE\s+(?:recorded\.)?(?:{_TABLES})\b")


def row_changes(sql: str) -> list[str]:
    """The statements of a migration file that can change a moved table's stored rows."""
    bare = re.sub(r"--[^\n]*", "", sql)
    found = []
    for statement in bare.split(";"):
        if _NAMES_ONE.search(statement) and not _HARMLESS.match(statement):
            found.append(" ".join(statement.split()))
    return found


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE ticks SET volume = volume * 75 WHERE ts < 1798000000000;",
        "ALTER TABLE bullion_ticks RENAME COLUMN ltp TO price;",
        "ALTER TABLE share_ticks DROP COLUMN iep;",
        "DELETE FROM bias_minutes WHERE idx = 'BANKNIFTY';",
        "INSERT INTO ticks (key, ts, ltp) SELECT key, ts, ltp FROM old_ticks;",
        "CREATE TABLE ticks2 AS SELECT * FROM ticks;",
        "DROP TABLE recorded.ticks;",
        "ALTER TABLE ticks ADD COLUMN lot INTEGER DEFAULT 75;",  # filled in old rows too
    ],
)
def test_a_statement_that_changes_stored_rows_is_found(sql: str) -> None:
    assert row_changes(f"-- a made-up migration\n{sql}") == [sql.rstrip(";")]


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE IF NOT EXISTS ticks (key TEXT NOT NULL, ts INTEGER NOT NULL);",
        "CREATE INDEX IF NOT EXISTS ix_ticks_ts ON ticks (ts);",
        "ALTER TABLE ticks ADD COLUMN gamma REAL;",
        "ALTER TABLE share_ticks ADD COLUMN iep REAL;     -- the price it would trade at",
        "UPDATE signals SET state = 'EXPIRED';  -- no moved table: ticks only in this note",
        "CREATE TABLE tick_owners (day TEXT, key TEXT, market TEXT);",
    ],
)
def test_a_statement_that_leaves_stored_rows_alone_is_not(sql: str) -> None:
    assert row_changes(sql) == []


def test_every_migration_that_changes_stored_rows_says_what_the_day_files_need() -> None:
    found = {}
    for schema in installed_schemas():
        for file in sorted(schema.files.glob("*.sql")):
            changes = row_changes(file.read_text(encoding="utf-8"))
            if changes:
                found[f"{schema.name}/{file.name}"] = changes
    unnamed = {name: changes for name, changes in found.items() if name not in ROW_CHANGES}
    assert not unnamed, (
        "these migrations change rows of a moved table, and the day files hold earlier days'"
        " rows as they were written: raise the table's VERSIONS, add the STEPS that rewrite"
        " its day files the same way, and name the migration in ROW_CHANGES (day_files.py)"
    )
    assert ROW_CHANGES.keys() <= found.keys()  # none named that is gone or changes nothing


def test_every_step_named_exists_and_the_versions_have_their_steps() -> None:
    for name, what in ROW_CHANGES.items():
        if what.startswith("step "):
            _, table, version = what.split()
            assert int(version) in STEPS[table], name
        else:
            assert len(what) > 20, f"{name}: say why the day files need no step"
    for moved, at in VERSIONS.items():
        assert set(STEPS.get(moved, {})) == set(range(2, at + 1)), moved


def test_no_code_updates_a_moved_tables_rows() -> None:
    """Rows are written once (ticks) or replaced whole while their day is in SQLite (bias
    minutes); an UPDATE in code would miss the days in day files as a migration's would."""
    found = [
        str(path.relative_to(PACKAGES))
        for path in PACKAGES.glob("*/src/**/*.py")
        if _WRITES_IN_PYTHON.search(path.read_text(encoding="utf-8"))
    ]
    assert found == []
