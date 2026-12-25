"""The paper bank under index options (spec §8.5): what a trade blocks and gives back, deposits and
withdrawals, and the statement. When a trade's money moves is
in `test_bank_payments.py`."""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.testsupport.paper import BankHarness, IndexPaperHarness, at
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.paper_trade import PaperError

NEXT_DAY = date(2026, 11, 13)  # after the harness's Thursday


# -- index options ------------------------------------------------------------------------------


def test_refused_when_the_bank_cannot_pay_for_it_and_the_signal_stays_active() -> None:
    h = BankHarness(opening=5_000.0)
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    with pytest.raises(PaperError, match="not enough money in the paper bank"):
        h.paper.open(signal.id)
    assert h.signals.active["NIFTY"].id == signal.id
    assert h.signals.active["NIFTY"].status == "active"
    assert h.paper.open_trades == {}
    assert h.bank.summary().blocked == 0.0


@pytest.mark.parametrize(
    ("exit_price", "net_per_unit"),
    [
        (125.0, 24.0),  # profit is deposited (the target is 131.30)
        (90.0, -11.0),  # loss is deducted (the stop is 85.85)
        (101.0, 0.0),  # flat: only the charges go
    ],
)
def test_once_its_money_is_in_a_trade_has_moved_the_balance_by_its_net(
    exit_price: float, net_per_unit: float
) -> None:
    h = BankHarness()
    trade = h.open(fill=101.0)
    h.now = at(10, 5)
    closed = h.close(trade, exit_price)
    net = net_per_unit * h.r.lot_size - closed.cost
    assert closed.net == pytest.approx(net)
    h.now = at(9, 0, day=NEXT_DAY)
    s = h.bank.summary()
    assert s.blocked == 0.0
    assert s.realised == pytest.approx(net)
    assert s.balance == pytest.approx(100_000.0 + net)
    assert s.available == pytest.approx(100_000.0 + net)


def test_target_and_stop_exits_settle_too() -> None:
    h = BankHarness()
    trade = h.open(fill=101.0)
    h.tick(h.ce, 140.0, at(10, 2))  # target
    assert trade.id not in h.paper.open_trades
    cost = h.updates[-1].cost
    assert h.bank.summary().realised == pytest.approx(39.0 * h.r.lot_size - cost)


# -- deposits and withdrawals ---------------------------------------------------------------


def test_the_first_read_records_the_opening_deposit() -> None:
    h = BankHarness()
    (entry,) = h.bank.ledger()
    assert (entry.kind, entry.amount, entry.opening_balance) == ("OPEN", 100_000.0, 100_000.0)
    assert h.bank.summary().opened_ts == entry.ts


@pytest.mark.parametrize(
    ("new_opening", "kind", "amount"),
    [
        (150_000.0, "DEPOSIT", 50_000.0),  # a bigger amount is cash deposited
        (60_000.0, "WITHDRAW", 40_000.0),  # a smaller one is cash withdrawn
    ],
)
def test_changing_the_opening_balance_deposits_or_withdraws_the_difference(
    new_opening: float, kind: str, amount: float
) -> None:
    h = BankHarness()
    first = h.open(fill=101.0)
    h.now = at(10, 5)
    closed = h.close(first, 120.0)
    h.now = at(10, 10)
    still_open = h.open(fill=101.0)
    before = h.bank.summary()

    h.set_opening(new_opening)
    s = h.bank.summary()
    entry = h.bank.ledger()[-1]
    assert (entry.kind, entry.amount, entry.opening_balance) == (kind, amount, new_opening)
    assert s.balance == pytest.approx(before.balance + new_opening - 100_000.0)
    assert s.realised == pytest.approx(closed.net or 0.0)  # P&L history is kept
    assert s.open_trades == 1  # open trades are untouched
    assert s.arriving == before.arriving == closed.arriving
    assert (s.deposited, s.withdrawn) == ((amount, 0.0) if kind == "DEPOSIT" else (0.0, amount))

    h.now = at(10, 15)
    later = h.close(h.paper.open_trades[still_open.id], 110.0)
    assert h.bank.summary().realised == pytest.approx((closed.net or 0.0) + (later.net or 0.0))


def test_saving_the_same_amount_moves_no_cash_and_a_revert_is_another_entry() -> None:
    h = BankHarness()
    h.set_opening(100_000.0)  # saved again unchanged
    assert [e.kind for e in h.bank.ledger()] == ["OPEN"]
    h.set_opening(150_000.0)
    h.bank.ledger()  # the app reads the bank on every save (the `bank` frame)
    h.set_opening(100_000.0)  # a revert
    assert [(e.kind, e.amount) for e in h.bank.ledger()] == [
        ("OPEN", 100_000.0),
        ("DEPOSIT", 50_000.0),
        ("WITHDRAW", 50_000.0),
    ]
    assert h.bank.summary().balance == 100_000.0


