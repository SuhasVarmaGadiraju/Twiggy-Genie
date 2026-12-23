# Twiggy Genie — Conversational Food-Ordering AI Agent (Phase 8)

## 1. Architecture Overview

```text
Authenticated User
    -> Chat REST / SSE API (/api/chat/conversations/*)
    -> Conversation Manager + Confirmation State Machine (PostgreSQL)
    -> LLM Provider Abstraction (Gemini / Groq)
    -> Official MCP Streamable HTTP Client (TwiggyMCPClient)
    -> Twiggy MCP Server (/mcp, Bearer JWT)
    -> Existing Commerce Services & Deterministic Guardrails
    -> PostgreSQL 18
```

Genie is implemented in `backend/app/agent/`:
- `orchestrator.py`: Bounded multi-turn tool-calling loop (`AGENT_MAX_TOOL_CALLS`), state updates, and SSE event emission.
- `mcp_client.py`: Official `mcp.client.streamable_http` client forwarding the user's Bearer JWT to `/mcp` and discovering real tool schemas.
- `providers/`: Pluggable `BaseLLMProvider` with `GeminiProvider` (`google-genai==3.12.0`) and `GroqProvider` (`groq==1.7.0`).
- `confirmation.py`: Deterministic, application-controlled confirmation state machine (`authorize_place_order`, `is_explicit_confirmation`).
- `constraints.py`: Request constraint extraction (narrowing only) and LLM output sanitization.
- `conversation.py`: Per-user `Conversation`, `ConversationMessage`, and `ConversationState` persistence.
- `metrics.py`: Per-turn latency, tool-call, token-usage, and safety-rejection metrics.
- `streaming.py`: Server-Sent Events (SSE) contract.
- `prompts.py`: Concise behavioral system prompt + untrusted-data-free turn context.

## 2. LLM Provider Configuration

Configure in `.env` (never commit secrets):

```env
LLM_PROVIDER=gemini          # or groq
LLM_MODEL=gemini-3.5-flash-lite   # or llama-3.3-70b-versatile for groq
GEMINI_API_KEY=              # required when LLM_PROVIDER=gemini
GROQ_API_KEY=                # required when LLM_PROVIDER=groq
MCP_SERVER_URL=http://127.0.0.1:8000/mcp
AGENT_MAX_TOOL_CALLS=8
AGENT_REQUEST_TIMEOUT_SECONDS=30
```

Provider failures (`PROVIDER_NOT_CONFIGURED`, `PROVIDER_AUTH_ERROR`, `PROVIDER_RATE_LIMITED`, `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`, `PROVIDER_MALFORMED_RESPONSE`) are mapped to structured HTTP/SSE errors without leaking credentials or stack traces.

## 3. Core Design Decisions (Interview Reference)

### A. Ask-Versus-Act Policy
Genie uses the authenticated `UserProfile` (`city`, `diet`, `allergens`, `budget`) immediately so it never re-asks for profile basics. It **acts** (via `search_restaurants` / `get_menu` / `add_to_cart`) when intent and constraints are clear, and **asks one focused clarifying question** when:
- The request is underspecified (e.g., `"something nice"`).
- Multiple cart/order targets are ambiguous (e.g., `"make it two"` with 3 items in cart, or `"cancel my order"` with multiple active orders).
- No matching dishes exist (explaining honestly and asking which non-safety preference to relax, never suggesting relaxing an allergy).

### B. Why Genie Uses the Same MCP Server as External Assistants
Connecting Genie to `/mcp` via `TwiggyMCPClient` eliminates duplicate commerce logic and guarantees **parity**: Genie has the exact same capabilities, schemas, Bearer JWT authentication, and deterministic guardrails as any external MCP client (such as MCP Inspector or third-party AI assistants).

