"""
manage_watchlist.py
CLI for managing the MarketAgent watchlist without modifying source code.

Commands:
  add               Add a new asset to the watchlist
  add-provider-symbol  Add or update a provider symbol mapping
  disable           Deactivate an asset (preserves history)
  enable            Re-activate an asset
  list              Display the current watchlist
  test-symbol       Verify a provider symbol can fetch live data

Usage examples:

  python manage_watchlist.py add \\
      --ticker MSFT --name "Microsoft Corporation" \\
      --asset-type STOCK --exchange NASDAQ \\
      --sector Technology --currency USD \\
      --provider-symbol MSFT --provider YFINANCE

  python manage_watchlist.py add \\
      --ticker ADA --name "Cardano" \\
      --asset-type CRYPTO --exchange COINGECKO \\
      --sector Cryptocurrency --currency USD \\
      --provider-symbol cardano --provider COINGECKO

  python manage_watchlist.py add-provider-symbol \\
      --ticker ASML --provider YFINANCE --symbol ASML.AS

  python manage_watchlist.py disable --ticker SOUN

  python manage_watchlist.py enable  --ticker SOUN

  python manage_watchlist.py list

  python manage_watchlist.py test-symbol \\
      --provider YFINANCE --symbol ASML.AS

  python manage_watchlist.py test-symbol \\
      --provider COINGECKO --symbol bitcoin
"""

from __future__ import annotations
import sys
import os
import argparse
from datetime import date, timedelta

# ── Bootstrap: ensure project root is on sys.path ─────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from logging_setup.logger import setup_logger
setup_logger()

from loguru import logger


# ══════════════════════════════════════════════════════════════ Validation

VALID_ASSET_TYPES = ["STOCK", "ETF", "CRYPTO", "FOREX"]

VALID_SECTORS = [
    "Technology", "Financials", "Energy", "Industrials",
    "Healthcare", "Consumer", "Defense", "Materials",
    "Utilities", "Real Estate", "Broad Market",
    "Fixed Income", "Commodities", "Cryptocurrency",
]

VALID_CURRENCIES = [
    "USD", "EUR", "GBP", "CHF", "JPY",
    "CAD", "AUD", "SGD", "HKD",
]

VALID_PROVIDERS = ["YFINANCE", "COINGECKO", "ALPHAVANTAGE", "FINNHUB", "TWELVEDATA", "POLYGON"]


def validate_add(args) -> list[str]:
    """Return a list of validation error messages (empty = valid)."""
    errors: list[str] = []

    # asset_type
    if args.asset_type.upper() not in VALID_ASSET_TYPES:
        errors.append(
            f"Invalid asset_type '{args.asset_type}'. "
            f"Must be one of: {', '.join(VALID_ASSET_TYPES)}"
        )

    # sector
    if args.sector and args.sector not in VALID_SECTORS:
        errors.append(
            f"Invalid sector '{args.sector}'. "
            f"Valid sectors: {', '.join(VALID_SECTORS)}"
        )

    # currency
    if args.currency.upper() not in VALID_CURRENCIES:
        errors.append(
            f"Invalid currency '{args.currency}'. "
            f"Valid: {', '.join(VALID_CURRENCIES)}"
        )

    # FOREX validation
    if args.asset_type.upper() == "FOREX":
        from market_data.twelvedata_provider import validate_forex_symbol
        if args.provider_symbol and not validate_forex_symbol(args.provider_symbol):
            errors.append(
                f"Invalid FOREX symbol '{args.provider_symbol}'. "
                "Expected format: BASE/QUOTE (e.g. EUR/USD, USD/ZAR, EUR/CDF)."
            )
        if not args.provider_symbol and not args.provider:
            errors.append(
                "For FOREX assets, please provide --provider-symbol and --provider.\n"
                "  Example: --provider TWELVEDATA --provider-symbol EUR/USD"
            )

    # CRYPTO exchange recommendation
    if args.asset_type.upper() == "CRYPTO":
        if args.exchange and args.exchange.upper() not in ("COINGECKO", "GLOBAL"):
            errors.append(
                f"Warning: for CRYPTO assets, exchange should be 'COINGECKO'. "
                f"Got: '{args.exchange}'."
            )
        if not args.provider_symbol and not args.provider:
            errors.append(
                "For CRYPTO assets, please provide --provider-symbol and --provider "
                "so the system knows which CoinGecko ID to use.\n"
                "  Example: --provider COINGECKO --provider-symbol bitcoin"
            )

    # STOCK/ETF provider recommendation
    if args.asset_type.upper() in ("STOCK", "ETF"):
        if not args.provider_symbol and not args.provider:
            errors.append(
                "For STOCK/ETF assets, please provide --provider-symbol and --provider.\n"
                "  Preferred: --provider FINNHUB --provider-symbol AAPL\n"
                "  Fallback:  --provider YFINANCE --provider-symbol ASML.AS\n"
                "  (For US tickers the symbol is usually the same as the ticker.)"
            )

    return errors


