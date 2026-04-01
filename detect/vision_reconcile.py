"""Vision reconciliation layer — Option C integration.

Merges rules engine output with vision AI analysis using confidence-weighted
evidence. Vision never silently overrides rules. It adjusts confidence,
corrects stage ordering, provides advisory role corrections, and extracts
generation hints.

All changes are logged in role_changes for full transparency.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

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

    # --- Stage ordering ---
    rules_count = len(rules_result.stages)
    flow = vision.get('flow_direction', 'unknown')
    if flow != 'unknown' and rules_count >= 2:
        stage_order = _reorder_stages_by_flow(rules_result, flow)
    else:
        stage_order = list(range(rules_count))

    # --- Vision-guided re-grouping ---
    regrouped_result = rules_result
    reconciled = False
    vision_count = vision.get('stage_count', 0)
    pat_conf = vision.get('pattern_confidence', 5)
    quality = vision.get('detection_quality_score', 5)
    stage_regions = vision.get('stage_regions', [])

    # Gate: vision must be confident in its own pattern analysis (pat_conf)
    # and provide matching region count. Quality score reflects rules engine
    # accuracy, which may be low precisely because rules missed stages — so
    # we use a lower floor for expansion (quality >= 4) vs re-grouping (>= 6).
    quality_floor = 4 if vision_count > rules_count else 6
    if (vision_count > 0
            and vision_count != rules_count
            and pat_conf >= 7
            and quality >= quality_floor
            and len(stage_regions) == vision_count):

        if rules_count > vision_count:
            rg = _regroup_by_vision_regions(
                rules_result, stage_regions, vision_count,
                agreements, disagreements, role_changes)
        elif rules_count < vision_count:
            rg = _expand_by_vision_regions(
                rules_result, stage_regions, vision_count,
                agreements, disagreements, role_changes)
        else:
            rg = None

        if rg is not None:
            regrouped_result = rg
            reconciled = True
            rg_count = len(regrouped_result.stages)
            if flow != 'unknown' and rg_count >= 2:
                stage_order = _reorder_stages_by_flow(regrouped_result, flow)
            else:
                stage_order = list(range(rg_count))

    # --- Confidence: score the FINAL result, not rules-vs-vision delta ---
    adjusted = _compute_final_confidence(
        rules_result, regrouped_result, vision,
        reconciled, agreements, disagreements)

    # --- Multi-signal ordering ---
    stage_order = _multi_signal_ordering(
        regrouped_result, vision, stage_order)

    # --- Generation hints ---
    hints = _extract_vision_hints(vision)

    return EnrichedDetectionResult(
        detection=regrouped_result,
        stage_order=stage_order,
        adjusted_confidence=adjusted,
        agreements=agreements,
        disagreements=disagreements,
        vision_hints=hints,
        vision_raw=vision,
        role_changes=role_changes,
    )


# ---------------------------------------------------------------------------
#  Final confidence computation
# ---------------------------------------------------------------------------

def _compute_final_confidence(
    rules_result: DetectionResult,
    final_result: DetectionResult,
    vision: Dict[str, Any],
    reconciled: bool,
    agreements: List[str],
    disagreements: List[str],
) -> float:
    """Compute confidence for the FINAL output result.

    The question is: "How confident are we that the result we are returning
    is correct?" — NOT "How much did rules and vision disagree?"

    Confidence is built from independent evidence signals, each contributing
    to a weighted score on [0, 1].

    Signals (weighted):
      1. Stage count agreement (final vs vision)    weight 0.25
      2. Pattern type agreement                     weight 0.20
      3. Vision pattern confidence (1-10)           weight 0.20
      4. Corroborating signals (hierarchy, symmetry, construction) weight 0.15
      5. Completeness (missed/misclassified count)  weight 0.10
      6. Rules engine base confidence               weight 0.10

    If reconciliation happened successfully (expand/regroup), the final
    stage count is compared to vision — agreement there is a positive signal,
    not a penalty.
    """
    if not vision.get('infographic_detected', True):
        disagreements.append('Vision does not see an infographic')
        return 0.05

    final_count = len(final_result.stages)
    rules_count = len(rules_result.stages)
    vision_count = vision.get('stage_count', 0)
    vision_pattern = vision.get('pattern_type', 'unknown')
    final_pattern = final_result.pattern_type

    scores: Dict[str, Tuple[float, float]] = {}  # name -> (score 0-1, weight)

    # --- Signal 1: Stage count agreement (final output vs vision) ---
    if vision_count > 0:
        if final_count == vision_count:
            agreements.append(f'Stage count agrees: {final_count}')
            scores['stage_count'] = (1.0, 0.25)
        elif abs(final_count - vision_count) == 1:
            disagreements.append(
                f'Stage count near-miss: final={final_count}, vision={vision_count}')
            scores['stage_count'] = (0.5, 0.25)
        else:
            disagreements.append(
                f'Stage count disagrees: final={final_count}, vision={vision_count}')
            scores['stage_count'] = (0.0, 0.25)
    else:
        scores['stage_count'] = (0.5, 0.25)  # no vision count → neutral

    # Log if reconciliation changed the count
    if reconciled and rules_count != final_count:
        agreements.append(
            f'Reconciliation: {rules_count} rules stages -> '
            f'{final_count} final stages (vision expected {vision_count})')

    # --- Signal 2: Pattern type agreement ---
    if _patterns_compatible(final_pattern, vision_pattern):
        agreements.append(f'Pattern agrees: {final_pattern}')
        scores['pattern_type'] = (1.0, 0.20)
    elif vision_pattern == 'unknown':
        scores['pattern_type'] = (0.5, 0.20)
    else:
        disagreements.append(
            f'Pattern disagrees: final={final_pattern}, vision={vision_pattern}')
        scores['pattern_type'] = (0.0, 0.20)

    # --- Signal 3: Vision's own confidence in its analysis ---
    pat_conf = vision.get('pattern_confidence', 5)
    # Normalize 1-10 to 0-1
    scores['vision_confidence'] = (max(0.0, (pat_conf - 1) / 9.0), 0.20)

    # --- Signal 4: Corroborating signals ---
    corr_score = 0.0
    corr_checks = 0

    # Visual hierarchy confirms pattern
    vh = vision.get('visual_hierarchy', '')
    if vh == 'tapering' and final_pattern in ('linear', 'linear_vertical'):
        agreements.append('Visual hierarchy (tapering) confirms linear pattern')
        corr_score += 1.0
    elif vh == 'equal' and final_pattern in ('radial', 'grid'):
        agreements.append('Visual hierarchy (equal) confirms uniform pattern')
        corr_score += 1.0
    elif vh:
        corr_score += 0.3  # hierarchy present but not confirming
    corr_checks += 1

    # Symmetry
    sym = vision.get('symmetry', {})
    if sym.get('type') == 'rotational' and final_pattern == 'radial':
        agreements.append('Rotational symmetry confirms radial pattern')
        corr_score += 1.0
    elif sym.get('type') == 'bilateral':
        corr_score += 0.5
    elif sym:
        corr_score += 0.3
    corr_checks += 1

    # Vision cross-validation
    rv = vision.get('rules_validation', {})
    if rv.get('stage_identification_correct'):
        agreements.append('Vision confirms stage identification')
        corr_score += 1.0
    else:
        concerns = rv.get('concerns', '')
        if concerns and concerns != 'none':
            # If we reconciled, the concern may already be addressed
            if reconciled:
                corr_score += 0.5
                disagreements.append(
                    f'Vision concern (addressed by reconciliation): {concerns}')
            else:
                corr_score += 0.0
                disagreements.append(f'Vision concern: {concerns}')
    corr_checks += 1

    # Construction technique awareness
    construction = vision.get('construction_technique', 'unknown')
    shapes_per = vision.get('shapes_per_stage', 1)
    if construction in ('layered_3d', 'shadow_3d', 'isometric', 'stacked'):
        if reconciled:
            # We handled the 3D complexity
            corr_score += 0.8
        elif rules_count > vision_count:
            disagreements.append(
                f'3D construction ({construction}) may cause over-counting')
            corr_score += 0.2
        else:
            corr_score += 0.5
    elif construction != 'unknown':
        corr_score += 0.5
    corr_checks += 1

    # Content type corroboration: vision's semantic content classification
    # implies pattern expectations. Agreement strengthens confidence.
    # This is corroborating evidence, not a hard constraint (Rule 4).
    content_type = vision.get('slide_content_type', '')
    if content_type and content_type != 'generic_placeholder':
        _content_pattern_affinity = {
            'process_flow': {'linear', 'linear_horizontal', 'linear_vertical'},
            'cycle': {'radial'},
            'hierarchy': {'linear', 'linear_vertical'},
            'timeline': {'linear', 'linear_horizontal'},
            'comparison': {'grid', 'linear_horizontal'},
            'relationship': {'radial', 'grid', 'freeform'},
            'data_display': {'grid'},
        }
        expected = _content_pattern_affinity.get(content_type, set())
        if expected and final_pattern in expected:
            agreements.append(
                f'Content type ({content_type}) confirms {final_pattern} pattern')
            corr_score += 1.0
        elif expected:
            # Mismatch — not a hard penalty, just no corroboration
            corr_score += 0.2
        else:
            corr_score += 0.3  # unknown content type → neutral
        corr_checks += 1

    # Stage text count cross-validation: if vision reports text content
    # for N stages, that independently validates the stage count.
    stc = vision.get('stage_text_content', [])
    if stc and isinstance(stc, list) and len(stc) >= 2:
        text_stage_count = len(stc)
        if text_stage_count == final_count:
            agreements.append(
                f'Vision text content confirms {final_count} stages')
            corr_score += 1.0
        elif abs(text_stage_count - final_count) == 1:
            corr_score += 0.5
        else:
            disagreements.append(
                f'Vision text sees {text_stage_count} stages with text, '
                f'detection found {final_count}')
            corr_score += 0.0
        corr_checks += 1

    scores['corroboration'] = (
        corr_score / max(corr_checks, 1), 0.15)

    # --- Signal 5: Completeness ---
    missed = vision.get('missed_elements', [])
    misclass = vision.get('misclassified_elements', [])
    total_issues = len(missed) + len(misclass)

    if total_issues == 0:
        scores['completeness'] = (1.0, 0.10)
    elif total_issues <= 2:
        if missed:
            disagreements.append(
                f'{len(missed)} elements missed by rules engine')
        if misclass:
            disagreements.append(
                f'{len(misclass)} elements misclassified by rules engine')
        # If reconciled, some of these may now be addressed
        scores['completeness'] = (0.7 if reconciled else 0.5, 0.10)
    else:
        if missed:
            disagreements.append(
                f'{len(missed)} elements missed by rules engine')
        if misclass:
            disagreements.append(
                f'{len(misclass)} elements misclassified by rules engine')
        scores['completeness'] = (0.3 if reconciled else 0.1, 0.10)

    # --- Signal 6: Rules engine base confidence ---
    # The rules engine's own confidence is still informative — it reflects
    # pattern fit quality, spacing regularity, etc.
    scores['rules_base'] = (rules_result.confidence, 0.10)

    # --- Signal 7: Axis validation agreement ---
    axis_val = vision.get('axis_validation', '')
    if axis_val:
        if _axis_compatible(final_pattern, axis_val):
            agreements.append(f'Axis validation agrees: {axis_val}')
            scores['axis_validation'] = (1.0, 0.08)
        else:
            disagreements.append(
                f'Axis validation disagrees: final={final_pattern}, vision={axis_val}')
            scores['axis_validation'] = (0.0, 0.08)
    else:
        scores['axis_validation'] = (0.5, 0.08)

    # --- Signal 8: Grouping quality (direct from vision) ---
    gq = vision.get('grouping_quality', 0)
    if gq > 0:
        scores['grouping_quality'] = (max(0.0, (gq - 1) / 9.0), 0.08)
    else:
        scores['grouping_quality'] = (0.5, 0.08)

    # --- Signal 9: Companion consistency (direct from vision) ---
    cc = vision.get('companion_consistency', 0)
    if cc > 0:
        scores['companion_consistency'] = (max(0.0, (cc - 1) / 9.0), 0.06)
    else:
        scores['companion_consistency'] = (0.5, 0.06)

    # --- Weighted combination ---
    total = sum(score * weight for score, weight in scores.values())
    total_weight = sum(weight for _, weight in scores.values())
    base_confidence = total / max(total_weight, 0.01)

    # --- Fix 3: Convergent confidence ---
    # When rules and vision independently agree on multiple signals,
    # confidence should converge toward 1.0 rather than being anchored
    # by any single signal's weakness. The agreement ratio measures what
    # fraction of evaluated signals scored above 0.7 (strong agreement).
    n_strong = sum(1 for s, _ in scores.values() if s >= 0.7)
    n_total = len(scores)
    agreement_ratio = n_strong / max(n_total, 1)

    # Boost: when most signals agree, lift confidence toward the
    # agreement ceiling. The boost is proportional to how many signals
    # agree and how strong the base already is. This is data-derived
    # from the current slide's signal distribution (Rule 12).
    # agreement_ratio^2 ensures the boost only kicks in with strong
    # consensus (>70% of signals agreeing strongly).
    boost = agreement_ratio ** 2 * (1.0 - base_confidence) * 0.5
    confidence = base_confidence + boost

    return max(0.0, min(1.0, confidence))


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


def _axis_compatible(rules_pattern: str, vision_axis: str) -> bool:
    """Check if a rules pattern type is compatible with a vision axis string.

    Vision's axis_validation returns bare axis names like 'vertical',
    'horizontal', 'radial', 'grid', 'freeform' — while the rules engine
    produces prefixed pattern names like 'linear', 'linear_vertical',
    'linear_horizontal'. This function bridges the two vocabularies.
    """
    r = rules_pattern.lower().strip()
    v = vision_axis.lower().strip()

    if r == v:
        return True

    # Vision bare axis → compatible rules patterns
    axis_map = {
        'vertical': {'linear', 'linear_vertical'},
        'horizontal': {'linear', 'linear_horizontal'},
        'radial': {'radial'},
        'grid': {'grid'},
        'freeform': {'freeform'},
        'linear_horizontal': {'linear', 'linear_horizontal', 'horizontal'},
        'linear_vertical': {'linear', 'linear_vertical', 'vertical'},
        'linear': {'linear', 'linear_horizontal', 'linear_vertical',
                   'horizontal', 'vertical'},
    }

    # Check both directions: r in map[v] or v in map[r]
    if v in axis_map and r in axis_map[v]:
        return True
    if r in axis_map and v in axis_map[r]:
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
#  Vision-guided re-grouping
# ---------------------------------------------------------------------------

def _regroup_by_vision_regions(
    rules_result: DetectionResult,
    stage_regions: List[Dict[str, Any]],
    vision_count: int,
    agreements: List[str],
    disagreements: List[str],
    role_changes: List[Dict[str, str]],
) -> DetectionResult | None:
    """Re-group rules engine elements into composite stages using vision regions.

    When vision confidently reports fewer stages than rules found, vision
    provides bounding boxes for each visual stage. We spatially match each
    rules-detected stage element to the nearest vision region, merging
    multiple rules stages into single composite stages.

    Returns a new DetectionResult with merged stages, or None if re-grouping
    fails or produces worse results.
    """
    if not rules_result.all_elements:
        return None

    # We need slide dimensions to convert vision % to EMU.
    # Estimate from the bounding box of all elements.
    all_els = rules_result.all_elements
    max_right = max(el.bbox.right for el in all_els)
    max_bottom = max(el.bbox.bottom for el in all_els)
    # Use a generous estimate — slide is at least as big as the rightmost/bottommost element
    slide_w = max(max_right, 1)
    slide_h = max(max_bottom, 1)

    # Convert vision regions from % to absolute coordinates
    # Supports both flat format {x_pct, y_pct, w_pct, h_pct} and nested {bbox_pct: {x,y,w,h}}
    vision_bboxes: List[BBox] = []
    for region in stage_regions:
        if 'x_pct' in region:
            x = int(region.get('x_pct', 0) / 100.0 * slide_w)
            y = int(region.get('y_pct', 0) / 100.0 * slide_h)
            w = int(region.get('w_pct', 0) / 100.0 * slide_w)
            h = int(region.get('h_pct', 0) / 100.0 * slide_h)
        else:
            bp = region.get('bbox_pct', {})
            x = int(bp.get('x', 0) / 100.0 * slide_w)
            y = int(bp.get('y', 0) / 100.0 * slide_h)
            w = int(bp.get('w', 0) / 100.0 * slide_w)
            h = int(bp.get('h', 0) / 100.0 * slide_h)
        vision_bboxes.append(BBox(x=x, y=y, cx=w, cy=h))

    # Assign each stage element to the vision region with highest overlap
    # Flatten all stage elements
    stage_elements: List[ElementRecord] = []
    for stage_els in rules_result.stages:
        stage_elements.extend(stage_els)

    if not stage_elements:
        return None

    # For each stage element, find best matching vision region
    assignments: Dict[int, List[ElementRecord]] = {i: [] for i in range(vision_count)}
    unassigned: List[ElementRecord] = []

    for el in stage_elements:
        best_region = -1
        best_overlap = 0.0
        for ri, vbox in enumerate(vision_bboxes):
            overlap = el.bbox.overlap_area(vbox)
            if overlap > best_overlap:
                best_overlap = overlap
                best_region = ri

        # Require meaningful overlap (at least 10% of element area)
        if best_region >= 0 and best_overlap > el.bbox.area * 0.1:
            assignments[best_region].append(el)
        else:
            unassigned.append(el)

    # Validate: each vision region should have at least one element
    non_empty = sum(1 for v in assignments.values() if v)
    if non_empty < vision_count * 0.5:
        # Too few regions matched — re-grouping failed
        return None

    # Build new stages (ordered by vision region index)
    new_stages: List[List[ElementRecord]] = []
    for i in range(vision_count):
        if assignments[i]:
            new_stages.append(assignments[i])

    if len(new_stages) < 2:
        return None

    agreements.append(
        f'Vision re-grouping: merged {len(rules_result.stages)} rules stages '
        f'into {len(new_stages)} composite stages')

    for el in unassigned:
        role_changes.append({
            'element_desc': f'element #{el.index} ({el.metadata.get("preset_geom", "custom")})',
            'from_role': 'stage',
            'to_role': 'fixed (unmatched in re-group)',
            'reason': 'No vision region overlap during re-grouping',
        })

    # Preserve companions, connectors, and fixed from original result
    # Add unassigned stage elements to fixed
    new_fixed = list(rules_result.fixed) + unassigned

    return DetectionResult(
        stages=new_stages,
        companions=rules_result.companions,
        connectors=rules_result.connectors,
        fixed=new_fixed,
        pattern_type=rules_result.pattern_type,
        pattern_params=rules_result.pattern_params,
        confidence=rules_result.confidence,
        alternatives=rules_result.alternatives,
        all_elements=rules_result.all_elements,
    )


def _expand_by_vision_regions(
    rules_result: DetectionResult,
    stage_regions: List[Dict[str, Any]],
    vision_count: int,
    agreements: List[str],
    disagreements: List[str],
    role_changes: List[Dict[str, str]],
) -> DetectionResult | None:
    """Expand stage set when vision finds MORE stages than rules.

    The rules engine may miss stages whose elements differ structurally from
    the detected stage family (e.g., a funnel's bottom cone uses different
    shapes than its upper tiers). Vision provides bounding boxes for each
    visual stage. We:

    1. Match existing rules stages to vision regions (by overlap).
    2. Find vision regions with no matching rules stage.
    3. Search fixed/companion/unassigned elements that overlap those regions.
    4. Promote matching elements into new composite stages.

    Returns a new DetectionResult with expanded stages, or None if expansion
    fails or produces unreliable results.
    """
    if not rules_result.all_elements:
        return None

    # Estimate slide dimensions from element extents
    all_els = rules_result.all_elements
    slide_w = max(max(el.bbox.right for el in all_els), 1)
    slide_h = max(max(el.bbox.bottom for el in all_els), 1)

    # Convert vision regions (% → absolute)
    vision_bboxes: List[BBox] = []
    for region in stage_regions:
        if 'x_pct' in region:
            x = int(region.get('x_pct', 0) / 100.0 * slide_w)
            y = int(region.get('y_pct', 0) / 100.0 * slide_h)
            w = int(region.get('w_pct', 0) / 100.0 * slide_w)
            h = int(region.get('h_pct', 0) / 100.0 * slide_h)
        else:
            bp = region.get('bbox_pct', {})
            x = int(bp.get('x', 0) / 100.0 * slide_w)
            y = int(bp.get('y', 0) / 100.0 * slide_h)
            w = int(bp.get('w', 0) / 100.0 * slide_w)
            h = int(bp.get('h', 0) / 100.0 * slide_h)
        vision_bboxes.append(BBox(x=x, y=y, cx=w, cy=h))

    # --- Step 1: Match existing rules stages to vision regions ---
    # For each rules stage, find the vision region it best overlaps with.
    rules_stages = rules_result.stages
    rules_count = len(rules_stages)

    # stage_center → vision_region mapping
    stage_to_region: Dict[int, int] = {}
    region_to_stages: Dict[int, List[int]] = {i: [] for i in range(vision_count)}

    for si, stage_els in enumerate(rules_stages):
        if not stage_els:
            continue
        # Compute composite bbox for the stage
        sx = min(el.bbox.x for el in stage_els)
        sy = min(el.bbox.y for el in stage_els)
        sr = max(el.bbox.right for el in stage_els)
        sb = max(el.bbox.bottom for el in stage_els)
        stage_bbox = BBox(x=sx, y=sy, cx=sr - sx, cy=sb - sy)

        best_region = -1
        best_overlap = 0.0
        for ri, vbox in enumerate(vision_bboxes):
            overlap = stage_bbox.overlap_area(vbox)
            if overlap > best_overlap:
                best_overlap = overlap
                best_region = ri

        if best_region >= 0 and best_overlap > stage_bbox.area * 0.1:
            stage_to_region[si] = best_region
            region_to_stages[best_region].append(si)

    # --- Step 2: Find unmatched vision regions ---
    unmatched_regions = [ri for ri in range(vision_count)
                         if not region_to_stages[ri]]

    if not unmatched_regions:
        # Every vision region already has a rules stage — nothing to expand
        return None

    # --- Step 3: Gather candidate elements for promotion ---
    # Candidates come from: fixed elements, companion elements, and any
    # element in all_elements not already assigned to a stage.
    stage_el_ids = set()
    for stage_els in rules_stages:
        for el in stage_els:
            stage_el_ids.add(id(el))

    non_stage_els: List[ElementRecord] = []
    for el in all_els:
        if id(el) not in stage_el_ids:
            non_stage_els.append(el)

    if not non_stage_els:
        # No candidate elements available for promotion
        return None

    # --- Step 4: Assign non-stage elements to unmatched vision regions ---
    new_stages_from_vision: Dict[int, List[ElementRecord]] = {
        ri: [] for ri in unmatched_regions}
    promoted_el_ids = set()

    for el in non_stage_els:
        best_region = -1
        best_overlap = 0.0
        for ri in unmatched_regions:
            vbox = vision_bboxes[ri]
            overlap = el.bbox.overlap_area(vbox)
            if overlap > best_overlap:
                best_overlap = overlap
                best_region = ri

        # Require overlap > 10% of element area
        if best_region >= 0 and best_overlap > el.bbox.area * 0.1:
            new_stages_from_vision[best_region].append(el)
            promoted_el_ids.add(id(el))
            role_changes.append({
                'element_desc': (
                    f'element #{el.index} '
                    f'({el.metadata.get("preset_geom", "custom")})'),
                'from_role': 'fixed/companion',
                'to_role': 'stage (promoted by vision)',
                'reason': (
                    f'Vision region {best_region} has no rules stage; '
                    f'element spatially overlaps'),
            })

    # Validate: each unmatched region should have at least one promoted element
    populated = [ri for ri in unmatched_regions
                 if new_stages_from_vision[ri]]
    if not populated:
        return None

    # --- Step 5: Build expanded stage list ---
    # Merge: original stages (at their matched region positions) +
    # new stages (at their vision region positions), ordered by region index.
    expanded_stages: List[List[ElementRecord]] = []
    region_order = sorted(
        set(stage_to_region.values()) | set(populated))

    for ri in range(vision_count):
        if ri in region_to_stages and region_to_stages[ri]:
            # Existing rules stage(s) — keep as-is (merge if multiple)
            merged = []
            for si in region_to_stages[ri]:
                merged.extend(rules_stages[si])
            expanded_stages.append(merged)
        elif ri in new_stages_from_vision and new_stages_from_vision[ri]:
            # New stage from vision
            expanded_stages.append(new_stages_from_vision[ri])
        # else: vision region with no elements — skip

    if len(expanded_stages) <= rules_count:
        # Expansion didn't produce more stages — not useful
        return None

    agreements.append(
        f'Vision expansion: promoted elements into {len(populated)} '
        f'new stage(s), total {len(expanded_stages)} stages '
        f'(was {rules_count})')

    # Rebuild fixed list — remove promoted elements
    new_fixed = [el for el in rules_result.fixed
                 if id(el) not in promoted_el_ids]

    # Rebuild companions — remove any promoted companions
    new_companions = [c for c in rules_result.companions
                      if id(c.element) not in promoted_el_ids]

    return DetectionResult(
        stages=expanded_stages,
        companions=new_companions,
        connectors=rules_result.connectors,
        fixed=new_fixed,
        pattern_type=rules_result.pattern_type,
        pattern_params=rules_result.pattern_params,
        confidence=rules_result.confidence,
        alternatives=rules_result.alternatives,
        all_elements=rules_result.all_elements,
    )


# ---------------------------------------------------------------------------
#  Multi-signal ordering
# ---------------------------------------------------------------------------

def _multi_signal_ordering(
    result: DetectionResult,
    vision: Dict[str, Any],
    current_order: List[int],
) -> List[int]:
    """Combine multiple signals to determine the best stage ordering.

    Signals (in priority order):
    1. Text content indicators (explicit numbers like "01", "Step 1")
    2. Vision-detected flow direction (already applied in current_order)
    3. Size progression (tapering/growing suggests ordering)
    4. Color progression (hue/luminance sequence)
    5. Connector direction (start→end connectivity)

    Only overrides current_order when text signals provide strong evidence.
    """
    if len(result.stages) < 2:
        return current_order

    # --- Signal 1: Text content indicators ---
    stc = vision.get('stage_text_content', [])
    if stc:
        text_order = _order_from_text_indicators(stc, len(result.stages))
        if text_order is not None:
            return text_order

    # --- Signal 2: Stage start cue + flow (already in current_order) ---
    # current_order already encodes flow direction from _reorder_stages_by_flow

    # --- Signal 3: Size progression ---
    vh = vision.get('visual_hierarchy', '')
    if vh in ('tapering', 'growing') and len(current_order) >= 3:
        # Verify current order is consistent with size progression
        sizes = []
        for idx in current_order:
            if idx < len(result.stages) and result.stages[idx]:
                total_area = sum(el.bbox.area for el in result.stages[idx])
                sizes.append(total_area)
        if sizes and len(sizes) == len(current_order):
            if vh == 'tapering':
                # Should be decreasing
                is_decreasing = all(sizes[i] >= sizes[i+1] for i in range(len(sizes)-1))
                if not is_decreasing:
                    # Try reversing
                    reversed_order = list(reversed(current_order))
                    rev_sizes = [sizes[current_order.index(i)] if i in current_order else 0
                                 for i in reversed_order]
                    # Just reverse if it's clearly better
                    rev_decreasing = sum(1 for i in range(len(rev_sizes)-1)
                                         if rev_sizes[i] >= rev_sizes[i+1])
                    orig_decreasing = sum(1 for i in range(len(sizes)-1)
                                          if sizes[i] >= sizes[i+1])
                    if rev_decreasing > orig_decreasing:
                        return reversed_order

    return current_order


def _order_from_text_indicators(
    stage_text_content: List[Dict[str, Any]],
    n_stages: int,
) -> List[int] | None:
    """Try to determine stage order from explicit text indicators.

    Looks for sequential numbers (01, 02, 03...), letters (A, B, C...),
    or ordinal text (Step 1, Step 2...).

    Returns a mapping of position → stage index, or None if no clear ordering.
    """
    import re

    # Extract (stage_n, indicator_value) pairs
    indicators: List[tuple] = []  # (stage_n_0based, numeric_value)

    for entry in stage_text_content:
        stage_n = entry.get('stage_n', 0) - 1  # convert to 0-based
        if stage_n < 0 or stage_n >= n_stages:
            continue

        indicator = entry.get('stage_indicator', '')
        text = entry.get('visible_text', '')

        # Try to extract a number from the indicator first, then from text
        num = None
        for source in [indicator, text]:
            if not source:
                continue
            # Match patterns like "01", "1", "Step 1", "#1", "Phase 1"
            m = re.search(r'(\d+)', source)
            if m:
                num = int(m.group(1))
                break

        if num is None:
            # Try letters: A=1, B=2, etc.
            for source in [indicator, text]:
                if not source:
                    continue
                m = re.match(r'^([A-Za-z])$', source.strip())
                if m:
                    num = ord(m.group(1).upper()) - ord('A') + 1
                    break

        if num is not None:
            indicators.append((stage_n, num))

    if len(indicators) < 2:
        return None

    # Sort by numeric value — this gives us the intended order
    indicators.sort(key=lambda x: x[1])

    # Check that we have a reasonable sequential pattern
    nums = [ind[1] for ind in indicators]
    # Allow gaps but require monotonic increase
    is_monotonic = all(nums[i] < nums[i+1] for i in range(len(nums)-1))
    if not is_monotonic:
        return None

    # Build order: position i should show stage indicators[i][0]
    order = [ind[0] for ind in indicators]

    # If we don't have indicators for all stages, append remaining stages
    covered = set(order)
    for i in range(n_stages):
        if i not in covered:
            order.append(i)

    return order


# ---------------------------------------------------------------------------
#  Vision hints extraction
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
#  Genome-enriched confidence computation
# ---------------------------------------------------------------------------

def compute_genome_confidence(
    detection: DetectionResult,
    vision_result: Dict[str, Any],
    elements: List[ElementRecord],
    agreements: Optional[List[str]] = None,
    disagreements: Optional[List[str]] = None,
    n_genome_elements: int = 0,
) -> float:
    """Compute confidence for genome-enriched detection.

    Signals (weighted):
    1. Vision self-confidence (20%): vision_result["confidence"] / 100
    2. Element coverage (20%): fraction of elements assigned a role
    3. Stage geometry coherence (15%): spatial pattern quality (R²)
    4. Index validity (15%): all indices in vision result exist in genome
    5. Role consistency (10%): companions near anchors, connectors between stages
    6. Pattern nesting validity (10%): nested elements contained geometrically
    7. Text-label match (10%): vision labels match element text

    Args:
        detection: DetectionResult from genome_vision_to_detection.
        vision_result: Raw genome vision response.
        elements: Flattened element list.
        agreements: Mutable list to append agreement strings.
        disagreements: Mutable list to append disagreement strings.
        n_genome_elements: Total genome count (elements + SmartArt extras).
            Indices up to this value are valid genome references.

    Returns:
        Confidence score 0.0–1.0.
    """
    if agreements is None:
        agreements = []
    if disagreements is None:
        disagreements = []

    n_elements = len(elements)
    scores: Dict[str, Tuple[float, float]] = {}  # name -> (score, weight)

    # --- Signal 1: Vision self-confidence ---
    v_conf = vision_result.get('confidence', 50) / 100.0
    scores['vision_confidence'] = (max(0.0, min(1.0, v_conf)), 0.20)

    # --- Signal 2: Element coverage ---
    assigned = set()
    for stage_els in detection.stages:
        for el in stage_els:
            assigned.add(el.index)
    for c in detection.companions:
        assigned.add(c.element.index)
    for c in detection.connectors:
        assigned.add(c.element.index)
    for el in detection.fixed:
        assigned.add(el.index)
    coverage = len(assigned) / max(n_elements, 1)
    scores['element_coverage'] = (coverage, 0.20)
    if coverage >= 0.9:
        agreements.append(f'Element coverage: {coverage:.0%}')
    elif coverage < 0.5:
        disagreements.append(f'Low element coverage: {coverage:.0%}')

    # --- Signal 3: Stage geometry coherence ---
    # Check if stages form a recognizable spatial pattern
    if len(detection.stages) >= 2:
        centroids = []
        for stage_els in detection.stages:
            if stage_els:
                cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
                cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
                centroids.append((cx, cy))

        if len(centroids) >= 2:
            # Compute linear R² as a proxy for spatial coherence
            xs = [c[0] for c in centroids]
            ys = [c[1] for c in centroids]
            mean_x = sum(xs) / len(xs)
            mean_y = sum(ys) / len(ys)

            # Determine dominant axis and compute R²
            x_range = max(xs) - min(xs)
            y_range = max(ys) - min(ys)

            if x_range > y_range and x_range > 0:
                num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
                den = sum((x - mean_x) ** 2 for x in xs)
                m = num / den if den > 0 else 0
                b = mean_y - m * mean_x
                ss_res = sum((y - (m * x + b)) ** 2 for x, y in zip(xs, ys))
                ss_tot = sum((y - mean_y) ** 2 for y in ys)
                r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
            elif y_range > 0:
                num = sum((y - mean_y) * (x - mean_x) for x, y in zip(xs, ys))
                den = sum((y - mean_y) ** 2 for y in ys)
                m = num / den if den > 0 else 0
                b = mean_x - m * mean_y
                ss_res = sum((x - (m * y + b)) ** 2 for x, y in zip(xs, ys))
                ss_tot = sum((x - mean_x) ** 2 for x in xs)
                r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
            else:
                r2 = 0.5  # all on same point

            geo_score = max(0.0, min(1.0, r2))
        else:
            geo_score = 0.5
    else:
        geo_score = 0.3
    scores['geometry_coherence'] = (geo_score, 0.15)

    # --- Signal 4: Index validity ---
    # n_valid includes SmartArt extras — vision can validly reference
    # indices beyond len(elements) if they're in the genome text.
    n_valid = max(n_genome_elements, n_elements)

    elem_roles = vision_result.get('element_roles', {})
    total_refs = 0
    valid_refs = 0
    for idx_str in elem_roles:
        try:
            idx = int(idx_str)
            total_refs += 1
            if 0 <= idx < n_valid:
                valid_refs += 1
            else:
                disagreements.append(f'Invalid element index: {idx}')
        except ValueError:
            total_refs += 1

    # Also check pattern stage indices
    for pat in vision_result.get('patterns', []):
        for stage in pat.get('stages', []):
            for idx in stage.get('element_indices', []):
                total_refs += 1
                if 0 <= idx < n_valid:
                    valid_refs += 1

    idx_validity = valid_refs / max(total_refs, 1)
    scores['index_validity'] = (idx_validity, 0.15)
    if idx_validity < 1.0:
        disagreements.append(
            f'Index validity: {valid_refs}/{total_refs} references valid')

    # --- Signal 5: Role consistency ---
    role_issues = 0
    role_checks = 0

    # Check companions are near their anchor stages
    for comp in detection.companions:
        if comp.anchor_stage < len(detection.stages):
            anchor_els = detection.stages[comp.anchor_stage]
            if anchor_els:
                anchor_cx = sum(
                    el.bbox.center_x for el in anchor_els) / len(anchor_els)
                anchor_cy = sum(
                    el.bbox.center_y for el in anchor_els) / len(anchor_els)
                dist = math.sqrt(
                    (comp.element.bbox.center_x - anchor_cx) ** 2 +
                    (comp.element.bbox.center_y - anchor_cy) ** 2)
                # Use stage diagonal as scale reference
                diag = math.sqrt(
                    anchor_els[0].bbox.cx ** 2 +
                    anchor_els[0].bbox.cy ** 2)
                role_checks += 1
                if dist > diag * 3:
                    role_issues += 1

    role_score = 1.0 - (role_issues / max(role_checks, 1))
    scores['role_consistency'] = (max(0.0, role_score), 0.10)

    # --- Signal 6: Pattern nesting validity ---
    # Check that nested pattern elements are geometrically inside parent stage
    nest_score = 1.0
    nested_patterns = detection.nested_patterns if hasattr(
        detection, 'nested_patterns') else []
    if nested_patterns:
        # Basic check: nested patterns exist and have valid structure
        nest_valid = sum(
            1 for np in nested_patterns
            if np.get('stages') and len(np.get('stages', [])) >= 2
        )
        nest_score = nest_valid / max(len(nested_patterns), 1)
    scores['nesting_validity'] = (nest_score, 0.10)

    # --- Signal 7: Text-label match ---
    text_matches = 0
    text_checks = 0
    for pat in vision_result.get('patterns', []):
        for stage in pat.get('stages', []):
            label = stage.get('label', '')
            if not label:
                continue
            indices = stage.get('element_indices', [])
            for idx in indices:
                if 0 <= idx < n_elements:
                    el_text = elements[idx].metadata.get('text_content', '')
                    if el_text:
                        text_checks += 1
                        if label.lower() in el_text.lower() or \
                                el_text.lower() in label.lower():
                            text_matches += 1

    text_score = text_matches / max(text_checks, 1) if text_checks > 0 else 0.5
    scores['text_label_match'] = (text_score, 0.10)

    # --- Weighted combination ---
    total = sum(score * weight for score, weight in scores.values())
    total_weight = sum(weight for _, weight in scores.values())
    base_confidence = total / max(total_weight, 0.01)

    # Convergent boost when most signals agree
    n_strong = sum(1 for s, _ in scores.values() if s >= 0.7)
    n_total = len(scores)
    agreement_ratio = n_strong / max(n_total, 1)
    boost = agreement_ratio ** 2 * (1.0 - base_confidence) * 0.5
    confidence = base_confidence + boost

    return max(0.0, min(1.0, confidence))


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

    # Construction technique
    hints.construction_technique = vision.get('construction_technique', '')
    hints.shapes_per_stage = vision.get('shapes_per_stage', 1)

    # Stage text content (for ordering and semantic context)
    hints.stage_text_content = vision.get('stage_text_content', [])
    hints.stage_start_cue = vision.get('stage_start_cue', '')

    # Section F: Element-to-stage spatial mapping
    hints.stage_regions = vision.get('stage_regions', [])

    # Section G: Companion relationship map
    hints.companion_map = vision.get('companion_map', [])

    # Section H: Scale behavior
    hints.scale_rules = vision.get('scale_rules', [])

    # Section I: Anchor & growth direction
    ap = vision.get('anchor_point', '')
    if isinstance(ap, dict):
        hints.anchor_point = ap
    elif isinstance(ap, str) and ap:
        # Parse simplified format "position: description"
        if ':' in ap:
            pos, desc = ap.split(':', 1)
            hints.anchor_point = {'position': pos.strip(), 'description': desc.strip()}
        else:
            hints.anchor_point = {'position': ap.strip(), 'description': ''}
    hints.growth_direction = vision.get('growth_direction', '')
    hints.scale_down_strategy = vision.get('scale_down_strategy', '')

    # Section K: Slide context & semantic ordering (flattened in schema)
    hints.slide_context = {
        'topic': vision.get('slide_topic', ''),
        'domain': vision.get('slide_domain', ''),
        'content_type': vision.get('slide_content_type', ''),
        'has_real_content': vision.get('has_real_content', True),
        'creator_intent': vision.get('creator_intent', 'unknown'),
    }

    # Layer 1 validation signals
    hints.semantic_min_stages = vision.get('semantic_min_stages', 0)
    hints.semantic_max_stages = vision.get('semantic_max_stages', 0)
    hints.axis_validation = vision.get('axis_validation', '')
    hints.grouping_quality = vision.get('grouping_quality', 0)
    hints.companion_consistency = vision.get('companion_consistency', 0)
    hints.semantic_stage_order = {
        'ordered_stage_numbers': vision.get('semantic_stage_order', []),
        'reasoning': vision.get('semantic_order_reasoning', ''),
        'confidence': vision.get('semantic_order_confidence', 0),
        'ordering_source': vision.get('semantic_order_source', 'indeterminate'),
    }

    # Section J: Visual asset catalog
    hints.icon_catalog = vision.get('icon_catalog', [])
    hints.picture_catalog = vision.get('picture_catalog', [])
    sv = vision.get('style_variables', {})
    if sv:
        hints.style_variables = sv

    return hints
