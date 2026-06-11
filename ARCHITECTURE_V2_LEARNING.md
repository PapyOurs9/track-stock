# MarketAgent — Architecture V2 : Evolutionary Learning Layer
# Status: DESIGN ONLY — do not implement until validated
# Date: 2026-06-07

---

## 1. PRINCIPLE

The system must evolve from a scanner to a decision-support system.

Current flow (V1):
  Score asset -> Send alert -> Forget

Target flow (V2):
  Score asset -> Send alert -> Remember -> Evaluate later -> Propose adjustment -> You validate -> Rules change

Key rule:
  The system SUGGESTS. You DECIDE. Formulas never change automatically.

---

## 2. WHAT IS MISSING IN V1

Table             | Exists | Gap
------------------|--------|--------------------------------------------
Watchlist         | YES    | —
AssetPrices       | YES    | —
Signals           | YES    | Missing: label, reason, market_context, missing_data_fields, scoring_version_id
Alerts            | YES    | Missing: market_context snapshot
SignalPerformance  | YES    | Missing: max_drawdown, volatility, outcome_reason
SignalPostMortem   | NO     | Needs to be created
ScoringVersion     | NO     | Needs to be created
StrategyPerformance| NO     | Needs to be created

---

## 3. DATABASE CHANGES

### 3.1  ALTER TABLE Signals — add missing columns

New columns to add via migration:

  label                 VARCHAR(40)     NULL   -- e.g. 'STRONG BUY', 'AVOID' from ai_labels
  reason                NVARCHAR(500)   NULL   -- human-readable summary of why signal fired
  action                VARCHAR(20)     NULL   CHECK IN ('BUY','SELL','WATCH','AVOID','HOLD')
  market_context        NVARCHAR(1000)  NULL   -- JSON snapshot: fear_greed, btc_dominance, vix, etc.
  missing_data_fields   VARCHAR(300)    NULL   -- comma-separated list from ScoreBundle.missing_fields
  scoring_version_id    INT             NULL   FK -> ScoringVersion(id)

### 3.2  ALTER TABLE SignalPerformance — add missing columns

New columns:

  max_drawdown_pct      DECIMAL(10,4)   NULL   -- worst loss during period from entry price
  volatility_pct        DECIMAL(10,4)   NULL   -- annualised realised vol during period
  outcome               VARCHAR(10)     NULL   CHECK IN ('GOOD','BAD','NEUTRAL','PENDING')
  outcome_reason        NVARCHAR(300)   NULL   -- auto-generated text explaining the result

Logic change:
  outcome = GOOD    when pnl_pct > +3%  (direction BULLISH)  OR pnl_pct < -3% (direction BEARISH)
  outcome = BAD     when pnl_pct < -3%  (direction BULLISH)  OR pnl_pct > +3% (direction BEARISH)
  outcome = NEUTRAL when -3% <= pnl_pct <= +3%

### 3.3  NEW TABLE: ScoringVersion

  id                    INT             IDENTITY PK
  version_name          VARCHAR(50)     NOT NULL UNIQUE   -- e.g. 'v1.0', 'v1.1-rsi-weight-adj'
  active_from           DATE            NOT NULL
  active_to             DATE            NULL              -- NULL means currently active
  opportunity_formula   NVARCHAR(1000)  NULL              -- human description of formula
  risk_formula          NVARCHAR(1000)  NULL
  momentum_formula      NVARCHAR(1000)  NULL
  valuation_formula     NVARCHAR(1000)  NULL
  cycle_formula         NVARCHAR(1000)  NULL
  notes                 NVARCHAR(MAX)   NULL              -- why this version was created
  created_at            DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()

Rule: only ONE row may have active_to = NULL (currently active version).
Signals store scoring_version_id so old signals are always traceable even after formula changes.

### 3.4  NEW TABLE: SignalPostMortem

  id                        INT             IDENTITY PK
  signal_id                 INT             NOT NULL FK -> Signals(id)
  evaluation_period         VARCHAR(5)      NOT NULL CHECK IN ('7D','30D','90D')
  outcome                   VARCHAR(10)     NOT NULL CHECK IN ('GOOD','BAD','NEUTRAL')
  what_went_right           NVARCHAR(1000)  NULL
  what_went_wrong           NVARCHAR(1000)  NULL
  likely_cause              NVARCHAR(500)   NULL
  false_positive_reason     NVARCHAR(500)   NULL   -- why signal fired when it shouldn't have
  false_negative_reason     NVARCHAR(500)   NULL   -- why signal didn't fire when it should have
  suggested_rule_adjustment NVARCHAR(1000)  NULL   -- proposed change (NOT auto-applied)
  reviewed_by_human         BIT             NOT NULL DEFAULT 0
  review_date               DATE            NULL
  review_notes              NVARCHAR(500)   NULL
  created_at                DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()

  CONSTRAINT UQ_PostMortem_signal_period UNIQUE (signal_id, evaluation_period)

