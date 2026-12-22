import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.models import Cart, CartItem, Dish, Restaurant, UserProfile
from app.schemas.cart import (
    CartItemResponse,
    CartResponse,
    CartRestaurantSummary,
    CartValidationIssue,
)
from app.services.availability import require_restaurant_open
from app.services.eta import calculate_cart_eta
from app.services.guardrails import (
    resolve_effective_allergens,
    resolve_effective_budget,
    resolve_effective_diet,
    validate_budget,
    validate_dish_allergens,
    validate_dish_diet,
)


def _validate_quantity(quantity: int) -> None:
    max_qty = get_settings().max_cart_item_quantity
    if quantity <= 0 or quantity > max_qty:
        raise CommerceError(
            code="INVALID_QUANTITY",
            message=f"Quantity must be between 1 and {max_qty}.",
            status_code=422,
            details={"quantity": quantity, "min": 1, "max": max_qty},
        )


def get_or_create_active_cart(
    db: Session,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Cart:
    """Return the user's single active cart, creating one if none exists."""
    stmt = select(Cart).where(Cart.user_id == user_id, Cart.status == "active")
    if for_update:
        stmt = stmt.with_for_update()

    cart = db.scalar(stmt)
    if cart is not None:
        return cart

    cart = Cart(user_id=user_id, status="active", version=1, active_extra_allergens=[])
    db.add(cart)
    try:
        db.flush()
        return cart
    except IntegrityError:
        db.rollback()
        existing = db.scalar(stmt)
        if existing is None:
            raise
        return existing


def _build_cart_response(
    db: Session,
    cart: Cart,
    profile: UserProfile,
) -> CartResponse:
    items_rows = db.scalars(
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.created_at.asc())
    ).all()

    applicable_budget = resolve_effective_budget(
        profile.budget, cart.active_max_budget
    )

    if not items_rows:
        return CartResponse(
            id=cart.id,
            version=cart.version,
            status=cart.status,
            restaurant=None,
            items=[],
            total_amount=0,
            applicable_budget=applicable_budget,
            remaining_budget=applicable_budget,
            estimated_eta_minutes=None,
            eta_is_estimated=True,
            is_valid=True,
            validation_errors=[],
        )

    dish_ids = [row.dish_id for row in items_rows]
    dishes = db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
    dish_map = {d.id: d for d in dishes}

    rest: Restaurant | None = (
        db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    )

    item_responses: list[CartItemResponse] = []
    total_amount = 0
    prep_minutes_list: list[int] = []
    issues: list[CartValidationIssue] = []

    if rest is None:
        issues.append(
            CartValidationIssue(
                code="RESTAURANT_NOT_FOUND",
                message="Cart restaurant is no longer available.",
            )
        )
    else:
        try:
            require_restaurant_open(rest)
        except CommerceError as exc:
            issues.append(CartValidationIssue(code=exc.code, message=exc.message))

    effective_diet = resolve_effective_diet(profile.diet, cart.active_diet_override)
    effective_allergens = resolve_effective_allergens(
        profile.allergens, cart.active_extra_allergens
    )

    for row in items_rows:
        dish = dish_map.get(row.dish_id)
        if dish is None:
            issues.append(
                CartValidationIssue(
                    code="DISH_NOT_FOUND",
                    message=f"Dish '{row.dish_id}' is no longer available.",
                )
            )
            continue

        subtotal = dish.price * row.quantity
        total_amount += subtotal
        prep_minutes_list.append(dish.prep_minutes)

        try:
            validate_dish_diet(dish, effective_diet)
        except CommerceError as exc:
            issues.append(CartValidationIssue(code=exc.code, message=exc.message))

        try:
            validate_dish_allergens(dish, effective_allergens)
        except CommerceError as exc:
            issues.append(CartValidationIssue(code=exc.code, message=exc.message))

        item_responses.append(
            CartItemResponse(
                id=row.id,
                dish_id=dish.id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens,
                quantity=row.quantity,
                unit_price=dish.price,
                subtotal=subtotal,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
            )
        )

    try:
        validate_budget(total_amount, applicable_budget)
    except CommerceError as exc:
        issues.append(CartValidationIssue(code=exc.code, message=exc.message))

    remaining_budget = (
        applicable_budget - total_amount if applicable_budget is not None else None
    )

    eta_minutes: int | None = None
    eta_is_estimated = True
    if rest is not None and prep_minutes_list:
        eta_res = calculate_cart_eta(prep_minutes_list, rest.lat, rest.lng)
        eta_minutes = eta_res.eta_minutes
        eta_is_estimated = eta_res.is_estimated

    rest_summary = (
        CartRestaurantSummary(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            open_hours=rest.open_hours,
            is_open=rest.is_open,
        )
        if rest is not None
        else None
    )

    return CartResponse(
        id=cart.id,
        version=cart.version,
        status=cart.status,
        restaurant=rest_summary,
        items=item_responses,
        total_amount=total_amount,
        applicable_budget=applicable_budget,
        remaining_budget=remaining_budget,
        estimated_eta_minutes=eta_minutes,
        eta_is_estimated=eta_is_estimated,
        is_valid=len(issues) == 0,
        validation_errors=issues,
    )


def view_cart(
    db: Session,
    user_id: uuid.UUID,
    profile: UserProfile,
) -> CartResponse:
    """Get or create the user's active cart and return its validated state."""
    cart = get_or_create_active_cart(db, user_id, for_update=False)
    db.commit()
    return _build_cart_response(db, cart, profile)


