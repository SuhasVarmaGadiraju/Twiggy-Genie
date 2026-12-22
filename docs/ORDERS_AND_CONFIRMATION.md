# Twiggy Genie — Orders, Confirmation Security & Simulator (Phase 6)

## 1. Why Confirmation Is Enforced in Backend Code (Not Only the AI Agent)

- **The LLM is not an authorization boundary:** Prompts, tool outputs, and restaurant descriptions can be manipulated via prompt injection (such as the 8 injected descriptions in the dataset).
- **Server-side authority:** The backend independently enforces ordering permissions, dietary/allergen/budget guardrails, and restaurant availability.
- **Cryptographic binding:** Every `confirmation_id` is generated server-side via `secrets.token_urlsafe(32)`, stored only as a SHA-256 `token_hash` in `order_confirmations`, and bound to `user_id`, `cart_id`, `cart_version`, `cart_fingerprint`, `constraint_fingerprint`, `validated_total`, and `expires_at`.
- **Transactional replay protection:** `place_order` executes inside a database transaction with `SELECT ... FOR UPDATE` row locks on `OrderConfirmation` and `Cart`, plus a `UNIQUE` constraint on `orders.confirmation_id`, preventing duplicate purchases under concurrent requests.
- **Trust boundary:** The backend enforces confirmation tokens and high-value challenge credentials; an external MCP client / Genie agent is responsible for obtaining genuine user consent before submitting them.

## 2. Database Models (Migration `0005_orders_and_confirmations`)

- **`order_confirmations`:** `id`, `token_hash` (unique SHA-256), `user_id`, `cart_id`, `cart_version`, `cart_fingerprint`, `constraint_fingerprint`, `validated_total`, `high_value_required`, `high_value_challenge_hash`, `high_value_acknowledged_at`, `invalidated`, `created_at`, `expires_at`, `consumed_at`.
- **`orders`:** `id`, `user_id`, `restaurant_id`, `cart_id`, `confirmation_id` (unique FK), `status`, `total_amount`, `estimated_eta_minutes`, `eta_is_estimated`, `delivery_address`, `delivery_city`, `placed_at`, `updated_at`, `cancelled_at`, `cancellation_reason`.
- **`order_items`:** Immutable snapshots (`dish_id`, `dish_name`, `unit_price`, `quantity`, `subtotal`) so historical orders never change if catalog prices change.
- **`order_status_history`:** Chronological audit trail with `UNIQUE(order_id, status)` preventing duplicate transitions.

## 3. Confirmation & High-Value (> ₹2,000) Protocol

1. **`POST /api/orders/preview` (`preview_order`):** Revalidates cart, guardrails, availability, and ETA; issues an opaque `confirmation_id` expiring in `ORDER_CONFIRMATION_TTL_SECONDS` (default `300s`). Never creates an order.
2. **`POST /api/orders/place` (`place_order`):**
   - For totals `<= ₹2,000`: places the order atomically, snapshots `OrderItem`s, records `PLACED`, marks confirmation consumed, converts the cart, and creates a fresh empty active cart.
   - For totals `> ₹2,000`: if unacknowledged, generates a `high_value_challenge_hash`, commits it, and returns `409 HIGH_VALUE_CONFIRMATION_REQUIRED` with the `high_value_acknowledgment` challenge token. The client/agent must obtain explicit second user consent and either pass `high_value_acknowledgment` to `POST /api/orders/place` or call `POST /api/orders/acknowledge-high-value` first.
   - Any cart mutation (`version` or `cart_fingerprint` mismatch) or guardrail/profile change (`constraint_fingerprint` mismatch) invalidates the confirmation (`409 CART_CHANGED` / `409 CONFIRMATION_INVALIDATED`).

## 4. Restart-Safe Order Status Simulator & Cancellation Policy

- **Lifecycle:** `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` (terminal), plus `CANCELLED` (terminal).
- **Simulator:** Driven by elapsed time from `orders.placed_at` (`ORDER_SIM_STEP_SECONDS`, default `5s` per stage for live demo; `is_simulated = true`). Reconciled periodically via FastAPI `lifespan` AND on-demand during `track_order`, `list_orders`, and `cancel_order` using `SELECT ... FOR UPDATE` + `ON CONFLICT DO NOTHING` on `order_status_history`. No intermediate statuses are ever skipped after a restart.
- **Cancellation (`POST /api/orders/{order_id}/cancel`):**
  - Allowed in `PLACED`, `ACCEPTED`, `PREPARING`.
  - Rejected in `OUT_FOR_DELIVERY` and `DELIVERED` (`409 ORDER_NOT_CANCELLABLE`).
  - Repeated cancellation returns `409 ORDER_ALREADY_CANCELLED`.
  - Reconciles simulator status atomically before checking eligibility.

## 5. Endpoints & Error Codes

- `POST /api/orders/preview`
- `POST /api/orders/acknowledge-high-value`
- `POST /api/orders/place`
- `GET /api/orders`, `GET /api/orders/latest`, `GET /api/orders/{order_id}`, `GET /api/orders/{order_id}/track`
- `POST /api/orders/{order_id}/cancel`
- Error codes: `EMPTY_CART`, `CONFIRMATION_REQUIRED`, `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CONFIRMATION_INVALIDATED`, `CART_CHANGED`, `ORDER_TOTAL_CHANGED`, `HIGH_VALUE_CONFIRMATION_REQUIRED`, `HIGH_VALUE_CONFIRMATION_INVALID`, `ORDER_NOT_FOUND`, `ORDER_NOT_CANCELLABLE`, `ORDER_ALREADY_CANCELLED`.
