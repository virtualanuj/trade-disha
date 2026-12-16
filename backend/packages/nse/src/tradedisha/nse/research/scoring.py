"""Net rupees per signal, the yardstick the owner chose (E76 research).

A rebuilt day's signals are bought at their entry price, one lot each, and closed at the
target or the stop if the outcome tracker saw one touched first, else at the option's last
price before the outcome horizon ended. Net is (exit - entry) x lot size, less the
paper-trade cost per round trip (`paper.cost_per_trade` of the day's parameters). The
app's rule is `shadow = 0`; the challenger's is its own minute-close shadow.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from tradedisha.core.clock import ms_to_ist
from tradedisha.nse.research.challenger import CHALLENGER_SQL

DEFAULT_COST = 60.0


@dataclass(frozen=True)
class Trade:
    day: date
    model: str  # "app" or "challenger"
    signal_id: str
    direction: str
    entry: float
    exit: float
    result: str  # target | stop | neither
    lot_size: int
    net_rs: float


@dataclass(frozen=True)
class ModelScore:
    model: str
    scope: str  # e.g. "train", "test", "all"
    signals: int
    win_pct: float | None  # share with net above zero
    net_per_signal: float | None
    total: float
    profit_factor: float | None  # winnings over losses; None with no loss


def _cost(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT params_json FROM config_versions ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return DEFAULT_COST
    return float(json.loads(row[0]).get("paper", {}).get("cost_per_trade", DEFAULT_COST))


def _last_price(conn: sqlite3.Connection, key: str, upto: int) -> float | None:
    row = conn.execute(
        "SELECT ltp FROM ticks WHERE key = ? AND ts <= ? ORDER BY ts DESC LIMIT 1", (key, upto)
    ).fetchone()
    return None if row is None else float(row[0])


def read_trades(conn: sqlite3.Connection) -> list[Trade]:
    """A rebuilt day's scored signals as one-lot trades, both models."""
    cost = _cost(conn)
    rows = conn.execute(
        "SELECT s.id, s.ts_fired, s.direction, s.instrument_key, s.entry_price,"
        " s.target_price, s.stop_price, s.lot_size, o.result, o.end_ts,"
        f" CASE WHEN s.shadow = 0 THEN 'app' WHEN {CHALLENGER_SQL} THEN 'challenger' END"
        " FROM signals s JOIN signal_outcomes o ON o.signal_id = s.id ORDER BY s.ts_fired"
    ).fetchall()
    out: list[Trade] = []
    for sid, fired, direction, key, entry, target, stop, lot, result, end_ts, model in rows:
        if model is None:
            continue  # the trigger rule's shadow: neither model
        if result == "target":
            exit_px = float(target)
        elif result == "stop":
            exit_px = float(stop)
        else:
            exit_px = _last_price(conn, key, end_ts) or float(entry)
        net = (exit_px - entry) * lot - cost
        out.append(
            Trade(ms_to_ist(fired).date(), model, sid, direction, entry, exit_px, result, lot, net)
        )
    return out


def score(trades: Sequence[Trade], model: str, scope: str) -> ModelScore:
    """One model's line over `trades` (filtered to it)."""
    nets = [t.net_rs for t in trades if t.model == model]
    if not nets:
        return ModelScore(model, scope, 0, None, None, 0.0, None)
    wins = sum(n for n in nets if n > 0)
    losses = -sum(n for n in nets if n < 0)
    return ModelScore(
        model,
        scope,
        len(nets),
        100.0 * sum(1 for n in nets if n > 0) / len(nets),
        statistics.fmean(nets),
        sum(nets),
        wins / losses if losses > 0 else None,
    )
