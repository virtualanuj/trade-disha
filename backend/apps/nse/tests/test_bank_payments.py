"""Money moves as at a broker (spec §29.3): paid at once, received the next
working day, and option sale money free for other options the same day."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.testsupport.app import app_state, next_frame, read_hello
from tradedisha.testsupport.paper import BankHarness, at
from tradedisha.trade.bank import Arrival
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.paper_trade import PaperError, PaperTrade

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


THURSDAY = date(2026, 11, 12)
FRIDAY = date(2026, 11, 13)
MONDAY = date(2026, 11, 16)


def _entry_charges(t: PaperTrade) -> float:
    return t.charge_terms()[0]


# -- options ----------------------------------------------------------------------------


def test_buying_an_option_takes_its_premium_and_charges_at_once() -> None:
    h = BankHarness()
    t = h.open(fill=101.0)
    paid = round(101.0 * t.qty + _entry_charges(t), 2)
    assert (t.blocked, t.opening_cash) == (0.0, -paid)
    s = h.bank.summary()
    assert (s.balance, s.blocked, s.arriving) == (round(100_000.0 - paid, 2), 0.0, 0.0)
    assert s.available == s.available_options == s.balance


def test_an_options_sale_money_arrives_the_next_day_but_buys_options_today() -> None:
    h = BankHarness(opening=15_000.0)
    t = h.open(fill=101.0)
    h.now = at(10, 5)
    sold = h.close(t, 125.0)
    due = round(125.0 * t.qty - (sold.cost - _entry_charges(t)), 2)
    assert (sold.closing_cash, sold.arriving, sold.arrives_on) == (0.0, due, FRIDAY.isoformat())
    s = h.bank.summary()
    cash = round(15_000.0 + (t.opening_cash or 0.0), 2)
    assert (s.balance, s.available, s.arriving) == (cash, cash, due)
    assert s.arrivals == (Arrival(FRIDAY.isoformat(), due),)
    assert s.available_options == round(cash + due, 2)
    assert s.realised == sold.net

    h.now = at(10, 10)
    second = h.open(fill=150.0)  # ₹11,250: more than the cash, covered by the sale
    assert -(second.opening_cash or 0.0) > cash
    assert h.bank.summary().balance < 0  # bought with money still on its way

    h.now = at(9, 0, day=FRIDAY)
    s = h.bank.summary()
    assert (s.arriving, s.arrivals) == (0.0, ())
    assert s.balance == s.available_options == round(cash + due + (second.opening_cash or 0.0), 2)


def test_the_ticket_names_what_is_needed_and_what_is_free_for_it() -> None:
    h = BankHarness(opening=15_000.0)
    h.close(h.open(fill=101.0), 125.0)
    h.tick(h.ce, 101.0)
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert q.needed == round(101.0 * q.qty + (q.entry_charges or 0.0), 2)
    assert q.available == h.bank.summary().available_options


# -- arrival days -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("closed_on", "holidays", "arrives"),
    [
        (THURSDAY, frozenset[date](), FRIDAY),
        (FRIDAY, frozenset[date](), MONDAY),  # over a weekend
        (THURSDAY, frozenset({FRIDAY}), MONDAY),  # a holiday, then a weekend
        (FRIDAY, frozenset({MONDAY}), date(2026, 11, 17)),
    ],
)
def test_money_arrives_on_the_markets_next_working_day(
    closed_on: date, holidays: frozenset[date], arrives: date
) -> None:
    h = BankHarness(holidays=holidays)
    h.now = at(10, 0, day=closed_on)
    t = h.open(fill=101.0)
    h.now = at(10, 5, day=closed_on)
    assert h.close(t, 125.0).arrives_on == arrives.isoformat()


def test_a_trade_squared_off_for_an_earlier_day_is_paid_from_that_day() -> None:
    h = BankHarness()
    t = h.open(fill=101.0)
    h.now = at(9, 30, day=MONDAY)  # the app was off from Thursday to Monday
    h.paper = h.new_manager()
    closed = h.paper.store.get(t.id)
    assert closed is not None
    assert closed.arrives_on == FRIDAY.isoformat()
    s = h.bank.summary()
    assert (s.arriving, s.balance) == (0.0, round(100_000.0 + (closed.net or 0.0), 2))


# -- trades from before -----------------------------------------------------------------


def _as_before(t: PaperTrade) -> PaperTrade:
    """The trade as the app stored it before the payments: its premium and the round trip's
    charges blocked, nothing paid."""
    return replace(t, blocked=round(t.entry_price * t.qty + t.cost, 2), opening_cash=None)


def test_a_trade_open_across_the_update_settles_as_it_was_opened() -> None:
    h = BankHarness()
    old = _as_before(h.open(fill=101.0))
    h.paper.store.upsert(old)
    h.paper = h.new_manager()
    s = h.bank.summary()
    assert (s.balance, s.blocked) == (100_000.0, old.blocked)
    h.now = at(10, 5)
    closed = h.close(old, 125.0)
    assert (closed.closing_cash, closed.arriving, closed.arrives_on) == (None, None, None)
    s = h.bank.summary()
    assert s.balance == s.available == round(100_000.0 + (closed.net or 0.0), 2)
    assert [r.kind for r in h.bank.statement()] == ["OPEN", "BLOCK", "SETTLE"]


# -- the statement ----------------------------------------------------------------------


def test_an_options_statement_premium_sale_and_arrival() -> None:
    h = BankHarness()
    t = h.open(fill=101.0)
    h.now = at(10, 5)
    sold = h.close(t, 125.0)
    due = sold.arriving or 0.0
    rows = h.bank.statement()
    assert [r.kind for r in rows] == ["OPEN", "PREMIUM", "SALE"]
    premium, sale = rows[1:]
    assert (premium.cash, premium.held, premium.due) == (t.opening_cash, 0.0, 0.0)
    assert premium.charges == _entry_charges(t)
    assert (sale.cash, sale.held, sale.due) == (0.0, 0.0, due)
    assert sale.charges == round(sold.cost - premium.charges, 2)
    assert sale.arriving == due

    h.now = at(9, 0, day=FRIDAY)
    arrived = h.bank.statement()[-1]
    assert (arrived.kind, arrived.cash, arrived.due) == ("ARRIVE", due, -due)
    assert (arrived.ts, arrived.trade_id) == (at(0, 0, day=FRIDAY), t.id)
    assert (arrived.arriving, arrived.charges) == (0.0, 0.0)
    assert arrived.balance == round(100_000.0 + (sold.net or 0.0), 2)


def test_money_on_its_way_is_not_a_row_until_it_arrives() -> None:
    h = BankHarness()
    h.close(h.open(fill=101.0), 125.0)
    assert h.bank.statement(kinds={"ARRIVE"}) == []
    h.now = at(9, 0, day=FRIDAY)
    assert len(h.bank.statement(kinds={"ARRIVE"}, index="NIFTY")) == 1


def test_money_arriving_together_is_listed_in_the_order_the_trades_closed() -> None:
    h = BankHarness()
    ids = []
    for minute in (0, 5, 10):
        h.now = at(10, minute)
        h.tick(h.ce, 101.0)
        t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
        h.close(t, 110.0)
        ids.append(t.id)
    h.now = at(9, 0, day=FRIDAY)
    assert [r.trade_id for r in h.bank.statement(kinds={"ARRIVE"})] == ids


@settings(max_examples=40, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["open", "close", "day"]), st.integers(min_value=50, max_value=200)
        ),
        min_size=1,
        max_size=14,
    )
)
def test_no_money_is_lost_or_made_on_the_way(steps: list[tuple[str, int]]) -> None:
    """At every step the statement ends where the summary is; once everything is closed and
    has arrived, the cash is what was put in plus every trade's net."""
    h = BankHarness(opening=50_000.0)
    days = [THURSDAY, FRIDAY, MONDAY, date(2026, 11, 17), date(2026, 11, 18)]
    day, minute = 0, 0
    for action, price in steps:
        minute += 2
        if action == "day" and day + 1 < len(days):
            for t in list(h.paper.open_trades.values()):
                h.close(t, float(price))
            day += 1
        h.now = at(10, minute, day=days[day])
        if action == "open":
            try:
                h.tick(h.ce, float(price))
                h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
            except PaperError:
                pass
        elif action == "close" and h.paper.open_trades:
            h.close(next(iter(h.paper.open_trades.values())), float(price))
        s, last = h.bank.summary(), h.bank.statement()[-1]
        assert (last.balance, last.blocked, last.arriving, last.available) == pytest.approx(
            (s.balance, s.blocked, s.arriving, s.available)
        )
        assert s.available_options == pytest.approx(s.available + s.arriving)
        assert s.available_options >= 0  # nothing is bought with money it does not have

    for t in list(h.paper.open_trades.values()):
        h.close(t, 100.0)
    h.now = at(10, 0, day=date(2026, 11, 30))
    s = h.bank.summary()
    nets = sum(t.net or 0.0 for t in h.paper.store.read())
    assert (s.blocked, s.arriving) == (0.0, 0.0)
    assert s.balance == pytest.approx(50_000.0 + nets)


# -- the API and the socket -------------------------------------------------------------


def test_the_bank_is_sent_again_when_the_day_changes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        bank = TradeDesk.of(app_state(client).session).bank
        monkeypatch.setattr(bank, "today", lambda: date(2030, 1, 1))
        frame = next_frame(ws, "bank")
    assert frame["payload"]["arriving"] == 0.0
