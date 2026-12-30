"""Upstox as a connection: the login, the market-data socket, the
REST calls and the instrument files behind core's protocols (`core:connections/sources.py`).

Upstox's quirks stay here: tick sizes in paise, weekly rows that do not trade, the live
price in a full quote's `ohlc.close`, placeholder prices on untraded days, a 401 read as
`LoginNeededError`. Market data and login only: there is no order code in this package.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx

from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import AuthState, ConnectorContext, LoginKind
from tradedisha.core.connections.sources import (
    InstrumentRequest,
    LoginNeededError,
    OptionSnapshot,
    Quote,
    Segment,
)
from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.days import MarketDay
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.core.market.news import Headline
from tradedisha.upstox.auth import AuthService
from tradedisha.upstox.config import UpstoxSettings
from tradedisha.upstox.feed.client import (
    SocketFactory,
    UpstoxProvider,
    fetch_ltp,
    fetch_news,
    fetch_quotes,
    open_socket,
    parse_news,
)
from tradedisha.upstox.instruments.margins import fetch_funded, fetch_margins
from tradedisha.upstox.instruments.master import UpstoxInstruments
from tradedisha.upstox.market.backfill import (
    fetch_52w_range,
    fetch_daily_candles,
    fetch_day_candles,
    fetch_days_candles,
    fetch_expired_minutes,
    fetch_expired_options,
    fetch_intraday_candles,
    fetch_option_chain,
)
from tradedisha.upstox.market.company import fetch_company_events
from tradedisha.upstox.market.holidays import fetch_market_days
from tradedisha.upstox.market.institutions import fetch_institution_days

REQUEST_TIMEOUT_S = 20.0
TEST_KEY = "NSE_INDEX|Nifty 50"  # whose price a token's test asks for

TOKEN_REFUSED = "Upstox refused the token: it is wrong, or was ended there"


@dataclass(frozen=True)
class Check:
    """One part of a token's test, and Upstox's answer in words."""

    ok: bool
    detail: str


class UpstoxConnection:
    """One app's Upstox: a login, one market-data socket at a time, and its REST calls on
    one client, so a start's dozens of requests share their connections."""

    name = "upstox"
    label = "Upstox"

    def __init__(
        self,
        auth: AuthService,
        data_dir: Path,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.auth = auth
        self.files = UpstoxInstruments(data_dir, transport=transport)
        self.transport = transport  # tests fake Upstox's REST
        self.socket_factory: SocketFactory = open_socket  # tests fake the socket
        self.switching = asyncio.Lock()  # one change of login at a time (`api/admin.py`)
        self._client: httpx.AsyncClient | None = None

    @classmethod
    def open(cls, ctx: ConnectorContext) -> UpstoxConnection:
        s = ctx.settings
        auth = AuthService(
            required=s.feed_provider == "upstox",
            settings=settings_as(s, UpstoxSettings),
            conn=ctx.conn,
            events=ctx.events,
            now_ms=ctx.now_ms,
            transport=ctx.transport,
        )
        return cls(auth, s.data_dir, transport=ctx.transport)

    # -- the connection --------------------------------------------------------------

    def auth_state(self) -> AuthState:
        return self.auth.state()

    def login_kind(self) -> LoginKind:
        return "token" if self.auth.method == "analytics" else "daily"

    def open_stream(self) -> UpstoxProvider:
        """The socket reads the token afresh on every (re)connect, so a new login is
        picked up by itself; a rejected one marks the login expired."""
        return self._stream(lambda: self.auth.token, self.auth.mark_expired)

    def _stream(
        self, token: Callable[[], str | None], on_unauthorized: Callable[[], Awaitable[None]]
    ) -> UpstoxProvider:
        return UpstoxProvider(
            token=token,
            on_unauthorized=on_unauthorized,
            transport=self.transport,
            socket_factory=self.socket_factory,
        )

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        return None  # neither login can be refreshed: the trader brings a new one

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    # -- the login --------------------------------------------------------------------

    def logged_in(self) -> bool:
        return self.auth.token is not None

    async def mark_expired(self) -> None:
        await self.auth.mark_expired()

    async def try_token(self, token: str) -> tuple[Check, Check]:
        """Whether Upstox takes `token` for prices and for the live stream, which it can
        refuse apart. The stream is opened on a socket of its own and closed at once."""
        try:
            async with httpx.AsyncClient(
                transport=self.transport, timeout=REQUEST_TIMEOUT_S
            ) as client:
                price = (await fetch_ltp(client, token, [TEST_KEY]))[TEST_KEY]
            prices = Check(True, f"NIFTY 50 at {price:,.2f}")
        except LoginNeededError:
            prices = Check(False, TOKEN_REFUSED)
        except httpx.HTTPError as exc:
            prices = Check(False, f"Could not reach Upstox: {type(exc).__name__}")
        except RuntimeError as exc:
            prices = Check(False, str(exc))

        refused = False

        async def on_unauthorized() -> None:
            nonlocal refused
            refused = True

        stream = self._stream(lambda: token, on_unauthorized)
        await stream.connect()
        h = stream.health()
        await stream.close()
        if h.state == "connected":
            return prices, Check(True, "Opened")
        if refused:
            return prices, Check(False, TOKEN_REFUSED)
        if h.limited:
            return prices, Check(
                False,
                "Upstox refused the stream (HTTP 403): it does not take this token for live"
                " prices, or too many of this account's streams are open",
            )
        return prices, Check(False, "The stream did not open; the reason is in Admin → Logs")

    def _rest(self) -> tuple[httpx.AsyncClient, str]:
        token = self.auth.token
        if token is None:
            raise LoginNeededError("Upstox login required")
        return self._http(), token

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(transport=self.transport, timeout=REQUEST_TIMEOUT_S)
        return self._client

    # -- instruments ------------------------------------------------------------------

    async def instruments(
        self, day: date, requests: Sequence[InstrumentRequest]
    ) -> list[Instrument]:
        return await self.files.instruments(day, requests)

    def recorded(self, day: date, requests: Sequence[InstrumentRequest]) -> list[Instrument] | None:
        return self.files.recorded(day, requests)

    def recorded_days(self, segment: Segment) -> list[date]:
        return self.files.recorded_days(segment)

    def copy_day(self, source_day: date, day: date, to_dir: Path) -> bool:
        return self.files.copy_day(source_day, day, to_dir)

    def forget(self, day: date, holding: Collection[Segment]) -> list[str]:
        return self.files.forget(day, holding)

    async def intraday_margins(self, day: date) -> dict[str, float]:
        return await fetch_margins(self.files.data_dir, day, self.transport)

    async def funded_margins(self, day: date) -> dict[str, float]:
        return await fetch_funded(self.files.data_dir, day, self.transport)

    # -- candles, quotes, chains, news --------------------------------------------------

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        client, token = self._rest()
        return await fetch_intraday_candles(client, token, key, before_ms=before_ms)

    async def day(self, key: str, day: date) -> list[Candle]:
        client, token = self._rest()
        return await fetch_day_candles(client, token, key, day)

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        client, token = self._rest()
        return await fetch_days_candles(client, token, key, first, last, expired_on=expired_on)

    async def daily(self, key: str, first: date, last: date) -> list[Candle]:
        client, token = self._rest()
        return await fetch_daily_candles(client, token, key, first, last)

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        client, token = self._rest()
        return await fetch_52w_range(client, token, key, today, traded_only=traded_only)

    async def ltp(self, keys: list[str]) -> dict[str, float]:
        client, token = self._rest()
        return await fetch_ltp(client, token, keys)

    async def quotes(self, keys: list[str]) -> dict[str, Quote]:
        client, token = self._rest()
        return await fetch_quotes(client, token, keys)

    async def snapshot(self, underlying_key: str, expiry: date) -> dict[str, OptionSnapshot]:
        client, token = self._rest()
        return await fetch_option_chain(client, token, underlying_key, expiry)

    async def expired_options(self, underlying_key: str, expiry: date) -> list[Instrument]:
        client, token = self._rest()
        return await fetch_expired_options(client, token, underlying_key, expiry)

    async def expired_minutes(
        self, key: str, expiry: date, first: date, last: date
    ) -> list[HistCandle]:
        client, token = self._rest()
        return await fetch_expired_minutes(client, token, key, expiry, first, last)

    async def headlines(self, stocks: Mapping[str, str]) -> list[Headline]:
        client, token = self._rest()
        return parse_news(await fetch_news(client, token, list(stocks)), stocks)

    # -- the institutions -----------------------------------------------------------------

    async def institution_days(self, first: date, last: date) -> list[InstitutionDay]:
        client, token = self._rest()
        return await fetch_institution_days(client, token, first, last)

    # -- company events -----------------------------------------------------------------

    async def company_events(self, key: str) -> list[CompanyEvent]:
        client, token = self._rest()
        return await fetch_company_events(client, token, key.partition("|")[2])

    # -- holidays -----------------------------------------------------------------------

    async def market_days(self) -> list[MarketDay]:
        return await fetch_market_days(self._http())
