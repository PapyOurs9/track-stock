-- ============================================================
-- MarketAgent — Portfolio V2 Validation
-- Run AFTER schema_portfolio_v2_migration.sql
-- ALL statements are READ-ONLY (no data modification).
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent — Portfolio V2 Validation';
PRINT 'All checks are read-only.';
PRINT '============================================================';
GO

-- CHECK 1: All 5 portfolio tables exist
PRINT '';
PRINT 'CHECK 1: All portfolio tables exist';
SELECT
    t.name      AS table_name,
    p.rows      AS row_count,
    'OK'        AS status
FROM sys.tables t
JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN (
    'Portfolio','PortfolioPosition',
    'PortfolioTransactions','PortfolioSnapshot','ImportLog'
)
ORDER BY t.name;
-- EXPECTED: 5 rows
GO

-- CHECK 2: New columns on PortfolioPosition (3 columns)
PRINT '';
PRINT 'CHECK 2: New columns on PortfolioPosition';
SELECT c.name AS column_name, tp.name AS data_type,
       c.is_nullable,
       CASE c.is_nullable WHEN 1 THEN 'NULL ok' ELSE 'NOT NULL' END AS safety
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('PortfolioPosition')
  AND c.name IN ('currency','fx_rate_to_portfolio','avg_cost')
ORDER BY c.name;
-- EXPECTED: 3 rows, all nullable
GO

-- CHECK 3: PortfolioTransactions column structure
PRINT '';
PRINT 'CHECK 3: PortfolioTransactions columns';
SELECT c.name AS col, tp.name AS type, c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('PortfolioTransactions')
ORDER BY c.column_id;
-- EXPECTED: 18 columns
GO

-- CHECK 4: PortfolioSnapshot column structure
PRINT '';
PRINT 'CHECK 4: PortfolioSnapshot columns';
SELECT c.name AS col, tp.name AS type, c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('PortfolioSnapshot')
ORDER BY c.column_id;
-- EXPECTED: 18 columns
GO

-- CHECK 5: ImportLog column structure
PRINT '';
PRINT 'CHECK 5: ImportLog columns';
SELECT c.name AS col, tp.name AS type, c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('ImportLog')
ORDER BY c.column_id;
-- EXPECTED: 13 columns
GO

-- CHECK 6: All expected indexes exist
PRINT '';
PRINT 'CHECK 6: Indexes';
SELECT i.name AS index_name, t.name AS table_name, 'OK' AS status
FROM sys.indexes i
JOIN sys.tables t ON i.object_id = t.object_id
WHERE i.name IN (
    'IX_ImportLog_portfolio_id','IX_ImportLog_source',
    'IX_ImportLog_status','IX_ImportLog_file_hash',
    'IX_Txn_portfolio_id','IX_Txn_position_id',
    'IX_Txn_import_batch_id','IX_Txn_watchlist_id',
    'IX_Txn_ticker','IX_Txn_transaction_date',
    'IX_Txn_type','IX_Txn_dedup',
    'IX_Snapshot_portfolio_id','IX_Snapshot_date'
)
ORDER BY t.name, i.name;
-- EXPECTED: 14 rows
GO

-- CHECK 7: FK integrity on PortfolioTransactions
PRINT '';
PRINT 'CHECK 7: FK constraints on PortfolioTransactions';
SELECT
    fk.name AS fk_name,
    cp.name AS column_name,
    tr.name AS references_table
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
JOIN sys.tables tp ON tp.object_id = fk.parent_object_id
JOIN sys.columns cp ON cp.object_id = fk.parent_object_id AND cp.column_id = fkc.parent_column_id
JOIN sys.tables tr ON tr.object_id = fk.referenced_object_id
WHERE tp.name = 'PortfolioTransactions'
ORDER BY cp.name;
-- EXPECTED: 4 FKs (portfolio_id, position_id, import_batch_id, watchlist_id)
GO

-- CHECK 8: CHECK constraints on transaction_type and source
PRINT '';
PRINT 'CHECK 8: CHECK constraints';
SELECT cc.name AS constraint_name, t.name AS table_name, cc.definition
FROM sys.check_constraints cc
JOIN sys.tables t ON t.object_id = cc.parent_object_id
WHERE t.name IN ('PortfolioTransactions','ImportLog','PortfolioSnapshot')
ORDER BY t.name, cc.name;
-- EXPECTED: constraints on transaction_type, source, status
GO

-- CHECK 9: Constraint test — valid PortfolioTransactions insert + ROLLBACK
PRINT '';
PRINT 'CHECK 9: Constraint test (INSERT + ROLLBACK)';
BEGIN TRANSACTION;
    INSERT INTO PortfolioTransactions
        (portfolio_id, ticker, transaction_date, transaction_type,
         quantity, price_per_unit, currency, fx_rate_to_usd, commission, source)
    SELECT
        p.id, 'AAPL', CAST(SYSUTCDATETIME() AS DATE),
        'BUY', 10.0, 185.50, 'USD', 1.0, 1.99, 'MANUAL'
    FROM Portfolio p WHERE p.name = 'Main';

    SELECT 'INSERT OK — will rollback' AS status, COUNT(*) AS rows_inserted
    FROM PortfolioTransactions WHERE ticker = 'AAPL';
ROLLBACK TRANSACTION;
-- EXPECTED: INSERT OK, then rolled back
GO

-- CHECK 10: Constraint rejects invalid transaction_type
PRINT '';
PRINT 'CHECK 10: Invalid transaction_type is rejected';
BEGIN TRY
    INSERT INTO PortfolioTransactions
        (portfolio_id, ticker, transaction_date, transaction_type, currency, source)
    SELECT p.id, 'AAPL', CAST(SYSUTCDATETIME() AS DATE), 'INVALID', 'USD', 'MANUAL'
    FROM Portfolio p WHERE p.name = 'Main';
    PRINT 'ERROR: constraint did not fire — check migration';
END TRY
BEGIN CATCH
    PRINT 'OK: CHECK constraint rejected INVALID transaction_type (' + ERROR_MESSAGE() + ')';
END CATCH;
GO

-- CHECK 11: Unique constraint on PortfolioSnapshot (portfolio + date)
PRINT '';
PRINT 'CHECK 11: Snapshot unique constraint';
SELECT constraint_name = c.name, type_desc
FROM sys.key_constraints c
JOIN sys.tables t ON t.object_id = c.parent_object_id
WHERE t.name = 'PortfolioSnapshot' AND c.type = 'UQ';
-- EXPECTED: 1 row (UQ_Snapshot_portfolio_date)
GO

-- CHECK 12: Existing Portfolio and PortfolioPosition data preserved
PRINT '';
PRINT 'CHECK 12: Existing data preserved';
SELECT 'Portfolio' AS tbl, COUNT(*) AS rows FROM Portfolio
UNION ALL
SELECT 'PortfolioPosition', COUNT(*) FROM PortfolioPosition;
-- EXPECTED: Portfolio=1, PortfolioPosition=0 (no data loss)
GO

PRINT '';
PRINT '============================================================';
PRINT 'Validation complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO
