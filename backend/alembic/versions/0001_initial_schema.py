"""initial schema for restaurants and dishes

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-22 18:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("cuisine", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lng", sa.Float(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.Column("open_hours", sa.String(length=32), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name="ck_restaurants_rating"),
        sa.CheckConstraint(
            "price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_restaurants_city_open", "restaurants", ["city", "is_open"], unique=False
    )
    op.create_index(
        "idx_restaurants_cuisine", "restaurants", ["cuisine"], unique=False
    )

    op.create_table(
        "dishes",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("veg_type", sa.String(length=16), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column(
            "allergens", postgresql.ARRAY(sa.String(length=64)), nullable=True
        ),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"
        ),
        sa.CheckConstraint(
            "spice_level BETWEEN 0 AND 5", name="ck_dishes_spice_level"
        ),
        sa.CheckConstraint("price > 0", name="ck_dishes_price"),
        sa.CheckConstraint("prep_minutes > 0", name="ck_dishes_prep_minutes"),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name="ck_dishes_rating"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_dishes_diet", "dishes", ["veg_type", "jain_friendly"], unique=False)
    op.create_index("idx_dishes_price", "dishes", ["price"], unique=False)
    op.create_index("idx_dishes_restaurant", "dishes", ["restaurant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("idx_dishes_restaurant", table_name="dishes")
    op.drop_index("idx_dishes_price", table_name="dishes")
    op.drop_index("idx_dishes_diet", table_name="dishes")
    op.drop_table("dishes")
    op.drop_index("idx_restaurants_cuisine", table_name="restaurants")
    op.drop_index("idx_restaurants_city_open", table_name="restaurants")
    op.drop_table("restaurants")
