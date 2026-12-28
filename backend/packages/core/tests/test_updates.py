"""The app's side of its updates (spec §2.6): the deployment's file and the page's requests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradedisha.core.updates import (
    CHECK_STALE_MS,
    Action,
    Commit,
    Kind,
    Request,
    RollbackTo,
    Updates,
    ask,
    pending,
    read_updates,
    refusal,
    request_file,
)

NOW = 1_800_000_000_000
NEW = Commit(commit="b2", title="Milestone E9: a thing", author="A", at_ms=NOW - 5)
FRESH = Updates(checked_ms=NOW - 60_000)
WAITING = FRESH.model_copy(update={"available": (NEW,), "target": "b2"})


def test_a_whole_file_is_read_and_keys_it_does_not_know_are_passed_over(tmp_path: Path) -> None:
    file = tmp_path / "updates.json"
    file.write_text(
        json.dumps(
            {
                "checked_ms": NOW,
                "running": {"release": "r1", "commit": "a1", "version": "2.1.1 + 3 commits"},
                "available": [{"commit": "b2", "title": "Milestone E9: a thing"}],
                "target": "b2",
                "history": [{"release": "r1", "commit": "a1", "titles": ["one", "two"]}],
                "changelog": [{"name": "Unreleased", "text": "- a line"}],
                "a_later_key": 1,
            }
        )
    )
    got = read_updates(file)
    assert got is not None
    assert got.running is not None
    assert got.running.version == "2.1.1 + 3 commits"
    assert [c.title for c in got.available] == ["Milestone E9: a thing"]
    assert got.history[0].titles == ("one", "two")
    assert got.state() == "available"


@pytest.mark.parametrize("text", [None, "", "{", "[]", '{"checked_ms": "soon"}'])
def test_no_file_or_a_broken_one_is_nothing_known(tmp_path: Path, text: str | None) -> None:
    file = tmp_path / "updates.json"
    if text is not None:
        file.write_text(text)
    assert read_updates(file) is None


def test_the_state_the_admin_button_shows() -> None:
    assert FRESH.state() == "none"
    assert WAITING.state() == "available"
    # an upgrade would take away what runs and the source lacks: not offered
    assert WAITING.model_copy(update={"ahead": 2}).state() == "none"
    running = Action(kind="upgrade", state="running")
    assert WAITING.model_copy(update={"action": running}).state() == "upgrading"
    failed = Action(kind="upgrade", state="failed", message="it did not start")
    assert WAITING.model_copy(update={"action": failed}).state() == "failed"


def test_a_request_is_left_whole_and_found_again(tmp_path: Path) -> None:
    folder = tmp_path / "requests"
    assert pending(folder) is None
    ask(folder, Request(kind="upgrade", at_ms=NOW, commit="b2", by="anuj"))
    assert json.loads(request_file(folder, "upgrade").read_text()) == {
        "kind": "upgrade",
        "at_ms": NOW,
        "commit": "b2",
        "by": "anuj",
    }
    assert [p.name for p in folder.iterdir()] == ["upgrade.json"]  # nothing left beside it
    assert pending(folder) == Request(kind="upgrade", at_ms=NOW, commit="b2", by="anuj")


@pytest.mark.parametrize(
    ("updates", "waiting", "kind", "why"),
    [
        (None, None, "upgrade", "not set up"),
        (
            WAITING.model_copy(update={"checked_ms": NOW - CHECK_STALE_MS - 1}),
            None,
            "upgrade",
            "updater is not running",
        ),
        (WAITING, Request(kind="upgrade", at_ms=NOW), "upgrade", "already under way"),
        (
            WAITING.model_copy(update={"action": Action(kind="rollback", state="running")}),
            None,
            "upgrade",
            "already under way",
        ),
        (WAITING.model_copy(update={"ahead": 1}), None, "upgrade", "take them away"),
        (FRESH, None, "upgrade", "no update"),
        (WAITING, None, "rollback", "no earlier release"),
        (WAITING, None, "upgrade", None),
        (
            FRESH.model_copy(update={"rollback": RollbackTo(release="r0", commit="a0")}),
            None,
            "rollback",
            None,
        ),
        # one that failed does not stand in the way of the next try
        (
            WAITING.model_copy(update={"action": Action(kind="upgrade", state="failed")}),
            None,
            "upgrade",
            None,
        ),
    ],
)
def test_when_a_request_may_be_left(
    updates: Updates | None, waiting: Request | None, kind: Kind, why: str | None
) -> None:
    said = refusal(updates, waiting, NOW, kind)
    assert (said is None) if why is None else (said is not None and why in said)
