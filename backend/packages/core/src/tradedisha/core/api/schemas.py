"""Response models shared by REST and WebSocket."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from tradedisha.core.clock import MarketStatus


class FeedHealthOut(BaseModel):
    """The provider's socket: connecting, connected or disconnected. `tick_age_ms` is the
    market clock less the last tick's time (in a replay, the recorded day's clock)."""

    state: str
    last_tick_ts: int | None
    tick_age_ms: int | None
    reconnects: int
    subscribed: int
    provider: str
    # the broker refused the socket: too many open (its connection limit), so the feed
    # stays down until another app or browser tab lets go of one
    limited: bool = False


class ConnectionOut(BaseModel):
    """A connection a role is bound to (`core:connections/connector.py`): its stream's state
    (connecting, connected, disconnected; idle while none is open) and its login."""

    name: str
    roles: list[str]
    state: str
    auth: str
    subscribed: int
    reconnects: int
    limited: bool


class BannerOut(BaseModel):
    """The one thing the trader must know before trusting the screen."""

    # login_missing | login_expired | token_missing | token_expired | feed_not_started |
    # feed_gap | no_instruments | holiday | ...
    code: str
    level: str  # info | error
    since_ms: int | None = None


class BullionStatusOut(BaseModel):
    """MCX session state for the BULLION tab. Display only: it never gates trading."""

    status: str  # live | stale | closed | holiday
    since_ms: int | None = None  # when prices went stale
    # lines of the US releases' file that could not be read: no pause for them (spec §25)
    release_errors: list[str] = []


class SharesStatusOut(BaseModel):
    """The shares' own session: live, stale (open, no prices), closed or holiday; None, with
    the reason, where they are not loaded."""

    status: str | None
    since_ms: int | None = None
    reason: str | None = None
    session: str | None = None  # of the shares with a closing auction (spec §30.5)


class NotMovedOut(BaseModel):
    """One day (ISO) of one table still in the database; both None: the whole move failed."""

    day: str | None
    table: str | None
    error: str


class OpsAlertOut(BaseModel):
    """One thing for the admin to do (`level` alert) or to know (info), in the Ops pane
    (spec §8.4): `reason` is disk_full,
    not_writable, memory, mismatch, stopped or other; `free_bytes` is the disk's when the
    move ended, and the next try is at the first look from `retry_ms` on."""

    level: str
    reason: str
    failed: list[NotMovedOut]
    folder: str
    free_bytes: int | None
    at_ms: int
    retry_ms: int


class BackupFailedOut(BaseModel):
    """The books' last backup failed, for the admin to see to in the Ops pane (spec §8.3):
    `reason` is disk_full, not_writable, damaged, one_file or other; `newest_ms` is when the
    newest backup in `folder` was made (None: there is none), and the next try is at
    `retry_ms`."""

    reason: str
    error: str
    folder: str
    free_bytes: int | None
    newest_ms: int | None
    at_ms: int
    retry_ms: int


class MovedOut(BaseModel):
    """One day (ISO) of one table now in its day file."""

    day: str
    table: str
    rows: int


class MoveDoneOut(BaseModel):
    """The last move of earlier days that went well, and what it moved."""

    at_ms: int
    moved: list[MovedOut]


class HealthResponse(BaseModel):
    """`/health`, the `health` frame and `hello`'s health. `market_status` and `now_ms` are
    the market clock's (in replay, the recorded day's); `feed_live` is NSE ticks arriving
    (spec §4); `auth` is not_required, missing, valid or expired, and `login` how that
    login is made: daily (in the browser) or token (a lasting one, saved in Admin);
    `ctrader` is cTrader's login: not_configured, missing, valid, expired or refused;
    `connections` the session's bound connections, empty before it starts."""

    status: str
    app: str  # the app it runs (`full`, `nse`, `bullion`): the page checks it is its own
    version: str
    market_status: str
    now_ms: int
    auth: str
    login: str = "daily"
    ctrader: str = "not_configured"
    feed: FeedHealthOut
    connections: list[ConnectionOut] = []
    replay_day: str | None
    feed_live: bool = False
    banner: BannerOut | None = None
    bullion: BullionStatusOut | None = None  # the bullion market's, where it is loaded
    shares: SharesStatusOut | None = None  # the shares market's, in an app that has it
    serves_frontend: bool = False
    build: str = ""  # the bundle's build; a page of another reloads itself (spec §2.5)
    update: str = "none"  # none, available, upgrading or failed (spec §2.6)
    modules: list[str] = []  # the app's markets, in its order
    alerts: list[OpsAlertOut] = []  # what the admin has to see to; empty when all is well
    backup_failed: BackupFailedOut | None = None  # None: the last backup was good, or none is due
    move_done: MoveDoneOut | None = None  # None: nothing moved since the app started


