import uuid
from typing import Literal

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1)
    max_budget: int | None = Field(default=None, gt=0)
    extra_allergens: list[str] | None = None
    diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None


class UpdateCartItemRequest(BaseModel):
    quantity: int


class CartItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str] | None
    quantity: int
    unit_price: int
    subtotal: int
    prep_minutes: int
    rating: float


class CartRestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    open_hours: str
    is_open: bool


class CartValidationIssue(BaseModel):
    code: str
    message: str


class CartResponse(BaseModel):
    id: uuid.UUID
    version: int
    status: str
    restaurant: CartRestaurantSummary | None
    items: list[CartItemResponse]
    total_amount: int
    applicable_budget: int | None
    remaining_budget: int | None
    estimated_eta_minutes: int | None
    eta_is_estimated: bool
    is_valid: bool
    validation_errors: list[CartValidationIssue]
