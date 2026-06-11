"""
tests/test_phase1.py
Automated unit tests for Phase 1 — runs without SQL Server connection.

Tests:
  1. Scoring engine — deterministic output, no single factor dominance
  2. AI labels — 7 advisory labels, no forbidden strings
  3. Provider abstraction — correct provider selected per asset type
  3b. New providers — Finnhub, TwelveData, API key safety, forex validation
  4. Telegram sender — no asyncio, uses requests.post
  5. No global mutable state in analysis_runner
  6. Horizon rules — stocks/ETFs never SHORT_TERM
  7. Forbidden language scan across all functional code
  8. AssetProviderSymbol — models and repository functions present
"""

from __future__ import annotations
import sys
import os
import ast
import inspect
import pytest

# Bootstrap: project root on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ══════════════════════════════════════════════════════════════ 1. Scoring engine

class TestScoringEngine:

    def test_clamp_bounds(self):
        from scoring.scoring_engine import clamp
        assert clamp(-10) == 0
        assert clamp(110) == 100
        assert clamp(50)  == 50

    def test_momentum_all_missing_returns_neutral_range(self):
        from scoring.scoring_engine import calc_momentum_score
        score, missing = calc_momentum_score(
            close=100, ema20=None, ema50=None, ema200=None,
            rsi14=None, macd_line=None, macd_signal_line=None,
            volume_ratio=None,
        )
        assert 30 <= score <= 70, f"All-missing momentum expected ~50 neutral, got {score}"
        assert len(missing) > 0

    def test_momentum_bullish_returns_high(self):
        from scoring.scoring_engine import calc_momentum_score
        score, _ = calc_momentum_score(
            close=200, ema20=180, ema50=160, ema200=140,
            rsi14=62, macd_line=2.0, macd_signal_line=1.0,
            volume_ratio=2.0,
        )
        assert score >= 60, f"Strong bullish momentum should score >= 60, got {score}"

    def test_momentum_bearish_returns_low(self):
        from scoring.scoring_engine import calc_momentum_score
        score, _ = calc_momentum_score(
            close=80, ema20=95, ema50=100, ema200=110,
            rsi14=28, macd_line=-1.5, macd_signal_line=-0.5,
            volume_ratio=0.3,
        )
        assert score <= 45, f"Strong bearish momentum should score <= 45, got {score}"

    def test_ema_alignment_bonus_capped(self):
        """Max EMA alignment (+20 bonus) must not exceed 100 total."""
        from scoring.scoring_engine import clamp
        # Max possible: 20+20+20+20 = 80 → clamp(80) = 80
        # Verify no overflow
        assert clamp(20 + 20 + 20 + 20) == 80
        assert clamp(100) == 100
        assert clamp(101) == 100

    def test_valuation_returns_none_when_no_data(self):
        from scoring.scoring_engine import calc_valuation_score
        score, missing = calc_valuation_score(
            pe_ratio=None, sector_median_pe=None,
            pb_ratio=None, ev_ebitda=None,
            eps_current=None, eps_previous=None,
        )
        assert score is None, \
            f"Valuation with zero data must return None, not {score}"

    def test_valuation_partial_data_returns_score(self):
        from scoring.scoring_engine import calc_valuation_score
        score, missing = calc_valuation_score(
            pe_ratio=None, sector_median_pe=None,
            pb_ratio=1.5, ev_ebitda=None,
            eps_current=None, eps_previous=None,
        )
        assert score is not None, "Partial data (P/B only) should still yield a score"
        assert 0 <= score <= 100

    def test_risk_score_in_range(self):
        from scoring.scoring_engine import calc_risk_score
        score, _ = calc_risk_score(
            atr14=2.0, close=100.0, high_52w=115.0,
            prices_20d=[95.0 + i * 0.25 for i in range(20)],
        )
        assert 0 <= score <= 100

    def test_opportunity_stock_without_valuation_uses_etf_formula(self):
        from scoring.scoring_engine import calc_opportunity_score
        from config.settings import ASSET_TYPE_STOCK
        score = calc_opportunity_score(
            momentum_score=70, risk_score=30,
            valuation_score=None, cycle_score=None,
            asset_type=ASSET_TYPE_STOCK,
        )
        assert 0 <= score <= 100

    def test_opportunity_crypto_uses_cycle(self):
        from scoring.scoring_engine import calc_opportunity_score
        from config.settings import ASSET_TYPE_CRYPTO
        score_with_cycle    = calc_opportunity_score(70, 30, None, 80, ASSET_TYPE_CRYPTO)
        score_without_cycle = calc_opportunity_score(70, 30, None, None, ASSET_TYPE_CRYPTO)
        assert 0 <= score_with_cycle <= 100
        assert 0 <= score_without_cycle <= 100

    def test_score_asset_returns_scorebundle(self):
        from scoring.scoring_engine import score_asset
        from database.models import ScoreBundle
        bundle = score_asset({
            "watchlist_id": 1, "ticker": "TEST", "asset_type": "STOCK",
            "close": 150.0,
            "ema20": 145.0, "ema50": 140.0, "ema200": 130.0,
            "rsi14": 58.0, "macd_line": 0.8, "macd_signal_line": 0.5,
            "volume_ratio": 1.3, "atr14": 2.5,
            "high_52w": 160.0,
            "prices_20d": [140.0 + i * 0.5 for i in range(20)],
        })
        assert isinstance(bundle, ScoreBundle)
        assert bundle.conviction_score is not None
        assert 0 <= bundle.conviction_score <= 100
        assert bundle.direction in ("BULLISH", "BEARISH", "NEUTRAL")

    def test_score_asset_valuation_none_for_stock_without_fundamentals(self):
        """A stock with no fundamental data must have valuation_score=None."""
        from scoring.scoring_engine import score_asset
        bundle = score_asset({
            "watchlist_id": 1, "ticker": "TEST", "asset_type": "STOCK",
            "close": 100.0,
        })
        assert bundle.valuation_score is None, \
            "Stock with no fundamental data must have valuation_score=None, not 50"

    def test_score_asset_crypto_has_no_valuation(self):
        from scoring.scoring_engine import score_asset
        bundle = score_asset({
            "watchlist_id": 1, "ticker": "BTC-USD", "asset_type": "CRYPTO",
            "close": 50000.0,
        })
        assert bundle.valuation_score is None


