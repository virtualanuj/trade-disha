"""Replay recorded days and print how their signals turned out.

    uv run python -m tradedisha.nse.tools.score --days 2026-11-12 2026-11-13
    uv run python -m tradedisha.nse.tools.score --params /path/to/trial-params.toml

Each day's ticks are copied into a scratch database and replayed as fast as possible
through the same pipeline the app runs, with the given NIFTY parameter file (the format of
`config/nse/params.toml`, its default; the shared section is `config/core/params.toml`).
The recorded database is opened read-only and never written to, so trying a parameter
change costs nothing. Run it twice, with the current file and a trial one, to compare. The
days' instrument files are read from beside it (`nse:tools/instrument_files.py`).
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import astuple, fields
from datetime import date, datetime
from itertools import islice
from pathlib import Path

from tradedisha.core.appsettings import as_app, load_settings
from tradedisha.core.clock import IST, DrivenClock, MarketClock
from tradedisha.core.config import settings_as
from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.events import EventBus
from tradedisha.core.market.days import NSE, MarketDays
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.modules import app_modules, parameter_service, seed_file, select_app
from tradedisha.core.store.db import connect, read_only, tables, transaction
from tradedisha.core.store.ticks import COLS, TickStore, day_bounds_ms, stored_rows
from tradedisha.nse.config import NseSettings
from tradedisha.nse.engine.outcomes import Outcome, ScoreRow, scorecard
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.tools.instrument_files import instrument_files

COPY_BATCH = 20_000
HEADINGS = (
    "rule",
    "scope",
    "signals",
    "scored",
    "target%",
    "stop%",
    "neither%",
    "best%",
    "worst%",
    "late",
)


def recorded_days(db_path: Path) -> list[date]:
    """IST dates with ticks in the recorded database, oldest first."""
    src = read_only(db_path)
    try:
        return sorted(TickStore(src).recorded_days())  # the days in day files too
    finally:
        src.close()


def copy_day(src_path: Path, dst_path: Path, day: date) -> int:
    """Copy one day's ticks into a fresh database; returns how many."""
    src = read_only(src_path)
    dst = connect(dst_path)
    try:
        # A database recorded before newer columns existed simply lacks them.
        have = {r[1] for r in src.execute("PRAGMA table_info(ticks)")}
        cols = [c for c in COLS if c in have]
        start, end = day_bounds_ms(day)
        rows = stored_rows(src, "ticks", cols, start, end)  # from its day file, if moved
        insert = f"INSERT INTO ticks ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        copied = 0
        while batch := list(islice(rows, COPY_BATCH)):
            with dst:
                dst.executemany(insert, batch)
            copied += len(batch)
        copy_gift(src, dst, day)
        copy_institutions(src, dst, day)
        MarketDays(dst).save(MarketDays(src).read(), 0)
        return copied
    finally:
        src.close()
        dst.close()


def copy_gift(src: sqlite3.Connection, dst: sqlite3.Connection, day: date) -> None:
    """The day's GIFT Nifty reading, so NIFTY's gap vote replays (older days have none)."""
    if "gift_nifty" not in tables(src):
        return
    cols = "day, ref_ts, ref_close, preopen_ts, preopen_price, fetched_at"
    rows = src.execute(
        f"SELECT {cols} FROM gift_nifty WHERE day = ?", (day.isoformat(),)
    ).fetchall()
    with dst:
        dst.executemany(f"INSERT INTO gift_nifty ({cols}) VALUES (?, ?, ?, ?, ?, ?)", rows)


def copy_past_chains(
    src: sqlite3.Connection, dst: sqlite3.Connection, day: date, index: str = "NIFTY"
) -> None:
    """What the page shows of the expiries before `day` (spec §17.4, §17.5): the chain's minutes,
    the closing chains fetched and the weeks' charts. Only a trial run needs them (`make try`):
    no engine reads them."""
    before, _ = day_bounds_ms(day)
    contracts = "SELECT id FROM option_contracts WHERE idx = ? AND expiry < ?"
    wanted: dict[str, tuple[str, tuple[object, ...]]] = {
        "chain_minutes": ("idx = ? AND minute_ts < ?", (index, before)),
        "expiry_closes": ("idx = ? AND expiry < ?", (index, day.isoformat())),
        "option_charts": ("idx = ? AND expiry < ?", (index, day.isoformat())),
        "option_contracts": ("idx = ? AND expiry < ?", (index, day.isoformat())),
        "option_candles": (f"contract_id IN ({contracts})", (index, day.isoformat())),
    }
    there = tables(src)
    for table, (where, args) in wanted.items():
        if table not in there:  # recorded by a build from before it
            continue
        rows = src.execute(f"SELECT * FROM {table} WHERE {where}", args)
        cols = [c[0] for c in rows.description]
        insert = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        with transaction(dst):
            dst.executemany(insert, rows)


def copy_institutions(src: sqlite3.Connection, dst: sqlite3.Connection, day: date) -> None:
    """The FII and DII figures of the days before `day`, so their votes replay: the DIIs' are
    read against their average (older days have none)."""
    if "institution_days" not in tables(src):
        return
    cols = "day, investor, segment, bought, sold, long, short, fetched_at"
    rows = src.execute(
        f"SELECT {cols} FROM institution_days WHERE day < ?", (day.isoformat(),)
    ).fetchall()
    with dst:
        dst.executemany(
            f"INSERT INTO institution_days ({cols}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
        )


