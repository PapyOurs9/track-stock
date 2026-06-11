"""
alerts/alert_engine.py
Evaluates ScoreBundles against thresholds, classifies the alert type,
and orchestrates Signal creation → Alert DB row → Telegram send.
"""

from datetime import date
from loguru import logger

from database.models import ScoreBundle, Signal, Alert
from database.repositories import (
    alert_sent_recently, insert_signal, insert_alert,
    insert_performance_stubs, get_asset_by_ticker,
    get_active_scoring_version_id,
)
from alerts.alert_formatter import format_alert_message
from alerts.telegram_sender import send_telegram_message, send_system_error
from config.settings import (
    CONVICTION_SCORE_THRESHOLD, RISK_SCORE_MAX,
    ALERT_COOLDOWN_DAYS, HORIZON_SHORT, HORIZON_MEDIUM, HORIZON_LONG,
    ASSET_TYPE_CRYPTO,
)


# ── V2: label → DB action mapping ────────────────────────────────────────────
# Maps advisory labels (from config/ai_labels.py) to the action column values.
# CHECK constraint: action IN ('BUY','SELL','WATCH','AVOID','HOLD')
_LABEL_TO_ACTION: dict[str, str] = {
    "Strong Opportunity": "BUY",
    "Opportunity":        "BUY",
    "Watch":              "WATCH",
    "Hold":               "HOLD",
    "Wait":               "HOLD",
    "Reduce Risk":        "SELL",
    "Avoid":              "AVOID",
}


def _build_market_context(
    bundle: ScoreBundle,
    fear_greed: int | None,
    btc_dominance: float | None,
) -> str:
    """
    Build a compact market-context string stored in Signals.market_context.
    Format is human-readable key=value pairs — not JSON (avoids escaping issues
    in SQL Server NVARCHAR columns).
    """
    parts = [
        f"signal={bundle.signal_type}",
        f"direction={bundle.direction}",
        f"conviction={bundle.conviction_score}",
        f"momentum={bundle.momentum_score}",
        f"risk={bundle.risk_score}",
    ]
    if bundle.valuation_score is not None:
        parts.append(f"valuation={bundle.valuation_score}")
    if bundle.cycle_score is not None:
        parts.append(f"cycle={bundle.cycle_score}")
    if fear_greed is not None:
        parts.append(f"fear_greed={fear_greed}")
    if btc_dominance is not None:
        parts.append(f"btc_dom={btc_dominance:.1f}")
    return '; '.join(parts)


def evaluate_and_alert(bundles: list[ScoreBundle]) -> None:
    """
    Main entry point called by job_runner after analysis.
    For each bundle: decide alert type → check cooldown → fire.
    """
    triggered = skipped = failed = 0

    for bundle in bundles:
        try:
            alert_type = _classify_alert(bundle)
            if alert_type is None:
                skipped += 1
                continue

            if alert_sent_recently(bundle.watchlist_id, ALERT_COOLDOWN_DAYS):
                logger.debug(f"{bundle.ticker}: cooldown active — skipped.")
                skipped += 1
                continue

            _fire_alert(bundle, alert_type)
            triggered += 1

        except Exception as exc:
            logger.error(f"Alert evaluation error for {bundle.ticker}: {exc}")
            send_system_error(
                module='alert_engine',
                error=str(exc),
                job=f'evaluate {bundle.ticker}',
            )
            failed += 1

    logger.info(
        f"Alert engine complete — triggered={triggered}, "
        f"skipped={skipped}, failed={failed}."
    )


def _classify_alert(bundle: ScoreBundle) -> str | None:
    """
    Determine which type of alert to fire, or None to suppress.

    Priority order:
      1. RISK     — risk_score > threshold, regardless of conviction
      2. CRYPTO   — asset is CRYPTO and conviction >= threshold
      3. MOMENTUM — conviction >= threshold, direction BULLISH/BEARISH, momentum dominant
      4. OPPORTUNITY — default for stocks/ETFs meeting conviction threshold
    """
    conviction = bundle.conviction_score or 0
    risk       = bundle.risk_score or 0

    # Fire risk alert even below conviction threshold
    if risk > RISK_SCORE_MAX + 10 and bundle.direction == 'BEARISH':
        return 'RISK'

    # Below conviction threshold → suppress
    if conviction < CONVICTION_SCORE_THRESHOLD:
        return None

    if bundle.asset_type == ASSET_TYPE_CRYPTO:
        return 'CRYPTO'

    if bundle.signal_type in (
        'RSI_OVERSOLD', 'RSI_OVERBOUGHT',
        'MACD_BULLISH_CROSS', 'EMA_CROSSOVER',
    ):
        return 'MOMENTUM'

    return 'OPPORTUNITY'


