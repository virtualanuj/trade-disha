"""Upstox's full quote, as a market reads it before the first tick."""

import httpx

from tradedisha.core.connections.sources import Quote
from tradedisha.testsupport.mcx_files import REAL_QUOTE
from tradedisha.upstox.feed.client import fetch_quotes, parse_full_quote


def test_full_quote_previous_close_is_price_less_net_change() -> None:
    q = parse_full_quote(REAL_QUOTE)
    assert q == Quote(
        ltp=134914.0,
        prev_close=136705.0,
        day_open=135853.0,
        day_high=136055.0,
        day_low=134385.0,
        lower_circuit=132604.0,
        upper_circuit=140806.0,
    )


async def test_fetch_quotes_maps_back_to_instrument_keys() -> None:
    seen: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.params["instrument_key"])
        return httpx.Response(200, json={"data": {"MCX_FO:GOLD26DECFUT": REAL_QUOTE}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await fetch_quotes(client, "tok", ["MCX_FO|495213"])

    assert seen == ["MCX_FO|495213"]
    assert got["MCX_FO|495213"].upper_circuit == 140806.0


async def test_more_keys_than_one_request_takes_are_asked_for_in_parts() -> None:
    asked: list[int] = []

    def handle(req: httpx.Request) -> httpx.Response:
        keys = req.url.params["instrument_key"].split(",")
        asked.append(len(keys))
        rows = {k.replace("|", ":"): REAL_QUOTE | {"instrument_token": k} for k in keys}
        return httpx.Response(200, json={"data": rows})

    keys = [f"NSE_EQ|{i}" for i in range(501)]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await fetch_quotes(client, "tok", keys)

    assert asked == [500, 1]
    assert set(got) == set(keys)
