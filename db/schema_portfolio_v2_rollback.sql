-- ============================================================
-- MarketAgent — Portfolio Module V2 ROLLBACK
-- !! DEV / TEST ONLY — requires a verified backup first !!
--
-- Drops tables and columns added by schema_portfolio_v2_migration.sql.
-- Does NOT roll back schema_portfolio.sql (Portfolio / PortfolioPosition).
-- Does NOT touch any V2 learning layer tables.
--
-- REVERSE ORDER (respect FK dependencies):
--   Step R1 — DROP PortfolioSnapshot
--   Step R2 — DROP PortfolioTransactions
--   Step R3 — DROP ImportLog
--   Step R4 — DROP columns from PortfolioPosition
--             (currency, fx_rate_to_portfolio, avg_cost)
-- ============================================================

USE MarketAgent;
GO

PRINT '!! ROLLBACK — Portfolio V2 — ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT 'This will permanently destroy all snapshot, transaction, and import data.';
PRINT 'Proceeding...';
GO

-- R1: PortfolioSnapshot
IF OBJECT_ID('PortfolioSnapshot', 'U') IS NOT NULL
BEGIN
    DROP TABLE PortfolioSnapshot;
    PRINT 'R1: Dropped PortfolioSnapshot';
END
ELSE PRINT 'R1: PortfolioSnapshot does not exist — skipped';
GO

-- R2: PortfolioTransactions
IF OBJECT_ID('PortfolioTransactions', 'U') IS NOT NULL
BEGIN
    DROP TABLE PortfolioTransactions;
    PRINT 'R2: Dropped PortfolioTransactions';
END
ELSE PRINT 'R2: PortfolioTransactions does not exist — skipped';
GO

-- R3: ImportLog
IF OBJECT_ID('ImportLog', 'U') IS NOT NULL
BEGIN
    DROP TABLE ImportLog;
    PRINT 'R3: Dropped ImportLog';
END
ELSE PRINT 'R3: ImportLog does not exist — skipped';
GO

-- R4a: DROP currency column from PortfolioPosition
IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'currency')
BEGIN
    ALTER TABLE PortfolioPosition DROP COLUMN currency;
    PRINT 'R4a: Dropped PortfolioPosition.currency';
END
ELSE PRINT 'R4a: currency column does not exist — skipped';
GO

-- R4b: DROP fx_rate_to_portfolio
IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'fx_rate_to_portfolio')
BEGIN
    ALTER TABLE PortfolioPosition DROP COLUMN fx_rate_to_portfolio;
    PRINT 'R4b: Dropped PortfolioPosition.fx_rate_to_portfolio';
END
ELSE PRINT 'R4b: fx_rate_to_portfolio does not exist — skipped';
GO

-- R4c: DROP avg_cost
IF EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'avg_cost')
BEGIN
    ALTER TABLE PortfolioPosition DROP COLUMN avg_cost;
    PRINT 'R4c: Dropped PortfolioPosition.avg_cost';
END
ELSE PRINT 'R4c: avg_cost does not exist — skipped';
GO

PRINT '';
PRINT 'Portfolio V2 rollback complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT 'Portfolio and PortfolioPosition tables are preserved.';
GO
