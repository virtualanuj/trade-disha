"""Tick persistence and read-back."""

from datetime import date, datetime

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect, schema_versions
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.clock import ist_ms


def ms(day: date, h: int, m: int, s: int = 0) -> int:
    return ist_ms(day, h, m, s)


def test_every_installed_package_creates_its_tables() -> None:
    conn = connect(":memory:")
    assert set(schema_versions(conn)) >= {"core", "nse", "upstox", "ctrader"}
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "ticks",
        "feed_events",
        "latency_samples",
        "sessions",
        "chain_minutes",
        "gift_nifty",
        "paper_trade_levels",
        "ctrader_credentials",
    } <= tables
    assert not {"app_state", "instruments"} & tables


def test_batches_and_reads_back_in_order() -> None:
    conn = connect(":memory:")
    store = TickStore(conn, batch_size=3)
    d = date(2026, 11, 12)

    store.add(Tick(key="A", ts=ms(d, 9, 15, 1), ltp=1.0))
    store.add(Tick(key="B", ts=ms(d, 9, 15, 0), ltp=2.0, oi=10))
    assert store.pending == 2
    assert store.count() == 0
    store.add(Tick(key="A", ts=ms(d, 9, 15, 2), ltp=3.0))
    assert store.pending == 0
    assert store.count() == 3

    got = store.read_day(d)
    assert [t.key for t in got] == ["B", "A", "A"]
    assert got[0].oi == 10
    assert store.read_day(d, keys=["A"])[0].ltp == 1.0
    assert store.read_day(date(2026, 11, 13)) == []


def test_recorded_days_newest_first() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    store.add(Tick(key="A", ts=ms(date(2026, 11, 10), 10, 0), ltp=1.0))
    store.add(Tick(key="A", ts=ms(date(2026, 11, 12), 10, 0), ltp=1.0))
    store.flush()
    assert store.recorded_days() == [date(2026, 11, 12), date(2026, 11, 10)]


def test_previous_close_is_stored_once_per_key_and_replayed() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_to_ms(datetime(2026, 11, 13, 9, 15, tzinfo=IST))
    store.add(Tick(key="A", ts=t0, ltp=101.0, close_prev=100.0))
    store.add(Tick(key="A", ts=t0 + 1, ltp=102.0, close_prev=100.0))
    store.add(Tick(key="B", ts=t0 + 2, ltp=51.0, close_prev=50.0))
    store.flush()

    stored = [r[0] for r in conn.execute("SELECT close_prev FROM ticks ORDER BY ts")]
    assert stored == [100.0, None, 50.0]
    replayed = store.read_day(datetime(2026, 11, 13, tzinfo=IST).date())
    assert [t.close_prev for t in replayed] == [100.0, None, 50.0]


def test_order_flow_fields_round_trip_and_old_rows_read_as_none() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_to_ms(datetime(2026, 11, 13, 9, 15, tzinfo=IST))
    full = Tick(
        key="A",
        ts=t0,
        ltp=101.0,
        bid_qty=65,
        ask_qty=130,
        bid_qty5=900,
        ask_qty5=1200,
        tbq=40_000,
        tsq=55_000,
        atp=100.5,
        ltq=75,
    )
    store.add(full)
    store.flush()
    # a row as written before the columns existed
    conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES ('B', ?, 5.0)", (t0 + 1,))

    replayed = store.read_day(datetime(2026, 11, 13, tzinfo=IST).date())

    assert replayed == [full, Tick(key="B", ts=t0 + 1, ltp=5.0)]


def test_bullion_ticks_keep_their_own_table_and_day_candle() -> None:
    conn = connect(":memory:")
    nse = TickStore(conn)
    mcx = TickStore(conn, table="bullion_ticks")
    day = date(2026, 11, 16)
    nse.add(Tick(key="NSE_INDEX|Nifty 50", ts=ms(day, 10, 0), ltp=25_000.0))
    mcx.add(
        Tick(
            key="MCX_FO|495213",
            ts=ms(day, 20, 0),
            ltp=135_000.0,
            day_open=135_853.0,
            day_high=136_055.0,
            day_low=134_385.0,
        )
    )
    nse.flush()
    mcx.flush()

    assert [t.key for t in nse.read_day(day)] == ["NSE_INDEX|Nifty 50"]
    (gold,) = mcx.read_day(day)
    assert (gold.ltp, gold.day_open, gold.day_high, gold.day_low) == (
        135_000.0,
        135_853.0,
        136_055.0,
        134_385.0,
    )
    assert mcx.last_tick_before("MCX_FO|495213", ms(day, 21, 0)) == gold
    assert (nse.count(), mcx.count()) == (1, 1)
