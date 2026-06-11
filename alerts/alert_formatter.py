"""
alerts/alert_formatter.py
Builds formatted English alert messages for each alert type.
All messages are plain text — no Markdown to avoid escaping issues with Telegram.
"""

from database.models import ScoreBundle
from config.ai_labels import get_label, get_label_with_emoji


# ================================================================== Helpers

def _score_bar(score: int | None, width: int = 10) -> str:
    """Visual bar: score=70 → '███████░░░ 70/100'"""
    if score is None:
        return "N/A"
    filled = round((score / 100) * width)
    bar = '█' * filled + '░' * (width - filled)
    return f"{bar} {score}/100"


def _horizon_label(horizon: str) -> str:
    return {
        'SHORT_TERM':  'SHORT TERM  (days to weeks)',
        'MEDIUM_TERM': 'MEDIUM TERM (weeks to months)',
        'LONG_TERM':   'LONG TERM   (months to years)',
    }.get(horizon, horizon)


def _asset_emoji(asset_type: str) -> str:
    return {'STOCK': '🏢', 'ETF': '📦', 'CRYPTO': '🔗'}.get(asset_type, '📊')


def _direction_label(direction: str) -> str:
    return {
        'BULLISH': '📈 BULLISH',
        'BEARISH': '📉 BEARISH',
        'NEUTRAL': '➡️  NEUTRAL',
    }.get(direction, direction)


def _signal_action(conviction: int, momentum: int, risk: int,
                   valuation: int | None, direction: str) -> tuple[str, str, str]:
    """
    Returns (advisory_label, reason, context) based on score combination.
    Labels come from config/ai_labels.py — no trading language.
    """
    from config.ai_labels import get_label_with_emoji
    label = get_label_with_emoji(conviction)

    # ---- BULLISH signals
    if direction == 'BULLISH':
        if conviction >= 80 and momentum >= 70:
            return (
                label,   # "🟢 Strong Opportunity" or "🟩 Opportunity"
                "Strong momentum confirmed by high conviction. "
                "Price is above key moving averages with expanding volume.",
                "Conditions appear favourable based on current indicators. "
                "Monitor for continued confirmation. Advisory only.",
            )
        if conviction >= 70 and (valuation or 50) >= 60:
            return (
                label,
                "Valuation is attractive and conviction is solid, "
                "but momentum has not fully confirmed the move.",
                "Situation warrants monitoring. "
                "Wait for momentum confirmation before considering any action. "
                "Advisory only.",
            )
        if conviction >= 65 and momentum <= 45:
            return (
                label,
                "Fundamentals appear supportive but price momentum is weak. "
                "Risk of continued short-term softness.",
                "No clear entry signal yet. "
                "Re-evaluate when RSI crosses 50 or price reclaims EMA20. "
                "Advisory only.",
            )

    # ---- BEARISH signals
    if direction == 'BEARISH':
        if conviction >= 70 and risk >= 65:
            return (
                label,   # "🟠 Reduce Risk"
                "Elevated risk score combined with bearish momentum. "
                "Drawdown is accelerating from recent highs.",
                "Risk conditions are elevated. Review exposure. "
                "Advisory only — no action is recommended by this system.",
            )
        if conviction >= 65:
            return (
                label,
                "Bearish momentum with moderate conviction. "
                "No sharp reversal signal, but trend is weakening.",
                "Defensive posture may be warranted. "
                "Monitor for stabilisation above EMA200. Advisory only.",
            )

    # ---- NEUTRAL / default
    return (
        label,
        "Mixed signals across momentum, valuation and risk dimensions. "
        "No clear directional edge at this time.",
        "No action recommended. Keep on watchlist and re-run scan tomorrow.",
    )


# ================================================================== Alert builders

