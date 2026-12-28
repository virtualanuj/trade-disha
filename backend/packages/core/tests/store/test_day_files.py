"""Earlier days' market data in day files: written, checked and read as SQLite's (spec §9.4)."""

import sqlite3
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.engine.bias_common import BiasStore
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store import day_files
from tradedisha.core.store.day_files import (
    SEQ,
    STEPS,
    VERSIONS,
    DayFileError,
    DayFiles,
    Moved,
    StaleDayFileError,
    day_span,
    days_folder,
    duck,
    sqlite_days,
)
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TABLE_COLS, TickStore, TickTable
from tradedisha.testsupport.clock import ist_ms

D1 = date(2026, 11, 12)
D2 = date(2026, 11, 13)
OPT, FUT, OTHER = "NSE_FO|1", "NSE_FO|2", "NSE_INDEX|Nifty 50"


def _db(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "t.sqlite")


def _day(day: date) -> list[Tick]:
    """A day with what the readers tell apart: ticks at one moment, an option whose IV
    comes and goes, a silence, and keys of unequal counts."""
    out = [
        Tick(key=OTHER, ts=ist_ms(day, 9, 15, 0), ltp=100.0, close_prev=99.0),
        Tick(key=OPT, ts=ist_ms(day, 9, 15, 1), ltp=10.0, iv=0.2, oi=5, delta=0.5, gamma=0.1),
        Tick(key=OPT, ts=ist_ms(day, 9, 15, 1), ltp=10.5, bid=10.4, ask=10.6),
        Tick(key=FUT, ts=ist_ms(day, 9, 15, 30), ltp=200.0, volume=7, tbq=3, tsq=4),
        Tick(key=OPT, ts=ist_ms(day, 9, 15, 59), ltp=11.0),
        Tick(key=OPT, ts=ist_ms(day, 9, 16, 2), ltp=12.0, iv=0.25),
        Tick(key=OTHER, ts=ist_ms(day, 9, 16, 2), ltp=101.0),
        Tick(key=FUT, ts=ist_ms(day, 9, 16, 40), ltp=201.0),
        Tick(key=OPT, ts=ist_ms(day, 9, 30, 0), ltp=13.0),  # after a silence
        Tick(key=OPT, ts=ist_ms(day, 9, 30, 5), ltp=13.5, iv=0.3),
        Tick(key=OPT, ts=ist_ms(day, 9, 30, 50), ltp=14.0),
        Tick(key=FUT, ts=ist_ms(day, 15, 29, 59), ltp=205.25),
    ]
    return out


def _fill(conn: sqlite3.Connection, table: TickTable, *days: date) -> TickStore:
    store = TickStore(conn, table=table)
    for day in days:
        for t in _day(day):
            store.add(t)
    store.flush()
    return store


def _move(conn: sqlite3.Connection, table: str, day: date) -> None:
    """The day out of SQLite into its file, as the move does it."""
    DayFiles.of(conn, table).write(conn, day)
    time = day_files.MOVED[table].time
    conn.execute(f"DELETE FROM {table} WHERE {time} >= ? AND {time} < ?", day_span(day))


