"""A release that fails leaves the app and its data as they were (spec §2.5): the real
`deploy/mac/live.sh` on a throwaway home, releasing a small stand-in for the app."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing, suppress
from pathlib import Path
from typing import Any, TypedDict, Unpack

import pytest

from tradedisha.core.config import REPO_ROOT

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="the script is for a Mac (launchd, clones of files)"
)

# What a release of the stand-in does is in the plan.json it was built with. Each start writes
# down the data it found, before it changes any.
APP = """
import http.server, json, os, signal, socketserver, sqlite3, sys, time
from pathlib import Path

home = Path(os.environ["TRADEDISHA_HOME"])
plan = json.loads((Path(__file__).parent / "plan.json").read_text())
data, pid_file = home / "data", home / "running.pid"

def runs(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True

beside = pid_file.exists() and runs(int(pid_file.read_text()))
pid_file.write_text(str(os.getpid()))
with (home / "pids").open("a") as f:
    f.write(f"{os.getpid()}\\n")
if plan["then"] == "hang":  # it takes a while to end once told to
    signal.signal(signal.SIGTERM, lambda *_: (time.sleep(1.5), os._exit(0)))
if plan["then"] == "never ends":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
db = sqlite3.connect(data / "live.sqlite", isolation_level=None)
db.execute("ATTACH ? AS recorded", (str(data / "live.recorded.sqlite"),))
db.execute("PRAGMA main.journal_mode=WAL")
db.execute("PRAGMA recorded.journal_mode=WAL")
version = db.execute("SELECT version FROM schema_versions").fetchone()[0]
found = {
    "trades": db.execute("SELECT * FROM trades ORDER BY id").fetchall(),
    "ticks": db.execute("SELECT * FROM recorded.ticks ORDER BY ts").fetchall(),
    "days": {p.name: p.read_text() for p in sorted((data / "live.days" / "ticks").iterdir())},
}
start = {"release": plan["name"], "version": version, "beside": beside, "found": found}
with (home / "starts.jsonl").open("a") as f:
    f.write(json.dumps(start) + "\\n")
if version > plan["version"]:
    sys.exit("the database is newer than this build")
if plan["changes"]:
    db.execute("UPDATE trades SET price = price * 100")
    db.execute("DELETE FROM recorded.ticks WHERE ts = 1")
    db.execute("INSERT INTO recorded.ticks VALUES (99, 0)")
    (data / "live.days" / "ticks" / "2026-12-24.parquet").write_text("rewritten")
    (data / "live.days" / "ticks" / "2026-12-25.parquet").write_text("new")
db.execute("UPDATE schema_versions SET version = ?", (plan["version"],))
if plan["then"] == "die":
    sys.exit("it cannot start")
if plan["then"] != "answer":
    while True:
        time.sleep(60)
db.execute("INSERT INTO trades (price) VALUES (7)")  # still in the WAL when it is stopped

class Up(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"open_markets": []}')

    def log_message(self, *_):
        pass

# not HTTPServer: it asks for the machine's name before it listens, which can take seconds
socketserver.TCPServer.allow_reuse_address = True
socketserver.TCPServer(("127.0.0.1", int(os.environ["STAND_IN_PORT"])), Up).serve_forever()
"""
RUN = """#!/usr/bin/env bash
cd "$(dirname "${BASH_SOURCE[0]}")"
exec uv run --no-sync tradedisha
"""
BUILD = """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
out="$TRADEDISHA_DIST/$1"
mkdir -p "$out"
if grep -q '"build": "fails"' plan.json; then echo "it does not build" >&2; exit 1; fi
cp app.py run.sh plan.json "$out/"
printf 'app: %s\\ncommit: %s\\n' "$1" "$(git rev-parse --short HEAD)" >"$out/MANIFEST"
"""
# uv, as far as the script and a bundle use it; the app is its child, as uv's own is
UV = """#!/bin/bash
case "$*" in
*app_name*) echo "${@: -1} ${@: -1}" ;;
"run --no-sync tradedisha") "$STAND_IN_PYTHON" -I app.py ;;
"sync --quiet")
    if [[ -f plan.json ]] && grep -q '"build": "no libraries"' plan.json; then
        echo "a library is not to be had" >&2
        exit 1
    fi ;;
