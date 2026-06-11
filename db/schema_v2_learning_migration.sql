-- ============================================================
-- MarketAgent V2.0 — Learning Layer Migration
-- Run AFTER: schema.sql, v1_1, v1_2, v1_3
--
-- SAFETY RULES:
--   - Every change is ADDITIVE (no DROP, no destructive ALTER)
--   - Every ALTER uses IF NOT EXISTS guard
--   - Every CREATE TABLE uses IF OBJECT_ID IS NULL guard
--   - Existing Signals and SignalPerformance rows remain valid
--   - New nullable columns default to NULL on existing rows
--
-- PRE-REQUISITE: run service\backup_db.bat and verify .bak exists
--   before executing this script.
--
-- APPLY ORDER:
--   Step 1 — ScoringVersion (no FK dependencies)
--   Step 2 — ALTER Signals (adds FK to ScoringVersion)
--   Step 3 — ALTER SignalPerformance (outcome fields)
--   Step 4 — SignalPostMortem (FK to Signals)
--   Step 5 — StrategyPerformance (FK to ScoringVersion)
--   Step 6 — Seed ScoringVersion v1.0
--   Step 7 — Indexes
--   Step 8 — Triggers
--   Step 9 — Verification (read-only SELECT)
-- ============================================================

USE MarketAgent;
GO

PRINT '============================================================';
PRINT 'MarketAgent V2.0 — Learning Layer Migration';
PRINT 'Started: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT '============================================================';
GO

-- ============================================================
-- STEP 1 — ScoringVersion
-- Tracks every formula version ever used.
-- One row per version. active_to = NULL means currently active.
-- ============================================================

IF OBJECT_ID('ScoringVersion', 'U') IS NULL
BEGIN
    CREATE TABLE ScoringVersion (
        id                    INT             IDENTITY(1,1)   PRIMARY KEY,
        version_name          VARCHAR(50)     NOT NULL        UNIQUE,
        active_from           DATE            NOT NULL,
        active_to             DATE            NULL,
        opportunity_formula   NVARCHAR(1000)  NULL,
        risk_formula          NVARCHAR(1000)  NULL,
        momentum_formula      NVARCHAR(1000)  NULL,
        valuation_formula     NVARCHAR(1000)  NULL,
        cycle_formula         NVARCHAR(1000)  NULL,
        notes                 NVARCHAR(MAX)   NULL,
        created_at            DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME()
    );
    PRINT 'STEP 1: Created table ScoringVersion';
END
ELSE
    PRINT 'STEP 1: ScoringVersion already exists — skipped';
GO

-- ============================================================
-- STEP 2 — ALTER Signals: add learning columns
-- All new columns are nullable — existing rows stay valid.
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'label')
BEGIN
    ALTER TABLE Signals ADD label VARCHAR(40) NULL;
    PRINT 'STEP 2a: Added Signals.label';
END
ELSE PRINT 'STEP 2a: Signals.label already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'reason')
BEGIN
    ALTER TABLE Signals ADD reason NVARCHAR(500) NULL;
    PRINT 'STEP 2b: Added Signals.reason';
END
ELSE PRINT 'STEP 2b: Signals.reason already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'action')
BEGIN
    ALTER TABLE Signals ADD action VARCHAR(20) NULL
        CONSTRAINT CHK_Signals_action CHECK (
            action IN ('BUY','SELL','WATCH','AVOID','HOLD',NULL)
        );
    PRINT 'STEP 2c: Added Signals.action';
END
ELSE PRINT 'STEP 2c: Signals.action already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'market_context')
BEGIN
    ALTER TABLE Signals ADD market_context NVARCHAR(1000) NULL;
    PRINT 'STEP 2d: Added Signals.market_context';
END
ELSE PRINT 'STEP 2d: Signals.market_context already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'missing_data_fields')
BEGIN
    ALTER TABLE Signals ADD missing_data_fields VARCHAR(300) NULL;
    PRINT 'STEP 2e: Added Signals.missing_data_fields';
END
ELSE PRINT 'STEP 2e: Signals.missing_data_fields already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('Signals') AND name = 'scoring_version_id')
BEGIN
    ALTER TABLE Signals ADD scoring_version_id INT NULL
        CONSTRAINT FK_Signals_ScoringVersion
        REFERENCES ScoringVersion(id);
    PRINT 'STEP 2f: Added Signals.scoring_version_id (FK -> ScoringVersion)';
END
ELSE PRINT 'STEP 2f: Signals.scoring_version_id already exists';
GO

-- ============================================================
-- STEP 3 — ALTER SignalPerformance: add outcome columns
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'max_drawdown_pct')
BEGIN
    ALTER TABLE SignalPerformance ADD max_drawdown_pct DECIMAL(10,4) NULL;
    PRINT 'STEP 3a: Added SignalPerformance.max_drawdown_pct';
END
ELSE PRINT 'STEP 3a: SignalPerformance.max_drawdown_pct already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'volatility_pct')
BEGIN
    ALTER TABLE SignalPerformance ADD volatility_pct DECIMAL(10,4) NULL;
    PRINT 'STEP 3b: Added SignalPerformance.volatility_pct';
