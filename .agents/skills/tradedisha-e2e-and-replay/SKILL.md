---
name: tradedisha-e2e-and-replay
description: >-
  Use this skill when running TradeDisha locally for an owner-approved end-to-end
  browser check, replaying recorded market days, or running tools/score.py.
---

# TradeDisha E2E, Browser Verification, and Replay

Only launch an end-to-end test in the running app after `./scripts/check.sh` passes and the owner confirms they want an E2E check.

## 1. Safe Isolated App Launch

Never run agent E2E checks against `data/live.sqlite` or live Upstox settings from `.env`. Override the feed provider and DB path explicitly, and start backend and frontend as separate daemon tasks (avoid `make dev` `&` backgrounding):

```bash
# Daemon 1: backend on http://127.0.0.1:8000 (synthetic feed, scratch DB)
cd backend && TRADEDISHA_FEED_PROVIDER=synthetic TRADEDISHA_DB_PATH=/tmp/tradedisha-e2e.sqlite uv run tradedisha

# Daemon 2: frontend Vite server on http://localhost:5173
cd frontend && npm run dev
```

Or test the built bundle served directly from FastAPI on `http://127.0.0.1:8000`:

```bash
cd frontend && npm run build
cd backend && TRADEDISHA_SERVE_FRONTEND=true TRADEDISHA_RELOAD=false TRADEDISHA_FEED_PROVIDER=synthetic TRADEDISHA_DB_PATH=/tmp/tradedisha-e2e.sqlite uv run tradedisha
```

Clean up daemon tasks when finished.

## 2. Browser Verification Checklist

Open `http://localhost:5173` (or `http://127.0.0.1:8000` for `start` mode) using browser/DevTools tools and check:
- Zero console errors or failed API/WS requests (remember `hello` frame initializes live state).
- NSE tabs (`NIFTY`, `BANK NIFTY`, `BULLION`) and MCX tabs (`GOLD`, `GOLDM`, `SILVER`, `SILVERM`, visible when data exists).
- Dates rendered as `DD/MM/YYYY`.
- `?debug=1` (or Latency button) shows per-hop latency overlay (budget: ingest-to-painted `< 250 ms` p95).
- Light/dark theme toggle and panel minimise/resize if UI layout was changed.

## 3. Replay & Offline Scoring

To replay a recorded SQLite day at max speed without touching the live DB:

```bash
cd backend && TRADEDISHA_FEED_PROVIDER=replay TRADEDISHA_REPLAY_DATE=YYYY-MM-DD TRADEDISHA_REPLAY_SPEED=0 TRADEDISHA_DB_PATH=/path/to/recorded.sqlite uv run tradedisha
```

Optional flags: `TRADEDISHA_REPLAY_BULLION=true`, `TRADEDISHA_REPLAY_DROP='["10:05:00-10:07:30"]'`.

To run the headless replay scorer into a scratch database:

```bash
cd backend && uv run python -m tradedisha.tools.score --help
```
