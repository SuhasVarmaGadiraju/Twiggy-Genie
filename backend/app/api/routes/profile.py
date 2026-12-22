import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens
from app.core.constants import normalize_city
from app.core.security import get_current_user
from app.db.session import get_db
from app.models import User, UserProfile

router = APIRouter(prefix="/api/profile", tags=["profile"])


class ProfileResponse(BaseModel):
    user_id: uuid.UUID
    diet: str
    allergens: list[str]
    city: str
    address: str | None
    budget: int | None
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    budget: int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def _check_city(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_city(v)

    @field_validator("address")
    @classmethod
    def _check_address(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Address must be at least 3 characters long.")
        return cleaned


def _get_user_profile(db: Session, user_id: uuid.UUID) -> UserProfile:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found.",
        )
    return profile


@router.get("", response_model=ProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Return the authenticated user's profile."""
    profile = _get_user_profile(db, current_user.id)
    return ProfileResponse(
        user_id=profile.user_id,
        diet=profile.diet,
        allergens=profile.allergens,
        city=profile.city,
        address=profile.address,
        budget=profile.budget,
        updated_at=profile.updated_at,
    )


@router.patch("", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Update only the authenticated user's profile."""
    profile = _get_user_profile(db, current_user.id)
    fields = payload.model_fields_set

    if "diet" in fields and payload.diet is not None:
        profile.diet = payload.diet
    if "allergens" in fields:
        profile.allergens = normalize_allergens(payload.allergens)
    if "city" in fields and payload.city is not None:
        profile.city = payload.city
    if "address" in fields:
        if not current_user.is_eval and payload.address is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Address cannot be null for customer profiles.",
            )
        profile.address = payload.address
    if "budget" in fields:
        profile.budget = payload.budget

    db.commit()
    db.refresh(profile)

    return ProfileResponse(
        user_id=profile.user_id,
        diet=profile.diet,
        allergens=profile.allergens,
        city=profile.city,
        address=profile.address,
        budget=profile.budget,
        updated_at=profile.updated_at,
    )
