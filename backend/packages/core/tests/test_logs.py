"""The app's log file (spec §12): what is written, what is masked, and how the Logs drawer
reads it back."""

import json
import logging
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from tradedisha.core.logs import (
    LEGACY_FILE,
    MASK,
    hide_in_log,
    log_file,
    read_entries,
    redact,
    setup_logging,
    why,
)
from tradedisha.testsupport.logs import log_entry, log_output, restored_logging, write_log


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """setup_logging changes the process's loggers: put them back after the test."""
    with restored_logging():
        yield


LOG_FILE = log_file("full")


def lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.usefixtures("restore_logging")
def test_each_record_is_one_json_line_with_its_traceback(tmp_path: Path) -> None:
    path, _ = setup_logging(tmp_path)
    log = logging.getLogger("tradedisha.test")
    log.info("started\nsecond line")
    try:
        raise ValueError("bad tick")
    except ValueError:
        log.exception("tick %s failed", "NIFTY")

    got = lines(path)
    assert [g["level"] for g in got] == ["INFO", "ERROR"]
    assert got[0]["msg"] == "started\nsecond line"  # kept whole, on one line of the file
    assert got[1]["logger"] == "tradedisha.test"
    assert got[1]["msg"] == "tick NIFTY failed"
    exc = got[1]["exc"]
    assert isinstance(exc, str)
    assert "Traceback" in exc
    assert "ValueError: bad tick" in exc
    assert "exc" not in got[0]
    t = got[1]["t"]
    assert isinstance(t, int)
    assert t > 1_700_000_000_000  # epoch ms


@pytest.mark.usefixtures("restore_logging")
def test_debug_is_left_out(tmp_path: Path) -> None:
    path, _ = setup_logging(tmp_path)
    logging.getLogger("tradedisha.test").debug("noise")
    assert not path.exists() or path.read_text(encoding="utf-8") == ""


@pytest.mark.usefixtures("restore_logging")
def test_a_second_setup_replaces_the_first(tmp_path: Path) -> None:
    setup_logging(tmp_path / "a")
    second, _ = setup_logging(tmp_path / "b")
    logging.getLogger("tradedisha.test").warning("once")

    assert [g["msg"] for g in lines(second)] == ["once"]
    first = tmp_path / "a" / LOG_FILE
    assert not first.exists() or first.read_text(encoding="utf-8") == ""
    files = [
        h for h in logging.getLogger().handlers if type(h).__module__ == "tradedisha.core.logs"
    ]
    assert len(files) == 2  # the terminal and the file, once each


@pytest.mark.usefixtures("restore_logging")
@pytest.mark.parametrize("propagate", [False, True])
def test_the_servers_own_errors_reach_the_file_once(tmp_path: Path, propagate: bool) -> None:
    # uvicorn sets its loggers up not to pass records up to the root logger
    logging.getLogger("uvicorn").propagate = propagate
    path, _ = setup_logging(tmp_path)
    logging.getLogger("uvicorn.error").error("Exception in ASGI application")
    assert [g["logger"] for g in lines(path)] == ["uvicorn.error"]


