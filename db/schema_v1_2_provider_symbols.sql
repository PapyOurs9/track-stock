-- ============================================================
-- MarketAgent V1.2 — AssetProviderSymbol
-- Run AFTER schema_v1.sql and schema_v1_1_migration.sql
--
-- Purpose:
--   Decouples internal display tickers from provider-specific symbols.
--   Watchlist.ticker  = stable internal identifier (display, reports)
--   provider_symbol   = what the external API actually expects
--
-- Examples:
--   ASML      → yfinance: "ASML"       (NASDAQ listing, USD)
--   Air Liq.  → yfinance: "AI.PA"      (Euronext Paris, EUR)
--   PAEEM     → yfinance: "PAEEM.PA"   (Euronext Paris ETF)
--   BTC-USD   → coingecko: "bitcoin"
--   SOL-USD   → coingecko: "solana"
-- ============================================================

USE MarketAgent;
GO

-- ============================================================
-- 1. Create AssetProviderSymbol table
-- ============================================================

IF OBJECT_ID('AssetProviderSymbol', 'U') IS NULL
BEGIN
    CREATE TABLE AssetProviderSymbol (
        id              INT           IDENTITY(1,1) PRIMARY KEY,
        watchlist_id    INT           NOT NULL
                            REFERENCES Watchlist(id) ON DELETE CASCADE,
        provider_name   VARCHAR(30)   NOT NULL
                            CHECK (provider_name IN (
                                'YFINANCE', 'COINGECKO',
                                'ALPHAVANTAGE', 'FINNHUB', 'POLYGON'
                            )),
        provider_symbol VARCHAR(50)   NOT NULL,
        is_primary      BIT           NOT NULL DEFAULT 1,
        notes           NVARCHAR(200) NULL,
        created_at      DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
        updated_at      DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_AssetProviderSymbol_asset_provider
            UNIQUE (watchlist_id, provider_name)
    );

    CREATE INDEX IX_AssetProviderSymbol_watchlist_id
        ON AssetProviderSymbol (watchlist_id);
    CREATE INDEX IX_AssetProviderSymbol_provider_name
        ON AssetProviderSymbol (provider_name);

    PRINT 'Created table: AssetProviderSymbol';
END;
GO

-- Trigger: auto-update updated_at
CREATE TRIGGER trg_AssetProviderSymbol_updated_at
ON AssetProviderSymbol AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE AssetProviderSymbol
       SET updated_at = SYSUTCDATETIME()
     WHERE id IN (SELECT id FROM inserted);
END;
GO

-- ============================================================
-- 2. Seed provider symbols for all existing watchlist assets
-- ============================================================

-- Helper: insert only if not already present
-- STOCKS — yfinance symbols
-- Note: most US stocks use the same ticker in yfinance.
--       European ADRs on US exchanges also use the same ticker.
--       Only non-US primary exchange listings differ (e.g. PAEEM.PA).

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'ASML',    'NASDAQ listing USD'
FROM Watchlist w WHERE w.ticker = 'ASML'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x
    WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'TSM',     'NYSE ADR USD'
FROM Watchlist w WHERE w.ticker = 'TSM'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x
    WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'NVDA',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'NVDA'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'AMZN',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'AMZN'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'AVGO',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'AVGO'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'ANET',    'NYSE'   FROM Watchlist w WHERE w.ticker = 'ANET'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'PLTR',    'NYSE'   FROM Watchlist w WHERE w.ticker = 'PLTR'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'NOW',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'NOW'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'AMD',     'NASDAQ' FROM Watchlist w WHERE w.ticker = 'AMD'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'MRVL',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'MRVL'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'AIQUY',   'OTC ADR for Airbus'
FROM Watchlist w WHERE w.ticker = 'AIQUY'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'SAFRY',   'OTC ADR for Safran'
FROM Watchlist w WHERE w.ticker = 'SAFRY'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'RGTI',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'RGTI'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'IONQ',    'NYSE'   FROM Watchlist w WHERE w.ticker = 'IONQ'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'SOUN',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'SOUN'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'SATL',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'SATL'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'ONDS',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'ONDS'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'ACHR',    'NYSE'   FROM Watchlist w WHERE w.ticker = 'ACHR'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'ABAT',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'ABAT'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'IBRX',    'NASDAQ' FROM Watchlist w WHERE w.ticker = 'IBRX'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'LMT',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'LMT'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'NOC',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'NOC'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'HAL',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'HAL'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'SLB',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'SLB'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'CCJ',     'NYSE'   FROM Watchlist w WHERE w.ticker = 'CCJ'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

-- ETF
INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'YFINANCE', 'PAEEM.PA', 'Euronext Paris — yfinance requires .PA suffix'
FROM Watchlist w WHERE w.ticker = 'PAEEM'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'YFINANCE');

-- CRYPTO — CoinGecko coin IDs
INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'COINGECKO', 'bitcoin',  'CoinGecko coin ID'
FROM Watchlist w WHERE w.ticker = 'BTC-USD'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'COINGECKO');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'COINGECKO', 'ethereum', 'CoinGecko coin ID'
FROM Watchlist w WHERE w.ticker = 'ETH-USD'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'COINGECKO');

INSERT INTO AssetProviderSymbol (watchlist_id, provider_name, provider_symbol, notes)
SELECT w.id, 'COINGECKO', 'solana',   'CoinGecko coin ID'
FROM Watchlist w WHERE w.ticker = 'SOL-USD'
AND NOT EXISTS (SELECT 1 FROM AssetProviderSymbol x WHERE x.watchlist_id = w.id AND x.provider_name = 'COINGECKO');
GO

-- ============================================================
-- 3. Verification
-- ============================================================

SELECT
    w.ticker,
    w.asset_type,
    p.provider_name,
    p.provider_symbol,
    p.notes
FROM Watchlist w
LEFT JOIN AssetProviderSymbol p ON p.watchlist_id = w.id
WHERE w.is_active = 1
ORDER BY w.asset_type, w.ticker;
GO
