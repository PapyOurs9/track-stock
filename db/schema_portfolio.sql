-- ============================================================
-- MarketAgent — Portfolio Module Schema
-- Run AFTER: schema.sql, v1_1, v1_2, v1_3, schema_v2_learning_migration.sql
--
-- SAFETY RULES:
--   - Every change is ADDITIVE (no DROP, no destructive ALTER)
--   - Every CREATE TABLE uses IF OBJECT_ID IS NULL guard
--   - All FK references are to existing tables
--
-- Tables added:
--   1. Portfolio         — top-level portfolio container
--   2. PortfolioPosition — individual positions linked to signals
--
-- SEED: one default "Main" portfolio is created.
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent — Portfolio Module Schema';
PRINT 'Started: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO

-- ============================================================
-- 1. Portfolio
-- ============================================================

IF OBJECT_ID('Portfolio', 'U') IS NULL
BEGIN
    CREATE TABLE Portfolio (
        id              INT             IDENTITY(1,1)   PRIMARY KEY,
        name            VARCHAR(100)    NOT NULL        UNIQUE,
        currency        VARCHAR(5)      NOT NULL        DEFAULT 'USD',
        description     NVARCHAR(500)   NULL,
        is_active       BIT             NOT NULL        DEFAULT 1,
        created_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
        updated_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
    );

    CREATE INDEX IX_Portfolio_is_active ON Portfolio (is_active);

    PRINT 'STEP 1: Created table Portfolio';
END
ELSE
    PRINT 'STEP 1: Portfolio already exists — skipped';
GO

-- ============================================================
-- 2. PortfolioPosition
-- ============================================================

IF OBJECT_ID('PortfolioPosition', 'U') IS NULL
BEGIN
    CREATE TABLE PortfolioPosition (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,
        portfolio_id        INT             NOT NULL
                                REFERENCES Portfolio(id) ON DELETE CASCADE,
        watchlist_id        INT             NOT NULL
                                REFERENCES Watchlist(id),
        signal_id           INT             NULL
                                REFERENCES Signals(id) ON DELETE SET NULL,
        -- ON DELETE SET NULL: closing the signal does not delete the position

        direction           VARCHAR(5)      NOT NULL        DEFAULT 'LONG'
                                CONSTRAINT CHK_Position_direction
                                CHECK (direction IN ('LONG', 'SHORT')),
        status              VARCHAR(10)     NOT NULL        DEFAULT 'OPEN'
                                CONSTRAINT CHK_Position_status
                                CHECK (status IN ('OPEN', 'CLOSED', 'PARTIAL')),

        entry_date          DATE            NOT NULL,
        entry_price         DECIMAL(20,8)   NOT NULL,
        quantity            DECIMAL(20,8)   NOT NULL
                                CONSTRAINT CHK_Position_quantity CHECK (quantity > 0),

        exit_date           DATE            NULL,
        exit_price          DECIMAL(20,8)   NULL,

        stop_loss           DECIMAL(20,8)   NULL,
        take_profit         DECIMAL(20,8)   NULL,

        realized_pnl_pct    DECIMAL(10,4)   NULL,   -- exit vs entry, percent
        realized_pnl_usd    DECIMAL(20,4)   NULL,   -- (exit_price - entry_price) * quantity - fees

        fees                DECIMAL(10,4)   NULL,   -- total fees in portfolio currency
        notes               NVARCHAR(500)   NULL,

        created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
        updated_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
    );

    CREATE INDEX IX_PortPos_portfolio_id  ON PortfolioPosition (portfolio_id);
    CREATE INDEX IX_PortPos_watchlist_id  ON PortfolioPosition (watchlist_id);
    CREATE INDEX IX_PortPos_signal_id     ON PortfolioPosition (signal_id);
    CREATE INDEX IX_PortPos_status        ON PortfolioPosition (status);
    CREATE INDEX IX_PortPos_entry_date    ON PortfolioPosition (entry_date);

    PRINT 'STEP 2: Created table PortfolioPosition';
END
ELSE
    PRINT 'STEP 2: PortfolioPosition already exists — skipped';
GO

-- ============================================================
-- 3. Trigger: auto-update updated_at
-- ============================================================

IF OBJECT_ID('trg_Portfolio_updated_at', 'TR') IS NULL
BEGIN
    EXEC('
    CREATE TRIGGER trg_Portfolio_updated_at
    ON Portfolio AFTER UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        UPDATE Portfolio SET updated_at = SYSUTCDATETIME()
        WHERE id IN (SELECT id FROM inserted);
    END');
    PRINT 'STEP 3a: Created trigger trg_Portfolio_updated_at';
END
ELSE
    PRINT 'STEP 3a: Trigger already exists — skipped';
GO

IF OBJECT_ID('trg_PortfolioPosition_updated_at', 'TR') IS NULL
BEGIN
    EXEC('
    CREATE TRIGGER trg_PortfolioPosition_updated_at
    ON PortfolioPosition AFTER UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        UPDATE PortfolioPosition SET updated_at = SYSUTCDATETIME()
        WHERE id IN (SELECT id FROM inserted);
    END');
    PRINT 'STEP 3b: Created trigger trg_PortfolioPosition_updated_at';
END
ELSE
    PRINT 'STEP 3b: Trigger already exists — skipped';
GO

-- ============================================================
-- 4. Seed: default "Main" portfolio
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM Portfolio WHERE name = 'Main')
BEGIN
    INSERT INTO Portfolio (name, currency, description)
    VALUES ('Main', 'USD', 'Default portfolio — tracks positions linked to MarketAgent signals.');
    PRINT 'STEP 4: Seeded default Portfolio "Main"';
END
ELSE
    PRINT 'STEP 4: Portfolio "Main" already exists — skipped';
GO

-- ============================================================
-- 5. Post-migration verification
-- ============================================================

PRINT '';
PRINT '--- POST-MIGRATION VERIFICATION ---';

SELECT
    t.name      AS table_name,
    p.rows      AS row_count,
    'OK'        AS status
FROM sys.tables t
JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN ('Portfolio', 'PortfolioPosition')
ORDER BY t.name;
GO

SELECT id, name, currency, description, is_active
FROM Portfolio;
GO

PRINT '';
PRINT '============================================================';
PRINT 'Portfolio schema complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO
