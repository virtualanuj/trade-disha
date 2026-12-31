"""A replay flat out tells the time by its ticks alone: a contract's minute still closes when
the clock says it has ended, as the housekeeping does live (spec §25)."""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path

import pytest

from tradedisha.bullion.engine import bias as bias_engine
from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.feed.provider import Tick
from tradedisha.core.modules import Banner
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx_files import mcx_records
from tradedisha.testsupport.replay import replay_recorded
from tradedisha.testsupport.session import make_session, play_out, record
from tradedisha.upstox.instruments.master import mcx_master_path

DAY = date(2026, 11, 12)
GOLD, SILVER = "MCX_FO|495213", "MCX_FO|495214"


async def test_a_quiet_contracts_minute_is_evaluated_at_its_offset_in_a_fast_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GOLD does not trade for the first 45 s of 19:01 while SILVER trades every second.
    Live, the clock closes GOLD's 19:00 two seconds after it ends and it is worked out at
    its offset, 19:01:10. A fast replay must not leave it to GOLD's next tick: by then the
    minute is long past due and fires nothing."""
    strong = Bias(0.9, "Bullish", 90, {}, {}, [], False)
    monkeypatch.setattr(bias_engine, "aggregate", lambda *_, **__: strong)
    t = ist_ms(DAY, 19, 0)
    silver = [Tick(SILVER, t + s * 1_000, 160_000.0, volume=s + 1) for s in range(181)]
    traded = (*range(0, 60, 10), *range(105, 181))
    gold = [Tick(GOLD, t + s * 1_000, 135_000.0, volume=s + 1) for s in traded]
    session = await replay_recorded(
        tmp_path, DAY, side=[*silver, *gold], app="bullion", replay_date=DAY
    )
    rows = session.conn.execute("SELECT * FROM signals ORDER BY ts_fired").fetchall()
    session.conn.close()
    fired = [int(r["ts_fired"]) - t for r in rows if r["idx"] == "GOLD"]

    assert fired  # the bias is strong all along
    assert fired[0] == 70_000  # 19:01:10: the 19:00 minute, at its offset


@pytest.mark.parametrize("kept", [True, False], ids=["file kept", "file gone"])
async def test_a_day_without_its_mcx_file_says_so(tmp_path: Path, *, kept: bool) -> None:
    """Before MCX's hours, which would have it that the market is shut."""
    if kept:
        with gzip.open(mcx_master_path(tmp_path, DAY), "wt", encoding="utf-8") as fh:
            json.dump(mcx_records(), fh)
    session, _ = make_session(
        tmp_path,
        ist_ms(date(2026, 12, 1), 3),
        app="bullion",
        feed_provider="replay",
        replay_date=DAY.isoformat(),
    )
    record(session, [Tick(GOLD, ist_ms(DAY, 19), 135_000.0)], table="bullion_ticks")
    await play_out(session)
    banner = bullion_of(session).banner(started=True)
    session.conn.close()
    assert (banner == Banner("no_instruments", "error")) is not kept
