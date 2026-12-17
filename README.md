# CineLock — Sistem Pemesanan Tiket Bioskop (Tema A: Kursi Rebutan)

**Kelompok 2**
- **Anggota 1:** Muhammad Syahrel Rizky (`2902699535`)
- **Anggota 2:** Muhammad Adib Diponegoro (`2902717916`)
- **Anggota 3:** Aryasatya Anugra Suryono (`2902711894`)
- **Anggota 4:** Daffa Syakib Putra Hendira (`2902698601`)
- **Tema:** Tema A — Tiket Bioskop (*Kursi Rebutan & Hold 10 Menit*)
- **Repository Git:** https://github.com/Adib-C/cinelock-tiket-bioskop

CineLock adalah aplikasi web full-stack dengan pemisahan frontend dan backend melalui REST API (JSON) yang dirancang untuk menyelesaikan dua tantangan nyata pada sistem pemesanan tiket:
1. **Race Condition (Kursi Rebutan):** Dua atau lebih penonton memilih kursi yang sama pada detik yang sama — tepat **satu** transaksi berhasil (`201 Created`), sementara lainnya ditolak dengan pesan jelas (`409 Conflict`). Dilindungi 3 lapis: transaksi ACID, fine-grained advisory lock per `(showtime_id, seat_id)` dalam urutan deterministik anti-deadlock, dan **Partial Unique Index** (`uq_active_showtime_seat`) di level database.
2. **Hold 10 Menit & Auto-Release:** Kursi yang dipilih ditahan selama 10 menit. Jika tidak dibayar hingga waktu habis, kursi otomatis dilepas kembali melalui kombinasi **pure read-only expiration filter**, **lazy expiration** saat write, dan **background sweeper** (`FOR UPDATE SKIP LOCKED`) tiap 30 detik.

---

## Teknologi & Versi yang Dibutuhkan

- **Opsi 1 (Direkomendasikan — Docker):** Docker Desktop / Docker Engine `>= 24.0` + Docker Compose `v2`
- **Opsi 2 (Lokal Tanpa Docker):**
  - Python `3.11 – 3.14`
  - Node.js `18+` atau `20+` dan npm `9+`
  - PostgreSQL `16` (opsional — mode lokal otomatis mendukung SQLite apabila `DATABASE_URL` tidak mengarah ke PostgreSQL)

**Bonus yang Diimplementasikan:**
- Docker & Docker Compose (`PostgreSQL 16`, `Redis 7`, `FastAPI`, `React + Nginx`) tanpa secret hardcoded
- **Redis Cache** (read-through cache untuk `/api/movies` & `/api/showtimes` dengan invalidasi otomatis + fallback in-memory)
- **Redis Sliding-Window Rate Limiter** (Sorted Set `ZREMRANGEBYSCORE/ZADD/ZCARD` non-blocking via `asyncio.to_thread` + fallback in-memory)
- **CI/CD Workflow** (`.github/workflows/ci.yml` menguji SQLite mode, PostgreSQL 16 + Redis 7 mode, dan React production build)
- Dokumentasi API Interaktif (Swagger UI di `/docs` & koleksi Postman di `docs/CineLock_Postman_Collection.json`)

---

## Akun Demo (Seed Data Otomatis)

Saat aplikasi dijalankan pertama kali, migrasi SQL dan script `app/seed.py` otomatis membuat 1 Admin, 2 Penonton, 3 Film, 2 Studio (Studio 1: `5x8 = 40 kursi`, Studio 2: `4x6 = 24 kursi`, total 64 kursi), dan 4 Jadwal Tayang:

| Role | Nama | Email | Password |
| :--- | :--- | :--- | :--- |
| **ADMIN** | Admin CineLock | `admin@cinelock.id` | `admin123` |
| **VIEWER** | Budi Santoso | `budi@cinelock.id` | `budi123` |
| **VIEWER** | Siti Rahma | `siti@cinelock.id` | `siti123` |

---

## Cara Menjalankan Aplikasi

### Opsi 1: Menggunakan Docker Compose (PostgreSQL + Redis + Backend + Frontend)

1. **Siapkan file `.env` di root repository** (jangan pernah commit `.env` ke Git; sertakan hanya di file ZIP pengumpulan):
   ```bash
   cp .env.example .env
   ```
   Edit `.env` dan isi nilai `POSTGRES_PASSWORD` serta `JWT_SECRET` (minimal 16 karakter acak).

2. **Jalankan seluruh stack:**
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

### 1. Automated Test Suite (10 Skenario Lengkap)
```bash
cd backend
# macOS / Linux:
PYTHONPATH=. pytest -v
# Windows PowerShell:
$env:PYTHONPATH="."; pytest -v
```

