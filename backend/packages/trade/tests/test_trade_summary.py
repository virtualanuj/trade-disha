"""The trades summary (spec §28): how the closed paper trades add up, per market, by hand and
in all."""

from __future__ import annotations

from dataclasses import replace

from tradedisha.testsupport.trade import closed_trade
from tradedisha.trade.paper_trade import MANUAL_SIGNAL_ID
from tradedisha.trade.trade_stats import trade_stats


def test_trade_stats_overall_and_per_index() -> None:
    trades = [
        closed_trade(1000, minutes=10),
        closed_trade(-400, minutes=20, exit_reason="STOP"),
        closed_trade(0, minutes=10, exit_reason="MANUAL"),  # break-even after costs is not a hit
        closed_trade(
            600, minutes=10, index="FINNIFTY", exit_reason="SQUARE_OFF", exit_fill_quality="stale"
        ),
        replace(closed_trade(0), status="open", net=None, gross=None),
    ]

    overall, fin, nifty = trade_stats(trades)

    assert overall.scope == "overall"
    assert (overall.trades, overall.hits, overall.hit_rate) == (4, 2, 0.5)
    assert overall.avg_win == 800.0
    assert overall.avg_loss == -200.0
    assert overall.net_total == 1200.0
    assert overall.gross_total == 1440.0
    assert overall.avg_duration_s == 750.0
    assert overall.by_reason == {"TARGET": 1, "STOP": 1, "MANUAL": 1, "SQUARE_OFF": 1}
    assert overall.non_live_fills == 1
    assert (fin.scope, fin.trades, fin.hit_rate) == ("FINNIFTY", 1, 1.0)
    assert (nifty.scope, nifty.trades, nifty.hits, nifty.net_total) == ("NIFTY", 3, 1, 600.0)


def test_trade_stats_with_no_trades() -> None:
    (overall,) = trade_stats([])
    assert (overall.trades, overall.hit_rate, overall.avg_win, overall.net_total) == (
        0,
        None,
        None,
        0.0,
    )


def test_the_summary_keeps_bullion_out_of_overall() -> None:
    trades = [
        closed_trade(500.0),
        closed_trade(9_000.0, index="GOLD"),
        closed_trade(-2_000.0, index="SILVER"),
    ]
    stats = {s.scope: s for s in trade_stats(trades)}
    assert list(stats) == ["overall", "NIFTY", "bullion", "GOLD", "SILVER"]
    assert (stats["overall"].trades, stats["overall"].net_total) == (1, 500.0)
    assert (stats["bullion"].trades, stats["bullion"].net_total) == (2, 7_000.0)


def test_manual_trades_have_their_own_scope_in_the_summary() -> None:
    trades = [
        closed_trade(500.0),
        closed_trade(-300.0, signal_id=MANUAL_SIGNAL_ID),
        closed_trade(9_000.0, index="GOLD", signal_id=MANUAL_SIGNAL_ID),
        closed_trade(1_000.0, index="GOLD"),
    ]
    stats = {s.scope: s for s in trade_stats(trades)}
    assert list(stats) == ["overall", "NIFTY", "bullion", "GOLD", "manual"]
    assert (stats["overall"].trades, stats["overall"].net_total) == (1, 500.0)
    assert (stats["NIFTY"].trades, stats["GOLD"].trades) == (1, 1)
    assert (stats["manual"].trades, stats["manual"].net_total) == (2, 8_700.0)


def test_no_manual_scope_without_manual_trades() -> None:
    scopes = [s.scope for s in trade_stats([closed_trade(1.0)])]
    assert scopes == ["overall", "NIFTY"]
