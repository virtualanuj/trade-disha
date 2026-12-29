# Deploy TradeDisha

**Status (25/12/2026):** Parts 1 (E84) and 2 (E85) are built; Part 2 works with a real Analytics
Token. Part 3 (E86, the open request in [enhancements.md](enhancements.md)) is planned, not
built: none of its files or `make` commands exist yet. Reviewed on 20/12/2026 against the code
and Oracle's, Upstox's and WebKit's own pages; what the review changed is listed at the end. Part 4
(26/12/2026) is another option, this Mac over Tailscale: planned, not set up.

## The app and its deployment

**The app is the same wherever it runs** (spec §2.4). A deployment sets the app's settings, may put a
proxy or a tunnel in front of it, and starts, stops or replaces its bundle. It never edits the app, and
the app never asks how it is deployed. So the types can be swapped, and a home folder can move from
one to another.

| | Local | Cloud server (Part 3) | Tailscale (Part 4) |
|---|---|---|---|
| App | the bundle | the same bundle | the same bundle |
| Home | the repo, or any folder | `/srv/tradedisha` | as local |
| In front of it | nothing | Caddy, for HTTPS | Tailscale, for HTTPS |
| `TRADEDISHA_SIGN_IN` | off, or on | on | on |
| `TRADEDISHA_UPSTOX_REDIRECT_URI`, for the daily login only | the default | the server's address | the Tailscale address, or the default to log in on the Mac |
| Kept running by | the owner, or launchd (Part 5) | systemd | the owner, with `caffeinate` |
| Status | in use | planned | planned |

- **Local** needs nothing from this document: `make start`, or a bundle's `./run.sh`. The owner's
  live app on this Mac has a home and releases of its own: Part 5.
- The rest is alike for all of them: the app listens on `127.0.0.1`, its settings are in the home's
  `.env`, and the markets' hours, parameters and data are the app's own business. On any other
  address the app does not start without the sign-in (spec §10.7), so a proxy or a tunnel on the
  same machine is how others reach it.
- What is only a deployment's (Terraform, Caddy, systemd, Tailscale commands, `deploy.sh`) goes in
  `deploy/` or `scripts/deploy.sh`, never in `backend/` or `frontend/`. A test checks that the app's
  code names none of them.

## Context

The app runs only on the Mac today. The bundles (`scripts/build.sh`) were made portable for a
cloud server, but the server part was parked on 18/12/2026 (plan.md, Milestone E77.10). It is
now wanted on OCI, in `ap-mumbai-1`.

**The owner's decisions (20/12/2026)**
- The server runs the **full app by default**, and can run `nse` or `bullion` instead, one app
  at a time. It has its own Upstox account. The Mac uses another Upstox account, on synthetic or
  replay, and can also run any of the three.
- The OCI account is a free one with Mumbai as its home region. The owner has a domain.
- Everything is automated: Terraform for the cloud side, scripts for the server.
- The page is behind **the app's own sign-in** (25/12/2026, E108). It replaces the one username and
  password asked by Caddy (20/12), which replaced "no sign-in" (16/12). No social login.
- **Admin gets a choice of Upstox login**: the daily login as today, or Upstox's Analytics
  Token.
- **The Mac's current parameters become the defaults** for every new install.

**Since this plan was written (25/12/2026), to settle before Part 3 is built:**
- There is a fourth app, `shares` (E103), and apps run together from a list (`nse,shares`). `full`
  now has shares too. `make deploy` and `scripts/deploy.sh` below take `full`, `nse` or `bullion`
  only.
- **The data disk is too small for shares.** The README's estimate for their ticks is about 35 GB a
  month, on top of the 16 GB of the rest of `full`. 100 GB would fill in about two months, so the
  choice is a bigger disk, deleting old share ticks sooner, or a server without shares.
- **The app signs people in itself** (E108, spec §10.6), with a name and an authenticator code. The
  owner chose it in place of Caddy's password, so Caddy only does HTTPS. Part 3 below says it so.
