"""
tests/test_backup_validation.py
Backup validation test for MarketAgent SQL Server database.

Steps validated:
  1. Auto-create required folders
  2. DB connectivity
  3. Backup creation (BACKUP DATABASE T-SQL)
  4. Backup integrity (RESTORE VERIFYONLY)
  5. Copy to OneDrive (WARNING only on failure, no crash)
  6. Restore to temp DB (RESTORE DATABASE)
  7. Retention cleanup (local + OneDrive)

Log written to: C:/MarketAgent/logs/backup.log

Run:
    python tests/test_backup_validation.py
    python -m pytest tests/test_backup_validation.py -v

.env variables:
    BACKUP_DIR          -- e.g. C:/MarketAgent/backups
    ONEDRIVE_BACKUP_DIR -- e.g. C:/Users/karam/OneDrive/Malik/Backups
    BACKUP_RETAIN_DAYS  -- days to keep backups (default 14)
"""

from __future__ import annotations
import os
import sys
import shutil
import datetime
import glob as _glob

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(ROOT, ".env"))

from database.db_client import execute_non_query, execute_query, health_check
from config.settings import DB_NAME, DB_SERVER

# ── Configuration ─────────────────────────────────────────────────────────────

BACKUP_DIR          = os.getenv("BACKUP_DIR",          r"C:\MarketAgent\backups")
ONEDRIVE_BACKUP_DIR = os.getenv("ONEDRIVE_BACKUP_DIR", r"C:\Users\karam\OneDrive\Malik\Backups")
LOGS_DIR            = r"C:\MarketAgent\logs"
LOG_FILE            = os.path.join(LOGS_DIR, "backup.log")
BACKUP_RETAIN_DAYS  = int(os.getenv("BACKUP_RETAIN_DAYS", "14"))
RESTORE_DB          = f"{DB_NAME}_RestoreTest"

for _d in (BACKUP_DIR, ONEDRIVE_BACKUP_DIR, LOGS_DIR):
    os.makedirs(_d, exist_ok=True)

timestamp     = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
backup_file   = os.path.join(BACKUP_DIR, f"{DB_NAME}_{timestamp}.bak")
onedrive_copy = os.path.join(ONEDRIVE_BACKUP_DIR, os.path.basename(backup_file))

# ── Logging ───────────────────────────────────────────────────────────────────

_log_lines: list[str] = []


def _log(msg: str) -> None:
    line = f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    _log_lines.append(line)
    print(line)


def _flush_log() -> None:
    with open(LOG_FILE, "a", encoding="utf-8") as fh:
        fh.write("\n".join(_log_lines) + "\n")


# ── Checklist ─────────────────────────────────────────────────────────────────

checklist = {
    "Folders created":    False,
    "DB reachable":       False,
    "Backup created":     False,
    "Backup readable":    False,
    "Backup copied":      False,
    "Restore successful": False,
    "Retention cleaned":  False,
}

errors:   list[str] = []
warnings: list[str] = []


def _ok(key: str) -> None:
    checklist[key] = True
    _log(f"  [PASS] {key}")


def _warn(key: str, reason: str) -> None:
    warnings.append(f"{key}: {reason}")
    _log(f"  [WARN] {key} -- {reason}")


def _fail(key: str, reason: str) -> None:
    errors.append(f"{key}: {reason}")
    _log(f"  [FAIL] {key} -- {reason}")


# ── Steps ─────────────────────────────────────────────────────────────────────

def step0_folders() -> bool:
    _log("\n[Step 0] Auto-create required folders")
    all_ok = True
    for path in (BACKUP_DIR, ONEDRIVE_BACKUP_DIR, LOGS_DIR):
        if os.path.isdir(path):
            _log(f"         OK  {path}")
        else:
            _fail("Folders created", f"Could not create {path}")
            all_ok = False
    if all_ok:
        _ok("Folders created")
    return all_ok


def step1_db_health() -> bool:
    _log("\n[Step 1] Database connectivity")
    if health_check():
        _ok("DB reachable")
        return True
    _fail("DB reachable", "Cannot connect to SQL Server -- check .env")
    return False


