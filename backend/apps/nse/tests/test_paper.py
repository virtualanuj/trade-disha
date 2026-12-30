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


@pytest.mark.parametrize("day", [TODAY, EXPIRY_DAY])
def test_the_last_signal_on_the_shipped_times_can_be_traded(day: date) -> None:
    """On the shipped times signals stop with the intraday day, at 15:25 as at a broker, on
    an expiry day too: none is shown that cannot be taken intraday (spec §28.1)."""
    h = IndexPaperHarness(day=day)
    h.params = NseParams()
    h.now = at(15, 24, day=day)
    signal = h.fire()
    assert h.paper.open(signal.id).status == "open"

    h = IndexPaperHarness(day=day)
    h.params = NseParams()
    h.now = at(15, 25, day=day)
    h.tick(h.ce, 100.0)
    h.signals.on_bias(nifty_bias(h.now - M, 0.7))
    assert "NIFTY" not in h.signals.active
    assert h.signals.gates["NIFTY"].reason == "outside_hours"


@pytest.mark.parametrize("day", [TODAY, EXPIRY_DAY])
def test_a_signal_still_on_offer_after_the_square_off_can_only_be_carried(day: date) -> None:
    h = IndexPaperHarness(day=day)
    h.params = NseParams()
    h.now = at(15, 24, 30, day=day)
    signal = h.fire()
    h.now = at(15, 25, 10, day=day)
    h.tick(signal.instrument_key, 101.0)
    with pytest.raises(PaperError, match="past the square-off time for intraday trades"):
        h.paper.open(signal.id)
    assert h.paper.open(signal.id, product="CARRY").product == "CARRY"


def test_square_off_time_is_tunable() -> None:
    h = IndexPaperHarness()
    h.params = h.params.model_copy(
        update={"paper": h.params.paper.model_copy(update={"square_off_time": time(14, 0)})}
    )
    trade = h.open()
    h.paper.tick(at(14, 0))
    assert trade.id not in h.paper.open_trades
