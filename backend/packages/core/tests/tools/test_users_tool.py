"""Making and ending users from the command line (spec §10.6)."""

from __future__ import annotations

import io
import re
import sqlite3
import sys
from pathlib import Path

import pytest

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import STEP_MS, totp
from tradedisha.core.config import CoreSettings
from tradedisha.core.store.db import connect
from tradedisha.core.tools import users as tool
from tradedisha.core.tools.users import main
from tradedisha.core.users import Users


class Terminal(io.StringIO):
    """A user at a terminal: each question gets the next answer. "code" is what the phone
    shows, read from the key on the screen."""

    def __init__(self, capsys: pytest.CaptureFixture[str], *answers: str) -> None:
        super().__init__()
        self._answers = list(answers)
        self._capsys = capsys
        self.seen = ""

    def isatty(self) -> bool:
        return True

    def readline(self, *_: object) -> str:  # type: ignore[override]
        self.seen += self._capsys.readouterr().out
        answer = self._answers.pop(0) if self._answers else ""
        if answer == "code":
            answer = totp(key_in(self.seen), epoch_ms_now() // STEP_MS)
        return answer + "\n"


def key_in(text: str) -> str:
    """The last key shown."""
    found: list[str] = re.findall(r"^  ((?:[A-Z2-7]{4} ){7}[A-Z2-7]{4})$", text, re.M)
    return found[-1].replace(" ", "")


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the developer's own `.env` or database."""
    own = CoreSettings(_env_file=None, db_path=tmp_path / "db.sqlite")
    monkeypatch.setattr(tool, "load_settings", lambda: own)


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db.sqlite"


def _users(db: Path) -> dict[str, str]:
    conn = connect(db, [])
    try:
        return {u.name: u.secret for u in Users(conn).all()}
    finally:
        conn.close()


def _answers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *answers: str
) -> Terminal:
    terminal = Terminal(capsys, *answers)
    monkeypatch.setattr(sys, "stdin", terminal)
    return terminal


def test_a_user_is_added_once_the_phones_code_is_right(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On a machine whose app has never been started: the command makes the database."""
    terminal = _answers(monkeypatch, capsys, "abc", "code")
    main(["add", "anuj"])
    assert _users(db) == {"anuj": key_in(terminal.seen)}
    assert "▄" in terminal.seen  # the QR code
    assert "Not saved yet" in terminal.seen  # said before the code is asked for
    assert "sign-in is off here" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="already"):
        main(["add", "Anuj"])
    main(["list"])
    out = capsys.readouterr().out
    assert "last signed in never" in out
    assert key_in(terminal.seen) not in out.replace(" ", "")


def test_nothing_is_saved_without_a_right_code(
    db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    picture, env = tmp_path / "qr.png", tmp_path / "home.env"
    for command in (["add", "anuj"], ["new", "anuj", "--env", str(env)]):
        _answers(monkeypatch, capsys, "x", "x", "x", "code")
        with pytest.raises(SystemExit, match="nothing was saved"):
            main([*command, "--qr", str(picture)])
        monkeypatch.setattr(sys, "stdin", io.StringIO())
        with pytest.raises(SystemExit, match="--no-check"):
            main(command)
    assert _users(db) == {}
    assert not picture.exists()
    assert not env.exists()


def test_a_picture_for_someone_else_needs_no_code(
    db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    picture = tmp_path / "qr.png"
    main(["add", "other", "--no-check", "--qr", str(picture)])
    assert picture.read_bytes().startswith(b"\x89PNG")
    assert picture.stat().st_mode & 0o777 == 0o600
    assert list(_users(db)) == ["other"]
    with pytest.raises(SystemExit, match="already there"):
        main(["add", "third", "--no-check", "--qr", str(picture)])
    assert list(_users(db)) == ["other"]


def test_a_reset_gives_a_new_key(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["add", "anuj", "--no-check"])
    old = _users(db)["anuj"]
    capsys.readouterr()
    terminal = _answers(monkeypatch, capsys, "code")
    main(["reset", "ANUJ"])
    assert _users(db) == {"anuj": key_in(terminal.seen)} != {"anuj": old}
    with pytest.raises(SystemExit, match="no user"):
        main(["reset", "nobody"])


def test_removing_asks_first_and_warns_of_the_last(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("anuj", "other"):
        main(["add", name, "--no-check"])
    _answers(monkeypatch, capsys, "no")
    with pytest.raises(SystemExit, match="nobody was removed"):
        main(["remove", "other"])
    main(["remove", "other", "--yes"])
    assert "last user" not in capsys.readouterr().out
    terminal = _answers(monkeypatch, capsys, "yes")
    main(["remove", "anuj"])
    assert "last user" in terminal.seen
    assert _users(db) == {}


def test_an_older_database_is_left_as_it_is(db: Path) -> None:
    sqlite3.connect(db).execute("CREATE TABLE ticks (key TEXT)").connection.close()
    before = db.read_bytes()
    for command in (["add", "anuj", "--no-check"], ["list"]):
        with pytest.raises(SystemExit, match="start the app once"):
            main(command)
    assert db.read_bytes() == before


def test_only_adding_makes_a_database(db: Path) -> None:
    with pytest.raises(SystemExit, match="no database"):
        main(["list"])
    assert not db.exists()


def test_a_servers_users_go_into_its_settings_file(
    db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = tmp_path / "deploy" / "home.env"
    env.parent.mkdir()
    env.write_text("TRADEDISHA_FEED_PROVIDER=upstox\nTRADEDISHA_SIGN_IN=false\n# a note")
    terminal = _answers(monkeypatch, capsys, "code")
    main(["new", "Zoë A.", "--env", str(env)])
    first = key_in(terminal.seen)
    main(["new", "other", "--env", str(env), "--no-check"])

    assert env.stat().st_mode & 0o777 == 0o600
    assert env.read_text().startswith("TRADEDISHA_FEED_PROVIDER=upstox\n# a note\n")
    read = CoreSettings(_env_file=env)
    assert read.sign_in is True
    assert read.feed_provider == "upstox"
    given = {n: s.get_secret_value() for n, s in read.users.items()}
    assert list(given) == ["Zoë A.", "other"]
    assert given["Zoë A."] == first
    assert first not in repr(read)
    assert not db.exists()

    # the app takes them; a lost phone's new key is one more run
    conn = connect(tmp_path / "server.sqlite", [])
    users = Users(conn)
    users.seed(given)
    _answers(monkeypatch, capsys, "no")
    with pytest.raises(SystemExit, match="nothing changed"):
        main(["new", "OTHER", "--env", str(env), "--no-check"])
    main(["new", "other", "--env", str(env), "--no-check", "--yes"])
    again = {n: s.get_secret_value() for n, s in CoreSettings(_env_file=env).users.items()}
    assert again["Zoë A."] == first
    assert again["other"] != given["other"]
    users.seed(again)
    assert {u.name: u.secret for u in users.all()} == again
    conn.close()
