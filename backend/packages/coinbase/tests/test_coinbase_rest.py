"""Coinbase's public REST (E98): which contract is read, and its recent minutes."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from tradedisha.coinbase.rest import CoinbaseRest, carried, front_contracts, parse_candles
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.testsupport.coinbase import MINUTE, NOW, PRODUCTS, Rest, candle, product

CODES = {"gold": "GOL", "silver": "SLR"}
KEY = "CB|GOL-27JAN27"


def test_each_metal_reads_its_most_traded_dated_contract() -> None:
    got = front_contracts(PRODUCTS, CODES, NOW)
    assert {n: c.symbol for n, c in got.items()} == {"gold": "GOL-27JAN27", "silver": "SLR-24FEB27"}
    assert got["gold"].expiry == date(2027, 1, 27)
    assert got["gold"].prev_close == 3607.5


@pytest.mark.parametrize(
    "row",
    [
        product("GOL", "PERP", "2099-01-01T00:00:00Z", "99999", kind="PERPETUAL"),
        product("GOL", "24DEC26", "2026-12-24T01:00:00Z", "99999"),  # a day from its expiry
        product("GOL", "22DEC26", "2026-12-22T18:30:00Z", "99999"),
        product("GOL", "27FEB27", "2027-02-27T18:30:00Z", "99999", venue="other"),
        {"product_id": "GOL-X", "future_product_details": None},
        {"product_id": "GOL-X", "future_product_details": {"contract_code": "GOL"}},
        "not a row",
    ],
)
def test_a_perpetual_an_expiring_and_a_broken_row_are_passed_over(row: object) -> None:
    assert front_contracts([row, *PRODUCTS], CODES, NOW)["gold"].symbol == "GOL-27JAN27"


def test_equal_volume_takes_the_nearer_expiry() -> None:
    rows = [
        product("GOL", "29MAR27", "2027-03-29T17:30:00Z", "0"),
        product("GOL", "27JAN27", "2027-01-27T18:30:00Z", "0", settlement=""),
    ]
    gold = front_contracts(rows, CODES, NOW)["gold"]
    assert (gold.symbol, gold.prev_close) == ("GOL-27JAN27", None)


def test_a_metal_with_no_contract_is_left_out() -> None:
    assert set(front_contracts(PRODUCTS[:3], CODES, NOW)) == {"gold"}


async def test_the_contracts_come_from_the_public_futures_list() -> None:
    server = Rest()
    rest = CoinbaseRest(transport=server.transport)
    got = await rest.contracts(CODES, NOW)
    await rest.close()
    assert set(got) == {"gold", "silver"}
    (url,) = server.asked
    assert (url.scheme, url.host) == ("https", "api.coinbase.com")
    assert url.path == "/api/v3/brokerage/market/products"
    assert url.params["product_type"] == "FUTURE"


async def test_a_refusal_raises() -> None:
    server = Rest()
    server.failing = True
    rest = CoinbaseRest(transport=server.transport)
    with pytest.raises(httpx.HTTPStatusError):
        await rest.contracts(CODES, NOW)
    await rest.close()


def test_candles_are_read_oldest_first_and_a_broken_one_is_dropped() -> None:
    rows = [candle(MINUTE, 3601), candle(MINUTE - MINUTE_MS, 3600), {"start": "x"}, "no"]
    got = parse_candles(KEY, rows)
    assert [(c.minute_ts, c.close) for c in got] == [(MINUTE - MINUTE_MS, 3600), (MINUTE, 3601)]
    # Coinbase's volume is left out: the live minutes, made from quotes, have none
    assert {(c.key, c.volume) for c in got} == {(KEY, 0)}


def _bar(minute_ms: int, close: float) -> Candle:
    return Candle(KEY, minute_ms, close, close, close, close, 0)


def test_minutes_without_a_trade_carry_the_last_price() -> None:
    start = MINUTE - 4 * MINUTE_MS
    got = carried([_bar(start, 10.0), _bar(start + 2 * MINUTE_MS, 12.0)], MINUTE)
    assert [(c.minute_ts, c.close) for c in got] == [
        (start, 10.0),
        (start + MINUTE_MS, 10.0),
        (start + 2 * MINUTE_MS, 12.0),
        (start + 3 * MINUTE_MS, 12.0),
    ]
    assert carried([], MINUTE) == []


async def test_a_day_of_minutes_is_asked_for_in_pages_and_ends_before_this_minute() -> None:
    server = Rest(
        candles=[
            candle(MINUTE - 700 * MINUTE_MS, 3590),
            candle(MINUTE - 2 * MINUTE_MS, 3600),
            candle(MINUTE, 3999),  # still forming
        ]
    )
    rest = CoinbaseRest(transport=server.transport)
    got = await rest.minutes("GOL-27JAN27", KEY, MINUTE - 700 * MINUTE_MS, MINUTE)
    await rest.close()
    assert len(got) == 700
    assert (got[0].close, got[-2].close, got[-1].close) == (3590, 3600, 3600)
    assert got[-1].minute_ts == MINUTE - MINUTE_MS
    assert len(server.asked) == 3
    assert {u.path for u in server.asked} == {
        "/api/v3/brokerage/market/products/GOL-27JAN27-CDE/candles"
    }
    assert all(int(u.params["end"]) - int(u.params["start"]) <= 300 * 60 for u in server.asked)


async def test_minutes_from_a_quiet_start_take_the_last_trade_before_it() -> None:
    server = Rest(candles=[candle(MINUTE - 20 * MINUTE_MS, 3600)])
    rest = CoinbaseRest(transport=server.transport)
    got = await rest.minutes("GOL-27JAN27", KEY, MINUTE - 3 * MINUTE_MS, MINUTE)
    await rest.close()
    assert [c.minute_ts for c in got] == [MINUTE - i * MINUTE_MS for i in (3, 2, 1)]
    assert {c.close for c in got} == {3600}
