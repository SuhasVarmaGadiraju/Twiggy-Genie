"""add password_hash, profile address, and correct diet/city constraints

Revision ID: 0003_auth_profiles_and_diet_enum
Revises: 0002_users_and_profiles
Create Date: 2026-12-22 19:26:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_auth_profiles_and_diet_enum"
down_revision: Union[str, Sequence[str], None] = "0002_users_and_profiles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("password_hash", sa.String(length=255), nullable=True)
    )
    op.add_column(
        "user_profiles", sa.Column("address", sa.String(length=500), nullable=True)
    )

    # Migrate any legacy 'egg' profile diet rows to 'eggetarian' before tightening constraint.
    op.execute("UPDATE user_profiles SET diet = 'eggetarian' WHERE diet = 'egg'")

    op.drop_constraint("ck_user_profiles_diet", "user_profiles", type_="check")
    op.create_check_constraint(
        "ck_user_profiles_diet",
        "user_profiles",
        "diet IN ('veg', 'nonveg', 'jain', 'eggetarian')",
    )
    op.create_check_constraint(
        "ck_user_profiles_city",
        "user_profiles",
        "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_user_profiles_city", "user_profiles", type_="check")
    op.execute("UPDATE user_profiles SET diet = 'egg' WHERE diet = 'eggetarian'")
    op.drop_constraint("ck_user_profiles_diet", "user_profiles", type_="check")
    op.create_check_constraint(
        "ck_user_profiles_diet",
        "user_profiles",
        "diet IN ('veg', 'egg', 'nonveg', 'jain')",
    )
    op.drop_column("user_profiles", "address")
    op.drop_column("users", "password_hash")
