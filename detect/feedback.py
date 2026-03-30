"""Layer 2: Vision Feedback Loop — disagreement storage and rule graduation.

Every time vision disagrees with rules, the structural context is logged.
After N similar disagreements confirm vision was right, the pattern
graduates into a learned rule that the rules engine can use directly,
reducing future reliance on vision.

Storage: SQLite tables in the same DB as detection results.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from .types import DetectionResult, EnrichedDetectionResult

# ---------------------------------------------------------------------------
#  Schema (added to the main DB)
# ---------------------------------------------------------------------------

FEEDBACK_SCHEMA = """
-- Disagreement log: one row per vision disagreement
CREATE TABLE IF NOT EXISTS disagreements (
    disagreement_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    slide_id            INTEGER REFERENCES slides(slide_id),
    pptx_path           TEXT,

    -- What disagreed
    signal_type         TEXT NOT NULL,       -- stage_count, pattern_type, missed, misclassified, etc.
    rules_value         TEXT,                -- what rules said
    vision_value        TEXT,                -- what vision said

    -- Structural context (for pattern matching)
    structural_context  TEXT NOT NULL,       -- JSON: fingerprint of the structural situation
    -- Keys: group_structure, element_types, size_pattern, spatial_pattern,
    --        path_signatures, nesting_depth, element_count

    -- Resolution
    resolution          TEXT DEFAULT 'pending',  -- pending, vision_correct, rules_correct, ambiguous
    resolved_at         TEXT,

    -- Metadata
    created_at          TEXT DEFAULT (datetime('now'))
);

