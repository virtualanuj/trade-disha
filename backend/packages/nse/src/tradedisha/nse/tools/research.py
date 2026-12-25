"""The bias research: pull NIFTY's history from Upstox, rebuild each day's bias
through the real pipeline, and measure how well each factor predicts.

    uv run python -m tradedisha.nse.tools.research pull --from 2026-11-16 --to 2026-12-16
    uv run python -m tradedisha.nse.tools.research rebuild
    uv run python -m tradedisha.nse.tools.research factors            # the rebuilt month
    uv run python -m tradedisha.nse.tools.research factors --live --index GOLD
    uv run python -m tradedisha.nse.tools.research fit --train-until 2026-12-05
    uv run python -m tradedisha.nse.tools.research rebuild \\
        --challenger ../data/research/challenger.json
    uv run python -m tradedisha.nse.tools.research score --split 2026-12-05

Everything is written under `data/research/`. The recorded database is only read: the
pull takes the app's current Upstox login from it, and never prints or logs the token.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from tradedisha.core.appsettings import load_settings
from tradedisha.core.clock import ms_to_ist
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import ConnectorDeclaration, installed_connectors
from tradedisha.core.connections.sources import InstrumentSource, LoginNeededError
from tradedisha.core.market.days import NSE, MarketDays
from tradedisha.core.modules import AppModule, installed_modules
from tradedisha.nse.config import NseSettings
from tradedisha.nse.research.challenger import Challenger
from tradedisha.nse.research.history import HistoryStore, trading_days
from tradedisha.nse.research.pull import SPOT_KEY, plan_for, pull
from tradedisha.nse.research.rebuild import rebuild_day
from tradedisha.nse.research.scoring import ModelScore, Trade, read_trades, score
from tradedisha.nse.research.stats import (
    HORIZONS,
    MCX_SESSION,
    NSE_SESSION,
    IcRow,
    Minute,
    Move,
    combine,
    fit,
    ic_table,
    matched_threshold,
    moves_by_source,
    moves_from,
    read_closes,
    read_minutes,
    source_symbol,
)


def research_dir(settings: NseSettings) -> Path:
    return settings.data_dir / "research"


@contextmanager
def read_only(path: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def _connector(settings: NseSettings) -> ConnectorDeclaration:
    """The exchange connector's offline sources (its history and its kept files)."""
    decl = installed_connectors().get(settings.exchange_feed)
    if decl is None or decl.history is None or decl.instruments is None:
        raise SystemExit(f"no connector {settings.exchange_feed!r} with history installed")
    return decl


def instrument_files(settings: NseSettings) -> InstrumentSource:
    make = _connector(settings).instruments
    assert make is not None
    return make(settings.data_dir)


def rebuilt_days(settings: NseSettings) -> list[tuple[date, Path]]:
    folder = research_dir(settings) / "rebuilt"
    return sorted((date.fromisoformat(p.stem), p) for p in folder.glob("*.sqlite"))


# -- pull and rebuild -----------------------------------------------------------------


def _pull(args: argparse.Namespace, settings: NseSettings) -> None:
    """`pull`: fetch past days' candles from the broker into the research store."""
    out = research_dir(settings)
    out.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)) as db:
        calendar = MarketDays(db).source(NSE, settings.holidays_file)()
    days = trading_days(args.frm, args.to, calendar.holidays)
    history = _connector(settings).history
    assert history is not None
    client = history(args.db, args.per_second)
    store = HistoryStore(sqlite3.connect(out / "research.sqlite"))
    try:
        reports = pull(
            client,
            store,
            days,
            instruments=instrument_files(settings),
            out_dir=out,
            today=date.today(),
        )
    except LoginNeededError as e:
        raise SystemExit(str(e)) from None
    sys.stdout.write(f"{len(days)} trading day(s), {client.requests} request(s)\n")
    sys.stdout.write("day         spot  future  options\n")
    for r in reports:
        sys.stdout.write(
            f"{r.day}  {r.spot:5}  {r.future:6}  {r.options:3}/{r.options_planned:<3} {r.note}\n"
        )


