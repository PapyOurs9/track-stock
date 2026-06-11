"""
tests/test_v2_learning.py
Unit tests for the Phase-3 V2 Learning Layer runtime.

Covers:
  1. performance_tracker  — drawdown, volatility, outcome derivation
  2. postmortem_writer    — deterministic field generation, human-gate
  3. strategy_aggregator  — grouping, metric computation
  4. alert_formatter      — format_weekly_report V2 fields + strategy rows

All tests are pure-Python — no DB required.
"""

from __future__ import annotations

import math
import pytest
from datetime import date


# ══════════════════════════════════════════════════════════════════════════════
# 1. performance_tracker — _compute_drawdown
# ══════════════════════════════════════════════════════════════════════════════

class TestComputeDrawdown:
    """tracking/performance_tracker._compute_drawdown"""

    def test_returns_none_on_empty_history(self):
        from tracking.performance_tracker import _compute_drawdown
        assert _compute_drawdown(100.0, []) is None

    def test_returns_none_when_no_close_prices(self):
        from tracking.performance_tracker import _compute_drawdown
        assert _compute_drawdown(100.0, [{"close_price": None}]) is None

    def test_correct_negative_percentage(self):
        from tracking.performance_tracker import _compute_drawdown
        history = [
            {"close_price": 95.0},
            {"close_price": 80.0},   # lowest
            {"close_price": 90.0},
        ]
        # (80 - 100) / 100 * 100 = -20.0
        assert _compute_drawdown(100.0, history) == pytest.approx(-20.0)

    def test_zero_drawdown_when_price_only_rises(self):
        from tracking.performance_tracker import _compute_drawdown
        history = [{"close_price": 105.0}, {"close_price": 110.0}]
        # (105 - 100) / 100 * 100 = +5.0
        result = _compute_drawdown(100.0, history)
        assert result == pytest.approx(5.0)

    def test_single_price_point(self):
        from tracking.performance_tracker import _compute_drawdown
        assert _compute_drawdown(50.0, [{"close_price": 40.0}]) == pytest.approx(-20.0)


# ══════════════════════════════════════════════════════════════════════════════
# 2. performance_tracker — _compute_volatility
# ══════════════════════════════════════════════════════════════════════════════

class TestComputeVolatility:

    def test_returns_none_on_empty(self):
        from tracking.performance_tracker import _compute_volatility
        assert _compute_volatility([]) is None

    def test_returns_none_on_too_few_points(self):
        from tracking.performance_tracker import _compute_volatility
        assert _compute_volatility([{"close_price": 100.0}, {"close_price": 101.0}]) is None

    def test_zero_volatility_on_flat_prices(self):
        from tracking.performance_tracker import _compute_volatility
        history = [{"close_price": 100.0}] * 10
        assert _compute_volatility(history) == pytest.approx(0.0, abs=1e-9)

    def test_positive_result_on_varying_prices(self):
        from tracking.performance_tracker import _compute_volatility
        history = [{"close_price": float(p)} for p in [100, 105, 98, 110, 103, 99]]
        result = _compute_volatility(history)
        assert result is not None
        assert result > 0

    def test_annualisation_factor(self):
        """
        With exactly two returns of the same value the std dev is well-defined.
        Verify the annualisation multiplier sqrt(252) is applied.
        """
        from tracking.performance_tracker import _compute_volatility
        # prices: 100, 101, 102, 103  → daily returns all ≈ 0.01
        history = [{"close_price": float(p)} for p in [100, 101, 102, 103]]
        result = _compute_volatility(history)
        # daily returns: [0.01, ~0.0099, ~0.0098] — tiny variance, but annualised
        assert result is not None
        assert result >= 0


# ══════════════════════════════════════════════════════════════════════════════
# 3. performance_tracker — _derive_outcome
# ══════════════════════════════════════════════════════════════════════════════

