"""
market_data/coingecko_provider.py
Concrete provider: CoinGecko API v3 (free + Pro).

Scope: CRYPTO assets only.
  - Daily OHLCV via /coins/{id}/ohlc
  - Current prices via /simple/price
  - Global metrics via /global
  - Fear & Greed Index via Alternative.me (independent API)

CoinGecko coin ID resolution:
  Coin IDs (e.g. 'bitcoin', 'solana') are stored in the AssetProviderSymbol
  table in SQL Server. The caller (crypto_collector.py) resolves the ID from
  DB and passes it to get_ohlcv(). No mapping dict lives in Python source code.
  To add a new crypto: python manage_watchlist.py add-provider-symbol
                       --ticker XYZ --provider COINGECKO --symbol <coin_id>

Rate limits (free tier):
  ~30 calls/min — the 15-min collect job calls this 3 times max (BTC+ETH+SOL).
  No risk of throttle.
"""

from __future__ import annotations
import time
from datetime import date, datetime, timedelta
from typing import Optional

import requests
from loguru import logger

from market_data.base_provider import (
    BaseMarketDataProvider, OHLCVBar, FundamentalsData,
    CryptoMetricsData, ProviderResult,
)

_COINGECKO_BASE = "https://api.coingecko.com/api/v3"
_FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=1"
_TIMEOUT        = 15   # seconds
_MAX_RETRIES    = 3
_BASE_DELAY     = 2

# NOTE: CoinGecko coin ID mapping (e.g. "BTC-USD" → "bitcoin") is NO LONGER
# stored here. It lives in the AssetProviderSymbol table in SQL Server.
# The caller (crypto_collector.py) resolves the coin ID from DB and passes
# it directly to get_ohlcv(). This provider accepts any valid CoinGecko ID.


