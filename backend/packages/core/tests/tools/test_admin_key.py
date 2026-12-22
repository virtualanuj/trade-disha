"""The command that adds, lists and removes Admin's keys."""

import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from dotenv import dotenv_values

from tradedisha.core.appsettings import load_settings
from tradedisha.core.codes import otpauth_uri
from tradedisha.core.config import CoreSettings
from tradedisha.core.store.admin_keys import AdminKeys
from tradedisha.core.store.db import connect
from tradedisha.core.tools import admin_key


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "t.sqlite"
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    monkeypatch.setenv("TRADEDISHA_DB_PATH", str(path))
    return path


def _names(db: Path) -> list[str]:
    conn = connect(db, [])
    try:
        return [k.name for k in AdminKeys(conn).all()]
    finally:
        conn.close()


def test_the_address_an_authenticator_app_reads() -> None:
    uri = urlsplit(otpauth_uri("Anne's phone & tab", "ABCD"))
    assert (uri.scheme, uri.netloc) == ("otpauth", "totp")
    assert unquote(uri.path) == "/TradeDisha:Anne's phone & tab"
    assert parse_qs(uri.query) == {
        "secret": ["ABCD"],
        "issuer": ["TradeDisha"],
        "algorithm": ["SHA1"],
        "digits": ["6"],
        "period": ["30"],
    }


def test_add_list_and_remove(
    db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_key.main(["add", "Old phone"])
    out = capsys.readouterr().out
    assert str(db) in out
    assert "█" in out or "▄" in out  # the QR code
    admin_key.main(["add", "New phone"])
    assert _names(db) == ["Old phone", "New phone"]

    capsys.readouterr()
    admin_key.main(["list"])
    assert "New phone: added " in capsys.readouterr().out
    with pytest.raises(SystemExit, match="already a key"):
        admin_key.main(["add", "old phone"])
    with pytest.raises(SystemExit, match="no key named"):
        admin_key.main(["remove", "Tablet"])

    answers = iter(["no", "yes", "yes"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    admin_key.main(["remove", "old phone"])
    assert _names(db) == ["Old phone", "New phone"]
    admin_key.main(["remove", "old phone"])
    assert _names(db) == ["New phone"]
    admin_key.main(["remove", "New phone"])
    assert "open to everyone" in capsys.readouterr().out
    assert _names(db) == []


def test_off_and_on_keep_the_keys(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit, match="no key"):
        admin_key.main(["on"])
    admin_key.main(["add", "Phone"])
    admin_key.main(["off"])
    capsys.readouterr()
    admin_key.main(["list"])
    assert "switched off" in capsys.readouterr().out
    admin_key.main(["on"])
    assert _names(db) == ["Phone"]


def test_keys_made_for_a_server_go_in_its_settings_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env, qr = tmp_path / "deploy" / "home.env", tmp_path / "deploy" / "keys"
    env.parent.mkdir()
    env.write_text("# the server\nTRADEDISHA_FEED_PROVIDER=upstox\n")
    new = ["new", "--env", str(env), "--qr", str(qr)]
    admin_key.main([*new, "Anne's phone"])
    first = json.loads(dotenv_values(env)[admin_key.ENV_KEY] or "")
    admin_key.main([*new, "Tablet"])
    held = json.loads(dotenv_values(env)[admin_key.ENV_KEY] or "")
    assert list(held) == ["Anne's phone", "Tablet"]
    assert held["Anne's phone"] == first["Anne's phone"]
    assert env.read_text().startswith("# the server\nTRADEDISHA_FEED_PROVIDER=upstox\n")
    assert env.read_text().count(admin_key.ENV_KEY) == 1
    assert sorted(p.name for p in qr.iterdir()) == ["Anne-s-phone.png", "Tablet.png"]
    assert {p.stat().st_mode & 0o777 for p in [env, *qr.iterdir()]} == {0o600}
    assert held["Tablet"] not in capsys.readouterr().out

    with pytest.raises(SystemExit, match="already a key"):
        admin_key.main([*new, "tablet"])
    assert json.loads(dotenv_values(env)[admin_key.ENV_KEY] or "") == held


def test_the_app_reads_the_keys_the_command_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / ".env"
    admin_key.main(["new", "--env", str(env), "--qr", str(tmp_path / "q"), "Anne's phone"])
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    monkeypatch.setenv("TRADEDISHA_APP", "full")
    keys = load_settings().admin_keys
    assert list(keys) == ["Anne's phone"]
    assert keys["Anne's phone"].get_secret_value() not in repr(keys)


def test_the_owner_of_a_server_with_accounts(tmp_path: Path) -> None:
    env, qr = tmp_path / "home.env", tmp_path / "keys"
    env.write_text("TRADEDISHA_ACCOUNTS=true\n")
    admin_key.main(["owner", "--env", str(env), "--qr", str(qr), "Anne O'N", "98000 00001"])
    first = CoreSettings(_env_file=env).owner
    assert first is not None
    assert (first.name, first.phone) == ("Anne O'N", "+919800000001")
    (picture,) = qr.iterdir()
    assert picture.stat().st_mode & 0o777 == env.stat().st_mode & 0o777 == 0o600
    args = ["owner", "--env", str(env), "--qr", str(qr)]
    with pytest.raises(SystemExit, match="already there"):
        admin_key.main([*args, "Anne O'N", "9800000001"])
    with pytest.raises(SystemExit, match="not a phone number"):
        admin_key.main([*args, "Anne", "12"])
    picture.unlink()
    admin_key.main([*args, "Anne O'N", "9800000001"])
    second = CoreSettings(_env_file=env).owner
    assert second is not None
    assert second.key != first.key
    assert env.read_text().count("TRADEDISHA_OWNER") == 1
