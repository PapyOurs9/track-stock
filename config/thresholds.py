"""
config/thresholds.py
All numeric thresholds used by the scoring engine and alert engine.
Centralised here so they can be tuned without touching business logic.
"""

# --- RSI ---
RSI_OVERSOLD   = 30
RSI_OVERBOUGHT = 70

# --- Volume ratio (current / 20d average) ---
VOLUME_RATIO_LOW    = 0.5
VOLUME_RATIO_NORMAL = 1.0
VOLUME_RATIO_HIGH   = 1.5
VOLUME_RATIO_SPIKE  = 2.0

# --- ATR as % of price (stocks) ---
ATR_PCT_LOW    = 1.0
ATR_PCT_MEDIUM = 2.0
ATR_PCT_HIGH   = 4.0
ATR_PCT_VERY_HIGH = 7.0

# --- ATR as % of price (crypto — higher baseline) ---
CRYPTO_ATR_PCT_LOW      = 3.0
CRYPTO_ATR_PCT_MEDIUM   = 6.0
CRYPTO_ATR_PCT_HIGH     = 10.0
CRYPTO_ATR_PCT_VERY_HIGH = 15.0

# --- Drawdown from 52-week high ---
DRAWDOWN_MILD     = 5.0
DRAWDOWN_MODERATE = 15.0
DRAWDOWN_SEVERE   = 30.0
DRAWDOWN_EXTREME  = 50.0

# --- Annualised volatility (stocks) ---
VOL_LOW    = 15.0
VOL_MEDIUM = 25.0
VOL_HIGH   = 40.0
VOL_EXTREME = 60.0

# --- Annualised volatility (crypto) ---
CRYPTO_VOL_LOW    = 30.0
CRYPTO_VOL_MEDIUM = 60.0
CRYPTO_VOL_HIGH   = 100.0

# --- Valuation ---
PE_RATIO_CHEAP      = 0.5   # relative to sector median
PE_RATIO_FAIR_LOW   = 0.8
PE_RATIO_FAIR_HIGH  = 1.2
PE_RATIO_EXPENSIVE  = 2.0

EV_EBITDA_CHEAP     = 8.0
EV_EBITDA_FAIR_LOW  = 15.0
EV_EBITDA_FAIR_HIGH = 25.0
EV_EBITDA_EXPENSIVE = 40.0

PB_CHEAP     = 1.0
PB_FAIR      = 2.0
PB_HIGH      = 5.0
PB_EXTREME   = 10.0

# --- EPS growth ---
EPS_GROWTH_STRONG   = 30.0
EPS_GROWTH_GOOD     = 15.0
EPS_GROWTH_WEAK     = 0.0
EPS_GROWTH_BAD      = -15.0

# --- Crypto cycle ---
FEAR_GREED_EXTREME_FEAR  = 20
FEAR_GREED_FEAR          = 40
FEAR_GREED_NEUTRAL       = 60
FEAR_GREED_GREED         = 80

BTC_DOMINANCE_HIGH  = 60.0
BTC_DOMINANCE_MID   = 50.0
BTC_DOMINANCE_LOW   = 40.0

# Days since halving → cycle phase
HALVING_EARLY_BULL_MAX  = 180
HALVING_BULL_RUN_MAX    = 540
HALVING_LATE_CYCLE_MAX  = 730

# ATH distance
ATH_DISTANCE_NEAR        = 10.0
ATH_DISTANCE_CORRECTION  = 30.0
ATH_DISTANCE_BEAR        = 50.0
ATH_DISTANCE_CAPITULATION = 70.0

# --- Conviction penalties ---
MISSING_DATA_PENALTY_PER_FIELD = 5
RISK_PENALTY_HIGH   = 15   # when RISK_SCORE > 75
RISK_PENALTY_MEDIUM = 7    # when RISK_SCORE > 50
RISK_THRESHOLD_HIGH   = 75
RISK_THRESHOLD_MEDIUM = 50

# --- Conviction bonuses ---
CONVICTION_ALIGNED_BONUS      = 10   # momentum AND valuation both > 65
CONVICTION_CONTRADICTED_PENALTY = -15  # momentum > 65 but valuation < 35
CRYPTO_ALIGNED_BONUS          = 12
CRYPTO_CONTRADICTED_PENALTY   = -10

# --- Signal score thresholds for labels ---
SCORE_STRONG_SIGNAL = 80
SCORE_WATCH         = 65
SCORE_NEUTRAL_HIGH  = 64
SCORE_CAUTION_HIGH  = 44
