"""MCX gold and silver futures in tests (needs `tradedisha.bullion`): the bullion part of a
running app, contracts, candles, and harnesses around the bullion desk's bias and signal
engines (with its paper trades: `bullion_paper.py`)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, time, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.engine.desk import BullionDesk
from tradedisha.bullion.engine.signals import BullionSignalEngine
from tradedisha.bullion.engine.trade_rules import bullion_rules
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BULLION_SECTION
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import MarketCalendar, MarketClock, epoch_ms_now, ms_to_ist
from tradedisha.core.config import REPO_ROOT
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.session import Session
from tradedisha.core.modules import seed_file
from tradedisha.core.parameters import ParameterService
from tradedisha.core.store.db import connect
from tradedisha.testsupport.app import app_state, feed_session, on_loop, publish, stand_in
from tradedisha.testsupport.bias import computed
from tradedisha.testsupport.bullion_params import bullion_params
from tradedisha.testsupport.clock import M, ist_ms

DAY = date(2026, 11, 16)  # a Monday
GOLD_KEY = "MCX_FO|495213"
SILVER_KEY = "MCX_FO|495214"
GOLDM_KEY = "MCX_FO|575011"
SILVERM_KEY = "MCX_FO|483080"
# each contract's key, and its rupees a point
NEAR = {
    "GOLD": (GOLD_KEY, 100.0),
    "GOLDM": (GOLDM_KEY, 10.0),
    "SILVER": (SILVER_KEY, 30.0),
    "SILVERM": (SILVERM_KEY, 5.0),
}
EXPIRY = date(2026, 12, 4)  # the near futures', for tests whose clock stands before it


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


def _fut_instrument(metal: str, key: str, multiplier: float, expiry: date = EXPIRY) -> Instrument:
    return Instrument(
        instrument_key=key,
        trading_symbol=f"{metal} FUT {expiry:%d %b %y}".upper(),
        exchange="MCX",
        segment="MCX_FO",
        name=metal,
        instrument_type="FUT",
        expiry=expiry,
        strike=None,
        lot_size=1 if metal == "GOLD" else 30,
        tick_size=1.0,
        qty_multiplier=multiplier,
    )


def gold_silver_tracker(expiry: date = EXPIRY) -> BullionTracker:
    return BullionTracker(bullion_contracts(minis=False, expiry=expiry))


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
        p = bullion_params()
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
    return computed(metal, minute_ts, value)


class SignalHarness:
    def __init__(
        self,
        tmp_path: Path,
        *,
        now: int,
        holidays: frozenset[date] = frozenset(),
        closes: Mapping[date, time] | None = None,
        events: tuple[UsEvent, ...] = (),
        tracker: BullionTracker | None = None,
        above_ceiling: bool = False,
    ) -> None:
        self.now = now
        self.live = True
        self.conn = connect(tmp_path / "s.sqlite")
        seeds = {BULLION_SECTION.name: seed_file(REPO_ROOT, BULLION_SECTION.name)}
        ParameterService(self.conn, [BULLION_SECTION], seeds).load()  # version 1, for the signals
        self.params = bullion_params()
        self.mcx = MarketClock(
            market_open=time(9, 0),
            market_close=time(23, 30),
            pre_open_start=time(9, 0),
            calendar=MarketCalendar(holidays, closes=closes or {}),
            source=lambda: ms_to_ist(self.now),
        )
        self.tracker = tracker or gold_silver_tracker()
        self.fired: list[Signal] = []
        self.engine = BullionSignalEngine(
            rules=bullion_rules(self.mcx.close_time),
            tracker=self.tracker,
            clock=self.mcx,
            params=lambda: self.params,
            conn=self.conn,
            feed_live=lambda: self.live,
            max_late_ms=15_000,
            enforce_hours=True,
            on_signal=self.fired.append,
            config_version=lambda: 1,
            events=events,
            above_ceiling=above_ceiling,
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


def ahead(td: AppState) -> date:
    """An expiry for contracts traded in a running app, whose clock is the wall's: no paper trade
    opens in one that has expired."""
    return td.clock.today() + timedelta(days=60)


def attach_desk(client: TestClient) -> tuple[AppState, BullionDesk]:
    td = app_state(client)
    b = bullion_of(td.session)
    stand_in(b, "live", lambda: True)
    b.attach(gold_silver_tracker(ahead(td)))
    desk = b.desk
    assert desk is not None
    return td, desk


def gold_minute(client: TestClient, value: float = 0.8, *, ltp: float = 135_000.0) -> int:
    """GOLD trades at `ltp` and its last minute closes with this bias, through the attached
    desk's signal engine (hours are not enforced on the synthetic feed). Returns the moment."""
    desk = bullion(client).desk
    assert desk is not None
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=ltp), now)
    on_loop(client, desk.signals.on_bias, bullion_bias("GOLD", now - M, value), now)
    return now


def gold_signal(client: TestClient) -> str:
    """A GOLD signal on offer at 135,000 in the running app; its id."""
    attach_desk(client)
    gold_minute(client)
    active = client.get("/api/signals/active").json()
    return next(str(s["id"]) for s in active if s["index"] == "GOLD")


def bullion_contracts(*, minis: bool = True, expiry: date = EXPIRY) -> dict[str, BullionContract]:
    """The metals' near futures in the tabs' order, the minis among them or not."""
    return {
        metal: BullionContract(metal, _fut_instrument(metal, key, multiplier, expiry), None)
        for metal, (key, multiplier) in NEAR.items()
        if minis or metal in ("GOLD", "SILVER")
    }


def metal_contract(metal: str, key: str) -> BullionContract:
    inst = Instrument(
        key, f"{metal} FUT", "MCX", "MCX_FO", metal, "FUT", date(2026, 12, 4), None, 1, 1.0
    )
    return BullionContract(metal, inst, None)
