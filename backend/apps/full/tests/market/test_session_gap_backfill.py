"""E69: after a live gap ends, the session repairs the carried-forward minutes, stores
them, logs `gap_backfill` and tells the pages (`CandlesRepaired`)."""

from datetime import date, datetime
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.core.clock import IST, DrivenClock, MarketClock, ist_to_ms
from tradedisha.core.events import CandlesRepaired, EventBus
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import CandleStore
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.store.db import connect
from tradedisha.macro.market.tracker import MacroTracker
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings, full_params
from tradedisha.testsupport.upstox import upstox_rest

DAY = date(2026, 11, 13)


def at(h: int, m: int, s: int = 0) -> int:
    return ist_to_ms(datetime(2026, 11, 13, h, m, s, tzinfo=IST))


class _Connected:
    def health(self) -> FeedHealth:
        return FeedHealth("connected", None, 0, 0, "upstox")


def _rows(key: str, minutes: range) -> list[list[object]]:
    return [
        [f"2026-11-13T10:{m:02d}:00+05:30", 100 + m, 102 + m, 98 + m, 101 + m, 7, 0]
        for m in reversed(minutes)
    ]


def _session(tmp_path: Path) -> tuple[Session, DrivenClock, list[str]]:
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "t.sqlite",
        data_dir=tmp_path,
        feed_provider="upstox",
        indices=["NIFTY"],
    )
    conn = connect(settings.db_path)
    driven = DrivenClock(datetime(2026, 11, 13, 10, 0, tzinfo=IST))
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        source=driven,
    )
    session = Session(
        settings,
        conn,
        clock,
        bus=EventBus(),
        latency=LatencyTracker(),
        params=full_params,
        driven_clock=driven,
    )
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.raw_path.decode())
        asked.append(path)
        key = path.split("/intraday/")[1].split("/minutes")[0]
        rows = _rows(key, range(6))
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    session.connections = {"upstox": upstox_rest(handle, tmp_path)}
    session.gap_repairs.wait_s = 0
    session.gap_repairs.retry_s = 0
    return session, driven, asked


async def test_an_nse_gap_is_repaired_stored_and_announced(tmp_path: Path) -> None:
    session, driven, asked = _session(tmp_path)
    master = build_synthetic_master(DAY)
    r = resolve_index(master, "NIFTY", DAY, 25_000.0, strike_window=2)
    nse_of(session).resolved = {"NIFTY": r}
    session.health = _Connected().health  # type: ignore[method-assign]
    spot = r.spot.instrument_key
    announced: list[str] = []
    session.events.subscribe(CandlesRepaired, lambda e: announced.append(e.market))

    def tick(ts: int) -> None:
        driven.set_ms(ts)
        st = StampedTick(Tick(key=spot, ts=ts, ltp=25_000.0), ts)
        session.tick_bus.publish(st)
        nse_of(session)._apply_candles(st)

    tick(at(10, 0, 5))
    nse_of(session).track_gaps()  # live
    driven.set_ms(at(10, 0, 30))
    nse_of(session).track_gaps()  # the gap starts (last tick 10:00:05)
    assert nse_of(session).gap_since == at(10, 0, 5)
    tick(at(10, 4, 10))  # back: 10:01 to 10:03 carried forward
    nse_of(session).track_gaps()  # the gap ends
    await session.gap_repairs.idle()

    assert any(spot in a for a in asked)
    closed = nse_of(session).candles.closed(spot)
    assert [(c.minute_ts, c.synthetic) for c in closed] == [
        (at(10, 0), False),
        (at(10, 1), False),
        (at(10, 2), False),
        (at(10, 3), False),
    ]
    stored = CandleStore(session._conn).read(spot, at(10, 1), at(10, 4))
    assert [(c.synthetic, c.close) for c in stored] == [(False, 102), (False, 103), (False, 104)]
    row = session._conn.execute(
        "SELECT detail, source FROM feed_events WHERE kind = 'gap_backfill'"
    ).fetchone()
    assert row["detail"].startswith("nse:")
    assert row["source"] == "nse"  # NIFTY's minutes, though the session put them in
    assert announced == ["nse"]


async def test_an_mcx_gap_repairs_bullion_and_macro(tmp_path: Path) -> None:
    session, driven, asked = _session(tmp_path)
    gold = Instrument(
        "MCX_FO|G1", "GOLD FUT", "MCX", "MCX_FO", "GOLD", "FUT", date(2026, 12, 4), None, 1, 1.0
    )
    tracker = BullionTracker({"GOLD": BullionContract("GOLD", gold, gold, None)})
    bullion_of(session).attach(tracker)
    inr = Instrument(
        "NCD_FO|U1", "USDINR FUT", "NSE", "NCD_FO", "USDINR", "FUT", date(2026, 11, 26), None, 1, 1
    )
    macro = MacroTracker({"usdinr": inr})
    macro_of(session).tracker = macro
    session.tick_bus.subscribe(macro.on_tick)
    for key in ("MCX_FO|G1", "NCD_FO|U1"):
        session.tick_bus.publish(StampedTick(Tick(key=key, ts=at(10, 0, 5), ltp=100.0), 0))
        session.tick_bus.publish(StampedTick(Tick(key=key, ts=at(10, 4, 5), ltp=105.0), 0))
    driven.set_ms(at(10, 4, 10))
    announced: list[str] = []
    session.events.subscribe(CandlesRepaired, lambda e: announced.append(e.market))

    session.gap_over("mcx", at(10, 0, 5), at(10, 4, 10))
    await session.gap_repairs.idle()

    assert {a.split("/intraday/")[1].split("/")[0] for a in asked} == {"MCX_FO|G1", "NCD_FO|U1"}
    assert not any(c.synthetic for c in tracker.candles.closed("MCX_FO|G1"))
    assert not any(c.synthetic for c in macro.candles.closed("NCD_FO|U1"))
    stored = CandleStore(session._conn).read("MCX_FO|G1", at(10, 1), at(10, 4))
    assert [c.synthetic for c in stored] == [False, False, False]
    assert CandleStore(session._conn).read("NCD_FO|U1", at(10, 1), at(10, 4)) == []
    assert announced == ["mcx"]
    source = session._conn.execute(
        "SELECT source FROM feed_events WHERE kind = 'gap_backfill'"
    ).fetchone()["source"]
    assert source == "bullion"  # the metals' own minutes; macro's are not stored


async def test_no_repair_off_the_live_feed(tmp_path: Path) -> None:
    session, _, asked = _session(tmp_path)
    session.settings = session.settings.model_copy(update={"feed_provider": "replay"})
    session.gap_over("nse", at(10, 0), at(10, 5))
    await session.gap_repairs.idle()
    assert asked == []


async def test_a_logout_is_the_exchange_connectors_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The session drops the socket after a logout; the event is the connector's (upstox),
    written by this app."""
    session, _, _ = _session(tmp_path)
    dropped: list[bool] = []

    class Stream:
        async def drop(self) -> None:
            dropped.append(True)

    monkeypatch.setattr(Session, "provider", property(lambda _self: Stream()))
    await session.drop_feed()
    assert dropped == [True]
    row = session._conn.execute("SELECT source, app FROM feed_events WHERE kind = 'logout'")
    assert tuple(row.fetchone()) == ("upstox", "full")
