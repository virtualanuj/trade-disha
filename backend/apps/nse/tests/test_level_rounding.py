"""Target and stop on a NIFTY option's tick of 0.05, from the signal to the trade: as fired and
live, at a trade's fill (from a signal or by hand), on the ticket, and as typed. The rounding
itself: `core/tests/test_signal_common.py`."""

from __future__ import annotations

from datetime import date

import pytest

from tradedisha.core.engine.signal_common import rescale_levels
from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.testsupport.paper import IndexPaperHarness
from tradedisha.trade.paper_trade import PaperError

EXPIRY = date(2026, 11, 17)


def _on_tick(*prices: float) -> bool:
    return all(p == round(round(p / OPTION_TICK) * OPTION_TICK, 2) for p in prices)


def test_a_signal_fires_with_levels_on_the_tick() -> None:
    h = IndexPaperHarness()
    s = h.fire(entry=100.35)  # +30 % = 130.455, -15 % = 85.2975
    assert (s.target_price, s.stop_price) == (130.45, 85.3)


def test_live_levels_and_a_trade_at_its_fill_are_on_the_tick() -> None:
    h = IndexPaperHarness()
    s = h.fire(entry=100.0)
    assert rescale_levels(s, 101.5, None, OPTION_TICK) == (131.95, 86.3)  # 86.275
    h.tick(s.instrument_key, 101.5)
    t = h.paper.open(s.id)
    assert (t.target_price, t.stop_price) == (131.95, 86.3)


def test_expiry_day_points_levels_are_on_the_tick() -> None:
    h = IndexPaperHarness(day=EXPIRY)
    s = h.fire(entry=100.0)
    assert s.target_basis == "points"
    assert _on_tick(s.target_price, s.stop_price)
    h.tick(s.instrument_key, 103.3)
    t = h.paper.open(s.id)
    assert _on_tick(t.target_price, t.stop_price)


def test_the_ticket_and_a_trade_by_hand_are_on_the_tick() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 81.0)
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert (q.target, q.stop, q.tick) == (105.3, 68.85, 0.05)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    assert (t.target_price, t.stop_price) == (105.3, 68.85)


def test_typed_and_edited_levels_keep_their_paise() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=120.45, stop=90.62)
    assert (t.target_price, t.stop_price) == (120.45, 90.6)  # 90.62 is between ticks
    edited = h.paper.set_levels(t.id, target=140.55, stop=95.48)
    assert (edited.target_price, edited.stop_price) == (140.55, 95.5)
    assert h.paper.store.levels(t.id)[-1].target == 140.55


def test_a_typed_level_that_rounds_onto_the_price_is_refused() -> None:
    """Rounding the trader's own number never moves it past the price: it is refused."""
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    with pytest.raises(PaperError, match="target"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=100.02, stop=90.0)
