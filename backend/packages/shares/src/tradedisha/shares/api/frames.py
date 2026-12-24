"""The shares' frames on the main socket (spec §10.2): `shares`, the prices that moved, once
a second; `share_list`, the list when it changes; and their part of `hello`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.store.ticks import SHARE_PREFIX
from tradedisha.shares.api.shares import live_out, shares_out
from tradedisha.shares.market.part import SharesMarket

if TYPE_CHECKING:
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.market.session import Session


class SharesFrames(FrameSource):
    """The list's part of `/ws`. One share's every move goes on its own socket
    (`shares:api/watch.py`), so hundreds of shares never crowd the index's frames."""

    def _part(self) -> SharesMarket | None:
        return SharesMarket.of(self.hub.state.session)

    def attach(self, session: Session) -> None:
        part = SharesMarket.of(session)
        if part is not None:
            part.list_listeners.append(self._on_list)

    def on_tick(self, st: StampedTick) -> bool:
        return st.tick.key.startswith(SHARE_PREFIX)  # the tracker marks what moved

    def _on_list(self) -> None:
        self.hub.immediate(
            lambda: self.hub.frame(
                "share_list", shares_out(self._part()).model_dump(), t_src=None, t_in=None
            )
        )

    def every_second(self) -> None:
        part = self._part()
        if part is None or part.tracker is None:
            return
        rows = []
        for key in part.tracker.take_changed():
            share = part.share(key)
            if share is not None:
                rows.append(live_out(share.trading_symbol, part.tracker.states[key]))
        if rows:
            t_src = max((r.ts for r in rows if r.ts is not None), default=None)
            payload = [r.model_dump() for r in rows]
            self.hub.broadcast(self.hub.frame("shares", payload, t_src=t_src, t_in=None))

    def hello(self) -> dict[str, object]:
        return {"shares": shares_out(self._part()).model_dump()}
