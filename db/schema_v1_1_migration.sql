-- ============================================================
-- MarketAgent V1.1 — Migration Script
-- Run AFTER schema_v1.sql has been applied.
--
-- Changes:
--   1. Add Watchlist.classification column (separate from sector)
--   2. Add Watchlist.country column
--   3. Rename confusing seed data (sector field was overloaded)
--   4. Add SectorMedianPE table (replaces hardcoded values in Python)
--   5. Remove News table (no data source in V1)
--   6. Add composite index on SignalPerformance
--   7. Add SystemLogs purge procedure
-- ============================================================

USE MarketAgent;
GO

-- ============================================================
-- 1. Watchlist — add classification and country columns
-- ============================================================

IF NOT EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Watchlist')
      AND name = 'classification'
)
BEGIN
    ALTER TABLE Watchlist ADD classification VARCHAR(20) NULL
        CONSTRAINT CHK_Watchlist_classification CHECK (
            classification IN (
                'CORE_LONG_TERM', 'GROWTH', 'SPECULATIVE',
                'DEFENSE', 'ENERGY', 'ETF', 'CRYPTO', NULL
            )
        );
    PRINT 'Added column: Watchlist.classification';
END;
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Watchlist')
      AND name = 'country'
)
BEGIN
    ALTER TABLE Watchlist ADD country VARCHAR(5) NULL;
    PRINT 'Added column: Watchlist.country';
END;
GO

CREATE INDEX IX_Watchlist_sector         ON Watchlist (sector);
CREATE INDEX IX_Watchlist_classification ON Watchlist (classification);
GO

-- ============================================================
-- 2. Restore correct sector values and set classification
--    (seed_watchlist.sql had stored classification in sector)
-- ============================================================

-- Stocks — restore true sector, set classification
UPDATE Watchlist SET sector = 'Technology',  classification = 'CORE_LONG_TERM', country = 'NL' WHERE ticker = 'ASML';
UPDATE Watchlist SET sector = 'Technology',  classification = 'CORE_LONG_TERM', country = 'TW' WHERE ticker = 'TSM';
UPDATE Watchlist SET sector = 'Technology',  classification = 'CORE_LONG_TERM', country = 'US' WHERE ticker = 'NVDA';
UPDATE Watchlist SET sector = 'Consumer',    classification = 'CORE_LONG_TERM', country = 'US' WHERE ticker = 'AMZN';
UPDATE Watchlist SET sector = 'Technology',  classification = 'CORE_LONG_TERM', country = 'US' WHERE ticker = 'AVGO';
UPDATE Watchlist SET sector = 'Technology',  classification = 'CORE_LONG_TERM', country = 'US' WHERE ticker = 'ANET';
UPDATE Watchlist SET sector = 'Technology',  classification = 'GROWTH',         country = 'US' WHERE ticker = 'PLTR';
UPDATE Watchlist SET sector = 'Technology',  classification = 'GROWTH',         country = 'US' WHERE ticker = 'NOW';
UPDATE Watchlist SET sector = 'Technology',  classification = 'GROWTH',         country = 'US' WHERE ticker = 'AMD';
UPDATE Watchlist SET sector = 'Technology',  classification = 'GROWTH',         country = 'US' WHERE ticker = 'MRVL';
UPDATE Watchlist SET sector = 'Industrials', classification = 'GROWTH',         country = 'FR' WHERE ticker = 'AIQUY';
UPDATE Watchlist SET sector = 'Industrials', classification = 'GROWTH',         country = 'FR' WHERE ticker = 'SAFRY';
UPDATE Watchlist SET sector = 'Technology',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'RGTI';
UPDATE Watchlist SET sector = 'Technology',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'IONQ';
UPDATE Watchlist SET sector = 'Technology',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'SOUN';
UPDATE Watchlist SET sector = 'Technology',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'SATL';
UPDATE Watchlist SET sector = 'Technology',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'ONDS';
UPDATE Watchlist SET sector = 'Industrials', classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'ACHR';
UPDATE Watchlist SET sector = 'Materials',   classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'ABAT';
UPDATE Watchlist SET sector = 'Healthcare',  classification = 'SPECULATIVE',    country = 'US' WHERE ticker = 'IBRX';
UPDATE Watchlist SET sector = 'Industrials', classification = 'DEFENSE',        country = 'US' WHERE ticker = 'LMT';
UPDATE Watchlist SET sector = 'Industrials', classification = 'DEFENSE',        country = 'US' WHERE ticker = 'NOC';
UPDATE Watchlist SET sector = 'Energy',      classification = 'ENERGY',         country = 'US' WHERE ticker = 'HAL';
UPDATE Watchlist SET sector = 'Energy',      classification = 'ENERGY',         country = 'US' WHERE ticker = 'SLB';
UPDATE Watchlist SET sector = 'Energy',      classification = 'ENERGY',         country = 'CA' WHERE ticker = 'CCJ';
-- ETF
UPDATE Watchlist SET sector = 'Broad Market', classification = 'ETF',           country = 'FR' WHERE ticker = 'PAEEM';
-- Crypto
UPDATE Watchlist SET sector = 'Cryptocurrency', classification = 'CRYPTO',      country = NULL WHERE ticker IN ('BTC-USD','ETH-USD','SOL-USD');
GO

