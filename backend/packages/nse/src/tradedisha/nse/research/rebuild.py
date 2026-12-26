"""Each pulled day played through the app's real pipeline.

The day's candles become ticks (`candle_ticks`) in a database of the day's own, with the
recorded day's GIFT Nifty reading, the FII and DII figures and the parameters in force in
the app (its highest version, unless a parameter file is given), and are replayed exactly as
`tools/score.py` replays a recorded day. The bias of every minute (each factor's score in its
breakdown), the signals and their outcomes are left in `rebuilt/<day>.sqlite`.

What a rebuild cannot have: the rupee, crude and gold votes (no currency or MCX replay) and
order flow (no quotes), so the flow trigger never fires; and the path inside a minute is a
guess.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.modules import installed_modules, param_sections
from tradedisha.core.parameters.service import is_flat
from tradedisha.core.store.db import connect, transaction
from tradedisha.nse.config import NseSettings
from tradedisha.nse.engine.signals import expiry_close_ms
from tradedisha.nse.parameters import NseParams
from tradedisha.nse.research.candle_ticks import OptionLeg, key_ticks, merge_keys
from tradedisha.nse.research.challenger import CHALLENGER_SQL, Challenger, ChallengerHook
from tradedisha.nse.research.history import HistoryStore
from tradedisha.nse.research.pull import SPOT_KEY, VIX_KEY, DayPlan
from tradedisha.nse.tools.score import copy_gift, copy_institutions, replay_day

TICK_COLS = ("key", "ts", "ltp", "volume", "oi", "iv", "delta")
VERSION_COLS = "version, tag, created_ts, source, params_json"


@dataclass(frozen=True)
class Rebuilt:
    """One past day replayed through the pipeline: its database and what came out."""

    day: date
    path: Path  # the day's database
    ticks: int
    minutes: int  # bias minutes stored
    signals: int  # the app's rule
    challenger_signals: int = 0


def _session(candles: list[HistCandle], settings: NseSettings, day: date) -> list[HistCandle]:
    start = ist_to_ms(datetime.combine(day, settings.market_open, tzinfo=IST))
    end = ist_to_ms(datetime.combine(day, settings.market_close, tzinfo=IST))
    return [c for c in candles if start <= c.minute_ts < end]


def day_ticks(store: HistoryStore, plan: DayPlan, settings: NseSettings) -> list[Tick]:
    """The day's spot, VIX, future and options as one time-ordered tick stream, inside
    the session only (Upstox has index candles after the close since 07/12)."""
    day = plan.day

    def candles(key: str) -> list[HistCandle]:
        return _session(store.day_candles(key, day), settings, day)

    fut = candles(plan.future.instrument_key)
    closes = {c.minute_ts: c.c for c in fut}
    expiry = expiry_close_ms(plan.options_expiry.isoformat(), settings.market_close)
    by_key = {
        SPOT_KEY: key_ticks(candles(SPOT_KEY), traded=False),
        VIX_KEY: key_ticks(candles(VIX_KEY), traded=False),
        plan.future.instrument_key: key_ticks(fut, traded=True),
    }
    for o in plan.options:
        assert o.strike is not None
        leg = OptionLeg(o.strike, o.instrument_type == "CE", expiry)
        by_key[o.instrument_key] = key_ticks(
            candles(o.instrument_key), traded=True, leg=leg, future=closes
        )
    return merge_keys(by_key, last=SPOT_KEY)


def _write_ticks(conn: sqlite3.Connection, ticks: list[Tick]) -> None:
    insert = f"INSERT INTO ticks ({', '.join(TICK_COLS)}) VALUES ({', '.join('?' * 7)})"
    with transaction(conn):
        conn.executemany(insert, ([getattr(t, c) for c in TICK_COLS] for t in ticks))


def by_section(raw: object) -> dict[str, Any]:
    """A stored version's values by section: one saved before the split per market (a flat
    set) converted by every installed module's section."""
    if not isinstance(raw, dict):
        return {}
    if not is_flat(raw):
        return dict(raw)
    return {s.name: s.from_flat(raw) for s in param_sections(installed_modules().values())}


