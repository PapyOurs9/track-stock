# MarketAgent — Windows Server Setup Checklist
### Target: Windows 11 Pro x64 — SQL Server 2019 — Phase 1 Deployment

---

## OVERVIEW

Complete these steps IN ORDER. Do not skip steps.
Each step has a verification command. Do not proceed until verification passes.

```
Step 1  → Install Python 3.11
Step 2  → Install SQL Server 2019
Step 3  → Install ODBC Driver 17
Step 4  → Install SQL Server command-line tools (sqlcmd)
Step 5  → Copy project to C:\MarketAgent
Step 6  → Create Python virtual environment
Step 7  → Create and configure .env
Step 8  → Create database and run migrations
Step 9  → Run pytest (must be 66/66)
Step 10 → Run all integration checks
Step 11 → GO / NO-GO decision for Phase 2
```

---

## STEP 1 — Install Python 3.11

### Download
```
URL: https://www.python.org/downloads/release/python-3119/
File: python-3.11.9-amd64.exe
```

### Install options (IMPORTANT)
```
[x] Add Python to PATH           ← check this before clicking Install
[x] Install for all users        ← recommended for Windows Service
    Installation path: C:\Python311\
```

### Verify
```powershell
python --version
# Expected: Python 3.11.x

python -m pip --version
# Expected: pip 24.x from C:\Python311\...
```

---

## STEP 2 — Install SQL Server 2019

### Option A — Developer Edition (free, full features, not for production)
```
URL: https://www.microsoft.com/en-us/sql-server/sql-server-downloads
    → Click "Download" under "Developer"
File: SQL2019-SSEI-Dev.exe
```

### Option B — Express Edition (free, limited to 10 GB, sufficient for this project)
```
URL: https://www.microsoft.com/en-us/sql-server/sql-server-downloads
    → Click "Download" under "Express"
File: SQL2019-SSEI-Expr.exe
```

### Installation wizard steps
```
1. Run the installer as Administrator
2. Choose: "Basic" installation type
3. Accept the license
4. Installation path: C:\Program Files\Microsoft SQL Server\
5. Click "Install"
6. Wait for completion (~5 minutes)
7. Note the instance name shown at the end — typically: MSSQLSERVER or SQLEXPRESS
```

### After installation — enable TCP/IP
```
1. Open: Start → SQL Server 2019 Configuration Manager
2. Navigate: SQL Server Network Configuration → Protocols for MSSQLSERVER
3. Right-click TCP/IP → Enable
4. Right-click TCP/IP → Properties → IP Addresses tab
5. Scroll to IPAll → TCP Port: 1433
6. Click OK
7. Restart SQL Server service (see Step 4 verification)
```

### Verify SQL Server is running
```powershell
# Check service status
Get-Service -Name "MSSQLSERVER","MSSQL$SQLEXPRESS" -ErrorAction SilentlyContinue |
    Select-Object Name, Status, StartType

# Expected output (Developer):
# Name         Status  StartType
# MSSQLSERVER  Running Automatic

# Expected output (Express):
# Name              Status  StartType
# MSSQL$SQLEXPRESS  Running Automatic

# Start the service if stopped:
Start-Service -Name "MSSQLSERVER"    # Developer
Start-Service -Name "MSSQL$SQLEXPRESS"  # Express

# Set to auto-start on Windows boot:
Set-Service -Name "MSSQLSERVER" -StartupType Automatic
```

### Test SQL Server connection
```powershell
# Using PowerShell .NET SQL connection (no sqlcmd needed yet)
$conn = New-Object System.Data.SqlClient.SqlConnection
$conn.ConnectionString = "Server=localhost;Integrated Security=True;"
try {
    $conn.Open()
    Write-Host "SQL Server: CONNECTED"
    $conn.Close()
} catch {
    Write-Host "SQL Server: FAILED — $_"
}
```

---

## STEP 3 — Install ODBC Driver 17 for SQL Server

> ODBC Driver 17 is required by pyodbc to connect to SQL Server 2019.
> Do NOT use the older "SQL Server" or "SQL Native Client" drivers.

### Download
```
URL: https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server
    → Section: "Download ODBC Driver 17 for SQL Server"
File (64-bit): msodbcsql.msi  (version 17.x)

Direct link:
https://go.microsoft.com/fwlink/?linkid=2187416
```

