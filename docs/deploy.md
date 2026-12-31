# Deploy TradeDisha

Where the app can run, and how each way is set up and looked after.

| Part | What it covers | State |
|---|---|---|
| 1 | The app and its deployment: what is the same everywhere | in use |
| 2 | Your own machine | in use |
| 3 | A cloud server | written, not yet tried |
| 4 | The Mac, opened from anywhere over Tailscale | written, not yet tried |
| 5 | The owner's live app on the Mac: its own home, releases, updates from the page | in use |

---

## Part 1: the app and its deployment

**The app is the same wherever it runs** (spec §2.4). A deployment sets the app's settings, may
put a proxy or a tunnel in front of it, and starts, stops or replaces its bundle. It never edits
the app, and the app never asks how it is deployed. So the ways below can be swapped, and a home
folder can move from one to another.

| | Your own machine (Part 2) | Cloud server (Part 3) | Tailscale (Part 4) | The live app (Part 5) |
|---|---|---|---|---|
| App | from source, or the bundle | the bundle | the bundle | the bundle, one per release |
| Home | the repository, or any folder | a folder on the server's data disk | as Part 5 | `~/apps/tradedisha` |
| In front of it | nothing | a proxy, for HTTPS | Tailscale, for HTTPS | nothing, or the server's proxy |
| `TRADEDISHA_SIGN_IN` | off, or on | on | on | off, or on; on behind the proxy |
| Kept running by | you | a service of the server's | as Part 5 | launchd |

### What a deployment works with

- **The bundle** (spec §2.3). `make build APP=<app>` writes `dist/<app>/`: the app's wheels, its
  page, its default `config/` files, `.env.example`, a `pyproject.toml` that pins every library
  to the repository's `uv.lock`, `MANIFEST`, a README and `run.sh`. It is code only. `./run.sh`
  needs uv on the machine, installs the libraries into the bundle's own `.venv`, and starts the
  app serving its own page. A list of apps (`nse,shares`) is one bundle, in `dist/nse-shares/`.
- **The home folder** holds the machine's state: `.env` (and `.env.<app>` over it for one app),
  `config/` and `data/` (both database files, the day files, backups, logs, instrument files).
  It is `TRADEDISHA_HOME`, read from the real environment only; a bundle's `run.sh` takes
  `~/tradedisha` without it, and the app run from source takes the repository. `run.sh` copies
  each default config file the home lacks and never overwrites one that is there. Replacing the
  bundle keeps the home.
- **One app per home at a time** (spec §2.3). The apps on a machine share its home's database,
  one after another. Nothing stops a second one, but two at once would record shared ticks twice
  and could undo each other's parameter saves. Machines never share a database.

### The settings a deployment sets

All are keys of the home's `.env` (spec §3.1; `.env.example` lists every key with its help).

| Key | Default | What it is for |
|---|---|---|
| `TRADEDISHA_APP` | `full` | The app that runs. A bundle's `run.sh` sets it to its own. |
| `TRADEDISHA_BIND_HOST`, `TRADEDISHA_BIND_PORT` | `127.0.0.1`, `8000` | Where the app listens. |
| `TRADEDISHA_SIGN_IN`, `TRADEDISHA_USERS` | off, none | Ask everyone for a name and an authenticator code (spec §9.6). `make user-new` writes both. |
| `TRADEDISHA_OPEN_BIND` | off | Start on an address other machines can reach with the sign-in off. Only where nothing else reaches the port, such as a container whose port is published to its own machine alone. |
| `TRADEDISHA_CORS_ORIGINS` | the Vite dev page | With the sign-in off, the address of a proxy or tunnel the page is opened by. |
| `TRADEDISHA_FEED_PROVIDER`, `TRADEDISHA_DB_PATH` | `synthetic`, `data/tradedisha.sqlite` | The live feed is `upstox`, with a database of its own (`data/live.sqlite`). |
| `TRADEDISHA_UPSTOX_REDIRECT_URI` | `http://127.0.0.1:8000/api/auth/callback` | For Upstox's daily login only: the address the login returns to, registered in the Upstox app exactly. The Analytics Token needs none (spec §13.4). |
| `TRADEDISHA_BACKUP_DIR`, `TRADEDISHA_BACKUP_KEEP_DAYS`, `TRADEDISHA_BACKUP_MINUTES` | `data/backups`, 14, 60 | The books' backup (spec §8.3). Name a folder on another disk to survive this one. |
| `TRADEDISHA_UPDATES_FILE`, `TRADEDISHA_REQUESTS_DIR` | `updates.json`, `requests` in the home | Where the app and an updater meet (spec §2.6, Part 5). |

