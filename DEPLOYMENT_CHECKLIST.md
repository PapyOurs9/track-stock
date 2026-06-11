# MarketAgent — Deployment Checklist
# Fresh Server Installation Guide

Version: V1.1  
Platform: Windows 11 / Windows Server 2022  
Service account: local user with Administrator rights  
Advisory use only. No orders are placed. No broker API.

---

## QUICK REFERENCE

```
Project root : C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent
Venv         : <project root>\.venv\Scripts\python.exe
Logs         : <project root>\logs\
DB backups   : C:\MarketAgent\backups\
OneDrive sync: C:\Users\<user>\OneDrive\Malik\Backups\
Service name : MarketAgent
```

---

## PHASE 1 — WINDOWS 11 PREREQUISITES

### 1.1 System requirements

| Item | Minimum |
|---|---|
| OS | Windows 11 Home / Pro / Server 2022 |
| RAM | 4 GB (8 GB recommended) |
| Disk | 20 GB free on C:\ |
| Network | Outbound HTTPS (443) to api.coingecko.com, api.telegram.org, query2.finance.yahoo.com, finnhub.io, api.twelvedata.com |
| OneDrive | Signed in, sync folder accessible |

### 1.2 Enable long path support (required for venv)

Open PowerShell as Administrator:

```powershell
reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f
```

Reboot after applying.

### 1.3 Install Visual C++ Redistributable (required by pyodbc)

Download and install:
- https://aka.ms/vs/17/release/vc_redist.x64.exe

Verify:

```powershell
Get-Item "C:\Windows\System32\msvcp140.dll" | Select-Object Name, VersionInfo
```

Expected: file exists, version 14.x.

---

## PHASE 2 — PYTHON INSTALLATION

### 2.1 Install Python 3.11

Download: https://www.python.org/downloads/release/python-31115/  
Installer: `python-3.11.15-amd64.exe`

Options to enable during install:
- [x] Add Python to PATH
- [x] Install for all users
- [x] pip
- Custom install path: `C:\Python311`

Verify (new PowerShell window):

```powershell
python --version
# Expected: Python 3.11.x

pip --version
# Expected: pip 24.x from C:\Python311\...
```

### 2.2 Clone or copy the project

```powershell
# Option A — copy from OneDrive (existing installation)
robocopy "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent" "C:\MarketAgent" /E /XD .venv __pycache__ logs backups

# Option B — fresh clone (if using git)
git clone <repo-url> C:\MarketAgent
```

All commands below assume project is at:
`C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent`

### 2.3 Create virtual environment

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
python -m venv .venv
```

### 2.4 Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2.5 Verify key packages

```powershell
.\.venv\Scripts\python.exe -c "import sqlalchemy, pyodbc, loguru, apscheduler, requests, yfinance, ta; print('OK')"
# Expected: OK
```

---

## PHASE 3 — SQL SERVER VERIFICATION

### 3.1 Install SQL Server Express (if not present)

Download: https://www.microsoft.com/en-us/sql-server/sql-server-downloads  
Edition: SQL Server 2022 Express  
Instance name: `SQLEXPRESS` (default)

Enable during install:
- [x] Enable TCP/IP protocol
- [x] Windows Authentication mode

### 3.2 Verify SQL Server is running

```powershell
Get-Service -Name "MSSQL`$SQLEXPRESS" | Select-Object Name, Status, StartType
# Expected: Status=Running, StartType=Automatic
```

If stopped:

```powershell
Start-Service -Name "MSSQL`$SQLEXPRESS"
Set-Service  -Name "MSSQL`$SQLEXPRESS" -StartupType Automatic
```

### 3.3 Create the MarketAgent database

Open SQL Server Management Studio (SSMS) or run via sqlcmd:

```sql
IF DB_ID('MarketAgent') IS NULL
    CREATE DATABASE MarketAgent;
