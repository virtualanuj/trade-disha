"""Tick persistence and read-back."""

import math
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tradedisha.core.clock import IST
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect, schema_versions
from tradedisha.core.store.db import tables as db_tables
from tradedisha.core.store.ticks import TickStore, TickTable, table_for
from tradedisha.testsupport.clock import ist_ms


def test_every_installed_package_creates_its_tables() -> None:
    conn = connect(":memory:")
    assert set(schema_versions(conn)) >= {"core", "nse", "upstox", "ctrader"}
    tables = db_tables(conn)
    assert {
        "ticks",
        "feed_events",
        "latency_samples",
        "sessions",
        "chain_minutes",
        "gift_nifty",
        "institution_days",
        "paper_trade_levels",
        "ctrader_credentials",
    } <= tables
    assert not {"app_state", "instruments"} & tables


def test_batches_and_reads_back_in_order() -> None:
    conn = connect(":memory:")
    store = TickStore(conn, batch_size=3)
    d = date(2026, 11, 12)

    store.add(Tick(key="A", ts=ist_ms(d, 9, 15, 1), ltp=1.0))
    store.add(Tick(key="B", ts=ist_ms(d, 9, 15, 0), ltp=2.0, oi=10))
    assert store.pending == 2
    assert store.count() == 0
    store.add(Tick(key="A", ts=ist_ms(d, 9, 15, 2), ltp=3.0))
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
    store.add(Tick(key="A", ts=ist_ms(date(2026, 11, 10), 10, 0), ltp=1.0))
    store.add(Tick(key="A", ts=ist_ms(date(2026, 11, 12), 10, 0), ltp=1.0))
    store.flush()
    assert store.recorded_days() == [date(2026, 11, 12), date(2026, 11, 10)]


def test_previous_close_is_stored_once_per_key_and_replayed() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(date(2026, 11, 13), 9, 15)
    store.add(Tick(key="A", ts=t0, ltp=101.0, close_prev=100.0))
    store.add(Tick(key="A", ts=t0 + 1, ltp=102.0, close_prev=100.0))
    store.add(Tick(key="B", ts=t0 + 2, ltp=51.0, close_prev=50.0))
    store.flush()

    stored = [r[0] for r in conn.execute("SELECT close_prev FROM ticks ORDER BY ts")]
    assert stored == [100.0, None, 50.0]
    replayed = store.read_day(datetime(2026, 11, 13, tzinfo=IST).date())
    assert [t.close_prev for t in replayed] == [100.0, None, 50.0]


@pytest.mark.parametrize("table", ["ticks", "bullion_ticks"])
def test_the_greeks_are_stored_together_when_one_of_them_changes(table: TickTable) -> None:
    """The feed repeats them on every tick. One changed value stores all four, so a strike
    that comes back into the window has them all again soon."""
    store = TickStore(connect(":memory:"), table=table)
    d = date(2026, 12, 24)
    t0 = ist_ms(d, 9, 15)
    for i, (key, theta) in enumerate([("A", -11.3), ("A", -11.3), ("A", -11.4), ("B", -11.4)]):
        store.add(
            Tick(key=key, ts=t0 + i, ltp=100.0, gamma=0.0013, theta=theta, vega=12.1, rho=1.7)
        )
    store.add(Tick(key="A", ts=t0 + 9, ltp=101.0))  # none sent: unchanged
    store.flush()

    assert [(t.gamma, t.theta, t.vega, t.rho) for t in store.read_day(d)] == [
        (0.0013, -11.3, 12.1, 1.7),
        (None, None, None, None),
        (0.0013, -11.4, 12.1, 1.7),
        (0.0013, -11.4, 12.1, 1.7),
        (None, None, None, None),
    ]


