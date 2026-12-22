"""add carts and cart_items tables

Revision ID: 0004_carts_and_cart_items
Revises: 0003_auth_profiles_and_diet_enum
Create Date: 2026-12-22 19:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_carts_and_cart_items"
down_revision: Union[str, Sequence[str], None] = "0003_auth_profiles_and_diet_enum"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "carts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active_max_budget", sa.Integer(), nullable=True),
        sa.Column(
            "active_extra_allergens",
            postgresql.ARRAY(sa.String(length=64)),
            nullable=False,
        ),
        sa.Column("active_diet_override", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'converted', 'abandoned')", name="ck_carts_status"
        ),
        sa.CheckConstraint("version >= 1", name="ck_carts_version"),
        sa.CheckConstraint(
            "active_max_budget IS NULL OR active_max_budget > 0",
            name="ck_carts_active_max_budget",
        ),
        sa.CheckConstraint(
            "active_diet_override IS NULL OR active_diet_override IN ('veg', 'nonveg', 'jain', 'eggetarian')",
            name="ck_carts_active_diet_override",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_carts_user_status", "carts", ["user_id", "status"], unique=False
    )
    op.create_index(
        "uq_carts_one_active_per_user",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "cart_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cart_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name="ck_cart_items_quantity"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
    )
    op.create_index("idx_cart_items_cart", "cart_items", ["cart_id"], unique=False)
    op.create_index("idx_cart_items_dish", "cart_items", ["dish_id"], unique=False)


def downgrade() -> None:
    op.drop_index("idx_cart_items_dish", table_name="cart_items")
    op.drop_index("idx_cart_items_cart", table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_index("uq_carts_one_active_per_user", table_name="carts")
    op.drop_index("idx_carts_user_status", table_name="carts")
    op.drop_table("carts")
