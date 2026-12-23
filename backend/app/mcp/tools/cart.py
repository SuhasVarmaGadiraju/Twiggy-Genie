from typing import Annotated, Literal

from mcp.server import MCPServer
from pydantic import Field

from app.core.exceptions import CommerceError
from app.db.session import SessionLocal
from app.mcp.auth import resolve_authenticated_user_and_profile
from app.mcp.errors import (
    commerce_error_result,
    parse_uuid_arg,
    unexpected_error_result,
)
from app.schemas.cart import CartResponse
from app.services import cart as cart_service


def register_cart_tools(mcp: MCPServer) -> None:
    """Register mandatory and optional cart-editing MCP tools."""

    @mcp.tool(
        name="add_to_cart",
        description=(
            "Add a dish quantity to the authenticated user's active cart. "
            "Enforces dietary, Jain, eggetarian, allergen, budget, single-restaurant, "
            "and restaurant availability guardrails server-side."
        ),
        structured_output=True,
    )
    def add_to_cart(
        dish_id: Annotated[str, Field(min_length=1, max_length=16)],
        quantity: int = 1,
        max_budget: Annotated[int | None, Field(gt=0)] = None,
        extra_allergens: list[str] | None = None,
        diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None,
    ) -> CartResponse:
        try:
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return cart_service.add_cart_item(
                    db,
                    user.id,
                    profile,
                    dish_id=dish_id,
                    quantity=quantity,
                    max_budget=max_budget,
                    extra_allergens=extra_allergens,
                    diet=diet,
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to add item to cart.")  # type: ignore[return-value]

    @mcp.tool(
        name="view_cart",
        description=(
            "Retrieve the authenticated user's active cart with items, quantities, "
            "authoritative prices, totals, applicable budget, remaining budget, "
            "delivery ETA, and validation status."
        ),
        structured_output=True,
    )
    def view_cart() -> CartResponse:
        try:
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return cart_service.view_cart(db, user.id, profile)
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to retrieve cart.")  # type: ignore[return-value]

    # --- Optional multi-turn cart-editing tools ---

    @mcp.tool(
        name="update_cart_item",
        description=(
            "Set the exact quantity for an existing cart item (item_id) in the "
            "authenticated user's active cart. Increments cart version and "
            "enforces all budget and quantity guardrails."
        ),
        structured_output=True,
    )
    def update_cart_item(
        item_id: Annotated[str, Field(min_length=1)],
        quantity: int,
    ) -> CartResponse:
        try:
            item_uuid = parse_uuid_arg(
                item_id,
                code="CART_ITEM_NOT_FOUND",
                message=f"Invalid cart item ID '{item_id}'.",
                details={"item_id": item_id},
            )
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return cart_service.set_cart_item_quantity(
                    db,
                    user.id,
                    profile,
                    item_id=item_uuid,
                    quantity=quantity,
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to update cart item.")  # type: ignore[return-value]

    @mcp.tool(
        name="remove_from_cart",
        description=(
            "Remove a specific cart item (item_id) from the authenticated user's "
            "active cart and increment the cart version."
        ),
        structured_output=True,
    )
    def remove_from_cart(
        item_id: Annotated[str, Field(min_length=1)],
    ) -> CartResponse:
        try:
            item_uuid = parse_uuid_arg(
                item_id,
                code="CART_ITEM_NOT_FOUND",
                message=f"Invalid cart item ID '{item_id}'.",
                details={"item_id": item_id},
            )
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return cart_service.remove_cart_item(
                    db,
                    user.id,
                    profile,
                    item_id=item_uuid,
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to remove cart item.")  # type: ignore[return-value]

    @mcp.tool(
        name="clear_cart",
        description=(
            "Remove all items from the authenticated user's active cart "
            "and increment the cart version."
        ),
        structured_output=True,
    )
    def clear_cart() -> CartResponse:
        try:
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return cart_service.clear_cart(db, user.id, profile)
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to clear cart.")  # type: ignore[return-value]
