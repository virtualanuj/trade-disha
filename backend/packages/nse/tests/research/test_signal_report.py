"""How recorded signals turned out: the walk over minute bars, the measures and the slices."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.store.db import connect
from tradedisha.nse.research.signal_report import (
    FUTURE_SLICES,
    FUTURES,
    OPTION_SLICES,
    OPTIONS,
    Bar,
    Levels,
    Outcome,
    Rules,
    Scored,
    Signal,
    band,
    drift,
    future_facts,
    future_rows,
    levels_of,
    line,
    one_at_a_time,
    option_rows,
    read_bars,
    read_option_bars,
    read_signals,
    recorded_outcomes,
    scored,
    session_end,
    spread,
    table,
    walk,
    window,
)
from tradedisha.nse.research.stats import MCX_SESSION, NSE_SESSION
from tradedisha.testsupport.clock import M, ist_ms

DAY = date(2026, 12, 8)
NEXT = date(2026, 12, 9)
T0 = ist_ms(DAY, 10, 0)


SIGNAL = Signal(
    id="s",
    index="GOLD",
    ts=T0 + 10_000,
    minute_ts=T0 - M,
    direction="BUY_FUT",
    key="MCX_FO|1",
    strike=0.0,
    expiry="2027-02-05",
    lot_size=100,
    entry=1000.0,
    target=1020.0,
    stop=990.0,
    bias=0.7,
    shadow=False,
    spread_pct=None,
    delta=None,
    groups={},
    factors={},
)


def _bars(*hlc: tuple[float, float, float], start: int = T0 + M) -> list[Bar]:
    return [Bar(start + i * M, h, low, c) for i, (h, low, c) in enumerate(hlc)]


LONG, SHORT = Levels(1020.0, 990.0), Levels(980.0, 1010.0)


@pytest.mark.parametrize(
    ("bars", "levels", "short", "want"),
    [
        # a long reaches its target in the second minute
        (
            _bars((1005, 998, 1004), (1021, 1003, 1019)),
            LONG,
            False,
            ("target", 1020.0, 1, 1020.0, 998),
        ),
        # a long is stopped; the run to the target afterwards is not its own
        (
            _bars((1004, 989, 995), (1030, 995, 1030)),
            LONG,
            False,
            ("stop", 990.0, 0, 1000.0, 990.0),
        ),
        # both in one minute: the stop, as the order inside a minute is not known
        (_bars((1021, 989, 1000)), LONG, False, ("stop", 990.0, 0, 1000.0, 990.0)),
        # neither: closed at the last bar's close
        (
            _bars((1005, 995, 1001), (1008, 999, 1007)),
            LONG,
            False,
            ("neither", 1007.0, 1, 1008, 995),
        ),
        # a short gains as the price falls
        (
            _bars((1002, 995, 996), (997, 979, 981)),
            SHORT,
            True,
            ("target", 980.0, 1, 980.0, 1002),
        ),
        (_bars((1011, 1001, 1009)), SHORT, True, ("stop", 1010.0, 0, 1000.0, 1010.0)),
    ],
)
def test_a_signal_is_walked_to_the_first_of_its_target_and_its_stop(
    bars: list[Bar],
    levels: Levels,
    short: bool,
    want: tuple[str, float, int, float, float],
) -> None:
    # best and worst are the prices seen while it was open: the bar it ended in counts only
    # for the level it ended at, as what came after that inside the minute is not its own
    result, exit_px, at, best, worst = want
    assert walk(bars, 1000.0, levels, short=short) == Outcome(
        result, exit_px, bars[at].ts + M, best, worst
    )


def test_with_no_bar_after_it_a_signal_is_not_scored() -> None:
    assert walk([], 1000.0, LONG) is None


def test_the_walk_starts_at_the_first_whole_minute_and_ends_with_the_horizon() -> None:
    bars = _bars(*[(1001, 999, 1000)] * 10, start=T0 - 2 * M)
    fired = T0 + 10_000  # ten seconds into the minute at T0
    got = window(bars, fired, fired + 3 * M)
    # the minute it fired in is partly before it; a bar counts once it has closed
    assert [b.ts for b in got] == [T0 + M, T0 + 2 * M]
    assert window(bars, fired, None) == bars[3:]
    # fired on the stroke of a minute, as the index's signals are: that minute is whole
    assert window(bars, T0, T0 + 2 * M)[0].ts == T0


def test_a_session_ends_at_its_close_on_the_day_the_signal_fired() -> None:
    assert session_end(ist_ms(DAY, 22, 30), MCX_SESSION) == ist_ms(DAY, 23, 55)


def test_levels_are_as_fired_or_a_fixed_share_of_the_entry_on_the_signals_side() -> None:
    long, short = SIGNAL, replace(SIGNAL, direction="SELL_FUT", target=980.0, stop=1010.0)
    assert levels_of(long) == Levels(1020.0, 990.0)
    assert levels_of(long, stop_pct=0.5, reward_risk=3.0) == Levels(1015.0, 995.0)
    assert levels_of(short, stop_pct=0.5, reward_risk=3.0) == Levels(985.0, 1005.0)
    # one of the two alone keeps the other as fired: the stop's size, or the ratio
    assert levels_of(long, reward_risk=1.0) == Levels(1010.0, 990.0)
    assert levels_of(long, stop_pct=2.0) == Levels(1040.0, 980.0)


def test_net_is_one_lot_after_the_cost_and_r_is_its_share_of_the_risk() -> None:
    long = scored(SIGNAL, Outcome("target", 1020.0, T0, 1020.0, 1000.0), LONG, cost=100.0)
    assert (long.net, long.r) == (1900.0, 1.9)
    short = scored(
        replace(SIGNAL, direction="SELL_FUT"),
        Outcome("stop", 1010.0, T0, 1000.0, 1010.0),
        SHORT,
        cost=0.0,
    )
    assert (short.net, short.r) == (-1000.0, -1.0)
    # a bought put gains as its own price rises, whichever way the index went
    put = replace(SIGNAL, direction="BUY_PE", lot_size=75, entry=100.0)
    row = scored(put, Outcome("target", 120.0, T0, 120.0, 100.0), Levels(120.0, 90.0), cost=60.0)
    assert row.net == 1440.0
    assert row.r == pytest.approx(1.92)


def _row(net: float, day: date = DAY, result: str = "neither", **facts: float) -> Scored:
    s = replace(SIGNAL, ts=ist_ms(day, 10, 0))
    return Scored(s, Outcome(result, 0.0, s.ts + M, 0.0, 0.0), LONG, net, net / 1000.0, facts)


def test_a_line_has_the_shares_the_averages_and_the_error_across_days() -> None:
    d1, d2, d3 = date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10)
    rows = [
        _row(2000.0, d1, "target"),
        _row(-1000.0, d1, "stop"),
        _row(-1000.0, d2, "stop"),
        _row(400.0, d3),
    ]
    got = line("all", rows)
    assert (got.signals, got.days) == (4, 3)
    assert (got.target, got.stop, got.neither, got.win) == (25.0, 50.0, 25.0, 50.0)
    assert got.net == pytest.approx(100.0)
    assert got.r == pytest.approx(0.1)
    assert got.profit_factor == pytest.approx(1.2)
    # leave a day out in turn: means of -300, +466.67 and 0; their jackknife spread
    assert got.error == pytest.approx(446.11, abs=0.01)


def test_under_three_days_there_is_no_error_and_no_losses_no_profit_factor() -> None:
    got = line("x", [_row(10.0), _row(20.0)])
    assert (got.error, got.profit_factor) == (None, None)


def test_a_table_has_a_line_per_label_and_leaves_out_what_has_none() -> None:
    rows = [_row(1.0, late=0.1), _row(2.0, late=0.9), _row(3.0, late=0.8), _row(4.0)]
    got = table(rows, lambda r: None if "late" not in r.facts else band(r.facts["late"], (0.5,)))
    assert [(g.label, g.signals) for g in got] == [("0.50+", 2), ("<0.50", 1)]


def test_bands_name_their_edges() -> None:
    edges = (0.5, 0.65, 0.8)
    assert [band(v, edges) for v in (0.4, 0.5, 0.7, 0.8)] == [
        "<0.50",
        "0.50-0.65",
        "0.65-0.80",
        "0.80+",
    ]


def test_one_at_a_time_skips_a_signal_fired_while_an_earlier_one_is_open() -> None:
    def at(minute: int, held: int) -> Scored:
        s = replace(SIGNAL, id=f"s{minute}", ts=T0 + minute * M)
        out = Outcome("neither", 0.0, T0 + (minute + held) * M, 0.0, 0.0)
        return Scored(s, out, LONG, 0.0, 0.0, {})

    rows = [at(0, 30), at(10, 5), at(29, 5), at(30, 10), at(35, 1), at(40, 1)]
    assert [r.signal.id for r in one_at_a_time(rows)] == ["s0", "s30", "s40"]


def test_drift_is_the_move_in_the_signals_favour_by_a_time() -> None:
    bars = _bars((1001, 999, 1000), (1006, 1000, 1005), (1011, 1004, 1010))
    long, short = SIGNAL, replace(SIGNAL, direction="SELL_FUT")
    assert drift(bars, long, 3) == pytest.approx(0.5)  # the last close by three minutes on
    assert drift(bars, short, 4) == pytest.approx(-1.0)
    assert drift(bars, long, 30) is None  # the bars end long before then: a gap, or the close


def test_a_futures_signal_knows_how_busy_wide_and_late_its_market_was() -> None:
    before = [Bar(T0 - (31 - i) * M, 1002.0, 998.0, 990.0 + i / 3, 10) for i in range(30)]
    fired_in = Bar(T0 - M, 1003.0, 997.0, 1000.0, 40)
    facts = future_facts(SIGNAL, [*before, fired_in])
    assert facts["volume_ratio"] == pytest.approx(4.0)
    assert facts["range_pct"] == pytest.approx(0.6)  # 1003 to 997 over the half hour
    # the ten minutes before: from the close at 09:49 (996.67) to the close it fired on
    assert facts["pre_move_pct"] == pytest.approx(100 * (1000.0 - (990.0 + 20 / 3)) / 1000.0)
    assert future_facts(SIGNAL, [fired_in]) == {}


# -- reading the record ---------------------------------------------------------------


def _breakdown() -> str:
    return json.dumps(
        {
            "group_scores": {"trend": 0.8, "macro": -0.2},
            "group_weights": {"trend": 0.9, "macro": 0.1},
            "indicators": [
                {"name": "ema_cross", "group": "trend", "score": 0.5, "quality": "ok"},
                {"name": "world_metal", "group": "macro", "score": -0.4, "quality": "ok"},
                {"name": "usd_inr", "group": "macro", "score": 0.0, "quality": "warming"},
            ],
        }
    )


def _add_signal(conn: sqlite3.Connection, sid: str, **cols: object) -> None:
    row: dict[str, object] = {
        "id": sid,
        "idx": "NIFTY",
        "minute_ts": T0 - M,
        "ts_fired": T0,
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
        "delta_used": 0.5,
        "bias": 0.7,
        "strength": 70,
        "breakdown_json": _breakdown(),
        "expires_at": T0,
        "status": "lapsed",
        "status_ts": T0,
        "entry_mode": "minute_close",
        "shadow": 0,
        "spread_pct": 0.4,
        **cols,
    }
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO signals ({names}) VALUES ({marks})", tuple(row.values()))


def test_signals_are_read_with_their_groups_and_the_factors_that_read_ok(tmp_path: Path) -> None:
    conn = connect(tmp_path / "a.sqlite")
    _add_signal(conn, "a")
    _add_signal(conn, "shadow", shadow=1, entry_mode="trigger")
    _add_signal(conn, "fut", idx="GOLD", direction="SELL_FUT", bias=-0.7)
    _add_signal(conn, "opt", idx="GOLD", direction="BUY_CE")  # an option on a metal: not a future

    (a,) = read_signals(conn, "NIFTY", OPTIONS)
    assert (a.id, a.entry, a.target, a.stop, a.delta, a.spread_pct) == (
        "a",
        100.0,
        120.0,
        90.0,
        0.5,
        0.4,
    )
    assert a.day == DAY
    assert a.groups == {"trend": 0.8, "macro": -0.2}
    assert a.factors == {"ema_cross": 0.5, "world_metal": -0.4}
    assert [s.id for s in read_signals(conn, "NIFTY", OPTIONS, shadow=True)] == ["shadow"]
    # one the entry ceiling held back is a shadow signal too, and in neither of those
    _add_signal(conn, "over", shadow=1, above_ceiling=1)
    assert [s.id for s in read_signals(conn, "NIFTY", OPTIONS)] == ["a"]
    assert [s.id for s in read_signals(conn, "NIFTY", OPTIONS, shadow=True)] == ["shadow"]
    assert [s.id for s in read_signals(conn, "NIFTY", OPTIONS, above_ceiling=True)] == ["over"]
    (fut,) = read_signals(conn, "GOLD", FUTURES)
    assert (fut.id, fut.short, fut.side) == ("fut", True, -1)


def _add_outcome(conn: sqlite3.Connection, sid: str, result: str, **cols: object) -> None:
    row: dict[str, object] = {
        "signal_id": sid,
        "end_ts": T0 + 30 * M,
        "result": result,
        "result_ts": T0 + 5 * M,
        "best_price": 125.0,
        "best_ts": 0,
        "worst_price": 95.0,
        "worst_ts": 0,
        "px_15m": 104.0,
        "spot_at_fire": 25_010.0,
        "spot_pre_move": 30.0,
        "spot_best_move": 10.0,
        "final": 1,
        **cols,
    }
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO signal_outcomes ({names}) VALUES ({marks})", tuple(row.values()))


def _add_chain(conn: sqlite3.Connection, minute: int, ce: float, pe: float) -> None:
    conn.execute(
        "INSERT INTO chain_minutes (idx, minute_ts, strike, ce_ltp, pe_ltp, ce_iv, pe_iv, atm)"
        " VALUES ('NIFTY', ?, 25000, ?, ?, 0.12, 0.13, 25000)",
        (T0 + minute * M, ce, pe),
    )


def test_a_recorded_outcome_is_the_apps_own_with_an_unfinished_one_priced_at_its_end(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "a.sqlite")
    for sid in ("hit", "ran_out", "unpriced", "open"):
        _add_signal(conn, sid)
    _add_signal(conn, "far", strike=26_000.0)
    _add_outcome(conn, "hit", "target")
    _add_outcome(conn, "ran_out", "neither")
    _add_outcome(conn, "far", "neither")  # no chain row for its strike: its price at 15 minutes
    _add_outcome(conn, "unpriced", "neither", px_15m=None, end_ts=T0 - 5 * M)
    _add_outcome(conn, "open", "open")
    _add_chain(conn, 28, 111.0, 80.0)  # closes at T0 + 29 minutes: the last before the end
    _add_chain(conn, 30, 150.0, 70.0)  # closes after the end
    signals = read_signals(conn, "NIFTY", OPTIONS)

    got = recorded_outcomes(conn, signals)

    assert set(got) == {"hit", "ran_out", "far", "unpriced"}  # one still open has no result
    hit, facts = got["hit"]
    assert hit == Outcome("target", 120.0, T0 + 5 * M, 125.0, 95.0)
    assert facts["late_share"] == pytest.approx(0.75)  # 30 points before, 10 after
    assert (facts["spot"], facts["px_15m"], facts["best_move"]) == (25_010.0, 104.0, 10.0)
    assert facts["pre_move"] == 30.0
    assert got["ran_out"][0] == Outcome("neither", 111.0, T0 + 30 * M, 125.0, 95.0)
    assert got["far"][0].exit == 104.0
    assert got["unpriced"][0].exit == 100.0  # nothing to price it on: its entry
    assert got["unpriced"][1]["unpriced"] == 1.0


def test_bars_come_from_the_candles_and_an_options_from_the_chains_closes(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "a.sqlite")
    conn.execute(
        "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v) VALUES ('K', ?, 1, 4, 0.5, 2, 7)",
        (T0,),
    )
    _add_chain(conn, 0, 111.0, 80.0)
    assert read_bars(conn, "K") == [Bar(T0, 4.0, 0.5, 2.0, 7)]
    assert read_option_bars(conn, "NIFTY", 25_000.0, "PE") == [Bar(T0, 80.0, 80.0, 80.0)]


# -- slices ---------------------------------------------------------------------------


def test_an_options_signal_is_sliced_by_what_decides_an_options_price() -> None:
    s = replace(
        SIGNAL,
        index="NIFTY",
        direction="BUY_PE",
        ts=ist_ms(DAY, 11, 5),
        expiry="2026-12-10",
        strike=25_000.0,
        entry=85.0,
        bias=-0.7,
        spread_pct=0.7,
        groups={"trend": -0.8, "oi": -0.1, "macro": 0.3, "flow": 0.0},
    )
    row = Scored(
        s, Outcome("stop", 0, 0, 0, 0), LONG, 0.0, 0.0, {"pre_move": 22.0, "spot": 25_080.0}
    )
    got = {name: by(row) for name, by in OPTION_SLICES.items()}
    assert got == {
        "bias": "0.65-0.80",
        "expiry day": "other day",
        "days to expiry": "2",
        "direction": "BUY_PE",
        "part of day": "11:00-13:00",
        "hour": "11",
        "move before": "15-30",
        "spread %": "0.50-1.00",
        "strike": "out of the money",  # a put struck 80 points under the spot
        "premium": "60-120",
        "groups": "mixed",
        "future's volume": None,  # not known of this one: left out of that table
    }
    on_expiry = Scored(
        replace(SIGNAL, index="NIFTY", expiry=DAY.isoformat()), row.outcome, LONG, 0, 0, {}
    )
    assert OPTION_SLICES["expiry day"](on_expiry) == "expiry day"
    assert OPTION_SLICES["move before"](on_expiry) is None  # not recorded: left out
    assert OPTION_SLICES["part of day"](on_expiry) == "09:15-11:00"
    late = Scored(replace(SIGNAL, ts=ist_ms(DAY, 21, 5)), row.outcome, LONG, 0, 0, {})
    assert FUTURE_SLICES["session"](late) == "20-24 US, late"


def test_a_futures_signal_is_sliced_by_its_session_and_the_votes_on_its_side() -> None:
    s = replace(
        SIGNAL,
        direction="SELL_FUT",
        ts=ist_ms(DAY, 19, 30),
        bias=-0.72,
        groups={"trend": -0.9, "macro": -0.5, "flow": 0.2, "options": 0.0},
        factors={"world_metal": -0.6, "peer_metal": 0.3},
    )
    facts = {"volume_ratio": 2.5, "range_pct": 0.35, "pre_move_pct": 0.12}
    row = Scored(s, Outcome("stop", 0, 0, 0, 0), SHORT, 0.0, 0.0, facts)
    got = {name: by(row) for name, by in FUTURE_SLICES.items()}
    assert got == {
        "bias": "0.70-0.80",
        "direction": "SELL_FUT",
        "session": "18-20 US",
        "hour": "19",
        "world price": "with",
        "other metal": "against",
        "rupee": "none",
        "flow": "against",
        "open interest": "none",
        "options": "none",
        "groups": "mixed",
        "volume": "2.00+",
        "range %": "0.30-0.50",
        "move before %": "0.10-0.25",
    }


# -- a run ----------------------------------------------------------------------------


def _candle(
    conn: sqlite3.Connection, key: str, minute: int, hlc: tuple[float, float, float]
) -> None:
    h, low, c = hlc
    conn.execute(
        "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v) VALUES (?, ?, ?, ?, ?, ?, 10)",
        (key, T0 + minute * M, c, h, low, c),
    )


def test_an_options_run_takes_the_apps_outcome_and_reads_what_it_turned_on(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "a.sqlite")
    _add_signal(conn, "hit")  # a call at 100, target 120, stop 90, delta 0.5, fired at T0
    _add_signal(conn, "no_outcome")
    _add_signal(conn, "expired", expiry="2026-12-07")  # the day before's series, at the open
    _add_outcome(conn, "expired", "neither")
    _add_outcome(conn, "hit", "target", spot_best_move=45.0)
    for minute, ce in ((-1, 100.0), (4, 101.0), (14, 103.0), (29, 121.0)):
        _add_chain(conn, minute, ce, 80.0)
    for minute, spot in ((-1, 25_000.0), (14, 25_010.0), (29, 25_050.0)):
        _candle(conn, "SPOT", minute, (spot, spot, spot))
    for minute in range(-31, -1):  # the index future: ten lots a minute, then thirty
        _candle(conn, "NSE_FO|9", minute, (25_010.0, 25_000.0, 25_005.0))
    conn.execute(
        "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v)"
        " VALUES ('NSE_FO|9', ?, 1, 1, 1, 1, 30)",
        (T0 - M,),
    )

    rows, missed = option_rows(conn, "NIFTY", "SPOT", Rules(cost=60.0), NSE_SESSION)

    assert missed == 2
    (row,) = rows
    assert (row.outcome.result, row.net) == ("target", 20.0 * 75 - 60.0)
    facts = row.facts
    assert (facts["move_5"], facts["move_15"], facts["move_30"]) == (1.0, 3.0, 21.0)
    assert (facts["spot_move_15"], facts["spot_move_30"]) == (10.0, 50.0)
    assert (facts["needs"], facts["allows"]) == (40.0, 20.0)  # 20 and 10 rupees at delta 0.5
    assert facts["reached"] == 1.0  # the index's best 45 points were enough for 40
    # 15 minutes on: +3% of premium, of which 10 points at delta 0.5 explain 5%
    assert facts["decay_15"] == pytest.approx(-2.0)
    assert facts["iv"] == pytest.approx(12.0)
    assert facts["iv_change_15"] == pytest.approx(0.0)
    assert "delta_assumed" not in facts
    assert facts["volume_ratio"] == pytest.approx(3.0)  # its minute against the half hour before


def test_an_options_run_with_other_levels_walks_the_options_minute_closes(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "a.sqlite")
    _add_signal(conn, "a", delta_used=None)
    _add_outcome(conn, "a", "stop")  # as the app saw it, on its own levels
    for minute, ce in ((0, 101.0), (5, 106.0), (20, 94.0), (40, 80.0)):
        _add_chain(conn, minute, ce, 80.0)

    wide, _ = option_rows(conn, "NIFTY", "SPOT", Rules(stop_pct=5.0, reward_risk=1.0), NSE_SESSION)
    assert (wide[0].levels, wide[0].outcome.result) == (Levels(105.0, 95.0), "target")
    assert wide[0].facts["delta_assumed"] == 1.0  # none recorded: taken as at the money
    assert wide[0].facts["needs"] == pytest.approx(10.0)
    # ten minutes only: the close at 106 comes inside them, the fall to 94 after
    short, _ = option_rows(conn, "NIFTY", "SPOT", Rules(horizon=10, stop_pct=10.0), NSE_SESSION)
    assert short[0].outcome == Outcome("neither", 106.0, T0 + 6 * M, 106.0, 100.0)
    # as fired but for an hour: the stop at 90 is reached by the close at 80
    long, _ = option_rows(conn, "NIFTY", "SPOT", Rules(horizon=60), NSE_SESSION)
    assert long[0].outcome.result == "stop"


def test_a_futures_run_walks_each_signal_to_its_sessions_close(tmp_path: Path) -> None:
    conn = connect(tmp_path / "a.sqlite")
    fut = {"idx": "GOLD", "instrument_key": "FUT", "lot_size": 100, "entry_price": 1000.0}
    _add_signal(conn, "long", direction="BUY_FUT", target_price=1020.0, stop_price=990.0, **fut)
    _add_signal(
        conn,
        "short",
        direction="SELL_FUT",
        ts_fired=T0 + 60 * M,
        minute_ts=T0 + 59 * M,
        target_price=980.0,
        stop_price=1010.0,
        **fut,
    )
    _add_signal(conn, "late", direction="BUY_FUT", ts_fired=ist_ms(DAY, 23, 54, 30), **fut)
    for minute, hlc in (
        (0, (1004.0, 999.0, 1003.0)),
        (14, (1006.0, 1002.0, 1005.0)),
        (30, (1021.0, 1004.0, 1015.0)),  # the long's target
        (60, (1012.0, 1009.0, 1011.0)),  # the short's stop, in its first minute
        (75, (1012.0, 1009.0, 1005.0)),
    ):
        _candle(conn, "FUT", minute, hlc)

    rows, missed = future_rows(conn, "GOLD", Rules(cost=100.0), MCX_SESSION)

    assert missed == 1  # no candle between the late one and the close
    long, short = rows
    assert (long.outcome.result, long.outcome.exit_ts, long.net) == ("target", T0 + 31 * M, 1900.0)
    assert long.facts["move_15"] == pytest.approx(0.5)
    assert long.facts["move_close"] == pytest.approx(0.5)  # the day's last close, 1005
    assert (short.outcome.result, short.net, short.r) == ("stop", -1100.0, -1.1)
    # the days asked for, both included: the late one is counted with its own day alone
    for first, last, want in ((DAY, DAY, (2, 1)), (NEXT, None, (0, 0)), (None, DAY, (2, 1))):
        some, lost = future_rows(conn, "GOLD", Rules(), MCX_SESSION, first=first, last=last)
        assert (len(some), lost) == want
    # half an hour only: the long has not reached its target and is closed at 1005
    brief, _ = future_rows(conn, "GOLD", Rules(horizon=30), MCX_SESSION)
    assert brief[0].outcome == Outcome("neither", 1005.0, T0 + 15 * M, 1006.0, 999.0)
    assert [r.signal.id for r in one_at_a_time(rows)] == ["long", "short"]


def test_a_spread_is_a_facts_mean_median_and_share_above_zero() -> None:
    rows = [_row(0.0, move=-1.0), _row(0.0, move=2.0), _row(0.0, move=5.0), _row(0.0)]
    got = spread(rows, "move")
    assert got is not None
    assert (got.signals, got.mean, got.median) == (3, 2.0, 2.0)
    assert got.positive == pytest.approx(66.67, abs=0.01)
    assert spread(rows, "other") is None
