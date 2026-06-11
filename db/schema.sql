-- ============================================================
-- MarketAgent V1 -- SQL Server 2019 Schema
-- ============================================================

USE master;
GO

IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = 'MarketAgent')
    CREATE DATABASE MarketAgent;
GO

USE MarketAgent;
GO

-- ============================================================
-- 1. WATCHLIST
-- ============================================================
CREATE TABLE Watchlist (
    id              INT             IDENTITY(1,1)   PRIMARY KEY,
    ticker          VARCHAR(20)     NOT NULL        UNIQUE,
    name            VARCHAR(150)    NOT NULL,
    asset_type      VARCHAR(10)     NOT NULL        CHECK (asset_type IN ('STOCK', 'ETF', 'CRYPTO')),
    exchange        VARCHAR(30)     NULL,
    sector          VARCHAR(80)     NULL,
    currency        VARCHAR(5)      NOT NULL        DEFAULT 'USD',
    is_active       BIT             NOT NULL        DEFAULT 1,
    notes           NVARCHAR(500)   NULL,
    created_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
);

CREATE INDEX IX_Watchlist_asset_type ON Watchlist (asset_type);
CREATE INDEX IX_Watchlist_is_active  ON Watchlist (is_active);
GO

-- ============================================================
-- 2. ASSET PRICES  (OHLCV daily)
-- ============================================================
CREATE TABLE AssetPrices (
    id              BIGINT          IDENTITY(1,1)   PRIMARY KEY,
    watchlist_id    INT             NOT NULL        REFERENCES Watchlist(id) ON DELETE CASCADE,
    price_date      DATE            NOT NULL,
    open_price      DECIMAL(20,8)   NULL,
    high_price      DECIMAL(20,8)   NULL,
    low_price       DECIMAL(20,8)   NULL,
    close_price     DECIMAL(20,8)   NOT NULL,
    adj_close       DECIMAL(20,8)   NULL,
    volume          BIGINT          NULL,
    source          VARCHAR(30)     NOT NULL        DEFAULT 'yfinance',
    created_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_AssetPrices_asset_date UNIQUE (watchlist_id, price_date)
);

CREATE INDEX IX_AssetPrices_watchlist_id ON AssetPrices (watchlist_id);
CREATE INDEX IX_AssetPrices_price_date   ON AssetPrices (price_date);
GO

-- ============================================================
-- 3. SIGNALS
-- ============================================================
CREATE TABLE Signals (
    id                  INT             IDENTITY(1,1)   PRIMARY KEY,
    watchlist_id        INT             NOT NULL        REFERENCES Watchlist(id) ON DELETE CASCADE,
    signal_date         DATE            NOT NULL,
    signal_type         VARCHAR(40)     NOT NULL,
    -- e.g. 'RSI_OVERSOLD', 'EMA_CROSSOVER', 'BREAKOUT', 'CRYPTO_CYCLE_BOTTOM', etc.
    direction           VARCHAR(10)     NOT NULL        CHECK (direction IN ('BULLISH', 'BEARISH', 'NEUTRAL')),
    horizon             VARCHAR(15)     NOT NULL        CHECK (horizon IN ('SHORT_TERM', 'MEDIUM_TERM', 'LONG_TERM')),
    price_at_signal     DECIMAL(20,8)   NOT NULL,

    -- Scores (0-100)
    opportunity_score   TINYINT         NULL            CHECK (opportunity_score BETWEEN 0 AND 100),
    risk_score          TINYINT         NULL            CHECK (risk_score         BETWEEN 0 AND 100),
    momentum_score      TINYINT         NULL            CHECK (momentum_score     BETWEEN 0 AND 100),
    valuation_score     TINYINT         NULL            CHECK (valuation_score    BETWEEN 0 AND 100),
    cycle_score         TINYINT         NULL            CHECK (cycle_score        BETWEEN 0 AND 100),
    conviction_score    TINYINT         NULL            CHECK (conviction_score   BETWEEN 0 AND 100),

    -- Technical context at signal time
    rsi_14              DECIMAL(8,4)    NULL,
    ema_20              DECIMAL(20,8)   NULL,
    ema_50              DECIMAL(20,8)   NULL,
    ema_200             DECIMAL(20,8)   NULL,
    macd                DECIMAL(20,8)   NULL,
    macd_signal         DECIMAL(20,8)   NULL,
    atr_14              DECIMAL(20,8)   NULL,
    volume_ratio        DECIMAL(10,4)   NULL,           -- current vol / avg 20d vol

    notes               NVARCHAR(1000)  NULL,
    is_active           BIT             NOT NULL        DEFAULT 1,
    created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
);

