import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

_env_path = BASE_DIR / ".env"
if _env_path.exists():
    for raw_line in _env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

_INSECURE_PLACEHOLDERS = {
    "",
    "CHANGE_ME_TO_A_LONG_RANDOM_SECRET",
    "CHANGE_ME_TO_A_LONG_RANDOM_64_CHAR_SECRET",
}


def _resolve_jwt_secret(app_env: str) -> str:
    raw = os.getenv("JWT_SECRET", "").strip()
    if app_env.lower() == "production":
        if raw in _INSECURE_PLACEHOLDERS or len(raw) < 16:
            raise RuntimeError(
                "JWT_SECRET must be set to a strong secret (>= 16 chars) in production."
            )
        return raw
    # In local dev/test without .env, generate an ephemeral per-process secret
    # instead of committing any hardcoded static key into Git.
    if raw in _INSECURE_PLACEHOLDERS:
        return secrets.token_hex(32)
    return raw


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "CineLock API")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(BASE_DIR / 'cinelock.db').as_posix()}",
    )
    REDIS_URL: str = os.getenv("REDIS_URL", "")
    JWT_SECRET: str = _resolve_jwt_secret(APP_ENV)
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    HOLD_DURATION_MINUTES: int = int(os.getenv("HOLD_DURATION_MINUTES", "10"))
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    MAX_ACTIVE_HOLDS_PER_USER: int = int(os.getenv("MAX_ACTIVE_HOLDS_PER_USER", "2"))
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]


settings = Settings()
