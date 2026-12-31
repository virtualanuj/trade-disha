"""The Storage pane: what is on disk, what each of the app's tick stores holds,
and deleting raw ticks up to a chosen date, store by store, with the last-owner rule (spec §8.2)."""

from __future__ import annotations

import asyncio
import sys
from datetime import date
from pathlib import Path
from typing import Annotated, cast, get_args

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections.connector import installed_connectors
from tradedisha.core.connections.sources import Segment
from tradedisha.core.modules import tick_stores
from tradedisha.core.store.day_files import folder_bytes
from tradedisha.core.store.db import read_only, unsplit
from tradedisha.core.store.disk_use import AppLine, DataLine, disk_use, program_folders
from tradedisha.core.store.owners import (
    PrunePlan,
    StorePlan,
    TickGroup,
    TickStoreKind,
    delete_groups,
    holds,
    plan_prune,
    read_groups,
    read_marks,
    write_marks,
)
from tradedisha.core.store.ticks import db_bytes, give_back_space

router = APIRouter()

SEGMENTS: frozenset[str] = frozenset(get_args(Segment))


class KeptOut(BaseModel):
    """Rows up to the date that another owner still needs."""

    market: str
    rows: int


class StoreUsageOut(BaseModel):
    """One store: what it holds, and what pruning it up to the date would delete."""

    id: str
    label: str
    market: str
    rows: int
    days: int
    oldest: date | None
    newest: date | None
    prune_rows: int
    prune_days: int
    prune_bytes_estimate: int
    kept: list[KeptOut]


class UsageOut(BaseModel):
    """The app's stores together (a row two stores share counted once) and each store;
    `db_bytes` is what the recorded tables take in SQLite. What is on disk is `/data/disk`."""

    db_bytes: int
    day_files_bytes: int  # the earlier days' ticks, moved out of the database (spec §8.4)
    tick_rows: int
    tick_days: int
    oldest: date | None
    newest: date | None
    prune_rows: int
    prune_days: int
    prune_bytes_estimate: int
    stores: list[StoreUsageOut]


class DataDiskOut(BaseModel):
    """One kind of the owner's data (`core:store/disk_use.py:DataLine`)."""

    id: DataLine
    bytes: int


class AppDiskOut(BaseModel):
    """One kind of the app's own files (`core:store/disk_use.py:AppLine`)."""

    id: AppLine
    bytes: int


class OtherDiskOut(BaseModel):
    """A file or folder of the data folder that is not the app's; no name: the smallest
    ones together, `items` of them."""

    name: str | None
    bytes: int
    items: int


class DiskOut(BaseModel):
    """What is on disk (spec §8.5): the owner's data, the app's own files and the others
    add up to `total_bytes`, and each is its lines' sum. `free_bytes` is the disk's."""

    folder: str
    total_bytes: int
    data_bytes: int
    app_bytes: int
    other_bytes: int
    free_bytes: int | None
    data: list[DataDiskOut]
    app: list[AppDiskOut]
    other: list[OtherDiskOut]


class PruneRequest(BaseModel):
    until_date: date
    stores: list[str] | None = None  # store ids; every one of the app's when None


class PruneOut(BaseModel):
    """What deleting raw ticks up to `until_date` freed."""

    until_date: date
    stores: list[str]
    rows_deleted: int
    bytes_freed: int
    files_removed: list[str]


def app_stores(state: AppState) -> list[TickStoreKind]:
    """The stores of the app's markets, in the app's order."""
    return [k for m in state.session.modules for k in m.tick_stores]


def _chosen(state: AppState, ids: list[str] | None) -> list[TickStoreKind]:
    loaded = app_stores(state)
    if ids is None:
        return loaded
    known = {k.id: k for k in loaded}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise HTTPException(422, f"not a store of this app: {', '.join(unknown)}")
    return [known[i] for i in dict.fromkeys(ids)]


def _read_groups(state: AppState) -> list[TickGroup]:
    """Every key's ticks per day, counted on a read-only connection of its own (WAL lets
    it read beside the writer): counting a few million rows takes seconds, and on the
    shared connection the feed's writes would wait for it."""
    path = state.settings.db_path
    if str(path) == ":memory:":
        return read_groups(state.conn)
    conn = read_only(path)
    try:
        return read_groups(conn)
    finally:
        conn.close()


async def _plan(state: AppState, pruning: list[TickStoreKind], until: date | None) -> PrunePlan:
    groups = await asyncio.to_thread(_read_groups, state)
    return plan_prune(
        groups,
        tick_stores(),
        pruning,
        until,
        read_marks(state.conn),
        shown=app_stores(state),
    )


def _share(used: int, rows: int, total: int) -> int:
    """Ticks dominate the file, so their share of rows is a fair estimate of bytes."""
    return int(used * rows / total) if total else 0


def _store_out(k: TickStoreKind, s: StorePlan, used: int, total: int) -> StoreUsageOut:
    return StoreUsageOut(
        id=k.id,
        label=k.label,
        market=k.market,
        rows=s.rows,
        days=s.days,
        oldest=s.oldest,
        newest=s.newest,
        prune_rows=s.prune_rows,
        prune_days=s.prune_days,
        prune_bytes_estimate=_share(used, s.prune_rows, total),
        kept=[KeptOut(market=m, rows=n) for m, n in sorted(s.kept.items())],
    )


