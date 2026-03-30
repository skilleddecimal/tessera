"""Universal infographic detection system.

Implements the 13 Rules from CLAUDE.md. No type knowledge, no hardcoded
thresholds, no template-specific branches. Every decision is derived from
the slide's own data.

Public API:
    detect_slide(sp_tree, slide_w, slide_h) -> DetectionResult
    detect_slide_enriched(sp_tree, slide_w, slide_h, pptx_path, slide_num)
        -> EnrichedDetectionResult  (rules + vision, post-hoc reconciliation)
    detect_slide_fused(sp_tree, slide_w, slide_h, pptx_path, slide_num)
        -> EnrichedDetectionResult  (rules + vision, fused candidate injection)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .types import (DetectionResult, ElementRecord, BBox,
                    EnrichedDetectionResult, VisionHints)
from .flatten import flatten_elements
from .candidates import generate_candidates, inject_vision_candidate
from .scoring import score_and_select
from .roles import classify_roles, reanchor_with_vision
from .report import build_report


def detect_slide(sp_tree, slide_w: int, slide_h: int) -> DetectionResult:
    """Run full detection pipeline on a slide.

    Args:
        sp_tree: lxml element for the slide's spTree.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.

    Returns:
        DetectionResult with stages, companions, connectors, fixed elements,
        pattern info, confidence, and alternatives.
    """
    # Rule 1: Flatten all elements to slide-space
    elements = flatten_elements(sp_tree, slide_w, slide_h)

    if len(elements) < 2:
        return DetectionResult.empty(elements)

    # Rule 2 + 12: Generate candidate groupings from data-derived similarity
    candidates = generate_candidates(elements)

    if not candidates:
        return DetectionResult.empty(elements)

    # Rule 2 + 4: Score all candidates against all pattern models, pick best
    best, alternatives = score_and_select(candidates, elements, slide_w, slide_h)

    if best is None:
        return DetectionResult.empty(elements)

    # Rule 3: Classify non-stage elements by spatial relationship
    stages, companions, connectors, fixed = classify_roles(
        elements, best, slide_w, slide_h)

    # Rule 13: Compute confidence, build result with alternatives
    return build_report(
        stages, companions, connectors, fixed,
        best, alternatives, elements, slide_w, slide_h)


def detect_slide_enriched(
    sp_tree,
    slide_w: int,
    slide_h: int,
    pptx_path: Optional[Path] = None,
    slide_num: int = 1,
) -> EnrichedDetectionResult:
    """Run full detection pipeline with vision validation (post-hoc reconciliation).

    Runs the rules engine first, then calls vision AI to validate and
    potentially expand the result (e.g., discovering stages the rules
    engine missed). The enriched result includes confidence adjustments,
    vision hints, stage ordering, and role changes — all transparent.

    For the newer fused approach where vision creates a candidate that
    competes through standard scoring, use detect_slide_fused() instead.

    Args:
        sp_tree: lxml element for the slide's spTree.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        pptx_path: Path to the PPTX file (needed for vision rendering).
        slide_num: 1-based slide number within the PPTX.

    Returns:
        EnrichedDetectionResult wrapping the (possibly modified) DetectionResult
        with vision-derived metadata.
    """
    rules_result = detect_slide(sp_tree, slide_w, slide_h)

    if pptx_path is None:
        # No PPTX path → can't render image for vision → return bare wrapper
        return EnrichedDetectionResult(
            detection=rules_result,
            stage_order=list(range(len(rules_result.stages))),
            adjusted_confidence=rules_result.confidence,
            agreements=[],
            disagreements=[],
            vision_hints=VisionHints(),
            vision_raw={},
            role_changes=[],
        )

    # Run vision validation — this calls Gemini, then reconcile() internally
    from .vision import validate_with_vision

    try:
        enriched = validate_with_vision(
            pptx_path=str(pptx_path),
            rules_result=rules_result,
            slide_index=slide_num - 1,  # validate_with_vision uses 0-based
        )
        return enriched
    except Exception as exc:
        # Vision failed — return bare wrapper so pipeline continues
        print(f'Vision validation failed: {exc}')
        return EnrichedDetectionResult(
            detection=rules_result,
            stage_order=list(range(len(rules_result.stages))),
            adjusted_confidence=rules_result.confidence,
            agreements=[],
            disagreements=[f'Vision validation error: {exc}'],
            vision_hints=VisionHints(),
            vision_raw={},
            role_changes=[],
        )


def detect_slide_fused(
    sp_tree,
    slide_w: int,
    slide_h: int,
    pptx_path: Optional[Path] = None,
    slide_num: int = 1,
) -> EnrichedDetectionResult:
    """Fused detection: rules + vision collaborating, not competing.

    The "Two Cameras" architecture:
    1. Rules engine runs fully (baseline result with geometric precision)
    2. Vision analyzes the slide (semantic understanding)
    3. Vision's stage grouping becomes an additional CANDIDATE that competes
       through the same scoring pipeline (Rule 4: score, don't branch)
    4. Winner is picked by geometric scoring — whether it came from rules
       or vision doesn't matter
    5. Companions are re-anchored using vision's semantic knowledge
    6. Confidence computed from fused evidence (both systems contributing)

    The key insight: vision doesn't override rules. It creates an alternative
    interpretation that the rules scoring evaluates on equal footing.

    Args:
        sp_tree: lxml element for the slide's spTree.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        pptx_path: Path to the PPTX file (needed for vision rendering).
        slide_num: 1-based slide number within the PPTX.

    Returns:
        EnrichedDetectionResult with fused detection, vision hints,
        and full audit trail.
    """
    # --- Step 1: Rules engine (full pipeline) ---
    elements = flatten_elements(sp_tree, slide_w, slide_h)

    if len(elements) < 2:
        result = DetectionResult.empty(elements)
        return EnrichedDetectionResult.without_vision(result)

    rules_candidates = generate_candidates(elements)
    rules_result = None

    if rules_candidates:
        best, alternatives = score_and_select(
            rules_candidates, elements, slide_w, slide_h)
        if best is not None:
            stages, companions, connectors, fixed = classify_roles(
                elements, best, slide_w, slide_h)
            rules_result = build_report(
                stages, companions, connectors, fixed,
                best, alternatives, elements, slide_w, slide_h)

    if rules_result is None:
        rules_result = DetectionResult.empty(elements)

    # --- Step 2: Vision analysis ---
    if pptx_path is None:
        return EnrichedDetectionResult.without_vision(rules_result)

    from .vision import validate_with_vision, pptx_slide_to_image, \
        analyze_slide_with_vision

    try:
        # Get vision data independently
        image_bytes = pptx_slide_to_image(str(pptx_path), slide_num - 1)
        if image_bytes is None:
            return EnrichedDetectionResult.without_vision(rules_result)

        vision = analyze_slide_with_vision(image_bytes, rules_result)
    except Exception as exc:
        print(f'Vision analysis failed: {exc}')
        return EnrichedDetectionResult.without_vision(rules_result)

    # --- Step 3: Vision candidate injection ---
    stage_regions = vision.get('stage_regions', [])
    vision_candidate = inject_vision_candidate(
        elements, stage_regions, slide_w, slide_h)

    agreements = []
    disagreements = []
    role_changes = []

    # Combine rules candidates with vision candidate and re-score
    fused_candidates = list(rules_candidates)
    if vision_candidate is not None:
        fused_candidates.append(vision_candidate)
        agreements.append(
            f'Vision candidate injected: {len(vision_candidate.stage_indices)} '
            f'stages from {len(stage_regions)} vision regions')

    # Re-score all candidates (rules + vision) through the same algorithm
    fused_best, fused_alternatives = score_and_select(
        fused_candidates, elements, slide_w, slide_h)

    if fused_best is None:
        # Scoring failed — fall back to rules result
        from .vision_reconcile import reconcile
        return reconcile(rules_result, vision)

    # Track whether vision candidate won
    vision_won = (fused_best.similarity_type == 'vision_semantic')
    if vision_won:
        agreements.append(
            'Vision candidate won scoring — geometric quality confirmed '
            'semantic grouping')
    else:
        agreements.append(
            f'Rules candidate won scoring '
            f'(type={fused_best.similarity_type})')

    # --- Step 4: Classify roles with fused winner ---
    stages, companions, connectors, fixed = classify_roles(
        elements, fused_best, slide_w, slide_h)

    # --- Step 5: Vision companion re-anchoring ---
    vision_companion_map = vision.get('companion_map', [])
    if vision_companion_map and companions:
        companions, anchor_changes = reanchor_with_vision(
            companions, stages, vision_companion_map, slide_w, slide_h)
        role_changes.extend(anchor_changes)

    # --- Step 6: Build fused result ---
    fused_result = build_report(
        stages, companions, connectors, fixed,
        fused_best, fused_alternatives, elements, slide_w, slide_h)

    # --- Step 7: Compute fused confidence ---
    from .vision_reconcile import (
        _compute_final_confidence, _extract_vision_hints,
        _reorder_stages_by_flow, _multi_signal_ordering)

    # Stage ordering from vision
    flow = vision.get('flow_direction', 'unknown')
    n_stages = len(fused_result.stages)
    if flow != 'unknown' and n_stages >= 2:
        stage_order = _reorder_stages_by_flow(fused_result, flow)
    else:
        stage_order = list(range(n_stages))

    stage_order = _multi_signal_ordering(fused_result, vision, stage_order)

    # Confidence from fused evidence
    adjusted = _compute_final_confidence(
        rules_result, fused_result, vision,
        reconciled=vision_won, agreements=agreements,
        disagreements=disagreements)

    # Generation hints from vision
    hints = _extract_vision_hints(vision)

    return EnrichedDetectionResult(
        detection=fused_result,
        stage_order=stage_order,
        adjusted_confidence=adjusted,
        agreements=agreements,
        disagreements=disagreements,
        vision_hints=hints,
        vision_raw=vision,
        role_changes=role_changes,
    )
