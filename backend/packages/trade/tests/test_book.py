"""A book of paper trades from its signals to every way out (spec §28): entry, target and stop,
the square-off, a feed that stops, a restart, and a write that fails. The signals are made by
hand (`testsupport:trade_book.py`), so nothing here needs a market."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, time

import pytest

from tradedisha.testsupport.app import stand_in
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.faults import refused_writes
from tradedisha.testsupport.trade_book import BookHarness, at, bias_at
from tradedisha.trade.paper_trade import PaperError, Product
from tradedisha.trade.trade_store import PaperTradeStore

# -- entry ---------------------------------------------------------------------------------------


def test_opens_at_the_current_price_and_records_slippage() -> None:
    h = BookHarness()
    trade = h.open(fill=101.5)

    assert trade.status == "open"
    assert trade.entry_price == 101.5
    assert trade.signal_entry == 100.0
    assert trade.slippage == 1.5
    # the signal's +30 % / -15 % from the fill (131.95, 86.275), not the 130 / 85 it fired
    # with, on NSE's 0.05 tick
    assert (trade.target_price, trade.stop_price) == (131.95, 86.3)
    assert trade.lots == 1
    assert trade.qty == h.lot_size
    assert trade.cost == 65.25  # ₹27.03 to buy 75 x 101.50, ₹38.22 to sell them
    assert h.paper.store.get(trade.id) == trade
    assert h.updates == [trade]


def test_nothing_opens_without_a_click() -> None:
    h = BookHarness()
    h.fire()
    h.tick(h.ce, 140.0)
    h.paper.tick(h.now)
    assert h.paper.open_trades == {}
    assert h.paper.store.read() == []


def test_the_default_lots_come_from_the_parameters() -> None:
    h = BookHarness()
    h.params = replace(h.params, lots=3)
    trade = h.open()
    assert trade.qty == 3 * h.lot_size


def test_refuses_when_the_signal_is_not_active() -> None:
    h = BookHarness()
    with pytest.raises(PaperError) as unknown:
        h.paper.open("nope")
    assert unknown.value.not_found

    trade = h.open()
    with pytest.raises(PaperError, match="no longer active \\(traded\\)"):
        h.paper.open(trade.signal_id)


def test_refuses_when_the_feed_is_down() -> None:
    h = BookHarness()
    signal = h.fire()
    h.feed_live = False
    with pytest.raises(PaperError, match="feed is not live"):
        h.paper.open(signal.id)
    assert "NIFTY" in h.signals.active  # the signal is untouched


def test_refuses_outside_market_hours_and_after_square_off() -> None:
    h = BookHarness()
    signal = h.fire()
    h.now = at(15, 20)
    with pytest.raises(PaperError, match="square-off"):
        h.paper.open(signal.id)
    h.now = at(16, 0)
    with pytest.raises(PaperError, match="market is not open"):
        h.paper.open(signal.id)


@pytest.mark.parametrize("enforce_hours", [True, False], ids=["hours kept", "any hour"])
@pytest.mark.parametrize("product", ["INTRADAY", "CARRY"])
def test_a_contract_past_its_expiry_is_refused(product: Product, *, enforce_hours: bool) -> None:
    """Its last price is still there the morning after, and nobody would sell at it (§28.1)."""
    h = BookHarness(day=date(2026, 11, 18), enforce_hours=enforce_hours)
    signal = h.fire()  # by hand: the market's own engine gives none
    stopped = "the contract has stopped trading"
    with pytest.raises(PaperError, match=stopped):
        h.paper.open(signal.id, product=product)
    with pytest.raises(PaperError, match=stopped):
        h.paper.open_manual("NIFTY", "BUY_CE", 25_000.0, product=product)
    assert h.paper.quote_manual("NIFTY", "BUY_CE", 25_000.0).refusal == stopped
    assert h.paper.open_trades == {}
    assert "NIFTY" in h.signals.active  # the signal is untouched


@pytest.mark.parametrize(
    ("day", "wanted", "ends"),
    [
        (date(2026, 11, 12), time(15, 15), (15, 15)),
        (date(2026, 11, 12), time(15, 45), (15, 40)),  # the options trade until 15:45
        (date(2026, 11, 17), time(15, 15), (15, 15)),
        (date(2026, 11, 17), time(15, 45), (15, 25)),  # and until 15:30 on their last day
    ],
)
def test_the_intraday_day_ends_at_the_square_off_and_a_trade_to_carry_still_opens(
    day: date, wanted: time, ends: tuple[int, int]
) -> None:
    """As at a broker (spec §28.1): from the square-off an intraday trade is refused, and one
    to carry is taken while the contract trades."""
    h = BookHarness(day=day)
    h.params = replace(h.params, square_off_time=wanted)
    held = h.open()
    due = at(*ends, day=day)
    h.now = due - 1_000
    h.paper.tick(h.now)
    assert held.id in h.paper.open_trades
    late = h.fire()  # the market's signals stop here; this one is made by hand
    h.now = due
    h.paper.tick(due)
    closed = h.paper.store.get(held.id)
    assert closed is not None
    assert closed.exit_reason == "SQUARE_OFF"
    with pytest.raises(PaperError, match="past the square-off time for intraday trades"):
        h.paper.open(late.id)
    carried = h.paper.open(late.id, product="CARRY")
    assert (carried.status, carried.product) == ("open", "CARRY")
    h.paper.tick(due + 60_000)
    assert carried.id in h.paper.open_trades  # no square-off for it


def test_the_minutes_before_the_close_are_the_markets_own() -> None:
    h = BookHarness()
    h.params = replace(h.params, square_off_time=time(15, 45), before_close=30)
    trade = h.open()
    h.paper.tick(at(15, 14, 59))
    assert trade.id in h.paper.open_trades
    h.paper.tick(at(15, 15))
    assert trade.id not in h.paper.open_trades


def test_a_ticket_says_when_only_a_trade_to_carry_can_open() -> None:
    h = BookHarness()
    h.params = replace(h.params, square_off_time=time(14, 0))  # before the 15:00 cut-off
    h.tick(h.ce, 100.0)
    h.now = at(13, 59)
    early = h.paper.quote_manual("NIFTY", "BUY_CE", 25_000.0)
    assert (early.refusal, early.intraday_refusal) == (None, None)
    h.now = at(14, 0)
    h.tick(h.ce, 100.0)
    late = h.paper.quote_manual("NIFTY", "BUY_CE", 25_000.0)
    assert late.refusal is None
    assert late.intraday_refusal == "past the square-off time for intraday trades"
    assert late.carry_refusal is None
    with pytest.raises(PaperError, match="past the square-off time for intraday trades"):
        h.paper.open_manual("NIFTY", "BUY_CE", 25_000.0)
    assert h.paper.open_manual("NIFTY", "BUY_CE", 25_000.0, product="CARRY").is_open


def test_a_ticket_has_no_intraday_refusal_when_hours_are_not_enforced() -> None:
    h = BookHarness(enforce_hours=False)
    h.tick(h.ce, 100.0)
    h.now = at(15, 20)
    assert h.paper.quote_manual("NIFTY", "BUY_CE", 25_000.0).intraday_refusal is None


def test_a_shadow_signal_cannot_be_paper_traded() -> None:
    h = BookHarness()
    live = h.fire()
    shadow = replace(live, id="shadow1", shadow=True, entry_mode="trigger")
    h.signals.store.upsert(shadow)

    with pytest.raises(PaperError) as e:
        h.paper.open("shadow1")

    assert "shadow" in e.value.reason
    assert h.updates == []


# -- exits ---------------------------------------------------------------------------------------


def test_target_exit_fills_at_the_triggering_tick_net_of_cost() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)  # target 131.30, so 131
    h.tick(h.ce, 120.0, at(10, 1))
    h.tick(h.ce, 130.0, at(10, 1, 30))  # the signal's target, not the trade's
    assert trade.id in h.paper.open_trades

    h.tick(h.ce, 131.5, at(10, 2))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert h.paper.open_trades == {}
    assert (closed.status, closed.exit_reason, closed.exit_fill_quality) == (
        "closed",
        "TARGET",
        "live",
    )
    assert closed.exit_price == 131.5
    assert closed.exit_ts == at(10, 2)
    assert closed.gross == 30.5 * h.lot_size
    assert closed.cost == 69.55  # ₹27.02 to buy 75 x 101, ₹42.53 to sell them at 131.50
    assert closed.net == 30.5 * h.lot_size - 69.55
    assert h.updates[-1] == closed


def test_stop_exit() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 84.5, at(10, 3))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_price) == ("STOP", 84.5)
    assert closed.cost == 62.80  # the tax is less on a smaller sale
    assert closed.net == pytest.approx(-16.5 * h.lot_size - 62.80)


def test_ticks_of_other_instruments_do_not_touch_the_trade() -> None:
    h = BookHarness()
    trade = h.open()
    h.tick(h.pe, 500.0)
    assert trade.id in h.paper.open_trades


def test_manual_close_at_current_price_needs_a_live_feed() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 110.0)
    h.feed_live = False
    with pytest.raises(PaperError, match="feed is not live"):
        h.paper.close_manual(trade.id)

    h.feed_live = True
    h.now = at(10, 5)
    closed = h.paper.close_manual(trade.id)
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "MANUAL",
        110.0,
        "live",
    )
    assert closed.exit_ts == at(10, 5)
    with pytest.raises(PaperError, match="already closed"):
        h.paper.close_manual(trade.id)
    with pytest.raises(PaperError) as unknown:
        h.paper.close_manual("nope")
    assert unknown.value.not_found


def test_square_off_at_1515_with_a_live_feed() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 105.0, at(15, 14, 58))
    h.paper.tick(at(15, 14, 59))
    assert trade.id in h.paper.open_trades

    h.paper.tick(at(15, 15))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "SQUARE_OFF",
        105.0,
        "live",
    )
    assert closed.exit_price_age_ms is None


def test_square_off_time_is_tunable() -> None:
    h = BookHarness()
    h.params = replace(h.params, square_off_time=time(14, 0))
    trade = h.open()
    h.paper.tick(at(14, 0))
    assert trade.id not in h.paper.open_trades


def test_no_square_off_when_hours_are_not_enforced() -> None:
    h = BookHarness(enforce_hours=False)
    trade = h.open()
    h.paper.tick(at(15, 20))
    assert trade.id in h.paper.open_trades


# -- feed outages --------------------------------------------------------------------------------


def test_first_tick_after_an_outage_exits_marked_after_gap() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.feed_live = False
    h.paper.tick(at(10, 1))
    assert trade.id in h.paper.open_trades  # nothing is evaluated without prices

    h.feed_live = True
    h.tick(h.ce, 70.0, at(10, 9))  # gapped straight through the stop at 85

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "STOP",
        70.0,
        "after_gap",
    )


def test_only_the_first_tick_after_an_outage_counts_as_after_gap() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.feed_live = False
    h.paper.tick(at(10, 1))
    h.feed_live = True
    h.tick(h.ce, 100.0, at(10, 9))
    h.tick(h.ce, 131.5, at(10, 10))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_fill_quality) == ("TARGET", "live")


def test_square_off_with_the_feed_down_uses_the_last_price_marked_stale() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 96.0, at(15, 10))
    h.feed_live = False

    h.paper.tick(at(15, 15))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "SQUARE_OFF",
        96.0,
        "stale",
    )
    assert closed.exit_price_age_ms == 5 * M


def test_square_off_before_the_first_tick_after_an_outage_is_stale() -> None:
    """The feed is back, but this option has not traded since: its price is the old one."""
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 96.0, at(15, 10))
    h.feed_live = False
    h.paper.tick(at(15, 12))
    h.feed_live = True

    h.paper.tick(at(15, 15))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "SQUARE_OFF",
        96.0,
        "stale",
    )
    assert closed.exit_price_age_ms == 5 * M


def test_square_off_with_no_price_since_a_restart_closes_at_the_entry() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.prices.clear()  # the app restarts, and the option does not trade again
    h.paper = h.new_manager()

    h.paper.tick(at(15, 15))

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert h.paper.open_trades == {}
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "SQUARE_OFF",
        101.0,
        "stale",
    )
    assert closed.exit_price_age_ms is None  # there is no price to give the age of


def test_trades_left_open_survive_a_restart_as_a_gap() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)

    h.paper = h.new_manager()  # the app restarts the same day

    assert trade.id in h.paper.open_trades
    h.tick(h.ce, 140.0, at(10, 30))
    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.exit_reason, closed.exit_fill_quality) == ("TARGET", "after_gap")


def test_a_trade_left_open_overnight_is_squared_off_stale_on_the_next_start() -> None:
    h = BookHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 99.0, at(15, 0))
    h.now = at(9, 20, day=date(2026, 11, 13))

    h.paper = h.new_manager()

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert h.paper.open_trades == {}
    assert (closed.exit_reason, closed.exit_price, closed.exit_fill_quality) == (
        "SQUARE_OFF",
        99.0,
        "stale",
    )
    assert closed.exit_ts == at(15, 15)
    assert closed.exit_price_age_ms == 15 * M


# -- bias warning, the store ---------------------------------------------------------------------


def test_bias_reversed_warning_sets_and_clears_without_closing() -> None:
    h = BookHarness()
    trade = h.open()  # a call
    h.paper.on_bias(bias_at(at(10, 1), -0.4))
    assert h.paper.open_trades[trade.id].warning == "bias_reversed"
    assert h.updates[-1].warning == "bias_reversed"

    n = len(h.updates)
    h.paper.on_bias(bias_at(at(10, 2), -0.5))
    assert len(h.updates) == n  # unchanged warning publishes nothing

    h.paper.on_bias(bias_at(at(10, 3), 0.0))  # neutral no longer opposes
    assert h.paper.open_trades[trade.id].warning is None
    assert h.paper.open_trades[trade.id].status == "open"


def test_store_filters_by_day_index_and_status() -> None:
    h = BookHarness()
    trade = h.open()
    store = PaperTradeStore(h.conn)
    assert store.read(index="NIFTY", status="open") == [trade]
    assert store.read(index="FINNIFTY") == []
    assert store.read(status="closed") == []
    assert store.read(start_ms=at(0, 0), end_ms=at(23, 59)) == [trade]
    assert store.read(end_ms=at(9, 0)) == []


# -- a write that fails (spec §28.1) --------------------------------------------------------------


def test_an_open_that_cannot_be_written_leaves_the_signal_active_and_nothing_open() -> None:
    h = BookHarness()
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.paper.open(signal.id)

    assert h.paper.open_trades == {}
    assert h.signals.active["NIFTY"].id == signal.id  # still there to be taken
    assert h.conn.execute("SELECT COUNT(*) FROM paper_trade_levels").fetchone()[0] == 0
    assert h.holds == []
    assert h.updates == []


def test_a_trade_that_is_written_is_watched_though_its_signal_cannot_be_marked() -> None:
    h = BookHarness()
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)

    def refused(signal_id: str, now_ms: int) -> None:
        raise sqlite3.OperationalError("the write is refused")

    stand_in(h.signals, "mark_traded", refused)
    with pytest.raises(sqlite3.Error):
        h.paper.open(signal.id)

    (trade,) = h.paper.store.read(status="open")  # written and paid for, so it is open
    assert list(h.paper.open_trades) == [trade.id]
    assert h.holds[-1].add == [trade.instrument_key]
    assert h.updates == [trade]
    h.tick(trade.instrument_key, 140.0)  # past its target: watched, so it closes
    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.status, closed.exit_reason) == ("closed", "TARGET")


def test_a_close_that_cannot_be_written_leaves_the_trade_open_and_watched() -> None:
    h = BookHarness()
    trade = h.open()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.tick(trade.instrument_key, 140.0)  # past its target

    assert trade.id in h.paper.open_trades
    assert all(not change.remove for change in h.holds)  # its contract stays on the feed
    h.tick(trade.instrument_key, 141.0)  # the next tick closes it
    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert (closed.status, closed.exit_reason, closed.exit_price) == ("closed", "TARGET", 141.0)
    assert h.paper.open_trades == {}


def test_levels_that_cannot_be_written_are_not_the_levels_watched() -> None:
    h = BookHarness()
    trade = h.open()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.paper.set_levels(trade.id, target=150.0, stop=90.0)

    watched = h.paper.open_trades[trade.id]
    assert (watched.target_price, watched.stop_price) == (trade.target_price, trade.stop_price)
    assert [c.source for c in h.paper.store.levels(trade.id)] == ["entry"]


def test_a_product_that_cannot_be_written_is_not_the_product_in_force() -> None:
    h = BookHarness()
    trade = h.open()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.paper.set_product(trade.id, "CARRY")

    assert h.paper.open_trades[trade.id].product == "INTRADAY"


def test_a_warning_that_cannot_be_written_is_tried_again_at_the_next_bias() -> None:
    h = BookHarness()
    trade = h.open()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.paper.on_bias(bias_at(at(10, 1), -0.5))
    assert h.paper.open_trades[trade.id].warning is None

    h.paper.on_bias(bias_at(at(10, 2), -0.5))
    stored = h.paper.store.get(trade.id)
    assert stored is not None
    assert stored.warning == "bias_reversed"


# -- the bank behind it (spec §29.1) -----------------------------------------------------------


def test_the_bank_pays_at_the_open_and_is_paid_the_net_at_the_close() -> None:
    h = BookHarness()
    start = h.bank.summary().balance
    trade = h.open(fill=101.0)
    assert trade.banked
    assert trade.opening_cash is not None
    assert trade.opening_cash < 0  # the premium and the charges to buy
    assert h.bank.summary().balance == pytest.approx(start + trade.opening_cash)

    h.tick(h.ce, 131.5, at(10, 2))  # its target

    closed = h.paper.store.get(trade.id)
    assert closed is not None
    s = h.bank.summary()
    assert s.realised == pytest.approx(closed.net)
    assert (s.open_trades, s.blocked) == (0, 0.0)


def test_an_open_that_cannot_be_written_takes_nothing_from_the_bank() -> None:
    h = BookHarness()
    start = h.bank.summary()
    signal = h.fire()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.paper.open(signal.id)

    s = h.bank.summary()
    assert (s.balance, s.available, s.open_trades) == (start.balance, start.available, 0)


def test_a_close_that_cannot_be_written_moves_no_money() -> None:
    h = BookHarness()
    trade = h.open()
    before = h.bank.summary()

    with refused_writes(h.conn, "paper_trades"), pytest.raises(sqlite3.Error):
        h.tick(trade.instrument_key, 140.0)  # past its target

    s = h.bank.summary()
    assert (s.balance, s.realised, s.arriving, s.open_trades) == (
        before.balance,
        before.realised,
        before.arriving,
        1,
    )
