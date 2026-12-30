"""Back the books up now (spec §8.3), whether the app is running or not.

    uv run python -m tradedisha.core.tools.backup            # the database in .env
    uv run python -m tradedisha.core.tools.backup --db PATH --to FOLDER

The copy takes today's name in the backups folder, in place of today's earlier one. To go
back to a backup: stop the app and copy the backup over the database file; the recorded file
beside it (`<name>.recorded.sqlite`) stays as it is.
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path

from tradedisha.core.appsettings import load_settings
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.store.backup import BackupError, back_up


def main(argv: Sequence[str] | None = None) -> None:
    """Back up the database in `.env` or `--db` into the settings' folder or `--to`."""
    base = load_settings()
    parser = ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--db", type=Path, default=base.db_path, help="database file")
    parser.add_argument("--to", type=Path, default=base.backup_dir, help="backups folder")
    args = parser.parse_args(argv)
    db: Path = args.db
    if not db.exists():
        raise SystemExit(f"no database at {db}")
    today = ms_to_ist(epoch_ms_now()).date()
    try:  # asked for by hand, so one is taken even where the app takes none
        made = back_up(db, args.to, today, keep=max(base.backup_keep_days, 1))
    except BackupError as exc:
        raise SystemExit(str(exc)) from exc
    assert made is not None
    sys.stdout.write(f"{made} ({made.stat().st_size / 1024 / 1024:,.1f} MB)\n")


if __name__ == "__main__":
    main()
