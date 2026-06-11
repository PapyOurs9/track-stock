"""
tracking/postmortem_writer.py
Deterministic post-mortem generation for resolved SignalPerformance rows.

Rules
-----
- NO AI involvement — all text is template-based and deterministic.
- reviewed_by_human is ALWAYS 0 on creation.
  A human must set it to 1 via the review interface before any rule change.
- suggested_rule_adjustment is ALWAYS advisory.
  The system will NEVER apply any formula change automatically.
- This module is safe to run repeatedly (upsert semantics).

Public API
----------
write_postmortem(signal_id, period_days)          → int  (postmortem id)
write_all_pending_postmortems(horizon_days)        → dict (counts)
"""

from __future__ import annotations

from loguru import logger

from database.repositories import (
    get_resolved_without_postmortem,
    upsert_postmortem,
)


# ── Period mapping ─────────────────────────────────────────────────────────────
_HORIZON_TO_EP = {7: "7D", 30: "30D", 90: "90D"}


def write_all_pending_postmortems(horizon_days: int = 7) -> dict:
    """
    Write post-mortems for all resolved SignalPerformance rows that do not
    yet have a SignalPostMortem entry for the given horizon.

    Parameters
    ----------
    horizon_days : int  — 7, 30, or 90

    Returns
    -------
    dict: written, skipped, failed
    """
    rows = get_resolved_without_postmortem(horizon_days)
    logger.info(
        f"Postmortem writer ({horizon_days}d): {len(rows)} rows to process."
    )

    written = failed = 0
    for row in rows:
        try:
            write_postmortem_from_row(row)
            written += 1
        except Exception as exc:
            logger.error(
                f"Postmortem write failed — signal_id={row.get('signal_id')}: {exc}"
            )
            failed += 1

    logger.info(f"Postmortem writer done — written={written}, failed={failed}.")
    return {"written": written, "skipped": 0, "failed": failed}


def write_postmortem_from_row(row: dict) -> int:
    """
    Generate and persist a post-mortem from a single resolved row.
    row must contain the fields returned by get_resolved_without_postmortem().
    Returns the postmortem id.
    """
    horizon_days = int(row["horizon_days"])
    ep = _HORIZON_TO_EP.get(horizon_days, "7D")

    outcome, fields = _derive_postmortem_fields(row)

    pm_id = upsert_postmortem(
        signal_id=row["signal_id"],
        evaluation_period=ep,
        outcome=outcome,
        **fields,
    )
    logger.debug(
        f"Postmortem written — signal_id={row['signal_id']}, "
        f"period={ep}, outcome={outcome}, pm_id={pm_id}"
    )
    return pm_id


