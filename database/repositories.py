"""
database/repositories.py
High-level CRUD — one function per operation, named parameters throughout.

SQLAlchemy syntax: :param_name (NOT the pyodbc '?' placeholder).
All functions use execute_query() / execute_non_query() / execute_many()
from db_client.py — never open connections directly.
"""

from __future__ import annotations
from datetime import date, datetime, timedelta
from typing import Optional

from loguru import logger
from database.db_client import execute_query, execute_non_query, execute_many
from database.models import (
    AssetPrice, Signal, Alert, SignalPerformance, CryptoMetrics, ProviderSymbol,
    Portfolio, PortfolioPosition,
)


# ══════════════════════════════════════════════════════════════ Watchlist

def get_active_assets(asset_type: str | None = None) -> list[dict]:
    if asset_type:
        return execute_query(
            "SELECT * FROM Watchlist WHERE is_active = 1 AND asset_type = :at",
            {"at": asset_type},
        )
    return execute_query("SELECT * FROM Watchlist WHERE is_active = 1")


def get_asset_by_ticker(ticker: str) -> dict | None:
    rows = execute_query(
        "SELECT * FROM Watchlist WHERE ticker = :t", {"t": ticker}
    )
    return rows[0] if rows else None


# ══════════════════════════════════════════════════════════════ AssetProviderSymbol

def get_provider_symbol(watchlist_id: int, provider_name: str) -> str | None:
    """
    Return the provider-specific symbol for an asset.
    Returns None if no mapping exists — caller should log a warning and skip.
    """
    rows = execute_query(
        "SELECT provider_symbol FROM AssetProviderSymbol "
        "WHERE watchlist_id = :wid AND provider_name = :prov",
        {"wid": watchlist_id, "prov": provider_name.upper()},
    )
    return rows[0]["provider_symbol"] if rows else None


def get_all_provider_symbols(provider_name: str) -> list[dict]:
    """Return all active watchlist assets with their provider symbol."""
    return execute_query(
        """
        SELECT w.id AS watchlist_id, w.ticker, w.name, w.asset_type,
               w.sector, w.is_active,
               p.provider_symbol, p.provider_name
        FROM Watchlist w
        JOIN AssetProviderSymbol p ON p.watchlist_id = w.id
        WHERE w.is_active = 1
          AND p.provider_name = :prov
        ORDER BY w.asset_type, w.ticker
        """,
        {"prov": provider_name.upper()},
    )


def get_watchlist_with_provider_symbols() -> list[dict]:
    """
    Return all watchlist assets joined to their best provider symbol.
    Used by manage_watchlist.py list — shows real symbols instead of NULL.
    Assets with no mapping return NULL for provider_name / provider_symbol.
    """
    return execute_query(
        """
        SELECT
            w.ticker,
            w.name,
            w.asset_type,
            w.sector,
            w.currency,
            w.is_active,
            p.provider_name,
            p.provider_symbol
        FROM Watchlist w
        LEFT JOIN AssetProviderSymbol p
            ON p.watchlist_id = w.id
           AND p.is_primary   = 1
        ORDER BY w.is_active DESC, w.asset_type, w.ticker
        """
    )


def insert_provider_symbol(ps: ProviderSymbol) -> int:
    rows = execute_query(
        """
        INSERT INTO AssetProviderSymbol
            (watchlist_id, provider_name, provider_symbol, is_primary, notes)
        OUTPUT INSERTED.id
        VALUES (:wid, :prov, :sym, :primary, :notes)
        """,
        {
            "wid":     ps.watchlist_id,
            "prov":    ps.provider_name.upper(),
            "sym":     ps.provider_symbol,
            "primary": 1 if ps.is_primary else 0,
            "notes":   ps.notes,
        },
    )
    return rows[0]["id"]


