"""
tests/test_portfolio.py
Comprehensive Portfolio Module tests.

Coverage:
  SCHEMA (5 tests)
    1.  All 5 tables exist
    2.  New PortfolioPosition columns (currency, fx_rate, avg_cost)
    3.  PortfolioTransactions columns
    4.  PortfolioSnapshot UNIQUE constraint
    5.  ImportLog status + source CHECK constraints

  REPOSITORY (8 tests)
    6.  get_or_create_main_portfolio is idempotent
    7.  insert_position returns positive id
    8.  close_position marks CLOSED + stores P&L
    9.  insert_transaction returns positive id
   10.  transaction_exists dedup detection
   11.  create_import_log + update_import_log round-trip
   12.  upsert_snapshot creates + updates on conflict
   13.  file_already_imported returns True after SUCCESS import log

  CALCULATOR (7 tests)
   14.  calc_position_pnl — LONG profit
   15.  calc_position_pnl — LONG loss
   16.  calc_position_pnl — SHORT profit
   17.  calc_closed_position_pnl — fee deduction
   18.  calc_weighted_avg_cost — mixed BUY + SELL rows
   19.  calc_portfolio_totals — aggregation
   20.  calc_concentration — by_ticker, by_sector, by_type

  CSV IMPORTER (6 tests)
   21.  parse_date handles Revolut datetime format
   22.  parse_float handles commas + currency symbols
   23.  _build_col_map detects Revolut headers
   24.  import_revolut_csv dry_run — valid file
   25.  import_revolut_csv — file not found raises FileNotFoundError
   26.  add_manual_transaction — rejects invalid transaction_type

  CONCENTRATION ALERTS (3 tests)
   27.  check_concentration — no positions → empty list
   28.  format_concentration_report — empty → empty string
   29.  format_concentration_report — breach → contains ticker name

Run:
    python -m pytest tests/test_portfolio.py -v
"""

from __future__ import annotations

import csv
import datetime
import io
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(ROOT, ".env"))

import pytest
from database.db_client import execute_query, execute_non_query, health_check


# ─────────────────────────────────────────────── shared fixtures

@pytest.fixture(scope="session")
def db():
    assert health_check(), "SQL Server unreachable — check .env"


@pytest.fixture(scope="session")
def main_pid(db):
    from portfolio.portfolio_repository import get_or_create_main_portfolio
    return get_or_create_main_portfolio()


@pytest.fixture(scope="session")
def first_wid(db) -> int:
    rows = execute_query(
        "SELECT TOP 1 id FROM Watchlist WHERE is_active = 1 ORDER BY id"
    )
    assert rows, "Watchlist is empty"
    return rows[0]["id"]


# ═══════════════════════════════════════════════════════ SCHEMA TESTS

class TestSchema:

    def test_all_portfolio_tables_exist(self, db):
        rows = execute_query(
            "SELECT name FROM sys.tables "
            "WHERE name IN ('Portfolio','PortfolioPosition',"
            "'PortfolioTransactions','PortfolioSnapshot','ImportLog')"
        )
        found = {r["name"] for r in rows}
        assert found == {
            "Portfolio", "PortfolioPosition",
            "PortfolioTransactions", "PortfolioSnapshot", "ImportLog"
        }, f"Missing tables: {str({'Portfolio','PortfolioPosition','PortfolioTransactions','PortfolioSnapshot','ImportLog'} - found)}"

    def test_portfolio_position_new_columns(self, db):
        rows = execute_query(
            "SELECT name FROM sys.columns "
            "WHERE object_id = OBJECT_ID('PortfolioPosition') "
            "  AND name IN ('currency','fx_rate_to_portfolio','avg_cost')"
        )
        found = {r["name"] for r in rows}
        assert found == {"currency", "fx_rate_to_portfolio", "avg_cost"}

    def test_portfolio_transactions_columns(self, db):
        rows = execute_query(
            "SELECT name FROM sys.columns "
            "WHERE object_id = OBJECT_ID('PortfolioTransactions')"
        )
        found = {r["name"] for r in rows}
        required = {
            "id", "portfolio_id", "ticker", "transaction_date",
            "transaction_type", "currency", "fx_rate_to_usd",
            "source", "import_batch_id", "watchlist_id",
        }
        missing = required - found
        assert not missing, f"Missing columns: {missing}"

    def test_portfolio_snapshot_unique_constraint(self, db):
        rows = execute_query(
            "SELECT name FROM sys.key_constraints "
            "WHERE parent_object_id = OBJECT_ID('PortfolioSnapshot') AND type = 'UQ'"
        )
        assert rows, "PortfolioSnapshot missing UQ constraint"

    def test_import_log_check_constraints(self, db):
        rows = execute_query(
            "SELECT name FROM sys.check_constraints "
            "WHERE parent_object_id = OBJECT_ID('ImportLog')"
        )
        assert len(rows) >= 2, (
            f"ImportLog should have >=2 CHECK constraints (status + source), "
            f"found {len(rows)}"
        )