esac
"""


# launchd, as far as `install` asks it: it knows the one service of the test, and any agent is taken
LAUNCHCTL = """#!/bin/bash
if [[ "$1" == print ]]; then [[ "$2" == */com.tradedisha.test-* ]]; fi
"""


class Plan(TypedDict, total=False):
    """What a release of the stand-in does."""

    version: int  # the schema it brings the database to
    changes: bool  # it changes rows and day files as it starts
    then: str  # answer, die, hang or never ends
    build: str  # works, fails or no libraries


USUAL: Plan = {"version": 1, "changes": False, "then": "answer", "build": "works"}


class Found(TypedDict):
    trades: list[list[float]]
    ticks: list[list[float]]
    days: dict[str, str]


class Start(TypedDict):
    release: str
    version: int
    beside: bool  # another release's process was still there
    found: Found


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Mac:
    """A live home with data, and a working folder whose commits are released on it."""

    def __init__(self, tmp: Path) -> None:
        self.home, self.dev, self.tmp = tmp / "home", tmp / "dev", tmp
        port = free_port()
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("TRADEDISHA_", "GIT_"))}
        self.env = {
            **kept,
            "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(tmp),
            "GIT_AUTHOR_NAME": "Dev",
            "GIT_AUTHOR_EMAIL": "dev@example.invalid",
            "GIT_COMMITTER_NAME": "Dev",
            "GIT_COMMITTER_EMAIL": "dev@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "TRADEDISHA_HOME": str(self.home),
            "TRADEDISHA_SERVICE": f"com.tradedisha.test-{port}",
            "STAND_IN_PORT": str(port),
            "STAND_IN_PYTHON": sys.executable,
            "WAIT": "10",  # a start takes seconds beside the other tests
            "STOP_WAIT": "4",
        }
        script(tmp / "bin" / "uv", UV)
        script(tmp / "bin" / "npm", "#!/bin/bash\n")
        self._data(port)
        self._source()

    def _data(self, port: int) -> None:
        days = self.home / "data" / "live.days" / "ticks"
        days.mkdir(parents=True)
        (days / "2026-12-24.parquet").write_text("as recorded")
        (self.home / ".env").write_text(
            f"TRADEDISHA_BIND_PORT={port}\nTRADEDISHA_DB_PATH=data/live.sqlite\n"
        )
        with closing(sqlite3.connect(self.home / "data" / "live.sqlite")) as db:
            db.executescript(
                "CREATE TABLE schema_versions (module TEXT, version INTEGER);"
                "INSERT INTO schema_versions VALUES ('core', 1);"
                "CREATE TABLE trades (id INTEGER PRIMARY KEY, price REAL);"
                "INSERT INTO trades (price) VALUES (1), (2);"
            )
        with closing(sqlite3.connect(self.home / "data" / "live.recorded.sqlite")) as db:
            db.executescript(
                "CREATE TABLE ticks (ts INTEGER, ltp REAL); INSERT INTO ticks VALUES (1, 5), (2, 6)"
            )

    def _source(self) -> None:
        origin = self.tmp / "origin.git"
        self.git("init", "--quiet", "--bare", "-b", "main", str(origin), at=self.tmp)
        shutil.copytree(REPO_ROOT / "deploy" / "mac", self.dev / "deploy" / "mac")
        script(self.dev / "scripts" / "build.sh", BUILD)
        script(self.dev / "run.sh", RUN)
        (self.dev / "app.py").write_text(APP)
        for lock in ("backend/uv.lock", "frontend/package-lock.json", "CHANGELOG.md"):
            (self.dev / lock).parent.mkdir(exist_ok=True)
            (self.dev / lock).write_text("")
        self.git("init", "--quiet", "-b", "main")
        self.git("remote", "add", "origin", str(origin))

    def git(self, *args: str, at: Path | None = None) -> str:
        done = subprocess.run(
            ["git", "-C", str(at or self.dev), *args],
            capture_output=True,
            text=True,
            check=True,
            env=self.env,
        )
        return done.stdout.strip()

    def live(self, *args: str, answer: str = "", **env: str) -> tuple[int, str]:
        """The script, as `make` runs it: its exit code and what it said."""
        done = subprocess.run(
            [str(self.dev / "deploy" / "mac" / "live.sh"), *args],
            input=answer,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            env={**self.env, **env},
            timeout=60,
        )
        return done.returncode, done.stdout

    def commit(self, name: str, **plan: Unpack[Plan]) -> str:
        """A commit whose release starts as told; pushed, so the page could ask for it."""
        plan = {**USUAL, **plan}
        (self.dev / "plan.json").write_text(json.dumps({"name": name, **plan}))
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", name)
        self.git("push", "--quiet", "origin", "main")
        return self.git("rev-parse", "HEAD")

    def release(self, name: str, **plan: Unpack[Plan]) -> tuple[int, str]:
        self.commit(name, **plan)
        return self.live("release")

    def starts(self) -> list[Start]:
        lines = (self.home / "starts.jsonl").read_text().splitlines()
        return [json.loads(line) for line in lines]

    def releases(self) -> list[str]:
        """The name each release was committed under, the oldest first."""
        found = sorted((self.home / "releases").iterdir())
        return [json.loads((p / "full" / "plan.json").read_text())["name"] for p in found]

    def runs(self) -> str:
        """The release `current` points at, which answers."""
        assert self.live("status")[1].count('{"open_markets": []}') == 1
        name: str = json.loads((self.home / "current" / "plan.json").read_text())["name"]
        return name

    def app(self) -> str:
        """The app that runs: its bundle's folder in the release."""
        return (self.home / "current").readlink().name

    def id(self) -> str:
        """The release that runs, by its folder's name."""
        return (self.home / "current").readlink().parent.name

    def told(self) -> dict[str, Any]:
        """What the page is told of the updates."""
        found: dict[str, Any] = json.loads((self.home / "updates.json").read_text())
        return found

    def roll_back_from_the_page(self) -> None:
        """The button pressed, and the updater's next look."""
        asked = {
            "kind": "rollback",
            "release": self.told()["rollback"]["release"],
            "at_ms": int(time.time() * 1000),
        }
        (self.home / "requests" / "rollback.json").write_text(json.dumps(asked))
        code, said = self.live("tick")
        assert code == 0, said

    def set_aside(self) -> list[str]:
        """The releases the data kept in `before` belongs to."""
        kept = sorted((self.home / "before").glob("*")) if (self.home / "before").exists() else []
        said = [(p / "RELEASE").read_text().splitlines()[0] for p in kept]
        plans = [self.home / s.removeprefix("release: ") / "plan.json" for s in said]
        return [json.loads(p.read_text())["name"] for p in plans]

    def end(self) -> None:
        """No process of the stand-in is left, whatever the script made of them."""
        pids = self.home / "pids"
        for pid in pids.read_text().split() if pids.exists() else []:
            with suppress(ProcessLookupError):
                os.kill(int(pid), signal.SIGKILL)


