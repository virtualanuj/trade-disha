"""The import scanner the boundary test, the app gates and `make test` share (spec §29)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.testsupport.imports import imported, module_name, names_in, reached

SOURCE = """
from typing import TYPE_CHECKING

import a.b
from c import d, e as f

if TYPE_CHECKING:
    from only.types import T
else:
    import runtime


def late() -> None:
    from inner import name
"""


def test_imports_are_found_at_any_depth_with_the_names_taken(tmp_path: Path) -> None:
    run = {"typing", "typing.TYPE_CHECKING", "a.b", "c", "c.d", "c.e", "runtime"}
    run |= {"inner", "inner.name"}
    assert names_in(SOURCE, types=False) == run
    assert names_in(SOURCE) == run | {"only.types", "only.types.T"}
    (tmp_path / "m.py").write_text(SOURCE)
    assert imported(tmp_path / "m.py") == names_in(SOURCE)


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("packages/nse/src/tradedisha/nse/engine/bias.py", "tradedisha.nse.engine.bias"),
        ("packages/nse/src/tradedisha/nse/store/__init__.py", "tradedisha.nse.store"),
        ("apps/full/src/tradedisha/apps/full.py", "tradedisha.apps.full"),
        ("packages/nse/tests/test_signals.py", None),
    ],
)
def test_a_source_file_has_a_module_name_and_a_test_has_none(path: str, name: str | None) -> None:
    assert module_name(path) == name


def test_reached_follows_every_edge_once() -> None:
    edges = {"a": {"b", "c"}, "b": {"a"}, "c": {"d"}, "x": {"a"}}
    assert reached({"a"}, lambda n: edges.get(n, set())) == {"a", "b", "c", "d"}
