"""What `make try` starts (spec §2.1): the real `scripts/try.sh` on a made-up recording, with
stand-ins for the programs it starts, which write down the settings they were given."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the script clones files (cp -c)")

DAY = "2026-12-24"
# uv, as far as the script uses it: the app's name is the real tool's, the backend writes down its
# settings and runs until it is stopped, and what is copied from the recording is left out
UV = """#!/bin/bash
case "$*" in
*app_name*) exec "$STAND_IN_PYTHON" -m tradedisha.core.tools.app_name "${@: -1}" ;;
"run tradedisha" | "run watchfiles"*)
    env | grep '^TRADEDISHA_' >"$STARTED.part" && mv "$STARTED.part" "$STARTED"
    exec sleep 60 ;;
esac
"""
# the backend answers once it has started
CURL = """#!/bin/bash
for _ in $(seq 200); do [[ -f "$STARTED" ]] && exit 0; sleep 0.05; done
exit 1
"""
PROGRAMS = {
    "uv": UV,
    "curl": CURL,
    "npx": "#!/bin/bash\nexit 0\n",  # the page is closed at once, which ends the trial
    "date": f"#!/bin/bash\necho {DAY}\n",
}


class Trial:
    """A home with one recorded day, and `make try` on it."""

    def __init__(self, tmp: Path) -> None:
        self.home, self.bin, self.started = tmp / "recorded", tmp / "bin", tmp / "started"
        self.scratch = tmp / "scratch"
        self.scratch.mkdir()
        self.bin.mkdir()
        for name, text in PROGRAMS.items():
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        data = self.home / "data"
        for table in ("ticks", "bullion_ticks", "share_ticks"):
            (data / "live.days" / table).mkdir(parents=True)
            (data / "live.days" / table / f"{DAY}.parquet").touch()
        self.days = data / "live.days"
        (data / "live.sqlite").touch()
        (data / f"instruments-{DAY}.json.gz").touch()

    def run(self, app: str, **given: str) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("TRADEDISHA_")}
        env |= {
            "PATH": f"{self.bin}:{env['PATH']}",
            "TMPDIR": str(self.scratch),
            "TRADEDISHA_RECORDED_HOME": str(self.home),
            "STAND_IN_PYTHON": sys.executable,
            "STARTED": str(self.started),
            "APP": app,
        }
        script = REPO_ROOT / "scripts" / "try.sh"
        return subprocess.run(
            ["/bin/bash", str(script)],
            env=env | given,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def settings(self, app: str, **given: str) -> dict[str, str]:
        """The `TRADEDISHA_` settings the app was started with."""
        done = self.run(app, **given)
        assert done.returncode == 0, done.stderr
        lines = self.started.read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines)


@pytest.fixture
def trial(tmp_path: Path) -> Trial:
    return Trial(tmp_path)


@pytest.mark.parametrize("live", [False, True], ids=["a day", "live"])
@pytest.mark.parametrize(
    ("app", "plays"),
    [
        ("full", True),
        ("nse,bullion", True),
        ("bullion,shares", True),
        ("nse", True),  # its view reads USD/INR, crude, gold and silver
        ("nse,shares", True),
        ("shares", False),
    ],
)
def test_the_mcx_ticks_are_played_when_the_app_reads_them(
    trial: Trial, app: str, plays: bool, live: bool
) -> None:
    if live:  # today is not in a day file yet
        for file in trial.days.glob(f"*/{DAY}.parquet"):
            file.unlink()
    started = trial.settings(app, **({"LIVE": "1"} if live else {"DAY": DAY}))
    assert started["TRADEDISHA_FEED_PROVIDER"] == "replay"
    assert started["TRADEDISHA_REPLAY_DATE"] == DAY
    assert (started.get("TRADEDISHA_REPLAY_BULLION") == "true") is plays


def test_a_day_without_mcx_ticks_is_played_without_them(trial: Trial) -> None:
    (trial.days / "bullion_ticks" / f"{DAY}.parquet").unlink()
    assert "TRADEDISHA_REPLAY_BULLION" not in trial.settings("nse,bullion", DAY=DAY)


@pytest.mark.parametrize("typed", ["nse,bullion", "bullion,nse", " nse, bullion"])
def test_a_list_has_its_one_name_and_its_own_settings_file(trial: Trial, typed: str) -> None:
    (trial.home / ".env").write_text("TRADEDISHA_MCX_CLOSE=23:30\n", encoding="utf-8")
    (trial.home / ".env.nse-bullion").write_text("TRADEDISHA_MCX_CLOSE=23:55\n", encoding="utf-8")
    started = trial.settings(typed, DAY=DAY)
    assert started["TRADEDISHA_APP"] == "nse,bullion"
    assert started["TRADEDISHA_MCX_CLOSE"] == "23:55"


@pytest.mark.parametrize(
    ("typed", "why"),
    [("nse,nope", "no app 'nope'"), ("full,nse", "'full' has every app in it already")],
)
def test_an_app_that_cannot_run_is_refused_before_anything_is_made(
    trial: Trial, typed: str, why: str
) -> None:
    done = trial.run(typed, DAY=DAY)
    assert done.returncode == 1
    assert why in done.stderr
    assert not trial.started.exists()
    assert list(trial.scratch.iterdir()) == []


def test_the_home_made_for_a_trial_is_removed_at_its_end(trial: Trial) -> None:
    trial.settings("full", DAY=DAY)
    assert list(trial.scratch.iterdir()) == []