# ══════════════════════════════════════════════════════════════ Commands

def cmd_add(args) -> int:
    """Add a new asset to the watchlist."""
    from database.repositories import (
        ticker_exists, insert_asset, upsert_provider_symbol,
    )
    from database.models import ProviderSymbol

    ticker = args.ticker.upper()

    # ── Check duplicate ───────────────────────────────────────────────────────
    if ticker_exists(ticker):
        print(f"[ERROR] Ticker '{ticker}' already exists in Watchlist.")
        print("        Use 'enable' to re-activate it if it was disabled.")
        return 1

    # ── Validate ──────────────────────────────────────────────────────────────
    errors = validate_add(args)
    if errors:
        print("[VALIDATION ERRORS]")
        for e in errors:
            print(f"  • {e}")
        return 1

    # ── Insert Watchlist row ──────────────────────────────────────────────────
    try:
        watchlist_id = insert_asset(
            ticker=ticker,
            name=args.name,
            asset_type=args.asset_type.upper(),
            exchange=args.exchange,
            sector=args.sector,
            currency=args.currency.upper(),
        )
        print(f"[OK] Added {ticker} — {args.name} (id={watchlist_id})")
    except Exception as exc:
        print(f"[ERROR] Failed to insert asset: {exc}")
        return 1

    # ── Insert provider symbol if provided ────────────────────────────────────
    if args.provider_symbol and args.provider:
        try:
            ps = ProviderSymbol(
                watchlist_id=watchlist_id,
                provider_name=args.provider.upper(),
                provider_symbol=args.provider_symbol,
            )
            upsert_provider_symbol(ps)
            print(
                f"[OK] Provider symbol registered: "
                f"{args.provider.upper()} → {args.provider_symbol}"
            )
        except Exception as exc:
            print(f"[WARN] Asset added but provider symbol failed: {exc}")
            print(
                f"       Run: python manage_watchlist.py add-provider-symbol "
                f"--ticker {ticker} "
                f"--provider {args.provider.upper()} "
                f"--symbol {args.provider_symbol}"
            )
    else:
        print(
            f"[REMINDER] No provider symbol set. "
            f"The scanner will skip {ticker} until a provider symbol is added."
        )
        print(
            f"  Run: python manage_watchlist.py add-provider-symbol "
            f"--ticker {ticker} --provider <PROVIDER> --symbol <SYMBOL>"
        )

    return 0


def cmd_add_provider_symbol(args) -> int:
    """Add or update a provider symbol for an existing asset."""
    from database.repositories import (
        get_asset_by_ticker, upsert_provider_symbol,
    )
    from database.models import ProviderSymbol

    ticker = args.ticker.upper()
    asset  = get_asset_by_ticker(ticker)
    if not asset:
        print(f"[ERROR] Ticker '{ticker}' not found in Watchlist.")
        return 1

    provider = args.provider.upper()
    if provider not in VALID_PROVIDERS:
        print(f"[ERROR] Unknown provider '{provider}'. Valid: {', '.join(VALID_PROVIDERS)}")
        return 1

    try:
        ps = ProviderSymbol(
            watchlist_id=asset["id"],
            provider_name=provider,
            provider_symbol=args.symbol,
        )
        upsert_provider_symbol(ps)
        print(
            f"[OK] Provider symbol set: {ticker} → {provider}: {args.symbol}"
        )
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}")
        return 1


