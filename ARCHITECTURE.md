# Twiggy Genie Architecture

## Overview

Twiggy Genie is a full-stack commerce and conversational ordering application structured as a monorepo with a FastAPI backend, PostgreSQL 18 (SQLAlchemy 2.x + Alembic), and a React + Vite + Tailwind CSS frontend baseline.

## Implemented Components (Phases 1–11)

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
- **MCP Server (`app/mcp/`):** Authenticated stateless Streamable HTTP MCP server (`mcp==2.4.1`) mounted at `/mcp`, reusing `decode_access_token` (`TwiggyTokenVerifier`) and `app/services/` for 8 mandatory tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) and 3 optional cart-editing tools (`update_cart_item`, `remove_from_cart`, `clear_cart`). See [docs/MCP_SETUP.md](docs/MCP_SETUP.md).
- **Genie AI Agent (`app/agent/`, `app/api/routes/chat.py`, migration `0006_conversations_agent_state`):** Multi-turn conversational ordering agent powered by configurable `GeminiProvider` / `GroqProvider`, connecting to `/mcp` via `TwiggyMCPClient`, enforcing an application-controlled confirmation state machine, per-user conversation memory, and SSE streaming (`/api/chat/conversations/*`). See [docs/GENIE_AGENT.md](docs/GENIE_AGENT.md).
  - *Confirmation isolation:* `confirmation_id` and `high_value_acknowledgment` tokens are persisted only on `ConversationState` in PostgreSQL, stripped from LLM context/SSE/chat responses, and injected by `orchestrator.py` only when `workflow_state` is `AWAITING_ORDER_CONFIRMATION` or `AWAITING_HIGH_VALUE_CONFIRMATION` and the user gives an unambiguous affirmative reply.
  - *Cart-edit invalidation:* Any cart mutation increments the cart `version` and clears pending confirmations on `ConversationState`; `place_order` also rejects stale confirmations with `409 CART_CHANGED`.
  - *Ask vs. act:* Genie uses the authenticated `UserProfile` immediately and acts when constraints are clear, asking one focused clarifying question only when underspecified, ambiguous across multiple cart/order items, or when no eligible dishes match (never suggesting relaxing an allergy).

### 2. Frontend (`frontend/`)
- **Stack:** React 19 + Vite 6 + Tailwind CSS v4 + React Router + Lucide React + Vitest.
- **Implemented Scope:** Complete customer & Genie AI interface (`Login`, `Register`, `GenieDashboard`, `Profile`, `Orders`, `OrderDetails`), fetch-based SSE streaming for Genie chat (`/api/chat/conversations/{id}/stream`) and live order tracking (`/api/orders/{id}/stream`), readable tool-call trace, live cart synchronization, and application-controlled confirmation & high-value UI. See [docs/FRONTEND.md](docs/FRONTEND.md).

### 3. Dataset (`twiggy_genie_v1/`), Evaluation (`evals/`), & Deployment (`Dockerfile`)
- **Dataset & Commerce Docs:** See [docs/DATASET_ANALYSIS.md](docs/DATASET_ANALYSIS.md), [docs/COMMERCE_AND_GUARDRAILS.md](docs/COMMERCE_AND_GUARDRAILS.md), and [docs/ORDERS_AND_CONFIRMATION.md](docs/ORDERS_AND_CONFIRMATION.md).
- **Evaluation Harness (`evals/`):** Reproducible end-to-end benchmark against `twiggy_genie_v1/intents.json` (`35/39` completed = `89.74%`, `0` constraint violations; see [evals/README.md](evals/README.md)).
- **Production Deployment:** Unified multi-stage [Dockerfile](Dockerfile) serving the Vite React build, FastAPI API, `/mcp` Streamable HTTP server, and simulated order progression on Render + Neon PostgreSQL (`https://twiggy-genie-p4sh.onrender.com`; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).