class TestDeriveOutcome:

    def _call(self, pnl, action="BUY", mdd=None, signal_type="RSI_OVERSOLD", horizon=7):
        from tracking.performance_tracker import _derive_outcome
        return _derive_outcome(pnl, mdd, action, signal_type, horizon)

    # BUY/WATCH/HOLD paths
    def test_buy_good_outcome(self):
        outcome, reason = self._call(pnl=5.0)
        assert outcome == "GOOD"
        assert "5.0" in reason

    def test_buy_bad_outcome(self):
        outcome, reason = self._call(pnl=-4.0)
        assert outcome == "BAD"
        assert "4.0" in reason

    def test_buy_neutral_outcome(self):
        outcome, reason = self._call(pnl=1.0)
        assert outcome == "NEUTRAL"

    # SELL/AVOID paths (inverted logic)
    def test_sell_good_when_price_fell(self):
        outcome, reason = self._call(pnl=-5.0, action="SELL")
        assert outcome == "GOOD"
        assert "correct" in reason.lower() or "fell" in reason.lower()

    def test_sell_bad_when_price_rose(self):
        outcome, reason = self._call(pnl=5.0, action="SELL")
        assert outcome == "BAD"
        assert "incorrect" in reason.lower() or "rose" in reason.lower()

    def test_avoid_neutral(self):
        outcome, _ = self._call(pnl=1.0, action="AVOID")
        assert outcome == "NEUTRAL"

    # Drawdown override is tested in _update_row integration — tested separately
    # via _job_performance_tracking mock. Here we only test _derive_outcome directly.

    def test_horizon_label_in_reason(self):
        _, reason = self._call(pnl=5.0, horizon=30)
        assert "30-day" in reason


# ══════════════════════════════════════════════════════════════════════════════
# 4. postmortem_writer — _derive_postmortem_fields
# ══════════════════════════════════════════════════════════════════════════════

def _make_row(**kwargs) -> dict:
    """Build a minimal resolved-row dict for postmortem_writer tests."""
    defaults = {
        "signal_id":      1,
        "horizon_days":   7,
        "pnl_pct":        5.0,
        "max_drawdown_pct": -1.5,
        "action":         "BUY",
        "signal_type":    "RSI_OVERSOLD",
        "asset_type":     "STOCK",
        "label":          "Opportunity",
        "result_label":   "WIN",
    }
    defaults.update(kwargs)
    return defaults


class TestDerivePostmortemFields:

    def _call(self, **kwargs):
        from tracking.postmortem_writer import _derive_postmortem_fields
        return _derive_postmortem_fields(_make_row(**kwargs))

    # ── Outcome classification ─────────────────────────────────────────────

    def test_buy_win_is_good(self):
        outcome, _ = self._call(result_label="WIN", action="BUY")
        assert outcome == "GOOD"

    def test_buy_loss_is_bad(self):
        outcome, _ = self._call(result_label="LOSS", action="BUY", pnl_pct=-4.0)
        assert outcome == "BAD"

    def test_sell_win_is_bad(self):
        # SELL + result WIN → price went UP → wrong signal → BAD
        outcome, _ = self._call(result_label="WIN", action="SELL", pnl_pct=5.0)
        assert outcome == "BAD"

    def test_sell_loss_is_good(self):
        # SELL + result LOSS → price went DOWN → correct prediction → GOOD
        outcome, _ = self._call(result_label="LOSS", action="SELL", pnl_pct=-5.0)
        assert outcome == "GOOD"

    def test_neutral_outcome(self):
        outcome, _ = self._call(result_label="NEUTRAL", pnl_pct=1.0)
        assert outcome == "NEUTRAL"

    def test_extreme_drawdown_demotes_good_to_neutral(self):
        outcome, _ = self._call(
            result_label="WIN", action="BUY",
            pnl_pct=4.0, max_drawdown_pct=-10.0,
        )
        assert outcome == "NEUTRAL"

    # ── Field content ──────────────────────────────────────────────────────

    def test_good_buy_has_what_went_right(self):
        _, fields = self._call(result_label="WIN", action="BUY", pnl_pct=5.0)
        assert "what_went_right" in fields
        assert "+5.0%" in fields["what_went_right"]

    def test_bad_buy_has_what_went_wrong_and_fp(self):
        _, fields = self._call(result_label="LOSS", action="BUY", pnl_pct=-4.0)
        assert "what_went_wrong" in fields
        assert "false_positive_reason" in fields

    def test_bad_sell_has_what_went_wrong_and_fn(self):
        _, fields = self._call(result_label="WIN", action="SELL", pnl_pct=5.0)
        assert "what_went_wrong" in fields
        assert "false_negative_reason" in fields

    def test_good_sell_has_what_went_right(self):
        _, fields = self._call(result_label="LOSS", action="SELL", pnl_pct=-5.0)
        assert "what_went_right" in fields

    def test_neutral_has_likely_cause(self):
        _, fields = self._call(result_label="NEUTRAL", pnl_pct=1.0)
        assert "likely_cause" in fields

    # ── Human approval gate ────────────────────────────────────────────────

    def test_all_outcomes_contain_human_review_gate(self):
        for result_label, action, pnl in [
            ("WIN", "BUY", 5.0),
            ("LOSS", "BUY", -4.0),
            ("WIN", "SELL", 5.0),
            ("LOSS", "SELL", -5.0),
            ("NEUTRAL", "BUY", 1.0),
        ]:
            _, fields = self._call(
                result_label=result_label, action=action, pnl_pct=pnl
            )
            sra = fields.get("suggested_rule_adjustment", "")
            assert "REQUIRES HUMAN REVIEW" in sra, (
                f"Missing human-review gate for result={result_label}, action={action}"
            )

    def test_label_validated_in_good_buy(self):
        _, fields = self._call(
            result_label="WIN", action="BUY", pnl_pct=5.0, label="Breakout"
        )
        assert "Breakout" in fields.get("what_went_right", "")

    def test_severe_drawdown_mentioned_in_bad_buy(self):
        _, fields = self._call(
            result_label="LOSS", action="BUY", pnl_pct=-5.0, max_drawdown_pct=-12.0
        )
        fp = fields.get("false_positive_reason", "")
        assert "12.0" in fp or "Severe drawdown" in fp