READERS: dict[str, Callable[[TickStore], object]] = {
    "the whole day": lambda s: s.read_day(D1),
    "two keys of the day": lambda s: s.read_day(D1, keys=[OPT, FUT]),
    "the day a few seconds at a time": lambda s: list(s.iter_day(D1)),
    "one key a few seconds at a time": lambda s: list(s.iter_day(D1, [FUT])),
    "one key through its index": lambda s: list(s.iter_key(D1, FUT)),
    "one key, some fields": lambda s: list(s.iter_key(D1, OPT, cols=("volume", "bid", "ask"))),
    "a key with no ticks": lambda s: list(s.iter_key(D1, "NSE_FO|9")),
    "each minute's last tick": lambda s: s.minute_ends(
        [OPT, FUT, OTHER], ist_ms(D1, 9, 15), ist_ms(D1, 15, 30)
    ),
    "each minute's last tick from mid-minute": lambda s: s.minute_ends(
        [OPT], ist_ms(D1, 9, 15, 30), ist_ms(D1, 9, 31)
    ),
    "since the last silence": lambda s: s.unbroken_since(
        [OPT], day_span(D1)[0], ist_ms(D1, 9, 31), 60_000
    ),
    "no recording near the moment": lambda s: s.unbroken_since(
        [OPT], day_span(D1)[0], ist_ms(D1, 12, 0), 60_000
    ),
    "the busiest keys": lambda s: s.busiest_keys(D1, "NSE_FO|"),
    "a key's first tick": lambda s: s.first_tick(D1, OPT),
    "a key's first tick from a moment": lambda s: s.first_tick(D1, OPT, since_ms=ist_ms(D1, 9, 16)),
    "a key's first tick, none": lambda s: s.first_tick(D1, "NSE_FO|9"),
    "a price path": lambda s: s.price_path(OPT, ist_ms(D1, 9, 15), ist_ms(D1, 9, 30, 50), 60_000),
    "a price path over both days": lambda s: s.price_path(
        FUT, ist_ms(D1, 9, 15), ist_ms(D2, 15, 30), 300_000
    ),
    "the last tick before a moment": lambda s: s.last_tick_before(OPT, ist_ms(D1, 9, 15, 1)),
    "the last tick before the next day": lambda s: s.last_tick_before(FUT, ist_ms(D2, 9, 0)),
    "the last tick before any": lambda s: s.last_tick_before(OPT, ist_ms(D1, 9, 0)),
    "the last tick on the day still here": lambda s: s.last_tick_before(FUT, ist_ms(D2, 23, 0)),
    "the recorded days": lambda s: s.recorded_days(),
    "the count": lambda s: s.count(),
}


@pytest.mark.parametrize("table", ["ticks", "bullion_ticks"])
@pytest.mark.parametrize("asked", READERS)
def test_every_reader_answers_the_same_once_the_day_is_moved(
    tmp_path: Path, table: TickTable, asked: str
) -> None:
    conn = _db(tmp_path)
    store = _fill(conn, table, D1, D2)
    before = READERS[asked](store)

    _move(conn, table, D1)

    assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == len(_day(D2))
    assert READERS[asked](TickStore(conn, table=table)) == before


