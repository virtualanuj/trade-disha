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
    uv run python -m tradedisha.nse.tools.research signals --index NIFTY --cost 60
    uv run python -m tradedisha.nse.tools.research signals --index GOLD --one-at-a-time

Everything is written under `data/research/`. The recorded database is only read: the
pull takes the app's current Upstox login from it, and never prints or logs the token. The
days' instrument files are read from beside it (`nse:tools/instrument_files.py`).
"""

from __future__ import annotations

import argparse
import asyncio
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
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.config import settings_as
from tradedisha.core.connections.sources import InstrumentSource, LoginNeededError
from tradedisha.core.market.days import NSE, MarketDays
from tradedisha.core.modules import AppModule, installed_modules
from tradedisha.core.store.db import is_books
from tradedisha.core.store.db import read_only as open_read_only
from tradedisha.nse.config import NseSettings
from tradedisha.nse.research.challenger import Challenger
from tradedisha.nse.research.history import HistoryStore, trading_days
from tradedisha.nse.research.pull import SPOT_KEY, plan_for, pull
from tradedisha.nse.research.rebuild import by_section, rebuild_day
from tradedisha.nse.research.scoring import ModelScore, Trade, read_trades, score
from tradedisha.nse.research.signal_report import (
    FUTURE_MOVES,
    FUTURE_SLICES,
    OPTION_HORIZON,
    OPTION_MOVES,
    OPTION_SLICES,
    Line,
    Rules,
    Scored,
    Spread,
    future_rows,
    line,
    one_at_a_time,
    option_rows,
    spread,
    table,
)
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
from tradedisha.nse.tools.instrument_files import exchange_connector, files_in, instrument_files


def research_dir(settings: NseSettings) -> Path:
    return settings.data_dir / "research"


@contextmanager
def read_only(path: Path) -> Iterator[sqlite3.Connection]:
    conn = open_read_only(path)
    try:
        yield conn
    finally:
        conn.close()


def all_files(settings: NseSettings, db: Path) -> list[InstrumentSource]:
    """The instrument files for the days `db` recorded, and last those earlier pulls copied
    into the research folder: they outlast the app's own, which go when a day's ticks are
    pruned."""
    return [*instrument_files(settings, db), *files_in(settings, research_dir(settings))]


def rebuilt_days(settings: NseSettings) -> list[tuple[date, Path]]:
    folder = research_dir(settings) / "rebuilt"
    found = (p for p in folder.glob("*.sqlite") if is_books(p))
    return sorted((date.fromisoformat(p.stem), p) for p in found)


# -- pull and rebuild -----------------------------------------------------------------


def _pull(args: argparse.Namespace, settings: NseSettings) -> None:
    """`pull`: fetch past days' candles from the broker into the research store."""
    out = research_dir(settings)
    out.mkdir(parents=True, exist_ok=True)
    with read_only(args.db) as db:
        calendar = MarketDays(db).source(NSE, settings.holidays_file)()
    days = trading_days(args.frm, args.to, calendar.holidays)
    history = exchange_connector(settings).history
    assert history is not None
    client = history(args.db, args.per_second)
    store = HistoryStore(sqlite3.connect(out / "research.sqlite"))
    try:
        reports = pull(
            client,
            store,
            days,
            instruments=all_files(settings, args.db),
            out_dir=out,
            today=ms_to_ist(epoch_ms_now()).date(),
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
    files = all_files(settings, args.db)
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


def signalled_contracts(conn: sqlite3.Connection, index: str) -> list[tuple[date, str, str]]:
    """The future each day's signals named, oldest first: (day, trading symbol, key). It is
    the app's own record of the contract it read, for the days whose instrument file went
    when their ticks were pruned."""
    rows = conn.execute(
        "SELECT ts_fired, trading_symbol, instrument_key FROM signals"
        " WHERE idx = ? AND direction IN ('BUY_FUT', 'SELL_FUT') ORDER BY ts_fired",
        (index,),
    )
    by_day = {ms_to_ist(ts).date(): (symbol, key) for ts, symbol, key in rows}
    return [(day, *by_day[day]) for day in sorted(by_day)]


def _named_near(named: Sequence[tuple[date, str, str]], day: date) -> str:
    """The contract the signals named on `day`, else on the last day before it that had any."""
    before = [symbol for d, symbol, _ in named if d <= day]
    return before[-1] if before else (named[0][1] if named else "")


def with_sources(
    minutes: list[Minute],
    files: Sequence[InstrumentSource],
    module: AppModule,
    name: str,
    named: Sequence[tuple[date, str, str]],
) -> list[Minute]:
    """Minutes stored before the evidence named its source get the near future: from the
    day's instrument file, else the contract that day's signals named."""
    days = {ms_to_ist(m.ts).date() for m in minutes if not source_symbol(m)}
    near = {
        d: next((s for f in files if (s := module.near_symbol(f, d, name))), "")
        or _named_near(named, d)
        for d in days
    }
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
        files = instrument_files(settings, db)
        named = signalled_contracts(conn, index)
        minutes = with_sources(minutes, files, module, index, named)
        keys = {symbol.upper(): key for _, symbol, key in named}
        for source in reversed(files):  # the first has the last word
            keys |= module.symbol_keys(source)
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
    """NIFTY's bias parameters the days were rebuilt under."""
    _, path = rebuilt_days(settings)[0]
    with read_only(path) as conn:
        raw = conn.execute(
            "SELECT params_json FROM config_versions ORDER BY version DESC LIMIT 1"
        ).fetchone()[0]
    bias: dict[str, Any] = by_section(json.loads(raw))["nse"]["bias"]
    return bias


def _fit(args: argparse.Namespace, settings: NseSettings) -> None:
    """`fit`: work out a challenger's weights and thresholds from the training days."""
    minutes, move = rebuilt_minutes(settings, to=args.train_until)
    if not minutes:
        raise SystemExit(f"no rebuilt day to {args.train_until}: rebuild first")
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
    # few factors are often all at their limit at once: no threshold then fires as the app does
    fires = sum(abs(v) >= thr for v in mine)
    app_fires = sum(abs(v) >= app["entry_threshold"] for v in champion)
    sys.stdout.write(f"entry_threshold = {thr}  # reached in {fires} of {len(mine)} minutes; ")
    sys.stdout.write(f"the app's {app['entry_threshold']} in {app_fires} of {len(champion)}\n")
    sys.stdout.write(f"neutral_band = {out['neutral_band']}\n\n")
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


# -- signals --------------------------------------------------------------------------

LINE_HEAD = "signals  days  target%  stop%  neither%   win%       R   Rs/signal    +/- error     PF"
# what an options signal's result turns on (docs/research.md, Part 2): name, unit
SENSITIVITY = (
    ("delta", "delta as it fired"),
    ("needs", "index points the target needs"),
    ("allows", "index points the stop allows"),
    ("best_move", "index points, its best move in the signal's favour"),
    ("reached", "1 where that best move was enough for the target"),
    ("spot_move_30", "index points in its favour 30 minutes on"),
    ("decay_15", "% of premium in 15 minutes the index's move does not explain"),
    ("iv", "implied volatility as it fired, %"),
    ("iv_change_15", "IV points, its change 15 minutes on"),
)


def format_lines(title: str, lines: Sequence[Line]) -> str:
    """A table of the report: one line per group of signals."""
    out = [f"{title:18}{LINE_HEAD}"]
    for ln in lines:
        out.append(
            f"{ln.label:18}{ln.signals:7}  {ln.days:4}  {ln.target:7.1f}  {ln.stop:5.1f}"
            f"  {ln.neither:8.1f}  {ln.win:5.1f}  {ln.r:+6.2f}  {ln.net:+10.0f}"
            f"  {_fmt(ln.error, '11.0f'):>11}  {_fmt(ln.profit_factor, '5.2f'):>5}"
        )
    return "\n".join(out)


def format_spreads(title: str, rows: Sequence[tuple[str, Spread | None]]) -> str:
    """How some facts are spread over the signals: one line per fact that any has."""
    out = [f"{title:66}signals       mean     median  above 0"]
    for label, sp in rows:
        if sp is not None:
            out.append(
                f"{label:66}{sp.signals:7}  {sp.mean:+9.2f}  {sp.median:+9.2f}  {sp.positive:6.1f}%"
            )
    return "\n".join(out)


def _signal_rows(
    args: argparse.Namespace, settings: NseSettings, rules: Rules
) -> tuple[list[Scored], int, bool]:
    """The run's scored signals, how many could not be scored, and whether they are
    futures signals (a contract of another market) or the index's options signals."""
    futures = _contract_module(args.index) is not None
    if not futures and args.index not in settings.indices:
        raise SystemExit(f"{args.index}: not an index, nor a contract of an installed market")
    if futures and args.rebuilt:
        raise SystemExit("only the index is rebuilt; a contract is read from the app's record")
    rows: list[Scored] = []
    missed = 0
    for path in [p for _, p in rebuilt_days(settings)] if args.rebuilt else [args.db]:
        with read_only(path) as conn:
            if futures:
                found, lost = future_rows(
                    conn, args.index, rules, MCX_SESSION, first=args.frm, last=args.to
                )
            else:
                found, lost = option_rows(
                    conn, args.index, SPOT_KEY, rules, NSE_SESSION, first=args.frm, last=args.to
                )
        rows += found
        missed += lost
    return (one_at_a_time(rows) if args.one_at_a_time else rows), missed, futures


def _rules_text(args: argparse.Namespace, rules: Rules, futures: bool) -> str:
    """The second line of the report: how this run scored."""
    if rules.as_recorded:
        how = (
            "levels as fired, walked on 1-minute candles to the session's close"
            if futures
            else f"levels as fired, the app's own outcome at {OPTION_HORIZON} minutes"
        )
    else:
        stop = "the stop as fired" if rules.stop_pct is None else f"a stop of {rules.stop_pct}%"
        ratio = (
            "the target as fired"
            if rules.reward_risk is None
            else f"a target of {rules.reward_risk} times it"
        )
        horizon = rules.horizon or (None if futures else OPTION_HORIZON)
        until = "the session's close" if horizon is None else f"{horizon} minutes"
        how = f"{stop}, {ratio}, walked on {'1-minute candles' if futures else 'minute closes'}"
        how += f" to {until}"
    held = "; one position at a time" if args.one_at_a_time else ""
    return f"{how}; one lot, Rs {rules.cost:g} a round trip{held}"


def _signals(args: argparse.Namespace, settings: NseSettings) -> None:
    """`signals`: how the recorded signals turned out, by slice; an index's options
    signals and a contract's futures signals are different reports."""
    rules = Rules(
        args.horizon,
        args.stop_pct,
        args.reward_risk,
        args.cost,
        args.shadow,
        args.above_ceiling,
    )
    rows, missed, futures = _signal_rows(args, settings, rules)
    if not rows:
        raise SystemExit("no scored signals in that range")
    days = sorted({r.signal.day for r in rows})
    source = "rebuilt from pulled candles" if args.rebuilt else f"the app's record ({args.db.name})"
    kind = "futures" if futures else "options"
    rule = "the shadow rule" if args.shadow else "the live rule"
    if args.above_ceiling:
        rule = "above the entry ceiling"
    out = [
        f"{args.index} {kind} signals, {source}, {rule}: {len(rows)} scored over"
        f" {len(days)} days, {days[0]} to {days[-1]}; {missed} could not be scored",
        _rules_text(args, rules, futures),
        "",
        format_lines("", [line("all", rows)]),
    ]
    if not args.brief:
        for name, by in (FUTURE_SLICES if futures else OPTION_SLICES).items():
            lines = table(rows, by)
            if lines:
                out += ["", format_lines(name, lines)]
        moves = [(f"{h} minutes on", spread(rows, f"move_{h}")) for h in _moves(futures)]
        if futures:
            moves.append(("at the session's close", spread(rows, "move_close")))
        out += ["", format_spreads("the contract's move in the signal's favour, % of entry", moves)]
        if not futures:
            out += _sensitivity(rows)
    sys.stdout.write("\n".join(out) + "\n")


def _moves(futures: bool) -> tuple[int, ...]:
    return FUTURE_MOVES if futures else OPTION_MOVES


def _sensitivity(rows: Sequence[Scored]) -> list[str]:
    """What the index had to do for an option's target: on expiry days and on others, and
    for calls and for puts."""
    out: list[str] = []
    for name in ("expiry day", "direction"):
        for ln in table(rows, OPTION_SLICES[name]):
            group = [r for r in rows if OPTION_SLICES[name](r) == ln.label]
            facts = [(text, spread(group, fact)) for fact, text in SENSITIVITY]
            out += ["", format_spreads(f"what the result turned on, {ln.label}", facts)]
    return out


def _set_up_log() -> None:
    """The tool's own lines on the terminal. It changes the process's logging, so a test
    that calls `main` replaces it."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines carry the URLs only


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
    g = sub.add_parser("signals", help="how the recorded signals turned out, by slice")
    g.add_argument("--index", default="NIFTY", help="NIFTY, or a metal's contract")
    g.add_argument("--db", type=Path, default=settings.db_path, help="the app's database")
    g.add_argument("--rebuilt", action="store_true", help="the rebuilt days, not the app's record")
    g.add_argument("--shadow", action="store_true", help="the other entry rule's signals")
    g.add_argument(
        "--above-ceiling",
        action="store_true",
        help="the signals the entry ceiling held back, which are in neither of the others",
    )
    g.add_argument("--from", dest="frm", type=date.fromisoformat)
    g.add_argument("--to", type=date.fromisoformat)
    g.add_argument("--horizon", type=int, help="minutes a signal is followed for")
    g.add_argument("--stop-pct", type=float, help="a stop this far from the entry, per cent")
    g.add_argument("--reward-risk", type=float, help="a target this many times the stop")
    g.add_argument("--cost", type=float, default=0.0, help="rupees a round trip, one lot")
    g.add_argument(
        "--one-at-a-time", action="store_true", help="skip a signal while an earlier one is open"
    )
    g.add_argument("--brief", action="store_true", help="the first line only, without the slices")
    args = parser.parse_args(argv)
    _set_up_log()
    commands = {
        "pull": _pull,
        "rebuild": _rebuild,
        "factors": _factors,
        "fit": _fit,
        "score": _score,
        "signals": _signals,
    }
    if args.command == "rebuild":
        logging.getLogger("tradedisha").setLevel(logging.WARNING)  # the replay's own lines
    commands[args.command](args, settings_as(settings, NseSettings))


if __name__ == "__main__":
    main()