@pytest.fixture
def mac(tmp_path: Path) -> Iterator[Mac]:
    made = Mac(tmp_path)
    try:
        code, said = made.release("one")
        assert code == 0, said
        yield made
    finally:
        made.end()


# what release "one" leaves: the trade it made is still in the WAL
AS_IT_WAS: Found = {
    "trades": [[1, 1], [2, 2], [3, 7]],
    "ticks": [[1, 5], [2, 6]],
    "days": {"2026-12-24.parquet": "as recorded"},
}
CHANGED: Found = {
    "trades": [[1, 100], [2, 200], [3, 700], [4, 7]],
    "ticks": [[2, 6], [99, 0]],
    "days": {"2026-12-24.parquet": "rewritten", "2026-12-25.parquet": "new"},
}


@pytest.mark.parametrize(
    ("version", "then"),
    [
        pytest.param(2, "die", id="the schema changed"),
        pytest.param(1, "die", id="only rows changed"),
        pytest.param(2, "hang", id="it neither answers nor ends at once"),
    ],
)
def test_a_release_that_does_not_start_leaves_the_data_as_it_was(
    mac: Mac, version: int, then: str
) -> None:
    code, said = mac.release("two", version=version, changes=True, then=then)
    assert code == 1
    assert said.splitlines()[-1] == (
        "the new release did not start; the one before runs again, on its database as it was"
    )
    assert [s["release"] for s in mac.starts()] == ["one", "two", "one"]
    assert mac.starts()[-1] == {
        "release": "one",
        "version": 1,
        "beside": False,
        "found": AS_IT_WAS,
    }
    assert mac.runs() == "one"
    assert mac.releases() == ["one"]
    assert mac.set_aside() == []


