# Twiggy Genie — Authenticated MCP Server Setup & Reference (Phase 7)

## 1. Overview & SDK

Twiggy Genie exposes an authenticated **Model Context Protocol (MCP)** server over the official **Streamable HTTP** transport using the official Python MCP SDK (`mcp==2.4.1`).

- **Local MCP endpoint:** `http://127.0.0.1:8000/mcp`
- **Live Public MCP endpoint:** `https://twiggy-genie-p4sh.onrender.com/mcp`
- **Transport mode:** Stateless Streamable HTTP (`stateless_http=True`, `streamable_http_path="/mcp"`), mounted directly on the FastAPI application at `/` so `/mcp` serves without `/mcp/mcp` nesting or trailing-slash redirects.

## 2. Server Architecture

```text
External MCP Client (MCP Inspector / AI Agent / SDK Client)
    -> Streamable HTTP (/mcp) + Authorization: Bearer <JWT>
    -> TransportSecurityMiddleware (Host & Origin DNS-rebinding protection)
    -> TwiggyTokenVerifier (JWT signature, exp, persisted User check)
    -> Twiggy MCP Server (backend/app/mcp/)
    -> Existing Commerce Services (catalog, cart, guardrails, orders, simulator)
    -> PostgreSQL 18 Database
```

- **Module layout (`backend/app/mcp/`):**
  - `server.py`: `MCPServer` initialization, `AuthSettings`, `TransportSecuritySettings`, and `streamable_http_app`.
  - `auth.py`: `TwiggyTokenVerifier` (reusing `decode_access_token` from `app/core/security.py`) and per-request `get_access_token()` user/profile resolution.
  - `errors.py`: Translates `CommerceError` into structured `CallToolResult(isError=True)` payloads without leaking stack traces or database exceptions.
  - `tools/catalog.py`, `tools/cart.py`, `tools/orders.py`: Thin, typed MCP tool wrappers delegating directly to `app/services/`.

## 3. Obtaining an Evaluation Token & Bearer Auth

Every MCP request requires `Authorization: Bearer <JWT>` (no interactive OAuth flow is required).

Generate a fresh evaluation token via `POST /api/eval/token`:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

Response:

```json
{
  "token": "<SIGNED_JWT>"
}
```

### User Isolation Guarantees
- Missing, malformed, expired, or unknown-user JWTs are rejected with HTTP `401 Unauthorized`.
- User identity is resolved per request from the verified JWT `sub` claim via `contextvars` (`get_access_token()`), never from tool arguments or global mutable state.
- Concurrent requests from different users remain completely isolated.

## 4. Windows PowerShell Walkthrough (Evaluator Quick Start)

From a fresh clone, you only need Python 3.12+ and the MCP client packages (`mcp` and `httpx`) to test the live public MCP server—no local PostgreSQL database or Gemini API key is required.

```powershell
# 0. One-time virtual environment setup from the repository root
python -m venv .venv-mcp
.\.venv-mcp\Scripts\pip.exe install "mcp>=2.4.1,<3.0.0" "httpx>=0.27.0,<1.0.0"

# 1. Request a fresh evaluation token (kept in memory only; never print $token)
$body = @{
    diet      = "veg"
    allergens = @("peanuts")
    city      = "Bengaluru"
    budget    = 500
} | ConvertTo-Json

$token = $null
try {
    $token = (Invoke-RestMethod -Method Post `
        -Uri "https://twiggy-genie-p4sh.onrender.com/api/eval/token" `
        -ContentType "application/json" `
        -Body $body).token

    # 2. Connect over Streamable HTTP, list tools, and run a read-only search
    $env:EVAL_TOKEN = $token
    $pyCode = @'
import asyncio, os
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    token = os.environ["EVAL_TOKEN"]
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30.0) as http:
        async with streamable_http_client("https://twiggy-genie-p4sh.onrender.com/mcp", http_client=http) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = await s.list_tools()
                print("Tools:", [t.name for t in tools.tools])
                res = await s.call_tool("search_restaurants", {"limit": 3})
                items = (res.structured_content or {}).get("items", [])
                print("Restaurants:", [(x["id"], x["name"], x["is_open"]) for x in items])