def load_challenger(path: Path) -> Challenger:
    raw = json.loads(path.read_text())
    return Challenger(raw["weights"], raw["entry_threshold"], raw["neutral_band"])


def parse_overrides(items: Sequence[str]) -> dict[str, float | str]:
    """`section.name=value` pairs; a value that reads as a number is one."""
    out: dict[str, float | str] = {}
    for item in items:
        path, sep, raw = item.partition("=")
        if not sep:
            raise SystemExit(f"--set wants SECTION.NAME=VALUE, not {item!r}")
        try:
            out[path] = float(raw)
        except ValueError:
            out[path] = raw
    return out


def _rebuild(args: argparse.Namespace, settings: NseSettings) -> None:
    """`rebuild`: replay the pulled days, with a challenger's weights beside the app's if given."""
    out = research_dir(settings)
    store = HistoryStore(sqlite3.connect(out / "research.sqlite"))
    challenger = load_challenger(args.challenger) if args.challenger else None
    days = args.days or store.days(SPOT_KEY)
    sys.stdout.write("day         ticks  minutes  signals  challenger\n")
    files = instrument_files(settings)
    for day in days:
        plan = plan_for(store, day, instruments=files, out_dir=out)
        if isinstance(plan, str):
            sys.stdout.write(f"{day}  {plan}\n")
            continue
        r = asyncio.run(
            rebuild_day(
                store,
                plan,
                out_dir=out,
                base=settings,
                live_db=args.db,
                params_path=args.params,
                challenger=challenger,
                overrides=parse_overrides(args.overrides),
            )
        )
        sys.stdout.write(
            f"{day}  {r.ticks:6}  {r.minutes:7}  {r.signals:7}  {r.challenger_signals:10}\n"
        )
        sys.stdout.flush()


# -- factors and fit ----------------------------------------------------------------


def _in_range(m: Minute, frm: date | None, to: date | None) -> bool:
    day = ms_to_ist(m.ts).date()
    return (frm is None or day >= frm) and (to is None or day <= to)


def rebuilt_minutes(
    settings: NseSettings, frm: date | None = None, to: date | None = None
) -> tuple[list[Minute], Move]:
    """NIFTY's rebuilt minutes in [frm, to] and the spot moves to score them on."""
    minutes: list[Minute] = []
    closes: dict[int, float] = {}
    for day, path in rebuilt_days(settings):
        if (frm is not None and day < frm) or (to is not None and day > to):
            continue
        with read_only(path) as conn:
            minutes += read_minutes(conn, "NIFTY")
            closes |= read_closes(conn, SPOT_KEY)
    return minutes, moves_from(closes)


def _contract_module(index: str) -> AppModule | None:
    """The installed market module whose contract `index` is (bullion's GOLD ...)."""
    return next((m for m in installed_modules().values() if index in m.research_names()), None)


def _with_sources(
    minutes: list[Minute], files: InstrumentSource, module: AppModule, name: str
) -> list[Minute]:
    """Minutes stored before the evidence named its source get the near future."""
    days = {ms_to_ist(m.ts).date() for m in minutes if not source_symbol(m)}
    near = {d: module.near_symbol(files, d, name) for d in days}
    return [
        m if source_symbol(m) else replace(m, source=near[ms_to_ist(m.ts).date()]) for m in minutes
    ]


def live_minutes(settings: NseSettings, db: Path, index: str) -> tuple[list[Minute], Move]:
    """The app's recorded minutes for an index or a metal, and the moves to score them on:
    NIFTY on its spot, a metal on the future each minute read."""
    module = _contract_module(index)
    if module is None and index not in settings.indices:
        raise SystemExit(f"{index}: not an index, nor a contract of an installed market")
    with read_only(db) as conn:
        minutes = read_minutes(conn, index, MCX_SESSION if module else NSE_SESSION)
        if module is None:
            return minutes, moves_from(read_closes(conn, SPOT_KEY))
        files = instrument_files(settings)
        minutes = _with_sources(minutes, files, module, index)
        keys = module.symbol_keys(files)
        series = {
            sym: read_closes(conn, keys[sym.upper()])
            for sym in {source_symbol(m) for m in minutes}
            if sym.upper() in keys
        }
    return minutes, moves_by_source(series)


