"""What an answer from Upstox's REST API means: a 401 is a login that ended, any other failure
an error, and the rest its `data` (spec §13.4)."""

from __future__ import annotations

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.upstox.rest import bearer, check, data_of


def _answer(status: int, body: object = None) -> httpx.Response:
    request = httpx.Request("GET", "https://api.upstox.com/v2/anything")
    return httpx.Response(status, json=body if body is not None else {}, request=request)


def test_a_401_means_log_in_again() -> None:
    with pytest.raises(LoginNeededError, match=r"^quote request rejected$"):
        check(_answer(401), "quote request")


@pytest.mark.parametrize("status", [400, 403, 429, 500, 503])
def test_any_other_failure_is_an_error_of_its_own(status: int) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        check(_answer(status), "quote request")


def test_an_answer_that_is_fine_passes() -> None:
    check(_answer(200), "quote request")


def test_the_data_of_a_good_answer() -> None:
    assert data_of(_answer(200, {"status": "success", "data": [1, 2]}), "candle request") == [1, 2]
    assert data_of(_answer(200, {"status": "success"}), "candle request") is None


def test_the_data_of_a_refused_answer_is_never_read() -> None:
    with pytest.raises(LoginNeededError, match=r"^candle request rejected$"):
        data_of(_answer(401, {"data": [1]}), "candle request")


def test_the_header_carries_the_token() -> None:
    assert bearer("abc") == {"Authorization": "Bearer abc", "Accept": "application/json"}
