-- =============================================================================
-- Migration 001: Create AssetProviderSymbol table
-- Additive only — safe to run on existing databases.
-- Run via: python database/migrations/run_migration.py 001
-- (The Python runner handles batches correctly.)
-- =============================================================================

IF OBJECT_ID(N'dbo.AssetProviderSymbol', N'U') IS NULL
    CREATE TABLE dbo.AssetProviderSymbol (
        id               INT           IDENTITY(1,1) PRIMARY KEY,
        watchlist_id     INT           NOT NULL,
        provider_name    NVARCHAR(50)  NOT NULL,
        provider_symbol  NVARCHAR(100) NOT NULL,
        is_primary       BIT           NOT NULL DEFAULT 1,
        notes            NVARCHAR(500) NULL,
        created_at       DATETIME2     NOT NULL DEFAULT GETUTCDATE(),
        updated_at       DATETIME2     NOT NULL DEFAULT GETUTCDATE(),
        CONSTRAINT FK_APS_Watchlist
            FOREIGN KEY (watchlist_id)
            REFERENCES dbo.Watchlist(id)
            ON DELETE CASCADE,
        CONSTRAINT UQ_APS_Watchlist_Provider
            UNIQUE (watchlist_id, provider_name)
    )
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.AssetProviderSymbol')
      AND name      = N'IX_APS_Provider'
)
    CREATE INDEX IX_APS_Provider
        ON dbo.AssetProviderSymbol (provider_name, watchlist_id)
GO
