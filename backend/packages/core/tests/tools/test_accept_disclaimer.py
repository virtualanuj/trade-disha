"""Accepting the day's disclaimer from the command line (spec §10.5)."""

from __future__ import annotations

import io
import sqlite3
import sys
from pathlib import Path

import pytest

from tradedisha.core.codes import new_secret
from tradedisha.core.config import CoreSettings
from tradedisha.core.disclaimer import INTRO, POINTS, Disclaimer
from tradedisha.core.store.db import connect
from tradedisha.core.tools import accept_disclaimer
from tradedisha.core.tools.accept_disclaimer import main
from tradedisha.core.users import Users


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


def test_where_people_sign_in_it_says_who_accepts(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = CoreSettings(_env_file=None, sign_in=True)
    monkeypatch.setattr(accept_disclaimer, "load_settings", lambda: closed)
    running = connect(db, [])
    users, d = Users(running), Disclaimer(running, "full")
    anuj = users.add("anuj", new_secret())
    main(["--db", str(db), "--yes"])  # the only user need not be named
    assert d.accepted(anuj.id)

    other = users.add("other", new_secret())
    with pytest.raises(SystemExit, match="--name"):
        main(["--db", str(db), "--yes"])
    with pytest.raises(SystemExit, match="no user"):
        main(["--db", str(db), "--yes", "--name", "nobody"])
    assert not d.accepted(other.id)
    main(["--db", str(db), "--yes", "--name", "Other"])
    assert d.accepted(other.id)
    assert not d.accepted()  # nobody's: the row that counts with the sign-in off
    running.close()
