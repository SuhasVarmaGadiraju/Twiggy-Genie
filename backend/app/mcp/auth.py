import uuid

from fastapi import HTTPException
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import CommerceError
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models import User, UserProfile


class TwiggyTokenVerifier(TokenVerifier):
    """Verify Bearer JWT tokens issued by /api/auth/* or /api/eval/token."""

    async def verify_token(self, token: str) -> AccessToken | None:
        """Validate JWT signature, expiration, and persisted User existence."""
        if not token:
            return None
        try:
            payload = decode_access_token(token)
        except HTTPException:
            return None

        sub = payload.get("sub")
        if not sub or not isinstance(sub, str):
            return None

        try:
            user_uuid = uuid.UUID(sub)
        except ValueError:
            return None

        with SessionLocal() as db:
            user = db.get(User, user_uuid)
            if user is None:
                return None

        exp_claim = payload.get("exp")
        expires_at = int(exp_claim) if isinstance(exp_claim, (int, float)) else None

        return AccessToken(
            token=token,
            client_id=str(user_uuid),
            scopes=["mcp"],
            expires_at=expires_at,
            subject=str(user_uuid),
        )


def resolve_authenticated_user_and_profile(db: Session) -> tuple[User, UserProfile]:
    """Resolve the current request's authenticated User and UserProfile from context."""
    access_token = get_access_token()
    if access_token is None or not access_token.subject:
        raise CommerceError(
            code="UNAUTHORIZED",
            message="Missing or invalid authentication context.",
            status_code=401,
        )

    try:
        user_uuid = uuid.UUID(access_token.subject)
    except ValueError as exc:
        raise CommerceError(
            code="UNAUTHORIZED",
            message="Invalid authenticated subject.",
            status_code=401,
        ) from exc

    user = db.get(User, user_uuid)
    if user is None:
        raise CommerceError(
            code="UNAUTHORIZED",
            message="Authenticated user not found.",
            status_code=401,
        )

    profile = db.scalar(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )
    if profile is None:
        raise CommerceError(
            code="PROFILE_NOT_FOUND",
            message="User profile not found.",
            status_code=404,
        )

    return user, profile
