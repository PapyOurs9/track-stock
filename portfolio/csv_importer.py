"""
portfolio/csv_importer.py
Revolut trading CSV importer.

Revolut export format (as of 2023-2024):
    Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate,Total Worth

Type values: BUY, SELL, DIVIDEND, STOCK SPLIT, CUSTODY FEE

Usage
-----
    from portfolio.csv_importer import import_revolut_csv

    result = import_revolut_csv(
        filepath="C:/Downloads/trading-pnl-statement_2024.csv",
        portfolio_id=1,
    )
    # result: ImportResult dataclass with counts + import_batch_id

Rules
-----
- No broker API, no Revolut API — file-based only
- Duplicate transactions are skipped (same date + ticker + type + quantity)
- Unknown tickers are imported with watchlist_id=NULL (warning logged)
- Files already imported (same SHA-256) are rejected unless force=True
- All DB writes go through portfolio_repository — no raw SQL here
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import os
from dataclasses import dataclass, field

from loguru import logger

from portfolio.portfolio_repository import (
    create_import_log,
    update_import_log,
    file_already_imported,
    bulk_insert_transactions,
    transaction_exists,
)
from database.db_client import execute_query


# ── Revolut column aliases ────────────────────────────────────────────────────
# Revolut occasionally changes capitalisation — handle all known variants.

_COL_DATE     = {"date", "Date", "DATE", "Transaction Date"}
_COL_TICKER   = {"ticker", "Ticker", "TICKER", "Symbol", "symbol"}
_COL_TYPE     = {"type", "Type", "TYPE", "Transaction Type"}
_COL_QUANTITY = {"quantity", "Quantity", "QUANTITY", "Qty"}
_COL_PRICE    = {"price per share", "Price per share", "Price Per Share",
                 "Price", "price", "Unit Price"}
_COL_AMOUNT   = {"total amount", "Total amount", "Total Amount",
                 "Total", "Amount", "amount"}
_COL_CURRENCY = {"currency", "Currency", "CURRENCY", "Ccy"}
_COL_FX_RATE  = {"fx rate", "FX Rate", "FX rate", "Exchange Rate",
                 "FxRate", "fx_rate"}

# Revolut "Type" → our transaction_type
_TYPE_MAP: dict[str, str] = {
    "buy":           "BUY",
    "sell":          "SELL",
    "dividend":      "DIVIDEND",
    "stock split":   "SPLIT",
    "stock-split":   "SPLIT",
    "custody fee":   "CUSTODY_FEE",
    "custodyfee":    "CUSTODY_FEE",
    "custody_fee":   "CUSTODY_FEE",
    "fee":           "FEE",
    "transfer in":   "TRANSFER_IN",
    "transfer out":  "TRANSFER_OUT",
    "transfer_in":   "TRANSFER_IN",
    "transfer_out":  "TRANSFER_OUT",
}

# Date formats Revolut uses
_DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%m/%d/%Y",
]


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class ImportResult:
    import_batch_id: int
    filename: str
    status: str                    # SUCCESS | PARTIAL | FAILED
    row_count_total: int = 0
    row_count_imported: int = 0
    row_count_skipped: int = 0
    row_count_errors: int = 0
    date_range_start: datetime.date | None = None
    date_range_end:   datetime.date | None = None
    errors: list[str] = field(default_factory=list)
    unknown_tickers: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"Import batch #{self.import_batch_id} — {self.filename}",
            f"  Status    : {self.status}",
            f"  Total rows: {self.row_count_total}",
            f"  Imported  : {self.row_count_imported}",
            f"  Skipped   : {self.row_count_skipped}  (duplicates)",
            f"  Errors    : {self.row_count_errors}",
        ]
        if self.date_range_start:
            lines.append(
                f"  Date range: {self.date_range_start} → {self.date_range_end}"
            )
        if self.unknown_tickers:
            lines.append(
                f"  Unknown tickers (watchlist_id=NULL): "
                + ", ".join(sorted(set(self.unknown_tickers)))
            )
        return "\n".join(lines)


# ── Public entry point ────────────────────────────────────────────────────────

def import_revolut_csv(
    filepath: str,
    portfolio_id: int,
    force: bool = False,
    dry_run: bool = False,
) -> ImportResult:
    """
    Parse and import a Revolut trading CSV into PortfolioTransactions.

    Parameters
    ----------
    filepath     : str   Absolute path to the CSV file
    portfolio_id : int   Target portfolio
    force        : bool  Re-import even if file hash already imported
    dry_run      : bool  Parse and validate without writing to DB

    Returns
    -------
    ImportResult — counts, errors, date range, unknown tickers
    """
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"CSV file not found: {filepath}")

    filename = os.path.basename(filepath)
    raw_bytes = open(filepath, "rb").read()
    file_hash = hashlib.sha256(raw_bytes).hexdigest()

    # Duplicate file guard
    if not force and not dry_run and file_already_imported(portfolio_id, file_hash):
        logger.warning(
            f"CSV already imported (hash={file_hash[:12]}...). "
            "Use force=True to re-import."
        )
        batch_id = create_import_log(portfolio_id, "REVOLUT_CSV", filename, file_hash)
        update_import_log(
            batch_id, "FAILED",
            row_count_total=0, row_count_imported=0,
            row_count_skipped=0, row_count_errors=0,
            errors_detail=json.dumps(["File already imported — skipped."]),
        )
        return ImportResult(
            import_batch_id=batch_id,
            filename=filename,
            status="SKIPPED_DUPLICATE",
            errors=["File already imported — use force=True to re-import."],
        )

    # Create import log entry
    if not dry_run:
        batch_id = create_import_log(portfolio_id, "REVOLUT_CSV", filename, file_hash)
    else:
        batch_id = -1  # sentinel for dry_run

    # Parse
    try:
        rows, errors, unknown_tickers = _parse_csv(
            raw_bytes, portfolio_id, batch_id
        )
    except Exception as exc:
        logger.error(f"CSV parse failed: {exc}")
        if not dry_run:
            update_import_log(
                batch_id, "FAILED",
                row_count_total=0, row_count_imported=0,
                row_count_skipped=0, row_count_errors=1,
                errors_detail=json.dumps([str(exc)]),
            )
        return ImportResult(
            import_batch_id=batch_id,
            filename=filename,
            status="FAILED",
            errors=[str(exc)],
        )

    if dry_run:
        logger.info(
            f"[DRY RUN] {filename}: {len(rows)} rows would be imported, "
            f"{len(errors)} errors."
        )
        return ImportResult(
            import_batch_id=batch_id,
            filename=filename,
            status="DRY_RUN",
            row_count_total=len(rows) + len(errors),
            row_count_imported=len(rows),
            row_count_errors=len(errors),
            errors=errors,
            unknown_tickers=list(unknown_tickers),
        )

    # Dedup check + write
    to_insert: list[dict] = []
    skipped = 0
    for row in rows:
        if transaction_exists(
            portfolio_id,
            row["ticker"],
            row["transaction_date"],
            row["transaction_type"],
            row.get("quantity"),
        ):
            skipped += 1
        else:
            to_insert.append(row)

    imported = 0
    if to_insert:
        imported = bulk_insert_transactions(to_insert)

    # Determine date range
    all_dates = [r["transaction_date"] for r in rows if r.get("transaction_date")]
    dstart = min(all_dates) if all_dates else None
    dend   = max(all_dates) if all_dates else None

    total   = len(rows) + len(errors)
    status  = (
        "SUCCESS" if not errors else
        "PARTIAL" if imported > 0 else
        "FAILED"
    )

    update_import_log(
        batch_id, status,
        row_count_total=total,
        row_count_imported=imported,
        row_count_skipped=skipped,
        row_count_errors=len(errors),
        date_range_start=dstart,
        date_range_end=dend,
        errors_detail=json.dumps(errors[:50]) if errors else None,
    )

    result = ImportResult(
        import_batch_id=batch_id,
        filename=filename,
        status=status,
        row_count_total=total,
        row_count_imported=imported,
        row_count_skipped=skipped,
        row_count_errors=len(errors),
        date_range_start=dstart,
        date_range_end=dend,
        errors=errors[:50],
        unknown_tickers=sorted(set(unknown_tickers)),
    )
    logger.info(result.summary())
    return result


# ── CSV parser ────────────────────────────────────────────────────────────────

def _parse_csv(
    raw_bytes: bytes,
    portfolio_id: int,
    batch_id: int,
) -> tuple[list[dict], list[str], set[str]]:
    """
    Parse raw CSV bytes into a list of transaction dicts.

    Returns (rows, error_messages, unknown_ticker_set)
    """
    # Detect encoding + delimiter
    text = _decode(raw_bytes)
    dialect = _sniff_dialect(text)

    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("CSV has no header row or is empty.")

    # Map CSV headers to our canonical names
    col_map = _build_col_map(reader.fieldnames)
    _validate_required_cols(col_map)

    # Load ticker → watchlist_id mapping once
    ticker_map = _load_ticker_map()

    rows: list[dict] = []
    errors: list[str] = []
    unknown_tickers: set[str] = set()

    for line_num, csv_row in enumerate(reader, start=2):
        raw_line = str(csv_row)
        try:
            row = _parse_row(
                csv_row, col_map, portfolio_id, batch_id,
                ticker_map, unknown_tickers, raw_line,
            )
            if row is not None:
                rows.append(row)
        except Exception as exc:
            msg = f"Row {line_num}: {exc}"
            errors.append(msg)
            logger.warning(f"CSV import error — {msg}")

    return rows, errors, unknown_tickers


def _parse_row(
    csv_row: dict,
    col_map: dict[str, str],
    portfolio_id: int,
    batch_id: int,
    ticker_map: dict[str, int],
    unknown_tickers: set[str],
    raw_line: str,
) -> dict | None:
    """Convert one CSV dict to a PortfolioTransactions insert dict."""

    # Date
    raw_date = _get(csv_row, col_map, "date", "")
    tx_date  = _parse_date(raw_date.strip())
    if tx_date is None:
        raise ValueError(f"Cannot parse date: '{raw_date}'")

    # Ticker
    ticker = _get(csv_row, col_map, "ticker", "").strip().upper()
    if not ticker:
        raise ValueError("Ticker is blank")

    # Type
    raw_type = _get(csv_row, col_map, "type", "").strip().lower()
    tx_type  = _TYPE_MAP.get(raw_type)
    if tx_type is None:
        raise ValueError(f"Unknown transaction type: '{raw_type}'")

    # Quantity (may be blank for DIVIDEND / FEE)
    qty = _parse_float(_get(csv_row, col_map, "quantity", ""))

    # Price per unit
    ppu = _parse_float(_get(csv_row, col_map, "price", ""))

    # Amount
    amount = _parse_float(_get(csv_row, col_map, "amount", ""))

    # Currency
    currency = _get(csv_row, col_map, "currency", "USD").strip().upper() or "USD"

    # FX rate
    fx = _parse_float(_get(csv_row, col_map, "fx_rate", "")) or 1.0

    # Watchlist lookup
    watchlist_id = ticker_map.get(ticker)
    if watchlist_id is None:
        unknown_tickers.add(ticker)

    # Amount USD
    amount_usd = round(float(amount) * fx, 4) if amount is not None else None

    return {
        "portfolio_id":      portfolio_id,
        "position_id":       None,
        "import_batch_id":   batch_id if batch_id > 0 else None,
        "watchlist_id":      watchlist_id,
        "ticker":            ticker,
        "asset_type":        None,            # enriched later if needed
        "transaction_date":  tx_date,
        "transaction_type":  tx_type,
        "quantity":          qty,
        "price_per_unit":    ppu,
        "amount_local":      amount,
        "currency":          currency,
        "fx_rate_to_usd":    fx,
        "amount_usd":        amount_usd,
        "commission":        0.0,
        "source":            "REVOLUT_CSV",
        "raw_row":           raw_line[:2000],
        "notes":             None,
    }


# ── Utility helpers ───────────────────────────────────────────────────────────

def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, ValueError):
            continue
    return raw.decode("latin-1", errors="replace")


def _sniff_dialect(text: str) -> csv.Dialect:
    try:
        return csv.Sniffer().sniff(text[:2048], delimiters=",;\t|")
    except csv.Error:
        return csv.excel   # fallback: comma + double-quote


def _build_col_map(fieldnames: list[str]) -> dict[str, str]:
    """
    Returns {canonical_name: actual_csv_header}.
    canonical_name: 'date' | 'ticker' | 'type' | 'quantity' |
                    'price' | 'amount' | 'currency' | 'fx_rate'
    """
    mapping: dict[str, str] = {}
    sets = [
        ("date",     _COL_DATE),
        ("ticker",   _COL_TICKER),
        ("type",     _COL_TYPE),
        ("quantity", _COL_QUANTITY),
        ("price",    _COL_PRICE),
        ("amount",   _COL_AMOUNT),
        ("currency", _COL_CURRENCY),
        ("fx_rate",  _COL_FX_RATE),
    ]
    for canon, aliases in sets:
        for fn in fieldnames:
            if fn in aliases or fn.strip().lower() in {a.lower() for a in aliases}:
                mapping[canon] = fn
                break
    return mapping


def _validate_required_cols(col_map: dict[str, str]) -> None:
    required = {"date", "ticker", "type"}
    missing  = required - col_map.keys()
    if missing:
        raise ValueError(
            f"CSV is missing required columns: {missing}. "
            f"Found headers: {list(col_map.values())}"
        )


def _get(row: dict, col_map: dict, canon: str, default: str = "") -> str:
    header = col_map.get(canon)
    if header is None:
        return default
    return row.get(header, default) or default


def _parse_date(s: str) -> datetime.date | None:
    s = s.strip()
    if not s:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_float(s: str) -> float | None:
    if not s or not s.strip():
        return None
    # Strip currency symbols and whitespace
    cleaned = s.strip()
    for ch in ("$", "€", "£", " "):
        cleaned = cleaned.replace(ch, "")
    if not cleaned:
        return None
    # Detect number format by position of last comma vs last dot.
    # European "1.234,56" → comma is rightmost separator → 1234.56
    # US      "1,234.56" → dot   is rightmost separator → 1234.56
    dot_pos   = cleaned.rfind(".")
    comma_pos = cleaned.rfind(",")
    if comma_pos > dot_pos:
        # European: dots are thousands separators, comma is decimal
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        # US / no separator: commas are thousands separators
        cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _load_ticker_map() -> dict[str, int]:
    """Load all Watchlist tickers into a {TICKER: watchlist_id} dict."""
    rows = execute_query("SELECT id, ticker FROM Watchlist")
    return {r["ticker"].upper(): r["id"] for r in rows}


# ── Manual transaction entry (non-CSV) ───────────────────────────────────────

def add_manual_transaction(
    portfolio_id: int,
    ticker: str,
    transaction_date: datetime.date,
    transaction_type: str,
    quantity: float | None = None,
    price_per_unit: float | None = None,
    amount_local: float | None = None,
    currency: str = "USD",
    fx_rate_to_usd: float = 1.0,
    commission: float = 0.0,
    notes: str | None = None,
) -> int:
    """
    Add a single transaction manually (not via CSV).
    Returns transaction id.
    """
    from portfolio.portfolio_repository import insert_transaction

    tx_type_upper = transaction_type.strip().upper()
    valid_types = {
        "BUY", "SELL", "DIVIDEND", "SPLIT",
        "FEE", "CUSTODY_FEE", "TRANSFER_IN", "TRANSFER_OUT"
    }
    if tx_type_upper not in valid_types:
        raise ValueError(
            f"Invalid transaction_type '{transaction_type}'. "
            f"Must be one of: {sorted(valid_types)}"
        )

    ticker_map = _load_ticker_map()
    watchlist_id = ticker_map.get(ticker.upper())

    return insert_transaction(
        portfolio_id=portfolio_id,
        ticker=ticker.upper(),
        transaction_date=transaction_date,
        transaction_type=tx_type_upper,
        currency=currency.upper(),
        quantity=quantity,
        price_per_unit=price_per_unit,
        amount_local=amount_local,
        fx_rate_to_usd=fx_rate_to_usd,
        commission=commission,
        watchlist_id=watchlist_id,
        source="MANUAL",
        notes=notes,
    )
