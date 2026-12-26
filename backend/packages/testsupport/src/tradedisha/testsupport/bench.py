"""What each app costs to run: CPU, memory, disk and latency, side by side (spec §13.6).

    uv run python -m tradedisha.testsupport.bench fixture          # once: copy the recording
    uv run python -m tradedisha.testsupport.bench run              # every app, replayed
    uv run python -m tradedisha.testsupport.bench attach           # an app already running
    uv run python -m tradedisha.testsupport.bench docker           # the smallest server

`run` builds each app's bundle into `data/bench/dist/` (never `dist/`, which a live app may
be running from) and replays the same recorded stretch through each, in a home folder of its
own with no credentials: at market speed (`steady`) and flat out (`flat`). A replay leaves out
the broker's socket, the backfill and the tick writes; `attach` measures those on a live app,
and only reads from it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as ws_connect

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.store.db import connect, transaction
from tradedisha.core.store.ticks import TABLE_COLS
from tradedisha.testsupport.apps import PACKAGES
from tradedisha.testsupport.bench_usage import (
    Usage,
    container_usage,
    listening_pid,
    network_in,
    process_usage,
)

REPO = PACKAGES.parents[1]
BENCH = REPO / "data" / "bench"
DIST = BENCH / "dist"
APPS = ("full", "nse", "shares", "bullion")
PORT = 8011
MB = 1_000_000

# The stretch recorded by the full app without a gap: both markets open, from the moment the
# feed connected (each key's first tick carries its previous close).
FIXTURE_DAY = date(2026, 12, 18)
FIXTURE_FROM = "10:23:30"
FIXTURE_TO = "12:49:00"

# a step of the server search passes within these (spec §13.2), p95 in ms
BUDGETS = {"loop_lag": 20.0, "in_to_out": 50.0, "in_to_out_mcx": 50.0}
MEMORY_STEPS_MB = (128, 192, 256, 384, 512, 768, 1024)
CPU_STEPS = (1.0, 0.5, 0.25)


def say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


# -- the recording ----------------------------------------------------------------


def window_ms(day: date, start: str, end: str) -> tuple[int, int]:
    """[start, end) of an IST day's `HH:MM:SS` times, epoch ms."""
    lo, hi = (
        ist_to_ms(datetime.combine(day, datetime.strptime(t, "%H:%M:%S").time(), tzinfo=IST))
        for t in (start, end)
    )
    return lo, hi


def make_fixture(source: Path, dest: Path, span: tuple[int, int]) -> dict[str, int]:
    """Copy the span's ticks and the saved parameters from a recorded database (opened
    read-only) into a new one; rows per table. Nothing else is copied: no login, no
    credential, no trade."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    for old in (dest, *(dest.with_name(dest.name + s) for s in ("-wal", "-shm"))):
        old.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    out = connect(dest)
    counts: dict[str, int] = {}
    try:
        for table, wanted in TABLE_COLS.items():
            # a database not opened since a newer column came simply lacks it
            have = {r[1] for r in src.execute(f"PRAGMA table_info({table})")}
            cols = tuple(c for c in wanted if c in have)
            if not cols:  # recorded before the table was
                continue
            rows = src.execute(
                f"SELECT {', '.join(cols)} FROM {table} WHERE ts >= ? AND ts < ?"
                " ORDER BY ts, rowid",
                span,
            )
            counts[table] = _copy(out, table, cols, rows)
        cols = ("version", "tag", "created_ts", "source", "reverted_from", "params_json")
        rows = src.execute(f"SELECT {', '.join(cols)} FROM config_versions ORDER BY version")
        counts["config_versions"] = _copy(out, "config_versions", cols, rows)
        out.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        out.close()
        src.close()
    return counts


def _copy(
    out: sqlite3.Connection, table: str, cols: Sequence[str], rows: Iterator[tuple[object, ...]]
) -> int:
    with transaction(out):
        out.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            rows,
        )
    return int(out.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


# -- what a run measured ----------------------------------------------------------


@dataclass
class Hop:
    """One latency hop over a run: the median of its minutes' p95, and the worst sample."""

    p95: float
    worst: float
    n: int