### Install
```
1. Run msodbcsql.msi as Administrator
2. Accept license
3. Click Next → Next → Finish
4. No reboot required
```

### Verify
```powershell
# List installed ODBC drivers
Get-OdbcDriver | Where-Object { $_.Name -like "*SQL Server*" } |
    Select-Object Name, Platform

# Expected output (must include this line):
# ODBC Driver 17 for SQL Server   64-bit
```

---

## STEP 4 — Install SQL Server Command-Line Tools (sqlcmd)

> Required to run setup_db.bat migration scripts.

### Download
```
URL: https://learn.microsoft.com/en-us/sql/tools/sqlcmd-utility
    → Download "Microsoft Command Line Utilities 15 for SQL Server"
File: MsSqlCmdLnUtils.msi
```

### Install
```
1. Run MsSqlCmdLnUtils.msi as Administrator
2. Accept defaults → Finish
```

### Verify
```powershell
sqlcmd -S localhost -E -Q "SELECT @@VERSION"

# Expected first line:
# Microsoft SQL Server 2019 (RTM)...
```

---

## STEP 5 — Copy Project to C:\MarketAgent

```powershell
# If project is on OneDrive, copy to local path (faster + no sync conflicts)
$src  = "C:\Users\User\OneDrive\Malik\Claude\MarketAgent"
$dest = "C:\MarketAgent"

Copy-Item -Path $src -Destination $dest -Recurse -Force
Write-Host "Project copied to $dest"

# Verify
Test-Path "C:\MarketAgent\main.py"     # must return True
Test-Path "C:\MarketAgent\db\schema.sql"  # must return True
```

---

## STEP 6 — Create Python Virtual Environment

```powershell
cd C:\MarketAgent

# Create venv
python -m venv venv

# Activate
.\venv\Scripts\Activate.ps1

# If execution policy blocks activation:
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# Install dependencies
pip install -r requirements.txt

# Verify key packages
python -c "import yfinance, pandas, sqlalchemy, pyodbc, loguru, requests, ta, pytest; print('All imports OK')"
# Expected: All imports OK
```

---

## STEP 7 — Create and Configure .env

### Create from template
```powershell
cd C:\MarketAgent
Copy-Item .env.example .env
notepad .env
```

### Complete .env template
```ini
# ============================================================
# MarketAgent V1 — Environment Configuration
# Fill in ALL values before running setup_db.bat
# ============================================================

# --- SQL Server ---
# For Developer Edition (default instance):
DB_SERVER=localhost
# For Express Edition:
# DB_SERVER=localhost\SQLEXPRESS

DB_NAME=MarketAgent
DB_DRIVER=ODBC Driver 17 for SQL Server

# Leave DB_USER and DB_PASSWORD empty to use Windows Authentication (recommended)
# Windows Auth works when running as your own Windows user
DB_USER=
DB_PASSWORD=

# --- Telegram ---
# Get these from @BotFather on Telegram:
#   1. Message @BotFather → /newbot → follow instructions → copy token
#   2. Message @userinfobot or start your bot and get the chat_id
TELEGRAM_BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_CHAT_ID=987654321

# --- Data sources ---
# yfinance: no key required
# CoinGecko free tier: no key required (up to 30 calls/min)
COINGECKO_API_KEY=

# FRED API (optional, for macro data in V2)
FRED_API_KEY=

# --- Alert thresholds ---
CONVICTION_SCORE_THRESHOLD=70
RISK_SCORE_MAX=65
ALERT_COOLDOWN_DAYS=3

# --- Logging ---
LOG_LEVEL=INFO
LOG_ROTATION=1 day
LOG_RETENTION=30 days
```

### How to get your Telegram credentials
```
1. Bot Token:
   a. Open Telegram → search for @BotFather
   b. Send: /newbot
   c. Follow prompts (choose name and username)
   d. Copy the token shown (format: 1234567890:ABCdef...)

2. Chat ID:
   a. Start a conversation with YOUR bot (click Start)
   b. Send any message to it
   c. Open in browser:
      https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
   d. Look for "chat":{"id": 123456789}
   e. That number is your TELEGRAM_CHAT_ID
```

