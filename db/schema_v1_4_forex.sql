-- schema_v1_4_forex.sql
-- Migration: add FOREX as valid asset_type in Watchlist.
-- Run once on each environment (local, server).
-- Safe to run multiple times (idempotent via conditional DROP).

-- ── Step 1: Drop the old CHECK constraint on asset_type ──────────────────────
-- SQL Server generates a system name for unnamed constraints.
-- We find and drop it dynamically.

DECLARE @ConstraintName NVARCHAR(200);

SELECT @ConstraintName = cc.name
FROM   sys.check_constraints cc
JOIN   sys.columns             c  ON cc.parent_object_id = c.object_id
                                  AND cc.parent_column_id = c.column_id
WHERE  cc.parent_object_id = OBJECT_ID('Watchlist')
  AND  c.name = 'asset_type';

IF @ConstraintName IS NOT NULL
BEGIN
    EXEC('ALTER TABLE Watchlist DROP CONSTRAINT [' + @ConstraintName + ']');
    PRINT 'Dropped old asset_type constraint: ' + @ConstraintName;
END
ELSE
BEGIN
    PRINT 'No asset_type constraint found — skipping drop.';
END;

-- ── Step 2: Add new constraint including FOREX ────────────────────────────────
-- Drop by known name first in case we already ran this migration once.
IF EXISTS (
    SELECT 1 FROM sys.check_constraints
    WHERE  name = 'CK_Watchlist_asset_type'
)
BEGIN
    ALTER TABLE Watchlist DROP CONSTRAINT CK_Watchlist_asset_type;
    PRINT 'Dropped previous CK_Watchlist_asset_type.';
END;

ALTER TABLE Watchlist
ADD CONSTRAINT CK_Watchlist_asset_type
CHECK (asset_type IN ('STOCK', 'ETF', 'CRYPTO', 'FOREX'));

PRINT 'Added CK_Watchlist_asset_type with FOREX support.';

-- ── Step 3: Add to ApiUsage allowed api_name values ──────────────────────────
-- ApiUsage.api_name is VARCHAR(50) with no CHECK constraint — no change needed.

PRINT 'Migration schema_v1_4_forex complete.';
