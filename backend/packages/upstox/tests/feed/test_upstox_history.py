"""Upstox's minute history behind the bias research (E76): parsing, keys, pacing, back-off,
and the token never appearing in a log or an error."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date
from pathlib import Path

import httpx
import pytest

from tradedisha.core.connections import LoginNeededError
from tradedisha.core.feed.history import HistCandle, HistoryError
from tradedisha.core.store.db import connect
from tradedisha.upstox.auth import valid_token
from tradedisha.upstox.feed.history import UpstoxHistory, expired_key, live_key, parse_rows

TOKEN = "secret-token-value"
ROW = ["2026-12-08T09:15:00+05:30", 100.0, 104.0, 99.0, 103.0, 1200, 55000]
MIN_0915 = 1_796_701_500_000  # 2026-12-08 09:15 IST, epoch ms


def test_rows_parse_to_candles_oldest_first_with_oi() -> None:
    later = ["2026-12-08T09:16:00+05:30", 103.0, 105.0, 102.0, 104.0, 800, 56000]
    out = parse_rows("NSE_FO|42754", [later, ROW])  # Upstox sends newest first
    assert out == [
        HistCandle("NSE_FO|42754", MIN_0915, 100.0, 104.0, 99.0, 103.0, 1200, 55000),
        HistCandle("NSE_FO|42754", MIN_0915 + 60_000, 103.0, 105.0, 102.0, 104.0, 800, 56000),
    ]


def test_an_index_row_has_no_oi() -> None:
    row = ["2026-12-08T09:15:00+05:30", 25800.0, 25810.0, 25790.0, 25805.0, 0, 0]
    (c,) = parse_rows("NSE_INDEX|Nifty 50", [row])
    assert c.oi is None
    assert c.v == 0


def test_expired_keys_carry_the_expiry_and_strip_back() -> None:
    assert expired_key("NSE_FO|42755", date(2026, 12, 8)) == "NSE_FO|42755|08-12-2026"
    assert live_key("NSE_FO|42755|08-12-2026") == "NSE_FO|42755"
    assert live_key("NSE_INDEX|Nifty 50") == "NSE_INDEX|Nifty 50"


class Recorder:
    """A mock Upstox: answers in turn from `replies`, recording each request."""

    def __init__(self, *replies: httpx.Response) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.replies.pop(0)


def candles(*rows: list[object]) -> httpx.Response:
    return httpx.Response(200, json={"status": "success", "data": {"candles": list(rows)}})


def client(rec: Recorder, sleeps: list[float] | None = None) -> UpstoxHistory:
    slept = sleeps if sleeps is not None else []
    return UpstoxHistory(
        TOKEN,
        transport=httpx.MockTransport(rec),
        per_second=1000.0,
        sleep=slept.append,
    )


def test_a_listed_contract_comes_from_the_v3_candles() -> None:
    rec = Recorder(candles(ROW))
    out = client(rec).candles(
        "NSE_FO|58875",
        date(2026, 11, 24),
        date(2026, 12, 15),
        expiry=date(2026, 12, 29),
        today=date(2026, 12, 16),
    )
    assert [c.c for c in out] == [103.0]
    (req,) = rec.requests
    assert "/v3/historical-candle/NSE_FO%7C58875/minutes/1/2026-12-15/2026-11-24" in str(req.url)
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"


def test_today_comes_from_the_intraday_candles() -> None:
    """Upstox's historical candles stop at yesterday; today's are the intraday ones."""
    later = ["2026-12-08T09:16:00+05:30", *ROW[1:]]
    rec = Recorder(candles(ROW), candles(later))
    out = client(rec).candles(
        "NSE_FO|58875",
        date(2026, 12, 14),
        date(2026, 12, 16),
        expiry=date(2026, 12, 29),
        today=date(2026, 12, 16),
    )
    hist, intraday = (str(r.url) for r in rec.requests)
    assert "/v3/historical-candle/NSE_FO%7C58875/minutes/1/2026-12-15/2026-12-14" in hist
    assert intraday.endswith("/v3/historical-candle/intraday/NSE_FO%7C58875/minutes/1")
    assert [c.minute_ts - out[0].minute_ts for c in out] == [0, 60_000]

    rec = Recorder(candles(ROW))
    today = date(2026, 12, 16)
    client(rec).candles("NSE_FO|58875", today, today, expiry=date(2026, 12, 29), today=today)
    assert [str(r.url).split("/historical-candle/")[1] for r in rec.requests] == [
        "intraday/NSE_FO%7C58875/minutes/1"
    ]


def test_an_expired_contract_comes_from_the_expired_api_under_its_live_key() -> None:
    rec = Recorder(candles(ROW))
    out = client(rec).candles(
        "NSE_FO|42754",
        date(2026, 12, 2),
        date(2026, 12, 8),
        expiry=date(2026, 12, 8),
        today=date(2026, 12, 16),
    )
    url = str(rec.requests[0].url)
    assert (
        "/v2/expired-instruments/historical-candle/NSE_FO%7C42754%7C08-12-2026/1minute/"
        "2026-12-08/2026-12-02" in url
    )
    assert out[0].key == "NSE_FO|42754"


def test_too_many_requests_backs_off_then_succeeds() -> None:
    sleeps: list[float] = []
    rec = Recorder(httpx.Response(429), httpx.Response(429), candles(ROW))
    out = client(rec, sleeps).candles(
        "NSE_INDEX|Nifty 50", date(2026, 12, 8), date(2026, 12, 8), today=date(2026, 12, 16)
    )
    assert len(out) == 1
    assert len(rec.requests) == 3
    assert [s for s in sleeps if s >= 1] == [1.0, 2.0]  # doubling back-off


def test_an_expired_login_says_to_log_in_without_the_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rec = Recorder(httpx.Response(401, json={"errors": [{"message": "Invalid token"}]}))
    with caplog.at_level(logging.DEBUG), pytest.raises(LoginNeededError) as err:
        client(rec).candles(
            "NSE_INDEX|Nifty 50", date(2026, 12, 8), date(2026, 12, 8), today=date(2026, 12, 16)
        )
    assert "log in" in str(err.value)
    assert TOKEN not in str(err.value)
    assert TOKEN not in caplog.text


def test_another_failure_names_the_contract_not_the_token() -> None:
    rec = Recorder(httpx.Response(400, text="Invalid Instrument key"))
    with pytest.raises(HistoryError) as err:
        client(rec).candles(
            "MCX_FO|1", date(2026, 12, 8), date(2026, 12, 8), today=date(2026, 12, 16)
        )
    assert "MCX_FO|1" in str(err.value)
    assert "400" in str(err.value)
    assert TOKEN not in str(err.value)


def test_requests_are_paced() -> None:
    sleeps: list[float] = []
    clock = iter([0.0, 0.05])  # read once per request
    rec = Recorder(candles(ROW), candles(ROW))
    c = UpstoxHistory(
        TOKEN,
        transport=httpx.MockTransport(rec),
        per_second=5.0,
        sleep=sleeps.append,
        now=lambda: next(clock),
    )
    for _ in range(2):
        c.candles(
            "NSE_INDEX|Nifty 50", date(2026, 12, 8), date(2026, 12, 8), today=date(2026, 12, 16)
        )
    assert sleeps == [pytest.approx(0.15)]  # 0.2 s apart at five a second


def _db_with_login(tmp_path: Path, expires_at: int) -> Path:
    db = tmp_path / "app.sqlite"
    conn = connect(db)
    conn.execute(
        "INSERT INTO sessions (token, obtained_at, expires_at) VALUES (?, ?, ?)",
        (TOKEN, expires_at - 3_600_000, expires_at),
    )
    conn.execute("INSERT INTO upstox_login (id, method) VALUES (1, 'daily')")
    conn.close()
    return db


def test_the_login_is_read_from_the_apps_database_while_valid(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Research never reads `sessions` itself: the Upstox side does, read-only."""
    db = _db_with_login(tmp_path, expires_at=MIN_0915 + 60_000)
    with caplog.at_level(logging.DEBUG):
        src = UpstoxHistory.from_database(db, now_ms=MIN_0915)
    assert isinstance(src, UpstoxHistory)
    assert TOKEN not in caplog.text
    ro = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    assert valid_token(ro, MIN_0915) == TOKEN
    assert valid_token(ro, MIN_0915 + 60_000) is None  # at its cut-off: expired
    ro.close()


def test_an_expired_login_stops_the_pull_without_the_token(tmp_path: Path) -> None:
    db = _db_with_login(tmp_path, expires_at=MIN_0915)
    with pytest.raises(SystemExit) as err:
        UpstoxHistory.from_database(db, now_ms=MIN_0915 + 1)
    assert "log in" in str(err.value)
    assert TOKEN not in str(err.value)
