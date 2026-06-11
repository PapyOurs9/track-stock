"""
market_data/base_provider.py
Abstract base class for all market data providers.

Design intent:
  The rest of the application (collectors, analysis_runner) must call
  provider methods only — never import yfinance, requests or any external
  data library directly outside this package.

  This allows swapping yfinance → Alpha Vantage / Finnhub / Polygon
  without touching a single line in scoring, scheduler or alerts.

Concrete implementations:
  YFinanceProvider    → market_data/yfinance_provider.py
  CoinGeckoProvider   → market_data/coingecko_provider.py
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Optional


# ── Data transfer objects ─────────────────────────────────────────────────────

@dataclass
class OHLCVBar:
    """One daily price bar."""
    date:       date
    open:       Optional[float]
    high:       Optional[float]
    low:        Optional[float]
    close:      float
    adj_close:  Optional[float]
    volume:     Optional[int]


@dataclass
class FundamentalsData:
    """Fundamental metrics for a single stock."""
    ticker:         str
    pe_ratio:       Optional[float] = None
    pb_ratio:       Optional[float] = None
    ev_ebitda:      Optional[float] = None
    eps_ttm:        Optional[float] = None
    market_cap:     Optional[int]   = None
    dividend_yield: Optional[float] = None


@dataclass
class CryptoMetricsData:
    """Global crypto market metrics."""
    fetch_date:         date
    fear_greed_index:   Optional[int]   = None
    fear_greed_label:   Optional[str]   = None
    btc_dominance:      Optional[float] = None
    total_market_cap:   Optional[int]   = None
    btc_price:          Optional[float] = None
    eth_price:          Optional[float] = None


@dataclass
class ProviderResult:
    """
    Wrapper returned by every provider call.
    success=False means the data should not be trusted — use fallbacks.
    """
    success:    bool
    data:       object = None
    error:      str    = ""
    source:     str    = ""


# ── Abstract interface ────────────────────────────────────────────────────────

class BaseMarketDataProvider(ABC):
    """
    Every provider must implement these methods.
    All methods return ProviderResult — never raise on data errors.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable provider name (e.g. 'yfinance', 'coingecko')."""

    @abstractmethod
    def get_ohlcv(
        self,
        ticker: str,
        start: date,
        end: date,
    ) -> ProviderResult:
        """
        Fetch daily OHLCV bars for a ticker between start and end (inclusive).
        Returns ProviderResult(data=list[OHLCVBar]) on success.
        """

    @abstractmethod
    def get_fundamentals(self, ticker: str) -> ProviderResult:
        """
        Fetch fundamental data for a single ticker.
        Returns ProviderResult(data=FundamentalsData) on success.
        """

    @abstractmethod
    def get_crypto_metrics(self) -> ProviderResult:
        """
        Fetch global crypto market metrics (Fear & Greed, BTC dominance, etc.).
        Returns ProviderResult(data=CryptoMetricsData) on success.
        """

    def supports_asset_type(self, asset_type: str) -> bool:
        """
        Override to declare which asset types this provider handles.
        Default: handles everything.
        """
        return True
