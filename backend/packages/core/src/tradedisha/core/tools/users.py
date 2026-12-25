"""The people who may sign in (spec §10.6), from the command line, the only place they are made.

    uv run python -m tradedisha.core.tools.users add NAME      # draws the QR code to scan
    uv run python -m tradedisha.core.tools.users list
    uv run python -m tradedisha.core.tools.users reset NAME    # a new key, for a lost phone
    uv run python -m tradedisha.core.tools.users remove NAME
    uv run python -m tradedisha.core.tools.users new NAME --env FILE   # for a server to come

All but `new` write to the database in `.env`, with the app running or stopped, and it counts at
once. `new` touches no database: it writes the user into a server's settings file, and the app
takes them from there when it starts. A user is kept only once a code from the phone shows that
the scan worked; `--no-check` leaves that out, for a picture (`--qr`) sent to someone else.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

import segno
from dotenv import dotenv_values

from tradedisha.core.appsettings import load_settings
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.codes import matching_steps, new_secret, otpauth_uri
from tradedisha.core.store.db import connect
from tradedisha.core.users import UserError, Users, clean_name

USERS_KEY = "TRADEDISHA_USERS"
SIGN_IN_KEY = "TRADEDISHA_SIGN_IN"
TRIES = 3


def _say(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _ask(question: str, otherwise: str) -> str:
    """A line typed at the terminal; with no terminal, stop and say what to give instead."""
    if not sys.stdin.isatty():
        raise UserError(f"there is no terminal to ask at: {otherwise}")
    _say(question)
    return sys.stdin.readline().strip()


def _agreed(question: str) -> bool:
    return _ask(f"{question} Type yes: ", "a script must say --yes").lower() == "yes"


# -- the key and its QR code ----------------------------------------------------------------


def _private(path: Path, data: bytes) -> None:
    """Write a file only its owner can read, whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.unlink(missing_ok=True)
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    part.replace(path)


def _pair(name: str, args: argparse.Namespace) -> str:
    """A new key, shown as a QR code, and proved by a code from the phone it was scanned with."""
    picture: Path | None = args.qr
    if picture is not None and picture.exists():
        raise UserError(f"{picture} is already there: choose another file, or delete it")
    secret = new_secret()
    code = segno.make(otpauth_uri(name, secret), micro=False)
    drawn = io.StringIO()
    code.terminal(drawn, border=2, compact=True)
    typed = " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))
    _say(
        f"{drawn.getvalue()}\nScan this with an authenticator app, or type the key into it:\n"
        f"  {typed}\nIt is not shown again. Whoever has it can sign in as {name}.\n"
    )
    if not args.no_check:
        _check(secret)
    if picture is not None:
        png = io.BytesIO()
        code.save(png, kind="png", scale=8)
        _private(picture, png.getvalue())
        _say(f"The QR code is in {picture}: delete it once it is scanned.\n")
    return secret


def _check(secret: str) -> None:
    _say("\nNot saved yet: type a code from the phone here first. Signing in works after that.\n")
    for _ in range(TRIES):
        code = _ask("The 6-digit code it shows: ", "say --no-check to leave the phone unproved")
        if matching_steps(secret, code, epoch_ms_now()):
            return
        _say("That is not its code. Check that the phone sets its time itself.\n")
    raise UserError("nothing was saved: delete the entry from the phone and start again")


# -- a server's settings file ----------------------------------------------------------------


def _with_lines(text: str, values: dict[str, str]) -> str:
    """The settings file's text with each key's line replaced, or added at the end."""
    names = "|".join(map(re.escape, values))
    held = re.compile(rf"\s*(export\s+)?({names})\s*=")
    kept = [line for line in text.splitlines() if not held.match(line)]
    return "\n".join([*kept, *(f"{k}={v}" for k, v in values.items())]) + "\n"


