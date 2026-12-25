"""After a live gap ends, the session repairs the carried-forward minutes, stores
them, logs `gap_backfill` and tells the pages (`CandlesRepaired`)."""

from datetime import date
from pathlib import Path

from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.core.events import CandlesRepaired
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import CandleStore
from tradedisha.macro.market.tracker import MacroTracker
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.gaps import at, session_with_minutes
from tradedisha.testsupport.macro import macro_of


async def test_an_mcx_gap_repairs_bullion_and_macro(tmp_path: Path) -> None:
    session, driven, asked = session_with_minutes(tmp_path, "bullion")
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
