"""The updater's side of the seam (spec §2.6): what `deploy/mac/updates.py` writes for the app,
against a throwaway repository standing in for the source, and that the app reads it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.updates import Updates, read_updates

SCRIPT = REPO_ROOT / "deploy" / "mac" / "updates.py"
WHO = {
    "GIT_AUTHOR_NAME": "Dev",
    "GIT_AUTHOR_EMAIL": "dev@example.invalid",
    "GIT_COMMITTER_NAME": "Dev",
    "GIT_COMMITTER_EMAIL": "dev@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}
CHANGELOG = """# Changelog

## [Unreleased]

### Added

- An App pane.

## [2.1.1] - 2026-12-28

Day files.

## [2.1.0] - 2026-12-01

Older.
"""


def git(where: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(where), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **WHO},
    )
    return done.stdout.strip()


def commit(where: Path, title: str, file: str = "notes.txt") -> str:
    path = where / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(title)
    git(where, "add", "-A")
    git(where, "commit", "--quiet", "-m", title)
    return git(where, "rev-parse", "HEAD")


class Home:
    """A live home with a source, a developer's copy of it and the clone releases are built in."""

    def __init__(self, tmp: Path) -> None:
        self.home = tmp / "home"
        self.origin = tmp / "origin.git"
        self.dev = tmp / "dev"
        self.build = self.home / "build"
        (self.home / "releases").mkdir(parents=True)
        subprocess.run(
            ["git", "init", "--quiet", "--bare", "-b", "main", str(self.origin)], check=True
        )
        subprocess.run(["git", "init", "--quiet", "-b", "main", str(self.dev)], check=True)
        git(self.dev, "remote", "add", "origin", str(self.origin))
        (self.dev / "CHANGELOG.md").write_text(CHANGELOG)
        self.first = commit(self.dev, "The first commit")
        git(self.dev, "tag", "release-2.1.1")
        git(self.dev, "push", "--quiet", "--tags", "origin", "main")
        subprocess.run(
            ["git", "clone", "--quiet", str(self.origin), str(self.build)],
            check=True,
            env={**os.environ, **WHO},
        )

    def push(self, title: str, file: str = "notes.txt") -> str:
        made = commit(self.dev, title, file)
        git(self.dev, "push", "--quiet", "origin", "main")
        return made

    def release(self, name: str, commit_: str, *, previous: str = "", schema: str = "") -> None:
        """A release that ran: its bundle, and its record as live.sh writes it."""
        folder = self.home / "releases" / name
        (folder / "nse").mkdir(parents=True)
        (folder / "nse" / "run.sh").write_text("#!/bin/sh\n")
        (folder / "RELEASE").write_text(
            f"commit: {commit_}\nswitched: 2026-12-28T05:57:58Z to releases/{name}/nse\n"
            f"previous: {previous}\nschema-before: {schema}\nschema-after: {schema}\n"
        )
        link = self.home / "current"
        link.unlink(missing_ok=True)
        link.symlink_to(f"releases/{name}/nse")

    def run(self, *args: str) -> str:
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stderr
        return done.stdout

    def check(self) -> Updates:
        self.run(
            "check",
            *("--home", str(self.home)),
            *("--build", str(self.build)),
            *("--db", str(self.home / "none.sqlite")),
        )
        read = read_updates(self.home / "updates.json")
        assert read is not None  # the app reads what the updater wrote
        return read


@pytest.fixture
def live(tmp_path: Path) -> Home:
    made = Home(tmp_path)
    made.release("20261228-100000-aaaaaaa", made.first)
    return made


def test_nothing_waits_when_the_source_has_what_runs(live: Home) -> None:
    said = live.check()
    assert (len(said.available), said.ahead, said.target, said.error) == (0, 0, None, None)
    assert said.state() == "none"
    assert said.running is not None
    assert (said.running.commit, said.running.version) == (live.first[:7], "2.1.1")
    assert abs(said.checked_ms - time.time() * 1000) < 60_000


def test_a_pushed_commit_waits_with_its_title_and_is_the_target(live: Home) -> None:
    live.push("One more")
    newest = live.push("And another")
    said = live.check()
    assert [c.title for c in said.available] == ["And another", "One more"]
    assert said.available[0].author == "Dev"
    assert (said.target, said.ahead, said.migrates) == (newest, 0, False)
    assert said.can_upgrade()
    assert said.state() == "available"


def test_a_commit_not_pushed_does_not_wait(live: Home) -> None:
    commit(live.dev, "Not pushed")
    assert not live.check().available