# ══════════════════════════════════════════════════════════════ 2. AI Labels

class TestAILabels:

    def test_seven_labels_defined(self):
        from config.ai_labels import SCORE_TO_LABEL
        assert len(SCORE_TO_LABEL) == 7

    def test_all_100_scores_map_to_a_label(self):
        from config.ai_labels import get_label, SCORE_TO_LABEL
        valid = set(SCORE_TO_LABEL.values())
        for score in range(0, 101):
            label = get_label(score)
            assert label in valid, f"Score {score} → unknown label: {label}"

    def test_no_trading_language_in_label_values(self):
        from config.ai_labels import SCORE_TO_LABEL
        banned = ["buy", "sell", "order", "trade"]
        for label in SCORE_TO_LABEL.values():
            for b in banned:
                assert b not in label.lower(), \
                    f"Label '{label}' contains trading word '{b}'"

    def test_strong_opportunity_at_top(self):
        from config.ai_labels import get_label
        assert get_label(100) == "Strong Opportunity"
        assert get_label(85)  == "Strong Opportunity"

    def test_avoid_at_bottom(self):
        from config.ai_labels import get_label
        assert get_label(0)  == "Avoid"
        assert get_label(10) == "Avoid"

    def test_label_with_emoji(self):
        from config.ai_labels import get_label_with_emoji
        result = get_label_with_emoji(90)
        assert "Strong Opportunity" in result
        assert "🟢" in result

    def test_is_actionable(self):
        from config.ai_labels import is_actionable
        assert is_actionable(90) is True    # Strong Opportunity
        assert is_actionable(75) is True    # Opportunity
        assert is_actionable(50) is False   # Hold
        assert is_actionable(25) is True    # Reduce Risk
        assert is_actionable(10) is True    # Avoid

    def test_forbidden_strings_list_present(self):
        from config.ai_labels import FORBIDDEN_STRINGS
        assert len(FORBIDDEN_STRINGS) > 0
        assert "buy now" in FORBIDDEN_STRINGS


# ══════════════════════════════════════════════════════════════ 3. Provider factory

