"""One market that cannot load must not take the others down (spec §4): the app's first
market raises and the start fails; any other is put back as it was and the rest run."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx_files import TODAY
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session


async def test_a_market_that_cannot_load_leaves_the_others_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s, _ = make_session(tmp_path, ist_ms(TODAY, 10, 0), synthetic_mcx=True)
    wire = BullionMarket.attach

    def breaks_after_wiring(self: BullionMarket, tracker: BullionTracker) -> None:
        wire(self, tracker)  # its tracker is on the tick bus and its charts are added
        raise RuntimeError("a contract row nobody expected")

    monkeypatch.setattr(BullionMarket, "attach", breaks_after_wiring)
    await s.start()
    try:
        assert s.started
        assert nse_of(s).bias is not None  # NIFTY runs
        assert bullion_of(s).tracker is None  # bullion is as it was before its load
        assert "GOLD" not in s.chart.names
        on_bus = [getattr(c, "__self__", None) for c in s.tick_bus._consumers]
        assert not any(isinstance(c, BullionTracker) for c in on_bus)
    finally:
        await s.stop()


async def test_the_first_market_that_cannot_load_fails_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s, _ = make_session(tmp_path, ist_ms(TODAY, 10, 0), synthetic_mcx=True)
    first = s.primary()
    assert first is not None

    async def refuses(today: object) -> None:
        raise RuntimeError("no instruments")

    monkeypatch.setattr(first, "load", refuses)
    with pytest.raises(RuntimeError):
        await s.start()
    assert not s.started
