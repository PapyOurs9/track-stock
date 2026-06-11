"""
market_data/fundamentals_collector.py
Fetches fundamental data for STOCK assets via the provider layer.

Uses YFinanceProvider — never imports yfinance directly.
ETF and CRYPTO assets are skipped (fundamentals not applicable).
"""

from __future__ import annotations
from datetime import date
from loguru import logger

from market_data.provider_factory import get_provider_for
from database.repositories import get_active_assets
from database.db_client import execute_non_query
from config.settings import ASSET_TYPE_STOCK


def collect_fundamentals() -> None:
    """Fetch and upsert fundamentals for all active STOCK assets."""
    assets = get_active_assets(asset_type=ASSET_TYPE_STOCK)
    if not assets:
        logger.warning("collect_fundamentals: no active STOCK assets.")
        return

    logger.info(f"Collecting fundamentals for {len(assets)} stocks...")
    ok = failed = skipped = 0

    provider = get_provider_for(ASSET_TYPE_STOCK)

    for asset in assets:
        try:
            result = provider.get_fundamentals(asset["ticker"])
            if not result.success:
                logger.warning(
                    f"{asset['ticker']}: fundamentals unavailable — {result.error}"
                )
                skipped += 1
                continue

            _upsert_fundamentals(asset["id"], result.data)
            ok += 1

        except Exception as exc:
            logger.error(
                f"Fundamentals failed for {asset['ticker']}: {exc}"
            )
            failed += 1

    logger.info(
        f"Fundamentals collection complete — "
        f"ok={ok}, skipped={skipped}, failed={failed}."
    )


def _upsert_fundamentals(watchlist_id: int, data) -> None:
    """Insert or update a fundamentals row for today."""
    today = date.today().isoformat()

    # Check if a row exists for today
    from database.db_client import execute_query
    existing = execute_query(
        "SELECT id FROM fundamentals WHERE asset_id = :aid AND fetch_date = :d",
        {"aid": watchlist_id, "d": today},
    )

    if existing:
        execute_non_query(
            """
            UPDATE fundamentals
               SET pe_ratio       = :pe,
                   pb_ratio       = :pb,
                   ev_ebitda      = :ev,
                   eps            = :eps,
                   market_cap     = :mcap,
                   dividend_yield = :div
             WHERE asset_id = :aid AND fetch_date = :d
            """,
            {
                "pe": data.pe_ratio, "pb": data.pb_ratio,
                "ev": data.ev_ebitda, "eps": data.eps_ttm,
                "mcap": data.market_cap, "div": data.dividend_yield,
                "aid": watchlist_id, "d": today,
            },
        )
    else:
        execute_non_query(
            """
            INSERT INTO fundamentals
                (asset_id, fetch_date, pe_ratio, pb_ratio, ev_ebitda,
                 eps, market_cap, dividend_yield)
            VALUES
                (:aid, :d, :pe, :pb, :ev, :eps, :mcap, :div)
            """,
            {
                "aid": watchlist_id, "d": today,
                "pe": data.pe_ratio, "pb": data.pb_ratio,
                "ev": data.ev_ebitda, "eps": data.eps_ttm,
                "mcap": data.market_cap, "div": data.dividend_yield,
            },
        )
