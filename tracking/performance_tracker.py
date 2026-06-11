"""
tracking/performance_tracker.py
Updates SignalPerformance rows when their 7/30/90-day horizon matures.
Also builds statistics for the weekly report.

V2 additions (Phase 3):
  - _compute_drawdown()    — max adverse excursion from entry price
  - _compute_volatility()  — annualised daily-return std dev
  - _derive_outcome()      — GOOD / BAD / NEUTRAL per deterministic rules
  - build_weekly_stats()   — enriched with V2 drawdown + outcome data
"""

from __future__ import annotations
import math
from datetime import date, timedelta
from loguru import logger

from database.repositories import (
    get_matured_pending, update_performance,
    get_latest_price, get_price_history_range,
)
from database.db_client import execute_query


# ── Outcome thresholds ────────────────────────────────────────────────────────
# These are read from the module; do NOT change without human review.
_PNL_GOOD_PCT    =  3.0   # pnl > +3 % → GOOD for BUY/WATCH
_PNL_BAD_PCT     = -3.0   # pnl < -3 % → BAD  for BUY/WATCH (inverted for SELL)
_DRAWDOWN_BAD    = -8.0   # max drawdown < -8 % forces BAD regardless of pnl


def update_all_pending() -> None:
    """
    Find all PENDING SignalPerformance rows whose horizon date has arrived,
    fetch the current price, compute P&L + V2 metrics, and mark outcome.
    """
    pending = get_matured_pending()
    logger.info(f"Performance tracker: {len(pending)} rows to evaluate.")

    updated = failed = 0
    for row in pending:
        try:
            _update_row(row)
            updated += 1
        except Exception as exc:
            logger.error(
                f"Tracking update failed — signal_id={row['signal_id']}, "
                f"ticker={row.get('ticker')}: {exc}"
            )
            failed += 1

    logger.info(
        f"Performance tracker complete — updated={updated}, failed={failed}."
    )


def build_weekly_stats() -> dict:
    """
    Build aggregated win/loss statistics for the weekly Telegram report.
    V2: includes drawdown, volatility, outcome breakdown, postmortem count.
    """
    cutoff_7d  = (date.today() - timedelta(days=7)).isoformat()
    cutoff_30d = (date.today() - timedelta(days=30)).isoformat()

    def _win_rate(horizon_days: int, cutoff: str) -> float:
        rows = execute_query(
            """
            SELECT result_label, COUNT(*) AS cnt
            FROM SignalPerformance sp
            JOIN Signals s ON s.id = sp.signal_id
            WHERE sp.horizon_days  = :h
              AND s.signal_date   >= :cutoff
              AND sp.result_label IN ('WIN', 'LOSS', 'NEUTRAL')
            GROUP BY result_label
            """,
            {"h": horizon_days, "cutoff": cutoff},
        )
        counts = {r["result_label"]: r["cnt"] for r in rows}
        total  = sum(counts.values())
        return counts.get("WIN", 0) / total * 100 if total else 0.0

    totals = execute_query(
        """
        SELECT sp.result_label, COUNT(*) AS cnt
        FROM SignalPerformance sp
        JOIN Signals s ON s.id = sp.signal_id
        WHERE s.signal_date >= :cutoff
        GROUP BY sp.result_label
        """,
        {"cutoff": cutoff_7d},
    )
    counts = {r["result_label"]: r["cnt"] for r in totals}

    # V2: outcome breakdown
    outcome_rows = execute_query(
        """
        SELECT sp.outcome, COUNT(*) AS cnt
        FROM SignalPerformance sp
        JOIN Signals s ON s.id = sp.signal_id
        WHERE s.signal_date >= :cutoff
          AND sp.outcome IS NOT NULL
        GROUP BY sp.outcome
        """,
        {"cutoff": cutoff_30d},
    )
    outcomes = {r["outcome"]: r["cnt"] for r in outcome_rows}

    # V2: avg drawdown and volatility over last 30 days
    v2_metrics = execute_query(
        """
        SELECT
            AVG(sp.max_drawdown_pct) AS avg_drawdown,
            AVG(sp.volatility_pct)   AS avg_volatility,
            AVG(sp.pnl_pct)          AS avg_pnl_7d
        FROM SignalPerformance sp
        JOIN Signals s ON s.id = sp.signal_id
        WHERE s.signal_date   >= :cutoff
          AND sp.horizon_days  = 7
          AND sp.result_label != 'PENDING'
        """,
        {"cutoff": cutoff_30d},
    )
    vm = v2_metrics[0] if v2_metrics else {}

    # V2: postmortem counts (pending human review)
    pm_rows = execute_query(
        """
        SELECT
            SUM(CASE WHEN reviewed_by_human = 0 THEN 1 ELSE 0 END) AS pending_review,
            SUM(CASE WHEN reviewed_by_human = 1 THEN 1 ELSE 0 END) AS reviewed,
            COUNT(*) AS total
        FROM SignalPostMortem
        WHERE created_at >= :cutoff
        """,
        {"cutoff": cutoff_30d},
    )
    pm = pm_rows[0] if pm_rows else {}

    return {
        # Core win/loss
        "total_signals":     sum(counts.values()),
        "wins":              counts.get("WIN",     0),
        "losses":            counts.get("LOSS",    0),
        "neutral":           counts.get("NEUTRAL", 0),
        "pending":           counts.get("PENDING", 0),
        "win_rate_7d":       _win_rate(7,  cutoff_7d),
        "win_rate_30d":      _win_rate(30, cutoff_30d),
        # V2: outcomes
        "outcome_good":      outcomes.get("GOOD",    0),
        "outcome_bad":       outcomes.get("BAD",     0),
        "outcome_neutral":   outcomes.get("NEUTRAL", 0),
        # V2: risk metrics
        "avg_drawdown_pct":  round(float(vm.get("avg_drawdown") or 0), 2),
        "avg_volatility_pct":round(float(vm.get("avg_volatility") or 0), 2),
        "avg_pnl_7d":        round(float(vm.get("avg_pnl_7d") or 0), 2),
        # V2: postmortem
        "postmortem_pending_review": int(pm.get("pending_review") or 0),
        "postmortem_reviewed":       int(pm.get("reviewed") or 0),
        "postmortem_total":          int(pm.get("total") or 0),
    }