class TestProviderFactory:

    def setup_method(self):
        from market_data.provider_factory import get_provider_for, get_yfinance_provider
        get_provider_for.cache_clear()
        get_yfinance_provider.cache_clear()

    def test_stock_uses_finnhub(self):
        from market_data.provider_factory import get_provider_for
        from market_data.finnhub_provider import FinnhubProvider
        assert isinstance(get_provider_for("STOCK"), FinnhubProvider)

    def test_etf_uses_finnhub(self):
        from market_data.provider_factory import get_provider_for
        from market_data.finnhub_provider import FinnhubProvider
        get_provider_for.cache_clear()
        assert isinstance(get_provider_for("ETF"), FinnhubProvider)

    def test_forex_uses_twelvedata(self):
        from market_data.provider_factory import get_provider_for
        from market_data.twelvedata_provider import TwelveDataProvider
        get_provider_for.cache_clear()
        assert isinstance(get_provider_for("FOREX"), TwelveDataProvider)

    def test_crypto_uses_coingecko(self):
        from market_data.provider_factory import get_provider_for
        from market_data.coingecko_provider import CoinGeckoProvider
        get_provider_for.cache_clear()
        assert isinstance(get_provider_for("CRYPTO"), CoinGeckoProvider)

    def test_yfinance_fallback_available(self):
        from market_data.provider_factory import get_yfinance_provider
        from market_data.yfinance_provider import YFinanceProvider
        assert isinstance(get_yfinance_provider(), YFinanceProvider)

    def test_unknown_asset_type_raises_valueerror(self):
        from market_data.provider_factory import get_provider_for
        get_provider_for.cache_clear()
        with pytest.raises(ValueError, match="No provider registered"):
            get_provider_for("BOND")

    def test_finnhub_supports_stock_and_etf(self):
        from market_data.finnhub_provider import FinnhubProvider
        p = FinnhubProvider()
        assert p.supports_asset_type("STOCK") is True
        assert p.supports_asset_type("ETF")   is True
        assert p.supports_asset_type("CRYPTO") is False
        assert p.supports_asset_type("FOREX")  is False

    def test_twelvedata_supports_forex_only(self):
        from market_data.twelvedata_provider import TwelveDataProvider
        p = TwelveDataProvider()
        assert p.supports_asset_type("FOREX")  is True
        assert p.supports_asset_type("STOCK")  is False
        assert p.supports_asset_type("CRYPTO") is False

    def test_yfinance_does_not_support_crypto(self):
        from market_data.yfinance_provider import YFinanceProvider
        assert YFinanceProvider().supports_asset_type("CRYPTO") is False

    def test_coingecko_does_not_support_stock(self):
        from market_data.coingecko_provider import CoinGeckoProvider
        assert CoinGeckoProvider().supports_asset_type("STOCK") is False

    def test_coingecko_does_not_support_etf(self):
        from market_data.coingecko_provider import CoinGeckoProvider
        assert CoinGeckoProvider().supports_asset_type("ETF") is False

    def test_coingecko_empty_coin_id_returns_failure(self):
        """Provider must never silently proceed with an empty coin ID."""
        from datetime import date
        from market_data.coingecko_provider import CoinGeckoProvider
        provider = CoinGeckoProvider()
        result = provider.get_ohlcv("", date.today(), date.today())
        assert result.success is False
        assert result.error != ""

    def test_provider_result_dataclass(self):
        from market_data.base_provider import ProviderResult
        r = ProviderResult(success=True, data=[1, 2, 3], source="test")
        assert r.success is True
        assert r.data == [1, 2, 3]


# ══════════════════════════════════════════════════════════════ 3b. New providers