V1.1: post-mortems are written by deterministic rules (see section 6).
V2:   post-mortems are written by Claude API analysis (future).

### 3.5  NEW TABLE: StrategyPerformance

Aggregated view updated weekly by the learning job.

  id                    INT             IDENTITY PK
  asset_type            VARCHAR(10)     NOT NULL
  horizon               VARCHAR(15)     NOT NULL
  label                 VARCHAR(40)     NULL
  sector                VARCHAR(80)     NULL
  signal_type           VARCHAR(40)     NULL
  scoring_version_id    INT             NULL FK -> ScoringVersion(id)
  period_start          DATE            NOT NULL
  period_end            DATE            NOT NULL
  total_signals         INT             NOT NULL DEFAULT 0
  win_rate_7d           DECIMAL(6,2)    NULL
  win_rate_30d          DECIMAL(6,2)    NULL
  win_rate_90d          DECIMAL(6,2)    NULL
  avg_return_7d         DECIMAL(10,4)   NULL
  avg_return_30d        DECIMAL(10,4)   NULL
  avg_return_90d        DECIMAL(10,4)   NULL
  avg_drawdown          DECIMAL(10,4)   NULL
  false_positive_rate   DECIMAL(6,2)    NULL   -- signal fired, price went wrong direction
  false_negative_rate   DECIMAL(6,2)    NULL   -- signal should have fired but didn't (estimated)
  updated_at            DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()

---

## 4. EXECUTION FLOW — UPDATED

### V1 (current)
  collect_prices
    -> run_full_analysis        (returns ScoreBundles)
    -> evaluate_and_alert       (saves Signal, Alert, performance stubs)
    -> send Telegram

### V2 (target)
  collect_prices
    -> run_full_analysis        (returns ScoreBundles, same as V1)
    -> evaluate_and_alert       (EXTENDED — see below)
       |-> save Signal with scoring_version_id, label, reason, market_context
       |-> save Alert
       |-> insert_performance_stubs (J+7, J+30, J+90)
    -> send Telegram

  DAILY 22:00 UTC — performance_tracking (EXTENDED)
    -> find matured SignalPerformance rows
    -> compute pnl_pct, max_drawdown, volatility
    -> set outcome (GOOD/BAD/NEUTRAL) + outcome_reason
    -> write SignalPostMortem (deterministic rules, V1.1)

  SUNDAY 10:00 UTC — weekly_report (EXTENDED)
    -> update StrategyPerformance table
    -> build_weekly_stats (EXTENDED — see section 5)
    -> format_weekly_learning_report
    -> send Telegram

---

## 5. WEEKLY LEARNING REPORT — FORMAT

Telegram message, every Sunday 10:00 UTC.

---
MarketAgent — Weekly Learning Report
Week ending: {date}
Scoring version: {version_name}

PERFORMANCE SUMMARY
  Signals evaluated this week : {n}
  Win rate J+7   : {win_rate_7d}%
  Win rate J+30  : {win_rate_30d}%
  Win rate J+90  : {win_rate_90d}% (when available)

BEST PERFORMING
  Signal type    : {best_signal_type}
  Asset type     : {best_asset_type}
  Avg return     : {best_avg_return}%
  Win rate       : {best_win_rate}%

WORST PERFORMING
  Signal type    : {worst_signal_type}
  Asset type     : {worst_asset_type}
  Avg return     : {worst_avg_return}%
  Win rate       : {worst_win_rate}%

FALSE POSITIVES THIS WEEK: {fp_count}
  Examples: {fp_tickers}

FALSE NEGATIVES THIS WEEK: {fn_count} (estimated)

ASSETS WHERE MODEL WAS REPEATEDLY WRONG
  {repeated_errors_list}

SUGGESTED SCORING ADJUSTMENTS (REVIEW REQUIRED):
  {suggested_adjustments_list}

STRATEGIES TO TRUST MORE:
  {trust_more_list}

STRATEGIES TO REDUCE CONFIDENCE IN:
  {reduce_confidence_list}

Note: No rule has been changed automatically.
      Review suggestions above and confirm before adjusting.
---

---

## 6. DETERMINISTIC POST-MORTEM RULES (V1.1)

When a SignalPerformance row reaches outcome = BAD:

  IF direction = BULLISH AND pnl_pct < -10%:
    likely_cause = 'Strong reversal after bullish signal — possible momentum trap'
    suggested_rule_adjustment = 'Consider raising conviction threshold for this signal_type'

  IF direction = BULLISH AND pnl_pct < -3% AND max_drawdown_pct < -15%:
    likely_cause = 'Signal correct direction but excessive drawdown — risk score too low'
    suggested_rule_adjustment = 'Review ATR threshold for this asset_type'

  IF conviction_score >= 80 AND outcome = BAD:
    likely_cause = 'High conviction signal failed — possible missing_data_fields impact'
    what_went_wrong = 'Missing fields: {missing_data_fields}'

  IF signal_type = RSI_OVERSOLD AND outcome = BAD:
    likely_cause = 'RSI oversold in downtrend — trend context missing'
    suggested_rule_adjustment = 'Add EMA200 filter: RSI_OVERSOLD only valid when price > EMA200'