def step2_create_backup() -> bool:
    _log(f"\n[Step 2] Create backup -> {backup_file}")
    from config.settings import DB_SERVER, DB_NAME
    import subprocess
    sql = (
        f"BACKUP DATABASE [{DB_NAME}] "
        f"TO DISK = N'{backup_file}' "
        f"WITH FORMAT, INIT, NAME = N'{DB_NAME}-Full', STATS = 10"
    )
    try:
        result = subprocess.run(
            ["sqlcmd", "-S", DB_SERVER, "-E", "-Q", sql],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            _fail("Backup created", f"sqlcmd error: {result.stderr.strip() or result.stdout.strip()}")
            return False
        if os.path.isfile(backup_file) and os.path.getsize(backup_file) > 0:
            size_mb = os.path.getsize(backup_file) / 1_048_576
            _log(f"         Size: {size_mb:.1f} MB")
            _ok("Backup created")
            return True
        _fail("Backup created", "sqlcmd succeeded but .bak not found or empty")
    except Exception as exc:
        _fail("Backup created", str(exc))
    return False

def step3_verify_integrity() -> bool:
    _log(f"\n[Step 3] Verify integrity (RESTORE VERIFYONLY)")
    from config.settings import DB_SERVER
    import subprocess
    sql = f"RESTORE VERIFYONLY FROM DISK = N'{backup_file}'"
    try:
        result = subprocess.run(
            ["sqlcmd", "-S", DB_SERVER, "-E", "-Q", sql],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode != 0:
            _fail("Backup readable", f"sqlcmd error: {result.stderr.strip() or result.stdout.strip()}")
            return False
        _ok("Backup readable")
        return True
    except Exception as exc:
        _fail("Backup readable", str(exc))
    return False

def step4_copy_to_onedrive() -> bool:
    _log(f"\n[Step 4] Copy to OneDrive -> {onedrive_copy}")
    try:
        shutil.copy2(backup_file, onedrive_copy)
        if os.path.getsize(backup_file) == os.path.getsize(onedrive_copy):
            _ok("Backup copied")
            return True
        _warn("Backup copied", "Size mismatch after copy")
    except Exception as exc:
        _warn("Backup copied", f"OneDrive copy failed (non-fatal): {exc}")
    return False


def step5_restore() -> bool:
    _log(f"\n[Step 5] Restore to [{RESTORE_DB}]")
    from config.settings import DB_SERVER
    import subprocess

    # Get logical file names
    sql_filelist = f"RESTORE FILELISTONLY FROM DISK = N'{backup_file}'"
    try:
        file_list = execute_query(sql_filelist.replace("RESTORE FILELISTONLY", "RESTORE FILELISTONLY"))
    except Exception:
        # RESTORE FILELISTONLY can run outside a transaction via execute_query
        try:
            file_list = execute_query(
                "RESTORE FILELISTONLY FROM DISK = :bak", {"bak": backup_file}
            )
        except Exception as exc:
            # fallback: use sqlcmd to get file list
            result = subprocess.run(
                ["sqlcmd", "-S", DB_SERVER, "-E", "-Q", sql_filelist, "-h", "-1"],
                capture_output=True, text=True, timeout=60
            )
            if result.returncode != 0:
                _fail("Restore successful", f"FILELISTONLY failed: {result.stderr.strip()}")
                return False
            # Parse sqlcmd text output: LogicalName is first column
            lines = [l.strip() for l in result.stdout.splitlines() if l.strip() and not l.startswith("-")]
            if not lines:
                _fail("Restore successful", "FILELISTONLY returned no rows")
                return False
            file_list = []
            for line in lines[1:]:  # skip header
                parts = line.split()
                if len(parts) >= 2:
                    file_list.append({"LogicalName": parts[0], "PhysicalName": parts[1]})

    if not file_list:
        _fail("Restore successful", "FILELISTONLY returned no rows")
        return False

    move_parts = []
    for row in file_list:
        logical  = row["LogicalName"]
        physical = row["PhysicalName"]
        ext      = os.path.splitext(physical)[1]
        new_path = os.path.join(BACKUP_DIR, f"{RESTORE_DB}_{logical}{ext}")
        move_parts.append(f"MOVE N'{logical}' TO N'{new_path}'")

    restore_sql = (
        f"RESTORE DATABASE [{RESTORE_DB}] FROM DISK = N'{backup_file}' "
        f"WITH {', '.join(move_parts)}, REPLACE, RECOVERY, STATS = 10"
    )
    result = subprocess.run(
        ["sqlcmd", "-S", DB_SERVER, "-E", "-Q", restore_sql],
        capture_output=True, text=True, timeout=300
    )
    if result.returncode != 0:
        _fail("Restore successful", f"RESTORE failed: {result.stderr.strip() or result.stdout.strip()}")
        return False

    # Sanity check
    try:
        rows  = execute_query(f"SELECT COUNT(*) AS n FROM [{RESTORE_DB}].[dbo].[Watchlist]")
        count = rows[0]["n"] if rows else 0
        _log(f"         Watchlist rows in restored DB: {count}")
        _ok("Restore successful")
        return True
    except Exception as exc:
        _fail("Restore successful", f"Sanity query failed: {exc}")
        return False
    if not file_list:
        _fail("Restore successful", "FILELISTONLY returned no rows")
        return False

    move_clauses = []
    for row in file_list:
        logical  = row["LogicalName"]
        ext      = os.path.splitext(row["PhysicalName"])[1]
        new_path = os.path.join(BACKUP_DIR, f"{RESTORE_DB}_{logical}{ext}")
        move_clauses.append(f"MOVE N'{logical}' TO N'{new_path}'")

    restore_sql = (
        f"RESTORE DATABASE [{RESTORE_DB}] FROM DISK = N'{backup_file}' "
        f"WITH {', '.join(move_clauses)}, REPLACE, RECOVERY, STATS = 10"
    )
    try:
        execute_non_query(restore_sql)
    except Exception as exc:
        _fail("Restore successful", str(exc))
        return False

    try:
        rows  = execute_query(f"SELECT COUNT(*) AS n FROM [{RESTORE_DB}].[dbo].[Watchlist]")
        count = rows[0]["n"] if rows else 0
        _log(f"         Watchlist rows in restored DB: {count}")
        _ok("Restore successful")
        return True
    except Exception as exc:
        _fail("Restore successful", f"Sanity query failed: {exc}")
        return False


def step6_cleanup_restore() -> None:
    _log(f"\n[Step 6] Drop temp DB [{RESTORE_DB}]")
    from config.settings import DB_SERVER
    import subprocess
    sql = (
        f"IF DB_ID(N'{RESTORE_DB}') IS NOT NULL "
        f"BEGIN ALTER DATABASE [{RESTORE_DB}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
        f"DROP DATABASE [{RESTORE_DB}]; END"
    )
    result = subprocess.run(
        ["sqlcmd", "-S", DB_SERVER, "-E", "-Q", sql],
        capture_output=True, text=True, timeout=60
    )
    if result.returncode == 0:
        _log("         Done.")
    else:
        _log(f"         WARNING: {result.stderr.strip() or result.stdout.strip()} -- drop manually in SSMS if needed")


def step7_retention() -> bool:
    _log(f"\n[Step 7] Retention cleanup (>{BACKUP_RETAIN_DAYS} days)")
    cutoff  = datetime.datetime.now() - datetime.timedelta(days=BACKUP_RETAIN_DAYS)
    deleted = 0
    failed  = 0
    for folder, label in ((BACKUP_DIR, "local"), (ONEDRIVE_BACKUP_DIR, "OneDrive")):
        for path in _glob.glob(os.path.join(folder, "*.bak")):
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path))
            if mtime < cutoff:
                try:
                    os.remove(path)
                    _log(f"         Deleted ({label}): {os.path.basename(path)}")
                    deleted += 1
                except Exception as exc:
                    _log(f"         WARNING: could not delete {path}: {exc}")
                    failed += 1
    _log(f"         {deleted} deleted, {failed} failed.")
    if failed == 0:
        _ok("Retention cleaned")
        return True
    _warn("Retention cleaned", f"{failed} file(s) could not be deleted")
    return False


