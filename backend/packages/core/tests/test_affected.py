"""What `make test` runs for a change (spec §29): testmon follows the code a test runs, and
`testsupport:affected.py` adds the tests a change reaches in ways testmon cannot see."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tradedisha.testsupport import plugin
from tradedisha.testsupport.affected import (
    APP_FIXTURES,
    READS,
    Choice,
    Reach,
    choose,
    snapshot,
)
from tradedisha.testsupport.definitions import definitions

MODEL = '''
"""A module."""
from pydantic import BaseModel, field_validator

LIMIT = 5


class Row(BaseModel):
    """A row."""

    size: int = 3

    @field_validator("size")
    @classmethod
    def _positive(cls, v: int) -> int:
        return abs(v)

    @property
    def double(self) -> int:
        return self.size * 2


def total(rows: list[Row], start: int = 0) -> int:
    return start + sum(r.size for r in rows)
'''


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("return abs(v)", "return max(v, 1)"),
        ("self.size * 2", "self.size + self.size"),
        ("start: int = 0", "start: int = 1"),
        ("def total", "def helper() -> int:\n    return 1\n\n\ndef total"),
        ("    @property", "    def half(self) -> int:\n        return 1\n\n    @property"),
        ('"""A row."""', '"""One row."""'),
        ("LIMIT = 5", "LIMIT = 5  # rows at most"),
        ("LIMIT = 5", "LIMIT = (\n    5\n)"),
        ("LIMIT = 5", "import json\n\nLIMIT = 5"),
        ("LIMIT = 5", "if TYPE_CHECKING:\n    from x import Y\n\nLIMIT = 5"),
        ("LIMIT = 5", "LIMIT = 5\n\n\nclass P(Protocol):\n    def ask(self) -> int: ...\n"),
    ],
)
def test_testmon_sees_these_changes_so_the_definitions_stay_the_same(old: str, new: str) -> None:
    assert old in MODEL
    assert definitions(MODEL.replace(old, new)) == definitions(MODEL)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("LIMIT = 5", "LIMIT = 6"),
        ("size: int = 3", "size: int = 4"),
        ("size: int = 3", "size: float = 3"),
        ("size: int = 3", "size: int = 3\n    name: str = ''"),
        ("class Row(BaseModel)", "class Row(Base)"),
        ('@field_validator("size")', '@field_validator("size", mode="before")'),
        ("    @property", "    def __len__(self) -> int:\n        return 1\n\n    @property"),
        ("def total", '@router.get("/total")\ndef total'),
        # what registers a function reads how it is called, which testmon does not follow
        ("def _positive(cls, v: int) -> int", "def _positive(cls, v: float) -> int"),
        ("def _positive(cls, v: int) -> int", "def _positive(cls, v: int = 1) -> int"),
        ("def _positive(cls, v: int) -> int", "def _positive(cls, v: int) -> float"),
        ("    def _positive(", "    async def _positive("),
        ("LIMIT = 5", "LIMIT = 5\n\n\n@runtime_checkable\nclass P(Protocol):\n    x: int\n"),
    ],
)
def test_these_change_the_definitions(old: str, new: str) -> None:
    assert old in MODEL
    assert definitions(MODEL.replace(old, new)) != definitions(MODEL)


# -- what a change reaches ----------------------------------------------------------------

FILES = {
    "backend/packages/core/src/tradedisha/core/clock.py": "OPEN = 1\n",
    "backend/packages/core/src/tradedisha/core/idle.py": "from tradedisha.core.clock import OPEN\n",
    "backend/packages/nse/src/tradedisha/nse/store/__init__.py": "NAME = 'nse'\n",
    "backend/packages/nse/src/tradedisha/nse/store/flow.py": "ROWS = 1\n",
    "backend/packages/nse/src/tradedisha/nse/bias.py": (
        "from typing import TYPE_CHECKING\n"
        "import tradedisha.nse.store.flow\n"
        "if TYPE_CHECKING:\n    from tradedisha.core.idle import OPEN\n"
        "def f():\n    from tradedisha.core.clock import OPEN\n    return OPEN\n"
    ),
    "backend/packages/core/src/tradedisha/core/modules.py": (
        "from tradedisha.core.apps import installed_apps\n"
    ),
    "backend/packages/core/src/tradedisha/core/tools/env.py": (
        "from tradedisha.core.appsettings import load_settings\n"
    ),
    "backend/packages/core/tests/test_modules.py": (
        "from tradedisha.core.modules import AppModule\n"
    ),
    "backend/packages/core/tests/test_env.py": "import tradedisha.core.tools.env\n",
    "backend/packages/core/tests/test_clock.py": "from tradedisha.core.clock import OPEN\n",
    "backend/packages/core/tests/test_idle.py": "import tradedisha.core.idle\n",
    "backend/packages/core/tests/test_every.py": (
        "from tradedisha.core.modules import installed_modules\n"
    ),
    "backend/packages/nse/tests/test_bias.py": "from tradedisha.nse.bias import f\n",
    "backend/packages/nse/tests/deep/conftest.py": "A = 1\n",
    "backend/packages/nse/tests/deep/test_deep.py": "def test_x(): ...\n",
    "backend/packages/nse/tests/test_random.py": (
        "import tradedisha.nse.bias\n@given(x=integers())\ndef test_x(x): ...\n"
    ),
    "backend/packages/core/tests/test_random_every.py": (
        "from tradedisha.core.modules import select_app\n@given(x=integers())\ndef test_x(x): ...\n"
    ),
    "backend/packages/bullion/src/tradedisha/bullion/desk.py": "OFFSET = 20\n",
    "backend/packages/testsupport/src/tradedisha/testsupport/plugin.py": (
        "from tradedisha.core.main import create_app\n"
    ),
    "backend/apps/full/tests/test_app.py": "def test_x(client): ...\n",
    "backend/apps/full/tests/test_routes.py": "import importlib\ndef test_x(): ...\n",
    "backend/apps/full/tests/test_no_app.py": "def test_x(tmp_path): ...\n",
    "backend/apps/nse/tests/test_nse_app.py": "def test_x(client): ...\n",
    "backend/apps/nse/tests/test_paper.py": "import tradedisha.nse.bias\ndef test_x(): ...\n",
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


@pytest.mark.parametrize(
    ("changed", "tests"),
    [
        (
            "core/src/tradedisha/core/clock.py",
            {
                "core/clock",
                "core/idle",
                "nse/bias",
                "nse/random",
                "apps/nse/nse_app",
                "apps/nse/paper",
            },
        ),
        # nse's bias takes only its types
        ("core/src/tradedisha/core/idle.py", {"core/idle", "apps/nse/nse_app"}),
        # a lean app loads its own packages, and a test of it that starts none what it imports
        ("bullion/src/tradedisha/bullion/desk.py", set()),
        # run by importing nse.store.flow
        (
            "nse/src/tradedisha/nse/store/__init__.py",
            {"nse/bias", "nse/random", "apps/nse/nse_app", "apps/nse/paper"},
        ),
        ("nse/tests/deep/conftest.py", {"nse/deep/deep"}),
        ("nse/tests/test_bias.py", {"nse/bias"}),
    ],
)
def test_a_definition_reaches_the_tests_that_import_it(
    repo: Path, changed: str, tests: set[str]
) -> None:
    found = Reach(snapshot(repo, FILES)).tests({f"backend/packages/{changed}"})
    want = set()
    if "/src/" in changed:
        # the full app runs every package, and so do a test and a tool that load them all; a test
        # that only imports core's loader does not, nor one of the full app's that starts nothing
        want = {
            "backend/apps/full/tests/test_app.py",
            "backend/apps/full/tests/test_routes.py",
            "backend/packages/core/tests/test_every.py",
            "backend/packages/core/tests/test_env.py",
            "backend/packages/core/tests/test_random_every.py",
        }
    for t in tests:
        root = "backend/apps/" if t.startswith("apps/") else "backend/packages/"
        pkg, _, name = t.removeprefix("apps/").partition("/")
        folder, _, stem = name.rpartition("/")
        where = f"{root}{pkg}/tests/" + (f"{folder}/" if folder else "")
        want.add(f"{where}test_{stem}.py")
    assert found == want


def test_a_test_that_starts_an_app_is_known_by_the_fixtures_it_asks_for() -> None:
    """`APP_FIXTURES` are those the plugin gives, whatever they are called."""
    given = {
        name
        for name, value in vars(plugin).items()
        if type(value).__name__ == "FixtureFunctionDefinition"
    }
    assert given == APP_FIXTURES


def test_a_removed_module_reaches_the_tests_that_still_import_it(repo: Path) -> None:
    gone = "backend/packages/core/src/tradedisha/core/clock.py"
    left = [f for f in FILES if f != gone]
    assert "backend/packages/core/tests/test_clock.py" in Reach(snapshot(repo, left)).tests({gone})


# -- the choice ---------------------------------------------------------------------------


def changed(repo: Path, **texts: str) -> Choice:
    """The choice after the named files (`__` for `/`, `_dot_` for `.`) get these texts."""
    names = {k.replace("__", "/").replace("_dot_", "."): v for k, v in texts.items()}
    before = snapshot(repo, FILES)
    for name, text in names.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return choose(before, snapshot(repo, {*FILES, *names}))


def test_nothing_changed_needs_nothing_more(repo: Path) -> None:
    assert changed(repo) == Choice(None, frozenset(), frozenset())


def test_without_a_record_everything_runs(repo: Path) -> None:
    assert choose({}, snapshot(repo, FILES)).everything == "no record of an earlier run"


def test_a_function_body_needs_the_tests_that_read_the_source_and_the_random_ones(
    repo: Path,
) -> None:
    """testmon adds the rest. A property test that imports the file runs whatever testmon says: its
    random examples run different code each time. One that only could load the file does not."""
    name = "backend/packages/nse/src/tradedisha/nse/bias.py"
    before = snapshot(repo, FILES)
    (repo / name).write_text(FILES[name].replace("return OPEN", "return OPEN + 1"))
    choice = choose(before, snapshot(repo, FILES))
    assert choice.everything is None
    readers = {t for t, patterns in READS.items() if "backend/*.py" in patterns or "*" in patterns}
    assert choice.also == readers
    assert choice.random == {"backend/packages/nse/tests/test_random.py"}


@pytest.mark.parametrize(
    "name",
    ["config__nse__params_dot_toml", "backend__uv_dot_lock", "backend__packages__nse__a_dot_sql"],
)
def test_a_file_testmon_cannot_follow_runs_everything(repo: Path, name: str) -> None:
    choice = changed(repo, **{name: "x"})
    assert choice.everything is not None
    assert name.replace("__", "/").replace("_dot_", ".") in choice.everything


def test_a_document_needs_the_tests_that_read_the_documents(repo: Path) -> None:
    choice = changed(repo, docs__spec_dot_md="x")
    assert choice.everything is None
    assert "backend/packages/core/tests/test_spec_citations.py" in choice.also
    assert "backend/apps/full/tests/test_page_types.py" not in choice.also


def test_the_pages_types_need_the_test_that_compares_them(repo: Path) -> None:
    choice = changed(repo, frontend__src__core__api__types_dot_ts="x")
    assert "backend/apps/full/tests/test_page_types.py" in choice.also


# -- one run with testmon -----------------------------------------------------------------


def _pytest(folder: Path, *args: str) -> tuple[int, set[str]]:
    """The exit code, and the tests that ran in a small project of its own."""
    cmd = [sys.executable, "-m", "pytest", "-q", "-rpf", "-p", "tradedisha.testsupport.also", *args]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "TESTMON", "COV"))}
    done = subprocess.run(cmd, cwd=folder, check=False, capture_output=True, text=True, env=env)
    return done.returncode, set(re.findall(r"(?m)^(?:PASSED|FAILED) \S+::(\w+)", done.stdout))


def test_one_run_takes_testmons_choice_and_the_files_named(tmp_path: Path) -> None:
    pytest.importorskip("testmon")
    (tmp_path / "pytest.ini").write_text("[pytest]\npythonpath = .\naddopts = --testmon -n 2\n")
    (tmp_path / "limits.py").write_text("LIMIT = 5\n")
    (tmp_path / "maths.py").write_text("def double(x):\n    return x * 2\n")
    tests = {
        "limit": "from limits import LIMIT\ndef test_limit(): assert LIMIT == 5\n",
        "double": "from maths import double\ndef test_double(): assert double(2) == 4\n",
        "other": "def test_other(): assert True\n",
        "random": (
            "from hypothesis import given, strategies as st\n"
            "@given(st.integers())\ndef test_any(x): assert x == x\n"
            "def test_one(): assert True\n"
        ),
    }
    for name, text in tests.items():
        (tmp_path / f"test_{name}.py").write_text(text)
    every = {"test_limit", "test_double", "test_other", "test_any", "test_one"}
    assert _pytest(tmp_path) == (0, every)

    (tmp_path / "limits.py").write_text("LIMIT = 6\n")
    (tmp_path / "maths.py").write_text("def double(x):\n    return x + x\n")
    named = ("--also", "test_limit.py", "--also-random", "test_random.py")
    assert _pytest(tmp_path, *named) == (1, {"test_limit", "test_double", "test_any"})
    # a failed test is run again until it passes, without being named
    assert _pytest(tmp_path) == (1, {"test_limit"})
