"""MCX gold and silver futures in tests (needs `tradedisha.bullion`): the bullion part of a
running app, contracts, candles, and harnesses around the bullion desk's bias, signal and
paper engines."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.bullion.config import BullionSettings
from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.engine.desk import BullionDesk
from tradedisha.bullion.engine.signals import BullionSignalEngine
from tradedisha.bullion.engine.trade_rules import bullion_rules
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import MarketClock, ms_to_ist
from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.session import Session
from tradedisha.core.parameters.model import CoreParams
from tradedisha.core.store.db import connect
from tradedisha.core.trade.trades import (
    PaperTrade,
    PaperTradeManager,
)
from tradedisha.testsupport.app import app_state, feed_session
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.params import app_parameters

DAY = date(2026, 11, 16)  # a Monday
M = 60_000
GOLD_KEY = "MCX_FO|495213"
SILVER_KEY = "MCX_FO|495214"


def bullion_of(session: Session) -> BullionMarket:
    """A session's bullion market, which the test's app must have."""
    part = BullionMarket.of(session)
    assert part is not None, "the app has no bullion market"
    return part


def bullion(client: TestClient) -> BullionMarket:
    """The running session's bullion market (read it again after a new day's login)."""
    return bullion_of(feed_session(client))


def at(h: int, m: int, s: int = 0, day: date = DAY) -> int:
    return ist_ms(day, h, m, s)


def fut_instrument(metal: str, key: str, multiplier: float) -> Instrument:
    return Instrument(
        instrument_key=key,
        trading_symbol=f"{metal} FUT 04 DEC 26",
        exchange="MCX",
        segment="MCX_FO",
        name=metal,
        instrument_type="FUT",
        expiry=date(2026, 12, 4),
        strike=None,
        lot_size=1 if metal == "GOLD" else 30,
        tick_size=1.0,
        qty_multiplier=multiplier,
    )


def gold_silver_tracker() -> BullionTracker:
    return BullionTracker(
        {
            "GOLD": BullionContract("GOLD", fut_instrument("GOLD", GOLD_KEY, 100.0), None),
            "SILVER": BullionContract("SILVER", fut_instrument("SILVER", SILVER_KEY, 30.0), None),
        }
    )


def rising_candles(key: str, start_ms: int, n: int, *, step: float = 20.0) -> list[Candle]:
    """n closed minutes from `start_ms`, climbing steadily, with volume."""
    out = []
    for i in range(n):
        px = 135_000.0 + i * step
        out.append(Candle(key, start_ms + i * M, px - 5, px + 10, px - 10, px, volume=100))
    return out


class BiasHarness:
    def __init__(self, tmp_path: Path, offset: int = 20) -> None:
        self.conn = connect(tmp_path / "b.sqlite")
        p = BullionParams()
        self.params = p.model_copy(
            update={"bullion": p.bullion.model_copy(update={"eval_offset_seconds": offset})}
        )
        self.tracker = gold_silver_tracker()
        self.out: list[BiasComputed] = []
        self.engine = BullionBiasEngine(
            tracker=self.tracker,
            params=lambda: self.params,
            conn=self.conn,
            on_bias=self.out.append,
        )

    def seed(self, metal: str, key: str, n: int = 40, step: float = 20.0) -> int:
        candles = rising_candles(key, at(19, 0), n, step=step)
        self.tracker.seed(metal, candles)
        return candles[-1].minute_ts


def bullion_bias(metal: str, minute_ts: int, value: float) -> BiasComputed:
    label: Label = "Bullish" if value >= 0.2 else "Bearish" if value <= -0.2 else "Neutral"
    b = Bias(value, label, round(abs(value) * 100), {}, {}, [], False)
    return BiasComputed(metal, minute_ts, b, OverlayPoint(minute_ts, None, None, None, None, 0))


class SignalHarness:
    def __init__(
        self,
        tmp_path: Path,
        *,
        now: int,
        holidays: frozenset[date] = frozenset(),
        events: tuple[UsEvent, ...] = (),
        tracker: BullionTracker | None = None,
    ) -> None:
        self.now = now
        self.live = True
        self.conn = connect(tmp_path / "s.sqlite")
        app_parameters(self.conn, BullionSettings(_env_file=None), "bullion").load()  # version 1
        self.params = BullionParams()
        self.core = CoreParams()  # the hints
        self.mcx = MarketClock(
            market_open=time(9, 0),
            market_close=time(23, 30),
            pre_open_start=time(9, 0),
            holidays=holidays,
            source=lambda: ms_to_ist(self.now),
        )
        self.tracker = tracker or gold_silver_tracker()
        self.fired: list[Signal] = []
        self.engine = BullionSignalEngine(
            tracker=self.tracker,
            clock=self.mcx,
            params=lambda: self.params,
            conn=self.conn,
            feed_live=lambda: self.live,
            enforce_hours=True,
            on_signal=self.fired.append,
            config_version=lambda: 1,
            events=events,
        )

    def bullion(self, **update: object) -> None:
        self.params = self.params.model_copy(
            update={"bullion": self.params.bullion.model_copy(update=update)}
        )

    def price(self, key: str, ltp: float) -> None:
        self.tracker.on_tick(StampedTick(Tick(key=key, ts=self.now, ltp=ltp), self.now))

    def evaluate(self, metal: str, value: float, *, minute_ts: int | None = None) -> None:
        minute = minute_ts if minute_ts is not None else self.now - M - 20_000
        self.engine.on_bias(bullion_bias(metal, minute, value), self.now)


CPI = UsEvent(at(20, 0), "CPI")  # the window is 19:45 to 20:15 at the default 15 / 15


class PaperHarness(SignalHarness):
    def __init__(
        self,
        tmp_path: Path,
        *,
        now: int,
        events: tuple[UsEvent, ...] = (),
        tracker: BullionTracker | None = None,
    ) -> None:
        super().__init__(tmp_path, now=now, events=events, tracker=tracker)
        self.trades: list[PaperTrade] = []
        self.prices: dict[str, Price] = {}
        self.paper = self._manager()

    def _manager(self) -> PaperTradeManager[BullionParams]:
        return PaperTradeManager(
            clock=self.mcx,
            params=lambda: self.params,
            hints=lambda: self.core.hints,
            rules=bullion_rules(entry_block=self.engine.trade_block),
            conn=self.conn,
            signals=self.engine,
            price=self.prices.get,
            feed_live=lambda: self.live,
            enforce_hours=True,
            on_trade=self.trades.append,
        )

    def quote(self, key: str, ltp: float) -> None:
        self.prices[key] = Price(ltp, self.now)
        self.price(key, ltp)

    def tick(self, key: str, ltp: float) -> None:
        self.prices[key] = Price(ltp, self.now)
        self.paper.on_tick(StampedTick(Tick(key=key, ts=self.now, ltp=ltp), self.now))

    def short_silver(self) -> PaperTrade:
        self.quote(SILVER_KEY, 170_000.0)
        self.evaluate("SILVER", -0.7)
        return self.paper.open(self.engine.active["SILVER"].id)


def attach_desk(client: TestClient) -> tuple[AppState, BullionDesk]:
    td = app_state(client)
    b = bullion_of(td.session)
    b.live = lambda: True  # type: ignore[method-assign]
    b.attach(gold_silver_tracker())
    desk = b.desk
    assert desk is not None
    return td, desk


GOLDM_KEY = "MCX_FO|575011"
SILVERM_KEY = "MCX_FO|483080"


def bullion_contracts(*, minis: bool = True) -> dict[str, BullionContract]:
    out = {"GOLD": BullionContract("GOLD", fut_instrument("GOLD", GOLD_KEY, 100.0), None)}
    if minis:
        out["GOLDM"] = BullionContract("GOLDM", fut_instrument("GOLDM", GOLDM_KEY, 10.0), None)
    out["SILVER"] = BullionContract("SILVER", fut_instrument("SILVER", SILVER_KEY, 30.0), None)
    if minis:
        out["SILVERM"] = BullionContract(
            "SILVERM", fut_instrument("SILVERM", SILVERM_KEY, 5.0), None
        )
    return out


def metal_contract(metal: str, key: str) -> BullionContract:
    inst = Instrument(
        key, f"{metal} FUT", "MCX", "MCX_FO", metal, "FUT", date(2026, 12, 4), None, 1, 1.0
    )
    return BullionContract(metal, inst, None)
