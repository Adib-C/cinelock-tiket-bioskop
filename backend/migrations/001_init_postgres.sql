-- CineLock PostgreSQL Migration (001_init_postgres.sql)
-- Tema A: Tiket Bioskop (Kursi Rebutan & Hold 10 Menit)

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(160) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('ADMIN', 'VIEWER')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS movies (
    id SERIAL PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    genre VARCHAR(80) NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    rating VARCHAR(20) NOT NULL DEFAULT 'PG-13',
    synopsis TEXT NOT NULL DEFAULT '',
    poster_color VARCHAR(20) NOT NULL DEFAULT '#1E3A5F',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS studios (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    rows_count INTEGER NOT NULL CHECK (rows_count BETWEEN 1 AND 12),
    cols_count INTEGER NOT NULL CHECK (cols_count BETWEEN 1 AND 16),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS seats (
    id SERIAL PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES studios(id) ON DELETE CASCADE,
    row_label VARCHAR(5) NOT NULL,
    seat_number INTEGER NOT NULL,
    seat_code VARCHAR(10) NOT NULL,
    UNIQUE (studio_id, seat_code)
);

CREATE TABLE IF NOT EXISTS showtimes (
    id SERIAL PRIMARY KEY,
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    studio_id INTEGER NOT NULL REFERENCES studios(id) ON DELETE CASCADE,
    start_time TIMESTAMPTZ NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS bookings (
    id SERIAL PRIMARY KEY,
    booking_code VARCHAR(32) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    showtime_id INTEGER NOT NULL REFERENCES showtimes(id) ON DELETE CASCADE,
    total_price INTEGER NOT NULL CHECK (total_price >= 0),
    status VARCHAR(20) NOT NULL CHECK (status IN ('PENDING', 'PAID', 'EXPIRED', 'CANCELLED')),
    expires_at TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS booking_seats (
    id SERIAL PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    showtime_id INTEGER NOT NULL REFERENCES showtimes(id) ON DELETE CASCADE,
    seat_id INTEGER NOT NULL REFERENCES seats(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL CHECK (status IN ('HELD', 'BOOKED', 'RELEASED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- CRITICAL CONCURRENCY GUARD (Last Line of Defense):
-- Guarantees at the database engine level that a seat in a showtime
-- can NEVER be actively HELD or BOOKED by two bookings simultaneously.
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_showtime_seat
    ON booking_seats (showtime_id, seat_id)
    WHERE status IN ('HELD', 'BOOKED');

CREATE INDEX IF NOT EXISTS idx_bookings_status_expires
    ON bookings (status, expires_at);

CREATE INDEX IF NOT EXISTS idx_booking_seats_showtime
    ON booking_seats (showtime_id, status);