def test_a_key_is_read_up_to_a_mark_and_no_further(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    store = _fill(conn, "ticks", D1)
    before = list(store.iter_key(D1, FUT))
    mark = store.mark()
    store.add(Tick(key=FUT, ts=ist_ms(D1, 9, 15, 1), ltp=1.0))  # recorded later, an earlier time
    store.flush()
    assert list(store.iter_key(D1, FUT, upto=mark)) == before
    assert len(list(store.iter_key(D1, FUT))) == len(before) + 1
    assert TickStore(_db(tmp_path / "empty")).mark() == 0


def test_a_share_day_is_moved_with_its_book(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    store = TickStore(conn, table="share_ticks")
    book = ((10.0, 5, 10.05, 7), (9.95, 3, 10.1, 2), (0.0, 0, 0.0, 0)) + ((0.0, 0, 0.0, 0),) * 2
    key = "NSE_EQ|INE002A01018"
    store.add(Tick(key=key, ts=ist_ms(D1, 9, 15), ltp=10.0, depth=book, day_open=9.9))
    store.add(Tick(key=key, ts=ist_ms(D1, 9, 16), ltp=10.05, iep=10.1, ieq=40))
    store.flush()
    before = store.read_day(D1)
    assert before[0].depth == book
    assert before[0].bid == 10.0

    _move(conn, "share_ticks", D1)

    assert conn.execute("SELECT COUNT(*) FROM share_ticks").fetchone()[0] == 0
    assert TickStore(conn, table="share_ticks").read_day(D1) == before


def test_a_day_file_sits_beside_its_database_in_key_order(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _fill(conn, "ticks", D1)
    days = DayFiles.of(conn, "ticks")

    assert days.write(conn, D1) == len(_day(D1))

    assert days.file(D1) == tmp_path / "t.days" / "ticks" / "2026-11-12.parquet"
    assert days_folder(tmp_path / "t.sqlite") == tmp_path / "t.days"
    assert days.days() == [D1]
    keys = days.select(D1, ("key", "ts", SEQ), "SELECT key, ts, seq FROM {t}").fetchall()
    assert keys == sorted(keys)
    assert not list((tmp_path / "t.days" / "ticks").glob("*.tmp"))


@pytest.mark.parametrize("table", ["ticks", "bullion_ticks", "share_ticks"])
def test_a_day_file_has_every_column_the_table_has(tmp_path: Path, table: TickTable) -> None:
    """A column a migration adds is in the files written from then on, with no change here."""
    conn = _db(tmp_path)
    store = TickStore(conn, table=table)
    store.add(Tick(key="NSE_EQ|X", ts=ist_ms(D1, 10, 0), ltp=1.0))
    store.flush()
    days = DayFiles.of(conn, table)
    days.write(conn, D1)

    in_sqlite = [r[1] for r in conn.execute(f"PRAGMA recorded.table_info({table})")]
    assert list(days.info(D1).columns) == [SEQ, *in_sqlite]
    assert set(TABLE_COLS[table]) <= set(in_sqlite)


def test_a_column_added_after_a_file_was_written_reads_as_empty(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    days = DayFiles.of(conn, "ticks")
    days.file(D1).parent.mkdir(parents=True)
    ts = ist_ms(D1, 10, 0)
    duck().execute(  # a file from before the greeks: it has no `gamma`
        f"COPY (SELECT 'A' AS key, {ts}::BIGINT AS ts, 5.5::DOUBLE AS ltp, 1::BIGINT AS seq)"
        f" TO '{days.file(D1)}' (FORMAT parquet, KV_METADATA {{tradedisha_version: '1'}})"
    )

    assert TickStore(conn).read_day(D1) == [Tick(key="A", ts=ts, ltp=5.5)]


def test_a_copy_that_differs_is_not_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _db(tmp_path)
    _fill(conn, "ticks", D1)
    days = DayFiles.of(conn, "ticks")
    whole = day_files._to_csv

    def short(
        src: sqlite3.Connection, moved: Moved, cols: Sequence[tuple[str, str]], day: date, to: Path
    ) -> None:
        whole(src, moved, cols, day, to)
        lines = to.read_text().splitlines(keepends=True)
        to.write_text("".join(lines[:-1]))  # the day's last tick lost on the way

    monkeypatch.setattr(day_files, "_to_csv", short)

    with pytest.raises(DayFileError, match="differs"):
        days.write(conn, D1)

    assert not days.has(D1)
    assert not list(days.file(D1).parent.iterdir())
    assert conn.execute("SELECT COUNT(*) FROM ticks").fetchone()[0] == len(_day(D1))


def test_a_move_stopped_before_its_delete_is_checked_again(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    store = _fill(conn, "ticks", D1)
    days = DayFiles.of(conn, "ticks")
    days.write(conn, D1)
    written = days.file(D1).stat().st_mtime_ns

    assert days.write(conn, D1) == len(_day(D1))  # the same rows: nothing to do
    assert days.file(D1).stat().st_mtime_ns == written
    assert store.count() == len(_day(D1))  # a day in both places counts once

    conn.execute("UPDATE ticks SET ltp = ltp + 1 WHERE key = ?", (FUT,))
    with pytest.raises(DayFileError, match="differs"):
        days.write(conn, D1)
    assert days.file(D1).stat().st_mtime_ns == written


def test_a_file_at_an_older_version_is_rewritten_before_it_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = _db(tmp_path)
    store = _fill(conn, "ticks", D1)
    before = store.read_day(D1)
    _move(conn, "ticks", D1)
    days = DayFiles.of(conn, "ticks")

    monkeypatch.setitem(VERSIONS, "ticks", 2)  # a migration has changed the stored rows
    with pytest.raises(StaleDayFileError, match="version 1"):
        TickStore(conn).read_day(D1)
    with pytest.raises(StaleDayFileError, match="no step"):
        days.upgrade(D1)

    monkeypatch.setitem(STEPS, "ticks", {2: "SELECT * REPLACE (ltp * 2 AS ltp) FROM {t}"})
    days.upgrade(D1)

    assert days.info(D1).version == 2
    after = TickStore(conn).read_day(D1)
    assert [t.ltp for t in after] == [t.ltp * 2 for t in before]
    assert [t.ts for t in after] == [t.ts for t in before]

    monkeypatch.setitem(VERSIONS, "ticks", 1)
    with pytest.raises(StaleDayFileError, match="later build"):
        days.upgrade(D1)


def test_a_prune_takes_keys_out_of_a_moved_day(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _fill(conn, "ticks", D1)
    _move(conn, "ticks", D1)
    days = DayFiles.of(conn, "ticks")
    counts = days.key_counts(D1)
    assert counts == {FUT: 3, OPT: 7, OTHER: 2}

    assert days.drop_keys(D1, [OPT]) == counts[OPT]
    assert days.key_counts(D1) == {FUT: 3, OTHER: 2}
    assert {t.key for t in TickStore(conn).read_day(D1)} == {FUT, OTHER}

    assert days.drop_keys(D1, [FUT, OTHER]) == 5
    assert not days.has(D1)
    assert TickStore(conn).recorded_days() == []


def test_the_days_still_in_sqlite(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _fill(conn, "ticks", D1, D2)

    assert sqlite_days(conn, "ticks", D2) == [D1]
    assert sqlite_days(conn, "ticks", date.max) == [D1, D2]
    assert sqlite_days(conn, "bullion_ticks", date.max) == []


def test_a_database_in_memory_has_no_day_files() -> None:
    conn = connect(":memory:")
    days = DayFiles.of(conn, "ticks")

    assert days.days() == []
    assert not days.has(D1)
    assert days.bytes() == 0


# -- bias minutes ---------------------------------------------------------------------


def _bias(value: float) -> Bias:
    return Bias(
        bias=value,
        label="Bullish" if value > 0 else "Bearish",
        strength=2,
        group_scores={"trend": value},
        group_weights={"trend": 1.0},
        contributions=[],
        is_expiry_day=False,
    )


def test_bias_minutes_are_read_from_where_their_day_is(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    store = BiasStore(conn)
    for day in (D1, D2):
        for minute, value in ((15, 0.1), (16, -0.2), (17, 0.3)):
            store.write("NIFTY", ist_ms(day, 9, minute), _bias(value))
        store.write("GOLD", ist_ms(day, 9, 15), _bias(0.9))
    span = (ist_ms(D1, 9, 16), ist_ms(D2, 9, 17))
    before = store.read_day("NIFTY", *span)
    evidence = list(store.read_evidence("NIFTY"))
    assert [m.bias for m in before] == [-0.2, 0.3, 0.1, -0.2]

    _move(conn, "bias_minutes", D1)

    assert conn.execute("SELECT COUNT(*) FROM bias_minutes").fetchone()[0] == 4
    assert BiasStore(conn).read_day("NIFTY", *span) == before
    assert list(BiasStore(conn).read_evidence("NIFTY")) == evidence
    assert [m.bias for m in BiasStore(conn).read_day("GOLD", *day_span(D1))] == [0.9]


def test_a_minute_written_again_after_its_day_moved_replaces_the_files(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    store = BiasStore(conn)
    for minute, value in ((15, 0.1), (16, -0.2)):
        store.write("NIFTY", ist_ms(D1, 9, minute), _bias(value))
    _move(conn, "bias_minutes", D1)

    store.write("NIFTY", ist_ms(D1, 9, 16), _bias(0.7))  # a replay of the moved day
    store.write("NIFTY", ist_ms(D1, 9, 17), _bias(0.4))
    assert [m.bias for m in store.read_day("NIFTY", *day_span(D1))] == [0.1, 0.7, 0.4]

    _move(conn, "bias_minutes", D1)  # the next move folds them into the file

    assert conn.execute("SELECT COUNT(*) FROM bias_minutes").fetchone()[0] == 0
    assert DayFiles.of(conn, "bias_minutes").rows(D1) == 3
    assert [m.bias for m in store.read_day("NIFTY", *day_span(D1))] == [0.1, 0.7, 0.4]
