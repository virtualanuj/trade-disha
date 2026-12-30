"""Index options paper-traded by hand. Spec §28.1, §28.3.

Any option in the chain window, with the signal formula's target and stop at the fill unless
the trader typed their own, under the same gates as a signal trade plus the signal cut-off.
A metal's future by hand: `test_bullion_trades.py`.
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.signal_common import Direction
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.paper import BankHarness, IndexPaperHarness, at
from tradedisha.trade.paper_trade import MANUAL_SIGNAL_ID, PaperError, check_levels

EXPIRY = date(2026, 11, 17)  # a NIFTY weekly expiry in the synthetic master


def _key(h: IndexPaperHarness, strike: float, direction: Direction) -> str:
    pair = next(p for p in h.r.strikes if p.strike == strike)
    return pair.ce.instrument_key if direction == "BUY_CE" else pair.pe.instrument_key


def test_a_call_at_any_strike_quotes_then_opens_at_the_click_price() -> None:
    h = IndexPaperHarness()
    strike = h.r.atm + 50
    key = _key(h, strike, "BUY_CE")
    h.tick(key, 80.0)

    q = h.paper.quote_manual("NIFTY", "BUY_CE", strike)
    assert q.refusal is None
    assert (q.instrument_key, q.strike, q.ltp) == (key, strike, 80.0)
    assert q.trading_symbol.endswith(f"{strike:.0f}CE")
    assert (q.target, q.stop) == (104.0, 68.0)  # the signal's +30 % / -15 %
    assert (q.lots, q.qty) == (1, h.r.lot_size)
    assert q.cost == 61.44  # ₹26.31 to buy 75 x 80, ₹35.13 to sell them
    assert q.needed == 80.0 * h.r.lot_size + (q.entry_charges or 0.0)
    assert h.paper.open_trades == {}  # a quote never opens anything

    h.tick(key, 81.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", strike, quoted=80.0)

    assert t.is_manual
    assert t.signal_id == MANUAL_SIGNAL_ID
    assert (t.entry_price, t.signal_entry, t.slippage) == (81.0, 80.0, 1.0)
    assert (t.target_price, t.stop_price) == (105.3, 68.85)  # at the fill
    assert (t.direction, t.instrument_key, t.expiry) == (
        "BUY_CE",
        key,
        h.r.options_expiry.isoformat(),
    )
    assert h.paper.store.get(t.id) == t
    assert h.updates == [t]
    assert h.signal_events == []  # no signal was involved, none was marked traded
    (row,) = h.paper.store.levels(t.id)
    assert (row.source, row.target, row.stop, row.ltp) == ("entry", 105.3, 68.85, 81.0)


def test_without_a_quoted_price_there_is_no_slippage() -> None:
    h = IndexPaperHarness()
    h.tick(h.pe, 120.0)
    t = h.paper.open_manual("NIFTY", "BUY_PE", h.r.atm)
    assert (t.signal_entry, t.slippage) == (120.0, 0.0)


def test_typed_levels_are_kept_as_given() -> None:
    h = IndexPaperHarness()
    strike = h.r.atm - 50
    h.tick(_key(h, strike, "BUY_PE"), 90.0)
    t = h.paper.open_manual("NIFTY", "BUY_PE", strike, quoted=90.0, target=120.0, stop=70.0)
    assert (t.target_price, t.stop_price) == (120.0, 70.0)
    assert t.levels_edited is False  # typed on the ticket is not an edit


@pytest.mark.parametrize(
    ("target", "stop", "levels"),
    [(150.0, None, (150.0, 85.0)), (None, 90.0, (130.0, 90.0))],
)
def test_one_typed_level_leaves_the_other_to_the_formula(
    target: float | None, stop: float | None, levels: tuple[float, float]
) -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=target, stop=stop)
    assert (t.target_price, t.stop_price) == levels


@pytest.mark.parametrize(
    ("target", "stop", "message"),
    [
        (99.0, 80.0, "target"),  # the price is already past the target
        (130.0, 101.0, "stop"),  # and here past the stop
        (130.0, 0.0, "above zero"),
    ],
)
def test_typed_levels_the_fill_has_passed_are_refused(
    target: float, stop: float, message: str
) -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    with pytest.raises(PaperError, match=message):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=target, stop=stop)
    assert h.paper.open_trades == {}
    assert h.updates == []


@pytest.mark.parametrize(
    ("hm", "feed_live", "reason"),
    [
        ((9, 0), True, "market is not open"),
        ((15, 0), True, "no new trades after 15:00"),
        ((15, 20), True, "no new trades after 15:00"),  # the cut-off, for a trade to carry too
        ((14, 59), False, "feed is not live"),
        ((14, 59), True, None),
    ],
)
def test_manual_entry_gates(hm: tuple[int, int], feed_live: bool, reason: str | None) -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    h.now = at(*hm)
    h.feed_live = feed_live

    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    if reason is None:
        assert q.refusal is None
        assert h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm).is_open
        return
    assert q.refusal is not None
    assert q.refusal.startswith(reason)
    with pytest.raises(PaperError, match=reason):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)


def test_the_cut_off_does_not_apply_when_hours_are_not_enforced() -> None:
    h = IndexPaperHarness(enforce_hours=False)
    h.tick(h.ce, 100.0)
    h.now = at(15, 10)
    assert h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm).is_open


def test_signal_trades_are_not_held_to_the_cut_off() -> None:
    """A signal fired before 15:00 may still be traded after it, as before."""
    h = IndexPaperHarness()
    signal = h.fire()
    h.now = at(15, 1)
    h.tick(signal.instrument_key, 101.0)
    assert h.paper.open(signal.id).is_open


def test_the_expiry_day_cut_off() -> None:
    h = IndexPaperHarness(day=EXPIRY)
    h.tick(h.ce, 100.0)
    h.now = at(13, 0, day=EXPIRY)
    assert h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm).refusal == "no new trades after 13:00"
    h.now = at(12, 59, day=EXPIRY)
    assert h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm).is_open


@pytest.mark.parametrize("day", [date(2026, 11, 12), EXPIRY])
def test_default_levels_match_a_signal_on_the_same_option(day: date) -> None:
    """Percentage on a normal day, index points through the option's delta on expiry day."""
    h = IndexPaperHarness(day=day)
    signal = h.fire(entry=100.0)
    h.tick(signal.instrument_key, 104.0)
    want = h.signals.levels_at(signal, 104.0)

    q = h.paper.quote_manual("NIFTY", signal.direction, signal.strike)
    assert (q.target, q.stop) == want
    t = h.paper.open_manual("NIFTY", signal.direction, signal.strike)
    assert (t.target_price, t.stop_price) == want
    assert "NIFTY" in h.signals.active  # the signal is still on offer


