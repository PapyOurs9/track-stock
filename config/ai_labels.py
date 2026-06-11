"""
config/ai_labels.py
Seven advisory-only output labels for the scoring engine.

Rules:
  - These are the ONLY labels that may appear in Telegram messages.
  - Labels must never sound like direct trading orders.
  - "Buy now", "Sell now", "Execute trade" are forbidden strings.
  - The label is advisory — it describes a market condition, not an action.
"""

from __future__ import annotations

# ── Label definitions ────────────────────────────────────────────────────────

# Maps (score_min, score_max) inclusive → advisory label
SCORE_TO_LABEL: dict[tuple[int, int], str] = {
    (85, 100): "Strong Opportunity",
    (70,  84): "Opportunity",
    (60,  69): "Watch",
    (45,  59): "Hold",
    (35,  44): "Wait",
    (20,  34): "Reduce Risk",
    ( 0,  19): "Avoid",
}

# Emoji associated with each label (for Telegram formatting)
LABEL_EMOJI: dict[str, str] = {
    "Strong Opportunity": "🟢",
    "Opportunity":        "🟩",
    "Watch":              "🔵",
    "Hold":               "⚪",
    "Wait":               "🟡",
    "Reduce Risk":        "🟠",
    "Avoid":              "🔴",
}

# Forbidden strings — enforced by test suite grep
FORBIDDEN_STRINGS = [
    "buy now", "sell now", "execute trade", "place order",
    "strong buy", "strong sell", "immediate buy",
]


def get_label(score: int) -> str:
    """Return the advisory label for a score in [0, 100]."""
    score = max(0, min(100, score))
    for (lo, hi), label in SCORE_TO_LABEL.items():
        if lo <= score <= hi:
            return label
    return "Hold"   # safe default


def get_label_with_emoji(score: int) -> str:
    """Return 'emoji Label' string for Telegram messages."""
    label = get_label(score)
    emoji = LABEL_EMOJI.get(label, "⚪")
    return f"{emoji} {label}"


def is_actionable(score: int) -> bool:
    """True if the label warrants sending a Telegram alert."""
    return get_label(score) in ("Strong Opportunity", "Opportunity", "Reduce Risk", "Avoid")