GO
```

Via PowerShell:

```powershell
sqlcmd -S localhost\SQLEXPRESS -Q "IF DB_ID('MarketAgent') IS NULL CREATE DATABASE MarketAgent"
```

### 3.4 Verify Windows Authentication access

```powershell
sqlcmd -S localhost\SQLEXPRESS -d MarketAgent -Q "SELECT DB_NAME(), SYSTEM_USER"
# Expected: MarketAgent    <your-username>
```

### 3.5 Verify SQL Server Browser (required for named instances)

```powershell
Get-Service -Name SQLBrowser | Select-Object Name, Status
# Expected: Running
```

If stopped:

```powershell
Start-Service -Name SQLBrowser
Set-Service   -Name SQLBrowser -StartupType Automatic
```

---

## PHASE 4 — ODBC VERIFICATION

### 4.1 Verify ODBC Driver 17 is installed

```powershell
Get-OdbcDriver -Name "ODBC Driver 17 for SQL Server" | Select-Object Name, Platform
# Expected: ODBC Driver 17 for SQL Server    64-bit
```

If missing, download and install:
https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server

Direct link (v17): https://aka.ms/downloadmsodbcsql17

### 4.2 Test ODBC connection from Python

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe -c "
import pyodbc
conn = pyodbc.connect(
    'DRIVER={ODBC Driver 17 for SQL Server};'
    'SERVER=localhost\SQLEXPRESS;'
    'DATABASE=MarketAgent;'
    'Trusted_Connection=yes;'
)
print('ODBC OK — server:', conn.getinfo(pyodbc.SQL_SERVER_NAME))
conn.close()
"
# Expected: ODBC OK — server: ...
```

---

## PHASE 5 — .ENV CONFIGURATION

### 5.1 Create .env from template

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
Copy-Item .env.example .env
```

### 5.2 Edit .env — required values

Open `.env` in any text editor and fill in every REQUIRED field:

```ini
# ── Database ──────────────────────────────────────────────────────────────────
DB_SERVER=localhost\SQLEXPRESS
DB_NAME=MarketAgent
DB_DRIVER=ODBC Driver 17 for SQL Server
DB_USER=                          # leave empty for Windows Authentication
DB_PASSWORD=                      # leave empty for Windows Authentication

# ── Telegram ──────────────────────────────────────────────────────────────────
# REQUIRED. Without these, all alerts are silently skipped.
TELEGRAM_BOT_TOKEN=<your-bot-token>
TELEGRAM_CHAT_ID=<your-chat-id>

# ── External APIs ─────────────────────────────────────────────────────────────
# REQUIRED for crypto collection. Get free key: https://coingecko.com/en/api
COINGECKO_API_KEY=CG-xxxxxxxxxxxxxxxxxxxx
FRED_API_KEY=                     # optional

# ── Scheduler (cron UTC, Mon-Fri) ────────────────────────────────────────────
SCHEDULE_COLLECT=0 8 * * 1-5
SCHEDULE_ANALYZE=30 8 * * 1-5
SCHEDULE_ALERTS=0 9 * * 1-5
SCHEDULE_TRACKING=0 18 * * 1-5
SCHEDULE_WEEKLY_REPORT=0 10 * * 0

# ── Alert thresholds ──────────────────────────────────────────────────────────
CONVICTION_SCORE_THRESHOLD=70
RISK_SCORE_MAX=65
ALERT_COOLDOWN_DAYS=3

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_LEVEL=INFO
LOG_ROTATION=1 day
LOG_RETENTION=30 days

# ── Backup ────────────────────────────────────────────────────────────────────
BACKUP_DIR=C:\MarketAgent\backups
ONEDRIVE_BACKUP_DIR=C:\Users\<user>\OneDrive\Malik\Backups
```

### 5.3 Create backup directory

```powershell
New-Item -ItemType Directory -Force -Path "C:\MarketAgent\backups"
```

### 5.4 Verify .env loads correctly

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe -c "
from config.settings import DB_SERVER, DB_NAME, TELEGRAM_BOT_TOKEN, COINGECKO_API_KEY
print('DB_SERVER          :', DB_SERVER)
print('DB_NAME            :', DB_NAME)
print('TELEGRAM configured:', bool(TELEGRAM_BOT_TOKEN))
print('COINGECKO mode     :', 'DEMO' if COINGECKO_API_KEY else 'KEYLESS')
"
# Expected: all values populated, no empty strings on required fields
```

