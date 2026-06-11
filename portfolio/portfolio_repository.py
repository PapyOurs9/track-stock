"""
portfolio/portfolio_repository.py
All SQL operations for the portfolio module.

One function per operation. No business logic here — use portfolio_calculator.py
for derived computations. All queries use SQLAlchemy named parameters.

Tables: Portfolio, PortfolioPosition, PortfolioTransactions,
        PortfolioSnapshot, ImportLog
"""

from __future__ import annotations

import datetime
from typing import Any

from database.db_client import execute_query, execute_non_query, execute_many


# ══════════════════════════════════════════════════════════════ Portfolio

def get_portfolio_by_id(portfolio_id: int) -> dict | None:
    rows = execute_query(
        "SELECT * FROM Portfolio WHERE id = :pid", {"pid": portfolio_id}
    )
    return rows[0] if rows else None


def get_portfolio_by_name(name: str) -> dict | None:
    rows = execute_query(
        "SELECT * FROM Portfolio WHERE name = :n", {"n": name}
    )
    return rows[0] if rows else None


def get_all_portfolios(active_only: bool = True) -> list[dict]:
    if active_only:
        return execute_query(
            "SELECT * FROM Portfolio WHERE is_active = 1 ORDER BY name"
        )
    return execute_query("SELECT * FROM Portfolio ORDER BY name")


def create_portfolio(
    name: str,
    currency: str = "USD",
    description: str | None = None,
) -> int:
    rows = execute_query(
        """
        INSERT INTO Portfolio (name, currency, description, is_active)
        OUTPUT INSERTED.id
        VALUES (:n, :cur, :desc, 1)
        """,
        {"n": name, "cur": currency, "desc": description},
    )
    return rows[0]["id"]


def get_or_create_main_portfolio() -> int:
    """Idempotent — returns id of 'Main' portfolio, creating it if needed."""
    row = get_portfolio_by_name("Main")
    if row:
        return row["id"]
    return create_portfolio(
        "Main", "USD",
        "Default portfolio — tracks positions linked to MarketAgent signals.",
    )


# ══════════════════════════════════════════════════════════════ PortfolioPosition

def insert_position(
    portfolio_id: int,
    watchlist_id: int,
    entry_date: datetime.date,
    entry_price: float,
    quantity: float,
    direction: str = "LONG",
    signal_id: int | None = None,
    stop_loss: float | None = None,
    take_profit: float | None = None,
    currency: str | None = None,
    fx_rate_to_portfolio: float | None = None,
    avg_cost: float | None = None,
    fees: float | None = None,
    notes: str | None = None,
) -> int:
    rows = execute_query(
        """
        INSERT INTO PortfolioPosition
            (portfolio_id, watchlist_id, signal_id, direction, status,
             entry_date, entry_price, quantity,
             stop_loss, take_profit, fees, notes,
             currency, fx_rate_to_portfolio, avg_cost)
        OUTPUT INSERTED.id
        VALUES
            (:pid, :wid, :sid, :dir, 'OPEN',
             :edate, :eprice, :qty,
             :sl, :tp, :fees, :notes,
             :cur, :fx, :avgc)
        """,
        {
            "pid":   portfolio_id,
            "wid":   watchlist_id,
            "sid":   signal_id,
            "dir":   direction,
            "edate": entry_date,
            "eprice":entry_price,
            "qty":   quantity,
            "sl":    stop_loss,
            "tp":    take_profit,
            "fees":  fees,
            "notes": notes,
            "cur":   currency,
            "fx":    fx_rate_to_portfolio,
            "avgc":  avg_cost if avg_cost is not None else entry_price,
        },
    )
    return rows[0]["id"]


def close_position(
    position_id: int,
    exit_date: datetime.date,
    exit_price: float,
    realized_pnl_pct: float,
    realized_pnl_usd: float,
    fees: float,
) -> None:
    execute_non_query(
        """
        UPDATE PortfolioPosition
           SET status           = 'CLOSED',
               exit_date        = :edate,
               exit_price       = :eprice,
               realized_pnl_pct = :pct,
               realized_pnl_usd = :usd,
               fees             = :fees
         WHERE id = :pid
        """,
        {
            "edate":  exit_date,
            "eprice": exit_price,
            "pct":    round(realized_pnl_pct, 4),
            "usd":    round(realized_pnl_usd, 4),
            "fees":   fees,
            "pid":    position_id,
        },
    )


def get_position_by_id(position_id: int) -> dict | None:
    rows = execute_query(
        """
        SELECT pp.*, w.ticker, w.name AS asset_name, w.asset_type, w.sector
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        WHERE pp.id = :pid
        """,
        {"pid": position_id},
    )
    return rows[0] if rows else None


