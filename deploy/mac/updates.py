#!/usr/bin/env python3
"""What the live app is told of its updates (docs/deploy.md, Part 5; spec §2.6): writes
`updates.json` in the home, which the app reads. Run by live.sh; the standard library alone.

    updates.py check --home H --build CLONE --db FILE     look at the source and write the file
    updates.py mark --home H --kind upgrade --state running|failed [--message M]
    updates.py clear --home H                             the action is over
    updates.py request FILE                               print a request's "what at_ms"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

FETCH_S = 60  # no check waits on the network for longer
MOST = 50  # commits listed of an update, and titles of a past one
SECTION = re.compile(r"^## \[([^\]]+)\](?: - (\d{4}-\d{2}-\d{2}))?\s*$", re.M)


def git(build: Path, *args: str, timeout: int | None = None) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # never a question nobody is there to answer
    done = subprocess.run(
        ["git", "-C", str(build), *args], capture_output=True, text=True, timeout=timeout, env=env
    )
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["git failed"])[-1])
    return done.stdout.strip()


def known(build: Path, rev: str) -> bool:
    try:
        git(build, "rev-parse", "--verify", "--quiet", rev + "^{commit}")
    except RuntimeError:
        return False
    return True


def is_ancestor(build: Path, older: str, newer: str) -> bool:
    try:
        git(build, "merge-base", "--is-ancestor", older, newer)
    except RuntimeError:
        return False
    return True


def lines_of(file: Path, key: str) -> list[str]:
    try:
        text = file.read_text()
    except OSError:
        return []
    return [ln[len(key) + 2 :].strip() for ln in text.splitlines() if ln.startswith(key + ": ")]


def schema(db: Path) -> str:
    """Each package's schema version, as live.sh reads them."""
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        rows = conn.execute("SELECT module, version FROM schema_versions ORDER BY module").fetchall()
        conn.close()
    except sqlite3.Error:
        return ""
    return ",".join(f"{m}:{v}" for m, v in rows)


def release_commit(folder: Path) -> str:
    """A release's commit: its record's, else its first bundle's (the short one)."""
    for found in lines_of(folder / "RELEASE", "commit"):
        return found
    for manifest in sorted(folder.glob("*/MANIFEST")):
        for found in lines_of(manifest, "commit"):
            return found.split()[0]
    return ""


def went_live_ms(folder: Path) -> int:
    for said in reversed(lines_of(folder / "RELEASE", "switched")):
        when = datetime.strptime(said.split()[0], "%Y-%m-%dT%H:%M:%SZ")
        return int(when.replace(tzinfo=timezone.utc).timestamp() * 1000)
    try:  # a release from before the records: its folder's name is its local time
        return int(datetime.strptime(folder.name[:15], "%Y%m%d-%H%M%S").timestamp() * 1000)
    except ValueError:
        return 0


def version_of(build: Path, commit: str) -> str:
    """The last release's name and the commits past it: `2.1.1 + 7 commits`."""
    try:
        said = git(build, "describe", "--tags", "--match", "release-*", "--long", commit)
    except RuntimeError:
        return commit[:7]
    name, past, _ = said[len("release-") :].rsplit("-", 2)
    return name if past == "0" else f"{name} + {past} commit{'s' if past != '1' else ''}"


def history(home: Path, build: Path) -> list[dict]:
    ran = (p for p in (home / "releases").iterdir() if lines_of(p / "RELEASE", "switched"))
    # the last to go live first: what runs, after a rollback too
    folders = sorted(ran, key=lambda p: (went_live_ms(p), p.name), reverse=True)
    commits = [release_commit(f) for f in folders]
    out = []
    for i, (folder, commit) in enumerate(zip(folders, commits)):
        if not commit or not known(build, commit):
            continue
        earlier = next((c for c in commits[i + 1 :] if c and known(build, c)), None)
        if earlier and is_ancestor(build, earlier, commit):
            titles = git(build, "log", f"-{MOST}", "--format=%s", f"{earlier}..{commit}")
        else:  # the first known, or one that went back: what it is, not what it brought
            titles = git(build, "log", "-1", "--format=%s", commit)
        out.append(
            {
                "release": folder.name,
                "commit": git(build, "rev-parse", "--short", commit),
                "at_ms": went_live_ms(folder),
                "titles": titles.splitlines(),
            }
        )
    return out[:5]