def upsert_provider_symbol(ps: ProviderSymbol) -> None:
    """Insert or update a provider symbol mapping."""
    existing = execute_query(
        "SELECT id FROM AssetProviderSymbol "
        "WHERE watchlist_id = :wid AND provider_name = :prov",
        {"wid": ps.watchlist_id, "prov": ps.provider_name.upper()},
    )
    if existing:
        execute_non_query(
            "UPDATE AssetProviderSymbol "
            "SET provider_symbol = :sym, is_primary = :primary, notes = :notes "
            "WHERE watchlist_id = :wid AND provider_name = :prov",
            {
                "sym":     ps.provider_symbol,
                "primary": 1 if ps.is_primary else 0,
                "notes":   ps.notes,
                "wid":     ps.watchlist_id,
                "prov":    ps.provider_name.upper(),
            },
        )
    else:
        insert_provider_symbol(ps)


# ══════════════════════════════════════════════════════════════ Watchlist management

def insert_asset(
    ticker: str, name: str, asset_type: str, exchange: str | None,
    sector: str | None, currency: str,
) -> int:
    """Insert a new asset and return its id."""
    rows = execute_query(
        """
        INSERT INTO Watchlist
            (ticker, name, asset_type, exchange, sector, currency, is_active)
        OUTPUT INSERTED.id
        VALUES (:t, :n, :at, :ex, :sec, :cur, 1)
        """,
        {
            "t":   ticker.upper(),
            "n":   name,
            "at":  asset_type.upper(),
            "ex":  exchange,
            "sec": sector,
            "cur": currency.upper(),
        },
    )
    return rows[0]["id"]


def set_asset_active(ticker: str, is_active: bool) -> bool:
    """Enable or disable an asset. Returns True if the asset was found."""
    n = execute_non_query(
        "UPDATE Watchlist SET is_active = :flag WHERE ticker = :t",
        {"flag": 1 if is_active else 0, "t": ticker.upper()},
    )
    return n > 0


def ticker_exists(ticker: str) -> bool:
    rows = execute_query(
        "SELECT COUNT(*) AS n FROM Watchlist WHERE ticker = :t",
        {"t": ticker.upper()},
    )
    return rows[0]["n"] > 0


# ══════════════════════════════════════════════════════════════ AssetPrices

def upsert_prices(prices: list[AssetPrice]) -> None:
    """
    Bulk-insert price bars, skipping rows that already exist
    (watchlist_id + price_date unique constraint).
    """
    sql = """
        IF NOT EXISTS (
            SELECT 1 FROM AssetPrices
            WHERE watchlist_id = :wid AND price_date = :pd
        )
        INSERT INTO AssetPrices
            (watchlist_id, price_date, open_price, high_price, low_price,
             close_price, adj_close, volume, source)
        VALUES
            (:wid, :pd, :op, :hp, :lp, :cp, :ac, :vol, :src)
    """
    params = [
        {
            "wid": p.watchlist_id, "pd":  p.price_date,
            "op":  p.open_price,   "hp":  p.high_price,
            "lp":  p.low_price,    "cp":  p.close_price,
            "ac":  p.adj_close,    "vol": p.volume,
            "src": p.source,
        }
        for p in prices
    ]
    execute_many(sql, params)


def get_price_history(watchlist_id: int, days: int = 250) -> list[dict]:
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    return execute_query(
        "SELECT * FROM AssetPrices "
        "WHERE watchlist_id = :wid AND price_date >= :cutoff "
        "ORDER BY price_date ASC",
        {"wid": watchlist_id, "cutoff": cutoff},
    )


def get_latest_price(watchlist_id: int) -> dict | None:
    rows = execute_query(
        "SELECT TOP 1 * FROM AssetPrices "
        "WHERE watchlist_id = :wid ORDER BY price_date DESC",
        {"wid": watchlist_id},
    )
    return rows[0] if rows else None


# ══════════════════════════════════════════════════════════════ Signals

def get_active_scoring_version_id() -> int | None:
    """Return the id of the currently active ScoringVersion (active_to IS NULL)."""
    rows = execute_query(
        "SELECT TOP 1 id FROM ScoringVersion "
        "WHERE active_to IS NULL ORDER BY active_from DESC"
    )
    return rows[0]["id"] if rows else None


