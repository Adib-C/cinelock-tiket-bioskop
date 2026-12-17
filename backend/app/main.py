import asyncio
import contextlib
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.cache import cache
from app.config import settings
from app.database import DatabaseIntegrityError, get_db_transaction
from app.rate_limit import RateLimitMiddleware
from app.schemas import (
    HoldSeatsRequest,
    LoginRequest,
    MovieCreate,
    RegisterRequest,
    ShowtimeCreate,
    ShowtimeUpdate,
    StudioCreate,
    StudioUpdate,
)
from app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)
from app.seed import _generate_studio_seats, seed_database
from app.services.booking_service import (
    _parse_iso,
    _to_iso,
    _utc_now,
    cancel_booking,
    get_showtime_seat_map,
    hold_seats,
    list_bookings,
    pay_booking,
    sweep_expired_bookings_global,
)

TURNOVER_BUFFER_MINUTES = 15


def _parse_and_validate_future_time(raw_iso: str) -> datetime:
    try:
        parsed = _parse_iso(raw_iso)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Format start_time harus ISO-8601 yang valid (mis. 2026-12-20T19:00:00Z).",
        )
    if parsed <= _utc_now():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Waktu tayang harus berada di masa depan.",
        )
    return parsed


def _check_studio_schedule_conflict(
    cur,
    studio_id: int,
    new_start: datetime,
    new_duration_minutes: int,
    exclude_showtime_id: int | None = None,
) -> None:
    new_end = new_start + timedelta(minutes=new_duration_minutes + TURNOVER_BUFFER_MINUTES)
    sql = """
        SELECT st.id, st.start_time, m.title AS movie_title, m.duration_minutes
        FROM showtimes st
        JOIN movies m ON m.id = st.movie_id
        WHERE st.studio_id = %s
    """
    params: list = [studio_id]
    if exclude_showtime_id is not None:
        sql += " AND st.id != %s"
        params.append(exclude_showtime_id)
    cur.execute(sql, params)
    for row in cur.fetchall():
        existing_start = _parse_iso(row["start_time"])
        existing_end = existing_start + timedelta(
            minutes=int(row["duration_minutes"]) + TURNOVER_BUFFER_MINUTES
        )
        if new_start < existing_end and existing_start < new_end:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Jadwal bentrok dengan film '{row['movie_title']}' di studio yang sama "
                    f"(termasuk jeda pembersihan studio {TURNOVER_BUFFER_MINUTES} menit)."
                ),
            )


async def _expiration_sweeper():
    """Periodic background sweeper to release expired 10-minute holds."""
    while True:
        try:
            await asyncio.to_thread(sweep_expired_bookings_global)
        except Exception:
            pass
        await asyncio.sleep(30)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_database()
    sweeper_task = asyncio.create_task(_expiration_sweeper())
    try:
        yield
    finally:
        sweeper_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweeper_task


app = FastAPI(
    title="CineLock — Sistem Tiket Bioskop API",
    description=(
        "REST API untuk Tema A (Tiket Bioskop: Kursi Rebutan & Hold 10 Menit). "
        "Dilengkapi autentikasi JWT berbasis role (ADMIN & VIEWER), "
        "per-(showtime, seat) advisory locking + partial unique index untuk mencegah double-booking, "
        "Redis caching & sliding-window rate limiting, dan pelepasan kursi otomatis setelah 10 menit."
    ),
    version="1.1.0",
    lifespan=lifespan,
)

# Register RateLimitMiddleware BEFORE CORSMiddleware so CORSMiddleware is outermost.
# This ensures even HTTP 429 responses include valid Access-Control-Allow-Origin headers.
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "hold_duration_minutes": settings.HOLD_DURATION_MINUTES,
        "timestamp": _to_iso(_utc_now()),
    }