PRINT 'Watchlist sector/classification data corrected.';
GO

-- ============================================================
-- 3. SectorMedianPE — replaces hardcoded values in Python
-- ============================================================

IF OBJECT_ID('SectorMedianPE', 'U') IS NULL
BEGIN
    CREATE TABLE SectorMedianPE (
        sector      VARCHAR(50)   NOT NULL PRIMARY KEY,
        median_pe   DECIMAL(8,2)  NOT NULL,
        source      VARCHAR(30)   NOT NULL DEFAULT 'MANUAL',
        updated_at  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME()
    );
    PRINT 'Created table: SectorMedianPE';
END;
GO

-- Seed sector median P/E values (update quarterly)
MERGE SectorMedianPE AS target
USING (VALUES
    ('Technology',   28.0, 'MANUAL'),
    ('Financials',   14.0, 'MANUAL'),
    ('Energy',       12.0, 'MANUAL'),
    ('Industrials',  20.0, 'MANUAL'),
    ('Healthcare',   22.0, 'MANUAL'),
    ('Consumer',     22.0, 'MANUAL'),
    ('Defense',      20.0, 'MANUAL'),
    ('Materials',    16.0, 'MANUAL'),
    ('Utilities',    18.0, 'MANUAL'),
    ('Broad Market', 21.0, 'MANUAL')
) AS source (sector, median_pe, source_val)
ON target.sector = source.sector
WHEN MATCHED THEN
    UPDATE SET median_pe = source.median_pe, updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED THEN
    INSERT (sector, median_pe, source) VALUES (source.sector, source.median_pe, source_val);
GO

-- ============================================================
-- 4. Remove News table (no data source in V1)
-- ============================================================

IF OBJECT_ID('News', 'U') IS NOT NULL
BEGIN
    DROP TABLE News;
    PRINT 'Dropped table: News (no data source in V1 — will return in V2)';
END;
GO

-- ============================================================
-- 5. Composite index on SignalPerformance
-- ============================================================

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_SignalPerformance_result_date'
)
BEGIN
    CREATE INDEX IX_SignalPerformance_result_date
        ON SignalPerformance (result_label, check_date);
    PRINT 'Created index: IX_SignalPerformance_result_date';
END;
GO

-- ============================================================
-- 6. SystemLogs purge procedure
--    Scheduled via Windows Task Scheduler — not Python.
--    Keeps ERROR/CRITICAL indefinitely; purges DEBUG/INFO after 90 days.
-- ============================================================

IF OBJECT_ID('usp_PurgeOldLogs', 'P') IS NOT NULL
    DROP PROCEDURE usp_PurgeOldLogs;
GO

CREATE PROCEDURE usp_PurgeOldLogs AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @deleted INT;

    DELETE FROM SystemLogs
    WHERE log_level IN ('DEBUG', 'INFO')
      AND log_time < DATEADD(DAY, -90, SYSUTCDATETIME());

    SET @deleted = @@ROWCOUNT;
    PRINT CONCAT('SystemLogs purge: ', @deleted, ' rows deleted.');
END;
GO

-- ============================================================
-- VERIFICATION
-- ============================================================

SELECT
    asset_type,
    sector,
    classification,
    COUNT(*) AS n,
    STRING_AGG(ticker, ', ') WITHIN GROUP (ORDER BY ticker) AS tickers
FROM Watchlist
WHERE is_active = 1
GROUP BY asset_type, sector, classification
ORDER BY asset_type, sector;
GO

SELECT * FROM SectorMedianPE ORDER BY sector;
GO
