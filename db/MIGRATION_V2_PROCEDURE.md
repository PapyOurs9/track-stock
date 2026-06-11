# Migration V2.0 — Procedure & Implementation Order

Status: AWAITING YOUR APPROVAL — do not run until you confirm.

---

## RISK ASSESSMENT

Change type       | Risk level  | Why
------------------|-------------|------------------------------
ALTER Signals     | LOW         | Only adds nullable columns — existing rows unaffected
ALTER SignalPerf  | LOW         | Only adds nullable columns
CREATE new tables | LOW         | No existing tables touched
Seed ScoringVersion | VERY LOW  | Single INSERT, guarded by IF NOT EXISTS
Indexes           | VERY LOW    | Additive only

There is NO:
  - DROP TABLE
  - DROP COLUMN (those are in the rollback only)
  - UPDATE of existing data
  - Modification of constraints on existing columns
  - Change to existing triggers

"LOW risk" does not mean "zero risk".
A failed partial run can leave the schema in an inconsistent state.
This is why backup + rollback exist.

---

## PRE-MIGRATION CHECKLIST (YOU MUST DO THESE)

[ ] 1. Run backup first:
        cd C:\Users\karam\OneDrive\Malik\Claude\MarketAgent
        double-click service\backup_db.bat
        OR: python tests/test_backup_validation.py

[ ] 2. Verify backup file exists and is not empty:
        Check C:\MarketAgent\backups\ for a .bak file created today

[ ] 3. Verify RESTORE VERIFYONLY works (test_backup_validation.py step 2)

[ ] 4. Confirm SQL Server (SQLEXPRESS) is running:
        Get-Service MSSQL$SQLEXPRESS

[ ] 5. Confirm no jobs are running (stop Windows service if active):
        net stop MarketAgentService (if installed)

---

## MIGRATION STEPS

Step 1 — Run the migration:
  sqlcmd -S "localhost\SQLEXPRESS" -E -d MarketAgent -i "db\schema_v2_learning_migration.sql"

Step 2 — Check the output carefully:
  Look for any FAILED or ERROR lines.
  All STEP N: messages should say "Created" or "already exists".
  The verification SELECTs at the end must return rows.

Step 3 — Run validation:
  sqlcmd -S "localhost\SQLEXPRESS" -E -d MarketAgent -i "db\schema_v2_learning_validation.sql"

  Expected results:
    CHECK 1: 3 rows (ScoringVersion, SignalPostMortem, StrategyPerformance)
    CHECK 2: 6 rows on Signals, all nullable
    CHECK 3: 4 rows on SignalPerformance, all nullable
    CHECK 4: 1 row, status = ACTIVE
    CHECK 5: 0 orphaned FKs
    CHECK 6: existing signals readable
    CHECK 7: existing SignalPerformance readable
    CHECK 8: INSERT OK + ROLLBACK (SignalPostMortem stays empty)
    CHECK 9: constraint correctly rejected INVALID_VALUE
    CHECK 10: 5 indexes

Step 4 — Run tests:
  cd C:\Users\karam\OneDrive\Malik\Claude\MarketAgent
  .venv\Scripts\python.exe -m pytest tests/test_learning_layer.py -v

  Expected: all tests PASS (or SKIP if DB empty — that is fine)

Step 5 — Confirm to proceed with Phase 2 (Python code changes).

---

## IF SOMETHING GOES WRONG

Option A — DB still accessible:
  sqlcmd -S "localhost\SQLEXPRESS" -E -d MarketAgent -i "db\schema_v2_learning_rollback.sql"
  Then diagnose and retry migration.

Option B — DB inaccessible or data corrupted:
  Restore from .bak:
  python tests/test_backup_validation.py (step 4 restores to MarketAgent_RestoreTest)
  Then manually rename/replace using SSMS.

---

## IMPLEMENTATION ORDER AFTER MIGRATION APPROVED

Phase 1 (this file) — DB migration    <- YOU ARE HERE
Phase 2 — alert_engine.py             populate new Signal fields (label, reason, market_context, etc.)
Phase 3 — performance_tracker.py      compute drawdown, volatility, outcome
Phase 4 — postmortem_writer.py        deterministic post-mortem rules
Phase 5 — strategy_aggregator.py      weekly StrategyPerformance aggregation
Phase 6 — Scheduler + weekly report   new jobs + extended Telegram format
Phase 7 — Tests                       full test suite from tests/test_learning_layer.py
Phase 8 — V2 (future)                 Claude API post-mortem analysis (requires your approval)

---

## SCORING RULE CHANGE PROTOCOL (MANDATORY)

The system will suggest rule changes in the weekly Telegram report.
To actually change a rule, YOU must:

1. Review the suggestion in Telegram
2. Open scoring_engine.py and make the change manually
3. Open config/thresholds.py and adjust the threshold if needed
4. Run: INSERT INTO ScoringVersion (version_name, active_from, ...) VALUES ('v1.1', ...)
5. Run: UPDATE ScoringVersion SET active_to = GETUTCDATE() WHERE version_name = 'v1.0'

The system NEVER does steps 2-5 automatically.
No code in the codebase should ever call UPDATE ScoringVersion autonomously.

---
