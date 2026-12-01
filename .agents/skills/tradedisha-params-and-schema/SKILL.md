---
name: tradedisha-params-and-schema
description: >-
  Use this skill when adding or modifying TradeDisha ParameterSet fields, indicator
  factor switches, SQLite migrations, or REST/WebSocket schemas across backend and frontend.
---

# Parameters, Factor Switches, Migrations, and Schema Parity

Use this checklist whenever changing configuration, database schema, or API/WebSocket contracts.

## 1. Tunable Parameters vs Process Settings

- **Process settings** (restart required, e.g., paths, credentials, market hours, WS throttles) belong in `backend/tradedisha/config.py:Settings` (`TRADEDISHA_*` in `.env.example`).
- **Signal/trading tunables** belong in `backend/tradedisha/parameters/model.py:ParameterSet`:
  1. Add the typed Pydantic field with validation and a concise `description` (shown as help text in the UI Config drawer).
  2. Add the matching default to `config/params.toml` (remember: `params.toml` only seeds version 1 of an empty database).
  3. Ensure older stored `config_versions` rows remain compatible or handle retirement cleanly in `parameters/model.py` / `parameters/service.py`.
  4. Note: `chain.strike_window` and `chain.recenter_strikes` are currently unread in code (`TRADEDISHA_STRIKE_WINDOW` / `TRADEDISHA_RECENTER_STRIKES` govern). Do not assume changing them in `ParameterSet` affects the chain unless wired.

## 2. Indicator Factor Switches

Adding a new indicator/factor requires keeping all layers aligned (tests verify this):

1. Add the `OnOff` switch field to `IndexFactors`, `NiftyFactors`, or `BullionFactors` in `backend/tradedisha/parameters/model.py` (`Factors`).
2. Add the default `"on"` entry under `[factors.*]` in `config/params.toml`.
3. Add the display name and plain-language explanation to `frontend/src/lib/factors.ts` (`FACTOR_LABEL` and `FACTOR_HELP`, plus `FACTOR_SCOPES` if a scope changes).

## 3. SQLite Migrations

1. List `backend/tradedisha/store/migrations/` first to find the next free numeric prefix (e.g., after `016_paper_trade_levels.sql`, the next is `017_...`).
2. Add a new `NNN_<description>.sql` file. **Never edit a migration that has shipped.**
3. Verify schema startup and migration tests pass via `cd backend && uv run pytest`.

## 4. Backend ↔ Frontend Type Parity

`make check` runs `mypy` and `tsc` separately and cannot catch cross-language drift:

1. Update Pydantic models in `backend/tradedisha/api/schemas.py` and frame payloads in `backend/tradedisha/api/ws.py`.
2. Mirror every field, literal union, and WS frame type in `frontend/src/api/types.ts`.
3. Update both backend API/WS tests and frontend component/store tests, then run `./scripts/check.sh`.
