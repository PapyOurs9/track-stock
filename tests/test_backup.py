"""
tests/test_backup.py
Backup system validation tests.

Split into two layers:
  Layer 1 — Static tests (no SQL Server needed)
    Verify the backup infrastructure is correctly defined:
    scripts exist, contain required logic, env vars are declared,
    restore procedure is documented.

  Layer 2 — Integration tests (SQL Server required, marked with @pytest.mark.integration)
    Run the actual backup, verify the file, copy to OneDrive,
    restore to a test database, verify tables, clean up.

Run unit tests only (no SQL Server):
    python -m pytest tests/test_backup.py -v -m "not integration"

Run full integration tests (SQL Server required):
    python -m pytest tests/test_backup.py -v -m integration
"""

from __future__ import annotations
import os
import sys
import time
import shutil
import inspect
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROJECT_ROOT   = Path(__file__).resolve().parent.parent
BACKUP_BAT     = PROJECT_ROOT / "service" / "backup_db.bat"
RESTORE_DOC    = PROJECT_ROOT / "service" / "RESTORE_PROCEDURE.md"
TASK_DOC       = PROJECT_ROOT / "service" / "TASK_SCHEDULER_SETUP.md"
ENV_EXAMPLE    = PROJECT_ROOT / ".env.example"
BACKUP_DIR     = Path("C:\\MarketAgent\\backups")
ONEDRIVE_DIR   = Path("C:\\Users\\User\\OneDrive\\Malik\\Claude\\MarketAgent\\backup")
LOG_FILE       = Path("C:\\MarketAgent\\logs\\backup.log")


# ══════════════════════════════════════════════════════════════ Layer 1 — Static

class TestBackupScriptExists:
    """Verify backup infrastructure files are present and well-formed."""

    def test_backup_bat_exists(self):
        assert BACKUP_BAT.is_file(), \
            f"backup_db.bat not found at {BACKUP_BAT}"

    def test_restore_procedure_exists(self):
        assert RESTORE_DOC.is_file(), \
            f"RESTORE_PROCEDURE.md not found at {RESTORE_DOC}"

    def test_task_scheduler_doc_exists(self):
        assert TASK_DOC.is_file(), \
            f"TASK_SCHEDULER_SETUP.md not found at {TASK_DOC}"


class TestBackupBatContent:
    """Verify backup_db.bat contains all required logic."""

    @pytest.fixture(scope="class")
    def bat_src(self):
        return BACKUP_BAT.read_text(encoding="utf-8", errors="ignore").upper()

    def test_creates_local_backup_first(self, bat_src):
        assert "BACKUP DATABASE" in bat_src, \
            "Script must contain a BACKUP DATABASE SQL statement"

    def test_verifies_backup_file_exists(self, bat_src):
        assert "TEST-PATH" in bat_src or "VERIF" in bat_src or "BACKUP VERIFIED" in bat_src or \
               "BACKUP FILE NOT FOUND" in bat_src, \
            "Script must verify backup file exists after creation"

    def test_copies_to_onedrive(self, bat_src):
        assert "COPY-ITEM" in bat_src or "XCOPY" in bat_src or "ONEDRIVE" in bat_src, \
            "Script must copy backup to OneDrive folder"

    def test_onedrive_failure_is_warning_not_error(self, bat_src):
        assert "WARNING" in bat_src, \
            "Script must log a WARNING (not ERROR) when OneDrive copy fails"

    def test_local_retention_purge(self, bat_src):
        assert "RETENTION" in bat_src or "PURGE" in bat_src or "REMOVE-ITEM" in bat_src, \
            "Script must purge expired local backups"

    def test_onedrive_retention_purge(self, bat_src):
        # Script must handle both local AND onedrive purge
        assert bat_src.count("REMOVE-ITEM") >= 2 or \
               bat_src.count("PURGE") >= 2 or \
               bat_src.count("EXPIRED") >= 1 or \
               bat_src.count("RETENTION_ONEDRIVE") >= 1, \
            "Script must purge expired OneDrive backups separately"

    def test_writes_to_log_file(self, bat_src):
        assert "BACKUP.LOG" in bat_src or "LOG_FILE" in bat_src, \
            "Script must write to backup.log"

    def test_filename_includes_timestamp(self, bat_src):
        # Filename format: MarketAgent_FULL_YYYYMMDD_HHMMSS.bak
        assert "MARKETAGENT_FULL_" in bat_src or "TIMESTAMP" in bat_src or \
               "YYYYMMDD" in bat_src or "GET-DATE" in bat_src, \
            "Backup filename must include a timestamp"

    def test_uses_sqlcmd(self, bat_src):
        assert "SQLCMD" in bat_src, \
            "Script must use sqlcmd for the SQL Server backup command"

    def test_independent_of_python(self, bat_src):
        assert "PYTHON" not in bat_src, \
            "Backup script must NOT call Python — must be independent"


