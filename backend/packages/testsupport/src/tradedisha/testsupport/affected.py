"""The backend tests a change needs (spec §32.1): `make test`, or
`python -m tradedisha.testsupport.affected`.

testmon knows which functions each test ran, and picks the tests of those that changed. This
module adds, in the same run, what testmon cannot see:

- a *definition* used without running code of its file: a constant, a model's field or
  default, a decorator. A changed one adds the tests that import its file, at any remove.
- a property test, whose random examples run different code each time: it is added when any
  file it imports changes.
- a file a test reads as text (`READS`).

Any other file that is not Python (SQL, TOML, a lock file) runs everything: when it is not
certain what a change needs, all of it runs. Nothing here decides what `make check` runs,
which is always every test.

What each file held at the last run is kept beside testmon's own record, in `RECORD`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterable, Mapping
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.testsupport.apps import depends_on
from tradedisha.testsupport.definitions import definitions, digest
from tradedisha.testsupport.imports import arguments_in, module_name, names_in, reached

BACKEND = REPO_ROOT / "backend"
RECORD = BACKEND / ".testmondata-files.json"
TESTMON = BACKEND / ".testmondata"
PARALLEL = ("-n", "auto", "--maxprocesses", "8")

_CORE = "backend/packages/core/tests"
_FULL = "backend/apps/full/tests"
# The tests that read the repository's files as text, and the files they read (`*` crosses `/`)
READS: dict[str, tuple[str, ...]] = {
    f"{_CORE}/test_doc_paths.py": ("*",),
    f"{_CORE}/test_spec_citations.py": (
        "backend/*.py",
        "backend/*.sql",
        "frontend/*",
        "docs/*",
        "scripts/*",
        "Makefile",
        "README.md",
        "CLAUDE.md",
    ),
    f"{_CORE}/test_boundaries.py": ("backend/*.py", "frontend/src/*", "scripts/build.sh"),
    f"{_CORE}/test_no_orders.py": ("backend/*.py",),
    f"{_CORE}/test_deploy_proxy.py": ("deploy/*",),
    f"{_CORE}/test_deploy_release.py": ("deploy/*",),
    f"{_CORE}/test_deploy_updates.py": ("deploy/*",),
    f"{_CORE}/test_reads.py": ("backend/*.py",),
    f"{_CORE}/test_typed_tests.py": ("backend/*.py",),
    f"{_CORE}/store/test_day_file_migrations.py": ("backend/*.py",),
    f"{_FULL}/test_api_threads.py": ("backend/*/api/*.py",),
    f"{_FULL}/test_feed_event_kinds.py": ("backend/*.py",),
    f"{_FULL}/test_page_types.py": ("frontend/src/*types.ts",),
    f"{_FULL}/test_param_sections.py": ("docs/*",),
    f"{_FULL}/test_app_gates.py": ("scripts/*",),
    f"{_FULL}/test_try_script.py": ("scripts/*",),
    f"{_FULL}/test_settings.py": (".env.example", "backend/*/config.py"),
    "backend/packages/coinbase/tests/test_coinbase_connection.py": ("backend/packages/coinbase/*",),
    "backend/packages/ctrader/tests/feed/test_ctrader.py": ("backend/packages/ctrader/*",),
}
# Files no backend test uses but those `READS` names; every other file that is not Python may
# change any test
READ_ONLY_AS_TEXT = (
    "*.md",
    "docs/*",
    "frontend/*",
    "scripts/*",
    "Makefile",
    ".env.example",
    ".gitignore",
)


class FilePrint(NamedTuple):
    """What a file held, as far as the choice of tests goes."""

    content: str  # a digest of all of it
    # of a Python file:
    definitions: str = ""  # a digest (`definitions.py`)
    imports: tuple[str, ...] = ()  # the names it imports when it runs
    random: bool = False  # it has property tests


class Choice(NamedTuple):
    """`everything` says why every test must run; else the test files to add to testmon's choice."""

    everything: str | None
    also: frozenset[str] = frozenset()  # all of their tests
    random: frozenset[str] = frozenset()  # their property tests alone


def _is_test(path: str) -> bool:
    return "/tests/" in path and Path(path).name.startswith("test_") and path.endswith(".py")


# -- the files as they are ------------------------------------------------------------------


def repo_files(root: Path) -> list[str]:
    """Every file git knows or would take, by its path from the root."""
    cmd = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    out = subprocess.run(cmd, cwd=root, check=True, capture_output=True, text=True).stdout
    return [f for f in out.split("\0") if f and (root / f).is_file()]


def snapshot(
    root: Path, files: Iterable[str], before: Mapping[str, FilePrint] | None = None
) -> dict[str, FilePrint]:
    """Each file's print. `before` saves parsing the files that are the same."""
    out = {}
    for name in files:
        data = (root / name).read_bytes()
        content = digest(data)
        old = (before or {}).get(name)
        if old is not None and old.content == content:
            out[name] = old
        elif name.endswith(".py"):
            source = data.decode()
            imports = names_in(source, types=False)
            if _is_test(name) and arguments_in(source) & APP_FIXTURES:
                imports |= {PLUGIN}
            random = "@given(" in source
            out[name] = FilePrint(content, definitions(source), tuple(sorted(imports)), random)
        else:
            out[name] = FilePrint(content)
    return out


# -- what a file reaches --------------------------------------------------------------------

# Core's functions that load whatever is installed, by entry points; so do those named
# `installed_...`, the settings of an app (`core:appsettings.py`) and Python's own `importlib`
LOADERS = frozenset({"build_state", "create_app", "event_kinds", "select_app", "tick_stores"})
# The fixtures that start an app or make its settings, which a test uses without importing them
APP_FIXTURES = frozenset({"app_name", "client", "mcx_client", "settings"})
PLUGIN = "tradedisha.testsupport.plugin"