class InstrumentOut(BaseModel):
    """An instrument as the page needs it; `expiry` is an ISO date, None for the spot."""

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
    """An index's instruments for the day: spot, future, the options expiry and the strike
    window around `atm`, a call and a put per strike."""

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
    """One latency hop's percentiles over a window, in ms; MCX and US hops are suffixed
    `_mcx` / `_spot` / `_shares`."""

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
    """The browser's samples for one market's frames."""

    out_to_recv_ms: list[float] = []
    recv_to_paint_ms: list[float] = []


class ClientLatencyIn(BaseModel):
    """Per-minute summary posted by the browser: NSE's `tick` frames at the top level, MCX's
    `bullion` and spot's `quotes` frames (those a tick of theirs set off) under their names."""

    out_to_recv_ms: list[float]
    recv_to_paint_ms: list[float]
    mcx: MarketLatencyIn = MarketLatencyIn()
    shares: MarketLatencyIn = MarketLatencyIn()
    spot: MarketLatencyIn = MarketLatencyIn()


class LegOut(BaseModel):
    """A call or put of one chain row. `chg_pct` is since the first price this session,
    `oi_chg_open` since the session's OI baseline, `oi_chg_min` since the last minute's
    close; `buildup` is read from the last closed minute."""

    ltp: float | None
    chg_pct: float | None
    oi: int | None
    oi_chg_open: int | None
    oi_chg_min: int | None
    iv: float | None
    buildup: str
    # the feed's greeks, for one unit of the option (spec §18.2)
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None
    rho: float | None


class ChainRowOut(BaseModel):
    strike: float
    ce: LegOut
    pe: LegOut


class ChainOut(BaseModel):
    """An index's option chain over its strike window. `oi_baseline` is "partial" when OI
    change is measured from app start, not the market open; `max_abs_oi_chg` scales the
    OI change bars."""

    index: str
    expiry: str
    # the options expiry after this one, which the page can show instead; None on the
    # next expiry's own chain, and when there is none
    next_expiry: str | None = None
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
    """The Headlines panel (spec §11): in `hello` and the `news` frame."""

    status: Literal["needs_login", "loading", "ok", "error"]
    error: str | None
    fetched_at: int | None
    items: list[HeadlineOut]
    # each listed stock's indices ("NIFTY"), for the colour of its chip
    stock_indices: dict[str, list[str]]


class RawTickOut(BaseModel):
    """One tick as its provider decoded it, for Live Feeds' Broker ticks tab (`/ws/raw`).

    Every field of `feed.provider.Tick` (`None`: the feed did not send it), the backend's
    receive time, the connection it came on, and the instrument's name and group as the drawer
    shows and filters them.
    """

    key: str
    name: str  # trading symbol, or the key when there is none
    group: str  # the index (spot, future and its options), MCX, Macro, a connector's or Other
    source: str  # the connection it came on: a connector's name, or synthetic or replay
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
    gamma: float | None
    theta: float | None
    vega: float | None
    rho: float | None
    close_prev: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
    depth: list[tuple[float, int, float, int]] | None  # a share's book: bid, qty, ask, qty
    # a share's auction while one is on (spec §30.5): the price it would trade at, how many, and
    # the price its limits are reckoned from
    iep: float | None
    ieq: int | None
    ref_price: float | None


