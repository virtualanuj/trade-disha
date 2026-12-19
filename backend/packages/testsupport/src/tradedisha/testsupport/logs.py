"""The app's log in tests: `setup_logging` changes the process's loggers, so these put them
back afterwards; and log files written by hand, for what reads them."""

from __future__ import annotations

import contextlib
import io
import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path

from tradedisha.core.logs import setup_logging


@contextlib.contextmanager
def restored_logging() -> Iterator[None]:
    """Inside, the process's logging may be set up at will; on leaving, the root and
    uvicorn loggers' handlers, levels and propagation, and every logger's level, are as
    they were."""
    loggers = [logging.getLogger(), logging.getLogger("uvicorn")]
    saved = [(lg, list(lg.handlers), lg.level, lg.propagate) for lg in loggers]
    levels = {
        n: lg.level
        for n, lg in logging.root.manager.loggerDict.items()
        if isinstance(lg, logging.Logger)
    }
    try:
        yield
    finally:
        for n, lg in logging.root.manager.loggerDict.items():
            if isinstance(lg, logging.Logger):
                lg.setLevel(levels.get(n, logging.NOTSET))
        for lg, handlers, level, propagate in saved:
            for h in lg.handlers:
                if h not in handlers:
                    h.close()
            lg.handlers[:] = handlers
            lg.setLevel(level)
            lg.propagate = propagate


@contextlib.contextmanager
def log_output(log_dir: Path) -> Iterator[Callable[[], str]]:
    """The app's log set up at DEBUG for the block; the callable gives all it wrote so
    far, the file's lines and then the terminal's."""
    with restored_logging():
        terminal = io.StringIO()
        with contextlib.redirect_stderr(terminal):  # the terminal handler takes stderr now
            path, _ = setup_logging(log_dir, "test", level="DEBUG")

        def written() -> str:
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            return text + terminal.getvalue()

        yield written


def write_log(path: Path, *entries: dict[str, object], junk: str | None = None) -> None:
    """A log file holding `entries` oldest first, with an unreadable line if `junk`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(e) + "\n" for e in entries)
    path.write_text(text + (junk or ""), encoding="utf-8")


def log_entry(t: int, level: str, msg: str, logger: str = "tradedisha.x") -> dict[str, object]:
    return {"t": t, "level": level, "logger": logger, "msg": msg}
