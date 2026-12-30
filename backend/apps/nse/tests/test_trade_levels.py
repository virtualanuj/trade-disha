"""The target and stop of an open trade, changed by the trader (spec §28): each change is
recorded, and the next tick is judged on it."""

from __future__ import annotations

import pytest

from tradedisha.testsupport.paper import IndexPaperHarness
from tradedisha.trade.paper_trade import PaperError


def test_a_signal_trade_gets_new_levels_and_the_next_tick_uses_them() -> None:
    h = IndexPaperHarness()
    t = h.open(fill=101.0)  # target 131.30, stop 85.85
    h.now += 30_000
    edited = h.paper.set_levels(t.id, target=110.0, stop=95.0)

    assert (edited.target_price, edited.stop_price, edited.levels_edited) == (110.0, 95.0, True)
    assert h.paper.open_trades[t.id] == edited
    assert h.paper.store.get(t.id) == edited
    assert h.updates[-1] == edited
    entry, edit = h.paper.store.levels(t.id)
    assert (entry.source, entry.target, entry.stop) == ("entry", 131.3, 85.85)
    assert (edit.source, edit.target, edit.stop, edit.ltp, edit.ts) == (
        "edit",
        110.0,
        95.0,
        101.0,
        h.now,
    )

    h.tick(t.instrument_key, 110.0)
    closed = h.updates[-1]
    assert (closed.exit_reason, closed.exit_price, closed.levels_edited) == ("TARGET", 110.0, True)


def test_a_manual_trade_can_be_edited_too() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    h.paper.set_levels(t.id, target=140.0, stop=90.0)
    h.paper.set_levels(t.id, target=150.0, stop=92.0)
    assert [r.source for r in h.paper.store.levels(t.id)] == ["entry", "edit", "edit"]
    h.tick(h.ce, 92.0)
    assert h.updates[-1].exit_reason == "STOP"


@pytest.mark.parametrize(
    ("target", "stop", "message"),
    [(100.0, 90.0, "target"), (130.0, 101.0, "stop"), (130.0, -1.0, "above zero")],
)
def test_edited_levels_are_checked_against_the_current_price(
    target: float, stop: float, message: str
) -> None:
    h = IndexPaperHarness()
    t = h.open(fill=101.0)
    with pytest.raises(PaperError, match=message):
        h.paper.set_levels(t.id, target=target, stop=stop)
    assert h.paper.open_trades[t.id] == t
    assert len(h.paper.store.levels(t.id)) == 1


def test_levels_cannot_change_without_a_live_feed_or_on_a_closed_trade() -> None:
    h = IndexPaperHarness()
    t = h.open(fill=101.0)
    h.feed_live = False
    with pytest.raises(PaperError, match="feed is not live"):
        h.paper.set_levels(t.id, target=120.0, stop=90.0)
    h.feed_live = True
    h.paper.close_manual(t.id)
    with pytest.raises(PaperError, match="already closed"):
        h.paper.set_levels(t.id, target=120.0, stop=90.0)
    with pytest.raises(PaperError) as e:
        h.paper.set_levels("nope", target=120.0, stop=90.0)
    assert e.value.not_found
