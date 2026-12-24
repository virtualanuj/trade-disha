"""Every NSE share, which of them are F&O stocks, and the search (spec §32.1)."""

from __future__ import annotations

from datetime import date

import pytest

from tradedisha.core.instruments.models import Instrument
from tradedisha.shares.instruments.universe import Universe


def share(symbol: str, name: str = "", series: str = "EQ") -> Instrument:
    return Instrument(
        f"NSE_EQ|{symbol}",
        symbol,
        "NSE",
        "NSE_EQ",
        name or symbol,
        "EQ",
        None,
        None,
        1,
        0.05,
        series=series,
    )


def future(name: str) -> Instrument:
    return Instrument(
        f"NSE_FO|{name}", name, "NSE", "NSE_FO", name, "FUT", date(2026, 12, 29), None, 50, 0.05
    )


ALL = [
    share("TCS", "Tata Consultancy Services"),
    share("RELIANCE", "Reliance Industries"),
    share("TATASTEEL", "Tata Steel"),
    share("RELINFRA", "Reliance Infrastructure", "BE"),
    share("M&M", "Mahindra & Mahindra"),
    share("STEELCITY", "Steel City Securities"),
]
U = Universe.build([*ALL, future("TCS"), future("RELIANCE"), future("M&M"), future("NIFTY")])


def test_the_fno_stocks_are_the_shares_with_a_future_by_symbol() -> None:
    assert [U.shares[k].trading_symbol for k in U.fno] == ["M&M", "RELIANCE", "TCS"]


def test_a_share_is_found_by_its_symbol() -> None:
    found = U.by_symbol("m&m")
    assert found is not None
    assert found.name == "Mahindra & Mahindra"
    assert U.by_symbol("NOPE") is None
    assert U.by_symbol("NIFTY") is None  # a future's name, no share


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("reli", ["RELIANCE", "RELINFRA"]),  # the symbol's start, by symbol
        ("steel", ["STEELCITY", "TATASTEEL"]),  # its start before its middle
        ("tata", ["TATASTEEL", "TCS"]),  # then the company's name
        ("tata con", ["TCS"]),
        ("  TCS ", ["TCS"]),
        ("xyz", []),
        ("", []),
    ],
)
def test_search_puts_the_symbols_start_first_then_the_name(text: str, found: list[str]) -> None:
    assert [i.trading_symbol for i in U.search(text)] == found


def test_the_exact_symbol_comes_first_and_the_list_is_cut() -> None:
    u = Universe.build([share("ITCX"), share("ITC"), share("AITC")])
    assert [i.trading_symbol for i in u.search("itc")] == ["ITC", "ITCX", "AITC"]
    assert len(u.search("itc", limit=2)) == 2
