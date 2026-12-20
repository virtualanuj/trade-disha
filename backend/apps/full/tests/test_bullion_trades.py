"""Paper trades in MCX gold and silver futures, long or short (spec §8, §26): on a signal, then
by hand."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.bullion.engine.signals import future_levels
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.engine.signal_common import Direction
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.bullion import CPI, GOLD_KEY, SILVER_KEY, at, bullion_bias
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperError, PaperTradeManager, check_levels


def test_a_short_future_profits_when_the_price_falls(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    t = h.short_silver()
    assert (t.direction, t.qty, t.lots) == ("SELL_FUT", 30, 1)  # ₹30 per point per lot
    assert t.pnl_at(169_900.0)[0] == 3_000.0
    assert t.pnl_at(170_100.0)[0] == -3_000.0

    h.now += 5_000
    h.tick(SILVER_KEY, 169_800.0)  # moving its way, short of the target
    assert t.id in h.paper.open_trades
    h.tick(SILVER_KEY, 169_320.0)  # the target is below the entry for a short
    closed = h.trades[-1]
    assert (closed.exit_reason, closed.exit_price, closed.gross) == ("TARGET", 169_320.0, 20_400.0)


def test_a_short_future_stops_out_above_entry(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 170_340.0)
    assert (h.trades[-1].exit_reason, h.trades[-1].gross) == ("STOP", -10_200.0)


def test_gold_point_value_and_charges_that_scale_with_value(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    t = h.paper.open(h.engine.active["GOLD"].id)
    assert t.qty == 100
    # on ₹1.35 Cr: ₹644.06 to buy it, ₹1,724.06 to sell it at the same price (the CTT is ₹1,350)
    assert t.cost == 2_368.12
    h.now += 5_000
    h.tick(GOLD_KEY, 135_540.0)
    assert (h.trades[-1].exit_reason, h.trades[-1].gross, h.trades[-1].net) == (
        "TARGET",
        54_000.0,
        51_625.09,  # selling at 135,540 costs ₹1,730.85
    )


def test_bullion_trades_square_off_at_23_00_on_mcx_time(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(22, 40))
    t = h.short_silver()
    h.now = at(22, 59, 59)
    h.paper.tick(h.now)
    assert t.id in h.paper.open_trades  # NSE has been closed for hours; MCX has not
    h.now = at(23, 0)
    h.paper.tick(h.now)
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


def test_no_bullion_entry_after_the_bullion_square_off(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(22, 44))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    h.now = at(23, 0)
    with pytest.raises(PaperError, match="square-off"):
        h.paper.open(h.engine.active["GOLD"].id)


def test_a_late_signal_on_the_shipped_times(tmp_path: Path) -> None:
    """The shipped times let signals fire until MCX closes (23:30 here), but a trade is
    squared off ten minutes before, so the last ten minutes' cannot be traded."""
    h = PaperHarness(tmp_path, now=at(23, 19))
    h.params = BullionParams()
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    signal = h.engine.active["GOLD"].id
    h.now = at(23, 20)
    with pytest.raises(PaperError, match="square-off"):
        h.paper.open(signal)
    h.now = at(23, 19, 30)
    assert h.paper.open(signal).status == "open"


def test_each_manager_restores_only_its_own_trades(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(14, 0))
    gold = h.short_silver()  # a bullion trade, open, from 14:00
    nse_like = replace(gold, id="nse1", index="NIFTY", direction="BUY_CE", signal_id="x")
    h.paper.store.upsert(nse_like)

    assert set(h._manager().open_trades) == {gold.id}  # a restart of the bullion manager
    nse = PaperTradeManager(
        clock=h.mcx,
        params=NseParams,
        trade_params=TradeParams,
        rules=index_rules(),
        conn=h.conn,
        signals=h.engine,
        price=h.prices.get,
        feed_live=lambda: True,
        enforce_hours=True,
    )
    assert set(nse.open_trades) == {"nse1"}


