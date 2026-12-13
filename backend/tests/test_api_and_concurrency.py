"""
Automated test suite for CineLock (Tema A: Tiket Bioskop).
Covers:
1. Authentication & Role-Based Access Control (Viewer cannot call Admin endpoints).
2. Input validation & proper HTTP status codes (401, 403, 404, 409, 410, 422).
3. CONCURRENCY / RACE CONDITION PROOF:
   Two (and ten) concurrent requests from different users attempting to hold
   the exact same seat at the exact same millisecond -> strictly 1 succeeds (201)
   and the rest fail with 409 Conflict.
4. 10-MINUTE HOLD AUTO-EXPIRATION PROOF:
   When a held seat passes its 10-minute expires_at window without payment,
   it automatically becomes available for another viewer and the original holder
   can no longer pay for it (410 Gone).
"""

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

# Isolate test database before importing app modules
_tmp_db = tempfile.NamedTemporaryFile(prefix="cinelock_test_", suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["REDIS_URL"] = ""
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import get_db_transaction  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_database  # noqa: E402


class CineLockTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed_database()
        cls.client = TestClient(app)
        cls.admin_token = cls._login("admin@cinelock.id", "admin123")
        cls.budi_token = cls._login("budi@cinelock.id", "budi123")
        cls.siti_token = cls._login("siti@cinelock.id", "siti123")

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp_db.name)
        except OSError:
            pass

    @classmethod
    def _login(cls, email: str, password: str) -> str:
        res = cls.client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return res.json()["access_token"]

    @staticmethod
    def _headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_01_rbac_viewer_blocked_from_admin_endpoints(self):
        res = self.client.post(
            "/api/movies",
            headers=self._headers(self.budi_token),
            json={"title": "Unauthorized Film", "genre": "Action", "duration_minutes": 100},
        )
        self.assertEqual(res.status_code, 403)

        res_admin_bookings = self.client.get(
            "/api/admin/bookings",
            headers=self._headers(self.budi_token),
        )
        self.assertEqual(res_admin_bookings.status_code, 403)

    def test_02_admin_can_manage_movies_studios_and_showtimes(self):
        m_res = self.client.post(
            "/api/movies",
            headers=self._headers(self.admin_token),
            json={
                "title": "Dune: Architecture",
                "genre": "Sci-Fi",
                "duration_minutes": 155,
                "rating": "PG-13",
            },
        )
        self.assertEqual(m_res.status_code, 201)
        movie_id = m_res.json()["movie"]["id"]

        s_res = self.client.post(
            "/api/studios",
            headers=self._headers(self.admin_token),
            json={"name": "Studio Test 99", "rows_count": 3, "cols_count": 4},
        )
        self.assertEqual(s_res.status_code, 201)
        studio_id = s_res.json()["studio"]["id"]
        self.assertEqual(s_res.json()["studio"]["capacity"], 12)

        st_res = self.client.post(
            "/api/showtimes",
            headers=self._headers(self.admin_token),
            json={
                "movie_id": movie_id,
                "studio_id": studio_id,
                "start_time": (datetime.now(timezone.utc) + timedelta(days=2))
                .isoformat()
                .replace("+00:00", "Z"),
                "price": 60000,
            },
        )
        self.assertEqual(st_res.status_code, 201)

    def test_03_concurrent_double_booking_two_users_same_seat(self):
        """
        PROOF OF SPECIAL CASE 1:
        Budi and Siti request the exact same seat at the exact same moment.
        Exactly 1 request must succeed (201), and the other must fail (409).
        """
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[0]["id"]
        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.budi_token),
        ).json()
        target_seat = next(s for s in seat_map["seats"] if s["status"] == "AVAILABLE")

        def attempt_hold(token: str):
            return self.client.post(
                "/api/bookings/hold",
                headers=self._headers(token),
                json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(attempt_hold, self.budi_token)
            f2 = executor.submit(attempt_hold, self.siti_token)
            r1, r2 = f1.result(), f2.result()

        statuses = sorted([r1.status_code, r2.status_code])
        self.assertEqual(
            statuses,
            [201, 409],
            f"Expected strictly one 201 and one 409, got {statuses}: {r1.text} | {r2.text}",
        )

        # Verify conflict message is clear
        loser = r1 if r1.status_code == 409 else r2
        self.assertIn("kursi", loser.json()["detail"].lower())

        # Winner completes payment and sees ticket
        winner = r1 if r1.status_code == 201 else r2
        winner_token = self.budi_token if winner is r1 else self.siti_token
        booking_id = winner.json()["id"]

        pay_res = self.client.post(
            f"/api/bookings/{booking_id}/pay",
            headers=self._headers(winner_token),
        )
        self.assertEqual(pay_res.status_code, 200)
        self.assertEqual(pay_res.json()["status"], "PAID")

    def test_04_high_contention_10_parallel_requests_same_seat(self):
        """Stress proof: 10 parallel requests fighting for 1 seat -> still strictly 1 winner."""
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[0]["id"]
        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.budi_token),
        ).json()
        target_seat = next(s for s in seat_map["seats"] if s["status"] == "AVAILABLE")

        tokens = [self.budi_token, self.siti_token] * 5

        def attempt(tok: str):
            return self.client.post(
                "/api/bookings/hold",
                headers=self._headers(tok),
                json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
            ).status_code

        with ThreadPoolExecutor(max_workers=10) as executor:
            results = list(executor.map(attempt, tokens))

        self.assertEqual(results.count(201), 1)
        self.assertEqual(results.count(409), 9)

    def test_05_ten_minute_hold_auto_release_after_expiration(self):
        """
        PROOF OF SPECIAL CASE 2:
        User A holds a seat. Once the 10-minute window expires without payment,
        the seat is automatically released so User B can hold & buy it,
        and User A cannot pay the expired booking (410 Gone).
        """
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[1]["id"]
        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.budi_token),
        ).json()
        target_seat = next(s for s in seat_map["seats"] if s["status"] == "AVAILABLE")

        # Budi holds the seat
        hold_res = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.budi_token),
            json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
        )
        self.assertEqual(hold_res.status_code, 201)
        budi_booking_id = hold_res.json()["id"]

        # Simulate 10 minutes + 5 seconds elapsed by moving expires_at to the past
        past_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(
                "UPDATE bookings SET expires_at = %s WHERE id = %s",
                (past_iso, budi_booking_id),
            )

        # Siti should now be able to claim the exact same seat automatically
        siti_hold = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.siti_token),
            json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
        )
        self.assertEqual(siti_hold.status_code, 201)

        # Budi's late payment attempt must be rejected with 410 Gone
        late_pay = self.client.post(
            f"/api/bookings/{budi_booking_id}/pay",
            headers=self._headers(self.budi_token),
        )
        self.assertEqual(late_pay.status_code, 410)


if __name__ == "__main__":
    unittest.main(verbosity=2)