def insert_signal(signal: Signal) -> int:
    """Insert a signal row (V2-aware) and return its new id."""
    rows = execute_query(
        """
        INSERT INTO Signals
            (watchlist_id, signal_date, signal_type, direction, horizon,
             price_at_signal, opportunity_score, risk_score, momentum_score,
             valuation_score, cycle_score, conviction_score,
             rsi_14, ema_20, ema_50, ema_200, macd, macd_signal,
             atr_14, volume_ratio, notes,
             label, reason, action,
             market_context, missing_data_fields, scoring_version_id)
        OUTPUT INSERTED.id
        VALUES
            (:wid, :sd, :st, :dir, :hor,
             :price, :opp, :risk, :mom,
             :val, :cyc, :conv,
             :rsi, :e20, :e50, :e200, :macd, :macd_sig,
             :atr, :vol, :notes,
             :label, :reason, :action,
             :mktctx, :missing, :sv_id)
        """,
        {
            "wid":      signal.watchlist_id,
            "sd":       signal.signal_date,
            "st":       signal.signal_type,
            "dir":      signal.direction,
            "hor":      signal.horizon,
            "price":    signal.price_at_signal,
            "opp":      signal.opportunity_score,
            "risk":     signal.risk_score,
            "mom":      signal.momentum_score,
            "val":      signal.valuation_score,
            "cyc":      signal.cycle_score,
            "conv":     signal.conviction_score,
            "rsi":      signal.rsi_14,
            "e20":      signal.ema_20,
            "e50":      signal.ema_50,
            "e200":     signal.ema_200,
            "macd":     signal.macd,
            "macd_sig": signal.macd_signal,
            "atr":      signal.atr_14,
            "vol":      signal.volume_ratio,
            "notes":    signal.notes,
            "label":    signal.label,
            "reason":   signal.reason,
            "action":   signal.action,
            "mktctx":   signal.market_context,
            "missing":  signal.missing_data_fields,
            "sv_id":    signal.scoring_version_id,
        },
    )
    return rows[0]["id"]


def get_recent_signals(watchlist_id: int, days: int = 7) -> list[dict]:
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
    return execute_query(
        "SELECT * FROM Signals "
        "WHERE watchlist_id = :wid AND signal_date >= :cutoff "
        "ORDER BY signal_date DESC",
        {"wid": watchlist_id, "cutoff": cutoff},
    )


# ══════════════════════════════════════════════════════════════ Alerts

def insert_alert(alert: Alert) -> int:
    rows = execute_query(
        """
        INSERT INTO Alerts
            (signal_id, watchlist_id, alert_type, channel,
             recipient, message_text, delivery_status)
        OUTPUT INSERTED.id
        VALUES (:sid, :wid, :at, :ch, :rec, :msg, :ds)
        """,
        {
            "sid": alert.signal_id,
            "wid": alert.watchlist_id,
            "at":  alert.alert_type,
            "ch":  alert.channel,
            "rec": alert.recipient,
            "msg": alert.message_text,
            "ds":  alert.delivery_status,
        },
    )
    return rows[0]["id"]


def mark_alert_sent(alert_id: int) -> None:
    execute_non_query(
        "UPDATE Alerts "
        "SET delivery_status = 'SENT', "
        "    delivery_timestamp = SYSUTCDATETIME() "
        "WHERE id = :aid",
        {"aid": alert_id},
    )


def mark_alert_failed(alert_id: int, error: str) -> None:
    execute_non_query(
        "UPDATE Alerts "
        "SET delivery_status = 'FAILED', error_detail = :err "
        "WHERE id = :aid",
        {"err": error[:500], "aid": alert_id},
    )


