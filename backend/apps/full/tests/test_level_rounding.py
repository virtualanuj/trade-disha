"""Target and stop in whole rupees (enhancement 24), from the signal to the trade: as fired
and live, at a trade's fill (from a signal or by hand), on the ticket, and as typed. The
rounding itself: `core/tests/test_signal_common.py`."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.engine.signal_common import rescale_levels
from tradedisha.testsupport.bullion import GOLD_KEY
from tradedisha.testsupport.bullion import at as mcx_at
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.paper import IndexPaperHarness
from tradedisha.trade.trades import PaperError

EXPIRY = date(2026, 11, 17)


def test_a_signal_fires_with_whole_rupee_levels() -> None:
    h = IndexPaperHarness()
    s = h.fire(entry=100.35)  # +30 % = 130.455, -15 % = 85.2975
    assert (s.target_price, s.stop_price) == (130.0, 85.0)


def test_live_levels_and_a_trade_at_its_fill_are_whole_rupees() -> None:
    h = IndexPaperHarness()
    s = h.fire(entry=100.0)
    assert rescale_levels(s, 101.5, None) == (132.0, 86.0)  # 131.95, 86.275
    h.tick(s.instrument_key, 101.5)
    t = h.paper.open(s.id)
    assert (t.target_price, t.stop_price) == (132.0, 86.0)


def test_expiry_day_points_levels_are_whole_rupees() -> None:
    h = IndexPaperHarness(day=EXPIRY)
    s = h.fire(entry=100.0)
    assert s.target_basis == "points"
    assert s.target_price == int(s.target_price)
    assert s.stop_price == int(s.stop_price)
    h.tick(s.instrument_key, 103.3)
    t = h.paper.open(s.id)
    assert (t.target_price, t.stop_price) == (int(t.target_price), int(t.stop_price))


def test_the_ticket_and_a_trade_by_hand_are_whole_rupees() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 81.0)
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert (q.target, q.stop) == (105.0, 69.0)  # 105.3, 68.85
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    assert (t.target_price, t.stop_price) == (105.0, 69.0)


def test_typed_and_edited_levels_are_rounded_too() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=120.4, stop=90.6)
    assert (t.target_price, t.stop_price) == (120.0, 91.0)
    edited = h.paper.set_levels(t.id, target=140.5, stop=95.49)
    assert (edited.target_price, edited.stop_price) == (141.0, 95.0)
    assert h.paper.store.levels(t.id)[-1].target == 141.0


def test_a_typed_level_that_rounds_onto_the_price_is_refused() -> None:
    """Rounding the trader's own number never moves it past the price: it is refused."""
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    with pytest.raises(PaperError, match="target"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=100.4, stop=90.0)


def test_a_gold_trade_by_hand_is_whole_rupees(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.4)
    t = h.paper.open_manual("GOLD", "BUY_FUT", None)
    assert (t.target_price, t.stop_price) == (135_540.0, 134_730.0)