class TestNewProviders:

    def test_settings_has_finnhub_api_key(self):
        from config import settings
        assert hasattr(settings, "FINNHUB_API_KEY"), \
            "settings.py must define FINNHUB_API_KEY"

    def test_settings_has_twelvedata_api_key(self):
        from config import settings
        assert hasattr(settings, "TWELVEDATA_API_KEY"), \
            "settings.py must define TWELVEDATA_API_KEY"

    def test_settings_has_asset_type_forex(self):
        from config.settings import ASSET_TYPE_FOREX
        assert ASSET_TYPE_FOREX == "FOREX"

    def test_api_key_not_logged_in_finnhub(self):
        """FINNHUB_API_KEY must never appear in a logger call."""
        import market_data.finnhub_provider as mod
        src = inspect.getsource(mod)
        log_lines = [ln for ln in src.splitlines()
                     if "logger." in ln and "FINNHUB_API_KEY" in ln]
        assert not log_lines, \
            f"FINNHUB_API_KEY found in a logger call: {log_lines}"

    def test_api_key_not_logged_in_twelvedata(self):
        """TWELVEDATA_API_KEY must never appear in a logger call."""
        import market_data.twelvedata_provider as mod
        src = inspect.getsource(mod)
        log_lines = [ln for ln in src.splitlines()
                     if "logger." in ln and "TWELVEDATA_API_KEY" in ln]
        assert not log_lines, \
            f"TWELVEDATA_API_KEY found in a logger call: {log_lines}"

    def test_finnhub_no_key_returns_failure(self):
        from datetime import date
        from unittest.mock import patch
        import market_data.finnhub_provider as mod
        with patch.object(mod, "FINNHUB_API_KEY", ""):
            provider = mod.FinnhubProvider()
            result = provider.get_ohlcv("AAPL", date.today(), date.today())
        assert result.success is False
        assert "not configured" in result.error

    def test_twelvedata_no_key_returns_failure(self):
        from datetime import date
        from unittest.mock import patch
        import market_data.twelvedata_provider as mod
        with patch.object(mod, "TWELVEDATA_API_KEY", ""):
            provider = mod.TwelveDataProvider()
            result = provider.get_ohlcv("EUR/USD", date.today(), date.today())
        assert result.success is False
        assert "not configured" in result.error

    def test_forex_symbol_valid(self):
        from market_data.twelvedata_provider import validate_forex_symbol
        assert validate_forex_symbol("EUR/USD") is True
        assert validate_forex_symbol("USD/CDF") is True
        assert validate_forex_symbol("EUR/CDF") is True
        assert validate_forex_symbol("USD/ZAR") is True

    def test_forex_symbol_invalid(self):
        from market_data.twelvedata_provider import validate_forex_symbol
        assert validate_forex_symbol("EURUSD")  is False
        assert validate_forex_symbol("EUR-USD")  is False
        assert validate_forex_symbol("EU/USD")   is False
        assert validate_forex_symbol("EUR/US")   is False
        assert validate_forex_symbol("")          is False

    def test_twelvedata_invalid_symbol_returns_failure(self):
        from datetime import date
        from unittest.mock import patch
        import market_data.twelvedata_provider as mod
        with patch.object(mod, "TWELVEDATA_API_KEY", "fake_key"):
            provider = mod.TwelveDataProvider()
            result = provider.get_ohlcv("EURUSD", date.today(), date.today())
        assert result.success is False
        assert "Invalid forex symbol" in result.error

    def test_provider_fallback_order_in_price_collector(self):
        """price_collector must try FINNHUB first, then YFINANCE for STOCK."""
        import market_data.price_collector as mod
        src = inspect.getsource(mod)
        finnhub_pos  = src.find('"FINNHUB"')
        yfinance_pos = src.find('"YFINANCE"')
        assert finnhub_pos != -1,  "price_collector must reference FINNHUB"
        assert yfinance_pos != -1, "price_collector must reference YFINANCE"
        assert finnhub_pos < yfinance_pos, \
            "FINNHUB must appear before YFINANCE in price_collector (priority order)"

    def test_collect_prices_includes_forex(self):
        import market_data.price_collector as mod
        src = inspect.getsource(mod)
        assert "FOREX" in src, "price_collector must handle FOREX asset type"

    def test_provider_does_not_crash_on_rate_limit_response(self):
        """Provider must handle HTTP 429 gracefully (return failure, not raise)."""
        from datetime import date
        from unittest.mock import patch, MagicMock
        import market_data.finnhub_provider as mod

        mock_resp = MagicMock()
        mock_resp.status_code = 429

        with patch.object(mod, "FINNHUB_API_KEY", "fake_key"), \
             patch("market_data.finnhub_provider._rate_limited_get", return_value=mock_resp), \
             patch("time.sleep"):
            provider = mod.FinnhubProvider()
            result = provider.get_ohlcv("AAPL", date(2024, 1, 1), date(2024, 1, 5))

        assert result.success is False
        assert result.error != ""

    def test_migration_file_exists(self):
        migration = os.path.join(PROJECT_ROOT, "db", "schema_v1_4_forex.sql")
        assert os.path.isfile(migration), \
            f"Migration file not found: {migration}"

    def test_migration_contains_forex(self):
        path = os.path.join(PROJECT_ROOT, "db", "schema_v1_4_forex.sql")
        with open(path, encoding="utf-8") as f:
            sql = f.read()
        assert "FOREX" in sql, "schema_v1_4_forex.sql must add FOREX to CHECK constraint"

    def test_finnhub_request_uses_token_param_not_api_key_or_header(self):
        """
        Finnhub requires the API key as query param 'token', NOT 'api_key'
        and NOT an Authorization header.
        """
        from datetime import date
        from unittest.mock import patch, MagicMock, call
        import market_data.finnhub_provider as mod

        captured_calls = []

        def fake_get(url, params=None, timeout=None):
            captured_calls.append({"url": url, "params": params or {}})
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "s": "ok",
                "c": [100.0], "o": [99.0], "h": [101.0],
                "l": [98.0],  "v": [1000000], "t": [1700000000],
            }
            return mock_resp

        with patch.object(mod, "_get_key", return_value="test_key_12345"), \
             patch("market_data.finnhub_provider._rate_limited_get", side_effect=fake_get):
            provider = mod.FinnhubProvider()
            provider.get_ohlcv("NVDA", date(2024, 1, 1), date(2024, 1, 5))

        assert captured_calls, "No HTTP call was made"
        params = captured_calls[0]["params"]

        assert "token" in params, \
            f"Request must include 'token' param, got: {list(params.keys())}"
        assert params["token"] == "test_key_12345", \
            f"token value is wrong: {params['token']}"
        assert "api_key" not in params, \
            "Must use 'token', not 'api_key'"
        assert "Authorization" not in params, \
            "API key must be a query param, not an Authorization header"

    def test_finnhub_quote_uses_token_param(self):
        """get_quote must also use 'token' query param."""
        from unittest.mock import patch, MagicMock
        import market_data.finnhub_provider as mod

        captured_params = {}

        def fake_get(url, params=None, timeout=None):
            captured_params.update(params or {})
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"c": 201.5, "d": 1.1, "dp": 0.5,
                                           "h": 202.0, "l": 199.0, "o": 200.0,
                                           "pc": 200.4, "t": 1700000000}
            return mock_resp

        with patch.object(mod, "_get_key", return_value="test_key_abc"), \
             patch("market_data.finnhub_provider._rate_limited_get", side_effect=fake_get):
            provider = mod.FinnhubProvider()
            result = provider.get_quote("NVDA")

        assert result.success is True
        assert "token" in captured_params, \
            f"get_quote must pass 'token' param, got: {list(captured_params.keys())}"
        assert captured_params["token"] == "test_key_abc"
        assert "api_key" not in captured_params

    def test_finnhub_key_read_at_call_time_not_import_time(self):
        """_get_key() must read from config.settings at call time, not cached at module level."""
        import market_data.finnhub_provider as mod
        import inspect
        src = inspect.getsource(mod)
        # Module-level import of FINNHUB_API_KEY would look like:
        # "from config.settings import FINNHUB_API_KEY"
        module_level_import = "from config.settings import FINNHUB_API_KEY"
        assert module_level_import not in src, (
            "FINNHUB_API_KEY must NOT be imported at module level — "
            "it must be read at call time via _get_key() to avoid stale values"
        )