def alert_sent_recently(watchlist_id: int, cooldown_days: int) -> bool:
    cutoff = (datetime.utcnow() - timedelta(days=cooldown_days)).isoformat()
    rows = execute_query(
        "SELECT COUNT(*) AS cnt FROM Alerts "
        "WHERE watchlist_id = :wid "
        "  AND delivery_status = 'SENT' "
        "  AND alert_timestamp >= :cutoff",
        {"wid": watchlist_id, "cutoff": cutoff},
    )
    return rows[0]["cnt"] > 0


# ══════════════════════════════════════════════════════════════ SignalPerformance

def insert_performance_stubs(
    signal_id: int, watchlist_id: int, price_at_signal: float
) -> None:
    """Create PENDING rows for J+7 / J+30 / J+90 on signal creation."""
    execute_many(
        """
        INSERT INTO SignalPerformance
            (signal_id, watchlist_id, horizon_days, price_at_signal, result_label)
        VALUES (:sid, :wid, :h, :price, 'PENDING')
        """,
        [
            {"sid": signal_id, "wid": watchlist_id,
             "h": h, "price": price_at_signal}
            for h in [7, 30, 90]
        ],
    )


def get_matured_pending() -> list[dict]:
    """Return PENDING performance rows whose horizon date has arrived.
    Includes signal metadata needed for V2 outcome/drawdown computation."""
    return execute_query(
        """
        SELECT
            sp.id, sp.signal_id, sp.watchlist_id,
            sp.horizon_days, sp.price_at_signal,
            w.ticker, w.asset_type,
            s.signal_date, s.action, s.signal_type, s.label,
            DATEADD(DAY, sp.horizon_days, s.signal_date) AS target_date
        FROM SignalPerformance sp
        JOIN Signals   s ON s.id  = sp.signal_id
        JOIN Watchlist w ON w.id  = sp.watchlist_id
        WHERE sp.result_label = 'PENDING'
          AND DATEADD(DAY, sp.horizon_days, s.signal_date)
              <= CAST(SYSUTCDATETIME() AS DATE)
        """
    )


def get_price_history_range(
    watchlist_id: int,
    date_from: date,
    date_to: date,
) -> list[dict]:
    """Return price rows (ascending) for a specific date window.
    Used by performance_tracker for drawdown and volatility calculation."""
    return execute_query(
        "SELECT price_date, open_price, high_price, low_price, close_price, volume "
        "FROM AssetPrices "
        "WHERE watchlist_id = :wid "
        "  AND price_date  >= :dfrom "
        "  AND price_date  <= :dto "
        "ORDER BY price_date ASC",
        {"wid": watchlist_id, "dfrom": date_from.isoformat(),
         "dto": date_to.isoformat()},
    )


def update_performance(
    perf_id: int,
    price_at_check: float,
    pnl_pct: float,
    result_label: str,
    max_drawdown_pct: float | None = None,
    volatility_pct: float | None = None,
    outcome: str | None = None,
    outcome_reason: str | None = None,
) -> None:
    """Update a SignalPerformance row with resolved metrics (V2-aware)."""
    execute_non_query(
        """
        UPDATE SignalPerformance
           SET price_at_check   = :pac,
               pnl_pct          = :pnl,
               result_label     = :lbl,
               check_date       = CAST(SYSUTCDATETIME() AS DATE),
               max_drawdown_pct = :mdd,
               volatility_pct   = :vol,
               outcome          = :out,
               outcome_reason   = :ors
         WHERE id = :pid
        """,
        {
            "pac": price_at_check,
            "pnl": pnl_pct,
            "lbl": result_label,
            "pid": perf_id,
            "mdd": max_drawdown_pct,
            "vol": volatility_pct,
            "out": outcome,
            "ors": outcome_reason[:300] if outcome_reason else None,
        },
    )


# ══════════════════════════════════════════════════════════════ Post-mortem CRUD