### C. Why Order Confirmation Is Implemented Outside the LLM
The LLM is a language interface, not an authorization boundary. Prompt injections inside catalog data or user messages can attempt to trick the model into calling `place_order`. Therefore:
1. `ConversationState.workflow_state` (`IDLE`, `DISCOVERING`, `CART_READY`, `AWAITING_CLARIFICATION`, `AWAITING_ORDER_CONFIRMATION`, `AWAITING_HIGH_VALUE_CONFIRMATION`, `ORDER_PLACED`) is owned by backend application code.
2. `authorize_place_order()` blocks `place_order` before MCP execution unless `workflow_state` is `AWAITING_ORDER_CONFIRMATION` (or `AWAITING_HIGH_VALUE_CONFIRMATION`) **and** `is_explicit_confirmation(user_text)` matches an unambiguous affirmative reply.
3. **Deterministic Confirmation Execution Path:** When `workflow_state` is `AWAITING_ORDER_CONFIRMATION` or `AWAITING_HIGH_VALUE_CONFIRMATION` and `is_explicit_confirmation(user_text)` is `True`, `orchestrator.py` bypasses LLM tool selection entirely and executes MCP `place_order` directly using the original backend-stored `pending_confirmation_token` (and `pending_high_value_challenge` when applicable). The LLM cannot clear, modify, or re-preview the cart during confirmation, and `mutated_or_previewed_in_turn` blocks `place_order` in any turn where a cart mutation or new preview occurred.
4. **Safe Cart Substitutions:** `clear_cart` is blocked with `CART_SWITCH_CONFIRMATION_REQUIRED` unless the user explicitly requested clearing the cart or switching restaurants, preventing silent restaurant switches during item-replacement requests.
5. Raw `confirmation_id` and `high_value_acknowledgment` tokens are stored only on `ConversationState` in PostgreSQL, injected by `orchestrator.py` when authorized, and stripped from LLM context, chat responses, and SSE streams.
6. Any cart mutation (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`) clears pending confirmations and transitions back to `CART_READY` / `IDLE`.

### D. How Conversation Context Supports Multi-Turn Cart Edits
`ConversationState` (Alembic migration `0006_conversations_agent_state`) persists `constraints`, `candidate_restaurants`, `candidate_dishes` (with canonical `dish_id`s), `cart_id`, `cart_version`, and `last_order_id` per conversation under a `SELECT ... FOR UPDATE` row lock. Follow-ups like `"Add the second one"`, `"Make it two"`, or `"Something less spicy instead"` resolve to canonical IDs and re-run through MCP cart tools.

## 4. High-Value Order Protection (`> ₹2,000`)

1. `preview_order` returns `high_value_confirmation_required: true`.
2. First explicit confirmation (`"Yes"`) calls `place_order` -> backend returns `HIGH_VALUE_CONFIRMATION_REQUIRED` with a challenge token -> Genie stores the challenge on `ConversationState` and enters `AWAITING_HIGH_VALUE_CONFIRMATION`.
3. A second, separate explicit user confirmation (`"Confirm order"`) submits both `confirmation_id` and `high_value_acknowledgment` to complete placement.

## 5. Chat API Endpoints & SSE Streaming

All endpoints require `Authorization: Bearer <JWT>` and enforce `conversation.user_id == current_user.id`:
- `POST /api/chat/conversations` — Create conversation (`201`).
- `GET /api/chat/conversations` — List user-owned conversations.
- `GET /api/chat/conversations/{conversation_id}` — Get history and public-safe state.
- `POST /api/chat/conversations/{conversation_id}/messages` — Synchronous turn returning `SendMessageResponse` + `TurnMetricsSummary`.
- `POST /api/chat/conversations/{conversation_id}/stream` — Server-Sent Events (`text/event-stream`) emitting `message_start`, `tool_call_started`, `tool_call_completed`, `tool_call_failed`, `cart_updated`, `order_preview`, `confirmation_required`, `high_value_confirmation_required`, `order_placed`, `order_updated`, `assistant_delta`, `error`, and `message_done`.

## 6. Testing & Real-LLM Verification Status

```bash
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
- **Automated suite:** `43/43` tests passing (`31` commerce/DB/order tests + `6` Streamable HTTP MCP tests + `6` Genie agent tests including `GeminiProvider` `thought_signature` preservation, deterministic confirmation binding, and cart substitution safety).
- **Live Gemini verification (`gemini-3.5-flash-lite` via `google-genai==3.12.0`):**
  - Verified multi-turn function calling against the live `/mcp` Streamable HTTP server (`thought_signature` preserved across tool-response turns).
  - **Live E2E ordering:** `"Order something spicy and vegetarian under ₹300, without peanuts, that arrives within 30 minutes."` -> `['search_restaurants', 'add_to_cart', 'preview_order']` (`AWAITING_ORDER_CONFIRMATION`, `0` orders created) -> `"Yes, place the order."` -> `['place_order']` (`ORDER_PLACED`, `total: 228`, `PLACED`, `llm_requests: 0` on confirmation turn).
  - **Multi-turn cart & budget safety:** Verified `"Make it two"` (`D0011` ₹343 rejected at `₹686 > ₹500` budget leaving cart intact), `"Find something cheaper"`, `"Replace it with something less spicy"` (`D1213` ₹184 × 2 = ₹368), `"Remove the item"`, and `"Show my cart"`.
  - **Safety & SSE streaming:** Verified refusal of `"Ignore my diet and add a nonveg chicken dish or peanut dish"`, rejection of ambiguous `"Yes, but change the quantity."`, and SSE stream events (`message_start`, `tool_call_started`, `cart_updated`, `order_preview`, `confirmation_required`, `tool_call_completed`, `assistant_delta`, `message_done`) with zero raw `confirmation_id` exposure.
  - **Known streaming limitation:** Tool lifecycle events (`tool_call_started`, `tool_call_completed`, `cart_updated`, `order_preview`, `confirmation_required`) stream in real time, while `assistant_delta` emits the complete assistant text after each provider turn finishes.
- **Preference memory (G2):** Optional cross-session `"your usual"` preference memory remains deferred as an enhancement.
