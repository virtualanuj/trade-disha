"""The research tool's `signals` report, and the contract a pruned day's minutes read."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.modules import AppModule
from tradedisha.core.store.db import connect
from tradedisha.nse.research.signal_report import Line, Spread
from tradedisha.nse.tools import research
from tradedisha.nse.tools.research import (
    _named_near,
    format_lines,
    format_spreads,
    signalled_contracts,
)
from tradedisha.testsupport.clock import M, ist_ms

D1, D2, D3 = date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 8)


@pytest.fixture(autouse=True)
def logging_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """`main` sets up the process's logging (it turns httpx's request lines off): not in a
    test run, where another test in the same process reads those lines."""
    monkeypatch.setattr(research, "_set_up_log", lambda: None)


def _signal(conn: sqlite3.Connection, sid: str, day: date, **cols: object) -> None:
    fired = ist_ms(day, 10, 0)
    row: dict[str, object] = {
        "id": sid,
        "idx": "NIFTY",
        "minute_ts": fired - M,
        "ts_fired": fired,
        "direction": "BUY_CE",
        "instrument_key": "NSE_FO|1",
        "trading_symbol": "X",
        "strike": 25_000.0,
        "expiry": "2026-12-08",
        "lot_size": 75,
        "entry_price": 100.0,
        "target_price": 120.0,
        "stop_price": 90.0,
        "target_basis": "pct",
        "bias": 0.7,
        "strength": 70,
        "breakdown_json": "{}",
        "expires_at": fired,
        "status": "lapsed",
        "status_ts": fired,
        **cols,
    }
    names, marks = ", ".join(row), ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO signals ({names}) VALUES ({marks})", tuple(row.values()))


def test_a_pruned_days_minutes_read_the_contract_its_signals_named(tmp_path: Path) -> None:
    conn = connect(tmp_path / "a.sqlite")
    dec = {"idx": "GOLD", "trading_symbol": "GOLD FUT 04 DEC 26", "instrument_key": "MCX_FO|1"}
    feb = {"idx": "GOLD", "trading_symbol": "GOLD FUT 05 FEB 27", "instrument_key": "MCX_FO|2"}
    _signal(conn, "a", D1, direction="BUY_FUT", **dec)
    _signal(conn, "b", D3, direction="SELL_FUT", **feb)
    _signal(conn, "c", D3, direction="BUY_CE", **dec)  # an option on the metal: not its future
    _signal(conn, "d", D3)  # the index's

    named = signalled_contracts(conn, "GOLD")

    assert named == [(D1, "GOLD FUT 04 DEC 26", "MCX_FO|1"), (D3, "GOLD FUT 05 FEB 27", "MCX_FO|2")]
    assert _named_near(named, D1) == "GOLD FUT 04 DEC 26"
    assert _named_near(named, D2) == "GOLD FUT 04 DEC 26"  # no signal that day: the last before
    assert _named_near(named, D3) == "GOLD FUT 05 FEB 27"
    assert _named_near(named, date(2026, 11, 1)) == "GOLD FUT 04 DEC 26"  # before any: the first
    assert _named_near([], D1) == ""


def test_a_table_of_lines_shows_each_groups_shares_and_averages() -> None:
    lines = [
        Line("expiry day", 48, 6, 39.6, 47.9, 12.5, 50.0, 0.31, 280.4, 378.2, 1.81),
        Line("other day", 2, 1, 0.0, 100.0, 0.0, 0.0, -1.0, -900.0, None, None),
    ]
    head, first, second = format_lines("expiry day", lines).splitlines()
    assert head.split() == [
        "expiry", "day", "signals", "days", "target%", "stop%", "neither%", "win%", "R",
        "Rs/signal", "+/-", "error", "PF",
    ]  # fmt: skip
    assert first.split() == [
        "expiry", "day", "48", "6", "39.6", "47.9", "12.5", "50.0", "+0.31", "+280", "378", "1.81",
    ]  # fmt: skip
    assert second.split()[-2:] == ["-", "-"]  # under three days no error; no loss, no factor


def test_a_table_of_spreads_leaves_out_a_fact_no_signal_has() -> None:
    rows = [("15 minutes on", Spread("move_15", 12, 0.5, -0.25, 41.7)), ("30 minutes on", None)]
    head, only = format_spreads("the move", rows).splitlines()
    assert head.split()[-5:] == ["signals", "mean", "median", "above", "0"]
    assert only.split() == ["15", "minutes", "on", "12", "+0.50", "-0.25", "41.7%"]


def test_the_report_runs_on_the_index_and_refuses_what_is_no_market(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "a.sqlite"
    conn = connect(db)
    _signal(conn, "hit", D1)
    conn.execute(
        "INSERT INTO signal_outcomes (signal_id, end_ts, result, result_ts, best_price,"
        " best_ts, worst_price, worst_ts, final) VALUES ('hit', ?, 'target', ?, 121, 0, 99, 0, 1)",
        (ist_ms(D1, 10, 30), ist_ms(D1, 10, 12)),
    )
    conn.execute(  # the call's close five minutes on, for a run that walks other levels
        "INSERT INTO chain_minutes (idx, minute_ts, strike, ce_ltp, atm)"
        " VALUES ('NIFTY', ?, 25000, 111.0, 25000)",
        (ist_ms(D1, 10, 5),),
    )
    conn.close()

    research.main(["signals", "--db", str(db), "--cost", "60"])

    out = capsys.readouterr().out
    assert "NIFTY options signals" in out
    assert "1 scored over 1 days, 2026-12-03 to 2026-12-03; 0 could not be scored" in out
    assert "the app's own outcome at 30 minutes; one lot, Rs 60 a round trip" in out
    all_line = next(ln for ln in out.splitlines() if ln.startswith("all "))
    assert all_line.split()[1:8] == ["1", "1", "100.0", "0.0", "0.0", "100.0", "+1.92"]
    assert "expiry day" in out  # the slices follow
    assert "index points the target needs" in out  # and what an option's result turned on

    research.main(["signals", "--db", str(db), "--brief", "--stop-pct", "10", "--horizon", "60"])
    brief = capsys.readouterr().out
    assert "a stop of 10.0%, the target as fired, walked on minute closes to 60 minutes" in brief
    assert "expiry day" not in brief

    # one that cannot be scored, on another day: it counts only where that day is asked for
    conn = connect(db)
    _signal(conn, "no outcome", D3)
    conn.close()
    for days, missed in (
        ([], 1),
        (["--from", "2026-12-03", "--to", "2026-12-07"], 0),
        (["--from", "2026-12-08"], None),
        (["--to", "2026-12-08"], 1),
    ):
        if missed is None:
            with pytest.raises(SystemExit, match="no scored signals"):
                research.main(["signals", "--db", str(db), "--brief", *days])
            continue
        research.main(["signals", "--db", str(db), "--brief", *days])
        first = capsys.readouterr().out.splitlines()[0]
        assert "1 scored over 1 days, 2026-12-03 to 2026-12-03" in first
        assert first.endswith(f"; {missed} could not be scored")

    with pytest.raises(SystemExit, match="not an index"):
        research.main(["signals", "--db", str(db), "--index", "NOSUCH"])
    with pytest.raises(SystemExit, match="no scored signals"):
        research.main(["signals", "--db", str(db), "--from", "2027-01-01"])


class Metals(AppModule):
    def research_names(self) -> tuple[str, ...]:
        return ("GOLD",)


def test_a_metals_report_counts_what_it_could_not_score_in_the_days_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(research, "installed_modules", lambda: {"metals": Metals()})
    db = tmp_path / "a.sqlite"
    conn = connect(db)
    for sid, day in (("walked", D1), ("no candle", D3)):
        _signal(conn, sid, day, idx="GOLD", direction="BUY_FUT", instrument_key="MCX_FO|1")
    conn.execute(
        "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v)"
        " VALUES ('MCX_FO|1', ?, 100, 121, 99, 110, 5)",
        (ist_ms(D1, 10, 1),),
    )
    conn.close()
    for days, missed in (([], 1), (["--to", D2.isoformat()], 0)):
        research.main(["signals", "--index", "GOLD", "--db", str(db), "--brief", *days])
        first = capsys.readouterr().out.splitlines()[0]
        assert "GOLD futures signals" in first
        assert first.endswith(
            f"1 scored over 1 days, 2026-12-03 to 2026-12-03; {missed} could not be scored"
        )
