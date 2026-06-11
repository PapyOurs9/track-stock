"""
database/migrations/seed_provider_symbols.py
Idempotent seed: upserts provider symbol mappings for all 15 current assets.

Usage:
    python database/migrations/seed_provider_symbols.py
    python database/migrations/seed_provider_symbols.py --dry-run

Rules:
- Upsert semantics — safe to run multiple times.
- Only inserts/updates rows where the Watchlist ticker exists.
- Skips silently if a ticker is not found (additive-only).
"""

from __future__ import annotations
import sys
import os
import argparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from logging_setup.logger import setup_logger
setup_logger()

from loguru import logger


# ── Provider symbol manifest ──────────────────────────────────────────────────
# Format: (ticker, provider_name, provider_symbol)
SEED_DATA: list[tuple[str, str, str]] = [
    # CRYPTO — CoinGecko IDs
    ("BTC-USD",  "COINGECKO", "bitcoin"),
    ("ETH-USD",  "COINGECKO", "ethereum"),
    ("SOL-USD",  "COINGECKO", "solana"),

    # STOCKS — yfinance tickers (US tickers are identical to internal ticker)
    ("NVDA",     "YFINANCE",  "NVDA"),
    ("AAPL",     "YFINANCE",  "AAPL"),
    ("MSFT",     "YFINANCE",  "MSFT"),
    ("AMZN",     "YFINANCE",  "AMZN"),
    ("GOOGL",    "YFINANCE",  "GOOGL"),
    ("META",     "YFINANCE",  "META"),
    ("JPM",      "YFINANCE",  "JPM"),
    ("XOM",      "YFINANCE",  "XOM"),

    # ETFs — yfinance tickers
    ("SPY",      "YFINANCE",  "SPY"),
    ("QQQ",      "YFINANCE",  "QQQ"),
    ("GLD",      "YFINANCE",  "GLD"),
    ("TLT",      "YFINANCE",  "TLT"),
]


def seed(dry_run: bool = False) -> dict:
    """
    Upsert provider symbols for all entries in SEED_DATA.
    Returns {'inserted': n, 'updated': n, 'skipped': n, 'not_found': n}.
    """
    from database.repositories import get_asset_by_ticker, upsert_provider_symbol
    from database.models import ProviderSymbol

    inserted = updated = skipped = not_found = 0

    for ticker, provider_name, provider_symbol in SEED_DATA:
        asset = get_asset_by_ticker(ticker)
        if not asset:
            logger.warning(f"Seed: ticker '{ticker}' not found in Watchlist — skipped.")
            not_found += 1
            continue

        # Check current state
        from database.db_client import execute_query
        existing = execute_query(
            "SELECT id, provider_symbol FROM AssetProviderSymbol "
            "WHERE watchlist_id = :wid AND provider_name = :prov",
            {"wid": asset["id"], "prov": provider_name},
        )

        if existing and existing[0]["provider_symbol"] == provider_symbol:
            logger.debug(f"Seed: {ticker} [{provider_name}] already correct — skipped.")
            skipped += 1
            continue

        action = "UPDATE" if existing else "INSERT"
        if dry_run:
            print(f"  [DRY-RUN] {action} {ticker} → {provider_name}: {provider_symbol}")
            if existing:
                updated += 1
            else:
                inserted += 1
            continue

        ps = ProviderSymbol(
            watchlist_id=asset["id"],
            provider_name=provider_name,
            provider_symbol=provider_symbol,
            is_primary=True,
        )
        upsert_provider_symbol(ps)

        if existing:
            updated += 1
            logger.info(f"Seed: UPDATED  {ticker} [{provider_name}] → {provider_symbol}")
        else:
            inserted += 1
            logger.info(f"Seed: INSERTED {ticker} [{provider_name}] → {provider_symbol}")

    return {"inserted": inserted, "updated": updated,
            "skipped": skipped, "not_found": not_found}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed AssetProviderSymbol for the 15 current assets."
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would be done without writing to the DB."
    )
    args = parser.parse_args()

    print(f"\nSeeding provider symbols {'(DRY RUN)' if args.dry_run else ''}...")
    result = seed(dry_run=args.dry_run)

    print(
        f"\n  Inserted  : {result['inserted']}\n"
        f"  Updated   : {result['updated']}\n"
        f"  Skipped   : {result['skipped']}\n"
        f"  Not found : {result['not_found']}\n"
    )

    if result["not_found"] > 0:
        print(
            f"⚠  {result['not_found']} ticker(s) not found in Watchlist. "
            f"Add them first with: python manage_watchlist.py add ..."
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