def _loads_packages(path: str, imports: Iterable[str]) -> bool:
    """Whether running this file may load packages it does not name: it imports a loader, and is
    not the part of core that defines them, where it matters who calls them."""
    if path.startswith("backend/packages/core/src/") and "/tools/" not in path:
        return False
    if any(n.partition(".")[0] == "importlib" for n in imports):
        return True
    names = {n.rpartition(".")[2] for n in imports if n.startswith("tradedisha.core.")}
    return bool(names & {*LOADERS, "appsettings"}) or any(n.startswith("installed_") for n in names)


def _with_parents(modules: set[str]) -> set[str]:
    """The modules and the packages they are in, whose `__init__` importing one also runs."""
    parts = [m.split(".") for m in modules]
    return {".".join(p[:i]) for p in parts for i in range(1, len(p) + 1)}


def _lean_app(test: str) -> str | None:
    """The app a test file belongs to, if that has some of the packages only."""
    _, kind, name, *_ = test.split("/")
    return name if kind == "apps" and name != "full" else None


class Reach:
    """The tests a file reaches, by what the files of the backend import."""

    def __init__(self, files: Mapping[str, FilePrint]) -> None:
        self.files = {f: p for f, p in files.items() if f.startswith("backend/")}
        self.modules = {name: f for f in self.files if (name := module_name(f))}
        self.all_tests = {f for f in self.files if _is_test(f)}

    def _importing(self, changed: set[str], tests: set[str], loaded: Iterable[str]) -> set[str]:
        """Those of `tests` that import any of these files, directly or through others. A file
        that loads packages by name imports every module whose name starts as in `loaded`."""
        # a module that is gone still has a name, which a test may still import
        names = {name for f in changed if (name := module_name(f))}
        known = self.modules.keys() | names
        by_name = {n for n in known if f"{n}.".startswith(tuple(loaded))}
        edges: dict[str, set[str]] = {}

        def imports(path: str) -> set[str]:
            found = self.files[path].imports
            named = _with_parents({n for n in found if n in known}) & known
            return named | by_name if _loads_packages(path, found) else named

        def follow(name: str) -> set[str]:
            if name not in edges:
                path = self.modules.get(name)
                edges[name] = imports(path) if path else set()
            return edges[name]

        found = {t for t in tests if reached(imports(t), follow) & names}
        folders = tuple(f"{Path(f).parent}/" for f in changed if Path(f).name == "conftest.py")
        return found | (changed & tests) | {t for t in tests if t.startswith(folders)}

    def tests(self, changed: set[str]) -> set[str]:
        """The test files that may use what these files define: those that import them, a file
        that starts an app importing all of its packages. A lean app also imports whatever else
        is installed here, but its tests pass without it (the app gates): only a file that no
        longer imports fails them, and that fails its own market's tests too."""
        found = set()
        for app in {_lean_app(t) for t in self.all_tests}:
            own = {t for t in self.all_tests if _lean_app(t) == app}
            packages = ["tradedisha."]
            if app is not None:
                packages = [
                    f"tradedisha.apps.{app}.",
                    *(f"tradedisha.{p}." for p in depends_on(app)),
                ]
            found |= self._importing(changed, own, packages)
        return found

    def random_tests(self, changed: set[str]) -> set[str]:
        """The property tests that import any of these files; testmon knows the rest of them."""
        return self._importing(changed, {t for t in self.all_tests if self.files[t].random}, ())


# -- the choice -----------------------------------------------------------------------------


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(path, p) for p in patterns)


def choose(before: Mapping[str, FilePrint], now: Mapping[str, FilePrint]) -> Choice:
    """What to run beside testmon's own choice, for the files that differ."""
    if not before:
        return Choice("no record of an earlier run")
    differ = {f for f in before.keys() | now.keys() if before.get(f) != now.get(f)}
    for f in sorted(differ):
        if not f.endswith(".py") and not _matches(f, READ_ONLY_AS_TEXT):
            return Choice(f"{f} may change any test")
    code = {f for f in differ if f.endswith(".py")}
    kept = {f for f in code if f in before and f in now}
    redefined = code - {f for f in kept if before[f].definitions == now[f].definitions}
    readers = {t for t, patterns in READS.items() if any(_matches(f, patterns) for f in differ)}
    reach = Reach(now)
    also = readers | reach.tests(redefined)
    return Choice(None, frozenset(also), frozenset(reach.random_tests(code) - also))


# -- the run --------------------------------------------------------------------------------


def say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _load() -> dict[str, FilePrint]:
    if not (RECORD.is_file() and TESTMON.is_file()):
        return {}
    kept = json.loads(RECORD.read_text(encoding="utf-8"))
    return {f: FilePrint(a, b, tuple(c), d) for f, (a, b, c, d) in kept.items()}


def main() -> int:
    before = _load()
    now = snapshot(REPO_ROOT, repo_files(REPO_ROOT), before)
    choice = choose(before, now)
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "tradedisha.testsupport.also", *PARALLEL]
    if choice.everything:
        say(f"every test: {choice.everything}")
        cmd.append("--testmon-noselect")
    else:
        say(f"the tests of the code that changed, and {len(choice.also)} files in full")
        cmd.append("--testmon")
        for option, files in (("--also", choice.also), ("--also-random", choice.random)):
            for f in sorted(files):
                cmd += [option, f.removeprefix("backend/")]
    code = subprocess.run(cmd, cwd=BACKEND, check=False).returncode
    if code == pytest.ExitCode.NO_TESTS_COLLECTED:
        code = pytest.ExitCode.OK
    # testmon runs a failed test again until it passes, so a run that finished is a record;
    # one that was stopped is not
    if code in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
        RECORD.write_text(json.dumps(now), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