class CoinGeckoProvider(BaseMarketDataProvider):
    """
    Authentication modes
    --------------------
    KEYLESS  (api_key="")
        No header sent. Uses public api.coingecko.com/api/v3.
        Limit: ~30 req/min, max 365-day history, no interval param.

    DEMO     (api_key="CG-xxx...")
        Sends x-cg-demo-api-key header. Same base URL.
        Limit: higher rate, same endpoint access as keyless for our use case.
    """

    def __init__(self, api_key: str = ""):
        self._api_key = api_key.strip()
        mode = "DEMO API KEY" if self._api_key else "KEYLESS"
        logger.info(f"CoinGecko mode: {mode}")

    @property
    def name(self) -> str:
        return "coingecko"

    def supports_asset_type(self, asset_type: str) -> bool:
        return asset_type == "CRYPTO"

    # ── OHLCV ────────────────────────────────────────────────────────────────

    def get_ohlcv(self, coin_id: str, start: date, end: date) -> ProviderResult:
        """
        Fetch daily OHLCV from CoinGecko /coins/{id}/market_chart.

        coin_id : CoinGecko coin ID (e.g. "bitcoin", "solana").
                  Resolved from AssetProviderSymbol table by the caller.
                  Do NOT pass a yfinance-style ticker (e.g. "BTC-USD") here.

        Returns ProviderResult(data=list[OHLCVBar]).
        CoinGecko free tier returns 1-day granularity for ranges > 90 days.
        """
        if not coin_id:
            return ProviderResult(
                success=False,
                error="coin_id is empty. Check AssetProviderSymbol table.",
                source=self.name,
            )

        days = (end - start).days + 1
        # CoinGecko public API (no key): /market_chart requires days <= 365
        # and must NOT include interval=daily (reserved for Pro tier).
        # Granularity is automatic: daily for > 90 days, hourly for <= 90 days.
        days = min(days, 365)
        url = f"{_COINGECKO_BASE}/coins/{coin_id}/market_chart"
        params: dict = {"vs_currency": "usd", "days": days}

        result = self._get(url, params)
        if not result.success:
            return result

        raw = result.data
        prices     = {_ts_to_date(p[0]): p[1] for p in raw.get("prices", [])}
        volumes    = {_ts_to_date(v[0]): v[1] for v in raw.get("total_volumes", [])}

        # CoinGecko market_chart does not return OHLC — use close = daily price
        # For high/low we use the OHLC endpoint separately
        ohlc_result = self._get_ohlc(coin_id, days)
        ohlc_map: dict[date, tuple] = {}
        if ohlc_result.success:
            for row in ohlc_result.data:
                d = _ts_to_date(row[0])
                ohlc_map[d] = (row[1], row[2], row[3], row[4])  # open,high,low,close

        bars: list[OHLCVBar] = []
        for d, close_price in sorted(prices.items()):
            if d < start or d > end:
                continue
            ohlc = ohlc_map.get(d)
            bars.append(OHLCVBar(
                date=d,
                open=ohlc[0] if ohlc else None,
                high=ohlc[1] if ohlc else None,
                low=ohlc[2] if ohlc else None,
                close=float(close_price),
                adj_close=float(close_price),
                volume=_si(volumes.get(d)),
            ))

        logger.debug(f"[coingecko] {coin_id}: {len(bars)} bars fetched.")
        return ProviderResult(success=True, data=bars, source=self.name)

    def _get_ohlc(self, coin_id: str, days: int) -> ProviderResult:
        """Fetch OHLC candles from /coins/{id}/ohlc endpoint."""
        # CoinGecko OHLC endpoint supports 1,7,14,30,90,180,365 days
        valid_days = [1, 7, 14, 30, 90, 180, 365]
        d = min(valid_days, key=lambda x: abs(x - days))
        url = f"{_COINGECKO_BASE}/coins/{coin_id}/ohlc"
        return self._get(url, {"vs_currency": "usd", "days": d})

    # ── Crypto metrics ────────────────────────────────────────────────────────

    def get_crypto_metrics(self) -> ProviderResult:
        """
        Fetch global crypto metrics: BTC dominance, market cap.
        Separately fetches Fear & Greed Index from Alternative.me.
        Returns ProviderResult(data=CryptoMetricsData).
        """
        today = date.today()

        # 1 — CoinGecko /global
        global_result = self._get(f"{_COINGECKO_BASE}/global", {})
        if not global_result.success:
            return global_result

        g = global_result.data.get("data", {})
        btc_dom  = _sf(g.get("market_cap_percentage", {}).get("btc"))
        mcap     = _si(g.get("total_market_cap", {}).get("usd"))

        # 2 — Current BTC and ETH prices via /simple/price
        prices_result = self._get(
            f"{_COINGECKO_BASE}/simple/price",
            {"ids": "bitcoin,ethereum", "vs_currencies": "usd"}
        )
        btc_price = eth_price = None
        if prices_result.success:
            btc_price = _sf(prices_result.data.get("bitcoin", {}).get("usd"))
            eth_price = _sf(prices_result.data.get("ethereum", {}).get("usd"))

        # 3 — Fear & Greed from Alternative.me (different API, no key needed)
        fgi_index = fgi_label = None
        try:
            resp = requests.get(_FEAR_GREED_URL, timeout=_TIMEOUT)
            resp.raise_for_status()
            fgi_data  = resp.json()["data"][0]
            fgi_index = int(fgi_data["value"])
            fgi_label = fgi_data["value_classification"]
        except Exception as exc:
            logger.warning(f"[coingecko] Fear & Greed fetch failed: {exc}")

        metrics = CryptoMetricsData(
            fetch_date=today,
            fear_greed_index=fgi_index,
            fear_greed_label=fgi_label,
            btc_dominance=btc_dom,
            total_market_cap=mcap,
            btc_price=btc_price,
            eth_price=eth_price,
        )
        return ProviderResult(success=True, data=metrics, source=self.name)

    # ── Fundamentals — not applicable ────────────────────────────────────────

    def get_fundamentals(self, ticker: str) -> ProviderResult:
        return ProviderResult(
            success=False,
            error="CoinGeckoProvider does not support stock/ETF fundamentals.",
            source=self.name,
        )

    # ── HTTP helper ───────────────────────────────────────────────────────────

    def _get(self, url: str, params: dict) -> ProviderResult:
        """
        GET with retry.

        Auth behaviour:
          KEYLESS : no auth header sent at all (public API).
          DEMO    : x-cg-demo-api-key header (free Demo key from CoinGecko).

        Sending an empty header value triggers 401 on the public endpoint,
        so we only add the header when a non-empty key is present.
        """
        headers: dict[str, str] = {}
        if self._api_key:
            headers["x-cg-demo-api-key"] = self._api_key

        last_error = ""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = requests.get(
                    url, params=params, headers=headers, timeout=_TIMEOUT
                )
                if resp.status_code == 429:
                    # Rate limited — wait longer
                    wait = _BASE_DELAY ** attempt * 2
                    logger.warning(
                        f"[coingecko] Rate limited — waiting {wait}s "
                        f"(attempt {attempt})"
                    )
                    time.sleep(wait)
                    last_error = "HTTP 429 Rate Limited"
                    continue

                resp.raise_for_status()
                return ProviderResult(
                    success=True, data=resp.json(), source=self.name
                )

            except requests.RequestException as exc:
                last_error = str(exc)
                logger.warning(
                    f"[coingecko] {url} attempt {attempt}/{_MAX_RETRIES}: {exc}"
                )
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY ** attempt)

        return ProviderResult(
            success=False,
            error=f"CoinGecko retries exhausted: {last_error}",
            source=self.name,
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ts_to_date(ts_ms: int) -> date:
    """Convert CoinGecko millisecond timestamp to Python date."""
    return datetime.utcfromtimestamp(ts_ms / 1000).date()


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
