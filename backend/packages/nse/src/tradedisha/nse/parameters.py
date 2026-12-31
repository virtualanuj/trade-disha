"""NIFTY's section of the parameters (spec §3.2): its bias weights and thresholds, its trend,
OI, premium and order-flow votes, its signals, option chain and paper trades, its macro
group (with the GIFT Nifty gap, FIIs and DIIs) and its factor switches. Stored under `nse`.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tradedisha.core.engine.aggregator import spread
from tradedisha.core.indicators import Group
from tradedisha.core.parameters.guide import (
    FULL_DOWN,
    FULL_UP,
    SHARE_DOWN,
    SHARE_UP,
    SIG,
    SPEC,
    TREND_GUIDE,
    WIN_DOWN,
    WIN_UP,
    Guide,
    g,
)
from tradedisha.core.parameters.model import (
    RETIRED_FACTORS,
    OnOff,
    ParamSection,
    Trend,
    drop_retired,
    parse_time,
    switch,
)
from tradedisha.macro.parameters import INDEX_MACRO_GUIDE, IndexMacro, macro_from_flat


class Weights(BaseModel):
    """Each group's share of the index bias (spec §7.2); `macro` is carved out first."""

    model_config = ConfigDict(extra="forbid")
    trend: float = Field(
        0.50,
        ge=0,
        le=1,
        description=(
            "Share of the bias carried by the price-trend group. The three shares must sum to 1."
        ),
    )
    oi: float = Field(
        0.30, ge=0, le=1, description="Share of the bias carried by the open-interest group."
    )
    premium: float = Field(
        0.20, ge=0, le=1, description="Share of the bias carried by the premium-behaviour group."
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
    """The |bias| levels at which the index reads Neutral, sets up and fires (spec §7.2, §20.4)."""

    model_config = ConfigDict(extra="forbid")
    entry_threshold: float = Field(
        0.65,
        gt=0,
        le=1,
        description="|bias| at which a signal fires at a minute close (entry mode minute_close).",
    )
    entry_ceiling: float = Field(
        1.0,
        gt=0,
        le=1,
        description=(
            "|bias| above which no signal fires: with the entry threshold, the range a signal "
            "fires in. 1 = no upper limit. A bias above it is recorded as a shadow signal and "
            "scored, never offered."
        ),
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
            "direction can fire again. Below the setup threshold, or it never could."
        ),
    )

    @model_validator(mode="after")
    def _band_below_threshold(self) -> Bias:
        """Keeps the levels ordered: neutral_band < setup_threshold <= entry_threshold <=
        entry_ceiling; and the re-arm distance below them, or no |bias| would re-arm a side."""
        if self.neutral_band >= self.entry_threshold:
            raise ValueError("neutral_band must be below entry_threshold")
        if self.entry_ceiling < self.entry_threshold:
            raise ValueError("entry_ceiling must not be below entry_threshold")
        if not self.neutral_band < self.setup_threshold <= self.entry_threshold:
            raise ValueError(
                "setup_threshold must be above neutral_band and no higher than entry_threshold"
            )
        if self.rearm_hysteresis >= self.setup_threshold:
            raise ValueError("rearm_hysteresis must be below setup_threshold")
        return self


class OI(BaseModel):
    """The open-interest group's votes on the index option chain (spec §19.2)."""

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
    """The premium-behaviour group's votes on the ATM legs' minute history (spec §19.3)."""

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
    confirmation_full_rise: float = Field(
        10.0,
        gt=0,
        description=(
            "Rise of the move's own premium (calls on a rise, puts on a fall), in percent, at"
            " which the confirmation vote is at full strength."
        ),
    )
    divergence_score: float = Field(
        -0.5,
        ge=-1,
        le=0,
        description="Vote, against the move, when premiums disagree with the spot move (-1 to 0).",
    )


