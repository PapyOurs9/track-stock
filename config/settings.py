"""
config/settings.py
Loads all configuration from environment variables.
All other modules import from here — never import os.getenv directly elsewhere.
"""

import os
from dotenv import load_dotenv

# Load .env from the project root (one level up from config/)
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '..', '.env'))


# --- Database ---
DB_SERVER   = os.getenv('DB_SERVER', 'localhost')
DB_NAME     = os.getenv('DB_NAME', 'MarketAgent')
DB_DRIVER   = os.getenv('DB_DRIVER', 'ODBC Driver 17 for SQL Server')
DB_USER     = os.getenv('DB_USER', '')      # empty = Windows Auth
DB_PASSWORD = os.getenv('DB_PASSWORD', '')

# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID   = os.getenv('TELEGRAM_CHAT_ID', '')

# --- External APIs ---
COINGECKO_API_KEY  = os.getenv('COINGECKO_API_KEY', '')
FRED_API_KEY       = os.getenv('FRED_API_KEY', '')
FINNHUB_API_KEY    = os.getenv('FINNHUB_API_KEY', '')
TWELVEDATA_API_KEY = os.getenv('TWELVEDATA_API_KEY', '')

# --- Scheduler cron expressions (UTC) ---
SCHEDULE_COLLECT        = os.getenv('SCHEDULE_COLLECT',        '0 8 * * 1-5')
SCHEDULE_ANALYZE        = os.getenv('SCHEDULE_ANALYZE',        '30 8 * * 1-5')
SCHEDULE_ALERTS         = os.getenv('SCHEDULE_ALERTS',         '0 9 * * 1-5')
SCHEDULE_TRACKING       = os.getenv('SCHEDULE_TRACKING',       '0 18 * * 1-5')
SCHEDULE_WEEKLY_REPORT  = os.getenv('SCHEDULE_WEEKLY_REPORT',  '0 10 * * 0')

# --- Alert thresholds ---
CONVICTION_SCORE_THRESHOLD = int(os.getenv('CONVICTION_SCORE_THRESHOLD', 70))
RISK_SCORE_MAX             = int(os.getenv('RISK_SCORE_MAX', 65))
ALERT_COOLDOWN_DAYS        = int(os.getenv('ALERT_COOLDOWN_DAYS', 3))

# --- Logging ---
LOG_LEVEL     = os.getenv('LOG_LEVEL', 'INFO')
LOG_ROTATION  = os.getenv('LOG_ROTATION', '1 day')
LOG_RETENTION = os.getenv('LOG_RETENTION', '30 days')

# --- Asset types ---
ASSET_TYPE_STOCK  = 'STOCK'
ASSET_TYPE_ETF    = 'ETF'
ASSET_TYPE_CRYPTO = 'CRYPTO'
ASSET_TYPE_FOREX  = 'FOREX'

# --- Signal directions ---
DIRECTION_BULLISH = 'BULLISH'
DIRECTION_BEARISH = 'BEARISH'
DIRECTION_NEUTRAL = 'NEUTRAL'

# --- Horizons ---
HORIZON_SHORT  = 'SHORT_TERM'
HORIZON_MEDIUM = 'MEDIUM_TERM'
HORIZON_LONG   = 'LONG_TERM'

# --- Performance tracking horizons (days) ---
TRACKING_HORIZONS = [7, 30, 90]

# --- Last BTC halving date (update after each halving) ---
BTC_LAST_HALVING = '2024-04-20'

# NOTE: Score/advisory labels are defined in config/ai_labels.py
# Use: from config.ai_labels import get_label, get_label_with_emoji


def build_db_connection_string() -> str:
    """Build pyodbc connection string from settings."""
    if DB_USER and DB_PASSWORD:
        return (
            f"DRIVER={{{DB_DRIVER}}};"
            f"SERVER={DB_SERVER};"
            f"DATABASE={DB_NAME};"
            f"UID={DB_USER};"
            f"PWD={DB_PASSWORD};"
        )
    # Windows Authentication (recommended for local deployment)
    return (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        f"DATABASE={DB_NAME};"
        f"Trusted_Connection=yes;"
    )
