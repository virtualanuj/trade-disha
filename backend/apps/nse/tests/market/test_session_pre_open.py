"""The price cards' pre-open and opening gap over a replayed morning (spec §18.7)."""

from dataclasses import asdict
from datetime import date
from functools import partial
from pathlib import Path

from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.indicators.gift import GiftSnapshot
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.pre_open import PreOpenReading
from tradedisha.nse.market.stats import IndexStats
from tradedisha.nse.store.gift import GiftStore
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, play_out, record

DAY = date(2026, 11, 12)
at = partial(ist_ms, DAY)
WAITING = PreOpenReading("waiting")


async def test_the_stats_carry_the_pre_open_and_then_how_the_day_opened(tmp_path: Path) -> None:
    session, _ = make_session(tmp_path, at(9, 0), app="nse", feed_provider="replay")
    r = resolve_index(build_synthetic_master(DAY), "NIFTY", DAY, 25_000.0, strike_window=2)
    spot, fut = r.spot.instrument_key, r.future.instrument_key
    ticks: list[Tick] = []
    for sec in range(46 * 60):  # 09:00:00 to 09:45:59, both a tick a second
        # the spot: yesterday's close, an estimate, the last one from 09:08, then trading
        s = (
            25_000.0
            if sec < 60
            else 25_100.0
            if sec < 480
            else 24_950.0
            if sec <= 900
            else 24_970.0
        )
        # the future: its last trade, the auction's price from 09:09, then trading
        f = 25_060.0 if sec < 540 else 25_030.0 if sec <= 900 else 25_045.0
        ts = at(9, 0) + sec * 1000
        ticks += [
            Tick(key=spot, ts=ts, ltp=s, close_prev=25_000.0),
            Tick(key=fut, ts=ts, ltp=f, close_prev=25_050.0),
        ]
    record(session, ticks)
    GiftStore(session.conn).put(GiftSnapshot(DAY, 1, 25_000.0, 2, 25_100.0), 99)

    seen: dict[int, IndexStats] = {}

    def look(st: StampedTick) -> None:
        if st.tick.key == fut and st.tick.ts in moments:
            seen[st.tick.ts] = nse_of(session).index_stats("NIFTY")

    moments = {at(9, 0, 30), at(9, 5), at(9, 12), at(9, 20), at(9, 45, 30)}
    session.tick_bus.subscribe(look)
    try:
        await play_out(session)
    finally:
        session.conn.close()

    said = {ts: (s.spot_pre_open, s.fut_pre_open, s.gift_pct) for ts, s in sorted(seen.items())}
    assert said == {
        at(9, 0, 30): (WAITING, WAITING, None),
        at(9, 5): (PreOpenReading("estimate", 100.0, 0.4), WAITING, None),
        # the stored GIFT reading is not shown before the open: it was not known then
        at(9, 12): (
            PreOpenReading("settled", -50.0, -0.2),
            PreOpenReading("settled", -20.0, -0.08),
            None,
        ),
        at(9, 20): (
            PreOpenReading("opened", -50.0, -0.2),
            PreOpenReading("opened", -20.0, -0.08),
            0.4,
        ),
        at(9, 45, 30): (None, None, None),
    }
    assert asdict(seen[at(9, 20)])["spot_pre_open"] == {
        "state": "opened",
        "gap": -50.0,
        "gap_pct": -0.2,
    }
