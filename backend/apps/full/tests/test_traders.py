"""Several traders on one market (spec §8.11): each has their own trades, bank and signals
taken, and none of them moves another's."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from tradedisha.core.store.users import OWNER_ID
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.paper import TradersHarness, at, nifty_bias
from tradedisha.trade.trades import PaperError, PaperTradeStore

ASHA = 2
RAVI = 3


def _both_take_it(h: TradersHarness) -> tuple[str, str]:
    """The owner and Asha take the same signal at 100: their trades' ids."""
    s = h.fire()
    return h.book.of(OWNER_ID).open(s.id).id, h.book.of(ASHA).open(s.id).id


# -- signals --------------------------------------------------------------------------


def test_taking_a_signal_ends_it_for_that_trader_alone() -> None:
    h = TradersHarness()
    s = h.fire()
    h.book.of(OWNER_ID).open(s.id)
    with pytest.raises(PaperError, match=r"no longer active \(traded\)"):
        h.book.of(OWNER_ID).open(s.id)
    assert h.signals.active["NIFTY"] is s  # still on offer
    assert h.book.of(ASHA).open(s.id).signal_id == s.id
    assert [(u, x.id, x.status) for u, x in h.taken] == [
        (OWNER_ID, s.id, "traded"),
        (ASHA, s.id, "traded"),
    ]


def test_a_signal_taken_by_one_still_lapses_for_the_others() -> None:
    h = TradersHarness()
    s = h.fire()
    h.book.of(OWNER_ID).open(s.id)
    h.now = s.expires_at
    h.signals.tick(h.now)
    assert h.signal_events[-1].status == "lapsed"
    with pytest.raises(PaperError, match=r"no longer active \(lapsed\)"):
        h.book.of(ASHA).open(s.id)


def test_a_taken_signal_stays_taken_over_a_restart() -> None:
    h = TradersHarness()
    s = h.fire()
    h.book.of(ASHA).open(s.id)
    h.book = h.new_book()
    with pytest.raises(PaperError, match="traded"):
        h.book.of(ASHA).open(s.id)


def test_with_accounts_off_taking_a_signal_ends_it() -> None:
    h = TradersHarness(shared=False)
    s = h.fire()
    h.book.of(OWNER_ID).open(s.id)
    assert "NIFTY" not in h.signals.active
    assert h.signal_events[-1].status == "traded"
    assert h.taken == []


# -- trades ---------------------------------------------------------------------------


def test_each_trader_has_their_own_trades() -> None:
    h = TradersHarness()
    mine, hers = _both_take_it(h)
    assert set(h.book.of(OWNER_ID).open_trades) == {mine}
    assert set(h.book.of(ASHA).open_trades) == {hers}
    assert h.book.of(RAVI).open_trades == {}
    assert [t.id for t in PaperTradeStore(h.conn, ASHA).read()] == [hers]
    assert PaperTradeStore(h.conn, ASHA).get(mine) is None
    assert {t.id: t.user_id for t in h.updates} == {mine: OWNER_ID, hers: ASHA}


def test_another_traders_trade_cannot_be_touched() -> None:
    h = TradersHarness()
    mine, _ = _both_take_it(h)
    asha = h.book.of(ASHA)
    acts: list[Callable[[], object]] = [
        lambda: asha.close_manual(mine),
        lambda: asha.set_levels(mine, target=120.0, stop=90.0),
        lambda: asha.set_product(mine, "CARRY"),
    ]
    for act in acts:
        with pytest.raises(PaperError) as e:
            act()
        assert e.value.not_found
    assert h.book.of(OWNER_ID).open_trades[mine].target_price == 130.0


def test_a_tick_ends_only_the_trades_it_reaches() -> None:
    h = TradersHarness()
    mine, hers = _both_take_it(h)
    h.book.of(ASHA).set_levels(hers, target=110.0, stop=85.0)
    h.price(h.ce, 112.0)
    assert h.book.of(ASHA).open_trades == {}
    assert set(h.book.of(OWNER_ID).open_trades) == {mine}
    h.price(h.ce, 131.0)
    assert h.book.of(OWNER_ID).open_trades == {}


def test_the_market_drives_every_traders_trades() -> None:
    h = TradersHarness()
    _both_take_it(h)
    h.now = at(10, 5)
    h.book.on_bias(nifty_bias(h.now - M, -0.6))
    managers = [h.book.of(u) for u in (OWNER_ID, ASHA)]
    assert [t.warning for m in managers for t in m.open_trades.values()] == ["bias_reversed"] * 2
    h.book.mark_gap()
    h.price(h.ce, 131.0)
    closed = [h.updates[-2], h.updates[-1]]
    assert {t.exit_fill_quality for t in closed} == {"after_gap"}