class QuoteOut(BaseModel):
    """A market-wide rate on the rates strip: SENSEX from NSE, the world
    spot prices (XAUUSD, XAGUSD) from bullion."""

    name: str
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    updated_ts: int | None
    # the top bar's tickers: spot only; None for SENSEX
    day_high: float | None = None
    day_low: float | None = None
    ago_5m: float | None = None


class DisclaimerPointOut(BaseModel):
    """One point of the disclaimer: its title, and what it means."""

    title: str
    text: str


class DisclaimerOut(BaseModel):
    """The day's disclaimer (spec §9.5) and whether it has been accepted."""

    day: str  # ISO, the IST date
    title: str
    intro: str  # said first, above the points
    points: list[DisclaimerPointOut]
    accepted: bool


class DisclaimerIn(BaseModel):
    """Accepting it is said outright: an empty body, or `false`, is refused."""

    accepted: Literal[True]


class SessionOut(BaseModel):
    """Whether people sign in here (spec §9.6), and whose browser this is; None: nobody's yet."""

    sign_in: bool
    name: str | None


class SignInIn(BaseModel):
    name: str = Field(max_length=100)
    code: str = Field(max_length=32)


class CommitOut(BaseModel):
    """One commit of an update that is waiting."""

    commit: str
    title: str
    author: str
    at_ms: int


class RunningOut(BaseModel):
    """The release that runs: `version` is the last release's name and the commits past it."""

    release: str
    commit: str
    at_ms: int
    version: str


class UpdateOut(BaseModel):
    """An update that went live, and the titles of the commits it brought."""

    release: str
    commit: str
    at_ms: int
    titles: list[str]


class ChangelogSectionOut(BaseModel):
    """A section of the changelog: Unreleased, or a release with its date (ISO)."""

    name: str
    date: str | None
    text: str


class UpdateActionOut(BaseModel):
    """The last upgrade or rollback asked for from the page: running, or failed and why."""

    kind: str
    state: str
    at_ms: int
    message: str


class RollbackToOut(BaseModel):
    release: str
    commit: str


class UpdateRequestOut(BaseModel):
    """A request left and not yet taken up."""

    kind: str
    at_ms: int


class UpdatesOut(BaseModel):
    """What the app's deployment says of its updates (spec §2.6). `ahead`: commits that run
    and the source lacks, so no upgrade is offered; `migrates`: the update changes the
    database and cannot be rolled back."""

    checked_ms: int
    error: str | None
    running: RunningOut | None
    available: list[CommitOut]
    target: str | None
    ahead: int
    migrates: bool
    history: list[UpdateOut]
    changelog: list[ChangelogSectionOut]
    action: UpdateActionOut | None
    rollback: RollbackToOut | None


class AppInfoOut(BaseModel):
    """The App pane: which app this is, its build, and its updates where a deployment tells
    of them (`updates` None otherwise). `upgrade_refusal` and `rollback_refusal` say why the
    button cannot be pressed now; None when it can. `open_markets`: those a restart would
    leave a gap in, for the question the page asks first."""

    app: str
    markets: list[str]
    features: list[str]
    connectors: list[str]
    version: str
    build: str
    open_markets: list[str]
    updates: UpdatesOut | None
    pending: UpdateRequestOut | None
    upgrade_refusal: str | None
    rollback_refusal: str | None


class UpgradeIn(BaseModel):
    """The commit the pane showed: only that one is installed."""

    commit: str = Field(min_length=7, max_length=64, pattern=r"^[0-9a-f]+$")


class RollbackIn(BaseModel):
    release: str = Field(min_length=1, max_length=64, pattern=r"^[0-9A-Za-z._-]+$")


class UpOut(BaseModel):
    """What a browser not signed in may know of the app: that it runs."""

    status: str
    app: str
    market_status: MarketStatus  # the app's first market's
    open_markets: list[str]  # every market in its session or its pre-open
