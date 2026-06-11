"""
logging_setup/logger.py
Configures loguru for file + console output with rotation.
Call setup_logger() once at startup (in main.py).
"""

import sys
import os
from loguru import logger
from config.settings import LOG_LEVEL, LOG_ROTATION, LOG_RETENTION

LOG_DIR = os.path.join(os.path.dirname(__file__), '..', 'logs')


def setup_logger() -> None:
    """Configure loguru sinks: stderr + rotating daily file."""
    os.makedirs(LOG_DIR, exist_ok=True)

    # Remove default sink
    logger.remove()

    # Console — INFO and above
    logger.add(
        sys.stderr,
        level='INFO',
        format='<green>{time:YYYY-MM-DD HH:mm:ss}</green> | '
               '<level>{level: <8}</level> | '
               '<cyan>{name}</cyan>:<cyan>{line}</cyan> — {message}',
        colorize=True,
    )

    # Rotating daily file — full detail
    logger.add(
        os.path.join(LOG_DIR, 'market_agent_{time:YYYY-MM-DD}.log'),
        level=LOG_LEVEL,
        rotation=LOG_ROTATION,
        retention=LOG_RETENTION,
        compression='zip',
        format='{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{line} — {message}',
        enqueue=True,   # thread-safe async logging
    )

    # Errors-only file for quick incident review
    logger.add(
        os.path.join(LOG_DIR, 'errors.log'),
        level='ERROR',
        rotation='1 week',
        retention='90 days',
        compression='zip',
        format='{time:YYYY-MM-DD HH:mm:ss.SSS} | {level} | {name}:{line} — {message}\n{exception}',
        enqueue=True,
    )

    logger.info("Logger initialised.")