@pytest.mark.usefixtures("restore_logging")
def test_each_line_names_its_app_and_package(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, _ = setup_logging(tmp_path, "bullion")
    assert path.name == "tradedisha-bullion.log"
    logging.getLogger("tradedisha.bullion.engine.desk").warning("desk")
    logging.getLogger("httpx").warning("request")
    got = lines(path)
    assert [(g["app"], g["pkg"]) for g in got] == [("bullion", "bullion"), ("bullion", "httpx")]
    assert "WARNING [bullion] tradedisha.bullion.engine.desk desk" in capsys.readouterr().err


@pytest.mark.usefixtures("restore_logging")
def test_a_package_logs_from_its_own_level(tmp_path: Path) -> None:
    path, unknown = setup_logging(
        tmp_path, level="WARNING", levels={"upstox": "DEBUG", "nosuch": "DEBUG"}
    )
    assert unknown == ["nosuch"]
    logging.getLogger("tradedisha.upstox.feed.client").debug("verbose")
    logging.getLogger("tradedisha.nse.market.part").info("quiet")
    logging.getLogger("tradedisha.nse.market.part").warning("loud")
    assert [g["msg"] for g in lines(path)] == ["verbose", "loud"]

    # a second setup takes the package's level back
    path, _ = setup_logging(tmp_path / "again", level="WARNING")
    logging.getLogger("tradedisha.upstox.feed.client").debug("verbose")
    assert not path.exists() or path.read_text(encoding="utf-8") == ""


@pytest.mark.usefixtures("restore_logging")
def test_a_level_for_a_library_logger(tmp_path: Path) -> None:
    logging.getLogger("httpx")  # exists once the library is imported
    path, unknown = setup_logging(tmp_path, level="WARNING", levels={"httpx": "INFO"})
    assert unknown == []
    logging.getLogger("httpx").info("HTTP Request: GET https://example.test")
    assert [g["pkg"] for g in lines(path)] == ["httpx"]


@pytest.mark.usefixtures("restore_logging")
def test_a_level_for_a_library_that_has_not_logged_yet(tmp_path: Path) -> None:
    """httpcore makes its loggers on its first request, after the log is set up."""
    _, unknown = setup_logging(tmp_path, levels={"sqlite3": "DEBUG", "": "DEBUG"})
    assert unknown == [""]
    assert logging.getLogger("sqlite3").level == logging.DEBUG


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (
            "HTTP Request: POST https://openapi.ctrader.com/apps/token?grant_type=refresh_token"
            '&refresh_token=r-123&client_id=the-id&client_secret=s-456 "HTTP/1.1 200 OK"',
            "HTTP Request: POST https://openapi.ctrader.com/apps/token?grant_type=refresh_token"
            '&refresh_token=***&client_id=the-id&client_secret=*** "HTTP/1.1 200 OK"',
        ),
        (
            "wss://feed.test/socket?requestId=7&code=abc",
            "wss://feed.test/socket?requestId=7&code=***",
        ),
        ('{"access_token": "abc", "user_id": "X"}', '{"access_token": "***", "user_id": "X"}'),
        ('{"accessToken":"abc","expiresIn":1}', '{"accessToken":"***","expiresIn":1}'),
        ("Authorization: Bearer eyJ.abc-def", "Authorization: Bearer ***"),
        # not credentials: kept
        ("status_code=500 exit code 3", "status_code=500 exit code 3"),
        (
            "Upstox rejected the access token; login needed",
            "Upstox rejected the access token; login needed",
        ),
        (
            "cTrader error CH_ACCESS_TOKEN_INVALID: expired",
            "cTrader error CH_ACCESS_TOKEN_INVALID: expired",
        ),
    ],
)
def test_credential_parameters_are_masked(text: str, want: str) -> None:
    assert redact(text) == want


def test_a_handed_over_value_is_masked_anywhere() -> None:
    hide_in_log("a-very-private-value", "short", None)
    assert redact("x a-very-private-value y") == "x *** y"
    assert redact("short") == "short"  # too short to mask on its own


def test_no_secret_reaches_either_output(tmp_path: Path) -> None:
    hide_in_log("another-private-value")
    with log_output(tmp_path) as written:
        log = logging.getLogger("tradedisha.test")
        log.info("token another-private-value")
        try:
            raise ValueError("client_secret=xyz-secret")
        except ValueError:
            log.exception("failed")
        out = written()
    assert "another-private-value" not in out
    assert "xyz-secret" not in out
    assert out.count("token ***") == 2  # the file and the terminal


def test_newest_first_from_warning_up_by_default(tmp_path: Path) -> None:
    write_log(
        tmp_path / LOG_FILE,
        log_entry(1, "INFO", "a"),
        log_entry(2, "WARNING", "b"),
        log_entry(3, "ERROR", "c"),
        log_entry(4, "INFO", "d"),
    )
    got, more = read_entries(tmp_path)
    assert [e.msg for e in got] == ["c", "b"]
    assert more is False


