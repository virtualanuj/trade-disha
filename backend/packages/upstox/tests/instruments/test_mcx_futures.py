"""Gold and silver futures read from the MCX instrument file, and the near and next month
among them."""

from datetime import date

import pytest

from tradedisha.core.instruments.months import resolve_commodity_months
from tradedisha.testsupport.mcx_files import TODAY, mcx_master


def test_parse_keeps_only_gold_and_silver_futures_by_underlying() -> None:
    master = mcx_master()

    assert sorted(i.instrument_key for i in master) == [
        "MCX_FO|495213",
        "MCX_FO|495214",
        "MCX_FO|559933",
        "MCX_FO|564619",
        "MCX_FO|569424",
    ]
    gold = next(i for i in master if i.instrument_key == "MCX_FO|495213")
    assert (gold.name, gold.exchange, gold.expiry) == ("GOLD", "MCX", date(2026, 12, 4))
    assert gold.tick_size == 1.0  # paise in the file
    assert gold.trading_symbol == "GOLD FUT 04 DEC 26"


@pytest.mark.parametrize(
    ("today", "name", "near", "nxt"),
    [
        (TODAY, "GOLD", "MCX_FO|495213", "MCX_FO|559933"),
        (date(2026, 12, 4), "GOLD", "MCX_FO|559933", "MCX_FO|569424"),  # rolls on expiry day
        (date(2026, 12, 3), "SILVER", "MCX_FO|495214", "MCX_FO|564619"),
        (date(2026, 12, 4), "SILVER", "MCX_FO|564619", None),  # the last one has no next
        (date(2027, 3, 5), "SILVER", None, None),  # nothing left
        (TODAY, "COPPER", None, None),
    ],
)
def test_near_and_next_month(today: date, name: str, near: str | None, nxt: str | None) -> None:
    got = resolve_commodity_months(mcx_master(), name, today)
    if near is None:
        assert got is None
        return
    assert got is not None
    assert got[0].instrument_key == near
    assert (got[1].instrument_key if got[1] else None) == nxt
