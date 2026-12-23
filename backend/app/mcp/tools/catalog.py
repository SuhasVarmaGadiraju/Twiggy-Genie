from typing import Annotated, Literal

from mcp.server import MCPServer
from pydantic import Field

from app.core.exceptions import CommerceError
from app.db.session import SessionLocal
from app.mcp.auth import resolve_authenticated_user_and_profile
from app.mcp.errors import commerce_error_result, unexpected_error_result
from app.schemas.catalog import MenuResponse, RestaurantListResponse
from app.services import catalog as catalog_service


def register_catalog_tools(mcp: MCPServer) -> None:
    """Register mandatory catalog discovery MCP tools."""

    @mcp.tool(
        name="search_restaurants",
        description=(
            "Search open restaurants matching the authenticated user's city, "
            "dietary restrictions, allergens, and applicable budget. "
            "Returns structured restaurant summaries and eligible dishes with "
            "canonical IDs, verified prices, and delivery ETAs."
        ),
        structured_output=True,
    )
    def search_restaurants(
        q: str | None = None,
        cuisine: str | None = None,
        city: str | None = None,
        min_rating: Annotated[float | None, Field(ge=0, le=5)] = None,
        max_price: Annotated[int | None, Field(gt=0)] = None,
        max_eta: Annotated[int | None, Field(gt=0)] = None,
        diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None,
        jain_only: bool = False,
        spice_level: Annotated[int | None, Field(ge=0, le=5)] = None,
        max_spice_level: Annotated[int | None, Field(ge=0, le=5)] = None,
        extra_allergens: list[str] | None = None,
        open_only: bool = True,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> RestaurantListResponse:
        try:
            with SessionLocal() as db:
                _, profile = resolve_authenticated_user_and_profile(db)
                budget_candidates = [
                    p for p in (max_price, profile.budget) if p is not None
                ]
                effective_max_price = (
                    min(budget_candidates) if budget_candidates else None
                )
                filters = catalog_service.RestaurantSearchFilters(
                    query=q,
                    cuisine=cuisine,
                    city=city,
                    min_rating=min_rating,
                    max_price=effective_max_price,
                    max_eta=max_eta,
                    diet=diet,
                    jain_only=jain_only,
                    spice_level=spice_level,
                    max_spice_level=max_spice_level,
                    open_only=open_only,
                    extra_allergens=extra_allergens,
                    limit=limit,
                    offset=offset,
                )
                return catalog_service.list_restaurants(db, profile, filters)
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to search restaurants.")  # type: ignore[return-value]

    @mcp.tool(
        name="get_menu",
        description=(
            "Retrieve eligible dishes for a specific restaurant_id while "
            "automatically enforcing the authenticated user's dietary and "
            "allergen guardrails. Preserves duplicate dish names using unique dish IDs."
        ),
        structured_output=True,
    )
    def get_menu(
        restaurant_id: Annotated[str, Field(min_length=1, max_length=16)],
        q: str | None = None,
        diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None,
        jain_only: bool = False,
        spice_level: Annotated[int | None, Field(ge=0, le=5)] = None,
        max_spice_level: Annotated[int | None, Field(ge=0, le=5)] = None,
        max_price: Annotated[int | None, Field(gt=0)] = None,
        min_rating: Annotated[float | None, Field(ge=0, le=5)] = None,
        max_eta: Annotated[int | None, Field(gt=0)] = None,
        extra_allergens: list[str] | None = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> MenuResponse:
        try:
            with SessionLocal() as db:
                _, profile = resolve_authenticated_user_and_profile(db)
                filters = catalog_service.MenuSearchFilters(
                    query=q,
                    diet=diet,
                    jain_only=jain_only,
                    spice_level=spice_level,
                    max_spice_level=max_spice_level,
                    max_price=max_price,
                    min_rating=min_rating,
                    max_eta=max_eta,
                    extra_allergens=extra_allergens,
                    limit=limit,
                    offset=offset,
                )
                return catalog_service.get_restaurant_menu(
                    db, restaurant_id, profile, filters
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to retrieve restaurant menu.")  # type: ignore[return-value]
