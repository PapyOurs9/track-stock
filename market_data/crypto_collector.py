"""
market_data/crypto_collector.py
Collects crypto prices and global market metrics via the provider layer.

Collection is decoupled from analysis:
  collect_crypto_prices()  → called every 15 minutes (scheduler)
  collect_crypto_metrics() → called every 15 minutes (scheduler)
  Analysis and alerts      → called every 1 hour (separate scheduler job)

Uses CoinGeckoProvider — never imports requests or CoinGecko API directly.
"""

from __future__ import annotations
from datetime import date, timedelta
from loguru import logger

from market_data.provider_factory import get_provider_for, get_crypto_provider
from database.repositories import (
    get_active_assets, upsert_prices, get_latest_price,
    upsert_crypto_metrics, get_provider_symbol,
)
from database.models import AssetPrice, CryptoMetrics
from config.settings import ASSET_TYPE_CRYPTO

_PROVIDER_NAME = "COINGECKO"


def collect_crypto_prices() -> None:
    """
    Collect and store OHLCV for all active CRYPTO assets.
    Called every 15 minutes by the scheduler.
    """
    assets = get_active_assets(asset_type=ASSET_TYPE_CRYPTO)
    if not assets:
        logger.warning("collect_crypto_prices: no active CRYPTO assets.")
        return

    provider = get_crypto_provider()
    logger.info(f"Collecting crypto prices for {len(assets)} assets...")
    ok = failed = 0

    for asset in assets:
        try:
            _collect_single_crypto(asset, provider)
            ok += 1
        except Exception as exc:
            logger.error(f"Crypto price collection failed for {asset['ticker']}: {exc}")
            failed += 1

    logger.info(f"Crypto price collection complete — ok={ok}, failed={failed}.")


def collect_crypto_metrics() -> None:
    """
    Collect global crypto market metrics (Fear & Greed, BTC dominance, prices).
    Called every 15 minutes by the scheduler.
    """
    provider = get_crypto_provider()
    result   = provider.get_crypto_metrics()

    if not result.success:
        logger.warning(f"Crypto metrics fetch failed: {result.error}")
        return

    m = result.data
    metrics = CryptoMetrics(
        metric_date=m.fetch_date,
        fear_greed_index=m.fear_greed_index,
        fear_greed_label=m.fear_greed_label,
        btc_dominance=m.btc_dominance,
        total_market_cap=m.total_market_cap,
        btc_price=m.btc_price,
        eth_price=m.eth_price,
    )
    upsert_crypto_metrics(metrics)
    logger.info(
        f"Crypto metrics stored — FGI={metrics.fear_greed_index} "
        f"({metrics.fear_greed_label}), BTC dom={metrics.btc_dominance:.1f}%"
    )


def _collect_single_crypto(asset: dict, provider) -> None:
    watchlist_id = asset["id"]

    # Resolve CoinGecko coin ID from DB — never use ticker directly
    coin_id = get_provider_symbol(watchlist_id, _PROVIDER_NAME)
    if coin_id is None:
        logger.warning(
            f"{asset['ticker']}: no COINGECKO symbol mapping found. "
            f"Run: python manage_watchlist.py add-provider-symbol "
            f"--ticker {asset['ticker']} --provider COINGECKO --symbol <COIN_ID>"
        )
        return

    latest = get_latest_price(watchlist_id)
    start  = (
        latest["price_date"] + timedelta(days=1) if latest
        else date.today() - timedelta(days=365)   # public API limit: max 365 days
    )
    end = date.today()

    if start > end:
        logger.debug(f"{asset['ticker']}: crypto prices up to date.")
        return

    result = provider.get_ohlcv(coin_id, start, end)
    if not result.success:
        logger.warning(
            f"{asset['ticker']} ({coin_id}): crypto OHLCV failed — {result.error}"
        )
        return

    bars = result.data
    if not bars:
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
        f"{asset['ticker']} ({coin_id}): {len(prices)} crypto price rows stored."
    )
