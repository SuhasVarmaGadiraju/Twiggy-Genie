import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.core.exceptions import CommerceError
from app.db.session import get_db
from app.models import UserProfile
from app.schemas.cart import (
    AddCartItemRequest,
    CartResponse,
    UpdateCartItemRequest,
)
from app.services import cart as cart_service

router = APIRouter(prefix="/api/cart", tags=["cart"])


def _parse_item_uuid(item_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(item_id)
    except ValueError as exc:
        raise CommerceError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Invalid cart item ID '{item_id}'.",
            status_code=404,
            details={"item_id": item_id},
        ) from exc


@router.get("", response_model=CartResponse)
def get_cart(
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Return the authenticated user's active cart."""
    return cart_service.view_cart(db, profile.user_id, profile)


@router.post("/items", response_model=CartResponse)
def add_item(
    payload: AddCartItemRequest,
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Add a dish quantity to the authenticated user's active cart."""
    return cart_service.add_cart_item(
        db,
        profile.user_id,
        profile,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        max_budget=payload.max_budget,
        extra_allergens=payload.extra_allergens,
        diet=payload.diet,
    )


@router.patch("/items/{item_id}", response_model=CartResponse)
def update_item_quantity(
    item_id: str,
    payload: UpdateCartItemRequest,
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Set the exact quantity of an item in the authenticated user's active cart."""
    return cart_service.set_cart_item_quantity(
        db,
        profile.user_id,
        profile,
        item_id=_parse_item_uuid(item_id),
        quantity=payload.quantity,
    )


@router.delete("/items/{item_id}", response_model=CartResponse)
def delete_item(
    item_id: str,
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Remove a specific item from the authenticated user's active cart."""
    return cart_service.remove_cart_item(
        db,
        profile.user_id,
        profile,
        item_id=_parse_item_uuid(item_id),
    )


@router.delete("/items", response_model=CartResponse)
def clear_cart_items(
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Clear all items from the authenticated user's active cart."""
    return cart_service.clear_cart(db, profile.user_id, profile)
