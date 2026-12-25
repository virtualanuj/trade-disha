"""An app gate (spec §29): `python -m tradedisha.testsupport.gate <app>`, run
with the Python of the app's own environment (`.venv-<app>`, `scripts/app-gate.sh`).

Every test has already run in the full environment, the apps' own included, so a gate runs
only what can catch a package the app leaves out: that it is not installed, mypy over the
app's packages, collecting their tests and the app's, and its smoke test, which starts it.
An import of a left-out package fails one of these.

`<app>` may be a list (`nse,bullion`, spec §2.2): its environment holds every listed app's
packages, and the gate starts the list instead, which no single app's test does.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from tradedisha.core.apps import app_file_name, app_names
from tradedisha.core.main import create_app
from tradedisha.core.modules import select_app
from tradedisha.testsupport.apps import (
    PACKAGES,
    app_settings,
    depends_on,
    installed,
    left_out,
    other_apps,
)
from tradedisha.testsupport.imports import imported, reached

BACKEND = PACKAGES.parent
SUPPORT = PACKAGES / "testsupport" / "src" / "tradedisha" / "testsupport"
SUPPORT_MODULE = "tradedisha.testsupport."


def say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def support_imports(path: Path) -> set[str]:
    """The testsupport modules a file imports (`app`, `bullion`, ...), by name."""
    names = {n.removeprefix(SUPPORT_MODULE) for n in imported(path) if n.startswith(SUPPORT_MODULE)}
    return {n for n in names if (SUPPORT / f"{n}.py").is_file()}


def support_used(roots: Iterable[str]) -> list[str]:
    """The testsupport modules the app's tests reach through their imports, as paths.

    mypy silences errors in any folder an editable install names, testsupport's source
    among them, so a helper only followed from a test is never checked: these are listed
    as files instead. A helper no test of the app reaches (`nse.py` in the bullion gate) is
    left to the full gates."""
    files = [f for root in roots for f in BACKEND.joinpath(root).rglob("*.py")]
    used = set().union(*(support_imports(f) for f in files))
    seen = reached(used, lambda name: support_imports(SUPPORT / f"{name}.py"))
    return [str((SUPPORT / f"{n}.py").relative_to(BACKEND)) for n in sorted(seen)]


def mypy_config(app: str, packages: Sequence[str]) -> str:
    """The workspace's mypy settings over the app's packages alone: their sources are the
    only ones on `mypy_path` (with testsupport's, which the tests import), so an import of a
    left-out package resolves nowhere."""
    with (BACKEND / "pyproject.toml").open("rb") as f:
        base: dict[str, Any] = tomllib.load(f)["tool"]["mypy"]
    srcs = [f"packages/{p}/src" for p in packages]
    tests = [f"packages/{p}/tests" for p in packages if (PACKAGES / p / "tests").is_dir()]
    apps = [f"apps/{a}" for a in app_names(app)]
    roots = [*tests, *apps]
    base |= {
        "files": [*srcs, *roots, *support_used(roots)],
        "mypy_path": [*srcs, *(f"{a}/src" for a in apps), "packages/testsupport/src"],
        "cache_dir": f".mypy_cache-{app_file_name(app)}",
    }
    lines = ["[mypy]"]
    for key, value in base.items():
        if key == "overrides":
            continue
        joint = "|" if key == "exclude" else ","  # one regex in the ini form
        text = joint.join(value) if isinstance(value, list) else str(value)
        lines.append(f"{key} = {text.lower() if isinstance(value, bool) else text}")
    for override in base.get("overrides", []):
        modules = override["module"]
        names = modules if isinstance(modules, list) else [modules]
        lines.append(f"[mypy-{','.join(names)}]")
        lines += [f"{k} = {str(v).lower()}" for k, v in override.items() if k != "module"]
    return "\n".join(lines) + "\n"


def run(step: str, args: Sequence[str], *, brief: bool = False) -> bool:
    """One step in the environment's Python; `brief` shows only its last line unless it
    fails (collection lists every file)."""
    say(f"-- {step}")
    cmd = [sys.executable, "-m", *args]
    done = subprocess.run(cmd, cwd=BACKEND, check=False, capture_output=brief, text=True)
    if brief:
        out = (done.stdout + done.stderr).strip()
        say(out if done.returncode != 0 else out.splitlines()[-1] if out else "")
    if done.returncode != 0:
        say(f"app gate: {step} failed")
    return done.returncode == 0


def starts(app: str) -> bool:
    """The app starts on the synthetic feed with the modules it declares."""
    from fastapi.testclient import TestClient  # noqa: PLC0415 - a single app's gate needs none

    say(f"-- start {app}")
    declared = list(select_app(app).modules)
    with (
        tempfile.TemporaryDirectory() as tmp,
        TestClient(create_app(app_settings(app, Path(tmp)))) as client,
    ):
        health = client.get("/api/health").json()
    say(f"runs {health['app']}: {', '.join(health['modules'])}")
    started = bool(health["app"] == app and health["modules"] == declared)
    if not started:
        say(f"app gate: {app} did not start as one app")
    return started


def environment_fault(app: str) -> str | None:
    """What this environment has that the app's own would not, if anything."""
    if present := sorted(p for p in left_out(app) if installed(p)):
        return f"left-out packages are installed: {', '.join(present)}"
    if apps := sorted(other_apps(app)):
        return f"other apps are installed: {', '.join(apps)}"
    return None


def checks_types(app: str, packages: Sequence[str]) -> bool:
    with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as f:
        f.write(mypy_config(app, packages))
    config = Path(f.name)
    try:
        return run("mypy", ["mypy", "--config-file", str(config)])
    finally:
        config.unlink()


def collects(app: str, packages: Sequence[str]) -> bool:
    tests = [f"packages/{p}/tests" for p in packages if (PACKAGES / p / "tests").is_dir()]
    tests += [f"apps/{a}/tests" for a in app_names(app)]
    return run("collect", ["pytest", "--collect-only", "-q", *tests], brief=True)


def runs(app: str) -> bool:
    """One app's smoke test starts it; a list, which has none, is started here."""
    if len(app_names(app)) > 1:
        return starts(app)
    smoke = f"apps/{app}/tests/test_{app}_smoke.py"
    return run("smoke test", ["pytest", "-q", "--no-header", smoke])


def gate(app: str) -> bool:
    packages = sorted(depends_on(app))
    say(f"packages: {', '.join(packages)}")
    if fault := environment_fault(app):
        say(f"app gate: {fault}")
        return False
    say(f"left out (not installed): {', '.join(sorted(left_out(app)))}")
    return checks_types(app, packages) and collects(app, packages) and runs(app)


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1:
        say("usage: python -m tradedisha.testsupport.gate <app>")
        return 2
    return 0 if gate(argv[0]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
