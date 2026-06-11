"""
scoring/scoring_engine.py
Pure scoring functions — no DB access, no side effects, no global state.

All functions are deterministic: same inputs → same outputs.
Each sub-score is independently bounded [0, 100] before weighting.
No single factor can dominate the final composite score.

Design rules:
  - Missing data → score = 50 (neutral) for that factor only
  - Missing data is tracked in ScoreBundle.missing_fields
  - Valuation returns None (not 50) when insufficient data is available
  - ATH is passed as a parameter — never hardcoded here
  - AI output labels come from config/ai_labels.py — never free text here
"""

from __future__ import annotations
import pandas as pd
import numpy as np
from datetime import date, datetime
from loguru import logger

from config import thresholds as T
from config.settings import (
    ASSET_TYPE_CRYPTO, ASSET_TYPE_STOCK, ASSET_TYPE_ETF,
    BTC_LAST_HALVING,
)
from config.ai_labels import get_label
from database.models import ScoreBundle


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> int:
    return int(max(lo, min(hi, round(value))))


# ════════════════════════════════════════════════════════════════ MOMENTUM

def calc_momentum_score(
    close: float,
    ema20: float | None,
    ema50: float | None,
    ema200: float | None,
    rsi14: float | None,
    macd_line: float | None,
    macd_signal_line: float | None,
    volume_ratio: float | None,
    asset_type: str = ASSET_TYPE_STOCK,
) -> tuple[int, list[str]]:
    """
    Returns (momentum_score 0-100, missing_fields list).

    EMA factor cap: full bullish alignment bonus is +20 (not +40).
    Maximum score_A contribution to final = 30 pts (weight 0.30 × 100).
    No single sub-factor can push the composite above its natural ceiling.
    """
    missing: list[str] = []

    # ── A: EMA position (0–100) ──────────────────────────────────────────────
    if ema20 is None and ema50 is None:
        score_a = 50
        missing.append("ema")
    else:
        pts = 0
        if ema200 and close > ema200: pts += 20
        if ema50  and close > ema50:  pts += 20
        if ema20  and close > ema20:  pts += 20
        # Alignment bonus capped at +20 / penalty capped at -20
        if all(x is not None for x in [ema20, ema50, ema200]):
            if ema20 > ema50 > ema200:   pts += 20   # full bull
            elif ema20 < ema50 < ema200: pts -= 20   # full bear
        score_a = clamp(pts)

    # ── B: RSI(14) (0–100) ───────────────────────────────────────────────────
    if rsi14 is None:
        score_b = 50
        missing.append("rsi14")
    elif rsi14 < 30:
        score_b = clamp(rsi14 / 30 * 40)
    elif rsi14 < 50:
        score_b = clamp(40 + (rsi14 - 30) / 20 * 20)
    elif rsi14 < 70:
        score_b = clamp(60 + (rsi14 - 50) / 20 * 30)
    else:
        # Overbought — light penalty (still positive, just capped)
        score_b = clamp(90 - (rsi14 - 70) / 30 * 20)

    # ── C: MACD (0–100) ──────────────────────────────────────────────────────
    if macd_line is None or macd_signal_line is None:
        score_c = 50
        missing.append("macd")
    else:
        diff = macd_line - macd_signal_line
        if   macd_line > 0 and diff > 0: score_c = 85
        elif macd_line > 0 and diff < 0: score_c = 55
        elif macd_line < 0 and diff > 0: score_c = 45
        else:                             score_c = 15

    # ── D: Volume ratio (0–100) ──────────────────────────────────────────────
    if volume_ratio is None:
        score_d = 50
        missing.append("volume_ratio")
    elif volume_ratio < T.VOLUME_RATIO_LOW:    score_d = 20
    elif volume_ratio < T.VOLUME_RATIO_NORMAL: score_d = 40
    elif volume_ratio < T.VOLUME_RATIO_HIGH:   score_d = 65
    elif volume_ratio < T.VOLUME_RATIO_SPIKE:  score_d = 80
    else:                                       score_d = 100

    score = clamp(
        score_a * 0.30 + score_b * 0.25 + score_c * 0.25 + score_d * 0.20
    )
    return score, missing


# ════════════════════════════════════════════════════════════════ VALUATION

def calc_valuation_score(
    pe_ratio: float | None,
    sector_median_pe: float | None,
    pb_ratio: float | None,
    ev_ebitda: float | None,
    eps_current: float | None,
    eps_previous: float | None,
) -> tuple[int | None, list[str]]:
    """
    Returns (valuation_score 0-100 or None, missing_fields).

    Returns None when all three primary metrics (P/E, P/B, EV/EBITDA)
    are unavailable — caller must show 'N/A' in Telegram message,
    not treat None as 50.

    Weights are redistributed proportionally when some factors are missing.
    """
    missing: list[str] = []
    available_factors: list[tuple[int, float]] = []  # (score, weight)

    # ── A: P/E relative (weight 0.35) ────────────────────────────────────────
    if pe_ratio is None or sector_median_pe is None or sector_median_pe == 0:
        missing.append("pe_ratio")
    elif pe_ratio <= 0:
        available_factors.append((20, 0.35))   # loss-making company
    else:
        rel = pe_ratio / sector_median_pe
        if   rel < 0.5:  sa = 95
        elif rel < 0.8:  sa = 80
        elif rel < 1.2:  sa = 60
        elif rel < 2.0:  sa = 35
        else:             sa = 10
        available_factors.append((sa, 0.35))

    # ── B: P/B (weight 0.20) ─────────────────────────────────────────────────
    if pb_ratio is None:
        missing.append("pb_ratio")
    else:
        if   pb_ratio < T.PB_CHEAP:   sb = 90
        elif pb_ratio < T.PB_FAIR:    sb = 75
        elif pb_ratio < T.PB_HIGH:    sb = 50
        elif pb_ratio < T.PB_EXTREME: sb = 30
        else:                          sb = 10
        available_factors.append((sb, 0.20))

    # ── C: EV/EBITDA (weight 0.25) ───────────────────────────────────────────
    if ev_ebitda is None:
        missing.append("ev_ebitda")
    elif ev_ebitda <= 0:
        available_factors.append((20, 0.25))
    else:
        if   ev_ebitda < T.EV_EBITDA_CHEAP:     sc = 90
        elif ev_ebitda < T.EV_EBITDA_FAIR_LOW:  sc = 70
        elif ev_ebitda < T.EV_EBITDA_FAIR_HIGH: sc = 45
        elif ev_ebitda < T.EV_EBITDA_EXPENSIVE: sc = 25
        else:                                    sc = 10
        available_factors.append((sc, 0.25))

    # ── D: EPS growth YoY (weight 0.20) ──────────────────────────────────────
    if eps_current is None or eps_previous is None or eps_previous == 0:
        missing.append("eps_growth")
    else:
        growth = (eps_current - eps_previous) / abs(eps_previous) * 100
        if   growth > T.EPS_GROWTH_STRONG: sd = 95
        elif growth > T.EPS_GROWTH_GOOD:   sd = 80
        elif growth > T.EPS_GROWTH_WEAK:   sd = 60
        elif growth > T.EPS_GROWTH_BAD:    sd = 35
        else:                               sd = 10
        available_factors.append((sd, 0.20))

    # ── Return None when no primary metric is available ──────────────────────
    if not available_factors:
        return None, missing

    # Redistribute weights proportionally among available factors
    total_weight = sum(w for _, w in available_factors)
    score = clamp(sum(s * (w / total_weight) for s, w in available_factors))
    return score, missing


# ════════════════════════════════════════════════════════════════ RISK

def calc_risk_score(
    atr14: float | None,
    close: float,
    high_52w: float | None,
    prices_20d: list[float] | None,
    asset_type: str = ASSET_TYPE_STOCK,
) -> tuple[int, list[str]]:
    """
    Returns (risk_score 0-100, missing_fields).
    Higher score = higher risk. 0 = safest, 100 = most dangerous.
    """
    missing: list[str] = []

    # ── A: ATR % of price (0–100) ────────────────────────────────────────────
    if atr14 is None or close == 0:
        score_a = 50
        missing.append("atr14")
    else:
        atr_pct = atr14 / close * 100
        thresholds = (
            [T.CRYPTO_ATR_PCT_LOW, T.CRYPTO_ATR_PCT_MEDIUM,
             T.CRYPTO_ATR_PCT_HIGH, T.CRYPTO_ATR_PCT_VERY_HIGH]
            if asset_type == ASSET_TYPE_CRYPTO
            else [T.ATR_PCT_LOW, T.ATR_PCT_MEDIUM,
                  T.ATR_PCT_HIGH, T.ATR_PCT_VERY_HIGH]
        )
        if   atr_pct < thresholds[0]: score_a = 10
        elif atr_pct < thresholds[1]: score_a = 25
        elif atr_pct < thresholds[2]: score_a = 50
        elif atr_pct < thresholds[3]: score_a = 75
        else:                          score_a = 95

    # ── B: Drawdown from 52W high (0–100) ────────────────────────────────────
    if high_52w is None or high_52w == 0:
        score_b = 50
        missing.append("high_52w")
    else:
        dd = (high_52w - close) / high_52w * 100
        if   dd < T.DRAWDOWN_MILD:     score_b = 10
        elif dd < T.DRAWDOWN_MODERATE: score_b = 30
        elif dd < T.DRAWDOWN_SEVERE:   score_b = 55
        elif dd < T.DRAWDOWN_EXTREME:  score_b = 75
        else:                           score_b = 95

    # ── C: Realised volatility 20d annualised (0–100) ────────────────────────
    if not prices_20d or len(prices_20d) < 5:
        score_c = 70   # conservative default when data scarce
        missing.append("vol_20d")
    else:
        rets = pd.Series(prices_20d).pct_change().dropna()
        vol = float(rets.std() * np.sqrt(252) * 100)

        if asset_type == ASSET_TYPE_CRYPTO:
            if   vol < T.CRYPTO_VOL_LOW:    score_c = 10
            elif vol < T.CRYPTO_VOL_MEDIUM: score_c = 35
            elif vol < T.CRYPTO_VOL_HIGH:   score_c = 65
            else:                            score_c = 90
        else:
            if   vol < T.VOL_LOW:     score_c = 10
            elif vol < T.VOL_MEDIUM:  score_c = 30
            elif vol < T.VOL_HIGH:    score_c = 55
            elif vol < T.VOL_EXTREME: score_c = 75
            else:                      score_c = 95

    score = clamp(score_a * 0.30 + score_b * 0.35 + score_c * 0.35)
    return score, missing


# ════════════════════════════════════════════════════════════════ CYCLE (crypto)

def calc_cycle_score(
    fear_greed_index: int | None,
    btc_dominance: float | None,
    ticker: str,
    close: float,
    ath: float | None,      # must be calculated dynamically — never hardcoded
) -> tuple[int, list[str]]:
    """
    Returns (cycle_score 0-100, missing_fields).
    Applies only to CRYPTO assets.
    ATH must be computed from AssetPrices by the caller.
    """
    missing: list[str] = []
    is_btc = ticker.upper().startswith("BTC")

    # ── A: Fear & Greed (weight 0.30) ────────────────────────────────────────
    if fear_greed_index is None:
        score_a = 50
        missing.append("fear_greed")
    elif fear_greed_index < T.FEAR_GREED_EXTREME_FEAR: score_a = 90
    elif fear_greed_index < T.FEAR_GREED_FEAR:         score_a = 75
    elif fear_greed_index < T.FEAR_GREED_NEUTRAL:      score_a = 50
    elif fear_greed_index < T.FEAR_GREED_GREED:        score_a = 30
    else:                                                score_a = 10

    # ── B: BTC dominance (weight 0.25) ───────────────────────────────────────
    if btc_dominance is None:
        score_b = 50
        missing.append("btc_dominance")
    else:
        dom = btc_dominance
        if is_btc:
            if   dom > T.BTC_DOMINANCE_HIGH: score_b = 80
            elif dom > T.BTC_DOMINANCE_MID:  score_b = 65
            elif dom > T.BTC_DOMINANCE_LOW:  score_b = 45
            else:                             score_b = 25
        else:
            if   dom < T.BTC_DOMINANCE_LOW:  score_b = 80
            elif dom < T.BTC_DOMINANCE_MID:  score_b = 65
            elif dom < T.BTC_DOMINANCE_HIGH: score_b = 40
            else:                             score_b = 20

    # ── C: Halving cycle phase (weight 0.25) ─────────────────────────────────
    try:
        last_halving = datetime.strptime(BTC_LAST_HALVING, "%Y-%m-%d").date()
        days_since = (date.today() - last_halving).days
        if   days_since < T.HALVING_EARLY_BULL_MAX:  score_c = 70
        elif days_since < T.HALVING_BULL_RUN_MAX:    score_c = 85
        elif days_since < T.HALVING_LATE_CYCLE_MAX:  score_c = 50
        else:                                          score_c = 30
    except Exception:
        score_c = 50
        missing.append("halving_date")

    # ── D: Distance from ATH (weight 0.20) ───────────────────────────────────
    if ath is None or ath == 0 or close == 0:
        score_d = 50
        missing.append("ath")
    else:
        dist = (ath - close) / ath * 100
        if   dist < T.ATH_DISTANCE_NEAR:          score_d = 25
        elif dist < T.ATH_DISTANCE_CORRECTION:    score_d = 50
        elif dist < T.ATH_DISTANCE_BEAR:           score_d = 70
        elif dist < T.ATH_DISTANCE_CAPITULATION:  score_d = 85
        else:                                       score_d = 95

    score = clamp(
        score_a * 0.30 + score_b * 0.25 + score_c * 0.25 + score_d * 0.20
    )
    return score, missing


# ════════════════════════════════════════════════════════════════ OPPORTUNITY

def calc_opportunity_score(
    momentum_score: int,
    risk_score: int,
    valuation_score: int | None = None,
    cycle_score: int | None     = None,
    asset_type: str = ASSET_TYPE_STOCK,
) -> int:
    inv_risk = 100 - risk_score

    if asset_type == ASSET_TYPE_CRYPTO:
        cs = cycle_score if cycle_score is not None else 50
        return clamp(momentum_score * 0.40 + cs * 0.35 + inv_risk * 0.25)

    if asset_type == ASSET_TYPE_ETF or valuation_score is None:
        # No valuation data available — rely on momentum and risk
        return clamp(momentum_score * 0.65 + inv_risk * 0.35)

    # STOCK with full data
    return clamp(
        momentum_score   * 0.50 +
        valuation_score  * 0.30 +
        inv_risk         * 0.20
    )


# ════════════════════════════════════════════════════════════════ CONVICTION

def calc_conviction_score(
    opportunity_score: int,
    momentum_score: int,
    risk_score: int,
    valuation_score: int | None,
    cycle_score: int | None,
    missing_fields: list[str],
    asset_type: str = ASSET_TYPE_STOCK,
) -> int:
    base = opportunity_score

    # ── Alignment bonus/penalty (only when valuation/cycle data exists) ──────
    if asset_type == ASSET_TYPE_CRYPTO:
        cs = cycle_score
        if cs is not None:
            if   momentum_score > 65 and cs > 65:  bonus = +12
            elif momentum_score > 65 and cs < 35:  bonus = -12
            else:                                   bonus = 0
        else:
            bonus = 0
    else:
        vs = valuation_score
        if vs is not None:
            if   momentum_score > 65 and vs > 65:  bonus = +10
            elif momentum_score > 65 and vs < 35:  bonus = -10
            else:                                   bonus = 0
        else:
            bonus = 0

    # ── Missing data penalty (capped at −20 total) ───────────────────────────
    missing_penalty = min(len(missing_fields) * T.MISSING_DATA_PENALTY_PER_FIELD, 20)

    # ── Risk penalty ─────────────────────────────────────────────────────────
    if   risk_score > T.RISK_THRESHOLD_HIGH:   risk_penalty = T.RISK_PENALTY_HIGH
    elif risk_score > T.RISK_THRESHOLD_MEDIUM: risk_penalty = T.RISK_PENALTY_MEDIUM
    else:                                        risk_penalty = 0

    return clamp(base + bonus - missing_penalty - risk_penalty)


# ════════════════════════════════════════════════════════════════ DIRECTION

def infer_direction(momentum_score: int, conviction_score: int) -> str:
    if momentum_score >= 65 and conviction_score >= 65:
        return "BULLISH"
    if momentum_score <= 35 and conviction_score >= 55:
        return "BEARISH"
    return "NEUTRAL"


# ════════════════════════════════════════════════════════════════ MAIN ENTRY

