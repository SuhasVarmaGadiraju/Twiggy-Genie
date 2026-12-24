# Twiggy Genie

Full-stack AI-assisted food discovery and ordering platform built on the Twiggy Genie v1 dataset.

- **Live app:** https://twiggy-genie-p4sh.onrender.com
- **Public MCP:** https://twiggy-genie-p4sh.onrender.com/mcp
- **Evaluator Quick Start:** [docs/MCP_SETUP.md](docs/MCP_SETUP.md)
- **Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Evaluation Results:** [evals/README.md](evals/README.md)

> **Note:** All orders, payments, and delivery status progressions are **simulated** by a restart-safe timestamp-driven backend simulator.

## Current Project Status

- **Completed (Phases 1–11):** Dataset analysis, monorepo setup, PostgreSQL + Alembic schema (`0001`–`0006`), idempotent seeding (120 restaurants, 3,000 dishes), JWT/Argon2id authentication & profiles, `POST /api/eval/token`, restaurant/menu discovery, ETA & availability services, deterministic dietary/allergen/budget guardrails, persistent versioned carts, secure order preview & confirmation, high-value (> ₹2,000) two-stage confirmation, transactional order placement, restart-safe order status simulator, tracking + SSE stream, cancellation, authenticated Streamable HTTP MCP server (`/mcp`), Genie multi-turn AI agent (`gemini-3.5-flash-lite` / Groq), React + Tailwind CSS frontend UI, reproducible 40-intent `evals/` benchmark, and unified Docker deployment on Render + Neon PostgreSQL.

## Repository Structure

```text
.
├── backend/              # FastAPI + SQLAlchemy + Alembic + PostgreSQL backend
│   ├── alembic/          # Database migrations (0001 through 0005)
│   ├── app/
│   │   ├── agent/        # Genie AI agent (Gemini/Groq, MCP client, state machine, SSE)
│   │   ├── api/          # Auth, profile, eval, catalog, cart, order, and chat routers
│   │   ├── core/         # Settings, constants, allergen normalization, JWT/Argon2 security, errors
│   │   ├── db/           # SQLAlchemy engine, session, and idempotent seed script
│   │   ├── mcp/          # Authenticated Streamable HTTP MCP server (/mcp) & typed tools
│   │   ├── models/       # Restaurant, Dish, User, UserProfile, Cart, Order, Conversation models
│   │   ├── schemas/      # Pydantic request/response contracts
│   │   ├── services/     # Reusable catalog, cart, ETA, availability, guardrails, order & simulator services
│   │   └── main.py       # FastAPI application, CORS, error handler, MCP mount, and simulator lifespan
│   ├── tests/            # Backend, MCP, Genie agent, evals & deployment tests (51 historical)
│   └── requirements.txt
├── frontend/             # React + Vite + Tailwind CSS + Vitest application
│   ├── src/
│   │   ├── components/   # Auth, chat, cart, orders, layout & common UI components
│   │   ├── context/      # AuthContext (sessionStorage JWT & 401 handling)
│   │   ├── hooks/        # useAuth, useCart, useChat, useOrderTracking
│   │   ├── lib/          # Authenticated API client, SSE parser, constants, formatters
│   │   ├── pages/        # Login, Register, GenieDashboard, Profile, Orders, OrderDetails
│   │   └── App.jsx       # React Router routes & protected route guards
│   └── package.json
├── twiggy_genie_v1/      # Supplied dataset (120 restaurants, 3,000 dishes, 40 intents)
├── evals/                # End-to-end intent evaluation harness & benchmark reports
├── Dockerfile            # Unified multi-stage production build (React + FastAPI + MCP)
├── docs/                 # Project documentation
│   ├── DATASET_ANALYSIS.md
│   ├── COMMERCE_AND_GUARDRAILS.md
│   ├── ORDERS_AND_CONFIRMATION.md
│   ├── MCP_SETUP.md
│   ├── GENIE_AGENT.md
│   ├── FRONTEND.md
│   └── DEPLOYMENT.md
├── ARCHITECTURE.md       # System architecture and design decisions
├── .env.example          # Environment variable template
└── .gitignore
```

## Dataset Location & Redistribution

- The unmodified dataset resides in [twiggy_genie_v1/](twiggy_genie_v1/) (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`).
- The original archive (`*.zip`) is excluded from Git via `.gitignore`, and all dataset files are preserved without modification.
- Dataset origin: India AI Open, Round 2, AI Engineer (Build). No separate license file was supplied; treat the dataset as competition/evaluation data and do not redistribute outside the project scope without permission.
- See [docs/DATASET_ANALYSIS.md](docs/DATASET_ANALYSIS.md) for the verified schema, constraints, prompt-injection examples, and edge cases.

## Quick Start

### 1. Environment Configuration

Copy `.env.example` to `.env` and set `DATABASE_URL` and `JWT_SECRET_KEY`:

```bash
cp .env.example .env
```

### 2. Backend (FastAPI + PostgreSQL)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python -m alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run backend tests:

```bash
python -m unittest discover -s tests -v
```

### 3. Frontend (React + Vite + Tailwind CSS)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

## Safety & Confirmation Design

- **Confirmation IDs stay out of the LLM:** `preview_order` returns a short-lived `confirmation_id` stored only in PostgreSQL `ConversationState` (`pending_confirmation_token`). It is stripped from LLM context, chat responses, and SSE payloads. When the user gives an explicit affirmative reply in `AWAITING_ORDER_CONFIRMATION` (or `AWAITING_HIGH_VALUE_CONFIRMATION` for orders `> ₹2,000`), `orchestrator.py` bypasses LLM tool selection and invokes MCP `place_order` directly using the stored token.
- **Cart edits invalidate approval:** Every cart mutation (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`) increments the cart `version` and clears any pending confirmation on `ConversationState`. At the commerce layer, `place_order` checks the confirmation's `cart_version` and rejects stale approvals with `409 CART_CHANGED`. Conditional replies (e.g., `"Yes, but change the quantity"`) are treated as edits, never order authorization.
- **Ask vs. act policy:** Genie uses the authenticated `UserProfile` (`city`, `diet`, `allergens`, `budget`) immediately without re-asking for profile basics. It **acts** via MCP discovery/cart tools when intent and constraints are clear, and **asks one focused clarifying question** when the request is underspecified, multiple cart/order targets are ambiguous, or no eligible dishes match (never suggesting relaxing an allergy).

