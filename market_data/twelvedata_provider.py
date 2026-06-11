"""
market_data/twelvedata_provider.py
Concrete provider: TwelveData REST API.

Scope: FOREX pairs only (e.g. EUR/USD, USD/CDF, EUR/CDF, USD/ZAR).
Rate limit: 8 requests/minute on free plan. We enforce 8s between calls
to stay comfortably under the limit.
Retries: 3 attempts with exponential backoff.

API key: TWELVEDATA_API_KEY in .env — never logged.
Symbol format: "BASE/QUOTE" e.g. "EUR/USD", "USD/CDF".
"""

from __future__ import annotations
import re
import time
import threading
from datetime import date
from typing import Optional

import requests
from loguru import logger

from market_data.base_provider import (
    BaseMarketDataProvider, OHLCVBar, FundamentalsData,
    CryptoMetricsData, ProviderResult,
)
from config.settings import TWELVEDATA_API_KEY

_BASE_URL    = "https://api.twelvedata.com"
_MAX_RETRIES = 3
_BASE_DELAY  = 4        # seconds — doubled on each retry
_RATE_DELAY  = 8.0      # minimum seconds between API calls (free: 8/min)
_TIMEOUT     = 15       # request timeout

_FOREX_SYMBOL_RE = re.compile(r'^[A-Z]{3}/[A-Z]{3}$')

_rate_lock      = threading.Lock()
_last_call_time = 0.0


def validate_forex_symbol(symbol: str) -> bool:
    """Return True if symbol matches the required BASE/QUOTE format."""
    return bool(_FOREX_SYMBOL_RE.match(symbol.upper()))


def _rate_limited_get(url: str, params: dict) -> requests.Response:
    """Execute a GET request with rate limiting. Never logs the API key."""
    global _last_call_time
    with _rate_lock:
        elapsed = time.time() - _last_call_time
        if elapsed < _RATE_DELAY:
            time.sleep(_RATE_DELAY - elapsed)
        _last_call_time = time.time()
    return requests.get(url, params=params, timeout=_TIMEOUT)


class TwelveDataProvider(BaseMarketDataProvider):

    @property
    def name(self) -> str:
        return "twelvedata"

    def supports_asset_type(self, asset_type: str) -> bool:
        return asset_type == "FOREX"

    # ── OHLCV ────────────────────────────────────────────────────────────────

    def get_ohlcv(self, symbol: str, start: date, end: date) -> ProviderResult:
        if not TWELVEDATA_API_KEY:
            return ProviderResult(
                success=False,
                error="TWELVEDATA_API_KEY not configured",
                source=self.name,
            )

        if not validate_forex_symbol(symbol):
            return ProviderResult(
                success=False,
                error=(
                    f"Invalid forex symbol '{symbol}'. "
                    "Expected format: BASE/QUOTE (e.g. EUR/USD, USD/ZAR)."
                ),
                source=self.name,
            )

        params = {
            "symbol":     symbol,
            "interval":   "1day",
            "start_date": start.isoformat(),
            "end_date":   end.isoformat(),
            "order":      "ASC",
            "apikey":     TWELVEDATA_API_KEY,
        }

        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = _rate_limited_get(f"{_BASE_URL}/time_series", params)

                if resp.status_code == 429:
                    wait = _BASE_DELAY ** attempt
                    logger.warning(
                        f"[twelvedata] {symbol} rate-limited — waiting {wait}s (attempt {attempt})"
                    )
                    time.sleep(wait)
                    last_error = "Rate limited (HTTP 429)"
                    continue

                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    logger.warning(f"[twelvedata] {symbol} attempt {attempt}: {last_error}")
                    if attempt < _MAX_RETRIES:
                        time.sleep(_BASE_DELAY ** attempt)
                    continue

                data = resp.json()

                # TwelveData wraps errors in {"code": 400, "message": "..."}
                if "code" in data and data["code"] != 200:
                    return ProviderResult(
                        success=False,
                        error=f"TwelveData error: {data.get('message', data['code'])}",
                        source=self.name,
                    )

                values = data.get("values")
                if not values:
                    return ProviderResult(
                        success=False,
                        error=f"TwelveData returned no values for {symbol}",
                        source=self.name,
                    )

                bars: list[OHLCVBar] = []
                for row in values:
                    try:
                        bar_date = date.fromisoformat(row["datetime"][:10])
                        bars.append(OHLCVBar(
                            date=bar_date,
                            open=_sf(row.get("open")),
                            high=_sf(row.get("high")),
                            low=_sf(row.get("low")),
                            close=_sf(row["close"]),
                            adj_close=_sf(row["close"]),
                            volume=None,   # forex has no volume
                        ))
                    except (KeyError, ValueError):
                        continue

                bars = [b for b in bars if b.close is not None]

                logger.debug(
                    f"[twelvedata] {symbol}: {len(bars)} bars "
                    f"({start} → {end}) attempt={attempt} provider={self.name}"
                )
                return ProviderResult(success=True, data=bars, source=self.name)

            except requests.exceptions.Timeout:
                last_error = "Request timed out"
                logger.warning(f"[twelvedata] {symbol} timeout attempt {attempt}/{_MAX_RETRIES}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)
            except Exception as exc:
                last_error = str(exc)
                logger.warning(f"[twelvedata] {symbol} attempt {attempt}/{_MAX_RETRIES}: {exc}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"All retries exhausted for {symbol}: {last_error}",
            source=self.name,
        )

    # ── Fundamentals — not applicable for forex ───────────────────────────────

    def get_fundamentals(self, ticker: str) -> ProviderResult:
        return ProviderResult(
            success=False,
            error="TwelveDataProvider does not support fundamentals. FOREX has no fundamentals.",
            source=self.name,
        )

    # ── Crypto metrics — not supported ───────────────────────────────────────

    def get_crypto_metrics(self) -> ProviderResult:
        return ProviderResult(
            success=False,
            error="TwelveDataProvider does not support crypto metrics. Use CoinGeckoProvider.",
            source=self.name,
        )


# ── Private helpers ───────────────────────────────────────────────────────────

def _sf(val) -> Optional[float]:
    try:
        v = float(val)
        return None if (v != v) else v
    except (TypeError, ValueError):
        return None