def with_overrides(params_json: str, overrides: Mapping[str, float | str]) -> str:
    """`params_json` (by section) with each of NIFTY's `group.name` set: a trial change on
    the app's parameters. A name the parameters do not have is refused, so a typo is never
    silently ignored; one added since the version was saved is taken."""
    params = by_section(json.loads(params_json))
    nse = params.setdefault("nse", {})
    for path, value in overrides.items():
        group, _, name = path.partition(".")
        field = NseParams.model_fields.get(group)
        if field is None or name not in getattr(field.annotation, "model_fields", {}):
            raise ValueError(f"no parameter {path}")
        nse.setdefault(group, {})[name] = value
    return json.dumps(params)


def _copy_from_app(
    live_db: Path,
    dst: sqlite3.Connection,
    day: date,
    *,
    params: bool,
    overrides: Mapping[str, float | str],
) -> None:
    """The day's GIFT Nifty, the FII and DII figures and, with `params`, the app's highest
    parameter version with `overrides` applied (its `reverted_from` left out: the version it
    names is not copied)."""
    src = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
    try:
        copy_gift(src, dst, day)
        copy_institutions(src, dst, day)
        if params:
            row = src.execute(
                f"SELECT {VERSION_COLS} FROM config_versions ORDER BY version DESC LIMIT 1"
            ).fetchone()
            if row is None:
                raise SystemExit(f"{live_db} has no parameter version")
            version, tag, created, source, params_json = row
            params_json = with_overrides(params_json, overrides)
            with dst:
                dst.execute(
                    f"INSERT INTO config_versions ({VERSION_COLS}) VALUES (?,?,?,?,?)",
                    (version, tag, created, source, params_json),
                )
    finally:
        src.close()


async def rebuild_day(
    store: HistoryStore,
    plan: DayPlan,
    *,
    out_dir: Path,
    base: NseSettings,
    live_db: Path | None,
    params_path: Path | None,
    challenger: Challenger | None = None,
    overrides: Mapping[str, float | str] | None = None,
) -> Rebuilt:
    """Replay one pulled day into `out_dir/rebuilt/<day>.sqlite` (made afresh). Parameters
    come from `params_path` if given, else from `live_db`'s highest version. With a
    `challenger`, its signal engine runs beside the app's (see `challenger`);
    `overrides` (`section.name` -> value) change the app's parameters for a trial."""
    if params_path is None and live_db is None:
        raise ValueError("a rebuild needs a parameter file or the app's database")
    path = out_dir / "rebuilt" / f"{plan.day.isoformat()}.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob(f"{path.name}*"):  # the database and its WAL files
        old.unlink()
    ticks = day_ticks(store, plan, base)
    conn = connect(path)
    try:
        _write_ticks(conn, ticks)
        if live_db is not None:
            _copy_from_app(
                live_db, conn, plan.day, params=params_path is None, overrides=overrides or {}
            )
    finally:
        conn.close()
    settings = base.model_copy(
        update={
            "db_path": path,
            "data_dir": plan.data_dir,
            "feed_provider": "replay",
            "replay_date": plan.day.isoformat(),
            "replay_speed": 0.0,
            "replay_drop": [],
            "replay_bullion": False,
            "enforce_signal_hours": True,
        }
    )

    def prepare(session: Session) -> None:
        if challenger is not None:
            session.bias_listeners.append(ChallengerHook(session, challenger))

    await replay_day(settings, plan.day, params_path=params_path, prepare=prepare)
    conn = connect(path)
    try:
        minutes = conn.execute("SELECT COUNT(*) FROM bias_minutes").fetchone()[0]
        app = conn.execute("SELECT COUNT(*) FROM signals WHERE shadow = 0").fetchone()[0]
        mine = conn.execute(f"SELECT COUNT(*) FROM signals WHERE {CHALLENGER_SQL}").fetchone()[0]
    finally:
        conn.close()
    return Rebuilt(plan.day, path, len(ticks), minutes, app, mine)
