"""
market_data/finnhub_provider.py
Concrete provider: Finnhub REST API.

Scope: STOCK and ETF assets only.
Rate limit: 30 calls/second on free plan. We conservatively sleep 0.15s between
calls to stay well under the limit.
Retries: 3 attempts with exponential backoff.

API key: FINNHUB_API_KEY in .env — never logged.

Free plan endpoints used:
  /quote         — real-time quote (current price, always available)
  /stock/candle  — daily OHLCV (available on free plan; 403 = premium restriction,
                   price_collector will automatically fall back to YFinance)
"""

from __future__ import annotations
import time
import threading
from datetime import date, datetime, timezone
from typing import Optional

import requests
from loguru import logger

from market_data.base_provider import (
    BaseMarketDataProvider, OHLCVBar, FundamentalsData,
    CryptoMetricsData, ProviderResult,
)

_BASE_URL    = "https://finnhub.io/api/v1"
_MAX_RETRIES = 3
_BASE_DELAY  = 2        # seconds — doubled on each retry
_RATE_DELAY  = 0.15     # minimum seconds between API calls
_TIMEOUT     = 10       # request timeout in seconds

_rate_lock      = threading.Lock()
_last_call_time = 0.0


def _get_key() -> str:
    """Read FINNHUB_API_KEY at call time (never cached at module level)."""
    import config.settings as _s
    return (_s.FINNHUB_API_KEY or "").strip()


def _rate_limited_get(url: str, params: dict) -> requests.Response:
    """Execute a GET request with rate limiting. Never logs the token."""
    global _last_call_time
    with _rate_lock:
        elapsed = time.time() - _last_call_time
        if elapsed < _RATE_DELAY:
            time.sleep(_RATE_DELAY - elapsed)
        _last_call_time = time.time()
    return requests.get(url, params=params, timeout=_TIMEOUT)


