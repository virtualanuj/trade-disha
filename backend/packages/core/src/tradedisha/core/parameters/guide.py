"""Fuller help for the Config editor: what raising and lowering each parameter does, and where
it is explained. The one-line help stays the field's `description`; this adds
to it.

Each module gives the guide for its own section (`ParamSection.guide`), keyed by the field's
path in the section (`trend.ema_fast`), with `*` for a data key (the index in
`signal.expiry_points.*.target`). A test checks every editable field has an entry and every
entry has a field, so a new tunable needs a line in its module's guide. For a time,
`higher` is later and `lower` earlier. A choice has neither: its description names each
option. `doc` is a section of docs/signal.md or docs/spec.md. Here: core's own section's
entries, the trend group's (every market has one) and the phrases the modules share.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    higher: str | None
    lower: str | None
    doc: str


def g(higher: str | None, lower: str | None, doc: str) -> Guide:
    return Guide(higher, lower, doc)


SIG = "signal.md §"
SPEC = "spec.md §"

SHARE_UP = "this group sways the bias more; the other groups count for less"
SHARE_DOWN = "this group counts for less; the other groups sway the bias more"
FULL_UP = "a bigger move is needed for a full vote: the vote is calmer and slower to reach ±1"
FULL_DOWN = "a smaller move already gives a full vote: more sensitive, and noisier"
WIN_UP = "a longer look-back: steadier, slower to notice a turn"
WIN_DOWN = "a shorter look-back: quicker to react, more swayed by noise"

CORE_GUIDE: dict[str, Guide] = {
    # -- headlines (spec.md §12) ----------------------------------------------------------
    "news.poll_seconds": g(
        "headlines are fetched less often: fewer calls to Upstox, later news",
        "fresher headlines, more calls to Upstox",
        f"{SPEC}12",
    ),
    # -- the recorded data (spec.md §9.4) ---------------------------------------------------
    "storage.move_time": g(
        "the earlier days are moved later in the day",
        "the earlier days are moved earlier in the day",
        f"{SPEC}9.4",
    ),
}

# every market's `trend` group (signal.md §4.1)
TREND_GUIDE: dict[str, Guide] = {
    # -- trend (signal.md §4.1) ------------------------------------------------------------
    "trend.ema_fast": g(
        "the fast average lags more: fewer, later crossovers", WIN_DOWN, f"{SIG}4.1"
    ),
    "trend.ema_slow": g(
        "the slow average follows the bigger trend; needs more bars to warm up",
        "closer to the fast average: the vote flips more often",
        f"{SIG}4.1",
    ),
    "trend.ema_k": g(
        "a small EMA gap already scores near ±1: sharper, more on/off",
        "the vote grows gently with the gap; it takes a wide gap to score fully",
        f"{SIG}4.1",
    ),
    "trend.vwap_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}4.1"),
    "trend.supertrend_period": g(
        "ATR over more minutes: a steadier line, fewer flips", WIN_DOWN, f"{SIG}4.1"
    ),
    "trend.supertrend_mult": g(
        "the line trails further away: fewer flips, later",
        "the line hugs the price: more flips, earlier and noisier",
        f"{SIG}4.1",
    ),
    "trend.supertrend_ramp_bars": g(
        "a fresh flip takes longer to count fully: fewer whipsaw signals, later ones",
        "a fresh flip counts fully sooner; 1 means at once",
        f"{SIG}4.1",
    ),
}


def _matches(pattern: str, path: str) -> bool:
    p, q = pattern.split("."), path.split(".")
    return len(p) == len(q) and all(a in ("*", b) for a, b in zip(p, q, strict=True))


def guide_for(guide: Mapping[str, Guide], path: str) -> Guide | None:
    """The entry for a field's path in its section; `*` in a key matches any one part (a
    data key)."""
    found = guide.get(path)
    if found is not None:
        return found
    return next((v for k, v in guide.items() if "*" in k and _matches(k, path)), None)
