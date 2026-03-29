"""Vision reconciliation layer — Option C integration.

Merges rules engine output with vision AI analysis using confidence-weighted
evidence. Vision never silently overrides rules. It adjusts confidence,
corrects stage ordering, provides advisory role corrections, and extracts
generation hints.

All changes are logged in role_changes for full transparency.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from .types import (BBox, CompanionRecord, ConnectorRecord, DetectionResult,
                    ElementRecord, EnrichedDetectionResult, VisionHints)


def reconcile(
    rules_result: DetectionResult,
    vision: Dict[str, Any],
) -> EnrichedDetectionResult:
    """Reconcile rules detection with vision analysis.

    Args:
        rules_result: Detection result from the rules engine.
        vision: Parsed JSON response from Gemini vision.

    Returns:
        EnrichedDetectionResult with all reconciliation applied.
    """
    agreements = []
    disagreements = []
    role_changes = []

    # --- Confidence adjustment ---
    confidence_delta = _compute_confidence_delta(
        rules_result, vision, agreements, disagreements)

    adjusted = max(0.0, min(1.0,
                            rules_result.confidence + confidence_delta))

    # --- Stage ordering ---
    rules_count = len(rules_result.stages)
    flow = vision.get('flow_direction', 'unknown')
    if flow != 'unknown' and rules_count >= 2:
        stage_order = _reorder_stages_by_flow(rules_result, flow)
    else:
        stage_order = list(range(rules_count))

    # --- Generation hints ---
    hints = _extract_vision_hints(vision)

    return EnrichedDetectionResult(
        detection=rules_result,
        stage_order=stage_order,
        adjusted_confidence=adjusted,
        agreements=agreements,
        disagreements=disagreements,
        vision_hints=hints,
        vision_raw=vision,
        role_changes=role_changes,
    )


# ---------------------------------------------------------------------------
#  Confidence delta computation
# ---------------------------------------------------------------------------

def _compute_confidence_delta(
    rules: DetectionResult,
    vision: Dict[str, Any],
    agreements: List[str],
    disagreements: List[str],
) -> float:
    """Compute confidence adjustment from all vision signals.

    Hard signals: ±0.15 (stage count, pattern type)
    Soft signals: ±0.05-0.10 (quality score, pattern confidence, etc.)
    Critical signals: -0.30 (no infographic detected)
    """
    delta = 0.0
    rules_count = len(rules.stages)

    # --- Hard signals ---

    # Stage count match
    vision_count = vision.get('stage_count', 0)
    if vision_count == rules_count:
        agreements.append(f'Stage count agrees: {rules_count}')
        delta += 0.15
    else:
        disagreements.append(
            f'Stage count disagrees: rules={rules_count}, vision={vision_count}')
        delta -= 0.20

    # Pattern type match
    vision_pattern = vision.get('pattern_type', 'unknown')
    rules_pattern = rules.pattern_type
    if _patterns_compatible(rules_pattern, vision_pattern):
        agreements.append(f'Pattern agrees: {rules_pattern}')
        delta += 0.15
    else:
        disagreements.append(
            f'Pattern disagrees: rules={rules_pattern}, vision={vision_pattern}')
        delta -= 0.15

    # --- Soft signals ---

    # Vision's own cross-validation
    rv = vision.get('rules_validation', {})
    if rv.get('stage_count_matches'):
        delta += 0.05
    if rv.get('pattern_type_matches'):
        delta += 0.05
    if rv.get('stage_identification_correct'):
        agreements.append('Vision confirms stage identification')
        delta += 0.10
    else:
        concerns = rv.get('concerns', '')
        if concerns and concerns != 'none':
            disagreements.append(f'Vision concern: {concerns}')
            delta -= 0.10

    # Detection quality score (1-10)
    quality = vision.get('detection_quality_score', 5)
    if quality >= 8:
        agreements.append(f'Detection quality: {quality}/10')
        delta += 0.10
    elif quality <= 3:
        disagreements.append(f'Detection quality low: {quality}/10')
        delta -= 0.15

    # Pattern confidence (1-10)
    pat_conf = vision.get('pattern_confidence', 5)
    if pat_conf >= 8:
        delta += 0.05
    elif pat_conf <= 3:
        delta -= 0.05

    # Visual hierarchy confirms pattern
    vh = vision.get('visual_hierarchy', '')
    if vh == 'tapering' and rules_pattern in ('linear', 'linear_vertical'):
        agreements.append('Visual hierarchy (tapering) confirms linear pattern')
        delta += 0.05
    elif vh == 'equal' and rules_pattern in ('radial', 'grid'):
        agreements.append('Visual hierarchy (equal) confirms uniform pattern')
        delta += 0.05

    # Symmetry confirms pattern
    sym = vision.get('symmetry', {})
    if sym.get('type') == 'rotational' and rules_pattern == 'radial':
        agreements.append('Rotational symmetry confirms radial pattern')
        delta += 0.05

    # Missed elements penalty
    missed = vision.get('missed_elements', [])
    if len(missed) > 3:
        disagreements.append(f'{len(missed)} elements missed by rules engine')
        delta -= 0.10
    elif len(missed) > 0:
        disagreements.append(f'{len(missed)} elements missed by rules engine')
        delta -= 0.05

    # Misclassified elements penalty
    misclass = vision.get('misclassified_elements', [])
    if len(misclass) > 2:
        disagreements.append(f'{len(misclass)} elements misclassified by rules engine')
        delta -= 0.10
    elif len(misclass) > 0:
        disagreements.append(f'{len(misclass)} elements misclassified by rules engine')
        delta -= 0.05

    # --- Critical signals ---
    if not vision.get('infographic_detected', True):
        disagreements.append('Vision does not see an infographic')
        delta -= 0.30

    return delta


# ---------------------------------------------------------------------------
#  Pattern compatibility
# ---------------------------------------------------------------------------

def _patterns_compatible(rules_pattern: str, vision_pattern: str) -> bool:
    """Check if rules and vision pattern types are compatible."""
    r = rules_pattern.lower()
    v = vision_pattern.lower()

    if r == v:
        return True

    linear_set = {'linear', 'linear_horizontal', 'linear_vertical'}
    if r in linear_set and v in linear_set:
        return True

    return False


# ---------------------------------------------------------------------------
#  Stage reordering
# ---------------------------------------------------------------------------

def _reorder_stages_by_flow(
    result: DetectionResult,
    flow: str,
) -> List[int]:
    """Reorder stage indices based on vision-detected flow direction."""
    if not result.stages:
        return []

    n = len(result.stages)
    centers = []
    for stage_els in result.stages:
        if stage_els:
            cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
            cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
            centers.append((cx, cy))
        else:
            centers.append((0.0, 0.0))

    if flow == 'left_to_right':
        order = sorted(range(n), key=lambda i: centers[i][0])
    elif flow == 'right_to_left':
        order = sorted(range(n), key=lambda i: -centers[i][0])
    elif flow == 'top_to_bottom':
        order = sorted(range(n), key=lambda i: centers[i][1])
    elif flow == 'bottom_to_top':
        order = sorted(range(n), key=lambda i: -centers[i][1])
    elif flow == 'clockwise':
        cx_mean = sum(c[0] for c in centers) / n
        cy_mean = sum(c[1] for c in centers) / n
        def _angle_cw(i):
            a = math.atan2(centers[i][0] - cx_mean, -(centers[i][1] - cy_mean))
            return a % (2 * math.pi)
        order = sorted(range(n), key=_angle_cw)
    elif flow == 'counterclockwise':
        cx_mean = sum(c[0] for c in centers) / n
        cy_mean = sum(c[1] for c in centers) / n
        def _angle_ccw(i):
            a = math.atan2(-(centers[i][0] - cx_mean), -(centers[i][1] - cy_mean))
            return a % (2 * math.pi)
        order = sorted(range(n), key=_angle_ccw)
    elif flow == 'center_outward':
        cx_mean = sum(c[0] for c in centers) / n
        cy_mean = sum(c[1] for c in centers) / n
        order = sorted(range(n), key=lambda i:
                        (centers[i][0] - cx_mean) ** 2 +
                        (centers[i][1] - cy_mean) ** 2)
    else:
        order = list(range(n))

    return order


# ---------------------------------------------------------------------------
#  Vision hints extraction
# ---------------------------------------------------------------------------

def _extract_vision_hints(vision: Dict[str, Any]) -> VisionHints:
    """Extract generation-critical hints from vision response."""
    hints = VisionHints()

    # Capacity
    hints.min_stages = vision.get('min_stages', 0)
    hints.max_stages = vision.get('max_stages', 0)

    # Layout structure
    hints.envelope = vision.get('envelope', {})
    hints.whitespace_zones = vision.get('whitespace_zones', [])
    hints.design_zones = vision.get('design_zones', [])

    # Stage design
    hints.visual_hierarchy = vision.get('visual_hierarchy', '')
    hints.stage_composition = vision.get('stage_composition', [])
    svw = vision.get('stage_visual_weight', {})
    if svw:
        hints.stage_visual_weight = svw

    # Spacing & alignment
    hints.spacing_intent = vision.get('spacing_intent', '')
    hints.alignment_rules = vision.get('alignment_rules', [])
    sym = vision.get('symmetry', {})
    if sym:
        hints.symmetry = sym

    # Content & color
    seq = vision.get('sequential_content', {})
    if seq:
        hints.sequential_content = seq
    cp = vision.get('color_progression', {})
    if cp:
        hints.color_progression = cp
    hints.reading_path_cues = vision.get('reading_path_cues', [])

    # Element behavior
    hints.decorative_behavior = vision.get('decorative_behavior', [])
    hints.overlap_intent = vision.get('overlap_intent', '')

    # Visual characteristics
    hints.visual_characteristics = vision.get('visual_characteristics', {})

    return hints
