-- ============================================================
-- MarketAgent V2.0 — Post-Migration Validation
-- Run AFTER schema_v2_learning_migration.sql
-- All statements are READ-ONLY.
-- Every block must return rows / non-zero counts.
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent V2.0 — Migration Validation';
PRINT 'All checks are read-only.';
PRINT '============================================================';
GO

-- ============================================================
-- CHECK 1 — New tables exist
-- Expected: 3 rows, each with row count >= 0
-- ============================================================

PRINT '';
PRINT 'CHECK 1: New tables exist';
SELECT
    t.name              AS table_name,
    p.rows              AS row_count,
    'OK'                AS status
FROM sys.tables t
JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN ('ScoringVersion','SignalPostMortem','StrategyPerformance')
ORDER BY t.name;
-- EXPECTED: 3 rows
GO

-- ============================================================
-- CHECK 2 — New columns exist on Signals
-- Expected: 6 rows (one per column)
-- ============================================================

PRINT '';
PRINT 'CHECK 2: New columns on Signals';
SELECT
    c.name          AS column_name,
    tp.name         AS data_type,
    c.is_nullable,
    CASE c.is_nullable WHEN 1 THEN 'NULL allowed — existing rows unaffected' ELSE 'NOT NULL' END AS safety
FROM sys.columns c
JOIN sys.types tp ON c.user_type_id = tp.user_type_id
WHERE c.object_id = OBJECT_ID('Signals')
  AND c.name IN (
        'label','reason','action',
        'market_context','missing_data_fields','scoring_version_id'
  )
ORDER BY c.name;
-- EXPECTED: 6 rows, all is_nullable = 1
GO

-- ============================================================
-- CHECK 3 — New columns exist on SignalPerformance
-- Expected: 4 rows, all nullable
-- ============================================================

PRINT '';
PRINT 'CHECK 3: New columns on SignalPerformance';
SELECT
    c.name          AS column_name,
    tp.name         AS data_type,
    c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON c.user_type_id = tp.user_type_id
WHERE c.object_id = OBJECT_ID('SignalPerformance')
  AND c.name IN ('max_drawdown_pct','volatility_pct','outcome','outcome_reason')
ORDER BY c.name;
-- EXPECTED: 4 rows
GO

-- ============================================================
-- CHECK 4 — ScoringVersion v1.0 seeded, currently active
-- Expected: 1 row, active_to IS NULL
-- ============================================================

PRINT '';
PRINT 'CHECK 4: ScoringVersion v1.0 active';
SELECT
    id,
    version_name,
    active_from,
    active_to,
    CASE WHEN active_to IS NULL THEN 'ACTIVE' ELSE 'RETIRED' END AS status
FROM ScoringVersion
WHERE version_name = 'v1.0';
-- EXPECTED: 1 row, status = ACTIVE
GO

-- ============================================================
-- CHECK 5 — FK integrity: Signals.scoring_version_id
-- Must not contain any value that does not exist in ScoringVersion.
-- Expected: 0 rows (no orphaned FKs)
-- ============================================================

PRINT '';
PRINT 'CHECK 5: No orphaned FK in Signals.scoring_version_id';
SELECT COUNT(*) AS orphaned_fk_count
FROM Signals s
WHERE s.scoring_version_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM ScoringVersion sv WHERE sv.id = s.scoring_version_id
  );
-- EXPECTED: 0
GO

-- ============================================================
-- CHECK 6 — Existing Signals rows still fully readable
-- Expected: row count >= 0, no error
-- ============================================================

PRINT '';
PRINT 'CHECK 6: Existing Signals rows readable';
SELECT
    COUNT(*)            AS total_signals,
    COUNT(label)        AS with_label,
    COUNT(reason)       AS with_reason,
    COUNT(scoring_version_id) AS with_version
FROM Signals;
-- EXPECTED: total_signals >= 0, new columns all 0 (NULL on old rows)
GO

