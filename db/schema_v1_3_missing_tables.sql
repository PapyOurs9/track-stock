-- ============================================================
-- MarketAgent V1.3 — Missing Tables
-- Run AFTER schema_v1.sql, v1_1_migration.sql, v1_2_provider_symbols.sql
--
-- Tables added:
--   1. fundamentals        — stock/ETF fundamental metrics
--   2. crypto_metrics      — daily global crypto market data
--
-- These tables were referenced in repositories.py and collectors
-- but were never created in schema_v1.sql.
-- ============================================================

USE MarketAgent;
GO

-- ============================================================
-- 1. fundamentals
-- ============================================================

IF OBJECT_ID('fundamentals', 'U') IS NULL
BEGIN
    CREATE TABLE fundamentals (
        id              INT             IDENTITY(1,1)   PRIMARY KEY,
        asset_id        INT             NOT NULL
                            REFERENCES Watchlist(id) ON DELETE CASCADE,
        fetch_date      DATE            NOT NULL,
        pe_ratio        DECIMAL(10,4)   NULL,
        pb_ratio        DECIMAL(10,4)   NULL,
        ev_ebitda       DECIMAL(10,4)   NULL,
        eps             DECIMAL(10,4)   NULL,   -- trailing twelve months EPS
        market_cap      BIGINT          NULL,
        dividend_yield  DECIMAL(8,4)    NULL,
        created_at      DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        updated_at      DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_fundamentals_asset_date UNIQUE (asset_id, fetch_date)
    );

    CREATE INDEX IX_fundamentals_asset_id  ON fundamentals (asset_id);
    CREATE INDEX IX_fundamentals_fetch_date ON fundamentals (fetch_date);

    PRINT 'Created table: fundamentals';
END;
ELSE
    PRINT 'Table fundamentals already exists — skipped.';
GO

CREATE TRIGGER trg_fundamentals_updated_at
ON fundamentals AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE fundamentals
       SET updated_at = SYSUTCDATETIME()
     WHERE id IN (SELECT id FROM inserted);
END;
GO

-- ============================================================
-- 2. crypto_metrics
-- ============================================================

IF OBJECT_ID('crypto_metrics', 'U') IS NULL
BEGIN
    CREATE TABLE crypto_metrics (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,
        metric_date         DATE            NOT NULL        UNIQUE,
        fear_greed_index    TINYINT         NULL
                                CHECK (fear_greed_index BETWEEN 0 AND 100),
        fear_greed_label    VARCHAR(20)     NULL,
        -- 'Extreme Fear','Fear','Neutral','Greed','Extreme Greed'
        btc_dominance       DECIMAL(8,4)    NULL,   -- BTC % of total market cap
        total_market_cap    BIGINT          NULL,   -- USD
        btc_price           DECIMAL(20,2)   NULL,
        eth_price           DECIMAL(20,2)   NULL,
        created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        updated_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
    );

    CREATE INDEX IX_crypto_metrics_date ON crypto_metrics (metric_date);

    PRINT 'Created table: crypto_metrics';
END;
ELSE
    PRINT 'Table crypto_metrics already exists — skipped.';
GO

CREATE TRIGGER trg_crypto_metrics_updated_at
ON crypto_metrics AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE crypto_metrics
       SET updated_at = SYSUTCDATETIME()
     WHERE id IN (SELECT id FROM inserted);
END;
GO

-- ============================================================
-- VERIFICATION
-- ============================================================

SELECT
    t.name      AS table_name,
    p.rows      AS row_count
FROM sys.tables t
JOIN sys.partitions p
    ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN ('fundamentals', 'crypto_metrics', 'Watchlist',
                 'AssetPrices', 'Signals', 'Alerts',
                 'SignalPerformance', 'SystemLogs', 'ApiUsage',
                 'SectorMedianPE', 'AssetProviderSymbol')
ORDER BY t.name;
GO
