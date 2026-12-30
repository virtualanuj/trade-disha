"""Who needs each recorded tick, and pruning by store with the last-owner rule (spec §8.2).

A **store** is one market's share of a tick table, declared by its package
(`AppModule.tick_stores`): NSE's `ticks`, and bullion's MCX and spot ticks and macro's ticks
in the shared `bullion_ticks`. A shared key (the near gold future, in macro and in bullion)
has two owners, recorded per day in `tick_owners` as it is written. A store's prune records
how far that store has let go (`prune_marks`); a key's day of ticks is deleted once every
owner's store has let go of that day. Rows in `ticks` and `share_ticks` have no owner rows:
they are nse's and shares' alone.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from tradedisha.core.store.day_files import DayFiles
from tradedisha.core.store.db import tables as db_tables
from tradedisha.core.store.db import transaction
from tradedisha.core.store.ticks import PRUNE_BATCH, TickTable, breathe, day_bounds_ms

IST_OFFSET_MS = 19_800_000  # IST is UTC+5:30 all year
DAY_MS = 86_400_000
_EPOCH = date(1970, 1, 1)
TICK_TABLES: tuple[TickTable, ...] = ("ticks", "bullion_ticks", "share_ticks")
OWNED_TABLE: TickTable = "bullion_ticks"  # the only table with owner rows


def day_number(ts_ms: int) -> int:
    """The IST calendar day of an epoch-ms stamp, as days since 1970-01-01."""
    return (ts_ms + IST_OFFSET_MS) // DAY_MS


def day_of(n: int) -> date:
    return _EPOCH + timedelta(days=n)


@dataclass(frozen=True)
class TickStoreKind:
    """A market's share of a tick table: the keys starting with one of `prefixes` (every
    key when None) that the market owns."""

    id: str
    label: str
    market: str
    table: TickTable
    prefixes: tuple[str, ...] | None = None

    def holds_key(self, key: str) -> bool:
        return self.prefixes is None or key.startswith(self.prefixes)


@dataclass(frozen=True)
class TickGroup:
    """One key's ticks on one IST day; `owners` are the markets recorded as needing them
    (none: whichever store holds the key)."""

    table: TickTable
    key: str
    day: date
    rows: int
    owners: frozenset[str] = frozenset()


def holds(kind: TickStoreKind, g: TickGroup) -> bool:
    """The store counts the group as its own."""
    return (
        kind.table == g.table
        and kind.holds_key(g.key)
        and (not g.owners or kind.market in g.owners)
    )


@dataclass
class StorePlan:
    """One store's holding, and what a prune would take from it and leave for others."""

    rows: int = 0
    days: int = 0
    oldest: date | None = None
    newest: date | None = None
    prune_rows: int = 0
    prune_days: int = 0
    kept: dict[str, int] = field(default_factory=dict)  # market -> rows it still needs


@dataclass
class PrunePlan:
    """What a prune would do: the rows it deletes and what each store keeps, and for whom."""

    groups: list[TickGroup]  # every group considered
    delete: list[TickGroup]
    marks: dict[str, date]  # every store's mark after the prune
    stores: dict[str, StorePlan]  # by store id, for each store asked about


def _owner_store(kinds: Sequence[TickStoreKind], market: str, g: TickGroup) -> str | None:
    return next(
        (k.id for k in kinds if k.market == market and k.table == g.table and k.holds_key(g.key)),
        None,
    )


def waiting_for(
    g: TickGroup, kinds: Sequence[TickStoreKind], marks: Mapping[str, date]
) -> list[str]:
    """The owners that have not let go of the group's day: no installed store, or the
    store's mark before the day."""
    out = []
    for market in sorted(g.owners):
        store = _owner_store(kinds, market, g)
        mark = marks.get(store) if store is not None else None
        if mark is None or mark < g.day:
            out.append(market)
    return out