### Verify .env is configured
```powershell
cd C:\MarketAgent
.\venv\Scripts\Activate.ps1

python -c "
from dotenv import load_dotenv
import os
load_dotenv()
token = os.getenv('TELEGRAM_BOT_TOKEN','')
chat  = os.getenv('TELEGRAM_CHAT_ID','')
db    = os.getenv('DB_SERVER','')
print(f'DB_SERVER         : {db}')
print(f'TELEGRAM_BOT_TOKEN: {token[:10]}... ({len(token)} chars)')
print(f'TELEGRAM_CHAT_ID  : {chat}')
print('OK' if token and chat and db else 'MISSING VALUES')
"
```

---

## STEP 8 — Create Database and Run Migrations

### 8a — Create the MarketAgent database
```powershell
# Run as Administrator if needed
sqlcmd -S localhost -E -Q "
IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = 'MarketAgent')
    CREATE DATABASE MarketAgent;
SELECT name, state_desc FROM sys.databases WHERE name = 'MarketAgent';
"
# Expected: MarketAgent   ONLINE
```

### 8b — Run all migrations (via setup_db.bat)
```powershell
cd C:\MarketAgent

# Run as Administrator (right-click setup_db.bat → Run as administrator)
# OR from PowerShell:
Start-Process "C:\MarketAgent\service\setup_db.bat" -Verb RunAs

# Expected output (each step should show no errors):
# [1/5] Running schema.sql ...
# [2/5] Running schema_v1_1_migration.sql ...
# [3/5] Running schema_v1_2_provider_symbols.sql ...
# [4/5] Running schema_v1_3_missing_tables.sql ...
# [5/5] Running seed_watchlist.sql ...
# All migrations applied.
```

### 8c — Verify tables were created
```powershell
sqlcmd -S localhost -E -d MarketAgent -Q "
SELECT name FROM sys.tables ORDER BY name;
"

# Expected tables (11 total):
# ApiUsage
# AssetPrices
# AssetProviderSymbol
# Alerts
# SignalPerformance
# Signals
# SectorMedianPE
# SystemLogs
# Watchlist
# crypto_metrics
# fundamentals
```

### 8d — Verify watchlist seed data
```powershell
sqlcmd -S localhost -E -d MarketAgent -Q "
SELECT ticker, asset_type, sector, classification
FROM Watchlist
ORDER BY asset_type, ticker;
"
# Expected: 28 rows (25 stocks/ETFs + 3 cryptos)
```

---

## STEP 9 — Run pytest (must be 66/66 before any integration test)

```powershell
cd C:\MarketAgent
.\venv\Scripts\Activate.ps1

python -m pytest tests/test_phase1.py -v

# Expected final line:
# ======================== 66 passed in X.XXs ========================
```

**If any test fails: STOP. Fix the failure. Rerun. Do not continue.**

---

## STEP 10 — Integration Checks (run in exact order)

### Check 1 — Health check
```powershell
cd C:\MarketAgent
.\venv\Scripts\Activate.ps1
python main.py --health

# Expected:
# MarketAgent Health Check
# ────────────────────────────────────────
# Database  [localhost/MarketAgent]  : ✅ OK
# Telegram  [bot token + chat_id]   : ✅ configured
```

### Check 2 — Telegram test message
```powershell
python main.py --test-telegram

# Expected:
# [loguru] Telegram connection test: SUCCESS.
# You should receive a message on Telegram:
# "✅ MarketAgent — Connection Test"
```

### Check 3 — Test NVDA symbol (yfinance)
```powershell
python manage_watchlist.py test-symbol --provider YFINANCE --symbol NVDA

# Expected:
# [OK] yfinance — NVDA
#      Latest bar : 2025-XX-XX
#      Close price: $XXX.XX
#      Bars fetched: X
# [OK] Symbol is valid.
```

### Check 4 — Test Bitcoin symbol (CoinGecko)
```powershell
python manage_watchlist.py test-symbol --provider COINGECKO --symbol bitcoin

# Expected:
# [OK] CoinGecko — bitcoin
#      Latest bar : 2025-XX-XX
#      Close price: $XX,XXX.XX
#      Bars fetched: X
# [OK] Coin ID is valid.
```

### Check 5 — List watchlist
```powershell
python manage_watchlist.py list

# Expected: table with 28 assets, all showing provider symbols
# No "⚠ NO SYMBOL" entries should appear
```

### Check 6 — Manual price collection
```powershell
python main.py --collect

# Expected (no errors):
# [job_runner] ▶ START collect_once
# Collecting prices for 27 assets...
# NVDA: X price rows stored.
# ...
# bitcoin (bitcoin): X crypto price rows stored.
# [job_runner] ✔ DONE
```