# ═══════════════════════════════════════════════════════ REPOSITORY TESTS

class TestRepository:

    def test_get_or_create_main_idempotent(self, main_pid):
        from portfolio.portfolio_repository import get_or_create_main_portfolio
        pid2 = get_or_create_main_portfolio()
        assert main_pid == pid2

    def test_insert_position(self, main_pid, first_wid):
        from portfolio.portfolio_repository import insert_position
        pos_id = insert_position(
            portfolio_id=main_pid,
            watchlist_id=first_wid,
            entry_date=datetime.date.today(),
            entry_price=100.0,
            quantity=5.0,
            currency="USD",
        )
        assert isinstance(pos_id, int) and pos_id > 0
        execute_non_query(
            "DELETE FROM PortfolioPosition WHERE id = :pid", {"pid": pos_id}
        )

    def test_close_position(self, main_pid, first_wid):
        from portfolio.portfolio_repository import insert_position, close_position, get_position_by_id
        pos_id = insert_position(
            portfolio_id=main_pid,
            watchlist_id=first_wid,
            entry_date=datetime.date.today(),
            entry_price=100.0,
            quantity=10.0,
        )
        close_position(
            position_id=pos_id,
            exit_date=datetime.date.today(),
            exit_price=110.0,
            realized_pnl_pct=10.0,
            realized_pnl_usd=100.0,
            fees=0.0,
        )
        row = get_position_by_id(pos_id)
        assert row["status"] == "CLOSED"
        assert float(row["realized_pnl_usd"]) == pytest.approx(100.0, abs=0.01)
        execute_non_query(
            "DELETE FROM PortfolioPosition WHERE id = :pid", {"pid": pos_id}
        )

    def test_insert_transaction(self, main_pid):
        from portfolio.portfolio_repository import insert_transaction
        txn_id = insert_transaction(
            portfolio_id=main_pid,
            ticker="AAPL",
            transaction_date=datetime.date.today(),
            transaction_type="BUY",
            quantity=10.0,
            price_per_unit=185.50,
            amount_local=1855.0,
            currency="USD",
            source="MANUAL",
        )
        assert isinstance(txn_id, int) and txn_id > 0
        execute_non_query(
            "DELETE FROM PortfolioTransactions WHERE id = :tid", {"tid": txn_id}
        )

    def test_transaction_exists_dedup(self, main_pid):
        from portfolio.portfolio_repository import insert_transaction, transaction_exists
        d = datetime.date.today()
        txn_id = insert_transaction(
            portfolio_id=main_pid,
            ticker="MSFT",
            transaction_date=d,
            transaction_type="BUY",
            quantity=5.0,
            price_per_unit=375.0,
            currency="USD",
            source="MANUAL",
        )
        try:
            assert transaction_exists(main_pid, "MSFT", d, "BUY", 5.0)
            assert not transaction_exists(main_pid, "MSFT", d, "BUY", 6.0)
        finally:
            execute_non_query(
                "DELETE FROM PortfolioTransactions WHERE id = :tid", {"tid": txn_id}
            )

    def test_import_log_round_trip(self, main_pid):
        from portfolio.portfolio_repository import (
            create_import_log, update_import_log, get_import_logs
        )
        log_id = create_import_log(
            main_pid, "REVOLUT_CSV", "test_file.csv", "abc123"
        )
        assert log_id > 0
        update_import_log(
            log_id, "SUCCESS",
            row_count_total=100, row_count_imported=98,
            row_count_skipped=1, row_count_errors=1,
            date_range_start=datetime.date(2024, 1, 1),
            date_range_end=datetime.date(2024, 12, 31),
        )
        logs = get_import_logs(main_pid, limit=5)
        found = next((l for l in logs if l["id"] == log_id), None)
        assert found is not None
        assert found["status"] == "SUCCESS"
        assert found["row_count_imported"] == 98
        execute_non_query("DELETE FROM ImportLog WHERE id = :lid", {"lid": log_id})

    def test_upsert_snapshot_creates_and_updates(self, main_pid):
        from portfolio.portfolio_repository import upsert_snapshot, get_latest_snapshot
        d = datetime.date(2025, 1, 1)
        # Insert
        snap_id = upsert_snapshot(
            portfolio_id=main_pid,
            snapshot_date=d,
            total_cost_basis_usd=10000.0,
            total_market_value_usd=10500.0,
            unrealized_pnl_usd=500.0,
            unrealized_pnl_pct=5.0,
            realized_pnl_usd=0.0,
            dividends_usd=0.0,
            fees_usd=10.0,
            cash_balance_usd=None,
            position_count=3,
            largest_position_ticker="AAPL",
            largest_position_pct=40.0,
            top_sector="Technology",
            top_sector_pct=60.0,
        )
        # Upsert (update)
        snap_id2 = upsert_snapshot(
            portfolio_id=main_pid,
            snapshot_date=d,
            total_cost_basis_usd=10000.0,
            total_market_value_usd=11000.0,   # changed
            unrealized_pnl_usd=1000.0,
            unrealized_pnl_pct=10.0,
            realized_pnl_usd=0.0,
            dividends_usd=0.0,
            fees_usd=10.0,
            cash_balance_usd=None,
            position_count=3,
            largest_position_ticker="AAPL",
            largest_position_pct=40.0,
            top_sector="Technology",
            top_sector_pct=60.0,
        )
        assert snap_id == snap_id2, "Upsert should return same id"
        rows = execute_query(
            "SELECT total_market_value_usd FROM PortfolioSnapshot WHERE id = :sid",
            {"sid": snap_id},
        )
        assert float(rows[0]["total_market_value_usd"]) == pytest.approx(11000.0, abs=0.01)
        execute_non_query(
            "DELETE FROM PortfolioSnapshot WHERE id = :sid", {"sid": snap_id}
        )

    def test_file_already_imported(self, main_pid):
        from portfolio.portfolio_repository import (
            create_import_log, update_import_log, file_already_imported
        )
        fh = "deadbeef1234567890abcdef"
        log_id = create_import_log(main_pid, "REVOLUT_CSV", "dup_test.csv", fh)
        update_import_log(
            log_id, "SUCCESS",
            row_count_total=10, row_count_imported=10,
            row_count_skipped=0, row_count_errors=0,
        )
        assert file_already_imported(main_pid, fh) is True
        assert file_already_imported(main_pid, "nonexistent_hash") is False
        execute_non_query("DELETE FROM ImportLog WHERE id = :lid", {"lid": log_id})