CREATE INDEX IX_Signals_watchlist_id  ON Signals (watchlist_id);
CREATE INDEX IX_Signals_signal_date   ON Signals (signal_date);
CREATE INDEX IX_Signals_signal_type   ON Signals (signal_type);
CREATE INDEX IX_Signals_horizon       ON Signals (horizon);
GO

-- ============================================================
-- 4. ALERTS
-- ============================================================
CREATE TABLE Alerts (
    id                  BIGINT          IDENTITY(1,1)   PRIMARY KEY,
    signal_id           INT             NOT NULL        REFERENCES Signals(id) ON DELETE CASCADE,
    watchlist_id        INT             NOT NULL        REFERENCES Watchlist(id),
    alert_timestamp     DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    alert_type          VARCHAR(40)     NOT NULL,
    -- e.g. 'OPPORTUNITY', 'RISK_WARNING', 'CYCLE_SIGNAL', 'WEEKLY_REPORT'
    channel             VARCHAR(20)     NOT NULL        DEFAULT 'TELEGRAM',
    recipient           VARCHAR(100)    NULL,           -- Telegram chat_id or channel name
    message_text        NVARCHAR(MAX)   NOT NULL,
    delivery_status     VARCHAR(10)     NOT NULL        DEFAULT 'PENDING'
                                        CHECK (delivery_status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    delivery_timestamp  DATETIME2       NULL,
    error_detail        NVARCHAR(500)   NULL,
    created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
);

CREATE INDEX IX_Alerts_signal_id         ON Alerts (signal_id);
CREATE INDEX IX_Alerts_watchlist_id      ON Alerts (watchlist_id);
CREATE INDEX IX_Alerts_delivery_status   ON Alerts (delivery_status);
CREATE INDEX IX_Alerts_alert_timestamp   ON Alerts (alert_timestamp);
GO

-- ============================================================
-- 5. SIGNAL PERFORMANCE  (post-signal P&L at 7 / 30 / 90 days)
-- ============================================================
CREATE TABLE SignalPerformance (
    id                  INT             IDENTITY(1,1)   PRIMARY KEY,
    signal_id           INT             NOT NULL        REFERENCES Signals(id) ON DELETE CASCADE,
    watchlist_id        INT             NOT NULL        REFERENCES Watchlist(id),
    horizon_days        TINYINT         NOT NULL        CHECK (horizon_days IN (7, 30, 90)),
    check_date          DATE            NULL,
    price_at_signal     DECIMAL(20,8)   NOT NULL,
    price_at_check      DECIMAL(20,8)   NULL,
    pnl_pct             DECIMAL(10,4)   NULL,           -- (price_at_check - price_at_signal) / price_at_signal * 100
    result_label        VARCHAR(10)     NULL
                                        CHECK (result_label IN ('WIN', 'LOSS', 'NEUTRAL', 'PENDING')),
    max_gain_pct        DECIMAL(10,4)   NULL,           -- max unrealised gain during period
    max_loss_pct        DECIMAL(10,4)   NULL,           -- max unrealised loss during period
    notes               NVARCHAR(500)   NULL,
    created_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_SignalPerf_signal_horizon UNIQUE (signal_id, horizon_days)
);

CREATE INDEX IX_SignalPerformance_signal_id    ON SignalPerformance (signal_id);
CREATE INDEX IX_SignalPerformance_horizon_days ON SignalPerformance (horizon_days);
CREATE INDEX IX_SignalPerformance_result       ON SignalPerformance (result_label);
GO

-- ============================================================
-- 6. NEWS  (headlines linked to assets)
-- ============================================================
CREATE TABLE News (
    id              BIGINT          IDENTITY(1,1)   PRIMARY KEY,
    watchlist_id    INT             NULL            REFERENCES Watchlist(id) ON DELETE SET NULL,
    headline        NVARCHAR(500)   NOT NULL,
    summary         NVARCHAR(MAX)   NULL,
    source          VARCHAR(100)    NULL,
    url             NVARCHAR(1000)  NULL,
    published_at    DATETIME2       NULL,
    sentiment       VARCHAR(10)     NULL            CHECK (sentiment IN ('POSITIVE', 'NEGATIVE', 'NEUTRAL', NULL)),
    relevance_score TINYINT         NULL            CHECK (relevance_score BETWEEN 0 AND 100),
    is_processed    BIT             NOT NULL        DEFAULT 0,
    created_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
);

CREATE INDEX IX_News_watchlist_id  ON News (watchlist_id);
CREATE INDEX IX_News_published_at  ON News (published_at);
CREATE INDEX IX_News_is_processed  ON News (is_processed);
GO

-- ============================================================
-- 7. SYSTEM LOGS
-- ============================================================
CREATE TABLE SystemLogs (
    id          BIGINT          IDENTITY(1,1)   PRIMARY KEY,
    log_time    DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    log_level   VARCHAR(10)     NOT NULL        CHECK (log_level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    module      VARCHAR(80)     NULL,
    job_name    VARCHAR(80)     NULL,
    message     NVARCHAR(MAX)   NOT NULL,
    stack_trace NVARCHAR(MAX)   NULL,
    duration_ms INT             NULL            -- execution time if relevant
);

CREATE INDEX IX_SystemLogs_log_time  ON SystemLogs (log_time);
CREATE INDEX IX_SystemLogs_log_level ON SystemLogs (log_level);
CREATE INDEX IX_SystemLogs_module    ON SystemLogs (module);
GO

-- ============================================================
-- 8. API USAGE  (rate-limit & cost tracking per source)
-- ============================================================
CREATE TABLE ApiUsage (
    id              INT             IDENTITY(1,1)   PRIMARY KEY,
    usage_date      DATE            NOT NULL,
    api_name        VARCHAR(50)     NOT NULL,       -- 'yfinance', 'coingecko', 'alternative_me', 'fred', etc.
    endpoint        VARCHAR(150)    NULL,
    calls_made      INT             NOT NULL        DEFAULT 0,
    calls_limit     INT             NULL,           -- daily quota if known
    errors_count    INT             NOT NULL        DEFAULT 0,
    avg_latency_ms  INT             NULL,
    notes           NVARCHAR(300)   NULL,
    created_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    updated_at      DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_ApiUsage_date_api_endpoint UNIQUE (usage_date, api_name, endpoint)
);

CREATE INDEX IX_ApiUsage_usage_date ON ApiUsage (usage_date);
CREATE INDEX IX_ApiUsage_api_name   ON ApiUsage (api_name);
GO

-- ============================================================
-- TRIGGERS: auto-update updated_at
-- ============================================================

-- Watchlist
CREATE TRIGGER trg_Watchlist_updated_at
ON Watchlist AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE Watchlist SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- AssetPrices
CREATE TRIGGER trg_AssetPrices_updated_at
ON AssetPrices AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE AssetPrices SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- Signals
CREATE TRIGGER trg_Signals_updated_at
ON Signals AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE Signals SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- Alerts
CREATE TRIGGER trg_Alerts_updated_at
ON Alerts AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE Alerts SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- SignalPerformance
CREATE TRIGGER trg_SignalPerformance_updated_at
ON SignalPerformance AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE SignalPerformance SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- News
CREATE TRIGGER trg_News_updated_at
ON News AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE News SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- ApiUsage
CREATE TRIGGER trg_ApiUsage_updated_at
ON ApiUsage AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    UPDATE ApiUsage SET updated_at = SYSUTCDATETIME()
    WHERE id IN (SELECT id FROM inserted);
END;
GO

-- ============================================================
-- SEED: initial watchlist
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency) VALUES
-- Stocks
('AAPL',  'Apple Inc.',               'STOCK', 'NASDAQ', 'Technology',        'USD'),
('MSFT',  'Microsoft Corporation',    'STOCK', 'NASDAQ', 'Technology',        'USD'),
('NVDA',  'NVIDIA Corporation',       'STOCK', 'NASDAQ', 'Technology',        'USD'),
('AMZN',  'Amazon.com Inc.',          'STOCK', 'NASDAQ', 'Consumer Cyclical', 'USD'),
('GOOGL', 'Alphabet Inc.',            'STOCK', 'NASDAQ', 'Technology',        'USD'),
('META',  'Meta Platforms Inc.',      'STOCK', 'NASDAQ', 'Technology',        'USD'),
('JPM',   'JPMorgan Chase & Co.',     'STOCK', 'NYSE',   'Financial',         'USD'),
('XOM',   'Exxon Mobil Corporation',  'STOCK', 'NYSE',   'Energy',            'USD'),
-- ETFs
('SPY',   'SPDR S&P 500 ETF',         'ETF',   'NYSE',   'Broad Market',      'USD'),
('QQQ',   'Invesco QQQ Trust',        'ETF',   'NASDAQ', 'Technology',        'USD'),
('GLD',   'SPDR Gold Shares',         'ETF',   'NYSE',   'Commodities',       'USD'),
('TLT',   'iShares 20+ Year Treasury','ETF',   'NASDAQ', 'Fixed Income',      'USD'),
-- Crypto
('BTC-USD', 'Bitcoin',                'CRYPTO', NULL,    'Cryptocurrency',    'USD'),
('ETH-USD', 'Ethereum',               'CRYPTO', NULL,    'Cryptocurrency',    'USD'),
('SOL-USD', 'Solana',                 'CRYPTO', NULL,    'Cryptocurrency',    'USD');
GO