- Coinbase's market data is for the owner's own use. A page behind the owner's sign-in keeps to
  that; one shown to others would not (enhancements.md, item 86).

**Outcome:** `https://<domain>` opens the live app from anywhere after the sign-in, and
`make deploy` ships a new version from the Mac.

**Order of work:** Part 1 (defaults, small), Part 2 (Upstox login choice), Part 3 (the
server). Each is its own enhancement and milestone: E84, E85, E86.

---

## Part 1: the current parameters become the defaults (E84)

**Built on 20/12/2026.** This is the app's, in every deployment.

`config/<section>/params.toml` seeds every new database, so the values go there. The server and
any new install then start with them. Existing databases don't change. These are the values in
force in the Mac's `data/live.sqlite` (version 22) that differ from the files:

| Section | Changes (file → new default) |
|---|---|
| core | `news.poll_seconds` 180 → 900 |
| nse bias, weights | `entry_threshold` 0.50 → 0.65; `trend` 0.40 → 0.50; `oi` 0.35 → 0.30; `premium` 0.25 → 0.20 |
| nse signal | `atr_period` 14 → 25; `target_pct` 30 → 20; `last_signal_time` 15:00 → 15:30; `last_signal_time_expiry` 13:00 → 15:30 |
| nse other | `supertrend_period` 10 → 20; `iv_change` factor on → off; `square_off_time` 15:15 → 15:45; `chain.strike_window` 10 → 8 (not read by the app) |
| bullion | `atr_period` 14 → 25; `supertrend_period` 10 → 20; `target_pct` 0.4 → 1.0; `stop_pct` 0.2 → 1.0; `signal_ttl_seconds` 300 → 120; `eval_offset_seconds` 20 → 10 |
| bullion times | `first_signal_time` 09:15 → 09:00; `last_signal_time` 22:45 → 23:55; `square_off_time` 23:00 → 23:58 |

- **Not carried:** the old flat costs and BANKNIFTY's values, which the app no longer has (it drops
  both when it reads a saved version). The
  charges and settlement settings (E82) already matched.
- **Late signals:** these times run up to the close, and past it for bullion's square-off. A trade
  is squared off 10 minutes before its contract stops trading and none opens after that, so a
  signal on NIFTY's expiry day from 15:20, or in MCX's last ten minutes, is shown but cannot be
  traded. The values are carried as they are; the owner decides if it matters.
- Also updated: the table in spec §3.2, the defaults in `signal.md`, and the tests that assert
  the old values.

---

## Part 2: Admin → Upstox, a choice of login (E85)

**Built on 20/12/2026.** This is the app's, in every deployment. The design as built is spec §14.4; what follows is the plan,
with one change since: the Analytics Token is the default, not the daily login.

A new Upstox drawer in Admin, built like the cTrader one (`ctrader:api/routes.py`,
`frontend/src/connectors/ctrader/`):

```
Upstox login   (•) Daily login      ( ) Analytics Token
Token          ••••ab12   saved 21/12/2026, lasts to about 21/12/2027
               [ paste a new token ]  [Save]  [Test]  [Forget]
```

- **Daily login** works as it does today.
- **Analytics Token** is created on Upstox's Developer Apps page, in its Analytics tab. It is
  read-only, lasts a year, is limited to one per account, and cannot place orders. Prices and
  candles work with it from any server.
- With the token chosen, the top bar shows no Login or Logout. A missing or refused token shows
  a banner that points to this drawer.
- Switching takes effect without a restart, keeps both credentials and never revokes either.
  The token is stored in the database as cTrader's is, and is masked on the page and in the log.

**A new trading day.** Today the morning login is what loads the day's contracts. With a yearly
token nothing would, so core gains a check from 08:45 IST: when the session is from an earlier
day and the login is valid, it calls the existing `AppState.start_session()`, and tries again if
that fails. With the daily login it does nothing, because the old token ended at 03:30.