class FinnhubProvider(BaseMarketDataProvider):

    @property
    def name(self) -> str:
        return "finnhub"

    def supports_asset_type(self, asset_type: str) -> bool:
        return asset_type in ("STOCK", "ETF")

    # ── Quote (real-time, always free) ────────────────────────────────────────

    def get_quote(self, ticker: str) -> ProviderResult:
        """
        Fetch current quote via /quote endpoint (free plan).
        Returns ProviderResult(data=dict) with keys: c, d, dp, h, l, o, pc, t.
        """
        api_key = _get_key()
        logger.debug(f"[finnhub] get_quote {ticker} — key_present={bool(api_key)}, key_len={len(api_key)}")

        if not api_key:
            return ProviderResult(
                success=False,
                error="FINNHUB_API_KEY not configured",
                source=self.name,
            )

        params = {"symbol": ticker, "token": api_key}

        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = _rate_limited_get(f"{_BASE_URL}/quote", params)

                if resp.status_code == 429:
                    wait = _BASE_DELAY ** attempt
                    logger.warning(f"[finnhub] {ticker} rate-limited — waiting {wait}s (attempt {attempt})")
                    time.sleep(wait)
                    last_error = "Rate limited (HTTP 429)"
                    continue

                if resp.status_code == 403:
                    return ProviderResult(
                        success=False,
                        error=(
                            f"HTTP 403 for {ticker} on /quote — "
                            "check FINNHUB_API_KEY value in .env"
                        ),
                        source=self.name,
                    )

                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    logger.warning(f"[finnhub] {ticker} quote attempt {attempt}: {last_error}")
                    if attempt < _MAX_RETRIES:
                        time.sleep(_BASE_DELAY ** attempt)
                    continue

                data = resp.json()
                current_price = data.get("c")

                if not current_price:
                    return ProviderResult(
                        success=False,
                        error=f"Finnhub /quote returned no price (c=0) for {ticker}",
                        source=self.name,
                    )

                logger.debug(f"[finnhub] {ticker} quote: c={current_price} provider={self.name}")
                return ProviderResult(success=True, data=data, source=self.name)

            except requests.exceptions.Timeout:
                last_error = "Request timed out"
                logger.warning(f"[finnhub] {ticker} quote timeout attempt {attempt}/{_MAX_RETRIES}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)
            except Exception as exc:
                last_error = str(exc)
                logger.warning(f"[finnhub] {ticker} quote attempt {attempt}/{_MAX_RETRIES}: {exc}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"Quote retries exhausted for {ticker}: {last_error}",
            source=self.name,
        )

    # ── OHLCV ────────────────────────────────────────────────────────────────

    def get_ohlcv(self, ticker: str, start: date, end: date) -> ProviderResult:
        """
        Fetch daily OHLCV via /stock/candle endpoint.
        Note: returns success=False with 403 if the free plan restricts this
        endpoint for the given symbol — price_collector will fall back to YFinance.
        """
        api_key = _get_key()
        logger.debug(f"[finnhub] get_ohlcv {ticker} — key_present={bool(api_key)}, key_len={len(api_key)}")

        if not api_key:
            return ProviderResult(
                success=False,
                error="FINNHUB_API_KEY not configured",
                source=self.name,
            )

        from_ts = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())
        to_ts   = int(datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=timezone.utc).timestamp())

        params = {
            "symbol":     ticker,
            "resolution": "D",
            "from":       from_ts,
            "to":         to_ts,
            "token":      api_key,
        }

        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = _rate_limited_get(f"{_BASE_URL}/stock/candle", params)

                if resp.status_code == 429:
                    wait = _BASE_DELAY ** attempt
                    logger.warning(f"[finnhub] {ticker} rate-limited — waiting {wait}s (attempt {attempt})")
                    time.sleep(wait)
                    last_error = "Rate limited (HTTP 429)"
                    continue

                if resp.status_code == 403:
                    logger.info(
                        f"[finnhub] {ticker} /stock/candle returned 403 — "
                        "likely a free-plan restriction; price_collector will use YFinance fallback"
                    )
                    return ProviderResult(
                        success=False,
                        error=f"HTTP 403 for {ticker} on /stock/candle (free plan restriction)",
                        source=self.name,
                    )

                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    logger.warning(f"[finnhub] {ticker} attempt {attempt}: {last_error}")
                    if attempt < _MAX_RETRIES:
                        time.sleep(_BASE_DELAY ** attempt)
                    continue

                data = resp.json()

                if data.get("s") != "ok":
                    return ProviderResult(
                        success=False,
                        error=f"Finnhub returned s='{data.get('s')}' for {ticker}",
                        source=self.name,
                    )

                closes     = data.get("c", [])
                opens      = data.get("o", [])
                highs      = data.get("h", [])
                lows       = data.get("l", [])
                volumes    = data.get("v", [])
                timestamps = data.get("t", [])

                bars: list[OHLCVBar] = []
                for i, ts in enumerate(timestamps):
                    bar_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()
                    bars.append(OHLCVBar(
                        date=bar_date,
                        open=_sf(opens[i])     if i < len(opens)   else None,
                        high=_sf(highs[i])     if i < len(highs)   else None,
                        low=_sf(lows[i])       if i < len(lows)    else None,
                        close=_sf(closes[i]),
                        adj_close=_sf(closes[i]),
                        volume=_si(volumes[i]) if i < len(volumes) else None,
                    ))

                bars = [b for b in bars if b.close is not None]

                logger.debug(
                    f"[finnhub] {ticker}: {len(bars)} bars "
                    f"({start} → {end}) attempt={attempt} provider={self.name}"
                )
                return ProviderResult(success=True, data=bars, source=self.name)

            except requests.exceptions.Timeout:
                last_error = "Request timed out"
                logger.warning(f"[finnhub] {ticker} timeout attempt {attempt}/{_MAX_RETRIES}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)
            except Exception as exc:
                last_error = str(exc)
                logger.warning(f"[finnhub] {ticker} attempt {attempt}/{_MAX_RETRIES}: {exc}")
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"All retries exhausted for {ticker}: {last_error}",
            source=self.name,
        )

    # ── Fundamentals ─────────────────────────────────────────────────────────

    def get_fundamentals(self, ticker: str) -> ProviderResult:
        api_key = _get_key()
        if not api_key:
            return ProviderResult(
                success=False,
                error="FINNHUB_API_KEY not configured",
                source=self.name,
            )

        params = {"symbol": ticker, "metric": "all", "token": api_key}
        last_error = ""

        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = _rate_limited_get(f"{_BASE_URL}/stock/metric", params)

                if resp.status_code == 429:
                    wait = _BASE_DELAY ** attempt
                    logger.warning(f"[finnhub] {ticker} fundamentals rate-limited — waiting {wait}s")
                    time.sleep(wait)
                    last_error = "Rate limited (HTTP 429)"
                    continue

                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    if attempt < _MAX_RETRIES:
                        time.sleep(_BASE_DELAY ** attempt)
                    continue

                raw    = resp.json()
                metric = raw.get("metric", {}) or {}

                # Finnhub marketCapitalization is in millions USD
                mkt_cap_m = _sf(metric.get("marketCapitalization"))
                mkt_cap   = int(mkt_cap_m * 1_000_000) if mkt_cap_m else None

                fund = FundamentalsData(
                    ticker=ticker,
                    pe_ratio=_sf(metric.get("peNormalizedAnnual") or metric.get("peTTM")),
                    pb_ratio=_sf(metric.get("pbAnnual") or metric.get("pbQuarterly")),
                    ev_ebitda=_sf(metric.get("evEbitdaTTM")),
                    eps_ttm=_sf(metric.get("epsNormalizedAnnual")),
                    market_cap=mkt_cap,
                    dividend_yield=_sf(metric.get("dividendYieldIndicatedAnnual")),
                )
                return ProviderResult(success=True, data=fund, source=self.name)

            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    f"[finnhub] {ticker} fundamentals attempt {attempt}/{_MAX_RETRIES}: {exc}"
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
            error="FinnhubProvider does not support crypto metrics. Use CoinGeckoProvider.",
            source=self.name,
        )


# ── Private helpers ───────────────────────────────────────────────────────────

def _sf(val) -> Optional[float]:
    try:
        v = float(val)
        return None if (v != v) else v
    except (TypeError, ValueError):
        return None


def _si(val) -> Optional[int]:
    try:
        v = float(val)
        return None if (v != v) else int(v)
    except (TypeError, ValueError):
        return None