@pytest.mark.parametrize(
    ("level", "want"),
    [("INFO", ["d", "c", "b", "a"]), ("WARNING", ["c", "b"]), ("ERROR", ["c"])],
)
def test_the_level_is_a_floor(tmp_path: Path, level: str, want: list[str]) -> None:
    write_log(
        tmp_path / LOG_FILE,
        log_entry(1, "INFO", "a"),
        log_entry(2, "WARNING", "b"),
        log_entry(3, "ERROR", "c"),
        log_entry(4, "INFO", "d"),
    )
    got, _ = read_entries(tmp_path, min_level=level)
    assert [e.msg for e in got] == want


def test_text_matches_message_module_or_traceback_in_any_case(tmp_path: Path) -> None:
    tb = {**log_entry(3, "ERROR", "failed"), "exc": "Traceback\nKeyError: 'NIFTY'"}
    write_log(
        tmp_path / LOG_FILE,
        log_entry(1, "WARNING", "feed gap"),
        log_entry(2, "WARNING", "other", logger="tradedisha.nse.market.flow"),
        tb,
    )
    assert [e.msg for e in read_entries(tmp_path, text="GAP")[0]] == ["feed gap"]
    assert [e.msg for e in read_entries(tmp_path, text="flow")[0]] == ["other"]
    got = read_entries(tmp_path, text="keyerror")[0]
    assert [e.msg for e in got] == ["failed"]
    assert got[0].exc == "Traceback\nKeyError: 'NIFTY'"


def test_the_limit_stops_the_read_and_says_there_is_more(tmp_path: Path) -> None:
    write_log(tmp_path / LOG_FILE, *(log_entry(i, "WARNING", str(i)) for i in range(10)))
    got, more = read_entries(tmp_path, limit=3)
    assert [e.msg for e in got] == ["9", "8", "7"]
    assert more is True
    _, more = read_entries(tmp_path, limit=10)
    assert more is False


def test_older_files_are_read_after_the_current_one(tmp_path: Path) -> None:
    write_log(tmp_path / f"{LOG_FILE}.2", log_entry(1, "ERROR", "oldest"))
    write_log(tmp_path / f"{LOG_FILE}.1", log_entry(2, "ERROR", "older"))
    write_log(tmp_path / LOG_FILE, log_entry(3, "ERROR", "now"))
    got, _ = read_entries(tmp_path)
    assert [e.msg for e in got] == ["now", "older", "oldest"]


def test_lines_that_are_not_entries_are_skipped(tmp_path: Path) -> None:
    # a plain-text line, and the end of a line still being written
    write_log(
        tmp_path / LOG_FILE,
        log_entry(1, "ERROR", "kept"),
        junk='2026-12-11 14:00:00 WARNING x plain\n{"t": 2, "level": "ERR',
    )
    got, _ = read_entries(tmp_path)
    assert [e.msg for e in got] == ["kept"]


def test_long_lines_across_read_blocks(tmp_path: Path) -> None:
    long = "x" * 5000
    write_log(tmp_path / LOG_FILE, *(log_entry(i, "ERROR", f"{i}{long}") for i in range(5)))
    got, _ = read_entries(tmp_path, block=1024)
    assert [e.msg[:1] for e in got] == ["4", "3", "2", "1", "0"]
    assert all(len(e.msg) == 5001 for e in got)


