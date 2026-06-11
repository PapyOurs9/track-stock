"""
main.py
Manual entry point for MarketAgent.
Use this for testing, one-shot runs, and health checks outside the Windows Service.

Commands:
  python main.py                    Start the blocking scheduler
  python main.py --health           Check DB + Telegram connectivity
  python main.py --test-telegram    Send a test Telegram message
  python main.py --collect          Run price collection once and exit
  python main.py --analyze          Run analysis + alerts once and exit
  python main.py --tracking         Run performance tracking once and exit
"""

from __future__ import annotations
import sys
import os

# Ensure project root is on sys.path when run from any directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from logging_setup.logger import setup_logger


def main() -> int:
    setup_logger()
    from loguru import logger
    logger.info("MarketAgent starting...")

    args = sys.argv[1:]

    if "--health" in args:
        return _health_check()
    if "--test-telegram" in args:
        return _test_telegram()
    if "--collect" in args:
        return _run_once("collect")
    if "--analyze" in args:
        return _run_once("analyze")
    if "--tracking" in args:
        return _run_once("tracking")

    # Default: start blocking scheduler
    from scheduler.job_runner import start_scheduler
    start_scheduler(blocking=True)
    return 0


def _health_check() -> int:
    from database.db_client import health_check
    from config.settings import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DB_SERVER, DB_NAME

    db_ok = health_check()
    tg_ok = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)

    print(f"\nMarketAgent Health Check")
    print(f"{'-' * 40}")
    print(f"Database  [{DB_SERVER}/{DB_NAME}]  : {'[OK]' if db_ok else '[FAILED]'}")
    print(f"Telegram  [bot token + chat_id]   : {'[OK] configured' if tg_ok else '[WARN] NOT CONFIGURED'}")
    print()

    if not db_ok:
        print("  Check DB_SERVER, DB_NAME in .env and that SQL Server is running.")
    if not tg_ok:
        print("  Check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.")

    return 0 if (db_ok and tg_ok) else 1


def _test_telegram() -> int:
    from alerts.telegram_sender import test_telegram_connection
    ok = test_telegram_connection()
    return 0 if ok else 1


def _run_once(job: str) -> int:
    from scheduler.job_runner import run_collect, run_analyze, run_tracking
    dispatch = {
        "collect":  run_collect,
        "analyze":  run_analyze,
        "tracking": run_tracking,
    }
    fn = dispatch.get(job)
    if fn:
        fn()
    return 0


if __name__ == "__main__":
    sys.exit(main())