def upsert_postmortem(
    signal_id: int,
    evaluation_period: str,        # '7D' | '30D' | '90D'
    outcome: str,                  # 'GOOD' | 'BAD' | 'NEUTRAL'
    what_went_right: str | None = None,
    what_went_wrong: str | None = None,
    likely_cause: str | None = None,
    false_positive_reason: str | None = None,
    false_negative_reason: str | None = None,
    suggested_rule_adjustment: str | None = None,
) -> int:
    """
    Insert or update a SignalPostMortem row.
    reviewed_by_human is always 0 — a human must explicitly approve.
    Returns the postmortem id.
    """
    existing = execute_query(
        "SELECT id FROM SignalPostMortem "
        "WHERE signal_id = :sid AND evaluation_period = :ep",
        {"sid": signal_id, "ep": evaluation_period},
    )
    if existing:
        execute_non_query(
            """
            UPDATE SignalPostMortem
               SET outcome                   = :out,
                   what_went_right           = :wgr,
                   what_went_wrong           = :wgw,
                   likely_cause              = :lc,
                   false_positive_reason     = :fpr,
                   false_negative_reason     = :fnr,
                   suggested_rule_adjustment = :sra
             WHERE signal_id = :sid AND evaluation_period = :ep
            """,
            {
                "out": outcome, "wgr": what_went_right, "wgw": what_went_wrong,
                "lc": likely_cause, "fpr": false_positive_reason,
                "fnr": false_negative_reason, "sra": suggested_rule_adjustment,
                "sid": signal_id, "ep": evaluation_period,
            },
        )
        return existing[0]["id"]
    else:
        rows = execute_query(
            """
            INSERT INTO SignalPostMortem
                (signal_id, evaluation_period, outcome,
                 what_went_right, what_went_wrong, likely_cause,
                 false_positive_reason, false_negative_reason,
                 suggested_rule_adjustment, reviewed_by_human)
            OUTPUT INSERTED.id
            VALUES (:sid, :ep, :out, :wgr, :wgw, :lc, :fpr, :fnr, :sra, 0)
            """,
            {
                "sid": signal_id, "ep": evaluation_period, "out": outcome,
                "wgr": what_went_right, "wgw": what_went_wrong,
                "lc": likely_cause, "fpr": false_positive_reason,
                "fnr": false_negative_reason, "sra": suggested_rule_adjustment,
            },
        )
        return rows[0]["id"]


def get_resolved_without_postmortem(horizon_days: int) -> list[dict]:
    """
    Return SignalPerformance rows that have a resolved outcome (not PENDING)
    but no corresponding SignalPostMortem entry yet.
    Includes signal metadata needed by postmortem_writer.
    """
    ep_map = {7: '7D', 30: '30D', 90: '90D'}
    ep = ep_map.get(horizon_days, '7D')
    return execute_query(
        """
        SELECT
            sp.id AS perf_id, sp.signal_id, sp.watchlist_id,
            sp.horizon_days, sp.price_at_signal, sp.pnl_pct,
            sp.max_drawdown_pct, sp.volatility_pct,
            sp.result_label, sp.outcome,
            w.ticker, w.asset_type, w.sector,
            s.signal_date, s.signal_type, s.action, s.label,
            s.scoring_version_id
        FROM SignalPerformance sp
        JOIN Signals   s ON s.id = sp.signal_id
        JOIN Watchlist w ON w.id = sp.watchlist_id
        WHERE sp.horizon_days  = :h
          AND sp.result_label != 'PENDING'
          AND NOT EXISTS (
              SELECT 1 FROM SignalPostMortem pm
              WHERE pm.signal_id = sp.signal_id
                AND pm.evaluation_period = :ep
          )
        ORDER BY s.signal_date DESC
        """,
        {"h": horizon_days, "ep": ep},
    )


# ══════════════════════════════════════════════════════════════ Strategy aggregation