### Check 7 — Manual analysis cycle
```powershell
python main.py --analyze

# Expected (no errors):
# [job_runner] ▶ START analyze_once
# Analysis complete — XX assets scored
# Alert engine complete — triggered=X, skipped=XX, failed=0
# [job_runner] ✔ DONE
```

---

## STEP 11 — TROUBLESHOOTING

---

### ❌ SQL Server not found / cannot connect

**Symptom:** `pyodbc.OperationalError: ('08001', ...)`

**Cause 1 — Service not running**
```powershell
# Check and start the service
Get-Service -Name "MSSQLSERVER","MSSQL$SQLEXPRESS" |
    Select-Object Name, Status

Start-Service "MSSQLSERVER"   # or MSSQL$SQLEXPRESS for Express
```

**Cause 2 — Wrong server name in .env**
```ini
# Developer Edition (default instance):
DB_SERVER=localhost

# Express Edition (named instance):
DB_SERVER=localhost\SQLEXPRESS

# Named instance other:
DB_SERVER=.\INSTANCENAME
```

**Cause 3 — TCP/IP not enabled**
```
1. Start → SQL Server 2019 Configuration Manager
2. SQL Server Network Configuration
3. Protocols for MSSQLSERVER → TCP/IP → Enable
4. Restart SQL Server service
```

**Cause 4 — Firewall blocking port 1433**
```powershell
# Allow SQL Server through Windows Firewall
New-NetFirewallRule -DisplayName "SQL Server 1433" `
    -Direction Inbound -Protocol TCP -LocalPort 1433 -Action Allow
```

---

### ❌ ODBC Driver missing

**Symptom:** `pyodbc.InterfaceError: ('IM002', ...No suitable driver found...)`

**Verify installed drivers:**
```powershell
Get-OdbcDriver | Where-Object { $_.Name -like "*SQL*" } | Select-Object Name, Platform
```

**Fix:** Install ODBC Driver 17 (Step 3 above). Then verify the `.env` entry:
```ini
DB_DRIVER=ODBC Driver 17 for SQL Server
```

**Common mistake:** Copy-pasting "ODBC Driver 17 for SQL Server" with non-breaking spaces.
Re-type it manually in .env to avoid hidden characters.

---

### ❌ Login failed

**Symptom:** `pyodbc.ProgrammingError: ('42000', "...Login failed for user...")`

**Cause 1 — Windows Auth not working (blank DB_USER)**
```powershell
# Verify you can connect with Windows Auth via sqlcmd:
sqlcmd -S localhost -E -Q "SELECT SYSTEM_USER"
# If this fails, your Windows account isn't a SQL Server login

# Fix: add your Windows account as a SQL Server admin
# Run sqlcmd as a different admin, or during SQL Server install
# choose "Add Current User" in the Authentication section
```

**Cause 2 — SQL Auth but SA account disabled**
```powershell
# Enable Mixed Mode authentication and SA account:
# 1. In SSMS: right-click server → Properties → Security
#    → SQL Server and Windows Authentication mode
# 2. Enable SA account:
sqlcmd -S localhost -E -Q "
ALTER LOGIN sa ENABLE;
ALTER LOGIN sa WITH PASSWORD = 'YourStrongPassword123!';
"
# Then update .env:
# DB_USER=sa
# DB_PASSWORD=YourStrongPassword123!
```

---

### ❌ Telegram token invalid

**Symptom:** `requests.exceptions.HTTPError: 401 Client Error: Unauthorized`

**Verify token:**
```powershell
$token = "YOUR_TOKEN_HERE"
Invoke-RestMethod "https://api.telegram.org/bot$token/getMe"
# Should return bot info if token is valid
```

**Common causes:**
```
- Extra spaces in .env around the token
- Token copied with line break
- Bot was deleted from BotFather (create a new one)
- Token contains a colon followed by wrong text
```

**Get a new token:**
```
1. Telegram → @BotFather → /mybots
2. Select your bot → API Token → Revoke current token
3. Copy new token to .env
```

---

### ❌ Invalid chat_id

**Symptom:** `requests.exceptions.HTTPError: 400 Bad Request: chat not found`

**Find your chat_id:**
```powershell
$token = "YOUR_TOKEN_HERE"
# First send any message to your bot on Telegram, then:
$updates = Invoke-RestMethod "https://api.telegram.org/bot$token/getUpdates"
$updates.result | ForEach-Object {
    Write-Host "chat_id: $($_.message.chat.id)  from: $($_.message.from.username)"
}
```

**Common causes:**
```
- Bot never received a message (must send /start first)
- Using a group chat_id but bot not added to group
- Negative sign missing for group/channel chat_id (groups have negative IDs: -1001234567890)
```

---

### ❌ yfinance returns empty data or fails

**Symptom:** `[WARN] NVDA: OHLCV fetch failed` or empty DataFrame

**Test manually:**
```powershell
cd C:\MarketAgent
.\venv\Scripts\Activate.ps1