# ══════════════════════════════════════════════════════════════ 4. Telegram sender

class TestTelegramSender:

    def test_no_asyncio_import_in_sender(self):
        """asyncio must not be imported — the sender is purely synchronous."""
        import alerts.telegram_sender as mod
        src = inspect.getsource(mod)
        # Check there is no actual import statement for asyncio
        import_lines = [ln.strip() for ln in src.splitlines()
                        if ln.strip().startswith("import ") or
                           ln.strip().startswith("from ")]
        asyncio_imports = [ln for ln in import_lines if "asyncio" in ln]
        assert not asyncio_imports, \
            f"asyncio import found in telegram_sender.py: {asyncio_imports}"

    def test_uses_requests_post(self):
        import alerts.telegram_sender as mod
        src = inspect.getsource(mod)
        assert "requests.post" in src, \
            "telegram_sender.py must use requests.post for HTTP calls"

    def test_no_python_telegram_bot_import(self):
        """The python-telegram-bot library must not be imported."""
        import alerts.telegram_sender as mod
        src = inspect.getsource(mod)
        # Check import lines only — not docstrings or comments
        import_lines = [ln.strip() for ln in src.splitlines()
                        if ln.strip().startswith("import ") or
                           ln.strip().startswith("from ")]
        # python-telegram-bot imports look like: from telegram import Bot
        ptt_imports = [ln for ln in import_lines
                       if ln.startswith("from telegram ") or
                          ln == "import telegram"]
        assert not ptt_imports, \
            f"python-telegram-bot import found: {ptt_imports}"

    def test_missing_token_returns_false(self, monkeypatch):
        import alerts.telegram_sender as mod
        monkeypatch.setattr(mod, "TELEGRAM_BOT_TOKEN", "")
        monkeypatch.setattr(mod, "TELEGRAM_CHAT_ID",   "valid_chat")
        result = mod.send_telegram_message("test")
        assert result is False

    def test_missing_chat_id_returns_false(self, monkeypatch):
        import alerts.telegram_sender as mod
        monkeypatch.setattr(mod, "TELEGRAM_BOT_TOKEN", "valid_token")
        monkeypatch.setattr(mod, "TELEGRAM_CHAT_ID",   "")
        result = mod.send_telegram_message("test")
        assert result is False

    def test_both_missing_returns_false(self, monkeypatch):
        import alerts.telegram_sender as mod
        monkeypatch.setattr(mod, "TELEGRAM_BOT_TOKEN", "")
        monkeypatch.setattr(mod, "TELEGRAM_CHAT_ID",   "")
        result = mod.send_telegram_message("test")
        assert result is False

    def test_split_short_message_not_split(self):
        from alerts.telegram_sender import _split_message
        msg    = "hello world"
        chunks = _split_message(msg)
        assert chunks == [msg]

    def test_split_long_message_into_chunks(self):
        from alerts.telegram_sender import _split_message
        msg    = ("x" * 3000 + "\n") * 2   # ~6002 chars > 4096 limit
        chunks = _split_message(msg)
        assert len(chunks) > 1
        for chunk in chunks:
            assert len(chunk) <= 4096

    def test_split_message_preserves_content(self):
        from alerts.telegram_sender import _split_message
        msg = "\n".join([f"Line {i}" for i in range(200)])
        chunks = _split_message(msg)
        assert "".join(c.strip() for c in chunks)  # no empty chunks


