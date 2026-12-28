"""What whatever deploys the app tells it of its updates, and what the app asks of it
(spec §2.6). Two places in the home folder: a file the deployment writes and the app reads,
and a folder the app writes its requests into. The app runs no command and knows no
deployment: with neither there, it has no updates to show and nothing to ask.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

UpdateState = Literal["none", "available", "upgrading", "failed"]
Kind = Literal["upgrade", "rollback"]

CHECK_STALE_MS = 15 * 60_000  # no check for this long: nobody is there to act on a request
NOT_TAKEN_MS = 2 * 60_000  # a request still there after this was not picked up


class _Part(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Commit(_Part):
    commit: str
    title: str
    author: str = ""
    at_ms: int = 0


class Running(_Part):
    """The release that runs."""

    release: str
    commit: str
    at_ms: int = 0  # when it went live
    version: str = ""  # the last release's name, and how many commits past it


class Update(_Part):
    """One update that went live, and the commits it brought."""

    release: str
    commit: str
    at_ms: int = 0
    titles: tuple[str, ...] = ()


class ChangelogSection(_Part):
    name: str  # Unreleased, or a release's number
    date: str | None = None  # ISO
    text: str = ""


class Action(_Part):
    """The last upgrade or rollback asked for from the page, while it runs or once it failed."""

    kind: Kind
    state: Literal["running", "failed"]
    at_ms: int = 0
    message: str = ""


class RollbackTo(_Part):
    release: str
    commit: str


class Updates(_Part):
    """The deployment's file, as it wrote it."""

    checked_ms: int
    error: str | None = None  # the last check's: the source was not reached
    running: Running | None = None
    available: tuple[Commit, ...] = ()  # the source's commits that what runs lacks, newest first
    target: str | None = None  # the commit an upgrade goes to
    ahead: int = 0  # commits that run and the source lacks: an upgrade would take them away
    migrates: bool = False  # the update changes the database: it cannot be rolled back
    history: tuple[Update, ...] = ()
    changelog: tuple[ChangelogSection, ...] = ()
    action: Action | None = None
    rollback: RollbackTo | None = None  # None: nothing to go back to

    def can_upgrade(self) -> bool:
        return bool(self.available) and self.target is not None and self.ahead == 0

    def state(self) -> UpdateState:
        if self.action is not None:
            return "upgrading" if self.action.state == "running" else "failed"
        return "available" if self.can_upgrade() else "none"


class Request(_Part):
    """What the page asked for: an upgrade to `commit`, or a rollback to `release`."""

    kind: Kind
    at_ms: int
    commit: str | None = None
    release: str | None = None
    by: str | None = None  # who, where people sign in


def read_updates(path: Path) -> Updates | None:
    """The deployment's file; None when there is none, or it is not one (half-written, or of
    another shape): nothing is known then, which is no error."""
    try:
        return Updates.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError):
        return None


def request_file(folder: Path, kind: Kind) -> Path:
    return folder / f"{kind}.json"


def pending(folder: Path) -> Request | None:
    """The request still waiting to be taken, the earliest when there are two."""
    found: list[Request] = []
    for kind in ("upgrade", "rollback"):
        try:
            found.append(Request.model_validate_json(request_file(folder, kind).read_bytes()))
        except (OSError, ValidationError, ValueError):
            continue
    return min(found, key=lambda r: r.at_ms, default=None)


def ask(folder: Path, request: Request) -> None:
    """Leave a request, whole: written beside its place and put there by a rename."""
    folder.mkdir(parents=True, exist_ok=True)
    place = request_file(folder, request.kind)
    beside = place.with_suffix(".tmp")
    beside.write_text(json.dumps(request.model_dump(exclude_none=True)))
    os.replace(beside, place)


def refusal(
    updates: Updates | None, waiting: Request | None, now_ms: int, kind: Kind
) -> str | None:
    """Why a request cannot be left now; None when it can."""
    if updates is None:
        return "this app is not set up to be updated from the page"
    if now_ms - updates.checked_ms > CHECK_STALE_MS:
        return "the updater is not running: nothing has looked for updates lately"
    if waiting is not None or (updates.action is not None and updates.action.state == "running"):
        return "an upgrade or a rollback is already under way"
    return _nothing_to_do(updates, kind)


def _nothing_to_do(updates: Updates, kind: Kind) -> str | None:
    if kind == "rollback":
        return None if updates.rollback else "there is no earlier release to go back to"
    if updates.ahead:
        return "the app runs commits its source does not have: an upgrade would take them away"
    return None if updates.can_upgrade() else "there is no update to install"