All post-mortems include:
  what_went_right  -- e.g. 'Signal correctly identified elevated momentum'
  reviewed_by_human = 0 (awaiting your review)

---

## 7. SCORING VERSION SYSTEM

V1.0 is seeded automatically on first run:
  version_name  = 'v1.0'
  active_from   = first signal date
  active_to     = NULL (currently active)
  notes         = 'Initial scoring formula — EMA 30% / RSI 25% / MACD 25% / Vol 20%'

When you decide to change a formula (after reviewing suggestions):
  1. INSERT new ScoringVersion row with new formulas
  2. SET active_to on old version = today
  3. SET active_from on new version = today
  New signals automatically pick up the active version.

Old signals keep their scoring_version_id — they are NEVER recalculated retroactively.
This allows fair comparison: V1.0 signals vs V1.1 signals side by side.

---

## 8. LEARNING RULES SUMMARY

What the system remembers:
  - Every alert sent (Alerts table)
  - Every score and all sub-scores (Signals table)
  - Every reason and context (Signals.reason, market_context)
  - Every outcome at J+7, J+30, J+90 (SignalPerformance)
  - Every post-mortem analysis (SignalPostMortem)
  - Every scoring version that was ever active (ScoringVersion)

What the system proposes but NEVER applies automatically:
  - Scoring threshold adjustments
  - Weight changes in formulas
  - Signal filter additions (e.g. EMA200 filter on RSI_OVERSOLD)

What requires your explicit validation:
  - Any change to scoring_engine.py
  - Any change to thresholds.py
  - Any new ScoringVersion row

---

## 9. NEW SCHEDULER JOBS

Job                       | Schedule          | New in V2?
--------------------------|-------------------|------------------
crypto_collect            | every 15 min      | NO
crypto_analyse            | every 1 hour      | NO
crypto_long               | daily 07:00 UTC   | NO
stocks_morning            | daily 08:00 UTC   | NO
stocks_evening            | daily 21:00 UTC   | NO
performance_tracking      | daily 22:00 UTC   | EXTENDED (postmortem)
weekly_report             | Sunday 10:00 UTC  | EXTENDED (learning)
strategy_performance_agg  | Sunday 09:00 UTC  | NEW — aggregate StrategyPerformance
scoring_version_seed      | on first run only | NEW — seed v1.0 row

---

## 10. NEW MODULES REQUIRED

Module                              | Purpose
------------------------------------|----------------------------------------------
tracking/postmortem_writer.py       | Deterministic post-mortem generation
tracking/strategy_aggregator.py     | Aggregate StrategyPerformance weekly
alerts/weekly_learning_formatter.py | Format the extended weekly Telegram report
db/schema_v2_learning.sql           | Migration script for all new tables/columns

---

## 11. TESTS REQUIRED BEFORE PRODUCTION

Test                                           | Type
-----------------------------------------------|----------
test_scoring_version_seeded_on_first_signal    | unit
test_signal_stores_scoring_version_id          | integration
test_performance_outcome_bullish_win           | unit
test_performance_outcome_bullish_loss          | unit
test_performance_outcome_bearish_win           | unit
test_postmortem_created_on_bad_signal          | integration
test_postmortem_not_auto_applied               | unit (safety)
test_strategy_aggregation_win_rates            | unit
test_weekly_report_includes_learning_section   | unit
test_scoring_version_change_does_not_alter_old_signals | regression

---

## 12. IMPLEMENTATION ROADMAP

Phase 1 — Database migration (do first, no code change)
  - Write schema_v2_learning.sql
  - ALTER Signals: add label, reason, action, market_context, missing_data_fields, scoring_version_id
  - ALTER SignalPerformance: add max_drawdown, volatility, outcome, outcome_reason
  - CREATE ScoringVersion, SignalPostMortem, StrategyPerformance
  - Seed ScoringVersion v1.0

Phase 2 — Extend existing code
  - alert_engine._fire_alert: populate new Signal fields
  - performance_tracker._update_row: compute drawdown, volatility, outcome
  - Write postmortem_writer.py (deterministic rules)
  - Write strategy_aggregator.py

Phase 3 — Scheduler + reporting
  - Add strategy_performance_agg job (Sunday 09:00)
  - Extend weekly_report job to call strategy_aggregator
  - Write weekly_learning_formatter.py

Phase 4 — Tests
  - Write all tests from section 11

Phase 5 — V2 (future, Claude API)
  - Replace deterministic post-mortem with Claude API analysis
  - Claude reads signal context + outcome and writes natural language post-mortem
  - Still requires human validation before rule changes

---
END OF ARCHITECTURE DOCUMENT
