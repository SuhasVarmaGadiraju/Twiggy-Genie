import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.cart import CartRestaurantSummary


class OrderPreviewItem(BaseModel):
    item_id: uuid.UUID
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    subtotal: int


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart_id: uuid.UUID
    cart_version: int
    restaurant: CartRestaurantSummary
    items: list[OrderPreviewItem]
    total_amount: int
    estimated_eta_minutes: int
    eta_is_estimated: bool
    confirmation_required: bool = True
    high_value_confirmation_required: bool
    warnings: list[str] = []


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    high_value_acknowledgment: str | None = None


class AcknowledgeHighValueRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    high_value_acknowledgment: str = Field(min_length=1)


class AcknowledgeHighValueResponse(BaseModel):
    acknowledged: bool
    acknowledged_at: datetime
    expires_at: datetime


class OrderItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    subtotal: int


class OrderStatusEvent(BaseModel):
    status: str
    recorded_at: datetime


class OrderResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    status: str
    total_amount: int
    estimated_eta_minutes: int
    eta_is_estimated: bool
    delivery_address: str | None
    delivery_city: str
    placed_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None
    cancellation_reason: str | None
    cancellable: bool
    is_simulated: bool = True
    items: list[OrderItemResponse]
    status_history: list[OrderStatusEvent]


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    limit: int
    offset: int


class OrderTrackResponse(BaseModel):
    order: OrderResponse
    is_simulated: bool = True
    simulation_note: str = (
        "Order status progression is simulated for demonstration; "
        "estimated_eta_minutes reflects real-world prep + travel estimate."
    )


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class CancelOrderResponse(BaseModel):
    order: OrderResponse
    cancelled: bool = True