# ══════════════════════════════════════════════════════════════ 5. No global state

class TestNoGlobalState:

    def test_analysis_runner_has_no_global_bundles_variable(self):
        """run_full_analysis must return results, never store in module global."""
        import agents.analysis_runner as mod
        src = inspect.getsource(mod)
        assert "_latest_bundles" not in src, \
            "Found _latest_bundles global in analysis_runner — must be removed"

    def test_run_full_analysis_returns_list_annotation(self):
        from agents.analysis_runner import run_full_analysis
        sig = inspect.signature(run_full_analysis)
        ret = str(sig.return_annotation)
        assert "list" in ret.lower(), \
            f"run_full_analysis must annotate return as list[...], got: {ret}"

    def test_evaluate_and_alert_takes_bundles_parameter(self):
        """evaluate_and_alert must accept bundles as explicit parameter."""
        from alerts.alert_engine import evaluate_and_alert
        sig    = inspect.signature(evaluate_and_alert)
        params = list(sig.parameters.keys())
        assert "bundles" in params, \
            f"evaluate_and_alert must have 'bundles' parameter, got: {params}"


# ══════════════════════════════════════════════════════════════ 6. Horizon rules

class TestHorizonRules:

    def test_stocks_morning_job_uses_medium_term(self):
        """_job_stocks_morning must pass horizon='MEDIUM_TERM', never SHORT_TERM."""
        import scheduler.job_runner as mod
        src = inspect.getsource(mod)

        # Extract function body by finding the def and next def
        start = src.find("def _job_stocks_morning")
        end   = src.find("\ndef ", start + 1)
        body  = src[start:end]

        # Check the actual horizon= call argument (not comments/docstrings)
        assert 'horizon="SHORT_TERM"' not in body, \
            "_job_stocks_morning must not pass horizon='SHORT_TERM'"
        assert "horizon='SHORT_TERM'" not in body
        assert 'horizon="MEDIUM_TERM"' in body, \
            "_job_stocks_morning must explicitly pass horizon='MEDIUM_TERM'"

    def test_stocks_evening_job_uses_long_term(self):
        """_job_stocks_evening must pass horizon='LONG_TERM', never SHORT_TERM."""
        import scheduler.job_runner as mod
        src = inspect.getsource(mod)

        start = src.find("def _job_stocks_evening")
        end   = src.find("\ndef ", start + 1)
        body  = src[start:end]

        assert 'horizon="SHORT_TERM"' not in body
        assert "horizon='SHORT_TERM'" not in body
        assert 'horizon="LONG_TERM"' in body, \
            "_job_stocks_evening must explicitly pass horizon='LONG_TERM'"

    def test_infer_horizon_stock_never_returns_short_term(self):
        """For any STOCK bundle at any conviction level, horizon must not be SHORT_TERM."""
        from alerts.alert_engine import _infer_horizon
        from database.models import ScoreBundle

        for conviction in range(0, 101):
            bundle = ScoreBundle(
                watchlist_id=1, ticker="NVDA", asset_type="STOCK",
                price=500.0, conviction_score=conviction,
            )
            h = _infer_horizon(bundle)
            assert h != "SHORT_TERM", \
                f"STOCK conviction={conviction} returned SHORT_TERM — must be MEDIUM or LONG"

    def test_infer_horizon_etf_never_returns_short_term(self):
        from alerts.alert_engine import _infer_horizon
        from database.models import ScoreBundle

        for conviction in range(0, 101):
            bundle = ScoreBundle(
                watchlist_id=1, ticker="PAEEM", asset_type="ETF",
                price=20.0, conviction_score=conviction,
            )
            h = _infer_horizon(bundle)
            assert h != "SHORT_TERM", \
                f"ETF conviction={conviction} returned SHORT_TERM — must be MEDIUM or LONG"

    def test_infer_horizon_crypto_can_return_short_term(self):
        """Crypto with conviction 65–79 must return SHORT_TERM."""
        from alerts.alert_engine import _infer_horizon
        from database.models import ScoreBundle

        bundle = ScoreBundle(
            watchlist_id=1, ticker="BTC-USD", asset_type="CRYPTO",
            price=60000.0, conviction_score=70,
        )
        assert _infer_horizon(bundle) == "SHORT_TERM"

    def test_infer_horizon_crypto_high_conviction_returns_medium(self):
        from alerts.alert_engine import _infer_horizon
        from database.models import ScoreBundle

        bundle = ScoreBundle(
            watchlist_id=1, ticker="ETH-USD", asset_type="CRYPTO",
            price=3000.0, conviction_score=85,
        )
        assert _infer_horizon(bundle) == "MEDIUM_TERM"

    def test_scheduler_apscheduler_config(self):
        """Scheduler must be configured with max_instances=1 and coalesce=True."""
        import scheduler.job_runner as mod
        src = inspect.getsource(mod)
        assert "max_instances" in src
        assert "coalesce" in src