python -c "
import yfinance as yf
df = yf.download('NVDA', period='5d', progress=False)
print(df.tail())
print(f'Rows: {len(df)}')
"
```

**Common causes:**
```
1. No internet connection
   Test: Invoke-WebRequest https://finance.yahoo.com -UseBasicParsing

2. Yahoo Finance rate limit (too many requests)
   Wait 60 seconds and retry

3. Ticker format wrong for non-US stocks
   Use: ASML.AS (Amsterdam), AI.PA (Paris), SAP.DE (Frankfurt)
   Test: python manage_watchlist.py test-symbol --provider YFINANCE --symbol ASML.AS

4. yfinance version too old
   pip install --upgrade yfinance
```

---

### ❌ CoinGecko returns 429 or fails

**Symptom:** `[WARN] bitcoin: crypto OHLCV failed — CoinGecko retries exhausted: HTTP 429`

**Test manually:**
```powershell
Invoke-RestMethod "https://api.coingecko.com/api/v3/ping"
# Expected: {"gecko_says":"(V3) To the Moon!"}
```

**Common causes:**
```
1. Free tier rate limit (30 calls/min)
   The 15-min collection job calls CoinGecko 3 times (BTC+ETH+SOL) — well within limit
   If still rate-limited, wait 60 seconds

2. IP temporarily blocked
   Solution: get a free CoinGecko API key at https://www.coingecko.com/en/api
   Add to .env: COINGECKO_API_KEY=your_key_here

3. CoinGecko API down
   Check: https://status.coingecko.com/
```

---

## STEP 11 — Configure and Test Backup

### 11a — Create the OneDrive backup folder
```powershell
# Create the OneDrive backup folder (first time only)
New-Item -ItemType Directory -Force `
    -Path "C:\Users\User\OneDrive\Malik\Claude\MarketAgent\backup"
```

### 11b — Update .env backup paths
```ini
# Add these lines to C:\MarketAgent\.env:
BACKUP_DIR=C:\MarketAgent\backups
ONEDRIVE_BACKUP_DIR=C:\Users\User\OneDrive\Malik\Claude\MarketAgent\backup
BACKUP_RETENTION_LOCAL_DAYS=14
BACKUP_RETENTION_ONEDRIVE_DAYS=30
```

### 11c — Run first manual backup (test)
```powershell
# Run as Administrator (right-click → Run as administrator)
C:\MarketAgent\service\backup_db.bat

# Expected output:
# [2026-XX-XX 03:00:01] [INFO] Backup file: MarketAgent_FULL_YYYYMMDD_HHMMSS.bak
# [2026-XX-XX 03:00:08] [INFO] Backup verified: ... (XX.X MB)
# [2026-XX-XX 03:00:09] [INFO] OneDrive copy: ... (XX.X MB)
# [2026-XX-XX 03:00:09] [INFO] Backup completed successfully
# [OK] Backup completed successfully.

# Verify file exists locally
Get-ChildItem "C:\MarketAgent\backups" -Filter "*.bak" | Select-Object Name, LastWriteTime

# Verify file exists in OneDrive
Get-ChildItem "C:\Users\User\OneDrive\Malik\Claude\MarketAgent\backup" -Filter "*.bak" |
    Select-Object Name, LastWriteTime
```

### 11d — Schedule daily backup via Task Scheduler
```powershell
# Run as Administrator
$action  = New-ScheduledTaskAction -Execute "C:\MarketAgent\service\backup_db.bat"
$trigger = New-ScheduledTaskTrigger -Daily -At "03:00AM"
$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 5) `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable:$false
$principal = New-ScheduledTaskPrincipal `
    -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask `
    -TaskName "MarketAgent_Backup_Daily" -TaskPath "\MarketAgent\" `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description "MarketAgent SQL Server daily backup at 03:00 AM"

