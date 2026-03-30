"""Universal infographic detection system.

Implements the 13 Rules from CLAUDE.md. No type knowledge, no hardcoded
thresholds, no template-specific branches. Every decision is derived from
the slide's own data.

Public API:
    detect_slide(sp_tree, slide_w, slide_h) -> DetectionResult
    detect_slide_enriched(sp_tree, slide_w, slide_h, pptx_path, slide_num)
        -> EnrichedDetectionResult  (rules + vision)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .types import (DetectionResult, ElementRecord, BBox,
                    EnrichedDetectionResult, VisionHints)
from .flatten import flatten_elements
from .candidates import generate_candidates
from .scoring import score_and_select
from .roles import classify_roles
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
    """Run full detection pipeline with vision validation.

    Runs the rules engine first, then calls vision AI to validate and
    potentially expand the result (e.g., discovering stages the rules
    engine missed). The enriched result includes confidence adjustments,
    vision hints, stage ordering, and role changes — all transparent.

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
