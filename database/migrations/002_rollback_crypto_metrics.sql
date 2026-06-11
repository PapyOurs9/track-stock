-- =============================================================================
-- Rollback 002: Drop crypto_metrics table
-- WARNING: Destroys all stored crypto market metrics.
-- =============================================================================

IF OBJECT_ID(N'dbo.crypto_metrics', N'U') IS NOT NULL
    DROP TABLE dbo.crypto_metrics
GO
