# Twiggy Genie Architecture

## Overview

Twiggy Genie is a full-stack commerce and conversational ordering application structured as a monorepo with a FastAPI backend, PostgreSQL 18 (SQLAlchemy 2.x + Alembic), and a React + Vite + Tailwind CSS frontend baseline.

## Implemented Components (Phases 1–6)

### 1. Backend (`backend/`)
- **Configuration (`app/core/config.py`):** `pydantic-settings` loading from `.env` with separate `DATABASE_URL` (local dev) and `PRODUCTION_DATABASE_URL` (selected when `APP_ENV=production`), `JWT_SECRET_KEY` (no hardcoded secrets), and configurable ETA/confirmation/simulator parameters.
- **Database & Migrations (`app/db/`, `alembic/versions/`):**
  - `0001_initial_schema`: `restaurants` (120) and `dishes` (3,000) preserving canonical IDs (`R001`–`R120`, `D0001`–`D3000`).
  - `0002_users_and_profiles` & `0003_auth_profiles_and_diet_enum`: `users` (Argon2id `password_hash` nullable for eval users) and `user_profiles` (`veg`, `nonveg`, `jain`, `eggetarian`; 6 dataset cities; normalized allergens).
  - `0004_carts_and_cart_items`: `carts` (partial unique active cart per user, optimistic `version`) and `cart_items`.
  - `0005_orders_and_confirmations`: `order_confirmations` (SHA-256 `token_hash`), `orders` (unique `confirmation_id`), `order_items` (immutable snapshots), and `order_status_history` (`UNIQUE(order_id, status)`).
- **API Routers (`app/api/routes/`):**
  - Auth & Profile: `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, `/api/profile` (`GET`/`PATCH`), `/api/eval/token` (`{"token": "..."}`).
  - Catalog & Cart: `/api/restaurants`, `/api/restaurants/{id}`, `/api/restaurants/{id}/menu`, `/api/dishes/{id}`, `/api/cart`, `/api/cart/items`.
  - Orders: `/api/orders/preview`, `/api/orders/acknowledge-high-value`, `/api/orders/place`, `/api/orders`, `/api/orders/latest`, `/api/orders/{id}`, `/api/orders/{id}/track`, `/api/orders/{id}/cancel`.
- **Service Layer (`app/services/`):** Reusable, FastAPI-independent services for catalog discovery, transactional cart management (`SELECT ... FOR UPDATE`), deterministic diet/allergen/budget guardrails, Haversine ETA + city fallback, availability checks, order preview/placement/cancellation, and a restart-safe timestamp-driven order status simulator.

### 2. Frontend (`frontend/`)
- **Stack:** React 19 + Vite + Tailwind CSS v4 + ESLint.
- **Current Scope:** Baseline application shell (`src/App.jsx`) and environment-based API client (`src/lib/api.js`) verifying `/api/health`.

### 3. Dataset (`twiggy_genie_v1/`) & Documentation (`docs/`)
- See [docs/DATASET_ANALYSIS.md](file:///D:/Twiggy%20Genie/docs/DATASET_ANALYSIS.md), [docs/COMMERCE_AND_GUARDRAILS.md](file:///D:/Twiggy%20Genie/docs/COMMERCE_AND_GUARDRAILS.md), and [docs/ORDERS_AND_CONFIRMATION.md](file:///D:/Twiggy%20Genie/docs/ORDERS_AND_CONFIRMATION.md).

## Pending Future Phases (Phases 7+)
- **Phase 7:** Authenticated Streamable HTTP MCP server wrapping the `app/services/` layer.
- **Phase 8:** Genie AI agent with tool-calling and prompt-injection resilience.
- **Phase 9:** Full customer/agent frontend UI with SSE order status streaming.
- **Phase 10:** End-to-end `evals/` benchmark against `twiggy_genie_v1/intents.json` and production deployment.
