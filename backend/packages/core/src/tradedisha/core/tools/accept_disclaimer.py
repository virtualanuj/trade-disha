"""Accept today's disclaimer from the command line (spec §10.5).

    uv run python -m tradedisha.core.tools.accept_disclaimer          # asks for a typed "yes"
    uv run python -m tradedisha.core.tools.accept_disclaimer --yes    # for a script

For scripts, and for a user the page or its server will not let in. It writes to the database
itself, with the app running or stopped, and never makes or upgrades one. It ends with 0 once
today is accepted, and with 1 when it is not.
"""

from __future__ import annotations

import argparse
import contextlib
import sqlite3
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path

from tradedisha.core.appsettings import load_settings
from tradedisha.core.disclaimer import INTRO, POINTS, TITLE, Disclaimer

WIDTH = 88


def _wording() -> str:
    lines = [TITLE, "", *textwrap.wrap(INTRO, WIDTH, break_on_hyphens=False)]
    for title, text in POINTS:
        lines += ["", title, *textwrap.wrap(text, WIDTH, break_on_hyphens=False)]
    return "\n".join((*lines, ""))


def _open(db: Path) -> sqlite3.Connection:
    """The app's database, as it is: opened plainly, so no migration runs on it here."""
    if not db.is_file():
        raise SystemExit(f"no database at {db}: start the app once, then run this again")
    conn = sqlite3.connect(db, isolation_level=None)
    known = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'disclaimer_acceptances'"
    ).fetchone()
    if known is None:
        conn.close()
        raise SystemExit(f"{db} is from an older version: start the app once, then run this again")
    return conn


def _typed_yes() -> bool:
    if not sys.stdin.isatty():
        raise SystemExit("not accepted: with no terminal to ask at, a script must say --yes")
    sys.stdout.write('Type "yes" if you have read this and accept it: ')
    sys.stdout.flush()
    return sys.stdin.readline().strip().lower() == "yes"


def main(argv: Sequence[str] | None = None) -> None:
    """Show the wording and record today as accepted, in the database in `.env` or `--db`."""
    settings = load_settings()
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--db", type=Path, default=settings.db_path, help="database file")
    parser.add_argument("--yes", action="store_true", help="accept without asking (for scripts)")
    args = parser.parse_args(argv)
    with contextlib.closing(_open(args.db)) as conn:
        disclaimer = Disclaimer(conn, settings.app)
        day = f"{disclaimer.today():%d/%m/%Y}"
        if disclaimer.accepted():
            sys.stdout.write(f"already accepted for {day}\n")
            return
        sys.stdout.write(_wording() + "\n")
        if not args.yes and not _typed_yes():
            raise SystemExit("not accepted")
        disclaimer.accept("cli")
        sys.stdout.write(f"accepted for {day}\n")


if __name__ == "__main__":
    main()
