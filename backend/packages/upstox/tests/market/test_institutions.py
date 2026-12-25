"""Upstox's FII and DII activity as core's institution days (spec §19.6). The rows are shaped
as Upstox answered on 23/12/2026."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.upstox import upstox_rest

DAY = date(2026, 12, 22)
FUT, CASH = "NSE_FO|INDEX_FUTURES", "NSE_EQ|CASH"


def _row(d: date, **over: float) -> dict[str, Any]:
    zero = dict.fromkeys(
        ("buy_amount", "sell_amount", "buy_contracts", "sell_contracts", "oi_contracts",
         "oi_amount", "total_long_contracts", "total_short_contracts"), 0
    )  # fmt: skip
    return {"time_stamp": ist_ms(d, 0, 0), **zero, **over}


def _answer(req: httpx.Request, days: list[date]) -> httpx.Response:
    """Upstox's paging: the 30 trading days up to `from`, the newest first."""
    last = date.fromisoformat(req.url.params["from"])
    page = sorted((d for d in days if d <= last), reverse=True)[:30]
    cash = [_row(d, buy_amount=11542.58, sell_amount=14076.89) for d in page]
    data = {CASH: cash}
    if req.url.path.endswith("/fii"):
        data[FUT] = [
            _row(d, buy_amount=2295.77, sell_amount=3091.75, buy_contracts=13283,
                 sell_contracts=17864, total_long_contracts=46137, total_short_contracts=150807)
            for d in page
        ]  # fmt: skip
    return httpx.Response(200, json={"status": "success", "data": data})


async def test_a_day_has_the_futures_in_contracts_and_the_cash_in_crores() -> None:
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return _answer(req, [DAY])

    got = await upstox_rest(handle).institution_days(DAY, DAY)

    assert set(got) == {
        InstitutionDay(DAY, "FII", "index_futures", 13283, 17864, 46137, 150807),
        InstitutionDay(DAY, "FII", "cash", 11542.58, 14076.89),
        InstitutionDay(DAY, "DII", "cash", 11542.58, 14076.89),
    }
    assert [r.url.path for r in seen] == ["/v2/market/fii", "/v2/market/dii"]
    assert seen[0].url.params["data_type"] == f"{FUT},{CASH}"
    assert seen[1].url.params["data_type"] == CASH  # all Upstox has for DIIs
    assert {r.url.params["interval"] for r in seen} == {"1D"}


async def test_a_long_range_is_read_backwards_a_page_at_a_time() -> None:
    days = [DAY - timedelta(days=i) for i in range(70)]
    asked: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/dii"):
            asked.append(req.url.params["from"])
        return _answer(req, days)

    first = DAY - timedelta(days=64)
    got = await upstox_rest(handle).institution_days(first, DAY)

    assert asked == ["2026-12-22", "2026-11-22", "2026-10-23"]
    dii = sorted(r.day for r in got if r.investor == "DII")
    assert dii == sorted(days[:65])  # each once, none before `first`


async def test_history_that_ends_early_ends_the_paging() -> None:
    got = await upstox_rest(lambda r: _answer(r, [DAY])).institution_days(date(2026, 4, 1), DAY)
    assert {r.day for r in got} == {DAY}


@pytest.mark.parametrize("body", [{"data": None}, {"data": {CASH: [{"buy_amount": 1}]}}, {}])
async def test_an_answer_of_another_shape_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="not understood"):
        await upstox_rest(lambda _: httpx.Response(200, json=body)).institution_days(DAY, DAY)


async def test_a_refused_token_reads_as_login_needed() -> None:
    with pytest.raises(LoginNeededError):
        await upstox_rest(lambda _: httpx.Response(401)).institution_days(DAY, DAY)