@dataclass
class Result:
    app: str
    mode: str  # steady | flat | live | docker
    keys: int
    seconds: float  # measured, start-up and warm-up left out
    cpu_s: float
    memory: int  # the middle of the samples
    memory_peak: int  # since the process started
    disk_written: int  # while measured
    disk_written_total: int  # since the process started
    startup_s: float | None = None
    startup_cpu_s: float | None = None
    instructions: int | None = None
    network_in: int | None = None
    ws_bytes: int | None = None  # sent to one page
    market_s: float | None = None  # the recorded time a flat run played
    caps: str = ""
    hops: dict[str, Hop] = field(default_factory=dict)

    @property
    def cpu_percent(self) -> float:
        """Of one core."""
        return 100 * self.cpu_s / self.seconds if self.seconds else 0.0


def summarise_hops(minutes: Sequence[dict[str, Any]]) -> dict[str, Hop]:
    """`/api/metrics` read once a minute: each hop that had samples."""
    seen: dict[str, list[dict[str, Any]]] = {}
    for m in minutes:
        for h in m["last_1m"]:
            if h["n"]:
                seen.setdefault(h["hop"], []).append(h)
    return {
        name: Hop(
            p95=round(statistics.median(h["p95"] for h in hs), 1),
            worst=round(max(h["max"] for h in hs), 1),
            n=sum(h["n"] for h in hs),
        )
        for name, hs in seen.items()
    }


def watch(app: str, mode: str, base: str, usage: Callable[[], Usage], minutes: int) -> Result:
    """Measure a running app for whole minutes: its counters every 10 s, its latency each
    minute. It only reads."""
    samples: list[int] = []
    metrics: list[dict[str, Any]] = []
    with httpx.Client(base_url=base, timeout=30) as http:
        first, began = usage(), time.monotonic()
        for step in range(1, minutes * 6 + 1):
            time.sleep(max(0.0, began + step * 10 - time.monotonic()))
            samples.append(usage().memory)
            if step % 6 == 0:
                metrics.append(http.get("/api/metrics").raise_for_status().json())
        last, seconds = usage(), time.monotonic() - began
        health = http.get("/api/health").raise_for_status().json()
    return Result(
        app=app,
        mode=mode,
        keys=sum(c["subscribed"] for c in health["connections"]),
        seconds=seconds,
        cpu_s=last.cpu_s - first.cpu_s,
        memory=int(statistics.median(samples)),
        memory_peak=last.memory_peak,
        disk_written=last.disk_written - first.disk_written,
        disk_written_total=last.disk_written,
        instructions=_less(last.instructions, first.instructions),
        hops=summarise_hops(metrics),
    )


def _less(last: int | None, first: int | None) -> int | None:
    return None if last is None or first is None else last - first


# -- replaying the recording through a bundle ----------------------------------------


def build(app: str) -> Path:
    """The app's bundle with its libraries, under `data/bench/dist/`."""
    say(f"-- building {app}")
    env = os.environ | {"TRADEDISHA_DIST": str(DIST)}
    subprocess.run([str(REPO / "scripts" / "build.sh"), app], check=True, env=env)
    return DIST / app


def make_home(bundle: Path, home: Path) -> None:
    """A home folder for one run: the bundle's config files and the recording, which the
    run writes its own rows into. No `.env`."""
    shutil.copytree(bundle / "config", home / "config", dirs_exist_ok=True)
    shutil.copytree(BENCH / "fixture", home / "data", dirs_exist_ok=True)