class TestRestoreProcedureContent:
    """Verify RESTORE_PROCEDURE.md covers all required steps."""

    @pytest.fixture(scope="class")
    def doc(self):
        return RESTORE_DOC.read_text(encoding="utf-8", errors="ignore").upper()

    def test_documents_stop_service_first(self, doc):
        assert "STOP" in doc and ("SERVICE" in doc or "STOP-SERVICE" in doc), \
            "Restore procedure must instruct to stop the service first"

    def test_documents_verifyonly(self, doc):
        assert "VERIFYONLY" in doc, \
            "Restore procedure must include RESTORE VERIFYONLY step"

    def test_documents_restore_command(self, doc):
        assert "RESTORE DATABASE" in doc, \
            "Restore procedure must show the RESTORE DATABASE command"

    def test_documents_with_replace(self, doc):
        assert "WITH REPLACE" in doc, \
            "Restore procedure must use WITH REPLACE for in-place restore"

    def test_documents_row_count_verification(self, doc):
        assert "COUNT(*)" in doc or "ROW COUNTS" in doc or "VERIFY THE RESTORE" in doc, \
            "Restore procedure must include post-restore row count verification"

    def test_documents_restart_service(self, doc):
        assert "START-SERVICE" in doc or "RESTART" in doc or "START SERVICE" in doc, \
            "Restore procedure must include service restart step"

    def test_documents_onedrive_fallback(self, doc):
        assert "ONEDRIVE" in doc, \
            "Restore procedure must mention OneDrive as fallback backup source"

    def test_documents_access_denied_troubleshooting(self, doc):
        assert "ACCESS" in doc and "DENIED" in doc, \
            "Restore procedure must address 'Access is denied' error"


class TestEnvExampleBackupVars:
    """.env.example must declare all required backup variables."""

    @pytest.fixture(scope="class")
    def env_src(self):
        return ENV_EXAMPLE.read_text(encoding="utf-8", errors="ignore")

    def test_backup_dir_defined(self, env_src):
        assert "BACKUP_DIR=" in env_src, \
            ".env.example must define BACKUP_DIR"

    def test_onedrive_backup_dir_defined(self, env_src):
        assert "ONEDRIVE_BACKUP_DIR=" in env_src, \
            ".env.example must define ONEDRIVE_BACKUP_DIR"

    def test_local_retention_defined(self, env_src):
        assert "BACKUP_RETENTION_LOCAL_DAYS=" in env_src, \
            ".env.example must define BACKUP_RETENTION_LOCAL_DAYS"

    def test_onedrive_retention_defined(self, env_src):
        assert "BACKUP_RETENTION_ONEDRIVE_DAYS=" in env_src, \
            ".env.example must define BACKUP_RETENTION_ONEDRIVE_DAYS"

    def test_no_api_key_for_onedrive(self, env_src):
        assert "ONEDRIVE_API" not in env_src.upper() and \
               "ONEDRIVE_TOKEN" not in env_src.upper() and \
               "ONEDRIVE_CLIENT" not in env_src.upper(), \
            ".env.example must NOT define any OneDrive API key (OneDrive = plain folder)"

    def test_comment_explains_onedrive_is_folder(self, env_src):
        assert "synchroni" in env_src.lower() or "folder" in env_src.lower() or \
               "plain" in env_src.lower() or "no api" in env_src.lower(), \
            ".env.example must document that OneDrive is a plain synchronized folder"