@router.get("/data/disk", response_model=DiskOut)
async def disk(state: State) -> DiskOut:
    """The size of everything the app keeps, and of what else is in its data folder. Apart
    from `/data/usage`, which counts ticks for seconds: this only looks at the files."""
    cfg = state.settings
    found = await asyncio.to_thread(
        disk_use,
        cfg.data_dir,
        db_path=cfg.db_path,
        backup_dir=cfg.backup_dir,
        log_dir=cfg.log_dir,
        broker_files=[p for c in installed_connectors().values() for p in c.data_files],
        program=program_folders(Path(sys.prefix), cfg.frontend_dist),
        divided=not unsplit(state.conn),
    )
    return DiskOut(
        folder=found.folder,
        total_bytes=found.total_bytes,
        data_bytes=found.data_bytes,
        app_bytes=found.app_bytes,
        other_bytes=found.other_bytes,
        free_bytes=found.free_bytes,
        data=[DataDiskOut(id=d.id, bytes=d.bytes) for d in found.data],
        app=[AppDiskOut(id=a.id, bytes=a.bytes) for a in found.app],
        other=[OtherDiskOut(name=o.name, bytes=o.bytes, items=o.items) for o in found.other],
    )


@router.get("/data/usage", response_model=UsageOut)
async def usage(
    state: State,
    until_date: date | None = None,
    stores: Annotated[list[str] | None, Query()] = None,
) -> UsageOut:
    """Each of the app's stores, and what pruning the chosen ones (all by default) up to
    and including `until_date` would delete."""
    loaded = app_stores(state)
    plan = await _plan(state, _chosen(state, stores), until_date)
    in_files = await asyncio.to_thread(folder_bytes, state.conn)
    used = db_bytes(state.conn) + in_files
    total = sum(g.rows for g in plan.groups)  # every tick table: the whole file's share
    mine = [g for g in plan.groups if any(holds(k, g) for k in loaded)]
    days = sorted({g.day for g in mine})
    prune_rows = sum(g.rows for g in plan.delete)
    return UsageOut(
        db_bytes=used - in_files,
        day_files_bytes=in_files,
        tick_rows=sum(g.rows for g in mine),
        tick_days=len(days),
        oldest=days[0] if days else None,
        newest=days[-1] if days else None,
        prune_rows=prune_rows,
        prune_days=len({g.day for g in plan.delete}),
        prune_bytes_estimate=_share(used, prune_rows, total),
        stores=[_store_out(k, plan.stores[k.id], used, total) for k in loaded],
    )


def segment_of(key: str) -> Segment | None:
    """The exchange segment of an instrument key, if it is one an instrument file lists."""
    seg = key.split("|", 1)[0]
    return cast("Segment", seg) if seg in SEGMENTS else None


def _forget_files(state: AppState, plan: PrunePlan) -> list[str]:
    """The kept instrument files of each day the prune emptied of an exchange's ticks.
    Never today's, and never on the synthetic feed: its database shares `data/` with the
    live one, whose days' files are not its own to delete."""
    session = state.session
    files = session.files()
    if files is None or session.settings.feed_provider == "synthetic":
        return []
    today = session.clock.today()
    gone = set(plan.delete)
    left: dict[date, set[Segment]] = {}
    for g in plan.groups:
        seg = segment_of(g.key)
        if g not in gone and seg is not None:
            left.setdefault(g.day, set()).add(seg)
    removed: list[str] = []
    for day in sorted({g.day for g in plan.delete if g.day < today}):
        removed += files.forget(day, left.get(day, set()))
    return removed


@router.post("/data/prune-ticks", response_model=PruneOut)
async def prune_ticks(body: PruneRequest, state: State) -> PruneOut:
    """Delete the chosen stores' ticks up to and including `until_date`: a row another
    market still needs stays until that market lets go of it too. Then the instrument
    files no tick needs any more, and a line in the feed log. Candles, biases, signals,
    trades and the rest of history are kept."""
    session = state.session
    pruning = _chosen(state, body.stores)
    session.flush_ticks()  # buffered ticks first, so a pruned day leaves none behind
    before = db_bytes(state.conn) + folder_bytes(state.conn)
    plan = await _plan(state, pruning, body.until_date)
    rows = await delete_groups(state.conn, plan.delete, every=plan.groups)
    write_marks(state.conn, plan.marks)
    await give_back_space(state.conn)
    files = _forget_files(state, plan)
    ids = [k.id for k in pruning]
    session.feed_log.write(
        epoch_ms_now(),
        "ticks_pruned",
        f"until={body.until_date.isoformat()} stores={','.join(ids)} rows={rows}"
        f" files={len(files)}",
    )
    return PruneOut(
        until_date=body.until_date,
        stores=ids,
        rows_deleted=rows,
        bytes_freed=max(0, before - db_bytes(state.conn) - folder_bytes(state.conn)),
        files_removed=files,
    )