def test_the_page_is_told_of_a_release_put_back(mac: Mac) -> None:
    wanted = mac.commit("two", version=2, changes=True, then="die")
    request = {"commit": wanted, "at_ms": int(time.time() * 1000)}
    (mac.home / "requests" / "upgrade.json").write_text(json.dumps(request))
    code, said = mac.live("tick")
    assert code == 0, said
    action = json.loads((mac.home / "updates.json").read_text())["action"]
    assert (action["kind"], action["state"]) == ("upgrade", "failed")
    assert action["message"].endswith("the one before runs again, on its database as it was")
    assert mac.starts()[-1]["found"] == AS_IT_WAS
    assert not (mac.home / ".lock").exists()


@pytest.mark.parametrize("version", [1, 2])
def test_a_release_that_cannot_be_stopped_is_left_alone_and_the_data_kept(
    mac: Mac, version: int
) -> None:
    code, said = mac.release("two", version=version, changes=True, then="never ends")
    assert code == 1
    kept = next((mac.home / "before").iterdir())
    assert str(kept) in said.splitlines()[-1]
    assert [s["release"] for s in mac.starts()] == ["one", "two"]  # no second app beside it
    assert (kept / "live.days" / "ticks" / "2026-12-24.parquet").read_text() == "as recorded"

    mac.end()  # by hand, and then the way back
    code, said = mac.live("rollback", "--restore", answer="y\n")
    assert code == 0, said
    assert mac.runs() == "one"
    assert mac.starts()[-1]["found"] == AS_IT_WAS
    assert mac.set_aside() == ["two"]


def test_the_data_from_before_a_change_is_kept_until_the_next_good_release(mac: Mac) -> None:
    code, said = mac.release("two", version=2, changes=True)
    assert code == 0, said
    assert (mac.runs(), mac.set_aside()) == ("two", ["one"])
    code, said = mac.release("three", version=2, then="die")
    assert code == 1
    assert (mac.runs(), mac.set_aside()) == ("two", ["one"])
    code, said = mac.release("four", version=2)
    assert code == 0, said
    assert (mac.runs(), mac.set_aside()) == ("four", [])


def test_a_release_that_changes_no_table_keeps_no_data(mac: Mac) -> None:
    code, said = mac.release("two")
    assert code == 0, said
    assert (mac.runs(), mac.set_aside()) == ("two", [])
    assert mac.starts()[-1]["found"] == AS_IT_WAS
    code, said = mac.live("rollback")  # needs none: the earlier build opens the database
    assert code == 0, said
    assert mac.runs() == "one"
    assert len(mac.starts()[-1]["found"]["trades"]) == len(AS_IT_WAS["trades"]) + 1


def test_without_a_copy_of_the_data_there_is_no_switch(mac: Mac) -> None:
    (mac.home / "before").write_text("a file where the folder goes")
    code, said = mac.release("two", version=2, changes=True)
    assert code == 1
    assert "could not be set aside" in said.splitlines()[-1]
    assert [s["release"] for s in mac.starts()] == ["one", "one"]
    assert mac.starts()[-1]["found"] == AS_IT_WAS
    assert mac.runs() == "one"


