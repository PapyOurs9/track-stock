-- ============================================================
-- MarketAgent — Portfolio Module V2 Migration
-- Run AFTER: schema_portfolio.sql (Portfolio + PortfolioPosition must exist)
--
-- SAFETY RULES:
--   - Every change is ADDITIVE ONLY
--   - Every ALTER uses IF NOT EXISTS guard
--   - Every CREATE TABLE uses IF OBJECT_ID IS NULL guard
--   - All nullable — existing rows stay valid
--   - No DROP, no TRUNCATE, no destructive ALTER
--
-- APPLY ORDER:
--   Step 1 — ALTER PortfolioPosition: add currency, fx_rate, avg_cost
--   Step 2 — CREATE ImportLog
--   Step 3 — CREATE PortfolioTransactions  (FK -> ImportLog)
--   Step 4 — CREATE PortfolioSnapshot
--   Step 5 — Indexes
--   Step 6 — Triggers
--   Step 7 — Verification (read-only)
--
-- PRE-REQUISITE: run service\backup_db.bat and verify .bak exists.
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent — Portfolio Module V2 Migration';
PRINT 'Started: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO

-- ============================================================
-- STEP 1 — ALTER PortfolioPosition: add multi-currency + avg cost
-- All columns nullable — existing rows unaffected.
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'currency')
BEGIN
    ALTER TABLE PortfolioPosition ADD currency VARCHAR(5) NULL;
    PRINT 'STEP 1a: Added PortfolioPosition.currency';
END
ELSE PRINT 'STEP 1a: currency already exists — skipped';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'fx_rate_to_portfolio')
BEGIN
    ALTER TABLE PortfolioPosition ADD fx_rate_to_portfolio DECIMAL(20,8) NULL;
    PRINT 'STEP 1b: Added PortfolioPosition.fx_rate_to_portfolio';
END
ELSE PRINT 'STEP 1b: fx_rate_to_portfolio already exists — skipped';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('PortfolioPosition') AND name = 'avg_cost')
BEGIN
    ALTER TABLE PortfolioPosition ADD avg_cost DECIMAL(20,8) NULL;
    PRINT 'STEP 1c: Added PortfolioPosition.avg_cost (weighted average cost per unit)';
END
ELSE PRINT 'STEP 1c: avg_cost already exists — skipped';
GO

-- ============================================================
-- STEP 2 — ImportLog
-- Audit trail for every CSV import batch.
-- Created before PortfolioTransactions (which FK-references it).
-- ============================================================

IF OBJECT_ID('ImportLog', 'U') IS NULL
BEGIN
    CREATE TABLE ImportLog (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,
        portfolio_id        INT             NOT NULL
                                REFERENCES Portfolio(id) ON DELETE CASCADE,

        import_timestamp    DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),

        source              VARCHAR(20)     NOT NULL        DEFAULT 'REVOLUT_CSV'
                                CONSTRAINT CHK_ImportLog_source
                                CHECK (source IN (
                                    'REVOLUT_CSV','MANUAL','IMPORT_BATCH'
                                )),

        filename            NVARCHAR(500)   NULL,           -- original file name
        file_hash           VARCHAR(64)     NULL,           -- SHA-256 of file content (dedup)

        row_count_total     INT             NOT NULL        DEFAULT 0,
        row_count_imported  INT             NOT NULL        DEFAULT 0,
        row_count_skipped   INT             NOT NULL        DEFAULT 0,
        row_count_errors    INT             NOT NULL        DEFAULT 0,

        date_range_start    DATE            NULL,
        date_range_end      DATE            NULL,

        errors_detail       NVARCHAR(MAX)   NULL,           -- JSON array of per-row errors

        status              VARCHAR(10)     NOT NULL        DEFAULT 'PENDING'
                                CONSTRAINT CHK_ImportLog_status
                                CHECK (status IN (
                                    'PENDING','SUCCESS','PARTIAL','FAILED'
                                )),

        created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
    );

    CREATE INDEX IX_ImportLog_portfolio_id  ON ImportLog (portfolio_id);
    CREATE INDEX IX_ImportLog_source        ON ImportLog (source);
    CREATE INDEX IX_ImportLog_status        ON ImportLog (status);
    CREATE INDEX IX_ImportLog_file_hash     ON ImportLog (file_hash);

    PRINT 'STEP 2: Created table ImportLog';
