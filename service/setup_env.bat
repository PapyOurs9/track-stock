@echo off
:: ============================================================
:: MarketAgent — Python Environment Setup
:: Run once before installing the service.
:: Does NOT require Administrator rights.
:: ============================================================

set "PROJECT_DIR=C:\MarketAgent"
set "PYTHON_EXE=python"
set "VENV_DIR=%PROJECT_DIR%\venv"

echo.
echo ============================================================
echo  MarketAgent — Environment Setup
echo ============================================================

:: ── Check Python version ──────────────────────────────────────
%PYTHON_EXE% --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found. Install Python 3.11+ and add it to PATH.
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('%PYTHON_EXE% --version') do set PYVER=%%v
echo [*] Python version: %PYVER%

:: ── Create virtualenv ─────────────────────────────────────────
if not exist "%VENV_DIR%\Scripts\activate.bat" (
    echo [*] Creating virtual environment in %VENV_DIR% ...
    %PYTHON_EXE% -m venv "%VENV_DIR%"
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
) else (
    echo [*] Virtual environment already exists — skipping creation.
)

:: ── Activate and install dependencies ────────────────────────
echo [*] Installing dependencies from requirements.txt ...
call "%VENV_DIR%\Scripts\activate.bat"
pip install --upgrade pip --quiet
pip install -r "%PROJECT_DIR%\requirements.txt"
if %errorlevel% neq 0 (
    echo [ERROR] pip install failed.
    pause
    exit /b 1
)

:: ── Copy .env.example if .env not present ────────────────────
if not exist "%PROJECT_DIR%\.env" (
    echo [*] Creating .env from .env.example ...
    copy "%PROJECT_DIR%\.env.example" "%PROJECT_DIR%\.env"
    echo [!] IMPORTANT: Edit %PROJECT_DIR%\.env and fill in your credentials.
) else (
    echo [*] .env already exists — skipping.
)

:: ── Create logs directory ─────────────────────────────────────
if not exist "%PROJECT_DIR%\logs" mkdir "%PROJECT_DIR%\logs"

echo.
echo ============================================================
echo  Setup complete.
echo  Next steps:
echo    1. Edit %PROJECT_DIR%\.env with your credentials
echo    2. Run setup_db.bat to create the SQL Server schema
echo    3. Run install_service.bat (as Administrator) to install the service
echo ============================================================
echo.
pause
