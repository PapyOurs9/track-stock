"""
scheduler/job_runner.py

Schedule matrix (UTC)
────────────────────────────────────────────────────────────────────
CRYPTO
  Collection only : every 15 min  (CoinGecko prices + Fear&Greed)
  Analysis+alerts : every 1 hour
  Long-term scan  : daily 07:00

STOCKS / ETFs
  Morning scan    : 08:00 UTC, weekdays only — MEDIUM_TERM analysis
  Evening scan    : 21:00 UTC, weekdays only — LONG_TERM analysis
  NOTE: SHORT_TERM is NOT used for stocks or ETFs.

PERFORMANCE TRACKING
  Daily 22:00 UTC — resolves matured J+7 / J+30 / J+90 rows

WEEKLY REPORT
  Sunday 10:00 UTC

HEALTH CHECK
  Every 30 min — DB ping

────────────────────────────────────────────────────────────────────
Thread safety:
  - _guard() prevents the same job running twice concurrently.
  - run_full_analysis() returns bundles — no global state.
  - evaluate_and_alert() receives bundles as a parameter.
────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations
import time
import traceback
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED
from loguru import logger

from database.db_client import health_check
from database.repositories import log_to_db
from alerts.telegram_sender import send_system_error
from config.settings import ASSET_TYPE_CRYPTO, ASSET_TYPE_STOCK, ASSET_TYPE_ETF

# ── Duplicate-run guard ───────────────────────────────────────────────────────
_running: set[str] = set()


def _guard(job_id: str):
    """Decorator: skip if the same job is already in progress."""
    def decorator(fn):
        def wrapper(*args, **kwargs):
            if job_id in _running:
                logger.warning(
                    f"[{job_id}] already running — skipped (duplicate guard)."
                )
                return
            _running.add(job_id)
            try:
                fn(*args, **kwargs)
            finally:
                _running.discard(job_id)
        wrapper.__name__ = fn.__name__
        return wrapper
    return decorator


# ── Job wrapper ───────────────────────────────────────────────────────────────

def _run_job(job_id: str, fn, *args, **kwargs) -> None:
    """
    Execute a job function with full instrumentation:
      - logs START / DONE / FAILED
      - writes to SystemLogs table
      - sends Telegram system error on failure
      - never raises (scheduler thread always survives)
    """
    t0 = time.monotonic()
    logger.info(f"[{job_id}] ▶ START")
    log_to_db("INFO", "scheduler", f"Job started: {job_id}", job_name=job_id)

    try:
        fn(*args, **kwargs)
        elapsed = int((time.monotonic() - t0) * 1000)
        logger.info(f"[{job_id}] ✔ DONE in {elapsed} ms")
        log_to_db(
            "INFO", "scheduler",
            f"Job completed: {job_id}",
            job_name=job_id, duration_ms=elapsed,
        )

    except Exception as exc:
        elapsed = int((time.monotonic() - t0) * 1000)
        tb = traceback.format_exc()
        logger.error(f"[{job_id}] ✘ FAILED after {elapsed} ms\n{tb}")
        log_to_db(
            "ERROR", "scheduler",
            f"Job failed: {job_id} — {exc}",
            job_name=job_id, duration_ms=elapsed,
            stack_trace=tb[:4000],
        )
        send_system_error(module="scheduler", error=str(exc), job=job_id)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_weekday() -> bool:
    return datetime.now(timezone.utc).weekday() < 5


# ── Job implementations ───────────────────────────────────────────────────────

@_guard("crypto_collect")
def _job_crypto_collect():
    """Every 15 min: collect crypto prices and metrics. NO analysis."""
    from market_data.crypto_collector import (
        collect_crypto_prices, collect_crypto_metrics,
    )
    collect_crypto_prices()
    collect_crypto_metrics()


@_guard("crypto_analyse")
def _job_crypto_analyse():
    """Every 1 hour: analyse crypto and send alerts if warranted."""
    from agents.analysis_runner import run_full_analysis
    from alerts.alert_engine import evaluate_and_alert

    bundles = run_full_analysis(
        asset_types=[ASSET_TYPE_CRYPTO],
        horizon="SHORT_TERM",
    )
    evaluate_and_alert(bundles)


@_guard("crypto_long")
def _job_crypto_long():
    """Daily 07:00 UTC: crypto long-term analysis."""
    from agents.analysis_runner import run_full_analysis
    from alerts.alert_engine import evaluate_and_alert

    bundles = run_full_analysis(
        asset_types=[ASSET_TYPE_CRYPTO],
        horizon="LONG_TERM",
    )
    evaluate_and_alert(bundles)


@_guard("stocks_morning")
def _job_stocks_morning():
    """
    08:00 UTC weekdays: collect stocks/ETF prices + MEDIUM_TERM analysis.
    SHORT_TERM is never used for stocks or ETFs.
    """
    if not _is_weekday():
        logger.debug("[stocks_morning] Weekend — skipped.")
        return

    from market_data.price_collector import collect_prices
    from market_data.fundamentals_collector import collect_fundamentals
    from agents.analysis_runner import run_full_analysis
    from alerts.alert_engine import evaluate_and_alert

    collect_prices(asset_types=[ASSET_TYPE_STOCK, ASSET_TYPE_ETF])
    collect_fundamentals()

    bundles = run_full_analysis(
        asset_types=[ASSET_TYPE_STOCK, ASSET_TYPE_ETF],
        horizon="MEDIUM_TERM",
    )
    evaluate_and_alert(bundles)


@_guard("stocks_evening")
def _job_stocks_evening():
    """
    21:00 UTC weekdays: collect stocks/ETF prices + LONG_TERM analysis.
    SHORT_TERM is never used for stocks or ETFs.
    """
    if not _is_weekday():
        logger.debug("[stocks_evening] Weekend — skipped.")
        return

    from market_data.price_collector import collect_prices
    from agents.analysis_runner import run_full_analysis
    from alerts.alert_engine import evaluate_and_alert

    collect_prices(asset_types=[ASSET_TYPE_STOCK, ASSET_TYPE_ETF])

    bundles = run_full_analysis(
        asset_types=[ASSET_TYPE_STOCK, ASSET_TYPE_ETF],
        horizon="LONG_TERM",
    )
    evaluate_and_alert(bundles)


@_guard("performance_tracking")
def _job_performance_tracking():
    """
    22:00 UTC daily:
    1. Resolve matured J+7 / J+30 / J+90 performance rows.
    2. Write post-mortems for all newly resolved 7-day rows.
    """
    from tracking.performance_tracker import update_all_pending
    from tracking.postmortem_writer import write_all_pending_postmortems

    update_all_pending()

    for horizon in (7, 30, 90):
        result = write_all_pending_postmortems(horizon_days=horizon)
        logger.info(
            f"[performance_tracking] postmortems {horizon}d — "
            f"written={result['written']}, failed={result['failed']}"
        )


@_guard("weekly_report")
def _job_weekly_report():
    """
    Sunday 10:00 UTC:
    1. Aggregate strategy performance for the last 30 days.
    2. Build weekly stats.
    3. Fetch strategy summary.
    4. Format and send report.
    """
    from tracking.performance_tracker import build_weekly_stats
    from tracking.strategy_aggregator import (
        aggregate_strategy_performance,
        get_strategy_summary,
    )
    from alerts.alert_formatter import format_weekly_report
    from alerts.telegram_sender import send_telegram_message

    agg_result = aggregate_strategy_performance()
    logger.info(
        f"[weekly_report] strategy aggregation — "
        f"rows_written={agg_result['rows_written']}, "
        f"dimensions={agg_result['dimensions_found']}"
    )

    stats          = build_weekly_stats()
    strategy_rows  = get_strategy_summary()
    msg            = format_weekly_report(stats, strategy_rows=strategy_rows)
    send_telegram_message(msg, alert_type="INFO")


@_guard("health_check")
def _job_health_check():
    """Every 30 min: verify DB reachability."""
    if not health_check():
        logger.critical("[health_check] Database unreachable!")
        log_to_db(
            "CRITICAL", "scheduler",
            "Database health check FAILED.",
            job_name="health_check",
        )
        send_system_error(
            module="health_check",
            error="Database unreachable",
            job="health_check",
        )
    else:
        logger.debug("[health_check] DB OK.")


# ── Event listener ────────────────────────────────────────────────────────────

def _on_scheduler_event(event) -> None:
    if event.code == EVENT_JOB_MISSED:
        logger.warning(f"[scheduler] Job MISSED: {event.job_id}")
        log_to_db(
            "WARNING", "scheduler",
            f"Job missed: {event.job_id}",
            job_name=event.job_id,
        )
    elif event.code == EVENT_JOB_ERROR:
        logger.error(
            f"[scheduler] Unhandled job error: "
            f"{event.job_id} — {event.exception}"
        )


# ── Main entry point ──────────────────────────────────────────────────────────

def start_scheduler(blocking: bool = True) -> BackgroundScheduler:
    """
    Build, configure and start the APScheduler.

    blocking=True  → blocks the calling thread (main.py, debug mode)
    blocking=False → returns scheduler object (Windows Service mode)
    """
    if not health_check():
        raise RuntimeError(
            "Database unreachable — scheduler will not start. "
            "Check SQL Server and .env connection settings."
        )

    scheduler = BackgroundScheduler(
        timezone="UTC",
        job_defaults={
            "coalesce":           True,
            "max_instances":      1,
            "misfire_grace_time": 300,
        },
    )
    scheduler.add_listener(_on_scheduler_event, EVENT_JOB_ERROR | EVENT_JOB_MISSED)

    # ── CRYPTO ────────────────────────────────────────────────────────────────
    scheduler.add_job(
        lambda: _run_job("crypto_collect", _job_crypto_collect),
        IntervalTrigger(minutes=15),
        id="crypto_collect",
        name="Crypto — Collection only (every 15 min)",
    )
    scheduler.add_job(
        lambda: _run_job("crypto_analyse", _job_crypto_analyse),
        IntervalTrigger(hours=1),
        id="crypto_analyse",
        name="Crypto — Analysis + Alerts (every 1 hour)",
    )
    scheduler.add_job(
        lambda: _run_job("crypto_long", _job_crypto_long),
        CronTrigger(hour=7, minute=0),
        id="crypto_long",
        name="Crypto — Long-term (daily 07:00 UTC)",
    )

    # ── STOCKS / ETFs — MEDIUM_TERM and LONG_TERM only ───────────────────────
    scheduler.add_job(
        lambda: _run_job("stocks_morning", _job_stocks_morning),
        CronTrigger(hour=8, minute=0),
        id="stocks_morning",
        name="Stocks/ETF — Morning MEDIUM_TERM (08:00 UTC)",
    )
    scheduler.add_job(
        lambda: _run_job("stocks_evening", _job_stocks_evening),
        CronTrigger(hour=21, minute=0),
        id="stocks_evening",
        name="Stocks/ETF — Evening LONG_TERM (21:00 UTC)",
    )

    # ── TRACKING + REPORTING ──────────────────────────────────────────────────
    scheduler.add_job(
        lambda: _run_job("performance_tracking", _job_performance_tracking),
        CronTrigger(hour=22, minute=0),
        id="performance_tracking",
        name="Performance Tracking (daily 22:00 UTC)",
    )
    scheduler.add_job(
        lambda: _run_job("weekly_report", _job_weekly_report),
        CronTrigger(day_of_week="sun", hour=10, minute=0),
        id="weekly_report",
        name="Weekly Report (Sunday 10:00 UTC)",
    )

    # ── HEALTH CHECK ──────────────────────────────────────────────────────────
    scheduler.add_job(
        lambda: _run_job("health_check", _job_health_check),
        IntervalTrigger(minutes=30),
        id="health_check",
        name="Health Check (every 30 min)",
    )

    scheduler.start()
    _log_schedule(scheduler)

    if blocking:
        logger.info("Scheduler running — press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(60)
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler shutting down...")
            scheduler.shutdown(wait=False)

    return scheduler


def _log_schedule(scheduler: BackgroundScheduler) -> None:
    logger.info("=" * 64)
    logger.info("MarketAgent — Active Schedule")
    logger.info("=" * 64)
    for job in scheduler.get_jobs():
        logger.info(f"  {job.id:<24}  next: {job.next_run_time}  — {job.name}")
    logger.info("=" * 64)


# ── One-shot CLI helpers (used by main.py) ────────────────────────────────────

def run_collect():
    def _fn():
        from market_data.price_collector import collect_prices
        from market_data.crypto_collector import (
            collect_crypto_prices, collect_crypto_metrics,
        )
        from market_data.fundamentals_collector import collect_fundamentals
        collect_prices()
        collect_crypto_prices()
        collect_crypto_metrics()
        collect_fundamentals()
    _run_job("collect_once", _fn)


def run_analyze():
    def _fn():
        from agents.analysis_runner import run_full_analysis
        from alerts.alert_engine import evaluate_and_alert
        bundles = run_full_analysis()
        evaluate_and_alert(bundles)
    _run_job("analyze_once", _fn)


def run_tracking():
    def _fn():
        from tracking.performance_tracker import update_all_pending
        update_all_pending()
    _run_job("tracking_once", _fn)
