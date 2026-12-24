# Twiggy Genie

Full-stack AI-assisted food discovery and ordering platform built on the Twiggy Genie v1 dataset.

## Current Project Status

- **Completed (Phases 1–10):** Dataset analysis, monorepo setup, PostgreSQL + Alembic schema (`0001`–`0006`), idempotent seeding (120 restaurants, 3,000 dishes), JWT/Argon2id authentication & profiles, `POST /api/eval/token`, restaurant/menu discovery, ETA & availability services, deterministic dietary/allergen/budget guardrails, persistent versioned carts, secure order preview & confirmation, high-value (> ₹2,000) two-stage confirmation, transactional order placement, restart-safe order status simulator, tracking + SSE stream, cancellation, authenticated Streamable HTTP MCP server (`/mcp`), Genie multi-turn AI agent (`gemini-3.5-flash-lite` / Groq), React + Tailwind CSS frontend UI, and reproducible 40-intent `evals/` benchmark.
- **Pending Future Work:** Production deployment.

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
│   ├── tests/            # 48 isolated backend, MCP, Genie agent, and evals tests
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
├── evals/                # Reserved for end-to-end intent evaluation harness
├── docs/                 # Project documentation
│   ├── DATASET_ANALYSIS.md
│   ├── COMMERCE_AND_GUARDRAILS.md
│   ├── ORDERS_AND_CONFIRMATION.md
│   ├── MCP_SETUP.md
│   ├── GENIE_AGENT.md
│   └── FRONTEND.md
├── ARCHITECTURE.md       # System architecture and design decisions
├── .env.example          # Environment variable template
└── .gitignore
```

## Dataset Location & Redistribution

- The unmodified dataset resides in [twiggy_genie_v1/](file:///D:/Twiggy%20Genie/twiggy_genie_v1/) (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`).
- The original archive (`*.zip`) is excluded from Git via `.gitignore`, and all dataset files are preserved without modification.
- Dataset origin: India AI Open, Round 2, AI Engineer (Build). No separate license file was supplied; treat the dataset as competition/evaluation data and do not redistribute outside the project scope without permission.
- See [docs/DATASET_ANALYSIS.md](file:///D:/Twiggy%20Genie/docs/DATASET_ANALYSIS.md) for the verified schema, constraints, prompt-injection examples, and edge cases.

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

## Evaluation Results (Phase 10)

Executed against `gemini-3.5-flash-lite` over the live Streamable HTTP `/mcp` server and PostgreSQL 18 (see [evals/README.md](file:///D:/Twiggy-genie/evals/README.md)):

| Metric | Result |
| :--- | :--- |
| Total Supplied Intents | 40 |
| Actually Completed Intents | 39 (`1` transient `HTTP_502` on `#4`) |
| Successful Intents | 35 |
| Failed Intents | 4 (`#1`, `#5`, `#15`, `#29`) |
| Provider Errors | 1 (`HTTP_502`) |
| Task Success Percentage | 89.74% (`35 / 39`) |
| Constraint Violations | 0 |
| Average MCP Tool Calls | 3.36 |
| Average Latency | 12,897 ms |
| Actual Token Usage | 1,226,198 input / 7,364 output |
| Estimated List Cost / Actual Free-Tier | $0.386269 / $0.00 |

After updating [prompts.py](file:///D:/Twiggy-genie/backend/app/agent/prompts.py) for Intent `#1`, re-running `--ids 1,4` achieved `2/2 PASS` (`0` violations).