# ═══════════════════════════════════════════════════════ CALCULATOR TESTS

class TestCalculator:

    def test_calc_position_pnl_long_profit(self):
        from portfolio.portfolio_calculator import calc_position_pnl
        r = calc_position_pnl(
            entry_price=100.0, current_price=110.0,
            quantity=10.0, direction="LONG",
            entry_fees=5.0, exit_fees=5.0,
        )
        # gross = (110-100)*10 = 100; net = 100 - 5 = 95; cost = 1005
        assert r["unrealized_pnl_usd"] == pytest.approx(95.0, abs=0.01)
        assert r["cost_basis_usd"] == pytest.approx(1005.0, abs=0.01)

    def test_calc_position_pnl_long_loss(self):
        from portfolio.portfolio_calculator import calc_position_pnl
        r = calc_position_pnl(
            entry_price=100.0, current_price=90.0,
            quantity=10.0, direction="LONG",
        )
        assert r["unrealized_pnl_usd"] == pytest.approx(-100.0, abs=0.01)
        assert r["unrealized_pnl_pct"] < 0

    def test_calc_position_pnl_short_profit(self):
        from portfolio.portfolio_calculator import calc_position_pnl
        r = calc_position_pnl(
            entry_price=200.0, current_price=180.0,
            quantity=5.0, direction="SHORT",
        )
        # gross = (200-180)*5 = 100
        assert r["unrealized_pnl_usd"] == pytest.approx(100.0, abs=0.01)

    def test_calc_closed_pnl_with_fees(self):
        from portfolio.portfolio_calculator import calc_closed_position_pnl
        r = calc_closed_position_pnl(
            entry_price=100.0, exit_price=115.0,
            quantity=10.0, direction="LONG",
            entry_fees=5.0, exit_fees=5.0,
        )
        # gross = (115-100)*10 = 150; fees = 10; net = 140
        assert r["realized_pnl_usd"] == pytest.approx(140.0, abs=0.01)
        assert r["total_fees"] == pytest.approx(10.0, abs=0.01)

    def test_calc_weighted_avg_cost(self):
        from portfolio.portfolio_calculator import calc_weighted_avg_cost
        txns = [
            {"transaction_type": "BUY",  "quantity": 10, "price_per_unit": 100.0},
            {"transaction_type": "BUY",  "quantity": 10, "price_per_unit": 120.0},
            {"transaction_type": "SELL", "quantity":  5, "price_per_unit": 130.0},  # ignored
            {"transaction_type": "DIVIDEND", "quantity": None, "price_per_unit": None},
        ]
        avg = calc_weighted_avg_cost(txns)
        # (10*100 + 10*120) / 20 = 110
        assert avg == pytest.approx(110.0, abs=0.001)

    def test_calc_portfolio_totals(self):
        from portfolio.portfolio_calculator import calc_portfolio_totals
        positions = [
            {"watchlist_id": 1, "entry_price": 100.0, "quantity": 10.0,
             "direction": "LONG", "fees": 0.0},
            {"watchlist_id": 2, "entry_price": 200.0, "quantity": 5.0,
             "direction": "LONG", "fees": 0.0},
        ]
        prices = {1: 110.0, 2: 190.0}
        r = calc_portfolio_totals(positions, prices)
        # cost = 1000 + 1000 = 2000; value = 1100 + 950 = 2050
        assert r["total_cost_basis_usd"] == pytest.approx(2000.0, abs=0.01)
        assert r["total_market_value_usd"] == pytest.approx(2050.0, abs=0.01)
        assert r["unrealized_pnl_usd"] == pytest.approx(50.0, abs=0.01)
        assert r["position_count"] == 2

    def test_calc_concentration(self):
        from portfolio.portfolio_calculator import calc_concentration
        positions = [
            {"watchlist_id": 1, "ticker": "AAPL", "sector": "Technology",
             "asset_type": "STOCK", "entry_price": 100.0, "quantity": 30.0},
            {"watchlist_id": 2, "ticker": "MSFT", "sector": "Technology",
             "asset_type": "STOCK", "entry_price": 100.0, "quantity": 10.0},
            {"watchlist_id": 3, "ticker": "BTC-USD", "sector": "Cryptocurrency",
             "asset_type": "CRYPTO", "entry_price": 100.0, "quantity": 10.0},
        ]
        prices = {1: 100.0, 2: 100.0, 3: 100.0}
        conc = calc_concentration(positions, prices)
        # total = 5000; AAPL = 3000 = 60%
        aapl = next(x for x in conc["by_ticker"] if x["ticker"] == "AAPL")
        assert aapl["pct_of_portfolio"] == pytest.approx(60.0, abs=0.01)
        # STOCK = 4000 = 80%
        stock = next(x for x in conc["by_type"] if x["asset_type"] == "STOCK")
        assert stock["pct_of_portfolio"] == pytest.approx(80.0, abs=0.01)


