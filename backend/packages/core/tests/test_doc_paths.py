"""Every code path the living docs cite names a file that exists (enhancement 77).

The living docs are spec.md, signal.md, developer.md, dd.md, README.md, CLAUDE.md and the
Open and Deferred items of enhancements.md. plan.md is the build history and cites the
layout of its day, so it is not checked.

A backticked token is a path when it ends in a file extension or a `/`. A backend path
is written `<package>:<path in the package>` (`nse:engine/signals.py`); other paths are
read from the repository root, `backend/`, `frontend/` or `frontend/src/`. A bare file or
folder name (`signals.py`, `indicators/`) must exist somewhere in the repository. Runtime
files (`data/`, build output) and patterns (`<Name>`, `YYYY`, `*`, `...`) are not checked.
A `:Symbol` suffix is ignored.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
BACKEND = REPO / "backend"
LIVING = ("docs/spec.md", "docs/signal.md", "docs/developer.md", "docs/dd.md", "README.md")
EXT = re.compile(r"\.(py|pyi|ts|tsx|sql|txt|toml|md|sh|json|css|proto|ya?ml|html|lock)$")
PATTERN = re.compile(r"[<>*=]|\.\.\.|YYYY|NNN")
RUNTIME = ("data/", "dist/", "frontend/dist", "node_modules/")
SKIP_DIRS = {".git", "node_modules", ".venv", "dist", "__pycache__", "data"}


def _living_text(name: str) -> str:
    text = (REPO / name).read_text(encoding="utf-8")
    if name == "docs/enhancements.md":
        return text[text.index("## Open") :]  # the Open and Deferred items; the rest is history
    return text


@cache
def _bare_names() -> frozenset[str]:
    out: set[str] = set()
    stack = [REPO]
    while stack:
        d = stack.pop()
        for p in d.iterdir():
            if p.is_dir():
                if p.name not in SKIP_DIRS:
                    stack.append(p)
                    out.add(p.name + "/")
            else:
                out.add(p.name)
    return frozenset(out)


def _package_root(pkg: str) -> Path | None:
    for base in (BACKEND / "packages" / pkg, BACKEND / "apps" / pkg):
        if base.is_dir():
            return base
    return None


def _path_of(token: str) -> tuple[str | None, str] | None:
    """(package or None, path) for a token that is a code path, else None."""
    head = token.split(" ", 1)[0]
    if head.startswith("/") or "://" in head or PATTERN.search(head):
        return None
    pkg = None
    m = re.match(r"^([a-z]+):(.+)$", head)
    if m and _package_root(m.group(1)) is not None:
        pkg, head = m.group(1), m.group(2)
    path = re.split(r"[:(]", head, maxsplit=1)[0]
    if not (EXT.search(path) or path.endswith("/")):
        return None
    if pkg is None and path.startswith(RUNTIME):
        return None
    return pkg, path


def exists(pkg: str | None, path: str) -> bool:
    if pkg is not None:
        root = _package_root(pkg)
        assert root is not None
        src = root / "src" / "tradedisha" / pkg
        return (src / path).exists() or (root / path).exists()
    if "/" not in path.rstrip("/"):
        return path in _bare_names() or (REPO / path).exists()
    return any(
        (base / path).exists() for base in (REPO, BACKEND, REPO / "frontend", REPO / "frontend/src")
    )


def _cited(name: str) -> list[str]:
    tokens = re.findall(r"`([^`\n]+)`", _living_text(name))
    return [t for t in tokens if _path_of(t) is not None]


@pytest.mark.parametrize("doc", [*LIVING, "CLAUDE.md", "docs/enhancements.md"])
def test_every_cited_path_exists(doc: str) -> None:
    missing = []
    for token in _cited(doc):
        parsed = _path_of(token)
        assert parsed is not None
        if not exists(*parsed):
            missing.append(token)
    assert missing == []


def test_the_check_reads_paths() -> None:
    """The check finds paths of each kind, so a broken parser cannot pass by finding none."""
    assert _path_of("core:market/session.py:Session") == ("core", "market/session.py")
    assert _path_of("lib/tabs.ts:tabGroups") == (None, "lib/tabs.ts")
    assert _path_of("data/live.sqlite") is None
    assert _path_of("Session") is None
    assert exists("core", "market/session.py")
    assert not exists("core", "market/bullion.py")
    assert len(_cited("docs/spec.md")) > 50
