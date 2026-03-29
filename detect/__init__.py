"""Universal infographic detection system.

Implements the 13 Rules from CLAUDE.md. No type knowledge, no hardcoded
thresholds, no template-specific branches. Every decision is derived from
the slide's own data.

Public API:
    detect_slide(sp_tree, slide_w, slide_h) -> DetectionResult
"""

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