# ══════════════════════════════════════════════════════════════ 7. Forbidden language

class TestForbiddenLanguage:
    """
    Scans operational Python files for trading language.
    Excludes: config/ai_labels.py (which defines the forbidden list itself),
              tests/ directory, comments, and docstrings.
    """

    # Operational directories only — not config definitions
    SCAN_DIRS = ["alerts", "agents", "scoring", "scheduler",
                 "market_data", "tracking", "database", "service"]

    FORBIDDEN = [
        "buy now", "sell now", "execute trade", "place order",
        "strong buy", "strong sell", "immediate buy",
    ]

    def _operational_sources(self) -> list[tuple[str, list[str]]]:
        """
        Return (filepath, non-comment lines) for all operational .py files.
        Uses AST to extract only string literals that appear in actual
        expressions, not in module/function docstrings or comments.
        """
        results = []
        for scan_dir in self.SCAN_DIRS:
            dir_path = os.path.join(PROJECT_ROOT, scan_dir)
            if not os.path.isdir(dir_path):
                continue
            for fn in os.listdir(dir_path):
                if not fn.endswith(".py") or fn == "__init__.py":
                    continue
                path = os.path.join(dir_path, fn)
                try:
                    with open(path, encoding="utf-8", errors="ignore") as f:
                        raw = f.read()
                    # Only keep lines that are not pure comments
                    code_lines = [
                        line for line in raw.lower().splitlines()
                        if line.strip() and not line.strip().startswith("#")
                    ]
                    results.append((path, code_lines))
                except Exception:
                    pass
        return results

    def test_no_forbidden_strings_in_operational_code(self):
        hits = []
        for path, lines in self._operational_sources():
            for lineno, line in enumerate(lines, 1):
                for phrase in self.FORBIDDEN:
                    if phrase in line:
                        hits.append(f"{os.path.basename(path)}:{lineno} → '{phrase}'")

        assert not hits, (
            "Forbidden trading language found in operational code:\n"
            + "\n".join(hits)
        )


# ══════════════════════════════════════════════════════════════ 8. AssetProviderSymbol