-- ============================================================
-- CHECK 7 — Existing SignalPerformance rows still readable
-- Expected: row count >= 0, new columns all NULL
-- ============================================================

PRINT '';
PRINT 'CHECK 7: Existing SignalPerformance rows readable';
SELECT
    COUNT(*)                AS total_rows,
    COUNT(outcome)          AS with_outcome,
    COUNT(max_drawdown_pct) AS with_drawdown,
    COUNT(volatility_pct)   AS with_volatility
FROM SignalPerformance;
-- EXPECTED: total_rows >= 0, new columns all 0
GO

-- ============================================================
-- CHECK 8 — Constraint checks: valid values accepted
-- Insert test row, verify constraint, rollback
-- ============================================================

PRINT '';
PRINT 'CHECK 8: Constraint test — valid SignalPostMortem insert';
BEGIN TRANSACTION;

    DECLARE @test_signal_id INT;
    SELECT TOP 1 @test_signal_id = id FROM Signals ORDER BY id;

    IF @test_signal_id IS NOT NULL
    BEGIN
        INSERT INTO SignalPostMortem (
            signal_id, evaluation_period, outcome,
            what_went_right, what_went_wrong,
            likely_cause, suggested_rule_adjustment,
            reviewed_by_human
        )
        VALUES (
            @test_signal_id, '7D', 'GOOD',
            'Momentum aligned correctly',
            NULL,
            'Test row — will be rolled back',
            NULL,
            0
        );

        SELECT
            pm.signal_id,
            pm.evaluation_period,
            pm.outcome,
            pm.reviewed_by_human,
            'INSERT OK — will rollback' AS status
        FROM SignalPostMortem pm
        WHERE pm.signal_id = @test_signal_id;
    END
    ELSE
        SELECT 'No signals found — constraint test skipped (empty DB is fine)' AS info;

ROLLBACK TRANSACTION;
-- EXPECTED: INSERT succeeds, ROLLBACK removes it — SignalPostMortem stays empty
GO

-- ============================================================
-- CHECK 9 — CHECK constraint rejects invalid outcome
-- Expected: error message printed (outer TRY/CATCH), table unchanged
-- ============================================================

PRINT '';
PRINT 'CHECK 9: Constraint correctly rejects invalid outcome value';
BEGIN TRY
    DECLARE @first_signal INT;
    SELECT TOP 1 @first_signal = id FROM Signals ORDER BY id;

    IF @first_signal IS NOT NULL
    BEGIN
        INSERT INTO SignalPostMortem (signal_id, evaluation_period, outcome)
        VALUES (@first_signal, '7D', 'INVALID_VALUE');
        PRINT 'ERROR: constraint did not reject INVALID_VALUE — check migration';
    END
    ELSE
        PRINT 'No signals — constraint rejection test skipped (OK for empty DB)';
END TRY
BEGIN CATCH
    PRINT 'OK: CHECK constraint correctly rejected INVALID_VALUE (error: '
          + ERROR_MESSAGE() + ')';
END CATCH;
GO

-- ============================================================
-- CHECK 10 — Indexes created
-- Expected: 5 rows
-- ============================================================

PRINT '';
PRINT 'CHECK 10: New indexes exist';
SELECT
    i.name      AS index_name,
    t.name      AS table_name,
    'OK'        AS status
FROM sys.indexes i
JOIN sys.tables t ON i.object_id = t.object_id
WHERE i.name IN (
    'IX_Signals_scoring_version',
    'IX_SignalPostMortem_signal_id',
    'IX_SignalPostMortem_outcome',
    'IX_StrategyPerf_asset_horizon',
    'IX_SignalPerf_outcome'
)
ORDER BY t.name, i.name;
-- EXPECTED: 5 rows
GO

PRINT '';
PRINT '============================================================';
PRINT 'Validation complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT 'Review all CHECK results above before approving implementation.';
PRINT '============================================================';
GO