def format_opportunity_alert(bundle: ScoreBundle, horizon: str,
                              ticker_name: str = '') -> str:
    sig_label, reason, action = _signal_action(
        bundle.conviction_score or 0,
        bundle.momentum_score or 50,
        bundle.risk_score or 50,
        bundle.valuation_score,
        bundle.direction,
    )
    name_line = f" — {ticker_name}" if ticker_name else ""
    lines = [
        "🚨 Opportunity Alert",
        "",
        f"Asset    : {bundle.ticker}{name_line}",
        f"Type     : {bundle.asset_type}  {_asset_emoji(bundle.asset_type)}",
        f"Price    : ${bundle.price:,.4f}",
        f"Horizon  : {_horizon_label(horizon)}",
        f"Direction: {_direction_label(bundle.direction)}",
        "",
        "─" * 36,
        "SCORES",
        f"  Opportunity : {_score_bar(bundle.opportunity_score)}",
        f"  Risk        : {_score_bar(bundle.risk_score)}  (lower = safer)",
        f"  Momentum    : {_score_bar(bundle.momentum_score)}",
    ]
    if bundle.valuation_score is not None:
        lines.append(f"  Valuation   : {_score_bar(bundle.valuation_score)}")
    lines.append(f"  Conviction  : {_score_bar(bundle.conviction_score)}")
    lines += [
        "─" * 36,
        f"Signal : {sig_label}",
        "",
        "Reason :",
        reason,
        "",
        "Action :",
        action,
        "─" * 36,
        "⚠️  ADVISORY ONLY — No buy/sell order placed.",
        "    Always do your own due diligence.",
    ]
    if bundle.missing_fields:
        lines.append(f"[Data gaps: {', '.join(bundle.missing_fields)}]")
    return '\n'.join(lines)


def format_risk_alert(bundle: ScoreBundle, horizon: str,
                      ticker_name: str = '') -> str:
    name_line = f" — {ticker_name}" if ticker_name else ""
    lines = [
        "⚠️  Risk Alert",
        "",
        f"Asset    : {bundle.ticker}{name_line}",
        f"Type     : {bundle.asset_type}  {_asset_emoji(bundle.asset_type)}",
        f"Price    : ${bundle.price:,.4f}",
        f"Horizon  : {_horizon_label(horizon)}",
        "",
        "─" * 36,
        "RISK BREAKDOWN",
        f"  Risk Score  : {_score_bar(bundle.risk_score)}  ← ELEVATED",
        f"  Momentum    : {_score_bar(bundle.momentum_score)}",
        f"  Conviction  : {_score_bar(bundle.conviction_score)}",
        "─" * 36,
        "Signal : RISK WARNING / REDUCE EXPOSURE",
        "",
        "Reason :",
        "Risk score has crossed the alert threshold. "
        "Volatility or drawdown conditions are abnormal.",
        "",
        "Action :",
        "Review position sizing. Consider reducing exposure. "
        "Do not add to this position until risk normalises.",
        "─" * 36,
        "⚠️  ADVISORY ONLY — No order placed.",
    ]
    return '\n'.join(lines)


def format_momentum_alert(bundle: ScoreBundle, horizon: str,
                           ticker_name: str = '') -> str:
    name_line = f" — {ticker_name}" if ticker_name else ""
    direction = _direction_label(bundle.direction)
    lines = [
        "📈 Momentum Alert",
        "",
        f"Asset    : {bundle.ticker}{name_line}",
        f"Type     : {bundle.asset_type}  {_asset_emoji(bundle.asset_type)}",
        f"Price    : ${bundle.price:,.4f}",
        f"Horizon  : {_horizon_label(horizon)}",
        f"Direction: {direction}",
        "",
        "─" * 36,
        "MOMENTUM BREAKDOWN",
        f"  Momentum    : {_score_bar(bundle.momentum_score)}",
        f"  Risk        : {_score_bar(bundle.risk_score)}  (lower = safer)",
        f"  Conviction  : {_score_bar(bundle.conviction_score)}",
        "─" * 36,
        f"Signal : {bundle.signal_type.replace('_', ' ').title()}",
        "",
        "Reason :",
        "A technical momentum signal has triggered: "
        f"{bundle.signal_type.replace('_', ' ')}.",
        "",
        "Action :",
        "Confirm with volume and broader market context "
        "before acting on this signal.",
        "─" * 36,
        "⚠️  ADVISORY ONLY — No order placed.",
    ]
    return '\n'.join(lines)


