"""The backup command: the books copied now, by hand."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tradedisha.core.store.db import connect, installed_schemas, migrate
from tradedisha.core.tools.backup import main


def test_the_command_writes_todays_backup_and_says_where(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "live.sqlite"
    connect(db).close()

    main(["--db", str(db), "--to", str(tmp_path / "kept")])

    (made,) = (tmp_path / "kept").iterdir()
    assert made.name.startswith("live-")
    assert made.suffix == ".sqlite"
    assert str(made) in capsys.readouterr().out


def test_the_command_says_why_a_database_in_one_file_is_not_backed_up(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    raw = sqlite3.connect(db, isolation_level=None)
    migrate(raw, installed_schemas())
    raw.close()
    with pytest.raises(SystemExit, match="make split"):
        main(["--db", str(db), "--to", str(tmp_path / "kept")])


def test_the_command_refuses_a_database_that_is_not_there(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no database"):
        main(["--db", str(tmp_path / "none.sqlite")])
