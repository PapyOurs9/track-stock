"""
database/db_client.py
Query helpers built on the SQLAlchemy pool.

All database access goes through these four functions.
No raw pyodbc connections are opened anywhere else in the codebase.

execute_query()      → SELECT  → list[dict]
execute_non_query()  → INSERT/UPDATE/DELETE → int (rowcount)
execute_many()       → bulk INSERT/UPDATE   → int (rowcount)
health_check()       → connectivity test    → bool
"""

from __future__ import annotations
from contextlib import contextmanager
from sqlalchemy import text
from loguru import logger
from database.engine import get_engine


# ── Context manager ──────────────────────────────────────────────────────────

@contextmanager
def _connection():
    """
    Yield a SQLAlchemy connection from the pool.
    Commits on success, rolls back on any exception, always returns to pool.
    """
    conn = get_engine().connect()
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"DB error — rolled back: {exc}")
        raise
    finally:
        conn.close()


# ── Public helpers ────────────────────────────────────────────────────────────

def execute_query(sql: str, params: dict | None = None) -> list[dict]:
    """
    Execute a SELECT statement and return rows as list[dict].

    Use named parameters:
        execute_query("SELECT * FROM Watchlist WHERE id = :id", {"id": 1})
    """
    with _connection() as conn:
        result = conn.execute(text(sql), params or {})
        columns = list(result.keys())
        return [dict(zip(columns, row)) for row in result.fetchall()]


def execute_non_query(sql: str, params: dict | None = None) -> int:
    """
    Execute INSERT / UPDATE / DELETE.
    Returns rowcount (-1 if the driver does not report it).
    """
    with _connection() as conn:
        result = conn.execute(text(sql), params or {})
        return result.rowcount


def execute_many(sql: str, params_list: list[dict]) -> int:
    """
    Bulk INSERT / UPDATE.  Each dict in params_list maps to one row.
    Returns total rowcount.
    """
    if not params_list:
        return 0
    with _connection() as conn:
        result = conn.execute(text(sql), params_list)
        return result.rowcount


def execute_ddl(sql: str) -> None:
    """
    Execute a DDL statement (CREATE TABLE, ALTER TABLE, CREATE INDEX, etc.)
    in autocommit mode so SQL Server processes it outside a user transaction.

    Use this for schema-change operations only — not for DML.
    """
    engine = get_engine()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        try:
            conn.execute(text(sql))
        except Exception as exc:
            logger.error(f"DDL error: {exc}")
            raise


def health_check() -> bool:
    """Return True if the database is reachable."""
    from database.engine import health_check as engine_health
    return engine_health()
