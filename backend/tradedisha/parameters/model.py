"""Everything that shapes a recommendation, validated. Spec §3.2.

Units: percentages are percent (30 means 30 %), times are IST "HH:MM", durations are
minutes unless the name says seconds, and prices are rupees.
"""

from __future__ import annotations

from datetime import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _time(v: object) -> object:
    """ "15:00" as typed, or "15:00:00" as stored; anything else is left to the validator."""
    if isinstance(v, str):
        try:
            return time.fromisoformat(v.strip())
        except ValueError:
            return v
    return v


class Weights(BaseModel):
    """Each group's share of the index bias (spec §8.4); `macro` is carved out first."""

    model_config = ConfigDict(extra="forbid")
    trend: float = Field(
        0.40,
        ge=0,
        le=1,
        description=(
            "Share of the bias carried by the price-trend group. The three shares must sum to 1."
        ),
    )
    oi: float = Field(
        0.35, ge=0, le=1, description="Share of the bias carried by the open-interest group."
    )
    premium: float = Field(
        0.25, ge=0, le=1, description="Share of the bias carried by the premium-behaviour group."
    )
    expiry_oi_weight_factor: float = Field(
        0.5,
        ge=0,
        le=1,
        description=(
            "On expiry day the OI share is multiplied by this; the rest goes to the other groups."
        ),
    )
    macro: float = Field(
        0.10,
        ge=0,
        le=0.5,
        description=(
            "Share of the bias carried by the macro group (USD/INR, crude, gold). "
            "Trend, OI and premium keep their proportions within the rest. When no macro "
            "price is live (for example the currency market after 17:00) its share goes back "
            "to the other groups."
        ),
    )

    @model_validator(mode="after")
    def _sum_to_one(self) -> Weights:
        total = self.trend + self.oi + self.premium
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"trend + oi + premium must equal 1.0, got {total:.4f}")
        return self


class Bias(BaseModel):
    """The |bias| levels at which the index reads Neutral, sets up and fires (spec §8.4, §9.6)."""

    model_config = ConfigDict(extra="forbid")
    entry_threshold: float = Field(
        0.50,
        gt=0,
        le=1,
        description="|bias| at which a signal fires at a minute close (entry mode minute_close).",
    )
    setup_threshold: float = Field(
        0.35,
        gt=0,
        le=1,
        description=(
            "|bias| that sets a direction up, waiting for order flow (entry mode trigger). "
            "Above the neutral band, no higher than the entry threshold."
        ),
    )
    neutral_band: float = Field(
        0.20,
        ge=0,
        lt=1,
        description="|bias| below this is labelled Neutral, and an active signal is reversed.",
    )
    rearm_hysteresis: float = Field(
        0.0,
        ge=0,
        lt=1,
        description=(
            "0 = off. Above 0, |bias| must dip below threshold minus this before the same "
            "direction can fire again."
        ),
    )

    @model_validator(mode="after")
    def _band_below_threshold(self) -> Bias:
        """Keeps the levels ordered: neutral_band < setup_threshold <= entry_threshold."""
        if self.neutral_band >= self.entry_threshold:
            raise ValueError("neutral_band must be below entry_threshold")
        if not self.neutral_band < self.setup_threshold <= self.entry_threshold:
            raise ValueError(
                "setup_threshold must be above neutral_band and no higher than entry_threshold"
            )
        return self


class Trend(BaseModel):
    """The price-trend group's votes on spot and futures candles (spec §8.1)."""

    model_config = ConfigDict(extra="forbid")
    ema_fast: int = Field(
        9,
        ge=2,
        le=200,
        description="Minutes in the fast EMA of spot closes. Must be smaller than the slow EMA.",
    )
    ema_slow: int = Field(21, ge=3, le=400, description="Minutes in the slow EMA of spot closes.")
    ema_k: float = Field(
        8.0,
        gt=0,
        description=(
            "Steepness of the EMA-separation score (tanh of this times the separation in % "
            "of the slow EMA)."
        ),
    )
    vwap_full_pct: float = Field(
        0.3, gt=0, description="Distance of futures from VWAP, in %, that counts as full strength."
    )
    supertrend_period: int = Field(
        10, ge=2, le=100, description="ATR period of the supertrend line, in minutes."
    )
    supertrend_mult: float = Field(
        3.0, gt=0, description="ATR multiple the supertrend line trails the price by."
    )
    supertrend_ramp_bars: int = Field(
        3, ge=1, description="Bars after a supertrend flip until its vote is at full strength."
    )

    @model_validator(mode="after")
    def _fast_below_slow(self) -> Trend:
        if self.ema_fast >= self.ema_slow:
            raise ValueError("ema_fast must be smaller than ema_slow")
        return self


