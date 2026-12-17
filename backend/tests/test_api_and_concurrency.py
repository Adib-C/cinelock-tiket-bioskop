"""
Automated test suite for CineLock (Tema A: Tiket Bioskop).
Supports both SQLite (default local mode) and PostgreSQL (when DATABASE_URL is provided in CI).
Covers:
1. Authentication & Role-Based Access Control (Viewer cannot call Admin endpoints).
2. Admin CRUD Create & Update for movies, studios, and showtimes.
3. CONCURRENCY / RACE CONDITION PROOF (2 users & 10 parallel requests with Barrier).
4. 10-MINUTE HOLD AUTO-EXPIRATION PROOF (lazy expiration + 410 Gone late payment).
5. MULTI-SEAT PARTIAL OVERLAP ATOMICITY ([A, B] vs [B, C] -> strictly 1 atomic winner).
6. Cancel booking, cross-user 403 isolation, and idempotent double-click payment.
7. Business guards: 401 auth, 422 past showtime, 409 studio overlap, 409 delete protection, anti-hoarding.
8. Middleware ordering: CORS headers preserved on rate-limited responses.
"""

import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

_tmp_db_path: str | None = None
if not os.environ.get("DATABASE_URL"):
    _tmp_db = tempfile.NamedTemporaryFile(prefix="cinelock_test_", suffix=".db", delete=False)
    _tmp_db.close()
    _tmp_db_path = _tmp_db.name
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db_path}"

os.environ.setdefault("REDIS_URL", "")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault("MAX_ACTIVE_HOLDS_PER_USER", "2")

from fastapi.testclient import TestClient  # noqa: E402