def _fire_alert(bundle: ScoreBundle, alert_type: str) -> None:
    horizon = _infer_horizon(bundle)

    # Fetch human-readable name for the formatter
    asset_row   = get_asset_by_ticker(bundle.ticker)
    ticker_name = asset_row.get('name', '') if asset_row else ''

    # Fetch crypto context if needed
    fear_greed    = None
    btc_dominance = None
    if bundle.asset_type == ASSET_TYPE_CRYPTO:
        from database.repositories import get_latest_crypto_metrics
        cm = get_latest_crypto_metrics()
        if cm:
            fear_greed    = cm.get('fear_greed_index')
            btc_dominance = cm.get('btc_dominance')

    # Build message
    message = format_alert_message(
        bundle=bundle,
        horizon=horizon,
        alert_type=alert_type,
        ticker_name=ticker_name,
        fear_greed=fear_greed,
        btc_dominance=btc_dominance,
    )

    # ── V2: resolve label, action, reason, context, scoring version ──────────
    from config.ai_labels import get_label
    from alerts.alert_formatter import _signal_action

    label = get_label(bundle.conviction_score or 0)
    action = _LABEL_TO_ACTION.get(label, 'HOLD')

    sig_label_fmt, reason, _ = _signal_action(
        conviction=bundle.conviction_score or 0,
        momentum=bundle.momentum_score or 50,
        risk=bundle.risk_score or 50,
        valuation=bundle.valuation_score,
        direction=bundle.direction,
    )

    market_context = _build_market_context(bundle, fear_greed, btc_dominance)
    missing_str    = ','.join(bundle.missing_fields) if bundle.missing_fields else None
    sv_id          = get_active_scoring_version_id()

    # ── Persist Signal (V2-aware) ─────────────────────────────────────────────
    signal = Signal(
        watchlist_id=bundle.watchlist_id,
        signal_date=date.today(),
        signal_type=bundle.signal_type,
        direction=bundle.direction,
        horizon=horizon,
        price_at_signal=bundle.price,
        opportunity_score=bundle.opportunity_score,
        risk_score=bundle.risk_score,
        momentum_score=bundle.momentum_score,
        valuation_score=bundle.valuation_score,
        cycle_score=bundle.cycle_score,
        conviction_score=bundle.conviction_score,
        # V2 fields
        label=label,
        reason=reason[:500] if reason else None,
        action=action,
        market_context=market_context,
        missing_data_fields=missing_str,
        scoring_version_id=sv_id,
    )
    signal_id = insert_signal(signal)

    # Create performance tracking stubs (J+7, J+30, J+90)
    insert_performance_stubs(signal_id, bundle.watchlist_id, bundle.price)

    # Persist Alert row (PENDING)
    alert = Alert(
        signal_id=signal_id,
        watchlist_id=bundle.watchlist_id,
        alert_type=alert_type,
        message_text=message,
    )
    alert_id = insert_alert(alert)

    # Send via Telegram (updates DB row to SENT or FAILED)
    send_telegram_message(
        message=message,
        alert_id=alert_id,
        alert_type=alert_type,
    )

    logger.info(
        f"ALERT FIRED | {bundle.ticker} | type={alert_type} | "
        f"direction={bundle.direction} | conviction={bundle.conviction_score} | "
        f"signal_id={signal_id}"
    )


def _infer_horizon(bundle: ScoreBundle) -> str:
    """
    Map conviction score to a horizon label.
    SHORT_TERM is only valid for CRYPTO assets.
    STOCK and ETF assets use MEDIUM_TERM or LONG_TERM only.
    """
    conviction = bundle.conviction_score or 0
    is_crypto  = bundle.asset_type == ASSET_TYPE_CRYPTO

    if conviction >= 80:
        return HORIZON_MEDIUM
    if conviction >= 65:
        # SHORT_TERM permitted for crypto only
        return HORIZON_SHORT if is_crypto else HORIZON_MEDIUM
    return HORIZON_LONG
