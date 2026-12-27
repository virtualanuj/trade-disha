"""Paper trades on NIFTY's own signals: what the trade takes from the signal engine, the chain
and NIFTY's parameters. The book's own life, from entry to every exit, is tested where it lives
(`trade:tests/test_book.py`)."""

from __future__ import annotations

from datetime import date, time

import pytest

from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.paper import TODAY, IndexPaperHarness, at, nifty_bias
from tradedisha.trade.paper_trade import PaperError

EXPIRY_DAY = date(2026, 11, 17)  # NIFTY's weekly expiry in the synthetic master


def test_opens_at_the_current_price_and_records_slippage() -> None:
    h = IndexPaperHarness()
    trade = h.open(fill=101.5)

    assert trade.status == "open"
    assert trade.entry_price == 101.5
    assert trade.signal_entry == 100.0
    assert trade.slippage == 1.5
    # the signal's +30 % / -15 % from the fill (131.95, 86.275), not the 130 / 85 it fired
    # with, on NSE's 0.05 tick
    assert (trade.target_price, trade.stop_price) == (131.95, 86.3)
    assert trade.lots == 1
    assert trade.qty == h.r.lot_size
    assert trade.cost == 65.25  # ₹27.03 to buy 75 x 101.50, ₹38.22 to sell them
    assert h.paper.store.get(trade.id) == trade
    assert h.updates == [trade]


def test_opening_marks_the_signal_traded_so_a_fresh_one_can_fire() -> None:
    h = IndexPaperHarness()
    trade = h.open()

    assert "NIFTY" not in h.signals.active
    assert h.signal_events[-1].status == "traded"
    h.now += M
    h.signals.on_bias(nifty_bias(h.now - M, 0.7))
    fresh = h.signals.active["NIFTY"]
    assert fresh.id != trade.signal_id  # open trades never gate a signal


def test_the_default_lots_come_from_the_parameters() -> None:
    h = IndexPaperHarness()
    h.params = h.params.model_copy(update={"paper": h.params.paper.model_copy(update={"lots": 3})})
    trade = h.open()
    assert trade.qty == 3 * h.r.lot_size


@pytest.mark.parametrize(
    ("day", "last_open", "refused"),
    [
        (TODAY, (15, 29), None),  # squared off at 15:35, as options trade until 15:45
        (EXPIRY_DAY, (15, 19), (15, 20)),  # they stop at 15:30, so the square-off is 15:20
    ],
)
def test_a_late_signal_on_the_shipped_times(
    day: date, last_open: tuple[int, int], refused: tuple[int, int] | None
) -> None:
    """The shipped times let signals fire until 15:30. On expiry day the last ten minutes'
    are shown but cannot be traded."""
    h = IndexPaperHarness(day=day)
    h.params = NseParams()
    h.now = at(*last_open, day=day)
    trade = h.paper.open(h.fire().id)
    assert trade.status == "open"
    if refused is not None:
        h = IndexPaperHarness(day=day)
        h.params = NseParams()
        h.now = at(*refused, day=day)
        with pytest.raises(PaperError, match="square-off"):
            h.paper.open(h.fire().id)


def test_square_off_time_is_tunable() -> None:
    h = IndexPaperHarness()
    h.params = h.params.model_copy(
        update={"paper": h.params.paper.model_copy(update={"square_off_time": time(14, 0)})}
    )
    trade = h.open()
    h.paper.tick(at(14, 0))
    assert trade.id not in h.paper.open_trades