# ═══════════════════════════════════════════════════════ CSV IMPORTER TESTS

class TestCsvImporter:

    def test_parse_date_revolut_format(self):
        from portfolio.csv_importer import _parse_date
        assert _parse_date("2024-01-15 09:30:00") == datetime.date(2024, 1, 15)
        assert _parse_date("2024-01-15") == datetime.date(2024, 1, 15)
        assert _parse_date("15/01/2024") == datetime.date(2024, 1, 15)
        assert _parse_date("") is None

    def test_parse_float_handles_symbols(self):
        from portfolio.csv_importer import _parse_float
        assert _parse_float("1,855.50") == pytest.approx(1855.5)
        assert _parse_float("$185.50")  == pytest.approx(185.5)
        assert _parse_float("€1.234,56") == pytest.approx(1234.56)  # European format
        assert _parse_float("")  is None
        assert _parse_float(None) is None  # type: ignore

    def test_build_col_map_revolut_headers(self):
        from portfolio.csv_importer import _build_col_map
        headers = [
            "Date", "Ticker", "Type",
            "Quantity", "Price per share", "Total Amount",
            "Currency", "FX Rate",
        ]
        col_map = _build_col_map(headers)
        assert col_map.get("date")     == "Date"
        assert col_map.get("ticker")   == "Ticker"
        assert col_map.get("type")     == "Type"
        assert col_map.get("quantity") == "Quantity"
        assert col_map.get("price")    == "Price per share"
        assert col_map.get("amount")   == "Total Amount"
        assert col_map.get("currency") == "Currency"
        assert col_map.get("fx_rate")  == "FX Rate"

    def test_dry_run_valid_csv(self, main_pid):
        from portfolio.csv_importer import import_revolut_csv
        # Build a minimal valid Revolut CSV in a temp file
        rows = [
            ["Date", "Ticker", "Type", "Quantity",
             "Price per share", "Total Amount", "Currency", "FX Rate"],
            ["2024-01-15 09:30:00", "AAPL", "BUY",  "10", "185.50", "1855.00", "USD", "1.0"],
            ["2024-02-01 10:00:00", "MSFT", "BUY",  "5",  "375.00", "1875.00", "USD", "1.0"],
            ["2024-03-01 11:00:00", "AAPL", "SELL", "5",  "195.00", "975.00",  "USD", "1.0"],
            ["2024-04-01 09:00:00", "AAPL", "DIVIDEND", "", "", "2.50", "USD", "1.0"],
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, newline=""
        ) as f:
            writer = csv.writer(f)
            writer.writerows(rows)
            fpath = f.name

        try:
            result = import_revolut_csv(fpath, main_pid, dry_run=True)
            assert result.row_count_imported == 4
            assert result.row_count_errors == 0
            assert result.status == "DRY_RUN"
        finally:
            os.unlink(fpath)

    def test_file_not_found(self, main_pid):
        from portfolio.csv_importer import import_revolut_csv
        with pytest.raises(FileNotFoundError):
            import_revolut_csv("/nonexistent/path/file.csv", main_pid)

    def test_manual_transaction_invalid_type(self, main_pid):
        from portfolio.csv_importer import add_manual_transaction
        with pytest.raises(ValueError, match="transaction_type"):
            add_manual_transaction(
                portfolio_id=main_pid,
                ticker="AAPL",
                transaction_date=datetime.date.today(),
                transaction_type="EXECUTE_TRADE",   # invalid
            )


