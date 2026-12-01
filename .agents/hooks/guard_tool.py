#!/usr/bin/env python3
"""Antigravity PreToolUse guardrail hook for TradeDisha.

Enforces owner confirmation (`force_ask`) before:
- Running `git commit` (CLAUDE.md: never commit without explicit confirmation).
- Reading `.env` (or `.env.*` other than `.env.example`), which may hold Upstox secrets.
- Touching `data/live.sqlite` or deleting `data/` in shell commands.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

GIT_COMMIT_RE = re.compile(r"(?:^|[;&|\s])git\s+(?:-[Cc]\s+\S+\s+)*commit\b")
DOTENV_CMD_RE = re.compile(
    r"(?:^|[\s/\"'=])\.env(?:\.(?!example\b)[A-Za-z0-9_.-]+)?(?:$|[\s\"'])"
)
LIVE_DB_RE = re.compile(r"\blive\.sqlite(?:-wal|-shm)?\b")
RM_DATA_RE = re.compile(r"(?:^|[;&|\s])rm\s+[^\n;|&]*\bdata(?:/|\s|$)")


def _allow() -> dict[str, str]:
    return {"decision": "allow"}


def _ask(reason: str) -> dict[str, str]:
    return {"decision": "ask", "reason": reason}


def _force_ask(reason: str) -> dict[str, str]:
    return {"decision": "force_ask", "reason": reason}


def _in_workspace(path: str, payload: dict[str, Any]) -> bool:
    if not os.path.isabs(path):
        return True
    resolved = os.path.realpath(path)
    roots = [str(p) for p in (payload.get("workspacePaths") or []) if p]
    if payload.get("cwd"):
        roots.append(str(payload["cwd"]))
    for root in roots:
        root_real = os.path.realpath(root)
        if resolved == root_real or resolved.startswith(root_real + os.sep):
            return True
    return False


def _check_run_command(args: dict[str, Any]) -> dict[str, str]:
    cmd = str(args.get("CommandLine") or "")
    if not cmd:
        return _ask("Empty CommandLine.")
    if GIT_COMMIT_RE.search(cmd):
        return _force_ask(
            "TradeDisha rule (CLAUDE.md): never commit without the owner's explicit "
            "confirmation after showing what will be committed."
        )
    if DOTENV_CMD_RE.search(cmd):
        return _force_ask(
            "Protected file `.env` may contain live Upstox API credentials. "
            "Confirm before accessing it."
        )
    if LIVE_DB_RE.search(cmd) or RM_DATA_RE.search(cmd):
        return _force_ask(
            "Protected workspace data (`data/live.sqlite` or `data/`). "
            "Confirm before accessing or modifying live recordings."
        )
    return _ask("Passed TradeDisha PreToolUse guard.")


def _check_read_file(args: dict[str, Any], payload: dict[str, Any]) -> dict[str, str]:
    raw_path = args.get("Path") or args.get("AbsolutePath") or args.get("TargetFile") or ""
    path = str(raw_path).strip()
    if not path:
        return _ask("Empty file path.")
    name = os.path.basename(path)
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return _force_ask(
            "Protected file `.env` may contain live Upstox API credentials. "
            "Confirm before reading."
        )
    if _in_workspace(path, payload):
        return _allow()
    return _ask("Reading file outside workspace.")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps(_ask("Could not parse PreToolUse payload.")))
        return 0

    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        print(json.dumps(_ask("Invalid toolCall args.")))
        return 0

    if tool_name == "run_command":
        result = _check_run_command(args)
    elif tool_name in {"read_file", "view_file"}:
        result = _check_read_file(args, payload)
    else:
        result = _ask("Unmatched tool.")

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
