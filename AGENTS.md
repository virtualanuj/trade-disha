# AGENTS.md

This file configures Antigravity (`agy` / Antigravity IDE / Antigravity App) for **TradeDisha**.
It includes the project's primary guide and adds Antigravity-specific rules and workflows.

@[CLAUDE.md](CLAUDE.md)

---

## Antigravity-Specific Rules & Guardrails

### 1. Safe Local Server & E2E Execution
- **Never run dev/E2E servers against `.env` blindly:** `.env` in the repo root may be configured for `TRADEDISHA_FEED_PROVIDER=upstox` and `TRADEDISHA_DB_PATH=data/live.sqlite`. Do not read `.env` unless explicitly needed, and never write/delete `data/live.sqlite`.
- **Always isolate agent test runs** by overriding environment variables explicitly:
  ```bash
  # Start backend and frontend as separate daemon tasks instead of `make dev` (`&`):
  cd backend && TRADEDISHA_FEED_PROVIDER=synthetic TRADEDISHA_DB_PATH=/tmp/tradedisha-e2e.sqlite uv run tradedisha
  cd frontend && npm run dev
  ```
- **Respect the owner's E2E & commit gates:** After `make check` (`./scripts/check.sh`) passes, stop and ask the owner before running a browser E2E test in the running app, and **never** run `git commit` without explicit confirmation after showing what will be committed.

### 2. Traps & Convention Checks Not Caught by `make check`
`./scripts/check.sh` runs `ruff`, `mypy`, `pytest`, `tsc`, `eslint`, `prettier`, and `vitest`, **but does not catch**:
- **Unread chain parameters:** `chain.strike_window` and `chain.recenter_strikes` exist in `ParameterSet`, `config/params.toml`, and the UI Config drawer, **but no code reads them** (see `docs/enhancements.md` §8b and `docs/spec.md` §17). The chain uses `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES`.
- **Python ↔ TypeScript schema drift:** `mypy` and `tsc` run independently; any change to `backend/tradedisha/api/schemas.py` or WS frames in `backend/tradedisha/api/ws.py` must be mirrored manually in `frontend/src/api/types.ts`.
- **Time source & layering:** Never read the wall clock directly in trading logic (use `backend/tradedisha/clock.py:MarketClock` and `frontend/src/lib/marketClock.ts:useMarketNow`). Keep dependencies inward (`api` → `engine`/`market` → `store`; `indicators/` imports nothing from `api`, `feed`, or `store`).
- **Migration numbering:** Always check `backend/tradedisha/store/migrations/` before creating a new SQL file (currently through `016_paper_trade_levels.sql`; never edit shipped migrations).

### 3. Progressive-Disclosure Skills & Docs Map
The `docs/` folder is ~408 KB (~6,100 lines). Locate specific sections with search tools instead of reading whole docs upfront, and load the relevant skill under `.agents/skills/` for multi-step workflows:

| Task | Skill |
|---|---|
| Implementing a feature, milestone, enhancement, or fix | `.agents/skills/tradedisha-delivery/SKILL.md` |
| Adding/editing `ParameterSet`, factor switches, migrations, or API/WS types | `.agents/skills/tradedisha-params-and-schema/SKILL.md` |
| Launching isolated E2E tests, browser checks, replay, or `tools/score.py` | `.agents/skills/tradedisha-e2e-and-replay/SKILL.md` |
