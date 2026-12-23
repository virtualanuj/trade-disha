"""Bullion's frames on the main socket (spec §10.2): `bullion`, `bullion_chain` and
`bullion_candle`, the spot prices' share of `quotes`, and its part of `hello`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.bullion.api.chain import all_bullion_chains
from tradedisha.bullion.api.snapshot import all_bullion_candles, bullion_out, vwap_overlays
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.core.api.analysis import candle_out
from tradedisha.core.api.frames import FrameSource, Throttle
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.metrics.latency import hop

if TYPE_CHECKING:
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.engine.bias_common import BiasComputed
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.market.candles import Candle
    from tradedisha.core.market.session import Session

HELLO_MINUTES = 900  # of each contract's candles in `hello`


class BullionFrames(FrameSource):
    """Bullion's part of `/ws`: the metals' cards (`bullion`), closed candles, the MCX options and,
    through the hub, the world prices in `quotes`. Ticks only mark a frame due; `push` sends it."""

    def __init__(self, hub: WsHub) -> None:
        super().__init__(hub)
        self._dirty: int | None = None  # t_in of newest gold / silver tick
        self._last_push = 0.0
        self._futures: frozenset[str] = frozenset()  # the world futures last sent
        self._options_dirty: int | None = None  # t_in of newest MCX option tick
        self._last_options_push = 0.0
        # newest MCX tick since the last push: what in_to_out times
        self._mcx_t_in: int | None = None

    def _bullion(self) -> BullionMarket | None:
        return BullionMarket.of(self.hub.state.session)

    def attach(self, session: Session) -> None:
        b = BullionMarket.of(session)
        if b is not None:
            b.candle_listeners.append(self._on_candle)

    def on_tick(self, st: StampedTick) -> bool:
        """An MCX option, or the future it is written on, makes the options panel due;
        a contract the `bullion` frame; a spot symbol or a world future the `quotes`
        frame. A new day's futures make the `bullion` frame due too: it names them."""
        b = self._bullion()
        if b is None:
            return False
        key = st.tick.key
        if key in b.option_keys:
            self._options_dirty = st.t_in
        if key in b.keys:
            self._dirty = self._mcx_t_in = st.t_in
            return True
        if key in b.world_keys:
            self.hub.quotes_due(st.t_in, lat="spot")
            return True
        if key in b.futures_keys:
            self.hub.quotes_due(st.t_in)
            if b.futures_keys != self._futures:
                self._futures, self._dirty = b.futures_keys, st.t_in
            return True
        return False

    def _on_candle(self, metal: str, c: Candle) -> None:
        """A contract's minute closed: the candle with the day's VWAP through it (the builder
        has already kept it, so it is the last of `closed_candles`)."""
        b = self._bullion()
        tracker = b.tracker if b is not None else None
        day = tracker.closed_candles(metal) if tracker else [c]
        overlay = vwap_overlays(day or [c])[-1]
        payload = {
            "metal": metal,
            "candle": candle_out(c).model_dump(),
            "overlay": overlay.model_dump(),
        }
        frame = self.hub.frame("bullion_candle", payload, t_src=c.minute_ts, t_in=None)
        self.hub.immediate(frame)

    def push(self, th: Throttle, now: int) -> None:
        self._push_bullion(now, th.tick_ms)
        self._push_options(now, th.chain_ms)

    def _push_bullion(self, now: float, interval_ms: float) -> None:
        """The whole bullion snapshot in one frame, throttled like `tick`; display only."""
        t_in = self._dirty
        if t_in is None or now - self._last_push < interval_ms:
            return
        self._dirty = None
        self._last_push = now
        mcx_t_in, self._mcx_t_in = self._mcx_t_in, None
        body = bullion_out(self.hub.state)
        stamps = [m.updated_ts for m in body.metals if m.updated_ts is not None]
        payload = body.model_dump(mode="json")
        lat: str | None = "mcx" if mcx_t_in is not None else None
        t_src = max(stamps, default=None)
        self.hub.broadcast(self.hub.frame("bullion", payload, t_src=t_src, t_in=t_in, lat=lat))
        if mcx_t_in is not None:
            self.hub.state.latency.record(hop("in_to_out", "mcx"), epoch_ms_now() - mcx_t_in)

    def _push_options(self, now: float, interval_ms: float) -> None:
        """Every metal's MCX options in one `bullion_chain` frame, at most once a
        `ws_chain_hz` interval, like the option chain; display only."""
        t_in = self._options_dirty
        if t_in is None or now - self._last_options_push < interval_ms:
            return
        self._options_dirty = None
        self._last_options_push = now
        chains = all_bullion_chains(self.hub.state)
        stamps = [c.updated_ts for c in chains if c.updated_ts is not None]
        payload = [c.model_dump(mode="json") for c in chains]
        t_src = max(stamps, default=None)
        self.hub.broadcast(self.hub.frame("bullion_chain", payload, t_src=t_src, t_in=t_in))

    def hello(self) -> dict[str, object]:
        s = self.hub.state
        return {
            "bullion": bullion_out(s).model_dump(mode="json"),
            "bullion_chains": [c.model_dump(mode="json") for c in all_bullion_chains(s)],
            "bullion_candles": [x.model_dump() for x in all_bullion_candles(s, HELLO_MINUTES)],
        }

    def latest_bias(self) -> list[BiasComputed]:
        b = self._bullion()
        desk = b.desk if b is not None else None
        return list(desk.bias.latest.values()) if desk else []  # GOLD / SILVER

    def drop_pending(self) -> None:
        self._dirty = None
        self._options_dirty = None
        self._mcx_t_in = None
