# CineLock — Sistem Pemesanan Tiket Bioskop (Tema A: Kursi Rebutan)

**Identitas Peserta**
- **Nama:** Muhammad Syahrel Rizky
- **NIM:** 2902699535
- **Tema:** Tema A — Tiket Bioskop (*Kursi Rebutan & Hold 10 Menit*)

CineLock adalah aplikasi web full-stack dengan pemisahan frontend dan backend melalui REST API (JSON) yang dirancang khusus untuk menyelesaikan dua tantangan nyata pada sistem pemesanan tiket:
1. **Race Condition (Kursi Rebutan):** Dua atau lebih penonton memilih kursi yang sama pada detik yang sama — tepat **satu** transaksi berhasil (`201 Created`), sementara lainnya ditolak dengan pesan jelas (`409 Conflict`).
2. **Hold 10 Menit & Auto-Release:** Kursi yang dipilih ditahan selama 10 menit. Jika tidak dibayar hingga waktu habis, kursi otomatis dilepas kembali melalui kombinasi *lazy expiration* dan *background sweeper*.

---

## Teknologi & Versi yang Dibutuhkan

- **Opsi 1 (Direkomendasikan — Docker):** Docker Desktop / Docker Engine `>= 24.0` + Docker Compose `v2`
- **Opsi 2 (Lokal Tanpa Docker):**
  - Python `3.11+`
  - Node.js `18+` atau `20+` dan npm `9+`
  - PostgreSQL `16` (opsional — mode lokal otomatis mendukung SQLite apabila `DATABASE_URL` tidak mengarah ke PostgreSQL)

**Bonus yang Diimplementasikan:**
- Docker & Docker Compose (`PostgreSQL 16`, `Redis 7`, `FastAPI`, `React + Nginx`)
- Redis-backed Rate Limiting Middleware (dengan fallback in-memory yang aman)
- CI/CD Workflow (`.github/workflows/ci.yml`)
- Dokumentasi API Interaktif (Swagger UI di `/docs` & koleksi Postman di `docs/CineLock_Postman_Collection.json`)

---

## Akun Demo (Seed Data Otomatis)

Saat aplikasi dijalankan pertama kali, migrasi SQL dan script `app/seed.py` otomatis membuat 1 Admin, 2 Penonton, 3 Film, 2 Studio (total 64 kursi), dan 4 Jadwal Tayang:

| Role | Nama | Email | Password |
| :--- | :--- | :--- | :--- |
| **ADMIN** | Admin CineLock | `admin@cinelock.id` | `admin123` |
| **VIEWER** | Budi Santoso | `budi@cinelock.id` | `budi123` |
| **VIEWER** | Siti Rahma | `siti@cinelock.id` | `siti123` |

---

## Cara Menjalankan Aplikasi

### Opsi 1: Menggunakan Docker Compose (PostgreSQL + Redis + Backend + Frontend)

```bash
docker compose up --build
```

Setelah container berjalan:
- **Frontend (React):** http://localhost:3000
- **Backend API (FastAPI):** http://localhost:8000
- **Swagger UI (Dokumentasi API):** http://localhost:8000/docs

### Opsi 2: Menjalankan Secara Lokal (Tanpa Docker)

1. **Konfigurasi Environment**
   Salin template `.env.example` menjadi `.env` (jangan pernah commit file `.env` ke repository Git):
   ```bash
   cp backend/.env.example backend/.env
   cp frontend/.env.example frontend/.env
   ```
   *(Secara default `backend/.env.example` menggunakan SQLite agar langsung jalan tanpa instalasi server database. Untuk PostgreSQL lokal, ubah `DATABASE_URL` ke kredensial PostgreSQL Anda.)*

2. **Jalankan Backend (FastAPI)**
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 8000
   ```
   *(Migrasi dan seed data berjalan otomatis saat startup, atau jalankan manual: `python -m app.seed`)*

3. **Jalankan Frontend (React + Vite)** di terminal terpisah:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Buka http://localhost:5173 di browser.

---

## Cara Menjalankan Test & Pembuktian Kasus Khusus

### 1. Automated Test Suite (RBAC, 2-User & 10-User Race Condition, Hold 10 Menit Auto-Release)
```bash
cd backend
PYTHONPATH=. python -m unittest discover -s tests -v
# atau jika pytest terpasang:
PYTHONPATH=. pytest -v
```

Test akan membuktikan:
- `test_01_rbac_viewer_blocked_from_admin_endpoints` → Penonton tidak bisa memanggil endpoint admin (`403 Forbidden`).
- `test_02_admin_can_manage_movies_studios_and_showtimes` → Admin berhasil mengelola film, studio, dan jadwal.
- `test_03_concurrent_double_booking_two_users_same_seat` → 2 request paralel untuk kursi sama → tepat **1 berhasil (`201`)** dan **1 gagal (`409 Conflict`)**.
- `test_04_high_contention_10_parallel_requests_same_seat` → 10 request paralel untuk 1 kursi → tetap tepat **1 berhasil (`201`)** dan **9 gagal (`409`)**.
- `test_05_ten_minute_hold_auto_release_after_expiration` → Setelah 10 menit berlalu tanpa bayar, kursi otomatis tersedia untuk penonton lain, dan pembayaran terlambat ditolak (`410 Gone`).

### 2. Script Pembuktian Live (Terhadap Server yang Sedang Berjalan)
Saat backend berjalan di `http://localhost:8000`, jalankan:
```bash
cd backend
python scripts/prove_race_condition.py --base-url http://localhost:8000
```

---

## Dokumentasi API

- **Swagger UI (Otomatis):** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc
- **Postman Collection:** `docs/CineLock_Postman_Collection.json`

---

## Struktur Folder

```text
cinelock-project/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI routes, CORS, lifespan sweeper
│   │   ├── config.py              # Environment loader (.env)
│   │   ├── database.py            # PostgreSQL pool + SQLite fallback + atomic tx
│   │   ├── security.py            # PBKDF2 hashing, HS256 JWT, RBAC guards
│   │   ├── rate_limit.py          # Redis / in-memory rate limiter
│   │   ├── schemas.py             # Pydantic input validation
│   │   ├── seed.py                # Seed 1 admin, 2 viewer, film, studio, jadwal
│   │   └── services/
│   │       └── booking_service.py # Core concurrency locking & 10-min expiration
│   ├── migrations/
│   │   ├── 001_init_postgres.sql  # Skema PostgreSQL + Partial Unique Index
│   │   └── 001_init_sqlite.sql    # Skema SQLite + Partial Unique Index
│   ├── scripts/
│   │   └── prove_race_condition.py
│   ├── tests/
│   │   └── test_api_and_concurrency.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── App.jsx                # UI Admin & Penonton + Denah Kursi + Countdown
│   │   ├── api.js                 # REST API client + error handler
│   │   ├── styles.css
│   │   └── main.jsx
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── .env.example
├── docs/
│   └── CineLock_Postman_Collection.json
├── .github/workflows/ci.yml
├── docker-compose.yml
├── .gitignore
└── README.md
```