---

## PHASE 6 — DATABASE MIGRATION ORDER

Run migrations in strict numeric order. Each migration is additive (IF OBJECT_ID IS NULL guards) and safe to re-run.

### 6.1 Pre-migration backup

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe database\migrations\_backup_before_002.py
# Expected: BACKUP DATABASE ... TO DISK ... completed
```

### 6.2 Apply migrations in order

```powershell
# Migration 001 — AssetProviderSymbol table
.\.venv\Scripts\python.exe database\migrations\run_migration.py database\migrations\001_create_asset_provider_symbol.sql

# Migration 002 — crypto_metrics table
.\.venv\Scripts\python.exe database\migrations\run_migration.py database\migrations\002_create_crypto_metrics.sql
```

### 6.3 Validate migrations

```powershell
# Validate 002
sqlcmd -S localhost\SQLEXPRESS -d MarketAgent -i database\migrations\002_validate_crypto_metrics.sql
# Expected: 4 checks pass, column listing printed, no RAISERROR fired
```

### 6.4 Seed provider symbols

```powershell
.\.venv\Scripts\python.exe database\migrations\seed_provider_symbols.py
# Expected: 15 rows upserted (BTC→bitcoin, ETH→ethereum, SOL→solana, NVDA→NVDA, ...)
```

### 6.5 Verify watchlist

```powershell
.\.venv\Scripts\python.exe manage_watchlist.py list
# Expected: Missing symbol: 0
```

---

## PHASE 7 — COINGECKO VALIDATION

### 7.1 Confirm DEMO mode is active

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe -c "
from market_data.coingecko_provider import CoinGeckoProvider
from config.settings import COINGECKO_API_KEY
p = CoinGeckoProvider(api_key=COINGECKO_API_KEY)
# Expected log line: CoinGecko mode: DEMO API KEY
"
```

### 7.2 Live ping test

```powershell
.\.venv\Scripts\python.exe -c "
import requests
key = open('.env').read()
import re
m = re.search(r'COINGECKO_API_KEY=(\S+)', key)
api_key = m.group(1) if m else ''
headers = {'x-cg-demo-api-key': api_key} if api_key else {}
r = requests.get('https://api.coingecko.com/api/v3/ping', headers=headers, timeout=10)
print('Status:', r.status_code, '| Body:', r.json())
"
# Expected: Status: 200 | Body: {'gecko_says': '(V3) To the Moon!'}
```

### 7.3 Run CoinGecko unit tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_coingecko_provider.py -v
# Expected: 28 passed
```

---

## PHASE 8 — TELEGRAM VALIDATION

### 8.1 How to create a Telegram bot

1. Open Telegram, search for `@BotFather`
2. Send `/newbot`
3. Follow prompts — copy the token
4. Paste into `.env` as `TELEGRAM_BOT_TOKEN`

### 8.2 How to get your Chat ID

1. Send any message to your new bot
2. Open in browser:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Find `"chat": {"id": ...}` — copy the number
4. Paste into `.env` as `TELEGRAM_CHAT_ID`

### 8.3 Test delivery

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe main.py --test-telegram
# Expected: INFO - Telegram test message sent successfully (attempt=1)
# Expected: message arrives in Telegram within 5 seconds
```

---

## PHASE 9 — HEALTH CHECK

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe main.py --health
```

Expected output:

```
MarketAgent Health Check
----------------------------------------
Database  [localhost\SQLEXPRESS/MarketAgent]  : [OK]
Telegram  [bot token + chat_id]               : [OK] configured
```

Both lines must show `[OK]` before proceeding.

---

## PHASE 10 — BACKUP VALIDATION

### 10.1 Verify backup directory is writable

```powershell
New-Item -ItemType Directory -Force "C:\MarketAgent\backups"
[IO.File]::WriteAllText("C:\MarketAgent\backups\write_test.txt", "ok")
Get-Item "C:\MarketAgent\backups\write_test.txt"
Remove-Item "C:\MarketAgent\backups\write_test.txt"
# Expected: file created and removed without error
```

### 10.2 Run a manual backup

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe database\migrations\_backup_before_002.py
# Expected: .bak file created in C:\MarketAgent\backups\
```