END
ELSE PRINT 'STEP 3b: SignalPerformance.volatility_pct already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'outcome')
BEGIN
    ALTER TABLE SignalPerformance ADD outcome VARCHAR(10) NULL
        CONSTRAINT CHK_SignalPerf_outcome CHECK (
            outcome IN ('GOOD','BAD','NEUTRAL','PENDING',NULL)
        );
    PRINT 'STEP 3c: Added SignalPerformance.outcome';
END
ELSE PRINT 'STEP 3c: SignalPerformance.outcome already exists';
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('SignalPerformance') AND name = 'outcome_reason')
BEGIN
    ALTER TABLE SignalPerformance ADD outcome_reason NVARCHAR(300) NULL;
    PRINT 'STEP 3d: Added SignalPerformance.outcome_reason';
END
ELSE PRINT 'STEP 3d: SignalPerformance.outcome_reason already exists';
GO

-- ============================================================
-- STEP 4 — SignalPostMortem
-- One row per signal per evaluation period.
-- Written by deterministic rules in V1.1 — never auto-applied.
-- ============================================================

IF OBJECT_ID('SignalPostMortem', 'U') IS NULL
BEGIN
    CREATE TABLE SignalPostMortem (
        id                          INT             IDENTITY(1,1)   PRIMARY KEY,
        signal_id                   INT             NOT NULL
                                        REFERENCES Signals(id) ON DELETE CASCADE,
        evaluation_period           VARCHAR(5)      NOT NULL
                                        CONSTRAINT CHK_PostMortem_period
                                        CHECK (evaluation_period IN ('7D','30D','90D')),
        outcome                     VARCHAR(10)     NOT NULL
                                        CONSTRAINT CHK_PostMortem_outcome
                                        CHECK (outcome IN ('GOOD','BAD','NEUTRAL')),
        what_went_right             NVARCHAR(1000)  NULL,
        what_went_wrong             NVARCHAR(1000)  NULL,
        likely_cause                NVARCHAR(500)   NULL,
        false_positive_reason       NVARCHAR(500)   NULL,
        false_negative_reason       NVARCHAR(500)   NULL,
        suggested_rule_adjustment   NVARCHAR(1000)  NULL,
        reviewed_by_human           BIT             NOT NULL        DEFAULT 0,
        review_date                 DATE            NULL,
        review_notes                NVARCHAR(500)   NULL,
        created_at                  DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_PostMortem_signal_period UNIQUE (signal_id, evaluation_period)
    );
    PRINT 'STEP 4: Created table SignalPostMortem';
END
ELSE
    PRINT 'STEP 4: SignalPostMortem already exists — skipped';
GO

-- ============================================================
-- STEP 5 — StrategyPerformance
-- Weekly aggregated view per strategy dimension.
-- Updated by strategy_aggregator job (Sunday 09:00 UTC).
-- ============================================================

IF OBJECT_ID('StrategyPerformance', 'U') IS NULL
BEGIN
    CREATE TABLE StrategyPerformance (
        id                  INT             IDENTITY(1,1)   PRIMARY KEY,
        asset_type          VARCHAR(10)     NOT NULL,
        horizon             VARCHAR(15)     NOT NULL,
        label               VARCHAR(40)     NULL,
        sector              VARCHAR(80)     NULL,
        signal_type         VARCHAR(40)     NULL,
        scoring_version_id  INT             NULL
                                REFERENCES ScoringVersion(id),
        period_start        DATE            NOT NULL,
        period_end          DATE            NOT NULL,
        total_signals       INT             NOT NULL        DEFAULT 0,
        win_rate_7d         DECIMAL(6,2)    NULL,
        win_rate_30d        DECIMAL(6,2)    NULL,
        win_rate_90d        DECIMAL(6,2)    NULL,
        avg_return_7d       DECIMAL(10,4)   NULL,
        avg_return_30d      DECIMAL(10,4)   NULL,
        avg_return_90d      DECIMAL(10,4)   NULL,
        avg_drawdown        DECIMAL(10,4)   NULL,
        false_positive_rate DECIMAL(6,2)    NULL,
        false_negative_rate DECIMAL(6,2)    NULL,
        updated_at          DATETIME2       NOT NULL        DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_StratPerf_dims_period UNIQUE (
            asset_type, horizon, signal_type, period_start, period_end
        )
    );
    PRINT 'STEP 5: Created table StrategyPerformance';
END
ELSE
    PRINT 'STEP 5: StrategyPerformance already exists — skipped';
GO

