"""One day's trades and cash (spec §8.11): the trades held on the day, one
carried in and closed on it included, and what the bank's cash did from its start to its end."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import pytest

from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.testsupport.app import app_state, on_loop
from tradedisha.testsupport.nse import hold_option_prices, open_index_trade
from tradedisha.testsupport.paper import BankHarness, at
from tradedisha.testsupport.trade import closed_trade
from tradedisha.trade.bank import DayCash
from tradedisha.trade.trade_store import PaperTradeStore

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

THURSDAY = date(2026, 11, 12)
FRIDAY = date(2026, 11, 13)


def test_a_day_of_cash_runs_from_its_start_to_its_end() -> None:
    h = BankHarness(opening=100_000.0)
    t = h.open(fill=101.0)
    h.now = at(10, 5)
    sold = h.close(t, 125.0)
    paid = -(t.opening_cash or 0.0)
    due = sold.arriving or 0.0

    # the ledger is on the wall clock, so the opening deposit is money the day began with
    thursday = h.bank.day_cash(*day_bounds_ms(THURSDAY))
    assert thursday == DayCash(
        start=100_000.0,
        paid_in=0.0,
        paid_out=round(-paid, 2),
        end=round(100_000.0 - paid, 2),
        arriving=due,  # an option's sale money comes in the next working day
    )

    h.now = at(9, 0, day=FRIDAY)
    friday = h.bank.day_cash(*day_bounds_ms(FRIDAY))
    assert (friday.start, friday.paid_in, friday.paid_out) == (thursday.end, due, 0.0)
    assert (friday.end, friday.arriving) == (round(thursday.end + due, 2), 0.0)
    # and Thursday reads as it did
    assert h.bank.day_cash(*day_bounds_ms(THURSDAY)) == thursday


def test_a_day_with_no_moves_starts_and_ends_the_same() -> None:
    h = BankHarness(opening=100_000.0)
    assert h.bank.day_cash(*day_bounds_ms(THURSDAY)) == DayCash(100_000.0, 0.0, 0.0, 100_000.0, 0.0)


def test_a_statement_up_to_a_day_leaves_out_the_next_days_arrivals() -> None:
    h = BankHarness(opening=100_000.0)
    t = h.open(fill=101.0)
    h.now = at(10, 5)
    h.close(t, 125.0)
    h.now = at(9, 0, day=FRIDAY)
    start, end = day_bounds_ms(THURSDAY)
    kinds = [r.kind for r in h.bank.statement(start_ms=start, end_ms=end)]
    assert kinds == ["PREMIUM", "SALE"]  # Friday's ARRIVE is stamped at its midnight


@pytest.mark.parametrize(
    ("entry", "exit_", "held"),
    [
        (0, 0, True),
        (-1, 0, True),  # carried in, closed on the day
        (0, 1, True),  # opened on the day, closed after it
        (-1, 1, True),
        (-1, None, True),
        (-2, -1, False),
        (1, 1, False),
        (1, None, False),
    ],
)
def test_the_days_trades_are_those_held_on_it(entry: int, exit_: int | None, held: bool) -> None:
    h = BankHarness()
    noon = at(12, 0)
    day_ms = 86_400_000
    trade = closed_trade(
        500.0,
        entry_ts=noon + entry * day_ms,
        exit_ts=None if exit_ is None else noon + exit_ * day_ms,
        status="open" if exit_ is None else "closed",
    )
    store = PaperTradeStore(h.conn)
    store.upsert(trade)
    got = [t.id for t in store.held_between(*day_bounds_ms(THURSDAY))]
    assert got == ([trade.id] if held else [])


def test_the_endpoint_has_today_with_a_trade_carried_in(client: TestClient) -> None:
    state = app_state(client)
    today = state.clock.today()
    start, _ = day_bounds_ms(today)
    store = PaperTradeStore(state.conn)
    for net, entry, exit_ in (
        (500.0, start - 3_600_000, start + 1),
        (-9.0, start - 7_200_000, start - 3_600_000),
    ):
        trade = closed_trade(net, entry_ts=entry, exit_ts=exit_, banked=False)
        on_loop(client, store.upsert, trade)

    body = client.get("/api/paper-trades/day").json()
    assert (body["day"], body["today"]) == (today.isoformat(), True)
    assert [t["net"] for t in body["trades"]] == [500.0]
    cash = body["cash"]
    assert cash["end"] == client.get("/api/bank").json()["balance"]
    assert cash["start"] + cash["paid_in"] + cash["paid_out"] == pytest.approx(cash["end"])

    before = (today - timedelta(days=1)).isoformat()
    body = client.get("/api/paper-trades/day", params={"day": before}).json()
    assert (body["day"], body["today"]) == (before, False)
    assert [t["net"] for t in body["trades"]] == [500.0, -9.0]
    assert client.get("/api/paper-trades/day", params={"day": "nope"}).status_code == 422


def test_an_open_trade_has_its_live_result_today(client: TestClient) -> None:
    hold_option_prices(client)
    trade_id, _ = open_index_trade(client)
    (trade,) = client.get("/api/paper-trades/day").json()["trades"]
    assert (trade["id"], trade["status"]) == (trade_id, "open")
    assert trade["live_net"] is not None