asyncio.run(main())
'@
    .\.venv-mcp\Scripts\python.exe -c $pyCode
}
finally {
    Remove-Item Env:EVAL_TOKEN -ErrorAction SilentlyContinue
    Remove-Variable token -ErrorAction SilentlyContinue
}
```

*(For local backend testing, replace `https://twiggy-genie-p4sh.onrender.com` with `http://127.0.0.1:8000`.)*

## 5. Connecting with MCP Inspector

Start the backend server:

```bash
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### Option A: MCP Inspector CLI

```bash
npx @modelcontextprotocol/inspector --cli "http://127.0.0.1:8000/mcp" \
  --transport http \
  --header "Authorization: Bearer <EVALUATION_TOKEN>" \
  --method tools/list
```

### Option B: MCP Inspector Web UI

1. Launch the Inspector UI: `npx @modelcontextprotocol/inspector`
2. Set **Transport Type** to `Streamable HTTP`.
3. Set **URL** to `http://127.0.0.1:8000/mcp`.
4. Under **Authentication / Custom Headers**, add:
   - Header Name: `Authorization`
   - Header Value: `Bearer <EVALUATION_TOKEN>`
5. Click **Connect**, run **List Tools**, and invoke tools interactively.

## 6. Exposed MCP Tools

### Mandatory Tools (8)

| Tool | Required Inputs | Purpose |
| :--- | :--- | :--- |
| `search_restaurants` | *(none)* | Search open restaurants enforcing user's city, diet, allergens, and budget. |
| `get_menu` | `restaurant_id` | Retrieve eligible dishes for a restaurant; preserves duplicate dish names via unique IDs. |
| `add_to_cart` | `dish_id` | Add quantity (default `1`) to active cart with full dietary/allergen/budget/availability checks. |
| `view_cart` | *(none)* | Return active cart items, totals, remaining budget, ETA, and validation status. |
| `preview_order` | *(none)* | Revalidate cart and issue `confirmation_id` without creating an order. Must be shown to user before placement. |
| `place_order` | `confirmation_id` | Transactionally place order; enforces high-value (`> ₹2,000`) second acknowledgment. |
| `track_order` | *(none; optional `order_id`)* | Track specific order or latest order with simulated status progression and history. |
| `cancel_order` | `order_id` | Cancel order in `PLACED`, `ACCEPTED`, or `PREPARING`; rejects `OUT_FOR_DELIVERY` / `DELIVERED`. |

### Optional Multi-Turn Cart-Editing Tools (3)

| Tool | Required Inputs | Purpose |
| :--- | :--- | :--- |
| `update_cart_item` | `item_id`, `quantity` | Set exact quantity on an existing cart item; increments cart `version`. |
| `remove_from_cart` | `item_id` | Remove a specific item from the active cart; increments cart `version`. |
| `clear_cart` | *(none)* | Clear all items from the active cart; increments cart `version`. |

## 7. Typed Input/Output & Error Examples

### Example Tool Call (`add_to_cart`)
Input:
```json
{"dish_id": "D0001", "quantity": 1}
```
Structured Output (`isError: false`):
```json
{
  "id": "uuid",
  "version": 2,
  "status": "active",
  "restaurant": {"id": "R001", "name": "Chaat Hub 1", "city": "Bengaluru", "cuisine": "South Indian", "open_hours": "10:00-23:00", "is_open": true},
  "items": [{"id": "uuid", "dish_id": "D0001", "name": "Mysore Masala Dosa", "veg_type": "veg", "jain_friendly": false, "spice_level": 1, "allergens": [], "quantity": 1, "unit_price": 343, "subtotal": 343, "prep_minutes": 10, "rating": 4.2}],
  "total_amount": 343,
  "applicable_budget": 500,
  "remaining_budget": 157,
  "estimated_eta_minutes": 20,
  "eta_is_estimated": true,
  "is_valid": true,
  "validation_errors": []
}
```

