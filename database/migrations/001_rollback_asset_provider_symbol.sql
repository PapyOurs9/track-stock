-- =============================================================================
-- Rollback 001: Drop AssetProviderSymbol table
-- WARNING: This destroys all provider symbol mappings.
-- =============================================================================

IF OBJECT_ID(N'dbo.AssetProviderSymbol', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.AssetProviderSymbol;
    PRINT 'AssetProviderSymbol table dropped.';
END
GO
