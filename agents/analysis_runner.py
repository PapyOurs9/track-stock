"""
agents/analysis_runner.py
Orchestrates indicator calculation and scoring for all active assets.

IMPORTANT — No global state:
  run_full_analysis() RETURNS list[ScoreBundle].
  It does NOT store results in a module-level variable.
  The caller (job_runner) passes bundles explicitly to evaluate_and_alert().
  This design is thread-safe and testable.
"""

from __future__ import annotations
from datetime import date
from loguru import logger

import pandas as pd
import numpy as np
from ta.momentum import RSIIndicator
from ta.trend import EMAIndicator, MACD
from ta.volatility import AverageTrueRange

from database.repositories import (
    get_active_assets, get_price_history, get_latest_crypto_metrics,
)
from database.db_client import execute_query
from database.models import ScoreBundle
from scoring.scoring_engine import score_asset
from config.settings import ASSET_TYPE_STOCK, ASSET_TYPE_ETF, ASSET_TYPE_CRYPTO


def run_full_analysis(
    asset_types: list[str] | None = None,
    horizon: str = "MEDIUM_TERM",
) -> list[ScoreBundle]:
    """
    Compute indicators and scores for all active assets of the given types.

    Parameters:
        asset_types : list of asset types to process — defaults to all three
        horizon     : 'MEDIUM_TERM' | 'LONG_TERM'  (stocks/ETF)
                      'SHORT_TERM' | 'MEDIUM_TERM' | 'LONG_TERM'  (crypto only)

    Returns:
        list[ScoreBundle] — one entry per successfully scored asset.
        Empty list on full failure (never raises).
    """
    if asset_types is None:
        asset_types = [ASSET_TYPE_STOCK, ASSET_TYPE_ETF, ASSET_TYPE_CRYPTO]

    crypto_metrics = get_latest_crypto_metrics()
    bundles: list[ScoreBundle] = []

    for asset_type in asset_types:
        assets = get_active_assets(asset_type=asset_type)
        for asset in assets:
            try:
                bundle = _analyse_asset(asset, crypto_metrics, horizon)
                if bundle is not None:
                    bundles.append(bundle)
            except Exception as exc:
                logger.error(
                    f"Analysis failed for {asset['ticker']}: {exc}"
                )

    logger.info(
        f"Analysis complete — {len(bundles)} assets scored "
        f"[types={asset_types}, horizon={horizon}]."
    )
    return bundles


