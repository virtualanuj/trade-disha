"""What the app's data takes on disk, and what else is in its folder (spec §9.5).

Every file is counted in exactly one line, so the lines add up to the total. Sizes are the
files' own, as a file manager gives them. Nothing is written."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Literal

from tradedisha.core.store.day_files import days_folder
from tradedisha.core.store.db import database_files, recorded_path

SHOWN = 10  # other items named; the rest are one line

# `database` in place of `books` and `recorded` for one not divided yet (`make split`)
AppLine = Literal["database", "books", "recorded", "day_files", "backups", "broker_files", "logs"]


@dataclass(frozen=True)
class AppItem:
    id: AppLine
    bytes: int


@dataclass(frozen=True)
class OtherItem:
    """Something in the data folder that is not the app's: a file, or a folder whole."""

    name: str | None  # None: the smallest ones, `items` of them
    bytes: int
    items: int = 1


@dataclass(frozen=True)
class DiskUse:
    folder: str
    app: tuple[AppItem, ...]
    other: tuple[OtherItem, ...]  # the largest first
    free_bytes: int | None  # on the data folder's disk; None: could not be read

    @property
    def app_bytes(self) -> int:
        return sum(a.bytes for a in self.app)

    @property
    def other_bytes(self) -> int:
        return sum(o.bytes for o in self.other)

    @property
    def total_bytes(self) -> int:
        return self.app_bytes + self.other_bytes


def _sizes(folder: Path, *, deep: bool = True) -> Iterator[tuple[Path, int]]:
    """The files in a folder, and below it when `deep`, with their sizes. A link is not
    followed, and a file that goes meanwhile is left out."""
    for at, folders, names in os.walk(folder):
        for name in names:
            path = Path(at, name)
            try:
                size = 0 if path.is_symlink() else path.lstat().st_size
            except OSError:
                continue
            yield path, size
        if not deep:
            folders.clear()


def disk_use(
    data_dir: Path,
    *,
    db_path: Path,
    backup_dir: Path,
    log_dir: Path,
    broker_files: Sequence[str],
) -> DiskUse:
    """The data folder whole, and what the app keeps outside it: its database, and the
    files directly in the backup and log folders (the rest of such a disk is not ours).
    `broker_files` are the name patterns of what the connectors download."""
    data, db = data_dir.resolve(), db_path.resolve()
    recorded = Path(recorded_path(db))
    days = days_folder(db)
    folders: dict[Path, AppLine] = {backup_dir.resolve(): "backups", log_dir.resolve(): "logs"}
    if days is not None:
        folders[days] = "day_files"
    folders.pop(data, None)  # one kept in the data folder itself cannot be told apart
    divided = recorded.exists()
    lines: list[AppLine] = ["books", "recorded"] if divided else ["database"]
    app: dict[AppLine, int] = dict.fromkeys(
        [*lines, "day_files", "backups", "broker_files", "logs"], 0
    )
    db_files: dict[Path, AppLine] = {
        f: "recorded" if f.name.startswith(recorded.name) else lines[0] for f in database_files(db)
    }
    others: dict[str, int] = {}

    def count(path: Path, size: int) -> None:
        line = db_files.get(path)
        if line is None:
            line = next((folders[p] for p in path.parents if p in folders), None)
        kept = path.parent == data and any(fnmatch(path.name, p) for p in broker_files)
        if line is None and kept:
            line = "broker_files"
        if line is not None:
            app[line] += size
        else:
            name = path.relative_to(data).parts[0]
            others[name] = others.get(name, 0) + size

    for path, size in _sizes(data):
        count(path, size)
    for folder, line in folders.items():
        if not folder.is_relative_to(data):
            for path, size in _sizes(folder, deep=line == "day_files"):
                if path not in db_files:
                    count(path, size)
    for path in db_files:
        if not path.is_relative_to(data) and path.is_file():
            count(path, path.stat().st_size)

    ranked = sorted(others.items(), key=lambda o: (-o[1], o[0]))
    named = [OtherItem(name, size) for name, size in ranked[:SHOWN]]
    if rest := ranked[SHOWN:]:
        named.append(OtherItem(None, sum(size for _, size in rest), len(rest)))
    try:
        free = shutil.disk_usage(data).free
    except OSError:
        free = None
    items = tuple(AppItem(line, size) for line, size in app.items())
    return DiskUse(str(data), items, tuple(named), free)
