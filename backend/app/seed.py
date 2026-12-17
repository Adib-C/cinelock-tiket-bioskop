"""
Idempotent database seed script for CineLock (Tema A: Tiket Bioskop).
Creates:
- 1 Admin account
- 2 Viewer (Penonton) accounts
- 3 Sample Movies
- 2 Studios (Studio 1: 5x8 = 40 seats, Studio 2: 4x6 = 24 seats; total 64 seats)
- 4 Sample Showtimes
"""

from datetime import datetime, timedelta, timezone

from app.database import get_db_transaction, run_migrations
from app.security import hash_password


def _generate_studio_seats(cur, studio_id: int, rows_count: int, cols_count: int) -> None:
    for r in range(rows_count):
        row_label = chr(ord("A") + r)
        for c in range(1, cols_count + 1):
            seat_code = f"{row_label}{c}"
            cur.execute(
                """
                INSERT INTO seats (studio_id, row_label, seat_number, seat_code)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (studio_id, seat_code) DO NOTHING
                """,
                (studio_id, row_label, c, seat_code),
            )


def seed_database() -> None:
    run_migrations()
    with get_db_transaction(immediate_write=True) as cur:
        # 1. Seed Users (1 Admin, 2 Regular Viewers)
        demo_users = [
            ("Admin CineLock", "admin@cinelock.id", "admin123", "ADMIN"),
            ("Budi Santoso", "budi@cinelock.id", "budi123", "VIEWER"),
            ("Siti Rahma", "siti@cinelock.id", "siti123", "VIEWER"),
        ]
        for name, email, raw_pw, role in demo_users:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO users (name, email, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (name, email, hash_password(raw_pw), role),
                )

        # 2. Seed Movies (skip if movies already exist)
        cur.execute("SELECT COUNT(*) AS cnt FROM movies")
        if cur.fetchone()["cnt"] == 0:
            movies = [
                (
                    "Interstellar: Beyond Horizon",
                    "Sci-Fi / Adventure",
                    169,
                    "PG-13",
                    "Ekspedisi tim astronot menembus lubang cacing demi menemukan planet baru bagi umat manusia.",
                    "#1E3A5F",
                ),
                (
                    "Laskar Algoritma",
                    "Drama / Tech",
                    124,
                    "SU",
                    "Kisah mahasiswa teknik yang membangun sistem tiket anti-tumbang menjelang festival film nasional.",
                    "#0F766E",
                ),
                (
                    "Midnight Express Jakarta",
                    "Action / Thriller",
                    138,
                    "17+",
                    "Perlombaan waktu di kereta malam terakhir menuju ibu kota untuk mengungkap konspirasi besar.",
                    "#7C2D12",
                ),
            ]
            movie_ids = []
            for m in movies:
                cur.execute(
                    """
                    INSERT INTO movies (title, genre, duration_minutes, rating, synopsis, poster_color)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    m,
                )
                movie_ids.append(cur.fetchone()["id"])

            # 3. Seed Studios + Seats
            studios = [
                ("Studio 1 - IMAX", 5, 8),
                ("Studio 2 - Premiere", 4, 6),
            ]
            studio_ids = []
            for s_name, rows_c, cols_c in studios:
                cur.execute(
                    """
                    INSERT INTO studios (name, rows_count, cols_count)
                    VALUES (%s, %s, %s)
                    RETURNING id
                    """,
                    (s_name, rows_c, cols_c),
                )
                sid = cur.fetchone()["id"]
                studio_ids.append(sid)
                _generate_studio_seats(cur, sid, rows_c, cols_c)

            # 4. Seed Showtimes
            base_day = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
                hour=12, minute=0, second=0, microsecond=0
            )
            showtimes = [
                (movie_ids[0], studio_ids[0], (base_day + timedelta(hours=0)).isoformat().replace("+00:00", "Z"), 65000),
                (movie_ids[0], studio_ids[0], (base_day + timedelta(hours=4)).isoformat().replace("+00:00", "Z"), 75000),
                (movie_ids[1], studio_ids[1], (base_day + timedelta(hours=1)).isoformat().replace("+00:00", "Z"), 50000),
                (movie_ids[2], studio_ids[1], (base_day + timedelta(hours=5)).isoformat().replace("+00:00", "Z"), 55000),
            ]
            for st in showtimes:
                cur.execute(
                    """
                    INSERT INTO showtimes (movie_id, studio_id, start_time, price)
                    VALUES (%s, %s, %s, %s)
                    """,
                    st,
                )


if __name__ == "__main__":
    seed_database()
    print("Seed completed successfully.")
