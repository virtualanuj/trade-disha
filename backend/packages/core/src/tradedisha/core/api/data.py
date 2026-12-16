"""The Data panel: how much is stored, and deleting raw ticks up to a chosen date."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.clock import epoch_ms_now

router = APIRouter()


class UsageOut(BaseModel):
    """What raw ticks are held (index and bullion together) and what pruning up to a date
    would remove; `db_bytes` is the whole database file, which both tables share."""

    db_bytes: int
    tick_rows: int
    tick_days: int
    oldest: date | None
    newest: date | None
    prune_rows: int
    prune_days: int
    prune_bytes_estimate: int


class PruneRequest(BaseModel):
    until_date: date


class PruneOut(BaseModel):
    until_date: date
    rows_deleted: int
    bytes_freed: int


@router.get("/data/usage", response_model=UsageOut)
def usage(state: State, until_date: date | None = None) -> UsageOut:
    """Index and bullion ticks together: both are raw ticks the trader may delete."""
    nse = state.session.tick_store.usage(until_date)
    mcx = state.session.bullion_tick_store.usage(until_date)
    # the days either table has ticks on: a day both recorded counts once
    days = sorted(
        {
            *state.session.tick_store.recorded_days(),
            *state.session.bullion_tick_store.recorded_days(),
        }
    )
    rows = nse.tick_rows + mcx.tick_rows
    prune_rows = nse.prune_rows + mcx.prune_rows
    return UsageOut(
        db_bytes=nse.db_bytes,
        tick_rows=rows,
        tick_days=len(days),
        oldest=days[0] if days else None,
        newest=days[-1] if days else None,
        prune_rows=prune_rows,
        prune_days=sum(1 for d in days if until_date is not None and d <= until_date),
        # one share of the one file both tables live in (each table's own estimate is a
        # share of the whole file, so the two cannot be added)
        prune_bytes_estimate=int(nse.db_bytes * prune_rows / rows) if rows else 0,
    )


@router.post("/data/prune-ticks", response_model=PruneOut)
async def prune_ticks(body: PruneRequest, state: State) -> PruneOut:
    """Delete index and bullion ticks up to and including `until_date`, and log it in the
    feed log. Candles, biases, signals and trades are kept."""
    session = state.session
    rows = freed = 0
    for store in (session.tick_store, session.bullion_tick_store):
        store.flush()  # buffered ticks first, so a pruned day leaves none behind
        result = await store.prune(body.until_date)
        rows += result.rows_deleted
        freed += result.bytes_freed
    session.feed_log.write(
        epoch_ms_now(),
        "ticks_pruned",
        f"until={body.until_date.isoformat()} rows={rows}",
    )
    return PruneOut(until_date=body.until_date, rows_deleted=rows, bytes_freed=freed)