def cmd_disable(args) -> int:
    """Deactivate an asset. History is preserved."""
    from database.repositories import set_asset_active, get_asset_by_ticker

    ticker = args.ticker.upper()
    asset  = get_asset_by_ticker(ticker)
    if not asset:
        print(f"[ERROR] Ticker '{ticker}' not found.")
        return 1

    if not asset["is_active"]:
        print(f"[INFO] {ticker} is already disabled.")
        return 0

    ok = set_asset_active(ticker, False)
    if ok:
        print(
            f"[OK] {ticker} disabled (is_active=0). "
            f"History preserved. Use 'enable' to reactivate."
        )
        return 0
    else:
        print(f"[ERROR] Update failed for {ticker}.")
        return 1


def cmd_enable(args) -> int:
    """Re-activate a disabled asset."""
    from database.repositories import set_asset_active, get_asset_by_ticker

    ticker = args.ticker.upper()
    asset  = get_asset_by_ticker(ticker)
    if not asset:
        print(f"[ERROR] Ticker '{ticker}' not found.")
        return 1

    if asset["is_active"]:
        print(f"[INFO] {ticker} is already active.")
        return 0

    ok = set_asset_active(ticker, True)
    if ok:
        print(f"[OK] {ticker} re-enabled (is_active=1).")
        return 0
    else:
        print(f"[ERROR] Update failed for {ticker}.")
        return 1


def cmd_list(args) -> int:
    """Display all watchlist assets with real provider symbol status."""
    from database.repositories import get_watchlist_with_provider_symbols

    rows = get_watchlist_with_provider_symbols()

    if not rows:
        print("Watchlist is empty.")
        return 0

    # ── Header ────────────────────────────────────────────────────────────────
    fmt = "{:<12} {:<32} {:<7} {:<12} {:<22} {:<6} {:<8}"
    header = fmt.format(
        "TICKER", "NAME", "TYPE",
        "PROVIDER", "PROVIDER SYMBOL", "CURR", "ACTIVE"
    )
    print()
    print(header)
    print("-" * len(header))

    active_count = disabled_count = no_symbol = 0

    for r in rows:
        active_flag = "[YES]" if r["is_active"] else "[NO] "
        sym      = r.get("provider_symbol") or "[MISSING]"
        provider = r.get("provider_name")   or "-"

        if not r["is_active"]:
            disabled_count += 1
        else:
            active_count += 1

        if r["is_active"] and (not r.get("provider_symbol")):
            no_symbol += 1


        print(fmt.format(
            r["ticker"][:11],
            (r["name"] or "")[:31],
            r["asset_type"][:6],
            provider[:11],
            sym[:21],
            r["currency"][:5],
            active_flag,
        ))

    print("-" * len(header))
    print(
        f"  Total: {len(rows)}  |  Active: {active_count}  |  "
        f"Disabled: {disabled_count}  |  Missing symbol: {no_symbol}"
    )
    print()

    if no_symbol > 0:
        print(
            f"[WARN] {no_symbol} active asset(s) have no provider symbol and will be "
            f"skipped by the scanner."
        )
        print(
            "   Fix: python manage_watchlist.py add-provider-symbol "
            "--ticker <TICKER> --provider <PROVIDER> --symbol <SYMBOL>"
        )
    else:
        print("[OK] All active assets have a provider symbol configured.")
    print()
    return 0


def cmd_test_symbol(args) -> int:
    """
    Verify that a provider symbol can fetch live market data.
    Does NOT write anything to the database.
    """
    provider_name = args.provider.upper()
    symbol        = args.symbol

    print(f"\nTesting: provider={provider_name}, symbol={symbol}")
    print("─" * 50)

    if provider_name == "YFINANCE":
        return _test_yfinance(symbol)
    elif provider_name == "COINGECKO":
        return _test_coingecko(symbol)
    elif provider_name == "FINNHUB":
        return _test_finnhub(symbol)
    elif provider_name == "TWELVEDATA":
        return _test_twelvedata(symbol)
    else:
        print(f"[ERROR] test-symbol not implemented for provider '{provider_name}'.")
        return 1