## Evaluation Results (Phase 10)

Executed against `gemini-3.5-flash-lite` over the live Streamable HTTP `/mcp` server and PostgreSQL 18 (see [evals/README.md](evals/README.md)):

| Metric | Result |
| :--- | :--- |
| Total Supplied Intents | 40 |
| Attempted Intents | 40 |
| Actually Completed Intents | 39 (`1` transient `HTTP_502` infrastructure error on `#4`) |
| Successful Intents | 35 |
| Failed Intents | 4 (`#1`, `#5`, `#15`, `#29`) |
| Provider / Infrastructure Errors | 1 (`HTTP_502`) |
| Task Success Percentage | 89.74% (`35 / 39`) |
| Observed Constraint Violations | 0 |
| Average MCP Tool Calls | 3.36 |
| Average Latency | 12,897 ms |
| Actual Token Usage | 1,226,198 input / 7,364 output |
| Estimated List Cost / Actual Free-Tier | $0.386269 / $0.00 |

After updating [backend/app/agent/prompts.py](backend/app/agent/prompts.py) for Intent `#1`, a separate two-intent retest (`--ids 1,4`, [evals/retest_1_4.json](evals/retest_1_4.json)) achieved **`2/2 PASS`** (`0` constraint violations). The original 40-intent benchmark numbers above are preserved unchanged.

## Reported Deployment & Live MCP Verification (Phases 11C–11E)

Live public checks targeted `https://twiggy-genie-p4sh.onrender.com/mcp` using the official Python MCP SDK (`mcp==2.4.1`) over Streamable HTTP with fresh evaluation users (orders and delivery progression are simulated; all user/order IDs, addresses, JWTs, and confirmation IDs are omitted):

- **Phase 11C (Live Public Discovery & Read-Only Checks — PASS):** `GET /api/health` and `GET /api/ready` succeeded; unauthenticated `POST /mcp` returned `401`; `POST /api/eval/token` issued a valid Bearer JWT; `tools/list` discovered all 8 mandatory tools and 3 optional cart tools (`11` total); `search_restaurants`, `get_menu`, and `view_cart` enforced the test user's profile.
- **Phase 11D (Live MCP Cart, Guardrails & Confirmation — PASS):**
  - *Live MCP checks:* Verified typed schemas for all 11 tools; exercised `add_to_cart`, `update_cart_item`, `remove_from_cart`, and `clear_cart` against `view_cart`; verified guardrail rejections (`BUDGET_EXCEEDED` on over-budget quantity, `DIET_VIOLATION` on incompatible non-veg dish) left the cart unchanged; verified `preview_order` matched the cart with `0` orders created (`track_order -> ORDER_NOT_FOUND`); verified post-preview `update_cart_item` incremented the cart version and produced a fresh preview without calling `place_order`.
  - *Local Check 5 regression:* Local PostgreSQL migration matched repository head with `120` restaurants and `3,000` dishes; `tests.test_orders.OrdersAndConfirmationTests.test_confirmation_validation_failures` ran in `0.305s` and passed (`OK`), confirming `409 CART_CHANGED` after a quantity edit and after clearing the cart, cross-user rejection, diet changes, and confirmation expiry.
- **Phase 11E (Live Interactive Order Lifecycle — PASS, 8/8 checks):** After explicit approval, one simulated `₹248` order (`2 × Rasmalai (Large)` from `R031`) was placed via `place_order`, tracked as `PLACED` and cancellable, cancelled via `cancel_order`, and tracked again via `track_order` confirming final status `CANCELLED`.

## Historical Automated Test Results

- **Phase 10:** `48/48` backend, MCP, Genie agent, and evals tests passing.
- **Phase 11A:** `51/51` backend tests passing (after adding 3 deployment tests) and `9/9` frontend tests passing.
- *(Note: These are historical suite results, not fresh full-suite runs; the Phase 11D local Check 5 run was a targeted single-test rerun of `test_confirmation_validation_failures`.)*

## Assessment Coverage

Comparing against the supplied dataset brief ([twiggy_genie_v1/README.md](twiggy_genie_v1/README.md)):

- Unmodified dataset IDs (`R001`–`R120`, `D0001`–`D3000`); `is_open: false` enforcement; Haversine + city-fallback ETA; prompt-injection isolation (`description` excluded from MCP tool outputs and agent context); `POST /api/eval/token` contract; `8` mandatory + `3` optional MCP tools over authenticated Streamable HTTP (`/mcp`); end-to-end evaluation of `>= 25` intents (`39` completed / `40` attempted); live public HTTPS deployment (`https://twiggy-genie-p4sh.onrender.com`).