def replay_env(app: str, speed: float, port: int) -> dict[str, str]:
    """All the settings a run has: the side markets are played too, as an app reads them
    live (the NSE app for its macro votes)."""
    return {
        "TRADEDISHA_APP": app,
        "TRADEDISHA_FEED_PROVIDER": "replay",
        "TRADEDISHA_REPLAY_DATE": FIXTURE_DAY.isoformat(),
        "TRADEDISHA_REPLAY_SPEED": str(speed),
        "TRADEDISHA_REPLAY_BULLION": "true",
        "TRADEDISHA_REPLAY_SHARES": "true",
        "TRADEDISHA_DB_PATH": "data/bench.sqlite",
        "TRADEDISHA_BIND_PORT": str(port),
        "TRADEDISHA_RELOAD": "false",
        "TRADEDISHA_SERVE_FRONTEND": "true",
    }


@contextlib.contextmanager
def running(app: str, bundle: Path, speed: float) -> Iterator[subprocess.Popen[bytes]]:
    """The bundle's app on `PORT`, in a home of its own that goes when it stops."""
    with tempfile.TemporaryDirectory(prefix="tradedisha-bench-") as tmp:
        home = Path(tmp)
        make_home(bundle, home)
        env = replay_env(app, speed, PORT) | {
            "PATH": os.environ["PATH"],
            "TRADEDISHA_HOME": str(home),
            "TRADEDISHA_FRONTEND_DIST": str(bundle / "web"),
        }
        with (home / "out.log").open("wb") as log:
            proc = subprocess.Popen(
                [str(bundle / ".venv" / "bin" / "tradedisha")],
                cwd=home,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        try:
            yield proc
        except Exception:
            say((home / "out.log").read_text(encoding="utf-8", errors="replace")[-4000:])
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def wait_ready(base: str, alive: Callable[[], bool], timeout: float = 120) -> None:
    """Until the app answers: it does so only once its feed has started."""
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if not alive():
            raise RuntimeError("the app stopped while starting")
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(f"{base}/api/health", timeout=5).is_success:
                return
        time.sleep(0.05)
    raise TimeoutError(f"no answer from {base} in {timeout:.0f} s")


class Page:
    """One open page's WebSocket: takes every frame and counts its bytes."""

    def __init__(self, port: int) -> None:
        self.received = 0
        self._ws = ws_connect(f"ws://127.0.0.1:{port}/ws", max_size=None, open_timeout=30)
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        with contextlib.suppress(WebSocketException, OSError):
            for frame in self._ws:
                self.received += len(frame)

    @property
    def open(self) -> bool:
        return self._thread.is_alive()

    def close(self) -> None:
        with contextlib.suppress(WebSocketException, OSError):
            self._ws.close()


def steady(app: str, bundle: Path, minutes: int, warm_up_s: int = 60) -> Result:
    """The recording at market speed with one page open, measured after a warm-up."""
    base = f"http://127.0.0.1:{PORT}"
    began = time.monotonic()
    with running(app, bundle, 1) as proc:
        wait_ready(base, lambda: proc.poll() is None)
        startup_s, startup = time.monotonic() - began, process_usage(proc.pid)
        page = Page(PORT)
        try:
            time.sleep(warm_up_s)
            before = page.received
            result = watch(app, "steady", base, lambda: process_usage(proc.pid), minutes)
            if not page.open:
                raise RuntimeError("the page's socket closed during the run")
            sent = page.received - before
        finally:
            page.close()
        return replace(result, startup_s=startup_s, startup_cpu_s=startup.cpu_s, ws_bytes=sent)


def flat(app: str, bundle: Path, market_s: float) -> Result:
    """The whole recording as fast as the app takes it, no page open."""
    base = f"http://127.0.0.1:{PORT}"
    with running(app, bundle, 0) as proc, httpx.Client(base_url=base, timeout=120) as http:
        wait_ready(base, lambda: proc.poll() is None)
        first, began = process_usage(proc.pid), time.monotonic()
        memory = []
        while True:
            time.sleep(0.1)
            memory.append(process_usage(proc.pid).memory)
            health = http.get("/api/health").raise_for_status().json()
            if health["feed"]["state"] == "disconnected":  # the recording has ended
                break
        last, seconds = process_usage(proc.pid), time.monotonic() - began
    return Result(
        app=app,
        mode="flat",
        keys=sum(c["subscribed"] for c in health["connections"]),
        seconds=seconds,
        cpu_s=last.cpu_s - first.cpu_s,
        memory=int(statistics.median(memory)),
        memory_peak=last.memory_peak,
        disk_written=last.disk_written - first.disk_written,
        disk_written_total=last.disk_written,
        instructions=_less(last.instructions, first.instructions),
        market_s=market_s,
    )


def fixture_span() -> tuple[int, int]:
    return window_ms(FIXTURE_DAY, FIXTURE_FROM, FIXTURE_TO)


def need_fixture() -> None:
    if not (BENCH / "fixture" / "bench.sqlite").is_file():
        raise SystemExit("no recording yet: run the `fixture` command first")


def copy_recording(source: Path) -> None:
    """The recorded stretch and its day's instrument files into `data/bench/fixture/`."""
    dest = BENCH / "fixture"
    for row in make_fixture(source, dest / "bench.sqlite", fixture_span()).items():
        say(f"{row[0]}: {row[1]:,} rows")
    for name in ("instruments", "mcx-instruments"):
        file = f"{name}-{FIXTURE_DAY.isoformat()}.json.gz"
        shutil.copy2(source.parent / file, dest / file)


def run_all(apps: Sequence[str], modes: Sequence[str], minutes: int, runs: int) -> list[Result]:
    """Every run in turn, never two at once; the apps alternate, so a slow spell of the
    machine does not fall on one of them."""
    need_fixture()
    bundles = {app: build(app) for app in apps}
    for bundle in bundles.values():
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        subprocess.run(["uv", "sync", "--quiet"], cwd=bundle, check=True, env=env)
    lo, hi = fixture_span()
    results = []
    for mode in modes:
        for _ in range(runs):
            for app in apps:
                say(f"-- {mode}: {app}")
                results.append(
                    steady(app, bundles[app], minutes)
                    if mode == "steady"
                    else flat(app, bundles[app], (hi - lo) / 1000)
                )
    return results


@contextlib.contextmanager
def awake() -> Iterator[None]:
    """Keep a Mac from sleeping through a run: a sleep reads as minutes of loop lag."""
    if sys.platform != "darwin":
        yield
        return
    proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    try:
        yield
    finally:
        proc.terminate()


# -- the smallest server ------------------------------------------------------------


def within_budget(r: Result) -> bool:
    """The run kept the latency budgets (spec §13.2), having measured the loop's."""
    return "loop_lag" in r.hops and all(
        r.hops[name].p95 <= most for name, most in BUDGETS.items() if name in r.hops
    )


def smallest[T](steps: Sequence[T], passes: Callable[[T], bool]) -> T | None:
    """The first step that passes, smallest first; None when none does."""
    return next((s for s in steps if passes(s)), None)


def build_image(app: str, bundle: Path) -> str:
    """A Linux image of the bundle with a home holding the recording."""
    tag = f"tradedisha-bench-{app}"
    with tempfile.TemporaryDirectory(prefix="tradedisha-image-") as tmp:
        stage = Path(tmp)
        shutil.copytree(bundle, stage / "bundle", ignore=shutil.ignore_patterns(".venv"))
        make_home(bundle, stage / "home")
        dockerfile = REPO / "scripts" / "bench.Dockerfile"
        subprocess.run(
            ["docker", "build", "--quiet", "-f", str(dockerfile), "-t", tag, str(stage)],
            check=True,
        )
    return tag


def capped(app: str, tag: str, memory_mb: int, cpus: float, minutes: int) -> Result | None:
    """A steady run in a container with that much memory (no swap) and CPU. None when it
    was killed, or never came up."""
    # every address of the container, which only this machine's own port below reaches
    open_to_host = {"TRADEDISHA_BIND_HOST": "0.0.0.0", "TRADEDISHA_OPEN_BIND": "true"}
    env = replay_env(app, 1, 8000) | open_to_host
    cmd = ["docker", "run", "-d", "-p", f"127.0.0.1:{PORT}:8000", f"--cpus={cpus}"]
    cmd += [f"--memory={memory_mb}m", f"--memory-swap={memory_mb}m"]
    for key, value in env.items():
        cmd += ["-e", f"{key}={value}"]
    box = _output([*cmd, tag]).strip()
    base = f"http://127.0.0.1:{PORT}"
    began = time.monotonic()
    try:
        wait_ready(base, lambda: _inspect(box, "{{.State.Running}}") == "true")
        startup_s = time.monotonic() - began
        startup = container_usage(box, _output)
        page = Page(PORT)
        try:
            time.sleep(30)
            result = watch(app, "docker", base, lambda: container_usage(box, _output), minutes)
        finally:
            page.close()
    except (RuntimeError, TimeoutError, httpx.HTTPError, subprocess.CalledProcessError) as exc:
        killed = _inspect(box, "{{.State.OOMKilled}}") == "true"
        say(f"   {'out of memory' if killed else f'failed: {exc}'}")
        return None
    finally:
        subprocess.run(["docker", "rm", "-f", box], check=False, capture_output=True)
    caps = f"{memory_mb} MB, {cpus:g} CPU"
    return replace(result, caps=caps, startup_s=startup_s, startup_cpu_s=startup.cpu_s)


def _inspect(box: str, template: str) -> str:
    return _output(["docker", "inspect", "-f", template, box]).strip()


def search(apps: Sequence[str], minutes: int) -> list[Result]:
    """Per app: the least memory that passes with one CPU, then the least CPU with it."""
    need_fixture()
    _output(["docker", "info"])  # fail now when Docker is not running
    results: list[Result] = []
    for app in apps:
        tag = build_image(app, build(app))

        def passes(memory_mb: int, cpus: float, app: str = app, tag: str = tag) -> bool:
            say(f"-- docker: {app}, {memory_mb} MB, {cpus:g} CPU")
            r = capped(app, tag, memory_mb, cpus, minutes)
            if r is None:
                return False
            results.append(r)
            ok = within_budget(r)
            say(f"   {'passed' if ok else 'over the latency budget'}")
            return ok

        memory = smallest(MEMORY_STEPS_MB, lambda m: passes(m, CPU_STEPS[0]))
        if memory is None:
            say(f"{app}: no step passed (its image, {tag}, is kept)")
            continue
        cpu = CPU_STEPS[0]
        for less in CPU_STEPS[1:]:
            if not passes(memory, less):
                break
            cpu = less
        say(f"{app}: smallest that passed: {memory} MB, {cpu:g} CPU")
        _output(["docker", "rmi", tag])
    return results


def attach(port: int, minutes: int) -> Result:
    """Measure the app running on `port`, the live feed included."""
    pid = listening_pid(port)
    base = f"http://127.0.0.1:{port}"
    app = httpx.get(f"{base}/api/health", timeout=30).raise_for_status().json()["app"]
    before = network_in(pid)
    result = watch(app, "live", base, lambda: process_usage(pid), minutes)
    return replace(result, network_in=_less(network_in(pid), before))


# -- the table ----------------------------------------------------------------------


def _mb(n: float | None) -> str:
    return "-" if n is None else f"{n / MB:,.1f}" if n < 10 * MB else f"{n / MB:,.0f}"


def _num(v: float | None, places: int = 1) -> str:
    return "-" if v is None else f"{v:,.{places}f}"


def _hop(r: Result, *names: str) -> str:
    """The worst p95 of the hops named that the run has."""
    found = [r.hops[n].p95 for n in names if n in r.hops]
    return _num(max(found)) if found else "-"


ROWS: tuple[tuple[str, Callable[[Result], str]], ...] = (
    # a replay subscribes every MCX option strike at once, so its count says nothing
    ("Keys subscribed", lambda r: str(r.keys) if r.mode == "live" else "-"),
    ("Start-up, s", lambda r: _num(r.startup_s)),
    ("Start-up CPU, s", lambda r: _num(r.startup_cpu_s)),
    ("CPU, % of one core", lambda r: _num(r.cpu_percent)),
    ("CPU s per market hour", lambda r: _num(_per_market_hour(r))),
    ("Times faster than real time", lambda r: _num(r.market_s and r.market_s / r.seconds, 0)),
    ("Instructions, billion", lambda r: _num(r.instructions and r.instructions / 1e9)),
    ("Memory, MB", lambda r: _mb(r.memory)),
    ("Peak memory since start, MB", lambda r: _mb(r.memory_peak)),
    ("Disk written, MB a minute", lambda r: _mb(r.disk_written * 60 / r.seconds)),
    ("Disk written since start, MB", lambda r: _mb(r.disk_written_total)),
    ("Received, MB an hour", lambda r: _mb(r.network_in and r.network_in * 3600 / r.seconds)),
    ("Sent to one page, MB an hour", lambda r: _mb(r.ws_bytes and r.ws_bytes * 3600 / r.seconds)),
    ("Event-loop lag p95, ms", lambda r: _hop(r, "loop_lag")),
    ("Tick to frame sent p95, ms", lambda r: _hop(r, "in_to_out", "in_to_out_mcx")),
)


def _per_market_hour(r: Result) -> float:
    return r.cpu_s * 3600 / (r.market_s or r.seconds)


def table(results: Sequence[Result]) -> str:
    """One column per run, as Markdown; a row nothing measured is left out."""
    heads = [" ".join(filter(None, (r.app, r.mode, r.caps))) for r in results]
    lines = [f"| | {' | '.join(heads)} |", "|---|" + "---:|" * len(results)]
    for label, cell in ROWS:
        cells = [cell(r) for r in results]
        if any(c != "-" for c in cells):
            lines.append(f"| {label} | {' | '.join(cells)} |")
    return "\n".join(lines)


def save(results: Sequence[Result], name: str) -> Path:
    """The results with the commit and the machine, under `data/bench/results/`."""
    commit = _output(["git", "-C", str(REPO), "describe", "--always", "--dirty"]).strip()
    body = {
        "at": datetime.now(tz=IST).isoformat(timespec="seconds"),
        "commit": commit,
        "machine": f"{platform.platform()} {platform.machine()}, {os.cpu_count()} cores",
        "results": [asdict(r) for r in results],
    }
    path = BENCH / "results" / f"{datetime.now(tz=IST):%Y%m%d-%H%M%S}-{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return path


def _output(cmd: Sequence[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def report(results: Sequence[Result], name: str) -> None:
    say("\n" + table(results))
    say(f"\nsaved {save(results, name)}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    copy = sub.add_parser("fixture", help="copy the recorded stretch the runs replay")
    copy.add_argument("--db", type=Path, default=REPO / "data" / "live.sqlite")
    run = sub.add_parser("run", help="replay it through each app and compare them")
    run.add_argument("--modes", nargs="+", choices=("steady", "flat"), default=["steady", "flat"])
    run.add_argument("--minutes", type=int, default=10, help="measured in a steady run")
    run.add_argument("--runs", type=int, default=1, help="times to repeat each run")
    docker = sub.add_parser("docker", help="find the smallest server each app runs on")
    docker.add_argument("--minutes", type=int, default=3, help="measured in each step")
    for p in (run, docker):
        p.add_argument("--apps", nargs="+", choices=APPS, default=list(APPS))
    live = sub.add_parser("attach", help="measure an app already running (reads only)")
    live.add_argument("--port", type=int, default=8000)
    live.add_argument("--minutes", type=int, default=10)
    args = parser.parse_args(argv)
    if args.command == "fixture":
        copy_recording(args.db)
        return 0
    with awake():
        if args.command == "run":
            results = run_all(args.apps, args.modes, args.minutes, args.runs)
        elif args.command == "docker":
            results = search(args.apps, args.minutes)
        else:
            results = [attach(args.port, args.minutes)]
    report(results, args.command)
    return 0


if __name__ == "__main__":
    sys.exit(main())
