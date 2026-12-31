"""The app's log (spec §12): the terminal, and a rotating file of JSON lines.

`setup_logging` is called once by the app factory when it runs for real (tests inject their
settings and leave the process's logging alone). Each app writes its own file,
`<log_dir>/tradedisha-<app>.log`, 10 MB a file with five older ones kept (`.1` is the
newest of those), so two apps on one machine never share one. The older
`tradedisha.log` is read as the full app's history. Each line is one record:
`{"t": epoch ms, "level", "logger", "app", "pkg", "msg", "exc"?}`, so a traceback or a
message with line breaks stays on one line; `pkg` is the package that wrote it
(`tradedisha.<pkg>...`, else the logger's first name: `uvicorn`, `httpx`). `read_entries`
reads them back, newest first, for the Logs drawer.

Nothing secret reaches either output: the values of credential-named parameters
(`client_secret=...`, `"access_token": ...`, `Bearer ...`) are masked, and so is every
value a connector hands to `hide_in_log` (its secret, its tokens).
"""

from __future__ import annotations

import contextlib
import heapq
import importlib.util
import json
import logging
import re
import socket
import sys
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TextIO

from tradedisha.core.apps import app_file_name

LEGACY_FILE = "tradedisha.log"  # the one file every app wrote before there was one per app
LEGACY_APP = "full"  # whose history it is
MAX_BYTES = 10 * 1024 * 1024
BACKUPS = 5
TEXT_FORMAT = "%(asctime)s %(levelname)s [%(app)s] %(name)s %(message)s"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
MASK = "***"


def log_file(app: str) -> str:
    """The app's current log file's name (`tradedisha-nse-bullion.log` for `nse,bullion`)."""
    return f"tradedisha-{app_file_name(app)}.log"


def package_of(logger: str) -> str:
    """The package a logger belongs to: `tradedisha.nse.market.flow` -> nse; another
    library's logger by its first name (`uvicorn.error` -> uvicorn)."""
    parts = logger.split(".")
    if parts[0] == "tradedisha" and len(parts) > 1:
        return parts[1]
    return parts[0]


# -- secrets --------------------------------------------------------------------------

# a value shorter than this is not masked on its own: it would mask ordinary words
MIN_SECRET_LEN = 8
WHY_LEN = 200  # of an error's own words, in `why`
_SECRET_NAMES = (
    r"access_?token|refresh_?token|id_?token|token|client_?secret|api_?secret|secret"
    r"|password|code"
)
# name=value (a URL's query, a form, a detail) and "name": "value" (JSON)
_NAMED = re.compile(
    rf"""(?ix)
    (?<![\w-])(?P<name>{_SECRET_NAMES})
    (?P<sep>=|"\s*:\s*")
    (?P<value>[^\s&"',;)}}]+)
    """
)
_BEARER = re.compile(r"(?i)\bbearer\s+[\w.~+/=-]+")
_hidden: set[str] = set()


def hide_in_log(*values: str | None) -> None:
    """Mask these values wherever they would appear in the log, from now on. Each connector
    hands over its own credentials as it reads them (its secret, each new token)."""
    _hidden.update(v for v in values if v and len(v) >= MIN_SECRET_LEN)


def masked(value: str) -> str | None:
    """What the page may see of a secret: its last four characters, or None when unset."""
    if not value:
        return None
    return "••••" + value[-4:] if len(value) > 8 else "••••"


def redact(text: str) -> str:
    """`text` with every secret masked."""
    for value in sorted(_hidden, key=len, reverse=True):  # a longer one may hold a shorter
        if value in text:
            text = text.replace(value, MASK)
    text = _NAMED.sub(lambda m: f"{m['name']}{m['sep']}{MASK}", text)
    return _BEARER.sub(f"Bearer {MASK}", text)


def why(exc: BaseException) -> str:
    """An error for a line of the log, or of the page: its kind and the first line of what it
    says, every secret masked."""
    said = str(exc).strip().splitlines()
    kind = type(exc).__name__
    return f"{kind}: {redact(said[0])[:WHY_LEN]}" if said else kind


# -- writing ----------------------------------------------------------------------------


class _Context(logging.Filter):
    """Adds the app and the package to every record the handlers see."""

    def __init__(self, app: str) -> None:
        super().__init__()
        self.app = app

    def filter(self, record: logging.LogRecord) -> bool:
        record.app = self.app
        record.pkg = package_of(record.name)
        return True


class _LostLookups(logging.Filter):
    """Leaves out a failed name lookup that nobody waits for any more. uvloop does not end the
    lookup when a connect times out, so with the network down each one fails later by itself, as
    asyncio's "never retrieved" error; whoever connected has logged the failure already."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        return not (
            record.name == "asyncio"
            and isinstance(exc, socket.gaierror)
            and record.getMessage().startswith("Future exception was never retrieved")
        )


class JsonFormatter(logging.Formatter):
    """One record as one line of compact JSON; the traceback, if any, as `exc`."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "t": int(record.created * 1000),
            "level": record.levelname,
            "logger": record.name,
            "app": getattr(record, "app", ""),
            "pkg": getattr(record, "pkg", package_of(record.name)),
            "msg": redact(record.getMessage()),
        }
        exc: str | None = None
        if record.exc_info:
            exc = self.formatException(record.exc_info)
        elif record.exc_text:
            exc = record.exc_text
        if record.stack_info:
            stack = self.formatStack(record.stack_info)
            exc = f"{exc}\n{stack}" if exc is not None else stack
        if exc is not None:
            entry["exc"] = redact(exc)
        return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


class _TextFormatter(logging.Formatter):
    """The terminal's line, with the secrets masked."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class _Terminal(logging.StreamHandler[TextIO]):
    """The terminal handler this module adds; its own class so a second setup finds it."""


class _File(RotatingFileHandler):
    """The file handler this module adds; its own class so a second setup finds it."""


# the loggers given a level of their own by the last setup (a second setup clears them)
_levelled: list[str] = []


def _found(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):  # a parent that is no package, an empty name
        return False


def _logger_name(key: str) -> str | None:
    """A `log_levels` key as a logger: a TradeDisha package's, else the logger of a library
    of that name (installed, though it may create its loggers only when it first logs, as
    httpcore does); None when it is neither."""
    if "." not in key and _found(f"tradedisha.{key}"):
        return f"tradedisha.{key}"
    if key in logging.root.manager.loggerDict or _found(key.partition(".")[0]):
        return key
    return None


@contextlib.contextmanager
def timed(log: logging.Logger, step: str) -> Iterator[None]:
    """One step of the start in the log with how long it took, done or failed, so a slow
    start says where its time went (spec §12.3)."""
    began = time.perf_counter()
    try:
        yield
    finally:
        log.info("start: %s took %d ms", step, round((time.perf_counter() - began) * 1000))


def setup_logging(
    log_dir: Path,
    app: str = "full",
    *,
    level: str = "INFO",
    levels: Mapping[str, str] | None = None,
) -> tuple[Path, list[str]]:
    """Log `level` and up to the terminal (as text) and to the app's rotating file (as
    JSON); a package in `levels` logs from its own level instead. Returns the file's path,
    and the `levels` keys that name no package or logger (the caller reports them).

    Calling it again replaces what an earlier call added, so the handlers are never doubled
    (a dev-server reload, tests). uvicorn sets its own loggers not to pass records up to the
    root, so the file is attached to `uvicorn` too while it is set that way: the server's
    errors ("Exception in ASGI application") reach it. Its access lines (`uvicorn.access`)
    stay out: they do not pass records up either.
    """
    root = logging.getLogger()
    server = logging.getLogger("uvicorn")
    for lg in (root, server):
        for h in [h for h in lg.handlers if isinstance(h, _Terminal | _File)]:
            lg.removeHandler(h)
            h.close()
    for name in _levelled:
        logging.getLogger(name).setLevel(logging.NOTSET)
    _levelled.clear()

    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / log_file(app)
    context = _Context(app)
    terminal = _Terminal(sys.stderr)
    terminal.setFormatter(_TextFormatter(TEXT_FORMAT))
    file = _File(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    file.setFormatter(JsonFormatter())
    for h in (terminal, file):
        h.addFilter(_LostLookups())
        h.addFilter(context)
    root.addHandler(terminal)
    root.addHandler(file)
    root.setLevel(level)
    unknown: list[str] = []
    for key, lv in (levels or {}).items():
        target = _logger_name(key)
        if target is None:
            unknown.append(key)
            continue
        logging.getLogger(target).setLevel(lv)
        _levelled.append(target)
    if not server.propagate:  # as uvicorn sets it up; passing records up, it needs nothing
        server.addHandler(file)
    return path, unknown


# -- reading ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One line of a log file."""

    t: int
    level: str
    logger: str
    msg: str
    exc: str | None = None
    app: str = ""
    pkg: str = ""


