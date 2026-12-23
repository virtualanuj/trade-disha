"""The MCX options votes for the bullion bias. Spec §25, signal.md §16.

Each compares the latest closed minute of a metal's options chain (`ChainMinute`, from
`market/chain.py`) with the one `option_window_minutes` before:

- `option_pcr`: put OI over call OI near the money. Read on its change, not its level:
  MCX's resting ratio is not NSE's. Puts written under the price read bullish.
- `option_walls`: the strike below the price with the most put OI (support) and the one
  above with the most call OI (resistance). Walls moving up read bullish; a close beyond
  the earlier wall is a full vote that way.
- `option_skew`: at-the-money call IV minus put IV. Calls bid up against puts reads bullish.

`pcr_at`, `walls_at` and `skew_at` are what the options panel shows, so the panel and the
votes cannot disagree.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tradedisha.bullion.market.chain import ChainMinute, StrikeMinute
from tradedisha.bullion.parameters import Bullion
from tradedisha.core.indicators import Group, IndicatorResult, clamp, warming
from tradedisha.core.market.candles import MINUTE_MS

GROUP: Group = "options"


@dataclass(frozen=True)
class Walls:
    """The strikes with the heaviest open interest either side of the price."""

    put: float | None  # support: the strike below the price with the most put OI
    put_oi: int | None
    call: float | None  # resistance: the strike above with the most call OI
    call_oi: int | None


def _atm(m: ChainMinute) -> int | None:
    if not m.strikes:
        return None
    return min(range(len(m.strikes)), key=lambda i: abs(m.strikes[i].strike - m.price))


def _near(m: ChainMinute, n: int) -> list[StrikeMinute]:
    i = _atm(m)
    return [] if i is None else list(m.strikes[max(0, i - n) : i + n + 1])


def pcr_at(m: ChainMinute, n: int) -> float | None:
    """Put OI over call OI on the strikes within `n` of ATM; a strike with no OI reading
    is left out. None without any call OI."""
    near = _near(m, n)
    calls = sum(s.call_oi for s in near if s.call_oi is not None)
    puts = sum(s.put_oi for s in near if s.put_oi is not None)
    return puts / calls if calls > 0 else None


def walls_at(m: ChainMinute) -> Walls:
    """The minute's support and resistance strikes; a side with no OI on it is None."""
    below = [s for s in m.strikes if s.strike < m.price and s.put_oi]
    above = [s for s in m.strikes if s.strike > m.price and s.call_oi]
    put = max(below, key=lambda s: s.put_oi or 0, default=None)
    call = max(above, key=lambda s: s.call_oi or 0, default=None)
    return Walls(
        put.strike if put else None,
        put.put_oi if put else None,
        call.strike if call else None,
        call.call_oi if call else None,
    )


def skew_at(m: ChainMinute) -> float | None:
    """Mean call IV minus put IV over ATM and one strike either side, where both are known."""
    gaps = [
        s.call_iv - s.put_iv for s in _near(m, 1) if s.call_iv is not None and s.put_iv is not None
    ]
    return sum(gaps) / len(gaps) if gaps else None


def window_ends(
    history: Sequence[ChainMinute], minutes: int
) -> tuple[ChainMinute, ChainMinute] | None:
    """`(earlier, latest)`: the last minute at least `minutes` before the latest, and the
    latest; None until both exist. The votes and the panel's OI change compare these two."""
    if not history:
        return None
    now = history[-1]
    target = now.minute_ts - minutes * MINUTE_MS
    earlier = [m for m in history if m.minute_ts <= target]
    return (earlier[-1], now) if earlier else None


def _ends(
    history: Sequence[ChainMinute], name: str, p: Bullion
) -> tuple[ChainMinute, ChainMinute] | IndicatorResult:
    """The window's two ends; warming until both exist."""
    need = p.option_window_minutes
    ends = window_ends(history, need)
    if ends is not None:
        return ends
    if not history:
        return warming(name, GROUP, need, 0)
    have = (history[-1].minute_ts - history[0].minute_ts) // MINUTE_MS
    return warming(name, GROUP, need, int(have))


