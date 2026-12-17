"""
Standalone live race-condition proof script for CineLock.
Uses threading.Barrier(2) to guarantee both concurrent requests fire at the exact same instant.
Usage:
    python scripts/prove_race_condition.py --base-url http://localhost:8000
"""

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx


def login(base_url: str, email: str, password: str) -> str:
    r = httpx.post(
        f"{base_url}/api/auth/login",
        json={"email": email, "password": password},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def main():
    parser = argparse.ArgumentParser(
        description="Prove concurrent seat-booking protection against a live CineLock server."
    )
    parser.add_argument(
        "--base-url", default="http://localhost:8000", help="Backend API base URL"
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    print(f"=== CineLock Race Condition Proof ({base}) ===")
    budi_token = login(base, "budi@cinelock.id", "budi123")
    siti_token = login(base, "siti@cinelock.id", "siti123")

    showtimes = httpx.get(f"{base}/api/showtimes", timeout=10).json()["showtimes"]
    showtime_id = showtimes[0]["id"]
    seat_map = httpx.get(
        f"{base}/api/showtimes/{showtime_id}/seats",
        headers={"Authorization": f"Bearer {budi_token}"},
        timeout=10,
    ).json()
    available = [s for s in seat_map["seats"] if s["status"] == "AVAILABLE"]
    if not available:
        print("Semua kursi pada jadwal pertama sudah terisi. Pilih jadwal lain atau reset seed.")
        return

    seat = available[0]
    print(f"Target Showtime ID: {showtime_id} | Target Seat: {seat['seat_code']} (ID: {seat['id']})")
    print("Menyelaraskan 2 thread dengan Barrier(2), lalu mengirim request HOLD bersamaan...\n")

    start_barrier = threading.Barrier(2)

    def send_hold(name: str, token: str):
        with httpx.Client(timeout=10) as client:
            start_barrier.wait()
            resp = client.post(
                f"{base}/api/bookings/hold",
                headers={"Authorization": f"Bearer {token}"},
                json={"showtime_id": showtime_id, "seat_ids": [seat["id"]]},
            )
            return name, resp.status_code, resp.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_budi = pool.submit(send_hold, "Budi", budi_token)
        f_siti = pool.submit(send_hold, "Siti", siti_token)
        results = [f_budi.result(), f_siti.result()]

    for name, code, body in results:
        print(f"[{name}] HTTP {code} -> {body}")

    codes = sorted(r[1] for r in results)
    assert codes == [201, 409], f"FAILED: expected [201, 409], got {codes}"
    print("\nHASIL VERIFIKASI: PASS! Tepat 1 penonton berhasil (201) dan 1 penonton ditolak (409 Conflict).")


if __name__ == "__main__":
    main()
