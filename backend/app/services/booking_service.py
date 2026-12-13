import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.config import settings
from app.database import DatabaseIntegrityError, get_db_transaction, is_postgres


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    s = str(value).replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _generate_booking_code() -> str:
    return f"TCK-{secrets.token_hex(4).upper()}"


def release_expired_bookings(cur, showtime_id: int | None = None) -> int:
    """
    Lazy + periodic expiration:
    Marks PENDING bookings whose 10-minute hold window has elapsed as EXPIRED
    and transitions their booking_seats rows to RELEASED so the partial unique
    index immediately permits new reservations.
    """
    now_iso = _to_iso(_utc_now())
    if showtime_id is not None:
        cur.execute(
            """
            SELECT id FROM bookings
            WHERE status = 'PENDING' AND showtime_id = %s AND expires_at <= %s
            """,
            (showtime_id, now_iso),
        )
    else:
        cur.execute(
            """
            SELECT id FROM bookings
            WHERE status = 'PENDING' AND expires_at <= %s
            """,
            (now_iso,),
        )
    expired_rows = cur.fetchall()
    if not expired_rows:
        return 0

    expired_ids = [r["id"] for r in expired_rows]
    placeholders = ",".join(["%s"] * len(expired_ids))
    cur.execute(
        f"UPDATE bookings SET status = 'EXPIRED' WHERE id IN ({placeholders})",
        expired_ids,
    )
    cur.execute(
        f"UPDATE booking_seats SET status = 'RELEASED' WHERE booking_id IN ({placeholders}) AND status = 'HELD'",
        expired_ids,
    )
    return len(expired_ids)


def sweep_expired_bookings_global() -> int:
    with get_db_transaction(immediate_write=True) as cur:
        return release_expired_bookings(cur)


def get_showtime_seat_map(showtime_id: int, current_user_id: int) -> dict[str, Any]:
    with get_db_transaction(immediate_write=True) as cur:
        release_expired_bookings(cur, showtime_id=showtime_id)

        cur.execute(
            """
            SELECT st.id, st.start_time, st.price,
                   m.id AS movie_id, m.title AS movie_title, m.genre, m.duration_minutes, m.rating,
                   s.id AS studio_id, s.name AS studio_name, s.rows_count, s.cols_count
            FROM showtimes st
            JOIN movies m ON m.id = st.movie_id
            JOIN studios s ON s.id = st.studio_id
            WHERE st.id = %s
            """,
            (showtime_id,),
        )
        showtime = cur.fetchone()
        if not showtime:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Jadwal tayang tidak ditemukan.",
            )

        cur.execute(
            """
            SELECT se.id, se.row_label, se.seat_number, se.seat_code,
                   bs.status AS reservation_status,
                   b.user_id AS holder_user_id,
                   b.expires_at AS hold_expires_at
            FROM seats se
            LEFT JOIN booking_seats bs
                ON bs.seat_id = se.id
                AND bs.showtime_id = %s
                AND bs.status IN ('HELD', 'BOOKED')
            LEFT JOIN bookings b ON b.id = bs.booking_id
            WHERE se.studio_id = %s
            ORDER BY se.row_label ASC, se.seat_number ASC
            """,
            (showtime_id, showtime["studio_id"]),
        )
        raw_seats = cur.fetchall()

        seats = []
        for row in raw_seats:
            res_status = row["reservation_status"]
            seat_status = res_status if res_status in ("HELD", "BOOKED") else "AVAILABLE"
            seats.append(
                {
                    "id": row["id"],
                    "row_label": row["row_label"],
                    "seat_number": row["seat_number"],
                    "seat_code": row["seat_code"],
                    "status": seat_status,
                    "held_by_me": (
                        seat_status == "HELD"
                        and row["holder_user_id"] == current_user_id
                    ),
                    "hold_expires_at": (
                        _to_iso(_parse_iso(row["hold_expires_at"]))
                        if seat_status == "HELD" and row["hold_expires_at"]
                        else None
                    ),
                }
            )

        return {
            "showtime": {
                "id": showtime["id"],
                "start_time": _to_iso(_parse_iso(showtime["start_time"])),
                "price": showtime["price"],
                "movie_id": showtime["movie_id"],
                "movie_title": showtime["movie_title"],
                "genre": showtime["genre"],
                "duration_minutes": showtime["duration_minutes"],
                "rating": showtime["rating"],
                "studio_id": showtime["studio_id"],
                "studio_name": showtime["studio_name"],
                "rows_count": showtime["rows_count"],
                "cols_count": showtime["cols_count"],
            },
            "seats": seats,
        }


