-- =============================================================================
-- Validation 001: Verify AssetProviderSymbol table and seed data
-- Expected: table exists, 15 rows seeded, 0 active assets missing a symbol.
-- =============================================================================

-- 1. Table exists
IF OBJECT_ID(N'dbo.AssetProviderSymbol', N'U') IS NULL
    RAISERROR('FAIL: AssetProviderSymbol table does not exist.', 16, 1)
ELSE
    PRINT 'PASS: AssetProviderSymbol table exists.';
GO

-- 2. Row count >= 15
DECLARE @cnt INT = (SELECT COUNT(*) FROM dbo.AssetProviderSymbol);
IF @cnt < 15
    RAISERROR('FAIL: Expected >= 15 rows, found %d.', 16, 1, @cnt)
ELSE
    PRINT CONCAT('PASS: AssetProviderSymbol has ', @cnt, ' rows.');
GO

-- 3. No active asset is missing a provider symbol
DECLARE @missing INT = (
    SELECT COUNT(*)
    FROM dbo.Watchlist w
    WHERE w.is_active = 1
      AND NOT EXISTS (
          SELECT 1 FROM dbo.AssetProviderSymbol p
          WHERE p.watchlist_id = w.id
      )
);
IF @missing > 0
    RAISERROR('FAIL: %d active asset(s) have no provider symbol.', 16, 1, @missing)
ELSE
    PRINT CONCAT('PASS: All active assets have a provider symbol (missing=', @missing, ').');
GO

-- 4. Show full mapping for manual review
SELECT
    w.ticker,
    w.asset_type,
    p.provider_name,
    p.provider_symbol,
    p.is_primary,
    p.created_at
FROM dbo.AssetProviderSymbol p
JOIN dbo.Watchlist w ON w.id = p.watchlist_id
ORDER BY w.asset_type, w.ticker;
GO
