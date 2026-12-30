"""Signal lifecycle. Spec §20.

Two entry rules (`signal.entry_mode`):

- `minute_close`: a signal fires at a minute close when |bias| >= entry_threshold.
- `trigger`: a minute close with |bias| >= setup_threshold only sets a direction up; the
  signal fires inside the minute once the order-flow score has agreed for `hold_seconds`
  and the option's bid-ask spread is tight enough, at the ask.

Either way no signal may be active on that index, the clock must be within signal hours
and the feed live. Open paper trades never gate it. A signal ends when it lapses (TTL
untraded), reverses (bias sign flips or falls inside the neutral band), or is traded.

An engine built with `shadow=True` runs whichever rule is not the live one, so the two can
be compared on the same days; its signals are stored and marked, never offered for trading.

A signal fires only with |bias| from the entry threshold up to `bias.entry_ceiling` (1: no
upper limit). An engine built with `above_ceiling=True` runs the live rule on the readings
above the ceiling alone, so that what the ceiling holds back is still scored (spec §7.4);
its signals are shadow signals, marked `above_ceiling`.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, time

from tradedisha.core.clock import IST, MarketClock, ist_to_ms, ms_to_ist
from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.engine.bias_common import BiasComputed, breakdown_json
from tradedisha.core.engine.signal_common import (
    OPTION_DIRECTIONS,
    Direction,
    EntryMode,
    Gate,
    Levels,
    LiveLevels,
    ManualContract,
    NoFireReason,
    Signal,
    SignalStore,
    Status,
    caught_up,
    rescale_levels,
    round_levels,
)
from tradedisha.core.engine.trading import TradeRules
from tradedisha.core.indicators.greeks import (
    MINUTES_PER_DAY,
    black76_greeks,
    bs_delta,
    premium_move,
    time_decay,
    years_between_ms,
)
from tradedisha.core.indicators.levels import atr_levels, atr_now, clamp_distance
from tradedisha.core.instruments.models import ResolvedIndex
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.nse.market.chain import ChainState, LegState
from tradedisha.nse.parameters import NseParams

log = logging.getLogger(__name__)

OPTION_TICK = 0.05  # NSE's price step for an index option
FALLBACK_IV_PCT = 15.0  # an option's IV where the feed sends none


def expiry_close_ms(expiry_iso: str, market_close: time) -> int:
    y, m, d = (int(x) for x in expiry_iso.split("-"))
    return ist_to_ms(datetime(y, m, d, market_close.hour, market_close.minute, tzinfo=IST))


class SignalEngine:
    """The index signals: one active signal per index, fired by the entry rule in force
    (or, with `shadow`, the other one) and ended by lapse, reversal or a paper trade."""

    def __init__(  # noqa: PLR0913 -- injected collaborators and market rules
        self,
        *,
        clock: MarketClock,
        params: Callable[[], NseParams],
        resolved: dict[str, ResolvedIndex],
        chains: dict[str, ChainState],
        conn: sqlite3.Connection,
        feed_live: Callable[[], bool],
        max_late_ms: int,
        enforce_hours: bool,
        market_open: time,
        market_close: time,
        risk_free_rate: float,
        on_signal: Callable[[Signal], None] | None = None,
        shadow: bool = False,
        above_ceiling: bool = False,
        config_version: Callable[[], int | None] | None = None,
        spot_candles: Callable[[str], Sequence[Candle]] | None = None,
        rules: TradeRules[NseParams] | None = None,
    ) -> None:
        """`rules` are the paper trades' (`nse:engine/trade_rules.py`): with them no signal
        fires once the day's intraday trades are over. `market_open` starts signal hours;
        `market_close` with `risk_free_rate` prices an option's delta when the feed has none.
        `feed_live` and the hours gate every fire; `enforce_hours` False drops the hours
        gate. A minute evaluated more than `max_late_ms` after it closed (the age of a live
        feed) was closed in the catch-up after an outage."""
        self._clock = clock
        self._params = params
        self._spot_candles = spot_candles  # an index's closed 1-minute candles, for the ATR
        self._resolved = resolved
        self._chains = chains
        self.store = SignalStore(conn)
        self._feed_live = feed_live
        self._max_late_ms = max_late_ms
        self._enforce_hours = enforce_hours
        self._rules = rules
        self._open = market_open
        self._close = market_close
        self._rate = risk_free_rate
        self._on_signal = on_signal
        self.active: dict[str, Signal] = {}
        self.gates: dict[str, Gate] = {}
        self._rearm_block: dict[str, Direction] = {}  # index -> direction needing re-arm
        self.shadow = shadow
        self.above_ceiling = above_ceiling
        self._config_version = config_version
        self._setup: dict[str, BiasComputed] = {}  # trigger mode: the bias that set a side up
        self._agree_since: dict[str, int] = {}  # trigger mode: when the flow began agreeing

    def mode(self, p: NseParams) -> EntryMode:
        live = p.signal.entry_mode
        if not self.shadow or self.above_ceiling:
            return live
        return "trigger" if live == "minute_close" else "minute_close"

    # -- inputs ----------------------------------------------------------------

    def on_bias(self, b: BiasComputed) -> None:
        """Called at every minute close for an index."""
        index = b.index
        if index not in self._resolved:
            return  # bullion bias shares the listener list; the bullion desk handles it
        p = self._params()
        bias = b.bias
        now = b.minute_ts + MINUTE_MS  # the close instant of the evaluated minute
        trigger = self.mode(p) == "trigger"
        threshold = p.bias.setup_threshold if trigger else p.bias.entry_threshold
        self._expire_lapsed(now)
        if self._missed(index, b.minute_ts):
            # no reversal, no side set up and no signal on a minute the feed was silent through
            self._setup.pop(index, None)
            self._agree_since.pop(index, None)
            self.gates[index] = Gate(index, b.minute_ts, False, "feed_down")
            return

        current = self.active.get(index)
        if current is not None and self._reversed(current, bias, p):
            self._end(current, "reversed", now)
            current = None

        if self._rearm_block.get(index) and p.bias.rearm_hysteresis > 0:
            if abs(bias.bias) < threshold - p.bias.rearm_hysteresis:
                self._rearm_block.pop(index, None)
        else:
            self._rearm_block.pop(index, None)

        if trigger:
            self._set_up(b, p, current)
            return
        self._setup.pop(index, None)
        reason = self._gate(index, bias, p, now, current)
        if reason is not None:
            self.gates[index] = Gate(index, b.minute_ts, False, reason)
            return
        fired = self._fire(index, b, p, now)
        self.gates[index] = Gate(
            index, b.minute_ts, fired is not None, None if fired else "no_price"
        )

    def _missed(self, index: str, minute_ts: int) -> bool:
        """Whether the feed was silent through the minute: it is evaluated long after it
        closed, with the others an outage left (spec §5.3), or the index did not tick in it
        and its candle is the one before carried forward."""
        if caught_up(minute_ts + MINUTE_MS, self._clock.now_ms(), self._max_late_ms):
            return True
        candles = self._spot_candles(index) if self._spot_candles is not None else ()
        return bool(candles) and candles[-1].minute_ts == minute_ts and candles[-1].synthetic

    def on_flow(self, index: str, now: int, score: float | None) -> None:
        """Trigger mode: called about once a second with the index's order-flow score."""
        p = self._params()
        if self.mode(p) != "trigger":
            return
        self._expire_lapsed(now)
        setup = self._setup.get(index)
        if setup is None or index in self.active:
            self._agree_since.pop(index, None)
            return  # the gate from the last minute close already says why
        sign = 1.0 if setup.bias.bias > 0 else -1.0
        if score is None or sign * score < p.flow.trigger_score:
            self._agree_since.pop(index, None)
            self.gates[index] = Gate(index, setup.minute_ts, False, "flow_not_confirmed")
            return
        since = self._agree_since.setdefault(index, now)
        reason: NoFireReason | None = None
        if now - since < p.flow.hold_seconds * 1000:
            reason = "flow_not_confirmed"
        else:
            reason = self._common_gate(index, setup.bias, p, now) or self._quote_gate(setup, p)
        if reason is not None:
            self.gates[index] = Gate(index, setup.minute_ts, False, reason)
            return
        fired = self._fire(index, setup, p, now, at_ask=True, flow_score=score)
        self._agree_since.pop(index, None)
        self.gates[index] = Gate(
            index, setup.minute_ts, fired is not None, None if fired else "no_price"
        )

    def tick(self, now_ms: int) -> None:
        """Time-based housekeeping between minute closes (lapse)."""
        self._expire_lapsed(now_ms)

    def live(self, s: Signal) -> LiveLevels | None:
        """The signal's option price now, target and stop worked out from it, and the feed's
        delta and theta."""
        leg = self.leg_of(s)
        if leg is None or leg.ltp is None:
            return None
        target, stop = self.levels_at(s, leg.ltp)
        return LiveLevels(leg.ltp, target, stop, delta=leg.delta, theta=leg.theta)

    def levels_at(self, s: Signal, price: float) -> tuple[float, float]:
        """Target and stop if `s` were entered at `price` now (a paper trade's fill)."""
        delta = self._live_delta(s) if s.target_basis == "points" else None
        return rescale_levels(s, price, delta, OPTION_TICK)

    def leg_of(self, s: Signal) -> LegState | None:
        """The signal's option in the chain; None once its strike has left the window."""
        chain = self._chains.get(s.index)
        row = chain.rows.get(s.strike) if chain else None
        if row is None:
            return None
        return row.ce if s.direction == "BUY_CE" else row.pe

    def _live_delta(self, s: Signal) -> float | None:
        """The option's delta now: from the feed, else Black-Scholes as when it fired."""
        return self._delta(s.index, s.strike, s.direction, self._clock.now_ms())

    def _delta(self, index: str, strike: float, direction: Direction, now: int) -> float | None:
        """An option's delta: from the feed, else Black-Scholes at `now`."""
        chain = self._chains.get(index)
        row = chain.rows.get(strike) if chain else None
        if chain is None or row is None:
            return None
        leg = row.ce if direction == "BUY_CE" else row.pe
        if leg.delta is not None:
            return leg.delta
        return bs_delta(
            chain.spot or strike,
            strike,
            self._years_left(index, now),
            leg.iv_pct or FALLBACK_IV_PCT,
            self._rate,
            call=direction == "BUY_CE",
        )

    def _years_left(self, index: str, now: int) -> float:
        """From `now` to the close on the options' expiry day."""
        expiry = self._resolved[index].options_expiry.isoformat()
        return years_between_ms(now, expiry_close_ms(expiry, self._close))

    def _gamma_and_decay(
        self, index: str, strike: float, direction: Direction, now: int, minutes: int
    ) -> tuple[float, float] | None:
        """An option's gamma, and the rupees a unit loses to time in `minutes` or by its
        expiry if sooner (spec §20.5). The feed's greeks, else Black-76's; None for a strike
        outside the chain and once the option has expired."""
        chain = self._chains.get(index)
        row = chain.rows.get(strike) if chain else None
        t_years = self._years_left(index, now)
        if chain is None or row is None or t_years <= 0:
            return None
        leg = row.ce if direction == "BUY_CE" else row.pe
        gamma, theta = leg.gamma, leg.theta
        if gamma is None or theta is None:
            worked = black76_greeks(
                chain.spot or strike,
                strike,
                t_years,
                leg.iv_pct or FALLBACK_IV_PCT,
                call=direction == "BUY_CE",
            )
            if worked is None:
                return None
            gamma, theta = worked.gamma, worked.theta
        return gamma, time_decay(theta, min(minutes, t_years * 365 * MINUTES_PER_DAY))

    def levels_for(
        self,
        index: str,
        strike: float,
        direction: Direction,
        entry: float,
        now: int,
        p: NseParams,
    ) -> Levels:
        """Target and stop for an option bought at `entry`: on expiry day the index's
        points through the option's delta; else sized from the index's ATR, or a
        percentage of it while there is no ATR. With `level_greeks = all` the same index
        points count gamma and decay too. Signals and paper trades opened by hand both use
        this rule."""
        levels = self._delta_levels(index, strike, direction, entry, now, p)
        if p.signal.level_greeks == "delta":
            return levels
        return self._greek_levels(levels, index, strike, direction, entry, now, p)

    def _delta_levels(
        self,
        index: str,
        strike: float,
        direction: Direction,
        entry: float,
        now: int,
        p: NseParams,
    ) -> Levels:
        """The expiry-day, ATR or percentage levels, with delta alone. An option with no
        delta, or one of 0, gets the percentage: the index's points through it are no
        distance, and the levels would sit a tick either side of the entry."""
        pts = p.signal.expiry_points.get(index) if self._resolved[index].is_expiry_day else None
        if pts is None:
            atr = self._atr_levels(index, strike, direction, entry, now, p)
            return atr if atr is not None else self._pct(entry, p)
        delta = self._delta(index, strike, direction, now)
        d = abs(delta or 0.0)
        if d <= 0:
            return self._pct(entry, p)
        target, stop = round_levels(
            direction, entry, entry + d * pts.target, entry - d * pts.stop, OPTION_TICK
        )
        return Levels("points", target, stop, pts.target, pts.stop, delta)

    def _greek_levels(
        self,
        levels: Levels,
        index: str,
        strike: float,
        direction: Direction,
        entry: float,
        now: int,
        p: NseParams,
    ) -> Levels:
        """`levels` with their index points made premium by delta, gamma and the decay of
        `decay_minutes` (spec §20.5); an ATR stop stays between its floor and cap. Unchanged
        when they have no points or delta, or when decay would bring the target nearer than
        the stop (late on expiry day it can take most of the premium)."""
        tp, sp, delta = levels.target_points, levels.stop_points, levels.delta
        sg = p.signal
        greeks = self._gamma_and_decay(index, strike, direction, now, sg.decay_minutes)
        if tp is None or sp is None or delta is None or greeks is None:
            return levels
        gamma, decay = greeks
        rise = premium_move(delta, gamma, tp) - decay
        fall = decay - premium_move(delta, gamma, -sp)
        if levels.basis == "atr":
            fall = clamp_distance(fall, entry, sg.atr_min_stop_pct, sg.atr_max_stop_pct)
        if rise <= 0 or (rise < fall and tp >= sp):
            return levels  # more to lose than to gain, which the points never meant
        target, stop = round_levels(direction, entry, entry + rise, entry - fall, OPTION_TICK)
        return levels._replace(target=target, stop=stop, gamma=gamma, decay=decay)

    def _atr_levels(
        self,
        index: str,
        strike: float,
        direction: Direction,
        entry: float,
        now: int,
        p: NseParams,
    ) -> Levels | None:
        """The stop `atr_stop_mult` ATRs of the index away through the option's delta, held
        between `atr_min_stop_pct` and `atr_max_stop_pct` of the premium; the target
        `reward_risk` times that. None without an ATR or a delta (the caller uses %)."""
        sg = p.signal
        if sg.levels != "atr" or self._spot_candles is None:
            return None
        a = atr_now(self._spot_candles(index), sg.atr_period)
        if a is None:
            return None
        delta = self._delta(index, strike, direction, now)
        d = abs(delta or 0.0)
        if d <= 0:
            return None
        dist = clamp_distance(
            d * sg.atr_stop_mult * a, entry, sg.atr_min_stop_pct, sg.atr_max_stop_pct
        )
        target, stop = round_levels(
            direction, entry, *atr_levels(1, entry, dist, sg.reward_risk), OPTION_TICK
        )
        stop_pts = dist / d
        return Levels("atr", target, stop, sg.reward_risk * stop_pts, stop_pts, delta)

    # -- paper trades opened by hand --------------------------------------

    def manual_contract(
        self, index: str, direction: Direction, strike: float | None, contract: str | None = None
    ) -> ManualContract | None:
        """An option in the chain window to paper-trade by hand; None if there is none.
        `contract` is for a metal's mini and plays no part here."""
        del contract
        r = self._resolved.get(index)
        chain = self._chains.get(index)
        if r is None or chain is None or strike is None or direction not in OPTION_DIRECTIONS:
            return None
        pair = next((pp for pp in r.strikes if pp.strike == strike), None)
        if pair is None or strike not in chain.rows:
            return None
        inst = pair.ce if direction == "BUY_CE" else pair.pe
        return ManualContract(
            index=index,
            direction=direction,
            instrument_key=inst.instrument_key,
            trading_symbol=inst.trading_symbol,
            strike=strike,
            expiry=r.options_expiry.isoformat(),
            lot_size=r.lot_size,
            is_expiry_day=r.is_expiry_day,
            product=index,
        )

    def trade_contract(self, s: Signal) -> ManualContract | None:
        """What a signal's paper trade opens: the signal's own option."""
        return ManualContract(
            index=s.index,
            direction=s.direction,
            instrument_key=s.instrument_key,
            trading_symbol=s.trading_symbol,
            strike=s.strike,
            expiry=s.expiry,
            lot_size=s.lot_size,
            # whether today is the index's expiry day
            is_expiry_day=self._resolved[s.index].is_expiry_day,
            product=s.index,
        )

    def default_levels(self, c: ManualContract, price: float) -> tuple[float, float]:
        """The signal rule's target and stop for `c` bought at `price` now."""
        levels = self.levels_for(
            c.index, c.strike, c.direction, price, self._clock.now_ms(), self._params()
        )
        return levels.target, levels.stop

    def mark_traded(self, signal_id: str, now_ms: int) -> Signal | None:
        """End an active signal as paper-traded; None if it is no longer active."""
        for index, s in list(self.active.items()):
            if s.id == signal_id:
                ended = self._end(s, "traded", now_ms)
                self.active.pop(index, None)
                return ended
        return None

    # -- rules -----------------------------------------------------------------

    def _reversed(self, s: Signal, bias: Bias, p: NseParams) -> bool:
        if abs(bias.bias) < p.bias.neutral_band:
            return True
        want_pos = s.direction == "BUY_CE"
        return (bias.bias > 0) != want_pos

    def within_hours(self, now_ms: int, index: str, p: NseParams) -> bool:
        """From the open to the signal cut-off of a trading day, and only while an intraday
        trade in the index's options could still be opened (spec §28.1)."""
        if not self._enforce_hours:
            return True
        # the moment given, its time and its day: never the clock's own now
        t, day = _ist_time(now_ms), ms_to_ist(now_ms).date()
        r = self._resolved[index]
        last = p.signal.last_signal_time_expiry if r.is_expiry_day else p.signal.last_signal_time
        if not (self._open <= t < last and self._clock.is_trading_day(day)):
            return False
        if self._rules is None:
            return True
        expiry = r.options_expiry.isoformat()
        return now_ms < self._rules.intraday_ends(p, self._clock, expiry, day)

    def _set_up(self, b: BiasComputed, p: NseParams, current: Signal | None) -> None:
        """Trigger mode at a minute close: remember or drop the side the bias favours."""
        index = b.index
        out_of_range = self._out_of_range(b.bias, p.bias.setup_threshold, p)
        if out_of_range is not None:
            self._setup.pop(index, None)
            self._agree_since.pop(index, None)
            reason: NoFireReason = "no_setup" if out_of_range == "below_threshold" else out_of_range
        else:
            previous = self._setup.get(index)
            if previous is not None and (previous.bias.bias > 0) != (b.bias.bias > 0):
                self._agree_since.pop(index, None)  # the side changed: the flow must agree anew
            self._setup[index] = b
            reason = "active_exists" if current is not None else "flow_not_confirmed"
        self.gates[index] = Gate(index, b.minute_ts, False, reason)

    def _gate(
        self, index: str, bias: Bias, p: NseParams, now: int, current: Signal | None
    ) -> NoFireReason | None:
        """The minute-close rule's first reason not to fire, if any."""
        out_of_range = self._out_of_range(bias, p.bias.entry_threshold, p)
        if out_of_range is not None:
            return out_of_range
        if current is not None:
            return "active_exists"
        return self._common_gate(index, bias, p, now)

    def _out_of_range(self, bias: Bias, threshold: float, p: NseParams) -> NoFireReason | None:
        """Why |bias| is outside the range this engine fires in: from `threshold` up to the
        entry ceiling, or, for the engine that keeps the readings above the ceiling, only
        those."""
        size = abs(bias.bias)
        if self.above_ceiling:
            return None if size > p.bias.entry_ceiling else "below_threshold"
        if size < threshold:
            return "below_threshold"
        return "above_ceiling" if size > p.bias.entry_ceiling else None

    def _common_gate(self, index: str, bias: Bias, p: NseParams, now: int) -> NoFireReason | None:
        """The gates both entry rules share: re-arm, signal hours, an option not yet expired, a
        live feed, time decay."""
        direction: Direction = "BUY_CE" if bias.bias > 0 else "BUY_PE"
        if self._rearm_block.get(index) == direction and p.bias.rearm_hysteresis > 0:
            return "rearm"
        if not self.within_hours(now, index, p):
            return "outside_hours"
        # a session left running overnight has the day before's contracts, at their last price
        if ms_to_ist(now).date() > self._resolved[index].options_expiry:
            return "expired"
        if not self._feed_live():
            return "feed_down"
        if self._decays_fast(index, direction, p, now):
            return "decay_fast"
        return None

    def _decays_fast(self, index: str, direction: Direction, p: NseParams, now: int) -> bool:
        """Whether the ATM option would lose more than `max_decay_pct` of its price to time in
        `decay_minutes` (spec §20.5). False with the limit off or no price to judge by."""
        limit = p.signal.max_decay_pct
        chain = self._chains[index]
        row = chain.rows.get(chain.atm)
        if limit == 0 or row is None:
            return False
        ltp = (row.ce if direction == "BUY_CE" else row.pe).ltp
        greeks = self._gamma_and_decay(index, row.strike, direction, now, p.signal.decay_minutes)
        if not ltp or greeks is None:
            return False
        return 100 * greeks[1] / ltp > limit

    def _quote_gate(self, setup: BiasComputed, p: NseParams) -> NoFireReason | None:
        """A trigger signal buys at the ask, so it needs a two-sided, tight quote."""
        chain = self._chains[setup.index]
        row = chain.rows.get(chain.atm)
        if row is None:
            return "no_price"
        leg = row.ce if setup.bias.bias > 0 else row.pe
        spread = leg.spread_pct
        return "spread_wide" if spread is None or spread > p.signal.max_spread_pct else None

    def _fire(
        self,
        index: str,
        b: BiasComputed,
        p: NseParams,
        now: int,
        *,
        at_ask: bool = False,
        flow_score: float | None = None,
    ) -> Signal | None:
        """Fire on the ATM option of the side `b` favours: at its last price, or at the ask
        for a trigger signal. Stores and publishes it; None while the ATM option has no price."""
        r = self._resolved[index]
        chain = self._chains[index]
        row = chain.rows.get(chain.atm)
        if row is None:
            return None
        direction: Direction = "BUY_CE" if b.bias.bias > 0 else "BUY_PE"
        leg: LegState = row.ce if direction == "BUY_CE" else row.pe
        pair = next((pp for pp in r.strikes if pp.strike == row.strike), None)
        if leg.ltp is None or pair is None:
            return None
        inst = pair.ce if direction == "BUY_CE" else pair.pe
        # a trigger signal with no ask quoted falls back to the last price
        entry = leg.ask if at_ask and leg.ask is not None else leg.ltp

        levels = self.levels_for(index, row.strike, direction, entry, now, p)
        s = Signal(
            id=uuid.uuid4().hex[:12],
            index=index,
            minute_ts=b.minute_ts,
            ts_fired=now,
            direction=direction,
            instrument_key=inst.instrument_key,
            trading_symbol=inst.trading_symbol,
            strike=row.strike,
            expiry=r.options_expiry.isoformat(),
            lot_size=r.lot_size,
            entry_price=entry,
            target_price=levels.target,
            stop_price=levels.stop,
            target_basis=levels.basis,
            target_points=levels.target_points,
            stop_points=levels.stop_points,
            delta_used=levels.delta,
            bias=b.bias.bias,
            strength=b.bias.strength,
            breakdown_json=breakdown_json(b.bias),
            expires_at=now + p.signal.signal_ttl_seconds * 1000,
            status="active",
            status_ts=now,
            entry_ask=leg.ask,
            spread_pct=leg.spread_pct,
            entry_mode="trigger" if at_ask else "minute_close",
            shadow=self.shadow or self.above_ceiling,
            flow_score=flow_score,
            config_version=self._config_version() if self._config_version else None,
            gamma_used=levels.gamma,
            decay_used=levels.decay,
            above_ceiling=self.above_ceiling,
        )
        self.active[index] = s
        self.store.upsert(s)
        log.info(
            "%ssignal %s %s %s @ %.2f target %.2f stop %.2f",
            "shadow " if s.shadow else "",
            s.id,
            index,
            direction,
            entry,
            levels.target,
            levels.stop,
        )
        if self._on_signal:
            self._on_signal(s)
        return s

    @staticmethod
    def _pct(entry: float, p: NseParams) -> Levels:
        """Levels as a percentage of the premium. `stop_pct` is negative (below entry),
        hence the same `1 +` for both."""
        # an option is always bought, so the long rounding applies to a call and a put
        target, stop = round_levels(
            "BUY_CE",
            entry,
            entry * (1 + p.signal.target_pct / 100),
            entry * (1 + p.signal.stop_pct / 100),
            OPTION_TICK,
        )
        return Levels("pct", target, stop)

    def _expire_lapsed(self, now: int) -> None:
        for index, s in list(self.active.items()):
            if now >= s.expires_at:
                self._end(s, "lapsed", now)
                self.active.pop(index, None)

    def _end(self, s: Signal, status: Status, now: int) -> Signal:
        """End `s` with `status`, store and publish it. With `rearm_hysteresis` set, the
        same side may not fire again until |bias| falls that far below the threshold."""
        ended = replace(s, status=status, status_ts=now)
        if self.active.get(s.index) is s:
            self.active.pop(s.index, None)
        self._rearm_block[s.index] = s.direction
        self.store.upsert(ended)
        if self._on_signal:
            self._on_signal(ended)
        return ended


def _ist_time(ms: int) -> time:
    return ms_to_ist(ms).time()
