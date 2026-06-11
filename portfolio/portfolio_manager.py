"""
portfolio/portfolio_manager.py
High-level portfolio operations built on database/repositories.py.

All functions return plain dicts (or lists of dicts) — no ORM objects
exposed outside this module.

Public API
----------
open_position(...)        → int  (position_id)
close_position(...)       → dict (P&L summary)
get_open_positions(...)   → list[dict]
get_position_history(...) → list[dict]
get_exposure(...)         → dict  {by_type, by_sector, total_notional}
get_portfolio_summary(...)→ dict  {open_count, closed_count, realized_pnl,
                                   unrealized_pnl_est, total_notional}
get_or_create_main()      → int  (portfolio_id for "Main")
"""

from __future__ import annotations

import datetime
from loguru import logger

from database.models import Portfolio, PortfolioPosition
from database.repositories import (
    get_portfolio_by_name,
    get_portfolio_by_id,
    insert_portfolio,
    open_position as _repo_open,
    close_position as _repo_close,
    get_open_positions as _repo_open_positions,
    get_position_history as _repo_history,
    get_exposure as _repo_exposure,
    get_latest_price,
)


# ── Portfolio helpers ─────────────────────────────────────────────────────────

def get_or_create_main() -> int:
    """
    Return the id of the "Main" portfolio.
    Creates it if it doesn't exist (idempotent — safe to call on every run).
    """
    row = get_portfolio_by_name("Main")
    if row:
        return row["id"]
    pid = insert_portfolio(Portfolio(
        name="Main",
        currency="USD",
        description="Default portfolio — tracks positions linked to MarketAgent signals.",
    ))
    logger.info(f"Portfolio 'Main' created with id={pid}")
    return pid


def get_portfolio(portfolio_id: int) -> dict | None:
    """Return portfolio metadata by id."""
    return get_portfolio_by_id(portfolio_id)


# ── Position lifecycle ────────────────────────────────────────────────────────

def open_position(
    portfolio_id: int,
    watchlist_id: int,
    entry_price: float,
    quantity: float,
    direction: str = "LONG",
    signal_id: int | None = None,
    entry_date: datetime.date | None = None,
    stop_loss: float | None = None,
    take_profit: float | None = None,
    fees: float | None = None,
    notes: str | None = None,
) -> int:
    """
    Open a new position in the portfolio.

    Parameters
    ----------
    portfolio_id : int       Target portfolio (use get_or_create_main() if unsure)
    watchlist_id : int       Asset being positioned
    entry_price  : float     Price at which the position is entered
    quantity     : float     Number of shares / coins / units (supports fractional)
    direction    : str       'LONG' or 'SHORT'  (default 'LONG')
    signal_id    : int|None  Signal that triggered this position (links to V2 learning)
    entry_date   : date|None Defaults to today (UTC)
    stop_loss    : float|None Price level to exit if move is adverse
    take_profit  : float|None Price level to take profit
    fees         : float|None Entry-side commission in portfolio currency (USD)
    notes        : str|None  Free-text annotation

    Returns
    -------
    int : new PortfolioPosition.id
    """
    if direction not in ("LONG", "SHORT"):
        raise ValueError(f"direction must be 'LONG' or 'SHORT', got '{direction}'")
    if entry_price <= 0:
        raise ValueError(f"entry_price must be positive, got {entry_price}")
    if quantity <= 0:
        raise ValueError(f"quantity must be positive, got {quantity}")

    pos = PortfolioPosition(
        portfolio_id=portfolio_id,
        watchlist_id=watchlist_id,
        signal_id=signal_id,
        direction=direction,
        status="OPEN",
        entry_date=entry_date or datetime.date.today(),
        entry_price=entry_price,
        quantity=quantity,
        stop_loss=stop_loss,
        take_profit=take_profit,
        fees=fees,
        notes=notes,
    )
    position_id = _repo_open(pos)
    logger.info(
        f"Position opened | id={position_id} | portfolio={portfolio_id} "
        f"| wid={watchlist_id} | {direction} {quantity} @ {entry_price} "
        f"| signal_id={signal_id}"
    )
    return position_id


