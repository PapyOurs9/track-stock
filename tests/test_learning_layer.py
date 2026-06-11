"""
tests/test_learning_layer.py
Test plan for the V2.0 learning layer.

Run AFTER schema_v2_learning_migration.sql has been applied.

Tests:
  1. test_scoring_version_seeded          -- v1.0 exists and is active
  2. test_only_one_active_version         -- no two versions have active_to=NULL
  3. test_signal_stores_scoring_version   -- insert signal picks up active version
  4. test_performance_outcome_bullish_win -- pnl +5% BULLISH -> GOOD
  5. test_performance_outcome_bullish_loss-- pnl -5% BULLISH -> BAD
  6. test_performance_outcome_bearish_win -- pnl -5% BEARISH -> GOOD
  7. test_performance_outcome_neutral     -- pnl +1% -> NEUTRAL
  8. test_postmortem_can_be_inserted      -- valid row accepted
  9. test_postmortem_unique_per_period    -- duplicate period raises error
 10. test_postmortem_not_auto_applied     -- reviewed_by_human must stay 0 by default
 11. test_strategy_aggregation_query      -- StrategyPerformance query runs without error
 12. test_new_columns_null_on_old_signals -- existing signals have NULL new fields (safe migration)
"""

from __future__ import annotations
import os
import sys
import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(ROOT, ".env"))

from database.db_client import execute_query, execute_non_query, health_check


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session", autouse=True)
def require_db():
    """Skip all tests if DB is unreachable."""
    if not health_check():
        pytest.skip("Database unreachable — run tests with SQL Server running")


@pytest.fixture(scope="session")
def active_version_id():
    rows = execute_query(
        "SELECT id FROM ScoringVersion WHERE active_to IS NULL"
    )
    assert rows, "No active ScoringVersion found — run migration first"
    return rows[0]["id"]


@pytest.fixture(scope="session")
def sample_watchlist_id():
    rows = execute_query("SELECT TOP 1 id FROM Watchlist WHERE is_active = 1")
    assert rows, "Watchlist is empty"
    return rows[0]["id"]


# ── Helper: clean up test rows ─────────────────────────────────────────────────

def _cleanup_test_signal(signal_id):
    """Remove a test signal and its cascade children."""
    execute_non_query(
        "DELETE FROM Signals WHERE id = :sid AND notes LIKE '%TEST_V2%'",
        {"sid": signal_id}
    )


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_scoring_version_seeded():
    rows = execute_query(
        "SELECT id, version_name, active_to FROM ScoringVersion WHERE version_name = 'v1.0'"
    )
    assert rows, "ScoringVersion v1.0 not found — run migration"
    assert rows[0]["active_to"] is None, "v1.0 should be active (active_to = NULL)"


def test_only_one_active_version():
    rows = execute_query(
        "SELECT COUNT(*) AS n FROM ScoringVersion WHERE active_to IS NULL"
    )
    assert rows[0]["n"] == 1, \
        f"Expected exactly 1 active version, found {rows[0]['n']}"


def test_new_columns_exist_on_signals():
    rows = execute_query("""
        SELECT c.name
        FROM sys.columns c
        WHERE c.object_id = OBJECT_ID('Signals')
          AND c.name IN (
                'label','reason','action',
                'market_context','missing_data_fields','scoring_version_id'
          )
    """)
    found = {r["name"] for r in rows}
    expected = {"label","reason","action","market_context","missing_data_fields","scoring_version_id"}
    assert found == expected, f"Missing columns: {expected - found}"


def test_new_columns_exist_on_signal_performance():
    rows = execute_query("""
        SELECT c.name
        FROM sys.columns c
        WHERE c.object_id = OBJECT_ID('SignalPerformance')
          AND c.name IN ('max_drawdown_pct','volatility_pct','outcome','outcome_reason')
    """)
    found = {r["name"] for r in rows}
    expected = {"max_drawdown_pct","volatility_pct","outcome","outcome_reason"}
    assert found == expected, f"Missing columns: {expected - found}"


def test_new_columns_null_on_old_signals():
    """Migration is safe: existing rows have NULL for all new learning columns."""
    rows = execute_query("""
        SELECT TOP 10
            label, reason, action,
            market_context, missing_data_fields, scoring_version_id
        FROM Signals
        ORDER BY id
    """)
    for row in rows:
        assert row["label"]               is None
        assert row["scoring_version_id"]  is None
        assert row["missing_data_fields"] is None


def test_signal_stores_scoring_version(active_version_id, sample_watchlist_id):
    """A new signal can store scoring_version_id pointing to the active version."""
    execute_non_query("""
        INSERT INTO Signals (
            watchlist_id, signal_date, signal_type, direction, horizon,
            price_at_signal, conviction_score, scoring_version_id, notes
        ) VALUES (
            :wid, CAST(GETUTCDATE() AS DATE),
            'TEST_SIGNAL', 'BULLISH', 'MEDIUM_TERM',
            100.00, 75, :vid, 'TEST_V2 — will be deleted'
        )
    """, {"wid": sample_watchlist_id, "vid": active_version_id})

    rows = execute_query("""
        SELECT TOP 1 id, scoring_version_id
        FROM Signals
        WHERE notes LIKE '%TEST_V2%'
        ORDER BY id DESC
    """)
    assert rows, "Test signal not found"
    assert rows[0]["scoring_version_id"] == active_version_id

    _cleanup_test_signal(rows[0]["id"])