def test_withdrawing_more_than_is_free_leaves_nothing_to_trade_with() -> None:
    h = BankHarness()
    trade = h.open(fill=101.0)  # pays about ₹7,600
    h.set_opening(5_000.0)  # withdraws ₹95,000 while the trade is open
    s = h.bank.summary()
    assert trade.opening_cash is not None
    assert s.balance == s.available == pytest.approx(5_000.0 + trade.opening_cash)
    assert s.available < 0
    h.now = at(10, 5)
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    with pytest.raises(PaperError, match="not enough money"):
        h.paper.open(signal.id)


def test_trades_from_before_the_bank_never_count() -> None:
    h = IndexPaperHarness()  # no bank: a trade from before there was one
    old = h.open(fill=101.0)
    h.now = at(10, 5)
    h.tick(old.instrument_key, 120.0)
    h.paper.close_manual(old.id)
    assert h.paper.store.get(old.id) is not None
    assert not h.paper.store.get(old.id).banked  # type: ignore[union-attr]
    bank = PaperBank(h.conn, lambda: h.trade.bank, h.clock.today)
    s = bank.summary()
    assert (s.realised, s.blocked, s.balance) == (0.0, 0.0, 2_500_000.0)


# -- the books always balance ------------------------------------------------------------------


@settings(max_examples=30, deadline=None)
@given(
    st.lists(
        st.tuples(st.booleans(), st.floats(min_value=50.0, max_value=200.0)),
        min_size=1,
        max_size=12,
    )
)
def test_a_trade_never_spends_more_than_the_bank_has(steps: list[tuple[bool, float]]) -> None:
    h = BankHarness(opening=50_000.0)
    minute = 0
    for opening, price in steps:
        minute += 2
        h.now = at(10, minute)
        if opening or not h.paper.open_trades:
            try:
                signal = h.fire(entry=price)
                h.tick(signal.instrument_key, price)
                h.paper.open(signal.id)
            except PaperError:
                pass
        else:
            trade = next(iter(h.paper.open_trades.values()))
            h.close(trade, price)
        trades = h.paper.store.read()
        realised = sum(t.net or 0.0 for t in trades if not t.is_open)
        paid = sum(-(t.opening_cash or 0.0) for t in trades if t.is_open)
        s = h.bank.summary()
        assert s.realised == pytest.approx(realised)
        assert s.available_options == pytest.approx(50_000.0 + realised - paid)
        assert s.available_options >= 0


# -- the statement -----------------------------------------------------------------------


def test_an_open_trade_has_only_its_premium_and_cash_moves_are_rows() -> None:
    h = BankHarness()
    trade = h.open(fill=101.0)
    paid = trade.opening_cash
    assert paid is not None
    h.set_opening(150_000.0)
    h.bank.ledger()  # the save is recorded when the bank is read
    h.set_opening(5_000.0)
    rows = h.bank.statement()
    assert [r.kind for r in rows] == ["OPEN", "PREMIUM", "DEPOSIT", "WITHDRAW"]
    assert [r.cash for r in rows] == [100_000.0, paid, 50_000.0, -145_000.0]
    last = rows[-1]
    assert (last.balance, last.blocked) == (round(5_000.0 + paid, 2), 0.0)
    assert last.available == last.balance < 0
    assert (last.trade_id, last.index) == (None, None)


def test_the_opening_deposit_comes_first_whatever_the_clocks() -> None:
    """Ledger rows carry the wall clock and trades the market clock (a replay's day)."""
    h = BankHarness()
    h.open(fill=101.0)  # market time at(10, 0): in the past next to the ledger's wall clock
    assert [r.kind for r in h.bank.statement()] == ["OPEN", "PREMIUM"]


def test_a_trade_the_bank_did_not_fund_is_not_on_the_statement() -> None:
    h = IndexPaperHarness()
    old = h.open(fill=101.0)
    h.now = at(10, 5)
    h.tick(old.instrument_key, 120.0)
    h.paper.close_manual(old.id)
    bank = PaperBank(h.conn, lambda: h.trade.bank, h.clock.today)
    assert [r.kind for r in bank.statement()] == ["OPEN"]


def test_filters_keep_the_running_figures_of_the_whole_history() -> None:
    h = BankHarness()
    first = h.open(fill=101.0)
    h.now = at(10, 5)
    h.close(first, 125.0)
    h.now = at(10, 10)
    second = h.open(fill=101.0)
    full = h.bank.statement()

    sales = h.bank.statement(kinds={"SALE"})
    assert [r.trade_id for r in sales] == [first.id]
    assert sales[0] == full[2]

    later = h.bank.statement(start_ms=at(10, 6), index="NIFTY")  # the ledger is wall clock
    assert [(r.kind, r.trade_id) for r in later] == [("PREMIUM", second.id)]
    assert later[0] == full[-1]

    before = h.bank.statement(end_ms=at(10, 6) - 1)
    assert [r.kind for r in before][-1] == "SALE"

    assert h.bank.statement(index="FINNIFTY") == []
    assert [r.kind for r in h.bank.statement(index="NIFTY")] == [
        "PREMIUM",
        "SALE",
        "PREMIUM",
    ]