class OI(BaseModel):
    """The open-interest group's votes on the index option chain (spec §8.2)."""

    model_config = ConfigDict(extra="forbid")
    pcr_strike_range: int = Field(
        5, ge=0, le=20, description="Strikes each side of ATM used for the put-call ratio."
    )
    pcr_centre: float = Field(1.0, gt=0, description="Put-call ratio considered neutral.")
    pcr_full_dev: float = Field(
        0.5,
        gt=0,
        description="Distance of the put-call ratio from the centre that counts as full strength.",
    )
    oi_change_strike_range: int = Field(
        2, ge=0, le=20, description="Strikes each side of ATM used for the OI build-up vote."
    )
    maxpain_drift_minutes: int = Field(
        15, ge=1, le=60, description="Minutes over which the max-pain drift is measured."
    )
    maxpain_full_steps: float = Field(
        2.0, gt=0, description="Max-pain drift, in strike steps, that counts as full strength."
    )


class Premium(BaseModel):
    """The premium-behaviour group's votes on the ATM legs' minute history (spec §8.3)."""

    model_config = ConfigDict(extra="forbid")
    premium_roc_minutes: int = Field(
        5,
        ge=1,
        le=60,
        description="Minutes over which the ATM call and put rate of change is compared.",
    )
    premium_roc_full_spread: float = Field(
        20.0,
        gt=0,
        description=(
            "Call minus put rate-of-change spread, in percentage points, for full strength."
        ),
    )
    iv_change_minutes: int = Field(
        15, ge=1, le=60, description="Minutes over which the change in ATM IV is measured."
    )
    iv_full_change: float = Field(
        2.0, gt=0, description="Rise in IV, in percentage points, that counts as full strength."
    )
    confirmation_minutes: int = Field(
        5, ge=1, le=60, description="Minutes of spot move that the premiums are asked to confirm."
    )
    divergence_score: float = Field(
        -0.5,
        ge=-1,
        le=0,
        description="Vote, against the move, when premiums disagree with the spot move (-1 to 0).",
    )


class Flow(BaseModel):
    """Order-flow score and the trigger that reads it. Spec §8.5, §9.6."""

    model_config = ConfigDict(extra="forbid")
    window_seconds: float = Field(
        15.0,
        gt=0,
        le=300,
        description="Seconds over which book imbalance and signed trades are smoothed.",
    )
    trigger_score: float = Field(
        0.25,
        gt=0,
        le=1,
        description="Order-flow score, in the setup's direction, needed to fire a trigger signal.",
    )
    hold_seconds: float = Field(
        5.0,
        ge=0,
        le=120,
        description="Seconds the order-flow score must stay there before the signal fires.",
    )
    w_fut_book: float = Field(
        0.4,
        ge=0,
        le=1,
        description=(
            "Share of the flow score from the futures order book. The three shares must sum to 1."
        ),
    )
    w_fut_trades: float = Field(
        0.3, ge=0, le=1, description="Share of the flow score from signed futures trades."
    )
    w_options: float = Field(
        0.3,
        ge=0,
        le=1,
        description="Share of the flow score from ATM call flow minus ATM put flow.",
    )

    @model_validator(mode="after")
    def _sum_to_one(self) -> Flow:
        total = self.w_fut_book + self.w_fut_trades + self.w_options
        if abs(total - 1.0) > 1e-6:
            raise ValueError(
                f"w_fut_book + w_fut_trades + w_options must equal 1.0, got {total:.4f}"
            )
        return self


class ExpiryPoints(BaseModel):
    """One index's expiry-day target and stop, in index points (spec §9.3)."""

    model_config = ConfigDict(extra="forbid")
    target: float = Field(
        gt=0,
        description=(
            "Expiry day: index points in the signal's favour at which the target sits "
            "(converted with delta)."
        ),
    )
    stop: float = Field(
        gt=0,
        description=(
            "Expiry day: index points against the signal at which the stop sits (converted "
            "with delta)."
        ),
    )