# ── Private helpers ───────────────────────────────────────────────────────────

def _update_row(row: dict) -> None:
    """
    Resolve a single PENDING SignalPerformance row.
    Fetches latest price, computes P&L, drawdown, volatility, and outcome.
    """
    latest = get_latest_price(row["watchlist_id"])
    if not latest:
        logger.warning(
            f"No current price for watchlist_id={row['watchlist_id']} "
            f"({row.get('ticker')}) — skipping performance update."
        )
        return

    price_now = float(latest["close_price"])
    price_sig = float(row["price_at_signal"])

    if price_sig == 0:
        logger.warning(
            f"price_at_signal=0 for signal_id={row['signal_id']} — skipping."
        )
        return

    pnl_pct = (price_now - price_sig) / price_sig * 100

    if   pnl_pct >  3.0: result_label = "WIN"
    elif pnl_pct < -3.0: result_label = "LOSS"
    else:                  result_label = "NEUTRAL"

    # V2: drawdown and volatility from price history
    signal_date = row.get("signal_date")
    if signal_date:
        history = get_price_history_range(
            row["watchlist_id"],
            date_from=signal_date if isinstance(signal_date, date) else date.fromisoformat(str(signal_date)[:10]),
            date_to=date.today(),
        )
    else:
        history = []

    max_drawdown = _compute_drawdown(price_sig, history)
    volatility   = _compute_volatility(history)

    # V2: outcome derivation
    action = row.get("action") or "BUY"
    outcome, outcome_reason = _derive_outcome(
        pnl_pct=pnl_pct,
        max_drawdown_pct=max_drawdown,
        action=action,
        signal_type=row.get("signal_type") or "",
        horizon_days=int(row["horizon_days"]),
    )

    # Force BAD if drawdown is extreme, regardless of action
    if max_drawdown is not None and max_drawdown < _DRAWDOWN_BAD:
        if outcome == "GOOD":
            outcome = "NEUTRAL"
            outcome_reason = (
                f"PnL positive ({pnl_pct:+.1f}%) but max drawdown was severe "
                f"({max_drawdown:.1f}%). Position was viable but risky."
            )

    update_performance(
        perf_id=row["id"],
        price_at_check=price_now,
        pnl_pct=round(pnl_pct, 4),
        result_label=result_label,
        max_drawdown_pct=round(max_drawdown, 4) if max_drawdown is not None else None,
        volatility_pct=round(volatility, 4) if volatility is not None else None,
        outcome=outcome,
        outcome_reason=outcome_reason,
    )
    logger.debug(
        f"Performance updated — signal={row['signal_id']}, "
        f"ticker={row.get('ticker')}, "
        f"horizon={row['horizon_days']}d, "
        f"pnl={pnl_pct:+.2f}% → {result_label} | "
        f"outcome={outcome} | mdd={max_drawdown} | vol={volatility}"
    )


