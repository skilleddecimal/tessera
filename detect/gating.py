"""Layer 3: Adaptive Vision Gating — conditionally call vision based on rules confidence.

Three tiers:
  HIGH confidence (>= high_threshold):  Skip vision entirely
  MEDIUM confidence (>= low_threshold): Lightweight vision (validate only)
  LOW confidence (< low_threshold):     Full vision (enrichment + correction)

Thresholds adapt per pattern type based on historical accuracy from the
feedback store. Patterns where rules are consistently correct get lower
thresholds (less vision). Patterns where rules struggle get higher
thresholds (more vision).

Usage:
    from detect.gating import VisionGate
    gate = VisionGate(db_path='infographai.db')
    level = gate.decide(rules_result)
    # level is 'skip', 'validate', or 'full'
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, Optional

from .types import DetectionResult


class VisionGate:
    """Adaptive vision gating based on rules confidence and historical accuracy."""

    # Default thresholds (used when no historical data available)
    DEFAULT_HIGH = 0.85
    DEFAULT_LOW = 0.50

    def __init__(self, db_path: str = 'infographai.db'):
        self.db_path = db_path
        self._thresholds: Dict[str, Dict[str, float]] = {}
        self._load_thresholds()

    def _load_thresholds(self) -> None:
        """Load pattern-specific thresholds from historical accuracy data."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row

            # Check if accuracy_by_pattern table exists
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='accuracy_by_pattern'"
            ).fetchone()
            if not tables:
                conn.close()
                return

            rows = conn.execute('SELECT * FROM accuracy_by_pattern').fetchall()
            for row in rows:
                pattern = row['pattern_type']
                accuracy = row['rules_accuracy']
                total = row['total_count']

                if total < 3:
                    continue  # not enough data

                # Higher accuracy → lower thresholds (less vision needed)
                # Lower accuracy → higher thresholds (more vision needed)
                self._thresholds[pattern] = {
                    'high': max(0.60, 1.0 - accuracy * 0.5),
                    'low': max(0.30, 0.8 - accuracy * 0.5),
                }

            conn.close()
        except Exception:
            pass  # No DB or table yet — use defaults

    def decide(self, rules_result: DetectionResult) -> str:
        """Decide vision level based on rules confidence and pattern type.

        Returns:
            'skip'     — rules confident, don't call vision
            'validate' — medium confidence, lightweight vision check
            'full'     — low confidence, full vision enrichment
        """
        confidence = rules_result.confidence
        pattern = rules_result.pattern_type

        thresholds = self._thresholds.get(pattern, {})
        high_t = thresholds.get('high', self.DEFAULT_HIGH)
        low_t = thresholds.get('low', self.DEFAULT_LOW)

        if confidence >= high_t:
            return 'skip'
        elif confidence >= low_t:
            return 'validate'
        else:
            return 'full'

    def thresholds_for(self, pattern_type: str) -> Dict[str, float]:
        """Get current thresholds for a pattern type."""
        return self._thresholds.get(pattern_type, {
            'high': self.DEFAULT_HIGH,
            'low': self.DEFAULT_LOW,
        })


# ---------------------------------------------------------------------------
#  Accuracy tracking
# ---------------------------------------------------------------------------

ACCURACY_SCHEMA = """
-- Track rules accuracy per pattern type for adaptive gating
CREATE TABLE IF NOT EXISTS accuracy_by_pattern (
    pattern_type    TEXT PRIMARY KEY,
    total_count     INTEGER DEFAULT 0,
    correct_count   INTEGER DEFAULT 0,
    rules_accuracy  REAL DEFAULT 0.5,
    last_updated    TEXT DEFAULT (datetime('now'))
);
"""


def ensure_accuracy_table(conn: sqlite3.Connection) -> None:
    """Create accuracy tracking table if it doesn't exist."""
    conn.executescript(ACCURACY_SCHEMA)


def update_accuracy(
    conn: sqlite3.Connection,
    pattern_type: str,
    rules_was_correct: bool,
) -> None:
    """Update accuracy tracking after a detection is validated.

    Called when we know whether rules or vision was more accurate
    (e.g., after user confirms correct detection, or after vision
    validates rules output).
    """
    ensure_accuracy_table(conn)

    conn.execute("""
        INSERT INTO accuracy_by_pattern (pattern_type, total_count, correct_count, rules_accuracy)
        VALUES (?, 1, ?, ?)
        ON CONFLICT(pattern_type) DO UPDATE SET
            total_count = total_count + 1,
            correct_count = correct_count + ?,
            rules_accuracy = CAST(correct_count + ? AS REAL) / (total_count + 1),
            last_updated = datetime('now')
    """, (
        pattern_type,
        1 if rules_was_correct else 0,
        1.0 if rules_was_correct else 0.0,
        1 if rules_was_correct else 0,
        1 if rules_was_correct else 0,
    ))
    conn.commit()


def record_detection_outcome(
    conn: sqlite3.Connection,
    enriched: 'EnrichedDetectionResult',
) -> None:
    """Record whether rules or vision was more accurate.

    Uses agreement/disagreement signals to infer accuracy:
    - If vision agrees with rules → rules_correct
    - If vision disagrees strongly → rules may be wrong
    """
    ensure_accuracy_table(conn)

    det = enriched.detection
    pattern = det.pattern_type
    confidence = det.confidence
    adjusted = enriched.adjusted_confidence

    # Heuristic: if vision boosted confidence, rules was mostly right
    # If vision reduced confidence significantly, rules struggled
    if adjusted >= confidence:
        rules_correct = True
    elif adjusted < confidence - 0.15:
        rules_correct = False
    else:
        rules_correct = True  # small delta = mostly correct

    update_accuracy(conn, pattern, rules_correct)