def _fmt(v: float | None, spec: str) -> str:
    return "-" if v is None else format(v, spec)


def format_ic(rows: Sequence[IcRow], horizons: Sequence[int] = HORIZONS) -> str:
    """One line per name; at each horizon the IC over the period, its t, and the within-day
    IC; then the days and the share of days whose own IC was positive, at the longest."""
    by: dict[str, dict[int, IcRow]] = {}
    for r in rows:
        by.setdefault(r.name, {})[r.horizon] = r
    head = f"{'':22}" + "".join(f"  {f'--- {h} min ---':>21}" for h in horizons)
    sub = f"{'name':22}" + "  {:>6} {:>5} {:>7}".format("IC", "t", "within") * len(horizons)
    lines = [head, sub + "  days  +days"]
    for name, per in by.items():
        cells = ""
        for h in horizons:
            row = per.get(h)
            cells += (
                f"  {_fmt(row.ic if row else None, '+.3f'):>6}"
                f" {_fmt(row.t if row else None, '+.1f'):>5}"
                f" {_fmt(row.within if row else None, '+.3f'):>7}"
            )
        last = per.get(horizons[-1])
        days = last.days if last else 0
        pos = _fmt(100 * last.positive if last and last.positive is not None else None, ".0f")
        lines.append(f"{name:22}{cells}  {days:4}  {pos:>4}%")
    return "\n".join(lines)


def _factors(args: argparse.Namespace, settings: NseSettings) -> None:
    if args.live:
        minutes, move = live_minutes(settings, args.db, args.index)
        what = f"{args.index}, the app's record ({args.db.name})"
    else:
        minutes, move = rebuilt_minutes(settings)
        what = "NIFTY, rebuilt"
    minutes = [m for m in minutes if _in_range(m, args.frm, args.to)]
    days = sorted({ms_to_ist(m.ts).date() for m in minutes})
    if not days:
        raise SystemExit("no bias minutes in that range")
    sys.stdout.write(f"{what}: {len(minutes)} minutes over {len(days)} days, {days[0]} to ")
    sys.stdout.write(f"{days[-1]}\nrank IC with the price's move h minutes on\n")
    sys.stdout.write(format_ic(ic_table(minutes, move)) + "\n")


def _app_bias_params(settings: NseSettings) -> dict[str, Any]:
    _, path = rebuilt_days(settings)[0]
    with read_only(path) as conn:
        raw = conn.execute(
            "SELECT params_json FROM config_versions ORDER BY version DESC LIMIT 1"
        ).fetchone()[0]
    bias: dict[str, Any] = json.loads(raw)["bias"]
    return bias


def _fit(args: argparse.Namespace, settings: NseSettings) -> None:
    """`fit`: work out a challenger's weights and thresholds from the training days."""
    minutes, move = rebuilt_minutes(settings, to=args.train_until)
    rows = ic_table(minutes, move, horizons=(args.horizon,))
    weights = fit(rows, horizon=args.horizon, min_t=args.min_t)
    if not weights:
        raise SystemExit(f"no factor has |t| >= {args.min_t} at {args.horizon} minutes")
    app = _app_bias_params(settings)
    champion = [m.bias for m in minutes]
    mine = [v for m in minutes if (v := combine(m.factors, weights)) is not None]
    thr = round(matched_threshold(champion, app["entry_threshold"], mine), 3)
    band = round(matched_threshold(champion, app["neutral_band"], mine), 3)
    out = {
        "weights": weights,
        "entry_threshold": thr,
        "neutral_band": min(band, thr),
        "horizon": args.horizon,
        "min_t": args.min_t,
        "train_until": args.train_until.isoformat(),
    }
    path = research_dir(settings) / "challenger.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    sys.stdout.write(f"trained on {len({ms_to_ist(m.ts).date() for m in minutes})} days to ")
    sys.stdout.write(f"{args.train_until}, {args.horizon}-minute horizon, |t| >= {args.min_t}\n")
    sys.stdout.write(f"written to {path}\n\n[challenger]\n")
    sys.stdout.write(f"entry_threshold = {thr}  # fires as often as the app at ")
    sys.stdout.write(f"{app['entry_threshold']}\nneutral_band = {out['neutral_band']}\n\n")
    sys.stdout.write("[challenger.weights]\n")
    for name, w in sorted(weights.items(), key=lambda kv: -abs(kv[1])):
        sys.stdout.write(f"{name} = {w:+.2f}\n")


