from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens
from app.core.constants import normalize_city
from app.core.security import create_access_token
from app.db.session import get_db
from app.models import User, UserProfile

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalTokenRequest(BaseModel):
    """Assessment contract payload for POST /api/eval/token."""

    diet: Literal["veg", "nonveg", "jain", "eggetarian"]
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=100)
    budget: int | None = Field(default=None, gt=0)

    @model_validator(mode="before")
    @classmethod
    def _normalize_diet(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("diet"), str):
            data = dict(data)
            data["diet"] = data["diet"].strip().lower()
        return data

    @field_validator("city")
    @classmethod
    def _check_city(cls, v: str) -> str:
        return normalize_city(v)


class EvalTokenResponse(BaseModel):
    """Exact assessment response contract for POST /api/eval/token."""

    token: str


@router.post("/token", response_model=EvalTokenResponse)
def issue_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh evaluation user + profile and return {'token': '<JWT>'}."""
    normalized_allergens = normalize_allergens(payload.allergens)

    user = User(
        name="Eval User",
        email=None,
        password_hash=None,
        is_eval=True,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        diet=payload.diet,
        allergens=normalized_allergens,
        city=payload.city,
        address=None,
        budget=payload.budget,
    )
    db.add(profile)
    db.commit()

    token = create_access_token(user.id, extra_claims={"is_eval": True})
    return EvalTokenResponse(token=token)