# ── Report ────────────────────────────────────────────────────────────────────

def print_report() -> None:
    width = 48
    _log("\n" + "=" * width)
    _log("  BACKUP VALIDATION CHECKLIST")
    _log("=" * width)
    for item, passed in checklist.items():
        _log(f"  [{'OK' if passed else 'XX'}]  {item}")
    _log("=" * width)
    if warnings:
        _log("\nWarnings (non-fatal):")
        for w in warnings:
            _log(f"  ! {w}")
    if errors:
        _log("\nFailed steps:")
        for e in errors:
            _log(f"  * {e}")
    else:
        _log("\nAll critical checks passed.")
    _log(f"\nLog written to: {LOG_FILE}")
    _flush_log()


# ── pytest hooks ──────────────────────────────────────────────────────────────

def test_folders_created():
    assert os.path.isdir(BACKUP_DIR),          f"Missing: {BACKUP_DIR}"
    assert os.path.isdir(ONEDRIVE_BACKUP_DIR), f"Missing: {ONEDRIVE_BACKUP_DIR}"
    assert os.path.isdir(LOGS_DIR),            f"Missing: {LOGS_DIR}"


def test_db_reachable():
    assert health_check(), "SQL Server health_check() returned False"


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> int:
    _log("MarketAgent -- Backup Validation")
    _log(f"Server          : {DB_SERVER}")
    _log(f"DB              : {DB_NAME}")
    _log(f"BACKUP_DIR      : {BACKUP_DIR}")
    _log(f"ONEDRIVE_BACKUP : {ONEDRIVE_BACKUP_DIR}")
    _log(f"LOGS_DIR        : {LOGS_DIR}")
    _log(f"Retain days     : {BACKUP_RETAIN_DAYS}")
    _log(f"Backup file     : {backup_file}")

    step0_folders()

    if not step1_db_health():
        print_report()
        return 1

    backup_ok  = step2_create_backup()
    _          = step3_verify_integrity() if backup_ok else False
    _          = step4_copy_to_onedrive() if backup_ok else False
    restore_ok = step5_restore()           if backup_ok else False

    if restore_ok:
        step6_cleanup_restore()

    step7_retention()
    print_report()

    critical = ["DB reachable", "Backup created", "Backup readable", "Restore successful"]
    return 0 if all(checklist[k] for k in critical) else 1


if __name__ == "__main__":
    sys.exit(main())





