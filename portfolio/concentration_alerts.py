"""
portfolio/concentration_alerts.py
Concentration risk checker for open portfolio positions.

Thresholds are read from config/settings.py (env-configurable).
No automatic trading. No automatic scoring changes.
Alerts are advisory only — sent via Telegram if configured.

Public API
----------
check_concentration(portfolio_id)            → list[ConcentrationAlert]
format_concentration_report(alerts, totals)  → str  (Telegram message)
send_concentration_alerts(portfolio_id)      → list[ConcentrationAlert]
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from loguru import logger


# ── Thresholds ────────────────────────────────────────────────────────────────
# Override via environment variables in .env

_THRESH_TICKER = float(os.getenv("CONCENTRATION_TICKER_PCT",  "25.0"))
_THRESH_SECTOR = float(os.getenv("CONCENTRATION_SECTOR_PCT",  "40.0"))
_THRESH_TYPE   = float(os.getenv("CONCENTRATION_TYPE_PCT",    "70.0"))


@dataclass
class ConcentrationAlert:
    level: str            # 'TICKER' | 'SECTOR' | 'ASSET_TYPE'
    name: str             # ticker / sector / asset_type value
    pct_of_portfolio: float
    threshold: float
    market_value_usd: float

    @property
    def exceeded_by(self) -> float:
        return round(self.pct_of_portfolio - self.threshold, 2)

    @property
    def severity(self) -> str:
        over = self.exceeded_by
        if over >= 20:
            return "HIGH"
        if over >= 10:
            return "MEDIUM"
        return "LOW"


# ── Core checker ─────────────────────────────────────────────────────────────

def check_concentration(portfolio_id: int) -> list[ConcentrationAlert]:
    """
    Evaluate concentration risk for all open positions.

    Returns a list of ConcentrationAlert — one per threshold breach.
    Empty list = no issues.
    """
    from portfolio.portfolio_repository import get_open_positions
    from portfolio.portfolio_calculator import calc_concentration
    from database.repositories import get_latest_price

    open_pos = get_open_positions(portfolio_id)
    if not open_pos:
        return []

    # Build price map from latest DB prices
    prices: dict[int, float] = {}
    for pos in open_pos:
        wid = pos["watchlist_id"]
        if wid not in prices:
            row = get_latest_price(wid)
            if row:
                prices[wid] = float(row["close_price"])
            else:
                prices[wid] = float(pos["entry_price"])   # fallback

    concentration = calc_concentration(open_pos, prices)
    alerts: list[ConcentrationAlert] = []

    # Per-ticker
    for item in concentration["by_ticker"]:
        if item["pct_of_portfolio"] > _THRESH_TICKER:
            alerts.append(ConcentrationAlert(
                level="TICKER",
                name=item["ticker"],
                pct_of_portfolio=item["pct_of_portfolio"],
                threshold=_THRESH_TICKER,
                market_value_usd=item["market_value_usd"],
            ))

    # Per-sector
    for item in concentration["by_sector"]:
        if item["pct_of_portfolio"] > _THRESH_SECTOR:
            alerts.append(ConcentrationAlert(
                level="SECTOR",
                name=item["sector"],
                pct_of_portfolio=item["pct_of_portfolio"],
                threshold=_THRESH_SECTOR,
                market_value_usd=item["market_value_usd"],
            ))

    # Per-asset-type
    for item in concentration["by_type"]:
        if item["pct_of_portfolio"] > _THRESH_TYPE:
            alerts.append(ConcentrationAlert(
                level="ASSET_TYPE",
                name=item["asset_type"],
                pct_of_portfolio=item["pct_of_portfolio"],
                threshold=_THRESH_TYPE,
                market_value_usd=item["market_value_usd"],
            ))

    # Sort: HIGH severity first
    alerts.sort(key=lambda a: (-a.exceeded_by,))
    return alerts


# ── Telegram formatter ────────────────────────────────────────────────────────

def format_concentration_report(
    alerts: list[ConcentrationAlert],
    total_market_value_usd: float,
    portfolio_name: str = "Main",
) -> str:
    """
    Format a concentration report for Telegram.
    Returns an empty string if no alerts.
    """
    if not alerts:
        return ""

    lines = [
        "⚠️  Concentration Alert — Portfolio",
        f"Portfolio     : {portfolio_name}",
        f"Total value   : ${total_market_value_usd:,.2f}",
        "─" * 36,
    ]
    for a in alerts:
        sev_emoji = {"HIGH": "🔴", "MEDIUM": "🟠", "LOW": "🟡"}.get(a.severity, "⚪")
        lines += [
            f"{sev_emoji} {a.level}: {a.name}",
            f"   {a.pct_of_portfolio:.1f}% of portfolio "
            f"(limit {a.threshold:.0f}%, over by {a.exceeded_by:.1f}pp)",
            f"   Market value: ${a.market_value_usd:,.2f}",
            "",
        ]
    lines += [
        "─" * 36,
        "⚠️  ADVISORY ONLY — No action is placed by this system.",
        "    Review position sizing manually.",
    ]
    return "\n".join(lines)


# ── Send to Telegram ──────────────────────────────────────────────────────────

def send_concentration_alerts(portfolio_id: int) -> list[ConcentrationAlert]:
    """
    Check concentration and send a Telegram alert if any thresholds are breached.

    Returns the list of ConcentrationAlert objects (empty = no issues).
    This function is safe to call on every scheduler run — it only sends
    if alerts are present.
    """
    from portfolio.portfolio_repository import (
        get_portfolio_by_id, get_open_positions
    )
    from portfolio.portfolio_calculator import calc_concentration
    from database.repositories import get_latest_price
    from alerts.telegram_sender import send_telegram_message

    alerts = check_concentration(portfolio_id)
    if not alerts:
        logger.debug(f"Concentration check portfolio={portfolio_id}: no breaches.")
        return []

    # Get total value for the report
    open_pos = get_open_positions(portfolio_id)
    prices: dict[int, float] = {}
    for pos in open_pos:
        wid = pos["watchlist_id"]
        if wid not in prices:
            row = get_latest_price(wid)
            prices[wid] = float(row["close_price"]) if row else float(pos["entry_price"])

    from portfolio.portfolio_calculator import calc_concentration
    conc = calc_concentration(open_pos, prices)
    total_mv = conc["total_market_value_usd"]

    portfolio_row = get_portfolio_by_id(portfolio_id)
    pname = portfolio_row["name"] if portfolio_row else f"id={portfolio_id}"

    message = format_concentration_report(alerts, total_mv, pname)
    if message:
        send_telegram_message(
            message=message,
            alert_id=None,
            alert_type="CONCENTRATION",
        )
        logger.warning(
            f"Concentration alerts sent for portfolio={portfolio_id}: "
            f"{len(alerts)} breach(es)"
        )

    return alerts