def format_crypto_alert(bundle: ScoreBundle, horizon: str,
                         ticker_name: str = '',
                         fear_greed: int = None,
                         btc_dominance: float = None) -> str:
    sig_label, reason, action = _signal_action(
        bundle.conviction_score or 0,
        bundle.momentum_score or 50,
        bundle.risk_score or 50,
        None,
        bundle.direction,
    )
    name_line = f" — {ticker_name}" if ticker_name else ""
    lines = [
        "🔗 Crypto Alert",
        "",
        f"Asset    : {bundle.ticker}{name_line}",
        f"Price    : ${bundle.price:,.2f}",
        f"Horizon  : {_horizon_label(horizon)}",
        f"Direction: {_direction_label(bundle.direction)}",
        "",
        "─" * 36,
        "SCORES",
        f"  Opportunity : {_score_bar(bundle.opportunity_score)}",
        f"  Risk        : {_score_bar(bundle.risk_score)}  (lower = safer)",
        f"  Momentum    : {_score_bar(bundle.momentum_score)}",
        f"  Cycle       : {_score_bar(bundle.cycle_score)}",
        f"  Conviction  : {_score_bar(bundle.conviction_score)}",
    ]
    if fear_greed is not None:
        lines.append(f"\nMarket Sentiment : Fear & Greed = {fear_greed}/100")
    if btc_dominance is not None:
        lines.append(f"BTC Dominance    : {btc_dominance:.1f}%")
    lines += [
        "─" * 36,
        f"Signal : {sig_label}",
        "",
        "Reason :",
        reason,
        "",
        "Action :",
        action,
        "─" * 36,
        "⚠️  ADVISORY ONLY — No buy/sell order placed.",
        "    Crypto markets carry extreme risk.",
    ]
    if bundle.missing_fields:
        lines.append(f"[Data gaps: {', '.join(bundle.missing_fields)}]")
    return '\n'.join(lines)


def format_system_error(module: str, error: str, job: str = '') -> str:
    job_line = f"Job      : {job}\n" if job else ""
    return '\n'.join([
        "🔴 System Error — MarketAgent",
        "",
        f"Module   : {module}",
        f"{job_line}Error    : {error[:300]}",
        "",
        "The system will retry on the next scheduled run.",
        "Check logs for full stack trace.",
    ])


