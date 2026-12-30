"""The headless scorer: replays recorded days in a scratch database and sums them up."""

import logging
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.nse.config import NseSettings
from tradedisha.nse.engine.outcomes import ScoreRow
from tradedisha.nse.indicators.gift import GiftSnapshot
from tradedisha.nse.store.gift import GiftStore
from tradedisha.nse.store.institutions import InstitutionStore
from tradedisha.nse.tools.score import copy_day, copy_past_chains, format_rows, score_days
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.upstox.instruments.master import UpstoxInstruments, master_path

DAY = date(2026, 11, 13)
REPO_PARAMS = REPO_ROOT / "config" / "nse" / "params.toml"


def _recorded(tmp_path: Path) -> Path:
    write_nse_master(tmp_path, DAY)
    db = tmp_path / "live.sqlite"
    conn = connect(db)
    store = TickStore(conn)
    t0 = ist_ms(DAY, 11, 30)
    store.add(Tick(key="NSE_INDEX|Nifty 50", ts=t0, ltp=25_110.0, bid_qty5=10))
    store.add(Tick(key="NSE_INDEX|Nifty 50", ts=t0 + 1000, ltp=25_120.0))
    store.add(Tick(key="NSE_INDEX|Nifty 50", ts=t0 + 86_400_000, ltp=25_300.0))  # next day
    store.flush()
    conn.close()
    return db


def test_copy_day_takes_only_that_days_ticks_with_every_column(tmp_path: Path) -> None:
    src = _recorded(tmp_path)
    dst = tmp_path / "scratch.sqlite"

    copied = copy_day(src, dst, DAY)

    assert copied == 2
    got = TickStore(connect(dst)).read_day(DAY)
    assert [t.ltp for t in got] == [25_110.0, 25_120.0]
    assert got[0].bid_qty5 == 10


def test_copy_day_takes_that_days_gift_nifty_reading(tmp_path: Path) -> None:
    src = _recorded(tmp_path)
    snap = GiftSnapshot(DAY, 1, 25_000.0, 2, 25_100.0)
    conn = connect(src)
    GiftStore(conn).put(snap, 0)
    GiftStore(conn).put(GiftSnapshot(date(2026, 11, 14), 3, 1.0, 4, 1.0), 0)  # another day
    conn.close()
    dst = tmp_path / "scratch.sqlite"

    copy_day(src, dst, DAY)

    out = connect(dst)
    assert GiftStore(out).get(DAY) == snap
    assert out.execute("SELECT COUNT(*) FROM gift_nifty").fetchone()[0] == 1


def test_copy_day_from_a_database_without_gift_nifty(tmp_path: Path) -> None:
    src = _recorded(tmp_path)
    conn = connect(src)
    conn.execute("DROP TABLE gift_nifty")  # as on older recorded days
    conn.close()
    assert copy_day(src, tmp_path / "scratch.sqlite", DAY) == 2


def test_copy_day_takes_the_institutions_figures_of_the_days_before(tmp_path: Path) -> None:
    src = _recorded(tmp_path)
    before = [InstitutionDay(date(2026, 11, d), "DII", "cash", d, 1.0) for d in (11, 12)]
    conn = connect(src)
    InstitutionStore(conn).put([*before, InstitutionDay(DAY, "DII", "cash", 9.0, 1.0)], 0)
    conn.close()
    dst = tmp_path / "scratch.sqlite"

    copy_day(src, dst, DAY)

    kept = InstitutionStore(connect(dst)).dii_cash_before(date(2027, 1, 1), 10)
    assert kept == before[::-1]  # the day's own were not out yet


def test_copy_day_from_a_database_without_institution_days(tmp_path: Path) -> None:
    src = _recorded(tmp_path)
    conn = connect(src)
    conn.execute("DROP TABLE institution_days")  # as on older recorded days
    conn.close()
    assert copy_day(src, tmp_path / "scratch.sqlite", DAY) == 2


async def test_score_days_replays_without_touching_the_recorded_database(tmp_path: Path) -> None:
    src = _recorded(tmp_path)

    rows = await score_days(
        [DAY],
        db_path=src,
        files=[UpstoxInstruments(tmp_path)],
        params_path=REPO_PARAMS,
        base=NseSettings(_env_file=None, indices=["NIFTY"]),
    )

    assert rows == []  # two ticks fire nothing
    conn = connect(src)
    assert conn.execute("SELECT COUNT(*) FROM ticks").fetchone()[0] == 3
    for table in ("bias_minutes", "signals", "signal_outcomes", "feed_events"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


async def test_a_day_without_its_instrument_file_is_named(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Its table would say "no signals" as if the day had had none."""
    src = _recorded(tmp_path)
    master_path(tmp_path, DAY).unlink()
    with caplog.at_level(logging.WARNING):
        rows = await score_days(
            [DAY],
            db_path=src,
            files=[UpstoxInstruments(tmp_path)],
            params_path=REPO_PARAMS,
            base=NseSettings(_env_file=None, indices=["NIFTY"]),
        )
    assert rows == []
    assert f"no instrument file for {DAY}" in caplog.text


def test_format_rows_is_a_readable_table() -> None:
    rows = [
        ScoreRow("minute_close", False, "all", 4, 3, 66.7, 33.3, 0.0, 21.5, -9.25, 0.4),
        ScoreRow("trigger", True, "NIFTY", 1, 0, None, None, None, None, None, None),
    ]

    lines = format_rows(rows).splitlines()

    assert lines[0].split() == [
        "rule", "scope", "signals", "scored", "target%", "stop%", "neither%", "best%", "worst%",
        "late",
    ]  # fmt: skip
    assert lines[1].split() == [
        "minute_close", "all", "4", "3", "66.7", "33.3", "0.0", "21.5", "-9.25", "0.4",
    ]  # fmt: skip
    assert lines[2].split() == ["trigger", "(shadow)", "NIFTY", "1", "0", *["-"] * 6]
    assert format_rows([]) == "no signals"


def test_a_trial_gets_the_chains_of_the_expiries_before_its_day_alone(tmp_path: Path) -> None:
    src, dst = connect(":memory:"), connect(tmp_path / "trial.sqlite")
    minute = "INSERT INTO chain_minutes (idx, minute_ts, strike, atm) VALUES (?, ?, 25000, 25000)"
    before = ist_ms(date(2026, 11, 10), 15, 29)
    src.execute(minute, ("NIFTY", before))
    src.execute(minute, ("NIFTY", ist_ms(DAY, 9, 15)))  # the trial works its own day out
    src.execute(minute, ("GOLD", before))
    contract = "INSERT INTO option_contracts (id, idx, expiry, strike, side, key) VALUES (?, ?, ?,"
    src.execute(f"{contract} 25000, 'CE', 'k')", (7, "NIFTY", "2026-11-10"))
    src.execute(f"{contract} 25000, 'CE', 'k')", (8, "NIFTY", "2099-01-06"))
    for contract_id in (7, 8):
        src.execute("INSERT INTO option_candles VALUES (?, 1, 1, 1, 1, 1, 1)", (contract_id,))
    src.execute("DROP TABLE expiry_closes")  # recorded by a build from before it
    copy_past_chains(src, dst, DAY)
    rows = dst.execute("SELECT idx, minute_ts FROM chain_minutes").fetchall()
    assert [tuple(r) for r in rows] == [("NIFTY", before)]
    assert [r["id"] for r in dst.execute("SELECT id FROM option_contracts")] == [7]
    assert [r["contract_id"] for r in dst.execute("SELECT contract_id FROM option_candles")] == [7]
