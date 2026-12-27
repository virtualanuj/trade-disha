"""Re-centring and minute persistence through the ChainManager."""

import sqlite3
from collections.abc import Callable
from datetime import date

from tradedisha.core.events import EventBus
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.store.db import connect
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain_manager import ChainManager
from tradedisha.nse.parameters import Chain

TODAY = date(2026, 11, 12)
SPOT = "NSE_INDEX|Nifty 50"


def _mgr(
    changes: list[SubscriptionChange],
    conn: sqlite3.Connection | None = None,
    chain: Callable[[], Chain] = lambda: Chain(strike_window=3, recenter_strikes=2),
) -> ChainManager:
    master = build_synthetic_master(TODAY)
    resolved = {"NIFTY": resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3)}
    return ChainManager(
        master=master,
        resolved=resolved,
        today=TODAY,
        params=chain,
        conn=conn or connect(":memory:"),
        events=EventBus(),
        on_subscription_change=changes.append,
    )


def _tick(mgr: ChainManager, key: str, ts: int, ltp: float, oi: int | None = None) -> None:
    mgr.on_tick(StampedTick(Tick(key=key, ts=ts, ltp=ltp, oi=oi), ts))


def test_recentre_when_atm_moves_two_strikes() -> None:
    changes: list[SubscriptionChange] = []
    mgr = _mgr(changes)
    chain = mgr.chains["NIFTY"]
    assert list(chain.rows) == [24_850, 24_900, 24_950, 25_000, 25_050, 25_100, 25_150]

    _tick(mgr, SPOT, 1_000, 25_060.0)  # ATM 25050: one step, no recentre
    assert chain.atm == 25_000
    assert changes == []

    _tick(mgr, SPOT, 2_000, 25_110.0)  # ATM 25100: two steps -> recentre
    assert chain.atm == 25_100
    assert list(chain.rows) == [24_950, 25_000, 25_050, 25_100, 25_150, 25_200, 25_250]
    assert len(changes) == 1
    assert len(changes[0].add) == 4  # 25200 and 25250, CE and PE
    assert len(changes[0].remove) == 4  # 24850 and 24900
    assert mgr.resolved["NIFTY"].atm == 25_100
    assert len(mgr.pending_window_events) == 1  # no running loop in this test


def test_a_saved_recentre_distance_is_read_at_the_next_tick() -> None:
    changes: list[SubscriptionChange] = []
    saved = [Chain(strike_window=3, recenter_strikes=2)]
    mgr = _mgr(changes, chain=lambda: saved[0])
    chain = mgr.chains["NIFTY"]

    saved[0] = Chain(strike_window=3, recenter_strikes=1)
    _tick(mgr, SPOT, 1_000, 25_060.0)  # ATM 25050: one step is now enough
    assert chain.atm == 25_050
    assert len(changes) == 1


def test_a_saved_width_re_windows_at_the_next_tick_without_a_move() -> None:
    changes: list[SubscriptionChange] = []
    saved = [Chain(strike_window=3, recenter_strikes=2)]
    mgr = _mgr(changes, chain=lambda: saved[0])
    chain = mgr.chains["NIFTY"]

    _tick(mgr, SPOT, 1_000, 25_010.0)
    assert changes == []  # the width as built: nothing to do

    saved[0] = Chain(strike_window=2, recenter_strikes=2)
    _tick(mgr, SPOT, 2_000, 25_010.0)
    assert list(chain.rows) == [24_900, 24_950, 25_000, 25_050, 25_100]
    assert (len(changes[0].add), len(changes[0].remove)) == (0, 4)  # 24850 and 25150 go
    assert len(mgr.pending_window_events) == 1

    _tick(mgr, SPOT, 3_000, 25_010.0)
    assert len(changes) == 1  # once

    saved[0] = Chain(strike_window=4, recenter_strikes=2)
    _tick(mgr, SPOT, 4_000, 25_010.0)
    assert len(chain.rows) == 9
    assert (len(changes[1].add), len(changes[1].remove)) == (8, 0)


def test_minute_close_persists_rows() -> None:
    mgr = _mgr([])
    chain = mgr.chains["NIFTY"]
    ce = chain.rows[25_000].ce.key
    _tick(mgr, ce, 60_000, 100.0, oi=1_000)
    _tick(mgr, ce, 61_000, 101.0, oi=1_100)
    assert mgr.minutes_written == 0
    _tick(mgr, ce, 120_500, 102.0, oi=1_300)  # first tick of the next minute closes 60_000
    assert mgr.minutes_written == 7
    assert mgr.store is not None
    assert mgr.store.count("NIFTY") == 7
    assert len(chain.history) == 1


def test_a_recorded_minute_keeps_the_iv_as_the_feed_sent_it() -> None:
    """A fraction, in `chain_minutes` as in `ticks`; only what reads it turns it to percent."""
    conn = connect(":memory:")
    mgr = _mgr([], conn)
    ce = mgr.chains["NIFTY"].rows[25_000].ce.key
    mgr.on_tick(StampedTick(Tick(key=ce, ts=60_000, ltp=100.0, iv=0.0971), 60_000))
    _tick(mgr, ce, 120_500, 102.0)  # closes 60_000
    row = conn.execute("SELECT ce_iv FROM chain_minutes WHERE strike = 25000").fetchone()
    assert row[0] == 0.0971


