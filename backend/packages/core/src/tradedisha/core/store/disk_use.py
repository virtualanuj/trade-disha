"""What the app's data takes on disk, and what else is in its folder (spec §8.5).

Every file is counted in exactly one line, so the lines add up to the total. Sizes are the
files' own, as a file manager gives them. Nothing is written."""

from __future__ import annotations

import os
import shutil
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Literal

from tradedisha.core.store.day_files import days_folder
from tradedisha.core.store.db import database_files, recorded_path

SHOWN = 10  # other items named; the rest are one line

# `database` in place of `books` and `recorded` for one not divided yet (`make split`)
DataLine = Literal["database", "books", "recorded", "day_files", "backups"]
AppLine = Literal["program", "broker_files", "logs"]
Line = DataLine | AppLine
APP_LINES: tuple[AppLine, ...] = ("program", "broker_files", "logs")


@dataclass(frozen=True)
class DataItem:
    """What the owner would miss: trades, prices recorded, their backups."""

    id: DataLine
    bytes: int


@dataclass(frozen=True)
class AppItem:
    """What the app runs from, downloads again or writes about itself."""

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
    data: tuple[DataItem, ...]
    app: tuple[AppItem, ...]
    other: tuple[OtherItem, ...]  # the largest first
    free_bytes: int | None  # on the data folder's disk; None: could not be read

    @property
    def data_bytes(self) -> int:
        return sum(d.bytes for d in self.data)

    @property
    def app_bytes(self) -> int:
        return sum(a.bytes for a in self.app)

    @property
    def other_bytes(self) -> int:
        return sum(o.bytes for o in self.other)

    @property
    def total_bytes(self) -> int:
        return self.data_bytes + self.app_bytes + self.other_bytes


def program_folders(environment: Path, page: Path) -> list[Path]:
    """Where the app's own files are: the bundle (`scripts/build.sh`) its Python
    environment is in; run from source, that environment and the built page."""
    bundle = environment.parent
    if (bundle / "MANIFEST").is_file() and (bundle / "run.sh").is_file():
        return [bundle]
    return [environment, page]


def _sizes(
    folder: Path, *, deep: bool = True, but: Collection[Path] = ()
) -> Iterator[tuple[Path, int]]:
    """The files in a folder, and below it when `deep`, with their sizes, the folders in
    `but` left out. A link is not followed, and a file that goes meanwhile is left out."""
    for at, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if Path(at, f) not in but]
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
    program: Sequence[Path] = (),
    divided: bool = True,
) -> DiskUse:
    """The data folder whole, and what the app keeps outside it: its database, the
    `program` folders, and the files directly in the backup and log folders (the rest of
    such a disk is not ours).
    `broker_files` are the name patterns of what the connectors download. A database not
    `divided` yet has everything in the books' file, and the recorded one beside it is empty."""
    data, db = data_dir.resolve(), db_path.resolve()
    recorded = Path(recorded_path(db))
    days = days_folder(db)
    folders: dict[Path, Line] = {p.resolve(): "program" for p in program}
    folders |= {backup_dir.resolve(): "backups", log_dir.resolve(): "logs"}
    if days is not None:
        folders[days] = "day_files"
    folders.pop(data, None)  # one kept in the data folder itself cannot be told apart
    both: tuple[DataLine, ...] = ("books", "recorded") if divided else ("database",)
    data_lines: tuple[DataLine, ...] = (*both, "day_files", "backups")
    sizes: dict[Line, int] = dict.fromkeys((*data_lines, *APP_LINES), 0)
    db_files: dict[Path, Line] = {
        f: both[-1] if f.name.startswith(recorded.name) else both[0] for f in database_files(db)
    }
    others: dict[str, int] = {}

    def count(path: Path, size: int) -> None:
        line = db_files.get(path)
        if line is None:
            line = next((folders[p] for p in path.parents if p in folders), None)
        ours = path.parent == data and any(fnmatch(path.name, p) for p in broker_files)
        if line is None and ours:
            line = "broker_files"
        if line is not None:
            sizes[line] += size
        else:
            name = path.relative_to(data).parts[0]
            others[name] = others.get(name, 0) + size

    for path, size in _sizes(data):
        count(path, size)
    roots = {data, *folders}  # one inside another (a bundle that holds its home) counts once
    for folder, line in folders.items():
        if not folder.is_relative_to(data):
            deep = line in ("day_files", "program")
            for path, size in _sizes(folder, deep=deep, but=roots):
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
    return DiskUse(
        folder=str(data),
        data=tuple(DataItem(line, sizes[line]) for line in data_lines),
        app=tuple(AppItem(line, sizes[line]) for line in APP_LINES),
        other=tuple(named),
        free_bytes=free,
    )