### 10.3 Verify backup file exists

```powershell
Get-ChildItem "C:\MarketAgent\backups\" -Filter "*.bak" | Sort-Object LastWriteTime -Descending | Select-Object -First 3
# Expected: at least one .bak file dated today
```

---

## PHASE 11 — ONEDRIVE VALIDATION

### 11.1 Verify OneDrive is signed in and syncing

```powershell
# Check OneDrive process is running
Get-Process -Name "OneDrive" -ErrorAction SilentlyContinue | Select-Object Name, Id
# Expected: process listed

# Verify sync folder exists
Test-Path "C:\Users\<user>\OneDrive\Malik\Backups"
# Expected: True
```

If the folder doesn't exist, create it:

```powershell
New-Item -ItemType Directory -Force "C:\Users\<user>\OneDrive\Malik\Backups"
```

### 11.2 Verify .env ONEDRIVE_BACKUP_DIR matches actual path

```powershell
.\.venv\Scripts\python.exe -c "
from config.settings import BACKUP_DIR
import os
print('ONEDRIVE_BACKUP_DIR exists:', os.path.isdir(
    open('.env').read().split('ONEDRIVE_BACKUP_DIR=')[1].split()[0]
))
"
# Expected: True
```

### 11.3 Test write to OneDrive backup folder

```powershell
$onedrive = (Get-Content .env | Select-String "ONEDRIVE_BACKUP_DIR=").ToString().Split("=")[1].Trim()
[IO.File]::WriteAllText("$onedrive\write_test.txt", "ok")
Remove-Item "$onedrive\write_test.txt"
Write-Host "OneDrive backup folder: writable"
```

---

## PHASE 12 — NSSM INSTALLATION (Windows Service)

MarketAgent ships with a native pywin32 service (`service\market_agent_service.py`).  
NSSM is an alternative wrapper — use **one method only**, not both.

### Method A — Native pywin32 service (recommended, no extra tools)

```powershell
# Run as Administrator
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe service\market_agent_service.py install
# Expected: Service installed
```

### Method B — NSSM (alternative, if pywin32 service is problematic)

#### 12.1 Download NSSM

https://nssm.cc/download  
Extract to `C:\tools\nssm\`

Add to PATH:

```powershell
[Environment]::SetEnvironmentVariable(
    "Path",
    $env:Path + ";C:\tools\nssm\win64",
    "Machine"
)
```

Open a new PowerShell window after this.

#### 12.2 Install MarketAgent as NSSM service

```powershell
# Run as Administrator
$project = "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
$python  = "$project\.venv\Scripts\python.exe"

nssm install MarketAgent $python "$project\main.py --service"
nssm set MarketAgent AppDirectory $project
nssm set MarketAgent DisplayName "MarketAgent -- Market Intelligence"
nssm set MarketAgent Description "Market data collection and advisory alerts. No orders placed."
nssm set MarketAgent Start SERVICE_AUTO_START
nssm set MarketAgent AppStdout "$project\logs\service_stdout.log"
nssm set MarketAgent AppStderr "$project\logs\service_stderr.log"
nssm set MarketAgent AppRotateFiles 1
nssm set MarketAgent AppRotateSeconds 86400
nssm set MarketAgent AppRotateBytes 10485760
```

---

## PHASE 13 — SERVICE START

### 13.1 Start (native pywin32)

```powershell
# Run as Administrator
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe service\market_agent_service.py start
# Expected: Service started
```

Or via Windows Services:

```powershell
Start-Service -Name MarketAgent
```

### 13.2 Start (NSSM)

```powershell
nssm start MarketAgent
# Expected: MarketAgent: START: The operation completed successfully.
```

### 13.3 Verify service is running

```powershell
Get-Service -Name MarketAgent | Select-Object Name, Status, StartType
# Expected: Status=Running, StartType=Automatic

