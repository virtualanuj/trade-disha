"""Net rupees per signal for the app's rule and the challenger's (E76)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.store.db import connect
from tradedisha.nse.research.scoring import Trade, read_trades, score
from tradedisha.testsupport.clock import ist_ms

DAY = date(2026, 12, 8)
OPT = "NSE_FO|42754"


def _db(tmp_path: Path) -> Path:
    """Four signals: a target, a stop, one that ran out of time, and a trigger shadow."""
    path = tmp_path / "day.sqlite"
    conn = connect(path)
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (1, 'seed', 0, 'seed', ?)",
        (json.dumps({"paper": {"cost_per_trade": 60.0}}),),
    )
    fired = ist_ms(DAY, 10, 0)
    rows = [
        ("a", 0, "minute_close", 100.0, 120.0, 90.0, "target"),
        ("b", 1, "minute_close", 100.0, 120.0, 90.0, "stop"),
        ("c", 0, "minute_close", 100.0, 120.0, 90.0, "neither"),
        ("d", 1, "trigger", 100.0, 120.0, 90.0, "target"),
    ]
    for sid, shadow, mode, entry, target, stop, result in rows:
        conn.execute(
            "INSERT INTO signals (id, idx, minute_ts, ts_fired, direction, instrument_key,"
            " trading_symbol, strike, expiry, lot_size, entry_price, target_price, stop_price,"
            " target_basis, bias, strength, breakdown_json, expires_at, status, status_ts,"
            " entry_mode, shadow)"
            " VALUES (?, 'NIFTY', ?, ?, 'BUY_CE', ?, 'X', 25000, '2026-12-08', 65, ?, ?, ?,"
            " 'points', 0.6, 60, '{}', ?, 'lapsed', ?, ?, ?)",
            (sid, fired - 60_000, fired, OPT, entry, target, stop, fired, fired, mode, shadow),
        )
        conn.execute(
            "INSERT INTO signal_outcomes (signal_id, end_ts, result, result_ts, best_price,"
            " best_ts, worst_price, worst_ts, final) VALUES (?, ?, ?, NULL, 0, 0, 0, 0, 1)",
            (sid, fired + 30 * 60_000, result),
        )
    conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES (?, ?, 104.0)", (OPT, fired + 60_000))
    conn.execute(
        "INSERT INTO ticks (key, ts, ltp) VALUES (?, ?, 107.5)", (OPT, fired + 29 * 60_000)
    )
    conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES (?, ?, 1.0)", (OPT, fired + 31 * 60_000))
    conn.close()
    return path


def test_each_signal_is_closed_at_its_target_its_stop_or_its_last_price(tmp_path: Path) -> None:
    trades = {t.signal_id: t for t in read_trades(connect(_db(tmp_path)))}

    assert set(trades) == {"a", "b", "c"}  # the trigger shadow is neither model
    assert (trades["a"].model, trades["a"].exit, trades["a"].net_rs) == ("app", 120.0, 1240.0)
    assert (trades["b"].model, trades["b"].exit, trades["b"].net_rs) == (
        "challenger",
        90.0,
        -710.0,
    )
    # out of time: the last price before the horizon ended, not one after it
    assert trades["c"].exit == 107.5
    assert trades["c"].net_rs == pytest.approx(427.5)


def _trade(net: float, model: str = "app") -> Trade:
    return Trade(DAY, model, "x", "BUY_CE", 100.0, 100.0, "neither", 65, net)


def test_the_score_is_net_per_signal_win_share_total_and_profit_factor() -> None:
    s = score([_trade(300.0), _trade(-100.0), _trade(-200.0), _trade(0.0)], "app", "test")
    assert (s.signals, s.total, s.net_per_signal) == (4, 0.0, 0.0)
    assert s.win_pct == 25.0
    assert s.profit_factor == pytest.approx(1.0)


def test_no_losses_has_no_profit_factor_and_no_signals_scores_nothing() -> None:
    assert score([_trade(10.0)], "app", "all").profit_factor is None
    empty = score([], "app", "all")
    assert (empty.signals, empty.net_per_signal, empty.win_pct) == (0, None, None)
