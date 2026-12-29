"""Generated shares for the synthetic feed: real names, made-up prices and keys."""

from __future__ import annotations

import math
import random
from calendar import monthrange
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from functools import partial

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.connections.sources import Quote
from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.share_sessions import Phase, ShareDay
from tradedisha.core.engine.signal_common import round_to_tick
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.news import Headline

# (symbol, company, previous close, price step); F&O stocks first, the rest to add by hand
FNO: tuple[tuple[str, str, float, float], ...] = (
    ("RELIANCE", "Reliance Industries", 2950.0, 0.1),
    ("HDFCBANK", "HDFC Bank", 1790.0, 0.1),
    ("ICICIBANK", "ICICI Bank", 1310.0, 0.1),
    ("INFY", "Infosys", 1920.0, 0.1),
    ("TCS", "Tata Consultancy Services", 4180.0, 0.1),
    ("SBIN", "State Bank of India", 860.0, 0.05),
    ("BHARTIARTL", "Bharti Airtel", 1605.0, 0.1),
    ("ITC", "ITC", 472.0, 0.05),
    ("LT", "Larsen & Toubro", 3640.0, 0.1),
    ("AXISBANK", "Axis Bank", 1125.0, 0.1),
    ("KOTAKBANK", "Kotak Mahindra Bank", 1780.0, 0.1),
    ("M&M", "Mahindra & Mahindra", 3010.0, 0.1),
    ("MARUTI", "Maruti Suzuki", 11050.0, 1.0),
    ("SUNPHARMA", "Sun Pharma", 1810.0, 0.1),
    ("TATASTEEL", "Tata Steel", 143.0, 0.01),
    ("TITAN", "Titan", 3370.0, 0.1),
    ("WIPRO", "Wipro", 305.0, 0.05),
    ("BAJFINANCE", "Bajaj Finance", 6890.0, 0.5),
    ("HINDUNILVR", "Hindustan Unilever", 2360.0, 0.1),
    ("NTPC", "NTPC", 342.0, 0.05),
)
OTHERS: tuple[tuple[str, str, float, float, str], ...] = (
    ("RELINFRA", "Reliance Infrastructure", 288.0, 0.05, "BE"),
    ("TATAINVEST", "Tata Investment Corporation", 6720.0, 0.5, "EQ"),
    ("STEELCITY", "Steel City Securities", 104.0, 0.01, "EQ"),
    ("IDEAFORGE", "ideaForge Technology", 612.0, 0.05, "EQ"),
    ("KCK", "KCK Industries", 38.0, 0.05, "SM"),
)
_ALL = {**{s: (p, t) for s, _, p, t in FNO}, **{s: (p, t) for s, _, p, t, _ in OTHERS}}
LOTS = {"SM": 3000}
MADE_UP = (500.0, 0.05)  # price and step of a share past the named ones
# the day of the month the share goes ex-dividend, and the rupees a share
DIVIDENDS = {"HDFCBANK": (10, 19.5), "TCS": (20, 30.0)}


def _share(
    symbol: str, name: str, step: float, series: str, *, closing_auction: bool = False
) -> Instrument:
    return Instrument(
        instrument_key=f"NSE_EQ|{symbol}",
        trading_symbol=symbol,
        exchange="NSE",
        segment="NSE_EQ",
        name=name,
        instrument_type="EQ",
        expiry=None,
        strike=None,
        lot_size=LOTS.get(series, 1),
        tick_size=step,
        series=series,
        closing_auction=closing_auction,
    )


def build_synthetic_shares(today: date, fno: int) -> list[Instrument]:
    """`fno` shares with a future each (made-up ones past the named), and a few with none,
    as the exchange's file would list them."""
    named = [(s, n, t) for s, n, _, t in FNO[:fno]]
    made = [(f"SHARE{i:03}", f"Share {i}", MADE_UP[1]) for i in range(len(FNO) + 1, fno + 1)]
    expiry = date(today.year, today.month, monthrange(today.year, today.month)[1])
    out: list[Instrument] = []
    for symbol, name, step in [*named, *made]:
        out.append(_share(symbol, name, step, "EQ", closing_auction=True))
        out.append(
            Instrument(
                instrument_key=f"NSE_FO|{symbol} FUT",
                trading_symbol=f"{symbol} FUT",
                exchange="NSE",
                segment="NSE_FO",
                name=symbol,
                instrument_type="FUT",
                expiry=expiry,
                strike=None,
                lot_size=500,
                tick_size=step,
            )
        )
    out += [_share(s, n, t, series) for s, n, _, t, series in OTHERS]
    return out


def previous_close(symbol: str) -> float:
    return _ALL.get(symbol, MADE_UP)[0]


def quotes(shares: Iterable[Instrument]) -> dict[str, Quote]:
    """Each share's circuit limits, a tenth either side of its previous close."""
    out = {}
    for i in shares:
        close = previous_close(i.trading_symbol)
        out[i.instrument_key] = Quote(
            ltp=None,
            prev_close=close,
            day_open=None,
            day_high=None,
            day_low=None,
            lower_circuit=round_to_tick(close * 0.9, i.tick_size),
            upper_circuit=round_to_tick(close * 1.1, i.tick_size),
        )
    return out


