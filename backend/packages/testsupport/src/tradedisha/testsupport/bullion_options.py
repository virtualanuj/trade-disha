"""A chain of MCX silver options in tests (needs `tradedisha.bullion`), on the series and ticks
of `mcx_options.py`."""

from __future__ import annotations

from tradedisha.bullion.market.chain import MetalChain
from tradedisha.testsupport.bullion_params import bullion_params
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.mcx_options import OPTIONS, T0, T0_DAY, fut_tick, opt_tick


def silver_chain(minutes: int = 31) -> MetalChain:
    """SILVER's chain after `minutes` from `T0`, its ATM at 240,000: there the calls' open
    interest climbs from 100 and the puts' from 120, one a minute, with a put wall at 238,000
    and a call wall at 243,000 from the start."""
    p = bullion_params()
    c = MetalChain("SILVER", OPTIONS, params=lambda: p)
    c.start(T0_DAY, 240_000.0)
    for i in range(minutes):
        t = T0 + i * M
        c.on_tick(fut_tick(t, 240_200.0))
        c.on_tick(opt_tick(t + 1_000, "CE", 240_000.0, 5_000.0, oi=100 + i, iv=0.22))
        c.on_tick(opt_tick(t + 2_000, "PE", 240_000.0, 4_900.0, oi=120 + i, iv=0.215))
        c.on_tick(opt_tick(t + 3_000, "PE", 238_000.0, 3_900.0, oi=900))
        c.on_tick(opt_tick(t + 4_000, "CE", 243_000.0, 3_000.0, oi=800, iv=0.23))
    c.close_through(T0 + minutes * M)
    return c
