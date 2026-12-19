"""The paper manager keeps each open trade's hint and records every change (enhancement 64)."""

from __future__ import annotations

from tradedisha.testsupport.clock import M
from tradedisha.testsupport.paper import IndexPaperHarness, at, nifty_bias


def test_a_trade_is_hinted_and_each_change_is_recorded_and_published() -> None:
    h = IndexPaperHarness()
    trade = h.open()  # CE bought at 101: target 132, stop 86
    h.tick(h.ce, 110.0)
    h.paper.tick(h.now)
    t = h.paper.open_trades[trade.id]
    assert (t.hint, t.hint_reason, t.hint_ts) == ("HOLD", "In profit", h.now)
    assert h.updates[-1].hint == "HOLD"

    h.paper.on_bias(nifty_bias(h.now - M, 0.7))
    assert h.paper.open_trades[trade.id].hint_reason == "In profit; bias still Bullish"

    n = len(h.updates)
    h.now += 1_000
    h.tick(h.ce, 111.0)
    h.paper.tick(h.now)
    assert len(h.updates) == n  # the same hint: nothing published, nothing recorded

    h.now += 1_000
    h.tick(h.ce, 127.0)  # 26 of 31 to the target
    h.paper.tick(h.now)
    t = h.paper.open_trades[trade.id]
    assert (t.hint, t.hint_reason) == ("BOOK_PROFIT", "Past 80% of the way to target")
    assert (t.first_exit_hint, t.first_exit_hint_ts, t.first_exit_hint_price) == (
        "BOOK_PROFIT",
        h.now,
        127.0,
    )

    first_ts = h.now
    h.now += 1_000
    h.tick(h.ce, 110.0)  # best was 127: 17 of 26 given back
    h.paper.tick(h.now)
    t = h.paper.open_trades[trade.id]
    assert t.hint_reason == "Gave back 50%+ of its best move"
    assert t.best_price == 127.0
    assert t.first_exit_hint_ts == first_ts  # the first one stays

    closed = h.paper.close_manual(trade.id)
    assert (closed.hint, closed.first_exit_hint_price) == ("BOOK_PROFIT", 127.0)
    assert [(c.hint, c.reason, c.price) for c in h.paper.store.hints(trade.id)] == [
        ("HOLD", "In profit", 110.0),
        ("HOLD", "In profit; bias still Bullish", 110.0),
        ("BOOK_PROFIT", "Past 80% of the way to target", 127.0),
        ("BOOK_PROFIT", "Gave back 50%+ of its best move", 110.0),
    ]


def test_a_reversed_bias_cuts_a_losing_trade_but_closes_nothing() -> None:
    h = IndexPaperHarness()
    trade = h.open()
    h.tick(h.ce, 98.0)
    h.paper.on_bias(nifty_bias(h.now - M, -0.6))
    t = h.paper.open_trades[trade.id]
    assert (t.hint, t.hint_reason) == ("CUT_LOSS", "Bias reversed to Bearish")
    assert t.status == "open"


def test_no_hint_is_worked_out_while_the_feed_is_silent() -> None:
    h = IndexPaperHarness()
    trade = h.open()
    h.feed_live = False
    h.tick(h.ce, 127.0)
    h.paper.tick(h.now)
    assert h.paper.open_trades[trade.id].hint is None


def test_near_the_square_off_a_profit_is_booked() -> None:
    h = IndexPaperHarness()
    trade = h.open()
    h.now = at(15, 7)
    h.tick(h.ce, 110.0)
    h.paper.tick(h.now)
    assert h.paper.open_trades[trade.id].hint_reason == "Square-off at 15:15"


def test_the_best_price_and_hint_survive_a_restart() -> None:
    h = IndexPaperHarness()
    trade = h.open()
    h.tick(h.ce, 120.0)
    h.paper.tick(h.now)
    h.tick(h.ce, 112.0)
    h.paper.tick(h.now)
    h.paper = h.new_manager()
    t = h.paper.open_trades[trade.id]
    assert (t.best_price, t.hint) == (120.0, "HOLD")
