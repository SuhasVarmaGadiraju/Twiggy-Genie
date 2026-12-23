# Twiggy Genie — Frontend Architecture & Reference (Phase 9)

## 1. Stack & Structure

- **Framework:** React 19 + Vite 6 + Tailwind CSS v4 + React Router + Lucide React
- **Testing:** Vitest + React Testing Library + jsdom
- **Design System:** Warm cream background (`#FAF7F2`), refined orange primary accent (`#EA580C`), charcoal text (`#1C1917`), soft neutral cards (`#FFFFFF` / `#F5F0E8`), subtle borders (`#E7E0D6`), keyboard-visible focus rings, and `prefers-reduced-motion` support.

```text
frontend/src/
├── context/AuthContext.jsx      # Session restoration, login/register/logout, 401 handler
├── hooks/
│   ├── useAuth.js
│   ├── useCart.js               # Authoritative REST cart state & mutations
│   ├── useChat.js               # Conversation state, SSE chat stream, preview invalidation
│   └── useOrderTracking.js      # Live order-status SSE + polling fallback
├── lib/
│   ├── api.js                   # Centralized Bearer-authenticated API client
│   ├── sse.js                   # Fetch + ReadableStream SSE frame parser
│   ├── constants.js             # Cities, diets, allergens, tool labels, starter prompts
│   └── formatters.js            # INR currency, dates, short order IDs, error normalization
├── components/
│   ├── common/                  # ProtectedRoute, ErrorBanner, StatusBadge
│   ├── layout/                  # Responsive Sidebar + mobile drawer
│   ├── chat/                    # ChatPanel, ToolTrace, OrderPreviewCard
│   ├── cart/                    # CartPanel (desktop sidebar + mobile drawer)
│   └── orders/                  # OrderTimeline, CancelOrderDialog
└── pages/                       # Login, Register, GenieDashboard, Profile, Orders, OrderDetails
```

## 2. Authentication & Session Flow

- Uses `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).
- Access tokens are stored in `sessionStorage` (`twiggy_genie_token`) and sent in `Authorization: Bearer <JWT>` headers — never in URLs or visible UI.
- `401` responses trigger automatic session clearing and redirect to `/login`.

## 3. Chat SSE Streaming, Tool Trace & Confirmation UI

- `POST /api/chat/conversations/{id}/stream` is consumed via `streamSseRequest` (`fetch` + `AbortController`).
- Live tool lifecycle events (`tool_call_started`, `tool_call_completed`, `tool_call_failed`) render in `ToolTrace` using user-friendly descriptions (`"Finding suitable restaurants"`, `"Preparing your order preview"`, etc.) without exposing JWTs, API keys, or raw confirmation tokens.
- Assistant responses render via `SafeMarkdown.jsx` (pure React elements for paragraphs, bullet/numbered lists, `**bold**`, and inline `` `code` ``) with zero raw HTML injection (`dangerouslySetInnerHTML` is never used).
- Assistant text (`assistant_delta`) is emitted per provider turn after the model finishes its response; tool events stream incrementally in real time.
- `OrderPreviewCard` renders only when the conversation is in `AWAITING_ORDER_CONFIRMATION` or `AWAITING_HIGH_VALUE_CONFIRMATION`, sending explicit confirmation messages (`"Yes, place the order."` or `"Confirm order"` for `> ₹2,000` second stage) through the conversation workflow. Any manual cart edit invalidates stale previews.
- **Budget Precedence:** When a user's saved profile `budget` is stricter than a higher amount requested in chat, the backend guardrail enforces `min(profile.budget, request.max_budget)` and Genie explains that the saved profile budget cap applies.

## 4. Live Order Tracking

- `OrderDetails` (`/orders/:orderId`) connects to `GET /api/orders/{orderId}/stream` (SSE) and automatically falls back to polling `GET /api/orders/{orderId}/track` if the stream disconnects.
- Displays the 5-stage lifecycle (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`) plus `CANCELLED`, status timestamps, simulated delivery notice, and `CancelOrderDialog` when eligible.

## 5. Setup & Commands

```bash
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173
npm run lint     # ESLint
npm test         # Vitest unit & component suite (8/8 tests)
npm run build    # Production Vite bundle
```

## 6. Manual Browser Verification (Completed)

The complete full-stack workflow was manually verified in a live browser against `http://127.0.0.1:5173` and `http://127.0.0.1:8000`:
1. **Authentication:** Logged in via `/login` and verified session persistence and redirect to the Genie Dashboard (`/`).
2. **Genie Chat & Tool Trace:** Sent natural-language ordering requests, observed live SSE tool-call traces (`Finding suitable restaurants`, `Adding your selected dish`, `Preparing your order preview`), and verified structured recommendations.
3. **Live Cart Synchronization:** Confirmed cart items, quantities, subtotals, remaining budget, and ETA updated in real time in the right-hand cart panel.
4. **Order Preview & Explicit Confirmation:** Verified the `OrderPreviewCard` rendered and required explicit user confirmation before calling `place_order`.
5. **Order Placement & Delivery Tracking:** Verified order creation, navigation to `/orders/:orderId`, and simulated status progression (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) via `/api/orders/{orderId}/stream`.

## 7. Known Limitations

- `assistant_delta` emits full turn text after each LLM step rather than character-by-character token streaming.
- Automated `chrome_devtools` MCP browser verification requires Chrome remote debugging (`chrome://inspect/#remote-debugging`); unit/component tests, production build, and manual browser E2E verification are completed.
