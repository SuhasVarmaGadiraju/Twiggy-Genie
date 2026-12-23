import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

WorkflowStateType = Literal[
    "IDLE",
    "DISCOVERING",
    "CART_READY",
    "AWAITING_CLARIFICATION",
    "AWAITING_ORDER_CONFIRMATION",
    "AWAITING_HIGH_VALUE_CONFIRMATION",
    "ORDER_PLACED",
]


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str | None
    workflow_state: WorkflowStateType
    created_at: datetime
    updated_at: datetime


class ConversationMessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    tool_metadata: list[dict[str, Any]] | None = None
    metrics: dict[str, Any] | None = None
    created_at: datetime


class ConversationStatePublic(BaseModel):
    """Public-safe view of conversation state (never exposes raw confirmation tokens)."""

    workflow_state: WorkflowStateType
    constraints: dict[str, Any] = {}
    has_pending_confirmation: bool = False
    pending_confirmation_total: int | None = None
    pending_confirmation_expires_at: datetime | None = None
    has_pending_high_value_challenge: bool = False
    clarification_topic: str | None = None
    last_order_id: uuid.UUID | None = None


class ConversationDetailResponse(BaseModel):
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    state: ConversationStatePublic
    messages: list[ConversationMessageResponse]


class SendMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class TurnMetricsSummary(BaseModel):
    llm_requests: int = 0
    mcp_tool_calls: int = 0
    tool_names: list[str] = []
    tool_durations_ms: list[dict[str, Any]] = []
    overall_latency_ms: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider: str = ""
    model: str = ""
    error_categories: list[str] = []
    state_transitions: list[str] = []
    safety_rejection_count: int = 0


class SendMessageResponse(BaseModel):
    conversation_id: uuid.UUID
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    state: ConversationStatePublic
    cart: dict[str, Any] | None = None
    order_preview: dict[str, Any] | None = None
    order: dict[str, Any] | None = None
    metrics: TurnMetricsSummary
