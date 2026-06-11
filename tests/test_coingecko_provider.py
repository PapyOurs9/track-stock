"""
tests/test_coingecko_provider.py
Unit tests for CoinGeckoProvider auth modes and HTTP helper.
No live network calls — all requests are patched.
"""

from __future__ import annotations
import unittest
from unittest.mock import patch, MagicMock
from datetime import date


class TestCoinGeckoAuthModes(unittest.TestCase):
    """Verify header behaviour for KEYLESS vs DEMO modes."""

    def _make_provider(self, api_key: str = ""):
        from market_data.coingecko_provider import CoinGeckoProvider
        return CoinGeckoProvider(api_key=api_key)

    # ── constructor ───────────────────────────────────────────────────────────

    def test_keyless_stores_empty_key(self):
        p = self._make_provider("")
        self.assertEqual(p._api_key, "")

    def test_demo_stores_stripped_key(self):
        p = self._make_provider("  CG-testkey123  ")
        self.assertEqual(p._api_key, "CG-testkey123")

    def test_name(self):
        p = self._make_provider()
        self.assertEqual(p.name, "coingecko")

    def test_supports_crypto(self):
        p = self._make_provider()
        self.assertTrue(p.supports_asset_type("CRYPTO"))

    def test_does_not_support_stock(self):
        p = self._make_provider()
        self.assertFalse(p.supports_asset_type("STOCK"))

    # ── _get() header logic ───────────────────────────────────────────────────

    def _mock_get(self, provider, url="https://x", params=None):
        """Call provider._get() with a mocked successful response."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"ok": True}
        mock_resp.raise_for_status.return_value = None

        with patch("requests.get", return_value=mock_resp) as mock_req:
            result = provider._get(url, params or {})
        return result, mock_req

    def test_keyless_sends_no_auth_header(self):
        """KEYLESS mode must not send x-cg-demo-api-key header at all."""
        p = self._make_provider("")
        _, mock_req = self._mock_get(p)
        call_kwargs = mock_req.call_args.kwargs
        headers = call_kwargs.get("headers", {})
        self.assertNotIn("x-cg-demo-api-key", headers)
        self.assertNotIn("x-cg-pro-api-key", headers)

    def test_keyless_sends_empty_headers_dict(self):
        """KEYLESS mode passes an empty headers dict (no auth noise)."""
        p = self._make_provider("")
        _, mock_req = self._mock_get(p)
        headers = mock_req.call_args.kwargs.get("headers", {})
        self.assertEqual(headers, {})

    def test_demo_sends_demo_header(self):
        """DEMO mode must send x-cg-demo-api-key with the provided key."""
        p = self._make_provider("CG-demokey")
        _, mock_req = self._mock_get(p)
        headers = mock_req.call_args.kwargs.get("headers", {})
        self.assertIn("x-cg-demo-api-key", headers)
        self.assertEqual(headers["x-cg-demo-api-key"], "CG-demokey")

    def test_demo_does_not_send_pro_header(self):
        """DEMO mode must not send x-cg-pro-api-key."""
        p = self._make_provider("CG-demokey")
        _, mock_req = self._mock_get(p)
        headers = mock_req.call_args.kwargs.get("headers", {})
        self.assertNotIn("x-cg-pro-api-key", headers)

    # ── _get() success path ───────────────────────────────────────────────────

    def test_get_returns_success_on_200(self):
        p = self._make_provider()
        result, _ = self._mock_get(p)
        self.assertTrue(result.success)
        self.assertEqual(result.data, {"ok": True})

    def test_get_source_is_coingecko(self):
        p = self._make_provider()
        result, _ = self._mock_get(p)
        self.assertEqual(result.source, "coingecko")

    # ── _get() retry on 429 ───────────────────────────────────────────────────

    def test_get_retries_on_429_then_succeeds(self):
        """First response 429, second response 200 — should succeed."""
        p = self._make_provider()

        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.raise_for_status.return_value = None

        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.json.return_value = {"retry": "ok"}
        resp_200.raise_for_status.return_value = None

        with patch("requests.get", side_effect=[resp_429, resp_200]):
            with patch("time.sleep"):  # don't actually wait
                result = p._get("https://x", {})

        self.assertTrue(result.success)
        self.assertEqual(result.data, {"retry": "ok"})

    def test_get_exhausts_retries_returns_failure(self):
        """All 3 attempts raise RequestException — should return failure."""
        import requests as req_module
        p = self._make_provider()

        with patch("requests.get", side_effect=req_module.RequestException("conn error")):
            with patch("time.sleep"):
                result = p._get("https://x", {})

        self.assertFalse(result.success)
        self.assertIn("retries exhausted", result.error)

    # ── get_fundamentals ──────────────────────────────────────────────────────

    def test_get_fundamentals_not_supported(self):
        p = self._make_provider()
        result = p.get_fundamentals("BTC-USD")
        self.assertFalse(result.success)
        self.assertIn("does not support", result.error)

    # ── get_ohlcv ─────────────────────────────────────────────────────────────

    def test_get_ohlcv_empty_coin_id_returns_error(self):
        p = self._make_provider()
        result = p.get_ohlcv("", date(2025, 1, 1), date(2025, 1, 31))
        self.assertFalse(result.success)
        self.assertIn("coin_id is empty", result.error)

    def test_get_ohlcv_caps_days_at_365(self):
        """Requests with > 365 days must cap at 365 (public API limit)."""
        p = self._make_provider()

        # Patch _get to capture params and return empty market_chart
        captured = {}

        def fake_get(url, params):
            captured.update(params)
            from market_data.base_provider import ProviderResult
            return ProviderResult(success=True, data={"prices": [], "total_volumes": []}, source="coingecko")

        p._get = fake_get
        p._get_ohlc = lambda coin_id, days: __import__(
            "market_data.base_provider", fromlist=["ProviderResult"]
        ).ProviderResult(success=False, error="skip", source="coingecko")

        start = date(2023, 1, 1)
        end   = date(2025, 1, 1)  # ~730 days
        p.get_ohlcv("bitcoin", start, end)

        self.assertLessEqual(captured.get("days", 9999), 365)


class TestCoinGeckoHelpers(unittest.TestCase):
    """Test module-level helper functions."""

    def test_ts_to_date(self):
        from market_data.coingecko_provider import _ts_to_date
        # 2024-01-15 00:00:00 UTC in milliseconds
        ts = 1705276800000
        d = _ts_to_date(ts)
        self.assertEqual(d.year, 2024)
        self.assertEqual(d.month, 1)
        self.assertEqual(d.day, 15)

    def test_sf_valid(self):
        from market_data.coingecko_provider import _sf
        self.assertAlmostEqual(_sf(3.14), 3.14)

    def test_sf_none_on_none(self):
        from market_data.coingecko_provider import _sf
        self.assertIsNone(_sf(None))

    def test_sf_none_on_nan(self):
        from market_data.coingecko_provider import _sf
        self.assertIsNone(_sf(float("nan")))

    def test_si_valid(self):
        from market_data.coingecko_provider import _si
        self.assertEqual(_si(1_000_000.7), 1_000_000)

    def test_si_none_on_none(self):
        from market_data.coingecko_provider import _si
        self.assertIsNone(_si(None))


class TestCoinGeckoDemoActivation(unittest.TestCase):
    """
    Explicit named tests matching the Demo API activation spec.
    These mirror the auth-mode tests above but use the exact names
    required by the spec so they are easy to grep / report on.
    """

    def _provider(self, key: str = ""):
        from market_data.coingecko_provider import CoinGeckoProvider
        return CoinGeckoProvider(api_key=key)

    def _captured_headers(self, provider) -> dict:
        """Return headers dict from the first requests.get call."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {}
        mock_resp.raise_for_status.return_value = None
        with patch("requests.get", return_value=mock_resp) as m:
            provider._get("https://api.coingecko.com/api/v3/ping", {})
        return m.call_args.kwargs.get("headers", {})

    # ── required test names ───────────────────────────────────────────────────

    def test_coingecko_demo_mode(self):
        """DEMO mode: key present → x-cg-demo-api-key header sent."""
        p = self._provider("CG-48fmwAEckUke2odB184JDXbp")
        headers = self._captured_headers(p)
        self.assertIn("x-cg-demo-api-key", headers)
        self.assertEqual(headers["x-cg-demo-api-key"], "CG-48fmwAEckUke2odB184JDXbp")
        # must not leak pro-tier header
        self.assertNotIn("x-cg-pro-api-key", headers)

    def test_coingecko_keyless_mode(self):
        """KEYLESS mode: no key → no auth headers sent at all."""
        p = self._provider("")
        headers = self._captured_headers(p)
        self.assertEqual(headers, {})

    def test_demo_header_present(self):
        """x-cg-demo-api-key header value equals the configured key."""
        key = "CG-testdemoxxx"
        p = self._provider(key)
        headers = self._captured_headers(p)
        self.assertIn("x-cg-demo-api-key", headers)
        self.assertEqual(headers["x-cg-demo-api-key"], key)

    def test_keyless_no_header(self):
        """Empty key: headers dict must be empty (no key present at all)."""
        p = self._provider("")
        headers = self._captured_headers(p)
        self.assertNotIn("x-cg-demo-api-key", headers)
        self.assertNotIn("x-cg-pro-api-key", headers)
        self.assertEqual(len(headers), 0)

    # ── security: key never appears in log output ─────────────────────────────

    def test_api_key_not_logged(self):
        """Constructor log must show mode only — no key value."""
        import io
        from loguru import logger
        from market_data.coingecko_provider import CoinGeckoProvider

        buffer = io.StringIO()
        log_id = logger.add(buffer, level="DEBUG")
        try:
            CoinGeckoProvider(api_key="CG-supersecret")
            log_output = buffer.getvalue()
        finally:
            logger.remove(log_id)

        self.assertNotIn("CG-supersecret", log_output)
        self.assertIn("DEMO", log_output)

    def test_keyless_log_shows_keyless(self):
        """KEYLESS mode log must contain 'KEYLESS'."""
        import io
        from loguru import logger
        from market_data.coingecko_provider import CoinGeckoProvider

        buffer = io.StringIO()
        log_id = logger.add(buffer, level="DEBUG")
        try:
            CoinGeckoProvider(api_key="")
            log_output = buffer.getvalue()
        finally:
            logger.remove(log_id)

        self.assertIn("KEYLESS", log_output)


if __name__ == "__main__":
    unittest.main()
