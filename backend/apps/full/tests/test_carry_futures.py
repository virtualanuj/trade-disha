"""A gold or silver future carried overnight (enhancement 82, spec §8.10): settled in cash
every evening, its margin worked out again, called when the money runs short, and closed
before the delivery period. The test clock's MCX closes at 23:30 and squares off at 23:00."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tradedisha.testsupport.bullion import GOLD_KEY, SILVER_KEY, at, bullion_bias
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.clock import M
from tradedisha.trade.bank import Arrival
from tradedisha.trade.trades import PaperError, PaperTrade

MONDAY = date(2026, 11, 16)
TUESDAY = date(2026, 11, 17)
WEDNESDAY = date(2026, 11, 18)
THURSDAY = date(2026, 11, 19)
FRIDAY = date(2026, 11, 20)
NEXT_MONDAY = date(2026, 11, 23)
# the test contracts expire on Friday 04/12/2026; the last 3 trading days are for delivery
LAST_CARRY = date(2026, 12, 1)


def _harness(
    tmp_path: Path, opening: float = 2_500_000.0, holidays: frozenset[date] = frozenset()
) -> PaperHarness:
    return PaperHarness(tmp_path, now=at(20, 1, 20), opening=opening, holidays=holidays)


def _buy(h: PaperHarness, price: float = 170_000.0, *, index: str = "SILVER") -> PaperTrade:
    key = SILVER_KEY if index == "SILVER" else GOLD_KEY
    h.quote(key, price)
    # levels far away, so only the rule under test closes it
    return h.paper.open_manual(
        index, "BUY_FUT", None, target=price * 2, stop=price / 2, product="CARRY"
    )


def _at(h: PaperHarness, hour: int, minute: int, day: date, price: float | None = None) -> None:
    """The clock moves on; with a `price`, silver trades at it, then the timer runs."""
    h.now = at(hour, minute, day=day)
    if price is not None:
        h.tick(SILVER_KEY, price)
    h.paper.tick(h.now)


def _stored(h: PaperHarness, t: PaperTrade) -> PaperTrade:
    got = h.paper.store.get(t.id)
    assert got is not None
    return got


# -- the choice -------------------------------------------------------------------------


def test_a_trade_is_intraday_unless_asked(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    assert h.short_silver().product == "INTRADAY"
    _at(h, 23, 0, MONDAY, 170_000.0)
    assert h.paper.open_trades == {}


def test_a_signal_can_be_carried_too(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.quote(SILVER_KEY, 170_000.0)
    h.evaluate("SILVER", 0.7)
    t = h.paper.open(h.engine.active["SILVER"].id, product="CARRY")
    _at(h, 23, 0, MONDAY, 170_000.0)
    assert _stored(h, t).is_open


def test_a_carried_trade_stays_open_past_the_square_off(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 0, MONDAY, 170_100.0)
    _at(h, 10, 0, TUESDAY, 170_200.0)
    _at(h, 23, 0, TUESDAY, 170_200.0)
    assert list(h.paper.open_trades) == [t.id]
    assert h.paper.last_day(t) == LAST_CARRY


def test_an_open_trade_can_be_switched_until_its_square_off(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = h.short_silver()
    assert h.paper.set_product(t.id, "CARRY").product == "CARRY"
    _at(h, 23, 0, MONDAY, 170_000.0)
    assert _stored(h, t).is_open

    _at(h, 10, 0, TUESDAY, 170_000.0)
    back = h.paper.set_product(t.id, "INTRADAY")
    assert (back.product, h.paper.last_day(back)) == ("INTRADAY", TUESDAY)
    _at(h, 22, 59, TUESDAY, 170_000.0)
    assert _stored(h, t).is_open
    _at(h, 23, 0, TUESDAY, 170_000.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_fill_quality) == ("SQUARE_OFF", "live")


def test_switched_back_after_the_square_off_it_closes_the_next_working_day(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path, holidays=frozenset({TUESDAY}))
    t = _buy(h)
    _at(h, 23, 10, MONDAY, 170_000.0)
    assert h.paper.last_day(h.paper.set_product(t.id, "INTRADAY")) == WEDNESDAY
    _at(h, 23, 30, MONDAY, 170_100.0)
    assert _stored(h, t).is_open
    # still held overnight, so the evening is settled like any other
    assert [m.arriving for m in h.paper.store.marks(t.id)] == [3_000.0]
    _at(h, 23, 0, WEDNESDAY, 170_000.0)
    assert _stored(h, t).exit_reason == "SQUARE_OFF"


def test_carry_is_refused_from_the_last_carry_day_on(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.now = at(20, 1, 20, day=LAST_CARRY)
    with pytest.raises(PaperError, match="delivery"):
        _buy(h)
    h.quote(SILVER_KEY, 170_000.0)
    q = h.paper.quote_manual("SILVER", "BUY_FUT", None)
    assert q.refusal is None
    assert q.carry_until is None
    assert "delivery" in (q.carry_refusal or "")
    t = h.paper.open_manual("SILVER", "BUY_FUT", None)
    with pytest.raises(PaperError, match="delivery"):
        h.paper.set_product(t.id, "CARRY")


def test_the_ticket_says_how_long_a_trade_may_be_carried(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.quote(SILVER_KEY, 170_000.0)
    q = h.paper.quote_manual("SILVER", "BUY_FUT", None)
    assert (q.carry_until, q.carry_refusal) == (LAST_CARRY.isoformat(), None)


def test_a_trade_from_before_the_payments_cannot_be_carried(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = h.short_silver()
    h.paper.store.upsert(replace(t, opening_cash=None))
    h.restart(h.now)
    with pytest.raises(PaperError, match="before"):
        h.paper.set_product(t.id, "CARRY")


# -- the evening settlement -------------------------------------------------------------


def test_a_gain_is_settled_each_evening_and_arrives_the_next_day(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    cash = h.bank.summary().balance if h.bank else 0.0
    _at(h, 23, 29, MONDAY, 170_300.0)
    assert h.paper.store.marks(t.id) == []
    _at(h, 23, 30, MONDAY)
    (mark,) = h.paper.store.marks(t.id)
    assert (mark.day, mark.price, mark.cash, mark.arriving) == ("2026-11-16", 170_300.0, 0, 9_000.0)
    assert (mark.arrives_on, mark.ts) == ("2026-11-17", at(23, 30))
    # the margin follows the price: 12 % of 170,300 x 30
    assert _stored(h, t).blocked == 613_080.0
    assert mark.held == 1_080.0

    assert h.bank is not None
    s = h.bank.summary()
    assert (s.balance, s.blocked, s.arriving) == (cash, 613_080.0, 9_000.0)
    assert s.arrivals == (Arrival("2026-11-17", 9_000.0),)
    assert s.available_options == s.available  # a future's gain buys nothing before it arrives
    h.now = at(9, 0, day=TUESDAY)
    assert h.bank.summary().balance == cash + 9_000.0


def test_a_loss_is_paid_the_same_evening(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    assert h.bank is not None
    cash = h.bank.summary().balance
    _at(h, 23, 30, MONDAY, 169_900.0)
    (mark,) = h.paper.store.marks(t.id)
    assert (mark.cash, mark.arriving, mark.arrives_on) == (-3_000.0, 0.0, None)
    assert h.bank.summary().balance == cash - 3_000.0


def test_each_evening_settles_the_change_since_the_last(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_300.0)
    _at(h, 23, 30, TUESDAY, 170_100.0)
    _at(h, 23, 30, WEDNESDAY, 170_100.0)
    marks = h.paper.store.marks(t.id)
    assert [(m.cash, m.arriving) for m in marks] == [(0.0, 9_000.0), (-6_000.0, 0.0), (0.0, 0.0)]

    _at(h, 10, 0, THURSDAY, 170_400.0)
    closed = h.paper.close_manual(t.id)
    assert closed.gross == 12_000.0  # the whole trade's
    assert (closed.arriving, closed.arrives_on) == (9_000.0, "2026-11-20")  # the last part's
    assert closed.closing_cash == -round(closed.cost - closed.charge_terms()[0], 2)
    h.now = at(9, 0, day=FRIDAY)
    assert h.bank is not None
    assert h.bank.summary().balance == round(2_500_000.0 + (closed.net or 0.0), 2)


def test_a_short_is_settled_the_other_way(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = h.short_silver()
    h.paper.set_product(t.id, "CARRY")
    _at(h, 23, 30, MONDAY, 169_900.0)
    (mark,) = h.paper.store.marks(t.id)
    assert (mark.cash, mark.arriving) == (0.0, 3_000.0)


def test_an_evening_is_settled_once_whatever_restarts(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_300.0)
    before = h.bank.summary() if h.bank else None
    for minute in (31, 40, 59):
        h.restart(at(23, minute))
        _at(h, 23, minute, MONDAY, 170_900.0)
    assert len(h.paper.store.marks(t.id)) == 1
    assert (h.bank.summary() if h.bank else None) == before


def test_the_evenings_missed_are_settled_at_the_next_start(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 22, 0, MONDAY, 170_300.0)  # then the app is off until Wednesday
    h.restart(at(10, 0, day=WEDNESDAY))
    (mark,) = h.paper.store.marks(t.id)  # Tuesday has no price: its change comes later
    assert (mark.day, mark.price) == ("2026-11-16", 170_300.0)
    assert mark.arrives_on == "2026-11-17"
    assert _stored(h, t).is_open
    _at(h, 23, 30, WEDNESDAY, 170_500.0)
    assert [(m.day, m.arriving) for m in h.paper.store.marks(t.id)] == [
        ("2026-11-16", 9_000.0),
        ("2026-11-18", 6_000.0),
    ]


def test_an_app_left_asleep_settles_the_evening_it_slept_through(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 22, 0, MONDAY, 170_300.0)
    _at(h, 9, 1, TUESDAY, 170_900.0)  # the same run, a day later
    assert [(m.day, m.price) for m in h.paper.store.marks(t.id)] == [("2026-11-16", 170_300.0)]


def test_there_is_no_settlement_on_a_holiday(tmp_path: Path) -> None:
    h = _harness(tmp_path, holidays=frozenset({TUESDAY}))
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_300.0)
    assert h.paper.store.marks(t.id)[0].arrives_on == "2026-11-18"
    _at(h, 23, 30, TUESDAY, 170_300.0)
    assert len(h.paper.store.marks(t.id)) == 1


def test_a_trade_opened_after_the_close_waits_for_the_next_evening(tmp_path: Path) -> None:
    """Only with the hours not enforced, as on the synthetic feed."""
    h = PaperHarness(tmp_path, now=at(23, 40), opening=2_500_000.0, enforce_hours=False)
    t = _buy(h)
    _at(h, 23, 41, MONDAY, 170_300.0)
    assert h.paper.store.marks(t.id) == []
    _at(h, 23, 30, TUESDAY, 170_300.0)
    assert [m.day for m in h.paper.store.marks(t.id)] == ["2026-11-17"]


def test_an_intraday_trade_is_never_settled_in_the_evening(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = h.short_silver()
    _at(h, 23, 30, MONDAY, 170_000.0)
    assert _stored(h, t).exit_reason == "SQUARE_OFF"
    assert h.paper.store.marks(t.id) == []


def test_the_statement_lists_the_evenings(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_300.0)
    _at(h, 23, 30, TUESDAY, 170_100.0)
    _at(h, 10, 0, WEDNESDAY, 170_100.0)
    h.paper.close_manual(t.id)
    assert h.bank is not None
    rows = h.bank.statement()
    assert [r.kind for r in rows] == ["OPEN", "MARGIN", "DAILY", "ARRIVE", "DAILY", "RELEASE"]
    margin, first, arrive, second, release = rows[1:]
    assert margin.held == 612_000.0
    assert (first.held, first.cash, first.due, first.charges) == (1_080.0, 0.0, 9_000.0, 0.0)
    assert (arrive.cash, arrive.due, arrive.ts) == (9_000.0, -9_000.0, at(0, 0, day=TUESDAY))
    assert (second.held, second.cash) == (-720.0, -6_000.0)
    assert (release.held, release.blocked) == (-612_360.0, 0.0)
    s = h.bank.summary()
    assert (rows[-1].balance, rows[-1].arriving) == (s.balance, s.arriving)


# -- the margin call --------------------------------------------------------------------


def test_short_of_money_after_the_evening_is_a_margin_call(tmp_path: Path) -> None:
    h = _harness(tmp_path, opening=620_000.0)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 169_000.0)  # loses 30,000; the margin falls by 3,600
    called = _stored(h, t)
    assert called.call_due == at(10, 0, day=TUESDAY)  # an hour after the next open
    assert h.bank is not None
    call = h.bank.summary().call
    assert call is not None
    assert call.due == at(10, 0, day=TUESDAY)
    assert call.short == round(-h.bank.summary().available, 2)
    assert list(h.paper.open_trades) == [t.id]


def test_enough_money_is_no_call(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 169_000.0)
    assert _stored(h, t).call_due is None
    assert h.bank is not None
    assert h.bank.summary().call is None


def test_money_that_arrives_by_the_next_open_counts(tmp_path: Path) -> None:
    """The margin grows with a gain, which is in the account before the market opens."""
    h = _harness(tmp_path, opening=613_000.0)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 171_000.0)  # +30,000 tomorrow; the margin rises by 3,600 now
    assert h.bank is not None
    assert h.bank.summary().available < 0
    assert _stored(h, t).call_due is None
    assert all(x.call_due is None for x in h.trades)  # not even for a moment


def test_a_call_not_met_closes_the_trade_an_hour_after_the_open(tmp_path: Path) -> None:
    h = _harness(tmp_path, opening=620_000.0)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 169_000.0)
    _at(h, 9, 59, TUESDAY, 169_100.0)
    assert _stored(h, t).is_open
    _at(h, 10, 0, TUESDAY, 169_100.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("MARGIN_CALL", 169_100.0)
    assert closed.call_due is None
    assert "Square-off fee" in dict(closed.charge_lines())
    assert h.bank is not None
    assert h.bank.summary().call is None


def test_adding_money_clears_the_call(tmp_path: Path) -> None:
    h = _harness(tmp_path, opening=620_000.0)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 169_000.0)
    h.set_opening(700_000.0)
    _at(h, 23, 31, MONDAY)
    assert _stored(h, t).call_due is None
    _at(h, 10, 0, TUESDAY, 169_100.0)
    assert _stored(h, t).is_open


def test_the_largest_margin_is_closed_first_and_only_as_many_as_needed(tmp_path: Path) -> None:
    h = _harness(tmp_path, opening=1_990_000.0)
    gold = _buy(h, 135_000.0, index="GOLD")  # its margin is the larger
    silver = _buy(h)
    assert gold.blocked > silver.blocked
    h.now = at(23, 30)
    h.tick(GOLD_KEY, 134_500.0)
    h.tick(SILVER_KEY, 169_000.0)
    h.set_opening(h.trade.bank.opening_balance - 200_000.0)  # and money is taken out
    h.paper.tick(h.now)
    assert _stored(h, gold).call_due == _stored(h, silver).call_due == at(10, 0, day=TUESDAY)
    h.now = at(10, 0, day=TUESDAY)
    h.tick(SILVER_KEY, 169_000.0)
    h.tick(GOLD_KEY, 134_500.0)
    h.paper.tick(h.now)
    assert _stored(h, gold).exit_reason == "MARGIN_CALL"
    left = _stored(h, silver)
    assert left.is_open
    assert left.call_due is None


def test_a_call_missed_while_the_app_was_off_waits_for_a_price(tmp_path: Path) -> None:
    h = _harness(tmp_path, opening=620_000.0)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 169_000.0)
    h.restart(at(14, 0, day=WEDNESDAY))
    h.paper.tick(h.now)
    assert _stored(h, t).is_open
    _at(h, 14, 1, WEDNESDAY, 169_500.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("MARGIN_CALL", 169_500.0)


# -- overnight --------------------------------------------------------------------------


def test_the_opening_gap_fills_at_the_opening_price(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.quote(SILVER_KEY, 170_000.0)
    t = h.paper.open_manual(
        "SILVER", "BUY_FUT", None, target=172_000.0, stop=169_000.0, product="CARRY"
    )
    _at(h, 23, 30, MONDAY, 170_000.0)
    h.live = False  # overnight
    _at(h, 8, 0, TUESDAY)
    h.live = True
    _at(h, 8, 59, TUESDAY, 168_000.0)  # before the open: not a price it could close at
    assert _stored(h, t).is_open
    _at(h, 9, 0, TUESDAY, 168_100.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("STOP", 168_100.0)
    assert closed.exit_fill_quality == "after_gap"


def test_a_trade_cannot_be_closed_by_hand_while_the_market_is_shut(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_000.0)
    with pytest.raises(PaperError, match="market is not open"):
        h.paper.close_manual(t.id)


def test_a_hand_close_waits_for_the_days_first_price(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    _at(h, 23, 30, MONDAY, 170_000.0)
    _at(h, 9, 0, TUESDAY)
    with pytest.raises(PaperError, match="no price for this instrument yet"):
        h.paper.close_manual(t.id)  # only last evening's
    _at(h, 9, 1, TUESDAY, 170_500.0)
    assert h.paper.close_manual(t.id).exit_price == 170_500.0


# -- the last day -----------------------------------------------------------------------


def test_a_future_is_closed_before_its_delivery_period(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.now = at(20, 0, day=date(2026, 11, 30))
    t = _buy(h)
    _at(h, 23, 30, date(2026, 11, 30), 170_300.0)
    _at(h, 22, 59, LAST_CARRY, 170_400.0)
    assert _stored(h, t).is_open
    _at(h, 23, 0, LAST_CARRY, 170_400.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_fill_quality) == ("DELIVERY", "live")
    assert closed.arriving == 3_000.0
    assert "Square-off fee" in dict(closed.charge_lines())


def test_a_delivery_close_missed_is_made_at_the_last_price_of_that_day(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    h.now = at(20, 0, day=date(2026, 11, 30))
    t = _buy(h)
    _at(h, 23, 30, date(2026, 11, 30), 170_300.0)
    _at(h, 12, 0, LAST_CARRY, 170_100.0)
    h.restart(at(10, 0, day=date(2026, 12, 3)))
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("DELIVERY", 170_100.0)
    assert (closed.exit_ts, closed.exit_fill_quality) == (at(23, 0, day=LAST_CARRY), "stale")
    assert len(h.paper.store.marks(t.id)) == 1


def test_longer_delivery_set_later_closes_at_the_next_square_off(tmp_path: Path) -> None:
    """The rule moved to a day already settled: nothing is closed in the past."""
    h = _harness(tmp_path)
    h.now = at(20, 0, day=date(2026, 11, 30))
    t = _buy(h)
    _at(h, 23, 30, date(2026, 11, 30), 170_300.0)
    h.bullion(delivery_days=6)
    _at(h, 10, 0, LAST_CARRY, 170_400.0)
    assert _stored(h, t).is_open
    _at(h, 23, 0, LAST_CARRY, 170_400.0)
    assert _stored(h, t).exit_ts == at(23, 0, day=LAST_CARRY)


def test_the_square_off_hint_waits_for_the_last_day(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    t = _buy(h)
    h.paper.on_bias(bullion_bias("SILVER", h.now - M, 0.7))
    _at(h, 22, 55, MONDAY, 170_900.0)
    assert "Square-off" not in (_stored(h, t).hint_reason or "")
    _at(h, 22, 55, LAST_CARRY, 170_900.0)
    assert "Square-off" in (_stored(h, t).hint_reason or "")


# -- the whole --------------------------------------------------------------------------


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    prices=st.lists(st.integers(150_000, 190_000), min_size=1, max_size=6),
    restarts=st.sets(st.integers(0, 5)),
    short=st.booleans(),
)
def test_carrying_changes_when_the_money_moves_and_not_how_much(
    tmp_path_factory: pytest.TempPathFactory, prices: list[int], restarts: set[int], short: bool
) -> None:
    h = _harness(tmp_path_factory.mktemp("carry"), opening=50_000_000.0)
    h.quote(SILVER_KEY, 170_000.0)
    t = h.paper.open_manual(
        "SILVER",
        "SELL_FUT" if short else "BUY_FUT",
        None,
        target=1.0 if short else 900_000.0,
        stop=900_000.0 if short else 1.0,
        product="CARRY",
    )
    days = [MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, NEXT_MONDAY]
    assert h.bank is not None
    for i, price in enumerate(prices):
        _at(h, 23, 29, days[i], float(price))
        if i in restarts:
            h.restart(at(23, 45, day=days[i]))
        _at(h, 23, 50, days[i])
        s, last = h.bank.summary(), h.bank.statement()[-1]
        assert (last.balance, last.blocked, last.arriving) == pytest.approx(
            (s.balance, s.blocked, s.arriving)
        )
    _at(h, 10, 0, date(2026, 11, 24), 171_000.0)
    closed = h.paper.close_manual(t.id)
    h.now = at(10, 0, day=date(2026, 11, 25))
    s = h.bank.summary()
    assert (s.blocked, s.arriving) == (0.0, 0.0)
    assert s.balance == pytest.approx(50_000_000.0 + (closed.net or 0.0), abs=0.01)
    assert closed.gross == (-30_000.0 if short else 30_000.0)
    assert h.bank.statement()[-1].balance == pytest.approx(s.balance, abs=0.01)