END
ELSE
    PRINT 'STEP 2: ImportLog already exists — skipped';
GO

-- ============================================================
-- STEP 3 — PortfolioTransactions
-- Atomic ledger: every BUY / SELL / DIVIDEND / SPLIT / FEE event.
-- Many transactions can belong to one position.
-- ============================================================

IF OBJECT_ID('PortfolioTransactions', 'U') IS NULL
BEGIN
    CREATE TABLE PortfolioTransactions (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,

        portfolio_id        INT             NOT NULL
                                REFERENCES Portfolio(id) ON DELETE CASCADE,

        position_id         INT             NULL
                                REFERENCES PortfolioPosition(id) ON DELETE SET NULL,
        -- SET NULL: deleting a position does not delete its transaction history

        import_batch_id     INT             NULL
                                REFERENCES ImportLog(id),
        -- NULL for manually entered transactions

        watchlist_id        INT             NULL
                                REFERENCES Watchlist(id),
        -- NULL when ticker has not yet been mapped to the watchlist

        -- Denormalised for CSV import / unknown tickers
        ticker              VARCHAR(20)     NOT NULL,
        asset_type          VARCHAR(10)     NULL,

        transaction_date    DATE            NOT NULL,

        transaction_type    VARCHAR(15)     NOT NULL
                                CONSTRAINT CHK_Txn_type
                                CHECK (transaction_type IN (
                                    'BUY','SELL','DIVIDEND','SPLIT',
                                    'FEE','CUSTODY_FEE',
                                    'TRANSFER_IN','TRANSFER_OUT'
                                )),

        quantity            DECIMAL(20,8)   NULL,           -- NULL for FEE / DIVIDEND cash
        price_per_unit      DECIMAL(20,8)   NULL,           -- NULL for dividends, fees

        -- Multi-currency support
        amount_local        DECIMAL(20,4)   NULL,           -- gross amount in transaction currency
        currency            VARCHAR(5)      NOT NULL        DEFAULT 'USD',
        fx_rate_to_usd      DECIMAL(20,8)   NOT NULL        DEFAULT 1.0,
        amount_usd          DECIMAL(20,4)   NULL,           -- amount_local * fx_rate_to_usd

        commission          DECIMAL(10,4)   NOT NULL        DEFAULT 0,

        source              VARCHAR(20)     NOT NULL        DEFAULT 'MANUAL'
                                CONSTRAINT CHK_Txn_source
                                CHECK (source IN (
                                    'MANUAL','REVOLUT_CSV','IMPORT_BATCH'
                                )),

        raw_row             NVARCHAR(2000)  NULL,           -- original CSV line (audit)
        notes               NVARCHAR(500)   NULL,

        created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
    );

    CREATE INDEX IX_Txn_portfolio_id       ON PortfolioTransactions (portfolio_id);
    CREATE INDEX IX_Txn_position_id        ON PortfolioTransactions (position_id);
    CREATE INDEX IX_Txn_import_batch_id    ON PortfolioTransactions (import_batch_id);
    CREATE INDEX IX_Txn_watchlist_id       ON PortfolioTransactions (watchlist_id);
    CREATE INDEX IX_Txn_ticker             ON PortfolioTransactions (ticker);
    CREATE INDEX IX_Txn_transaction_date   ON PortfolioTransactions (transaction_date);
    CREATE INDEX IX_Txn_type               ON PortfolioTransactions (transaction_type);

    PRINT 'STEP 3: Created table PortfolioTransactions';
END
ELSE
    PRINT 'STEP 3: PortfolioTransactions already exists — skipped';
GO

-- ============================================================
-- STEP 4 — PortfolioSnapshot
-- One row per (portfolio, date) — daily valuation record.
-- ============================================================