def get_open_positions(portfolio_id: int) -> list[dict]:
    return execute_query(
        """
        SELECT
            pp.id, pp.portfolio_id, pp.watchlist_id, pp.signal_id,
            pp.direction, pp.status,
            pp.entry_date, pp.entry_price, pp.quantity,
            pp.avg_cost, pp.currency, pp.fx_rate_to_portfolio,
            pp.stop_loss, pp.take_profit, pp.fees, pp.notes,
            pp.created_at,
            w.ticker, w.name AS asset_name, w.asset_type, w.sector,
            s.conviction_score, s.direction AS signal_direction,
            s.label AS signal_label, s.action AS signal_action
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        LEFT JOIN Signals s ON s.id = pp.signal_id
        WHERE pp.portfolio_id = :pid AND pp.status = 'OPEN'
        ORDER BY pp.entry_date DESC
        """,
        {"pid": portfolio_id},
    )


def get_closed_positions(portfolio_id: int, days: int = 90) -> list[dict]:
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    return execute_query(
        """
        SELECT
            pp.id, pp.watchlist_id, pp.signal_id,
            pp.direction, pp.status,
            pp.entry_date, pp.entry_price, pp.quantity,
            pp.exit_date, pp.exit_price,
            pp.realized_pnl_pct, pp.realized_pnl_usd, pp.fees,
            w.ticker, w.name AS asset_name, w.asset_type, w.sector
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        WHERE pp.portfolio_id = :pid
          AND pp.status = 'CLOSED'
          AND pp.exit_date >= :cutoff
        ORDER BY pp.exit_date DESC
        """,
        {"pid": portfolio_id, "cutoff": cutoff},
    )


def get_positions_by_ticker(portfolio_id: int, ticker: str) -> list[dict]:
    """Return all open positions for a specific ticker."""
    return execute_query(
        """
        SELECT pp.*
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        WHERE pp.portfolio_id = :pid
          AND pp.status = 'OPEN'
          AND w.ticker = :tkr
        ORDER BY pp.entry_date
        """,
        {"pid": portfolio_id, "tkr": ticker.upper()},
    )


# ══════════════════════════════════════════════════════════════ PortfolioTransactions

def insert_transaction(
    portfolio_id: int,
    ticker: str,
    transaction_date: datetime.date,
    transaction_type: str,
    currency: str = "USD",
    quantity: float | None = None,
    price_per_unit: float | None = None,
    amount_local: float | None = None,
    fx_rate_to_usd: float = 1.0,
    commission: float = 0.0,
    position_id: int | None = None,
    watchlist_id: int | None = None,
    import_batch_id: int | None = None,
    asset_type: str | None = None,
    source: str = "MANUAL",
    raw_row: str | None = None,
    notes: str | None = None,
) -> int:
    amount_usd = (
        round(float(amount_local) * fx_rate_to_usd, 4)
        if amount_local is not None else None
    )
    rows = execute_query(
        """
        INSERT INTO PortfolioTransactions
            (portfolio_id, position_id, import_batch_id, watchlist_id,
             ticker, asset_type,
             transaction_date, transaction_type,
             quantity, price_per_unit,
             amount_local, currency, fx_rate_to_usd, amount_usd,
             commission, source, raw_row, notes)
        OUTPUT INSERTED.id
        VALUES
            (:pid, :pos_id, :batch_id, :wid,
             :tkr, :atype,
             :txdate, :txtype,
             :qty, :ppu,
             :amt, :cur, :fx, :amt_usd,
             :comm, :src, :raw, :notes)
        """,
        {
            "pid":      portfolio_id,
            "pos_id":   position_id,
            "batch_id": import_batch_id,
            "wid":      watchlist_id,
            "tkr":      ticker.upper(),
            "atype":    asset_type,
            "txdate":   transaction_date,
            "txtype":   transaction_type.upper(),
            "qty":      quantity,
            "ppu":      price_per_unit,
            "amt":      amount_local,
            "cur":      currency.upper(),
            "fx":       fx_rate_to_usd,
            "amt_usd":  amount_usd,
            "comm":     commission,
            "src":      source,
            "raw":      raw_row[:2000] if raw_row else None,
            "notes":    notes,
        },
    )
    return rows[0]["id"]


