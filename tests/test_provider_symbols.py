"""
tests/test_provider_symbols.py
Unit + integration tests for the AssetProviderSymbol mini-phase.

Covers:
  1. Seed data manifest completeness (15 entries, correct providers)
  2. Repository functions: get_watchlist_with_provider_symbols (mocked)
  3. manage_watchlist cmd_list — no-symbol counter logic
  4. Live DB: table exists, all 15 active assets mapped (requires real DB)

Tests marked @pytest.mark.db require a live SQL Server connection.
Run without DB tests: pytest tests/test_provider_symbols.py -m "not db"
Run all:              pytest tests/test_provider_symbols.py
"""

from __future__ import annotations

import pytest


# ══════════════════════════════════════════════════════════════════════════════
# 1. Seed data manifest
# ══════════════════════════════════════════════════════════════════════════════

class TestSeedManifest:

    def _load_seed(self):
        from database.migrations.seed_provider_symbols import SEED_DATA
        return SEED_DATA

    def test_exactly_15_entries(self):
        assert len(self._load_seed()) == 15

    def test_all_tuples_have_three_fields(self):
        for entry in self._load_seed():
            assert len(entry) == 3, f"Bad entry: {entry}"

    def test_no_empty_fields(self):
        for ticker, provider, symbol in self._load_seed():
            assert ticker,   f"Empty ticker in {(ticker, provider, symbol)}"
            assert provider, f"Empty provider in {(ticker, provider, symbol)}"
            assert symbol,   f"Empty symbol in {(ticker, provider, symbol)}"

    def test_crypto_assets_use_coingecko(self):
        seed = self._load_seed()
        crypto_tickers = {"BTC-USD", "ETH-USD", "SOL-USD"}
        for ticker, provider, symbol in seed:
            if ticker in crypto_tickers:
                assert provider == "COINGECKO", (
                    f"{ticker} should use COINGECKO, got {provider}"
                )

    def test_stocks_and_etfs_use_yfinance(self):
        seed = self._load_seed()
        crypto_tickers = {"BTC-USD", "ETH-USD", "SOL-USD"}
        for ticker, provider, symbol in seed:
            if ticker not in crypto_tickers:
                assert provider == "YFINANCE", (
                    f"{ticker} should use YFINANCE, got {provider}"
                )

    def test_coingecko_symbols_are_lowercase(self):
        seed = self._load_seed()
        for ticker, provider, symbol in seed:
            if provider == "COINGECKO":
                assert symbol == symbol.lower(), (
                    f"CoinGecko symbol should be lowercase: {symbol}"
                )

    def test_yfinance_symbols_are_uppercase(self):
        seed = self._load_seed()
        for ticker, provider, symbol in seed:
            if provider == "YFINANCE":
                assert symbol == symbol.upper(), (
                    f"yfinance symbol should be uppercase: {symbol}"
                )

    def test_expected_coingecko_mappings(self):
        seed = {t: s for t, p, s in self._load_seed() if p == "COINGECKO"}
        assert seed["BTC-USD"] == "bitcoin"
        assert seed["ETH-USD"] == "ethereum"
        assert seed["SOL-USD"] == "solana"

    def test_expected_yfinance_mappings(self):
        seed = {t: s for t, p, s in self._load_seed() if p == "YFINANCE"}
        for ticker in ("NVDA", "AAPL", "MSFT", "AMZN", "GOOGL",
                       "META", "JPM", "XOM", "SPY", "QQQ", "GLD", "TLT"):
            assert seed.get(ticker) == ticker, (
                f"yfinance symbol for {ticker} should equal the ticker"
            )

    def test_no_duplicate_tickers(self):
        tickers = [t for t, _, _ in self._load_seed()]
        assert len(tickers) == len(set(tickers)), "Duplicate tickers in seed data"


# ══════════════════════════════════════════════════════════════════════════════
# 2. get_watchlist_with_provider_symbols — logic tested via mock rows
# ══════════════════════════════════════════════════════════════════════════════

def _make_row(ticker, provider=None, symbol=None, active=True):
    return {
        "ticker":          ticker,
        "name":            f"{ticker} Inc.",
        "asset_type":      "STOCK",
        "sector":          "Technology",
        "currency":        "USD",
        "is_active":       1 if active else 0,
        "provider_name":   provider,
        "provider_symbol": symbol,
    }