def log_files(log_dir: Path, app: str) -> list[Path]:
    """The app's log files that exist, newest first: the current one, then `.1`, `.2` …;
    the full app's then go on into the older shared file's."""
    stems = [log_file(app), *([LEGACY_FILE] if app == LEGACY_APP else [])]
    names = [n for s in stems for n in (s, *(f"{s}.{i}" for i in range(1, BACKUPS + 1)))]
    return [p for p in (log_dir / n for n in names) if p.is_file()]


def log_apps(log_dir: Path) -> list[str]:
    """The apps with a log file in `log_dir`, by their name in its file name."""
    if not log_dir.is_dir():
        return []
    apps = {
        p.name.removeprefix("tradedisha-").split(".log")[0]
        for p in log_dir.glob("tradedisha-*.log*")
    }
    if any(log_dir.glob(f"{LEGACY_FILE}*")):
        apps.add(LEGACY_APP)
    return sorted(apps)


def _lines_backwards(path: Path, block: int) -> Iterator[bytes]:
    """The file's lines, last first, read in blocks from the end (a 10 MB file is not
    loaded whole to show its newest lines)."""
    with path.open("rb") as f:
        pos = f.seek(0, 2)
        tail = b""
        while pos > 0:
            step = min(block, pos)
            pos -= step
            f.seek(pos)
            parts = (f.read(step) + tail).split(b"\n")
            tail = parts[0]  # may continue in the block before
            yield from reversed(parts[1:])
        yield tail


def _text(d: Mapping[str, object], key: str) -> str | None:
    v = d.get(key)
    return v if isinstance(v, str) else None


def _parse(raw: bytes) -> LogEntry | None:
    """A line as an entry; None for anything else (a blank, plain text, a line cut short)."""
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    t, level, msg = d.get("t"), _text(d, "level"), _text(d, "msg")
    if not (isinstance(t, int) and level is not None and msg is not None):
        return None
    logger = _text(d, "logger") or ""
    return LogEntry(
        t=t,
        level=level,
        logger=logger,
        msg=msg,
        exc=_text(d, "exc"),
        app=_text(d, "app") or "",
        pkg=_text(d, "pkg") or package_of(logger),
    )


def _entries(log_dir: Path, app: str, wanted: set[str], block: int) -> Iterator[LogEntry]:
    """The app's entries at the `wanted` levels, newest first (a line written before the
    file named its app is the file's app's)."""
    # a cheap look at the raw line first, so most lines below the level are never parsed
    marks = [f'"level":"{lv}"'.encode() for lv in wanted]
    for path in log_files(log_dir, app):
        for raw in _lines_backwards(path, block):
            if not any(m in raw for m in marks) and b'"level": "' not in raw:
                continue
            e = _parse(raw)
            if e is None or e.level not in wanted:
                continue
            yield e if e.app else replace(e, app=app)


def read_entries(
    log_dir: Path,
    app: str = LEGACY_APP,
    *,
    all_apps: bool = False,
    pkg: str = "",
    min_level: str = "WARNING",
    text: str = "",
    limit: int = 200,
    block: int = 64 * 1024,
) -> tuple[list[LogEntry], bool]:
    """The newest `limit` entries of `app` (every app's, merged by time, with `all_apps`)
    at `min_level` or above, of package `pkg` if given, whose message, module or traceback
    contains `text` (any case), newest first; and whether more were left unread.

    Reads each app's current file, then its older ones, from the end, and stops at the
    limit.
    """
    wanted = set(LEVELS[LEVELS.index(min_level) :])
    needle = text.casefold()
    apps = log_apps(log_dir) if all_apps else [app]
    merged = heapq.merge(*(_entries(log_dir, a, wanted, block) for a in apps), key=lambda e: -e.t)
    out: list[LogEntry] = []
    for e in merged:
        if pkg and e.pkg != pkg:
            continue
        if needle and not any(needle in s.casefold() for s in (e.msg, e.logger, e.exc or "")):
            continue
        if len(out) == limit:
            return out, True
        out.append(e)
    return out, False
