import asyncio
import contextlib
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import DatabaseIntegrityError, get_db_transaction
from app.rate_limit import RateLimitMiddleware
from app.schemas import (
    HoldSeatsRequest,
    LoginRequest,
    MovieCreate,
    RegisterRequest,
    ShowtimeCreate,
    StudioCreate,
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
    cancel_booking,
    get_showtime_seat_map,
    hold_seats,
    list_bookings,
    pay_booking,
    sweep_expired_bookings_global,
)


async def _expiration_sweeper():
    """Periodic background sweeper to release expired 10-minute holds."""
    while True:
        try:
            sweep_expired_bookings_global()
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
        "pessimistic locking + partial unique index untuk mencegah double-booking, "
        "dan pelepasan kursi otomatis setelah 10 menit."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RateLimitMiddleware)


@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "hold_duration_minutes": settings.HOLD_DURATION_MINUTES,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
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
    with get_db_transaction() as cur:
        cur.execute("SELECT * FROM movies ORDER BY id ASC")
        return {"movies": cur.fetchall()}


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
        return {"movie": cur.fetchone()}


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
        return {"movie": movie}


@app.delete("/api/movies/{movie_id}", tags=["Admin - Movies"])
def delete_movie(movie_id: int, _admin=Depends(require_admin)):
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("DELETE FROM movies WHERE id = %s", (movie_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Film tidak ditemukan.")
    return {"message": "Film berhasil dihapus."}


# ==================== STUDIOS (PUBLIC READ, ADMIN WRITE) ====================


@app.get("/api/studios", tags=["Studios"])
def list_studios():
    with get_db_transaction() as cur:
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


@app.delete("/api/studios/{studio_id}", tags=["Admin - Studios"])
def delete_studio(studio_id: int, _admin=Depends(require_admin)):
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("DELETE FROM studios WHERE id = %s", (studio_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Studio tidak ditemukan.")
    return {"message": "Studio berhasil dihapus."}


# ==================== SHOWTIMES ====================


@app.get("/api/showtimes", tags=["Showtimes"])
def list_showtimes(movie_id: int | None = None):
    with get_db_transaction(immediate_write=True) as cur:
        sweep_sql_needed = True
        if sweep_sql_needed:
            from app.services.booking_service import release_expired_bookings
            release_expired_bookings(cur)

        query = """
            SELECT st.id, st.movie_id, st.studio_id, st.start_time, st.price,
                   m.title AS movie_title, m.genre, m.duration_minutes, m.rating, m.poster_color,
                   s.name AS studio_name, (s.rows_count * s.cols_count) AS total_seats,
                   (
                       SELECT COUNT(*) FROM booking_seats bs
                       WHERE bs.showtime_id = st.id AND bs.status IN ('HELD', 'BOOKED')
                   ) AS occupied_seats
            FROM showtimes st
            JOIN movies m ON m.id = st.movie_id
            JOIN studios s ON s.id = st.studio_id
        """
        params = []
        if movie_id is not None:
            query += " WHERE st.movie_id = %s"
            params.append(movie_id)
        query += " ORDER BY st.start_time ASC"
        cur.execute(query, params if params else None)
        rows = cur.fetchall()
        for r in rows:
            r["available_seats"] = max(0, int(r["total_seats"]) - int(r["occupied_seats"]))
        return {"showtimes": rows}


@app.post("/api/showtimes", status_code=status.HTTP_201_CREATED, tags=["Admin - Showtimes"])
def create_showtime(payload: ShowtimeCreate, _admin=Depends(require_admin)):
    try:
        datetime.fromisoformat(payload.start_time.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Format start_time harus ISO-8601 yang valid (mis. 2026-12-20T19:00:00Z).",
        )
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("SELECT id FROM movies WHERE id = %s", (payload.movie_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Film tidak ditemukan.")
        cur.execute("SELECT id FROM studios WHERE id = %s", (payload.studio_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Studio tidak ditemukan.")
        cur.execute(
            """
            INSERT INTO showtimes (movie_id, studio_id, start_time, price)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (payload.movie_id, payload.studio_id, payload.start_time, payload.price),
        )
        return {"showtime": cur.fetchone()}


@app.delete("/api/showtimes/{showtime_id}", tags=["Admin - Showtimes"])
def delete_showtime(showtime_id: int, _admin=Depends(require_admin)):
    with get_db_transaction(immediate_write=True) as cur:
        cur.execute("DELETE FROM showtimes WHERE id = %s", (showtime_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Jadwal tayang tidak ditemukan.")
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
