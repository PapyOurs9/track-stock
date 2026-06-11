"""
database/models.py
Python dataclasses mirroring the SQL Server tables.
Used as typed containers when passing data between modules.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


@dataclass
class Asset:
    ticker: str
    name: str
    asset_type: str           # 'STOCK' | 'ETF' | 'CRYPTO'
    exchange: Optional[str]
    sector: Optional[str]
    currency: str = 'USD'
    is_active: bool = True
    notes: Optional[str] = None
    id: Optional[int] = None


@dataclass
class AssetPrice:
    watchlist_id: int
    price_date: date
    close_price: float
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    adj_close: Optional[float] = None
    volume: Optional[int] = None
    source: str = 'yfinance'
    id: Optional[int] = None


@dataclass
class Signal:
    watchlist_id: int
    signal_date: date
    signal_type: str
    direction: str            # 'BULLISH' | 'BEARISH' | 'NEUTRAL'
    horizon: str              # 'SHORT_TERM' | 'MEDIUM_TERM' | 'LONG_TERM'
    price_at_signal: float
    opportunity_score: Optional[int] = None
    risk_score: Optional[int] = None
    momentum_score: Optional[int] = None
    valuation_score: Optional[int] = None
    cycle_score: Optional[int] = None
    conviction_score: Optional[int] = None
    rsi_14: Optional[float] = None
    ema_20: Optional[float] = None
    ema_50: Optional[float] = None
    ema_200: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    atr_14: Optional[float] = None
    volume_ratio: Optional[float] = None
    notes: Optional[str] = None
    is_active: bool = True
    # V2 Learning Layer fields (nullable — backward-compatible)
    label: Optional[str] = None
    reason: Optional[str] = None
    action: Optional[str] = None              # BUY|SELL|WATCH|AVOID|HOLD
    market_context: Optional[str] = None
    missing_data_fields: Optional[str] = None
    scoring_version_id: Optional[int] = None
    id: Optional[int] = None


@dataclass
class Alert:
    signal_id: int
    watchlist_id: int
    alert_type: str
    message_text: str
    channel: str = 'TELEGRAM'
    recipient: Optional[str] = None
    delivery_status: str = 'PENDING'
    delivery_timestamp: Optional[datetime] = None
    error_detail: Optional[str] = None
    id: Optional[int] = None


@dataclass
class SignalPerformance:
    signal_id: int
    watchlist_id: int
    horizon_days: int         # 7 | 30 | 90
    price_at_signal: float
    check_date: Optional[date] = None
    price_at_check: Optional[float] = None
    pnl_pct: Optional[float] = None
    result_label: str = 'PENDING'   # 'WIN' | 'LOSS' | 'NEUTRAL' | 'PENDING'
    max_gain_pct: Optional[float] = None
    max_loss_pct: Optional[float] = None
    notes: Optional[str] = None
    id: Optional[int] = None


@dataclass
class CryptoMetrics:
    metric_date: date
    fear_greed_index: Optional[int] = None
    fear_greed_label: Optional[str] = None
    btc_dominance: Optional[float] = None
    total_market_cap: Optional[int] = None
    btc_price: Optional[float] = None
    eth_price: Optional[float] = None
    id: Optional[int] = None


@dataclass
class ProviderSymbol:
    """Maps a Watchlist asset to a provider-specific symbol."""
    watchlist_id:    int
    provider_name:   str    # 'YFINANCE' | 'COINGECKO' | etc.
    provider_symbol: str    # symbol the external API expects
    is_primary:      bool = True
    notes:           Optional[str] = None
    id:              Optional[int] = None


@dataclass
class ScoreBundle:
    """Transient container — holds all scores before writing to Signals table."""
    watchlist_id: int
    ticker: str
    asset_type: str
    price: float
    momentum_score: Optional[int] = None
    valuation_score: Optional[int] = None
    risk_score: Optional[int] = None
    cycle_score: Optional[int] = None
    opportunity_score: Optional[int] = None
    conviction_score: Optional[int] = None
    direction: str = 'NEUTRAL'
    signal_type: str = 'SCAN'
    missing_fields: list = field(default_factory=list)


# ── V2 Learning Layer ─────────────────────────────────────────────────────────

@dataclass
class Portfolio:
    name: str
    currency: str = 'USD'
    description: Optional[str] = None
    is_active: bool = True
    id: Optional[int] = None


@dataclass
class PortfolioPosition:
    portfolio_id: int
    watchlist_id: int
    entry_date: date
    entry_price: float
    quantity: float
    direction: str = 'LONG'           # 'LONG' | 'SHORT'
    status: str = 'OPEN'              # 'OPEN' | 'CLOSED' | 'PARTIAL'
    signal_id: Optional[int] = None   # signal that triggered this position
    exit_date: Optional[date] = None
    exit_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    realized_pnl_pct: Optional[float] = None
    realized_pnl_usd: Optional[float] = None
    fees: Optional[float] = None
    notes: Optional[str] = None
    id: Optional[int] = None
