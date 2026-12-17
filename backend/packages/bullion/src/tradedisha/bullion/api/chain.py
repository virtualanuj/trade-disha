"""The MCX options panel: a metal's chain as the `bullion_chain` frame (E53). Spec §12.2.

Display only. The PCR, walls and skew come from the same helpers the votes use
(`indicators/bullion_options.py`), so the panel and the Evidence table agree.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from tradedisha.bullion.indicators.options import pcr_at, skew_at, walls_at, window_ends
from tradedisha.bullion.market.chain import ChainMinute, MetalChain, StrikeMinute, feed_iv_pct
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.app_state import AppState


class OptionSideOut(BaseModel):
    ltp: float | None
    oi: int | None
    oi_chg: int | None  # over the window
    iv: float | None


class OptionRowOut(BaseModel):
    strike: float
    call: OptionSideOut
    put: OptionSideOut


class BullionChainOut(BaseModel):
    """A metal's MCX options panel: the window's strikes live, and the summary (PCR,
    skew, walls) read from the last closed minute, with changes over `window_minutes`."""

    metal: str  # GOLD or SILVER: a mini's tab shows its metal's
    expiry: date | None
    underlying_symbol: str | None  # the future the series is on (its key if no tab trades it)
    price: float | None
    atm: float | None
    step: float | None
    minute_ts: int | None  # the last closed minute the summary reads
    pcr: float | None
    pcr_change: float | None
    skew: float | None
    call_wall: float | None
    put_wall: float | None
    window_minutes: int
    rows: list[OptionRowOut]
    updated_ts: int | None  # the last option tick


def _side(
    chain: MetalChain,
    key: str,
    last: StrikeMinute | None,
    then: StrikeMinute | None,
    *,
    call: bool,
) -> OptionSideOut:
    """One side of a strike: price and OI from its latest tick, the OI change since the
    window's start minute (`then`), and the feed's IV, else the last closed minute's
    (Black-76 from its premium when the feed sent none)."""
    t = chain.latest(key)
    oi = t.oi if t is not None else None
    live_iv = feed_iv_pct(t)
    minute_iv = (last.call_iv if call else last.put_iv) if last is not None else None
    before = (then.call_oi if call else then.put_oi) if then is not None else None
    return OptionSideOut(
        ltp=t.ltp if t is not None else None,
        oi=oi,
        oi_chg=oi - before if oi is not None and before is not None else None,
        iv=live_iv if live_iv is not None else minute_iv,
    )


def _by_strike(m: ChainMinute | None) -> dict[float, StrikeMinute]:
    return {s.strike: s for s in m.strikes} if m is not None else {}


def bullion_chain_out(
    chain: MetalChain, p: BullionParams, underlying_symbol: str | None
) -> BullionChainOut:
    """The panel for one metal's chain. `underlying_symbol` names the future the series is
    on; None falls back to its instrument key."""
    b = p.bullion
    series = chain.series
    history = chain.history(2**62)  # every closed minute: no upper bound
    last = history[-1] if history else None
    ends = window_ends(history, b.option_window_minutes)
    then = ends[0] if ends is not None else None
    last_rows, then_rows = _by_strike(last), _by_strike(then)
    price = chain.price
    atm = (
        min(chain.window, key=lambda x: abs(x.strike - price)).strike
        if chain.window and price is not None
        else None
    )
    pcr = pcr_at(last, b.option_pcr_strikes) if last is not None else None
    pcr_then = pcr_at(then, b.option_pcr_strikes) if then is not None else None
    walls = walls_at(last) if last is not None else None
    return BullionChainOut(
        metal=chain.metal,
        expiry=series.expiry if series else None,
        underlying_symbol=underlying_symbol or (series.underlying_key if series else None),
        price=price,
        atm=atm,
        step=series.step if series else None,
        minute_ts=last.minute_ts if last is not None else None,
        pcr=pcr,
        pcr_change=pcr - pcr_then if pcr is not None and pcr_then is not None else None,
        skew=skew_at(last) if last is not None else None,
        call_wall=walls.call if walls else None,
        put_wall=walls.put if walls else None,
        window_minutes=b.option_window_minutes,
        rows=[
            OptionRowOut(
                strike=x.strike,
                call=_side(
                    chain,
                    x.ce.instrument_key,
                    last_rows.get(x.strike),
                    then_rows.get(x.strike),
                    call=True,
                ),
                put=_side(
                    chain,
                    x.pe.instrument_key,
                    last_rows.get(x.strike),
                    then_rows.get(x.strike),
                    call=False,
                ),
            )
            for x in chain.window
        ],
        updated_ts=chain.last_tick_ts,
    )


def all_bullion_chains(state: AppState) -> list[BullionChainOut]:
    """Every metal's chain, its future named by the tab that trades it."""
    b = BullionMarket.of(state.session)
    chains = b.chains if b is not None else None
    if b is None or chains is None:
        return []
    symbols: dict[str, str] = {}
    if b.tracker is not None:
        for c in b.tracker.contracts.values():
            symbols[c.near.instrument_key] = c.near.trading_symbol
            if c.next is not None:
                symbols[c.next.instrument_key] = c.next.trading_symbol
    p = state.session.params().section(BullionParams)
    return [
        bullion_chain_out(c, p, symbols.get(c.series.underlying_key) if c.series else None)
        for c in chains.chains.values()
    ]