def _analyse_asset(
    asset: dict,
    crypto_metrics: dict | None,
    horizon: str,
) -> ScoreBundle | None:
    rows = get_price_history(asset["id"], days=250)
    if len(rows) < 20:
        logger.warning(
            f"{asset['ticker']}: insufficient price history "
            f"({len(rows)} rows — need ≥20). Skipping."
        )
        return None

    df = pd.DataFrame(rows)
    df["close_price"] = pd.to_numeric(df["close_price"])
    df["high_price"]  = pd.to_numeric(df["high_price"],  errors="coerce")
    df["low_price"]   = pd.to_numeric(df["low_price"],   errors="coerce")
    df["volume"]      = pd.to_numeric(df["volume"],      errors="coerce")
    df = df.sort_values("price_date").reset_index(drop=True)

    close  = df["close_price"]
    high   = df["high_price"]
    low    = df["low_price"]
    volume = df["volume"]

    # ── Technical indicators ──────────────────────────────────────────────────
    ema20  = _last(EMAIndicator(close, window=20).ema_indicator()) if len(df) >= 20  else None
    ema50  = _last(EMAIndicator(close, window=50).ema_indicator()) if len(df) >= 50  else None
    ema200 = _last(EMAIndicator(close, window=200).ema_indicator()) if len(df) >= 200 else None

    rsi14 = _last(RSIIndicator(close, window=14).rsi()) if len(df) >= 15 else None

    macd_ind     = MACD(close)
    macd_line    = _last(macd_ind.macd())
    macd_sig     = _last(macd_ind.macd_signal())

    atr14 = None
    if high.notna().sum() >= 14 and low.notna().sum() >= 14:
        atr14 = _last(AverageTrueRange(high, low, close, window=14).average_true_range())

    vol_ratio = None
    if volume.notna().sum() >= 20:
        avg_vol = volume.tail(20).mean()
        if avg_vol and float(avg_vol) > 0:
            vol_ratio = float(volume.iloc[-1]) / float(avg_vol)

    # ATH computed dynamically from stored price history
    high_52w   = float(close.tail(252).max()) if len(df) >= 5 else None
    prices_20d = list(close.tail(20).values)
    current    = float(close.iloc[-1])

    inp: dict = {
        "watchlist_id":     asset["id"],
        "ticker":           asset["ticker"],
        "asset_type":       asset["asset_type"],
        "close":            current,
        "ema20":            _sf(ema20),
        "ema50":            _sf(ema50),
        "ema200":           _sf(ema200),
        "rsi14":            _sf(rsi14),
        "macd_line":        _sf(macd_line),
        "macd_signal_line": _sf(macd_sig),
        "volume_ratio":     vol_ratio,
        "atr14":            _sf(atr14),
        "high_52w":         high_52w,
        "prices_20d":       prices_20d,
    }

    # ── Fundamentals (STOCK only) ─────────────────────────────────────────────
    if asset["asset_type"] == ASSET_TYPE_STOCK:
        fund = _get_latest_fundamentals(asset["id"])
        # sector_median_pe comes from DB table, not hardcoded
        median_pe = _get_sector_median_pe(asset.get("sector"))
        inp.update({
            "pe_ratio":         fund.get("pe_ratio"),
            "sector_median_pe": median_pe,
            "pb_ratio":         fund.get("pb_ratio"),
            "ev_ebitda":        fund.get("ev_ebitda"),
            "eps_current":      fund.get("eps"),
            "eps_previous":     _get_previous_year_eps(asset["id"]),
        })

    # ── Crypto metrics ────────────────────────────────────────────────────────
    if asset["asset_type"] == ASSET_TYPE_CRYPTO and crypto_metrics:
        # ATH calculated from all stored high prices — never hardcoded
        ath = _get_ath_from_db(asset["id"])
        inp.update({
            "fear_greed_index": crypto_metrics.get("fear_greed_index"),
            "btc_dominance":    crypto_metrics.get("btc_dominance"),
            "ath":              ath,
        })

    bundle = score_asset(inp)
    # Attach horizon so alert_engine can use it for message formatting
    bundle.__dict__["_horizon"] = horizon
    return bundle


# ── DB helpers ────────────────────────────────────────────────────────────────

def _get_latest_fundamentals(watchlist_id: int) -> dict:
    rows = execute_query(
        "SELECT TOP 1 * FROM fundamentals "
        "WHERE asset_id = :aid ORDER BY fetch_date DESC",
        {"aid": watchlist_id},
    )
    return rows[0] if rows else {}


def _get_previous_year_eps(watchlist_id: int) -> float | None:
    """Return EPS from ~1 year ago (nearest row ≥ 300 days old)."""
    from datetime import timedelta
    cutoff = (date.today() - timedelta(days=300)).isoformat()
    rows = execute_query(
        "SELECT TOP 1 eps FROM fundamentals "
        "WHERE asset_id = :aid AND fetch_date <= :cutoff "
        "  AND eps IS NOT NULL "
        "ORDER BY fetch_date DESC",
        {"aid": watchlist_id, "cutoff": cutoff},
    )
    return float(rows[0]["eps"]) if rows else None


def _get_sector_median_pe(sector: str | None) -> float | None:
    """Fetch sector median P/E from DB table SectorMedianPE."""
    if not sector:
        return None
    rows = execute_query(
        "SELECT median_pe FROM SectorMedianPE WHERE sector = :s",
        {"s": sector},
    )
    return float(rows[0]["median_pe"]) if rows else None


def _get_ath_from_db(watchlist_id: int) -> float | None:
    """Return the all-time high close price from stored history."""
    rows = execute_query(
        "SELECT MAX(high_price) AS ath FROM AssetPrices WHERE watchlist_id = :wid",
        {"wid": watchlist_id},
    )
    val = rows[0]["ath"] if rows else None
    return float(val) if val is not None else None


# ── Value helpers ─────────────────────────────────────────────────────────────

def _last(series: pd.Series) -> float | None:
    try:
        v = float(series.iloc[-1])
        return None if (v != v) else v   # NaN check
    except (IndexError, TypeError, ValueError):
        return None


def _sf(val) -> float | None:
    try:
        v = float(val)
        return None if (v != v) else v
    except (TypeError, ValueError):
        return None
