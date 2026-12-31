"""The metals' section of the parameters (spec §3.2, §24): the `bullion` group (thresholds,
times, levels, lots, costs and every vote's settings, the world vote's included), the
metals' trend and macro groups, and each contract's factor switches. Stored under
`bullion`.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tradedisha.core.indicators import Group
from tradedisha.core.parameters.guide import (
    FULL_DOWN,
    FULL_UP,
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
from tradedisha.macro.parameters import MACRO_GUIDE, MacroParams, macro_from_flat


class Bullion(BaseModel):
    """MCX GOLD and SILVER near-month futures, long or short. Spec §25.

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
    entry_ceiling: float = Field(
        1.0,
        gt=0,
        le=1,
        description=(
            "|bias| above which no bullion signal fires: with the entry threshold, the range a "
            "signal fires in. 1 = no upper limit. A bias above it is recorded as a shadow "
            "signal and scored, never offered."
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
            "the same direction can fire again. Below the entry threshold, or it never could."
        ),
    )
    signal_ttl_seconds: int = Field(
        120, ge=30, le=3600, description="Seconds an untraded bullion signal stays active."
    )
    eval_offset_seconds: int = Field(
        10,
        ge=0,
        le=50,
        description=(
            "Seconds after each minute close at which bullion bias and signals are worked "
            "out, so they never run at the same instant as the index engines."
        ),
    )
    first_signal_time: time = Field(
        time(9, 0), description="No bullion signal fires before this time (IST, HH:MM)."
    )
    last_signal_time: time = Field(
        time(23, 55), description="No bullion signal fires at or after this time (IST, HH:MM)."
    )
    square_off_time: time = Field(
        time(23, 58),
        description=(
            "Intraday bullion paper trades are closed at this time, none opens after it and "
            "signals stop (IST, HH:MM)."
        ),
    )
    square_off_before_close: int = Field(
        30,
        ge=1,
        le=120,
        description=(
            "The square-off is at the latest this many minutes before MCX closes, so it "
            "follows the close when that changes between 23:30 and 23:55."
        ),
    )
    target_pct: float = Field(
        1.00,
        gt=0,
        le=10,
        description="Target, as % of the future's price in the signal's favour.",
    )
    stop_pct: float = Field(
        1.00,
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
        25, ge=5, le=60, description="1-minute candles the ATR is averaged over (Wilder)."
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
    gold_lots: int = Field(
        1,
        ge=1,
        le=100,
        description="Default lots of a GOLD paper trade; the card and a ticket can change them.",
    )
    goldm_lots: int = Field(
        1,
        ge=1,
        le=100,
        description="Default lots of a GOLDM paper trade; the card and a ticket can change them.",
    )
    silver_lots: int = Field(
        1,
        ge=1,
        le=100,
        description="Default lots of a SILVER paper trade; the card and a ticket can change them.",
    )
    silverm_lots: int = Field(
        1,
        ge=1,
        le=100,
        description="Default lots of a SILVERM paper trade; the card and a ticket can change them.",
    )
    event_pause_before_minutes: int = Field(
        15,
        ge=0,
        le=120,
        description=(
            "Minutes before each US data release in config/bullion/us-events.txt (CPI, payrolls, "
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
            "trend and the world price. Trend "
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
            "ratio's change, the OI walls and the call/put IV skew. GOLDM and SILVERM "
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
    gold_margin_pct: float = Field(
        10.0,
        gt=0,
        le=100,
        description=(
            "Margin a GOLD paper trade blocks in the paper bank, as % of the contract's "
            "value (price x quantity). It is free again when the trade closes."
        ),
    )
    silver_margin_pct: float = Field(
        12.0,
        gt=0,
        le=100,
        description=(
            "Margin a SILVER paper trade blocks in the paper bank, as % of the contract's "
            "value (price x quantity). It is free again when the trade closes."
        ),
    )
    delivery_days: int = Field(
        3,
        ge=1,
        le=15,
        description=(
            "A contract's last trading days, when it may be settled in metal. A carried paper "
            "trade is closed at the square-off on the trading day before them."
        ),
    )

    world_window_minutes: int = Field(
        15,
        ge=1,
        le=240,
        description=(
            "Minutes over which spot gold and silver's moves (XAUUSD, XAGUSD, "
            "from cTrader) are measured."
        ),
    )
    world_metal_full_pct: float = Field(
        0.25,
        gt=0,
        le=10,
        description=(
            "Spot gold or silver's move (%) over its window (XAUUSD for gold, "
            "XAGUSD for silver, from cTrader) that counts as full strength. A rising spot "
            "price is bullish."
        ),
    )
    world_price: Literal["spot", "future"] = Field(
        "spot",
        description=(
            "The world price the bias reads for each metal: `spot` (XAUUSD, XAGUSD, from "
            "cTrader) or `future` (the most traded gold or silver future on Coinbase). With "
            "`future` and no live price the vote has no say; it never falls back to spot."
        ),
    )
    import_duty_pct: float = Field(
        15.0,
        ge=0,
        le=100,
        description=(
            "India's import duty on gold and silver (%), added to the world price when an "
            "MCX card compares the two in rupees. Shown only: no signal reads it."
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
    def _from_older_version(cls, data: object) -> object:
        """An older saved version has one `lots` for every bullion trade: it becomes
        each contract's default, so that version still loads."""
        if isinstance(data, dict) and "lots" in data:
            data = dict(data)
            lots = data.pop("lots")
            for name in ("gold_lots", "goldm_lots", "silver_lots", "silverm_lots"):
                data.setdefault(name, lots)
        if isinstance(data, dict):
            # retired, and an older version that has them still loads: the pick of the contract
            # a metal's signal traded (each contract now has its own signals), and the flat
            # cost (the trades' section has the charges, spec §29.2)
            gone = ("gold_contract", "silver_contract", "cost_fixed_per_lot", "cost_pct_of_value")
            data = {k: v for k, v in data.items() if k not in gone}
        return data

    @field_validator("first_signal_time", "last_signal_time", "square_off_time", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return parse_time(v)

    @model_validator(mode="after")
    def _consistent(self) -> Bullion:
        """Cross-field rules: band and re-arm distance below threshold, signal times in order,
        trend keeps a share of the weights, and the PCR's strikes fit inside the options window."""
        if self.neutral_band >= self.entry_threshold:
            raise ValueError("bullion neutral_band must be below entry_threshold")
        if self.entry_ceiling < self.entry_threshold:
            raise ValueError("bullion entry_ceiling must not be below entry_threshold")
        if self.rearm_hysteresis >= self.entry_threshold:
            raise ValueError("bullion rearm_hysteresis must be below entry_threshold")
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


class BullionFactors(BaseModel):
    """Each factor of a metal's bias, on or off. Changed only by a switch in Config."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        return drop_retired(data, RETIRED_FACTORS)

    ema_cross: OnOff = switch("EMA crossover (trend)")
    vwap_position: OnOff = switch("Futures vs VWAP (trend)")
    supertrend: OnOff = switch("Supertrend (trend)")
    futures_oi: OnOff = switch("Futures OI build-up (open interest)")
    net_volume: OnOff = switch("Net traded volume (order flow)")
    book_imbalance: OnOff = switch("Order-book lean (order flow)")
    usd_inr: OnOff = switch("USD/INR (macro)")
    peer_metal: OnOff = switch("Other metal's trend (macro)")
    world_metal: OnOff = switch("Spot gold or silver, XAUUSD or XAGUSD, cTrader (macro)")
    option_pcr: OnOff = switch("Put/call ratio change (MCX options)")
    option_walls: OnOff = switch("OI walls (MCX options)")
    option_skew: OnOff = switch("Call/put IV skew (MCX options)")


CONTRACTS = ("gold", "goldm", "silver", "silverm")
WORLD_FIELDS = ("world_window_minutes", "world_metal_full_pct")


class MetalFactors(BaseModel):
    """Each contract's factor switches (spec §7.2). Each flip in Config is a version."""

    model_config = ConfigDict(extra="forbid")
    gold: BullionFactors = Field(default_factory=BullionFactors)
    goldm: BullionFactors = Field(default_factory=BullionFactors)
    silver: BullionFactors = Field(default_factory=BullionFactors)
    silverm: BullionFactors = Field(default_factory=BullionFactors)

    def off_for(self, contract: str) -> frozenset[str]:
        """The factors switched off for a contract (GOLD, ...); none for another name."""
        name = contract.lower()
        if name not in CONTRACTS:
            return frozenset()
        switches: BullionFactors = getattr(self, name)
        return frozenset(k for k, v in switches.model_dump().items() if v == "off")


class BullionParams(BaseModel):
    """The metals' section. Unknown keys are rejected so typos surface."""

    model_config = ConfigDict(extra="forbid")
    bullion: Bullion = Field(default_factory=Bullion)
    trend: Trend = Field(default_factory=Trend)
    macro: MacroParams = Field(default_factory=MacroParams)
    factors: MetalFactors = Field(default_factory=MetalFactors)


def bullion_weights(p: BullionParams) -> dict[Group, float]:
    """Bullion (spec §24): trend has what the future's OI build-up, order flow, other
    markets and the metal's MCX options leave. No premium group: the options are
    read in their own."""
    b = p.bullion
    return {
        "trend": 1.0 - b.oi_weight - b.flow_weight - b.macro_weight - b.options_weight,
        "oi": b.oi_weight,
        "premium": 0.0,
        "flow": b.flow_weight,
        "macro": b.macro_weight,
        "options": b.options_weight,
    }


def bullion_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """The metals' section from a version saved before the sections: the `bullion` group
    with the world vote's two fields from `macro`, the trend and macro groups (a copy of
    what NIFTY read) and the contracts' switches."""
    out: dict[str, Any] = {}
    group = flat.get("bullion")
    own: dict[str, Any] = dict(group) if isinstance(group, dict) else {}
    macro = flat.get("macro")
    if isinstance(macro, dict):
        own.update({k: macro[k] for k in WORLD_FIELDS if k in macro})
    if own:
        out["bullion"] = own
    if "trend" in flat:
        out["trend"] = flat["trend"]
    out["macro"] = macro_from_flat(flat, MacroParams)
    factors = flat.get("factors")
    if isinstance(factors, dict):
        out["factors"] = {k: factors[k] for k in CONTRACTS if k in factors}
    return out


BULLION_GUIDE: dict[str, Guide] = {
    # -- bullion (signal.md §23) -----------------------------------------------------------
    "bullion.signals": g(None, None, f"{SIG}19"),
    "bullion.entry_threshold": g(
        "fewer bullion signals, only on a strong bias; some moves missed",
        "more bullion signals, earlier, with more false starts",
        f"{SIG}19",
    ),
    "bullion.entry_ceiling": g(
        "bullion signals on a stronger bias fire too; at 1 there is no upper limit",
        "the strongest readings fire nothing and are kept as shadow signals: fewer signals",
        f"{SIG}19",
    ),
    "bullion.neutral_band": g(
        "more Neutral minutes, and an active bullion signal reverses sooner",
        "an active bullion signal survives a weaker bias",
        f"{SIG}21",
    ),
    "bullion.rearm_hysteresis": g(
        "after a signal ends, the bias must fall back further before the same side fires again",
        "a quicker repeat in the same direction; 0 means no wait at all",
        f"{SIG}19",
    ),
    "bullion.signal_ttl_seconds": g(
        "a bullion signal waits longer to be traded",
        "a bullion signal lapses sooner if not acted on",
        f"{SIG}21",
    ),
    "bullion.eval_offset_seconds": g(
        "bullion runs further from the index minute close; its signals come a little later",
        "bullion runs nearer the minute close, closer to the index engines' busy moment",
        f"{SIG}18",
    ),
    "bullion.first_signal_time": g(
        "bullion signals start later, after the opening swings",
        "bullion signals start earlier in the MCX day",
        f"{SIG}19",
    ),
    "bullion.last_signal_time": g(
        "bullion signals fire later, with less time before square-off",
        "bullion signals stop earlier in the evening",
        f"{SIG}19",
    ),
    "bullion.square_off_time": g(
        "intraday bullion trades stay open, and signals go on, later",
        "intraday bullion trades are closed, and signals stop, earlier",
        f"{SIG}22",
    ),
    "bullion.square_off_before_close": g(
        "the square-off and the last signal are earlier before MCX closes",
        "intraday trades and signals run nearer MCX's close than a broker allows",
        f"{SPEC}28.1",
    ),
    "bullion.target_pct": g(
        "a further target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}20",
    ),
    "bullion.stop_pct": g(
        "a wider stop: more room, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often",
        f"{SIG}20",
    ),
    "bullion.levels": g(None, None, f"{SIG}20"),
    "bullion.atr_period": g(
        "a slower ATR: levels follow the day's pace, not the last few minutes",
        "a faster ATR: levels follow the last few minutes",
        f"{SIG}20",
    ),
    "bullion.atr_stop_mult": g(
        "a wider stop: fewer stops on ordinary spikes, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often by noise",
        f"{SIG}20",
    ),
    "bullion.reward_risk": g(
        "a further target for the same stop: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}20",
    ),
    "bullion.atr_min_stop_pct": g(
        "a quiet market still gets a wider stop",
        "a quiet market's stop can sit closer",
        f"{SIG}20",
    ),
    "bullion.atr_max_stop_pct": g(
        "a fast market's stop may sit further away: bigger losses when hit",
        "a fast market's stop is capped closer: smaller losses, stopped out more often",
        f"{SIG}20",
    ),
    "bullion.gold_lots": g("bigger GOLD paper trades", "smaller GOLD trades", f"{SIG}22"),
    "bullion.goldm_lots": g("bigger GOLDM paper trades", "smaller GOLDM trades", f"{SIG}22"),
    "bullion.silver_lots": g("bigger SILVER paper trades", "smaller SILVER trades", f"{SIG}22"),
    "bullion.silverm_lots": g("bigger SILVERM paper trades", "smaller SILVERM trades", f"{SIG}22"),
    "bullion.event_pause_before_minutes": g(
        "signals pause earlier before each US data release",
        "a shorter pause before; 0 with the 'after' value at 0 means no pause",
        f"{SIG}19",
    ),
    "bullion.event_pause_after_minutes": g(
        "signals stay paused longer through the whipsaw after a release",
        "signals resume sooner after a release",
        f"{SIG}19",
    ),
    "bullion.event_end_waiting": g(None, None, f"{SIG}21"),
    "bullion.event_block_trades": g(None, None, f"{SIG}22"),
    "bullion.macro_weight": g(
        "the rupee, the other metal and the world price sway the bullion bias more; trend "
        "counts less",
        "other markets count for less; trend takes the share",
        f"{SIG}17",
    ),
    "bullion.oi_weight": g(
        "the future's OI build-up sways the bias more; trend counts less",
        "OI counts for less; trend takes the share",
        f"{SIG}17",
    ),
    "bullion.flow_weight": g(
        "net volume and the book's lean sway the bias more; trend counts less",
        "order flow counts for less; trend takes the share",
        f"{SIG}17",
    ),
    "bullion.oi_window_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}16"),
    "bullion.oi_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.oi_price_flat_pct": g(
        "more small price moves count as flat: fewer build-up readings",
        "tiny price moves already read as build-up or unwinding",
        f"{SIG}16",
    ),
    "bullion.oi_unwind_factor": g(
        "covering and unwinding count nearly as much as new positions",
        "covering and unwinding count for less; 0 ignores them",
        f"{SIG}16",
    ),
    "bullion.flow_window_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}16"),
    "bullion.flow_trades_full": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.flow_book_minutes": g(
        "the book's usual lean is averaged over longer: a change stands out for longer",
        "a shorter baseline: only a sudden change in the lean counts",
        f"{SIG}16",
    ),
    "bullion.flow_book_full": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.restore_max_gap_minutes": g(
        "older recordings rebuild the OI and flow votes after a restart, across longer gaps",
        "only a recording right up to the restart is used; otherwise the votes warm up afresh",
        f"{SIG}16",
    ),
    "bullion.options_weight": g(
        "the MCX options count for more in the bullion bias, trend for less",
        "they count for less, trend for more",
        f"{SIG}17",
    ),
    "bullion.option_roll_days": g(
        "the options roll to the next series earlier before expiry",
        "they stay on the expiring series closer to its expiry",
        f"{SIG}16",
    ),
    "bullion.option_strike_window": g(
        "more strikes read: walls further out are seen, at more subscriptions",
        "fewer strikes read, closer to the price",
        f"{SIG}16",
    ),
    "bullion.option_recenter_strikes": g(
        "the options window follows the price less often",
        "it re-centres sooner as the price moves",
        f"{SIG}16",
    ),
    "bullion.option_pcr_strikes": g(
        "the put/call ratio sums more strikes, further from the price",
        "it sums only strikes near the price",
        f"{SIG}16",
    ),
    "bullion.option_window_minutes": g(
        "the options votes compare with longer ago: slower, steadier",
        "they compare with more recently: quicker, noisier",
        f"{SIG}16",
    ),
    "bullion.option_pcr_full_change": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.option_wall_full_strikes": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.option_skew_full_pts": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.gold_margin_pct": g(
        "a GOLD or GOLDM trade blocks more of the paper bank: fewer fit at once",
        "blocks less: more trades fit",
        f"{SPEC}29.1",
    ),
    "bullion.silver_margin_pct": g(
        "a SILVER or SILVERM trade blocks more of the paper bank: fewer fit at once",
        "blocks less: more trades fit",
        f"{SPEC}29.1",
    ),
    "bullion.delivery_days": g(
        "carried bullion trades are closed earlier before their contract ends",
        "they may be carried nearer the contract's end",
        f"{SPEC}28.7",
    ),
    "bullion.world_window_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}16"),
    "bullion.world_metal_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}16"),
    "bullion.world_price": g(None, None, f"{SIG}16"),
    "bullion.import_duty_pct": g(
        "the world price in rupees reads higher, so MCX looks cheaper against it",
        "it reads lower, so MCX looks dearer",
        f"{SPEC}23.3",
    ),
    **MACRO_GUIDE,
    **TREND_GUIDE,
}

BULLION_SECTION = ParamSection(
    "bullion",
    "Bullion",
    BullionParams,
    bullion_from_flat,
    BULLION_GUIDE,
    factor_scopes={c.upper(): f"factors.{c}" for c in CONTRACTS},
)