### What the app does for any deployment

- **It refuses to start open.** On a `TRADEDISHA_BIND_HOST` other machines can reach with the
  sign-in off, the app does not start and the log says why (spec §9.7), unless
  `TRADEDISHA_OPEN_BIND` is set. With the sign-in on and no user, it does not start either. So
  others reach it through a proxy or a tunnel on the same machine, with the sign-in on.
- **It answers at any address.** The page calls the API at the address it was opened from. With
  the sign-in on, the app takes its own page to be the one at the `Host` it was asked by, so a
  proxy must pass on the `Host`, and the browser's address and scheme (`X-Forwarded-For`,
  `X-Forwarded-Proto`): wrong codes are counted against the visitor's address, and the cookie
  is marked `Secure` when the page is on HTTPS.
- **It says whether it may be stopped.** `/api/up` needs no sign-in and lists every open market
  in `open_markets`, holidays and special sessions included. A restart loses about 20 seconds of an
  open market's ticks, so a deployment asks first and keeps no market hours of its own.
- **Backend and page are one build** (spec §2.5). A page served by another build reloads itself
  when the new one answers.
- **The database follows the code, forwards only.** Pending migrations are applied when the app
  opens the database. A build older than the database refuses to open it, so a release is put
  back across a change to the database only together with the data from before it (spec §2.5).
- **It backs up its books** at its start and every hour, one file a day, into
  `TRADEDISHA_BACKUP_DIR`. Recorded ticks are not backed up.
- **The day's disclaimer** (spec §9.5) is accepted on the page, or from a terminal:
  `make accept`, or a bundle's `./run.sh accept` (`--yes` for a script).
- **It names no deployment.** The app's code, the page's and `scripts/build.sh` hold no name of
  a cloud, proxy or tunnel (`core:tests/test_boundaries.py` scans). What is a deployment's own
  goes in `deploy/`.

---

## Part 2: your own machine

Nothing to set up beyond the README's "Setup".

- `make dev` runs the backend with reload and the Vite page on `http://localhost:5173`.
- `make start` builds the working folder's bundle and runs it with the repository as its home, on
  the `.env`'s `TRADEDISHA_BIND_PORT` (8000 without one). `make start APP=nse` runs that app.
- A bundle anywhere else: copy `dist/<app>/` to a machine with uv and run `./run.sh`. Its home
  is `TRADEDISHA_HOME`, else `~/tradedisha`. To upgrade, stop the app, replace the folder and
  run it again.
- Nobody signs in, and the app listens on `127.0.0.1` only.

To keep a live app apart from the folder you develop in, see Part 5.

---

## Part 3: a cloud server

