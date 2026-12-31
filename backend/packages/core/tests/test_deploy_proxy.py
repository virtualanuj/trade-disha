"""The live app by a name of its own, behind a proxy (docs/deploy.md, Part 5): the real
`deploy/mac/proxy.sh` and `announce.sh` with stand-ins for the Mac's own programs, and the real
`deploy/proxy/Caddyfile` where the proxy it is for is installed."""

from __future__ import annotations

import http.server
import json
import os
import plistlib
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.client import HTTPSConnection
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT

MAC = REPO_ROOT / "deploy" / "mac"
CADDYFILE = REPO_ROOT / "deploy" / "proxy" / "Caddyfile"
LABEL = "com.tradedisha.test-proxy"
on_a_mac = pytest.mark.skipif(sys.platform != "darwin", reason="the scripts are for a Mac")
with_caddy = pytest.mark.skipif(shutil.which("caddy") is None, reason="the proxy is not installed")

# launchd: the services it runs are the files in `running`
LAUNCHCTL = """#!/bin/bash
name="${2##*/}"
case "$1" in
print) [[ -f "$STAND_IN/running/$name" ]] ;;
bootout) rm "$STAND_IN/running/$name" ;;
bootstrap) touch "$STAND_IN/running/$(basename "$3" .plist)" ;;
esac
"""
# the app on its port answers as told; the proxy, while it runs, passes the question on
CURL = """#!/bin/bash
case "$*" in
*http://127.0.0.1:*/api/health*) printf %s "$(cat "$STAND_IN/health")" ;;
*https://*) [[ -f "$STAND_IN/running/com.tradedisha.test-proxy.proxy" ]] ;;
esac
"""
NOTHING_LISTENS = "#!/bin/bash\nexit 1\n"


def script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def until(true: Callable[[], bool], what: str) -> None:
    end = time.monotonic() + 15
    while not true():
        assert time.monotonic() < end, what
        time.sleep(0.05)


class Home:
    """A live home whose app answers, on a Mac of stand-ins."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.home = tmp, tmp / "home"
        self.agents = tmp / "Library" / "LaunchAgents"
        (tmp / "running").mkdir()
        self.home.mkdir()
        self.sign_in("true", answers="401")
        for name, text in {
            "launchctl": LAUNCHCTL,
            "curl": CURL,
            "nc": NOTHING_LISTENS,
            "caddy": "#!/bin/bash\n",
        }.items():
            script(tmp / "bin" / name, text)

    def sign_in(self, setting: str, answers: str) -> None:
        (self.home / ".env").write_text(
            f"TRADEDISHA_BIND_PORT=8123\nTRADEDISHA_SIGN_IN={setting}\n"
        )
        (self.tmp / "health").write_text(answers)

    def proxy(self, *args: str, **env: str) -> tuple[int, str]:
        done = subprocess.run(
            [str(MAC / "proxy.sh"), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=60,
            env={
                "PATH": f"{self.tmp / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
                "HOME": str(self.tmp),
                "STAND_IN": str(self.tmp),
                "TRADEDISHA_HOME": str(self.home),
                "TRADEDISHA_SERVICE": LABEL,
                "WAIT": "3",
                **env,
            },
        )
        return done.returncode, done.stdout

    def running(self) -> set[str]:
        return {p.name for p in (self.tmp / "running").iterdir()}


@pytest.fixture
def home(tmp_path: Path) -> Home:
    return Home(tmp_path)


@on_a_mac
@pytest.mark.parametrize(
    ("setting", "answers"),
    [
        pytest.param("false", "200", id="off"),
        pytest.param("true", "200", id="set, and the app not yet started again"),
        pytest.param("false", "401", id="on until the next start"),
        pytest.param("true", "000", id="the app does not answer"),
    ],
)
def test_an_app_without_the_sign_in_is_not_put_on_the_network(
    home: Home, setting: str, answers: str
) -> None:
    home.sign_in(setting, answers)
    code, said = home.proxy("install")
    assert code != 0, said
    assert home.running() == set()
    assert not home.agents.exists()


@on_a_mac
@pytest.mark.parametrize("site", ["example.com", "a b.local", "x|y.local", "x.local:port"])
def test_only_a_name_the_home_network_can_find_is_taken(home: Home, site: str) -> None:
    code, _ = home.proxy("install", SITE=site)
    assert code != 0
    assert home.running() == set()


@on_a_mac
def test_a_port_in_use_is_said_and_nothing_is_started(home: Home) -> None:
    script(home.tmp / "bin" / "nc", "#!/bin/bash\n")
    code, said = home.proxy("install")
    assert code != 0
    assert "port" in said
    assert home.running() == set()


@on_a_mac
def test_the_two_services_are_put_in_and_taken_out(home: Home) -> None:
    code, said = home.proxy("install", SITE="trial.local:8443", HTTP_PORT="8088")
    assert code == 0, said
    assert home.running() == {f"{LABEL}.proxy", f"{LABEL}.name"}

    proxy = plistlib.loads((home.agents / f"{LABEL}.proxy.plist").read_bytes())
    assert proxy["Label"] == f"{LABEL}.proxy"
    given = proxy["EnvironmentVariables"]
    assert given["TRADEDISHA_SITE"] == "trial.local:8443"
    assert given["TRADEDISHA_APP_PORT"] == "8123"
    assert given["TRADEDISHA_HTTP_PORT"] == "8088"
    assert Path(given["XDG_DATA_HOME"]).is_relative_to(home.home / "proxy")
    config = home.home / "proxy" / "Caddyfile"
    assert str(config) in proxy["ProgramArguments"]
    assert config.read_text() == CADDYFILE.read_text()

    name = plistlib.loads((home.agents / f"{LABEL}.name.plist").read_bytes())
    program = [str(home.home / "proxy" / "announce.sh"), "trial.local", "8443"]
    assert name["ProgramArguments"][-3:] == program
    # its certificates' key signs for any site a device that trusts it opens
    assert (home.home / "proxy").stat().st_mode & 0o077 == 0

    assert home.proxy("install", SITE="trial.local:8443")[0] == 0, "a second time"
    code, said = home.proxy("uninstall")
    assert code == 0, said
    assert home.running() == set()
    assert list(home.agents.iterdir()) == []


@on_a_mac
def test_the_sign_in_turned_off_behind_the_proxy_is_warned_of(home: Home) -> None:
    assert home.proxy("install")[0] == 0
    assert "WARNING" not in home.proxy("status")[1]
    home.sign_in("false", answers="200")
    assert "WARNING" in home.proxy("status")[1]


# -- the name on the network ---------------------------------------------------------------

# a VPN's route comes first and has no address of the home network
NETSTAT = """#!/bin/bash
echo "default 10.5.0.2 UGScg utun4"
echo "default 192.168.1.1 UGScIg en0"
"""
IPCONFIG = """#!/bin/bash
[[ "$2" == en0 && -s "$STAND_IN/address" ]] && cat "$STAND_IN/address"
"""
DNS_SD = """#!/bin/bash
echo "$$ $*" >>"$STAND_IN/announced"
exec sleep 60
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@on_a_mac
def test_the_name_follows_the_macs_address(tmp_path: Path) -> None:
    for name, text in {"netstat": NETSTAT, "ipconfig": IPCONFIG, "dns-sd": DNS_SD}.items():
        script(tmp_path / "bin" / name, text)
    address, log = tmp_path / "address", tmp_path / "announced"
    address.write_text("192.168.1.12\n")
    log.touch()

    def announced() -> list[tuple[int, str]]:
        lines = [line.split() for line in log.read_text().splitlines()]
        return [(int(words[0]), words[-1]) for words in lines]

    env = {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "STAND_IN": str(tmp_path), "EVERY": "0.1"}
    process = subprocess.Popen([str(MAC / "announce.sh"), "trial.local", "443"], env=env)
    try:
        until(lambda: len(announced()) == 1, "it is announced")
        first, at = announced()[0]
        assert at == "192.168.1.12"

        address.write_text("192.168.1.40\n")
        until(lambda: len(announced()) == 2, "the new address is announced")
        second, at = announced()[1]
        assert at == "192.168.1.40"
        assert not alive(first)

        address.write_text("")  # off the network
        until(lambda: not alive(second), "an address it no longer has is taken back")
        address.write_text("192.168.1.40\n")
        until(lambda: len(announced()) == 3, "back on the network, it is announced again")
        third = announced()[2][0]
    finally:
        process.terminate()
        process.wait(timeout=10)
    until(lambda: not alive(third), "nothing is announced once it has stopped")