def test_an_opposing_bullion_bias_flags_the_trade(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    t = h.short_silver()
    h.paper.on_bias(bullion_bias("SILVER", at(20, 2), 0.5))
    assert h.paper.open_trades[t.id].warning == "bias_reversed"
    h.paper.on_bias(bullion_bias("GOLD", at(20, 2), -0.5))  # the other metal: no effect
    h.paper.on_bias(bullion_bias("SILVER", at(20, 3), -0.5))
    assert h.paper.open_trades[t.id].warning is None


@pytest.mark.parametrize("block", ["off", "on"])
def test_opening_a_trade_in_the_window_is_refused_only_when_switched_on(
    tmp_path: Path, block: str
) -> None:
    h = PaperHarness(tmp_path, now=at(19, 40), events=(CPI,))
    h.bullion(event_block_trades=block, signal_ttl_seconds=3600)  # it waits to 20:40
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    signal_id = h.engine.active["GOLD"].id
    h.now = at(19, 50)
    if block == "on":
        with pytest.raises(PaperError, match="paused around US data: CPI 20:00"):
            h.paper.open(signal_id)
        h.now = at(20, 15)  # the window has closed
    assert h.paper.open(signal_id).index == "GOLD"


def test_an_open_trade_runs_to_its_target_inside_the_window(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(19, 40), events=(CPI,))
    h.bullion(event_end_waiting="on", event_block_trades="on")
    t = h.short_silver()
    h.now = at(20, 0)
    h.paper.tick(h.now)
    h.tick(SILVER_KEY, 169_320.0)
    closed = h.trades[-1]
    assert (closed.id, closed.exit_reason) == (t.id, "TARGET")


# -- by hand ----------------------------------------------------------------------------------


@given(
    fill=st.floats(min_value=1_000.0, max_value=500_000.0),
    target_pct=st.floats(min_value=0.01, max_value=10.0),
    stop_pct=st.floats(min_value=0.01, max_value=10.0),
    direction=st.sampled_from(["BUY_FUT", "SELL_FUT"]),
)
def test_default_future_levels_bracket_the_fill_on_either_side(
    fill: float, target_pct: float, stop_pct: float, direction: Direction
) -> None:
    p = BullionParams.model_validate({"bullion": {"target_pct": target_pct, "stop_pct": stop_pct}})
    target, stop = future_levels(direction, round(fill, 2), p)
    assert check_levels(direction, round(fill, 2), target, stop) is None


def test_buy_and_sell_a_gold_future_by_hand(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.0)

    q = h.paper.quote_manual("GOLD", "SELL_FUT", None)
    assert q.refusal is None
    assert (q.instrument_key, q.qty, q.target, q.stop) == (GOLD_KEY, 100, 134_460.0, 135_270.0)

    long = h.paper.open_manual("GOLD", "BUY_FUT", None)
    short = h.paper.open_manual("GOLD", "SELL_FUT", None, quoted=135_010.0)
    assert (long.target_price, long.stop_price) == (135_540.0, 134_730.0)
    assert (short.target_price, short.stop_price) == (134_460.0, 135_270.0)
    assert short.slippage == -10.0  # sold 10 below the ticket's price
    assert (short.strike, short.expiry, short.qty) == (0.0, "2026-12-04", 100)
    assert h.fired == []  # no bullion signal involved

    h.now += 5_000
    h.tick(GOLD_KEY, 135_270.0)  # the short's stop
    assert h.trades[-1].id == short.id
    assert h.trades[-1].exit_reason == "STOP"
    assert long.id in h.paper.open_trades


def test_bullion_cut_off_and_the_us_pause(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(22, 45), events=(CPI,))
    h.quote(GOLD_KEY, 135_000.0)
    assert h.paper.quote_manual("GOLD", "BUY_FUT", None).refusal == "no new trades after 22:45"

    h.now = at(19, 50)
    h.bullion(event_block_trades="on")
    with pytest.raises(PaperError, match="paused around US data: CPI 20:00"):
        h.paper.open_manual("GOLD", "BUY_FUT", None)


@pytest.mark.parametrize(
    ("index", "direction"), [("GOLD", "BUY_CE"), ("COPPER", "BUY_FUT"), ("NIFTY", "BUY_FUT")]
)
def test_a_metal_needs_a_future_direction(tmp_path: Path, index: str, direction: Direction) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    with pytest.raises(PaperError) as e:
        h.paper.quote_manual(index, direction, None)
    assert e.value.not_found