def plan_prune(
    groups: Iterable[TickGroup],
    kinds: Sequence[TickStoreKind],
    pruning: Sequence[TickStoreKind],
    until: date | None,
    marks: Mapping[str, date],
    *,
    shown: Sequence[TickStoreKind] | None = None,
) -> PrunePlan:
    """What pruning the `pruning` stores up to and including `until` deletes. `kinds` are
    every installed store (an owner's store is found among them); `shown` the stores
    previewed (the pruned ones by default). With `until` None nothing is deleted."""
    after = dict(marks)
    if until is not None:
        for k in pruning:
            old = after.get(k.id)
            after[k.id] = until if old is None or old < until else old
    pruned = {k.id for k in pruning}
    groups = list(groups)
    shown_kinds = list(shown if shown is not None else pruning)
    stores = {k.id: StorePlan() for k in shown_kinds}
    days: dict[str, set[date]] = {k: set() for k in stores}
    gone_days: dict[str, set[date]] = {k: set() for k in stores}
    delete: list[TickGroup] = []
    for g in groups:
        held_by_pruned = any(holds(k, g) for k in pruning)
        due = until is not None and g.day <= until and held_by_pruned
        waiting = waiting_for(g, kinds, after) if due and g.owners else []
        gone = due and not waiting
        if gone:
            delete.append(g)
        for k in shown_kinds:
            if not holds(k, g):
                continue
            s = stores[k.id]
            s.rows += g.rows
            days[k.id].add(g.day)
            if k.id not in pruned or not due:
                continue
            if gone:
                s.prune_rows += g.rows
                gone_days[k.id].add(g.day)
            for m in waiting:
                s.kept[m] = s.kept.get(m, 0) + g.rows
    for sid, s in stores.items():
        held = sorted(days[sid])
        s.days, s.prune_days = len(held), len(gone_days[sid])
        s.oldest, s.newest = (held[0], held[-1]) if held else (None, None)
    return PrunePlan(groups=groups, delete=delete, marks=after, stores=stores)


# -- reading and writing --------------------------------------------------------------


def read_groups(
    conn: sqlite3.Connection, tables: Sequence[TickTable] = TICK_TABLES
) -> list[TickGroup]:
    """Every key's ticks per IST day, in SQLite and in the day files, with the owners
    recorded for them (through the `(key, ts)` index: no table rows are read)."""
    present = db_tables(conn)
    tables = [t for t in tables if t in present]  # `ticks` is NSE's, `share_ticks` shares'
    moved = {t: DayFiles.of(conn, t) for t in tables}  # the days in day files (spec §8.4)
    owners: dict[tuple[str, str], set[str]] = {}
    if OWNED_TABLE in tables:
        for r in conn.execute("SELECT day, key, market FROM tick_owners"):
            owners.setdefault((r[0], r[1]), set()).add(r[2])
    out = []
    for table in tables:
        rows = conn.execute(
            f"SELECT key, (ts + ?) / ? AS d, COUNT(*) FROM {table} GROUP BY key, d",
            (IST_OFFSET_MS, DAY_MS),
        )
        counted = [(str(key), day_of(int(d)), int(n)) for key, d, n in rows]
        in_files = set(moved[table].days())  # a day in both, mid-move, is counted from its file
        counted = [c for c in counted if c[1] not in in_files]
        for day in sorted(in_files):
            counted += [(key, day, n) for key, n in moved[table].key_counts(day).items()]
        for key, day, n in counted:
            who = owners.get((day.isoformat(), key), set()) if table == OWNED_TABLE else set()
            out.append(TickGroup(table, key, day, n, frozenset(who)))
    return out


def read_marks(conn: sqlite3.Connection) -> dict[str, date]:
    return {
        r[0]: date.fromisoformat(r[1])
        for r in conn.execute("SELECT store, until_day FROM prune_marks")
    }


def write_marks(conn: sqlite3.Connection, marks: Mapping[str, date]) -> None:
    with transaction(conn):
        conn.executemany(
            "INSERT INTO prune_marks (store, until_day) VALUES (?, ?)"
            " ON CONFLICT (store) DO UPDATE SET until_day = excluded.until_day",
            [(k, d.isoformat()) for k, d in marks.items()],
        )