# Verify task was created
Get-ScheduledTask -TaskPath "\MarketAgent\" |
    Select-Object TaskName, State, @{N="NextRun"; E={$_.NextRunTime}}
```

Full Task Scheduler documentation: `service\TASK_SCHEDULER_SETUP.md`

---

## STEP 12 — Final GO / NO-GO Checklist for Phase 2

Run each check. All must be ✅ before Phase 2 (Portfolio module) begins.

```
□ [ ] Python 3.11+ installed and in PATH
      python --version → Python 3.11.x

□ [ ] SQL Server 2019 service running
      Get-Service MSSQLSERVER → Status: Running

□ [ ] ODBC Driver 17 for SQL Server installed
      Get-OdbcDriver → "ODBC Driver 17 for SQL Server  64-bit"

□ [ ] sqlcmd available
      sqlcmd -S localhost -E -Q "SELECT 1" → returns 1

□ [ ] Project at C:\MarketAgent with venv
      Test-Path C:\MarketAgent\venv\Scripts\python.exe → True

□ [ ] requirements.txt fully installed
      python -c "import yfinance,pandas,sqlalchemy,pyodbc,loguru,ta,pytest"

□ [ ] .env configured (DB + Telegram)
      python main.py --health → both ✅

□ [ ] Database created with all 11 tables
      sqlcmd → SELECT COUNT(*) FROM sys.tables → 11

□ [ ] Watchlist has 28 assets
      sqlcmd → SELECT COUNT(*) FROM Watchlist → 28

□ [ ] AssetProviderSymbol has 28 rows
      sqlcmd → SELECT COUNT(*) FROM AssetProviderSymbol → 28

□ [ ] pytest 66/66 passed
      python -m pytest tests/test_phase1.py → 66 passed

□ [ ] Telegram test message received on phone
      python main.py --test-telegram → message appears in Telegram

□ [ ] One stock fetch succeeds (NVDA)
      manage_watchlist.py test-symbol --provider YFINANCE --symbol NVDA → [OK]

□ [ ] One crypto fetch succeeds (bitcoin)
      manage_watchlist.py test-symbol --provider COINGECKO --symbol bitcoin → [OK]

□ [ ] Full collect cycle succeeds
      python main.py --collect → no FAILED lines in output

□ [ ] Full collect cycle succeeds
      python main.py --collect → no FAILED lines in output

□ [ ] Full analysis cycle succeeds
      python main.py --analyze → failed=0 in output

□ [ ] Backup runs successfully
      C:\MarketAgent\service\backup_db.bat → [OK] Backup completed successfully.

□ [ ] Backup file exists locally
      Get-ChildItem C:\MarketAgent\backups -Filter *.bak → at least 1 file

□ [ ] Backup file copied to OneDrive
      Get-ChildItem ...\MarketAgent\backup -Filter *.bak → at least 1 file

□ [ ] Backup scheduled in Task Scheduler
      Get-ScheduledTask -TaskPath "\MarketAgent\" → State: Ready
```

**When ALL 19 boxes are checked: Phase 2 is authorized.**

---

## Quick Reference — All Commands in Order

```powershell
# ── After installing Python, SQL Server, ODBC Driver 17 ──────────────

# 1. Copy project
Copy-Item "C:\Users\User\OneDrive\Malik\Claude\MarketAgent" "C:\MarketAgent" -Recurse -Force
cd C:\MarketAgent

# 2. Setup Python environment
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. Configure credentials
Copy-Item .env.example .env
notepad .env    # fill in DB_SERVER, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

# 4. Create database
sqlcmd -S localhost -E -Q "CREATE DATABASE MarketAgent"

# 5. Run all migrations
service\setup_db.bat

# 6. Run unit tests (must be 66/66)
python -m pytest tests/test_phase1.py -v

# 7. Integration checks
python main.py --health
python main.py --test-telegram
python manage_watchlist.py test-symbol --provider YFINANCE  --symbol NVDA
python manage_watchlist.py test-symbol --provider COINGECKO --symbol bitcoin
python manage_watchlist.py list
python main.py --collect
python main.py --analyze
```