# ==================== AUTHENTICATION ====================


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register(payload: RegisterRequest):
    try:
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash, role)
                VALUES (%s, %s, %s, 'VIEWER')
                RETURNING id, name, email, role
                """,
                (payload.name.strip(), payload.email, hash_password(payload.password)),
            )
            user = cur.fetchone()
    except DatabaseIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email sudah terdaftar. Silakan gunakan email lain atau login.",
        )
    token = create_access_token(user["id"], user["email"], user["name"], user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/login", tags=["Auth"])
def login(payload: LoginRequest):
    email = payload.email.strip().lower()
    with get_db_transaction() as cur:
        cur.execute(
            "SELECT id, name, email, password_hash, role FROM users WHERE email = %s",
            (email,),
        )
        user = cur.fetchone()
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah.",
        )
    token = create_access_token(user["id"], user["email"], user["name"], user["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
        },
    }


@app.get("/api/auth/me", tags=["Auth"])
def get_me(user=Depends(get_current_user)):
    return {"user": user}


# ==================== MOVIES (PUBLIC READ, ADMIN WRITE) ====================


@app.get("/api/movies", tags=["Movies"])
def list_movies():
    cached = cache.get_json("movies:all")
    if cached is not None:
        return {"movies": cached}
    with get_db_transaction(immediate_write=False) as cur:
        cur.execute("SELECT * FROM movies ORDER BY id ASC")
        movies = cur.fetchall()
    cache.set_json("movies:all", movies, ttl_seconds=60)
    return {"movies": movies}


@app.post("/api/movies", status_code=status.HTTP_201_CREATED, tags=["Admin - Movies"])
def create_movie(payload: MovieCreate, _admin=Depends(require_admin)):
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            INSERT INTO movies (title, genre, duration_minutes, rating, synopsis, poster_color)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                payload.title.strip(),
                payload.genre.strip(),
                payload.duration_minutes,
                payload.rating.strip(),
                payload.synopsis.strip(),
                payload.poster_color.strip(),
            ),
        )
        movie = cur.fetchone()
    cache.invalidate_movies()
    return {"movie": movie}


@app.put("/api/movies/{movie_id}", tags=["Admin - Movies"])
def update_movie(movie_id: int, payload: MovieCreate, _admin=Depends(require_admin)):
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            UPDATE movies
            SET title = %s, genre = %s, duration_minutes = %s, rating = %s, synopsis = %s, poster_color = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                payload.title.strip(),
                payload.genre.strip(),
                payload.duration_minutes,
                payload.rating.strip(),
                payload.synopsis.strip(),
                payload.poster_color.strip(),
                movie_id,
            ),
        )
        movie = cur.fetchone()
        if not movie:
            raise HTTPException(status_code=404, detail="Film tidak ditemukan.")
    cache.invalidate_movies()
    return {"movie": movie}


@app.delete("/api/movies/{movie_id}", tags=["Admin - Movies"])
def delete_movie(movie_id: int, _admin=Depends(require_admin)):
    now_iso = _to_iso(_utc_now())
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM bookings b
            JOIN showtimes st ON st.id = b.showtime_id
            WHERE st.movie_id = %s
              AND (b.status = 'PAID' OR (b.status = 'PENDING' AND b.expires_at > %s))
            """,
            (movie_id, now_iso),
        )
        if int(cur.fetchone()["cnt"]) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Film tidak dapat dihapus karena masih memiliki tiket lunas atau pesanan aktif.",
            )
        cur.execute("DELETE FROM movies WHERE id = %s", (movie_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Film tidak ditemukan.")
    cache.invalidate_movies()
    return {"message": "Film berhasil dihapus."}


# ==================== STUDIOS (PUBLIC READ, ADMIN WRITE) ====================


@app.get("/api/studios", tags=["Studios"])
def list_studios():
    with get_db_transaction(immediate_write=False) as cur:
        cur.execute(
            """
            SELECT s.*, (s.rows_count * s.cols_count) AS capacity
            FROM studios s
            ORDER BY s.id ASC
            """
        )
        return {"studios": cur.fetchall()}


@app.post("/api/studios", status_code=status.HTTP_201_CREATED, tags=["Admin - Studios"])
def create_studio(payload: StudioCreate, _admin=Depends(require_admin)):
    try:
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(
                """
                INSERT INTO studios (name, rows_count, cols_count)
                VALUES (%s, %s, %s)
                RETURNING *
                """,
                (payload.name.strip(), payload.rows_count, payload.cols_count),
            )
            studio = cur.fetchone()
            _generate_studio_seats(cur, studio["id"], payload.rows_count, payload.cols_count)
            studio["capacity"] = payload.rows_count * payload.cols_count
            return {"studio": studio}
    except DatabaseIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama studio sudah digunakan. Pilih nama studio lain.",
        )


@app.put("/api/studios/{studio_id}", tags=["Admin - Studios"])
def update_studio(studio_id: int, payload: StudioUpdate, _admin=Depends(require_admin)):
    try:
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(
                """
                UPDATE studios
                SET name = %s
                WHERE id = %s
                RETURNING *, (rows_count * cols_count) AS capacity
                """,
                (payload.name.strip(), studio_id),
            )
            studio = cur.fetchone()
            if not studio:
                raise HTTPException(status_code=404, detail="Studio tidak ditemukan.")
        cache.invalidate_showtimes()
        return {"studio": studio}
    except DatabaseIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama studio sudah digunakan. Pilih nama studio lain.",
        )


@app.delete("/api/studios/{studio_id}", tags=["Admin - Studios"])
def delete_studio(studio_id: int, _admin=Depends(require_admin)):
    now_iso = _to_iso(_utc_now())
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM bookings b
            JOIN showtimes st ON st.id = b.showtime_id
            WHERE st.studio_id = %s
              AND (b.status = 'PAID' OR (b.status = 'PENDING' AND b.expires_at > %s))
            """,
            (studio_id, now_iso),
        )
        if int(cur.fetchone()["cnt"]) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Studio tidak dapat dihapus karena masih memiliki tiket lunas atau pesanan aktif.",
            )
        cur.execute("DELETE FROM studios WHERE id = %s", (studio_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Studio tidak ditemukan.")
    cache.invalidate_showtimes()
    return {"message": "Studio berhasil dihapus."}


# ==================== SHOWTIMES ====================


@app.get("/api/showtimes", tags=["Showtimes"])
def list_showtimes(movie_id: int | None = None):
    cache_key = f"showtimes:movie={movie_id if movie_id is not None else 'all'}"
    cached = cache.get_json(cache_key)
    if cached is not None:
        return {"showtimes": cached}

    now_iso = _to_iso(_utc_now())
    with get_db_transaction(immediate_write=False) as cur:
        query = """
            SELECT st.id, st.movie_id, st.studio_id, st.start_time, st.price,
                   m.title AS movie_title, m.genre, m.duration_minutes, m.rating, m.poster_color,
                   s.name AS studio_name, (s.rows_count * s.cols_count) AS total_seats,
                   (
                       SELECT COUNT(*)
                       FROM booking_seats bs
                       JOIN bookings b ON b.id = bs.booking_id
                       WHERE bs.showtime_id = st.id
                         AND (
                             bs.status = 'BOOKED'
                             OR (bs.status = 'HELD' AND b.expires_at > %s)
                         )
                   ) AS occupied_seats
            FROM showtimes st
            JOIN movies m ON m.id = st.movie_id
            JOIN studios s ON s.id = st.studio_id
        """
        params: list = [now_iso]
        if movie_id is not None:
            query += " WHERE st.movie_id = %s"
            params.append(movie_id)
        query += " ORDER BY st.start_time ASC"
        cur.execute(query, params)
        rows = cur.fetchall()
        for r in rows:
            r["start_time"] = _to_iso(_parse_iso(r["start_time"]))
            r["available_seats"] = max(0, int(r["total_seats"]) - int(r["occupied_seats"]))
    cache.set_json(cache_key, rows, ttl_seconds=10)
    return {"showtimes": rows}


@app.post("/api/showtimes", status_code=status.HTTP_201_CREATED, tags=["Admin - Showtimes"])
def create_showtime(payload: ShowtimeCreate, _admin=Depends(require_admin)):
    parsed_start = _parse_and_validate_future_time(payload.start_time)
    normalized_start = _to_iso(parsed_start)

    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("SELECT id, duration_minutes FROM movies WHERE id = %s", (payload.movie_id,))
        movie = cur.fetchone()
        if not movie:
            raise HTTPException(status_code=404, detail="Film tidak ditemukan.")
        cur.execute("SELECT id FROM studios WHERE id = %s", (payload.studio_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Studio tidak ditemukan.")

        _check_studio_schedule_conflict(
            cur,
            studio_id=payload.studio_id,
            new_start=parsed_start,
            new_duration_minutes=int(movie["duration_minutes"]),
        )

        cur.execute(
            """
            INSERT INTO showtimes (movie_id, studio_id, start_time, price)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (payload.movie_id, payload.studio_id, normalized_start, payload.price),
        )
        showtime = cur.fetchone()
    cache.invalidate_showtimes()
    return {"showtime": showtime}