# Query via the service script
.\.venv\Scripts\python.exe service\market_agent_service.py status
# Expected: MarketAgent service: RUNNING
```

### 13.4 Verify scheduler is alive (check log)

```powershell
$log = Get-ChildItem "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs" -Filter "market_agent_*.log" |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content $log.FullName -Tail 20
# Expected: "Scheduler thread running." and "MarketAgent service running."
```

### 13.5 Configure automatic restart on failure

```powershell
# Run as Administrator
sc.exe failure MarketAgent reset= 86400 actions= restart/5000/restart/10000/restart/30000
# Restarts after 5s, 10s, 30s on consecutive failures; counter resets after 24h
```

---

## PHASE 14 — SERVICE STOP

### 14.1 Stop (native pywin32)

```powershell
# Run as Administrator
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe service\market_agent_service.py stop
# Expected: Service stopped
```

Or:

```powershell
Stop-Service -Name MarketAgent -Force
```

### 14.2 Stop (NSSM)

```powershell
nssm stop MarketAgent
# Expected: MarketAgent: STOP: The operation completed successfully.
```

### 14.3 Verify stopped

```powershell
Get-Service -Name MarketAgent | Select-Object Name, Status
# Expected: Status=Stopped
```

### 14.4 Uninstall service (if needed)

```powershell
# Native pywin32
.\.venv\Scripts\python.exe service\market_agent_service.py remove

# NSSM
nssm remove MarketAgent confirm
```

---

## PHASE 15 — LOG LOCATIONS

| Log file | Content | Rotation | Retention |
|---|---|---|---|
| `logs\market_agent_YYYY-MM-DD.log` | Full INFO+ detail, all modules | Daily | 30 days |
| `logs\errors.log` | ERROR+ only, with stack traces | Weekly | 90 days |
| `logs\service_stdout.log` | NSSM stdout capture (if NSSM used) | 10 MB / daily | Manual |
| `logs\service_stderr.log` | NSSM stderr capture (if NSSM used) | 10 MB / daily | Manual |
| Windows Event Log | Service start/stop/crash events | System managed | System managed |

### View today's log (PowerShell)

```powershell
$today = Get-Date -Format "yyyy-MM-dd"
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\market_agent_$today.log" -Tail 50
```

### Watch live log stream

```powershell
$today = Get-Date -Format "yyyy-MM-dd"
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\market_agent_$today.log" -Wait -Tail 20
# Ctrl+C to stop
```

### View errors only

```powershell
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\errors.log" -Tail 30
```

### View Windows Event Log entries

```powershell
Get-EventLog -LogName Application -Source "MarketAgent" -Newest 20 |
    Select-Object TimeGenerated, EntryType, Message
```

---

## PHASE 16 — RECOVERY PROCEDURE

Use when the service has stopped unexpectedly or collection is failing.

### Step 1 — Check service state

```powershell
Get-Service -Name MarketAgent | Select-Object Status
.\.venv\Scripts\python.exe service\market_agent_service.py status
```

### Step 2 — Read the last error

```powershell
# Tail the errors log
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\errors.log" -Tail 40

# Tail today's full log
$today = Get-Date -Format "yyyy-MM-dd"
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\market_agent_$today.log" -Tail 60
```

### Step 3 — Test components individually

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"

# Health check
.\.venv\Scripts\python.exe main.py --health

# Manual collect (runs once, exits)
.\.venv\Scripts\python.exe main.py --collect

# Manual analyze (runs once, exits)
.\.venv\Scripts\python.exe main.py --analyze

# Telegram delivery
.\.venv\Scripts\python.exe main.py --test-telegram
```

### Step 4 — Common issues and fixes

