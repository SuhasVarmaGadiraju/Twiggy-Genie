import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agent.schemas import (
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationStatePublic,
    ConversationSummary,
)
from app.models import Conversation, ConversationMessage, ConversationState


def to_public_state(state: ConversationState | None) -> ConversationStatePublic:
    """Convert ORM ConversationState into a token-free public summary."""
    if state is None:
        return ConversationStatePublic(workflow_state="IDLE")
    return ConversationStatePublic(
        workflow_state=state.workflow_state,  # type: ignore[arg-type]
        constraints=state.constraints or {},
        has_pending_confirmation=bool(state.pending_confirmation_token),
        pending_confirmation_total=state.pending_confirmation_total,
        pending_confirmation_expires_at=state.pending_confirmation_expires_at,
        has_pending_high_value_challenge=bool(state.pending_high_value_challenge),
        clarification_topic=state.clarification_topic,
        last_order_id=state.last_order_id,
    )


def create_conversation(
    db: Session, user_id: uuid.UUID, title: str | None = None
) -> Conversation:
    """Create a new persisted conversation and initial IDLE state."""
    conv = Conversation(user_id=user_id, title=title)
    db.add(conv)
    db.flush()
    state = ConversationState(
        conversation_id=conv.id,
        workflow_state="IDLE",
        constraints={},
        candidate_restaurants=[],
        candidate_dishes=[],
    )
    db.add(state)
    db.commit()
    db.refresh(conv)
    return conv


def list_user_conversations(
    db: Session, user_id: uuid.UUID, limit: int = 20, offset: int = 0
) -> list[ConversationSummary]:
    """List only conversations owned by user_id, newest updated first."""
    convs = db.scalars(
        select(Conversation)
        .options(selectinload(Conversation.state))
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [
        ConversationSummary(
            id=c.id,
            title=c.title,
            workflow_state=(
                c.state.workflow_state if c.state else "IDLE"  # type: ignore[arg-type]
            ),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


def get_owned_conversation(
    db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID
) -> Conversation:
    """Load a conversation and verify ownership; raise 404 if missing or unowned."""
    conv = db.scalar(
        select(Conversation)
        .options(
            selectinload(Conversation.messages),
            selectinload(Conversation.state),
        )
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    if conv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conv


def to_conversation_detail(conv: Conversation) -> ConversationDetailResponse:
    """Serialize Conversation with messages and public-safe state."""
    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        state=to_public_state(conv.state),
        messages=[
            ConversationMessageResponse(
                id=m.id,
                role=m.role,
                content=m.content,
                tool_metadata=m.tool_metadata,
                metrics=m.metrics,
                created_at=m.created_at,
            )
            for m in conv.messages
        ],
    )