async def delete_groups(
    conn: sqlite3.Connection,
    groups: Sequence[TickGroup],
    *,
    every: Sequence[TickGroup],
    batch: int = PRUNE_BATCH,
) -> int:
    """Delete the groups' ticks and their owner rows; returns the ticks deleted.

    Day by day, in time order through the `ts` index: one key's rows are spread over the
    whole day, so deleting key by key would rewrite each page once per key. A day whose
    groups (of those read, `every`) all go is deleted whole; otherwise only its going keys,
    the kept rows skipped. In batches, letting the feed run between them. A moved day's
    keys are taken out of its day file."""
    going: dict[tuple[TickTable, date], set[str]] = {}
    for g in groups:
        going.setdefault((g.table, g.day), set()).add(g.key)
    held: dict[tuple[TickTable, date], set[str]] = {}
    for g in every:
        held.setdefault((g.table, g.day), set()).add(g.key)
    deleted = 0
    for (table, day), keys in sorted(going.items()):
        start, end = day_bounds_ms(day)
        ordered = sorted(keys)
        here = 0
        if keys >= held.get((table, day), set()):
            here += await delete_span(conn, table, start, end, None, batch)
        else:
            for i in range(0, len(ordered), _KEYS_PER_PASS):
                chunk = ordered[i : i + _KEYS_PER_PASS]
                here += await delete_span(conn, table, start, end, chunk, batch)
        files = DayFiles.of(conn, table)
        if files.has(day):  # a moved day: its file rewritten without the keys, off the loop
            here = max(here, await asyncio.to_thread(files.drop_keys, day, ordered))
        deleted += here
        if table == OWNED_TABLE:
            with transaction(conn):
                conn.executemany(
                    "DELETE FROM tick_owners WHERE day = ? AND key = ?",
                    [(day.isoformat(), k) for k in ordered],
                )
        await asyncio.sleep(0)
    return deleted


_KEYS_PER_PASS = 500  # under SQLite's limit on bound parameters


async def delete_span(
    conn: sqlite3.Connection,
    table: str,
    start: int,
    end: int,
    keys: Sequence[str] | None,
    batch: int,
) -> int:
    """Delete `[start, end)`'s ticks (of `keys` only, when given) a batch at a time. A
    cursor moves on through the kept rows, so each is read once; `+key` keeps SQLite on
    the `ts` index."""
    only = "" if keys is None else f" AND +key IN ({','.join('?' * len(keys))})"
    picked = list(keys or [])
    deleted = 0
    lo = start
    while lo < end:
        began = time.perf_counter()
        cut = conn.execute(
            f"SELECT ts FROM {table} WHERE ts >= ? AND ts < ?{only} ORDER BY ts LIMIT 1 OFFSET ?",
            (lo, end, *picked, batch),
        ).fetchone()
        # up to the batch-th row's moment (past it when a batch shares one moment)
        hi = end if cut is None else max(int(cut[0]), lo + 1)
        cur = conn.execute(f"DELETE FROM {table} WHERE ts >= ? AND ts < ?{only}", (lo, hi, *picked))
        deleted += cur.rowcount
        lo = hi
        await breathe(began)  # the feed pump, the sockets and the API run meanwhile
    return deleted


class TickOwners:
    """Records which markets need each side-market key, once per key and IST day, as its
    ticks are written. `owners_of` gives the markets that want a key now (the hub's)."""

    def __init__(self, conn: sqlite3.Connection, owners_of: Callable[[str], Iterable[str]]) -> None:
        self._conn = conn
        self._owners_of = owners_of
        self._day = -1
        self._seen: set[str] = set()

    def note(self, key: str, ts_ms: int) -> None:
        """Record which markets want `key` on the tick's day, once a day per key: raw ticks are kept
        until every one of them has let go (spec §8.2)."""
        d = day_number(ts_ms)
        if d != self._day:
            self._day, self._seen = d, set()
        if key in self._seen:
            return
        markets = sorted(set(self._owners_of(key)))
        if not markets:
            return  # nobody wants it yet: asked again on its next tick
        self._seen.add(key)
        day = day_of(d).isoformat()
        with transaction(self._conn):
            self._conn.executemany(
                "INSERT OR IGNORE INTO tick_owners (day, key, market) VALUES (?, ?, ?)",
                [(day, key, m) for m in markets],
            )
