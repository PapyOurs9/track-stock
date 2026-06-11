-- =============================================================================
-- Migration 002: Create crypto_metrics table
-- Additive only — safe to run on existing databases.
--
-- Columns derived from database/repositories.py upsert_crypto_metrics()
-- and database/models.py CryptoMetrics dataclass.
--
-- Columns referenced by repositories:
--   id, metric_date, fear_greed_index, fear_greed_label,
--   btc_dominance, total_market_cap, btc_price, eth_price
-- =============================================================================

IF OBJECT_ID(N'dbo.crypto_metrics', N'U') IS NULL
    CREATE TABLE dbo.crypto_metrics (
        id                INT            IDENTITY(1,1) PRIMARY KEY,
        metric_date       DATE           NOT NULL,
        fear_greed_index  INT            NULL,
        fear_greed_label  NVARCHAR(50)   NULL,
        btc_dominance     FLOAT          NULL,
        total_market_cap  BIGINT         NULL,
        btc_price         FLOAT          NULL,
        eth_price         FLOAT          NULL,
        created_at        DATETIME2      NOT NULL DEFAULT GETUTCDATE(),
        updated_at        DATETIME2      NOT NULL DEFAULT GETUTCDATE(),

        CONSTRAINT UQ_crypto_metrics_date UNIQUE (metric_date)
    )
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.crypto_metrics')
      AND name      = N'IX_crypto_metrics_date'
)
    CREATE INDEX IX_crypto_metrics_date
        ON dbo.crypto_metrics (metric_date DESC)
GO