# -- score ----------------------------------------------------------------------------


def format_scores(scores: Sequence[ModelScore]) -> str:
    head = "model       scope  signals   win%   net/signal      total     PF"
    lines = [head]
    for s in scores:
        lines.append(
            f"{s.model:10}  {s.scope:5}  {s.signals:7}  {_fmt(s.win_pct, '5.1f'):>5}"
            f"  {_fmt(s.net_per_signal, '+11.0f'):>11}  {s.total:+9.0f}"
            f"  {_fmt(s.profit_factor, '5.2f'):>5}"
        )
    return "\n".join(lines)


def _score(args: argparse.Namespace, settings: NseSettings) -> None:
    """`score`: the app's rule against the challenger's, net rupees per signal."""
    trades: list[Trade] = []
    for _, path in rebuilt_days(settings):
        with read_only(path) as conn:
            trades += read_trades(conn)
    if not trades:
        raise SystemExit("no scored signals: rebuild first")
    scopes: dict[str, list[Trade]] = {"all": trades}
    if args.split is not None:
        scopes = {
            "train": [t for t in trades if t.day <= args.split],
            "test": [t for t in trades if t.day > args.split],
            **scopes,
        }
    scores = [
        score(group, m, scope) for m in ("app", "challenger") for scope, group in scopes.items()
    ]
    sys.stdout.write("one lot per signal; net after the paper cost per round trip\n")
    sys.stdout.write(format_scores(scores) + "\n")


def main(argv: Sequence[str] | None = None) -> None:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pull", help="fetch NIFTY's 1-minute history from Upstox")
    p.add_argument("--from", dest="frm", type=date.fromisoformat, required=True)
    p.add_argument("--to", type=date.fromisoformat, required=True)
    p.add_argument("--db", type=Path, default=settings.db_path, help="the app's database")
    p.add_argument("--per-second", type=float, default=5.0)
    r = sub.add_parser("rebuild", help="replay each pulled day through the app's pipeline")
    r.add_argument("--days", nargs="*", type=date.fromisoformat, help="default: every pulled")
    r.add_argument("--db", type=Path, default=settings.db_path, help="the app's database")
    r.add_argument("--params", type=Path, help="default: the app's parameters in force")
    r.add_argument("--challenger", type=Path, help="a fit's weights, run beside the app's")
    r.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="SECTION.NAME=VALUE",
        help="a trial change to the app's parameters, e.g. bias.entry_threshold=0.65",
    )
    f = sub.add_parser("factors", help="rank IC of the bias, its groups and its factors")
    f.add_argument("--live", action="store_true", help="the app's record, not the rebuild")
    f.add_argument("--db", type=Path, default=settings.db_path, help="the app's database")
    f.add_argument("--index", default="NIFTY", help="NIFTY or a metal (with --live)")
    f.add_argument("--from", dest="frm", type=date.fromisoformat)
    f.add_argument("--to", type=date.fromisoformat)
    w = sub.add_parser("fit", help="weights from the rebuilt training days")
    w.add_argument("--train-until", type=date.fromisoformat, required=True)
    w.add_argument("--horizon", type=int, default=30)
    w.add_argument("--min-t", type=float, default=2.0)
    s = sub.add_parser("score", help="net rupees per signal, app and challenger")
    s.add_argument("--split", type=date.fromisoformat, help="last training day")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines carry the URLs only
    commands = {
        "pull": _pull,
        "rebuild": _rebuild,
        "factors": _factors,
        "fit": _fit,
        "score": _score,
    }
    if args.command == "rebuild":
        logging.getLogger("tradedisha").setLevel(logging.WARNING)  # the replay's own lines
    commands[args.command](args, settings_as(settings, NseSettings))


if __name__ == "__main__":
    main()
