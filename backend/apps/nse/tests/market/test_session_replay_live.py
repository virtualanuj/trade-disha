"""A recorded live day replays against the real instruments of that day, and says so where they
are not known (spec §6.3)."""

import logging
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.clock import DrivenClock
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.modules import Banner
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, play_out, record

DAY = date(2026, 11, 13)
LATER = date(2026, 12, 1)
SPOT = "NSE_INDEX|Nifty 50"
T0 = ist_ms(DAY, 11, 30)
UNKNOWN = Banner("no_instruments", "error")


def replay(tmp_path: Path, *, speed: float = 0) -> tuple[Session, DrivenClock]:
    """A replay of DAY, weeks after it."""
    return make_session(
        tmp_path,
        ist_ms(LATER, 20),
        app="nse",
        feed_provider="replay",
        replay_date=DAY.isoformat(),
        replay_speed=speed,
    )


def spot(ts: int, ltp: float) -> Tick:
    return Tick(key=SPOT, ts=ts, ltp=ltp)


async def test_replay_uses_the_recorded_days_master_and_first_spot(tmp_path: Path) -> None:
    write_nse_master(tmp_path, DAY)
    session, _ = make_session(tmp_path, ist_ms(LATER, 20), app="nse", feed_provider="replay")
    record(session, [spot(T0, 25_110.0), spot(T0 + 1000, 25_400.0)])

    await session.start()
    try:
        r = nse_of(session).resolved["NIFTY"]
        assert session.replay_day == DAY
        assert r.atm == 25_100
        assert r.options_expiry == date(2026, 11, 17)
        assert r.future.instrument_key.startswith("NSE_FO|4")
        assert nse_of(session).banner(started=True) != UNKNOWN
    finally:
        await session.stop()
        session.conn.close()


@pytest.mark.parametrize(
    ("earlier", "atm"),
    [([spot(ist_ms(date(2026, 11, 12), 15), 25_310.0)], 25_300), ([], 25_000)],
    ids=["an earlier day's price", "never recorded"],
)
async def test_a_day_without_a_spot_tick_keeps_its_own_contracts(
    tmp_path: Path, earlier: list[Tick], atm: float
) -> None:
    write_nse_master(tmp_path, DAY)
    session, _ = replay(tmp_path)
    record(session, [*earlier, Tick(key="NSE_FO|40001", ts=T0, ltp=120.0)])
    await play_out(session)
    r = nse_of(session).resolved["NIFTY"]
    assert r.atm == atm
    assert r.options_expiry == date(2026, 11, 17)
    assert r.future.instrument_key.startswith("NSE_FO|4")
    session.conn.close()


async def test_a_live_day_without_its_instrument_file_says_its_contracts_are_unknown(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session, _ = replay(tmp_path, speed=1)
    option = Tick(key="NSE_FO|40001", ts=T0 + 1, ltp=120.0)
    record(session, [option, spot(T0, 25_110.0), spot(T0 + 60_000, 25_120.0)])
    with caplog.at_level(logging.WARNING):
        await session.start()
    try:
        # the index is played all the same, and its feed is live until the next tick is due
        await eventually(lambda: session.price(SPOT) is not None)
        assert nse_of(session).live()
        assert nse_of(session).banner(started=True) == UNKNOWN
    finally:
        await session.stop()
        session.conn.close()
    said = [r.getMessage() for r in caplog.records if "instrument file" in r.getMessage()]
    assert said == [
        "no instrument file for 2026-11-13: its contracts are not known, so NIFTY has no option or"
        " future prices and no signals"
    ]


async def test_the_unknown_contracts_come_before_the_hours_and_after_an_outage(
    tmp_path: Path,
) -> None:
    session, clock = replay(tmp_path)
    record(session, [spot(T0, 25_110.0)])
    await play_out(session)
    nse = nse_of(session)
    assert nse.banner(started=False) == Banner("feed_not_started", "error")
    clock.set_ms(ist_ms(DAY, 16))
    assert nse.banner(started=True) == UNKNOWN  # not "the market is closed"
    clock.set_ms(ist_ms(DAY, 12))
    assert nse.banner(started=True) == Banner("feed_gap", "error", T0)
    session.conn.close()


async def test_an_earlier_synthetic_day_replays_on_its_own_made_up_contracts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Their expiries are worked out from the day they were recorded on."""
    call = next(
        i.instrument_key
        for i in build_synthetic_master(DAY)
        if i.strike == 25_100 and i.instrument_type == "CE"
    )
    session, _ = replay(tmp_path)
    record(session, [spot(T0, 25_110.0), Tick(key=call, ts=T0 + 1, ltp=120.0)])
    with caplog.at_level(logging.WARNING):
        await play_out(session)
    nse = nse_of(session)
    assert nse.resolved["NIFTY"].options_expiry == date(2026, 11, 17)
    price = session.price(call)
    assert price is not None
    assert price.ltp == 120.0
    assert nse.banner(started=True) != UNKNOWN
    assert not [r for r in caplog.records if "instrument file" in r.getMessage()]
    session.conn.close()