def margins(shares: Iterable[Instrument]) -> dict[str, float]:
    """Intraday margins as the broker's list gives them: a fifth of an order's value, half for
    a few, and none for the trade-to-trade and small companies' series."""
    half = {"TATAINVEST", "IDEAFORGE"}
    return {
        i.instrument_key: 50.0 if i.trading_symbol in half else 20.0
        for i in shares
        if i.series == "EQ" and i.trading_symbol != "STEELCITY"  # one the broker leaves out
    }


def funded_margins(shares: Iterable[Instrument]) -> dict[str, float]:
    """The trader's part of a purchase with borrowed money, as the broker's list gives it: 35 %
    of most, less of the largest, and none for the shares with no intraday or half of it."""
    large = {"RELIANCE": 23.39, "HDFCBANK": 22.5, "INFY": 25.0, "TCS": 25.0}
    intraday = margins(shares := list(shares))
    return {
        i.instrument_key: large.get(i.trading_symbol, 35.0)
        for i in shares
        if intraday.get(i.instrument_key) == 20.0
    }


def company_events(share: Instrument, today: date) -> list[CompanyEvent]:
    """This month's dividend and the next of the few that pay one; no splits or bonuses, as
    the walks' prices would not follow them."""
    pays = DIVIDENDS.get(share.trading_symbol)
    if pays is None:
        return []
    day_of_month, amount = pays
    this = today.replace(day=day_of_month)
    following = (today.replace(day=28) + timedelta(days=4)).replace(day=day_of_month)
    note = f"Rs.{amount:g} per share Interim Dividend"
    return [
        CompanyEvent("DIVIDEND", _weekday(d), "Interim", note, amount=amount)
        for d in (this, following)
    ]


STORY = "A made-up story."


def headlines(share: Instrument, now_ms: int) -> list[Headline]:
    """Two made-up stories about the share, an hour and a day old."""
    name, symbol = share.name, (share.trading_symbol,)
    hour, day = 3_600_000, 86_400_000
    return [
        Headline(
            f"{name} in focus as volumes pick up", "A made-up story.", None, now_ms - hour, symbol
        ),
        Headline(f"{name}: what the street expects", None, None, now_ms - day, symbol),
    ]


def _weekday(day: date) -> date:
    return day + timedelta(days=7 - day.weekday()) if day.weekday() > 4 else day


def universes(shares: Iterable[Instrument], day: ShareDay) -> list[SyntheticUniverse]:
    """One walk per share, from its previous close; a day moves about a percent. Where the hours
    are kept, each goes through its sessions."""

    def session(i: Instrument) -> Callable[[int], Phase] | None:
        return partial(day.phase, auctioned=i.closing_auction) if day.enforced else None

    return [
        SyntheticUniverse(
            index=f"NSE_EQ {i.trading_symbol}",
            spot_key=None,
            fut_key=i.instrument_key,
            anchor=previous_close(i.trading_symbol),
            step=previous_close(i.trading_symbol) * 0.05,
            tick_size=i.tick_size,
            session=session(i),
        )
        for i in shares
    ]


def index_days(key: str, today: date, days: int) -> list[Candle]:
    """Made-up daily closes of an index up to yesterday; a day's is the same whenever asked."""
    out: list[Candle] = []
    day = today - timedelta(days=1)
    while len(out) < days:
        if day.weekday() < 5:
            n = day.toordinal()
            close = round(
                25_000 * (1 + 0.08 * math.sin(n / 15)) + random.Random(n).uniform(-60, 60), 2
            )
            ts = ist_to_ms(datetime(day.year, day.month, day.day, tzinfo=IST))
            out.append(Candle(key, ts, close, close, close, close, 0))
        day -= timedelta(days=1)
    return out[::-1]


def daily_candles(share: Instrument, today: date, days: int) -> list[Candle]:
    """Made-up daily candles up to yesterday, the same each time, ending at the previous
    close the feed gives."""
    rng = random.Random(share.trading_symbol)
    close = previous_close(share.trading_symbol)
    out: list[Candle] = []
    day = today - timedelta(days=1)
    while len(out) < days:
        if day.weekday() < 5:
            start = close * (1 + rng.gauss(0, 0.012))
            high = max(start, close) * (1 + abs(rng.gauss(0, 0.005)))
            low = min(start, close) * (1 - abs(rng.gauss(0, 0.005)))
            ts = ist_to_ms(datetime(day.year, day.month, day.day, tzinfo=IST))
            o, h, lo, c = (round(p, 2) for p in (start, high, low, close))
            volume = rng.randint(10**5, 10**7)
            out.append(Candle(share.instrument_key, ts, o, h, lo, c, volume))
            close = start
        day -= timedelta(days=1)
    return out[::-1]
