-- ============================================================
-- MarketAgent V2.0 — ROLLBACK Script
--
-- WARNING: FOR DEV/TESTING ONLY.
-- DO NOT run on production without a verified backup.
--
-- This script undoes all changes made by schema_v2_learning_migration.sql.
-- It is safe to run only if:
--   1. You have a .bak file created BEFORE the migration
--   2. You have verified the backup is readable (RESTORE VERIFYONLY)
--   3. No production data was written after the migration
--
-- Rollback order is reverse of migration:
--   Step 1 — Drop SignalPostMortem (FK to Signals)
--   Step 2 — Drop StrategyPerformance (FK to ScoringVersion)
--   Step 3 — Remove columns from SignalPerformance
--   Step 4 — Remove columns from Signals (FK constraint first)
--   Step 5 — Drop ScoringVersion
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent V2.0 — ROLLBACK';
PRINT 'Started: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '*** DEV/TEST ONLY — REQUIRES BACKUP ***';
PRINT '============================================================';
GO

-- ============================================================
-- STEP 1 — Drop SignalPostMortem
-- ============================================================

IF OBJECT_ID('SignalPostMortem', 'U') IS NOT NULL
BEGIN
    DROP TABLE SignalPostMortem;
    PRINT 'ROLLBACK 1: Dropped SignalPostMortem';
END
ELSE PRINT 'ROLLBACK 1: SignalPostMortem not found — skipped';
GO

-- ============================================================
-- STEP 2 — Drop StrategyPerformance
-- ============================================================

IF OBJECT_ID('StrategyPerformance', 'U') IS NOT NULL
BEGIN
    DROP TABLE StrategyPerformance;
    PRINT 'ROLLBACK 2: Dropped StrategyPerformance';
END
ELSE PRINT 'ROLLBACK 2: StrategyPerformance not found — skipped';
GO

-- ============================================================
-- STEP 3 — Remove columns from SignalPerformance
-- ============================================================

-- Drop index first
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_SignalPerf_outcome')
BEGIN
    DROP INDEX IX_SignalPerf_outcome ON SignalPerformance;
    PRINT 'ROLLBACK 3a: Dropped IX_SignalPerf_outcome';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'outcome_reason')
BEGIN
    ALTER TABLE SignalPerformance DROP COLUMN outcome_reason;
    PRINT 'ROLLBACK 3b: Dropped SignalPerformance.outcome_reason';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'outcome')
BEGIN
    ALTER TABLE SignalPerformance DROP CONSTRAINT IF EXISTS CHK_SignalPerf_outcome;
    ALTER TABLE SignalPerformance DROP COLUMN outcome;
    PRINT 'ROLLBACK 3c: Dropped SignalPerformance.outcome';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'volatility_pct')
BEGIN
    ALTER TABLE SignalPerformance DROP COLUMN volatility_pct;
    PRINT 'ROLLBACK 3d: Dropped SignalPerformance.volatility_pct';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'max_drawdown_pct')
BEGIN
    ALTER TABLE SignalPerformance DROP COLUMN max_drawdown_pct;
    PRINT 'ROLLBACK 3e: Dropped SignalPerformance.max_drawdown_pct';
END;
GO

-- ============================================================
-- STEP 4 — Remove columns from Signals
-- FK constraint must be dropped before the column
-- ============================================================

-- Drop index
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Signals_scoring_version')
BEGIN
    DROP INDEX IX_Signals_scoring_version ON Signals;
    PRINT 'ROLLBACK 4a: Dropped IX_Signals_scoring_version';
END;
GO

-- Drop FK constraint before dropping column
IF EXISTS (SELECT 1 FROM sys.foreign_keys
    WHERE name = 'FK_Signals_ScoringVersion')
BEGIN
    ALTER TABLE Signals DROP CONSTRAINT FK_Signals_ScoringVersion;
    PRINT 'ROLLBACK 4b: Dropped FK_Signals_ScoringVersion';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'scoring_version_id')
BEGIN
    ALTER TABLE Signals DROP COLUMN scoring_version_id;
    PRINT 'ROLLBACK 4c: Dropped Signals.scoring_version_id';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'missing_data_fields')
BEGIN
    ALTER TABLE Signals DROP COLUMN missing_data_fields;
    PRINT 'ROLLBACK 4d: Dropped Signals.missing_data_fields';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'market_context')
BEGIN
    ALTER TABLE Signals DROP COLUMN market_context;
    PRINT 'ROLLBACK 4e: Dropped Signals.market_context';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'action')
BEGIN
    ALTER TABLE Signals DROP CONSTRAINT IF EXISTS CHK_Signals_action;
    ALTER TABLE Signals DROP COLUMN action;
    PRINT 'ROLLBACK 4f: Dropped Signals.action';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'reason')
BEGIN
    ALTER TABLE Signals DROP COLUMN reason;
    PRINT 'ROLLBACK 4g: Dropped Signals.reason';
END;
GO

IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'label')
BEGIN
    ALTER TABLE Signals DROP COLUMN label;
    PRINT 'ROLLBACK 4h: Dropped Signals.label';
END;
GO

-- ============================================================
-- STEP 5 — Drop ScoringVersion (no more FKs pointing to it)
-- ============================================================

IF OBJECT_ID('trg_StrategyPerformance_updated_at', 'TR') IS NOT NULL
BEGIN
    DROP TRIGGER trg_StrategyPerformance_updated_at;
    PRINT 'ROLLBACK 5a: Dropped trigger';
END;
GO

IF OBJECT_ID('ScoringVersion', 'U') IS NOT NULL
BEGIN
    DROP TABLE ScoringVersion;
    PRINT 'ROLLBACK 5b: Dropped ScoringVersion';
END
ELSE PRINT 'ROLLBACK 5b: ScoringVersion not found — skipped';
GO

-- ============================================================
-- Verify rollback: confirm V1 tables still intact
-- ============================================================

PRINT '';
PRINT '--- ROLLBACK VERIFICATION ---';
SELECT COUNT(*) AS signals_intact FROM Signals;
SELECT COUNT(*) AS perf_intact     FROM SignalPerformance;
SELECT COUNT(*) AS watchlist_intact FROM Watchlist;
GO

PRINT 'Rollback complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
GO