def changelog(build: Path, commit: str) -> list[dict]:
    """The Unreleased section and the last release's, of the changelog as the commit has it."""
    try:
        text = git(build, "show", f"{commit}:CHANGELOG.md")
    except RuntimeError:
        return []
    heads = list(SECTION.finditer(text))
    out = []
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out.append(
            {"name": head[1], "date": head[2], "text": text[head.end() : end].strip()[:8000]}
        )
    released = [s for s in out if s["date"]]
    return [s for s in out if s["name"] == "Unreleased" and s["text"]] + released[:1]


def rollback_to(home: Path, build: Path, current: str, now_schema: str) -> dict | None:
    """The release that ran before, when the database is still as it left it."""
    said = lines_of(home / "releases" / current / "RELEASE", "previous")
    if not said or not said[-1]:
        return None
    before = (home / said[-1]).parent
    if not (home / said[-1] / "run.sh").exists() or before.name == current:
        return None
    was = lines_of(before / "RELEASE", "schema-after")
    if was and was[-1] != now_schema:
        return None
    commit = release_commit(before)
    return {"release": before.name, "commit": commit[:7]}


def read(home: Path) -> dict:
    try:
        return json.loads((home / "updates.json").read_text())
    except (OSError, ValueError):
        return {}


def write(home: Path, body: dict) -> None:
    beside = home / "updates.json.tmp"
    beside.write_text(json.dumps(body, indent=1))
    os.replace(beside, home / "updates.json")


def check(home: Path, build: Path, db: Path) -> None:
    link = os.readlink(home / "current")  # releases/<id>/<app>
    current = Path(link).parent.name
    body = {"checked_ms": int(time.time() * 1000), "error": None, "action": read(home).get("action")}
    try:
        git(build, "fetch", "--quiet", "--tags", "origin", "main", timeout=FETCH_S)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        body["error"] = f"the source was not reached: {exc}"[:300]
    commit = release_commit(home / "releases" / current)
    if not commit or not known(build, commit):
        body["error"] = body["error"] or "the commit that runs is not in the source's copy"
        write(home, body)
        return
    full = git(build, "rev-parse", commit)
    body["running"] = {
        "release": current,
        "commit": full[:7],
        "at_ms": went_live_ms(home / "releases" / current),
        "version": version_of(build, full),
    }
    body["history"] = history(home, build)
    body["changelog"] = changelog(build, full)
    body["rollback"] = rollback_to(home, build, current, schema(db))
    if known(build, "origin/main"):
        fmt = "--format=%H%x1f%s%x1f%an%x1f%ct"
        new = git(build, "log", f"-{MOST}", fmt, f"{full}..origin/main").splitlines()
        body["available"] = [
            {"commit": h[:7], "title": s, "author": a, "at_ms": int(t) * 1000}
            for h, s, a, t in (ln.split("\x1f") for ln in new)
        ]
        body["ahead"] = int(git(build, "rev-list", "--count", f"origin/main..{full}"))
        forward = bool(new) and body["ahead"] == 0
        body["target"] = git(build, "rev-parse", "origin/main") if forward else None
        changed = git(build, "diff", "--name-only", full, "origin/main") if forward else ""
        body["migrates"] = "/store/migrations/" in changed
    write(home, body)


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--home", type=Path, required=True)
    c.add_argument("--build", type=Path, required=True)
    c.add_argument("--db", type=Path, required=True)
    m = sub.add_parser("mark")
    m.add_argument("--home", type=Path, required=True)
    m.add_argument("--kind", required=True)
    m.add_argument("--state", required=True)
    m.add_argument("--message", default="")
    x = sub.add_parser("clear")
    x.add_argument("--home", type=Path, required=True)
    r = sub.add_parser("request")
    r.add_argument("file", type=Path)
    args = p.parse_args()
    if args.cmd == "check":
        check(args.home, args.build, args.db)
    elif args.cmd == "request":
        asked = json.loads(args.file.read_text())
        what = asked.get("commit") or asked.get("release") or ""
        if not re.fullmatch(r"[0-9A-Za-z._-]{1,64}", what):
            sys.exit("not a request")
        sys.stdout.write(f"{what} {int(asked['at_ms'])}\n")
    else:
        body = read(args.home)
        body.setdefault("checked_ms", int(time.time() * 1000))
        body["action"] = None
        if args.cmd == "mark":
            body["action"] = {
                "kind": args.kind,
                "state": args.state,
                "at_ms": int(time.time() * 1000),
                "message": args.message[:500],
            }
        write(args.home, body)


if __name__ == "__main__":
    main()