def get_performance_for_aggregation(
    period_start: date,
    period_end: date,
) -> list[dict]:
    """
    Return resolved SignalPerformance rows within a date window.
    Used by strategy_aggregator to compute StrategyPerformance metrics.
    """
    return execute_query(
        """
        SELECT
            sp.horizon_days, sp.pnl_pct, sp.result_label,
            sp.max_drawdown_pct, sp.outcome,
            w.asset_type, w.sector,
            s.signal_type, s.action, s.label, s.scoring_version_id
        FROM SignalPerformance sp
        JOIN Signals   s ON s.id = sp.signal_id
        JOIN Watchlist w ON w.id = sp.watchlist_id
        WHERE s.signal_date >= :ps
          AND s.signal_date <= :pe
          AND sp.result_label != 'PENDING'
        ORDER BY s.signal_date DESC
        """,
        {"ps": period_start.isoformat(), "pe": period_end.isoformat()},
    )


def upsert_strategy_performance(
    asset_type: str,
    horizon: str,
    signal_type: str | None,
    period_start: date,
    period_end: date,
    total_signals: int,
    win_rate_7d: float | None = None,
    win_rate_30d: float | None = None,
    win_rate_90d: float | None = None,
    avg_return_7d: float | None = None,
    avg_return_30d: float | None = None,
    avg_return_90d: float | None = None,
    avg_drawdown: float | None = None,
    false_positive_rate: float | None = None,
    false_negative_rate: float | None = None,
    scoring_version_id: int | None = None,
) -> int:
    """
    Insert or update a StrategyPerformance row.
    UNIQUE constraint: (asset_type, horizon, signal_type, period_start, period_end).
    Returns the row id.
    """
    existing = execute_query(
        """
        SELECT id FROM StrategyPerformance
        WHERE asset_type   = :at
          AND horizon      = :hz
          AND signal_type  = :st
          AND period_start = :ps
          AND period_end   = :pe
        """,
        {"at": asset_type, "hz": horizon,
         "st": signal_type, "ps": period_start.isoformat(),
         "pe": period_end.isoformat()},
    )
    p = {
        "at": asset_type, "hz": horizon, "st": signal_type,
        "ps": period_start.isoformat(), "pe": period_end.isoformat(),
        "tot": total_signals, "wr7": win_rate_7d, "wr30": win_rate_30d,
        "wr90": win_rate_90d, "ar7": avg_return_7d, "ar30": avg_return_30d,
        "ar90": avg_return_90d, "mdd": avg_drawdown, "fpr": false_positive_rate,
        "fnr": false_negative_rate, "sv": scoring_version_id,
    }
    if existing:
        execute_non_query(
            """
            UPDATE StrategyPerformance
               SET total_signals       = :tot,
                   win_rate_7d         = :wr7,
                   win_rate_30d        = :wr30,
                   win_rate_90d        = :wr90,
                   avg_return_7d       = :ar7,
                   avg_return_30d      = :ar30,
                   avg_return_90d      = :ar90,
                   avg_drawdown        = :mdd,
                   false_positive_rate = :fpr,
                   false_negative_rate = :fnr,
                   scoring_version_id  = :sv
             WHERE asset_type   = :at AND horizon = :hz
               AND signal_type  = :st
               AND period_start = :ps AND period_end = :pe
            """, p,
        )
        return existing[0]["id"]
    else:
        rows = execute_query(
            """
            INSERT INTO StrategyPerformance
                (asset_type, horizon, signal_type, period_start, period_end,
                 total_signals, win_rate_7d, win_rate_30d, win_rate_90d,
                 avg_return_7d, avg_return_30d, avg_return_90d,
                 avg_drawdown, false_positive_rate, false_negative_rate,
                 scoring_version_id)
            OUTPUT INSERTED.id
            VALUES (:at, :hz, :st, :ps, :pe, :tot, :wr7, :wr30, :wr90,
                    :ar7, :ar30, :ar90, :mdd, :fpr, :fnr, :sv)
            """, p,
        )
        return rows[0]["id"]


# ══════════════════════════════════════════════════════════════ CryptoMetrics