def format_weekly_report(stats: dict, strategy_rows: list[dict] | None = None) -> str:
    """
    Build the weekly Telegram report.

    Parameters
    ----------
    stats         : dict from build_weekly_stats()
    strategy_rows : list from get_strategy_summary() — V2 strategy insights.
                    Pass None (or omit) to skip the strategy section.
    """
    wr_7  = stats.get('win_rate_7d', 0)
    wr_30 = stats.get('win_rate_30d', 0)

    # ── Core win/loss section ─────────────────────────────────────────────────
    lines = [
        "📊 Weekly Performance Report",
        "=" * 36,
        f"  Period      : last 7 days",
        f"  Signals     : {stats.get('total_signals', 0)}",
        "",
        "  7-day Outcomes",
        f"    Wins       : {stats.get('wins', 0)}",
        f"    Losses     : {stats.get('losses', 0)}",
        f"    Neutral    : {stats.get('neutral', 0)}",
        f"    Pending    : {stats.get('pending', 0)}",
        "",
        f"  Win Rate 7d  : {wr_7:.1f}%",
        f"  Win Rate 30d : {wr_30:.1f}%",
    ]

    # ── V2: outcome breakdown ─────────────────────────────────────────────────
    good    = stats.get('outcome_good',    0)
    bad     = stats.get('outcome_bad',     0)
    neutral = stats.get('outcome_neutral', 0)
    if good or bad or neutral:
        lines += [
            "",
            "  Outcome Quality (30d)",
            f"    Good    : {good}",
            f"    Bad     : {bad}",
            f"    Neutral : {neutral}",
        ]

    # ── V2: risk metrics ──────────────────────────────────────────────────────
    avg_dd  = stats.get('avg_drawdown_pct',   0)
    avg_vol = stats.get('avg_volatility_pct', 0)
    avg_pnl = stats.get('avg_pnl_7d',         0)
    if avg_dd or avg_vol or avg_pnl:
        lines += [
            "",
            "  Risk Metrics (7d horizon, 30d window)",
            f"    Avg PnL      : {avg_pnl:+.2f}%",
            f"    Avg Drawdown : {avg_dd:.2f}%",
            f"    Avg Volatility: {avg_vol:.2f}%",
        ]

    # ── V2: post-mortem status ────────────────────────────────────────────────
    pm_pending  = stats.get('postmortem_pending_review', 0)
    pm_reviewed = stats.get('postmortem_reviewed',       0)
    pm_total    = stats.get('postmortem_total',          0)
    if pm_total:
        review_flag = "  ⚠️  REVIEW NEEDED" if pm_pending > 0 else "  ✔ All reviewed"
        lines += [
            "",
            "  Post-mortem Status (30d)",
            f"    Total      : {pm_total}",
            f"    Reviewed   : {pm_reviewed}",
            f"    Pending    : {pm_pending}{review_flag if pm_pending else ''}",
        ]

    # ── V2: strategy insights (top 5 dimensions) ──────────────────────────────
    if strategy_rows:
        lines += [
            "",
            "─" * 36,
            "  Strategy Insights (by win rate)",
        ]
        for i, row in enumerate(strategy_rows[:5], 1):
            wr   = row.get('win_rate_7d')
            wr_s = f"{wr:.1f}%" if wr is not None else "n/a"
            ret  = row.get('avg_return_7d')
            ret_s = f"{ret:+.2f}%" if ret is not None else "n/a"
            fp   = row.get('false_positive_rate')
            fp_s = f"{fp:.1f}%" if fp is not None else "n/a"
            lines.append(
                f"  {i}. {row.get('asset_type','?')}"
                f" | {row.get('horizon','?')}"
                f" | {row.get('signal_type','?')}"
            )
            lines.append(
                f"     n={row.get('total_signals',0)}"
                f"  WR={wr_s}"
                f"  Ret={ret_s}"
                f"  FP={fp_s}"
            )

    lines += [
        "=" * 36,
        "⚠️  Past performance does not guarantee future results.",
        "    Results are advisory only — not financial advice.",
        "    Any suggested rule changes require human approval.",
    ]
    return '\n'.join(lines)


# ================================================================== Router

def format_alert_message(bundle: ScoreBundle, horizon: str,
                          alert_type: str = 'OPPORTUNITY',
                          ticker_name: str = '',
                          fear_greed: int = None,
                          btc_dominance: float = None) -> str:
    """
    Route to the correct formatter based on alert_type.
    alert_type: 'OPPORTUNITY' | 'RISK' | 'MOMENTUM' | 'CRYPTO' | 'SYSTEM_ERROR'
    """
    if alert_type == 'RISK':
        return format_risk_alert(bundle, horizon, ticker_name)
    if alert_type == 'MOMENTUM':
        return format_momentum_alert(bundle, horizon, ticker_name)
    if alert_type == 'CRYPTO' or bundle.asset_type == 'CRYPTO':
        return format_crypto_alert(bundle, horizon, ticker_name,
                                   fear_greed, btc_dominance)
    return format_opportunity_alert(bundle, horizon, ticker_name)
