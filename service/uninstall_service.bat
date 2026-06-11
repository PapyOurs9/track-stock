@echo off
:: ============================================================
:: MarketAgent — Service Uninstaller
:: Run as Administrator.
:: ============================================================

set "PROJECT_DIR=C:\MarketAgent"
set "VENV_PYTHON=%PROJECT_DIR%\venv\Scripts\python.exe"
set "SERVICE_SCRIPT=%PROJECT_DIR%\service\market_agent_service.py"
set "SERVICE_NAME=MarketAgent"

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Run as Administrator.
    pause
    exit /b 1
)

echo [*] Stopping service...
net stop %SERVICE_NAME% >nul 2>&1

echo [*] Removing service...
"%VENV_PYTHON%" "%SERVICE_SCRIPT%" remove

echo [*] Done. MarketAgent has been unregistered.
pause