def upsert_crypto_metrics(metrics: CryptoMetrics) -> None:
    today = metrics.metric_date

    existing = execute_query(
        "SELECT id FROM crypto_metrics WHERE metric_date = :d",
        {"d": today},
    )

    if existing:
        execute_non_query(
            """
            UPDATE crypto_metrics
               SET fear_greed_index  = :fgi,
                   fear_greed_label  = :fgl,
                   btc_dominance     = :dom,
                   total_market_cap  = :mcap,
                   btc_price         = :btcp,
                   eth_price         = :ethp
             WHERE metric_date = :d
            """,
            {
                "fgi":  metrics.fear_greed_index,
                "fgl":  metrics.fear_greed_label,
                "dom":  metrics.btc_dominance,
                "mcap": metrics.total_market_cap,
                "btcp": metrics.btc_price,
                "ethp": metrics.eth_price,
                "d":    today,
            },
        )
    else:
        execute_non_query(
            """
            INSERT INTO crypto_metrics
                (metric_date, fear_greed_index, fear_greed_label,
                 btc_dominance, total_market_cap, btc_price, eth_price)
            VALUES (:d, :fgi, :fgl, :dom, :mcap, :btcp, :ethp)
            """,
            {
                "d":    today,
                "fgi":  metrics.fear_greed_index,
                "fgl":  metrics.fear_greed_label,
                "dom":  metrics.btc_dominance,
                "mcap": metrics.total_market_cap,
                "btcp": metrics.btc_price,
                "ethp": metrics.eth_price,
            },
        )


def get_latest_crypto_metrics() -> dict | None:
    rows = execute_query(
        "SELECT TOP 1 * FROM crypto_metrics ORDER BY metric_date DESC"
    )
    return rows[0] if rows else None


# ══════════════════════════════════════════════════════════════ Portfolio

def get_portfolio_by_name(name: str) -> dict | None:
    rows = execute_query(
        "SELECT * FROM Portfolio WHERE name = :n", {"n": name}
    )
    return rows[0] if rows else None


def get_portfolio_by_id(portfolio_id: int) -> dict | None:
    rows = execute_query(
        "SELECT * FROM Portfolio WHERE id = :pid", {"pid": portfolio_id}
    )
    return rows[0] if rows else None


def insert_portfolio(p: Portfolio) -> int:
    rows = execute_query(
        """
        INSERT INTO Portfolio (name, currency, description, is_active)
        OUTPUT INSERTED.id
        VALUES (:n, :cur, :desc, :active)
        """,
        {"n": p.name, "cur": p.currency, "desc": p.description,
         "active": 1 if p.is_active else 0},
    )
    return rows[0]["id"]


# ── PortfolioPosition ─────────────────────────────────────────────────────────

def open_position(pos: PortfolioPosition) -> int:
    """Insert a new OPEN position and return its id."""
    rows = execute_query(
        """
        INSERT INTO PortfolioPosition
            (portfolio_id, watchlist_id, signal_id, direction, status,
             entry_date, entry_price, quantity,
             stop_loss, take_profit, fees, notes)
        OUTPUT INSERTED.id
        VALUES
            (:pid, :wid, :sid, :dir, 'OPEN',
             :edate, :eprice, :qty,
             :sl, :tp, :fees, :notes)
        """,
        {
            "pid":    pos.portfolio_id,
            "wid":    pos.watchlist_id,
            "sid":    pos.signal_id,
            "dir":    pos.direction,
            "edate":  pos.entry_date,
            "eprice": pos.entry_price,
            "qty":    pos.quantity,
            "sl":     pos.stop_loss,
            "tp":     pos.take_profit,
            "fees":   pos.fees,
            "notes":  pos.notes,
        },
    )
    return rows[0]["id"]


def close_position(
    position_id: int,
    exit_date: "date",
    exit_price: float,
    fees: float | None = None,
) -> None:
    """Mark a position CLOSED and record exit + realized P&L."""
    # Fetch entry data to compute P&L
    rows = execute_query(
        "SELECT entry_price, quantity, direction, fees AS entry_fees "
        "FROM PortfolioPosition WHERE id = :pid",
        {"pid": position_id},
    )
    if not rows:
        raise ValueError(f"Position {position_id} not found")

    row        = rows[0]
    entry      = float(row["entry_price"])
    qty        = float(row["quantity"])
    direction  = row["direction"]
    total_fees = (fees or 0) + float(row["entry_fees"] or 0)

    if direction == 'LONG':
        pnl_usd = (exit_price - entry) * qty - total_fees
        pnl_pct = (exit_price - entry) / entry * 100 if entry else 0
    else:  # SHORT
        pnl_usd = (entry - exit_price) * qty - total_fees
        pnl_pct = (entry - exit_price) / entry * 100 if entry else 0

    execute_non_query(
        """
        UPDATE PortfolioPosition
           SET status           = 'CLOSED',
               exit_date        = :edate,
               exit_price       = :eprice,
               fees              = :fees,
               realized_pnl_pct = :pct,
               realized_pnl_usd = :usd
         WHERE id = :pid
        """,
        {
            "edate":  exit_date,
            "eprice": exit_price,
            "fees":   total_fees,
            "pct":    round(pnl_pct, 4),
            "usd":    round(pnl_usd, 4),
            "pid":    position_id,
        },
    )


def get_open_positions(portfolio_id: int) -> list[dict]:
    """Return all OPEN positions for a portfolio, joined to asset info."""
    return execute_query(
        """
        SELECT
            pp.id, pp.portfolio_id, pp.watchlist_id, pp.signal_id,
            pp.direction, pp.status,
            pp.entry_date, pp.entry_price, pp.quantity,
            pp.stop_loss, pp.take_profit, pp.fees, pp.notes,
            pp.created_at,
            w.ticker, w.name AS asset_name, w.asset_type, w.sector,
            s.conviction_score, s.direction AS signal_direction,
            s.label AS signal_label
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        LEFT JOIN Signals s ON s.id = pp.signal_id
        WHERE pp.portfolio_id = :pid
          AND pp.status = 'OPEN'
        ORDER BY pp.entry_date DESC
        """,
        {"pid": portfolio_id},
    )


def get_position_history(portfolio_id: int, days: int = 90) -> list[dict]:
    """Return CLOSED positions from the last N days."""
    cutoff = (__import__("datetime").date.today()
              - __import__("datetime").timedelta(days=days)).isoformat()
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


def get_exposure(portfolio_id: int) -> list[dict]:
    """Return open position exposure grouped by asset_type and sector."""
    return execute_query(
        """
        SELECT
            w.asset_type,
            w.sector,
            COUNT(pp.id)                   AS position_count,
            SUM(pp.entry_price * pp.quantity) AS notional_value
        FROM PortfolioPosition pp
        JOIN Watchlist w ON w.id = pp.watchlist_id
        WHERE pp.portfolio_id = :pid
          AND pp.status = 'OPEN'
        GROUP BY w.asset_type, w.sector
        ORDER BY notional_value DESC
        """,
        {"pid": portfolio_id},
    )


# ══════════════════════════════════════════════════════════════ SystemLogs

def log_to_db(
    level: str,
    module: str,
    message: str,
    job_name: str | None  = None,
    duration_ms: int | None = None,
    stack_trace: str | None = None,
) -> None:
    """Write a log entry to SystemLogs. Never raises — logging must not crash the app."""
    try:
        execute_non_query(
            """
            INSERT INTO SystemLogs
                (log_level, module, job_name, message, duration_ms, stack_trace)
            VALUES (:lvl, :mod, :job, :msg, :dur, :tb)
            """,
            {
                "lvl": level,
                "mod": module,
                "job": job_name,
                "msg": message[:4000],
                "dur": duration_ms,
                "tb":  stack_trace,
            },
        )
    except Exception:
        # Silently swallow — DB logging must never crash the main process
        pass