def _new(args: argparse.Namespace) -> None:
    """Add a user to a server's settings file, and turn the sign-in on there."""
    env: Path = args.env
    name = clean_name(args.name)
    text = env.read_text() if env.exists() else ""
    try:
        given = json.loads(dotenv_values(stream=io.StringIO(text)).get(USERS_KEY) or "{}")
    except json.JSONDecodeError as exc:
        raise UserError(f"{env}: {USERS_KEY} is not as this command writes it") from exc
    same = next((n for n in given if n.lower() == name.lower()), None)
    if same is not None:
        if not args.yes and not _agreed(f'"{same}" is there already. Replace their key?'):
            raise UserError("nothing changed")
        del given[same]
    given[name] = _pair(name, args)
    lines = {SIGN_IN_KEY: "true", USERS_KEY: f"'{json.dumps(given)}'"}
    _private(env, _with_lines(text, lines).encode())
    _say(
        f'"{name}" is in {env}, with the sign-in on. The server takes the user from there when it'
        " next starts.\nThe file holds the key: never commit it.\n"
    )


# -- the database ----------------------------------------------------------------------------


def _open(db: Path, *, make: bool) -> sqlite3.Connection:
    """The database as it is: one from an older version is left alone, as an app of that version
    may be running on it. `make`: a new one when there is none."""
    if not db.is_file():
        if not make:
            raise UserError(f"there is no database at {db}")
        return connect(db, [])  # core's tables alone; the app adds its own
    conn = sqlite3.connect(db, isolation_level=None)
    known = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'users'")
    if known.fetchone() is None:
        conn.close()
        raise UserError(f"{db} is from an older version: start the app once, then run this again")
    return conn


def _list(users: Users) -> str:
    def when(ms: int | None) -> str:
        return "never" if ms is None else f"{ms_to_ist(ms):%d/%m/%Y %H:%M}"

    rows = [
        f"{u.name}: added {when(u.created_ts)}, last signed in {when(u.last_used_ts)}\n"
        for u in users.all()
    ]
    return "".join(rows) or "there are no users\n"


def _add(users: Users, args: argparse.Namespace) -> None:
    name = clean_name(args.name)
    if any(u.name.lower() == name.lower() for u in users.all()):
        raise UserError(f'there is already a user "{name}"')
    users.add(name, _pair(name, args))
    _say(f'"{name}" can sign in now.\n')


def _remove(users: Users, args: argparse.Namespace) -> None:
    row = users.get(args.name)
    if len(users.all()) == 1:
        _say("This is the last user: with the sign-in on, nobody can use the app without one.\n")
    if not args.yes and not _agreed(f'Remove "{row.name}"?'):
        raise UserError("nobody was removed")
    users.remove(row.name)
    _say(f'"{row.name}" was removed and signed out everywhere.\n')


def _in_database(args: argparse.Namespace) -> None:
    settings = load_settings()
    db: Path = args.db or settings.db_path
    with contextlib.closing(_open(db, make=args.command == "add")) as conn:
        _say(f"database: {db}\n")
        users = Users(conn)
        if args.command == "list":
            _say(_list(users))
        elif args.command == "add":
            _add(users, args)
        elif args.command == "reset":
            name = users.get(args.name).name
            users.reset(name, _pair(name, args))
            _say(f'"{name}" has a new key; the old one no longer works.\n')
        else:
            _remove(users, args)
    if not settings.sign_in:
        _say(f"The sign-in is off here ({SIGN_IN_KEY}): nobody is asked for a code.\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    helps = {
        "add": "add a user to this home's database",
        "list": "the users, and when each last signed in",
        "reset": "a new key for a user, whose old one ends",
        "remove": "end a user's access",
        "new": "add a user to the settings file of a server not started yet",
    }
    for command, text in helps.items():
        p = sub.add_parser(command, help=text)
        if command == "new":
            p.add_argument("--env", type=Path, required=True, help="the server's settings file")
        else:
            p.add_argument("--db", type=Path, help="database file")
        if command != "list":
            p.add_argument("name")
        if command in ("add", "reset", "new"):
            p.add_argument("--qr", type=Path, help="save the QR code as a PNG picture too")
            p.add_argument("--no-check", action="store_true", help="ask for no code")
        if command in ("remove", "new"):
            p.add_argument("--yes", action="store_true", help="do not ask first (for scripts)")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    try:
        if args.command == "new":
            _new(args)
        else:
            _in_database(args)
    except UserError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