def bulk_insert_transactions(rows: list[dict]) -> int:
    """
    Bulk-insert pre-validated transaction dicts.
    Each dict must have all required columns as keys.
    Returns number of rows inserted.
    """
    if not rows:
        return 0
    sql = """
        INSERT INTO PortfolioTransactions
            (portfolio_id, position_id, import_batch_id, watchlist_id,
             ticker, asset_type,
             transaction_date, transaction_type,
             quantity, price_per_unit,
             amount_local, currency, fx_rate_to_usd, amount_usd,
             commission, source, raw_row, notes)
        VALUES
            (:portfolio_id, :position_id, :import_batch_id, :watchlist_id,
             :ticker, :asset_type,
             :transaction_date, :transaction_type,
             :quantity, :price_per_unit,
             :amount_local, :currency, :fx_rate_to_usd, :amount_usd,
             :commission, :source, :raw_row, :notes)
    """
    execute_many(sql, rows)
    return len(rows)


def get_transactions(
    portfolio_id: int,
    ticker: str | None = None,
    transaction_type: str | None = None,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
) -> list[dict]:
    where = ["t.portfolio_id = :pid"]
    params: dict[str, Any] = {"pid": portfolio_id}

    if ticker:
        where.append("t.ticker = :tkr")
        params["tkr"] = ticker.upper()
    if transaction_type:
        where.append("t.transaction_type = :txtype")
        params["txtype"] = transaction_type.upper()
    if date_from:
        where.append("t.transaction_date >= :dfrom")
        params["dfrom"] = date_from.isoformat()
    if date_to:
        where.append("t.transaction_date <= :dto")
        params["dto"] = date_to.isoformat()

    sql = (
        "SELECT t.* FROM PortfolioTransactions t "
        "WHERE " + " AND ".join(where) +
        " ORDER BY t.transaction_date ASC, t.id ASC"
    )
    return execute_query(sql, params)


def transaction_exists(
    portfolio_id: int,
    ticker: str,
    transaction_date: datetime.date,
    transaction_type: str,
    quantity: float | None,
) -> bool:
    """Duplicate detection for CSV import."""
    params: dict[str, Any] = {
        "pid":    portfolio_id,
        "tkr":    ticker.upper(),
        "txdate": transaction_date.isoformat(),
        "txtype": transaction_type.upper(),
    }
    if quantity is not None:
        sql = (
            "SELECT COUNT(*) AS n FROM PortfolioTransactions "
            "WHERE portfolio_id = :pid AND ticker = :tkr "
            "  AND transaction_date = :txdate "
            "  AND transaction_type = :txtype "
            "  AND ABS(ISNULL(quantity,0) - :qty) < 0.000001"
        )
        params["qty"] = quantity
    else:
        sql = (
            "SELECT COUNT(*) AS n FROM PortfolioTransactions "
            "WHERE portfolio_id = :pid AND ticker = :tkr "
            "  AND transaction_date = :txdate "
            "  AND transaction_type = :txtype "
            "  AND quantity IS NULL"
        )
    rows = execute_query(sql, params)
    return rows[0]["n"] > 0


# ══════════════════════════════════════════════════════════════ ImportLog

def create_import_log(
    portfolio_id: int,
    source: str = "REVOLUT_CSV",
    filename: str | None = None,
    file_hash: str | None = None,
) -> int:
    rows = execute_query(
        """
        INSERT INTO ImportLog
            (portfolio_id, source, filename, file_hash, status)
        OUTPUT INSERTED.id
        VALUES (:pid, :src, :fn, :fh, 'PENDING')
        """,
        {
            "pid": portfolio_id,
            "src": source,
            "fn":  filename,
            "fh":  file_hash,
        },
    )
    return rows[0]["id"]


def update_import_log(
    import_id: int,
    status: str,
    row_count_total: int,
    row_count_imported: int,
    row_count_skipped: int,
    row_count_errors: int,
    date_range_start: datetime.date | None = None,
    date_range_end: datetime.date | None = None,
    errors_detail: str | None = None,
) -> None:
    execute_non_query(
        """
        UPDATE ImportLog
           SET status             = :status,
               row_count_total    = :total,
               row_count_imported = :imported,
               row_count_skipped  = :skipped,
               row_count_errors   = :errors,
               date_range_start   = :dstart,
               date_range_end     = :dend,
               errors_detail      = :errs
         WHERE id = :iid
        """,
        {
            "status":   status,
            "total":    row_count_total,
            "imported": row_count_imported,
            "skipped":  row_count_skipped,
            "errors":   row_count_errors,
            "dstart":   date_range_start,
            "dend":     date_range_end,
            "errs":     errors_detail,
            "iid":      import_id,
        },
    )