def test_an_update_with_a_migration_says_so(live: Home) -> None:
    live.push("A new table", "backend/packages/core/src/x/store/migrations/014_new.sql")
    assert live.check().migrates is True


def test_no_upgrade_over_commits_the_source_lacks(live: Home) -> None:
    """Forwards only: a release of an unpushed commit is not replaced by the source's main,
    which would take that commit away."""
    local = commit(live.build, "Released, not pushed")
    live.release("20261228-110000-bbbbbbb", local, previous="releases/20261228-100000-aaaaaaa/nse")
    said = live.check()
    assert (said.ahead, len(said.available), said.target) == (1, 0, None)

    live.push("Meanwhile, on the source")
    said = live.check()
    assert [c.title for c in said.available] == ["Meanwhile, on the source"]
    assert (said.ahead, said.target) == (1, None)
    assert not said.can_upgrade()


def test_the_version_counts_the_commits_past_the_last_release(live: Home) -> None:
    second = live.push("One more")
    git(live.build, "fetch", "--quiet", "origin", "main")
    live.release("20261228-110000-bbbbbbb", second)
    running = live.check().running
    assert running is not None
    assert running.version == "2.1.1 + 1 commit"


def test_the_history_is_the_releases_that_ran_with_what_each_brought(live: Home) -> None:
    live.push("One more")
    newest = live.push("And another")
    git(live.build, "fetch", "--quiet", "origin", "main")
    live.release("20261228-110000-bbbbbbb", newest, previous="releases/20261228-100000-aaaaaaa/nse")
    # built, never switched to: no release
    never = live.home / "releases" / "20261228-120000-ccccccc"
    never.mkdir()
    (never / "RELEASE").write_text(f"commit: {newest}\n")
    said = live.check()
    assert [(h.release, list(h.titles)) for h in said.history] == [
        ("20261228-110000-bbbbbbb", ["And another", "One more"]),
        ("20261228-100000-aaaaaaa", ["The first commit"]),
    ]


def test_the_changelog_is_the_unreleased_part_and_the_last_release(live: Home) -> None:
    said = live.check()
    assert [(s.name, s.date) for s in said.changelog] == [
        ("Unreleased", None),
        ("2.1.1", "2026-12-28"),
    ]
    assert said.changelog[0].text == "### Added\n\n- An App pane."


def test_the_way_back_is_the_release_before_unless_the_database_changed(live: Home) -> None:
    assert live.check().rollback is None  # nothing ran before
    second = live.push("One more")
    git(live.build, "fetch", "--quiet", "origin", "main")
    before = "releases/20261228-100000-aaaaaaa/nse"
    live.release("20261228-110000-bbbbbbb", second, previous=before)
    back = live.check().rollback
    assert back is not None
    assert (back.release, back.commit) == ("20261228-100000-aaaaaaa", live.first[:7])

    # the database is not as that release left it
    record = live.home / "releases" / "20261228-100000-aaaaaaa" / "RELEASE"
    record.write_text(record.read_text().replace("schema-after: ", "schema-after: core:12"))
    assert live.check().rollback is None


def test_a_source_that_is_not_reached_says_so_and_keeps_what_is_known(live: Home) -> None:
    live.push("One more")
    live.check()
    git(live.build, "remote", "set-url", "origin", str(live.home / "gone.git"))
    said = live.check()
    assert said.error is not None
    assert said.error.startswith("the source was not reached")
    assert [c.title for c in said.available] == ["One more"]


def test_an_action_is_marked_kept_by_a_check_and_cleared(live: Home) -> None:
    live.check()
    live.run("mark", "--home", str(live.home), "--kind", "upgrade", "--state", "running")
    said = live.check()
    assert said.action is not None
    assert (said.action.kind, said.action.state) == ("upgrade", "running")
    assert said.state() == "upgrading"
    live.run(
        *("mark", "--home", str(live.home), "--kind", "upgrade"),
        *("--state", "failed", "--message", "the build failed"),
    )
    said = live.check()
    assert said.action is not None
    assert (said.state(), said.action.message) == ("failed", "the build failed")
    live.run("clear", "--home", str(live.home))
    assert live.check().action is None


def test_a_request_is_read_and_one_that_names_a_path_is_refused(live: Home, tmp_path: Path) -> None:
    asked = tmp_path / "upgrade.json"
    asked.write_text(json.dumps({"kind": "upgrade", "commit": "abc1234", "at_ms": 1700}))
    assert live.run("request", str(asked)) == "abc1234 1700\n"
    asked.write_text(json.dumps({"kind": "rollback", "release": "../../etc", "at_ms": 1700}))
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "request", str(asked)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0
