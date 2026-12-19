"""Bullion's part of the signals API: what an active signal's paper trade would open.
Spec §26."""

from __future__ import annotations

from pydantic import BaseModel

from tradedisha.bullion.engine.desk import BullionDesk
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.tracker import CONTRACTS
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.signal_common import Gate, LiveLevels, Signal


class TradeOut(BaseModel):
    """What a bullion signal's paper trade would open now (E28): the full future or its
    mini, with that contract's default lots."""

    contract: str  # GOLD, GOLDM, SILVER, SILVERM
    trading_symbol: str
    lots: int
    qty: int


def _desk(state: AppState) -> BullionDesk | None:
    b = BullionMarket.of(state.session)
    return b.desk if b is not None else None


def trade_out(state: AppState, s: Signal) -> TradeOut | None:
    """An active bullion signal's trade as configured; None for an ended signal, or a
    configured mini that is not loaded."""
    desk = _desk(state)
    if not s.is_active or desk is None:
        return None
    c = desk.signals.trade_contract(s)
    if c is None:
        return None
    lots = state.params.params.section(BullionParams).bullion.lots_for(c.product)
    return TradeOut(
        contract=c.product, trading_symbol=c.trading_symbol, lots=lots, qty=c.lot_size * lots
    )


class BullionSignals:
    """The metals' signals (`SignalPart`), run by the bullion desk."""

    def owns(self, index: str) -> bool:
        return index in CONTRACTS

    def active(self, state: AppState) -> list[Signal]:
        desk = _desk(state)
        return list(desk.signals.active.values()) if desk else []

    def gates(self, state: AppState) -> list[Gate]:
        desk = _desk(state)
        return list(desk.signals.gates.values()) if desk else []

    def live(self, state: AppState, s: Signal) -> LiveLevels | None:
        desk = _desk(state)
        return desk.signals.live(s) if desk else None

    def extras(self, state: AppState, s: Signal) -> dict[str, dict[str, object] | None]:
        trade = trade_out(state, s)
        return {"trade": trade.model_dump() if trade is not None else None}
