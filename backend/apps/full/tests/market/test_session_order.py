"""The bias for a minute reads that minute's option chain, whichever tick opens the next.

The spot candle closes on the first spot tick of the next minute and the chain closes its
minute on the first chain tick (spot or option). Both happen on the same tick when the spot
tick comes first; the chain must close before the candle, or the OI and premium votes read
the snapshot of the minute before.
"""

from datetime import date
from functools import partial
from pathlib import Path

from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, record

DAY = date(2026, 11, 12)
at = partial(ist_ms, DAY)


async def test_bias_reads_the_chain_of_its_own_minute_when_spot_ticks_first(
    tmp_path: Path,
) -> None:
    session, _ = make_session(tmp_path, at(10, 0), feed_provider="replay")
    r = resolve_index(build_synthetic_master(DAY), "NIFTY", DAY, 25_000.0, strike_window=2)
    ticks = []
    for m in range(6):  # 10:00 .. 10:05; in every minute the spot tick is the first tick
        start = at(10, 0) + m * M
        ticks.append(Tick(key=r.spot.instrument_key, ts=start, ltp=25_000.0 + m))
        for i, key in enumerate(r.option_keys):
            ticks.append(Tick(key, start + 500 + i, ltp=100.0 + m, oi=10_000 + m * 100))
    record(session, ticks)

    seen: list[tuple[int, int | None]] = []

    def on_bias(b: BiasComputed) -> None:
        mgr = nse_of(session).chains
        assert mgr is not None
        history = mgr.chains["NIFTY"].history
        seen.append((b.minute_ts, history[-1].minute_ts if history else None))

    session.bias_listeners.append(on_bias)
    await session.start()
    try:
        await session.feed_ended.wait()  # set when the recording ends
    finally:
        await session.stop()

    closed = [(m, chain) for m, chain in seen if m < at(10, 5)]  # minutes a later tick closed
    assert [m for m, _ in closed] == [at(10, 0) + m * M for m in range(5)]
    assert all(chain == m for m, chain in closed), [
        ((m - at(10, 0)) // M, None if c is None else (c - at(10, 0)) // M) for m, c in closed
    ]
