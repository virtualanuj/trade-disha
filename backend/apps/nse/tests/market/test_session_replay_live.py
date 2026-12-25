"""A recorded live day replays against the real instruments of that day."""

from datetime import date
from pathlib import Path

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, record

DAY = date(2026, 11, 13)


async def test_replay_uses_the_recorded_days_master_and_first_spot(tmp_path: Path) -> None:
    write_nse_master(tmp_path, DAY)
    session, _ = make_session(
        tmp_path, ist_ms(date(2026, 12, 1), 20), app="nse", feed_provider="replay"
    )
    t0 = ist_ms(DAY, 11, 30)
    record(
        session,
        [
            Tick(key="NSE_INDEX|Nifty 50", ts=t0, ltp=25_110.0),
            Tick(key="NSE_INDEX|Nifty 50", ts=t0 + 1000, ltp=25_400.0),
        ],
    )

    await session.start()
    try:
        r = nse_of(session).resolved["NIFTY"]
        assert session.replay_day == DAY
        assert r.atm == 25_100
        assert r.options_expiry == date(2026, 11, 17)
        assert r.future.instrument_key.startswith("NSE_FO|4")
    finally:
        await session.stop()
        session.conn.close()