| Symptom | Likely cause | Fix |
|---|---|---|
| `DB error: login failed` | Windows Auth not configured | Verify SQL Server instance name, run sqlcmd test in Phase 3.4 |
| `DB error: cannot open database` | DB does not exist | Re-run Phase 3.3 |
| `401 Unauthorized` on CoinGecko | Missing or wrong API key | Check `COINGECKO_API_KEY` in `.env` |
| `429 Too Many Requests` (yfinance) | Weekend / Yahoo rate limit | Normal on Saturday/Sunday — resolves Monday |
| `Telegram: chat not found` | Wrong CHAT_ID | Re-run Phase 8.2 to get correct ID |
| `insufficient price history (0 rows)` | yfinance weekend block | Normal — run `--collect` on a weekday |
| `ODBC Driver not found` | Driver not installed | Re-run Phase 4.1 |
| Service crashes on start | pywin32 not installed in venv | Run `pip install pywin32==306` then `python Scripts/pywin32_postinstall.py -install` |

### Step 5 — Restart service

```powershell
# Run as Administrator
Stop-Service -Name MarketAgent -Force -ErrorAction SilentlyContinue
Start-Service -Name MarketAgent
Get-Service  -Name MarketAgent | Select-Object Status
```

### Step 6 — Confirm recovery

```powershell
# Watch log for scheduler confirmation (30 seconds)
$today = Get-Date -Format "yyyy-MM-dd"
Get-Content "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent\logs\market_agent_$today.log" -Wait -Tail 5
# Expected lines: "Scheduler thread running." and "MarketAgent service running."
# Ctrl+C when confirmed
```

---

## PHASE 17 — ROLLBACK PROCEDURE

Use when a migration or code change causes a regression and must be reverted.

### 17.1 Stop the service before any rollback

```powershell
Stop-Service -Name MarketAgent -Force
Get-Service  -Name MarketAgent | Select-Object Status
# Expected: Stopped
```

### 17.2 Rollback migration 002 (crypto_metrics)

A rollback SQL file ships with the migration:

```powershell
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"

# Verify backup exists before dropping anything
Get-ChildItem "C:\MarketAgent\backups\" -Filter "*.bak" | Sort-Object LastWriteTime -Descending | Select-Object -First 3

# Apply rollback (drops crypto_metrics table)
.\.venv\Scripts\python.exe database\migrations\run_migration.py database\migrations\002_rollback_crypto_metrics.sql

# Verify table is gone
sqlcmd -S localhost\SQLEXPRESS -d MarketAgent -Q "SELECT OBJECT_ID('dbo.crypto_metrics')"
# Expected: NULL
```

### 17.3 Rollback migration 001 (AssetProviderSymbol)

```powershell
sqlcmd -S localhost\SQLEXPRESS -d MarketAgent -Q "
IF OBJECT_ID('dbo.AssetProviderSymbol','U') IS NOT NULL
    DROP TABLE dbo.AssetProviderSymbol
"
```

### 17.4 Restore database from backup file

Use only if data is corrupted. This overwrites all current data.

```powershell
# List available backups
Get-ChildItem "C:\MarketAgent\backups\" -Filter "*.bak" | Sort-Object LastWriteTime -Descending

# Restore — replace <backup_file> with the actual filename
sqlcmd -S localhost\SQLEXPRESS -Q "
RESTORE DATABASE MarketAgent
FROM DISK = 'C:\MarketAgent\backups\<backup_file>.bak'
WITH REPLACE, RECOVERY
"
```

### 17.5 Rollback Python code

If a code change broke production:

```powershell
# Option A — restore from git
git log --oneline -10
git checkout <previous-commit-hash> -- <changed-file.py>

# Option B — restore from OneDrive version history
# Open OneDrive folder in Explorer → right-click file → Version history
```

### 17.6 Restart after rollback

```powershell
# Run as Administrator
Start-Service -Name MarketAgent
Get-Service   -Name MarketAgent | Select-Object Status
# Expected: Running

# Validate health
cd "C:\Users\<user>\OneDrive\Malik\Claude\MarketAgent"
.\.venv\Scripts\python.exe main.py --health
```

---

## DEPLOYMENT SIGN-OFF CHECKLIST

Run through this list in order on a fresh server. Check each box before proceeding.

