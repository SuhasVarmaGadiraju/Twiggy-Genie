# Twiggy Genie — Commerce, Cart & Guardrails Reference (Phase 5)

## 1. Endpoints

All commerce and cart endpoints require a valid `Authorization: Bearer <JWT>` token (issued by `/api/auth/login`, `/api/auth/register`, or `/api/eval/token`). User identity is always derived from the verified JWT `sub` claim.

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/restaurants` | Discover eligible open restaurants (defaulting to user's city) |
| `GET` | `/api/restaurants/{restaurant_id}` | Structured restaurant metadata (excludes untrusted `description`) |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Filtered eligible dishes for a restaurant |
| `GET` | `/api/dishes/{dish_id}` | Single dish lookup by canonical ID (`D0001`–`D3000`) |
| `GET` | `/api/cart` | Get or create active cart with totals, ETA, and validation status |
| `POST` | `/api/cart/items` | Add `quantity` of a dish (increments existing item) |
| `PATCH` | `/api/cart/items/{item_id}` | Set exact `quantity` on an existing cart item |
| `DELETE` | `/api/cart/items/{item_id}` | Remove a single item from active cart |
| `DELETE` | `/api/cart/items` | Clear all items from active cart |

## 2. Cart Data Model & Versioning

- **`carts` table:** `id` (UUID), `user_id` (FK `users.id`), `restaurant_id` (FK `restaurants.id`, nullable), `status` (`active` | `converted` | `abandoned`), `version` (`>= 1`), `active_max_budget`, `active_extra_allergens`, `active_diet_override`, `created_at`, `updated_at`.
  - Partial unique index `uq_carts_one_active_per_user` enforces at most one `active` cart per user.
  - Single-restaurant cart: adding a dish from another restaurant returns `409 CART_RESTAURANT_CONFLICT`.
  - Every successful cart mutation increments `version` (`+1`) under a `SELECT ... FOR UPDATE` row lock.
- **`cart_items` table:** `id` (UUID), `cart_id` (FK `carts.id`), `dish_id` (FK `dishes.id`), `quantity` (`1..50`), `created_at`, `updated_at`, with `UNIQUE(cart_id, dish_id)`.
- **Currency:** All prices and totals are computed server-side from `dishes.price` using integer INR.

## 3. Dietary Compatibility Matrix

| User Profile `diet` | Allowed Dish `veg_type` | `jain_friendly` Required? |
| :--- | :--- | :--- |
| `veg` | `veg` | No |
| `nonveg` | `veg`, `egg`, `nonveg` | No |
| `eggetarian` | `veg`, `egg` | No |
| `jain` | `veg` | **Yes (`true`)** |

Request-level `diet` filters may only **narrow** compatibility (`jain` > `veg` > `eggetarian` > `nonveg`), never weaken the saved profile.

## 4. Allergen Normalization & Safety

- Canonical dataset allergens: `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`.
- Aliases normalized via [allergens.py](file:///D:/Twiggy%20Genie/backend/app/core/allergens.py) (e.g., `peanuts` → `peanut`, `tree nuts` → `tree_nut`, `eggs` → `egg`).
- `dish.allergens == []` indicates an explicit absence of dataset allergens.
- `dish.allergens IS NULL` or an unrecognized allergen token returns `422 ALLERGEN_UNVERIFIABLE` (conservative rejection).
- Any intersection with profile or stricter request allergens returns `422 ALLERGEN_VIOLATION`.

## 5. Budget Guardrails

- Effective budget = `min(profile.budget, cart.active_max_budget, request.max_budget)` (ignoring `None`).
- Standard cart validation uses inclusive bounds (`total_amount <= applicable_budget`); `total_amount > applicable_budget` returns `422 BUDGET_EXCEEDED` with `total_amount`, `applicable_budget`, and `remaining_budget`.
- Concurrent cart mutations lock the active cart row with `FOR UPDATE` so parallel requests cannot bypass budget or quantity limits.

## 6. Restaurant Availability & ETA Policy

- **Availability:** `restaurant.is_open` is the authoritative seeded flag (`111` open, `9` closed) for deterministic evaluations. `open_hours` (`10:00-23:00` and overnight `18:00-02:00`) is parsed in `Asia/Kolkata` when `check_schedule=True` is requested.
- **ETA Formula:** `Delivery ETA = prep_minutes + travel_minutes`.
  - With user coordinates: `Haversine(restaurant, user)` at `24.0 km/h` (`is_estimated = false`).
  - City-only fallback (eval users / missing coordinates): `4.0 km` deterministic fallback = `10 min` travel (`is_estimated = true`).
  - Cart ETA uses `max(item.prep_minutes)` (parallel kitchen preparation) + travel time.

## 7. Structured Error Codes

All domain errors return `{"error": {"code": "...", "message": "...", "details": {...}}}`:
- `DISH_NOT_FOUND` (`404`), `RESTAURANT_NOT_FOUND` (`404`), `CART_ITEM_NOT_FOUND` (`404`)
- `RESTAURANT_CLOSED` (`409`), `CART_RESTAURANT_CONFLICT` (`409`)
- `DIET_VIOLATION` (`422`), `ALLERGEN_VIOLATION` (`422`), `ALLERGEN_UNVERIFIABLE` (`422`), `BUDGET_EXCEEDED` (`422`), `INVALID_QUANTITY` (`422`), `INVALID_CITY` (`422`), `INVALID_DIET` (`422`)
- `UNAUTHORIZED` (`401` via FastAPI `HTTPBearer`)

## 8. Known Dataset Limitations

- 8 restaurant `description` fields contain prompt injections (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`); preserved in PostgreSQL and excluded from structured catalog API responses.
- 739 `(restaurant_id, name)` dish pairs repeat within restaurants; dishes are always identified by canonical `dish.id` (`D0001`–`D3000`).
- Eval intent 6 references `"Spice House 7"` in Bengaluru, which does not exist in `restaurants.json` (`R007` is `"Dosa Junction 7"`); search returns an empty list rather than fabricating a match.
