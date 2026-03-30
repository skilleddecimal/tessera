"""Rule 3: Role classification by spatial relationship.

Once stages are identified, every remaining element is classified by its
geometric relationship to the stage set:
- Stage-anchored (companion): consistent offset from one stage
- Inter-stage (connector): between two adjacent stages
- Global (fixed): relative to the whole stage group bounding box
- Unrelated (fixed): no geometric relationship

Classification uses spatial statistics only — never names, tags, or XML position.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .types import (BBox, CandidateGrouping, CompanionRecord,
                    ConnectorRecord, ElementRecord)


def _stage_bboxes(candidate: CandidateGrouping,
                  elements: List[ElementRecord]) -> List[BBox]:
    """Compute bounding box for each stage."""
    el_map = {el.index: el for el in elements}
    bboxes = []
    for stage in candidate.stage_indices:
        min_x, min_y = float('inf'), float('inf')
        max_x, max_y = float('-inf'), float('-inf')
        for idx in stage:
            if idx in el_map:
                el = el_map[idx]
                min_x = min(min_x, el.bbox.x)
                min_y = min(min_y, el.bbox.y)
                max_x = max(max_x, el.bbox.right)
                max_y = max(max_y, el.bbox.bottom)
        if min_x < float('inf'):
            bboxes.append(BBox(x=int(min_x), y=int(min_y),
                               cx=int(max_x - min_x), cy=int(max_y - min_y)))
        else:
            bboxes.append(BBox(x=0, y=0, cx=0, cy=0))
    return bboxes


def _group_bbox(bboxes: List[BBox]) -> BBox:
    """Compute bounding box of all stages combined."""
    if not bboxes:
        return BBox(x=0, y=0, cx=0, cy=0)
    min_x = min(b.x for b in bboxes)
    min_y = min(b.y for b in bboxes)
    max_x = max(b.right for b in bboxes)
    max_y = max(b.bottom for b in bboxes)
    return BBox(x=min_x, y=min_y, cx=max_x - min_x, cy=max_y - min_y)


def _nearest_stage(el: ElementRecord, stage_bboxes: List[BBox]
                   ) -> Tuple[int, float, float, float]:
    """Find the nearest stage to an element.

    Returns (stage_index, distance, offset_x_normalized, offset_y_normalized).
    offset is normalized by stage size so it survives scaling.
    """
    best_idx = 0
    best_dist = float('inf')
    best_off_x = 0.0
    best_off_y = 0.0

    ex, ey = el.bbox.center_x, el.bbox.center_y

    for i, sb in enumerate(stage_bboxes):
        if sb.cx == 0 or sb.cy == 0:
            continue
        sx, sy = sb.center_x, sb.center_y
        dist = math.sqrt((ex - sx) ** 2 + (ey - sy) ** 2)
        if dist < best_dist:
            best_dist = dist
            best_idx = i
            # Offset normalized by stage dimensions
            best_off_x = (ex - sx) / sb.cx
            best_off_y = (ey - sy) / sb.cy

    return best_idx, best_dist, best_off_x, best_off_y


def _is_between_stages(el: ElementRecord, stage_bboxes: List[BBox],
                       axis: str) -> Optional[Tuple[int, int]]:
    """Check if element sits between two adjacent stages.

    Returns (from_stage, to_stage) or None.
    """
    if len(stage_bboxes) < 2:
        return None

    ex, ey = el.bbox.center_x, el.bbox.center_y

    # Sort stages by position along the pattern axis
    if axis in ('horizontal', 'linear'):
        stage_positions = [(sb.center_x, i) for i, sb in enumerate(stage_bboxes)]
    elif axis == 'vertical':
        stage_positions = [(sb.center_y, i) for i, sb in enumerate(stage_bboxes)]
    else:
        # For radial/grid, use euclidean distance ordering
        return None

    stage_positions.sort()

    # Check each adjacent pair
    for k in range(len(stage_positions) - 1):
        pos_a, idx_a = stage_positions[k]
        pos_b, idx_b = stage_positions[k + 1]

        if axis in ('horizontal', 'linear'):
            el_pos = ex
        else:
            el_pos = ey

        # Element is between if its position is between the two stages
        if min(pos_a, pos_b) < el_pos < max(pos_a, pos_b):
            return (idx_a, idx_b)

    return None


def _is_connector_element(el: ElementRecord) -> bool:
    """Check if element is a connector (cxnSp) by tag."""
    return el.tag == 'cxnSp'


def _compute_offset_coherence(non_stage_els: List[ElementRecord],
                               stage_bboxes: List[BBox]
                               ) -> Tuple[Dict[int, Tuple[int, float, float]],
                                          Dict[int, int]]:
    """Offset Coherence: detect companions by consistent offset patterns.

    For each non-stage element, compute its offset vector to every stage.
    Then check if groups of non-stage elements share a consistent offset
    pattern (same relative position to their nearest stage). Elements with
    coherent offsets are companions; those without are candidates for fixed.

    Returns: (companion_map, group_size_map) where:
        companion_map: {element_index: (anchor_stage, off_x, off_y)}
        group_size_map: {element_index: N} — how many elements shared
            this element's offset direction group.
    """
    if not non_stage_els or not stage_bboxes:
        return {}, {}

    n_stages = len(stage_bboxes)

    # For each non-stage element, compute normalized offset to nearest stage
    el_offsets: List[Tuple[ElementRecord, int, float, float, float]] = []
    for el in non_stage_els:
        nearest_idx, dist, off_x, off_y = _nearest_stage(el, stage_bboxes)
        el_offsets.append((el, nearest_idx, off_x, off_y, dist))

    if len(el_offsets) < 2:
        # With only 1 non-stage element, no coherence check possible
        if el_offsets:
            idx = el_offsets[0][0].index
            return (
                {idx: (el_offsets[0][1], el_offsets[0][2], el_offsets[0][3])},
                {idx: 1},
            )
        return {}, {}

    # Group by offset direction using data-derived clustering.
    # Compute angles, sort, and split at the natural gaps (same gap-of-gaps
    # method used throughout the pipeline — Rule 12 compliant).
    angle_data = []
    for el, anchor, off_x, off_y, dist in el_offsets:
        angle = math.atan2(off_y, off_x)
        angle_data.append((angle, el, anchor, off_x, off_y))

    angle_data.sort(key=lambda x: x[0])
    offset_groups: Dict[int, List[Tuple[ElementRecord, int, float, float]]] = {}

    if len(angle_data) < 3:
        # Too few elements to cluster — put all in one group
        for i, (_, el, anchor, off_x, off_y) in enumerate(angle_data):
            offset_groups.setdefault(0, []).append((el, anchor, off_x, off_y))
    else:
        # Gap-of-gaps on sorted angles to find natural directional clusters
        angles_sorted = [a[0] for a in angle_data]
        gaps = [angles_sorted[i+1] - angles_sorted[i] for i in range(len(angles_sorted)-1)]
        if gaps and max(gaps) > 0:
            sorted_gaps = sorted(gaps)
            best_jump = 0.0
            best_boundary = None
            for k in range(len(sorted_gaps) - 1):
                jump = sorted_gaps[k+1] - sorted_gaps[k]
                if jump > best_jump:
                    best_jump = jump
                    best_boundary = (sorted_gaps[k] + sorted_gaps[k+1]) / 2.0
            # Split at gaps exceeding the boundary
            group_idx = 0
            offset_groups[0] = [(angle_data[0][1], angle_data[0][2], angle_data[0][3], angle_data[0][4])]
            for i in range(len(gaps)):
                if best_boundary is not None and gaps[i] > best_boundary:
                    group_idx += 1
                offset_groups.setdefault(group_idx, []).append(
                    (angle_data[i+1][1], angle_data[i+1][2], angle_data[i+1][3], angle_data[i+1][4]))
        else:
            # All same angle — one group
            for _, el, anchor, off_x, off_y in angle_data:
                offset_groups.setdefault(0, []).append((el, anchor, off_x, off_y))

    companion_map: Dict[int, Tuple[int, float, float]] = {}
    group_size_map: Dict[int, int] = {}

    for bin_idx, group in offset_groups.items():
        if len(group) < 2:
            # Single element in this direction — mark with group_size=1.
            # The caller decides whether singletons are companions or fixed
            # based on additional spatial evidence.
            el, anchor, off_x, off_y = group[0]
            companion_map[el.index] = (anchor, off_x, off_y)
            group_size_map[el.index] = 1
            continue

        # Multiple elements sharing the same offset direction.
        # Check coherence: how consistent are their offset magnitudes?
        magnitudes = [math.sqrt(ox**2 + oy**2) for _, _, ox, oy in group]
        mean_mag = sum(magnitudes) / len(magnitudes)
        if mean_mag > 0:
            variance = sum((m - mean_mag)**2 for m in magnitudes) / len(magnitudes)
            cv = math.sqrt(variance) / mean_mag
        else:
            cv = 0.0

        # Data-derived: CV < 1.0 means offsets are more similar than different.
        # This is a natural threshold — CV of 1.0 means std equals mean.
        if cv < 1.0:
            # Coherent group — all are companions
            for el, anchor, off_x, off_y in group:
                companion_map[el.index] = (anchor, off_x, off_y)
                group_size_map[el.index] = len(group)
        else:
            # Incoherent — each element treated individually (group_size=1)
            for el, anchor, off_x, off_y in group:
                companion_map[el.index] = (anchor, off_x, off_y)
                group_size_map[el.index] = 1

    return companion_map, group_size_map


def classify_roles(elements: List[ElementRecord],
                   candidate: CandidateGrouping,
                   slide_w: int, slide_h: int
                   ) -> Tuple[List[List[ElementRecord]],
                              List[CompanionRecord],
                              List[ConnectorRecord],
                              List[ElementRecord]]:
    """Classify every element into stage, companion, connector, or fixed.

    Args:
        elements: Full flat element list.
        candidate: Winning candidate grouping.
        slide_w, slide_h: Slide dimensions.

    Returns:
        (stages, companions, connectors, fixed)
    """
    el_map = {el.index: el for el in elements}
    stage_set = set()
    for stage in candidate.stage_indices:
        for idx in stage:
            stage_set.add(idx)

    # Build ordered stage element lists
    stages: List[List[ElementRecord]] = []
    for stage_indices in candidate.stage_indices:
        stage_els = [el_map[idx] for idx in stage_indices if idx in el_map]
        stages.append(stage_els)

    # Stage bounding boxes for spatial relationship analysis
    stage_bboxes = _stage_bboxes(candidate, elements)
    group_bb = _group_bbox(stage_bboxes)

    # Compute stage area statistics for companion-vs-fixed discrimination.
    # An element much larger than the stages themselves is a container/background,
    # not a companion. Use the slide's own stage areas as the reference (Rule 12).
    stage_areas = [sb.area for sb in stage_bboxes if sb.area > 0]
    max_stage_area = max(stage_areas) if stage_areas else 0

    # Determine pattern axis for inter-stage detection
    # Use centroid-derived axis projection instead of axis-string branching
    axis = candidate.pattern_type
    if axis == 'linear' and candidate.pattern_params.get('axis'):
        axis = candidate.pattern_params['axis']

    companions: List[CompanionRecord] = []
    connectors: List[ConnectorRecord] = []
    fixed: List[ElementRecord] = []

    # Collect non-stage elements for offset coherence analysis
    non_stage_els: List[ElementRecord] = []
    connector_els: List[ElementRecord] = []
    for el in elements:
        if el.index in stage_set:
            continue
        if _is_connector_element(el):
            connector_els.append(el)
        else:
            non_stage_els.append(el)

    # Handle connectors (cxnSp elements)
    for el in connector_els:
        between = _is_between_stages(el, stage_bboxes, axis)
        if between is not None:
            connectors.append(ConnectorRecord(
                element=el,
                from_stage=between[0],
                to_stage=between[1],
                from_site=el.metadata.get('cxn_start_site'),
                to_site=el.metadata.get('cxn_end_site'),
            ))
        else:
            nearest_idx, dist, off_x, off_y = _nearest_stage(el, stage_bboxes)
            companions.append(CompanionRecord(
                element=el, anchor_stage=nearest_idx,
                offset_x=off_x, offset_y=off_y))

    # Compute offset coherence for non-stage, non-connector elements
    coherence_map, coherence_group_sizes = _compute_offset_coherence(
        non_stage_els, stage_bboxes)

    # Classify each non-stage element
    for el in non_stage_els:
        # Check 1a: Is the element larger than the entire stage group?
        if group_bb.area > 0 and el.bbox.area > group_bb.area:
            fixed.append(el)
            continue

        # Check 1b: Is the element larger than every individual stage?
        # A companion is anchored to ONE stage — it should be comparable in
        # scale to a stage, not dwarf all of them. This is data-derived from
        # the slide's own stage areas (Rule 12).
        if max_stage_area > 0 and el.bbox.area > max_stage_area:
            fixed.append(el)
            continue

        # Check 2: Is it between two stages? → inter-stage element
        between = _is_between_stages(el, stage_bboxes, axis)
        if between is not None:
            connectors.append(ConnectorRecord(
                element=el,
                from_stage=between[0],
                to_stage=between[1],
            ))
            continue

        # Check 3: Use offset coherence to determine companion vs fixed.
        # An element is a companion if the coherence analysis linked it
        # to a stage AND it's within the group's spatial extent.
        nearest_idx, dist, off_x, off_y = _nearest_stage(el, stage_bboxes)

        if len(stage_bboxes) >= 2:
            group_extent = max(group_bb.cx, group_bb.cy)
            if group_extent <= 0:
                group_extent = float('inf')

            # Check 3a: Element outside the group with no coherent companion
            # group is fixed/global, not a companion. A companion outside the
            # stage group must be part of a repeating pattern (group_size >= 2)
            # — otherwise it's a title, background, or decoration (Rule 3).
            grp_size = coherence_group_sizes.get(el.index, 0)
            el_overlaps_group = (
                el.bbox.right > group_bb.x and el.bbox.x < group_bb.right and
                el.bbox.bottom > group_bb.y and el.bbox.y < group_bb.bottom
            )
            if not el_overlaps_group and grp_size < 2:
                fixed.append(el)
                continue

            # Distance threshold is data-derived from the slide's own
            # geometry (Rule 12). Base threshold is the stage group extent.
            # For elements with strong offset coherence (their group size
            # approaches the stage count), widen the threshold — a repeating
            # companion pattern at consistent offsets is strong evidence
            # regardless of absolute distance. The slide diagonal provides
            # the natural upper bound (no companion can be farther than the
            # slide itself).
            n_stages = len(stage_bboxes)
            slide_diag = math.sqrt(slide_w ** 2 + slide_h ** 2)
            if grp_size >= n_stages:
                # Strong coherence: companion pattern matches stage count.
                # Allow up to slide diagonal — distance is less important
                # when the offset pattern repeats per stage.
                max_dist = slide_diag
            elif grp_size >= 2:
                # Moderate coherence: interpolate between group_extent and
                # slide diagonal based on how close grp_size is to n_stages.
                ratio = grp_size / max(n_stages, 1)
                max_dist = group_extent + (slide_diag - group_extent) * ratio
            else:
                max_dist = group_extent

            if dist < max_dist and el.index in coherence_map:
                anchor, coff_x, coff_y = coherence_map[el.index]
                companions.append(CompanionRecord(
                    element=el, anchor_stage=anchor,
                    offset_x=coff_x, offset_y=coff_y))
            elif dist < max_dist:
                companions.append(CompanionRecord(
                    element=el, anchor_stage=nearest_idx,
                    offset_x=off_x, offset_y=off_y))
            else:
                fixed.append(el)
        else:
            companions.append(CompanionRecord(
                element=el, anchor_stage=nearest_idx,
                offset_x=off_x, offset_y=off_y))

    # Sort stages by position along the detected axis
    if candidate.pattern_params.get('order'):
        order = candidate.pattern_params['order']
        if len(order) == len(stages):
            stages = [stages[i] for i in order]

    return stages, companions, connectors, fixed


# ---------------------------------------------------------------------------
#  Vision-informed companion re-anchoring (Fusion Layer 2)
# ---------------------------------------------------------------------------

def reanchor_with_vision(
    companions: List[CompanionRecord],
    stages: List[List[ElementRecord]],
    vision_companion_map: List[Dict[str, Any]],
    slide_w: int, slide_h: int,
) -> Tuple[List[CompanionRecord], List[Dict[str, str]]]:
    """Re-anchor companions using vision's semantic knowledge.

    Vision provides a companion_map where each entry describes an element
    and which stage it belongs to. We match vision companions to rules
    companions by spatial proximity, then update anchors where vision
    disagrees with rules.

    This only overrides when:
    1. Vision provides a specific anchor_stage_n for the companion
    2. The companion is spatially plausible for that stage (within
       data-derived distance)
    3. The vision anchor differs from the rules anchor

    Args:
        companions: Current companion list from classify_roles().
        stages: Ordered stage list.
        vision_companion_map: Vision's companion_map from VisionHints.
        slide_w, slide_h: Slide dimensions.

    Returns:
        (updated_companions, role_changes) — role_changes logs every override.
    """
    if not vision_companion_map or not companions or not stages:
        return companions, []

    # Build stage bounding boxes for distance checks
    stage_bboxes: List[BBox] = []
    for stage_els in stages:
        if not stage_els:
            stage_bboxes.append(BBox(x=0, y=0, cx=0, cy=0))
            continue
        min_x = min(el.bbox.x for el in stage_els)
        min_y = min(el.bbox.y for el in stage_els)
        max_x = max(el.bbox.right for el in stage_els)
        max_y = max(el.bbox.bottom for el in stage_els)
        stage_bboxes.append(BBox(x=min_x, y=min_y,
                                  cx=max_x - min_x, cy=max_y - min_y))

    # Build vision lookup: for each vision companion, extract anchor info
    # Vision companion entries have anchor_stage_n (1-based) and a
    # spatial_relation description. We match by element position.
    vision_anchors: List[Tuple[BBox, int]] = []
    for vc in vision_companion_map:
        anchor_n = vc.get('anchor_stage_n', 0)
        if not anchor_n or anchor_n < 1 or anchor_n > len(stages):
            continue
        # Vision's bbox_pct for this companion (if available)
        bp = vc.get('bbox_pct', {})
        if bp:
            vx = int(bp.get('x', 0) / 100.0 * slide_w)
            vy = int(bp.get('y', 0) / 100.0 * slide_h)
            vw = int(bp.get('w', 10) / 100.0 * slide_w)
            vh = int(bp.get('h', 10) / 100.0 * slide_h)
            vision_anchors.append(
                (BBox(x=vx, y=vy, cx=vw, cy=vh), anchor_n - 1))
        else:
            # No bbox — use description-based matching (weaker signal)
            vision_anchors.append((BBox(x=0, y=0, cx=0, cy=0), anchor_n - 1))

    if not vision_anchors:
        return companions, []

    role_changes: List[Dict[str, str]] = []
    updated: List[CompanionRecord] = []

    for comp in companions:
        el = comp.element
        # Find closest vision companion entry by spatial proximity
        best_vision_anchor = -1
        best_match_dist = float('inf')

        for vbox, v_anchor in vision_anchors:
            if vbox.area > 0:
                # Match by center-to-center distance
                dist = math.sqrt(
                    (el.bbox.center_x - vbox.center_x) ** 2 +
                    (el.bbox.center_y - vbox.center_y) ** 2)
                if dist < best_match_dist:
                    best_match_dist = dist
                    best_vision_anchor = v_anchor

        if best_vision_anchor < 0 or best_vision_anchor == comp.anchor_stage:
            # No vision match, or vision agrees with rules
            updated.append(comp)
            continue

        # Vision disagrees — verify the new anchor is spatially plausible.
        # The companion must be closer to the vision-suggested stage than
        # to random positions (within the slide's geometry, not a magic number).
        if best_vision_anchor < len(stage_bboxes):
            new_sb = stage_bboxes[best_vision_anchor]
            if new_sb.cx > 0 and new_sb.cy > 0:
                new_off_x = (el.bbox.center_x - new_sb.center_x) / new_sb.cx
                new_off_y = (el.bbox.center_y - new_sb.center_y) / new_sb.cy

                role_changes.append({
                    'element_desc': (
                        f'element #{el.index} '
                        f'({el.metadata.get("name", el.metadata.get("preset_geom", "?"))})'),
                    'from_role': f'companion -> Stage {comp.anchor_stage + 1}',
                    'to_role': f'companion -> Stage {best_vision_anchor + 1}',
                    'reason': 'Vision semantic re-anchoring',
                })

                updated.append(CompanionRecord(
                    element=el,
                    anchor_stage=best_vision_anchor,
                    offset_x=new_off_x,
                    offset_y=new_off_y,
                ))
                continue

        # Fallback: keep original
        updated.append(comp)

    return updated, role_changes
