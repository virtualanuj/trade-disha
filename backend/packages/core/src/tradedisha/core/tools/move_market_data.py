"""Move earlier days' market data out of the database into day files (spec §8.4).

    uv run python -m tradedisha.core.tools.move_market_data             # the database in .env
    uv run python -m tradedisha.core.tools.move_market_data --db PATH

Every day before today of the ticks and the bias minutes is copied into its day file
(`<name>.days/<table>/<day>.parquet` beside the database), checked row by row against the
database, and only then deleted from it; the recorded file is compacted at the end. A day
whose check fails stays in the database. Day files written by an older build are rewritten
first. Run it with the app stopped; the running app moves each new day by itself, with
`--copy-only` in a process of its own (the copy alone: the app deletes).
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from tradedisha.core.appsettings import load_settings
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.store.day_files import configure
from tradedisha.core.store.db import connect, read_only, recorded_path
from tradedisha.core.store.move import as_line, copy_days, covered, delete_now
from tradedisha.core.tools.compact import app_running, compact

MB = 1024 * 1024


def main(argv: Sequence[str] | None = None) -> None:
    """Move the days before today (or `--before`) of the database in `.env` or `--db`."""
    base = load_settings()
    parser = ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--db", type=Path, default=base.db_path, help="database file")
    parser.add_argument(
        "--before",
        type=date.fromisoformat,
        default=ms_to_ist(epoch_ms_now()).date(),
        help="move the days before this one (today)",
    )
    parser.add_argument("--memory-mb", type=int, default=base.day_files_memory_mb)
    parser.add_argument(
        "--copy-only",
        action="store_true",
        help="write and check the day files, delete nothing; one JSON line a day",
    )
    args = parser.parse_args(argv)
    db: Path = args.db
    if not db.exists():
        raise SystemExit(f"no database at {db}")
    configure(args.memory_mb)
    if args.copy_only:
        src = read_only(db)
        try:
            for done in copy_days(src, args.before):
                sys.stdout.write(as_line(done))
                sys.stdout.flush()
        finally:
            src.close()
        return
    if app_running(base.bind_host, base.bind_port):
        raise SystemExit(
            f"TradeDisha is running on {base.bind_host}:{base.bind_port}; stop it first, "
            "then run this again (the running app moves each new day by itself)"
        )
    failed = moved = 0
    conn = connect(db)
    try:
        for done in copy_days(conn, args.before):
            day = date.fromisoformat(done.day)
            error = done.error
            if error is None and not covered(conn, done.table, day):
                error = "the day's file does not hold it"
            if error is not None:
                failed += 1
                sys.stdout.write(f"{done.day} {done.table}: NOT MOVED: {error}\n")
                continue
            delete_now(conn, done.table, day)
            moved += 1
            sys.stdout.write(f"{done.day} {done.table}: {done.rows:,} rows moved\n")
            sys.stdout.flush()
    finally:
        conn.close()
    if moved:
        recorded = Path(recorded_path(db))
        file = recorded if recorded.exists() else db
        r = compact(file)
        sys.stdout.write(f"{file}: {r.bytes_before / MB:,.0f} MB -> {r.bytes_after / MB:,.0f} MB\n")
    if failed:
        raise SystemExit(f"{failed} day(s) were not moved and are still in the database")


if __name__ == "__main__":
    main()