def add_cart_item(
    db: Session,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    dish_id: str,
    quantity: int,
    max_budget: int | None = None,
    extra_allergens: list[str] | None = None,
    diet: str | None = None,
) -> CartResponse:
    """Add quantity of a dish to the active cart with row-level locking and guardrails."""
    _validate_quantity(quantity)

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' not found.",
            status_code=404,
            details={"dish_id": dish_id},
        )

    rest = db.get(Restaurant, dish.restaurant_id)
    if rest is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{dish.restaurant_id}' not found.",
            status_code=404,
        )

    require_restaurant_open(rest)

    cart = get_or_create_active_cart(db, user_id, for_update=True)

    effective_diet = resolve_effective_diet(
        resolve_effective_diet(profile.diet, cart.active_diet_override), diet
    )
    effective_allergens = resolve_effective_allergens(
        resolve_effective_allergens(profile.allergens, cart.active_extra_allergens),
        extra_allergens,
    )

    validate_dish_diet(dish, effective_diet)
    validate_dish_allergens(dish, effective_allergens)

    existing_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).with_for_update()
    ).all()

    if existing_items and cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        raise CommerceError(
            code="CART_RESTAURANT_CONFLICT",
            message=(
                f"Cart already contains items from restaurant '{cart.restaurant_id}'. "
                "Clear your cart before ordering from a different restaurant."
            ),
            status_code=409,
            details={
                "current_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": dish.restaurant_id,
            },
        )

    existing_item = next((i for i in existing_items if i.dish_id == dish.id), None)
    new_qty = (existing_item.quantity if existing_item else 0) + quantity
    _validate_quantity(new_qty)

    # Calculate projected total using authoritative DB dish prices.
    other_dish_ids = [i.dish_id for i in existing_items if i.dish_id != dish.id]
    other_total = 0
    if other_dish_ids:
        other_dishes = {
            d.id: d
            for d in db.scalars(select(Dish).where(Dish.id.in_(other_dish_ids))).all()
        }
        for i in existing_items:
            if i.dish_id != dish.id:
                other_total += other_dishes[i.dish_id].price * i.quantity

    projected_total = other_total + (dish.price * new_qty)
    applicable_budget = resolve_effective_budget(
        profile.budget, cart.active_max_budget, max_budget
    )
    validate_budget(projected_total, applicable_budget)

    # Persist stricter session constraints onto the active cart.
    if max_budget is not None:
        cart.active_max_budget = resolve_effective_budget(
            cart.active_max_budget, max_budget
        )
    if extra_allergens:
        cart.active_extra_allergens = resolve_effective_allergens(
            cart.active_extra_allergens, extra_allergens
        )
    if diet is not None:
        cart.active_diet_override = resolve_effective_diet(
            cart.active_diet_override or profile.diet, diet
        )

    cart.restaurant_id = dish.restaurant_id
    if existing_item is not None:
        existing_item.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=new_qty))

    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart, profile)


def set_cart_item_quantity(
    db: Session,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    item_id: uuid.UUID,
    quantity: int,
) -> CartResponse:
    """Set an exact quantity on an existing cart item (e.g. 'make it two')."""
    _validate_quantity(quantity)

    cart = get_or_create_active_cart(db, user_id, for_update=True)
    item = db.scalar(
        select(CartItem)
        .where(CartItem.id == item_id, CartItem.cart_id == cart.id)
        .with_for_update()
    )
    if item is None:
        raise CommerceError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Cart item '{item_id}' not found.",
            status_code=404,
            details={"item_id": str(item_id)},
        )

    dish = db.get(Dish, item.dish_id)
    if dish is None:
        raise CommerceError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{item.dish_id}' not found.",
            status_code=404,
        )

    rest = db.get(Restaurant, dish.restaurant_id)
    if rest is not None:
        require_restaurant_open(rest)

    effective_diet = resolve_effective_diet(profile.diet, cart.active_diet_override)
    effective_allergens = resolve_effective_allergens(
        profile.allergens, cart.active_extra_allergens
    )
    validate_dish_diet(dish, effective_diet)
    validate_dish_allergens(dish, effective_allergens)

    all_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).with_for_update()
    ).all()
    dish_ids = [i.dish_id for i in all_items]
    dishes_map = {
        d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
    }

    projected_total = 0
    for i in all_items:
        qty = quantity if i.id == item.id else i.quantity
        projected_total += dishes_map[i.dish_id].price * qty

    applicable_budget = resolve_effective_budget(
        profile.budget, cart.active_max_budget
    )
    validate_budget(projected_total, applicable_budget)

    item.quantity = quantity
    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart, profile)


def remove_cart_item(
    db: Session,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    item_id: uuid.UUID,
) -> CartResponse:
    """Remove a specific item from the authenticated user's active cart."""
    cart = get_or_create_active_cart(db, user_id, for_update=True)
    item = db.scalar(
        select(CartItem)
        .where(CartItem.id == item_id, CartItem.cart_id == cart.id)
        .with_for_update()
    )
    if item is None:
        raise CommerceError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Cart item '{item_id}' not found.",
            status_code=404,
            details={"item_id": str(item_id)},
        )

    db.delete(item)
    db.flush()

    remaining = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()
    if not remaining:
        cart.restaurant_id = None
        cart.active_max_budget = None
        cart.active_extra_allergens = []
        cart.active_diet_override = None

    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart, profile)


def clear_cart(
    db: Session,
    user_id: uuid.UUID,
    profile: UserProfile,
) -> CartResponse:
    """Remove all items from the authenticated user's active cart."""
    cart = get_or_create_active_cart(db, user_id, for_update=True)
    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()
    for item in items:
        db.delete(item)

    cart.restaurant_id = None
    cart.active_max_budget = None
    cart.active_extra_allergens = []
    cart.active_diet_override = None
    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart, profile)