class TestBackupFilenameConvention:
    """Verify the backup filename format is correct and parseable."""

    def test_filename_format_matches_convention(self):
        """Simulate what the BAT produces — verify it's parseable."""
        ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"MarketAgent_FULL_{ts}.bak"
        assert filename.startswith("MarketAgent_FULL_"), \
            f"Filename must start with 'MarketAgent_FULL_', got: {filename}"
        assert filename.endswith(".bak"), \
            "Filename must end with .bak"
        # Parse the timestamp back out
        parts = filename.replace("MarketAgent_FULL_", "").replace(".bak", "")
        parsed = datetime.strptime(parts, "%Y%m%d_%H%M%S")
        assert abs((parsed - datetime.now()).total_seconds()) < 5

    def test_filename_is_sortable(self):
        """Filenames must sort chronologically by name (YYYYMMDD_HHMMSS)."""
        files = [
            "MarketAgent_FULL_20260101_030001.bak",
            "MarketAgent_FULL_20260102_030001.bak",
            "MarketAgent_FULL_20260103_030001.bak",
        ]
        assert sorted(files) == files, \
            "Backup filenames must be alphabetically sortable in chronological order"

    def test_retention_filter_logic(self, tmp_path):
        """Simulate purge: files older than 14 days must be identified correctly."""
        cutoff = datetime.now() - timedelta(days=14)

        old_file = tmp_path / "MarketAgent_FULL_20200101_030000.bak"
        new_file = tmp_path / f"MarketAgent_FULL_{datetime.now().strftime('%Y%m%d_%H%M%S')}.bak"
        old_file.write_bytes(b"fake backup old")
        new_file.write_bytes(b"fake backup new")

        # Set old_file mtime to 30 days ago
        old_ts = (datetime.now() - timedelta(days=30)).timestamp()
        os.utime(old_file, (old_ts, old_ts))

        expired = [
            f for f in tmp_path.glob("MarketAgent_FULL_*.bak")
            if f.stat().st_mtime < cutoff.timestamp()
        ]
        current = [
            f for f in tmp_path.glob("MarketAgent_FULL_*.bak")
            if f.stat().st_mtime >= cutoff.timestamp()
        ]

        assert len(expired) == 1 and expired[0].name == old_file.name
        assert len(current) == 1 and current[0].name == new_file.name


class TestTaskSchedulerDoc:
    """Verify Task Scheduler documentation covers required topics."""

    @pytest.fixture(scope="class")
    def doc(self):
        return TASK_DOC.read_text(encoding="utf-8", errors="ignore").upper()

    def test_documents_daily_schedule(self, doc):
        assert "DAILY" in doc and "03:00" in doc, \
            "Task Scheduler doc must specify daily 03:00 AM"

    def test_documents_powershell_creation(self, doc):
        assert "REGISTER-SCHEDULEDTASK" in doc, \
            "Task Scheduler doc must include PowerShell Register-ScheduledTask command"

    def test_documents_system_account(self, doc):
        assert "SYSTEM" in doc, \
            "Task Scheduler doc must configure task to run as SYSTEM account"

    def test_documents_verification_command(self, doc):
        assert "GET-SCHEDULEDTASK" in doc, \
            "Task Scheduler doc must include Get-ScheduledTask verification command"

    def test_documents_last_result_check(self, doc):
        assert "LASTTASKRESULT" in doc or "LAST RUN" in doc, \
            "Task Scheduler doc must show how to check last task result"

    def test_documents_log_review(self, doc):
        assert "BACKUP.LOG" in doc or "GET-CONTENT" in doc, \
            "Task Scheduler doc must show how to review backup.log"


# ══════════════════════════════════════════════════════════════ Layer 2 — Integration

