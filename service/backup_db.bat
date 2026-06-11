@echo off
:: service\backup_db.bat
:: Manual or scheduled full backup of MarketAgent database.
:: Reads BACKUP_DIR and ONEDRIVE_BACKUP_DIR from .env via Python.
::
:: Usage:
::   Double-click   -- one-shot backup
::   Task Scheduler -- run daily at desired time

setlocal

set "PROJECT=C:\Users\karam\OneDrive\Malik\Claude\MarketAgent"
set "PYTHON=python"

cd /d "%PROJECT%"

echo.
echo [%DATE% %TIME%] MarketAgent -- Database Backup
echo ================================================

:: Activate virtual environment if present
if exist "%PROJECT%\.venv\Scripts\activate.bat" (
    call "%PROJECT%\.venv\Scripts\activate.bat"
)

:: Run the backup validation script (creates backup + copies to OneDrive)
%PYTHON% tests\test_backup_validation.py

if %ERRORLEVEL% == 0 (
    echo.
    echo [OK] Backup completed successfully.
) else (
    echo.
    echo [FAIL] Backup encountered errors. Check output above.
)

endlocal
pause
