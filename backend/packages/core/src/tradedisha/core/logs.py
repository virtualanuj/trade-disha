"""The app's log (enhancement 60): the terminal, and a rotating file of JSON lines.

`setup_logging` is called once by the app factory when it runs for real (tests inject their
settings and leave the process's logging alone). The file is
`<log_dir>/tradedisha.log`, 10 MB a file with five older ones kept (`.1` is the newest of
those). Each line is one record: `{"t": epoch ms, "level", "logger", "msg", "exc"?}`, so a
traceback or a message with line breaks stays on one line. `read_entries` reads it back,
newest first, for the Logs drawer.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TextIO

LOG_FILE = "tradedisha.log"
MAX_BYTES = 10 * 1024 * 1024
BACKUPS = 5
TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class JsonFormatter(logging.Formatter):
    """One record as one line of compact JSON; the traceback, if any, as `exc`."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "t": int(record.created * 1000),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        elif record.exc_text:
            entry["exc"] = record.exc_text
        if record.stack_info:
            stack = self.formatStack(record.stack_info)
            entry["exc"] = f"{entry['exc']}\n{stack}" if "exc" in entry else stack
        return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


class _Terminal(logging.StreamHandler[TextIO]):
    """The terminal handler this module adds; its own class so a second setup finds it."""


class _File(RotatingFileHandler):
    """The file handler this module adds; its own class so a second setup finds it."""


def setup_logging(log_dir: Path, level: int = logging.INFO) -> Path:
    """Log `level` and up to the terminal (as text) and to the rotating file (as JSON);
    returns the file's path.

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

    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / LOG_FILE
    terminal = _Terminal(sys.stderr)
    terminal.setFormatter(logging.Formatter(TEXT_FORMAT))
    file = _File(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    file.setFormatter(JsonFormatter())
    root.addHandler(terminal)
    root.addHandler(file)
    root.setLevel(level)
    if not server.propagate:  # as uvicorn sets it up; passing records up, it needs nothing
        server.addHandler(file)
    return path


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One line of the log file."""

    t: int
    level: str
    logger: str
    msg: str
    exc: str | None = None


def log_files(log_dir: Path) -> list[Path]:
    """The log files that exist, newest first: the current one, then `.1`, `.2` …"""
    names = [LOG_FILE, *(f"{LOG_FILE}.{i}" for i in range(1, BACKUPS + 1))]
    return [p for p in (log_dir / n for n in names) if p.is_file()]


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


def _parse(raw: bytes) -> LogEntry | None:
    """A line as an entry; None for anything else (a blank, plain text, a line cut short)."""
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    t, level, logger, msg, exc = (d.get(k) for k in ("t", "level", "logger", "msg", "exc"))
    if not (isinstance(t, int) and isinstance(level, str) and isinstance(msg, str)):
        return None
    return LogEntry(
        t=t,
        level=level,
        logger=logger if isinstance(logger, str) else "",
        msg=msg,
        exc=exc if isinstance(exc, str) else None,
    )


def read_entries(
    log_dir: Path,
    *,
    min_level: str = "WARNING",
    text: str = "",
    limit: int = 200,
    block: int = 64 * 1024,
) -> tuple[list[LogEntry], bool]:
    """The newest `limit` entries at `min_level` or above whose message, module or
    traceback contains `text` (any case), newest first; and whether more were left unread.

    Reads the current file, then the older ones, from the end, and stops at the limit.
    """
    wanted = set(LEVELS[LEVELS.index(min_level) :])
    # a cheap look at the raw line first, so most lines below the level are never parsed
    marks = [f'"level":"{lv}"'.encode() for lv in wanted]
    needle = text.casefold()
    out: list[LogEntry] = []
    for path in log_files(log_dir):
        for raw in _lines_backwards(path, block):
            if not any(m in raw for m in marks) and b'"level": "' not in raw:
                continue
            e = _parse(raw)
            if e is None or e.level not in wanted:
                continue
            if needle and not any(needle in s.casefold() for s in (e.msg, e.logger, e.exc or "")):
                continue
            if len(out) == limit:
                return out, True
            out.append(e)
    return out, False