def hold_seats(user_id: int, showtime_id: int, seat_ids: list[int]) -> dict[str, Any]:
    """
    Core concurrency-safe seat hold (10-minute reservation window):
    1. Releases any expired holds for this showtime inside the atomic transaction.
    2. Acquires deterministic row-level locks (SELECT ... FOR UPDATE in PostgreSQL,
       BEGIN IMMEDIATE in SQLite) ordered by seat_id to prevent deadlocks.
    3. Rejects if any requested seat is already HELD or BOOKED (HTTP 409 Conflict).
    4. Inserts booking + booking_seats guarded by partial unique index uq_active_showtime_seat.
    """
    sorted_seat_ids = sorted(set(seat_ids))
    placeholders = ",".join(["%s"] * len(sorted_seat_ids))

    try:
        with get_db_transaction(immediate_write=True) as cur:
            # Step 1: Lazy expiration of stale holds
            release_expired_bookings(cur, showtime_id=showtime_id)

            # Step 2: Validate showtime
            cur.execute(
                "SELECT id, studio_id, price FROM showtimes WHERE id = %s",
                (showtime_id,),
            )
            showtime = cur.fetchone()
            if not showtime:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Jadwal tayang tidak ditemukan.",
                )

            # Step 3: Lock target seat rows in deterministic order (PostgreSQL FOR UPDATE)
            lock_suffix = " FOR UPDATE" if is_postgres() else ""
            cur.execute(
                f"""
                SELECT id, seat_code
                FROM seats
                WHERE studio_id = %s AND id IN ({placeholders})
                ORDER BY id ASC{lock_suffix}
                """,
                [showtime["studio_id"], *sorted_seat_ids],
            )
            valid_seats = cur.fetchall()
            if len(valid_seats) != len(sorted_seat_ids):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Sebagian kursi yang dipilih tidak valid untuk studio ini.",
                )

            seat_code_map = {s["id"]: s["seat_code"] for s in valid_seats}

            # Step 4: Check active reservations
            cur.execute(
                f"""
                SELECT seat_id, status
                FROM booking_seats
                WHERE showtime_id = %s
                  AND seat_id IN ({placeholders})
                  AND status IN ('HELD', 'BOOKED')
                """,
                [showtime_id, *sorted_seat_ids],
            )
            taken = cur.fetchall()
            if taken:
                taken_codes = sorted(seat_code_map[t["seat_id"]] for t in taken)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Kursi {', '.join(taken_codes)} sudah diambil atau sedang "
                        "ditahan oleh penonton lain. Silakan pilih kursi lain."
                    ),
                )

            # Step 5: Create PENDING booking with 10-minute expiration
            now = _utc_now()
            expires_at = now + timedelta(minutes=settings.HOLD_DURATION_MINUTES)
            booking_code = _generate_booking_code()
            total_price = int(showtime["price"]) * len(sorted_seat_ids)

            cur.execute(
                """
                INSERT INTO bookings (booking_code, user_id, showtime_id, total_price, status, expires_at, created_at)
                VALUES (%s, %s, %s, %s, 'PENDING', %s, %s)
                RETURNING id
                """,
                (
                    booking_code,
                    user_id,
                    showtime_id,
                    total_price,
                    _to_iso(expires_at),
                    _to_iso(now),
                ),
            )
            booking_id = cur.fetchone()["id"]

            for sid in sorted_seat_ids:
                cur.execute(
                    """
                    INSERT INTO booking_seats (booking_id, showtime_id, seat_id, status, created_at)
                    VALUES (%s, %s, %s, 'HELD', %s)
                    """,
                    (booking_id, showtime_id, sid, _to_iso(now)),
                )

            return {
                "id": booking_id,
                "booking_code": booking_code,
                "showtime_id": showtime_id,
                "seats": [seat_code_map[sid] for sid in sorted_seat_ids],
                "total_price": total_price,
                "status": "PENDING",
                "expires_at": _to_iso(expires_at),
                "message": (
                    f"Kursi berhasil ditahan selama {settings.HOLD_DURATION_MINUTES} menit. "
                    "Segera selesaikan pembayaran sebelum waktu habis."
                ),
            }
    except DatabaseIntegrityError:
        # Last line of defense: Partial Unique Index prevented concurrent double-booking
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Kursi yang Anda pilih baru saja diambil oleh penonton lain. Silakan pilih kursi lain.",
        )