def test_a_recorded_minute_keeps_each_sides_greeks() -> None:
    """The last sent of each: a tick that leaves them out has not changed them."""
    conn = connect(":memory:")
    mgr = _mgr([], conn)
    row = mgr.chains["NIFTY"].rows[25_000]
    greeks = Tick(
        key=row.pe.key, ts=60_000, ltp=100.0,
        delta=-0.52, gamma=0.0012, theta=-12.24, vega=12.09, rho=-1.91,
    )  # fmt: skip
    mgr.on_tick(StampedTick(greeks, 60_000))
    _tick(mgr, row.pe.key, 61_000, 101.0)
    _tick(mgr, row.pe.key, 120_500, 102.0)  # closes 60_000
    stored = conn.execute(
        "SELECT pe_delta, pe_gamma, pe_theta, pe_vega, pe_rho, ce_delta, ce_theta"
        " FROM chain_minutes WHERE strike = 25000"
    ).fetchone()
    assert tuple(stored) == (-0.52, 0.0012, -12.24, 12.09, -1.91, None, None)


def test_a_new_minutes_first_option_tick_is_not_in_the_minute_it_closes() -> None:
    mgr = _mgr([])
    chain = mgr.chains["NIFTY"]
    ce = chain.rows[25_000].ce.key
    _tick(mgr, ce, 60_000, 100.0, oi=1_000)
    _tick(mgr, ce, 120_500, 150.0, oi=2_000)  # the next minute's first tick
    snap = chain.history[-1]
    assert snap.minute_ts == 60_000
    assert snap.atm_ce_ltp == 100.0  # the minute as it closed, not the tick after it
    assert chain.rows[25_000].ce.ltp == 150.0  # the tick still lands, in the new minute


def test_a_closed_minute_keeps_every_strikes_premiums() -> None:
    """The premium votes compare one strike across minutes, whichever was at the money
    (spec §20.3), so each minute keeps the call's and the put's price of every strike."""
    mgr = _mgr([])
    chain = mgr.chains["NIFTY"]
    away = chain.rows[25_050]
    _tick(mgr, chain.rows[25_000].ce.key, 60_000, 100.0)
    _tick(mgr, away.ce.key, 60_500, 80.0)
    _tick(mgr, away.pe.key, 61_000, 130.0)
    _tick(mgr, away.ce.key, 120_500, 85.0)  # closes 60_000
    snap = chain.history[-1]
    assert snap.premiums(25_050) == (80.0, 130.0)
    assert snap.premiums(25_000) == (100.0, None)
    assert snap.premiums(99_000) == (None, None)  # a strike the chain did not hold


def test_a_new_minutes_first_spot_tick_recentres_after_the_close() -> None:
    changes: list[SubscriptionChange] = []
    mgr = _mgr(changes)
    chain = mgr.chains["NIFTY"]
    _tick(mgr, SPOT, 60_000, 25_010.0)
    _tick(mgr, SPOT, 120_500, 25_110.0)  # opens the next minute and moves ATM two strikes
    snap = chain.history[-1]
    assert snap.minute_ts == 60_000
    assert (snap.atm, snap.spot) == (25_000, 25_010.0)  # the closed minute's window and spot
    assert mgr.store is not None
    rows = mgr.store._conn.execute(
        "SELECT DISTINCT strike FROM chain_minutes WHERE minute_ts = 60000 ORDER BY strike"
    ).fetchall()
    assert [r[0] for r in rows] == [24_850, 24_900, 24_950, 25_000, 25_050, 25_100, 25_150]
    assert chain.atm == 25_100  # re-centred for the new minute
    assert len(changes) == 1


def _next_mgr(changes: list[SubscriptionChange]) -> ChainManager:
    """The next expiry's chain, view only: no store, no events."""
    master = build_synthetic_master(TODAY)
    resolved = {
        "NIFTY": resolve_index(master, "NIFTY", TODAY, 25_000.0, strike_window=3, expiry_rank=1)
    }
    return ChainManager(
        master=master,
        resolved=resolved,
        today=TODAY,
        params=lambda: Chain(strike_window=3, recenter_strikes=2),
        conn=None,
        events=None,
        on_subscription_change=changes.append,
    )


def test_a_next_expiry_manager_recentres_at_its_own_expiry_and_keeps_nothing() -> None:
    changes: list[SubscriptionChange] = []
    mgr = _next_mgr(changes)
    chain = mgr.chains["NIFTY"]
    assert chain.expiry == date(2026, 11, 24)
    assert chain.next_expiry is None  # only the current chain names the next one
    _tick(mgr, SPOT, 2_000, 25_110.0)  # ATM two strikes up: re-centre
    assert chain.atm == 25_100
    assert len(changes) == 1
    assert all("24NOV26" in k or "NSE_FO" in k for k in changes[0].add)
    assert mgr.resolved["NIFTY"].options_expiry == date(2026, 11, 24)
    assert mgr.pending_window_events == []  # no events: nothing published or kept
    ce = chain.rows[25_100].ce.key
    _tick(mgr, ce, 60_000, 100.0, oi=1_000)
    _tick(mgr, ce, 120_500, 101.0, oi=1_100)  # closes the minute
    assert [m.minute_ts for m in chain.history] == [0, 60_000]  # minutes still close
    assert mgr.minutes_written == 0  # but no `chain_minutes` rows


def test_the_current_chain_knows_the_next_expiry() -> None:
    mgr = _mgr([])
    assert mgr.chains["NIFTY"].next_expiry == date(2026, 11, 24)
    _tick(mgr, SPOT, 2_000, 25_110.0)  # a re-centre keeps it
    assert mgr.chains["NIFTY"].next_expiry == date(2026, 11, 24)
