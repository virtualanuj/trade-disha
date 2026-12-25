"""Accepting the day's disclaimer from the command line (spec §10.5)."""

from __future__ import annotations

import io
import sqlite3
import sys
from pathlib import Path

import pytest

from tradedisha.core.disclaimer import INTRO, POINTS, Disclaimer
from tradedisha.core.store.db import connect
from tradedisha.core.tools.accept_disclaimer import main


class _Typed(io.StringIO):
    """What the user types at a terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def db(tmp_path: Path) -> Path:
    """The database of an app that has been started."""
    path = tmp_path / "db.sqlite"
    connect(path, []).close()
    return path


def _via(db: Path) -> list[str]:
    conn = sqlite3.connect(db)
    try:
        return [r[0] for r in conn.execute("SELECT via FROM disclaimer_acceptances")]
    finally:
        conn.close()


def test_typing_yes_accepts_the_day(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", _Typed("Yes\n"))
    main(["--db", str(db)])
    out = capsys.readouterr().out
    said = " ".join(out.split())
    assert INTRO in said
    assert all(" ".join(point) in said for point in POINTS)
    assert _via(db) == ["cli"]


@pytest.mark.parametrize("typed", ["\n", "no\n", "y\n", ""])
def test_any_other_answer_accepts_nothing(
    db: Path, monkeypatch: pytest.MonkeyPatch, typed: str
) -> None:
    monkeypatch.setattr(sys, "stdin", _Typed(typed))
    with pytest.raises(SystemExit) as stop:
        main(["--db", str(db)])
    assert stop.value.code not in (0, None)
    assert _via(db) == []


def test_a_script_says_yes_and_may_say_it_again(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    main(["--db", str(db), "--yes"])
    main(["--db", str(db), "--yes"])
    main(["--db", str(db)])  # accepted already: nothing to ask
    assert _via(db) == ["cli"]


def test_without_a_terminal_a_script_must_say_yes(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    with pytest.raises(SystemExit, match="--yes"):
        main(["--db", str(db)])
    assert _via(db) == []


def test_a_database_the_app_has_not_made_or_upgraded_is_left_alone(tmp_path: Path) -> None:
    missing = tmp_path / "none.sqlite"
    with pytest.raises(SystemExit, match="start the app once"):
        main(["--db", str(missing), "--yes"])
    assert not missing.exists()

    old = tmp_path / "old.sqlite"
    sqlite3.connect(old).execute("CREATE TABLE ticks (key TEXT)").connection.close()
    before = old.read_bytes()
    with pytest.raises(SystemExit, match="start the app once"):
        main(["--db", str(old), "--yes"])
    assert old.read_bytes() == before


def test_an_open_connection_sees_it_at_once(db: Path) -> None:
    running = connect(db, [])
    d = Disclaimer(running, "full")
    assert not d.accepted()
    main(["--db", str(db), "--yes"])
    assert d.accepted()
