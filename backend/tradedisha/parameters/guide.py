"""Fuller help for the Config editor: what raising and lowering each parameter does, and where
it is explained (enhancement 8c). The one-line help stays the field's `description` in
`model.py`; this adds to it.

Keys are field paths as `schema.describe()` yields them, with `*` for a data key (the index in
`signal.expiry_points.*.target`). A test checks every editable field has an entry and every
entry has a field, so a new tunable needs a line here. For a time, `higher` is later and
`lower` earlier. A choice has neither: its description names each option. `doc` is a section
of docs/signal.md or docs/spec.md.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    higher: str | None
    lower: str | None
    doc: str


def _g(higher: str | None, lower: str | None, doc: str) -> Guide:
    return Guide(higher, lower, doc)


SIG = "signal.md §"
SPEC = "spec.md §"

_SHARE_UP = "this group sways the bias more; the other groups count for less"
_SHARE_DOWN = "this group counts for less; the other groups sway the bias more"
_FULL_UP = "a bigger move is needed for a full vote: the vote is calmer and slower to reach ±1"
_FULL_DOWN = "a smaller move already gives a full vote: more sensitive, and noisier"
_WIN_UP = "a longer look-back: steadier, slower to notice a turn"
_WIN_DOWN = "a shorter look-back: quicker to react, more swayed by noise"

GUIDE: dict[str, Guide] = {
    # -- weights (signal.md §4) ------------------------------------------------------------
    "weights.trend": _g(_SHARE_UP, _SHARE_DOWN, f"{SIG}4"),
    "weights.oi": _g(_SHARE_UP, _SHARE_DOWN, f"{SIG}4"),
    "weights.premium": _g(_SHARE_UP, _SHARE_DOWN, f"{SIG}4"),
    "weights.expiry_oi_weight_factor": _g(
        "OI keeps more of its weight on expiry day, when its readings are distorted by closing",
        "OI counts for less on expiry day; trend and premium take its share",
        f"{SIG}4",
    ),
    "weights.macro": _g(
        "the dollar, rupee, crude and gold sway the bias more; the three main groups shrink",
        "macro counts for less; 0 leaves it out of the bias entirely",
        f"{SIG}4",
    ),
    # -- bias thresholds (signal.md §6) ----------------------------------------------------
    "bias.entry_threshold": _g(
        "fewer signals, only on stronger, clearer bias; some moves are entered later or missed",
        "more signals, earlier in a move, with more false starts",
        f"{SIG}6.2",
    ),
    "bias.setup_threshold": _g(
        "the trigger rule waits for a stronger bias before watching order flow: fewer setups",
        "more setups for order flow to confirm, earlier in a move",
        f"{SIG}6.3",
    ),
    "bias.neutral_band": _g(
        "more minutes read Neutral, and an active signal is reversed sooner as the bias fades",
        "fewer Neutral minutes; an active signal survives a weaker bias before reversing",
        f"{SIG}8",
    ),
    "bias.rearm_hysteresis": _g(
        "after a signal ends, the bias must fall back further before the same side fires again",
        "a quicker repeat in the same direction; 0 means no wait at all",
        f"{SIG}6.5",
    ),
    # -- trend (signal.md §3.1) ------------------------------------------------------------
    "trend.ema_fast": _g(
        "the fast average lags more: fewer, later crossovers", _WIN_DOWN, f"{SIG}3.1"
    ),
    "trend.ema_slow": _g(
        "the slow average follows the bigger trend; needs more bars to warm up",
        "closer to the fast average: the vote flips more often",
        f"{SIG}3.1",
    ),
    "trend.ema_k": _g(
        "a small EMA gap already scores near ±1: sharper, more on/off",
        "the vote grows gently with the gap; it takes a wide gap to score fully",
        f"{SIG}3.1",
    ),
    "trend.vwap_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.1"),
    "trend.supertrend_period": _g(
        "ATR over more minutes: a steadier line, fewer flips", _WIN_DOWN, f"{SIG}3.1"
    ),
    "trend.supertrend_mult": _g(
        "the line trails further away: fewer flips, later",
        "the line hugs the price: more flips, earlier and noisier",
        f"{SIG}3.1",
    ),
    "trend.supertrend_ramp_bars": _g(
        "a fresh flip takes longer to count fully: fewer whipsaw signals, later ones",
        "a fresh flip counts fully sooner; 1 means at once",
        f"{SIG}3.1",
    ),
    # -- OI (signal.md §3.2) ---------------------------------------------------------------
    "oi.pcr_strike_range": _g(
        "the put-call ratio covers more strikes: broader, slower to change",
        "only strikes near ATM: more about today's action, jumpier",
        f"{SIG}3.2",
    ),
    "oi.pcr_centre": _g(
        "a PCR must be higher to read bullish: the vote leans bearish",
        "a lower PCR already reads bullish: the vote leans bullish",
        f"{SIG}3.2",
    ),
    "oi.pcr_full_dev": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.2"),
    "oi.oi_change_strike_range": _g(
        "the build-up vote reads more strikes: broader, includes less-traded ones",
        "only strikes nearest ATM, where most trading is",
        f"{SIG}3.2",
    ),
    "oi.maxpain_drift_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}3.2"),
    "oi.maxpain_full_steps": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.2"),
    # -- premium (signal.md §3.3) ----------------------------------------------------------
    "premium.premium_roc_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}3.3"),
    "premium.premium_roc_full_spread": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.3"),
    "premium.iv_change_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}3.3"),
    "premium.iv_full_change": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.3"),
    "premium.confirmation_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}3.3"),
    "premium.divergence_score": _g(
        "closer to 0: a divergence between premiums and spot matters less",
        "towards -1: a divergence pulls harder against the move",
        f"{SIG}3.3",
    ),
    # -- order flow (signal.md §5, §6.3) ---------------------------------------------------
    "flow.window_seconds": _g(
        "the flow score is smoother and slower to turn", _WIN_DOWN, f"{SIG}5"
    ),
    "flow.trigger_score": _g(
        "the trigger rule needs heavier buying or selling: fewer, surer trigger signals",
        "lighter flow is enough: more trigger signals, earlier",
        f"{SIG}6.3",
    ),
    "flow.hold_seconds": _g(
        "flow must agree for longer: fewer signals from a brief burst, slightly later entries",
        "fires on a shorter burst; 0 fires the moment the score crosses",
        f"{SIG}6.3",
    ),
    "flow.w_fut_book": _g(
        "orders waiting in the futures book count more", "the book counts less", f"{SIG}5"
    ),
    "flow.w_fut_trades": _g(
        "trades actually done in the future count more", "futures trades count less", f"{SIG}5"
    ),
    "flow.w_options": _g(
        "ATM call against put flow counts more", "option flow counts less", f"{SIG}5"
    ),
    # -- signal (signal.md §6-§10) ---------------------------------------------------------
    "signal.signal_ttl_seconds": _g(
        "a signal waits longer to be traded, perhaps at a price that has moved on",
        "a signal lapses sooner if not acted on",
        f"{SIG}8",
    ),
    "signal.target_pct": _g(
        "a further target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}7",
    ),
    "signal.stop_pct": _g(
        "closer to 0: a tighter stop, smaller losses but stopped out more often",
        "more negative: a wider stop, more room, bigger losses when hit",
        f"{SIG}7",
    ),
    "signal.levels": _g(None, None, f"{SIG}7"),
    "signal.atr_period": _g(
        "a slower ATR: levels follow the day's pace, not the last few minutes",
        "a faster ATR: levels follow the last few minutes",
        f"{SIG}7",
    ),
    "signal.atr_stop_mult": _g(
        "a wider stop: fewer stops on ordinary spikes, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often by noise",
        f"{SIG}7",
    ),
    "signal.reward_risk": _g(
        "a further target for the same stop: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}7",
    ),
    "signal.atr_min_stop_pct": _g(
        "a quiet market still gets a wider stop",
        "a quiet market's stop can sit closer",
        f"{SIG}7",
    ),
    "signal.atr_max_stop_pct": _g(
        "a fast market's stop may sit further away: bigger losses when hit",
        "a fast market's stop is capped closer: smaller losses, stopped out more often",
        f"{SIG}7",
    ),
    "signal.expiry_points.*.target": _g(
        "a further expiry-day target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}7",
    ),
    "signal.expiry_points.*.stop": _g(
        "a wider expiry-day stop: more room, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often",
        f"{SIG}7",
    ),
    "signal.outcome_horizon_minutes": _g(
        "each signal is followed longer before it scores 'neither'",
        "a shorter yardstick: more signals end as 'neither'",
        f"{SIG}10",
    ),
    "signal.entry_mode": _g(None, None, f"{SIG}6"),
    "signal.max_spread_pct": _g(
        "trigger signals may fire into wider spreads, which cost more to enter",
        "only tight spreads: fewer trigger signals, cheaper entries",
        f"{SIG}6.3",
    ),
    "signal.last_signal_time": _g(
        "signals fire later into the afternoon, with less time before square-off",
        "signals stop earlier in the day",
        f"{SIG}6.4",
    ),
    "signal.last_signal_time_expiry": _g(
        "expiry-day signals fire later, when premiums decay and swing fastest",
        "expiry-day signals stop earlier",
        f"{SIG}6.4",
    ),
    # -- chain (spec.md §5.3) --------------------------------------------------------------
    "chain.strike_window": _g(
        "more strikes kept (not read yet: the process setting decides, spec §17)",
        "fewer strikes kept (not read yet)",
        f"{SPEC}5.3",
    ),
    "chain.recenter_strikes": _g(
        "the chain re-centres less often (not read yet: the process setting decides)",
        "re-centres more often (not read yet)",
        f"{SPEC}5.3",
    ),
    # -- paper trades and the bank (spec.md §10) -------------------------------------------
    "paper.square_off_time": _g(
        "index paper trades stay open later, nearer the 15:30 close",
        "index paper trades are closed earlier",
        f"{SPEC}10.1",
    ),
    "paper.cost_per_trade": _g(
        "paper P&L is charged more per trade", "paper P&L is charged less", f"{SPEC}10.2"
    ),
    "paper.lots": _g(
        "bigger index paper trades: P&L and money blocked scale up",
        "smaller trades",
        f"{SPEC}10.1",
    ),
    # -- trade hints (spec.md §10.6) ---------------------------------------------------------
    "hints.target_share": _g(
        "Book profit comes later, nearer the target", "Book profit comes sooner", f"{SPEC}10.6"
    ),
    "hints.stop_share": _g(
        "Cut loss comes later, nearer the stop", "Cut loss comes sooner", f"{SPEC}10.6"
    ),
    "hints.giveback_share": _g(
        "more of the best move may be given back before Book profit",
        "Book profit at a smaller give-back: quicker, and more often on noise",
        f"{SPEC}10.6",
    ),
    "hints.giveback_min_share": _g(
        "a give-back counts only after a bigger best move",
        "a give-back counts after a smaller best move: more hints near entry",
        f"{SPEC}10.6",
    ),
    "hints.square_off_minutes": _g(
        "the square-off hints start earlier", "the square-off hints start later", f"{SPEC}10.6"
    ),
    "bank.opening_balance": _g(
        "deposits the difference into the paper bank: room for more or bigger trades",
        "withdraws the difference: trades the bank cannot cover are refused",
        f"{SPEC}10.5",
    ),
    # -- bullion (signal.md §13) -----------------------------------------------------------
    "bullion.signals": _g(None, None, f"{SIG}13.6"),
    "bullion.entry_threshold": _g(
        "fewer bullion signals, only on a strong bias; some moves missed",
        "more bullion signals, earlier, with more false starts",
        f"{SIG}13.6",
    ),
    "bullion.neutral_band": _g(
        "more Neutral minutes, and an active bullion signal reverses sooner",
        "an active bullion signal survives a weaker bias",
        f"{SIG}13.8",
    ),
    "bullion.rearm_hysteresis": _g(
        "after a signal ends, the bias must fall back further before the same side fires again",
        "a quicker repeat in the same direction; 0 means no wait at all",
        f"{SIG}13.6",
    ),
    "bullion.signal_ttl_seconds": _g(
        "a bullion signal waits longer to be traded",
        "a bullion signal lapses sooner if not acted on",
        f"{SIG}13.8",
    ),
    "bullion.eval_offset_seconds": _g(
        "bullion runs further from the index minute close; its signals come a little later",
        "bullion runs nearer the minute close, closer to the index engines' busy moment",
        f"{SIG}13.5",
    ),
    "bullion.first_signal_time": _g(
        "bullion signals start later, after the opening swings",
        "bullion signals start earlier in the MCX day",
        f"{SIG}13.6",
    ),
    "bullion.last_signal_time": _g(
        "bullion signals fire later, with less time before square-off",
        "bullion signals stop earlier in the evening",
        f"{SIG}13.6",
    ),
    "bullion.square_off_time": _g(
        "bullion paper trades stay open later, nearer the MCX close",
        "bullion paper trades are closed earlier",
        f"{SIG}13.9",
    ),
    "bullion.target_pct": _g(
        "a further target: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}13.7",
    ),
    "bullion.stop_pct": _g(
        "a wider stop: more room, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often",
        f"{SIG}13.7",
    ),
    "bullion.levels": _g(None, None, f"{SIG}13.7"),
    "bullion.atr_period": _g(
        "a slower ATR: levels follow the day's pace, not the last few minutes",
        "a faster ATR: levels follow the last few minutes",
        f"{SIG}13.7",
    ),
    "bullion.atr_stop_mult": _g(
        "a wider stop: fewer stops on ordinary spikes, bigger losses when hit",
        "a tighter stop: smaller losses, stopped out more often by noise",
        f"{SIG}13.7",
    ),
    "bullion.reward_risk": _g(
        "a further target for the same stop: bigger wins, reached less often",
        "a nearer target: smaller wins, reached more often",
        f"{SIG}13.7",
    ),
    "bullion.atr_min_stop_pct": _g(
        "a quiet market still gets a wider stop",
        "a quiet market's stop can sit closer",
        f"{SIG}13.7",
    ),
    "bullion.atr_max_stop_pct": _g(
        "a fast market's stop may sit further away: bigger losses when hit",
        "a fast market's stop is capped closer: smaller losses, stopped out more often",
        f"{SIG}13.7",
    ),
    "bullion.gold_lots": _g("bigger GOLD paper trades", "smaller GOLD trades", f"{SIG}13.9"),
    "bullion.goldm_lots": _g("bigger GOLDM paper trades", "smaller GOLDM trades", f"{SIG}13.9"),
    "bullion.silver_lots": _g("bigger SILVER paper trades", "smaller SILVER trades", f"{SIG}13.9"),
    "bullion.silverm_lots": _g(
        "bigger SILVERM paper trades", "smaller SILVERM trades", f"{SIG}13.9"
    ),
    "bullion.event_pause_before_minutes": _g(
        "signals pause earlier before each US data release",
        "a shorter pause before; 0 with the 'after' value at 0 means no pause",
        f"{SIG}13.6",
    ),
    "bullion.event_pause_after_minutes": _g(
        "signals stay paused longer through the whipsaw after a release",
        "signals resume sooner after a release",
        f"{SIG}13.6",
    ),
    "bullion.event_end_waiting": _g(None, None, f"{SIG}13.8"),
    "bullion.event_block_trades": _g(None, None, f"{SIG}13.9"),
    "bullion.macro_weight": _g(
        "the dollar, rupee, the other metal and the US ETFs sway the bullion bias more; trend "
        "counts less",
        "other markets count for less; trend takes the share",
        f"{SIG}13.4",
    ),
    "bullion.oi_weight": _g(
        "the future's OI build-up sways the bias more; trend counts less",
        "OI counts for less; trend takes the share",
        f"{SIG}13.4",
    ),
    "bullion.flow_weight": _g(
        "net volume and the book's lean sway the bias more; trend counts less",
        "order flow counts for less; trend takes the share",
        f"{SIG}13.4",
    ),
    "bullion.oi_window_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}13.3"),
    "bullion.oi_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.oi_price_flat_pct": _g(
        "more small price moves count as flat: fewer build-up readings",
        "tiny price moves already read as build-up or unwinding",
        f"{SIG}13.3",
    ),
    "bullion.oi_unwind_factor": _g(
        "covering and unwinding count nearly as much as new positions",
        "covering and unwinding count for less; 0 ignores them",
        f"{SIG}13.3",
    ),
    "bullion.flow_window_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}13.3"),
    "bullion.flow_trades_full": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.flow_book_minutes": _g(
        "the book's usual lean is averaged over longer: a change stands out for longer",
        "a shorter baseline: only a sudden change in the lean counts",
        f"{SIG}13.3",
    ),
    "bullion.flow_book_full": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.restore_max_gap_minutes": _g(
        "older recordings rebuild the OI and flow votes after a restart, across longer gaps",
        "only a recording right up to the restart is used; otherwise the votes warm up afresh",
        f"{SIG}13.3",
    ),
    "bullion.options_weight": _g(
        "the MCX options count for more in the bullion bias, trend for less",
        "they count for less, trend for more",
        f"{SIG}13.4",
    ),
    "bullion.option_roll_days": _g(
        "the options roll to the next series earlier before expiry",
        "they stay on the expiring series closer to its expiry",
        f"{SIG}13.3",
    ),
    "bullion.option_strike_window": _g(
        "more strikes read: walls further out are seen, at more subscriptions",
        "fewer strikes read, closer to the price",
        f"{SIG}13.3",
    ),
    "bullion.option_recenter_strikes": _g(
        "the options window follows the price less often",
        "it re-centres sooner as the price moves",
        f"{SIG}13.3",
    ),
    "bullion.option_pcr_strikes": _g(
        "the put/call ratio sums more strikes, further from the price",
        "it sums only strikes near the price",
        f"{SIG}13.3",
    ),
    "bullion.option_window_minutes": _g(
        "the options votes compare with longer ago: slower, steadier",
        "they compare with more recently: quicker, noisier",
        f"{SIG}13.3",
    ),
    "bullion.option_pcr_full_change": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.option_wall_full_strikes": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.option_skew_full_pts": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "bullion.cost_fixed_per_lot": _g(
        "bullion paper P&L is charged more per lot", "charged less", f"{SIG}13.9"
    ),
    "bullion.cost_pct_of_value": _g(
        "bullion paper P&L is charged more on the value traded", "charged less", f"{SIG}13.9"
    ),
    "bullion.gold_margin_pct": _g(
        "a GOLD or GOLDM trade blocks more of the paper bank: fewer fit at once",
        "blocks less: more trades fit",
        f"{SPEC}10.5",
    ),
    "bullion.silver_margin_pct": _g(
        "a SILVER or SILVERM trade blocks more of the paper bank: fewer fit at once",
        "blocks less: more trades fit",
        f"{SPEC}10.5",
    ),
    # -- headlines (spec.md §6.7) ----------------------------------------------------------
    "news.poll_seconds": _g(
        "headlines are fetched less often: fewer calls to Upstox, later news",
        "fresher headlines, more calls to Upstox",
        f"{SPEC}6.7",
    ),
    # -- macro (signal.md §3.4) ------------------------------------------------------------
    "macro.window_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}3.4"),
    "macro.max_age_seconds": _g(
        "an older macro price still counts; a shut market's last move lingers in the bias",
        "a macro price drops out sooner when its market goes quiet",
        f"{SIG}3.4",
    ),
    "macro.usdinr_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.4"),
    "macro.crude_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.4"),
    "macro.gold_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.4"),
    "macro.gift_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}3.4"),
    "macro.gift_fade_minutes": _g(
        "the overnight gap keeps a say for longer after the open",
        "the gap's vote fades out sooner",
        f"{SIG}3.4",
    ),
    "macro.gift_direction": _g(None, None, f"{SIG}3.4"),
    "macro.us_window_minutes": _g(_WIN_UP, _WIN_DOWN, f"{SIG}13.3"),
    "macro.us_metal_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "macro.us_dollar_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "macro.us_real_yield_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "macro.us_miners_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
    "macro.world_metal_full_pct": _g(_FULL_UP, _FULL_DOWN, f"{SIG}13.3"),
}


def _matches(pattern: str, path: str) -> bool:
    p, q = pattern.split("."), path.split(".")
    return len(p) == len(q) and all(a in ("*", b) for a, b in zip(p, q, strict=True))


def guide_for(path: str) -> Guide | None:
    """The guide for a field path; `*` in a key matches any one part (a data key)."""
    found = GUIDE.get(path)
    if found is not None:
        return found
    return next((g for k, g in GUIDE.items() if "*" in k and _matches(k, path)), None)