def pay_booking(user_id: int, booking_id: int) -> dict[str, Any]:
    now = _utc_now()
    expired_error = False

    with get_db_transaction(immediate_write=True) as cur:
        lock_suffix = " FOR UPDATE" if is_postgres() else ""
        cur.execute(
            f"SELECT * FROM bookings WHERE id = %s{lock_suffix}",
            (booking_id,),
        )
        booking = cur.fetchone()
        if not booking:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pesanan tidak ditemukan.",
            )
        if booking["user_id"] != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin untuk membayar pesanan ini.",
            )
        if booking["status"] == "PAID":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pesanan ini sudah dibayar sebelumnya.",
            )
        if booking["status"] in ("EXPIRED", "CANCELLED"):
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Pesanan ini sudah kedaluwarsa atau dibatalkan. Silakan pesan ulang.",
            )

        expires_at = _parse_iso(booking["expires_at"])
        if expires_at <= now:
            cur.execute(
                "UPDATE bookings SET status = 'EXPIRED' WHERE id = %s",
                (booking_id,),
            )
            cur.execute(
                "UPDATE booking_seats SET status = 'RELEASED' WHERE booking_id = %s",
                (booking_id,),
            )
            expired_error = True
        else:
            paid_at_iso = _to_iso(now)
            cur.execute(
                "UPDATE bookings SET status = 'PAID', paid_at = %s WHERE id = %s",
                (paid_at_iso, booking_id),
            )
            cur.execute(
                "UPDATE booking_seats SET status = 'BOOKED' WHERE booking_id = %s",
                (booking_id,),
            )
            cur.execute(
                """
                SELECT se.seat_code
                FROM booking_seats bs
                JOIN seats se ON se.id = bs.seat_id
                WHERE bs.booking_id = %s
                ORDER BY se.seat_code ASC
                """,
                (booking_id,),
            )
            seat_codes = [r["seat_code"] for r in cur.fetchall()]
            return {
                "id": booking["id"],
                "booking_code": booking["booking_code"],
                "status": "PAID",
                "total_price": booking["total_price"],
                "seats": seat_codes,
                "paid_at": paid_at_iso,
                "message": "Pembayaran berhasil! Tiket Anda telah diterbitkan.",
            }

    if expired_error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Waktu tahan kursi 10 menit telah habis dan kursi dilepas kembali. Silakan pilih kursi ulang.",
        )


def cancel_booking(user_id: int, booking_id: int) -> dict[str, Any]:
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("SELECT * FROM bookings WHERE id = %s", (booking_id,))
        booking = cur.fetchone()
        if not booking:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pesanan tidak ditemukan.",
            )
        if booking["user_id"] != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin untuk membatalkan pesanan ini.",
            )
        if booking["status"] != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Hanya pesanan berstatus PENDING yang dapat dibatalkan.",
            )
        cur.execute(
            "UPDATE bookings SET status = 'CANCELLED' WHERE id = %s",
            (booking_id,),
        )
        cur.execute(
            "UPDATE booking_seats SET status = 'RELEASED' WHERE booking_id = %s",
            (booking_id,),
        )
        return {"id": booking_id, "status": "CANCELLED", "message": "Pesanan dibatalkan dan kursi kembali tersedia."}


def list_bookings(user_id: int | None = None) -> list[dict[str, Any]]:
    with get_db_transaction(immediate_write=True) as cur:
        release_expired_bookings(cur)
        base_sql = """
            SELECT b.id, b.booking_code, b.user_id, u.name AS user_name, u.email AS user_email,
                   b.showtime_id, b.total_price, b.status, b.expires_at, b.paid_at, b.created_at,
                   st.start_time, m.title AS movie_title, s.name AS studio_name
            FROM bookings b
            JOIN users u ON u.id = b.user_id
            JOIN showtimes st ON st.id = b.showtime_id
            JOIN movies m ON m.id = st.movie_id
            JOIN studios s ON s.id = st.studio_id
        """
        if user_id is not None:
            cur.execute(base_sql + " WHERE b.user_id = %s ORDER BY b.created_at DESC", (user_id,))
        else:
            cur.execute(base_sql + " ORDER BY b.created_at DESC")
        bookings = cur.fetchall()

        results = []
        for b in bookings:
            cur.execute(
                """
                SELECT se.seat_code
                FROM booking_seats bs
                JOIN seats se ON se.id = bs.seat_id
                WHERE bs.booking_id = %s
                ORDER BY se.seat_code ASC
                """,
                (b["id"],),
            )
            seat_codes = [r["seat_code"] for r in cur.fetchall()]
            results.append(
                {
                    "id": b["id"],
                    "booking_code": b["booking_code"],
                    "user_id": b["user_id"],
                    "user_name": b["user_name"],
                    "user_email": b["user_email"],
                    "showtime_id": b["showtime_id"],
                    "movie_title": b["movie_title"],
                    "studio_name": b["studio_name"],
                    "start_time": _to_iso(_parse_iso(b["start_time"])),
                    "seats": seat_codes,
                    "total_price": b["total_price"],
                    "status": b["status"],
                    "expires_at": _to_iso(_parse_iso(b["expires_at"])),
                    "paid_at": _to_iso(_parse_iso(b["paid_at"])) if b["paid_at"] else None,
                    "created_at": _to_iso(_parse_iso(b["created_at"])),
                }
            )
        return results