@pytest.mark.parametrize(
    ("index", "direction", "strike"),
    [
        ("NIFTY", "BUY_CE", 99_000.0),  # not in the chain window
        ("NIFTY", "BUY_CE", None),
        ("NIFTY", "BUY_FUT", None),  # a future on an index
        ("FINNIFTY", "BUY_CE", 25_000.0),  # not loaded here
        ("GOLD", "BUY_FUT", None),  # the index manager does not trade metals
    ],
)
def test_an_unknown_contract_is_not_found(
    index: str, direction: Direction, strike: float | None
) -> None:
    h = IndexPaperHarness()
    for call in (h.paper.quote_manual, h.paper.open_manual):
        with pytest.raises(PaperError) as e:
            call(index, direction, strike)
        assert e.value.not_found


def test_no_price_yet_is_a_refusal_on_the_ticket() -> None:
    h = IndexPaperHarness()
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert q.refusal == "no price for this instrument yet"
    assert (q.ltp, q.target, q.stop, q.needed) == (None, None, None, None)
    with pytest.raises(PaperError, match="no price"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)


def test_a_bank_shortfall_is_refused_and_shown_on_the_ticket() -> None:
    h = BankHarness(opening=5_000.0)
    h.tick(h.ce, 100.0)  # 100 x 75 is more than 5,000
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert q.refusal is not None
    assert q.refusal.startswith("not enough money in the paper bank")
    assert q.available == 5_000.0
    with pytest.raises(PaperError, match="not enough money"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)

    h.set_opening(100_000.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    paid = 100.0 * h.r.lot_size + t.charge_terms()[0]
    assert (t.banked, t.blocked, t.opening_cash) == (True, 0.0, -paid)


def test_a_price_too_low_for_a_stop_is_refused() -> None:
    """At five paise there is no stop below the price: the trader is told, nothing opens."""
    h = IndexPaperHarness()
    h.tick(h.ce, 0.05)
    assert h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm).refusal is not None
    with pytest.raises(PaperError, match="stop"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)


def test_a_manual_trade_runs_to_its_stop_and_closes_by_hand_like_any_other() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    h.tick(h.ce, 85.0)
    closed = h.updates[-1]
    assert (closed.id, closed.exit_reason, closed.exit_price) == (t.id, "STOP", 85.0)

    h.tick(h.pe, 50.0)
    t2 = h.paper.open_manual("NIFTY", "BUY_PE", h.r.atm)
    h.tick(h.pe, 55.0)
    assert h.paper.close_manual(t2.id).exit_reason == "MANUAL"


def test_a_manual_trade_survives_a_restart() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    restored = h.new_manager().open_trades[t.id]
    assert restored.is_manual


@given(
    fill=st.floats(min_value=1.0, max_value=5_000.0),
    target_pct=st.floats(min_value=1.0, max_value=200.0),
    stop_pct=st.floats(min_value=-99.0, max_value=-1.0),
)
def test_default_option_levels_bracket_the_fill(
    fill: float, target_pct: float, stop_pct: float
) -> None:
    h = _PCT_HARNESS
    h.params = NseParams.model_validate(
        {"signal": {"target_pct": target_pct, "stop_pct": stop_pct}}
    )
    c = h.signals.manual_contract("NIFTY", "BUY_CE", h.r.atm)
    assert c is not None
    target, stop = h.signals.default_levels(c, round(fill, 2))
    assert check_levels("BUY_CE", round(fill, 2), target, stop) is None


_PCT_HARNESS = IndexPaperHarness()