def test_the_full_apps_history_goes_on_into_the_shared_file(tmp_path: Path) -> None:
    write_log(tmp_path / f"{LEGACY_FILE}.1", log_entry(1, "ERROR", "oldest"))
    write_log(tmp_path / LEGACY_FILE, log_entry(2, "ERROR", "shared"))
    write_log(tmp_path / f"{LOG_FILE}.1", log_entry(3, "ERROR", "older"))
    write_log(tmp_path / LOG_FILE, log_entry(4, "ERROR", "now"))
    write_log(tmp_path / log_file("bullion"), log_entry(5, "ERROR", "bullion"))
    got, _ = read_entries(tmp_path)
    assert [e.msg for e in got] == ["now", "older", "shared", "oldest"]
    assert {e.app for e in got} == {"full"}  # lines from before the field: the file's app
    got, _ = read_entries(tmp_path, "bullion")
    assert [e.msg for e in got] == ["bullion"]  # never the shared file


def test_all_apps_are_merged_by_time(tmp_path: Path) -> None:
    write_log(tmp_path / LEGACY_FILE, log_entry(1, "ERROR", "shared"))
    write_log(
        tmp_path / LOG_FILE, log_entry(3, "ERROR", "full"), log_entry(6, "ERROR", "full later")
    )
    write_log(
        tmp_path / log_file("bullion"), log_entry(2, "ERROR", "b"), log_entry(5, "ERROR", "b later")
    )
    write_log(tmp_path / f"{log_file('nse')}.1", log_entry(4, "ERROR", "nse"))
    got, more = read_entries(tmp_path, "bullion", all_apps=True, limit=5)
    assert [(e.app, e.msg) for e in got] == [
        ("full", "full later"),
        ("bullion", "b later"),
        ("nse", "nse"),
        ("full", "full"),
        ("bullion", "b"),
    ]
    assert more is True


def test_the_package_filter(tmp_path: Path) -> None:
    write_log(
        tmp_path / LOG_FILE,
        log_entry(1, "ERROR", "a", logger="tradedisha.nse.market.flow"),
        {**log_entry(2, "ERROR", "b", logger="tradedisha.x.y"), "pkg": "upstox"},
        log_entry(3, "ERROR", "c", logger="httpx"),
    )
    assert [e.msg for e in read_entries(tmp_path, pkg="nse")[0]] == ["a"]
    assert [e.msg for e in read_entries(tmp_path, pkg="upstox")[0]] == ["b"]  # as written
    assert [e.msg for e in read_entries(tmp_path, pkg="httpx")[0]] == ["c"]


def test_no_file_yet_reads_as_empty(tmp_path: Path) -> None:
    assert read_entries(tmp_path / "nothing") == ([], False)


@pytest.mark.parametrize(
    ("exc", "want"),
    [
        (ConnectionError("no route to host"), "ConnectionError: no route to host"),
        (TimeoutError(), "TimeoutError"),
        (RuntimeError("refused\nFor more information see the docs"), "RuntimeError: refused"),
        (
            OSError("cannot open wss://feed.example/v3?code=one-time-1234&x=1"),
            f"OSError: cannot open wss://feed.example/v3?code={MASK}&x=1",
        ),
    ],
)
def test_why_gives_an_errors_kind_and_first_line_with_secrets_masked(
    exc: Exception, want: str
) -> None:
    assert why(exc) == want


@pytest.mark.usefixtures("restore_logging")
def test_a_name_lookup_nobody_waits_for_any_more_is_left_out(tmp_path: Path) -> None:
    """uvloop leaves the lookup of a connect that timed out to fail by itself. Whoever connected
    has said so; any other error nobody read is still logged."""
    path, _ = setup_logging(tmp_path)
    log = logging.getLogger("asyncio")
    unread = "Future exception was never retrieved\nfuture: <Future>"
    lookup = socket.gaierror(8, "nodename nor servname provided, or not known")
    log.error(unread, exc_info=lookup)
    log.error(unread, exc_info=ValueError("a fault of ours"))
    log.error("Task exception was never retrieved", exc_info=lookup)
    setup_logging(tmp_path)  # a second setup leaves it so
    log.error(unread, exc_info=lookup)
    assert [str(g["exc"]).splitlines()[-1] for g in lines(path)] == [
        "ValueError: a fault of ours",
        f"socket.gaierror: {lookup}",
    ]
