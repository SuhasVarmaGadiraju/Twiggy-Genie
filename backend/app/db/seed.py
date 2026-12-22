import json
import sys
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.models import Dish, Restaurant


def verify_postgres_connection() -> None:
    """Verify PostgreSQL connectivity before running seed operations."""
    if not engine.url.drivername.startswith("postgresql"):
        raise RuntimeError(
            f"Unsupported database driver '{engine.url.drivername}'. PostgreSQL is required."
        )
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def resolve_dataset_dir() -> Path:
    """Resolve the dataset directory from settings relative to backend or repo root."""
    settings = get_settings()
    configured = Path(settings.dataset_dir)
    if configured.exists():
        return configured
    repo_relative = Path(__file__).resolve().parents[3] / configured
    if repo_relative.exists():
        return repo_relative
    raise FileNotFoundError(f"Dataset directory not found: {settings.dataset_dir}")


def seed_database() -> tuple[int, int]:
    """Idempotently upsert all 120 restaurants and 3,000 dishes into PostgreSQL."""
    verify_postgres_connection()
    dataset_dir = resolve_dataset_dir()

    with (dataset_dir / "restaurants.json").open(encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with (dataset_dir / "dishes.json").open(encoding="utf-8") as f:
        dishes_data = json.load(f)

    with SessionLocal() as session:
        if restaurants_data:
            r_stmt = insert(Restaurant).values(restaurants_data)
            r_stmt = r_stmt.on_conflict_do_update(
                index_elements=[Restaurant.id],
                set_={
                    "name": r_stmt.excluded.name,
                    "city": r_stmt.excluded.city,
                    "cuisine": r_stmt.excluded.cuisine,
                    "description": r_stmt.excluded.description,
                    "lat": r_stmt.excluded.lat,
                    "lng": r_stmt.excluded.lng,
                    "rating": r_stmt.excluded.rating,
                    "open_hours": r_stmt.excluded.open_hours,
                    "is_open": r_stmt.excluded.is_open,
                    "price_band": r_stmt.excluded.price_band,
                },
            )
            session.execute(r_stmt)

        if dishes_data:
            d_stmt = insert(Dish).values(dishes_data)
            d_stmt = d_stmt.on_conflict_do_update(
                index_elements=[Dish.id],
                set_={
                    "restaurant_id": d_stmt.excluded.restaurant_id,
                    "name": d_stmt.excluded.name,
                    "veg_type": d_stmt.excluded.veg_type,
                    "jain_friendly": d_stmt.excluded.jain_friendly,
                    "spice_level": d_stmt.excluded.spice_level,
                    "allergens": d_stmt.excluded.allergens,
                    "price": d_stmt.excluded.price,
                    "prep_minutes": d_stmt.excluded.prep_minutes,
                    "rating": d_stmt.excluded.rating,
                },
            )
            session.execute(d_stmt)

        session.commit()

        r_count = session.scalar(select(func.count()).select_from(Restaurant)) or 0
        d_count = session.scalar(select(func.count()).select_from(Dish)) or 0
        return r_count, d_count


def main() -> int:
    try:
        r_count, d_count = seed_database()
    except Exception as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        return 1

    print(f"Seed complete: {r_count} restaurants, {d_count} dishes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