def _no_data(name: str, note: str) -> IndicatorResult:
    return IndicatorResult(name, GROUP, 0.0, note, "warming")


def option_pcr(history: Sequence[ChainMinute], p: Bullion) -> IndicatorResult:
    """The change in near-the-money PCR over the window; a rise of `option_pcr_full_change`
    is a full bullish vote."""
    name = "option_pcr"
    ends = _ends(history, name, p)
    if isinstance(ends, IndicatorResult):
        return ends
    then, now = ends
    a, b = pcr_at(then, p.option_pcr_strikes), pcr_at(now, p.option_pcr_strikes)
    if a is None or b is None:
        return _no_data(name, "PCR: no option OI yet")
    d = b - a
    way = "up" if d > 0 else "down" if d < 0 else "unchanged"
    change = f"{way} {abs(d):.2f}" if d else way
    return IndicatorResult(
        name,
        GROUP,
        clamp(d / p.option_pcr_full_change),
        f"PCR {b:.2f}, {change} in {p.option_window_minutes} min",
        value={"pcr": round(b, 4), "pcr_change": round(d, 4)},
    )


def _strikes(n: float) -> str:
    size = abs(n)
    return f"{size:g} {'strike' if size == 1 else 'strikes'}"


def option_walls(history: Sequence[ChainMinute], p: Bullion) -> IndicatorResult:
    """How far both walls moved over the window, in strikes; a price beyond the earlier wall
    is a full vote that way."""
    name = "option_walls"
    ends = _ends(history, name, p)
    if isinstance(ends, IndicatorResult):
        return ends
    then, now = ends
    a, b = walls_at(then), walls_at(now)
    if a.put is None or a.call is None or b.put is None or b.call is None:
        return _no_data(name, "OI walls: no put OI below or call OI above the price yet")
    note = (
        f"support {b.put:,.0f} (put OI {b.put_oi:,}), "
        f"resistance {b.call:,.0f} (call OI {b.call_oi:,})"
    )
    value: dict[str, float] = {"put_wall": b.put, "call_wall": b.call}
    if now.price > a.call:
        return IndicatorResult(name, GROUP, 1.0, f"{note} · broke above {a.call:,.0f}", value=value)
    if now.price < a.put:
        return IndicatorResult(name, GROUP, -1.0, f"{note} · broke below {a.put:,.0f}", value=value)
    # the two walls' moves summed, so both up `option_wall_full_strikes` is a full vote
    step = now.step or 1.0
    moved = ((b.put - a.put) + (b.call - a.call)) / step
    if moved:
        mean = moved / 2
        note += f" · walls {'up' if mean > 0 else 'down'} {_strikes(mean)}"
    score = clamp(moved / (2 * p.option_wall_full_strikes))
    return IndicatorResult(name, GROUP, score, note, value={**value, "moved": moved / 2})


def option_skew(history: Sequence[ChainMinute], p: Bullion) -> IndicatorResult:
    """The change in ATM call-minus-put IV over the window, in IV points; a rise of
    `option_skew_full_pts` is a full bullish vote."""
    name = "option_skew"
    ends = _ends(history, name, p)
    if isinstance(ends, IndicatorResult):
        return ends
    then, now = ends
    a, b = skew_at(then), skew_at(now)
    if a is None or b is None:
        return _no_data(name, "IV skew: no call and put IV at the money yet")
    d = b - a
    lead = f"call IV {b:.1f} pts over put" if b >= 0 else f"put IV {-b:.1f} pts over call"
    return IndicatorResult(
        name,
        GROUP,
        clamp(d / p.option_skew_full_pts),
        f"{lead}, {d:+.1f} in {p.option_window_minutes} min",
        value={"skew": round(b, 3), "skew_change": round(d, 3)},
    )


def bullion_option_indicators(history: Sequence[ChainMinute], p: Bullion) -> list[IndicatorResult]:
    """The three votes, in order."""
    return [option_pcr(history, p), option_walls(history, p), option_skew(history, p)]