def _derive_postmortem_fields(row: dict) -> tuple[str, dict]:
    """
    Deterministic rule engine.
    Returns (outcome, kwargs_dict) where kwargs matches upsert_postmortem params.

    All suggested_rule_adjustment strings include the mandatory human-approval
    reminder. They are NEVER applied automatically.
    """
    pnl        = float(row.get("pnl_pct") or 0)
    mdd        = float(row.get("max_drawdown_pct") or 0)
    action     = (row.get("action") or "").upper()
    signal_type= row.get("signal_type") or "UNKNOWN"
    asset_type = row.get("asset_type") or "UNKNOWN"
    label      = row.get("label") or ""
    result     = (row.get("result_label") or "NEUTRAL").upper()
    horizon_d  = int(row.get("horizon_days") or 7)
    horizon_lbl= {7: "7-day", 30: "30-day", 90: "90-day"}.get(horizon_d, f"{horizon_d}-day")

    is_bearish = action in ("SELL", "AVOID")

    # ── Derive outcome ────────────────────────────────────────────────────────
    if result == "WIN":
        outcome = "GOOD" if not is_bearish else "BAD"
    elif result == "LOSS":
        outcome = "BAD" if not is_bearish else "GOOD"
    else:
        outcome = "NEUTRAL"

    # Extreme drawdown overrides to BAD even if pnl recovered
    if mdd < -8.0 and outcome == "GOOD":
        outcome = "NEUTRAL"

    # ── Build fields by outcome + direction ───────────────────────────────────
    fields: dict = {}

    if outcome == "GOOD" and not is_bearish:
        # Correct BUY/WATCH/HOLD — upward move materialised
        fields["what_went_right"] = (
            f"Signal correctly anticipated upward movement over the "
            f"{horizon_lbl} horizon. "
            f"Price gained {pnl:+.1f}%."
        )
        if label:
            fields["what_went_right"] += f" Label '{label}' was validated."
        fields["likely_cause"] = (
            f"{signal_type} trigger was accurate. "
            f"Momentum and conviction were aligned at entry."
        )
        fields["suggested_rule_adjustment"] = (
            f"No change required for {signal_type} on {asset_type}. "
            f"Current thresholds produced a correct {horizon_lbl} signal. "
            f"*** REQUIRES HUMAN REVIEW before any formula change. ***"
        )

    elif outcome == "GOOD" and is_bearish:
        # Correct SELL/AVOID — downward move materialised
        fields["what_went_right"] = (
            f"{action} signal correctly anticipated price decline. "
            f"Price moved {pnl:+.1f}% over {horizon_lbl} horizon. "
            f"Risk-reduction advice was valid."
        )
        fields["likely_cause"] = (
            f"Bearish momentum and/or elevated risk score "
            f"were accurate signals of weakness."
        )
        fields["suggested_rule_adjustment"] = (
            f"No change required for {signal_type} ({action}) on {asset_type}. "
            f"*** REQUIRES HUMAN REVIEW before any formula change. ***"
        )

    elif outcome == "BAD" and not is_bearish:
        # False positive — BUY signal, price declined
        mdd_note = (
            f" Max drawdown: {mdd:.1f}%."
            if mdd < -2.0 else ""
        )
        fields["what_went_wrong"] = (
            f"Price declined {abs(pnl):.1f}% after {action} signal "
            f"over the {horizon_lbl} horizon.{mdd_note}"
        )
        fields["false_positive_reason"] = (
            f"Possible false positive for {signal_type} on {asset_type}. "
            f"Entry may have occurred during a distribution or reversal phase. "
            f"Conviction or momentum thresholds may need review."
        )
        if abs(mdd) > 8:
            fields["false_positive_reason"] += (
                f" Severe drawdown ({mdd:.1f}%) suggests trend reversal at entry."
            )
        fields["suggested_rule_adjustment"] = (
            f"Consider reviewing entry conviction threshold for "
            f"{signal_type} ({action}) on {asset_type}. "
            f"Current threshold may generate premature entries. "
            f"*** REQUIRES HUMAN REVIEW AND APPROVAL "
            f"before any formula change. ***"
        )

    elif outcome == "BAD" and is_bearish:
        # False negative — SELL signal, price rose
        fields["what_went_wrong"] = (
            f"{action} signal was incorrect: price rose {pnl:+.1f}% "
            f"over the {horizon_lbl} horizon."
        )
        fields["false_negative_reason"] = (
            f"Signal was overly cautious. {signal_type} on {asset_type} "
            f"triggered a {action} recommendation but price continued higher. "
            f"Risk score or bearish threshold may be too sensitive."
        )
        fields["suggested_rule_adjustment"] = (
            f"Consider reviewing risk/bearish threshold for "
            f"{signal_type} ({action}) on {asset_type}. "
            f"*** REQUIRES HUMAN REVIEW AND APPROVAL "
            f"before any formula change. ***"
        )

    else:
        # NEUTRAL — mixed / no edge
        fields["likely_cause"] = (
            f"Mixed signals. No directional edge materialised within "
            f"the {horizon_lbl} horizon for {signal_type} on {asset_type}. "
            f"Price moved {pnl:+.1f}%."
        )
        fields["suggested_rule_adjustment"] = (
            f"No immediate adjustment indicated for {signal_type} on {asset_type}. "
            f"Neutral outcome is within expected variance. "
            f"*** REQUIRES HUMAN REVIEW before any formula change. ***"
        )

    return outcome, fields
