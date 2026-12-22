"""Add, list or remove the authenticator keys that open Admin (spec §14.5).

    uv run python -m tradedisha.core.tools.admin_key add "My phone"
    uv run python -m tradedisha.core.tools.admin_key list
    uv run python -m tradedisha.core.tools.admin_key remove "My phone"

    uv run python -m tradedisha.core.tools.admin_key off        # or on: the lock, keys kept
    uv run python -m tradedisha.core.tools.admin_key new --env F --qr DIR "Phone 1" "Phone 2"

(`make admin-key NAME="My phone"`, `make admin-keys`, `make admin-key-remove NAME=...`.)
`add` draws a QR code to scan with an authenticator app. It works on the database in `.env`
while the app runs, and takes effect at once. The first key locks Admin; each key works until
it is removed.

`new` makes keys for a server before it is deployed, with no database: it adds them to the
`TRADEDISHA_ADMIN_KEYS` line of the server's settings file and saves each QR code as a picture to
scan. The server adds them at its next start.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

import segno
from dotenv import dotenv_values

from tradedisha.core.admin_lock import DIGITS, STEP_MS, AdminLock
from tradedisha.core.appsettings import load_settings
from tradedisha.core.clock import IST, epoch_ms_now
from tradedisha.core.store.admin_keys import (
    AdminKey,
    AdminKeyError,
    AdminKeys,
    clean_name,
    new_secret,
)
from tradedisha.core.store.db import connect

ISSUER = "TradeDisha"
ENV_KEY = "TRADEDISHA_ADMIN_KEYS"


def otpauth_uri(key: AdminKey) -> str:
    """The address an authenticator app reads from the QR code."""
    query = urlencode(
        {
            "secret": key.secret,
            "issuer": ISSUER,
            "algorithm": "SHA1",
            "digits": DIGITS,
            "period": STEP_MS // 1000,
        }
    )
    return f"otpauth://totp/{ISSUER}:{quote(key.name, safe='')}?{query}"


def qr_text(uri: str) -> str:
    out = io.StringIO()
    segno.make(uri, micro=False).terminal(out, border=2, compact=True)
    return out.getvalue()


def _when(ms: int | None) -> str:
    return "never" if ms is None else f"{datetime.fromtimestamp(ms / 1000, IST):%d/%m/%Y %H:%M}"


def _add(keys: AdminKeys, name: str) -> str:
    key = keys.add(name, epoch_ms_now())
    typed = " ".join(key.secret[i : i + 4] for i in range(0, len(key.secret), 4))
    return (
        f"{qr_text(otpauth_uri(key))}\n"
        f'Key "{key.name}" added; it works now. Scan the code with an authenticator app, or type:\n'
        f"  {typed}\n"
        "It is not shown again. Anyone who has it can open Admin.\n"
    )


def _list(keys: AdminKeys) -> str:
    rows = [
        f"{k.name}: added {_when(k.created_at)}, last used {_when(k.last_used_at)}\n"
        for k in keys.all()
    ]
    return "".join(rows) or "no keys: Admin is not locked\n"


def _remove(keys: AdminKeys, name: str) -> str:
    found = keys.all()
    key = next((k for k in found if k.name.lower() == name.strip().lower()), None)
    if key is None:
        raise AdminKeyError(f'there is no key named "{name}"')
    if len(found) == 1:
        sys.stdout.write("This is the last key: without it Admin is open to everyone.\n")
    if input(f'Remove "{key.name}"? Type yes: ').strip().lower() != "yes":
        return "nothing removed\n"
    keys.remove(key.id, allow_last=len(found) == 1)
    return f'"{key.name}" removed: its codes no longer work\n'


def _private(path: Path, data: bytes) -> None:
    """Write a file only its owner can read, whole or not at all."""
    part = path.with_name(path.name + ".part")
    part.unlink(missing_ok=True)
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    part.replace(path)


def new_keys(names: Sequence[str], env: Path, qr_dir: Path) -> str:
    """Make a key per name for a server not deployed yet. The keys already in the file stay."""
    text = env.read_text() if env.exists() else ""
    held: dict[str, str] = json.loads(dotenv_values(stream=io.StringIO(text)).get(ENV_KEY) or "{}")
    lines = []
    qr_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    env.parent.mkdir(parents=True, exist_ok=True)
    made: dict[Path, bytes] = {}
    for name in map(clean_name, names):
        if "\\" in name or '"' in name:
            raise AdminKeyError("a name cannot have a quote mark or a backslash")
        if name.lower() in (n.lower() for n in held):
            raise AdminKeyError(f'there is already a key named "{name}" in {env}')
        held[name] = new_secret()
        slug = re.sub(r"[^\w-]+", "-", name).strip("-") or "key"
        path = qr_dir / f"{slug}.png"
        if path in made or path.exists():
            raise AdminKeyError(f"{path} is already there: choose another name, or delete it")
        png = io.BytesIO()
        uri = otpauth_uri(AdminKey(0, name, held[name], 0, None, 0))
        segno.make(uri, micro=False).save(png, kind="png", scale=8)
        made[path] = png.getvalue()
        lines.append(f"{name}: {path}\n")
    # single quotes keep the JSON whole in a .env; an apostrophe goes as its escape
    line = f"{ENV_KEY}='{json.dumps(held).replace(chr(39), chr(92) + 'u0027')}'"
    kept = [x for x in text.splitlines() if not re.match(rf"\s*(export\s+)?{ENV_KEY}\s*=", x)]
    _private(env, ("\n".join([*kept, line]) + "\n").encode())
    for path, data in made.items():
        _private(path, data)
    return (
        "".join(lines) + f"keys written to {env}; the server adds them at its next start.\n"
        "Scan each picture with that person's authenticator app, then delete it. Whoever has a\n"
        "picture or the file can open Admin: send them privately, never commit them.\n"
    )


def _switch(conn_keys: AdminLock, on: bool) -> str:
    conn_keys.switch(on)
    if on:
        return "the lock is on: Admin asks for a code\n"
    return "the lock is off: Admin is open to anyone who can open the page. The keys are kept\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("add").add_argument("name")
    sub.add_parser("list")
    sub.add_parser("remove").add_argument("name")
    sub.add_parser("on")
    sub.add_parser("off")
    new = sub.add_parser("new")
    new.add_argument("--env", type=Path, required=True, help="the server's settings file")
    new.add_argument("--qr", type=Path, required=True, help="the folder for the QR codes")
    new.add_argument("names", nargs="+")
    args = parser.parse_args(argv)
    if args.command == "new":
        try:
            sys.stdout.write(new_keys(args.names, args.env, args.qr))
        except (AdminKeyError, json.JSONDecodeError) as exc:
            raise SystemExit(str(exc)) from exc
        return
    db = load_settings().db_path
    sys.stdout.write(f"database: {db}\n")
    conn = connect(db, [])  # core's tables alone; the app adds its own
    try:
        keys = AdminKeys(conn)
        if args.command == "add":
            text = _add(keys, args.name)
        elif args.command == "list":
            text = _list(keys) + ("" if keys.lock_on() else "the lock is switched off\n")
        elif args.command in ("on", "off"):
            text = _switch(AdminLock(conn), args.command == "on")
        else:
            text = _remove(keys, args.name)
        sys.stdout.write(text)
    except AdminKeyError as exc:
        raise SystemExit(str(exc)) from exc
    finally:
        conn.close()


if __name__ == "__main__":
    main()