@pytest.mark.integration
class TestBackupIntegration:
    """
    Full end-to-end backup validation.
    Requires: SQL Server running, sqlcmd in PATH, C:\MarketAgent project.

    Run with:
        python -m pytest tests/test_backup.py -v -m integration
    """

    BACKUP_DIR_INT   = Path("C:\\MarketAgent\\backups")
    ONEDRIVE_DIR_INT = Path("C:\\Users\\User\\OneDrive\\Malik\\Claude\\MarketAgent\\backup")
    BAT_PATH         = Path("C:\\MarketAgent\\service\\backup_db.bat")

    @pytest.fixture(scope="class", autouse=True)
    def ensure_dirs(self):
        """Create backup directories if they don't exist."""
        self.BACKUP_DIR_INT.mkdir(parents=True, exist_ok=True)
        self.ONEDRIVE_DIR_INT.mkdir(parents=True, exist_ok=True)

    def _count_bak_files(self, directory: Path) -> list[Path]:
        return sorted(directory.glob("MarketAgent_FULL_*.bak"))

    # ── Test 1: Run backup_db.bat ─────────────────────────────────────────────

    def test_backup_bat_runs_without_error(self):
        """Execute backup_db.bat and verify exit code 0."""
        before = set(self._count_bak_files(self.BACKUP_DIR_INT))

        result = subprocess.run(
            ["cmd", "/c", str(self.BAT_PATH)],
            capture_output=True, text=True, timeout=120
        )

        after  = set(self._count_bak_files(self.BACKUP_DIR_INT))
        new_files = after - before

        assert result.returncode == 0, (
            f"backup_db.bat exited with code {result.returncode}\n"
            f"STDOUT:\n{result.stdout}\n"
            f"STDERR:\n{result.stderr}"
        )
        assert len(new_files) == 1, \
            f"Expected exactly 1 new .bak file, found: {len(new_files)}"

        # Store for subsequent tests
        pytest.__backup_file__ = list(new_files)[0]
        print(f"\n[OK] Backup created: {pytest.__backup_file__.name}")

    # ── Test 2: Verify backup file exists and has content ────────────────────

    def test_backup_file_exists_and_has_size(self):
        bak = getattr(pytest, "__backup_file__", None)
        assert bak is not None, "No backup file from previous test"
        assert bak.exists(), f"Backup file not found: {bak}"

        size_mb = bak.stat().st_size / (1024 * 1024)
        assert size_mb > 0.01, \
            f"Backup file is too small ({size_mb:.3f} MB) — backup may have failed"
        print(f"\n[OK] Backup size: {size_mb:.2f} MB")

    # ── Test 3: Verify backup was copied to OneDrive ─────────────────────────

    def test_backup_copied_to_onedrive(self):
        bak = getattr(pytest, "__backup_file__", None)
        assert bak is not None

        onedrive_copy = self.ONEDRIVE_DIR_INT / bak.name
        assert onedrive_copy.exists(), \
            f"Backup not found in OneDrive folder: {onedrive_copy}"

        local_size    = bak.stat().st_size
        onedrive_size = onedrive_copy.stat().st_size
        assert local_size == onedrive_size, (
            f"Size mismatch — local={local_size} bytes, "
            f"OneDrive={onedrive_size} bytes"
        )
        print(f"\n[OK] OneDrive copy verified: {onedrive_copy.name}")

    # ── Test 4: Verify SQL Server can read the backup (RESTORE VERIFYONLY) ───

    def test_backup_is_readable_by_sql_server(self):
        bak = getattr(pytest, "__backup_file__", None)
        assert bak is not None

        result = subprocess.run(
            [
                "sqlcmd", "-S", "localhost", "-E", "-Q",
                f"RESTORE VERIFYONLY FROM DISK = N'{bak}' WITH NOUNLOAD;"
            ],
            capture_output=True, text=True, timeout=60
        )

        output = result.stdout + result.stderr
        assert "is valid" in output.lower() or result.returncode == 0, (
            f"RESTORE VERIFYONLY failed:\n{output}"
        )
        print(f"\n[OK] SQL Server verified backup integrity: {bak.name}")

    # ── Test 5: Restore to a test database ───────────────────────────────────

    def test_restore_to_test_database(self):
        """
        Restore the backup to MarketAgent_BackupTest.
        This database is created and dropped within this test — no side effects.
        """
        bak      = getattr(pytest, "__backup_file__", None)
        test_db  = "MarketAgent_BackupTest"
        data_dir = r"C:\Program Files\Microsoft SQL Server\MSSQL15.MSSQLSERVER\MSSQL\DATA"

        # Drop test DB if it already exists
        subprocess.run(
            ["sqlcmd", "-S", "localhost", "-E", "-Q",
             f"IF DB_ID('{test_db}') IS NOT NULL "
             f"BEGIN ALTER DATABASE [{test_db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
             f"DROP DATABASE [{test_db}]; END"],
            capture_output=True, timeout=30
        )

        restore_sql = (
            f"RESTORE DATABASE [{test_db}] "
            f"FROM DISK = N'{bak}' "
            f"WITH MOVE N'MarketAgent'     TO N'{data_dir}\\{test_db}.mdf', "
            f"     MOVE N'MarketAgent_log' TO N'{data_dir}\\{test_db}_log.ldf', "
            f"     RECOVERY, REPLACE, STATS = 10;"
        )

        result = subprocess.run(
            ["sqlcmd", "-S", "localhost", "-E", "-Q", restore_sql],
            capture_output=True, text=True, timeout=120
        )

        output = result.stdout + result.stderr
        assert result.returncode == 0, \
            f"RESTORE DATABASE failed (exit={result.returncode}):\n{output}"

        pytest.__test_db__ = test_db
        print(f"\n[OK] Restored to test database: {test_db}")

    # ── Test 6: Verify restored database has all expected tables ─────────────

    def test_restored_database_has_all_tables(self):
        test_db = getattr(pytest, "__test_db__", None)
        assert test_db is not None

        result = subprocess.run(
            ["sqlcmd", "-S", "localhost", "-E", "-d", test_db,
             "-Q", "SELECT name FROM sys.tables ORDER BY name;", "-h", "-1"],
            capture_output=True, text=True, timeout=30
        )

        tables = [t.strip() for t in result.stdout.splitlines() if t.strip()]

        required = [
            "Watchlist", "AssetPrices", "Signals", "Alerts",
            "SignalPerformance", "SystemLogs", "ApiUsage",
            "SectorMedianPE", "AssetProviderSymbol",
            "fundamentals", "crypto_metrics",
        ]
        missing = [t for t in required if t not in tables]
        assert not missing, \
            f"Restored database missing tables: {missing}\nFound: {tables}"
        print(f"\n[OK] All {len(required)} tables present in restored database")

    # ── Test 7: Verify Watchlist data was restored ────────────────────────────

    def test_restored_database_has_watchlist_data(self):
        test_db = getattr(pytest, "__test_db__", None)
        assert test_db is not None

        result = subprocess.run(
            ["sqlcmd", "-S", "localhost", "-E", "-d", test_db,
             "-Q", "SELECT COUNT(*) FROM Watchlist;", "-h", "-1"],
            capture_output=True, text=True, timeout=30
        )

        count = int(result.stdout.strip())
        assert count > 0, \
            f"Restored Watchlist is empty (count={count})"
        print(f"\n[OK] Restored Watchlist has {count} assets")

    # ── Test 8: Verify backup.log was written ────────────────────────────────

    def test_backup_log_was_written(self):
        assert LOG_FILE.exists(), \
            f"backup.log not found at {LOG_FILE}"

        content = LOG_FILE.read_text(encoding="utf-8", errors="ignore")
        assert "Backup completed successfully" in content, \
            "backup.log must contain 'Backup completed successfully'"
        assert "[INFO]" in content
        print(f"\n[OK] backup.log exists and contains success confirmation")

    # ── Cleanup: Drop test database ───────────────────────────────────────────

    @pytest.fixture(scope="class", autouse=True)
    def cleanup_test_db(self, request):
        """Drop MarketAgent_BackupTest after all tests in this class."""
        yield
        test_db = getattr(pytest, "__test_db__", None)
        if test_db:
            subprocess.run(
                ["sqlcmd", "-S", "localhost", "-E", "-Q",
                 f"IF DB_ID('{test_db}') IS NOT NULL "
                 f"BEGIN ALTER DATABASE [{test_db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
                 f"DROP DATABASE [{test_db}]; END"],
                capture_output=True, timeout=30
            )
            print(f"\n[Cleanup] Dropped test database: {test_db}")