def _test_yfinance(symbol: str) -> int:
    from market_data.yfinance_provider import YFinanceProvider
    provider = YFinanceProvider()
    end   = date.today()
    start = end - timedelta(days=5)

    result = provider.get_ohlcv(symbol, start, end)
    if result.success and result.data:
        bars = result.data
        latest = bars[-1]
        print(f"[OK] yfinance — {symbol}")
        print(f"     Latest bar : {latest.date}")
        print(f"     Close price: ${latest.close:,.4f}")
        print(f"     Bars fetched: {len(bars)}")
        print()
        print("[OK] Symbol is valid. Ready to use in add-provider-symbol.")
        return 0
    else:
        print(f"[FAIL] yfinance — {symbol}")
        print(f"       Error: {result.error}")
        print()
        print("[HINT] For European stocks, try adding the exchange suffix:")
        print("       ASML.AS (Amsterdam), AI.PA (Paris), SAP.DE (Frankfurt)")
        return 1


def _test_finnhub(symbol: str) -> int:
    from market_data.finnhub_provider import FinnhubProvider
    import config.settings as _s
    api_key = (_s.FINNHUB_API_KEY or "").strip()
    if not api_key:
        print("[ERROR] FINNHUB_API_KEY is not set in .env")
        print("        Add: FINNHUB_API_KEY=<your_key>")
        return 1

    provider = FinnhubProvider()
    result   = provider.get_quote(symbol)

    if result.success:
        d = result.data
        print(f"[OK] Finnhub — {symbol}")
        print(f"     Current price (c) : {d.get('c')}")
        print(f"     Previous close (pc): {d.get('pc')}")
        print(f"     Change (d)         : {d.get('d')}  ({d.get('dp')}%)")
        print(f"     High / Low         : {d.get('h')} / {d.get('l')}")
        print()
        print("[OK] Key is valid and quote endpoint works.")
        print("[INFO] Historical OHLCV (/stock/candle) may require a premium plan.")
        print("       If candle returns 403, price_collector will fall back to YFINANCE automatically.")
        return 0
    else:
        print(f"[FAIL] Finnhub — {symbol}")
        print(f"       Error: {result.error}")
        print()
        print("[HINT] Verify FINNHUB_API_KEY in .env matches your Finnhub dashboard key.")
        return 1


def _test_twelvedata(symbol: str) -> int:
    from market_data.twelvedata_provider import TwelveDataProvider, validate_forex_symbol
    from config.settings import TWELVEDATA_API_KEY
    if not TWELVEDATA_API_KEY:
        print("[ERROR] TWELVEDATA_API_KEY is not set in .env")
        return 1
    if not validate_forex_symbol(symbol):
        print(f"[ERROR] Invalid FOREX symbol '{symbol}'. Expected: BASE/QUOTE (e.g. EUR/USD)")
        return 1
    provider = TwelveDataProvider()
    end   = date.today()
    start = end - timedelta(days=7)

    result = provider.get_ohlcv(symbol, start, end)
    if result.success and result.data:
        bars   = result.data
        latest = bars[-1]
        print(f"[OK] TwelveData — {symbol}")
        print(f"     Latest bar : {latest.date}")
        print(f"     Close price: {latest.close:,.6f}")
        print(f"     Bars fetched: {len(bars)}")
        print()
        print("[OK] Symbol is valid. Ready to use in add-provider-symbol.")
        return 0
    else:
        print(f"[FAIL] TwelveData — {symbol}")
        print(f"       Error: {result.error}")
        print()
        print("[HINT] Check your TWELVEDATA_API_KEY and the symbol format (e.g. EUR/USD)")
        return 1