class Flow(BaseModel):
    """Order-flow score and the trigger that reads it. Spec §18.4, §20.4."""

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
    """One index's expiry-day target and stop, in index points (spec §20.2)."""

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
    """When an index signal may fire, how long it waits, and its target and stop (spec §20).

    Expiry day uses `expiry_points` in place of the percentage or ATR levels (spec §20.2).
    """

    model_config = ConfigDict(extra="forbid")
    signal_ttl_seconds: int = Field(
        300, ge=30, le=3600, description="Seconds an untraded signal stays active before it lapses."
    )
    target_pct: float = Field(
        20.0, gt=0, description="Target, as % above the entry price (not used on expiry day)."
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
        25, ge=5, le=60, description="1-minute candles the ATR is averaged over (Wilder)."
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
    level_greeks: Literal["delta", "all"] = Field(
        "delta",
        description=(
            "What turns the index points of target and stop into premium: delta alone, or "
            "all: delta, gamma and the time decay of decay_minutes. Percentage levels use none."
        ),
    )
    max_decay_pct: float = Field(
        0.0,
        ge=0,
        le=100,
        description=(
            "No signal fires on an option that would lose more than this % of its price to "
            "time in decay_minutes; 0 = no limit."
        ),
    )
    decay_minutes: int = Field(
        30,
        ge=1,
        le=375,
        description=(
            "Minutes of time decay counted by max_decay_pct and level_greeks: about how "
            "long a trade is held."
        ),
    )
    last_signal_time: time = Field(
        time(15, 30), description="No signal fires at or after this time (IST, HH:MM)."
    )
    last_signal_time_expiry: time = Field(
        time(15, 30), description="The same cut-off on expiry day (IST, HH:MM)."
    )

    @field_validator("expiry_points", mode="before")
    @classmethod
    def _without_bank_nifty(cls, v: object) -> object:
        """A version saved while BANKNIFTY was an index of the app has its points; it still
        loads."""
        return drop_retired(v, ("BANKNIFTY",))

    @field_validator("last_signal_time", "last_signal_time_expiry", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return parse_time(v)

    @model_validator(mode="after")
    def _atr_bounds(self) -> Signal:
        if self.atr_min_stop_pct > self.atr_max_stop_pct:
            raise ValueError("signal atr_min_stop_pct must not exceed atr_max_stop_pct")
        return self


class Chain(BaseModel):
    """The index option chain's strike window and when it re-centres (spec §17.1)."""

    model_config = ConfigDict(extra="forbid")
    strike_window: int = Field(
        8, ge=1, le=40, description="Strikes each side of ATM kept in the option chain."
    )
    recenter_strikes: int = Field(
        2,
        ge=1,
        le=10,
        description="Strikes spot must move from the chain's centre before the chain re-centres.",
    )


class Paper(BaseModel):
    """Index paper trades: lots and the square-off time (spec §28)."""

    model_config = ConfigDict(extra="forbid")
    square_off_time: time = Field(
        time(15, 25),
        description=(
            "Intraday paper trades are closed at this time, none opens after it and signals "
            "stop (IST, HH:MM)."
        ),
    )
    square_off_before_close: int = Field(
        5,
        ge=1,
        le=120,
        description=(
            "The square-off is at the latest this many minutes before the option stops "
            "trading: it decides on an expiry day, when options stop at the index's close."
        ),
    )
    lots: int = Field(
        1,
        ge=1,
        le=100,
        description="Default lots of a paper trade; the signal card and a ticket can change them.",
    )

    @model_validator(mode="before")
    @classmethod
    def _without_flat_cost(cls, data: object) -> object:
        """A version saved before the charges (spec §29.2) has a flat cost; it still loads."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k != "cost_per_trade"}
        return data

    @field_validator("square_off_time", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return parse_time(v)


class IndexFactors(BaseModel):
    """Each factor of an index's bias, on or off. Changed only by a switch in Config."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        return drop_retired(data, RETIRED_FACTORS)

    ema_cross: OnOff = switch("EMA crossover (trend)")
    vwap_position: OnOff = switch("Futures vs VWAP (trend)")
    supertrend: OnOff = switch("Supertrend (trend)")
    pcr: OnOff = switch("Put-call ratio (open interest)")
    oi_change_atm: OnOff = switch("ATM OI build-up (open interest)")
    max_pain_drift: OnOff = switch("Max-pain drift (open interest)")
    premium_momentum: OnOff = switch("CE vs PE momentum (premium)")
    iv_change: OnOff = switch("IV change (premium)", default="off")
    premium_confirmation: OnOff = switch("Premium confirmation (premium)")
    usd_inr: OnOff = switch("USD/INR (macro)")
    crude: OnOff = switch("Crude oil (macro)")
    gold: OnOff = switch("Gold (macro)")
    silver: OnOff = switch("Silver (macro, shown only)")


class NiftyFactors(IndexFactors):
    gift_nifty: OnOff = switch("GIFT Nifty gap (macro)")
    fii_activity: OnOff = switch("FII activity (macro)", default="off")
    dii_activity: OnOff = switch("DII activity (macro)", default="off")


class NiftyMacro(IndexMacro):
    """NIFTY's macro group: the rupee, crude and gold, the GIFT Nifty gap, and what FIIs and
    DIIs did on the trading day before."""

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
    fii_full_pct: float = Field(
        7.0,
        gt=0,
        le=100,
        description=(
            "NIFTY only: FIIs' net buying of index futures on the trading day before, as % of "
            "the contracts they hold, that counts as full strength."
        ),
    )
    fii_direction: Literal["follow", "fade"] = Field(
        "follow",
        description=(
            "follow: FIIs buying index futures is bullish for the next day; fade: it is bearish."
        ),
    )
    dii_full_pct: float = Field(
        18.0,
        gt=0,
        le=100,
        description=(
            "NIFTY only: how far DIIs' net buying of shares on the trading day before (% of "
            "what they dealt) must be from its 20-day average to count as full strength."
        ),
    )
    dii_direction: Literal["follow", "fade"] = Field(
        "follow",
        description=(
            "follow: DIIs buying more than usual is bullish for the next day; fade: it is bearish."
        ),
    )


class NseParams(BaseModel):
    """NIFTY's section. Unknown keys are rejected so typos surface."""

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
    macro: NiftyMacro = Field(default_factory=NiftyMacro)
    factors: NiftyFactors = Field(default_factory=NiftyFactors)


OWN_GROUPS = ("weights", "bias", "trend", "oi", "premium", "flow", "signal", "chain", "paper")


def effective_group_weights(p: NseParams, is_expiry_day: bool) -> dict[Group, float]:
    """The index groups' weights: macro takes its share, the others keep their proportions.

    On expiry day part of OI's weight is cut and spread over the other groups.
    """
    rest = 1.0 - p.weights.macro
    w: dict[Group, float] = {
        "trend": p.weights.trend * rest,
        "oi": p.weights.oi * rest,
        "premium": p.weights.premium * rest,
        "flow": 0.0,  # the index reads order flow at the trigger, not in the bias
        "macro": p.weights.macro,
        "options": 0.0,  # bullion's MCX options; the index reads its own chain
    }
    if not is_expiry_day:
        return w
    cut = w["oi"] * (1 - p.weights.expiry_oi_weight_factor)
    w["oi"] -= cut
    return spread(w, cut, ("trend", "premium", "macro"))


def nse_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """NIFTY's section from a version saved before the sections: its own groups, its macro
    fields and its switches (`factors.nifty`)."""
    out: dict[str, Any] = {k: flat[k] for k in OWN_GROUPS if k in flat}
    out["macro"] = macro_from_flat(flat, NiftyMacro)
    factors = flat.get("factors")
    if isinstance(factors, dict) and isinstance(factors.get("nifty"), dict):
        out["factors"] = factors["nifty"]
    return out


NSE_GUIDE: dict[str, Guide] = {
    # -- weights (signal.md §5) ------------------------------------------------------------
    "weights.trend": g(SHARE_UP, SHARE_DOWN, f"{SIG}5"),
    "weights.oi": g(SHARE_UP, SHARE_DOWN, f"{SIG}5"),
    "weights.premium": g(SHARE_UP, SHARE_DOWN, f"{SIG}5"),
    "weights.expiry_oi_weight_factor": g(
        "OI keeps more of its weight on expiry day, when its readings are distorted by closing",
        "OI counts for less on expiry day; trend and premium take its share",
        f"{SIG}5",
    ),
    "weights.macro": g(
        "the dollar, rupee, crude and gold sway the bias more; the three main groups shrink",
        "macro counts for less; 0 leaves it out of the bias entirely",
        f"{SIG}5",
    ),
    # -- bias thresholds (signal.md §7) ----------------------------------------------------
    "bias.entry_threshold": g(
        "fewer signals, only on stronger, clearer bias; some moves are entered later or missed",
        "more signals, earlier in a move, with more false starts",
        f"{SIG}7.2",
    ),
    "bias.entry_ceiling": g(
        "signals on a stronger bias fire too; at 1 there is no upper limit",
        "the strongest readings fire nothing and are kept as shadow signals: fewer signals",
        f"{SIG}7.8",
    ),
    "bias.setup_threshold": g(
        "the trigger rule waits for a stronger bias before watching order flow: fewer setups",
        "more setups for order flow to confirm, earlier in a move",
        f"{SIG}7.3",
    ),
    "bias.neutral_band": g(
        "more minutes read Neutral, and an active signal is reversed sooner as the bias fades",
        "fewer Neutral minutes; an active signal survives a weaker bias before reversing",
        f"{SIG}9",
    ),
    "bias.rearm_hysteresis": g(
        "after a signal ends, the bias must fall back further before the same side fires again",
        "a quicker repeat in the same direction; 0 means no wait at all",
        f"{SIG}7.5",
    ),
    # -- OI (signal.md §4.2) ---------------------------------------------------------------
    "oi.pcr_strike_range": g(
        "the put-call ratio covers more strikes: broader, slower to change",
        "only strikes near ATM: more about today's action, jumpier",
        f"{SIG}4.2",
    ),
    "oi.pcr_centre": g(
        "a PCR must be higher to read bullish: the vote leans bearish",
        "a lower PCR already reads bullish: the vote leans bullish",
        f"{SIG}4.2",
    ),
    "oi.pcr_full_dev": g(FULL_UP, FULL_DOWN, f"{SIG}4.2"),
    "oi.oi_change_strike_range": g(
        "the build-up vote reads more strikes: broader, includes less-traded ones",
        "only strikes nearest ATM, where most trading is",
        f"{SIG}4.2",
    ),
    "oi.maxpain_drift_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}4.2"),
    "oi.maxpain_full_steps": g(FULL_UP, FULL_DOWN, f"{SIG}4.2"),
    # -- premium (signal.md §4.3) ----------------------------------------------------------
    "premium.premium_roc_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}4.3"),
    "premium.premium_roc_full_spread": g(FULL_UP, FULL_DOWN, f"{SIG}4.3"),
    "premium.iv_change_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}4.3"),
    "premium.iv_full_change": g(FULL_UP, FULL_DOWN, f"{SIG}4.3"),
    "premium.confirmation_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}4.3"),
    "premium.confirmation_full_rise": g(FULL_UP, FULL_DOWN, f"{SIG}4.3"),
    "premium.divergence_score": g(
        "closer to 0: a divergence between premiums and spot matters less",
        "towards -1: a divergence pulls harder against the move",
        f"{SIG}4.3",
    ),
    # -- order flow (signal.md §6, §7.3) ---------------------------------------------------
    "flow.window_seconds": g("the flow score is smoother and slower to turn", WIN_DOWN, f"{SIG}6"),
    "flow.trigger_score": g(
        "the trigger rule needs heavier buying or selling: fewer, surer trigger signals",
        "lighter flow is enough: more trigger signals, earlier",
        f"{SIG}7.3",
    ),
    "flow.hold_seconds": g(
        "flow must agree for longer: fewer signals from a brief burst, slightly later entries",
        "fires on a shorter burst; 0 fires the moment the score crosses",
        f"{SIG}7.3",
    ),
    "flow.w_fut_book": g(
        "orders waiting in the futures book count more", "the book counts less", f"{SIG}6"
    ),
    "flow.w_fut_trades": g(
        "trades actually done in the future count more", "futures trades count less", f"{SIG}6"
    ),
    "flow.w_options": g(
        "ATM call against put flow counts more", "option flow counts less", f"{SIG}6"
    ),
    # -- signal (signal.md §7-§11) ---------------------------------------------------------
    "signal.signal_ttl_seconds": g(
        "a signal waits longer to be traded, perhaps at a price that has moved on",
        "a signal lapses sooner if not acted on",
        f"{SIG}9",
    ),
    "signal.target_pct": g(
        "a further target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}8",
    ),
    "signal.stop_pct": g(
        "closer to 0: a tighter stop, smaller losses but stopped out more often",
        "more negative: a wider stop, more room, bigger losses when hit",
        f"{SIG}8",
    ),
    "signal.levels": g(None, None, f"{SIG}8"),
    "signal.atr_period": g(
        "a slower ATR: levels follow the day's pace, not the last few minutes",
        "a faster ATR: levels follow the last few minutes",
        f"{SIG}8",
    ),
    "signal.atr_stop_mult": g(
        "a wider stop: fewer stops on ordinary spikes, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often by noise",
        f"{SIG}8",
    ),
    "signal.reward_risk": g(
        "a further target for the same stop: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}8",
    ),
    "signal.atr_min_stop_pct": g(
        "a quiet market still gets a wider stop",
        "a quiet market's stop can sit closer",
        f"{SIG}8",
    ),
    "signal.atr_max_stop_pct": g(
        "a fast market's stop may sit further away: bigger losses when hit",
        "a fast market's stop is capped closer: smaller losses, stopped out more often",
        f"{SIG}8",
    ),
    "signal.expiry_points.*.target": g(
        "a further expiry-day target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}8",
    ),
    "signal.expiry_points.*.stop": g(
        "a wider expiry-day stop: more room, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often",
        f"{SIG}8",
    ),
    "signal.outcome_horizon_minutes": g(
        "each signal is followed longer before it scores 'neither'",
        "a shorter yardstick: more signals end as 'neither'",
        f"{SIG}11",
    ),
    "signal.entry_mode": g(None, None, f"{SIG}7"),
    "signal.max_spread_pct": g(
        "trigger signals may fire into wider spreads, which cost more to enter",
        "only tight spreads: fewer trigger signals, cheaper entries",
        f"{SIG}7.3",
    ),
    "signal.level_greeks": g(None, None, f"{SIG}8"),
    "signal.max_decay_pct": g(
        "options that lose value faster may still fire",
        "only slower-decaying options fire: fewer signals, least of all on expiry day",
        f"{SIG}7.7",
    ),
    "signal.decay_minutes": g(
        "more decay is counted: fewer signals under the limit, a nearer target and a wider stop",
        "less decay is counted: more signals under the limit, a further target, a tighter stop",
        f"{SIG}8",
    ),
    "signal.last_signal_time": g(
        "signals fire later into the afternoon, with less time before square-off",
        "signals stop earlier in the day",
        f"{SIG}7.4",
    ),
    "signal.last_signal_time_expiry": g(
        "expiry-day signals fire later, when premiums decay and swing fastest",
        "expiry-day signals stop earlier",
        f"{SIG}7.4",
    ),
    # -- chain (spec.md §17.1) --------------------------------------------------------------
    "chain.strike_window": g(
        "more strikes on the feed and in the chain's totals, from the next tick",
        "fewer strikes kept: fewer contracts on the feed, and narrower totals",
        f"{SPEC}17.1",
    ),
    "chain.recenter_strikes": g(
        "the chain re-centres less often, so its ATM strike trails spot further",
        "re-centres more often: more subscription changes, an ATM nearer spot",
        f"{SPEC}17.1",
    ),
    # -- paper trades and the bank (spec.md §28) -------------------------------------------
    "paper.square_off_time": g(
        "intraday index trades stay open, and signals go on, later than a broker allows",
        "intraday index trades are closed, and signals stop, earlier",
        f"{SPEC}28.1",
    ),
    "paper.square_off_before_close": g(
        "the expiry day's square-off is earlier, with more market left to close in",
        "intraday trades and signals run nearer the moment the option stops trading",
        f"{SPEC}28.1",
    ),
    "paper.lots": g(
        "bigger index paper trades: P&L and money blocked scale up",
        "smaller trades",
        f"{SPEC}28.1",
    ),
    "macro.gift_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}4.4"),
    "macro.gift_fade_minutes": g(
        "the overnight gap keeps a say for longer after the open",
        "the gap's vote fades out sooner",
        f"{SIG}4.4",
    ),
    "macro.gift_direction": g(None, None, f"{SIG}4.4"),
    "macro.fii_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}4.4"),
    "macro.fii_direction": g(None, None, f"{SIG}4.4"),
    "macro.dii_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}4.4"),
    "macro.dii_direction": g(None, None, f"{SIG}4.4"),
    **INDEX_MACRO_GUIDE,
    **TREND_GUIDE,
}

NSE_SECTION = ParamSection(
    "nse", "NIFTY", NseParams, nse_from_flat, NSE_GUIDE, factor_scopes={"NIFTY": "factors"}
)