def file_already_imported(portfolio_id: int, file_hash: str) -> bool:
    """Return True if this exact file (by SHA-256) was already imported successfully."""
    rows = execute_query(
        """
        SELECT COUNT(*) AS n FROM ImportLog
        WHERE portfolio_id = :pid
          AND file_hash = :fh
          AND status IN ('SUCCESS', 'PARTIAL')
        """,
        {"pid": portfolio_id, "fh": file_hash},
    )
    return rows[0]["n"] > 0


def get_import_logs(portfolio_id: int, limit: int = 20) -> list[dict]:
    return execute_query(
        """
        SELECT TOP (:lim) *
        FROM ImportLog
        WHERE portfolio_id = :pid
        ORDER BY import_timestamp DESC
        """,
        {"pid": portfolio_id, "lim": limit},
    )


# ══════════════════════════════════════════════════════════════ PortfolioSnapshot

def upsert_snapshot(
    portfolio_id: int,
    snapshot_date: datetime.date,
    total_cost_basis_usd: float | None,
    total_market_value_usd: float | None,
    unrealized_pnl_usd: float | None,
    unrealized_pnl_pct: float | None,
    realized_pnl_usd: float | None,
    dividends_usd: float | None,
    fees_usd: float | None,
    cash_balance_usd: float | None,
    position_count: int | None,
    largest_position_ticker: str | None,
    largest_position_pct: float | None,
    top_sector: str | None,
    top_sector_pct: float | None,
    notes: str | None = None,
) -> int:
    existing = execute_query(
        "SELECT id FROM PortfolioSnapshot "
        "WHERE portfolio_id = :pid AND snapshot_date = :d",
        {"pid": portfolio_id, "d": snapshot_date},
    )
    params = {
        "cb":    total_cost_basis_usd,
        "mv":    total_market_value_usd,
        "upnl":  unrealized_pnl_usd,
        "upct":  unrealized_pnl_pct,
        "rpnl":  realized_pnl_usd,
        "div":   dividends_usd,
        "fees":  fees_usd,
        "cash":  cash_balance_usd,
        "cnt":   position_count,
        "lptk":  largest_position_ticker,
        "lppct": largest_position_pct,
        "tsec":  top_sector,
        "tsecpct": top_sector_pct,
        "notes": notes,
    }
    if existing:
        execute_non_query(
            """
            UPDATE PortfolioSnapshot
               SET total_cost_basis_usd    = :cb,
                   total_market_value_usd  = :mv,
                   unrealized_pnl_usd      = :upnl,
                   unrealized_pnl_pct      = :upct,
                   realized_pnl_usd        = :rpnl,
                   dividends_usd           = :div,
                   fees_usd                = :fees,
                   cash_balance_usd        = :cash,
                   position_count          = :cnt,
                   largest_position_ticker = :lptk,
                   largest_position_pct    = :lppct,
                   top_sector              = :tsec,
                   top_sector_pct          = :tsecpct,
                   notes                   = :notes
             WHERE id = :sid
            """,
            {**params, "sid": existing[0]["id"]},
        )
        return existing[0]["id"]

    rows = execute_query(
        """
        INSERT INTO PortfolioSnapshot
            (portfolio_id, snapshot_date,
             total_cost_basis_usd, total_market_value_usd,
             unrealized_pnl_usd, unrealized_pnl_pct,
             realized_pnl_usd, dividends_usd, fees_usd,
             cash_balance_usd, position_count,
             largest_position_ticker, largest_position_pct,
             top_sector, top_sector_pct, notes)
        OUTPUT INSERTED.id
        VALUES
            (:pid, :d,
             :cb, :mv, :upnl, :upct,
             :rpnl, :div, :fees,
             :cash, :cnt,
             :lptk, :lppct, :tsec, :tsecpct, :notes)
        """,
        {**params, "pid": portfolio_id, "d": snapshot_date},
    )
    return rows[0]["id"]


def get_snapshots(
    portfolio_id: int,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
) -> list[dict]:
    where = ["portfolio_id = :pid"]
    params: dict[str, Any] = {"pid": portfolio_id}
    if date_from:
        where.append("snapshot_date >= :dfrom")
        params["dfrom"] = date_from.isoformat()
    if date_to:
        where.append("snapshot_date <= :dto")
        params["dto"] = date_to.isoformat()
    return execute_query(
        "SELECT * FROM PortfolioSnapshot WHERE "
        + " AND ".join(where)
        + " ORDER BY snapshot_date ASC",
        params,
    )


def get_latest_snapshot(portfolio_id: int) -> dict | None:
    rows = execute_query(
        "SELECT TOP 1 * FROM PortfolioSnapshot "
        "WHERE portfolio_id = :pid ORDER BY snapshot_date DESC",
        {"pid": portfolio_id},
    )
    return rows[0] if rows else None