async def replay_day(
    settings: NseSettings,
    day: date,
    *,
    params_path: Path | None = None,
    prepare: Callable[[Session], None] | None = None,
) -> tuple[list[Signal], dict[str, Outcome]]:
    """Run one copied day through the NSE app's pipeline and collect its scored signals.
    `params_path` is a NIFTY parameter file to seed from (else the home folder's); a
    version already in the database wins. `prepare` is shown the session before it
    starts (the research adds a listener)."""
    app = as_app(settings, "nse")
    driven = DrivenClock(datetime.combine(day, settings.pre_open_start, tzinfo=IST))
    conn = connect(settings.db_path)
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        calendar=MarketDays(conn).source(NSE, settings.holidays_file),
        source=driven,
    )
    modules = app_modules(select_app("nse"))
    seeds = {"nse": params_path} if params_path is not None else None
    params = parameter_service(conn, settings, modules, seeds=seeds)
    params.load()  # a scratch database: seeded from the files, unless it holds a version
    session = Session(
        app,
        conn,
        clock,
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        driven_clock=driven,
        modules=modules,
    )
    session.config_version = lambda: params.current.version
    if prepare is not None:
        prepare(session)
    try:
        await session.start()
        await session.feed_ended.wait()
        nse = NseMarket.of(session)
        assert nse is not None
        assert nse.signals is not None
        assert nse.outcomes is not None
        start, end = day_bounds_ms(day)
        nse.outcomes.tick(end)  # nothing more will come: close every open horizon
        signals = nse.signals.store.read(start, end)
        return signals, nse.outcomes.store.for_signals(signals)
    finally:
        await session.stop()
        conn.close()


async def score_days(
    days: Sequence[date],
    *,
    db_path: Path,
    files: Sequence[InstrumentSource],
    params_path: Path,
    base: NseSettings | None = None,
) -> list[ScoreRow]:
    """Replay each day in its own scratch database and score them all together. The day's
    instrument file, of the first of `files` that has it, is copied beside that database."""
    signals: list[Signal] = []
    outcomes: dict[str, Outcome] = {}
    base = base or settings_as(load_settings(), NseSettings)
    for day in days:
        with tempfile.TemporaryDirectory(prefix="tradedisha-score-") as scratch:
            scratch_db = Path(scratch) / "day.sqlite"
            copy_day(db_path, scratch_db, day)
            any(src.copy_day(day, day, Path(scratch)) for src in files)  # the first is enough
            settings = base.model_copy(
                update={
                    "db_path": scratch_db,
                    "data_dir": Path(scratch),
                    "feed_provider": "replay",
                    "replay_date": day.isoformat(),
                    "replay_speed": 0.0,
                    "replay_drop": [],
                    "enforce_signal_hours": True,
                }
            )
            day_signals, day_outcomes = await replay_day(settings, day, params_path=params_path)
        signals += day_signals
        outcomes |= day_outcomes
    return scorecard(signals, outcomes)


def format_rows(rows: Sequence[ScoreRow]) -> str:
    """The scorecard as a text table: shadow rules marked, None as "-", numbers right-aligned."""
    if not rows:
        return "no signals"
    table: list[tuple[str, ...]] = [HEADINGS]
    for r in rows:
        rule = f"{r.rule} (shadow)" if r.shadow else r.rule
        cells = astuple(r)[2:]
        table.append((rule, *("-" if v is None else str(v) for v in cells)))
    widths = [max(len(line[i]) for line in table) for i in range(len(HEADINGS))]
    return "\n".join(
        "  ".join(
            cell.ljust(w) if i < 2 else cell.rjust(w)
            for i, (cell, w) in enumerate(zip(line, widths, strict=True))
        )
        for line in table
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Score `--days` (default every recorded day) under `--params` and print the table."""
    base = load_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--days", nargs="*", type=date.fromisoformat, help="default: all recorded")
    parser.add_argument("--db", type=Path, default=base.db_path, help="recorded database")
    parser.add_argument(
        "--params",
        type=Path,
        default=seed_file(base.home, "nse"),
        help="NIFTY parameter file (as config/nse/params.toml)",
    )
    args = parser.parse_args(argv)
    days = args.days or recorded_days(args.db)
    if not days:
        raise SystemExit(f"no recorded ticks in {args.db}")
    settings = settings_as(base, NseSettings)
    rows = asyncio.run(
        score_days(
            days,
            db_path=args.db,
            files=instrument_files(settings, args.db),
            params_path=args.params,
            base=settings,
        )
    )
    span = f"{days[0].isoformat()} to {days[-1].isoformat()}"
    sys.stdout.write(f"{len(days)} day(s), {span}, parameters {args.params}\n")
    sys.stdout.write(format_rows(rows) + "\n")


assert len(HEADINGS) == len(fields(ScoreRow)) - 1  # rule and shadow share a column

if __name__ == "__main__":
    main()