def close_position(
    position_id: int,
    exit_price: float,
    exit_date: datetime.date | None = None,
    fees: float | None = None,
) -> dict:
    """
    Close an open position and return a P&L summary dict.

    Returns
    -------
    dict with keys: position_id, exit_price, exit_date,
                    realized_pnl_pct, realized_pnl_usd, fees
    """
    if exit_price <= 0:
        raise ValueError(f"exit_price must be positive, got {exit_price}")

    ed = exit_date or datetime.date.today()
    _repo_close(position_id, ed, exit_price, fees)

    # Re-fetch to return accurate P&L (computed in repo)
    from database.db_client import execute_query
    rows = execute_query(
        "SELECT realized_pnl_pct, realized_pnl_usd, fees "
        "FROM PortfolioPosition WHERE id = :pid",
        {"pid": position_id},
    )
    row = rows[0] if rows else {}
    summary = {
        "position_id":      position_id,
        "exit_price":       exit_price,
        "exit_date":        ed.isoformat(),
        "realized_pnl_pct": float(row.get("realized_pnl_pct") or 0),
        "realized_pnl_usd": float(row.get("realized_pnl_usd") or 0),
        "fees":             float(row.get("fees") or 0),
    }
    logger.info(
        f"Position closed | id={position_id} | exit={exit_price} "
        f"| pnl={summary['realized_pnl_pct']:+.2f}% "
        f"({summary['realized_pnl_usd']:+.2f} USD)"
    )
    return summary


# ── Query helpers ─────────────────────────────────────────────────────────────

def get_open_positions(portfolio_id: int) -> list[dict]:
    """Return all OPEN positions with asset and signal metadata."""
    return _repo_open_positions(portfolio_id)


def get_position_history(portfolio_id: int, days: int = 90) -> list[dict]:
    """Return CLOSED positions from the last N days."""
    return _repo_history(portfolio_id, days)


def get_exposure(portfolio_id: int) -> dict:
    """
    Return exposure breakdown for OPEN positions.

    Returns
    -------
    dict:
        by_type   : list[dict]  — {asset_type, position_count, notional_value}
        by_sector : list[dict]  — {sector, position_count, notional_value}
        total_notional : float
        position_count : int
    """
    rows = _repo_exposure(portfolio_id)

    by_type: dict[str, dict] = {}
    by_sector: dict[str, dict] = {}
    total_notional = 0.0
    total_count = 0

    for r in rows:
        at  = r["asset_type"] or "UNKNOWN"
        sec = r["sector"] or "Unclassified"
        n   = float(r["notional_value"] or 0)
        cnt = int(r["position_count"] or 0)

        # by asset_type
        if at not in by_type:
            by_type[at] = {"asset_type": at, "position_count": 0, "notional_value": 0.0}
        by_type[at]["position_count"] += cnt
        by_type[at]["notional_value"] += n

        # by sector
        if sec not in by_sector:
            by_sector[sec] = {"sector": sec, "position_count": 0, "notional_value": 0.0}
        by_sector[sec]["position_count"] += cnt
        by_sector[sec]["notional_value"] += n

        total_notional += n
        total_count    += cnt

    return {
        "by_type":       sorted(by_type.values(),   key=lambda x: x["notional_value"], reverse=True),
        "by_sector":     sorted(by_sector.values(), key=lambda x: x["notional_value"], reverse=True),
        "total_notional": round(total_notional, 2),
        "position_count": total_count,
    }


def get_portfolio_summary(portfolio_id: int) -> dict:
    """
    Return a high-level summary of portfolio health.

    Unrealized P&L is estimated using the most recent closing price in
    AssetPrices — it is an approximation (not live data).

    Returns
    -------
    dict: open_count, closed_count_90d, total_notional,
          unrealized_pnl_est_usd, realized_pnl_30d_usd,
          win_count_30d, loss_count_30d
    """
    open_pos   = get_open_positions(portfolio_id)
    closed_pos = get_position_history(portfolio_id, days=90)

    total_notional       = 0.0
    unrealized_pnl_est   = 0.0

    for pos in open_pos:
        entry = float(pos["entry_price"])
        qty   = float(pos["quantity"])
        direction = pos["direction"]

        # Estimate current value from latest DB price
        latest = get_latest_price(pos["watchlist_id"])
        if latest:
            current = float(latest["close_price"])
            if direction == "LONG":
                unrealized_pnl_est += (current - entry) * qty
            else:
                unrealized_pnl_est += (entry - current) * qty

        total_notional += entry * qty

    # Closed positions from last 30 days
    cutoff_30d = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    closed_30d = [p for p in closed_pos
                  if p.get("exit_date") and str(p["exit_date"]) >= cutoff_30d]

    realized_30d = sum(float(p.get("realized_pnl_usd") or 0) for p in closed_30d)
    wins_30d     = sum(1 for p in closed_30d if float(p.get("realized_pnl_usd") or 0) > 0)
    losses_30d   = sum(1 for p in closed_30d if float(p.get("realized_pnl_usd") or 0) < 0)

    return {
        "portfolio_id":           portfolio_id,
        "open_count":             len(open_pos),
        "closed_count_90d":       len(closed_pos),
        "total_notional":         round(total_notional, 2),
        "unrealized_pnl_est_usd": round(unrealized_pnl_est, 2),
        "realized_pnl_30d_usd":   round(realized_30d, 2),
        "win_count_30d":          wins_30d,
        "loss_count_30d":         losses_30d,
    }
