@echo off
:: ============================================================
:: MarketAgent — Database Setup
:: Executes all migrations in order.
:: Requires sqlcmd on PATH (comes with SQL Server tools).
:: Run once before starting the service.
:: ============================================================

set "PROJECT_DIR=C:\MarketAgent"
set "SERVER=localhost\SQLEXPRESS"
set "DB_DIR=%PROJECT_DIR%\db"

echo.
echo ============================================================
echo  MarketAgent — Database Initialisation
echo ============================================================

:: Check sqlcmd
where sqlcmd >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] sqlcmd not found.
    echo         Install: https://learn.microsoft.com/en-us/sql/tools/sqlcmd-utility
    pause
    exit /b 1
)

:: Step 1 — Base schema
echo [1/5] Running schema.sql ...
sqlcmd -S %SERVER% -E -i "%DB_DIR%\schema.sql"
if %errorlevel% neq 0 ( echo [ERROR] schema.sql failed. & pause & exit /b 1 )

:: Step 2 — V1.1 migration (classification, country, SectorMedianPE)
echo [2/5] Running schema_v1_1_migration.sql ...
sqlcmd -S %SERVER% -E -i "%DB_DIR%\schema_v1_1_migration.sql"
if %errorlevel% neq 0 ( echo [ERROR] v1_1 migration failed. & pause & exit /b 1 )

:: Step 3 — V1.2 AssetProviderSymbol + seed
echo [3/5] Running schema_v1_2_provider_symbols.sql ...
sqlcmd -S %SERVER% -E -i "%DB_DIR%\schema_v1_2_provider_symbols.sql"
if %errorlevel% neq 0 ( echo [ERROR] v1_2 migration failed. & pause & exit /b 1 )

:: Step 4 — V1.3 Missing tables (fundamentals + crypto_metrics)
echo [4/5] Running schema_v1_3_missing_tables.sql ...
sqlcmd -S %SERVER% -E -i "%DB_DIR%\schema_v1_3_missing_tables.sql"
if %errorlevel% neq 0 ( echo [ERROR] v1_3 migration failed. & pause & exit /b 1 )

:: Step 5 — Watchlist seed
echo [5/5] Running seed_watchlist.sql ...
sqlcmd -S %SERVER% -E -i "%DB_DIR%\seed_watchlist.sql"
if %errorlevel% neq 0 ( echo [ERROR] Seed failed. & pause & exit /b 1 )

echo.
echo ============================================================
echo  All migrations applied.
echo  Verify in SSMS:
echo    SELECT name FROM sys.tables ORDER BY name
echo  Expected tables: AssetPrices, AssetProviderSymbol,
echo    Alerts, SignalPerformance, Signals, SectorMedianPE,
echo    SystemLogs, Watchlist, ApiUsage,
echo    crypto_metrics, fundamentals
echo ============================================================
echo.
pause
