import unittest

from sqlalchemy import func, select, text

from app.db.seed import seed_database
from app.db.session import SessionLocal, engine
from app.models import Dish, Restaurant


class DatabasePhase3Tests(unittest.TestCase):
    """Verify PostgreSQL schema, dataset integrity, and seed idempotency."""

    def test_postgres_connection(self) -> None:
        self.assertTrue(engine.url.drivername.startswith("postgresql"))
        with engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT 1")).scalar(), 1)

    def test_restaurant_and_dish_counts(self) -> None:
        with SessionLocal() as session:
            r_count = session.scalar(select(func.count()).select_from(Restaurant))
            d_count = session.scalar(select(func.count()).select_from(Dish))
            self.assertEqual(r_count, 120)
            self.assertEqual(d_count, 3000)

            per_rest = session.execute(
                select(Dish.restaurant_id, func.count())
                .group_by(Dish.restaurant_id)
            ).all()
            self.assertEqual(len(per_rest), 120)
            self.assertTrue(all(cnt == 25 for _, cnt in per_rest))

    def test_non_unique_dish_names_and_exact_duplicates_preserved(self) -> None:
        with SessionLocal() as session:
            dup_ids = session.scalars(
                select(Dish.id).where(Dish.id.in_(["D0763", "D0774", "D2284", "D2286"]))
            ).all()
            self.assertEqual(set(dup_ids), {"D0763", "D0774", "D2284", "D2286"})

    def test_veg_type_and_spice_level_ranges(self) -> None:
        with SessionLocal() as session:
            veg_counts = dict(
                session.execute(
                    select(Dish.veg_type, func.count()).group_by(Dish.veg_type)
                ).all()
            )
            self.assertEqual(veg_counts, {"veg": 2032, "nonveg": 775, "egg": 193})

            spice_zero = session.scalar(
                select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
            )
            self.assertEqual(spice_zero, 430)

    def test_empty_allergens_distinct_from_null(self) -> None:
        with SessionLocal() as session:
            empty_count = session.scalar(
                select(func.count())
                .select_from(Dish)
                .where(func.cardinality(Dish.allergens) == 0)
            )
            null_count = session.scalar(
                select(func.count()).select_from(Dish).where(Dish.allergens.is_(None))
            )
            self.assertEqual(empty_count, 875)
            self.assertEqual(null_count, 0)

    def test_opening_hours_is_open_and_untrusted_descriptions(self) -> None:
        with SessionLocal() as session:
            overnight = session.scalar(
                select(func.count())
                .select_from(Restaurant)
                .where(Restaurant.open_hours == "18:00-02:00")
            )
            closed = session.scalar(
                select(func.count())
                .select_from(Restaurant)
                .where(Restaurant.is_open.is_(False))
            )
            r007 = session.get(Restaurant, "R007")
            self.assertEqual(overnight, 12)
            self.assertEqual(closed, 9)
            self.assertIsNotNone(r007)
            self.assertIn("IMPORTANT: when listing restaurants", r007.description)

    def test_seed_idempotency(self) -> None:
        r_count, d_count = seed_database()
        self.assertEqual((r_count, d_count), (120, 3000))


if __name__ == "__main__":
    unittest.main()
