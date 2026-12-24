# Twiggy Genie — Unified Production Deployment Guide (Phase 11A)

## 1. Deployment Architecture

Twiggy Genie deploys as a **single unified Docker container** serving the React SPA, FastAPI commerce API, Genie AI agent, SSE streams, and authenticated Streamable HTTP MCP server under **one public HTTPS origin**, backed by **Neon PostgreSQL**:

```text
Public HTTPS Origin (https://<your-service>.onrender.com)
├── GET  /assets/*, /, /login, /orders/*, /profile  -> React production build (frontend_dist)
├── GET  /api/health                                -> Lightweight health check (Render Health Check Path)
├── GET  /api/ready                                 -> PostgreSQL readiness check (SELECT 1, no LLM call)
├── POST /api/eval/token                            -> Assessment Bearer JWT issuance
├── *    /api/*                                     -> Commerce, Auth, Profile, Chat SSE, Order Tracking SSE
└── *    /mcp                                       -> Authenticated Streamable HTTP MCP Server (11 tools)
                                                       (Genie internal calls use http://127.0.0.1:$PORT/mcp)
```

## 2. Docker Build & Start Commands

Build and run locally (when Docker daemon is running):

```bash
docker build -t twiggy-genie:latest .

docker run --rm -p 8000:8000 \
  -e APP_ENV=production \
  -e DEBUG=false \
  -e PRODUCTION_DATABASE_URL="postgresql+psycopg://<user>:<password>@<neon-host>/<db>?sslmode=require" \
  -e JWT_SECRET_KEY="<strong-random-secret>" \
  -e LLM_PROVIDER=gemini \
  -e LLM_MODEL=gemini-3.5-flash-lite \
  -e GEMINI_API_KEY="<your-gemini-key>" \
  -e MCP_SERVER_URL="http://127.0.0.1:8000/mcp" \
  -e MCP_ALLOWED_HOSTS="127.0.0.1:*,localhost:*" \
  -e MCP_ALLOWED_ORIGINS="http://127.0.0.1:8000,http://localhost:8000" \
  -e CORS_ORIGINS="http://127.0.0.1:8000" \
  twiggy-genie:latest
```

On container startup, [start_prod.py](file:///D:/Twiggy-genie/backend/scripts/start_prod.py) automatically:
1. Validates `PRODUCTION_DATABASE_URL` (refuses `sqlite`, `localhost`, or `127.0.0.1` when `APP_ENV=production`).
2. Runs `alembic upgrade head` (using `DIRECT_DATABASE_URL` if provided, else `PRODUCTION_DATABASE_URL`).
3. Checks `restaurants` and `dishes` counts; runs idempotent `seed_database()` **only** if counts are not `(120, 3000)` (never deletes customer data on restart).
4. Verifies `(120, 3000)` catalog records and launches `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1`.

## 3. Render Dashboard Configuration

1. **Service Type:** Web Service
2. **Runtime / Language:** Docker (uses root [Dockerfile](file:///D:/Twiggy-genie/Dockerfile))
3. **Branch:** `main`
4. **Build Command / Start Command:** Handled by `Dockerfile` (`CMD ["python", "scripts/start_prod.py"]`)
5. **Health Check Path:** `/api/health`
6. **Instance Type:** Free or Starter (1 worker; in-process order simulator runs inside FastAPI lifespan)

## 4. Required Production Environment Variables

Never commit real secrets. Set these in Render's Environment tab:

| Variable | Example / Placeholder | Notes |
| :--- | :--- | :--- |
| `APP_ENV` | `production` | Enables `PRODUCTION_DATABASE_URL` enforcement & loopback internal MCP URL |
| `DEBUG` | `false` | Disables debug mode |
| `PRODUCTION_DATABASE_URL` | `postgresql+psycopg://<user>:<pass>@<neon-pooler-host>/<db>?sslmode=require` | Required; URL-encode special password characters (`@` -> `%40`) |
| `DIRECT_DATABASE_URL` | `postgresql+psycopg://<user>:<pass>@<neon-direct-host>/<db>?sslmode=require` | Optional direct Neon URL for Alembic migrations |
| `JWT_SECRET_KEY` | `<64-char-random-hex>` | Independent production signing secret |
| `LLM_PROVIDER` | `gemini` | `gemini` or `groq` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Active tool-calling model |
| `GEMINI_API_KEY` | `<your-gemini-api-key>` | Required when `LLM_PROVIDER=gemini` |
| `MCP_SERVER_URL` | `https://<your-app>.onrender.com/mcp` | Public MCP endpoint URL |
| `MCP_ALLOWED_HOSTS` | `<your-app>.onrender.com` | Public hostname for `TransportSecurityMiddleware` (`127.0.0.1:*` & `localhost:*` are always included) |
| `MCP_ALLOWED_ORIGINS` | `https://<your-app>.onrender.com` | Public HTTPS origin for MCP Inspector / browser clients |
| `CORS_ORIGINS` | `https://<your-app>.onrender.com` | Allowed browser origins |
| `DATASET_DIR` | `/app/twiggy_genie_v1` | Set in Dockerfile |
| `FRONTEND_DIST_DIR` | `/app/frontend_dist` | Set in Dockerfile |

## 5. Neon Migration & Seeding Notes

- Neon URLs ending in `-pooler` are supported for runtime queries; if Alembic DDL requires a direct connection, set `DIRECT_DATABASE_URL` to Neon's non-pooled connection string.
- If local corporate/ISP firewalls block outbound TCP `5432` to Neon, run migrations and seeding from the Render container startup (`start_prod.py`) or Render Shell.

## 6. Post-Deploy Verification (REST, MCP & SSE)

```bash
# 1. Health & DB readiness
curl -fsS https://<your-app>.onrender.com/api/health
curl -fsS https://<your-app>.onrender.com/api/ready

# 2. Evaluation token
TOKEN=$(curl -fsS -X POST https://<your-app>.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' | jq -r .token)

# 3. MCP Inspector CLI over public HTTPS
npx @modelcontextprotocol/inspector --cli "https://<your-app>.onrender.com/mcp" \
  --transport http \
  --header "Authorization: Bearer $TOKEN" \
  --method tools/list
```

## 7. Cold-Start Limitations, Troubleshooting & Rollback

- **Cold starts (Render Free Tier):** Free web services spin down after inactivity (~15 min), causing a 30–60s cold start on the next request. Simulated order statuses reconcile automatically from persisted `placed_at` timestamps upon wake-up.
- **421 Invalid Host / 403 Invalid Origin on `/mcp`:** Verify `MCP_ALLOWED_HOSTS` includes `<your-app>.onrender.com` (without `https://`) and `MCP_ALLOWED_ORIGINS` includes `https://<your-app>.onrender.com`.
- **Rollback:** In Render Dashboard -> **Events / Deploys**, select the previous healthy deploy and click **Rollback to this deploy**, or `git revert` on `main`.
