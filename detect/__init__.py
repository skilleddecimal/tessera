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
    detect_slide_genome(sp_tree, slide_w, slide_h, pptx_path, slide_num, slide)
        -> EnrichedDetectionResult  (genome-enriched vision, primary entry point)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .types import (DetectionResult, ElementRecord, BBox,
                    EnrichedDetectionResult, VisionHints)
from .flatten import flatten_elements, extract_theme_color_map
from .candidates import generate_candidates, inject_vision_candidate
from .scoring import score_and_select
from .roles import classify_roles, reanchor_with_vision
from .report import build_report
from .progression import compute_stage_progression
from .theme import compute_slide_theme


def detect_slide(sp_tree, slide_w: int, slide_h: int,
                 theme_map=None) -> DetectionResult:
    """Run full detection pipeline on a slide.

    Args:
        sp_tree: lxml element for the slide's spTree.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        theme_map: Optional scheme color -> hex mapping from the PPTX theme.

    Returns:
        DetectionResult with stages, companions, connectors, fixed elements,
        pattern info, confidence, and alternatives.
    """
    # Rule 1: Flatten all elements to slide-space
    elements = flatten_elements(sp_tree, slide_w, slide_h, theme_map)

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
    result = build_report(
        stages, companions, connectors, fixed,
        best, alternatives, elements, slide_w, slide_h)

    # Stage progression: determine start, direction, ordering
    result.progression = compute_stage_progression(result, elements)

    # Slide theme: extract color palette, progression, visual context
    result.theme = compute_slide_theme(result, elements, slide_w, slide_h)

    return result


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
    theme_map = None
    if pptx_path is not None:
        theme_map = extract_theme_color_map(str(pptx_path))
    rules_result = detect_slide(sp_tree, slide_w, slide_h, theme_map)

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
    """True fused detection: rules + vision as independent, equal systems.

    Architecture — "Two Independent Cameras":

    1. Vision analyzes the slide INDEPENDENTLY (no rules context)
    2. Rules engine generates candidates from XML geometry
    3. Vision's stage regions become an additional candidate
    4. Vision corroboration feeds into scoring as the 7th signal
       (all candidates benefit or suffer from vision agreement)
    5. Role classification uses vision companion_map as tiebreaker
    6. Confidence computed from convergent independent evidence

    Key differences from the old sequential approach:
    - Vision sees ONLY the image (no confirmation bias)
    - Vision informs candidate SCORING (not just adds one candidate)
    - Vision companion hints feed INTO classify_roles (not post-hoc)
    - Both systems contribute to EVERY decision in the pipeline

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
    # --- Step 0: Extract theme colors ---
    theme_map = None
    if pptx_path is not None:
        theme_map = extract_theme_color_map(str(pptx_path))

    # --- Step 1: Flatten elements (shared input for both systems) ---
    elements = flatten_elements(sp_tree, slide_w, slide_h, theme_map)

    if len(elements) < 2:
        result = DetectionResult.empty(elements)
        return EnrichedDetectionResult.without_vision(result)

    # --- Step 2: Independent vision analysis (no rules context) ---
    vision = None
    vision_bboxes = None
    vision_provider = None
    if pptx_path is not None:
        from .vision import pptx_slide_to_image, analyze_slide_independent
        from .types import BBox

        try:
            image_bytes = pptx_slide_to_image(str(pptx_path), slide_num - 1)
            if image_bytes is not None:
                vision = analyze_slide_independent(image_bytes)
                vision_provider = vision.get('_provider', 'unknown')
                # Convert vision stage regions to absolute EMU bboxes
                # for the corroboration signal in scoring
                stage_regions = vision.get('stage_regions', [])
                if stage_regions:
                    vision_bboxes = []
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
                        if w > 0 and h > 0:
                            vision_bboxes.append(BBox(x=x, y=y, cx=w, cy=h))
        except Exception as exc:
            print(f'Vision analysis failed: {exc}')
            vision = None
            vision_bboxes = None
            vision_provider = None

    # --- Step 3: Rules candidate generation ---
    rules_candidates = generate_candidates(elements)

    # --- Step 4: Vision candidate injection (competes equally) ---
    agreements = []
    disagreements = []
    role_changes = []

    all_candidates = list(rules_candidates)
    if vision and vision_provider:
        agreements.append(f'Vision provider: {vision_provider}')
    if vision and vision.get('stage_regions'):
        # Vision's pattern confidence (1-10) normalized to 0.0-1.0
        v_conf = vision.get('pattern_confidence', 5) / 10.0
        vision_candidate = inject_vision_candidate(
            elements, vision['stage_regions'], slide_w, slide_h,
            vision_confidence=v_conf)
        if vision_candidate is not None:
            all_candidates.append(vision_candidate)
            agreements.append(
                f'Vision candidate injected: '
                f'{len(vision_candidate.stage_indices)} stages '
                f'from {len(vision["stage_regions"])} vision regions')

    if not all_candidates:
        result = DetectionResult.empty(elements)
        return EnrichedDetectionResult.without_vision(result)

    # --- Step 5: Score all candidates with vision corroboration ---
    # Vision corroboration signals: bbox overlap (7th) and stage count
    # agreement (8th). When vision is unavailable, both are 0 for all
    # candidates → zero variance → zero weight → naturally drops out.
    v_stage_count = vision.get('stage_count', 0) if vision else 0
    v_semantic_min = vision.get('semantic_min_stages', 0) if vision else 0
    v_semantic_max = vision.get('semantic_max_stages', 0) if vision else 0
    v_pattern_type = vision.get('pattern_type', '') if vision else ''
    v_shapes_per_stage = vision.get('shapes_per_stage', 0) if vision else 0
    v_spatial_min = vision.get('min_stages', 0) if vision else 0
    v_spatial_max = vision.get('max_stages', 0) if vision else 0
    fused_best, fused_alternatives = score_and_select(
        all_candidates, elements, slide_w, slide_h,
        vision_stage_bboxes=vision_bboxes,
        vision_stage_count=v_stage_count,
        vision_semantic_min=v_semantic_min,
        vision_semantic_max=v_semantic_max,
        vision_pattern_type=v_pattern_type,
        vision_shapes_per_stage=v_shapes_per_stage,
        vision_spatial_min=v_spatial_min,
        vision_spatial_max=v_spatial_max)

    if fused_best is None:
        result = DetectionResult.empty(elements)
        if vision:
            return EnrichedDetectionResult(
                detection=result,
                stage_order=[],
                adjusted_confidence=0.0,
                agreements=[],
                disagreements=['All candidates scored 0'],
                vision_hints=VisionHints(),
                vision_raw=vision,
                role_changes=[],
            )
        return EnrichedDetectionResult.without_vision(result)

    # Track whether vision candidate won
    vision_won = (fused_best.similarity_type == 'vision_semantic')
    if vision_won:
        agreements.append(
            'Vision candidate won scoring — geometric quality confirmed '
            'semantic grouping')
        # Fix 2: Vision candidate carries vision's pattern type, not the
        # geometric model's best fit. The geometric fit scored it correctly
        # (pattern_score stays), but the label comes from vision's analysis.
        if v_pattern_type and v_pattern_type != 'unknown':
            fused_best.pattern_type = v_pattern_type
    elif vision is not None:
        agreements.append(
            f'Rules candidate won scoring '
            f'(type={fused_best.similarity_type})')

    # --- Step 6: Role classification with vision companion hints ---
    # Vision companion_map feeds INTO classify_roles as a tiebreaker
    # for ambiguous anchor assignments (not post-hoc override).
    vision_companion_map = vision.get('companion_map', []) if vision else []
    stages, companions, connectors, fixed = classify_roles(
        elements, fused_best, slide_w, slide_h,
        vision_companion_map=vision_companion_map)

    # --- Step 7: Build fused result ---
    fused_result = build_report(
        stages, companions, connectors, fixed,
        fused_best, fused_alternatives, elements, slide_w, slide_h)

    # Stage progression and theme (from slide data + vision context)
    fused_result.progression = compute_stage_progression(
        fused_result, elements, vision_data=vision)
    fused_result.theme = compute_slide_theme(fused_result, elements, slide_w, slide_h)

    if vision is None:
        return EnrichedDetectionResult.without_vision(fused_result)

    # --- Step 8: Compute fused confidence from independent evidence ---
    from .vision_reconcile import (
        _compute_final_confidence, _extract_vision_hints,
        _reorder_stages_by_flow, _multi_signal_ordering)

    # Also compute a rules-only result for confidence comparison
    if rules_candidates:
        rules_best, _ = score_and_select(
            rules_candidates, elements, slide_w, slide_h)
        if rules_best is not None:
            r_stages, r_comps, r_conns, r_fixed = classify_roles(
                elements, rules_best, slide_w, slide_h)
            rules_result = build_report(
                r_stages, r_comps, r_conns, r_fixed,
                rules_best, [], elements, slide_w, slide_h)
        else:
            rules_result = DetectionResult.empty(elements)
    else:
        rules_result = DetectionResult.empty(elements)

    # Stage ordering from vision
    flow = vision.get('flow_direction', 'unknown')
    n_stages = len(fused_result.stages)
    if flow != 'unknown' and n_stages >= 2:
        stage_order = _reorder_stages_by_flow(fused_result, flow)
    else:
        stage_order = list(range(n_stages))

    stage_order = _multi_signal_ordering(fused_result, vision, stage_order)

    # Confidence from convergent independent evidence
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


def detect_slide_genome(
    sp_tree,
    slide_w: int,
    slide_h: int,
    pptx_path: Optional[Path] = None,
    slide_num: int = 1,
    slide=None,
) -> EnrichedDetectionResult:
    """Genome-enriched detection: vision sees the full element inventory.

    Architecture:
    1. Rules engine extracts geometry (flatten + SmartArt internals)
    2. Genome text built from element inventory
    3. Vision receives slide image + genome text in a single call
    4. Vision returns element indices and role assignments
    5. Results converted to standard DetectionResult

    This replaces spatial overlap matching with direct element references.
    Falls back to detect_slide_fused() on vision failure, then detect_slide().

    Args:
        sp_tree: lxml element for the slide's spTree.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        pptx_path: Path to the PPTX file (needed for slide image rendering).
        slide_num: 1-based slide number within the PPTX.
        slide: python-pptx slide object (for SmartArt extraction). Optional.

    Returns:
        EnrichedDetectionResult with genome-enriched detection and audit trail.
    """
    from .genome import build_genome_for_slide
    from .genome_convert import genome_vision_to_detection
    from .vision import pptx_slide_to_image, analyze_slide_with_genome
    from .vision_reconcile import _extract_vision_hints

    # --- Step 0: Extract theme colors (Rule 12: decisions from slide's own data) ---
    theme_map = None
    if pptx_path is not None:
        theme_map = extract_theme_color_map(str(pptx_path))

    # --- Step 1: Build genome ---
    elements, genome_text, smartart_extra = build_genome_for_slide(
        sp_tree, slide_w, slide_h, slide, theme_map)

    if len(elements) + len(smartart_extra) < 2:
        result = DetectionResult.empty(elements)
        return EnrichedDetectionResult.without_vision(result)

    # --- Step 2: Render slide image ---
    image_bytes = None
    if pptx_path is not None:
        try:
            image_bytes = pptx_slide_to_image(str(pptx_path), slide_num - 1)
        except Exception as exc:
            print(f'Slide image rendering failed: {exc}')

    if image_bytes is None:
        # No image → fall back to fused detection
        print('No slide image available, falling back to fused detection')
        return detect_slide_fused(sp_tree, slide_w, slide_h, pptx_path, slide_num)

    # --- Step 3: Genome-enriched vision analysis ---
    vision_result = None
    vision_provider = None
    try:
        vision_result, vision_provider = analyze_slide_with_genome(
            image_bytes, genome_text)
    except Exception as exc:
        print(f'Genome vision analysis failed: {exc}')

    if vision_result is None:
        # Vision failed → fall back to fused detection
        print('Vision failed, falling back to fused detection')
        try:
            return detect_slide_fused(
                sp_tree, slide_w, slide_h, pptx_path, slide_num)
        except Exception:
            return EnrichedDetectionResult.without_vision(
                detect_slide(sp_tree, slide_w, slide_h))

    # --- Step 4: Convert vision result to DetectionResult ---
    # Merge flat elements + SmartArt extras into a unified list so the
    # converter can resolve all genome indices (including SmartArt shapes).
    all_elements = list(elements) + list(smartart_extra)
    n_genome = len(all_elements)
    try:
        detection, anomalies = genome_vision_to_detection(
            vision_result, all_elements, slide_w, slide_h,
            n_genome_elements=n_genome)
    except Exception as exc:
        print(f'Genome conversion failed: {exc}')
        return detect_slide_fused(
            sp_tree, slide_w, slide_h, pptx_path, slide_num)

    # --- Step 4b: Revalidation loop ---
    # When anomalies are detected, send targeted questions back to vision
    # instead of silently overriding. When no anomalies, trust vision.
    agreements = [f'Vision provider: {vision_provider}']
    disagreements = []

    if anomalies:
        from .revalidate import build_revalidation_prompt, apply_revalidation
        agreements.append(
            f'{len(anomalies)} anomalies detected, requesting revalidation')

        reval_prompt = build_revalidation_prompt(
            anomalies, vision_result, genome_text)
        if reval_prompt:
            try:
                from .vision import revalidate_with_vision
                corrections = revalidate_with_vision(
                    image_bytes, reval_prompt)
                if corrections:
                    detection.stages, detection.companions, \
                        detection.connectors, detection.fixed = \
                        apply_revalidation(
                            detection.stages, detection.companions,
                            detection.connectors, detection.fixed,
                            anomalies, corrections, all_elements)
                    agreements.append(
                        f'Applied {len([c for c in corrections if c.get("action") == "correct"])} '
                        f'corrections from revalidation')
                else:
                    agreements.append(
                        'Revalidation returned no corrections')
            except Exception as exc:
                disagreements.append(
                    f'Revalidation failed: {exc}')
    else:
        agreements.append('No anomalies detected, trusting vision output')

    # --- Step 5: Compute genome confidence ---
    from .vision_reconcile import compute_genome_confidence

    adjusted_confidence = compute_genome_confidence(
        detection, vision_result, all_elements,
        agreements=agreements, disagreements=disagreements,
        n_genome_elements=n_genome)

    # --- Step 6: Build stage ordering ---
    n_stages = len(detection.stages)
    stage_order = list(range(n_stages))

    # Use reading_order from primary pattern if available
    patterns = vision_result.get('patterns', [])
    for pat in patterns:
        if pat.get('nested_inside', 'top-level') == 'top-level':
            ro = pat.get('reading_order', [])
            if ro and len(ro) == n_stages:
                # Convert 1-based to 0-based
                converted = [r - 1 for r in ro if 1 <= r <= n_stages]
                if len(converted) == n_stages and len(set(converted)) == n_stages:
                    stage_order = converted
            break

    # --- Step 7: Extract hints and wrap ---
    hints = _extract_vision_hints(vision_result)

    return EnrichedDetectionResult(
        detection=detection,
        stage_order=stage_order,
        adjusted_confidence=adjusted_confidence,
        agreements=agreements,
        disagreements=disagreements,
        vision_hints=hints,
        vision_raw=vision_result,
        role_changes=[],
    )
