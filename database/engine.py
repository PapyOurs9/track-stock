"""
database/engine.py
SQLAlchemy engine singleton with connection pooling.

Created once at application startup. All db_client helpers use this engine.
Never instantiated more than once per process — thread-safe via lock.

Pool configuration:
  pool_size=3       : 3 persistent connections (sufficient for serial jobs)
  max_overflow=2    : up to 2 extra connections under burst load
  pool_pre_ping=True: test connection health before use (handles SQL Server
                      idle-timeout disconnects after long quiet periods)
  pool_recycle=1800 : recycle connections every 30 min (prevents stale TCP
                      connections on Windows which default-close after ~30 min)
"""

import threading
import urllib
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import QueuePool
from loguru import logger

_engine: Engine | None = None
_lock = threading.Lock()


def get_engine() -> Engine:
    """Return the shared SQLAlchemy engine, creating it on first call."""
    global _engine
    if _engine is not None:
        return _engine

    with _lock:
        # Double-checked locking — re-test inside the lock
        if _engine is not None:
            return _engine

        from config.settings import (
            DB_SERVER, DB_NAME, DB_DRIVER, DB_USER, DB_PASSWORD
        )

        _engine = _build_engine(DB_SERVER, DB_NAME, DB_DRIVER, DB_USER, DB_PASSWORD)
        logger.info(
            f"SQLAlchemy engine created — "
            f"server={DB_SERVER}, database={DB_NAME}, "
            f"pool_size=3, max_overflow=2"
        )

    return _engine


def _build_engine(server: str, database: str, driver: str,
                  user: str, password: str) -> Engine:
    """Build and return a SQLAlchemy Engine for SQL Server via pyodbc."""

    if user and password:
        # SQL Server authentication
        params = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={user};"
            f"PWD={password};"
        )
    else:
        # Windows Authentication (recommended for local deployment)
        params = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"Trusted_Connection=yes;"
        )

    connection_url = (
        "mssql+pyodbc:///?odbc_connect="
        + urllib.parse.quote_plus(params)
    )

    return create_engine(
        connection_url,
        poolclass=QueuePool,
        pool_size=3,
        max_overflow=2,
        pool_pre_ping=True,
        pool_recycle=1800,
        echo=False,         # set True temporarily to debug SQL
    )


def dispose_engine() -> None:
    """Close all pooled connections. Call on service shutdown."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None
        logger.info("SQLAlchemy engine disposed.")


def health_check() -> bool:
    """Return True if the database is reachable via the pool."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error(f"DB health check failed: {exc}")
        return False
