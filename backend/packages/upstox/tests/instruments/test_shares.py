"""NSE shares in Upstox's daily file (spec §32.1)."""

from __future__ import annotations

from typing import Any

from tradedisha.core.connections.sources import all_shares, futures
from tradedisha.core.instruments.models import Instrument
from tradedisha.upstox.instruments.master import file_for, parse_instruments

RELIANCE = {
    "segment": "NSE_EQ",
    "name": "RELIANCE INDUSTRIES LTD",
    "exchange": "NSE",
    "isin": "INE002A01018",
    "instrument_type": "EQ",
    "instrument_key": "NSE_EQ|INE002A01018",
    "lot_size": 1,
    "freeze_quantity": 100000.0,
    "exchange_token": "2885",
    "tick_size": 10.0,
    "trading_symbol": "RELIANCE",
    "short_name": "Reliance Industries",
    "qty_multiplier": 1.0,
    "security_type": "NORMAL",
    "cas_eligible": True,
}


def _row(symbol: str, isin: str, series: str, **kw: Any) -> dict[str, Any]:  # noqa: ANN401
    key = f"NSE_EQ|{isin}"
    base = RELIANCE | {"trading_symbol": symbol, "isin": isin, "instrument_key": key}
    return base | {"instrument_type": series, **kw}


def test_a_share_is_read_with_its_series_price_step_and_lot() -> None:
    """And whether the exchange finds its closing price in an auction."""
    sme = _row("KCK", "INE0J1D01014", "SM", lot_size=400, tick_size=5.0)
    del sme["cas_eligible"]  # as the file leaves it out
    assert parse_instruments([RELIANCE, sme], [all_shares()]) == [
        Instrument(
            instrument_key="NSE_EQ|INE002A01018",
            trading_symbol="RELIANCE",
            exchange="NSE",
            segment="NSE_EQ",
            name="Reliance Industries",
            instrument_type="EQ",
            expiry=None,
            strike=None,
            lot_size=1,
            tick_size=0.1,
            series="EQ",
            closing_auction=True,
        ),
        Instrument(
            instrument_key="NSE_EQ|INE0J1D01014",
            trading_symbol="KCK",
            exchange="NSE",
            segment="NSE_EQ",
            name="Reliance Industries",
            instrument_type="EQ",
            expiry=None,
            strike=None,
            lot_size=400,
            tick_size=0.05,
            series="SM",
        ),
    ]


def test_bonds_funds_and_government_paper_are_not_shares() -> None:
    rows = [
        _row("NIFTYBEES", "INF204KB14I2", "EQ"),  # a fund, traded in the shares' series
        _row("754KA40", "IN1920230134", "SG"),
        _row("IRFC-N1", "INE053F07AB5", "N1"),
        _row("FELDVR", "IN9623B01058", "BZ"),  # a share with other voting rights: kept
    ]
    got = parse_instruments(rows, [all_shares()])
    assert [i.trading_symbol for i in got] == ["FELDVR"]


def test_the_stock_futures_of_every_underlying_come_when_none_is_named() -> None:
    """Which shares have futures and options: the futures' underlying symbols."""
    base = {
        "segment": "NSE_FO",
        "instrument_type": "FUT",
        "expiry": 1_798_482_599_000,
        "lot_size": 500,
        "tick_size": 10.0,
    }
    rows = [
        base | {"instrument_key": "NSE_FO|1", "trading_symbol": "A", "underlying_symbol": "TCS"},
        base | {"instrument_key": "NSE_FO|2", "trading_symbol": "B", "underlying_symbol": "NIFTY"},
        RELIANCE,
    ]
    got = parse_instruments(rows, [futures("NSE_FO", ())])
    assert [i.name for i in got] == ["TCS", "NIFTY"]


def test_shares_are_in_the_nse_file() -> None:
    assert file_for("NSE_EQ") == "nse"
