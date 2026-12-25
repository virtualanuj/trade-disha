"""The space a compaction frees, across every market's ticks."""

import time

from fastapi.testclient import TestClient

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, on_loop, wait_until


def test_the_space_freed_is_one_share_of_the_file_across_both_tables(
    client: TestClient,
) -> None:
    """Index and bullion ticks share one file: deleting all of both frees at most all of it,
    not each table's estimate of the whole file added together."""
    state = app_state(client)
    bullion = state.session.bullion_tick_store
    now = int(time.time() * 1000)
    for i in range(200):
        bullion.add(Tick(key="MCX_FO|GOLD", ts=now + i, ltp=135_000.0 + i))
    on_loop(client, bullion.flush)
    wait_until(lambda: state.session.tick_store.count() > 0, what="index ticks stored")
    on_loop(client, state.session.tick_store.flush)
    usage = client.get("/api/data/usage?until_date=2099-01-01").json()
    assert usage["prune_rows"] == usage["tick_rows"]
    assert 0 < usage["prune_bytes_estimate"] <= usage["db_bytes"]
    half = client.get("/api/data/usage?until_date=2000-01-01").json()
    assert half["prune_bytes_estimate"] == 0