-- Graduated rules: patterns learned from repeated disagreements
CREATE TABLE IF NOT EXISTS learned_rules (
    rule_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_name           TEXT NOT NULL UNIQUE,

    -- Pattern to match
    structural_pattern  TEXT NOT NULL,       -- JSON: pattern that triggers this rule
    signal_type         TEXT NOT NULL,       -- what type of correction this provides

    -- What to do
    action              TEXT NOT NULL,       -- JSON: the correction action
    -- Actions: {type: "boost_group_candidates"}, {type: "prefer_composite_units"},
    --          {type: "expect_pattern", pattern: "<learned>"}, etc.

    -- Statistics
    sample_count        INTEGER DEFAULT 0,  -- how many disagreements led to this rule
    accuracy            REAL DEFAULT 0.0,   -- vision_correct / total resolved
    confidence          REAL DEFAULT 0.0,   -- accuracy * log(sample_count)

    -- Status
    active              BOOLEAN DEFAULT 1,
    created_at          TEXT DEFAULT (datetime('now')),
    last_updated        TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_disagreements_context
    ON disagreements(structural_context);
CREATE INDEX IF NOT EXISTS idx_disagreements_signal
    ON disagreements(signal_type);
"""


def ensure_feedback_tables(conn: sqlite3.Connection) -> None:
    """Create feedback tables if they don't exist."""
    conn.executescript(FEEDBACK_SCHEMA)


# ---------------------------------------------------------------------------
#  Structural context extraction
# ---------------------------------------------------------------------------

def extract_structural_context(
    result: DetectionResult,
) -> Dict[str, Any]:
    """Extract a structural fingerprint from a detection result.

    This captures the *structure* of the detection (not the specific
    element values), so we can match similar situations across different
    slides.
    """
    elements = result.all_elements

    # Group structure
    group_ids = set()
    group_element_counts: Dict[int, int] = defaultdict(int)
    for el in elements:
        if el.group_chain:
            # Get parent group shape ID
            parent = el.group_chain[-1]
            P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
            nv = parent.find(f'{{{P}}}nvGrpSpPr/{{{P}}}cNvPr')
            if nv is not None:
                gid = int(nv.get('id', 0))
                group_ids.add(gid)
                group_element_counts[gid] += 1

    # Element type distribution
    type_counts: Dict[str, int] = defaultdict(int)
    for el in elements:
        m = el.metadata
        if m.get('has_custgeom'):
            type_counts['custgeom'] += 1
        elif m.get('preset_geom'):
            type_counts[m['preset_geom']] += 1
        else:
            type_counts[el.tag] += 1

    # Path signature distribution
    sig_counts: Dict[str, int] = defaultdict(int)
    for el in elements:
        sig = el.metadata.get('path_signature', '')
        if sig:
            sig_counts[sig] += 1

    # Size distribution
    areas = sorted([el.bbox.area for el in elements if el.bbox.area > 0])
    if areas:
        area_ratio = areas[-1] / areas[0] if areas[0] > 0 else 0
    else:
        area_ratio = 0

    return {
        'element_count': len(elements),
        'group_count': len(group_ids),
        'max_group_size': max(group_element_counts.values()) if group_element_counts else 0,
        'element_types': dict(sorted(type_counts.items(), key=lambda x: -x[1])[:5]),
        'path_signature_count': len(sig_counts),
        'max_signature_freq': max(sig_counts.values()) if sig_counts else 0,
        'area_ratio': round(area_ratio, 1),
        'has_size_progression': _has_size_progression(elements),
        'nesting_depth': max((len(el.group_chain) for el in elements), default=0),
        'stage_count': len(result.stages),
        'pattern_type': result.pattern_type,
    }


def _has_size_progression(elements: list) -> bool:
    """Check if elements show monotonic size change."""
    areas = [el.bbox.area for el in elements if el.bbox.area > 0]
    if len(areas) < 3:
        return False
    diffs = [areas[i + 1] - areas[i] for i in range(len(areas) - 1)]
    return all(d >= 0 for d in diffs) or all(d <= 0 for d in diffs)


def _context_fingerprint(ctx: Dict[str, Any]) -> str:
    """Create a hashable fingerprint from structural context.

    Two slides with the same fingerprint have structurally similar
    detection situations (similar enough that a rule learned from one
    should apply to the other).
    """
    # Coarsen the context for matching
    parts = [
        f'groups={ctx.get("group_count", 0)}',
        f'max_grp={ctx.get("max_group_size", 0)}',
        f'types={sorted(ctx.get("element_types", {}).keys())}',
        f'sigs={ctx.get("path_signature_count", 0)}',
        f'area_ratio={"high" if ctx.get("area_ratio", 0) > 3 else "low"}',
        f'progression={ctx.get("has_size_progression", False)}',
        f'depth={ctx.get("nesting_depth", 0)}',
    ]
    return '|'.join(parts)


# ---------------------------------------------------------------------------
#  Log disagreements
# ---------------------------------------------------------------------------

def log_disagreements(
    conn: sqlite3.Connection,
    slide_id: int,
    pptx_path: str,
    enriched: EnrichedDetectionResult,
) -> int:
    """Log all disagreements from a detection result.

    Returns number of disagreements logged.
    """
    ensure_feedback_tables(conn)

    ctx = extract_structural_context(enriched.detection)
    ctx_json = json.dumps(ctx, ensure_ascii=False)
    logged = 0

    for disagreement in enriched.disagreements:
        # Parse the disagreement string to extract signal type and values
        signal_type, rules_val, vision_val = _parse_disagreement(disagreement)

        conn.execute("""
            INSERT INTO disagreements
                (slide_id, pptx_path, signal_type, rules_value, vision_value,
                 structural_context)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (slide_id, pptx_path, signal_type, rules_val, vision_val, ctx_json))
        logged += 1

    if logged > 0:
        conn.commit()

    return logged


def _parse_disagreement(text: str) -> Tuple[str, str, str]:
    """Parse a disagreement string into (signal_type, rules_value, vision_value)."""
    text_lower = text.lower()

    if 'stage count' in text_lower:
        # "Stage count disagrees: rules=X, vision=Y"
        parts = text.split(':')
        if len(parts) > 1:
            vals = parts[1].strip()
            rules_v = vision_v = ''
            for chunk in vals.split(','):
                chunk = chunk.strip()
                if chunk.startswith('rules='):
                    rules_v = chunk.split('=')[1]
                elif chunk.startswith('vision='):
                    vision_v = chunk.split('=')[1]
            return 'stage_count', rules_v, vision_v
        return 'stage_count', '', ''

    if 'pattern' in text_lower and 'disagree' in text_lower:
        parts = text.split(':')
        if len(parts) > 1:
            vals = parts[1].strip()
            rules_v = vision_v = ''
            for chunk in vals.split(','):
                chunk = chunk.strip()
                if chunk.startswith('rules='):
                    rules_v = chunk.split('=')[1]
                elif chunk.startswith('vision='):
                    vision_v = chunk.split('=')[1]
            return 'pattern_type', rules_v, vision_v
        return 'pattern_type', '', ''

    if 'missed' in text_lower:
        return 'missed_elements', '', text

    if 'misclassified' in text_lower:
        return 'misclassified', '', text

    if 'quality' in text_lower:
        return 'detection_quality', '', text

    if 'concern' in text_lower:
        return 'vision_concern', '', text

    return 'other', '', text


# ---------------------------------------------------------------------------
#  Rule graduation
# ---------------------------------------------------------------------------

_GRADUATION_THRESHOLD = 5  # min disagreements before graduation
_ACCURACY_THRESHOLD = 0.7  # min accuracy to graduate


def check_graduated_rules(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Check for patterns that should graduate into learned rules.

    Analyzes disagreement history and creates/updates learned rules
    for patterns where vision has been consistently correct.

    Returns list of newly graduated rules.
    """
    ensure_feedback_tables(conn)

    # Group disagreements by structural fingerprint
    rows = conn.execute("""
        SELECT structural_context, signal_type, vision_value,
               COUNT(*) as freq,
               SUM(CASE WHEN resolution='vision_correct' THEN 1 ELSE 0 END) as correct,
               SUM(CASE WHEN resolution IN ('vision_correct','rules_correct','ambiguous')
                    THEN 1 ELSE 0 END) as resolved
        FROM disagreements
        GROUP BY structural_context, signal_type
        HAVING freq >= ?
    """, (_GRADUATION_THRESHOLD,)).fetchall()

    graduated = []
    for row in rows:
        ctx = json.loads(row['structural_context'])
        fingerprint = _context_fingerprint(ctx)
        signal = row['signal_type']
        freq = row['freq']
        correct = row['correct']
        resolved = row['resolved']

        # Compute accuracy (only from resolved cases)
        if resolved >= _GRADUATION_THRESHOLD:
            accuracy = correct / resolved
        else:
            continue  # not enough resolved cases yet

        if accuracy < _ACCURACY_THRESHOLD:
            continue

        import math
        confidence = accuracy * math.log2(max(resolved, 2))
        rule_name = f'{signal}_{fingerprint[:40]}'

        # Determine action
        action = _determine_action(signal, ctx, row['vision_value'])

        # Upsert the learned rule
        conn.execute("""
            INSERT INTO learned_rules
                (rule_name, structural_pattern, signal_type, action,
                 sample_count, accuracy, confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(rule_name) DO UPDATE SET
                sample_count=excluded.sample_count,
                accuracy=excluded.accuracy,
                confidence=excluded.confidence,
                last_updated=datetime('now')
        """, (
            rule_name, json.dumps(ctx), signal, json.dumps(action),
            resolved, accuracy, confidence,
        ))

        graduated.append({
            'rule_name': rule_name,
            'signal_type': signal,
            'action': action,
            'accuracy': accuracy,
            'sample_count': resolved,
        })

    if graduated:
        conn.commit()

    return graduated


def _determine_action(signal: str, ctx: Dict, vision_value: str) -> Dict[str, Any]:
    """Determine the correction action for a graduated rule."""
    if signal == 'stage_count':
        return {'type': 'adjust_stage_count', 'bias': 'trust_vision'}

    if signal == 'pattern_type':
        return {'type': 'prefer_pattern', 'pattern': vision_value}

    if signal == 'missed_elements':
        if ctx.get('group_count', 0) > 0:
            return {'type': 'boost_group_candidates', 'strength': 1.2}
        return {'type': 'lower_stage_threshold'}

    if signal == 'misclassified':
        return {'type': 'review_role_classification'}

    return {'type': 'advisory', 'message': vision_value}


# ---------------------------------------------------------------------------
#  Query learned rules for a detection context
# ---------------------------------------------------------------------------

def get_applicable_rules(
    conn: sqlite3.Connection,
    result: DetectionResult,
) -> List[Dict[str, Any]]:
    """Find learned rules that apply to the current detection context.

    Returns list of applicable rules sorted by confidence (highest first).
    """
    ensure_feedback_tables(conn)

    ctx = extract_structural_context(result)
    fingerprint = _context_fingerprint(ctx)

    # Find rules with matching structural fingerprint
    rows = conn.execute("""
        SELECT * FROM learned_rules
        WHERE active=1
        ORDER BY confidence DESC
    """).fetchall()

    applicable = []
    for row in rows:
        rule_ctx = json.loads(row['structural_pattern'])
        rule_fp = _context_fingerprint(rule_ctx)

        # Match on fingerprint similarity
        if rule_fp == fingerprint:
            applicable.append(dict(row))
        elif _partial_match(ctx, rule_ctx):
            rule_dict = dict(row)
            rule_dict['confidence'] *= 0.7  # partial match penalty
            applicable.append(rule_dict)

    return sorted(applicable, key=lambda r: r.get('confidence', 0), reverse=True)


def _partial_match(ctx: Dict, rule_ctx: Dict) -> bool:
    """Check if contexts partially match (same group structure + types)."""
    # Same group structure
    if ctx.get('group_count', 0) != rule_ctx.get('group_count', 0):
        return False
    # Overlapping element types
    ctx_types = set(ctx.get('element_types', {}).keys())
    rule_types = set(rule_ctx.get('element_types', {}).keys())
    if not ctx_types & rule_types:
        return False
    # Same depth
    if ctx.get('nesting_depth', 0) != rule_ctx.get('nesting_depth', 0):
        return False
    return True


# ---------------------------------------------------------------------------
#  Resolve disagreements (called by user or automated validation)
# ---------------------------------------------------------------------------

def resolve_disagreement(
    conn: sqlite3.Connection,
    disagreement_id: int,
    resolution: str,  # 'vision_correct', 'rules_correct', 'ambiguous'
) -> None:
    """Mark a disagreement as resolved."""
    conn.execute("""
        UPDATE disagreements
        SET resolution=?, resolved_at=datetime('now')
        WHERE disagreement_id=?
    """, (resolution, disagreement_id))
    conn.commit()


def auto_resolve_by_vision_quality(
    conn: sqlite3.Connection,
    quality_threshold: int = 7,
) -> int:
    """Auto-resolve pending disagreements based on vision quality score.

    If vision quality score >= threshold, resolve as vision_correct.
    If quality score <= 3, resolve as rules_correct.
    """
    ensure_feedback_tables(conn)

    # Get pending disagreements with their slide's vision quality
    rows = conn.execute("""
        SELECT d.disagreement_id, v.detection_quality_score
        FROM disagreements d
        JOIN slides s ON d.slide_id=s.slide_id
        LEFT JOIN vision v ON d.slide_id=v.slide_id
        WHERE d.resolution='pending'
    """).fetchall()

    resolved = 0
    for row in rows:
        quality = row['detection_quality_score']
        if quality is None:
            continue
        if quality >= quality_threshold:
            resolve_disagreement(conn, row['disagreement_id'], 'vision_correct')
            resolved += 1
        elif quality <= 3:
            resolve_disagreement(conn, row['disagreement_id'], 'rules_correct')
            resolved += 1

    return resolved
