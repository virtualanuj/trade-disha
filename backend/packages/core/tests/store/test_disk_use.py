"""What the data folder holds, each file counted once (spec §9.5)."""

from pathlib import Path

import pytest

from tradedisha.core.store.disk_use import DiskUse, OtherItem, disk_use

PATTERNS = ("instruments-*.json.gz",)


def put(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def used(data: Path, *, backups: Path | None = None, logs: Path | None = None) -> DiskUse:
    return disk_use(
        data,
        db_path=data / "live.sqlite",
        backup_dir=backups or data / "backups",
        log_dir=logs or data / "logs",
        broker_files=PATTERNS,
    )


def app_lines(found: DiskUse) -> dict[str, int]:
    return {line.id: line.bytes for line in found.app}


def test_each_file_is_in_one_line_and_the_lines_add_up_to_the_folder(tmp_path: Path) -> None:
    sizes = {
        "live.sqlite": 100,
        "live.sqlite-wal": 10,
        "live.recorded.sqlite": 1000,
        "live.recorded.sqlite-wal": 200,
        "live.days/ticks/2026-12-24.parquet": 3000,
        "backups/live-2026-12-28.sqlite": 90,
        "instruments-2026-12-28.json.gz": 50,
        "logs/tradedisha-full.log": 7,
        "logs/tradedisha-full.log.1": 8,
        "research/instruments-2026-11-16.json.gz": 400,  # a copy of its own, not the app's
        "research/deep/er.json": 5,
        "synthetic.sqlite": 60,  # another database
        "note.txt": 1,
    }
    for name, size in sizes.items():
        put(tmp_path / name, size)

    found = used(tmp_path)

    assert app_lines(found) == {
        "books": 110,
        "recorded": 1200,
        "day_files": 3000,
        "backups": 90,
        "broker_files": 50,
        "logs": 15,
    }
    assert found.other == (
        OtherItem("research", 405),
        OtherItem("synthetic.sqlite", 60),
        OtherItem("note.txt", 1),
    )
    assert found.app_bytes + found.other_bytes == found.total_bytes == sum(sizes.values())
    assert found.free_bytes is not None


def test_a_database_not_divided_is_one_line(tmp_path: Path) -> None:
    put(tmp_path / "live.sqlite", 100)
    assert app_lines(used(tmp_path))["database"] == 100
    assert "recorded" not in app_lines(used(tmp_path))


def test_backups_and_logs_kept_outside_the_data_folder_are_counted(tmp_path: Path) -> None:
    data, disk, logs = tmp_path / "data", tmp_path / "disk", tmp_path / "logs"
    put(data / "live.sqlite", 100)
    put(disk / "live-2026-12-28.sqlite", 90)
    put(disk / "photos" / "a.jpg", 5000)  # the disk's own business
    put(logs / "tradedisha-full.log", 7)

    found = used(data, backups=disk, logs=logs)

    assert (app_lines(found)["backups"], app_lines(found)["logs"]) == (90, 7)
    assert (found.total_bytes, found.other) == (197, ())


def test_a_link_is_not_followed(tmp_path: Path) -> None:
    data = tmp_path / "data"
    put(data / "live.sqlite", 100)
    put(tmp_path / "elsewhere" / "big", 9000)
    (data / "link").symlink_to(tmp_path / "elsewhere")
    assert used(data).total_bytes == 100


def test_the_smallest_of_many_other_items_are_one_line(tmp_path: Path) -> None:
    for i in range(13):
        put(tmp_path / f"f{i:02}", 100 - i)
    found = used(tmp_path)
    assert [o.name for o in found.other[:10]] == [f"f{i:02}" for i in range(10)]
    assert found.other[10:] == (OtherItem(None, 90 + 89 + 88, items=3),)
    assert found.other_bytes == found.total_bytes


def test_a_folder_that_is_not_there_holds_nothing(tmp_path: Path) -> None:
    found = used(tmp_path / "none")
    assert (found.total_bytes, found.free_bytes, found.other) == (0, None, ())


def test_a_file_that_goes_during_the_look_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(tmp_path / "live.sqlite", 100)
    put(tmp_path / "live.sqlite-wal", 10)
    lstat = Path.lstat

    def gone(self: Path) -> object:
        if self.name.endswith("-wal"):
            raise FileNotFoundError(self)
        return lstat(self)

    monkeypatch.setattr(Path, "lstat", gone)
    assert used(tmp_path).total_bytes == 100