```
PHASE 1 — PREREQUISITES
[ ] Long path registry key set and system rebooted
[ ] Visual C++ Redistributable 2022 installed
[ ] python --version returns 3.11.x

PHASE 2 — PYTHON
[ ] .venv created and dependencies installed
[ ] import test returns OK

PHASE 3 — SQL SERVER
[ ] MSSQL$SQLEXPRESS service is Running / Automatic
[ ] MarketAgent database exists
[ ] Windows Authentication login works via sqlcmd

PHASE 4 — ODBC
[ ] ODBC Driver 17 for SQL Server listed (64-bit)
[ ] pyodbc connection test returns OK

PHASE 5 — .ENV
[ ] .env created from .env.example
[ ] DB_SERVER, DB_NAME populated
[ ] TELEGRAM_BOT_TOKEN populated
[ ] TELEGRAM_CHAT_ID populated
[ ] COINGECKO_API_KEY populated
[ ] BACKUP_DIR directory created
[ ] ONEDRIVE_BACKUP_DIR path exists and is writable

PHASE 6 — MIGRATIONS
[ ] Pre-migration backup completed and .bak file verified
[ ] Migration 001 applied (AssetProviderSymbol table exists)
[ ] Migration 002 applied (crypto_metrics table exists)
[ ] Migration 002 validation SQL passed (4 checks)
[ ] Migration schema_v1_4_forex applied (FOREX in CHECK constraint)
[ ] Seed data applied (15 rows, Missing symbol: 0)

PHASE 6b — FINNHUB API KEY
[ ] FINNHUB_API_KEY=<your_key> added to .env
[ ] test-symbol FINNHUB AAPL returns close price

PHASE 6c — TWELVEDATA API KEY
[ ] TWELVEDATA_API_KEY=<your_key> added to .env
[ ] test-symbol TWELVEDATA EUR/USD returns close price

PHASE 7 — COINGECKO
[ ] Startup log shows "CoinGecko mode: DEMO API KEY"
[ ] Live ping returns HTTP 200
[ ] 28 unit tests pass

PHASE 8 — TELEGRAM
[ ] --test-telegram delivers message to Telegram app

PHASE 9 — HEALTH
[ ] --health shows Database [OK] and Telegram [OK]

PHASE 10 — BACKUP
[ ] C:\MarketAgent\backups\ is writable
[ ] At least one .bak file created today

PHASE 11 — ONEDRIVE
[ ] OneDrive process is running
[ ] ONEDRIVE_BACKUP_DIR folder exists and is writable

PHASE 12 — SERVICE INSTALL
[ ] Service installed (pywin32 or NSSM — not both)

PHASE 13 — SERVICE START
[ ] Service Status=Running, StartType=Automatic
[ ] Log shows "Scheduler thread running."
[ ] Failure recovery policy set (sc failure)

PHASE 14 — SMOKE TEST
[ ] python main.py --collect completes without exceptions
[ ]   crypto ok=3, failed=0
[ ]   stocks: warnings expected on weekends (normal)
[ ] python main.py --analyze completes without exceptions

SIGN-OFF
[ ] All phases complete
[ ] No ERROR lines in errors.log
[ ] Telegram test message received
[ ] Authorized by: _________________ Date: _________
```

---

## SCHEDULE REFERENCE (UTC)

| Job | Cron | Description |
|---|---|---|
| collect | `0 8 * * 1-5` | 08:00 UTC Mon-Fri — prices + crypto metrics |
| analyze | `30 8 * * 1-5` | 08:30 UTC Mon-Fri — scoring + signal generation |
| alerts | `0 9 * * 1-5` | 09:00 UTC Mon-Fri — Telegram alert dispatch |
| tracking | `0 18 * * 1-5` | 18:00 UTC Mon-Fri — performance tracking + post-mortems |
| weekly_report | `0 10 * * 0` | 10:00 UTC Sunday — weekly summary to Telegram |

To adjust for your timezone, convert local time to UTC before editing cron expressions in `.env`.

---

*MarketAgent is advisory only. No orders are placed. No broker API is connected.*  
*All suggested rule changes require human review and approval before any formula change.*
