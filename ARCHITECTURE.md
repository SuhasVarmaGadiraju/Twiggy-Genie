# Twiggy Genie Architecture

## Overview

Twiggy Genie is a full-stack commerce and conversational ordering application structured as a monorepo with a FastAPI backend, a PostgreSQL database (via SQLAlchemy), and a React + Vite + Tailwind CSS frontend.

## Components

### 1. Backend (`backend/`)
- **Framework:** FastAPI (`app/main.py`) exposing REST endpoints under `/api/*`.
- **Configuration:** `app/core/config.py` using `pydantic-settings`, loading from `.env` with separate `DATABASE_URL` (local development) and `PRODUCTION_DATABASE_URL` (selected automatically when `APP_ENV=production`).
- **Database Layer:** `app/db/session.py` using SQLAlchemy 2.x with `psycopg` (PostgreSQL driver) and `pool_pre_ping=True`.
- **Health Check:** `GET /api/health` returns service status, name, and active environment.

### 2. Frontend (`frontend/`)
- **Stack:** React 19 + Vite + Tailwind CSS + ESLint.
- **API Client:** `src/lib/api.js` reads `VITE_API_BASE_URL` from environment variables (defaulting to `http://127.0.0.1:8000`).
- **Application Shell:** `src/App.jsx` provides the base layout and verifies live connectivity to `/api/health`.

### 3. Dataset (`twiggy_genie_v1/`) & Analysis (`docs/DATASET_ANALYSIS.md`)
Key dataset-driven architectural constraints carried forward from Phase 1:
- **ID Preservation:** `restaurants.id` (`R001`–`R120`) and `dishes.id` (`D0001`–`D3000`) must be stored verbatim as primary keys.
- **Non-Unique Dish Names:** 739 `(restaurant_id, name)` pairs repeat; no uniqueness constraint should be placed on `(restaurant_id, name)`.
- **Numeric Ranges:** `spice_level` spans `0–5` (not `1–5`); `price_band` spans `1–3`.
- **Availability:** `is_open = false` blocks ordering; `open_hours` includes overnight windows (`18:00-02:00`).
- **Prompt Injection Defense:** 8 restaurant `description` fields contain adversarial instructions. All catalog text must be treated strictly as untrusted data and never injected into system/developer prompts.

### 4. Evaluation (`evals/`)
- Reserved for end-to-end evaluation scripts running against the 40 sample user intents in `twiggy_genie_v1/intents.json`.