def test_order_flow_fields_round_trip_and_old_rows_read_as_none() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(date(2026, 11, 13), 9, 15)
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
    nse.add(Tick(key="NSE_INDEX|Nifty 50", ts=ist_ms(day, 10, 0), ltp=25_000.0))
    mcx.add(
        Tick(
            key="MCX_FO|495213",
            ts=ist_ms(day, 20, 0),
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
    assert mcx.last_tick_before("MCX_FO|495213", ist_ms(day, 21, 0)) == gold
    assert (nse.count(), mcx.count()) == (1, 1)


def _store_with(table: TickTable, ticks: list[Tick]) -> TickStore:
    store = TickStore(connect(":memory:"), table=table)
    for t in ticks:
        store.add(t)
    store.flush()
    return store


def test_iter_day_gives_the_ticks_of_read_day_in_its_order() -> None:
    """Read a minute at a time: the minutes' edges, equal timestamps, an empty stretch and
    the day's own edges lose and reorder nothing."""
    d = date(2026, 11, 12)
    edge = ist_ms(d, 9, 16)
    times = [
        edge + 1,
        edge,
        edge - 1,
        edge,
        ist_ms(d, 0, 0),
        ist_ms(d, 23, 59, 59) + 999,
        ist_ms(d, 14, 0),
    ]
    outside = [ist_ms(d, 0, 0) - 1, ist_ms(date(2026, 11, 13), 0, 0)]
    store = _store_with(
        "ticks", [Tick(key=f"K{i}", ts=t, ltp=float(i)) for i, t in enumerate(times + outside)]
    )
    got = list(store.iter_day(d))
    assert got == store.read_day(d)
    assert [t.key for t in got] == ["K4", "K2", "K1", "K3", "K0", "K6", "K5"]
    assert list(store.iter_day(date(2026, 11, 20))) == []
    assert list(store.iter_day(d, ["K1", "K5"])) == store.read_day(d, ["K1", "K5"])


def test_iter_day_holds_no_statement_open_between_minutes() -> None:
    """A replay writes to the database it reads: no read may pin the WAL under it."""
    d = date(2026, 11, 12)
    store = _store_with(
        "ticks", [Tick(key="A", ts=ist_ms(d, 9, 15 + i), ltp=float(i)) for i in range(3)]
    )
    ticks = store.iter_day(d)
    assert next(ticks).ltp == 0.0
    store.add(Tick(key="A", ts=ist_ms(d, 9, 17, 2), ltp=9.0))
    store.flush()
    assert [t.ltp for t in ticks] == [1.0, 2.0, 9.0]


def test_a_flush_is_one_commit() -> None:
    """The connection is in autocommit: without a BEGIN every row commits alone, and the
    live app rewrote the same pages 43 times a second."""
    conn = connect(":memory:")
    store = TickStore(conn)
    for i in range(5):
        store.add(Tick(key="A", ts=ist_ms(date(2026, 11, 12), 10, 0, i), ltp=float(i)))
    said: list[str] = []
    conn.set_trace_callback(said.append)
    assert store.flush() == 5
    conn.set_trace_callback(None)
    assert [s for s in said if s in ("BEGIN", "COMMIT")] == ["BEGIN", "COMMIT"]
    assert said[0] == "BEGIN"
    assert said[-1] == "COMMIT"
    assert not conn.in_transaction


def test_a_failed_flush_stores_none_of_its_batch_and_the_next_one_works() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    t0 = ist_ms(date(2026, 11, 12), 10, 0)
    store.add(Tick(key="A", ts=t0, ltp=1.0))
    # SQLite stores a NaN as NULL, which the price's column refuses
    store.add(Tick(key="A", ts=t0 + 1, ltp=math.nan))
    with pytest.raises(sqlite3.IntegrityError):
        store.flush()
    assert store.count() == 0
    assert not conn.in_transaction
    store.add(Tick(key="A", ts=t0 + 2, ltp=3.0))
    assert store.flush() == 1
    assert store.count() == 1


def test_minute_ends_are_each_key_s_last_tick_of_each_minute() -> None:
    d = date(2026, 11, 12)
    m = ist_ms(d, 19, 0)
    rows = [
        ("A", m - 1, 1.0),  # before the span
        ("A", m, 2.0),
        ("A", m + 59_999, 4.0),
        ("A", m + 59_999, 5.0),  # the same moment: the later row is the last
        ("B", m + 30_000, 6.0),
        ("A", m + 10_000, 3.0),  # recorded late
        ("C", m + 20_000, 9.0),  # not asked for
        ("B", m + 120_000, 7.0),  # a minute B was quiet in lies between
        ("A", m + 180_000, 8.0),  # the span's end is left out
    ]
    store = _store_with("bullion_ticks", [Tick(key=k, ts=t, ltp=p) for k, t, p in rows])
    got = store.minute_ends(["A", "B"], m, m + 180_000)
    assert [(t.key, t.ltp) for t in got] == [("B", 6.0), ("A", 5.0), ("B", 7.0)]
    assert store.minute_ends([], m, m + 180_000) == []


def test_a_minute_end_without_an_iv_follows_the_minutes_last_tick_with_one() -> None:
    d = date(2026, 11, 12)
    m = ist_ms(d, 19, 0)
    rows = [(m + 1, 1.0, 0.2), (m + 2, 2.0, 0.3), (m + 3, 3.0, None), (m + 3, 4.0, None)]
    rows += [(m + 60_000, 5.0, None), (m + 120_000, 6.0, 0.4)]  # a minute with none at all
    store = _store_with("bullion_ticks", [Tick(key="A", ts=t, ltp=p, iv=iv) for t, p, iv in rows])
    got = store.minute_ends(["A"], m, m + 180_000)
    assert [(t.ltp, t.iv) for t in got] == [(2.0, 0.3), (4.0, None), (5.0, None), (6.0, 0.4)]
    assert [t.ltp for t in store.minute_ends(["A"], m + 3, m + 60_000)] == [4.0]


@pytest.mark.parametrize(
    ("seconds", "restart", "since"),
    [
        ([0, 100, 200], 500, 0),
        ([0, 300, 600], 900, 0),  # silences of exactly the limit do not break it
        ([0, 301, 600], 700, 301),  # one just over does
        ([0, 400, 500, 900], 950, 900),  # only the last silence counts
        ([0, 100, 500], 400, 0),  # a tick from the restart on is not read
        ([0, 100], 401, None),  # stale: it stopped more than the limit before
        ([], 500, None),
    ],
)
def test_unbroken_since_the_last_long_silence(
    seconds: list[int], restart: int, since: int | None
) -> None:
    """Judged over the keys together, with a limit of 300 s."""
    d = date(2026, 11, 12)
    m = ist_ms(d, 19, 0)
    ticks = [Tick(key="AB"[i % 2], ts=m + s * 1000, ltp=1.0) for i, s in enumerate(seconds)]
    other = Tick(key="X", ts=m + 250_000, ltp=1.0)  # another key's tick fills no silence
    store = _store_with("bullion_ticks", [*ticks, other])
    got = store.unbroken_since(["A", "B"], ist_ms(d, 0, 0), m + restart * 1000, 300_000)
    assert got == (None if since is None else m + since * 1000)


def test_the_path_is_the_last_price_of_each_step_of_one_key(tmp_path: Path) -> None:
    store = TickStore(connect(tmp_path / "p.sqlite"))
    for ts, ltp in [(999, 1.0), (1_000, 10.0), (1_400, 11.0), (1_900, 12.0), (3_100, 13.0)]:
        store.add(Tick(key="K", ts=ts, ltp=ltp))
    store.add(Tick(key="OTHER", ts=1_500, ltp=99.0))
    store.add(Tick(key="K", ts=5_001, ltp=14.0))  # after the window
    store.flush()
    assert store.price_path("K", 1_000, 5_000, 1_000) == [(1_900, 12.0), (3_100, 13.0)]
    assert store.price_path("NONE", 0, 9_000, 1_000) == []


def test_bullion_paths_come_from_their_own_table(tmp_path: Path) -> None:
    conn = connect(tmp_path / "b.sqlite")
    nse, mcx = TickStore(conn), TickStore(conn, table="bullion_ticks")
    mcx.add(Tick(key="MCX_FO|1", ts=1_000, ltp=135_000.0))
    mcx.flush()
    assert mcx.price_path("MCX_FO|1", 0, 2_000, 1_000) == [(1_000, 135_000.0)]
    assert nse.price_path("MCX_FO|1", 0, 2_000, 1_000) == []


BOOK = (
    (2_950.0, 120, 2_950.1, 80),
    (2_949.9, 45, 2_950.2, 310),
    (2_949.8, 900, 2_950.3, 1),
    (2_949.7, 12, 2_950.4, 77),
    (2_949.6, 5_000_000, 0.0, 0),  # nobody offers a fifth level
)


def _share_tick(ts: int, **kw: Any) -> Tick:  # noqa: ANN401
    fields = {"close_prev": 2_940.0, "day_open": 2_945.0, "day_high": 2_961.0, "day_low": 2_938.5}
    return Tick(
        **{"key": "NSE_EQ|INE002A01018", "ts": ts, "ltp": 2_950.05, "depth": BOOK, **fields, **kw}
    )


def test_a_shares_five_levels_are_stored_and_give_its_best_bid_and_ask_back() -> None:
    d = date(2026, 12, 24)
    t = _share_tick(ist_ms(d, 10), volume=1_000, ltq=5, atp=2_949.0, tbq=9_000, tsq=8_000)
    (got,) = _store_with("share_ticks", [t]).read_day(d)

    assert got.depth == BOOK
    assert (got.bid, got.bid_qty, got.ask, got.ask_qty) == BOOK[0]
    assert (got.bid_qty5, got.ask_qty5) == (120 + 45 + 900 + 12 + 5_000_000, 80 + 310 + 1 + 77)
    assert (got.volume, got.ltq, got.atp, got.tbq, got.tsq) == (1_000, 5, 2_949.0, 9_000, 8_000)


def test_a_shares_day_candle_is_stored_when_it_changes() -> None:
    """The feed repeats it on every tick; a tick that says nothing new stores nothing."""
    d = date(2026, 12, 24)
    t0 = ist_ms(d, 10)
    ticks = [_share_tick(t0), _share_tick(t0 + 1), _share_tick(t0 + 2, day_high=2_970.0)]
    got = _store_with("share_ticks", ticks).read_day(d)

    assert [t.day_high for t in got] == [2_961.0, None, 2_970.0]
    assert [t.day_low for t in got] == [2_938.5, None, None]
    assert [t.close_prev for t in got] == [2_940.0, None, None]


def test_a_shares_auction_is_stored_as_it_was_sent() -> None:
    d = date(2026, 12, 24)
    t0 = ist_ms(d, 9, 5)
    ticks = [_share_tick(t0, iep=2_952.0, ieq=1_250, ref_price=2_940.0), _share_tick(t0 + 1)]
    got = _store_with("share_ticks", ticks).read_day(d)
    assert [(t.iep, t.ieq, t.ref_price) for t in got] == [
        (2_952.0, 1_250, 2_940.0),
        (None, None, None),
    ]


def test_a_share_with_no_book_reads_back_without_one() -> None:
    d = date(2026, 12, 24)
    (got,) = _store_with("share_ticks", [_share_tick(ist_ms(d, 10), depth=None)]).read_day(d)
    assert (got.depth, got.bid, got.ask) == (None, None, None)


@pytest.mark.parametrize(
    ("key", "table"),
    [
        ("NSE_INDEX|Nifty 50", "ticks"),
        ("NSE_FO|1", "ticks"),
        ("NSE_EQ|INE002A01018", "share_ticks"),
        ("MCX_FO|495213", "bullion_ticks"),
        ("CT|XAUUSD", "bullion_ticks"),
    ],
)
def test_each_segments_ticks_have_a_table(key: str, table: TickTable) -> None:
    assert table_for(key) == table


def test_a_days_rows_go_on_from_a_mark_without_one_missed_or_twice() -> None:
    conn = connect(":memory:")
    store = TickStore(conn)
    d = date(2026, 11, 12)
    store.add(Tick(key="A", ts=ist_ms(date(2026, 11, 11), 15), ltp=0.5))  # the day before
    store.add(Tick(key="A", ts=ist_ms(d, 9, 15, 1), ltp=1.0))
    store.flush()
    mark = store.mark()
    store.add(Tick(key="A", ts=ist_ms(d, 9, 15, 2), ltp=2.0))
    store.add(Tick(key="B", ts=ist_ms(d, 9, 15, 0), ltp=3.0))  # late, and still new
    store.flush()

    assert [t.ltp for t in store.iter_day(d, upto=mark)] == [1.0]
    new, mark = store.read_new(d, mark)
    assert [t.ltp for t in new] == [2.0, 3.0]
    assert store.read_new(d, mark) == ([], mark)

    # the morning's move empties the table, and SQLite counts its rows from 1 again
    conn.execute("DELETE FROM ticks")
    store.add(Tick(key="A", ts=ist_ms(d, 9, 16), ltp=4.0))
    store.flush()
    assert store.mark() < mark
    assert [t.ltp for t in store.read_new(d, mark)[0]] == [4.0]


@pytest.mark.parametrize("table", ["ticks", "share_ticks"])
def test_a_column_the_file_has_not_got_yet_reads_as_none(table: TickTable) -> None:
    """The file of an app of an earlier build, read by this one (`replay_follow`)."""
    conn = connect(":memory:")
    lacks = "rho" if table == "ticks" else "ref_price"
    store = TickStore(conn, table=table)
    d = date(2026, 11, 12)
    store.add(Tick(key="A", ts=ist_ms(d, 9, 15), ltp=1.0, volume=7))
    store.flush()
    conn.execute(f"ALTER TABLE {table} DROP COLUMN {lacks}")

    earlier = TickStore(conn, table=table)

    for got in (
        earlier.read_day(d),
        list(earlier.iter_key(d, "A")),
        earlier.read_new(d, 0)[0],
    ):
        assert [(t.ltp, t.volume, getattr(t, lacks)) for t in got] == [(1.0, 7, None)]


def test_the_last_tick_from_before_a_moment() -> None:
    store = TickStore(connect(":memory:"))
    d = date(2026, 11, 12)
    store.add(Tick(key="A", ts=ist_ms(date(2026, 11, 10), 15, 29), ltp=1.0))
    store.add(Tick(key="A", ts=ist_ms(d, 9, 15), ltp=2.0))
    store.flush()
    before = store.last_before(d, "A")
    assert before is not None
    assert before.ltp == 1.0  # of the last day that has one, not the day's own
    assert store.last_before(d, "B") is None
