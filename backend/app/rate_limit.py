import asyncio
import secrets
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
    Bonus Feature: True sliding-window rate limiter.
    - Uses Redis Sorted Set (ZREMRANGEBYSCORE + ZADD + ZCARD + EXPIRE) when
      REDIS_URL is configured and reachable, executed off the event loop via
      asyncio.to_thread.
    - Falls back cleanly to thread-safe in-memory sliding-window deque.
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

    @staticmethod
    def _extract_client_ip(request: Request) -> str:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        if forwarded_for:
            first_ip = forwarded_for.split(",")[0].strip()
            if first_ip:
                return first_ip
        return request.client.host if request.client else "unknown"

    def _allow_request_sync(self, key: str) -> tuple[bool, int]:
        now = time.time()
        window_start = now - self.window

        if self._redis is not None:
            try:
                redis_key = f"rl:sw:{key}"
                member = f"{now:.6f}:{secrets.token_hex(4)}"
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(redis_key, 0, window_start)
                pipe.zcard(redis_key)
                _, current_count = pipe.execute()
                if int(current_count) >= self.limit:
                    return False, 0
                pipe = self._redis.pipeline()
                pipe.zadd(redis_key, {member: now})
                pipe.expire(redis_key, self.window + 1)
                pipe.execute()
                remaining = max(0, self.limit - int(current_count) - 1)
                return True, remaining
            except Exception:
                pass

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
        client_ip = self._extract_client_ip(request)
        allowed, remaining = await asyncio.to_thread(self._allow_request_sync, client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Terlalu banyak permintaan. Coba lagi dalam beberapa detik."
                },
                headers={
                    "X-RateLimit-Limit": str(self.limit),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