def test_going_back_past_a_change_puts_the_data_back_when_told_to(mac: Mac) -> None:
    code, said = mac.release("two", version=2, changes=True)
    assert code == 0, said

    code, said = mac.live("rollback")
    assert code == 1
    assert "RESTORE=1" in said.splitlines()[-1]
    assert mac.runs() == "two"

    code, said = mac.live("rollback", "--restore", answer="n\n", YES="1")
    assert code == 1
    assert "is lost" in said
    assert mac.runs() == "two"
    code, _ = mac.live("rollback", "--restore", YES="1")  # nobody there to answer
    assert (code, mac.runs()) == (1, "two")

    code, said = mac.live("rollback", "--restore", answer="y\n")
    assert code == 0, said
    assert mac.runs() == "one"
    assert mac.starts()[-1]["found"] == AS_IT_WAS

    assert mac.set_aside() == ["two"]  # what it replaced, so this is undone the same way
    code, said = mac.live("rollback", "--restore", answer="y\n")
    assert code == 0, said
    assert mac.runs() == "two"
    assert mac.starts()[-1]["found"] == CHANGED


def test_the_page_goes_back_to_the_app_that_ran_before(mac: Mac) -> None:
    mac.commit("two")
    code, said = mac.live("release", "HEAD", "nse")
    assert code == 0, said
    assert (mac.runs(), mac.app()) == ("two", "nse")
    mac.roll_back_from_the_page()
    assert mac.told()["action"] is None  # nothing failed
    assert (mac.runs(), mac.app()) == ("one", "full")


def test_a_named_release_without_the_app_that_runs_goes_back_as_it_last_ran(mac: Mac) -> None:
    one = mac.id()
    mac.commit("two")
    mac.live("release", "HEAD", "nse")
    code, said = mac.live("rollback", one)
    assert code == 0, said
    assert (mac.runs(), mac.app()) == ("one", "full")


def test_a_release_built_for_both_apps(mac: Mac) -> None:
    """By name it keeps the app that runs; from the page it is what ran before."""
    one = mac.id()
    for app in ("nse", "full"):  # both were built in it, and full ran last
        code, said = mac.live("app", app)
        assert code == 0, said
    mac.commit("two")
    mac.live("release", "HEAD", "nse")
    code, said = mac.live("rollback", one)
    assert code == 0, said
    assert (mac.runs(), mac.app()) == ("one", "nse")

    mac.commit("three")
    mac.live("release", "HEAD", "full")
    mac.roll_back_from_the_page()
    assert (mac.runs(), mac.app()) == ("one", "nse")


def test_a_release_that_is_not_there_is_not_gone_back_to(mac: Mac) -> None:
    code, said = mac.live("rollback", "20200101-000000-abcdef0")
    assert code == 1
    assert said.splitlines()[-1] == "no earlier release to go back to (live.sh list)"
    assert [s["release"] for s in mac.starts()] == ["one"]  # and nothing was stopped


def test_with_nothing_kept_there_is_nothing_to_put_back(mac: Mac) -> None:
    code, said = mac.live("rollback", "--restore", answer="y\n")
    assert code == 1
    assert "no data is kept" in said
    assert mac.runs() == "one"


@pytest.mark.parametrize("build", ["fails", "no libraries"])
def test_a_build_that_fails_leaves_nothing_behind(mac: Mac, build: str) -> None:
    code, _ = mac.release("two", build=build)
    assert code != 0
    assert mac.releases() == ["one"]
    assert [s["release"] for s in mac.starts()] == ["one"]
    assert not (mac.home / ".lock").exists()
    assert mac.runs() == "one"


def test_the_updater_of_a_home_with_its_own_service_name_acts_on_that_service(mac: Mac) -> None:
    """Two live homes on one Mac: an updater told its home alone would take the usual name, and
    stop and start the other home's app."""
    script(mac.tmp / "bin" / "launchctl", LAUNCHCTL)
    name = mac.env["TRADEDISHA_SERVICE"]
    agents = mac.tmp / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (agents / f"{name}.plist").touch()  # the app is a service already, and is left as it is
    code, said = mac.live("install")
    assert code == 0, said

    agent = plistlib.loads((agents / f"{name}.updates.plist").read_bytes())
    assert agent["Label"] == f"{name}.updates"
    *command, what = agent["ProgramArguments"]
    assert what == "tick"
    given = agent["EnvironmentVariables"] | {"HOME": str(mac.tmp)}  # launchd's own, and no more
    done = subprocess.run(
        [*command, "status"], env=given, capture_output=True, text=True, check=True, timeout=60
    )
    assert f"(the service {name})" in done.stdout
    assert f"updater: the service {name}.updates" in done.stdout
