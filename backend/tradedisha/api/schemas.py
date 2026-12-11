"""Response models shared by REST and WebSocket."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class FeedHealthOut(BaseModel):
    state: str
    last_tick_ts: int | None
    tick_age_ms: int | None
    reconnects: int
    subscribed: int
    provider: str


class BannerOut(BaseModel):
    """The one thing the trader must know before trusting the screen."""

    code: str  # login_missing | login_expired | feed_not_started | feed_gap | holiday | ...
    level: str  # info | error
    since_ms: int | None = None


class BullionStatusOut(BaseModel):
    """MCX session state for the BULLION tab. Display only: it never gates trading."""

    status: str  # live | stale | closed | holiday
    since_ms: int | None = None  # when prices went stale


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    milestone: int
    market_status: str
    now_ms: int
    auth: str
    feed: FeedHealthOut
    replay_day: str | None
    feed_live: bool = False
    banner: BannerOut | None = None
    bullion: BullionStatusOut | None = None
    serves_frontend: bool = False


class InstrumentOut(BaseModel):
    instrument_key: str
    trading_symbol: str
    instrument_type: str
    expiry: str | None
    strike: float | None
    lot_size: int


class StrikePairOut(BaseModel):
    strike: float
    ce: InstrumentOut
    pe: InstrumentOut


class ResolvedIndexOut(BaseModel):
    index: str
    spot: InstrumentOut
    future: InstrumentOut
    options_expiry: str
    is_expiry_day: bool
    strike_step: float
    atm: float
    lot_size: int
    strikes: list[StrikePairOut]


class HopOut(BaseModel):
    hop: str
    n: int
    p50: float
    p95: float
    p99: float
    max: float


class MetricsResponse(BaseModel):
    last_1m: list[HopOut]
    last_15m: list[HopOut]


class MarketLatencyIn(BaseModel):
    """The browser's samples for one market's frames (enhancement 43)."""

    out_to_recv_ms: list[float] = []
    recv_to_paint_ms: list[float] = []


class ClientLatencyIn(BaseModel):
    """Per-minute summary posted by the browser: NSE's `tick` frames at the top level, MCX's
    `bullion` and US's `quotes` frames (those a tick of theirs set off) under their names."""

    out_to_recv_ms: list[float]
    recv_to_paint_ms: list[float]
    mcx: MarketLatencyIn = MarketLatencyIn()
    us: MarketLatencyIn = MarketLatencyIn()


class IndexPrices(BaseModel):
    index: str
    spot_ltp: float | None
    spot_ts: int | None
    fut_ltp: float | None
    fut_ts: int | None


class LegOut(BaseModel):
    ltp: float | None
    chg_pct: float | None
    oi: int | None
    oi_chg_open: int | None
    oi_chg_min: int | None
    iv: float | None
    buildup: str


class ChainRowOut(BaseModel):
    strike: float
    ce: LegOut
    pe: LegOut


class ChainOut(BaseModel):
    index: str
    expiry: str
    step: float
    atm: float
    spot: float | None
    pcr: float | None
    max_pain: float | None
    total_ce_oi: int
    total_pe_oi: int
    oi_baseline: str
    max_abs_oi_chg: int
    updated_ts: int | None
    rows: list[ChainRowOut]


class HeadlineOut(BaseModel):
    heading: str
    summary: str | None
    link: str | None
    published_ts: int
    symbols: list[str]


class NewsOut(BaseModel):
    """The Headlines panel (spec §6.7): in `hello` and the `news` frame."""

    status: Literal["needs_login", "loading", "ok", "error"]
    error: str | None
    fetched_at: int | None
    items: list[HeadlineOut]
    # each listed stock's indices ("NIFTY", "BANKNIFTY"), for the colour of its chip
    stock_indices: dict[str, list[str]]


class RawTickOut(BaseModel):
    """One tick as its provider decoded it, for the Data drawer's Broker ticks tab (`/ws/raw`).

    Every field of `feed.provider.Tick` (`None`: the feed did not send it), the backend's
    receive time, and the instrument's name and group as the drawer shows and filters them.
    """

    key: str
    name: str  # trading symbol, or the key when there is none
    group: str  # the index (spot, future and its options), MCX, ETF, Macro, US or Other
    ts: int  # exchange time, epoch ms
    t_in: int  # when the backend received it, epoch ms
    ltp: float
    ltq: int | None
    volume: int | None
    oi: int | None
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    bid_qty5: int | None
    ask_qty5: int | None
    tbq: int | None
    tsq: int | None
    atp: float | None
    iv: float | None
    delta: float | None
    close_prev: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
