import unittest
from datetime import time

from app.models import Restaurant
from app.services.availability import (
    is_restaurant_available,
    is_within_open_hours,
    parse_open_hours,
)
from app.services.eta import (
    calculate_cart_eta,
    calculate_delivery_eta,
    haversine_km,
)


class EtaAndAvailabilityTests(unittest.TestCase):
    """Tests for delivery ETA calculation and restaurant availability policies."""

    def test_haversine_and_exact_vs_fallback_eta(self) -> None:
        dist_zero = haversine_km(12.9716, 77.5946, 12.9716, 77.5946)
        self.assertAlmostEqual(dist_zero, 0.0, places=5)

        exact = calculate_delivery_eta(
            prep_minutes=15,
            restaurant_lat=12.9716,
            restaurant_lng=77.5946,
            user_lat=12.9716,
            user_lng=77.5946,
        )
        self.assertFalse(exact.is_estimated)
        self.assertEqual(exact.eta_minutes, 15)

        fallback = calculate_delivery_eta(
            prep_minutes=15,
            restaurant_lat=12.9716,
            restaurant_lng=77.5946,
        )
        self.assertTrue(fallback.is_estimated)
        self.assertEqual(fallback.travel_minutes, 10)  # 4.0 km @ 24 km/h
        self.assertEqual(fallback.eta_minutes, 25)

        cart_eta = calculate_cart_eta([10, 25, 18], 12.9716, 77.5946)
        self.assertEqual(cart_eta.prep_minutes, 25)
        self.assertEqual(cart_eta.eta_minutes, 35)

    def test_open_hours_normal_and_overnight_schedules(self) -> None:
        self.assertEqual(parse_open_hours("10:00-23:00"), (time(10, 0), time(23, 0)))
        self.assertTrue(is_within_open_hours("10:00-23:00", at_time=time(10, 0)))
        self.assertTrue(is_within_open_hours("10:00-23:00", at_time=time(15, 30)))
        self.assertFalse(is_within_open_hours("10:00-23:00", at_time=time(23, 0)))
        self.assertFalse(is_within_open_hours("10:00-23:00", at_time=time(9, 59)))

        # Overnight schedule crossing midnight: 18:00-02:00
        self.assertTrue(is_within_open_hours("18:00-02:00", at_time=time(18, 0)))
        self.assertTrue(is_within_open_hours("18:00-02:00", at_time=time(23, 59)))
        self.assertTrue(is_within_open_hours("18:00-02:00", at_time=time(0, 30)))
        self.assertTrue(is_within_open_hours("18:00-02:00", at_time=time(1, 59)))
        self.assertFalse(is_within_open_hours("18:00-02:00", at_time=time(2, 0)))
        self.assertFalse(is_within_open_hours("18:00-02:00", at_time=time(17, 59)))

    def test_restaurant_is_open_flag_authoritative(self) -> None:
        open_rest = Restaurant(
            id="R991",
            name="Open Test",
            city="Bengaluru",
            cuisine="South Indian",
            description="Test",
            lat=12.97,
            lng=77.59,
            rating=4.5,
            open_hours="18:00-02:00",
            is_open=True,
            price_band=2,
        )
        closed_rest = Restaurant(
            id="R992",
            name="Closed Test",
            city="Bengaluru",
            cuisine="South Indian",
            description="Test",
            lat=12.97,
            lng=77.59,
            rating=4.5,
            open_hours="10:00-23:00",
            is_open=False,
            price_band=2,
        )
        self.assertTrue(is_restaurant_available(open_rest))
        self.assertFalse(is_restaurant_available(closed_rest))
        self.assertFalse(
            is_restaurant_available(closed_rest, check_schedule=True, at_time=time(12, 0))
        )
        self.assertTrue(
            is_restaurant_available(open_rest, check_schedule=True, at_time=time(1, 0))
        )
        self.assertFalse(
            is_restaurant_available(open_rest, check_schedule=True, at_time=time(12, 0))
        )


if __name__ == "__main__":
    unittest.main()
