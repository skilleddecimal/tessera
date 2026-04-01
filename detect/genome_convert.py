"""Convert genome vision results to DetectionResult.

Bridges the genome-enriched vision response (patterns, element_roles)
into the existing DetectionResult type so the rest of the pipeline
(learning, generation, SVG rendering) works unchanged.

Public API:
    genome_vision_to_detection(vision_result, elements, slide_w, slide_h)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .types import (
    BBox, CandidateGrouping, CompanionRecord, ConnectorRecord,
    DetectionResult, ElementRecord,
)


# ---------------------------------------------------------------------------
#  Pattern → CandidateGrouping conversion
# ---------------------------------------------------------------------------

def vision_to_candidates(
    vision_result: dict,
    elements: List[ElementRecord],
    n_genome_elements: int = 0,
) -> List[CandidateGrouping]:
    """Convert vision patterns to CandidateGrouping objects.

    Each pattern in vision_result["patterns"] becomes one candidate.

    Args:
        vision_result: Parsed genome vision response.
        elements: Flattened element list.
        n_genome_elements: Total genome element count (elements + SmartArt extras).
            Indices up to this value are considered valid genome references.
            Defaults to len(elements) if not provided.

    Returns:
        List of CandidateGrouping (one per pattern).
    """
    n_elements = len(elements)
    n_valid = max(n_genome_elements, n_elements)
    candidates = []
    confidence = vision_result.get('confidence', 50) / 100.0

    for pat in vision_result.get('patterns', []):
        stage_indices: List[List[int]] = []

        for stage in pat.get('stages', []):
            # Accept all valid genome indices, but only include
            # indices within the flat element list for stage grouping
            indices = [
                idx for idx in stage.get('element_indices', [])
                if 0 <= idx < n_elements
            ]
            if indices:
                stage_indices.append(indices)

        if len(stage_indices) < 2:
            continue

        candidates.append(CandidateGrouping(
            stage_indices=stage_indices,
            similarity_type='vision_semantic',
            similarity_score=confidence,
            pattern_type=pat.get('type', 'freeform'),
            pattern_score=confidence,
            combined_score=confidence,
        ))

    return candidates


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

def _geometric_reorder(
    stages: List[List[ElementRecord]],
    stage_n_to_idx: Dict[int, int],
    pattern_type: str,
) -> Tuple[List[List[ElementRecord]], Dict[int, int]]:
    """Reorder stages by geometric position for smooth spatial progressions.

    Vision's stage_n reflects reading/semantic order which may not follow
    a smooth spatial path. For spatial fitting (position_x/y progressions),
    stages must be ordered so positions trace a predictable curve:
    - Radial: sort by angle clockwise from top
    - Linear horizontal: sort by center_x
    - Linear vertical: sort by center_y
    - Grid: sort by row then column
    - Freeform: keep vision's order (no better option)

    Updates stage_n_to_idx to reflect the new ordering.

    Args:
        stages: Stages in vision's stage_n order.
        stage_n_to_idx: Mapping from vision stage_n → stage index.
        pattern_type: Pattern type string from vision.

    Returns:
        (reordered_stages, updated_stage_n_to_idx)
    """
    n = len(stages)
    if n < 2:
        return stages, stage_n_to_idx

    # Compute centroids for each stage
    centroids = []
    for i, stage_els in enumerate(stages):
        cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
        cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
        centroids.append((cx, cy, i))

    pt = pattern_type.lower()

    if 'radial' in pt or 'circular' in pt or 'cycle' in pt:
        # Sort by angle clockwise from top
        gcx = sum(c[0] for c in centroids) / n
        gcy = sum(c[1] for c in centroids) / n
        sort_key = []
        for cx, cy, orig_idx in centroids:
            angle = math.atan2(cy - gcy, cx - gcx)
            # Rotate so top (12 o'clock) = 0, clockwise = positive
            angle_cw = (angle + math.pi / 2) % (2 * math.pi)
            sort_key.append((angle_cw, orig_idx))
        sort_key.sort()
        new_order = [orig_idx for _, orig_idx in sort_key]

    elif 'horizontal' in pt:
        # Sort by center_x (left to right)
        indexed = [(cx, orig_idx) for cx, cy, orig_idx in centroids]
        indexed.sort()
        new_order = [orig_idx for _, orig_idx in indexed]

    elif 'vertical' in pt:
        # Sort by center_y (top to bottom)
        indexed = [(cy, orig_idx) for cx, cy, orig_idx in centroids]
        indexed.sort()
        new_order = [orig_idx for _, orig_idx in indexed]

    elif 'grid' in pt:
        # Sort by row (y cluster) then column (x within row)
        ys = sorted(set(round(cy / 100000) for _, cy, _ in centroids))
        row_map = {y: i for i, y in enumerate(ys)}
        indexed = []
        for cx, cy, orig_idx in centroids:
            row = row_map[round(cy / 100000)]
            indexed.append((row, cx, orig_idx))
        indexed.sort()
        new_order = [orig_idx for _, _, orig_idx in indexed]

    else:
        # Freeform / unknown — keep vision's order
        return stages, stage_n_to_idx

    # Check if already in geometric order (no-op optimization)
    if new_order == list(range(n)):
        return stages, stage_n_to_idx

    # Reorder stages
    reordered = [stages[i] for i in new_order]

    # Update stage_n_to_idx: vision stage_n now maps to new indices
    # Build reverse: old_idx → stage_n
    idx_to_stage_n: Dict[int, int] = {}
    for sn, idx in stage_n_to_idx.items():
        idx_to_stage_n[idx] = sn
    # Rebuild: stage_n → new_idx
    new_stage_n_to_idx: Dict[int, int] = {}
    for new_idx, old_idx in enumerate(new_order):
        if old_idx in idx_to_stage_n:
            new_stage_n_to_idx[idx_to_stage_n[old_idx]] = new_idx

    return reordered, new_stage_n_to_idx


def _find_nearest_stage(
    el: ElementRecord,
    stage_bboxes: Dict[int, Tuple[int, int, int, int]],
) -> Optional[int]:
    """Find the nearest primary stage by distance to bounding box.

    Uses shortest distance from the element's center to each stage's
    bounding box. When the element is far from all stages along one
    axis (e.g., labels positioned to the left of a funnel), falls back
    to the perpendicular axis to break ties.

    Args:
        el: Element to anchor.
        stage_bboxes: {stage_index: (x_min, y_min, x_max, y_max)}

    Returns:
        0-based stage index, or None if no stages.
    """
    if not stage_bboxes:
        return None
    ex, ey = el.bbox.center_x, el.bbox.center_y

    # Compute per-axis distances for each stage
    stage_dists = []
    for stage_idx, (x1, y1, x2, y2) in stage_bboxes.items():
        dx = max(x1 - ex, 0, ex - x2)
        dy = max(y1 - ey, 0, ey - y2)
        stage_dists.append((stage_idx, dx, dy))

    # Check if the element is uniformly far on one axis — if the
    # min X-distance across all stages is > 2× the range of
    # X-distances, then X is not discriminating — use Y only.
    dxs = [d[1] for d in stage_dists]
    dys = [d[2] for d in stage_dists]
    min_dx, max_dx = min(dxs), max(dxs)
    min_dy, max_dy = min(dys), max(dys)
    dx_range = max_dx - min_dx if max_dx > 0 else 1
    dy_range = max_dy - min_dy if max_dy > 0 else 1

    best_idx = None
    best_dist = float('inf')
    for stage_idx, dx, dy in stage_dists:
        # If X variation is small relative to X distance, use Y only
        if min_dx > 0 and dx_range / min_dx < 0.3:
            dist = dy * dy
        # If Y variation is small relative to Y distance, use X only
        elif min_dy > 0 and dy_range / min_dy < 0.3:
            dist = dx * dx
        else:
            dist = dx * dx + dy * dy
        if dist < best_dist:
            best_dist = dist
            best_idx = stage_idx
    return best_idx


# ---------------------------------------------------------------------------
#  Element role extraction
# ---------------------------------------------------------------------------

def vision_to_roles(
    vision_result: dict,
    elements: List[ElementRecord],
    primary_pattern_name: str,
    pattern_type: str = "",
) -> Tuple[
    List[List[ElementRecord]],   # stages
    List[CompanionRecord],       # companions
    List[ConnectorRecord],       # connectors
    List[ElementRecord],         # fixed
]:
    """Convert vision element_roles to typed role lists.

    Uses element_roles as the authority for each element's role, and
    the pattern's stages array for stage-number grouping. An element
    listed in a pattern's stage but marked as "companion" in element_roles
    becomes a companion anchored to that stage — not a stage element.

    Args:
        vision_result: Parsed genome vision response.
        elements: Flattened element list.
        primary_pattern_name: Name of the top-level (primary) pattern.

    Returns:
        (stages, companions, connectors, fixed)
    """
    n_elements = len(elements)
    elem_roles = vision_result.get('element_roles', {})
    patterns = vision_result.get('patterns', [])

    # Build a lookup: element index → role info from element_roles
    role_lookup: Dict[int, dict] = {}
    for idx_str, info in elem_roles.items():
        try:
            role_lookup[int(idx_str)] = info
        except ValueError:
            pass

    # Build stage map from patterns for the primary pattern.
    # Use element_roles to decide whether each element is truly a
    # "stage" element or a companion/connector within that stage group.
    primary_stages: Dict[int, List[ElementRecord]] = {}
    stage_companions: List[Tuple[int, int]] = []  # (element_idx, stage_n)

    for pat in patterns:
        if pat.get('name') != primary_pattern_name:
            continue
        for stage in pat.get('stages', []):
            stage_n = stage.get('stage_n', 0)
            for idx in stage.get('element_indices', []):
                if idx < 0 or idx >= n_elements:
                    continue
                role_info = role_lookup.get(idx, {})
                role = role_info.get('role', 'stage')

                if role == 'stage':
                    primary_stages.setdefault(stage_n, []).append(
                        elements[idx])
                elif role == 'companion':
                    stage_companions.append((idx, stage_n))
                # connectors/fixed within stage indices handled below

    # Also pick up elements marked as stage in element_roles for this
    # pattern but NOT listed in any stage's element_indices
    for idx, info in role_lookup.items():
        if idx < 0 or idx >= n_elements:
            continue
        if info.get('role') != 'stage':
            continue
        if info.get('pattern') != primary_pattern_name:
            continue
        stage_n = info.get('stage_n', 0)
        # Check not already added
        already = any(
            elements[idx] in els
            for els in primary_stages.values()
        )
        if not already:
            primary_stages.setdefault(stage_n, []).append(elements[idx])

    # Build ordered stage list
    if primary_stages:
        stage_keys = sorted(primary_stages.keys())
        stages = [primary_stages[k] for k in stage_keys]
        # Map stage_n → 0-based stage index
        stage_n_to_idx = {k: i for i, k in enumerate(stage_keys)}
    else:
        stages = []
        stage_n_to_idx = {}

    # Deduplicate: each element can only appear in one stage.
    # If an element appears in multiple stages, keep it in the first one.
    seen_in_stage: set = set()
    deduped_stages: List[List[ElementRecord]] = []
    for stage_els in stages:
        deduped = []
        for el in stage_els:
            if el.index not in seen_in_stage:
                seen_in_stage.add(el.index)
                deduped.append(el)
        if deduped:
            deduped_stages.append(deduped)
    stages = deduped_stages

    # Reorder stages by geometric position so spatial progressions
    # (position_x, position_y) produce smooth, fittable curves.
    # Vision's stage_n is reading/semantic order, which may jump
    # around spatially (e.g., radial pattern read clockwise but
    # vision numbers by content flow). Geometric order ensures
    # position progressions follow a predictable path.
    if len(stages) >= 2:
        stages, stage_n_to_idx = _geometric_reorder(
            stages, stage_n_to_idx, pattern_type)

    # Compute stage centroids and bounding boxes for companion anchoring
    # (after dedup and reorder so they match the final stage list)
    stage_centroids: Dict[int, Tuple[float, float, float, float]] = {}
    stage_bboxes: Dict[int, Tuple[int, int, int, int]] = {}
    for i, stage_els in enumerate(stages):
        if stage_els:
            cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
            cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
            avg_w = sum(el.bbox.cx for el in stage_els) / len(stage_els)
            avg_h = sum(el.bbox.cy for el in stage_els) / len(stage_els)
            stage_centroids[i] = (cx, cy, avg_w, avg_h)
            # Union bounding box of all elements in this stage
            x1 = min(el.bbox.x for el in stage_els)
            y1 = min(el.bbox.y for el in stage_els)
            x2 = max(el.bbox.x + el.bbox.cx for el in stage_els)
            y2 = max(el.bbox.y + el.bbox.cy for el in stage_els)
            stage_bboxes[i] = (x1, y1, x2, y2)

    # Build nested pattern → parent primary stage mapping.
    # Vision reports nested_inside as e.g. "Main Security Process Flow stage 2"
    # which tells us all elements in the nested pattern belong to primary stage 2.
    nested_to_parent: Dict[str, int] = {}  # pattern_name → primary stage_n
    for pat in patterns:
        nested_inside = pat.get('nested_inside', 'top-level')
        if nested_inside != 'top-level':
            # Parse "PatternName stage N" → extract N
            import re
            m = re.search(r'stage\s+(\d+)\s*$', nested_inside, re.IGNORECASE)
            if m:
                nested_to_parent[pat.get('name', '')] = int(m.group(1))

    # Track all assigned element indices
    stage_indices = set(seen_in_stage)

    companions: List[CompanionRecord] = []
    connectors: List[ConnectorRecord] = []
    fixed: List[ElementRecord] = []

    # Maximum offset magnitude before re-anchoring to nearest stage.
    # If vision's stage_n assignment puts the companion more than this
    # many stage-widths/heights away, geometric proximity is more reliable.
    _MAX_REASONABLE_OFFSET = 3.0

    def _make_companion(idx: int, stage_n: int,
                        use_nearest: bool = False) -> None:
        """Create a CompanionRecord for element idx anchored to stage_n.

        If the vision-assigned anchor produces a large offset (>3x stage
        size), automatically re-anchors to the geometrically nearest stage.

        Args:
            idx: Element index.
            stage_n: Stage number from vision (1-based or key from pattern).
            use_nearest: If True, ignore stage_n and anchor to nearest
                stage by geometric distance instead.
        """
        el = elements[idx]

        if use_nearest or not stages:
            anchor = _find_nearest_stage(el, stage_bboxes)
            if anchor is None:
                anchor = 0
        else:
            anchor = stage_n_to_idx.get(stage_n)
            if anchor is None:
                if 0 <= stage_n < len(stages):
                    anchor = stage_n
                else:
                    anchor = max(0, min(stage_n - 1, len(stages) - 1))

        anchor = max(0, min(anchor, len(stages) - 1))

        offset_x, offset_y = 0.0, 0.0
        if anchor in stage_centroids:
            cx, cy, sw, sh = stage_centroids[anchor]
            offset_x = (el.bbox.center_x - cx) / sw if sw > 0 else 0.0
            offset_y = (el.bbox.center_y - cy) / sh if sh > 0 else 0.0

        # Re-anchor only when the nearest stage is significantly closer
        # than the vision-assigned anchor. This prevents overriding correct
        # semantic mappings for elements that are geometrically far from
        # all stages (e.g., description grid next to radial arrows).
        if (not use_nearest and
                max(abs(offset_x), abs(offset_y)) > _MAX_REASONABLE_OFFSET):
            nearest = _find_nearest_stage(el, stage_bboxes)
            if nearest is not None and nearest != anchor:
                # Compute distance to both anchors
                cx_v, cy_v, _, _ = stage_centroids[anchor]
                dist_vision = ((el.bbox.center_x - cx_v) ** 2
                               + (el.bbox.center_y - cy_v) ** 2)
                cx_n, cy_n, _, _ = stage_centroids[nearest]
                dist_nearest = ((el.bbox.center_x - cx_n) ** 2
                                + (el.bbox.center_y - cy_n) ** 2)
                # Only re-anchor if nearest is <50% the distance
                if dist_nearest < dist_vision * 0.25:
                    anchor = nearest
                    cx, cy, sw, sh = stage_centroids[anchor]
                    offset_x = ((el.bbox.center_x - cx) / sw
                                if sw > 0 else 0.0)
                    offset_y = ((el.bbox.center_y - cy) / sh
                                if sh > 0 else 0.0)

        companions.append(CompanionRecord(
            element=el,
            anchor_stage=anchor,
            offset_x=offset_x,
            offset_y=offset_y,
        ))

    # Process companions found inside pattern stage indices
    for idx, stage_n in stage_companions:
        if idx not in stage_indices:
            _make_companion(idx, 0, use_nearest=True)
            stage_indices.add(idx)  # mark as assigned

    # Process all element_roles for elements not yet assigned
    for idx_str, info in elem_roles.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        if idx < 0 or idx >= n_elements or idx in stage_indices:
            continue

        el = elements[idx]
        role = info.get('role', 'fixed')

        if role == 'companion':
            # Trust vision's stage_n when available — it encodes
            # semantic relationships that geometry alone can't capture
            # (e.g., label D belongs to stage 4 even though it's
            # geometrically closer to stage 3 in a funnel).
            vision_stage_n = info.get('stage_n')
            if vision_stage_n is not None:
                _make_companion(idx, vision_stage_n)
            else:
                _make_companion(idx, 0, use_nearest=True)

        elif role == 'connector':
            from_s = max(0, info.get('stage_n', 1) - 1)
            to_s = min(len(stages) - 1, from_s + 1)
            connectors.append(ConnectorRecord(
                element=el,
                from_stage=from_s,
                to_stage=to_s,
            ))

        elif role == 'stage':
            # Stage for a secondary/nested pattern — anchor as companion
            # to the nearest primary stage rather than dumping to fixed.
            # Use vision's stage_n when available — it encodes which
            # primary stage this secondary element logically belongs to.
            vision_stage_n = info.get('stage_n')
            if vision_stage_n is not None:
                _make_companion(idx, vision_stage_n)
            else:
                _make_companion(idx, 0, use_nearest=True)

        else:
            fixed.append(el)

        stage_indices.add(idx)

    # Any element not mentioned in roles → fixed
    for el in elements:
        if el.index not in stage_indices:
            fixed.append(el)

    return stages, companions, connectors, fixed


# ---------------------------------------------------------------------------
#  Vision role/purpose stamping
# ---------------------------------------------------------------------------

def _stamp_vision_roles(
    vision_result: dict,
    elements: List[ElementRecord],
) -> None:
    """Stamp vision's role and purpose onto each element's metadata.

    Adds 'vision_role' and 'vision_purpose' keys to element metadata
    so downstream consumers can identify titles, subtitles, decorative
    elements, etc. without re-calling vision.

    Mutates elements in place.
    """
    elem_roles = vision_result.get('element_roles', {})
    n = len(elements)
    for idx_str, info in elem_roles.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        if 0 <= idx < n:
            el = elements[idx]
            el.metadata['vision_role'] = info.get('role', '')
            purpose = info.get('purpose', '')
            if purpose:
                el.metadata['vision_purpose'] = purpose
            pattern = info.get('pattern', '')
            if pattern:
                el.metadata['vision_pattern'] = pattern
            stage_n = info.get('stage_n')
            if stage_n is not None:
                el.metadata['vision_stage_n'] = stage_n


# ---------------------------------------------------------------------------
#  Full conversion: vision result → DetectionResult
# ---------------------------------------------------------------------------

def genome_vision_to_detection(
    vision_result: dict,
    elements: List[ElementRecord],
    slide_w: int,
    slide_h: int,
    n_genome_elements: int = 0,
) -> DetectionResult:
    """Convert a genome vision result into a DetectionResult.

    Identifies the primary pattern (top-level, not nested), builds stages
    and roles from vision's element mapping, and computes progression/theme.

    Args:
        vision_result: Parsed genome vision response.
        elements: Flattened element list.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        n_genome_elements: Total genome count (elements + SmartArt extras).

    Returns:
        DetectionResult compatible with the rest of the pipeline.
    """
    patterns = vision_result.get('patterns', [])

    # Identify primary pattern — the top-level pattern with the most
    # stage elements (highest structural complexity).
    top_level = []
    nested_patterns = []
    for pat in patterns:
        nested_inside = pat.get('nested_inside', 'top-level')
        if nested_inside == 'top-level':
            top_level.append(pat)
        else:
            nested_patterns.append(pat)

    if top_level:
        # Pick the top-level pattern with the most total element indices
        def _pattern_element_count(p):
            return sum(
                len(s.get('element_indices', []))
                for s in p.get('stages', [])
            )
        top_level.sort(key=_pattern_element_count, reverse=True)
        primary = top_level[0]
        # Remaining top-level patterns are secondary (not nested, but
        # not the primary either — their elements become companions)
        nested_patterns = top_level[1:] + nested_patterns
    else:
        primary = None

    if primary is None and patterns:
        primary = patterns[0]

    if primary is None:
        result = DetectionResult.empty(elements)
        result.nested_patterns = []
        return result

    primary_name = primary.get('name', '')

    # Stamp vision role/purpose onto element metadata so downstream
    # consumers (learn, generate, SVG renderer) can access it.
    _stamp_vision_roles(vision_result, elements)

    # Build roles
    stages, companions, connectors, fixed = vision_to_roles(
        vision_result, elements, primary_name,
        pattern_type=primary.get('type', 'freeform'))

    if len(stages) < 2:
        result = DetectionResult.empty(elements)
        result.nested_patterns = nested_patterns
        return result

    # Build candidates for alternatives
    candidates = vision_to_candidates(
        vision_result, elements, n_genome_elements)
    alternatives = candidates[1:] if len(candidates) > 1 else []

    confidence = vision_result.get('confidence', 50) / 100.0

    result = DetectionResult(
        stages=stages,
        companions=companions,
        connectors=connectors,
        fixed=fixed,
        pattern_type=primary.get('type', 'freeform'),
        pattern_params={
            'vision_pattern_name': primary_name,
            'vision_stage_count': primary.get('stage_count', len(stages)),
        },
        confidence=confidence,
        alternatives=[c for c in alternatives
                      if isinstance(c, CandidateGrouping)],
        all_elements=list(elements),
    )

    # Store nested patterns
    result.nested_patterns = nested_patterns

    # Compute progression and theme
    from .progression import compute_stage_progression
    from .theme import compute_slide_theme

    result.progression = compute_stage_progression(result, elements)
    result.theme = compute_slide_theme(result, elements, slide_w, slide_h)

    return result