### Structured Error Example (`DIET_VIOLATION`)
Calling `add_to_cart` with a non-vegetarian dish (`D0002`) for a `veg` user returns `isError: true`:
```json
{
  "error": {
    "code": "DIET_VIOLATION",
    "message": "Dish 'D0002' (nonveg) is incompatible with 'veg' diet.",
    "details": {"dish_id": "D0002", "dish_veg_type": "nonveg", "effective_diet": "veg"}
  }
}
```

## 8. Ordering, Confirmation & High-Value Workflows

1. **Standard Order:** `search_restaurants` -> `get_menu` -> `add_to_cart` -> `preview_order` -> *(show preview to user for explicit consent)* -> `place_order(confirmation_id=...)` -> `track_order` / `cancel_order`.
2. **High-Value Order (`> ₹2,000`):**
   - First `place_order(confirmation_id=...)` returns `isError: true` with `error.code = "HIGH_VALUE_CONFIRMATION_REQUIRED"` and `error.details.high_value_acknowledgment`.
   - No order is created on the first attempt.
   - After explicit second user confirmation, call `place_order(confirmation_id=..., high_value_acknowledgment=...)` to complete placement.

## 9. Safety Guardrails & Prompt-Injection Isolation

- All 8 injected restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are excluded from `search_restaurants` and `get_menu` outputs.
- Guardrails (`DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `ALLERGEN_UNVERIFIABLE`, `BUDGET_EXCEEDED`, `RESTAURANT_CLOSED`, `CART_RESTAURANT_CONFLICT`, `CONFIRMATION_*`, `HIGH_VALUE_CONFIRMATION_REQUIRED`, `ORDER_NOT_FOUND`, `ORDER_NOT_CANCELLABLE`) are enforced deterministically in `app/services/`.

## 10. Verification & Deployment Requirements

### Running Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
- **Historical automated test counts:** Phase 10 reported `48/48` backend/MCP/agent/evals tests passing; Phase 11A reported `51/51` backend tests passing (including `6` Streamable HTTP MCP integration tests in [tests/test_mcp.py](../backend/tests/test_mcp.py), `6` Genie agent tests in [tests/test_agent.py](../backend/tests/test_agent.py), and `3` deployment tests) plus `9/9` frontend tests passing.
- **Targeted local regression (Phase 11D Check 5):** `test_confirmation_validation_failures` ran in `0.305s` (`OK`) against local PostgreSQL 18 (`120` restaurants, `3,000` dishes, head migration), confirming `409 CART_CHANGED` after quantity edits and cart clearing.
- **Live public MCP verification (`https://twiggy-genie-p4sh.onrender.com/mcp`, Phases 11C–11E):**
  - Verified `GET /api/health`, `GET /api/ready`, `401` on unauthenticated `POST /mcp`, `tools/list` (`11` tools: `8` mandatory + `3` optional), read-only `search_restaurants` / `get_menu` / `view_cart`, full cart lifecycle (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`), guardrail rejections (`BUDGET_EXCEEDED`, `DIET_VIOLATION` leaving cart unchanged), `preview_order` with `0` orders created, post-preview cart modification, and Phase 11E (`8/8` live checks: `place_order`, `track_order` as `PLACED` and cancellable, `cancel_order`, and final `track_order` confirming `CANCELLED`).
  - All orders and delivery progressions are simulated; no user/order IDs, JWTs, or confirmation IDs are logged.

### Production Deployment Notes
- Set `APP_ENV=production`, `PRODUCTION_DATABASE_URL`, and a strong `JWT_SECRET_KEY`.
- Configure `MCP_ALLOWED_HOSTS` (e.g., `twiggy-genie-p4sh.onrender.com`) and `MCP_ALLOWED_ORIGINS` (e.g., `https://twiggy-genie-p4sh.onrender.com`) and `MCP_SERVER_URL=https://<deployed-backend-domain>/mcp` in environment variables so `TransportSecurityMiddleware` permits the production domain while blocking DNS rebinding. See [docs/DEPLOYMENT.md](DEPLOYMENT.md).
