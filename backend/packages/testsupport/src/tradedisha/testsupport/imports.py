"""What the suite's files import, read from their source without running them: for the boundary
test (spec §2.1), the app gates and the choice of tests for a change (spec §29)."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable
from functools import cache
from pathlib import Path


def is_type_checking(node: ast.stmt) -> bool:
    """An `if TYPE_CHECKING:` block, which never runs."""
    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Name)
        and node.test.id == "TYPE_CHECKING"
    )


def _names(node: ast.AST, *, types: bool) -> set[str]:
    if isinstance(node, ast.Import):
        return {a.name for a in node.names}
    if isinstance(node, ast.ImportFrom):
        base = node.module or ""
        return {base, *(f"{base}.{a.name}" for a in node.names)}
    children: Iterable[ast.AST] = ast.iter_child_nodes(node)
    if not types and isinstance(node, ast.If) and is_type_checking(node):
        children = node.orelse
    return set().union(*(_names(n, types=types) for n in children))


def names_in(source: str, *, types: bool = True) -> frozenset[str]:
    """Every name the source imports, at any depth: `import a.b` gives `a.b`, and `from a import
    b` both `a` and `a.b`, since `b` may be a module. `types=False` leaves out what only a type
    checker imports."""
    return frozenset(_names(ast.parse(source), types=types))


def arguments_in(source: str) -> set[str]:
    """The names of the arguments of its functions: in a test file, the fixtures it asks for."""
    return {n.arg for n in ast.walk(ast.parse(source)) if isinstance(n, ast.arg)}


@cache
def imported(path: Path) -> frozenset[str]:
    """`names_in` a file."""
    return names_in(path.read_text(encoding="utf-8"))


def module_name(path: str) -> str | None:
    """The dotted name of a source file, from its path (`.../src/tradedisha/nse/module.py`);
    None for a file outside a `src` folder, such as a test."""
    _, src, rest = path.rpartition("/src/")
    if not src or not rest.endswith(".py"):
        return None
    return rest.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def reached(start: Iterable[str], edges: Callable[[str], Iterable[str]]) -> set[str]:
    """`start` and everything its edges lead to."""
    seen: set[str] = set()
    todo = set(start)
    while todo:
        name = todo.pop()
        seen.add(name)
        todo |= set(edges(name)) - seen
    return seen
