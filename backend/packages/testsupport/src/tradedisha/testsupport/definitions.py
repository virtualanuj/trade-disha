"""What a Python file defines beside its functions' code (spec §32.1): what testmon, which follows
the code a test runs, does not see change."""

from __future__ import annotations

import ast
import hashlib

from tradedisha.testsupport.imports import is_type_checking


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


# Decorators that only change how a function is called, so its own code still says it changed
PLAIN = frozenset(
    {
        "abstractmethod",
        "cache",
        "cached_property",
        "classmethod",
        "contextmanager",
        "asynccontextmanager",
        "lru_cache",
        "overload",
        "override",
        "property",
        "setter",
        "staticmethod",
    }
)


def _last_name(node: ast.expr) -> str:
    """`setter` of `@size.setter`, `Protocol` of `Protocol[T]`, `get` of `router.get("/")`."""
    while isinstance(node, ast.Call | ast.Subscript):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    registers = [d for d in node.decorator_list if _last_name(d) not in PLAIN]
    if not registers:
        # one called unnamed (`__len__`) is defined by being there; any other, testmon follows
        return f"def {node.name}" if node.name.startswith("__") else ""
    # what registers it reads how it is called (a route's arguments, `async` or not), and a
    # test may look at what was registered without running it
    returns = ast.dump(node.returns) if node.returns else ""
    called = f"{type(node).__name__} {ast.dump(node.args)} {returns}"
    return f"def {node.name} {[ast.dump(d) for d in registers]} {called}"


def _defined(node: ast.stmt) -> str:
    """What one statement defines, as text; empty when testmon follows it or it defines nothing."""
    docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    if docstring or isinstance(node, ast.Import | ast.ImportFrom) or is_type_checking(node):
        return ""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return _function(node)
    if isinstance(node, ast.ClassDef):
        decorators = [ast.dump(d) for d in node.decorator_list]
        protocol = any(_last_name(b) == "Protocol" for b in node.bases)
        if protocol and not decorators:
            return ""  # only a type checker reads it
        bases = [ast.dump(b) for b in (*node.bases, *(k.value for k in node.keywords))]
        body = [text for n in node.body if (text := _defined(n))]
        return f"class {node.name} {bases} {decorators} {body}"
    return ast.dump(node)


def definitions(source: str) -> str:
    """A digest of what a Python file defines beside its functions' code: constants, fields,
    defaults, base classes, and the functions something else registers or calls unnamed."""
    parts = [text for node in ast.parse(source).body if (text := _defined(node))]
    return digest("\n".join(parts).encode())
