# MarketAgent — Database Restore Procedure

**Use this document if:**
- SQL Server data is lost or corrupted
- You are migrating to a new server
- You need to roll back to a previous state

---

## Before You Start

```
STOP the MarketAgent Windows Service before any restore.
Restoring to a live database will disconnect active connections.
```

```powershell
# Stop the service
Stop-Service -Name "MarketAgent" -ErrorAction SilentlyContinue
# Verify it stopped
Get-Service -Name "MarketAgent" | Select-Object Status
```

---

## Step 1 — Locate the Backup File

### Check local backups
```powershell
Get-ChildItem "C:\MarketAgent\backups" -Filter "*.bak" |
    Sort-Object LastWriteTime -Descending |
    Select-Object Name, LastWriteTime,
        @{N="Size_MB"; E={[math]::Round($_.Length/1MB,1)}} |
    Format-Table -AutoSize
```

### Check OneDrive backups (if local is unavailable)
```powershell
Get-ChildItem "C:\Users\User\OneDrive\Malik\Claude\MarketAgent\backup" -Filter "*.bak" |
    Sort-Object LastWriteTime -Descending |
    Select-Object Name, LastWriteTime,
        @{N="Size_MB"; E={[math]::Round($_.Length/1MB,1)}} |
    Format-Table -AutoSize
```

**Choose the most recent backup before the problem occurred.**

---

## Step 2 — Verify the Backup File Integrity

```powershell
$backupFile = "C:\MarketAgent\backups\MarketAgent_FULL_YYYYMMDD_HHMMSS.bak"
# Replace with actual filename

sqlcmd -S localhost -E -Q "
RESTORE VERIFYONLY
FROM DISK = N'$backupFile'
WITH NOUNLOAD, NOREWIND;
"
# Expected: The backup set on file 1 is valid.
```

---

## Step 3 — Check Which Files Are in the Backup

```powershell
$backupFile = "C:\MarketAgent\backups\MarketAgent_FULL_YYYYMMDD_HHMMSS.bak"

sqlcmd -S localhost -E -Q "
RESTORE FILELISTONLY
FROM DISK = N'$backupFile';
"
# Note the LogicalName and PhysicalName for each file
# Typically: MarketAgent (data) and MarketAgent_log (log)
```

---

## Step 4 — Restore the Database

### Option A — Restore over existing database (in-place recovery)

```powershell
$backupFile = "C:\MarketAgent\backups\MarketAgent_FULL_YYYYMMDD_HHMMSS.bak"

sqlcmd -S localhost -E -Q "
-- Kill active connections first
ALTER DATABASE MarketAgent SET SINGLE_USER WITH ROLLBACK IMMEDIATE;

-- Restore
RESTORE DATABASE MarketAgent
FROM DISK = N'$backupFile'
WITH REPLACE,
     RECOVERY,
     STATS = 10;

-- Re-enable multi-user access
ALTER DATABASE MarketAgent SET MULTI_USER;
"
```

### Option B — Restore to a NEW database (safe — keeps current DB intact)

```powershell
$backupFile = "C:\MarketAgent\backups\MarketAgent_FULL_YYYYMMDD_HHMMSS.bak"

# First check physical file paths from Step 3, then adjust MOVE paths:
sqlcmd -S localhost -E -Q "
RESTORE DATABASE MarketAgent_Restored
FROM DISK = N'$backupFile'
WITH MOVE N'MarketAgent'     TO N'C:\Program Files\Microsoft SQL Server\MSSQL15.MSSQLSERVER\MSSQL\DATA\MarketAgent_Restored.mdf',
     MOVE N'MarketAgent_log' TO N'C:\Program Files\Microsoft SQL Server\MSSQL15.MSSQLSERVER\MSSQL\DATA\MarketAgent_Restored_log.ldf',
     RECOVERY,
     STATS = 10;
"
# Inspect the restored DB, then rename or swap if satisfied
```

---

## Step 5 — Verify the Restore

```powershell
# Check row counts in key tables
sqlcmd -S localhost -E -d MarketAgent -Q "
SELECT
    'Watchlist'            AS tbl, COUNT(*) AS rows FROM Watchlist
UNION ALL SELECT 'AssetPrices',      COUNT(*) FROM AssetPrices
UNION ALL SELECT 'Signals',          COUNT(*) FROM Signals
UNION ALL SELECT 'Alerts',           COUNT(*) FROM Alerts
UNION ALL SELECT 'AssetProviderSymbol', COUNT(*) FROM AssetProviderSymbol
UNION ALL SELECT 'crypto_metrics',   COUNT(*) FROM crypto_metrics
UNION ALL SELECT 'fundamentals',     COUNT(*) FROM fundamentals
ORDER BY tbl;
"
# Verify row counts are reasonable (not all zeros)
```

---

## Step 6 — Restart the Service

```powershell
Start-Service -Name "MarketAgent"
Get-Service -Name "MarketAgent" | Select-Object Status
# Expected: Running

# Verify application health
cd C:\MarketAgent
.\venv\Scripts\Activate.ps1
python main.py --health
# Expected: Database ✅ OK, Telegram ✅ configured
```

---

## Step 7 — Confirm Backup System Is Still Working

```powershell
# Run a test backup immediately after restore
C:\MarketAgent\service\backup_db.bat

# Check the log
Get-Content "C:\MarketAgent\logs\backup.log" -Tail 20
```

---

## Troubleshooting During Restore

### Error: "exclusive access could not be obtained"
```powershell
# Kill all active connections
sqlcmd -S localhost -E -Q "
ALTER DATABASE MarketAgent SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
"
# Then retry the RESTORE command
```

### Error: "The file ... cannot be overwritten"
```powershell
# Use WITH REPLACE in the RESTORE command — already included in Option A above
```

### Error: "Operating system error 5 (Access is denied)"
```powershell
# SQL Server service account cannot write to target path
# Grant permissions to the SQL Server service account:
$sqlServiceAccount = (Get-WmiObject Win32_Service -Filter "Name='MSSQLSERVER'").StartName
icacls "C:\Program Files\Microsoft SQL Server" /grant "$sqlServiceAccount:(OI)(CI)F"
```

### Backup file from OneDrive not yet synced
```
Wait for OneDrive sync to complete.
Look for the blue sync icon in the system tray → wait until it turns to a green checkmark.
Then retry the restore.
```

---

## Restore Decision Tree

```
Problem detected
       │
       ▼
Is SQL Server service running?
   NO → Start-Service MSSQLSERVER → retry normal operation
  YES ↓
       │
       ▼
Is data missing/corrupted?
   NO → Try python main.py --health
  YES ↓
       │
       ▼
Stop MarketAgent service
       │
       ▼
List backups → choose most recent before incident
       │
       ▼
Verify backup (Step 2) → valid?
   NO → try previous backup
  YES ↓
       │
       ▼
Restore (Step 4 — Option A or B)
       │
       ▼
Verify row counts (Step 5)
       │
       ▼
Restart service → python main.py --health
       │
       ▼
Run manual analysis: python main.py --collect && python main.py --analyze
       │
       ▼
RESOLVED
```