def _test_coingecko(coin_id: str) -> int:
    from market_data.coingecko_provider import CoinGeckoProvider
    from config.settings import COINGECKO_API_KEY
    provider = CoinGeckoProvider(api_key=COINGECKO_API_KEY)
    end   = date.today()
    start = end - timedelta(days=3)

    result = provider.get_ohlcv(coin_id, start, end)
    if result.success and result.data:
        bars = result.data
        latest = bars[-1]
        print(f"[OK] CoinGecko — {coin_id}")
        print(f"     Latest bar : {latest.date}")
        print(f"     Close price: ${latest.close:,.2f}")
        print(f"     Bars fetched: {len(bars)}")
        print()
        print("[OK] Coin ID is valid. Ready to use in add-provider-symbol.")
        return 0
    else:
        print(f"[FAIL] CoinGecko — {coin_id}")
        print(f"       Error: {result.error}")
        print()
        print("[HINT] Find the correct CoinGecko ID at:")
        print("       https://api.coingecko.com/api/v3/coins/list")
        print("       Examples: bitcoin, ethereum, solana, cardano, polkadot")
        return 1


# ══════════════════════════════════════════════════════════════ Argument parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manage_watchlist.py",
        description="MarketAgent — Dynamic Watchlist Manager",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ── add ───────────────────────────────────────────────────────────────────
    p_add = sub.add_parser("add", help="Add a new asset to the watchlist")
    p_add.add_argument("--ticker",         required=True,  help="Internal display ticker (e.g. MSFT, BTC-USD, ADA)")
    p_add.add_argument("--name",           required=True,  help="Full asset name")
    p_add.add_argument("--asset-type",     required=True,  help="STOCK | ETF | CRYPTO",
                                           dest="asset_type")
    p_add.add_argument("--exchange",       default=None,   help="Exchange or data source (e.g. NASDAQ, COINGECKO)")
    p_add.add_argument("--sector",         default=None,   help="True market sector (e.g. Technology, Energy)")
    p_add.add_argument("--currency",       default="USD",  help="Trading currency (default: USD)")
    p_add.add_argument("--provider",       default=None,   help="Provider name for symbol mapping (YFINANCE, COINGECKO)")
    p_add.add_argument("--provider-symbol",default=None,   help="Provider-specific symbol (e.g. ASML.AS, bitcoin)",
                                           dest="provider_symbol")

    # ── add-provider-symbol ───────────────────────────────────────────────────
    p_aps = sub.add_parser(
        "add-provider-symbol",
        help="Add or update a provider symbol for an existing asset"
    )
    p_aps.add_argument("--ticker",   required=True, help="Internal ticker (must exist in Watchlist)")
    p_aps.add_argument("--provider", required=True, help="Provider name (YFINANCE, COINGECKO, ...)")
    p_aps.add_argument("--symbol",   required=True, help="Provider-specific symbol")

    # ── disable ───────────────────────────────────────────────────────────────
    p_dis = sub.add_parser("disable", help="Deactivate an asset (history preserved)")
    p_dis.add_argument("--ticker", required=True)

    # ── enable ────────────────────────────────────────────────────────────────
    p_en = sub.add_parser("enable", help="Re-activate a disabled asset")
    p_en.add_argument("--ticker", required=True)

    # ── list ──────────────────────────────────────────────────────────────────
    sub.add_parser("list", help="Display the current watchlist")

    # ── test-symbol ───────────────────────────────────────────────────────────
    p_test = sub.add_parser(
        "test-symbol",
        help="Verify a provider symbol can fetch market data (read-only)"
    )
    p_test.add_argument("--provider", required=True, help="YFINANCE | COINGECKO")
    p_test.add_argument("--symbol",   required=True, help="Provider-specific symbol to test")

    return parser


# ══════════════════════════════════════════════════════════════ Entry point

def main() -> int:
    parser = build_parser()
    args   = parser.parse_args()

    dispatch = {
        "add":                  cmd_add,
        "add-provider-symbol":  cmd_add_provider_symbol,
        "disable":              cmd_disable,
        "enable":               cmd_enable,
        "list":                 cmd_list,
        "test-symbol":          cmd_test_symbol,
    }

    fn = dispatch.get(args.command)
    if fn is None:
        print(f"Unknown command: {args.command}")
        return 1

    return fn(args)


if __name__ == "__main__":
    sys.exit(main())
