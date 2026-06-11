# MarketAgent — Windows Task Scheduler Setup

## Overview

The backup runs via Windows Task Scheduler — completely independent
from the MarketAgent Python application. Even if the Python service crashes,
the backup will still run.

Two scheduled tasks:
- **Daily backup**: every day at 03:00 AM
- **Weekly report**: generated automatically from daily backups

Only one backup type is needed: FULL backup daily.
The script handles retention (14 local, 30 OneDrive) automatically.

---

## Method 1 — PowerShell commands (recommended, fastest)

Run the following in an **Administrator PowerShell** window.

### Create the daily backup task

```powershell
# Run as Administrator
$action  = New-ScheduledTaskAction `
    -Execute "C:\MarketAgent\service\backup_db.bat"

$trigger = New-ScheduledTaskTrigger `
    -Daily `
    -At "03:00AM"

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 5) `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable:$false

$principal = New-ScheduledTaskPrincipal `
    -UserId "SYSTEM" `
    -LogonType ServiceAccount `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName    "MarketAgent_Backup_Daily" `
    -TaskPath    "\MarketAgent\" `
    -Action      $action `
    -Trigger     $trigger `
    -Settings    $settings `
    -Principal   $principal `
    -Description "MarketAgent SQL Server daily backup at 03:00 AM"

Write-Host "Task created: MarketAgent_Backup_Daily"
```

### Verify the task was created

```powershell
Get-ScheduledTask -TaskPath "\MarketAgent\" |
    Select-Object TaskName, State, @{N="NextRun"; E={$_.NextRunTime}}
```

### Run the task immediately (first test)

```powershell
Start-ScheduledTask -TaskPath "\MarketAgent\" -TaskName "MarketAgent_Backup_Daily"

# Wait 30 seconds then check result
Start-Sleep -Seconds 30
$info = Get-ScheduledTaskInfo -TaskPath "\MarketAgent\" -TaskName "MarketAgent_Backup_Daily"
Write-Host "Last run result: $($info.LastTaskResult)"
# 0 = success
```

---

## Method 2 — Task Scheduler GUI (manual)

```
1. Press Win+R → taskschd.msc → OK

2. In the left panel: Task Scheduler Library
   → right-click → New Folder → name it "MarketAgent"

3. Click on the MarketAgent folder
   → right panel: "Create Basic Task"

4. Name: MarketAgent_Backup_Daily
   Description: MarketAgent SQL Server daily backup
   → Next

5. Trigger: Daily
   Start: 03:00:00 AM
   Recur every: 1 day
   → Next

6. Action: Start a program
   Program/script: C:\MarketAgent\service\backup_db.bat
   Start in: C:\MarketAgent\
   → Next

7. Finish → click "Open the Properties dialog" → OK

8. In Properties dialog:
   General tab:
     [x] Run whether user is logged on or not
     [x] Run with highest privileges
     Configure for: Windows 10

   Conditions tab:
     [ ] Start the task only if the computer is on AC power  (UNCHECK)

   Settings tab:
     [x] If the task fails, restart every: 5 minutes
     Attempt to restart up to: 2 times
     [x] If the task is already running, do not start a new instance
```

---

## Verify Backup Is Running Correctly

### Check last backup result

```powershell
# Check Task Scheduler last result
Get-ScheduledTaskInfo -TaskPath "\MarketAgent\" -TaskName "MarketAgent_Backup_Daily" |
    Select-Object LastRunTime, LastTaskResult, NextRunTime

# LastTaskResult: 0 = success, anything else = failure

# Check backup log
Get-Content "C:\MarketAgent\logs\backup.log" -Tail 30

# List backup files
Get-ChildItem "C:\MarketAgent\backups" -Filter "*.bak" |
    Sort-Object LastWriteTime -Descending |
    Select-Object Name, LastWriteTime,
        @{N="Size_MB"; E={[math]::Round($_.Length/1MB,1)}} |
    Format-Table -AutoSize
```

### Check OneDrive sync status

```powershell
# Check files are in OneDrive folder
Get-ChildItem "C:\Users\User\OneDrive\Malik\Claude\MarketAgent\backup" -Filter "*.bak" |
    Sort-Object LastWriteTime -Descending |
    Select-Object Name, LastWriteTime |
    Format-Table -AutoSize
```

---

## Modify the Schedule (if needed)

```powershell
# Change to a different time (e.g., 02:30 AM):
$trigger = New-ScheduledTaskTrigger -Daily -At "02:30AM"
Set-ScheduledTask `
    -TaskPath "\MarketAgent\" `
    -TaskName "MarketAgent_Backup_Daily" `
    -Trigger $trigger
```

---

## Remove the Scheduled Task

```powershell
Unregister-ScheduledTask `
    -TaskPath "\MarketAgent\" `
    -TaskName "MarketAgent_Backup_Daily" `
    -Confirm:$false
```

---

## Backup Retention Summary

| Location | Retention | What gets deleted |
|---|---|---|
| `C:\MarketAgent\backups\` | 14 days | `.bak` files older than 14 days |
| OneDrive backup folder | 30 days | `.bak` files older than 30 days |

The script handles deletion automatically on every run.
No manual cleanup needed.

---

## Backup Log Format

Every backup action is recorded in `C:\MarketAgent\logs\backup.log`:

```
[2026-06-04 03:00:01] [INFO] ============================================================
[2026-06-04 03:00:01] [INFO] MarketAgent backup started
[2026-06-04 03:00:01] [INFO] DB: localhost\MarketAgent
[2026-06-04 03:00:01] [INFO] Backup file: MarketAgent_FULL_20260604_030001.bak
[2026-06-04 03:00:01] [INFO] Running SQL Server BACKUP DATABASE ...
[2026-06-04 03:00:08] [INFO] sqlcmd completed successfully
[2026-06-04 03:00:08] [INFO] Backup verified: MarketAgent_FULL_20260604_030001.bak (42.3 MB)
[2026-06-04 03:00:09] [INFO] OneDrive copy: MarketAgent_FULL_20260604_030001.bak (42.3 MB)
[2026-06-04 03:00:09] [INFO] Local purge: 0 file(s) deleted
[2026-06-04 03:00:09] [INFO] OneDrive purge: 0 file(s) deleted
[2026-06-04 03:00:09] [INFO] Local backups retained: 4
[2026-06-04 03:00:09] [INFO] Backup completed successfully
[2026-06-04 03:00:09] [INFO] ============================================================
```

**WARNING lines** (non-fatal — backup still succeeded locally):
```
[2026-06-04 03:00:09] [WARNING] OneDrive copy FAILED (local backup is safe): ...
[2026-06-04 03:00:09] [WARNING] OneDrive directory not found: ... — skipping cloud copy
```

**ERROR lines** (fatal — backup failed):
```
[2026-06-04 03:00:03] [ERROR] sqlcmd failed (exit 1): ...
[2026-06-04 03:00:03] [ERROR] Backup file not found after sqlcmd: ...
```