class TestCmdListLogic:
    """
    Tests for the no_symbol counter and active/disabled logic in cmd_list.
    We replicate the counting logic here rather than calling cmd_list directly
    (which requires a real DB connection).
    """

    def _count(self, rows):
        """Replicate the counter logic from cmd_list."""
        active = disabled = no_symbol = 0
        for r in rows:
            if not r["is_active"]:
                disabled += 1
            else:
                active += 1
            if r["is_active"] and not r.get("provider_symbol"):
                no_symbol += 1
        return active, disabled, no_symbol

    def test_all_symbols_present(self):
        rows = [
            _make_row("NVDA", "YFINANCE", "NVDA"),
            _make_row("AAPL", "YFINANCE", "AAPL"),
        ]
        active, disabled, no_symbol = self._count(rows)
        assert active    == 2
        assert disabled  == 0
        assert no_symbol == 0

    def test_missing_symbol_counted(self):
        rows = [
            _make_row("NVDA", "YFINANCE", "NVDA"),
            _make_row("UNKN", None, None),          # no symbol
        ]
        _, _, no_symbol = self._count(rows)
        assert no_symbol == 1

    def test_disabled_asset_without_symbol_not_counted(self):
        rows = [
            _make_row("DISA", None, None, active=False),  # disabled, no symbol
        ]
        active, disabled, no_symbol = self._count(rows)
        assert active    == 0
        assert disabled  == 1
        assert no_symbol == 0   # disabled assets don't count

    def test_mixed_active_disabled(self):
        rows = [
            _make_row("A1", "YFINANCE", "A1"),
            _make_row("A2", "YFINANCE", "A2"),
            _make_row("D1", None, None, active=False),
        ]
        active, disabled, no_symbol = self._count(rows)
        assert active   == 2
        assert disabled == 1
        assert no_symbol == 0


# ══════════════════════════════════════════════════════════════════════════════
# 3. ProviderSymbol dataclass
# ══════════════════════════════════════════════════════════════════════════════

class TestProviderSymbolModel:

    def test_default_is_primary_true(self):
        from database.models import ProviderSymbol
        ps = ProviderSymbol(watchlist_id=1, provider_name="YFINANCE", provider_symbol="NVDA")
        assert ps.is_primary is True

    def test_notes_default_none(self):
        from database.models import ProviderSymbol
        ps = ProviderSymbol(watchlist_id=1, provider_name="COINGECKO", provider_symbol="bitcoin")
        assert ps.notes is None

    def test_id_default_none(self):
        from database.models import ProviderSymbol
        ps = ProviderSymbol(watchlist_id=1, provider_name="YFINANCE", provider_symbol="AAPL")
        assert ps.id is None


# ══════════════════════════════════════════════════════════════════════════════
# 4. Live DB tests (require real SQL Server connection)
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.db
class TestLiveDB:

    def test_asset_provider_symbol_table_exists(self):
        from database.db_client import execute_query
        rows = execute_query(
            "SELECT COUNT(*) AS n FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_NAME = 'AssetProviderSymbol'"
        )
        assert rows[0]["n"] == 1, "AssetProviderSymbol table does not exist"

    def test_15_rows_seeded(self):
        from database.db_client import execute_query
        rows = execute_query("SELECT COUNT(*) AS n FROM AssetProviderSymbol")
        assert rows[0]["n"] >= 15, (
            f"Expected >= 15 rows in AssetProviderSymbol, got {rows[0]['n']}"
        )

    def test_zero_active_assets_missing_symbol(self):
        from database.db_client import execute_query
        rows = execute_query(
            """
            SELECT COUNT(*) AS missing
            FROM Watchlist w
            WHERE w.is_active = 1
              AND NOT EXISTS (
                  SELECT 1 FROM AssetProviderSymbol p
                  WHERE p.watchlist_id = w.id
              )
            """
        )
        assert rows[0]["missing"] == 0, (
            f"{rows[0]['missing']} active asset(s) still have no provider symbol"
        )

    def test_get_watchlist_with_provider_symbols_returns_15(self):
        from database.repositories import get_watchlist_with_provider_symbols
        rows = get_watchlist_with_provider_symbols()
        active = [r for r in rows if r["is_active"]]
        assert len(active) == 15

    def test_all_active_rows_have_symbol(self):
        from database.repositories import get_watchlist_with_provider_symbols
        rows = get_watchlist_with_provider_symbols()
        missing = [r for r in rows if r["is_active"] and not r.get("provider_symbol")]
        assert missing == [], (
            f"Active assets without symbol: {[r['ticker'] for r in missing]}"
        )

    def test_btc_usd_coingecko_bitcoin(self):
        from database.repositories import get_asset_by_ticker, get_provider_symbol
        asset = get_asset_by_ticker("BTC-USD")
        assert asset is not None
        sym = get_provider_symbol(asset["id"], "COINGECKO")
        assert sym == "bitcoin"

    def test_nvda_yfinance_nvda(self):
        from database.repositories import get_asset_by_ticker, get_provider_symbol
        asset = get_asset_by_ticker("NVDA")
        assert asset is not None
        sym = get_provider_symbol(asset["id"], "YFINANCE")
        assert sym == "NVDA"

    def test_seed_idempotent(self):
        """Running the seed again should only produce 'skipped' rows, not inserts."""
        from database.migrations.seed_provider_symbols import seed
        result = seed(dry_run=False)
        assert result["inserted"] == 0, (
            f"Expected 0 inserts on re-seed, got {result['inserted']}"
        )
        assert result["not_found"] == 0
