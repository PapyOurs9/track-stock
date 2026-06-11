-- ============================================================
-- Portfolio V2 — Fixup: create PortfolioTransactions
-- Applied after schema_portfolio_v2_migration.sql failed on
-- the cascade-cycle error (SQL Server error 1785).
--
-- Root cause:
--   Portfolio --(CASCADE)--> PortfolioPosition --(SET NULL)--> PortfolioTransactions
--   Portfolio --(CASCADE)-->                                   PortfolioTransactions
--   SQL Server forbids two cascade paths to the same table.
--
-- Fix:
--   portfolio_id FK  → ON DELETE CASCADE   (primary ownership)
--   position_id  FK  → ON DELETE NO ACTION (avoid cycle; app handles cleanup)
--   import_batch_id  → ON DELETE NO ACTION (log rows are append-only)
--   watchlist_id     → ON DELETE NO ACTION (watchlist rows are permanent)
-- ============================================================

USE MarketAgent;
GO

IF OBJECT_ID('PortfolioTransactions', 'U') IS NULL
BEGIN
    CREATE TABLE PortfolioTransactions (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,

        portfolio_id        INT             NOT NULL
                                REFERENCES Portfolio(id) ON DELETE CASCADE,

        position_id         INT             NULL
                                REFERENCES PortfolioPosition(id)
                                ON DELETE NO ACTION,
        -- NO ACTION: deleting a position does not delete transaction history

        import_batch_id     INT             NULL
                                REFERENCES ImportLog(id)
                                ON DELETE NO ACTION,
        -- NULL for manually entered transactions

        watchlist_id        INT             NULL
                                REFERENCES Watchlist(id)
                                ON DELETE NO ACTION,
        -- NULL when ticker not yet mapped to watchlist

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

        quantity            DECIMAL(20,8)   NULL,
        price_per_unit      DECIMAL(20,8)   NULL,

        amount_local        DECIMAL(20,4)   NULL,
        currency            VARCHAR(5)      NOT NULL        DEFAULT 'USD',
        fx_rate_to_usd      DECIMAL(20,8)   NOT NULL        DEFAULT 1.0,
        amount_usd          DECIMAL(20,4)   NULL,

        commission          DECIMAL(10,4)   NOT NULL        DEFAULT 0,

        source              VARCHAR(20)     NOT NULL        DEFAULT 'MANUAL'
                                CONSTRAINT CHK_Txn_source
                                CHECK (source IN (
                                    'MANUAL','REVOLUT_CSV','IMPORT_BATCH'
                                )),

        raw_row             NVARCHAR(2000)  NULL,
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
    CREATE INDEX IX_Txn_dedup
        ON PortfolioTransactions (portfolio_id, ticker, transaction_date, transaction_type);

    PRINT 'FIXUP: Created table PortfolioTransactions';
END
ELSE
    PRINT 'FIXUP: PortfolioTransactions already exists — skipped';
GO

-- Verify
SELECT
    t.name AS table_name,
    p.rows AS row_count,
    'OK'   AS status
FROM sys.tables t
JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE t.name IN (
    'Portfolio','PortfolioPosition','PortfolioTransactions',
    'PortfolioSnapshot','ImportLog'
)
ORDER BY t.name;
GO

PRINT 'Fixup complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
GO