**Written, not yet tried.** No server has been set up. The repository has what the app needs for
one (the bundle, the sign-in, `make user-new`, `/api/up`, the proxy's configuration), and nothing that
creates a server, installs the proxy or a service on it, or ships a release to it: those steps are done
by hand, with the tools of your choice.

```
browser --HTTPS--> proxy :443 --> TradeDisha 127.0.0.1:8000 (sign-in; page, /api, /ws*)
                                             home: a folder on a data disk of its own
```

### What the server needs

- **Size:** 1 CPU and 1 GB of memory for the app (README, "System requirements"; `make bench-docker`
  finds the smallest container each app runs in, spec §12.6). Linux, with uv; uv installs
  Python 3.12.
- **Disk:** a data disk for the home, apart from the system's, so the history survives replacing
  the server. Size it from the README's growth figures; the shares' ticks are the largest part.
  Finished days are moved to day files, about a tenth of the size (spec §8.4).
- **A proxy** on the same machine that ends HTTPS and passes everything to `127.0.0.1:8000`,
  WebSockets included, with the `Host`, `X-Forwarded-For` and `X-Forwarded-Proto` headers. The
  app's port stays closed to other machines. `deploy/proxy/Caddyfile` does this with
  [Caddy](https://caddyserver.com/), the same file as on the Mac (Part 5): give it the domain in
  `TRADEDISHA_SITE`, point the domain at the server and open ports 80 and 443, and Caddy gets a
  public certificate by itself.
- **A service** that starts `run.sh` at boot and again after a crash, with `TRADEDISHA_HOME` set,
  and that waits for the data disk: started without it, the app would make a new, empty database.
- **Its own Upstox account**, on the Analytics Token (spec §13.4). The daily login also works:
  set `TRADEDISHA_UPSTOX_REDIRECT_URI` to `https://<domain>/api/auth/callback` and register the
  same address in the Upstox app.

### The sign-in

- The app asks for a name and the 6-digit code of an authenticator app, once a day, until
  midnight IST (spec §9.6), and closes `/api` and every socket to anyone else. The page's own
  files are open; they hold no data.
- **The first user is made before the server is**, on your own machine:
  `make user-new NAME=...` draws the QR code, checks a code from the phone, and writes the user
  and `TRADEDISHA_SIGN_IN=true` into `deploy/home.env`, which git ignores. That file is the start
  of the server's `.env`.
- **Later users**, on the server: `./run.sh user add NAME` in the bundle, with the server's
  `TRADEDISHA_HOME`. `user list`, `user reset NAME` (a lost phone) and `user remove NAME` do the
  rest.
- All users are equal: they share the paper trades, the bank and Admin.
- Signing in is no permission to share. Upstox's API policy bars showing its data to others, and
  Coinbase's market data is for your own use.

### Steps

1. On your own machine: `make user-new NAME=...`, then add to `deploy/home.env`
   `TRADEDISHA_FEED_PROVIDER=upstox`, `TRADEDISHA_DB_PATH=data/live.sqlite` and, while the US is
   on standard time, `TRADEDISHA_MCX_CLOSE=23:55`.
2. `make build` (or `make build APP=nse`, `APP=bullion`, `APP=shares`, or a list). Copy
   `dist/<app>/` to the server. The wheels are pure Python, and `run.sh` installs the libraries
   there.
3. On the server: make the home on the data disk, put `home.env` there as `.env` (mode 600), and
   set up the proxy and the service.
4. Start the service. `/api/up` answers with the app's name, and `/api/health` answers 401
   without a sign-in.
5. Open the page, sign in, accept the disclaimer, and paste the server account's Analytics Token
   in Admin → Upstox: Test, then Save. Enter the cTrader credentials in Admin → cTrader (not for
   `nse` or `shares`).

### Running it

- **A new version:** build the bundle, copy it beside the one that runs, and switch with one
  restart, once `/api/up` shows no open market. Keep the bundle before, to go back to, and with the
  app stopped copy the database's files and its day files folder first: once the new one has changed
  a table, the bundle before runs only on that copy (Part 1).
- **Each day:** nothing with the Analytics Token. With the daily login, log in before 09:00.
- **Each month or so:** look at the free space and delete old ticks in Admin → Storage.
- **Backups:** the app's backup lands on the server's own disk by default. A copy off the machine
  is the deployment's to add: `TRADEDISHA_BACKUP_DIR` on another volume, or the day's backup
  file sent elsewhere each night.
- **History:** the server starts with a new database and the default parameters. It has none of
  another machine's trades, signals or ticks.

### To check when it is tried

- Upstox's files and API answer from the server's address.
- Prices move in Chrome, Safari on a Mac and Safari on an iPhone, through the proxy.
- From outside, the app's own port is closed.
- On a server whose clock is UTC, market hours, cut-offs and square-offs happen in IST.
- A reboot brings everything back, and a bundle put back after a failed start runs.
- After one full session: CPU, peak memory at the live start, tick-to-screen latency
  (Admin → Latency) and disk growth.

---

## Part 4: the Mac over Tailscale

**Written, not yet tried.** Nothing is set up. It needs no file of the repository beyond the app
itself; the Tailscale commands below are from Tailscale's pages and have not been run here.

The app keeps running on the Mac (Part 5), and its owner alone opens it from anywhere:

```
own phone/laptop + Tailscale --> Serve  :8443 (private) --+
                                                          +--> 127.0.0.1:8000  live app
any browser                  --> Funnel :443  (public)  --+
```

- **Own devices** use Tailscale Serve, which only they can reach. **A borrowed computer** uses
  Tailscale Funnel, a public address that needs nothing installed, turned on only when needed.
- **The sign-in is the app's own** (spec §9.6): a name and an authenticator code, once a day in
  each browser.
- **How it gets through the router:** the Mac calls out to Tailscale and keeps the line open, so
  there is no port to forward and no fixed address.
- **Only the owner may see it.** Upstox's policy forbids showing its data to anyone else.
- **Cost:** Tailscale's free Personal plan, for non-commercial use (checked 26/12/2026). Funnel
  has a speed limit that Tailscale does not publish. The app sends about 0.4 Mbps to each open
  page (the README's 178 MB an hour).

**To set it up**

1. Install Tailscale on the Mac and the phone, and approve HTTPS and Funnel.
2. Try it first away from the live app: `make user-add NAME=...` and `TRADEDISHA_SIGN_IN=true` in
   the repository's `.env`, on the synthetic feed, then `make start` and the commands of steps 4
   and 5 with that port.
3. For the live app, with the markets closed: add a user with the release that runs,
   `TRADEDISHA_HOME=~/apps/tradedisha ~/apps/tradedisha/current/run.sh user add NAME`, put
   `TRADEDISHA_SIGN_IN=true` in the live home's `.env`, then `make live-stop` and
   `make live-start`.
4. Once `/api/health` answers 401 without a sign-in: `tailscale serve --bg --https=8443 8000`.
5. For a borrowed computer, before leaving home: `tailscale funnel --bg 8000`. Sign out there at
   the end, then `tailscale funnel --https=443 off`.

**What it asks of the Mac**

- Plugged in, lid open and online while the markets are open. While it sleeps or is offline,
  recording and signals stop, and open paper trades miss their targets and stops.
- Upstox: nothing to do with the Analytics Token. The daily login returns to the one address in
  `TRADEDISHA_UPSTOX_REDIRECT_URI`: as it is, log in on the Mac; to log in from elsewhere, set it
  and the Upstox app's redirect URL to the Tailscale address.

**To check when it is tried**

- Prices move through Funnel and Serve (Tailscale's pages do not mention WebSockets).
- The cookie is marked `Secure`, and wrong codes count against the visitor's address, not
  `127.0.0.1`.
- The private address does not open without Tailscale, and the public one closes when Funnel is
  off.

Sources: Tailscale [Serve](https://tailscale.com/kb/1312/serve),
[Funnel](https://tailscale.com/kb/1223/funnel) and [pricing](https://tailscale.com/pricing) ·
[Upstox: API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/)

---

## Part 5: the live app on this Mac, apart from development

The owner's live app has a home of its own, outside the repository, and runs a release built
from a commit. The repository is for development alone: its `.env` is a development one, on a
port of its own (`TRADEDISHA_BIND_PORT=8001`).

```
~/apps/tradedisha/                 the live home (TRADEDISHA_HOME)
  .env, config/, data/             the machine's state: settings, both database files, day files,
                                   backups, logs, instrument files
  releases/<time>-<commit>/        one release:
    <app>/                           a bundle of scripts/build.sh, with its own .venv
    deploy/                          its own copy of deploy/mac/
    RELEASE                          its commit, when it went live, what ran before, and the
                                     database's schema versions before and after
  current -> releases/.../<app>    the one that runs
  build/                           a clone of the repository's origin, which the releases are built in
  before/<time>/                   the data as it was before a change to the database, and which
                                   release it belongs to (only while there is one)
  updates.json, requests/          what the app is told of its updates, and what it asks for (spec §2.6)
  live                             runs the running release's own copy of live.sh
  data/logs/console.log            the app's console; data/logs/updates.log the updater's
```

**On a new Mac, step by step**

First the README's "On a new machine", up to `make check`. Then, in the repository's folder:

1. **Give development a port of its own,** as the live app takes 8000. In the repository's `.env`:

   ```
   TRADEDISHA_BIND_PORT=8001
   ```

2. **Make the live home and its settings,** before the first release: without them the app would run on
   made-up prices.

   ```bash
   mkdir -p ~/apps/tradedisha
   cat > ~/apps/tradedisha/.env <<'END'
   TRADEDISHA_FEED_PROVIDER=upstox
   TRADEDISHA_DB_PATH=data/live.sqlite
   TRADEDISHA_BIND_PORT=8000
   END
   chmod 600 ~/apps/tradedisha/.env
   ```

   While the US is on standard time (November to March), add `TRADEDISHA_MCX_CLOSE=23:55`.
3. **Put the app on it:** `make release` (`APP=nse` or another for a lean one). The first takes some
   minutes. It ends with `running releases/...`, and `make live-status` shows what answers.
4. **Keep it running:** `make live-install`, from login on and after a crash. It also installs the
   updater, which needs `git fetch` to work without asking for a password.
5. **Connect it:** open `http://127.0.0.1:8000`, accept the disclaimer, and paste your own Analytics Token
   in Admin → Upstox: Test, then Save. For the full and bullion apps, enter your cTrader credentials in
   Admin → cTrader. Never copy another person's `.env` or `data/`.
6. **Open it by name** (optional): the steps of "By name, on the home network" below.

Everything here is `deploy/mac/live.sh`, reached through `make`. `LIVE_HOME` names another home
than `~/apps/tradedisha`. The port and the database are read from the home's `.env`.

| Command | What it does |
|---|---|
| `make release` | Builds `HEAD` (`COMMIT=` another), pushed or not, in the clone, which fetches it from the working folder, so uncommitted work is never in it (the command says so when there is some). Then it installs the release's libraries, backs the books up, stops the app, sets its data aside, switches `current`, starts and waits for `/api/up`. If the new one does not answer, it is removed and the one before runs again, on the data as it was (below). It keeps the newest six releases, and always the one that runs and the one before it. |
| `make release APP=nse` | The same, and the live app becomes that app. Without `APP` a release keeps the app that runs. |
| `make live-app APP=bullion` | Switches the app at the commit that runs, building that bundle in the same release if it is not there. |
| `make rollback` | Back to what ran before (`TO=<release>` a named one, with the app that runs, or the one that release last ran where it has no other). Refused when the database was upgraded since that release ran: fix it in a new release, or use the next. |
| `make rollback RESTORE=1` | Back past a change to the database: the data kept from before it and the release it belongs to. Everything done since is lost (trades, the bank, settings, ticks), so it says from when the data is and asks, whatever `YES` says. What it replaces is kept in its turn, so the same command undoes it. |
| `make releases` | The releases, each with its app and commit, and which runs. |
| `make live-status` | The home, what runs and how (the service, or by hand), what `/api/up` answers, the schema versions, the data kept from before a change to the database, and whether the updater is installed. |
| `make live-logs` | The end of the console, and what follows. |
| `make live-stop`, `make live-start` | By hand. |
| `make live-install` | Makes the app a launchd agent (`com.tradedisha.live`, from `deploy/mac/service.plist.template`): from login on, again after a crash, the Mac kept from idle sleep while it runs. Until then `live.sh` runs it itself and keeps its process id in the home. It also installs the updater (below). An app that is already a service is not restarted. |
| `make live-check` | What the updater does, once, by hand: carries out a request from the page, then looks at GitHub and writes `updates.json`. |

`deploy/mac/live.sh restart` and `deploy/mac/live.sh uninstall` (both agents gone; the app is
then run by hand) have no `make` target: run them as they are, with `TRADEDISHA_HOME` set for a
live home other than `~/apps/tradedisha`.

**A second live home on one Mac** needs a port of its own in its `.env` and a service name of its own:
set `TRADEDISHA_SERVICE` (`com.tradedisha.live` by default) with every command for it. `live-install`
gives both agents that name, so its updater restarts its own app.

**A restart while a market is open** is asked about first: the app's `/api/up` says which are
open. `YES=1` answers. It loses about 20 seconds of ticks. A release asks before it builds.

**Two ways to release**

1. **From development, pushed or not:** `make release`, as above. It needs no GitHub.
2. **From the page, after a push** (Admin → App, spec §2.6): the updater, a second launchd agent
   (`com.tradedisha.live.updates`, from `deploy/mac/updates.plist.template`), runs `live tick`
   every 5 minutes and whenever a file appears in `requests/`. It fetches the origin's `main`
   into `build/` and writes `updates.json` (`deploy/mac/updates.py`): the commits GitHub has and
   the live app lacks show as an update, with a mark on the Admin button. **Upgrade** leaves
   `requests/upgrade.json`; the updater releases exactly that commit, keeping the app that runs,
   and the open page reloads itself. **Roll back** leaves `requests/rollback.json`:
   it goes back to the release before with the app that release ran, as `make rollback` does.

How the two meet: after `make release` of a commit not pushed, GitHub is behind the live app and
nothing shows; once it is pushed, GitHub equals what runs. The page upgrades forwards only: while
the live app runs commits GitHub's `main` lacks, no upgrade is offered even if GitHub has others.

- **One at a time:** every command that builds or switches takes the home's lock (`.lock/`); a
  second says which process holds it and stops, and a tick waits for the next.
- **A request older than 10 minutes** is discarded and said to be so (a Mac that slept does not
  upgrade hours later). The app refuses the buttons when the updater has not looked for 15
  minutes, and says a request was not taken up after 2.
- **What went wrong** is in the pane, and in full in `data/logs/updates.log`: a build that fails
  changes nothing and leaves nothing behind; a release that does not start is removed and the one
  before runs again, on its data as it was (below).
- **GitHub not reached** (offline, or it would ask for a password, which the updater never
  answers): the pane says so and shows what the last fetch brought.
- **The pane's version** is the last `release-*` tag and the commits past it; its changelog is
  the Unreleased section and the last release's of the running commit's `CHANGELOG.md`.
- **Each release has its own copy of the scripts** (`releases/<id>/deploy/`), which the updater
  runs through `live`, so no script is replaced while it runs.

**When a release does not start** (spec §2.5)

Every switch, from the terminal or the page, first stops the app and sets the data aside in
`before/`: the books, the recorded file and the day files. They are clones on the same disk, made in
about a second. A release that does not answer within two minutes is stopped and removed, the data is
put back as it was, and the release before runs again. So a migration that failed, or one that worked
in a release that then did not start, leaves no trace.

- **It costs the time, not the data:** the app is down for the two minutes the release was given and
  one more start. The ticks of that time are lost, so a release that changes the database is best
  made while the markets are closed.
- **A release that starts with the data wrong** is for a person to notice. After a change to the
  database the data from before is kept until the next release that starts: `make live-status`
  shows it and `make rollback RESTORE=1` goes back to it.
- **"Nothing runs"** in the message means the release before did not start again either, or the new
  one could not be stopped. The message names the folder in `before/` that has the data as it was;
  once nothing runs any more, `make rollback RESTORE=1` puts it back with its release.
- **It is no backup.** The copy is on the same disk; the books' daily backup (spec §8.3) can be sent
  to another.

**Accepted risks** (the owner's decision: what is pushed is trusted, with no gate of its own)

- Whoever can push to the GitHub repository can run code on this Mac, with its Upstox and cTrader
  credentials, once Upgrade is pressed. Nothing upgrades by itself, and the pane lists the commits
  and their authors first. The GitHub account's own protection is the guard.
- GitHub's `main` is not checked by `make check` before the page installs it: the gates run on
  the developer's machine. A release that starts and misbehaves is taken back with Roll back or
  `make rollback`. Past a change to the database, which the pane warns of, only `make rollback
  RESTORE=1` goes back, and what was done since is lost.
- A fault in a released `live.sh` can break the page's upgrade. `make release` runs the working
  folder's copy and is the way out.
- With the sign-in on, every signed-in user may press Upgrade.
- The Mac must be awake and online for the updater to look.

**By name, on the home network**

`make live-proxy` puts the server's proxy (Part 3) in front of the live app, so it opens at
`https://tradedisha.local` on the Mac and on a phone on the same Wi-Fi:

```
Mac, phone --HTTPS--> Caddy :443 --> 127.0.0.1:8000  live app (sign-in on)
      ^ tradedisha.local, announced on the home network; the Mac keeps its own name
```

1. `brew install caddy` (once; not as a service of Homebrew's).
2. Add a user, before the next step: with the sign-in on and no user, the app does not start.
   `TRADEDISHA_HOME=~/apps/tradedisha ~/apps/tradedisha/current/run.sh user add NAME` draws a QR code to
   scan with an authenticator app, and asks for a code from it.
3. Put `TRADEDISHA_SIGN_IN=true` in the live home's `.env`, then `make live-stop` and
   `make live-start`. See at `http://127.0.0.1:8000` that you can sign in and prices move.
4. `make live-proxy`. It refuses while the app does not ask for a sign-in.
5. Tell each device once to trust the certificate; the command prints how. On the Mac:

   ```bash
   security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db \
       ~/apps/tradedisha/proxy/data/caddy/pki/authorities/local/root.crt
   ```

   Then open the browser again at `https://tradedisha.local`, and sign in there too. On the iPhone: AirDrop
   `root.crt`, install the profile, then switch it on in Settings → General → About →
   Certificate Trust Settings.

| Command | What it does |
|---|---|
| `make live-proxy` | Installs two launchd agents (`deploy/mac/proxy.sh`): `com.tradedisha.live.proxy`, Caddy with `deploy/proxy/Caddyfile`, and `com.tradedisha.live.name`, which announces the name and follows the Mac's address (`deploy/mac/announce.sh`). `SITE=` is another name, which a second Mac on the same network needs (`make live-proxy SITE=tradedisha2.local`). After a change to either file, or to the app's port, run it again. |
| `make live-proxy-status` | Whether both run, the page answers and the name is found. It warns when the app asks for no sign-in. |
| `make live-proxy-remove` | Takes both out. The app is not restarted. |

- **A phone has to find the name,** which it does by a message to every device on the Wi-Fi (Bonjour).
  Some routers drop these between devices: on the owner's home network the phone found the name only
  now and then, while the Mac always does. Opening the Mac by its address does not help, as the
  certificate is for the name alone. Look in the router for client or AP isolation and for IGMP
  snooping; a domain of one's own, pointed at the Mac's address, would not need these messages.
- **It is apart from the releases:** its files are in the home's `proxy/`, and a release or a rollback
  does not touch it. While the app restarts, the page waits for it as it always does.
- **`http://127.0.0.1:8000` goes on working**, with the sign-in, and is the way in without a network.
  Upstox's daily login returns there, so log in there, on the Mac. The Analytics Token needs nothing.
- **Going back:** `make live-proxy-remove`. To be without the sign-in too, do that first, then take
  `TRADEDISHA_SIGN_IN` out of `.env` and restart: in the other order the app would be open to the
  network for a while. The app's feed does not pass through the proxy, and no data changes.
- **`proxy/` holds the key of Caddy's own certificate authority.** A device that trusts it trusts
  whatever that key signs, so only `root.crt` ever leaves the folder. The folder stays after a
  removal, for another time; to be rid of it, delete it and the certificate on each device.
- **What a server has and this does not:** a public certificate, a name in DNS, a firewall, a service
  of its own system, and Upstox reached from another address. Away from home, see Part 4.

**Beside development**

- **One app at a time** (spec §2.3): one home, one port, one database. Each app's own settings
  are in the home's `.env.<app>`, its log in `data/logs/tradedisha-<app>.log`.
- **Development reads the recordings and never writes them.** `make try DAY=2026-12-24` clones
  that day's files into a throwaway home and runs the app from source: no bundle, no page build.
  The day must already be in the live home's day files. `FROM=11:00` plays the hours before flat
  out; `BOOKS=1` copies the live app's trades, bank, signals and parameters in too, without a
  login (in a replay, from the last backup before its day). `make try LIVE=1` runs beside the
  live app on its prices: it reads the ticks that app records, with the books as they were
  before today. It opens no connection to a broker and has no login. The tools that read
  recordings take `--db ~/apps/tradedisha/data/live.sqlite`, find each day's
  `instruments-<day>.json.gz` beside it, and write nothing there.
- **Code not yet committed** runs from the working folder, beside the live app, on the synthetic
  feed or a replayed day, and never writes to the live database: `make try` (a throwaway home,
  page on 5174), `make dev` (the repository as home, backend on its `.env`'s port, page on 5173)
  and `make start` (a bundle built from the working folder, on the same port). Only a release
  needs a commit.
- **A repository that has been the live app's home:** `deploy/mac/move-home.sh`, with the app
  stopped, moves its `.env`, database, day files, backups, logs and instrument files to the live
  home, copies `config/`, and leaves the repository a development `.env` (the synthetic feed,
  `data/dev.sqlite`, port 8001). Then `make release` and `make live-install`.
- Not measured: what a restart costs in ticks on a busy minute.

## Sources

[Upstox: Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) ·
[Upstox: API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/)
