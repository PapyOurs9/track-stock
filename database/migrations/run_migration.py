"""
database/migrations/run_migration.py
Applies migration SQL files against the live database.

Usage:
    python database/migrations/run_migration.py 001
    python database/migrations/run_migration.py 001 --validate
    python database/migrations/run_migration.py 001 --rollback   # DESTRUCTIVE
"""

from __future__ import annotations
import sys
import os
import argparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from logging_setup.logger import setup_logger
setup_logger()

from loguru import logger
from database.db_client import execute_non_query, execute_query


def _read_sql(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _run_sql_file(path: str) -> None:
    """
    Execute a .sql file using DDL autocommit mode.
    Splits on GO statements so each batch runs in its own round-trip.
    """
    from database.db_client import execute_ddl

    sql = _read_sql(path)
    # Split on GO (case-insensitive, start of line)
    import re
    batches = [b.strip() for b in re.split(r"(?im)^\s*GO\s*$", sql) if b.strip()]
    logger.info(f"Running {len(batches)} batch(es) from {os.path.basename(path)}")
    for i, batch in enumerate(batches, 1):
        # Skip pure-comment batches
        non_comment = "\n".join(
            l for l in batch.splitlines() if not l.strip().startswith("--")
        ).strip()
        if not non_comment:
            logger.debug(f"  Batch {i} (comments only — skipped)")
            continue
        try:
            execute_ddl(non_comment)
            logger.debug(f"  Batch {i} OK")
        except Exception as exc:
            logger.error(f"  Batch {i} FAILED: {exc}")
            raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="MarketAgent — SQL migration runner"
    )
    parser.add_argument("migration_id", help="Migration number, e.g. 001")
    parser.add_argument("--rollback",  action="store_true", help="Apply rollback SQL")
    parser.add_argument("--validate",  action="store_true", help="Run validation SQL")
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    mid  = args.migration_id.zfill(3)

    if args.rollback:
        path = os.path.join(here, f"{mid}_rollback_*.sql")
    elif args.validate:
        path = os.path.join(here, f"{mid}_validate_*.sql")
    else:
        path = os.path.join(here, f"{mid}_create_*.sql")

    import glob
    matches = glob.glob(path)
    if not matches:
        print(f"[ERROR] No SQL file found matching: {path}")
        return 1

    sql_path = matches[0]
    print(f"Applying: {os.path.basename(sql_path)}")

    try:
        _run_sql_file(sql_path)
        print("[OK] Migration complete.")
        return 0
    except Exception as exc:
        print(f"[FAILED] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