**Test** tries a price request and the live price stream. One user [reports a
403](https://community.upstox.com/t/market-data-feed-v3-http-403-forbidden-during-websocket-handshake-despite-successful-authorisation/18828)
on the stream with this token. The app reads a 403 as "too many connections", so that message must
also name the token as a possible cause.

**Code:** in the `upstox` package, a new migration, `upstox:auth.py` (`valid_token` included, which
the history tool uses), `upstox:connection.py` and new routes; in core, the day check, the kind of
login in the connection's health, and the banner; on the page, the drawer in
`frontend/src/connectors/upstox/`.

---

## Part 3: the server (E86)

### Design

```
browser --HTTPS--> Caddy :443 --> TradeDisha 127.0.0.1:8000 (sign-in; page, /api, /ws*)
                                             home: /srv/tradedisha (separate data disk)
```

| Item | Choice | Why |
|---|---|---|
| Server | `VM.Standard.A1.Flex`, Ubuntu 24.04 Arm, **2 OCPU, 2 GB**, 1 GB swap | The app needs 1 CPU and 1 GB (README). The second CPU leaves room for Caddy and a deploy. The free allowance is 2 OCPU and 12 GB |
| Disks | 50 GB boot, **100 GB data** (200 GB free in total) | The full app's ticks grow about 16 GB a month in SQLite; moved to day files (spec §9.4) they took about a tenth of that on the recorded days, shares not yet measured. History survives replacing the server |
| Backup | Weekly volume backup, kept 4 weeks | Stays within the 5 free backups |
| Address | Reserved public IP and a DNS A record | The address survives a server rebuild |
| Ports | 80 and 443 open; 22 only from the owner's IP (`admin_cidr`) | The app itself stays on 127.0.0.1 |
| Runs as | systemd, not Docker | The bundle's `run.sh` already does the install and start |

### Which app runs

`make deploy` ships the full app. `make deploy APP=nse` or `APP=bullion` ships that one instead.

| App | Markets | Logins | Tick growth, a month (README's estimate) |
|---|---|---|---|
| `full` (default) | NIFTY, gold and silver | Upstox, cTrader, Coinbase | about 16 GB |
| `nse` | NIFTY | Upstox | about 7 GB |
| `bullion` | gold and silver | Upstox, cTrader, Coinbase | about 9 GB |

- **One app at a time.** The apps share the server's one database, so for both markets run `full`.
  Each deploy replaces the app that was running.
- **Switching keeps everything:** trades, bank, parameters and history carry over. The market left
  out records nothing while it is off, and its open paper trades are not followed until it runs
  again, so close them first.
- The server's size, disk, users and address are the same for every app. One Upstox API app
  serves them all, since the redirect address doesn't change.
- The Mac's choice is separate (`make start APP=...`). Its replays use only days recorded on the Mac.

### The sign-in

- The app asks for a name and an authenticator code (spec §10.6) and covers `/api` and the
  WebSockets with it. Caddy adds HTTPS and passes everything on. The page's own files are open;
  they hold no data.
- **The first user is made on the Mac**, before the server is: `make user-new NAME=...` draws the QR code,
  checks a code from the phone, and writes the user and `TRADEDISHA_SIGN_IN=true` to `deploy/home.env`.
  With the sign-in on and no user, the app refuses to start.
- **Later users**, on the server: `./run.sh user add NAME` over SSH, with the server's `TRADEDISHA_HOME`. A
  lost phone is `user reset NAME` there, or `make user-new` again and the new `home.env` installed.
- Safari sends a cookie on WebSockets, so it needs nothing more. (It does not send a `basic_auth`
  password: [WebKit bug 80362](https://bugs.webkit.org/show_bug.cgi?id=80362).)
- Caddy must pass on the browser's address (`X-Forwarded-For`, as it does by default) and its `Host`: the
  app counts wrong codes by the one, and refuses other sites' requests by the other.
- HTTP/3 is off: port 443 is open for TCP only, and an iOS 26 WebSocket fault may involve it.

### Free-account risks

- **Idle reclaim.** Oracle may reclaim a server whose CPU, network *and* memory all stay under
  20% for 7 days. 20% of 2 GB is about 400 MB. The app (134 MB settled, in a replay) plus Ubuntu
  is near that, not safely above it, so the real figure is checked after a day.
- **Pay As You Go is still recommended**, mainly because Arm servers are easier to get. Users say
  it also stops idle reclaim, but Oracle's pages don't say so: ask Oracle. Use within the free
  allowance costs nothing, and Terraform adds a small budget with an email alert (an alert, not
  a cap).
- **"Out of host capacity"** when creating an Arm server: retry later, or upgrade. The free AMD
  micro (1/8 OCPU, 1 GB) is too small to fall back on.

### Files

New:
- `deploy/oci/*.tf`, `terraform.tfvars.example`: network, security list, server, data disk,
  backup policy, reserved IP, budget. State stays local and gitignored; no app secrets go in
  Terraform.
  - `prevent_destroy` on the server, data disk and IP.
  - The server ignores changes of image (`ignore_changes`). Otherwise a newer Ubuntu image would
    make a later `terraform apply`, even one that only updates `admin_cidr`, try to replace it.
- `deploy/server/setup.sh`: safe to run again. Formats the data disk **only if it has no
  filesystem**, mounts it, adds swap, opens 80/443 in Ubuntu's own iptables (OCI's images block
  them), installs uv and Caddy, creates the `tradedisha` user, checks that the domain points at
  this server, and installs the files below.
- `deploy/server/{tradedisha.service,Caddyfile}`: the app's unit has `Restart=always` and
  `RequiresMountsFor=/srv/tradedisha`, so it never writes a fresh database to the boot disk.
- `deploy/server.env.example` (domain) and `deploy/home.env.example` (the server's
  `.env`). Real copies are gitignored and installed with mode 600.
- `scripts/deploy.sh [full|nse|bullion]`: build, upload, switch, check, roll back (below).

Changed:
- `Makefile`: `server-setup`, `server-status` (disk, database size, memory,
  running app and release), `server-logs`, `server-rollback`, `deploy`.
- `.gitignore`: Terraform state, tfvars and the real env files.
- Docs, with each part as it is built: `enhancements.md`, `plan.md`, `spec.md` (for the server, a
  new last subsection in §2, and §30), and `README.md`, `intent.md` and `CLAUDE.md` where they
  say the server is planned.

### `make deploy`

1. **Builds** the app with `scripts/build.sh <app>`: `APP`, else `full`, whatever `TRADEDISHA_APP`
   says in the Mac's `.env`. `TRADEDISHA_DIST` is the absolute path of the repo's `data/deploy`,
   never `dist/`, which the Mac's app may be running from. If the server runs a different app, it
   names both and asks before switching.
2. **Refuses while a market is open**, as a restart leaves a gap in the ticks. It asks the
   running app (`/api/up`, over SSH, which needs no sign-in), which knows the holidays and special
   sessions, and waits until its `open_markets` is empty. NSE's clock ends at 15:30, while its options
   trade to 15:45 and shares to 16:00, so it also refuses until 16:00 for an app with NSE or shares. If the
   app can't answer, it refuses on weekdays from 08:30 to midnight IST. It always refuses 08:30
   to 09:00 IST. `FORCE=1` overrides.
3. **Copies the database first** when the release has a new migration, with the app stopped. If
   the copy would not fit on the disk, the deploy stops and says so. The old code would open the
   newer database without complaint (`core:store/db.py`), so it can't be relied on to object.
4. **Uploads** to `/opt/tradedisha/releases/<app>-<commit>-<time>` and runs `uv sync` there while the
   old version still runs, then switches the `current` link and restarts.
5. **Checks** `/api/up` (the app's name included), that `/api/health` answers 401 to it, so the
   sign-in is on, the running release's commit, and the
   startup log. Health alone is not enough: it says `ok` even when the feed did not start. On
   failure it switches back, restores the database copy if there is one, and prints the log.
6. **Reports** `config/` files that differ from the server's, since an upgrade never overwrites
   them (`CONFIG=push` sends the repo's holiday and US-event lists), and warns when the data
   disk is over 70% full. The last 3 releases are kept.

With the daily login, a night deploy can't prove the live feed works, because there is no valid
login until morning. `make server-rollback` is for that morning. It returns to the release before,
which may be another app, and says which. Going back across a migration
also restores the database copy, so it asks first: anything recorded since is lost.

### Steps to go live

1. **Owner:** `brew install hashicorp/tap/terraform oci-cli`, then `oci setup config`, and add the
   API key in the OCI console. Ideally upgrade to Pay As You Go.
2. **Create the server:** fill in `terraform.tfvars`, run `terraform plan`, and after the owner
   has read it, `terraform apply`. Add the DNS A record for the IP it prints.
3. **Check Upstox from the server early**, before the rest is built: fetch an instrument file
   from `assets.upstox.com` and reach `api.upstox.com`. Access from an OCI address is untested.
4. **Owner:** in the server's Upstox account, create an API app with redirect
   `https://<domain>/api/auth/callback`.
5. **Fill in the env files.** `home.env` sets `TRADEDISHA_FEED_PROVIDER=upstox`,
   `TRADEDISHA_DB_PATH=data/live.sqlite`, the Upstox key and secret,
   `TRADEDISHA_UPSTOX_REDIRECT_URI` (as in step 4) and `TRADEDISHA_MCX_CLOSE=23:55`
   (back to 23:30 when US daylight time starts). Then `make user-new NAME=...` adds the first user to
   it, with the phone at hand.
6. `make server-setup`, then `make deploy` (or with `APP=nse` or `APP=bullion`).
7. Open the page, sign in, accept the disclaimer, paste the server account's Analytics Token in Admin →
   Upstox, press Test, then Save. Enter the cTrader credentials in Admin → cTrader (not for
   `nse`, which has no cTrader).
8. If the Test fails, choose the daily login in Admin → Upstox and log in. Going live does not
   depend on the token.

### Running it

- **Each day:** nothing to do with the Analytics Token. With the daily login, log in to Upstox
  before 09:00.
- **Each month or so:** delete old ticks in Admin → Storage, and look at `make server-status`. OCI
  has no alert for a full disk.
- **Backups (to be built with this part):** the app's own daily backup of the books (spec §9.3)
  lands on the server's one disk, which does not survive losing the server. Going live includes
  a copy off the machine: the day's backup file sent to object storage each night, or the
  books' file replicated as it changes (Litestream). Until then `TRADEDISHA_BACKUP_DIR` on the
  server is only a guard against a bad write, not against a lost disk.
- **When the home IP changes:** update `admin_cidr` and run `terraform apply`, or SSH and
  `make deploy` stop working. The page is not affected.
- **History:** the server starts with a new database, since machines share nothing (16/12). It
  has the parameters from Part 1, but none of the Mac's trades, signals or ticks.

---

## Part 4: another option, this Mac over Tailscale

**Status (26/12/2026):** an option beside Part 3, not a replacement. Nothing is set up and nothing is tested.

The app keeps running on the Mac, at no monthly cost, and the owner alone opens it from anywhere:

```
own phone/laptop + Tailscale --> Serve  :8443 (private) --+
                                                          +--> 127.0.0.1:8000  live app
any browser                  --> Funnel :443  (public)  --+
```

- **Own devices** use Tailscale Serve, which only they can reach. **A borrowed computer** uses Tailscale Funnel, a
  public address that needs nothing installed, turned on only when needed.
- **The sign-in is the app's own, unchanged** (spec §10.6): a name and an authenticator code, once a day in each
  browser, until midnight IST. No app code should be needed.
- **How it gets through the router:** the Mac calls out to Tailscale and keeps the line open, so there is no port to
  forward and no fixed address. Funnel gets 443, as a borrowed computer's network may block other ports.
- **Only the owner may see it.** Upstox's policy forbids showing its data to anyone else.
- **Cost:** Tailscale's free Personal plan is enough (checked 26/12/2026): up to 6 users, any number of devices, with
  no end date. It is for non-commercial use only; business use needs Standard, at $8 a user a month. Funnel comes
  with every plan, but it is in beta and has a speed limit that Tailscale does not publish and no setting changes.
  The app needs about 0.35 Mbps for each open page.

**To set it up**
1. Install Tailscale on the Mac and the phone, and approve HTTPS and Funnel.
2. Try it first on port 8001, from source, with a temporary `TRADEDISHA_HOME`, the synthetic feed and a test user.
3. With the markets closed: `make user-add NAME=...`, `TRADEDISHA_SIGN_IN=true` in `.env`, then
   `caffeinate -is make start`.
4. Once `/api/health` answers 401 without a sign-in: `tailscale serve --bg --https=8443 8000`.
5. For a borrowed computer, before leaving home: `tailscale funnel --bg 8000`. Sign out there at the end, then
   `tailscale funnel --https=443 off`.

**What it asks of the Mac**
- Plugged in, lid open and online from about 08:45 to 23:55. While it sleeps or is offline, recording and signals
  stop, and open paper trades miss their targets and stops.
- The app is started by hand after a restart.
- Disk: 30 GB was free on 26/12/2026, against an estimated 2.4 GB a trading day for `full` with shares. Prune
  weekly, or run `APP=nse,bullion` at about 0.74 GB.
- Upstox: nothing to do with the Analytics Token. The daily login returns to the one address in
  `TRADEDISHA_UPSTOX_REDIRECT_URI`, which must also be the Upstox app's redirect URL: as it is, log in on the
  Mac; to log in from elsewhere, set both to the Tailscale address.

**To check in the trial**
- Prices move through Funnel and Serve (Tailscale's pages don't mention WebSockets). If not, Cloudflare Tunnel is
  the next to try.
- The cookie is marked `Secure`, and wrong codes count against the visitor's address, not `127.0.0.1`.
- The private address does not open without Tailscale, and the public one closes when Funnel is off.

**Noted while comparing**
- **For Part 3:** the free 200 GB leaves 150 GB for data after the boot disk, not 100 GB.
- **A rented server other than OCI:** Contabo Storage VPS 10 in India (4 GB, 300 GB) at about €8.80 a month, its
  India fee to be confirmed, or Lightsail Mumbai (2 GB, 160 GB) at $22.

Sources: Tailscale [Serve](https://tailscale.com/kb/1312/serve), [Funnel](https://tailscale.com/kb/1223/funnel) and
[pricing](https://tailscale.com/pricing) ·
[SSD Nodes: Tailscale pricing explained](https://www.ssdnodes.com/learn/tailscale-pricing-explained) ·
[Upstox: API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) ·
[Contabo Storage VPS](https://contabo.com/en/storage-vps/) · [Lightsail](https://aws.amazon.com/lightsail/pricing/)

---

## Part 5: the live app on this Mac, apart from development

**Status (28/12/2026):** in use. The live app ran from `dist/full/` with the repository as its home;
since then the repository is for development alone.

```
~/apps/tradedisha/                 the live home (TRADEDISHA_HOME); other apps may sit beside it in ~/apps
  .env, config/, data/             the machine's state: settings, both database files, day files,
                                   backups, logs, instrument files
  releases/<time>-<commit>/<app>/  a bundle of scripts/build.sh each, with its own .venv
  current -> releases/.../<app>    the one that runs
  build/                           a clone of GitHub's repository the releases are built in
  updates.json, requests/          what the app is told of its updates, and what it asks for (spec §2.6)
  live                             runs the running release's own copy of live.sh (releases/<id>/deploy/)
```

Everything here is `deploy/mac/live.sh`, reached through `make` (`LIVE_HOME` names another home):

| Command | What it does |
|---|---|
| `make release` | Builds `HEAD` (`COMMIT=` another), pushed or not, in the clone, which fetches it from the working folder, so uncommitted work is never in it; installs its libraries; backs the books up; switches `current`; restarts; waits for `/api/up`. If the new one does not answer, the one before runs again and the new one is removed. Keeps the newest six. |
| `make release APP=nse` | The same, and the live app becomes that app. Without `APP` a release keeps the app that runs. |
| `make live-app APP=bullion` | Switches the app at the commit that runs, building that bundle in the same release if it is not there. |
| `make rollback` | Back to what ran before (`TO=<release>` a named one). Refused when the database was upgraded since that release ran: fix it in a new release. |
| `make releases`, `make live-status`, `make live-logs` | The releases and which runs; what answers; the console. |
| `make live-stop`, `make live-start` | By hand. |
| `make live-install` | Makes the app a launchd agent (`com.tradedisha.live`, from `service.plist.template`): from login on, again after a crash, the Mac kept awake. Until then `live.sh` runs it itself and keeps its process id in the home. Also installs the updater (below); an app that is already a service is not restarted. |
| `make live-check` | What the updater does, once, by hand: carries out a request from the page, then looks at GitHub and writes `updates.json`. |

**Two ways to release:**

1. **From development, pushed or not:** `make release`, as above. It needs no GitHub.
2. **From the page, after a push** (Admin → App, spec §2.6): the updater, a second launchd agent
   (`com.tradedisha.live.updates`, from `updates.plist.template`), runs `live tick` every 5 minutes
   and whenever a file appears in `requests/`. It fetches GitHub's `main` into `build/` and writes
   `updates.json` (`deploy/mac/updates.py`): the commits GitHub has and the live app lacks show
   as an update, with a mark on the Admin button. **Upgrade** leaves `requests/upgrade.json`; the
   updater releases exactly that commit, keeping the app that runs, and the open page reloads
   itself. **Roll back** leaves `requests/rollback.json`.

How the two meet: after `make release` of a commit not pushed, GitHub is behind the live app and
nothing shows; once it is pushed, GitHub equals what runs. The page upgrades forwards only: while
the live app runs commits GitHub's `main` lacks, no upgrade is offered even if GitHub has others.

- **One at a time:** every command that builds or switches takes the home's lock (`.lock/`); a
  second says which process holds it and stops, and a tick waits for the next.
- **A request older than 10 minutes** is discarded and said to be so (a Mac that slept does not
  upgrade hours later); the app refuses the buttons when the updater has not looked for 15 minutes.
- **What went wrong** is in the pane, and in full in `data/logs/updates.log`: a build that fails
  changes nothing; a release that does not start is removed and the one before runs again.
- **GitHub not reached** (offline, or it would ask for a password, which the updater never
  answers): the pane says so and keeps what it knew, with its time.
- **Each release has its own copy of the scripts** (`releases/<id>/deploy/`), which the agents run
  through `live`, so no script is replaced while it runs.

**Accepted risks** (the owner, 28/12/2026: what is pushed is trusted, with no gate of its own):

- Whoever can push to the GitHub repository can run code on this Mac, with its Upstox and cTrader
  credentials, once Upgrade is pressed. Nothing upgrades by itself, and the pane lists the commits
  and their authors first. The GitHub account's own protection is the guard.
- GitHub's `main` is not checked by `make check` before the page installs it: the gates run on
  the developer's machine. A release that starts and misbehaves is taken back with Roll back or
  `make rollback`, though not past a change to the database, which the pane warns of.
- A fault in a released `live.sh` can break the page's upgrade. `make release` runs the working
  folder's copy and is the way out.
- With the sign-in on, every signed-in user may press Upgrade.
- The Mac must be awake and online for the updater to look.

- **One app at a time** (spec §2.3): one home, one port, one database. Each app's own settings are in
  the home's `.env.<app>`, its log in `data/logs/tradedisha-<app>.log`.
- **A restart while a market is open** is asked about first (the app's `/api/up` says which are);
  `YES=1` answers. It loses a few seconds of ticks.
- **Development reads the recordings and never writes them.** `make try DAY=2026-12-24` clones that
  day's files into a throwaway home (a clone takes no space on this disk) and runs the app from source:
  no bundle, no page build. `FROM=11:00` plays the hours before flat out; `BOOKS=1` copies the live
  app's trades, bank, signals and parameters in too, without a login (in a replay, from the last
  backup before its day). `make try LIVE=1` runs beside the live app on its prices: it reads the
  ticks that app records, a second later, with the books as they were before today. It opens no
  connection to a broker and has no login. The tools that read recordings take `--db ~/apps/tradedisha/data/live.sqlite`.
- **Code not yet committed** runs from the working folder, beside the live app, on the synthetic feed
  or a replayed day (today's included, as the live app records it), never on the live feed, and it
  never writes to the live database: `make try` (a throwaway home, page on 5174),
  `make dev` (the repository as home, backend on its `.env`'s port 8001, page on 5173) and
  `make start` (a bundle built from the working folder, on 8001). Only a release needs a commit.
- **A first move** from a repository that was the home: `deploy/mac/move-home.sh`, with the app stopped.
- Not measured yet: what a restart costs in ticks on a busy minute.

---

## Verification

- **Part 1:** a new database starts with exactly the values in the table, compared with version
  22. `make check` is green.
- **Part 2:** tests first, for switching, masking, a refused token, the 08:45 day change (once
  only, with a retry), and that switching revokes nothing. Then a live day on each method.
- **Part 3, before any cloud step:** `shellcheck`, `terraform validate`, `caddy validate` and
  `make check`. Run the bundle in an Arm Ubuntu container on the Mac with the synthetic feed,
  behind Caddy.
- **Sign-in:** without it, `/api/health` gives 401 and `/ws` is refused. With it, prices move
  in Chrome, Safari on the Mac and Safari on the iPhone. A request from another origin is refused.
- **Switching apps:** full → bullion → full on the server keeps trades, bank and parameters. Each
  page shows only its own markets, and a plain `make deploy` over `bullion` asks first.
- **Network:** from outside, port 8000 is closed; 22 is closed from another IP. After changing
  `admin_cidr`, `terraform plan` shows no replacement.
- **Upstox:** the login returns to the server's page and the feed goes live. A restart during the
  day reconnects without a new login.
- **Time:** on the UTC server, market hours, cut-offs and square-offs happen in IST.
- **Recovery:** a reboot brings everything back. A deliberately broken release rolls back, also
  across a migration. A second deploy keeps the database and config edits. A backup restores to a
  new volume.
- **After one full session:** CPU, peak memory at the live start (README has no figure for the
  full app), tick-to-screen latency (`?debug=1`), disk growth, and OCI's memory metric against 20%.

The owner is asked before `terraform apply`, before the end-to-end test, and before any commit.

## What the review changed (20/12/2026)

1. Safari would have shown frozen prices: the cookie for `/ws*`. (The app's sign-in is a cookie, so
   this is gone.)
2. A later `terraform apply` could have replaced the server: image changes are ignored.
3. The build path was relative, and `build.sh` needs an absolute one.
4. A deploy trusted `/api/health` alone, and there was no rollback for the next morning.
5. Rollback ignored the database copy, which might also not have fitted.
6. The deploy window ignored holidays and special sessions.
7. Password guessing could have slowed the app: 2 OCPU and a CPU limit on Caddy. (No longer: the
   app's own sign-in stops a guesser, and a code costs next to nothing to check.)
8. Nothing warned of a full disk.
9. The idle-reclaim and Pay As You Go claims were too confident.
10. Added at the owner's request: Part 1, Part 2, and any of the apps on the server.

## Sources

[Oracle: Always Free limits and idle
policy](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
· [InfoQ: the 2026 Arm cut](https://www.infoq.com/news/2026/07/oracle-cloud-free-tier-limits/) ·
[Oracle: compute
metrics](https://docs.oracle.com/en-us/iaas/Content/Compute/References/computemetrics.htm) ·
[Upstox: Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) ·
[WebKit bug 80362](https://bugs.webkit.org/show_bug.cgi?id=80362) · [WebKit bug 298616 (iOS
26)](https://bugs.webkit.org/show_bug.cgi?id=298616)