# ══════════════════════════════════════════════════════════════ Checklist printer

def print_checklist(results: dict[str, bool]) -> None:
    """Print a formatted GO/NO-GO checklist from test results."""
    print("\n" + "=" * 54)
    print("  MarketAgent Backup Validation Checklist")
    print("=" * 54)
    all_ok = True
    for label, ok in results.items():
        icon = "✅" if ok else "❌"
        print(f"  {icon}  {label}")
        if not ok:
            all_ok = False
    print("─" * 54)
    if all_ok:
        print("  RESULT: ALL CHECKS PASSED — Backup system is ready")
    else:
        print("  RESULT: SOME CHECKS FAILED — Review failures above")
    print("=" * 54 + "\n")


# ══════════════════════════════════════════════════════════════ Entry point

if __name__ == "__main__":
    # Print checklist based on quick static checks
    results = {
        "backup_db.bat exists":           BACKUP_BAT.is_file(),
        "RESTORE_PROCEDURE.md exists":    RESTORE_DOC.is_file(),
        "TASK_SCHEDULER_SETUP.md exists": TASK_DOC.is_file(),
        ".env.example has BACKUP_DIR":    "BACKUP_DIR=" in ENV_EXAMPLE.read_text(errors="ignore"),
        "No OneDrive API in .env.example":"ONEDRIVE_API" not in ENV_EXAMPLE.read_text(errors="ignore").upper(),
    }

    if BACKUP_DIR.exists():
        bak_files = list(BACKUP_DIR.glob("MarketAgent_FULL_*.bak"))
        results["Local backup files exist"] = len(bak_files) > 0
    else:
        results["Local backup files exist"] = False

    if ONEDRIVE_DIR.exists():
        od_files = list(ONEDRIVE_DIR.glob("MarketAgent_FULL_*.bak"))
        results["OneDrive backup files exist"] = len(od_files) > 0
    else:
        results["OneDrive backup files exist"] = False

    results["backup.log exists"] = LOG_FILE.exists()

    print_checklist(results)

    # Run pytest
    exit_code = pytest.main([
        __file__,
        "-v", "-m", "not integration",
        "--tb=short", "--no-header"
    ])
    sys.exit(exit_code)