# -- the proxy itself ----------------------------------------------------------------------


class Echo(http.server.BaseHTTPRequestHandler):
    """The app's place: it answers with the headers it was asked with."""

    def do_GET(self) -> None:
        body = json.dumps({k.lower(): v for k, v in self.headers.items()}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def _app() -> Iterator[int]:
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Echo) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server.server_port
        server.shutdown()


@with_caddy
def test_the_proxy_tells_the_app_who_asked_and_by_what_name(tmp_path: Path) -> None:
    port = free_port()
    with _app() as app:
        env = {
            **os.environ,
            "TRADEDISHA_SITE": f"localhost:{port}",
            "TRADEDISHA_APP_PORT": str(app),
            "TRADEDISHA_HTTP_PORT": str(free_port()),
            "XDG_DATA_HOME": str(tmp_path / "data"),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
        }
        run = ["caddy", "run", "--adapter", "caddyfile", "--config", str(CADDYFILE)]
        with (tmp_path / "log").open("w") as log:
            process = subprocess.Popen(run, env=env, stdout=log, stderr=log)
        root = tmp_path / "data" / "caddy" / "pki" / "authorities" / "local" / "root.crt"

        def ask() -> dict[str, str]:
            conn = HTTPSConnection(
                "localhost", port, timeout=5, context=ssl.create_default_context(cafile=str(root))
            )
            # what a visitor says of itself is not passed on as true
            conn.request("GET", "/api/up", headers={"X-Forwarded-For": "203.0.113.7"})
            found: dict[str, str] = json.loads(conn.getresponse().read())
            conn.close()
            return found

        def answers() -> bool:
            try:
                return bool(ask())
            except OSError:
                return False

        try:
            until(answers, "the proxy answers")
            told = ask()
        finally:
            process.terminate()
            process.wait(timeout=20)
    assert told["host"] == f"localhost:{port}"
    assert told["x-forwarded-proto"] == "https"
    assert told["x-forwarded-for"] in ("127.0.0.1", "::1")


@with_caddy
@pytest.mark.parametrize("site", ["tradedisha.local", "trade.example.com"])
def test_one_file_does_for_the_home_network_and_a_server(tmp_path: Path, site: str) -> None:
    env = {**os.environ, "TRADEDISHA_SITE": site, "XDG_DATA_HOME": str(tmp_path)}
    done = subprocess.run(
        ["caddy", "adapt", "--validate", "--adapter", "caddyfile", "--config", str(CADDYFILE)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert site in done.stdout
    assert "127.0.0.1:8000" in done.stdout
