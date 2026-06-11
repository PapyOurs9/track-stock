"""
market_data/provider_factory.py
Registry and factory for market data providers.

Provider priority:
  STOCK / ETF  → FinnhubProvider (primary, requires FINNHUB_API_KEY)
                 YFinanceProvider (fallback — used when Finnhub symbol not found
                 or when FINNHUB_API_KEY is not set)
  FOREX        → TwelveDataProvider (requires TWELVEDATA_API_KEY)
  CRYPTO       → CoinGeckoProvider

Adding a new provider:
    1. Create market_data/<name>_provider.py implementing BaseMarketDataProvider
    2. Register it here
    3. No other file needs to change.
"""

from __future__ import annotations
from functools import lru_cache
from loguru import logger
from config.settings import COINGECKO_API_KEY, FINNHUB_API_KEY, TWELVEDATA_API_KEY
from market_data.base_provider import BaseMarketDataProvider


@lru_cache(maxsize=None)
def get_provider_for(asset_type: str) -> BaseMarketDataProvider:
    """
    Return the primary provider singleton for the given asset type.
    Result is cached — provider objects are created once per process.

    STOCK / ETF  → FinnhubProvider (primary)
    FOREX        → TwelveDataProvider
    CRYPTO       → CoinGeckoProvider
    """
    asset_type = asset_type.upper()

    if asset_type in ("STOCK", "ETF"):
        from market_data.finnhub_provider import FinnhubProvider
        provider = FinnhubProvider()
        logger.debug(f"Provider for {asset_type}: {provider.name}")
        return provider

    if asset_type == "FOREX":
        from market_data.twelvedata_provider import TwelveDataProvider
        provider = TwelveDataProvider()
        logger.debug(f"Provider for {asset_type}: {provider.name}")
        return provider

    if asset_type == "CRYPTO":
        from market_data.coingecko_provider import CoinGeckoProvider
        provider = CoinGeckoProvider(api_key=COINGECKO_API_KEY)
        logger.debug(f"Provider for {asset_type}: {provider.name}")
        return provider

    raise ValueError(
        f"No provider registered for asset_type='{asset_type}'. "
        f"Register one in market_data/provider_factory.py."
    )


@lru_cache(maxsize=None)
def get_yfinance_provider() -> BaseMarketDataProvider:
    """Return the YFinance provider — used as fallback for STOCK/ETF."""
    from market_data.yfinance_provider import YFinanceProvider
    provider = YFinanceProvider()
    logger.debug(f"Fallback provider: {provider.name}")
    return provider


def get_crypto_provider() -> BaseMarketDataProvider:
    """Convenience shortcut for the crypto provider."""
    return get_provider_for("CRYPTO")
