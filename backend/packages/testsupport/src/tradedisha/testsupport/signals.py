"""NIFTY signals in tests: a harness around the signal engine, and index bars of a known ATR."""

from __future__ import annotations

from datetime import date, time

from tradedisha.core.clock import MarketClock, ms_to_ist
from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import Candle
from tradedisha.core.store.db import connect
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.testsupport.nse_params import nse_params

TODAY = date(2026, 11, 12)
EXPIRY = date(2026, 11, 17)


def at(day: date, h: int, m: int) -> int:
    return ist_ms(day, h, m)


def _index_bias(index: str, minute_ts: int, value: float) -> BiasComputed:
    label: Label = "Bullish" if value >= 0.2 else "Bearish" if value <= -0.2 else "Neutral"
    b = Bias(value, label, round(abs(value) * 100), {}, {}, [], False)
    return BiasComputed(index, minute_ts, b, OverlayPoint(minute_ts, None, None, None, None, 0))


class IndexSignalHarness:
    def __init__(
        self,
        day: date = TODAY,
        *,
        feed_live: bool = True,
        enforce_hours: bool = True,
        shadow: bool = False,
        above_ceiling: bool = False,
        entry_mode: str = "minute_close",
        config_version: int | None = None,
        ceiling: float = 1.0,
    ) -> None:
        self.conn = connect(":memory:")
        self.day = day
        self.now = at(day, 10, 0)  # what the clock reads: `minute` and `flow` move it
        self.version = config_version
        master = build_synthetic_master(TODAY)
        self.r = resolve_index(master, "NIFTY", day, 25_000.0, strike_window=3)
        self.chain = ChainState.from_resolved(self.r)
        self.params = nse_params(
            {"signal": {"entry_mode": entry_mode}, "bias": {"entry_ceiling": ceiling}}
        )
        self.spot: list[Candle] = []  # the index's closed 1-minute candles
        self.feed_live = feed_live
        self.events: list[Signal] = []
        self.clock = MarketClock(
            market_open=time(9, 15),
            market_close=time(15, 30),
            pre_open_start=time(9, 0),
            source=lambda: ms_to_ist(self.now),
        )
        self.engine = SignalEngine(
            rules=index_rules(),
            clock=self.clock,
            params=lambda: self.params,
            resolved={"NIFTY": self.r},
            chains={"NIFTY": self.chain},
            conn=self.conn,
            feed_live=lambda: self.feed_live,
            max_late_ms=5_000,
            config_version=lambda: self.version,
            enforce_hours=enforce_hours,
            market_open=time(9, 15),
            market_close=time(15, 30),
            risk_free_rate=0.065,
            on_signal=self.events.append,
            shadow=shadow,
            above_ceiling=above_ceiling,
            spot_candles=lambda index: self.spot if index == "NIFTY" else [],
        )
        self.price_atm(ce=150.0, pe=140.0)

    def price_atm(self, *, ce: float, pe: float, iv: float = 0.14) -> None:
        row = self.chain.rows[self.chain.atm]
        self.chain.set_spot(self.chain.atm)
        self.chain.apply(Tick(key=row.ce.key, ts=1, ltp=ce, oi=1000, iv=iv))
        self.chain.apply(Tick(key=row.pe.key, ts=1, ltp=pe, oi=1000, iv=iv))

    def minute(self, h: int, m: int, bias: float, day: date = TODAY, *, late_s: int = 0) -> None:
        """The minute that closes at h:m is evaluated, `late_s` seconds after it closed by the
        clock. A minute of another day is asked about with the clock left where it is."""
        closed = at(day, h, m)
        if day == self.day:
            self.now = closed + late_s * 1000
        self.engine.on_bias(_index_bias("NIFTY", closed - M, bias))

    def quote(self, *, ce: tuple[float, float], pe: tuple[float, float]) -> None:
        row = self.chain.rows[self.chain.atm]
        self.chain.apply(Tick(key=row.ce.key, ts=2, ltp=150.0, bid=ce[0], ask=ce[1]))
        self.chain.apply(Tick(key=row.pe.key, ts=2, ltp=140.0, bid=pe[0], ask=pe[1]))

    def flow(self, h: int, m: int, s: int, score: float | None) -> None:
        self.now = at(TODAY, h, m) + s * 1000
        self.engine.on_flow("NIFTY", self.now, score)

    def reason(self) -> str | None:
        return self.engine.gates["NIFTY"].reason


# pinned, so the ATR arithmetic does not move with the defaults (1.5 : 1)
ATR = {"atr_stop_mult": 3.0, "reward_risk": 2.0, "atr_min_stop_pct": 8.0, "atr_max_stop_pct": 25.0}


def spot_bars(n: int, rng: float) -> list[Candle]:
    """`n` flat 1-minute bars of the index, each `rng` points high to low: ATR = `rng`."""
    base = at(TODAY, 9, 30)
    return [
        Candle("S", base + i * M, 25_000, 25_000 + rng / 2, 25_000 - rng / 2, 25_000)
        for i in range(n)
    ]
