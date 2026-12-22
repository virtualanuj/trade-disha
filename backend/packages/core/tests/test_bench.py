"""The benchmark's own parts (spec §13.6): the recording it copies, the counters it reads,
its table and its pass rule. The runs themselves are `make bench`."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore, TickTable
from tradedisha.testsupport import bench
from tradedisha.testsupport.bench import Hop, Result
from tradedisha.testsupport.bench_usage import parse_cgroup

DAY = date(2026, 12, 18)


def result(**over: object) -> Result:
    base: dict[str, object] = {
        "app": "nse",
        "mode": "steady",
        "keys": 60,
        "seconds": 600.0,
        "cpu_s": 30.0,
        "memory": 120_000_000,
        "memory_peak": 400_000_000,
        "disk_written": 6_000_000,
        "disk_written_total": 9_000_000,
    }
    return Result(**(base | over))  # type: ignore[arg-type]


def test_the_fixture_holds_the_span_and_the_parameters_and_no_credentials(tmp_path: Path) -> None:
    lo, hi = bench.window_ms(DAY, "10:00:00", "11:00:00")
    source = tmp_path / "live.sqlite"
    conn = connect(source)
    tables: tuple[TickTable, ...] = ("ticks", "bullion_ticks")
    for table in tables:
        store = TickStore(conn, table=table)
        for i, ts in enumerate((lo - 1, lo, hi - 1, hi)):
            store.add(Tick(key=f"K{i}", ts=ts, ltp=float(i), close_prev=5.0))
        store.flush()
    conn.execute("INSERT INTO config_versions VALUES (7, 'mine', 1, 'edit', NULL, '{}')")
    conn.execute("INSERT INTO sessions VALUES (1, 'tok-9f3', 1, 2)")
    conn.execute(
        "INSERT INTO ctrader_credentials (client_secret, saved_at, source)"
        " VALUES ('tok-9f3', 1, 'saved')"
    )
    conn.close()

    counts = bench.make_fixture(source, tmp_path / "out" / "bench.sqlite", (lo, hi))

    assert counts == {"ticks": 2, "bullion_ticks": 2, "config_versions": 1}
    out = connect(tmp_path / "out" / "bench.sqlite")
    assert [t.key for t in TickStore(out).read_day(DAY)] == ["K1", "K2"]
    assert out.execute("SELECT version, tag FROM config_versions").fetchone()[0] == 7
    names = [r[0] for r in out.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    filled = {n for n in names if out.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]}
    # `users` holds only the row its migration makes: the owner, with no phone
    want = {"ticks", "bullion_ticks", "config_versions", "schema_versions", "users"}
    assert filled - {"sqlite_sequence"} == want
    assert [tuple(r) for r in out.execute("SELECT id, phone FROM users")] == [(1, None)]
    assert b"tok-9f3" not in (tmp_path / "out" / "bench.sqlite").read_bytes()


def test_hops_take_the_middle_minute_and_the_worst_sample() -> None:
    def minute(p95: float, most: float, n: int = 10) -> dict[str, object]:
        return {"last_1m": [{"hop": "loop_lag", "n": n, "p95": p95, "max": most}]}

    hops = bench.summarise_hops([minute(2, 9), minute(3, 400), minute(50, 60), minute(0, 0, n=0)])
    assert hops == {"loop_lag": Hop(p95=3, worst=400, n=30)}


@pytest.mark.parametrize(
    ("hops", "ok"),
    [
        ({"loop_lag": 20.0, "in_to_out": 50.0}, True),
        ({"loop_lag": 20.1, "in_to_out": 10.0}, False),
        ({"loop_lag": 5.0, "in_to_out_mcx": 51.0}, False),
        ({"loop_lag": 5.0, "bullion_eval_lag": 10_000.0}, True),  # it has no budget
        ({"in_to_out": 5.0}, False),  # nothing measured the loop
    ],
)
def test_a_step_passes_within_the_latency_budgets(hops: dict[str, float], ok: bool) -> None:
    r = result(hops={k: Hop(p95=v, worst=v, n=1) for k, v in hops.items()})
    assert bench.within_budget(r) is ok


def test_the_smallest_step_that_passes() -> None:
    tried: list[int] = []

    def passes(step: int) -> bool:
        tried.append(step)
        return step >= 512

    assert bench.smallest((256, 512, 1024), passes) == 512
    assert tried == [256, 512]  # no larger step is run
    assert bench.smallest((1, 2), passes) is None


def test_the_table_has_a_column_a_run_and_only_measured_rows() -> None:
    flat = result(app="full", mode="flat", seconds=20.0, cpu_s=18.0, market_s=7200.0)
    lines = bench.table([result(), flat]).splitlines()
    assert lines[0] == "| | nse steady | full flat |"
    rows = {c[1].strip(): [x.strip() for x in c[2:-1]] for c in (ln.split("|") for ln in lines)}
    assert rows["CPU, % of one core"] == ["5.0", "90.0"]
    assert rows["CPU s per market hour"] == ["180.0", "9.0"]
    assert rows["Times faster than real time"] == ["-", "360"]
    assert rows["Peak memory since start, MB"] == ["400", "400"]
    assert rows["Disk written, MB a minute"] == ["0.6", "18"]
    assert "Event-loop lag p95, ms" not in rows


def test_a_cgroups_files() -> None:
    got = parse_cgroup(
        "usage_usec 2500000\nuser_usec 2000000\n",
        "anon 100\nfile 900\nkernel 20\n",
        "1234\n",
        "254:0 rbytes=5 wbytes=70 rios=1\n254:16 rbytes=0 wbytes=30 rios=0\n",
    )
    assert (got.cpu_s, got.memory, got.memory_peak, got.disk_written) == (2.5, 120, 1234, 100)
    assert got.instructions is None


def test_a_replay_has_no_credentials_in_its_environment() -> None:
    env = bench.replay_env("bullion", 1, 8011)
    assert env["TRADEDISHA_FEED_PROVIDER"] == "replay"
    assert not [k for k in env if "UPSTOX" in k or "CTRADER" in k]
