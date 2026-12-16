"""The research's days, ranges and database (E76)."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from tradedisha.core.feed.history import HistCandle
from tradedisha.nse.research.history import HistoryStore, chunks, trading_days

MIN_0915 = 1_796_701_500_000  # 2026-12-08 09:15 IST, epoch ms


def test_trading_days_skip_weekends_and_holidays() -> None:
    days = trading_days(date(2026, 11, 20), date(2026, 11, 25), frozenset({date(2026, 11, 24)}))
    assert days == [date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 25)]


def test_long_ranges_are_cut_into_chunks_upstox_accepts() -> None:
    assert chunks(date(2026, 11, 1), date(2026, 12, 16), max_days=28) == [
        (date(2026, 11, 1), date(2026, 11, 28)),
        (date(2026, 11, 29), date(2026, 12, 16)),
    ]
    assert chunks(date(2026, 12, 1), date(2026, 12, 1)) == [(date(2026, 12, 1), date(2026, 12, 1))]


def test_the_store_keeps_candles_and_what_was_pulled(tmp_path: Path) -> None:
    store = HistoryStore(sqlite3.connect(tmp_path / "r.sqlite"))
    c = HistCandle("K", MIN_0915, 1.0, 2.0, 0.5, 1.5, 10, 7)
    assert not store.pulled("K", date(2026, 12, 8), date(2026, 12, 8))
    store.add("K", date(2026, 12, 8), date(2026, 12, 8), [c, c])  # a repeat is one row
    assert store.pulled("K", date(2026, 12, 8), date(2026, 12, 8))
    assert store.day_candles("K", date(2026, 12, 8)) == [c]
    assert store.day_candles("K", date(2026, 12, 9)) == []
    assert store.days("K") == [date(2026, 12, 8)]  # MIN_0915 is 08/12 09:15 IST
    assert store.days("other") == []
