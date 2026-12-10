"""The MCX options chain of a metal: series, window, minutes, roll and re-centre (E53)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from tradedisha.clock import IST
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick
from tradedisha.indicators.greeks import black76_iv
from tradedisha.instruments.models import Instrument
from tradedisha.market.bullion_chain import (
    BullionChains,
    MetalChain,
    pick_series,
    strike_window,
)
from tradedisha.market.candles import MINUTE_MS
from tradedisha.parameters.model import ParameterSet

FUT = "MCX_FO|SILVERMAR"  # the future SILVER's options are written on
LATER = "MCX_FO|SILVERMAY"
DEC, JAN = date(2026, 12, 28), date(2027, 1, 25)
STRIKES = [float(s) for s in range(230_000, 251_000, 1_000)]  # 230k to 250k, 1,000 apart


def _ms(day: date, hh: int, mm: int) -> int:
    return int(datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST).timestamp() * 1000)


T0 = _ms(date(2026, 12, 20), 10, 0)


def key(side: str, strike: float, expiry: date = DEC) -> str:
    return f"MCX_FO|SILVER{expiry:%m%d}{strike:.0f}{side}"


def _opts(metal: str, expiry: date, underlying: str, strikes: list[float]) -> list[Instrument]:
    return [
        Instrument(
            instrument_key=key(side, s, expiry) if metal == "SILVER" else f"MCX_FO|G{s:.0f}{side}",
            trading_symbol=f"{metal} {s:.0f} {side} {expiry:%d %b %y}".upper(),
            exchange="MCX",
            segment="MCX_FO",
            name=metal,
            instrument_type=side,
            expiry=expiry,
            strike=s,
            lot_size=30,
            tick_size=0.5,
            qty_multiplier=30.0,
            underlying_key=underlying,
        )
        for s in strikes
        for side in ("CE", "PE")
    ]


OPTIONS = _opts("SILVER", DEC, FUT, STRIKES) + _opts("SILVER", JAN, FUT, STRIKES)


def _params(**bullion: Any) -> ParameterSet:  # noqa: ANN401
    return ParameterSet.model_validate({"bullion": bullion})


def _chain(
    price: float | None = 240_000.0,
    today: date = date(2026, 12, 20),
    **kw: Any,  # noqa: ANN401
) -> MetalChain:
    p = _params(**kw)
    c = MetalChain("SILVER", OPTIONS, params=lambda: p)
    c.start(today, price)
    return c


def _fut(ts: int, ltp: float, k: str = FUT) -> Tick:
    return Tick(key=k, ts=ts, ltp=ltp)


def _opt(ts: int, side: str, strike: float, ltp: float, oi: int, iv: float | None = None) -> Tick:
    return Tick(key=key(side, strike), ts=ts, ltp=ltp, oi=oi, iv=iv)


def test_the_series_is_the_nearest_beyond_the_roll_days() -> None:
    s = pick_series(OPTIONS, "SILVER", date(2026, 12, 20), roll_days=2)
    assert s is not None
    assert s.expiry == DEC
    assert s.step == 1_000.0
    assert s.underlying_key == FUT
    assert len(s.pairs) == len(STRIKES)
    rolled = pick_series(OPTIONS, "SILVER", date(2026, 12, 26), roll_days=2)
    assert rolled is not None
    assert rolled.expiry == JAN
    assert pick_series(OPTIONS, "GOLD", date(2026, 12, 20), roll_days=2) is None


def test_a_strike_with_only_one_side_is_left_out() -> None:
    lone = [o for o in OPTIONS if not (o.strike == 230_000.0 and o.instrument_type == "PE")]
    s = pick_series(lone, "SILVER", date(2026, 12, 20), roll_days=2)
    assert s is not None
    assert s.pairs[0].strike == 231_000.0


def test_the_window_is_atm_and_n_either_side_trimmed_at_the_ends() -> None:
    s = pick_series(OPTIONS, "SILVER", date(2026, 12, 20), roll_days=2)
    assert s is not None
    assert [p.strike for p in strike_window(s, 240_400.0, 2)] == [
        238_000.0,
        239_000.0,
        240_000.0,
        241_000.0,
        242_000.0,
    ]
    assert [p.strike for p in strike_window(s, 230_100.0, 2)] == [230_000.0, 231_000.0, 232_000.0]


def test_strikes_are_read_on_the_series_own_future() -> None:
    c = _chain(price=None)
    assert c.keys == {FUT}  # no window until the future the options are on has a price
    c.on_tick(_fut(T0, 999.0, k="MCX_FO|SILVERNEAR"))  # the tab's own near future: not read
    assert not c.price
    c.on_tick(_fut(T0 + 1_000, 240_200.0))
    assert c.price == 240_200.0
    change = c.close_through(T0 + MINUTE_MS)
    assert change is not None
    assert FUT in c.keys
    assert key("CE", 240_000.0) in c.keys
    assert len(c.keys) == 2 * 21 + 1  # ATM ± 10, both sides, and the future
    assert set(change.add) == c.keys - {FUT}
    assert change.remove == []
    assert change.index == "SILVER options"


def test_each_closed_minute_holds_the_window_oi_iv_and_price() -> None:
    c = _chain()
    c.on_tick(_fut(T0, 240_000.0))
    c.on_tick(_opt(T0 + 5_000, "CE", 240_000.0, 5_000.0, oi=100, iv=0.22))
    c.on_tick(_opt(T0 + 9_000, "PE", 240_000.0, 4_800.0, oi=150, iv=0.23))
    c.on_tick(_opt(T0 + 20_000, "CE", 240_000.0, 5_100.0, oi=110))  # IV carried over
    c.on_tick(_fut(T0 + 30_000, 240_300.0))
    assert c.close_through(T0 + MINUTE_MS) is None
    [m] = c.history(T0)
    assert m.minute_ts == T0
    assert m.price == 240_300.0
    assert m.step == 1_000.0
    atm = next(s for s in m.strikes if s.strike == 240_000.0)
    assert (atm.call_oi, atm.put_oi, atm.call_ltp, atm.put_ltp) == (110, 150, 5_100.0, 4_800.0)
    # the feed sends IV as a fraction; the chain keeps percent, as Black-76 gives it
    assert [atm.call_iv, atm.put_iv] == pytest.approx([22.0, 23.0])
    quiet = next(s for s in m.strikes if s.strike == 245_000.0)
    assert (quiet.call_oi, quiet.put_oi, quiet.call_iv) == (None, None, None)
    assert c.last_tick_ts == T0 + 20_000  # the last option tick, not the future's


def test_a_tick_of_the_next_minute_closes_the_one_before() -> None:
    c = _chain()
    c.on_tick(_fut(T0, 240_000.0))
    c.on_tick(_opt(T0 + 5_000, "CE", 240_000.0, 5_000.0, oi=100))
    c.on_tick(_opt(T0 + MINUTE_MS + 1_000, "CE", 240_000.0, 5_000.0, oi=999))
    [m] = c.history(T0 + MINUTE_MS)
    assert next(s for s in m.strikes if s.strike == 240_000.0).call_oi == 100


def test_feed_iv_is_used_and_black76_fills_a_missing_one() -> None:
    c = _chain()
    c.on_tick(_fut(T0, 240_000.0))
    c.on_tick(_opt(T0 + 1_000, "CE", 240_000.0, 5_000.0, oi=1, iv=0.0))  # 0: not sent
    c.on_tick(_opt(T0 + 2_000, "PE", 241_000.0, 6_000.0, oi=1, iv=None))
    c.close_through(T0 + MINUTE_MS)
    [m] = c.history(T0)
    expiry_ms = _ms(DEC, 23, 30)
    years = (expiry_ms - (T0 + MINUTE_MS)) / 1000 / (365 * 24 * 3600)
    atm = next(s for s in m.strikes if s.strike == 240_000.0)
    assert atm.call_iv == pytest.approx(black76_iv(5_000.0, 240_000.0, 240_000.0, years, call=True))
    above = next(s for s in m.strikes if s.strike == 241_000.0)
    assert above.put_iv == pytest.approx(
        black76_iv(6_000.0, 240_000.0, 241_000.0, years, call=False)
    )
    assert above.put_iv is not None


def test_a_move_of_three_strikes_recentres_and_names_the_keys_to_swap() -> None:
    c = _chain(option_strike_window=4, option_pcr_strikes=1)  # ATM ± 4: 236,000 to 244,000
    before = set(c.keys)
    c.on_tick(_fut(T0, 242_000.0))  # two strikes: stays
    assert c.close_through(T0 + MINUTE_MS) is None
    c.on_tick(_fut(T0 + MINUTE_MS, 243_000.0))  # three: re-centres on 243,000
    change = c.close_through(T0 + 2 * MINUTE_MS)
    assert change is not None
    assert set(change.add) == {
        key(s, k) for s in ("CE", "PE") for k in (245_000.0, 246_000.0, 247_000.0)
    }
    assert set(change.remove) == {
        key(s, k) for s in ("CE", "PE") for k in (236_000.0, 237_000.0, 238_000.0)
    }
    assert c.keys == (before | set(change.add)) - set(change.remove)
    assert len(c.history(T0 + MINUTE_MS)) == 2  # history is kept across a re-centre


def test_the_roll_clears_history_and_swaps_every_option_key() -> None:
    day = date(2026, 12, 25)  # three days to the 28th: not yet rolled
    t = _ms(day, 23, 28)
    c = _chain(today=day)
    assert c.series is not None
    assert c.series.expiry == DEC
    c.on_tick(_fut(t, 240_000.0))
    c.on_tick(_opt(t + 1_000, "CE", 240_000.0, 5_000.0, oi=100))
    c.close_through(t + MINUTE_MS)
    assert len(c.history(t)) == 1
    old = set(c.keys)
    change = c.close_through(_ms(date(2026, 12, 26), 9, 1))  # the next day: two days left
    assert change is not None
    assert c.series.expiry == JAN
    assert c.history(t + 10 * MINUTE_MS) == []
    assert set(change.remove) == old - {FUT}
    assert all(k.startswith("MCX_FO|SILVER0125") for k in change.add)


def test_a_series_on_a_later_future_subscribes_that_future() -> None:
    later = _opts("SILVER", DEC, LATER, STRIKES)
    p = _params()
    c = MetalChain("SILVER", later, params=lambda: p)
    c.start(date(2026, 12, 20), None)
    assert c.keys == {LATER}


def test_a_restart_restores_only_a_recent_unbroken_recording() -> None:
    old = [_opt(T0 + i * MINUTE_MS, "CE", 240_000.0, 5_000.0, oi=100 + i) for i in range(3)]
    fut_old = [_fut(T0 + i * MINUTE_MS + 500, 240_000.0) for i in range(3)]
    late = [_opt(T0 + (13 + i) * MINUTE_MS, "CE", 240_000.0, 5_000.0, oi=200 + i) for i in range(4)]
    fut_late = [_fut(T0 + (13 + i) * MINUTE_MS + 500, 240_000.0) for i in range(4)]
    ticks = sorted(old + fut_old + late + fut_late, key=lambda t: t.ts)
    c = _chain()
    restored = c.restore(ticks, before_ms=T0 + 18 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS)
    assert restored == 4
    ois = [
        next(s for s in m.strikes if s.strike == 240_000.0).call_oi
        for m in c.history(T0 + 18 * MINUTE_MS)
    ]
    assert ois == [200, 201, 202, 203]
    stale = _chain()
    assert stale.restore(ticks, before_ms=T0 + 30 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS) == 0


def test_the_minis_read_their_metal_s_chain() -> None:
    silver = _chain()
    chains = BullionChains({"SILVER": silver})
    assert chains.for_market("SILVERM") is silver
    assert chains.for_market("SILVER") is silver
    assert chains.for_market("GOLD") is None
    assert chains.for_market("CRUDEOIL") is None
    assert chains.keys == silver.keys


def test_ticks_of_other_keys_are_ignored() -> None:
    c = _chain()
    chains = BullionChains({"SILVER": c})
    chains.on_tick(StampedTick(_fut(T0, 240_000.0), T0))
    chains.on_tick(StampedTick(Tick(key="NSE_FO|1", ts=T0 + 1, ltp=1.0, oi=5), T0))
    chains.on_tick(StampedTick(Tick(key=key("CE", 240_000.0, JAN), ts=T0 + 2, ltp=1.0, oi=5), T0))
    assert chains.close_through(T0 + MINUTE_MS) == []
    [m] = c.history(T0)
    assert {s.call_oi for s in m.strikes} == {None}


def test_ticks_alone_place_and_move_the_window() -> None:
    """A flat-out replay may give the housekeeping no turn: the chain places its window on
    the future's first price and re-centres at a minute's turn, and `close_through` then
    reports every key that changed since the last report."""
    c = _chain(price=None, option_strike_window=4, option_pcr_strikes=1)
    c.on_tick(_fut(T0, 240_000.0))
    assert key("CE", 240_000.0) in c.keys  # placed at once, no close needed
    c.on_tick(_opt(T0 + 1_000, "CE", 240_000.0, 5_000.0, oi=100))
    c.on_tick(_fut(T0 + 2_000, 243_000.0))  # three strikes: re-centres at the minute's turn
    c.on_tick(_opt(T0 + MINUTE_MS + 1_000, "CE", 240_000.0, 5_000.0, oi=101))
    assert [m.minute_ts for m in c.history(T0 + MINUTE_MS)] == [T0]
    assert key("CE", 247_000.0) in c.keys
    change = c.close_through(T0 + MINUTE_MS + 2_000)
    assert change is not None
    assert set(change.add) == c.keys - {FUT}  # nothing but the future was reported before
    assert change.remove == []
    assert c.close_through(T0 + MINUTE_MS + 3_000) is None


def test_a_restore_before_the_window_is_placed_reads_the_options_after_the_future() -> None:
    c = _chain(price=None)
    ticks = [
        _fut(T0, 240_000.0),
        _opt(T0 + 1_000, "CE", 240_000.0, 5_000.0, oi=100),
        _fut(T0 + MINUTE_MS, 240_000.0),
    ]
    assert c.restore(ticks, before_ms=T0 + 2 * MINUTE_MS, max_gap_ms=5 * MINUTE_MS) == 2
    first = c.history(T0)[0]
    assert next(s for s in first.strikes if s.strike == 240_000.0).call_oi == 100