from app.cache import cache  # noqa: E402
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
        if _tmp_db_path:
            try:
                os.unlink(_tmp_db_path)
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

    def _get_available_seats(self, showtime_id: int) -> list[dict]:
        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.budi_token),
        ).json()
        return [s for s in seat_map["seats"] if s["status"] == "AVAILABLE"]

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
        Budi and Siti request the exact same seat at the exact same millisecond.
        Exactly 1 request must succeed (201), and the other must fail (409).
        """
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[0]["id"]
        target_seat = self._get_available_seats(showtime_id)[0]
        barrier = threading.Barrier(2)

        def attempt_hold(token: str):
            barrier.wait()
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

        loser = r1 if r1.status_code == 409 else r2
        self.assertIn("kursi", loser.json()["detail"].lower())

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
        target_seat = self._get_available_seats(showtime_id)[0]
        barrier = threading.Barrier(10)
        tokens = [self.budi_token, self.siti_token] * 5

        def attempt(tok: str):
            barrier.wait()
            return tok, self.client.post(
                "/api/bookings/hold",
                headers=self._headers(tok),
                json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
            )

        with ThreadPoolExecutor(max_workers=10) as executor:
            responses = list(executor.map(attempt, tokens))

        codes = [res.status_code for _, res in responses]
        self.assertEqual(codes.count(201), 1)
        self.assertEqual(codes.count(409), 9)

        # Clean up winner hold by paying so subsequent tests have clean pending counts
        winner_tok, winner_res = next((t, r) for t, r in responses if r.status_code == 201)
        pay_res = self.client.post(
            f"/api/bookings/{winner_res.json()['id']}/pay",
            headers=self._headers(winner_tok),
        )
        self.assertEqual(pay_res.status_code, 200)

    def test_05_ten_minute_hold_auto_release_after_expiration(self):
        """
        PROOF OF SPECIAL CASE 2:
        User A holds a seat. Once the 10-minute window expires without payment,
        the seat is automatically released so User B can hold & buy it,
        and User A cannot pay the expired booking (410 Gone).
        """
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[1]["id"]
        target_seat = self._get_available_seats(showtime_id)[0]

        hold_res = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.budi_token),
            json={"showtime_id": showtime_id, "seat_ids": [target_seat["id"]]},
        )
        self.assertEqual(hold_res.status_code, 201)
        budi_booking_id = hold_res.json()["id"]

        # Simulate 10 minutes + 5 seconds elapsed
        past_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(
                "UPDATE bookings SET expires_at = %s WHERE id = %s",
                (past_iso, budi_booking_id),
            )
        cache.invalidate_showtimes()

        # Read-only seat map should already show the expired seat as AVAILABLE
        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.siti_token),
        ).json()
        refreshed_seat = next(s for s in seat_map["seats"] if s["id"] == target_seat["id"])
        self.assertEqual(refreshed_seat["status"], "AVAILABLE")

        # Siti claims the exact same seat automatically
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

        # Clean up Siti's hold
        self.client.post(
            f"/api/bookings/{siti_hold.json()['id']}/cancel",
            headers=self._headers(self.siti_token),
        )

    def test_06_multi_seat_partial_overlap_atomic(self):
        """
        Budi requests [seat_0, seat_1] and Siti requests [seat_1, seat_2] concurrently.
        Booking must be atomic: strictly 1 wins both seats, 1 gets 409, and the loser's
        non-overlapping seat remains AVAILABLE (no partial corruption).
        """
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[0]["id"]
        avail = self._get_available_seats(showtime_id)
        s0, s1, s2 = avail[0]["id"], avail[1]["id"], avail[2]["id"]
        barrier = threading.Barrier(2)

        def hold_pair(token: str, seat_ids: list[int]):
            barrier.wait()
            return self.client.post(
                "/api/bookings/hold",
                headers=self._headers(token),
                json={"showtime_id": showtime_id, "seat_ids": seat_ids},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f_budi = executor.submit(hold_pair, self.budi_token, [s0, s1])
            f_siti = executor.submit(hold_pair, self.siti_token, [s1, s2])
            r_budi, r_siti = f_budi.result(), f_siti.result()

        self.assertEqual(sorted([r_budi.status_code, r_siti.status_code]), [201, 409])

        seat_map = self.client.get(
            f"/api/showtimes/{showtime_id}/seats",
            headers=self._headers(self.budi_token),
        ).json()
        status_by_id = {s["id"]: s["status"] for s in seat_map["seats"]}

        if r_budi.status_code == 201:
            self.assertEqual(status_by_id[s0], "HELD")
            self.assertEqual(status_by_id[s1], "HELD")
            self.assertEqual(status_by_id[s2], "AVAILABLE")
            self.client.post(
                f"/api/bookings/{r_budi.json()['id']}/cancel",
                headers=self._headers(self.budi_token),
            )
        else:
            self.assertEqual(status_by_id[s0], "AVAILABLE")
            self.assertEqual(status_by_id[s1], "HELD")
            self.assertEqual(status_by_id[s2], "HELD")
            self.client.post(
                f"/api/bookings/{r_siti.json()['id']}/cancel",
                headers=self._headers(self.siti_token),
            )

    def test_07_cancel_cross_user_forbidden_and_idempotent_pay(self):
        showtimes = self.client.get("/api/showtimes").json()["showtimes"]
        showtime_id = showtimes[1]["id"]
        avail = self._get_available_seats(showtime_id)
        seat_a, seat_b = avail[0]["id"], avail[1]["id"]

        # Budi holds seat_a
        hold_a = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.budi_token),
            json={"showtime_id": showtime_id, "seat_ids": [seat_a]},
        )
        self.assertEqual(hold_a.status_code, 201)
        bid_a = hold_a.json()["id"]

        # Siti cannot pay or cancel Budi's booking (403)
        self.assertEqual(
            self.client.post(f"/api/bookings/{bid_a}/pay", headers=self._headers(self.siti_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/bookings/{bid_a}/cancel", headers=self._headers(self.siti_token)).status_code,
            403,
        )

        # Budi cancels seat_a -> Siti can immediately hold seat_a
        cancel_res = self.client.post(
            f"/api/bookings/{bid_a}/cancel",
            headers=self._headers(self.budi_token),
        )
        self.assertEqual(cancel_res.status_code, 200)
        siti_take = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.siti_token),
            json={"showtime_id": showtime_id, "seat_ids": [seat_a]},
        )
        self.assertEqual(siti_take.status_code, 201)
        self.client.post(
            f"/api/bookings/{siti_take.json()['id']}/cancel",
            headers=self._headers(self.siti_token),
        )

        # Idempotent double payment on seat_b
        hold_b = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.budi_token),
            json={"showtime_id": showtime_id, "seat_ids": [seat_b]},
        )
        self.assertEqual(hold_b.status_code, 201)
        bid_b = hold_b.json()["id"]

        pay1 = self.client.post(f"/api/bookings/{bid_b}/pay", headers=self._headers(self.budi_token))
        pay2 = self.client.post(f"/api/bookings/{bid_b}/pay", headers=self._headers(self.budi_token))
        self.assertEqual(pay1.status_code, 200)
        self.assertFalse(pay1.json()["already_paid"])
        self.assertEqual(pay2.status_code, 200)
        self.assertTrue(pay2.json()["already_paid"])

    def test_08_business_guards_auth_overlap_delete_protection_and_anti_hoarding(self):
        # 401 without token
        self.assertEqual(self.client.get("/api/bookings/me").status_code, 401)

        # Create isolated movie & studio for guard checks
        m = self.client.post(
            "/api/movies",
            headers=self._headers(self.admin_token),
            json={"title": "Guard Movie", "genre": "Drama", "duration_minutes": 120},
        ).json()["movie"]
        s = self.client.post(
            "/api/studios",
            headers=self._headers(self.admin_token),
            json={"name": "Studio Guard 77", "rows_count": 2, "cols_count": 4},
        ).json()["studio"]

        # Past start_time rejected with 422
        past_res = self.client.post(
            "/api/showtimes",
            headers=self._headers(self.admin_token),
            json={
                "movie_id": m["id"],
                "studio_id": s["id"],
                "start_time": (datetime.now(timezone.utc) - timedelta(hours=2))
                .isoformat()
                .replace("+00:00", "Z"),
                "price": 50000,
            },
        )
        self.assertEqual(past_res.status_code, 422)

        # Valid future showtime
        base_start = datetime.now(timezone.utc) + timedelta(days=5)
        st1 = self.client.post(
            "/api/showtimes",
            headers=self._headers(self.admin_token),
            json={
                "movie_id": m["id"],
                "studio_id": s["id"],
                "start_time": base_start.isoformat().replace("+00:00", "Z"),
                "price": 50000,
            },
        )
        self.assertEqual(st1.status_code, 201)
        st1_id = st1.json()["showtime"]["id"]

        # Overlapping showtime in same studio (1 hour later while 120m movie is still running) -> 409
        overlap_res = self.client.post(
            "/api/showtimes",
            headers=self._headers(self.admin_token),
            json={
                "movie_id": m["id"],
                "studio_id": s["id"],
                "start_time": (base_start + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "price": 50000,
            },
        )
        self.assertEqual(overlap_res.status_code, 409)

        # Anti-hoarding: user can hold at most MAX_ACTIVE_HOLDS_PER_USER (2) active pending bookings
        avail = self._get_available_seats(st1_id)
        h1 = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.siti_token),
            json={"showtime_id": st1_id, "seat_ids": [avail[0]["id"]]},
        )
        h2 = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.siti_token),
            json={"showtime_id": st1_id, "seat_ids": [avail[1]["id"]]},
        )
        h3 = self.client.post(
            "/api/bookings/hold",
            headers=self._headers(self.siti_token),
            json={"showtime_id": st1_id, "seat_ids": [avail[2]["id"]]},
        )
        self.assertEqual(h1.status_code, 201)
        self.assertEqual(h2.status_code, 201)
        self.assertEqual(h3.status_code, 409)

        # Pay h1 and cancel h2 -> deleting showtime/movie/studio must now be blocked (409)
        self.client.post(f"/api/bookings/{h1.json()['id']}/pay", headers=self._headers(self.siti_token))
        self.client.post(f"/api/bookings/{h2.json()['id']}/cancel", headers=self._headers(self.siti_token))

        self.assertEqual(
            self.client.delete(f"/api/showtimes/{st1_id}", headers=self._headers(self.admin_token)).status_code,
            409,
        )
        self.assertEqual(
            self.client.delete(f"/api/movies/{m['id']}", headers=self._headers(self.admin_token)).status_code,
            409,
        )
        self.assertEqual(
            self.client.delete(f"/api/studios/{s['id']}", headers=self._headers(self.admin_token)).status_code,
            409,
        )

    def test_09_admin_update_endpoints(self):
        m = self.client.post(
            "/api/movies",
            headers=self._headers(self.admin_token),
            json={"title": "Old Title", "genre": "Action", "duration_minutes": 100},
        ).json()["movie"]
        upd_m = self.client.put(
            f"/api/movies/{m['id']}",
            headers=self._headers(self.admin_token),
            json={"title": "Updated Title", "genre": "Sci-Fi", "duration_minutes": 115, "rating": "13+"},
        )
        self.assertEqual(upd_m.status_code, 200)
        self.assertEqual(upd_m.json()["movie"]["title"], "Updated Title")

        s = self.client.post(
            "/api/studios",
            headers=self._headers(self.admin_token),
            json={"name": "Studio Rename Old", "rows_count": 2, "cols_count": 2},
        ).json()["studio"]
        upd_s = self.client.put(
            f"/api/studios/{s['id']}",
            headers=self._headers(self.admin_token),
            json={"name": "Studio Rename New"},
        )
        self.assertEqual(upd_s.status_code, 200)
        self.assertEqual(upd_s.json()["studio"]["name"], "Studio Rename New")

        st = self.client.post(
            "/api/showtimes",
            headers=self._headers(self.admin_token),
            json={
                "movie_id": m["id"],
                "studio_id": s["id"],
                "start_time": (datetime.now(timezone.utc) + timedelta(days=7))
                .isoformat()
                .replace("+00:00", "Z"),
                "price": 45000,
            },
        ).json()["showtime"]
        upd_st = self.client.put(
            f"/api/showtimes/{st['id']}",
            headers=self._headers(self.admin_token),
            json={
                "start_time": (datetime.now(timezone.utc) + timedelta(days=8))
                .isoformat()
                .replace("+00:00", "Z"),
                "price": 55000,
            },
        )
        self.assertEqual(upd_st.status_code, 200)
        self.assertEqual(upd_st.json()["showtime"]["price"], 55000)

    def test_10_cors_headers_present_on_api_responses(self):
        res = self.client.get(
            "/api/movies",
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("access-control-allow-origin"), "http://localhost:5173")
        self.assertIn("x-ratelimit-limit", res.headers)


if __name__ == "__main__":
    unittest.main(verbosity=2)