IF OBJECT_ID('PortfolioSnapshot', 'U') IS NULL
BEGIN
    CREATE TABLE PortfolioSnapshot (
        id                      INT             IDENTITY(1,1)   PRIMARY KEY,

        portfolio_id            INT             NOT NULL
                                    REFERENCES Portfolio(id) ON DELETE CASCADE,

        snapshot_date           DATE            NOT NULL,

        total_cost_basis_usd    DECIMAL(20,4)   NULL,       -- sum(entry_price * quantity)
        total_market_value_usd  DECIMAL(20,4)   NULL,       -- sum(current_price * quantity)
        unrealized_pnl_usd      DECIMAL(20,4)   NULL,       -- market_value - cost_basis
        unrealized_pnl_pct      DECIMAL(10,4)   NULL,       -- unrealized / cost_basis * 100

        realized_pnl_usd        DECIMAL(20,4)   NULL,       -- cumulative closed positions
        dividends_usd           DECIMAL(20,4)   NULL,       -- dividends received to date
        fees_usd                DECIMAL(20,4)   NULL,       -- total fees paid to date

        cash_balance_usd        DECIMAL(20,4)   NULL,       -- uninvested cash (if tracked)
        position_count          INT             NULL,       -- open positions at snapshot time

        -- Concentration tracking at snapshot time
        largest_position_ticker VARCHAR(20)     NULL,
        largest_position_pct    DECIMAL(10,4)   NULL,       -- % of total market value
        top_sector              VARCHAR(80)     NULL,
        top_sector_pct          DECIMAL(10,4)   NULL,

        notes                   NVARCHAR(500)   NULL,
        created_at              DATETIME2       NOT NULL    DEFAULT SYSUTCDATETIME(),

        CONSTRAINT UQ_Snapshot_portfolio_date
            UNIQUE (portfolio_id, snapshot_date)
    );

    CREATE INDEX IX_Snapshot_portfolio_id  ON PortfolioSnapshot (portfolio_id);
    CREATE INDEX IX_Snapshot_date          ON PortfolioSnapshot (snapshot_date);

    PRINT 'STEP 4: Created table PortfolioSnapshot';
END
ELSE
    PRINT 'STEP 4: PortfolioSnapshot already exists — skipped';
GO

-- ============================================================
-- STEP 5 — Additional index on PortfolioTransactions
--          (duplicate-detection: same batch + ticker + date + type + qty)
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Txn_dedup')
BEGIN
    CREATE INDEX IX_Txn_dedup
        ON PortfolioTransactions (portfolio_id, ticker, transaction_date, transaction_type);
    PRINT 'STEP 5: Created IX_Txn_dedup on PortfolioTransactions';
END
ELSE PRINT 'STEP 5: IX_Txn_dedup already exists — skipped';
GO

-- ============================================================
-- STEP 6 — Triggers
-- ============================================================

IF OBJECT_ID('trg_ImportLog_status_update', 'TR') IS NULL
BEGIN
    EXEC('
    CREATE TRIGGER trg_ImportLog_status_update
    ON ImportLog AFTER UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        -- Log is append-heavy; trigger is lightweight
    END');
    PRINT 'STEP 6a: Created trigger trg_ImportLog_status_update (placeholder)';
END
ELSE PRINT 'STEP 6a: trg_ImportLog_status_update already exists — skipped';
GO

-- ============================================================
-- STEP 7 — Verification (read-only)
-- ============================================================

PRINT '';
PRINT '--- POST-MIGRATION VERIFICATION ---';
GO

SELECT
    t.name      AS table_name,
    p.rows      AS row_count,
    'OK'        AS status
FROM sys.tables t
JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN (
    'Portfolio','PortfolioPosition',
    'PortfolioTransactions','PortfolioSnapshot','ImportLog'
)
ORDER BY t.name;
GO

-- New columns on PortfolioPosition
SELECT c.name AS new_col, tp.name AS type, c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('PortfolioPosition')
  AND c.name IN ('currency','fx_rate_to_portfolio','avg_cost')
ORDER BY c.name;
GO

-- Verify PortfolioTransactions column structure
SELECT c.name AS col, tp.name AS type, c.is_nullable
FROM sys.columns c
JOIN sys.types tp ON tp.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('PortfolioTransactions')
ORDER BY c.column_id;
GO

PRINT '';
PRINT '============================================================';
PRINT 'Portfolio V2 migration complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO
