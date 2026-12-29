"""Process settings: values that need a restart and are not about the signal algorithm.

Each package declares the keys it reads, as a model built on `CoreSettings`
(`NseSettings`, `BullionSettings`, `UpstoxSettings`, ...), and the app's settings are one
object of a class composed from the models of the packages it loads
(`core:appsettings.py`), so a package's code types its settings as its own model. All keys
are `TRADEDISHA_<FIELD>`. Each field's docstring is its help in the generated
`.env.example`. Tunable signal parameters are not here: they are versioned in the database
(spec §14.2), and `config/<section>/params.toml` only seeds a database that lacks the section.
"""

from __future__ import annotations

import os
from datetime import time
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PREFIX = "TRADEDISHA_"
# backend/packages/core/src/tradedisha/core/config.py: the repository is six folders up,
# the home folder in development
REPO_ROOT = Path(__file__).resolve().parents[6]

FeedProviderName = Literal["synthetic", "replay", "upstox"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def home_dir() -> Path:
    """The home folder: `TRADEDISHA_HOME` from the real environment (it says where the
    `.env` files are, so it cannot come from them), else the repository."""
    raw = os.environ.get(f"{ENV_PREFIX}HOME")
    return Path(raw).expanduser().resolve() if raw else REPO_ROOT


class CoreSettings(BaseSettings):
    """Core's process settings, and the base of every package's model."""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX, extra="ignore", use_attribute_docstrings=True
    )

    home: Path = REPO_ROOT
    """The home folder (`.env`, `config/`, `data/`); relative paths resolve against it.
    Set it in the real environment only: the `.env` files are in it."""

    app: str = "full"
    """The app this process runs (full, nse, shares or bullion, of those installed): the
    markets loaded and the connections opened. Several run together as a list with commas
    (nse,bullion); full is every app, so it is never in a list."""

    bind_host: str = "127.0.0.1"
    """The address the server listens on."""
    bind_port: int = 8000
    """The port the server listens on."""
    open_bind: bool = False
    """Start on an address other machines can reach with `sign_in` off, which the app
    otherwise refuses: there any website that points a name at this machine can use the app
    from the owner's browser. Only where nothing else reaches the port, such as a container
    whose port is published to this machine alone."""
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    """Pages on other origins allowed to call the API and open its sockets (the Vite dev
    server). Behind a proxy with `sign_in` off, the proxy's address goes here."""
    frontend_url: str = "http://localhost:5173"
    """Where a login sends the browser back to when the backend does not serve the page."""
    frontend_dist: Path = Path("frontend/dist")
    """The built web app, served by the backend when `serve_frontend` is on."""
    serve_frontend: bool = False
    """Serve the built web app from the backend (`make start` sets this)."""
    reload: bool = True
    """Restart the dev server when backend code changes."""
    updates_file: Path = Path("updates.json")
    """Where whatever deploys the app writes what it knows of its updates: what runs, what is
    available, the last ones. With no such file the app shows no updates."""
    requests_dir: Path = Path("requests")
    """Where the app leaves an upgrade or a rollback asked for from the page, for whatever
    deploys it to carry out. The app itself replaces nothing."""
    build: str = ""
    """Which build of the app this is, set by a bundle's `run.sh`. An open page that was
    served by another build reloads itself. Empty when run from source."""

    sign_in: bool = False
    """Ask everyone to sign in with a name and the 6-digit code of their authenticator app: for
    a server on the internet. Off, whoever opens the page can use the app. On, it needs a
    user: `make user-new` writes this and the next key for a server."""
    users: dict[str, SecretStr] = {}
    """Users to add to the database at the start, a name and an authenticator key each, as
    `make user-new` writes them. Each key is taken once: a user removed since stays removed."""

    data_dir: Path = Path("data")
    """Instrument files and other downloads."""
    log_dir: Path = Path("data/logs")
    """The app's rotating log file, `tradedisha-<app>.log`."""
    log_level: LogLevel = "INFO"
    """The least severe level logged."""
    log_levels: dict[str, LogLevel] = {}
    """A level per package over `log_level`, e.g. {"upstox":"DEBUG"}; a key that is not a
    package names a library's logger (httpx)."""
    db_path: Path = Path("data/tradedisha.sqlite")
    """The database. Keep live recordings apart from synthetic ones (`data/live.sqlite`):
    both use the same instrument keys. A replay reads the same file."""
    backup_dir: Path = Path("data/backups")
    """Where the books' daily backup goes: a copy of the database file (not of the recorded
    file beside it, `<name>.recorded.sqlite`), one file a day. On this machine by default;
    name a folder on another disk to survive this one."""
    backup_keep_days: int = Field(default=14, ge=0)
    """How many days' backups are kept; 0 takes none."""
    backup_minutes: int = Field(default=60, ge=1)
    """How often the day's backup is taken again while the app runs, in minutes: what a lost
    disk can cost at most."""
    move_market_data: bool = True
    """Move each finished day's ticks and bias minutes out of the database into day files
    (`<name>.days/` beside it, a tenth of the size), once a day; they are read from there.
    Off, every day stays in the database. Never in a replay."""
    move_market_data_time: time = time(8, 0)
    """When the days before today are moved, IST; an app started later moves them at its
    start. A time saved in Admin → Config (`storage.move_time`) is used in place of this
    one."""
    day_files_memory_mb: int = Field(default=256, ge=64)
    """The most memory DuckDB takes to read the day files, in MB, and as much again to write
    a day's."""
    news_stocks_file: Path = Path("config/core/news-stocks.txt")
    """The stocks whose headlines are shown (at most 30)."""

    feed_provider: FeedProviderName = "synthetic"
    """synthetic, replay or upstox (live; log in from the top bar once a day)."""
    exchange_feed: str = "upstox"
    """On the live feed, the connector bound to the exchange feed (NSE, MCX, NCD)."""
    spot_metals: str = "ctrader"
    """On the live feed, the connector bound to spot gold and silver; empty leaves it
    unbound."""
    metal_futures: str = "coinbase"
    """On the live feed, the connector bound to the world's gold and silver futures; empty
    leaves it unbound."""
    enforce_signal_hours: bool | None = None
    """Whether market hours gate signals, paper trades and the banner; unset: yes, unless
    the feed is synthetic."""
    risk_free_rate: float = 0.065
    """The annual risk-free rate for Greeks computed when the feed has none."""

    synthetic_ticks_per_second: float = 2.0
    """The synthetic feed's tick rate."""
    synthetic_seed: int | None = None
    """A fixed seed for a repeatable synthetic walk; unset, a new walk each start."""
    synthetic_trend_per_tick: float = 0.0
    """Synthetic drift in strike steps per spot tick (to exercise re-centring); 0 is
    mean-reverting."""
    synthetic_mcx: bool = True
    """Walk MCX bullion and the macro contracts on the synthetic feed too, from generated
    contracts."""

    replay_date: str | None = None
    """The day a replay plays (YYYY-MM-DD); unset, the latest recorded."""
    replay_speed: float = 1.0
    """A replay's speed as a multiple of real time; 0 is as fast as possible."""
    replay_from: time | None = None
    """The IST time from which a replay keeps its speed (HH:MM); the hours before it are
    played as fast as possible, every tick of them. Unset, the whole day is at its speed."""
    replay_follow: Path | None = None
    """A database another app is recording into, for a replay of today that goes on: what is
    recorded is played flat out, then each tick as it is written. It is only read, and has to
    be on this machine."""
    replay_drop: list[str] = []
    """Fault injection: IST time ranges whose ticks a replay withholds, e.g.
    ["10:05:00-10:07:30"]."""
    replay_bullion: bool = False
    """Also replay the day's `bullion_ticks` (MCX, currency, crude, spot), with the bullion
    desk on them. Off by default, as MCX trades until 23:30; the bullion app always
    does."""

    ws_tick_hz: float = 20.0
    """The most price frames per second per index or metal."""
    ws_chain_hz: float = 2.0
    """The most option-chain frames per second per index or metal."""

    @model_validator(mode="after")
    def _paths_from_home(self) -> CoreSettings:
        """A relative path means the home folder's, wherever the process starts from."""
        for name, field in type(self).model_fields.items():
            value = getattr(self, name)
            if field.annotation is Path and name != "home" and not _absolute(value):
                object.__setattr__(self, name, self.home / value)
        return self


def _absolute(p: Path) -> bool:
    return str(p) == ":memory:" or p.is_absolute()


def hours_enforced(settings: CoreSettings) -> bool:
    """Whether market hours gate signals, paper trades and the status banner.

    The synthetic feed ticks around the clock, so by default it ignores them.
    """
    if settings.enforce_signal_hours is not None:
        return settings.enforce_signal_hours
    return settings.feed_provider != "synthetic"


def settings_as[T: CoreSettings](settings: CoreSettings, model: type[T]) -> T:
    """`settings` as a package's own model: the app's class is composed from the models of
    the packages it loads, so a package of the app always finds its keys."""
    if not isinstance(settings, model):
        raise TypeError(f"the app's settings have no {model.__name__} keys")
    return settings


def own_fields(model: type[CoreSettings]) -> list[str]:
    """The fields a package's model declares itself (not those of the models below it)."""
    inherited: set[str] = set()
    for base in model.__mro__[1:]:
        if isinstance(base, type) and issubclass(base, BaseSettings):
            inherited |= set(base.model_fields)
    return [n for n in model.model_fields if n not in inherited]