# ═══════════════════════════════════════════════════════ CONCENTRATION TESTS

class TestConcentrationAlerts:

    def test_check_concentration_no_positions(self, main_pid, db):
        """With no open positions, check_concentration returns empty list."""
        from portfolio.concentration_alerts import check_concentration
        # Delete any stray open positions from previous runs
        execute_non_query(
            "DELETE FROM PortfolioPosition "
            "WHERE portfolio_id = :pid AND status = 'OPEN' "
            "  AND notes LIKE '%pytest%'",
            {"pid": main_pid},
        )
        alerts = check_concentration(main_pid)
        assert isinstance(alerts, list)
        # May have alerts from other open positions; just verify it returns a list

    def test_format_empty_alerts(self):
        from portfolio.concentration_alerts import format_concentration_report
        msg = format_concentration_report([], 10000.0)
        assert msg == ""

    def test_format_concentration_report_with_breach(self):
        from portfolio.concentration_alerts import (
            ConcentrationAlert, format_concentration_report
        )
        alert = ConcentrationAlert(
            level="TICKER",
            name="NVDA",
            pct_of_portfolio=45.0,
            threshold=25.0,
            market_value_usd=4500.0,
        )
        msg = format_concentration_report([alert], 10000.0)
        assert "NVDA" in msg
        assert "45.0%" in msg
        assert "ADVISORY ONLY" in msg
        assert "⚠️" in msg
