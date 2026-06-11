"""
market_data/yfinance_provider.py
Concrete provider: Yahoo Finance via the yfinance library.

Scope: STOCK and ETF assets only.
       Do NOT use this provider for crypto intraday data.
       yfinance crypto data is daily OHLCV only — use CoinGeckoProvider
       for real-time crypto prices.

Retry: 3 attempts with exponential backoff on network errors.
"""

from __future__ import annotations
import time
from datetime import date
from typing import Optional

import yfinance as yf
import pandas as pd
from loguru import logger

from market_data.base_provider import (
    BaseMarketDataProvider, OHLCVBar, FundamentalsData,
    CryptoMetricsData, ProviderResult,
)

_MAX_RETRIES = 3
_BASE_DELAY  = 2   # seconds — doubled on each retry


class YFinanceProvider(BaseMarketDataProvider):

    @property
    def name(self) -> str:
        return "yfinance"

    def supports_asset_type(self, asset_type: str) -> bool:
        # yfinance can technically fetch crypto, but we reserve
        # that for CoinGeckoProvider (official API, more reliable).
        return asset_type in ("STOCK", "ETF")

    # ── OHLCV ────────────────────────────────────────────────────────────────

    def get_ohlcv(self, ticker: str, start: date, end: date) -> ProviderResult:
        """
        Download daily OHLCV for a stock or ETF ticker.
        Returns ProviderResult(data=list[OHLCVBar]).
        """
        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                df: pd.DataFrame = yf.download(
                    ticker,
                    start=start.isoformat(),
                    end=end.isoformat(),
                    auto_adjust=True,
                    progress=False,
                    threads=False,
                )

                if df is None or df.empty:
                    return ProviderResult(
                        success=False,
                        error=f"yfinance returned empty DataFrame for {ticker}",
                        source=self.name,
                    )

                bars: list[OHLCVBar] = []
                for idx, row in df.iterrows():
                    bars.append(OHLCVBar(
                        date=idx.date(),
                        open=_sf(row.get("Open")),
                        high=_sf(row.get("High")),
                        low=_sf(row.get("Low")),
                        close=_sf(row.get("Close")),  # type: ignore[arg-type]
                        adj_close=_sf(row.get("Adj Close") or row.get("Close")),
                        volume=_si(row.get("Volume")),
                    ))

                # Filter out bars where close is None (bad data)
                bars = [b for b in bars if b.close is not None]

                logger.debug(
                    f"[yfinance] {ticker}: {len(bars)} bars "
                    f"({start} → {end}) attempt={attempt}"
                )
                return ProviderResult(success=True, data=bars, source=self.name)

            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    f"[yfinance] {ticker} OHLCV attempt {attempt}/{_MAX_RETRIES}: {exc}"
                )
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"All retries exhausted for {ticker}: {last_error}",
            source=self.name,
        )

    # ── Fundamentals ─────────────────────────────────────────────────────────

    def get_fundamentals(self, ticker: str) -> ProviderResult:
        """
        Fetch fundamental metrics from yfinance Ticker.info dict.
        Returns ProviderResult(data=FundamentalsData).

        Note: yfinance fundamentals are scraped from Yahoo Finance and may be
        missing or stale for ~30% of tickers (especially ADRs).
        The caller must handle FundamentalsData fields being None.
        """
        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                info: dict = yf.Ticker(ticker).info

                # yfinance returns {} or {'trailingPegRatio': None, ...}
                # for delisted or unknown tickers — treat as failure
                if not info or info.get("regularMarketPrice") is None and \
                        info.get("currentPrice") is None and \
                        info.get("previousClose") is None:
                    return ProviderResult(
                        success=False,
                        error=f"yfinance returned empty info for {ticker}",
                        source=self.name,
                    )

                data = FundamentalsData(
                    ticker=ticker,
                    pe_ratio=_sf(info.get("trailingPE") or info.get("forwardPE")),
                    pb_ratio=_sf(info.get("priceToBook")),
                    ev_ebitda=_sf(info.get("enterpriseToEbitda")),
                    eps_ttm=_sf(info.get("trailingEps")),
                    market_cap=_si(info.get("marketCap")),
                    dividend_yield=_sf(info.get("dividendYield")),
                )
                return ProviderResult(success=True, data=data, source=self.name)

            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    f"[yfinance] {ticker} fundamentals attempt "
                    f"{attempt}/{_MAX_RETRIES}: {exc}"
                )
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"Fundamentals retries exhausted for {ticker}: {last_error}",
            source=self.name,
        )

    # ── Crypto metrics — not supported ───────────────────────────────────────

    def get_crypto_metrics(self) -> ProviderResult:
        return ProviderResult(
            success=False,
            error="YFinanceProvider does not support crypto market metrics. "
                  "Use CoinGeckoProvider.",
            source=self.name,
        )


# ── Private helpers ───────────────────────────────────────────────────────────

def _sf(val) -> Optional[float]:
    """Safe float conversion — returns None on NaN or invalid input."""
    try:
        v = float(val)
        return None if (v != v) else v   # NaN check: NaN != NaN
    except (TypeError, ValueError):
        return None


def _si(val) -> Optional[int]:
    """Safe int conversion."""
    try:
        v = float(val)
        return None if (v != v) else int(v)
    except (TypeError, ValueError):
        return None