def _compute_drawdown(
    price_at_signal: float,
    history: list[dict],
) -> float | None:
    """
    Maximum adverse excursion from the entry price.
    Uses the lowest close price in the history window.
    Returns a negative percentage (e.g. -12.5 means 12.5% below entry).
    Returns None if no history is available.
    """
    if not history:
        return None
    closes = [float(r["close_price"]) for r in history if r.get("close_price")]
    if not closes:
        return None
    min_close = min(closes)
    return (min_close - price_at_signal) / price_at_signal * 100


def _compute_volatility(history: list[dict]) -> float | None:
    """
    Annualised daily-return standard deviation (%).
    Uses close prices. Returns None if fewer than 3 data points.
    """
    closes = [float(r["close_price"]) for r in history if r.get("close_price")]
    if len(closes) < 3:
        return None

    daily_returns = [
        (closes[i] - closes[i - 1]) / closes[i - 1]
        for i in range(1, len(closes))
        if closes[i - 1] != 0
    ]
    if len(daily_returns) < 2:
        return None

    n   = len(daily_returns)
    mu  = sum(daily_returns) / n
    var = sum((r - mu) ** 2 for r in daily_returns) / (n - 1)
    std_daily = math.sqrt(var)
    # Annualise: multiply by sqrt(252) trading days
    return std_daily * math.sqrt(252) * 100


def _derive_outcome(
    pnl_pct: float,
    max_drawdown_pct: float | None,
    action: str,
    signal_type: str,
    horizon_days: int,
) -> tuple[str, str]:
    """
    Deterministic outcome derivation — no AI.
    Returns (outcome, outcome_reason).

    BUY / WATCH / HOLD / None:  positive pnl is GOOD, negative is BAD
    SELL / AVOID:               price decline is GOOD (signal was right)
    """
    action_upper = (action or "").upper()
    is_bearish_action = action_upper in ("SELL", "AVOID")

    horizon_label = {7: "7-day", 30: "30-day", 90: "90-day"}.get(horizon_days, f"{horizon_days}-day")

    if is_bearish_action:
        # For SELL/AVOID: price going DOWN is a correct prediction
        if pnl_pct < _PNL_BAD_PCT:   # price fell > 3% — signal was right
            return (
                "GOOD",
                f"{action_upper} signal was correct: price fell {abs(pnl_pct):.1f}% "
                f"over the {horizon_label} horizon. Risk-reduction advice was valid.",
            )
        if pnl_pct > _PNL_GOOD_PCT:  # price rose > 3% — signal was wrong
            return (
                "BAD",
                f"{action_upper} signal was incorrect: price rose {pnl_pct:.1f}% "
                f"over the {horizon_label} horizon. Signal was overly cautious.",
            )
        return (
            "NEUTRAL",
            f"{action_upper} signal: price moved {pnl_pct:+.1f}% — "
            f"within neutral range over the {horizon_label} horizon.",
        )

    # BUY / WATCH / HOLD
    if pnl_pct > _PNL_GOOD_PCT:
        return (
            "GOOD",
            f"Signal correctly anticipated upward movement: "
            f"+{pnl_pct:.1f}% over the {horizon_label} horizon. "
            f"Momentum and conviction aligned.",
        )
    if pnl_pct < _PNL_BAD_PCT:
        mdd_note = (
            f" Max drawdown reached {max_drawdown_pct:.1f}%."
            if max_drawdown_pct is not None else ""
        )
        return (
            "BAD",
            f"Price declined {abs(pnl_pct):.1f}% after {action_upper} signal "
            f"over the {horizon_label} horizon.{mdd_note} "
            f"Possible false positive — entry during distribution or reversal.",
        )
    return (
        "NEUTRAL",
        f"Price moved {pnl_pct:+.1f}% — within neutral range over the "
        f"{horizon_label} horizon. No directional edge materialised.",
    )
