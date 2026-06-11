@echo off
:: ============================================================
:: MarketAgent — Service Update
:: Stops the service, pulls latest code, reinstalls deps, restarts.
:: Run as Administrator.
:: ============================================================

set "PROJECT_DIR=C:\MarketAgent"
set "VENV_PYTHON=%PROJECT_DIR%\venv\Scripts\python.exe"
set "SERVICE_NAME=MarketAgent"

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Run as Administrator.
    pause
    exit /b 1
)

echo [*] Stopping service...
net stop %SERVICE_NAME% >nul 2>&1
timeout /t 3 /nobreak >nul

echo [*] Updating Python dependencies...
call "%PROJECT_DIR%\venv\Scripts\activate.bat"
pip install -r "%PROJECT_DIR%\requirements.txt" --quiet

echo [*] Restarting service...
net start %SERVICE_NAME%
if %errorlevel% neq 0 (
    echo [ERROR] Service failed to restart. Check logs.
    pause
    exit /b 1
)

echo [*] Service restarted successfully.
sc query %SERVICE_NAME% | findstr "STATE"
pause
