"""
tracking/strategy_aggregator.py
Aggregates resolved SignalPerformance rows into StrategyPerformance weekly rows.

Called by the weekly report job (Sunday 10:00 UTC via job_runner.py).
Safe to call multiple times — upsert semantics on all writes.

Rules
-----
- No automatic scoring formula changes.
- Results are advisory only.
- Human approval required before any threshold adjustment.

Public API
----------
aggregate_strategy_performance(period_start, period_end)  → dict  (summary)
get_strategy_summary(period_start, period_end)            → list[dict]
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from collections import defaultdict

from loguru import logger

from database.repositories import (
    get_performance_for_aggregation,
    upsert_strategy_performance,
    get_active_scoring_version_id,
)


def aggregate_strategy_performance(
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict:
    """
    Aggregate resolved SignalPerformance rows for the given period into
    StrategyPerformance rows, sliced by (asset_type, horizon, signal_type).

    Parameters
    ----------
    period_start : date  — default: 30 days ago
    period_end   : date  — default: today

    Returns
    -------
    dict: rows_written, dimensions_found
    """
    if period_end is None:
        period_end = date.today()
    if period_start is None:
        period_start = period_end - timedelta(days=30)

    rows = get_performance_for_aggregation(period_start, period_end)
    if not rows:
        logger.info(
            f"Strategy aggregator: no resolved rows for "
            f"{period_start} → {period_end}."
        )
        return {"rows_written": 0, "dimensions_found": 0}

    sv_id = get_active_scoring_version_id()
    buckets = _group_into_buckets(rows)
    written = 0

    for key, bucket_rows in buckets.items():
        asset_type, horizon, signal_type = key
        metrics = _compute_metrics(bucket_rows)

        upsert_strategy_performance(
            asset_type=asset_type,
            horizon=horizon,
            signal_type=signal_type,
            period_start=period_start,
            period_end=period_end,
            total_signals=metrics["total"],
            win_rate_7d=metrics.get("win_rate_7d"),
            win_rate_30d=metrics.get("win_rate_30d"),
            win_rate_90d=metrics.get("win_rate_90d"),
            avg_return_7d=metrics.get("avg_return_7d"),
            avg_return_30d=metrics.get("avg_return_30d"),
            avg_return_90d=metrics.get("avg_return_90d"),
            avg_drawdown=metrics.get("avg_drawdown"),
            false_positive_rate=metrics.get("false_positive_rate"),
            false_negative_rate=metrics.get("false_negative_rate"),
            scoring_version_id=sv_id,
        )
        written += 1

    logger.info(
        f"Strategy aggregator complete — {written} dimension(s) written "
        f"for {period_start} → {period_end}."
    )
    return {"rows_written": written, "dimensions_found": len(buckets)}


def get_strategy_summary(
    period_start: date | None = None,
    period_end: date | None = None,
) -> list[dict]:
    """
    Return a ranked summary of strategy dimensions by win_rate_7d.
    Used by format_weekly_report() for the Telegram message.
    Reads directly from StrategyPerformance (after aggregation has run).
    """
    from database.db_client import execute_query

    if period_end is None:
        period_end = date.today()
    if period_start is None:
        period_start = period_end - timedelta(days=30)

    return execute_query(
        """
        SELECT
            asset_type, horizon, signal_type,
            total_signals, win_rate_7d, win_rate_30d, win_rate_90d,
            avg_return_7d, avg_return_30d, avg_drawdown,
            false_positive_rate
        FROM StrategyPerformance
        WHERE period_start >= :ps AND period_end <= :pe
        ORDER BY CASE WHEN win_rate_7d IS NULL THEN 1 ELSE 0 END,
                 win_rate_7d DESC, total_signals DESC
        """,
        {"ps": period_start.isoformat(), "pe": period_end.isoformat()},
    )


# ── Private ───────────────────────────────────────────────────────────────────

def _group_into_buckets(
    rows: list[dict],
) -> dict[tuple, list[dict]]:
    """
    Group performance rows by (asset_type, horizon_label, signal_type).
    horizon_label maps horizon_days → '7D' | '30D' | '90D'.
    """
    _h = {7: "7D", 30: "30D", 90: "90D"}
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        key = (
            r["asset_type"] or "UNKNOWN",
            _h.get(int(r["horizon_days"]), "OTHER"),
            r["signal_type"] or "UNKNOWN",
        )
        buckets[key].append(r)
    return dict(buckets)


def _compute_metrics(rows: list[dict]) -> dict:
    """
    Compute aggregated metrics for one (asset_type, horizon, signal_type) bucket.
    """
    total = len(rows)
    if total == 0:
        return {"total": 0}

    # Separate by horizon_days for per-horizon win rates
    by_horizon: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        by_horizon[int(r["horizon_days"])].append(r)

    def _win_rate(bucket: list[dict]) -> float | None:
        if not bucket:
            return None
        wins = sum(1 for r in bucket if r["result_label"] == "WIN")
        resolved = sum(
            1 for r in bucket if r["result_label"] in ("WIN", "LOSS", "NEUTRAL")
        )
        return round(wins / resolved * 100, 2) if resolved else None

    def _avg_return(bucket: list[dict]) -> float | None:
        vals = [float(r["pnl_pct"]) for r in bucket if r.get("pnl_pct") is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    def _avg_drawdown(rows_all: list[dict]) -> float | None:
        vals = [
            float(r["max_drawdown_pct"])
            for r in rows_all
            if r.get("max_drawdown_pct") is not None
        ]
        return round(sum(vals) / len(vals), 4) if vals else None

    # False positive: BUY/WATCH/HOLD signal that resulted in LOSS
    def _false_positive_rate(bucket: list[dict]) -> float | None:
        buy_signals = [
            r for r in bucket
            if (r.get("action") or "").upper() not in ("SELL", "AVOID")
        ]
        if not buy_signals:
            return None
        fps = sum(1 for r in buy_signals if r["result_label"] == "LOSS")
        return round(fps / len(buy_signals) * 100, 2)

    # False negative: SELL/AVOID signal that resulted in WIN (price went up)
    def _false_negative_rate(bucket: list[dict]) -> float | None:
        sell_signals = [
            r for r in bucket
            if (r.get("action") or "").upper() in ("SELL", "AVOID")
        ]
        if not sell_signals:
            return None
        fns = sum(1 for r in sell_signals if r["result_label"] == "WIN")
        return round(fns / len(sell_signals) * 100, 2)

    return {
        "total":              total,
        "win_rate_7d":        _win_rate(by_horizon.get(7, [])),
        "win_rate_30d":       _win_rate(by_horizon.get(30, [])),
        "win_rate_90d":       _win_rate(by_horizon.get(90, [])),
        "avg_return_7d":      _avg_return(by_horizon.get(7, [])),
        "avg_return_30d":     _avg_return(by_horizon.get(30, [])),
        "avg_return_90d":     _avg_return(by_horizon.get(90, [])),
        "avg_drawdown":       _avg_drawdown(rows),
        "false_positive_rate":_false_positive_rate(rows),
        "false_negative_rate":_false_negative_rate(rows),
    }