def score_asset(inp: dict) -> ScoreBundle:
    """
    Compute all scores for one asset.

    inp keys (all optional except ticker/watchlist_id/asset_type/close):
        watchlist_id, ticker, asset_type, close
        ema20, ema50, ema200, rsi14, macd_line, macd_signal_line
        volume_ratio, atr14, high_52w, prices_20d
        pe_ratio, sector_median_pe, pb_ratio, ev_ebitda
        eps_current, eps_previous
        fear_greed_index, btc_dominance, ath   ← crypto only

    Returns a fully populated ScoreBundle. Never raises.
    """
    asset_type = inp.get("asset_type", ASSET_TYPE_STOCK)
    all_missing: list[str] = []

    # ── Momentum ─────────────────────────────────────────────────────────────
    mom_score, m_miss = calc_momentum_score(
        close=inp.get("close", 0),
        ema20=inp.get("ema20"),
        ema50=inp.get("ema50"),
        ema200=inp.get("ema200"),
        rsi14=inp.get("rsi14"),
        macd_line=inp.get("macd_line"),
        macd_signal_line=inp.get("macd_signal_line"),
        volume_ratio=inp.get("volume_ratio"),
        asset_type=asset_type,
    )
    all_missing.extend(m_miss)

    # ── Risk ─────────────────────────────────────────────────────────────────
    risk_score, r_miss = calc_risk_score(
        atr14=inp.get("atr14"),
        close=inp.get("close", 0),
        high_52w=inp.get("high_52w"),
        prices_20d=inp.get("prices_20d"),
        asset_type=asset_type,
    )
    all_missing.extend(r_miss)

    # ── Valuation (STOCK only) ────────────────────────────────────────────────
    val_score: int | None = None
    if asset_type == ASSET_TYPE_STOCK:
        val_score, v_miss = calc_valuation_score(
            pe_ratio=inp.get("pe_ratio"),
            sector_median_pe=inp.get("sector_median_pe"),
            pb_ratio=inp.get("pb_ratio"),
            ev_ebitda=inp.get("ev_ebitda"),
            eps_current=inp.get("eps_current"),
            eps_previous=inp.get("eps_previous"),
        )
        all_missing.extend(v_miss)

    # ── Cycle (CRYPTO only) ───────────────────────────────────────────────────
    cycle_score: int | None = None
    if asset_type == ASSET_TYPE_CRYPTO:
        cycle_score, c_miss = calc_cycle_score(
            fear_greed_index=inp.get("fear_greed_index"),
            btc_dominance=inp.get("btc_dominance"),
            ticker=inp.get("ticker", ""),
            close=inp.get("close", 0),
            ath=inp.get("ath"),       # caller must compute this from DB
        )
        all_missing.extend(c_miss)

    # ── Opportunity + Conviction ──────────────────────────────────────────────
    opp_score  = calc_opportunity_score(
        mom_score, risk_score, val_score, cycle_score, asset_type
    )
    conv_score = calc_conviction_score(
        opp_score, mom_score, risk_score, val_score,
        cycle_score, all_missing, asset_type
    )

    direction  = infer_direction(mom_score, conv_score)
    label      = get_label(conv_score)

    return ScoreBundle(
        watchlist_id=inp["watchlist_id"],
        ticker=inp["ticker"],
        asset_type=asset_type,
        price=inp.get("close", 0),
        momentum_score=mom_score,
        valuation_score=val_score,     # may be None — caller must handle
        risk_score=risk_score,
        cycle_score=cycle_score,       # may be None
        opportunity_score=opp_score,
        conviction_score=conv_score,
        direction=direction,
        signal_type=_infer_signal_type(inp),
        missing_fields=all_missing,
    )


def _infer_signal_type(inp: dict) -> str:
    rsi      = inp.get("rsi14")
    macd     = inp.get("macd_line")
    macd_sig = inp.get("macd_signal_line")
    close    = inp.get("close", 0)
    ema200   = inp.get("ema200")
    fgi      = inp.get("fear_greed_index")

    if rsi and rsi < 30:   return "RSI_OVERSOLD"
    if rsi and rsi > 70:   return "RSI_OVERBOUGHT"
    if macd and macd_sig and macd > macd_sig and macd < 0:
        return "MACD_BULLISH_CROSS"
    if ema200 and close > ema200:
        return "PRICE_ABOVE_EMA200"
    if fgi and fgi < 20:   return "EXTREME_FEAR"
    return "SCAN"
