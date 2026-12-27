"""The bullion trading pipeline in one place (spec §26): bias -> signals -> paper trades.

Built by `Session` once the MCX contracts are loaded. It runs on the MCX clock and on
bullion liveness, never on NSE's, and it shares only the stores and the listener lists
(so the existing `bias`, `signal` and `paper_trade` frames carry bullion too).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import replace

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.engine.signals import BullionSignalEngine
from tradedisha.bullion.engine.trade_rules import bullion_rules
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import MarketClock
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import BookSpec, Price, Trading
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.market.candles import MINUTE_MS


class BullionDesk:
    """Wires bullion bias, signals and paper trades together and drives them on the MCX
    clock. Signals and trades are gated on bullion liveness (`feed_live`), not NSE's."""

    def __init__(  # noqa: PLR0913 -- injected collaborators
        self,
        *,
        tracker: BullionTracker,
        clock: MarketClock,
        params: Callable[[], BullionParams],
        trading: Trading,
        conn: sqlite3.Connection,
        feed_live: Callable[[], bool],
        max_late_ms: int,
        enforce_hours: bool,
        price: Callable[[str], Price | None],
        last_recorded: Callable[[str, int], Price | None] | None = None,
        hold: Callable[[SubscriptionChange], None] | None = None,
        on_bias: Callable[[BiasComputed], None] | None = None,
        on_signal: Callable[[Signal], None] | None = None,
        config_version: Callable[[], int | None] | None = None,
        macro: Callable[[int], list[IndicatorResult]] | None = None,
        world: Callable[[str, int], list[IndicatorResult]] | None = None,
        options: Callable[[str, int], list[IndicatorResult]] | None = None,
        events: Sequence[UsEvent] = (),
    ) -> None:
        """`events` are the US data releases that pause bullion signals and entries.
        Construction attaches the bias engine to the tracker's candle builder."""
        self._clock = clock
        self._candles = tracker.candles
        self._on_bias_out = on_bias
        self.bias = BullionBiasEngine(
            tracker=tracker,
            params=params,
            conn=conn,
            on_bias=self._on_bias,
            macro=macro,
            world=world,
            options=options,
            hours=clock.hours_text(),
        )
        rules = bullion_rules(clock.close_time)
        self.signals = BullionSignalEngine(
            rules=rules,
            tracker=tracker,
            clock=clock,
            params=params,
            conn=conn,
            feed_live=feed_live,
            max_late_ms=max_late_ms,
            enforce_hours=enforce_hours,
            on_signal=on_signal,
            config_version=config_version,
            events=events,
        )
        # the same rule on the readings above the entry ceiling alone: recorded, never offered
        self.ceiling_signals = BullionSignalEngine(
            rules=rules,
            tracker=tracker,
            clock=clock,
            params=params,
            conn=conn,
            feed_live=feed_live,
            max_late_ms=max_late_ms,
            enforce_hours=enforce_hours,
            on_signal=on_signal,
            config_version=config_version,
            events=events,
            above_ceiling=True,
        )
        self.book = trading.open_book(
            BookSpec(
                rules=replace(rules, entry_block=self.signals.trade_block),
                clock=clock,
                params=params,
                signals=self.signals,
                price=price,
                feed_live=feed_live,
                enforce_hours=enforce_hours,
                last_recorded=last_recorded,
                hold=hold,
            )
        )
        self.bias.attach()
        self.eval_lags_ms: list[int] = []  # since the last `housekeeping` call

    def _on_bias(self, b: BiasComputed) -> None:
        """A contract's new bias, in order: note how late it ran, let signals fire or end,
        flag opposed trades, then send it on."""
        now = self._clock.now_ms()
        self.eval_lags_ms.append(now - (b.minute_ts + MINUTE_MS))
        self.signals.on_bias(b, now)
        self.ceiling_signals.on_bias(b, now)
        self.book.on_bias(b)
        if self._on_bias_out:
            self._on_bias_out(b)

    def on_tick(self, st: StampedTick) -> None:
        """Bullion ticks also close the minutes the market clock says have ended and run
        due evaluations, so a fast replay times them exactly as live did: a contract that
        does not trade into the next minute is still worked out at its offset, not at its
        own next tick, long after it was due. Housekeeping covers a quiet market."""
        now = self._clock.now_ms()
        self._candles.flush_stale(now)
        self.bias.run_due(now)
        self.book.on_tick(st)

    def housekeeping(self, now_ms: int) -> list[int]:
        """Twice a second: evaluate the minutes now due, lapse signals, square off.

        Returns how late each evaluation ran after its minute closed (the offset, roughly).
        """
        self.bias.run_due(now_ms)
        self.signals.tick(now_ms)
        self.ceiling_signals.tick(now_ms)
        self.book.tick(now_ms)
        lags, self.eval_lags_ms = self.eval_lags_ms, []
        return lags