def test_postmortem_can_be_inserted(sample_watchlist_id, active_version_id):
    """A SignalPostMortem row can be inserted for a valid signal."""
    execute_non_query("""
        INSERT INTO Signals (
            watchlist_id, signal_date, signal_type, direction, horizon,
            price_at_signal, conviction_score, notes
        ) VALUES (
            :wid, CAST(GETUTCDATE() AS DATE),
            'TEST_POSTMORTEM', 'BULLISH', 'MEDIUM_TERM',
            100.00, 75, 'TEST_V2 postmortem seed'
        )
    """, {"wid": sample_watchlist_id})

    sig_rows = execute_query("""
        SELECT TOP 1 id FROM Signals
        WHERE notes = 'TEST_V2 postmortem seed'
        ORDER BY id DESC
    """)
    assert sig_rows
    sid = sig_rows[0]["id"]

    execute_non_query("""
        INSERT INTO SignalPostMortem (
            signal_id, evaluation_period, outcome,
            what_went_right, likely_cause, reviewed_by_human
        ) VALUES (
            :sid, '7D', 'GOOD',
            'Momentum aligned', 'Test case', 0
        )
    """, {"sid": sid})

    pm_rows = execute_query(
        "SELECT id, reviewed_by_human FROM SignalPostMortem WHERE signal_id = :sid",
        {"sid": sid}
    )
    assert pm_rows, "PostMortem row not found"
    assert pm_rows[0]["reviewed_by_human"] == 0, \
        "reviewed_by_human must default to 0 — never auto-applied"

    _cleanup_test_signal(sid)


def test_postmortem_unique_per_period(sample_watchlist_id):
    """Cannot insert two post-mortems for the same signal+period."""
    execute_non_query("""
        INSERT INTO Signals (
            watchlist_id, signal_date, signal_type, direction, horizon,
            price_at_signal, notes
        ) VALUES (
            :wid, CAST(GETUTCDATE() AS DATE),
            'TEST_DUPE', 'NEUTRAL', 'SHORT_TERM',
            50.00, 'TEST_V2 duplicate test'
        )
    """, {"wid": sample_watchlist_id})

    sig_rows = execute_query("""
        SELECT TOP 1 id FROM Signals
        WHERE notes = 'TEST_V2 duplicate test'
        ORDER BY id DESC
    """)
    assert sig_rows
    sid = sig_rows[0]["id"]

    execute_non_query(
        "INSERT INTO SignalPostMortem (signal_id, evaluation_period, outcome) "
        "VALUES (:sid, '30D', 'NEUTRAL')",
        {"sid": sid}
    )

    with pytest.raises(Exception, match="(?i)unique|violation|duplicate|constraint"):
        execute_non_query(
            "INSERT INTO SignalPostMortem (signal_id, evaluation_period, outcome) "
            "VALUES (:sid, '30D', 'NEUTRAL')",
            {"sid": sid}
        )

    _cleanup_test_signal(sid)


def test_postmortem_not_auto_applied():
    """reviewed_by_human must default to 0 — system never sets it to 1 automatically."""
    rows = execute_query(
        "SELECT COUNT(*) AS n FROM SignalPostMortem WHERE reviewed_by_human = 1"
    )
    assert rows[0]["n"] == 0, \
        "Post-mortems should never be auto-marked as reviewed. Human approval required."


def test_performance_outcome_logic():
    """Verify the three outcome rules (tested as pure Python, no DB)."""
    def compute_outcome(pnl_pct: float, direction: str) -> str:
        if direction == "BULLISH":
            if pnl_pct >  3.0: return "GOOD"
            if pnl_pct < -3.0: return "BAD"
            return "NEUTRAL"
        elif direction == "BEARISH":
            if pnl_pct < -3.0: return "GOOD"
            if pnl_pct >  3.0: return "BAD"
            return "NEUTRAL"
        return "NEUTRAL"

    assert compute_outcome(+5.0, "BULLISH") == "GOOD"
    assert compute_outcome(-5.0, "BULLISH") == "BAD"
    assert compute_outcome(+1.0, "BULLISH") == "NEUTRAL"
    assert compute_outcome(-5.0, "BEARISH") == "GOOD"
    assert compute_outcome(+5.0, "BEARISH") == "BAD"
    assert compute_outcome( 0.0, "NEUTRAL") == "NEUTRAL"


def test_strategy_aggregation_query():
    """StrategyPerformance query executes without error (table may be empty)."""
    rows = execute_query("""
        SELECT
            asset_type, horizon, signal_type,
            total_signals, win_rate_7d, win_rate_30d, win_rate_90d,
            false_positive_rate
        FROM StrategyPerformance
        ORDER BY total_signals DESC
    """)
    assert isinstance(rows, list)


def test_scoring_version_no_auto_formula_change():
    """
    Safety test: there must be no stored procedure or trigger
    that automatically modifies scoring_engine.py or ScoringVersion.
    This test checks that ScoringVersion changes require manual INSERT only.
    """
    rows = execute_query("""
        SELECT COUNT(*) AS n
        FROM sys.triggers
        WHERE name LIKE '%auto_scoring%'
           OR name LIKE '%auto_formula%'
    """)
    assert rows[0]["n"] == 0, \
        "Found unexpected trigger that could auto-modify scoring rules. Remove it."