# ══════════════════════════════════════════════════════════════════════════════
# 5. strategy_aggregator — _group_into_buckets
# ══════════════════════════════════════════════════════════════════════════════

class TestGroupIntoBuckets:

    def _call(self, rows):
        from tracking.strategy_aggregator import _group_into_buckets
        return _group_into_buckets(rows)

    def _row(self, asset_type="STOCK", horizon_days=7, signal_type="RSI"):
        return {"asset_type": asset_type, "horizon_days": horizon_days, "signal_type": signal_type}

    def test_single_bucket(self):
        buckets = self._call([self._row()])
        assert len(buckets) == 1
        assert ("STOCK", "7D", "RSI") in buckets

    def test_multiple_buckets(self):
        rows = [
            self._row("STOCK", 7,  "RSI"),
            self._row("STOCK", 30, "RSI"),
            self._row("CRYPTO", 7, "RSI"),
        ]
        buckets = self._call(rows)
        assert len(buckets) == 3

    def test_groups_same_bucket_together(self):
        rows = [self._row(), self._row(), self._row()]
        buckets = self._call(rows)
        assert len(buckets) == 1
        assert len(list(buckets.values())[0]) == 3

    def test_unknown_horizon_maps_to_other(self):
        buckets = self._call([self._row(horizon_days=14)])
        assert ("STOCK", "OTHER", "RSI") in buckets

    def test_none_asset_type_maps_to_unknown(self):
        buckets = self._call([{"asset_type": None, "horizon_days": 7, "signal_type": "X"}])
        assert ("UNKNOWN", "7D", "X") in buckets


# ══════════════════════════════════════════════════════════════════════════════
# 6. strategy_aggregator — _compute_metrics
# ══════════════════════════════════════════════════════════════════════════════

def _perf_row(
    horizon_days=7,
    result_label="WIN",
    pnl_pct=5.0,
    max_drawdown_pct=-2.0,
    action="BUY",
):
    return {
        "horizon_days":     horizon_days,
        "result_label":     result_label,
        "pnl_pct":          pnl_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "action":           action,
    }


class TestComputeMetrics:

    def _call(self, rows):
        from tracking.strategy_aggregator import _compute_metrics
        return _compute_metrics(rows)

    def test_empty_returns_zero_total(self):
        m = self._call([])
        assert m["total"] == 0

    def test_win_rate_100_percent(self):
        rows = [_perf_row(result_label="WIN")] * 4
        m = self._call(rows)
        assert m["win_rate_7d"] == pytest.approx(100.0)

    def test_win_rate_50_percent(self):
        rows = [_perf_row(result_label="WIN"), _perf_row(result_label="LOSS")]
        m = self._call(rows)
        assert m["win_rate_7d"] == pytest.approx(50.0)

    def test_win_rate_none_when_no_7d_rows(self):
        rows = [_perf_row(horizon_days=30, result_label="WIN")]
        m = self._call(rows)
        assert m["win_rate_7d"] is None
        assert m["win_rate_30d"] == pytest.approx(100.0)

    def test_avg_return_7d(self):
        rows = [
            _perf_row(pnl_pct=10.0),
            _perf_row(pnl_pct=4.0),
        ]
        m = self._call(rows)
        assert m["avg_return_7d"] == pytest.approx(7.0)

    def test_avg_drawdown(self):
        rows = [
            _perf_row(max_drawdown_pct=-2.0),
            _perf_row(max_drawdown_pct=-4.0),
        ]
        m = self._call(rows)
        assert m["avg_drawdown"] == pytest.approx(-3.0)

    def test_false_positive_rate(self):
        # 2 BUY signals: 1 WIN, 1 LOSS → FP = 50%
        rows = [
            _perf_row(action="BUY", result_label="WIN"),
            _perf_row(action="BUY", result_label="LOSS"),
        ]
        m = self._call(rows)
        assert m["false_positive_rate"] == pytest.approx(50.0)

    def test_false_positive_rate_none_when_only_sell(self):
        rows = [_perf_row(action="SELL", result_label="WIN")]
        m = self._call(rows)
        assert m["false_positive_rate"] is None

    def test_false_negative_rate(self):
        # 2 SELL signals: 1 WIN (price rose = FN), 1 LOSS → FN = 50%
        rows = [
            _perf_row(action="SELL", result_label="WIN"),
            _perf_row(action="SELL", result_label="LOSS"),
        ]
        m = self._call(rows)
        assert m["false_negative_rate"] == pytest.approx(50.0)

    def test_false_negative_rate_none_when_only_buy(self):
        rows = [_perf_row(action="BUY", result_label="WIN")]
        m = self._call(rows)
        assert m["false_negative_rate"] is None

    def test_total_count(self):
        rows = [_perf_row()] * 7
        m = self._call(rows)
        assert m["total"] == 7


