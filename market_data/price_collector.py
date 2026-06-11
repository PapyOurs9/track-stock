"""
market_data/price_collector.py
Downloads and persists daily OHLCV data for STOCK, ETF, and FOREX assets.

Provider priority for STOCK/ETF:
  1. FinnhubProvider  (when FINNHUB symbol registered)
  2. YFinanceProvider (fallback when no Finnhub symbol)

FOREX: TwelveDataProvider only (symbol registered as TWELVEDATA provider).
"""

from __future__ import annotations
from datetime import date, timedelta
from loguru import logger

from market_data.provider_factory import get_provider_for, get_yfinance_provider
from database.repositories import (
    get_active_assets, upsert_prices, get_latest_price,
    get_provider_symbol,
)
from database.models import AssetPrice
from config.settings import ASSET_TYPE_STOCK, ASSET_TYPE_ETF, ASSET_TYPE_FOREX


def collect_prices(asset_types: list[str] | None = None) -> None:
    """
    Collect and store daily OHLCV for STOCK, ETF, and FOREX assets.

    asset_types: optional filter — defaults to ['STOCK', 'ETF', 'FOREX']
    """
    if asset_types is None:
        asset_types = [ASSET_TYPE_STOCK, ASSET_TYPE_ETF, ASSET_TYPE_FOREX]

    assets = []
    for at in asset_types:
        if at in (ASSET_TYPE_STOCK, ASSET_TYPE_ETF, ASSET_TYPE_FOREX):
            assets.extend(get_active_assets(asset_type=at))

    if not assets:
        logger.warning("collect_prices: no active STOCK/ETF/FOREX assets found.")
        return

    logger.info(f"Collecting prices for {len(assets)} assets...")
    ok = failed = 0

    for asset in assets:
        try:
            _collect_single(asset)
            ok += 1
        except Exception as exc:
            logger.error(f"Price collection failed for {asset['ticker']}: {exc}")
            failed += 1

    logger.info(f"Price collection complete — ok={ok}, failed={failed}.")


def _collect_single(asset: dict) -> None:
    watchlist_id = asset["id"]
    asset_type   = asset["asset_type"]
    ticker       = asset["ticker"]

    provider, provider_symbol = _resolve_provider(asset)

    if provider is None or provider_symbol is None:
        return

    latest = get_latest_price(watchlist_id)
    if latest:
        start = latest["price_date"] + timedelta(days=1)
    else:
        start = date.today() - timedelta(days=730)

    end = date.today()

    if start > end:
        logger.debug(f"{ticker}: prices up to date.")
        return

    result = provider.get_ohlcv(provider_symbol, start, end)

    if not result.success:
        logger.warning(
            f"[{result.source}] {ticker} ({provider_symbol}): "
            f"OHLCV fetch failed — {result.error}"
        )
        return

    bars = result.data
    if not bars:
        logger.debug(f"{ticker}: no new bars returned.")
        return

    prices = [
        AssetPrice(
            watchlist_id=watchlist_id,
            price_date=bar.date,
            open_price=bar.open,
            high_price=bar.high,
            low_price=bar.low,
            close_price=bar.close,
            adj_close=bar.adj_close,
            volume=bar.volume,
            source=result.source,
        )
        for bar in bars
    ]

    upsert_prices(prices)
    logger.info(
        f"[{result.source}] {ticker} ({provider_symbol}): {len(prices)} price rows stored."
    )


def _resolve_provider(asset: dict):
    """
    Determine the correct provider and symbol for an asset.

    STOCK/ETF:
      Try FINNHUB symbol first — use FinnhubProvider.
      Fall back to YFINANCE symbol — use YFinanceProvider.

    FOREX:
      Use TWELVEDATA symbol only — TwelveDataProvider.

    Returns (provider, provider_symbol) or (None, None) if no symbol found.
    """
    watchlist_id = asset["id"]
    asset_type   = asset["asset_type"]
    ticker       = asset["ticker"]

    if asset_type in (ASSET_TYPE_STOCK, ASSET_TYPE_ETF):
        finnhub_sym = get_provider_symbol(watchlist_id, "FINNHUB")
        if finnhub_sym:
            logger.debug(f"{ticker}: using FINNHUB symbol '{finnhub_sym}'")
            return get_provider_for(asset_type), finnhub_sym

        yfinance_sym = get_provider_symbol(watchlist_id, "YFINANCE")
        if yfinance_sym:
            logger.debug(f"{ticker}: FINNHUB symbol not found — fallback to YFINANCE '{yfinance_sym}'")
            return get_yfinance_provider(), yfinance_sym

        logger.warning(
            f"{ticker}: no FINNHUB or YFINANCE symbol found. "
            f"Run: python manage_watchlist.py add-provider-symbol "
            f"--ticker {ticker} --provider FINNHUB --symbol <SYMBOL>"
        )
        return None, None

    if asset_type == ASSET_TYPE_FOREX:
        twelvedata_sym = get_provider_symbol(watchlist_id, "TWELVEDATA")
        if twelvedata_sym:
            logger.debug(f"{ticker}: using TWELVEDATA symbol '{twelvedata_sym}'")
            return get_provider_for(asset_type), twelvedata_sym

        logger.warning(
            f"{ticker}: no TWELVEDATA symbol found. "
            f"Run: python manage_watchlist.py add-provider-symbol "
            f"--ticker {ticker} --provider TWELVEDATA --symbol <BASE/QUOTE>"
        )
        return None, None

    logger.warning(f"{ticker}: unsupported asset_type '{asset_type}' in price_collector.")
    return None, None