@app.put("/api/showtimes/{showtime_id}", tags=["Admin - Showtimes"])
def update_showtime(showtime_id: int, payload: ShowtimeUpdate, _admin=Depends(require_admin)):
    parsed_start = _parse_and_validate_future_time(payload.start_time)
    normalized_start = _to_iso(parsed_start)

    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            SELECT st.id, st.studio_id, m.duration_minutes
            FROM showtimes st
            JOIN movies m ON m.id = st.movie_id
            WHERE st.id = %s
            """,
            (showtime_id,),
        )
        existing = cur.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Jadwal tayang tidak ditemukan.")

        _check_studio_schedule_conflict(
            cur,
            studio_id=existing["studio_id"],
            new_start=parsed_start,
            new_duration_minutes=int(existing["duration_minutes"]),
            exclude_showtime_id=showtime_id,
        )

        cur.execute(
            """
            UPDATE showtimes
            SET start_time = %s, price = %s
            WHERE id = %s
            RETURNING *
            """,
            (normalized_start, payload.price, showtime_id),
        )
        showtime = cur.fetchone()
    cache.invalidate_showtimes()
    return {"showtime": showtime}


@app.delete("/api/showtimes/{showtime_id}", tags=["Admin - Showtimes"])
def delete_showtime(showtime_id: int, _admin=Depends(require_admin)):
    now_iso = _to_iso(_utc_now())
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM bookings
            WHERE showtime_id = %s
              AND (status = 'PAID' OR (status = 'PENDING' AND expires_at > %s))
            """,
            (showtime_id, now_iso),
        )
        if int(cur.fetchone()["cnt"]) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Jadwal tayang tidak dapat dihapus karena masih memiliki tiket lunas atau pesanan aktif.",
            )
        cur.execute("DELETE FROM showtimes WHERE id = %s", (showtime_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Jadwal tayang tidak ditemukan.")
    cache.invalidate_showtimes()
    return {"message": "Jadwal tayang berhasil dihapus."}


@app.get("/api/showtimes/{showtime_id}/seats", tags=["Showtimes"])
def showtime_seats(showtime_id: int, user=Depends(get_current_user)):
    return get_showtime_seat_map(showtime_id, user["id"])


# ==================== BOOKINGS & TICKETS ====================


@app.post("/api/bookings/hold", status_code=status.HTTP_201_CREATED, tags=["Bookings"])
def create_seat_hold(payload: HoldSeatsRequest, user=Depends(get_current_user)):
    return hold_seats(user["id"], payload.showtime_id, payload.seat_ids)


@app.post("/api/bookings/{booking_id}/pay", tags=["Bookings"])
def confirm_payment(booking_id: int, user=Depends(get_current_user)):
    return pay_booking(user["id"], booking_id)


@app.post("/api/bookings/{booking_id}/cancel", tags=["Bookings"])
def cancel_seat_hold(booking_id: int, user=Depends(get_current_user)):
    return cancel_booking(user["id"], booking_id)


@app.get("/api/bookings/me", tags=["Bookings"])
def my_tickets(user=Depends(get_current_user)):
    return {"bookings": list_bookings(user_id=user["id"])}


@app.get("/api/admin/bookings", tags=["Admin - Bookings"])
def all_bookings(_admin=Depends(require_admin)):
    return {"bookings": list_bookings(user_id=None)}
