"""A pulled day played through the real pipeline, as the app would have run it."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.indicators.greeks import black76_price, years_between_ms
from tradedisha.core.store.db import connect
from tradedisha.nse.config import NseSettings
from tradedisha.nse.research.challenger import Challenger
from tradedisha.nse.research.history import HistoryStore
from tradedisha.nse.research.pull import SPOT_KEY, VIX_KEY, DayPlan, plan_for
from tradedisha.nse.research.rebuild import day_ticks, rebuild_day, with_overrides
from tradedisha.nse.tools.research import rebuilt_days
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.upstox.instruments.master import UpstoxInstruments

DAY = date(2026, 11, 16)
MINUTES = 40
REPO_PARAMS = REPO_ROOT / "config" / "nse" / "params.toml"
BASE = NseSettings(_env_file=None, indices=["NIFTY"], strike_window=2)


def _pulled(tmp_path: Path) -> tuple[HistoryStore, DayPlan]:
    """A rising morning: spot 25,000 + 2 a minute, the future 50 above, options at 12% IV,
    and a few minutes after the close that the rebuild must leave out."""
    write_nse_master(tmp_path / "data", DAY)
    store = HistoryStore(sqlite3.connect(tmp_path / "research.sqlite"))
    rows: list[HistCandle] = []
    start = ist_ms(DAY, 9, 15)
    for i in range(MINUTES):
        t = start + i * 60_000
        spot = 25_000.0 + 2 * i
        rows.append(HistCandle(SPOT_KEY, t, spot - 1, spot + 3, spot - 3, spot, 0, None))
        rows.append(HistCandle(VIX_KEY, t, 12.0, 12.1, 11.9, 12.0, 0, None))
        rows.append(
            HistCandle(
                "NSE_FO|40001", t, spot + 49, spot + 53, spot + 47, spot + 50, 900, 10_000 + i
            )
        )
    late = ist_ms(DAY, 15, 35)
    rows.append(HistCandle(SPOT_KEY, late, 1.0, 1.0, 1.0, 1.0, 0, None))
    store.add(SPOT_KEY, DAY, DAY, [r for r in rows if r.key == SPOT_KEY])
    store.add(VIX_KEY, DAY, DAY, [r for r in rows if r.key == VIX_KEY])
    store.add("NSE_FO|40001", DAY, DAY, [r for r in rows if r.key == "NSE_FO|40001"])
    plan = plan_for(
        store, DAY, instruments=UpstoxInstruments(tmp_path / "data"), out_dir=tmp_path / "out"
    )
    assert isinstance(plan, DayPlan)
    expiry = ist_ms(date(2026, 11, 17), 15, 30)
    for o in plan.options:
        assert o.strike is not None
        prices = []
        for i in range(MINUTES):
            t = start + i * 60_000
            fut = 25_050.0 + 2 * i
            px = black76_price(
                fut, o.strike, years_between_ms(t, expiry), 12.0, call=o.instrument_type == "CE"
            )
            px = max(round(px, 1), 0.05)
            prices.append(HistCandle(o.instrument_key, t, px, px, px, px, 75, 500 + i))
        store.add(o.instrument_key, DAY, DAY, prices)
    return store, plan


def test_the_day_becomes_ticks_inside_the_session_only(tmp_path: Path) -> None:
    store, plan = _pulled(tmp_path)

    ticks = day_ticks(store, plan, BASE)

    spot = [t for t in ticks if t.key == SPOT_KEY]
    assert len(spot) == 4 * MINUTES  # the 15:35 candle is left out
    assert [t.ts for t in ticks] == sorted(t.ts for t in ticks)
    atm = [t for t in ticks if t.key in {o.instrument_key for o in plan.options}]
    assert atm
    assert any(t.iv is not None and 0.10 < t.iv < 0.14 for t in atm)  # IV as a fraction


async def test_a_rebuilt_day_has_a_bias_every_minute(tmp_path: Path) -> None:
    store, plan = _pulled(tmp_path)

    out = await rebuild_day(
        store, plan, out_dir=tmp_path / "out", base=BASE, live_db=None, params_path=REPO_PARAMS
    )

    assert out.ticks > 4 * MINUTES
    # every minute but the last, which only a later spot tick would close
    assert out.minutes >= MINUTES - 1
    conn = connect(out.path)
    minutes = conn.execute("SELECT COUNT(*) FROM bias_minutes WHERE idx = 'NIFTY'").fetchone()[0]
    assert minutes == out.minutes
    assert conn.execute("SELECT COUNT(*) FROM candles_1m WHERE key = ?", (SPOT_KEY,)).fetchone()[0]


async def test_a_day_rebuilt_again_is_made_afresh_and_listed_once(tmp_path: Path) -> None:
    """A rebuilt day is a database of two files (spec §9.1): both go before it is made again,
    and the day is one in the list."""
    store, plan = _pulled(tmp_path)
    settings = BASE.model_copy(update={"data_dir": tmp_path})
    out_dir = tmp_path / "research"
    for _ in range(2):
        out = await rebuild_day(
            store, plan, out_dir=out_dir, base=BASE, live_db=None, params_path=REPO_PARAMS
        )

    conn = connect(out.path)
    assert conn.execute("SELECT COUNT(*) FROM ticks").fetchone()[0] == out.ticks
    conn.close()
    assert rebuilt_days(settings) == [(DAY, out.path)]


async def test_a_rebuild_takes_the_apps_parameters_in_force(tmp_path: Path) -> None:
    store, plan = _pulled(tmp_path)
    live = tmp_path / "live.sqlite"
    seeded = await rebuild_day(
        store, plan, out_dir=tmp_path / "seed", base=BASE, live_db=None, params_path=REPO_PARAMS
    )
    params_json = (
        connect(seeded.path).execute("SELECT params_json FROM config_versions").fetchone()[0]
    )
    conn = connect(live)
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (7, 'tuned', 0, 'edit', ?)",
        (params_json,),
    )
    conn.close()

    out = await rebuild_day(
        store, plan, out_dir=tmp_path / "out", base=BASE, live_db=live, params_path=None
    )

    got = connect(out.path).execute("SELECT MAX(version), tag FROM config_versions").fetchone()
    assert tuple(got) == (7, "tuned")

    trial = await rebuild_day(
        store,
        plan,
        out_dir=tmp_path / "trial",
        base=BASE,
        live_db=live,
        params_path=None,
        overrides={"bias.entry_threshold": 0.65},
    )
    raw = connect(trial.path).execute("SELECT params_json FROM config_versions").fetchone()[0]
    assert json.loads(raw)["nse"]["bias"]["entry_threshold"] == 0.65


def test_a_trial_change_must_name_a_parameter() -> None:
    raw = json.dumps({"core": {}, "nse": {"bias": {"entry_threshold": 0.5}}, "bullion": {}})
    assert json.loads(with_overrides(raw, {"bias.entry_threshold": 0.6})) == {
        "core": {},
        "nse": {"bias": {"entry_threshold": 0.6}},
        "bullion": {},
    }
    with pytest.raises(ValueError, match=r"no parameter bias\.entry_treshold"):
        with_overrides(raw, {"bias.entry_treshold": 0.6})
    # a parameter newer than the stored version is one all the same
    newer = json.loads(with_overrides(raw, {"signal.max_decay_pct": 2.0}))
    assert newer["nse"]["signal"] == {"max_decay_pct": 2.0}
    # a version saved before the sections is read by section first
    flat = json.dumps({"bias": {"entry_threshold": 0.5}, "bank": {"opening_balance": 1.0}})
    split = json.loads(with_overrides(flat, {"bias.entry_threshold": 0.6}))
    assert split["nse"]["bias"] == {"entry_threshold": 0.6}
    assert split["trade"] == {"bank": {"opening_balance": 1.0}}


async def test_a_challenger_fires_its_own_shadow_signals_beside_the_apps(tmp_path: Path) -> None:
    """The rising morning's EMA cross is bullish all along: weighted alone with a low bar,
    the challenger buys calls, as a shadow the app never offers."""
    store, plan = _pulled(tmp_path)
    plain = await rebuild_day(
        store, plan, out_dir=tmp_path / "plain", base=BASE, live_db=None, params_path=REPO_PARAMS
    )
    c = Challenger({"ema_cross": 1.0}, entry_threshold=0.05, neutral_band=0.02)

    out = await rebuild_day(
        store,
        plan,
        out_dir=tmp_path / "out",
        base=BASE,
        live_db=None,
        params_path=REPO_PARAMS,
        challenger=c,
    )

    conn = connect(out.path)
    rows = conn.execute(
        "SELECT direction, entry_mode FROM signals WHERE shadow = 1 AND entry_mode = 'minute_close'"
    ).fetchall()
    assert rows
    assert {r[0] for r in rows} == {"BUY_CE"}
    scored = conn.execute(
        "SELECT COUNT(*) FROM signal_outcomes o JOIN signals s ON s.id = o.signal_id"
        " WHERE s.shadow = 1"
    ).fetchone()[0]
    assert scored == len(rows)
    assert out.challenger_signals == len(rows)
    assert out.signals == plain.signals  # the app's own rule is untouched