Test membuktikan:
- `test_01_rbac_viewer_blocked_from_admin_endpoints` → Penonton ditolak saat mengakses endpoint admin (`403 Forbidden`).
- `test_02_admin_can_manage_movies_studios_and_showtimes` → Admin mengelola film, studio (auto-generate kursi), dan jadwal.
- `test_03_concurrent_double_booking_two_users_same_seat` → 2 request paralel (diselaraskan dengan `Barrier(2)`) → tepat **1 berhasil (`201`)** dan **1 gagal (`409 Conflict`)**.
- `test_04_high_contention_10_parallel_requests_same_seat` → 10 request paralel (`Barrier(10)`) untuk 1 kursi → tetap tepat **1 berhasil (`201`)** dan **9 gagal (`409`)**.
- `test_05_ten_minute_hold_auto_release_after_expiration` → Setelah 10 menit berlalu tanpa bayar, kursi otomatis tersedia kembali dan pembayaran terlambat ditolak (`410 Gone`).
- `test_06_multi_seat_partial_overlap_atomic` → Budi pesan `[A, B]` dan Siti pesan `[B, C]` serentak → transaksi atomik penuh, tepat 1 menang dan tidak ada kursi yang terkunci sebagian.
- `test_07_cancel_cross_user_forbidden_and_idempotent_pay` → Isolasi antar user (`403`), pembatalan melepas kursi, dan klik bayar 2x aman (idempotent `200`).
- `test_08_business_guards_auth_overlap_delete_protection_and_anti_hoarding` → Cek `401`, tolak jadwal masa lalu (`422`), tolak bentrok jadwal studio (`409`), batas anti-hoarding hold per user (`409`), dan proteksi hapus film/studio/jadwal yang punya tiket lunas (`409`).
- `test_09_admin_update_endpoints` → Admin CRUD Update untuk Film, Studio, dan Jadwal Tayang.
- `test_10_cors_headers_present_on_api_responses` → Memastikan header CORS dan RateLimit terpasang pada urutan middleware yang benar.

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
cinelock-tiket-bioskop/
├── .env.example                       # Template environment Docker (tanpa secret)
├── .github/workflows/ci.yml           # CI: SQLite + PostgreSQL 16 + Redis 7 + Vite Build
├── docker-compose.yml                 # Stack PostgreSQL, Redis, FastAPI, React+Nginx
├── backend/
│   ├── app/
│   │   ├── main.py                    # FastAPI routes, business guards, CORS/RateLimit order
│   │   ├── config.py                  # Fail-fast production secret & env loader
│   │   ├── cache.py                   # Redis read-through cache + in-memory fallback
│   │   ├── database.py                # PostgreSQL pool + SQLite fallback + atomic tx
│   │   ├── security.py                # PBKDF2 hashing, strict HS256 JWT, RBAC guards
│   │   ├── rate_limit.py              # Non-blocking Redis sliding-window rate limiter
│   │   ├── schemas.py                 # Pydantic validation (Create & Update)
│   │   ├── seed.py                    # Seed 1 admin, 2 viewer, 3 film, 2 studio, 4 jadwal
│   │   └── services/
│   │       └── booking_service.py     # Per-(showtime, seat) advisory lock, batch query, hold 10m
│   ├── migrations/
│   │   ├── 001_init_postgres.sql      # Skema PostgreSQL + Partial Unique Index
│   │   └── 001_init_sqlite.sql        # Skema SQLite + Partial Unique Index
│   ├── scripts/
│   │   └── prove_race_condition.py    # Live Barrier(2) race-condition proof
│   ├── tests/
│   │   └── test_api_and_concurrency.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── App.jsx                    # Orchestrator aplikasi (Auth, Nav, Alerts)
│   │   ├── api.js                     # REST API client (Create/Read/Update/Delete)
│   │   ├── utils/format.js            # Helper format Rupiah & tanggal
│   │   ├── components/
│   │   │   ├── AuthView.jsx           # Login, Register, Akun Demo
│   │   │   ├── CountdownTimer.jsx     # Timer 10 menit (strict single-fire onExpire)
│   │   │   ├── ShowtimeSeatView.jsx   # Jadwal & Denah Kursi (auto-refresh 10 detik)
│   │   │   ├── MyTicketsView.jsx      # Tiket Saya (Bayar & Batal)
│   │   │   └── AdminPanel.jsx         # Admin CRUD Lengkap + Konfirmasi Hapus
│   │   ├── styles.css
│   │   └── main.jsx
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── .env.example
├── docs/
│   └── CineLock_Postman_Collection.json
└── README.md
```
