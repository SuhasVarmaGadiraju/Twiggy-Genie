import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.conversation import (
    create_conversation,
    get_owned_conversation,
    list_user_conversations,
    to_conversation_detail,
    to_public_state,
)
from app.agent.orchestrator import run_agent_turn
from app.agent.providers import BaseLLMProvider, LLMProviderError
from app.agent.schemas import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationSummary,
    SendMessageRequest,
    SendMessageResponse,
)
from app.agent.streaming import format_sse_event
from app.api.deps import get_current_profile
from app.core.config import get_settings
from app.core.security import bearer_scheme, get_current_user
from app.db.session import SessionLocal, get_db
from app.models import User, UserProfile

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _parse_conv_uuid(conversation_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(conversation_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from exc


def _resolve_mcp_url(request: Request) -> str:
    override = getattr(request.app.state, "mcp_url_override", None)
    if override:
        return str(override)
    settings = get_settings()
    if settings.app_env == "production":
        return settings.internal_mcp_endpoint
    base = str(request.base_url).rstrip("/")
    return f"{base}/mcp"


def _resolve_provider_override(request: Request) -> BaseLLMProvider | None:
    return getattr(request.app.state, "llm_provider_override", None)


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_chat_conversation(
    payload: ConversationCreateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    """Create a new Genie conversation owned by the authenticated user."""
    title = payload.title if payload else None
    conv = create_conversation(db, current_user.id, title=title)
    pub_state = to_public_state(conv.state)
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        workflow_state=pub_state.workflow_state,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("/conversations", response_model=list[ConversationSummary])
def list_chat_conversations(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    """List conversations belonging to the authenticated user."""
    return list_user_conversations(db, current_user.id, limit=limit, offset=offset)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_chat_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Retrieve a user-owned conversation, its messages, and safe public state."""
    conv = get_owned_conversation(
        db, _parse_conv_uuid(conversation_id), current_user.id
    )
    return to_conversation_detail(conv)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=SendMessageResponse,
)
async def send_chat_message(
    conversation_id: str,
    payload: SendMessageRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> SendMessageResponse:
    """Send a user message and run one MCP-powered Genie turn."""
    conv_uuid = _parse_conv_uuid(conversation_id)
    get_owned_conversation(db, conv_uuid, current_user.id)
    bearer_token = credentials.credentials if credentials else ""

    try:
        return await run_agent_turn(
            db=db,
            user=current_user,
            profile=profile,
            conversation_id=conv_uuid,
            user_text=payload.message,
            bearer_token=bearer_token,
            provider=_resolve_provider_override(request),
            mcp_url=_resolve_mcp_url(request),
        )
    except LLMProviderError as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("/conversations/{conversation_id}/stream")
async def stream_chat_message(
    conversation_id: str,
    payload: SendMessageRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream Genie reasoning trace, tool events, and final reply over SSE."""
    conv_uuid = _parse_conv_uuid(conversation_id)
    get_owned_conversation(db, conv_uuid, current_user.id)
    bearer_token = credentials.credentials if credentials else ""
    provider_override = _resolve_provider_override(request)
    mcp_url = _resolve_mcp_url(request)

    user_id = current_user.id
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def on_event(event_type: str, data: dict[str, Any]) -> None:
        await queue.put(format_sse_event(event_type, data))  # type: ignore[arg-type]

    async def runner() -> None:
        with SessionLocal() as stream_db:
            stream_user = stream_db.get(User, user_id)
            stream_profile = stream_db.scalar(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )
            if stream_user is None or stream_profile is None:
                await queue.put(
                    format_sse_event(
                        "error",
                        {
                            "code": "UNAUTHORIZED",
                            "message": "Authenticated user not found.",
                        },
                    )
                )
                await queue.put(None)
                return
            try:
                await run_agent_turn(
                    db=stream_db,
                    user=stream_user,
                    profile=stream_profile,
                    conversation_id=conv_uuid,
                    user_text=payload.message,
                    bearer_token=bearer_token,
                    provider=provider_override,
                    mcp_url=mcp_url,
                    event_callback=on_event,
                )
            except LLMProviderError as exc:
                stream_db.rollback()
                await queue.put(
                    format_sse_event(
                        "error",
                        {"code": exc.code, "message": exc.message},
                    )
                )
            except Exception:
                stream_db.rollback()
                await queue.put(
                    format_sse_event(
                        "error",
                        {
                            "code": "AGENT_ERROR",
                            "message": "Failed to complete Genie turn.",
                        },
                    )
                )
            finally:
                await queue.put(None)

    task = asyncio.create_task(runner())

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
