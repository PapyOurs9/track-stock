@echo off
:: ============================================================
:: MarketAgent — Windows Service Installer
:: Run this script as Administrator.
:: ============================================================

setlocal enabledelayedexpansion

:: ── Configuration ────────────────────────────────────────────
set "PROJECT_DIR=C:\MarketAgent"
set "VENV_PYTHON=%PROJECT_DIR%\venv\Scripts\python.exe"
set "SERVICE_SCRIPT=%PROJECT_DIR%\service\market_agent_service.py"
set "SERVICE_NAME=MarketAgent"
set "LOG_DIR=%PROJECT_DIR%\logs"

:: ── Check admin rights ────────────────────────────────────────
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] This script must be run as Administrator.
    pause
    exit /b 1
)

:: ── Check Python venv ─────────────────────────────────────────
if not exist "%VENV_PYTHON%" (
    echo [ERROR] Python venv not found at %VENV_PYTHON%
    echo         Run setup_env.bat first.
    pause
    exit /b 1
)

:: ── Check .env ────────────────────────────────────────────────
if not exist "%PROJECT_DIR%\.env" (
    echo [ERROR] .env file not found in %PROJECT_DIR%
    echo         Copy .env.example to .env and fill in your values.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  MarketAgent — Service Installation
echo ============================================================

:: ── Stop and remove existing service if present ───────────────
sc query %SERVICE_NAME% >nul 2>&1
if %errorlevel% equ 0 (
    echo [*] Stopping existing service...
    net stop %SERVICE_NAME% >nul 2>&1
    echo [*] Removing existing service...
    "%VENV_PYTHON%" "%SERVICE_SCRIPT%" remove
    timeout /t 3 /nobreak >nul
)

:: ── Create log directory ──────────────────────────────────────
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
echo [*] Log directory: %LOG_DIR%

:: ── Install the service ───────────────────────────────────────
echo [*] Registering service...
"%VENV_PYTHON%" "%SERVICE_SCRIPT%" install
if %errorlevel% neq 0 (
    echo [ERROR] Service registration failed.
    pause
    exit /b 1
)

:: ── Set service to auto-start ─────────────────────────────────
echo [*] Setting auto-start...
sc config %SERVICE_NAME% start= auto

:: ── Set failure recovery actions ──────────────────────────────
:: On failure 1 and 2: restart after 30 s. On failure 3: restart after 60 s.
echo [*] Configuring failure recovery...
sc failure %SERVICE_NAME% reset= 86400 actions= restart/30000/restart/30000/restart/60000

:: ── Set service description ───────────────────────────────────
sc description %SERVICE_NAME% "MarketAgent — Market intelligence agent. Monitors stocks, ETFs and crypto. Sends advisory Telegram alerts. No orders are placed."

:: ── Start the service ─────────────────────────────────────────
echo [*] Starting service...
net start %SERVICE_NAME%
if %errorlevel% neq 0 (
    echo [ERROR] Service failed to start. Check logs in %LOG_DIR%
    pause
    exit /b 1
)

:: ── Final status ─────────────────────────────────────────────
echo.
echo ============================================================
sc query %SERVICE_NAME% | findstr "STATE"
echo ============================================================
echo  Installation complete.
echo  Manage the service:
echo    net start %SERVICE_NAME%
echo    net stop  %SERVICE_NAME%
echo    services.msc  (GUI)
echo ============================================================
echo.
pause