def test_the_square_off_ends_everyones() -> None:
    h = TradersHarness()
    _both_take_it(h)
    h.now = at(15, 40)
    h.price(h.ce, 101.0)
    h.now = at(15, 46)
    h.book.tick(h.now)
    assert h.book.held_keys() == []


def test_a_trader_new_today_is_told_the_bias_now() -> None:
    """Their manager is made at their first request, after the last bias went out."""
    h = TradersHarness()
    h.book.on_bias(nifty_bias(h.now - M, 0.7))
    s = h.fire()
    t = h.book.of(ASHA).open(s.id)
    h.price(h.ce, 105.0)
    h.book.tick(h.now)
    assert h.book.of(ASHA).open_trades[t.id].hint_reason == "In profit; bias still Bullish"


def test_a_restart_restores_each_traders_open_trades() -> None:
    """Asked for or not: a trader who has been removed still has theirs run to an exit."""
    h = TradersHarness()
    _, hers = _both_take_it(h)
    h.book = h.new_book()
    assert h.book.held_keys() == [h.ce]
    h.price(h.ce, 131.0)
    ended = PaperTradeStore(h.conn, ASHA).get(hers)
    assert ended is not None
    assert ended.exit_reason == "TARGET"


# -- the contracts' prices ---------------------------------------------------------------


def test_a_contract_is_held_until_its_last_trade_ends() -> None:
    h = TradersHarness()
    mine, hers = _both_take_it(h)
    assert [c.add for c in h.holds] == [[h.ce]]  # asked for once
    h.book.of(ASHA).close_manual(hers)
    assert len(h.holds) == 1
    h.book.of(OWNER_ID).close_manual(mine)
    assert h.holds[-1].remove == [h.ce]


def test_a_restart_lets_go_of_nothing_another_trader_holds() -> None:
    """The owner's trade ended while the app was off; Asha's, carried, is still open."""
    h = TradersHarness()
    _, hers = _both_take_it(h)
    h.book.of(ASHA).set_product(hers, "CARRY")
    h.holds.clear()
    h.now = at(10, 0, day=h.clock.next_trading_day(h.clock.today()))
    h.book = h.new_book()
    assert h.book.held_keys() == [h.ce]
    assert h.holds == []


# -- the banks -------------------------------------------------------------------------


def test_each_trader_has_their_own_money() -> None:
    h = TradersHarness()
    s = h.fire()
    t = h.book.of(ASHA).open(s.id)
    mine, hers = h.bank(OWNER_ID).summary(), h.bank(ASHA).summary()
    assert (mine.balance, mine.open_trades) == (100_000.0, 0)
    assert hers.balance == round(100_000.0 + (t.opening_cash or 0.0), 2)
    assert hers.open_trades == 1
    h.book.of(ASHA).close_manual(t.id)
    mine, hers = h.bank(OWNER_ID).summary(), h.bank(ASHA).summary()
    assert (mine.realised, mine.arriving, mine.balance) == (0.0, 0.0, 100_000.0)
    assert hers.realised != 0.0
    assert hers.arriving > 0
    assert [r.kind for r in h.bank(OWNER_ID).statement()] == ["OPEN"]
    assert [r.kind for r in h.bank(ASHA).statement()] == ["OPEN", "PREMIUM", "SALE"]


def test_one_traders_empty_bank_refuses_nobody_else() -> None:
    h = TradersHarness(opening=10_000.0)
    s = h.fire()  # a lot costs about 7,500
    h.book.of(ASHA).open(s.id)
    with pytest.raises(PaperError, match="not enough money"):
        h.book.of(ASHA).open_manual("NIFTY", "BUY_CE", h.r.atm)
    assert h.book.of(OWNER_ID).open(s.id).is_open


def test_a_changed_opening_balance_is_a_deposit_in_every_bank() -> None:
    h = TradersHarness()
    for user in (OWNER_ID, ASHA):
        h.bank(user).summary()
    h.trade = h.trade.model_copy(
        update={"bank": h.trade.bank.model_copy(update={"opening_balance": 150_000.0})}
    )
    for user in (OWNER_ID, ASHA):
        s = h.bank(user).summary()
        assert ([e.kind for e in s.ledger], s.balance) == (["OPEN", "DEPOSIT"], 150_000.0)
    late = h.bank(RAVI).summary()  # new since: one opening deposit, at the balance now
    assert [(e.kind, e.amount) for e in late.ledger] == [("OPEN", 150_000.0)]