-- ============================================================
-- STEP 6 — Seed ScoringVersion v1.0
-- Must run BEFORE any new signal is written.
-- active_to = NULL means this version is currently active.
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM ScoringVersion WHERE version_name = 'v1.0')
BEGIN
    INSERT INTO ScoringVersion (
        version_name, active_from, active_to,
        opportunity_formula,
        risk_formula,
        momentum_formula,
        valuation_formula,
        cycle_formula,
        notes
    ) VALUES (
        'v1.0',
        CAST(GETUTCDATE() AS DATE),
        NULL,
        'STOCK: momentum*0.50 + valuation*0.30 + inv_risk*0.20 | ETF/no-val: momentum*0.65 + inv_risk*0.35 | CRYPTO: momentum*0.40 + cycle*0.35 + inv_risk*0.25',
        'ATR%*0.30 + drawdown_52w*0.35 + vol_20d*0.35 (higher=riskier)',
        'EMA*0.30 + RSI*0.25 + MACD*0.25 + Volume*0.20',
        'PE_rel*0.35 + PB*0.20 + EV_EBITDA*0.25 + EPS_growth*0.20 (weights redistributed when data missing)',
        'FearGreed*0.30 + BTC_dominance*0.25 + HalvingPhase*0.25 + ATH_distance*0.20',
        'Initial scoring formula — V1 launch. All weights are starting assumptions. Do not modify without reviewing post-mortem suggestions.'
    );
    PRINT 'STEP 6: Seeded ScoringVersion v1.0';
END
ELSE
    PRINT 'STEP 6: ScoringVersion v1.0 already seeded — skipped';
GO

-- ============================================================
-- STEP 7 — Indexes on new tables and columns
-- ============================================================

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Signals_scoring_version')
BEGIN
    CREATE INDEX IX_Signals_scoring_version
        ON Signals (scoring_version_id);
    PRINT 'STEP 7a: Created IX_Signals_scoring_version';
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_SignalPostMortem_signal_id')
BEGIN
    CREATE INDEX IX_SignalPostMortem_signal_id
        ON SignalPostMortem (signal_id);
    PRINT 'STEP 7b: Created IX_SignalPostMortem_signal_id';
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_SignalPostMortem_outcome')
BEGIN
    CREATE INDEX IX_SignalPostMortem_outcome
        ON SignalPostMortem (outcome);
    PRINT 'STEP 7c: Created IX_SignalPostMortem_outcome';
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_StrategyPerf_asset_horizon')
BEGIN
    CREATE INDEX IX_StrategyPerf_asset_horizon
        ON StrategyPerformance (asset_type, horizon);
    PRINT 'STEP 7d: Created IX_StrategyPerf_asset_horizon';
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_SignalPerf_outcome')
BEGIN
    CREATE INDEX IX_SignalPerf_outcome
        ON SignalPerformance (outcome);
    PRINT 'STEP 7e: Created IX_SignalPerf_outcome';
END;
GO

-- ============================================================
-- STEP 8 — Triggers for new tables
-- ============================================================

IF OBJECT_ID('trg_StrategyPerformance_updated_at', 'TR') IS NULL
BEGIN
    EXEC('
    CREATE TRIGGER trg_StrategyPerformance_updated_at
    ON StrategyPerformance AFTER UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        UPDATE StrategyPerformance SET updated_at = SYSUTCDATETIME()
        WHERE id IN (SELECT id FROM inserted);
    END');
    PRINT 'STEP 8: Created trigger trg_StrategyPerformance_updated_at';
END
ELSE
    PRINT 'STEP 8: Trigger already exists — skipped';
GO

-- ============================================================
-- STEP 9 — Post-migration verification (read-only)
-- If any SELECT fails, the migration has a problem.
-- ============================================================

PRINT '';
PRINT '--- POST-MIGRATION VERIFICATION ---';
GO

-- Verify new tables exist
SELECT 'ScoringVersion'      AS [table], COUNT(*) AS rows FROM ScoringVersion
UNION ALL
SELECT 'SignalPostMortem',   COUNT(*) FROM SignalPostMortem
UNION ALL
SELECT 'StrategyPerformance',COUNT(*) FROM StrategyPerformance;
GO

-- Verify new columns on Signals
SELECT TOP 1
    id, signal_type, direction,
    label, reason, action,
    market_context, missing_data_fields, scoring_version_id
FROM Signals
ORDER BY id DESC;
GO

-- Verify new columns on SignalPerformance
SELECT TOP 1
    id, signal_id, horizon_days, result_label,
    max_drawdown_pct, volatility_pct, outcome, outcome_reason
FROM SignalPerformance
ORDER BY id DESC;
GO

-- Verify ScoringVersion v1.0 was seeded
SELECT id, version_name, active_from, active_to
FROM ScoringVersion
WHERE version_name = 'v1.0';
GO

-- Verify existing rows are readable (no schema conflict)
SELECT COUNT(*) AS existing_signals           FROM Signals;
SELECT COUNT(*) AS existing_signal_performance FROM SignalPerformance;
GO

PRINT '';
PRINT '============================================================';
PRINT 'Migration V2.0 complete: ' + CONVERT(VARCHAR, SYSUTCDATETIME(), 120);
PRINT 'Verify output above before proceeding.';
PRINT 'If all rows show without error, migration is safe.';
PRINT '============================================================';
GO