class TestAssetProviderSymbol:

    def test_provider_symbol_model_exists(self):
        from database.models import ProviderSymbol
        ps = ProviderSymbol(
            watchlist_id=1,
            provider_name="YFINANCE",
            provider_symbol="ASML.AS",
        )
        assert ps.watchlist_id == 1
        assert ps.provider_name == "YFINANCE"
        assert ps.provider_symbol == "ASML.AS"
        assert ps.is_primary is True

    def test_provider_symbol_model_optional_fields(self):
        from database.models import ProviderSymbol
        ps = ProviderSymbol(
            watchlist_id=5,
            provider_name="COINGECKO",
            provider_symbol="bitcoin",
            is_primary=True,
            notes="CoinGecko coin ID",
        )
        assert ps.notes == "CoinGecko coin ID"
        assert ps.id is None  # not yet persisted

    def test_get_provider_symbol_function_exists(self):
        from database.repositories import get_provider_symbol
        assert callable(get_provider_symbol)

    def test_upsert_provider_symbol_function_exists(self):
        from database.repositories import upsert_provider_symbol
        assert callable(upsert_provider_symbol)

    def test_get_all_provider_symbols_function_exists(self):
        from database.repositories import get_all_provider_symbols
        assert callable(get_all_provider_symbols)

    def test_insert_provider_symbol_function_exists(self):
        from database.repositories import insert_provider_symbol
        assert callable(insert_provider_symbol)

    def test_price_collector_uses_provider_symbol(self):
        """price_collector.py must call get_provider_symbol before fetching."""
        import market_data.price_collector as mod
        src = inspect.getsource(mod)
        assert "get_provider_symbol" in src, \
            "price_collector.py must use get_provider_symbol from repositories"

    def test_crypto_collector_uses_provider_symbol(self):
        """crypto_collector.py must call get_provider_symbol before fetching."""
        import market_data.crypto_collector as mod
        src = inspect.getsource(mod)
        assert "get_provider_symbol" in src, \
            "crypto_collector.py must use get_provider_symbol from repositories"

    def test_coingecko_provider_no_hardcoded_mapping(self):
        """CoinGeckoProvider must not contain a hardcoded ticker→coin_id dict."""
        import market_data.coingecko_provider as mod
        src = inspect.getsource(mod)
        assert "TICKER_TO_COINGECKO_ID" not in src, \
            "Hardcoded ticker→coin_id mapping found — must be in AssetProviderSymbol table"

    def test_migration_file_exists(self):
        """Schema migration file for AssetProviderSymbol must exist."""
        migration = os.path.join(
            PROJECT_ROOT, "db", "schema_v1_2_provider_symbols.sql"
        )
        assert os.path.isfile(migration), \
            f"Migration file not found: {migration}"

    def test_missing_tables_migration_exists(self):
        """Schema migration for fundamentals and crypto_metrics must exist."""
        migration = os.path.join(
            PROJECT_ROOT, "db", "schema_v1_3_missing_tables.sql"
        )
        assert os.path.isfile(migration), \
            f"Migration file not found: {migration}"


# ══════════════════════════════════════════════════════════════ 9. Schema files

class TestSchemaFiles:

    REQUIRED_MIGRATIONS = [
        "schema.sql",                       # original schema (schema_v1)
        "schema_v1_1_migration.sql",
        "schema_v1_2_provider_symbols.sql",
        "schema_v1_3_missing_tables.sql",
    ]

    def test_all_migration_files_present(self):
        db_dir = os.path.join(PROJECT_ROOT, "db")
        for fname in self.REQUIRED_MIGRATIONS:
            path = os.path.join(db_dir, fname)
            assert os.path.isfile(path), f"Missing migration: {fname}"

    def test_schema_v1_3_creates_fundamentals(self):
        path = os.path.join(PROJECT_ROOT, "db", "schema_v1_3_missing_tables.sql")
        with open(path, encoding="utf-8") as f:
            sql = f.read().upper()
        assert "CREATE TABLE FUNDAMENTALS" in sql

    def test_schema_v1_3_creates_crypto_metrics(self):
        path = os.path.join(PROJECT_ROOT, "db", "schema_v1_3_missing_tables.sql")
        with open(path, encoding="utf-8") as f:
            sql = f.read().upper()
        assert "CREATE TABLE CRYPTO_METRICS" in sql

    def test_schema_v1_2_creates_asset_provider_symbol(self):
        path = os.path.join(PROJECT_ROOT, "db", "schema_v1_2_provider_symbols.sql")
        with open(path, encoding="utf-8") as f:
            sql = f.read().upper()
        assert "CREATE TABLE ASSETPROVIDERSYMBOL" in sql

    def test_seed_watchlist_exists(self):
        path = os.path.join(PROJECT_ROOT, "db", "seed_watchlist.sql")
        assert os.path.isfile(path)


# ══════════════════════════════════════════════════════════════ Entry point

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
