"""
portfolio/portfolio_calculator.py
Pure business logic for portfolio computations.

No direct DB access — all data is passed in as dicts.
All functions are deterministic and side-effect-free
(same inputs → same outputs).

Public API
----------
calc_position_pnl(entry_price, current_price, quantity,
                  direction, entry_fees, exit_fees) → dict
calc_weighted_avg_cost(transactions)               → float | None
calc_portfolio_totals(open_positions, prices)      → dict
calc_concentration(open_positions, prices)         → dict
build_snapshot_payload(portfolio_id, ...)          → dict
"""

from __future__ import annotations

import datetime
from typing import Any


# ══════════════════════════════════════════════════════════════ Position P&L

def calc_position_pnl(
    entry_price: float,
    current_price: float,
    quantity: float,
    direction: str = "LONG",
    entry_fees: float = 0.0,
    exit_fees: float = 0.0,
) -> dict:
    """
    Compute unrealised P&L for a single open position.

    Returns
    -------
    dict:
        cost_basis_usd  — entry_price * quantity + entry_fees
        market_value_usd— current_price * quantity
        unrealized_pnl_usd
        unrealized_pnl_pct
        return_on_cost_pct
    """
    ef = float(entry_fees or 0)
    xf = float(exit_fees or 0)

    cost_basis    = float(entry_price) * float(quantity) + ef
    market_value  = float(current_price) * float(quantity)

    if direction == "LONG":
        gross_pnl = market_value - float(entry_price) * float(quantity)
    else:  # SHORT
        gross_pnl = float(entry_price) * float(quantity) - market_value

    net_pnl = gross_pnl - xf

    pnl_pct = (
        net_pnl / cost_basis * 100
        if cost_basis > 0 else 0.0
    )

    return {
        "cost_basis_usd":   round(cost_basis, 4),
        "market_value_usd": round(market_value, 4),
        "unrealized_pnl_usd": round(net_pnl, 4),
        "unrealized_pnl_pct": round(pnl_pct, 4),
    }


def calc_closed_position_pnl(
    entry_price: float,
    exit_price: float,
    quantity: float,
    direction: str = "LONG",
    entry_fees: float = 0.0,
    exit_fees: float = 0.0,
) -> dict:
    """
    Compute realised P&L for a closed position.

    Returns
    -------
    dict: realized_pnl_usd, realized_pnl_pct, total_fees
    """
    total_fees = float(entry_fees or 0) + float(exit_fees or 0)

    if direction == "LONG":
        gross = (float(exit_price) - float(entry_price)) * float(quantity)
    else:
        gross = (float(entry_price) - float(exit_price)) * float(quantity)

    net = gross - total_fees
    cost = float(entry_price) * float(quantity)
    pct  = net / cost * 100 if cost > 0 else 0.0

    return {
        "realized_pnl_usd": round(net, 4),
        "realized_pnl_pct": round(pct, 4),
        "total_fees":        round(total_fees, 4),
    }


# ══════════════════════════════════════════════════════════════ Weighted avg cost

def calc_weighted_avg_cost(transactions: list[dict]) -> float | None:
    """
    Compute the weighted average cost per unit from a list of BUY transactions.

    Parameters
    ----------
    transactions : list[dict]
        Each dict must have 'transaction_type', 'quantity', 'price_per_unit'.
        Only BUY and TRANSFER_IN rows contribute to cost basis.
        SELL / SPLIT rows are ignored here (handled by position sizing logic).

    Returns
    -------
    float : weighted average cost, or None if no valid transactions.
    """
    total_cost = 0.0
    total_qty  = 0.0

    for tx in transactions:
        tx_type = (tx.get("transaction_type") or "").upper()
        if tx_type not in ("BUY", "TRANSFER_IN"):
            continue
        qty = float(tx.get("quantity") or 0)
        ppu = float(tx.get("price_per_unit") or 0)
        if qty <= 0 or ppu <= 0:
            continue
        total_cost += qty * ppu
        total_qty  += qty

    return round(total_cost / total_qty, 8) if total_qty > 0 else None


# ══════════════════════════════════════════════════════════════ Portfolio totals

def calc_portfolio_totals(
    open_positions: list[dict],
    prices: dict[int, float],         # watchlist_id → current_price
) -> dict:
    """
    Compute aggregate totals across all open positions.

    Parameters
    ----------
    open_positions : list[dict]  from portfolio_repository.get_open_positions()
    prices         : dict        {watchlist_id: current_close_price}

    Returns
    -------
    dict:
        total_cost_basis_usd
        total_market_value_usd
        unrealized_pnl_usd
        unrealized_pnl_pct
        position_count
    """
    total_cost   = 0.0
    total_value  = 0.0

    for pos in open_positions:
        wid       = pos["watchlist_id"]
        ep        = float(pos["entry_price"])
        qty       = float(pos["quantity"])
        fees      = float(pos.get("fees") or 0)
        direction = pos.get("direction", "LONG")

        cost = ep * qty + fees
        current = prices.get(wid)
        value   = float(current) * qty if current is not None else ep * qty

        total_cost  += cost
        total_value += value

    pnl     = total_value - total_cost
    pnl_pct = pnl / total_cost * 100 if total_cost > 0 else 0.0

    return {
        "total_cost_basis_usd":   round(total_cost,  4),
        "total_market_value_usd": round(total_value, 4),
        "unrealized_pnl_usd":     round(pnl,     4),
        "unrealized_pnl_pct":     round(pnl_pct, 4),
        "position_count":         len(open_positions),
    }


