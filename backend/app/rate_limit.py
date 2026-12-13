import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

try:
    import redis as redis_lib
except ImportError:  
    redis_lib = None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Bonus Feature: Sliding-window rate limiter.
    Uses Redis when REDIS_URL is configured and reachable; otherwise falls back
    cleanly to thread-safe in-memory rate limiting.
    """

    def __init__(self, app, max_requests_per_minute: int | None = None):
        super().__init__(app)
        self.limit = max_requests_per_minute or settings.RATE_LIMIT_PER_MINUTE
        self.window = 60
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._redis = None
        if settings.REDIS_URL and redis_lib is not None:
            try:
                client = redis_lib.from_url(settings.REDIS_URL, socket_timeout=1)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None

    def _allow_request(self, key: str) -> tuple[bool, int]:
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                redis_key = f"rl:{key}:{int(time.time() // self.window)}"
                pipe.incr(redis_key)
                pipe.expire(redis_key, self.window)
                count, _ = pipe.execute()
                remaining = max(0, self.limit - int(count))
                return int(count) <= self.limit, remaining
            except Exception:
                pass

        now = time.time()
        with self._lock:
            q = self._buckets[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, 0
            q.append(now)
            return True, self.limit - len(q)

    async def dispatch(self, request: Request, call_next):
        if request.url.path in ("/health", "/docs", "/openapi.json", "/redoc"):
            return await call_next(request)
        client_ip = request.client.host if request.client else "unknown"
        allowed, remaining = self._allow_request(client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Terlalu banyak permintaan. Coba lagi dalam beberapa detik."
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
