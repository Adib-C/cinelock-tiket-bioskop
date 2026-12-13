import contextlib
import sqlite3
import threading
from pathlib import Path
from typing import Any, Generator

from app.config import BASE_DIR, settings

try:
    import psycopg2
    import psycopg2.extras
    from psycopg2.pool import ThreadedConnectionPool
except ImportError:  # pragma: no cover - optional when running local SQLite mode
    psycopg2 = None
    ThreadedConnectionPool = None


class DatabaseIntegrityError(Exception):
    """Unified integrity error across PostgreSQL and SQLite."""


def is_postgres() -> bool:
    return settings.DATABASE_URL.startswith(("postgresql://", "postgres://"))


_pg_pool = None
_pg_pool_lock = threading.Lock()
_sqlite_write_lock = threading.RLock()


def _get_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pg_pool_lock:
            if _pg_pool is None:
                if psycopg2 is None:
                    raise RuntimeError(
                        "psycopg2-binary is required for PostgreSQL DATABASE_URL."
                    )
                _pg_pool = ThreadedConnectionPool(
                    minconn=2, maxconn=20, dsn=settings.DATABASE_URL
                )
    return _pg_pool


def _sqlite_path() -> str:
    url = settings.DATABASE_URL
    if url.startswith("sqlite:///"):
        return url[len("sqlite:///") :]
    return str(BASE_DIR / "cinelock.db")


class DBCursorWrapper:
    """Thin wrapper normalizing placeholder syntax (%s vs ?) and dict rows."""

    def __init__(self, conn: Any, pg: bool):
        self._conn = conn
        self._pg = pg
        if pg:
            self._cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        else:
            self._cur = conn.cursor()

    def _adapt(self, sql: str) -> str:
        if self._pg:
            return sql
        return sql.replace("%s", "?")

    def execute(self, sql: str, params: tuple | list | None = None) -> "DBCursorWrapper":
        adapted = self._adapt(sql)
        try:
            if params is None:
                self._cur.execute(adapted)
            else:
                self._cur.execute(adapted, tuple(params))
        except Exception as exc:
            if isinstance(exc, sqlite3.IntegrityError) or (
                psycopg2 is not None and isinstance(exc, psycopg2.IntegrityError)
            ):
                raise DatabaseIntegrityError(str(exc)) from exc
            raise
        return self

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cur.fetchone()
        if row is None:
            return None
        return dict(row)

    def fetchall(self) -> list[dict[str, Any]]:
        rows = self._cur.fetchall()
        return [dict(r) for r in rows]

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def close(self) -> None:
        self._cur.close()


@contextlib.contextmanager
def get_db_transaction(
    immediate_write: bool = False,
) -> Generator[DBCursorWrapper, None, None]:
    """
    Context manager providing an atomic database transaction.
    - PostgreSQL: uses connection pool with explicit COMMIT/ROLLBACK.
    - SQLite: uses WAL mode + busy_timeout + BEGIN IMMEDIATE for write transactions.
    """
    if is_postgres():
        pool = _get_pg_pool()
        conn = pool.getconn()
        conn.autocommit = False
        cur = DBCursorWrapper(conn, pg=True)
        try:
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
            pool.putconn(conn)
    else:
        db_path = _sqlite_path()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        lock_ctx = _sqlite_write_lock if immediate_write else contextlib.nullcontext()
        with lock_ctx:
            conn = sqlite3.connect(db_path, timeout=30.0, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA busy_timeout = 10000;")
            cur = DBCursorWrapper(conn, pg=False)
            try:
                conn.execute("BEGIN IMMEDIATE;" if immediate_write else "BEGIN;")
                yield cur
                conn.execute("COMMIT;")
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                cur.close()
                conn.close()


def run_migrations() -> None:
    """Apply SQL schema migration for the active database engine."""
    migrations_dir = BASE_DIR / "migrations"
    if is_postgres():
        sql_file = migrations_dir / "001_init_postgres.sql"
        sql = sql_file.read_text(encoding="utf-8")
        with get_db_transaction(immediate_write=True) as cur:
            cur.execute(sql)
    else:
        sql_file = migrations_dir / "001_init_sqlite.sql"
        sql = sql_file.read_text(encoding="utf-8")
        db_path = _sqlite_path()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with _sqlite_write_lock:
            conn = sqlite3.connect(db_path, timeout=30.0)
            try:
                conn.executescript(sql)
                conn.commit()
            finally:
                conn.close()
