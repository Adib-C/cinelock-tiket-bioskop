import json
import threading
import time
from typing import Any

from app.config import settings

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None


class CacheClient:
    """
    Bonus Feature: Read-through cache backed by Redis with graceful
    in-memory TTL fallback when REDIS_URL is not configured.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[float, str]] = {}
        self._redis = None
        if settings.REDIS_URL and redis_lib is not None:
            try:
                client = redis_lib.from_url(settings.REDIS_URL, socket_timeout=1)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None

    def get_json(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                raw = self._redis.get(f"cache:{key}")
                return json.loads(raw) if raw else None
            except Exception:
                pass
        now = time.time()
        with self._lock:
            entry = self._mem.get(key)
            if not entry:
                return None
            expires_at, raw = entry
            if expires_at <= now:
                self._mem.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 15) -> None:
        payload = json.dumps(value, default=str)
        if self._redis is not None:
            try:
                self._redis.setex(f"cache:{key}", ttl_seconds, payload)
                return
            except Exception:
                pass
        with self._lock:
            self._mem[key] = (time.time() + ttl_seconds, payload)

    def delete_prefix(self, prefix: str) -> None:
        if self._redis is not None:
            try:
                pattern = f"cache:{prefix}*"
                keys = list(self._redis.scan_iter(match=pattern, count=100))
                if keys:
                    self._redis.delete(*keys)
            except Exception:
                pass
        with self._lock:
            stale = [k for k in self._mem if k.startswith(prefix)]
            for k in stale:
                self._mem.pop(k, None)

    def invalidate_movies(self) -> None:
        self.delete_prefix("movies:")
        self.delete_prefix("showtimes:")

    def invalidate_showtimes(self) -> None:
        self.delete_prefix("showtimes:")


cache = CacheClient()