# ══════════════════════════════════════════════════════════════ Concentration

def calc_concentration(
    open_positions: list[dict],
    prices: dict[int, float],
) -> dict:
    """
    Compute portfolio concentration metrics.

    Parameters
    ----------
    open_positions : from get_open_positions()
    prices         : {watchlist_id: current_price}

    Returns
    -------
    dict:
        by_ticker  : list[{ticker, market_value_usd, pct_of_portfolio}]
        by_sector  : list[{sector, market_value_usd, pct_of_portfolio}]
        by_type    : list[{asset_type, market_value_usd, pct_of_portfolio}]
        total_market_value_usd
    """
    by_ticker: dict[str, float]     = {}
    by_sector: dict[str, float]     = {}
    by_type:   dict[str, float]     = {}
    total = 0.0

    for pos in open_positions:
        wid     = pos["watchlist_id"]
        ticker  = pos["ticker"]
        sector  = pos.get("sector") or "Unclassified"
        atype   = pos.get("asset_type") or "UNKNOWN"
        qty     = float(pos["quantity"])
        current = prices.get(wid) or float(pos["entry_price"])
        mv      = current * qty

        by_ticker[ticker]  = by_ticker.get(ticker,  0.0) + mv
        by_sector[sector]  = by_sector.get(sector,  0.0) + mv
        by_type[atype]     = by_type.get(atype,     0.0) + mv
        total += mv

    def _pct_list(d: dict, key_name: str) -> list[dict]:
        return sorted(
            [
                {
                    key_name:           k,
                    "market_value_usd": round(v, 2),
                    "pct_of_portfolio": round(v / total * 100, 2) if total > 0 else 0.0,
                }
                for k, v in d.items()
            ],
            key=lambda x: x["market_value_usd"],
            reverse=True,
        )

    return {
        "by_ticker":             _pct_list(by_ticker, "ticker"),
        "by_sector":             _pct_list(by_sector, "sector"),
        "by_type":               _pct_list(by_type,   "asset_type"),
        "total_market_value_usd": round(total, 2),
    }


# ══════════════════════════════════════════════════════════════ Snapshot payload

def build_snapshot_payload(
    portfolio_id: int,
    open_positions: list[dict],
    prices: dict[int, float],
    closed_positions_all: list[dict],
    dividends_usd: float = 0.0,
    fees_usd: float = 0.0,
    cash_balance_usd: float | None = None,
    snapshot_date: datetime.date | None = None,
) -> dict:
    """
    Assemble everything needed to call portfolio_repository.upsert_snapshot().

    Returns a flat dict ready to be unpacked as kwargs into upsert_snapshot().
    """
    totals        = calc_portfolio_totals(open_positions, prices)
    concentration = calc_concentration(open_positions, prices)

    realized_pnl = sum(
        float(p.get("realized_pnl_usd") or 0) for p in closed_positions_all
    )

    # Largest single position
    lp_ticker = None
    lp_pct    = None
    if concentration["by_ticker"]:
        lp = concentration["by_ticker"][0]
        lp_ticker = lp["ticker"]
        lp_pct    = lp["pct_of_portfolio"]

    # Top sector
    ts_name = None
    ts_pct  = None
    if concentration["by_sector"]:
        ts = concentration["by_sector"][0]
        ts_name = ts["sector"]
        ts_pct  = ts["pct_of_portfolio"]

    return {
        "portfolio_id":            portfolio_id,
        "snapshot_date":           snapshot_date or datetime.date.today(),
        "total_cost_basis_usd":    totals["total_cost_basis_usd"],
        "total_market_value_usd":  totals["total_market_value_usd"],
        "unrealized_pnl_usd":      totals["unrealized_pnl_usd"],
        "unrealized_pnl_pct":      totals["unrealized_pnl_pct"],
        "realized_pnl_usd":        round(realized_pnl, 4),
        "dividends_usd":           round(dividends_usd, 4),
        "fees_usd":                round(fees_usd, 4),
        "cash_balance_usd":        cash_balance_usd,
        "position_count":          totals["position_count"],
        "largest_position_ticker": lp_ticker,
        "largest_position_pct":    lp_pct,
        "top_sector":              ts_name,
        "top_sector_pct":          ts_pct,
    }
