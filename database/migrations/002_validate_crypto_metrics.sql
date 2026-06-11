-- =============================================================================
-- Validation 002: Verify crypto_metrics table structure
-- =============================================================================

-- 1. Table exists
IF OBJECT_ID(N'dbo.crypto_metrics', N'U') IS NULL
    RAISERROR('FAIL: crypto_metrics table does not exist.', 16, 1)
GO

-- 2. Required columns present
DECLARE @missing NVARCHAR(MAX) = '';
SELECT @missing = @missing + c.COLUMN_NAME + ', '
FROM (VALUES
    ('id'), ('metric_date'), ('fear_greed_index'), ('fear_greed_label'),
    ('btc_dominance'), ('total_market_cap'), ('btc_price'), ('eth_price')
) AS required(col)
LEFT JOIN INFORMATION_SCHEMA.COLUMNS c
    ON  c.TABLE_NAME  = 'crypto_metrics'
    AND c.COLUMN_NAME = required.col
WHERE c.COLUMN_NAME IS NULL;

IF LEN(@missing) > 0
    RAISERROR('FAIL: crypto_metrics missing columns: %s', 16, 1, @missing)
GO

-- 3. UNIQUE constraint on metric_date
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE TABLE_NAME      = 'crypto_metrics'
      AND CONSTRAINT_TYPE = 'UNIQUE'
)
    RAISERROR('FAIL: crypto_metrics has no UNIQUE constraint on metric_date.', 16, 1)
GO

-- 4. Show structure
SELECT
    COLUMN_NAME,
    DATA_TYPE,
    IS_NULLABLE
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_NAME = 'crypto_metrics'
ORDER BY ORDINAL_POSITION
GO