class Signal(BaseModel):
    """When an index signal may fire, how long it waits, and its target and stop (spec §9).

    Expiry day uses `expiry_points` in place of the percentage or ATR levels (spec §9.3).
    """

    model_config = ConfigDict(extra="forbid")
    signal_ttl_seconds: int = Field(
        300, ge=30, le=3600, description="Seconds an untraded signal stays active before it lapses."
    )
    target_pct: float = Field(
        30.0, gt=0, description="Target, as % above the entry price (not used on expiry day)."
    )
    stop_pct: float = Field(
        -15.0,
        lt=0,
        gt=-100,
        description="Stop, as % below the entry price, written negative (not used on expiry day).",
    )
    levels: Literal["pct", "atr"] = Field(
        "atr",
        description=(
            "How target and stop are set: atr sizes the stop from the recent 1-minute "
            "ATR of the index and the target from the stop (reward_risk); pct uses "
            "target_pct and stop_pct. atr falls back to pct until the ATR is known."
        ),
    )
    atr_period: int = Field(
        14, ge=5, le=60, description="1-minute candles the ATR is averaged over (Wilder)."
    )
    atr_stop_mult: float = Field(
        3.0,
        ge=0.5,
        le=20,
        description="The stop's distance, in ATRs of the index (through the option's delta).",
    )
    reward_risk: float = Field(
        1.5,
        ge=0.5,
        le=5,
        description="The target's distance as a multiple of the stop's (ATR levels).",
    )
    atr_min_stop_pct: float = Field(
        8.0,
        gt=0,
        le=50,
        description="The ATR stop is never nearer than this, as % of the premium.",
    )
    atr_max_stop_pct: float = Field(
        25.0,
        gt=0,
        le=50,
        description="The ATR stop is never further than this, as % of the premium.",
    )
    expiry_points: dict[str, ExpiryPoints] = Field(
        description="Expiry-day target and stop per index, in index points.",
        default_factory=lambda: {
            "NIFTY": ExpiryPoints(target=40, stop=20),
        },
    )
    outcome_horizon_minutes: int = Field(
        30, ge=1, le=375, description="Minutes each signal's option is followed to score it."
    )
    entry_mode: Literal["minute_close", "trigger"] = Field(
        "minute_close",
        description=(
            "The live entry rule: minute_close fires at a minute close on the entry "
            "threshold; trigger sets up, then waits for order flow. The other rule runs in "
            "shadow."
        ),
    )
    max_spread_pct: float = Field(
        1.0,
        gt=0,
        le=100,
        description=(
            "Trigger mode: widest bid-ask spread, as % of the mid price, at which a signal "
            "may fire."
        ),
    )
    last_signal_time: time = Field(
        time(15, 0), description="No signal fires at or after this time (IST, HH:MM)."
    )
    last_signal_time_expiry: time = Field(
        time(13, 0), description="The same cut-off on expiry day (IST, HH:MM)."
    )

    @field_validator("last_signal_time", "last_signal_time_expiry", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return _time(v)

    @model_validator(mode="after")
    def _atr_bounds(self) -> Signal:
        if self.atr_min_stop_pct > self.atr_max_stop_pct:
            raise ValueError("signal atr_min_stop_pct must not exceed atr_max_stop_pct")
        return self


# Taken out of the bias (E50): the dollar-index proxy, its strength and its switches. A
# version saved with them still loads; they are dropped.
RETIRED_MACRO = ("dollar_full_pct",)
RETIRED_FACTORS = ("dollar_index",)


def _drop(data: object, names: tuple[str, ...]) -> object:
    """A stored version's section without the retired `names`, so it still loads."""
    if isinstance(data, dict) and any(n in data for n in names):
        return {k: v for k, v in data.items() if k not in names}
    return data


class Macro(BaseModel):
    """Macro evidence (spec §8.6): each instrument's move over a window of 1-minute closes."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        return _drop(data, RETIRED_MACRO)

    window_minutes: int = Field(
        30, ge=1, le=240, description="Minutes over which each macro instrument's move is measured."
    )
    max_age_seconds: int = Field(
        180,
        ge=30,
        le=1800,
        description=(
            "A macro price older than this is not live (its market is shut or silent) and "
            "carries no weight."
        ),
    )
    usdinr_full_pct: float = Field(
        0.10,
        gt=0,
        le=10,
        description="USD/INR move (%) over the window that counts as full strength.",
    )
    crude_full_pct: float = Field(
        0.80,
        gt=0,
        le=20,
        description="Crude oil move (%) over the window that counts as full strength.",
    )
    gold_full_pct: float = Field(
        0.40, gt=0, le=10, description="Gold move (%) over the window that counts as full strength."
    )
    gift_full_pct: float = Field(
        0.50,
        gt=0,
        le=10,
        description=(
            "NIFTY only: GIFT Nifty's overnight move (%), from its price at the previous NSE "
            "close to its last before 09:15, that counts as full strength."
        ),
    )
    gift_fade_minutes: int = Field(
        30,
        ge=1,
        le=375,
        description=(
            "Minutes after the open over which the GIFT Nifty gap vote fades to nothing; "
            "after that it is shown, not scored."
        ),
    )
    gift_direction: Literal["follow", "fade"] = Field(
        "follow",
        description=(
            "follow: a gap up is bullish (the gap carries on); fade: a gap up is bearish "
            "(the gap fills)."
        ),
    )
    us_window_minutes: int = Field(
        15,
        ge=1,
        le=240,
        description=(
            "Bullion only: minutes over which the US ETFs' moves (GLD, SLV, UUP, TIP, GDX, SIL) "
            "and spot gold and silver's (XAUUSD, XAGUSD) are measured. The ETFs trade in US "
            "hours, about 19:00 to 01:30 IST, so their votes rest outside them."
        ),
    )
    us_metal_full_pct: float = Field(
        0.30,
        gt=0,
        le=10,
        description=(
            "Bullion only: the metal's US ETF move (%) over the window (GLD for gold, SLV for "
            "silver) that counts as full strength. A rising ETF is bullish."
        ),
    )
    us_dollar_full_pct: float = Field(
        0.10,
        gt=0,
        le=10,
        description=(
            "Bullion only: the US dollar ETF (UUP) move (%) over the window that counts as "
            "full strength. A rising dollar is bearish for the metals."
        ),
    )
    us_real_yield_full_pct: float = Field(
        0.20,
        gt=0,
        le=10,
        description=(
            "Bullion only: the inflation-protected Treasury ETF (TIP) move (%) over the window "
            "that counts as full strength. TIP rising means real yields falling: bullish."
        ),
    )
    us_miners_full_pct: float = Field(
        0.60,
        gt=0,
        le=20,
        description=(
            "Bullion only: the miners' ETF move (%) over the window (GDX for gold, SIL for "
            "silver) that counts as full strength. Miners rising is bullish."
        ),
    )
    world_metal_full_pct: float = Field(
        0.25,
        gt=0,
        le=10,
        description=(
            "Bullion only: spot gold or silver's move (%) over the US window (XAUUSD for "
            "gold, XAGUSD for silver, from cTrader) that counts as full strength. A rising "
            "spot price is bullish."
        ),
    )


class Chain(BaseModel):
    """The index option chain's strike window and when it re-centres (spec §5.3)."""

    model_config = ConfigDict(extra="forbid")
    strike_window: int = Field(
        10, ge=1, le=40, description="Strikes each side of ATM kept in the option chain."
    )
    recenter_strikes: int = Field(
        2,
        ge=1,
        le=10,
        description="Strikes spot must move from the chain's centre before the chain re-centres.",
    )


class Paper(BaseModel):
    """Index paper trades: lots, costs and the square-off time (spec §10)."""

    model_config = ConfigDict(extra="forbid")
    square_off_time: time = Field(
        time(15, 15), description="Open paper trades are closed at this time (IST, HH:MM)."
    )
    cost_per_trade: float = Field(60.0, ge=0, description="Rupees charged per round trip, per lot.")
    lots: int = Field(1, ge=1, le=100, description="Lots bought per paper trade.")

    @field_validator("square_off_time", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return _time(v)


class Hints(BaseModel):
    """When an open paper trade is hinted Book profit, Cut loss or Hold (enhancement 64,
    spec §10.6). Advice only: no trade is closed or changed. Index and bullion alike."""

    model_config = ConfigDict(extra="forbid")
    target_share: float = Field(
        0.8,
        gt=0,
        le=1,
        description=(
            "Book profit once the price has gone this share of the way from entry to target."
        ),
    )
    stop_share: float = Field(
        0.6,
        gt=0,
        le=1,
        description="Cut loss once the price has gone this share of the way from entry to stop.",
    )
    giveback_share: float = Field(
        0.5,
        gt=0,
        le=1,
        description=(
            "Book profit once the trade has given back this share of its best move since "
            "entry (still in profit)."
        ),
    )
    giveback_min_share: float = Field(
        0.4,
        gt=0,
        le=1,
        description=(
            "A give-back counts only after the best move reached this share of the way to "
            "target, so a small wobble near entry is not a reason to book."
        ),
    )
    square_off_minutes: int = Field(
        10,
        ge=0,
        le=120,
        description=(
            "Within this many minutes of the square-off: book a trade in profit, and cut one "
            "in loss that the bias no longer backs."
        ),
    )


class Bank(BaseModel):
    """The paper bank that funds paper trades (Milestone E17). Spec §10.5."""

    model_config = ConfigDict(extra="forbid")
    opening_balance: float = Field(
        2_500_000.0,
        gt=0,
        le=10_000_000_000,
        description=(
            "Rupees put into the paper bank. A paper trade opens only if the bank can block "
            "its money (an option's premium, a future's margin, plus cost). Raising this "
            "deposits the difference, lowering it withdraws it; P&L made so far is kept."
        ),
    )


class Bullion(BaseModel):
    """MCX GOLD and SILVER near-month futures, long or short. Spec §9a.

    Evidence: trend, the future's open-interest build-up, order flow, and other markets
    (the rupee, the other metal, US prices), each with a share of the bias.
    """

    model_config = ConfigDict(extra="forbid")
    signals: Literal["on", "off"] = Field(
        "on", description="Bullion signals on or off. Off keeps the tab display only."
    )
    entry_threshold: float = Field(
        0.60,
        gt=0,
        le=1,
        description=(
            "|bias| at which a bullion signal fires. Bullion has no option chain, so its "
            "bias rests mostly on trend and moves further than the index bias."
        ),
    )
    neutral_band: float = Field(
        0.20,
        ge=0,
        lt=1,
        description="Bullion |bias| below this is Neutral, and an active bullion signal reverses.",
    )
    rearm_hysteresis: float = Field(
        0.0,
        ge=0,
        lt=1,
        description=(
            "0 = off. Above 0, bullion |bias| must dip below the threshold minus this before "
            "the same direction can fire again."
        ),
    )
    signal_ttl_seconds: int = Field(
        300, ge=30, le=3600, description="Seconds an untraded bullion signal stays active."
    )
    eval_offset_seconds: int = Field(
        20,
        ge=0,
        le=50,
        description=(
            "Seconds after each minute close at which bullion bias and signals are worked "
            "out, so they never run at the same instant as the index engines."
        ),
    )
    first_signal_time: time = Field(
        time(9, 15), description="No bullion signal fires before this time (IST, HH:MM)."
    )
    last_signal_time: time = Field(
        time(22, 45), description="No bullion signal fires at or after this time (IST, HH:MM)."
    )
    square_off_time: time = Field(
        time(23, 0), description="Open bullion paper trades are closed at this time (IST, HH:MM)."
    )
    target_pct: float = Field(
        0.40,
        gt=0,
        le=10,
        description="Target, as % of the future's price in the signal's favour.",
    )
    stop_pct: float = Field(
        0.20,
        gt=0,
        le=10,
        description="Stop, as % of the future's price against the signal.",
    )
    levels: Literal["pct", "atr"] = Field(
        "atr",
        description=(
            "How target and stop are set: atr sizes the stop from the recent 1-minute "
            "ATR of the future and the target from the stop (reward_risk); pct uses "
            "target_pct and stop_pct. atr falls back to pct until the ATR is known."
        ),
    )
    atr_period: int = Field(
        14, ge=5, le=60, description="1-minute candles the ATR is averaged over (Wilder)."
    )
    atr_stop_mult: float = Field(
        10.0,
        ge=0.5,
        le=20,
        description="The stop's distance, in ATRs of the future.",
    )
    reward_risk: float = Field(
        2.0,
        ge=0.5,
        le=5,
        description="The target's distance as a multiple of the stop's (ATR levels).",
    )
    atr_min_stop_pct: float = Field(
        0.4,
        gt=0,
        le=50,
        description="The ATR stop is never nearer than this, as % of the future's price.",
    )
    atr_max_stop_pct: float = Field(
        1.2,
        gt=0,
        le=50,
        description="The ATR stop is never further than this, as % of the future's price.",
    )
    gold_lots: int = Field(1, ge=1, le=100, description="Default lots of a GOLD paper trade.")
    goldm_lots: int = Field(1, ge=1, le=100, description="Default lots of a GOLDM paper trade.")
    silver_lots: int = Field(1, ge=1, le=100, description="Default lots of a SILVER paper trade.")
    silverm_lots: int = Field(1, ge=1, le=100, description="Default lots of a SILVERM paper trade.")
    event_pause_before_minutes: int = Field(
        15,
        ge=0,
        le=120,
        description=(
            "Minutes before each US data release in config/us-events.txt (CPI, payrolls, "
            "Fed) from which no bullion signal fires. 0 with the after value 0 = no pause."
        ),
    )
    event_pause_after_minutes: int = Field(
        15,
        ge=0,
        le=120,
        description="Minutes after each US data release for which bullion signals stay paused.",
    )
    event_end_waiting: Literal["on", "off"] = Field(
        "off",
        description=(
            "On: a bullion signal still waiting when a US-release pause starts is ended "
            "(lapsed), so it is not traded into the release."
        ),
    )
    event_block_trades: Literal["on", "off"] = Field(
        "off",
        description=(
            "On: opening a bullion paper trade by hand is refused during a US-release pause. "
            "Open trades are never touched."
        ),
    )
    macro_weight: float = Field(
        0.10,
        ge=0,
        le=0.5,
        description=(
            "Share of the bullion bias carried by other markets: USD/INR, the other metal's "
            "trend and, in US hours, the US ETFs. Trend "
            "has what the OI, flow and macro shares leave; a share with no live reading goes "
            "to the other groups."
        ),
    )
    oi_weight: float = Field(
        0.15,
        ge=0,
        le=0.5,
        description=(
            "Share of the bullion bias carried by the future's open-interest build-up. Goes "
            "to the other groups while it warms up."
        ),
    )
    flow_weight: float = Field(
        0.15,
        ge=0,
        le=0.5,
        description=(
            "Share of the bullion bias carried by order flow: net traded volume and the "
            "order book's lean. Goes to the other groups while it warms up."
        ),
    )
    oi_window_minutes: int = Field(
        15,
        ge=2,
        le=120,
        description="Minutes over which the future's price and open-interest changes are read.",
    )
    oi_full_pct: float = Field(
        0.50,
        gt=0,
        le=10,
        description="Open-interest change (%) over the window that counts as full strength.",
    )
    oi_price_flat_pct: float = Field(
        0.02,
        ge=0,
        le=2,
        description="A price move (%) over the window smaller than this is flat: no build-up.",
    )
    oi_unwind_factor: float = Field(
        0.5,
        ge=0,
        le=1,
        description=(
            "Falling open interest (short covering, long unwinding) is weaker evidence than "
            "new positions; its score is scaled by this."
        ),
    )
    flow_window_minutes: int = Field(
        15,
        ge=1,
        le=120,
        description=(
            "Minutes of signed traded volume (buys at the ask less sells at the bid) behind "
            "the net-volume vote."
        ),
    )
    flow_trades_full: float = Field(
        0.50,
        gt=0,
        le=1,
        description="Net volume as a share of all traded volume that counts as full strength.",
    )
    flow_book_minutes: int = Field(
        30,
        ge=5,
        le=240,
        description=(
            "Minutes over which the order book's usual lean is averaged; the book vote reads "
            "the lean now against that average."
        ),
    )
    restore_max_gap_minutes: int = Field(
        5,
        ge=1,
        le=60,
        description=(
            "After a restart, the day's recorded ticks rebuild the OI and order-flow readings "
            "only if they run up to the restart: the last no more than this many minutes "
            "before it, and only since the last silence longer than this. Read at start."
        ),
    )
    options_weight: float = Field(
        0.15,
        ge=0,
        le=0.5,
        description=(
            "Share of the bullion bias carried by the metal's MCX options: the put/call "
            "ratio's change, the OI walls and the call/put IV skew (E53). GOLDM and SILVERM "
            "read their metal's options. Goes to the other groups while it warms up."
        ),
    )
    option_roll_days: int = Field(
        2,
        ge=0,
        le=10,
        description=(
            "The options read are the nearest series expiring more than this many days "
            "ahead; inside that they roll to the next series. Expiry week is when OI is "
            "closed out, not opened."
        ),
    )
    option_strike_window: int = Field(
        10,
        ge=3,
        le=20,
        description=(
            "Strikes read either side of the at-the-money strike, on the future the "
            "options are written on. Wider sees walls further out, at more subscriptions."
        ),
    )
    option_recenter_strikes: int = Field(
        3,
        ge=1,
        le=10,
        description=(
            "How many strikes the price must move from the window's centre before the "
            "options window is re-centred on it."
        ),
    )
    option_pcr_strikes: int = Field(
        5,
        ge=1,
        le=10,
        description=(
            "Strikes either side of at-the-money summed into the options' put/call ratio."
        ),
    )
    option_window_minutes: int = Field(
        30,
        ge=5,
        le=120,
        description=(
            "The options votes compare now with this many minutes ago: the PCR's change, "
            "the walls' move and the IV skew's change. Also the panel's OI change."
        ),
    )
    option_pcr_full_change: float = Field(
        0.15,
        ge=0.01,
        le=2,
        description=(
            "A change in the options' put/call ratio over the window that scores a full vote."
        ),
    )
    option_wall_full_strikes: int = Field(
        2,
        ge=1,
        le=10,
        description=(
            "Strikes the put and call walls together must move, on average, over the "
            "window for a full vote."
        ),
    )
    option_skew_full_pts: float = Field(
        1.5,
        ge=0.1,
        le=10,
        description=(
            "A change in at-the-money call IV minus put IV, in IV points, over the window "
            "that scores a full vote."
        ),
    )
    flow_book_full: float = Field(
        0.20,
        gt=0,
        le=2,
        description="Book lean above its average (on a -1..+1 scale) that counts as full strength.",
    )
    cost_fixed_per_lot: float = Field(
        60.0, ge=0, description="Rupees per round trip per lot: brokerage and fixed fees."
    )
    cost_pct_of_value: float = Field(
        0.012,
        ge=0,
        le=1,
        description=(
            "Charges that scale with value (CTT, exchange, stamp duty, GST), as % of the "
            "round-trip turnover. A GOLD lot is worth over a crore, so a flat fee alone "
            "understates them."
        ),
    )
    gold_margin_pct: float = Field(
        10.0,
        gt=0,
        le=100,
        description=(
            "Margin a GOLD paper trade blocks in the paper bank, as % of the contract's "
            "value (price x quantity). The round-trip cost is blocked on top."
        ),
    )
    silver_margin_pct: float = Field(
        12.0,
        gt=0,
        le=100,
        description=(
            "Margin a SILVER paper trade blocks in the paper bank, as % of the contract's "
            "value (price x quantity). The round-trip cost is blocked on top."
        ),
    )

    def margin_pct(self, name: str) -> float:
        """A contract's margin rate: its metal's, so GOLDM blocks at GOLD's rate."""
        return self.silver_margin_pct if name.startswith("SILVER") else self.gold_margin_pct

    def lots_for(self, contract: str) -> int:
        """Default lots for a contract (GOLD, GOLDM, SILVER, SILVERM)."""
        return {
            "GOLD": self.gold_lots,
            "GOLDM": self.goldm_lots,
            "SILVER": self.silver_lots,
            "SILVERM": self.silverm_lots,
        }.get(contract, 1)

    @model_validator(mode="before")
    @classmethod
    def _legacy_lots(cls, data: object) -> object:
        """A version saved before E28 has one `lots` for every bullion trade: it becomes
        each contract's default, so that version still loads."""
        if isinstance(data, dict) and "lots" in data:
            data = dict(data)
            lots = data.pop("lots")
            for name in ("gold_lots", "goldm_lots", "silver_lots", "silverm_lots"):
                data.setdefault(name, lots)
        if isinstance(data, dict) and ("gold_contract" in data or "silver_contract" in data):
            # E28 picked the contract a metal's signal traded; since E29 each contract has
            # its own signals, so the choice is gone and a version that made it still loads
            data = {k: v for k, v in data.items() if k not in ("gold_contract", "silver_contract")}
        return data

    @field_validator("first_signal_time", "last_signal_time", "square_off_time", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return _time(v)

    @model_validator(mode="after")
    def _consistent(self) -> Bullion:
        """Cross-field rules: band below threshold, signal times in order, trend keeps a share
        of the weights, and the PCR's strikes fit inside the options window."""
        if self.neutral_band >= self.entry_threshold:
            raise ValueError("bullion neutral_band must be below entry_threshold")
        if not self.first_signal_time < self.last_signal_time <= self.square_off_time:
            raise ValueError("bullion times must run first signal < last signal <= square-off")
        if self.oi_weight + self.flow_weight + self.macro_weight + self.options_weight >= 1:
            raise ValueError("bullion oi, flow, macro and options weights must leave trend a share")
        if self.atr_min_stop_pct > self.atr_max_stop_pct:
            raise ValueError("bullion atr_min_stop_pct must not exceed atr_max_stop_pct")
        if self.option_recenter_strikes + self.option_pcr_strikes > self.option_strike_window:
            raise ValueError(
                "bullion option_recenter_strikes plus option_pcr_strikes must not exceed "
                "option_strike_window: the PCR's strikes must stay inside the window"
            )
        return self


class News(BaseModel):
    """The Headlines panel (spec §6.7). Display only: nothing here shapes a signal."""

    model_config = ConfigDict(extra="forbid")
    poll_seconds: int = Field(
        180,
        ge=30,
        le=3600,
        description=(
            "Seconds between asks to Upstox for headlines while logged in. Unlike the signal "
            "parameters, a change applies as soon as it is saved."
        ),
    )


# -- factor switches (Milestone E16) ---------------------------------------------------

OnOff = Literal["on", "off"]


def _switch(label: str) -> OnOff:
    return Field("on", description=f"{label}: off leaves it out of the bias.")


class IndexFactors(BaseModel):
    """Each factor of an index's bias, on or off. Changed only by a switch in Config."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        return _drop(data, RETIRED_FACTORS)

    ema_cross: OnOff = _switch("EMA crossover (trend)")
    vwap_position: OnOff = _switch("Futures vs VWAP (trend)")
    supertrend: OnOff = _switch("Supertrend (trend)")
    pcr: OnOff = _switch("Put-call ratio (open interest)")
    oi_change_atm: OnOff = _switch("ATM OI build-up (open interest)")
    max_pain_drift: OnOff = _switch("Max-pain drift (open interest)")
    premium_momentum: OnOff = _switch("CE vs PE momentum (premium)")
    iv_change: OnOff = _switch("IV change (premium)")
    premium_confirmation: OnOff = _switch("Premium confirmation (premium)")
    usd_inr: OnOff = _switch("USD/INR (macro)")
    crude: OnOff = _switch("Crude oil (macro)")
    gold: OnOff = _switch("Gold (macro)")
    silver: OnOff = _switch("Silver (macro, shown only)")


class NiftyFactors(IndexFactors):
    gift_nifty: OnOff = _switch("GIFT Nifty gap (macro)")


class BullionFactors(BaseModel):
    """Each factor of a metal's bias, on or off. Changed only by a switch in Config."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        return _drop(data, RETIRED_FACTORS)

    ema_cross: OnOff = _switch("EMA crossover (trend)")
    vwap_position: OnOff = _switch("Futures vs VWAP (trend)")
    supertrend: OnOff = _switch("Supertrend (trend)")
    futures_oi: OnOff = _switch("Futures OI build-up (open interest)")
    net_volume: OnOff = _switch("Net traded volume (order flow)")
    book_imbalance: OnOff = _switch("Order-book lean (order flow)")
    usd_inr: OnOff = _switch("USD/INR (macro)")
    peer_metal: OnOff = _switch("Other metal's trend (macro)")
    us_metal: OnOff = _switch("The metal's US ETF, GLD or SLV (macro)")
    us_dollar: OnOff = _switch("US dollar ETF, UUP (macro)")
    us_real_yield: OnOff = _switch("US real yields, TIP (macro)")
    us_miners: OnOff = _switch("US miners, GDX or SIL (macro)")
    world_metal: OnOff = _switch("Spot gold or silver, XAUUSD or XAGUSD, cTrader (macro)")
    option_pcr: OnOff = _switch("Put/call ratio change (MCX options)")
    option_walls: OnOff = _switch("OI walls (MCX options)")
    option_skew: OnOff = _switch("Call/put IV skew (MCX options)")


# scope as the engines name it -> the field of `Factors` holding its switches
FACTOR_SCOPES: dict[str, str] = {
    "NIFTY": "nifty",
    "GOLD": "gold",
    "GOLDM": "goldm",
    "SILVER": "silver",
    "SILVERM": "silverm",
}


class Factors(BaseModel):
    """Factor switches per index and metal (spec §8.4). Each flip in Config is a version."""

    model_config = ConfigDict(extra="forbid")
    nifty: NiftyFactors = Field(default_factory=NiftyFactors)
    gold: BullionFactors = Field(default_factory=BullionFactors)
    goldm: BullionFactors = Field(default_factory=BullionFactors)
    silver: BullionFactors = Field(default_factory=BullionFactors)
    silverm: BullionFactors = Field(default_factory=BullionFactors)

    @model_validator(mode="before")
    @classmethod
    def _legacy_banknifty(cls, data: object) -> object:
        """A version saved before E61 has BANK NIFTY's switches: they are dropped, so that
        version still loads."""
        if isinstance(data, dict) and "banknifty" in data:
            data = {k: v for k, v in data.items() if k != "banknifty"}
        return data

    def scope_model(self, scope: str) -> BaseModel | None:
        field = FACTOR_SCOPES.get(scope)
        if field is None:
            return None
        m: BaseModel = getattr(self, field)
        return m

    def off_for(self, scope: str) -> frozenset[str]:
        """The factors switched off for an index or metal; none for an unknown scope."""
        m = self.scope_model(scope)
        if m is None:
            return frozenset()
        return frozenset(k for k, v in m.model_dump().items() if v == "off")


class ParameterSet(BaseModel):
    """The whole tunable configuration. Unknown keys are rejected so typos surface."""

    model_config = ConfigDict(extra="forbid")
    weights: Weights = Field(default_factory=Weights)
    bias: Bias = Field(default_factory=Bias)
    trend: Trend = Field(default_factory=Trend)
    oi: OI = Field(default_factory=OI)
    premium: Premium = Field(default_factory=Premium)
    flow: Flow = Field(default_factory=Flow)
    signal: Signal = Field(default_factory=Signal)
    chain: Chain = Field(default_factory=Chain)
    paper: Paper = Field(default_factory=Paper)
    hints: Hints = Field(default_factory=Hints)
    bank: Bank = Field(default_factory=Bank)
    bullion: Bullion = Field(default_factory=Bullion)
    news: News = Field(default_factory=News)
    macro: Macro = Field(default_factory=Macro)
    factors: Factors = Field(default_factory=Factors)