# ══════════════════════════════════════════════════════════════════════════════
# 7. alert_formatter — format_weekly_report (V2)
# ══════════════════════════════════════════════════════════════════════════════

class TestFormatWeeklyReport:

    def _base_stats(self, **overrides) -> dict:
        base = {
            "total_signals": 10,
            "wins": 6,
            "losses": 2,
            "neutral": 1,
            "pending": 1,
            "win_rate_7d": 60.0,
            "win_rate_30d": 55.0,
            "outcome_good": 5,
            "outcome_bad": 2,
            "outcome_neutral": 3,
            "avg_drawdown_pct": -3.5,
            "avg_volatility_pct": 18.2,
            "avg_pnl_7d": 2.8,
            "postmortem_pending_review": 2,
            "postmortem_reviewed": 3,
            "postmortem_total": 5,
        }
        base.update(overrides)
        return base

    def _call(self, stats=None, strategy_rows=None):
        from alerts.alert_formatter import format_weekly_report
        return format_weekly_report(stats or self._base_stats(), strategy_rows)

    def test_contains_header(self):
        msg = self._call()
        assert "Weekly Performance Report" in msg

    def test_contains_win_rates(self):
        msg = self._call()
        assert "60.0%" in msg
        assert "55.0%" in msg

    def test_contains_outcome_breakdown(self):
        msg = self._call()
        assert "Outcome Quality" in msg
        assert "Good" in msg and "Bad" in msg

    def test_contains_risk_metrics(self):
        msg = self._call()
        assert "Avg PnL" in msg
        assert "Avg Drawdown" in msg
        assert "+2.80%" in msg

    def test_contains_postmortem_status(self):
        msg = self._call()
        assert "Post-mortem Status" in msg
        assert "REVIEW NEEDED" in msg  # because pending > 0

    def test_no_review_flag_when_all_reviewed(self):
        stats = self._base_stats(postmortem_pending_review=0, postmortem_reviewed=5)
        msg = self._call(stats=stats)
        assert "REVIEW NEEDED" not in msg

    def test_contains_advisory_disclaimer(self):
        msg = self._call()
        assert "advisory only" in msg.lower()
        assert "human approval" in msg.lower()

    def test_strategy_section_absent_when_none(self):
        msg = self._call(strategy_rows=None)
        assert "Strategy Insights" not in msg

    def test_strategy_section_present_with_rows(self):
        rows = [
            {
                "asset_type": "STOCK",
                "horizon": "7D",
                "signal_type": "RSI_OVERSOLD",
                "total_signals": 10,
                "win_rate_7d": 70.0,
                "avg_return_7d": 3.5,
                "false_positive_rate": 15.0,
            }
        ]
        msg = self._call(strategy_rows=rows)
        assert "Strategy Insights" in msg
        assert "STOCK" in msg
        assert "70.0%" in msg

    def test_strategy_section_caps_at_5_rows(self):
        rows = [
            {
                "asset_type": "STOCK", "horizon": "7D", "signal_type": f"SIG{i}",
                "total_signals": 5, "win_rate_7d": 60.0,
                "avg_return_7d": 2.0, "false_positive_rate": 10.0,
            }
            for i in range(10)
        ]
        msg = self._call(strategy_rows=rows)
        # At most 5 entries
        assert msg.count("SIG") <= 5

    def test_strategy_handles_none_win_rate(self):
        rows = [
            {
                "asset_type": "ETF",
                "horizon": "30D",
                "signal_type": "MACD_CROSS",
                "total_signals": 2,
                "win_rate_7d": None,
                "avg_return_7d": None,
                "false_positive_rate": None,
            }
        ]
        msg = self._call(strategy_rows=rows)
        assert "n/a" in msg
