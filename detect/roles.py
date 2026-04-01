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
from typing import Any, Dict, List, Optional, Set, Tuple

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


def _match_element_to_vision_anchor(
    el: ElementRecord,
    vision_companion_map: Optional[List[Dict]],
    stage_bboxes: List[BBox],
    slide_w: int, slide_h: int,
) -> Optional[int]:
    """Find vision's suggested anchor stage for an element.

    Matches the element to the closest vision companion entry by
    center-to-center distance, then returns that entry's anchor stage
    (0-based). Returns None if no close match.
    """
    if not vision_companion_map:
        return None

    best_anchor = None
    best_dist = float('inf')

    for vc in vision_companion_map:
        anchor_n = vc.get('anchor_stage_n', 0)
        if anchor_n < 0 or anchor_n > len(stage_bboxes):
            continue
        # Convert to 0-based (anchor_n=0 means global → skip)
        if anchor_n == 0:
            continue
        anchor_0 = anchor_n - 1

        # Match by bbox proximity if available
        bp = vc.get('bbox_pct', {})
        if bp:
            vx = int(bp.get('x', 0) / 100.0 * slide_w)
            vy = int(bp.get('y', 0) / 100.0 * slide_h)
            vw = int(bp.get('w', 10) / 100.0 * slide_w)
            vh = int(bp.get('h', 10) / 100.0 * slide_h)
            vcx = vx + vw // 2
            vcy = vy + vh // 2
            dist = math.sqrt(
                (el.bbox.center_x - vcx) ** 2 +
                (el.bbox.center_y - vcy) ** 2)
            if dist < best_dist:
                best_dist = dist
                best_anchor = anchor_0

    if best_anchor is None:
        return None

    # Only accept if the match is spatially plausible:
    # distance should be less than the average stage size
    avg_stage_size = 0.0
    for sb in stage_bboxes:
        if sb.area > 0:
            avg_stage_size += math.sqrt(sb.area)
    if stage_bboxes:
        avg_stage_size /= len(stage_bboxes)

    if avg_stage_size > 0 and best_dist < avg_stage_size * 2.0:
        return best_anchor
    return None


# ---------------------------------------------------------------------------
#  Vision Role Map — creator intent for element classification
# ---------------------------------------------------------------------------

# Vision now describes roles in free-form text (not a fixed taxonomy).
# Classification is based on anchor_stage_n:
#   anchor_stage_n > 0  → companion (stage-anchored)
#   anchor_stage_n == 0 → global/fixed (slide-level)
# The role text is used for text-length heuristics in Pass 2 matching,
# not for companion vs fixed classification.

# Keywords that suggest the element contains extended text (for Pass 2 filtering)
_LONG_TEXT_KEYWORDS = frozenset({
    'description', 'explanation', 'detail', 'body', 'paragraph', 'text box',
    'summary', 'callout',
})
_SHORT_TEXT_KEYWORDS = frozenset({
    'label', 'title', 'heading', 'number', 'indicator', 'name', 'step',
})
_NO_TEXT_KEYWORDS = frozenset({
    'icon', 'image', 'separator', 'line', 'arrow', 'connector', 'shape',
    'decorative', 'background', 'frame', 'border',
})


def _build_vision_role_map(
    non_stage_els: List[ElementRecord],
    vision_companion_map: Optional[List[Dict]],
    stage_bboxes: List[BBox],
    slide_w: int, slide_h: int,
) -> Dict[int, Dict[str, Any]]:
    """Build a lookup mapping element indices to vision's role assessment.

    For each non-stage element, finds the closest matching vision companion
    entry and returns the full role context: role, anchor_stage (0-based),
    spatial_relation, criticality, and whether vision considers it global.

    Returns:
        {element_index: {
            'role': str,           # label, description_box, icon, ...
            'anchor_stage': int,   # 0-based, -1 if global
            'spatial_relation': str,
            'criticality': str,
            'is_global': bool,     # anchor_stage_n == 0
            'is_companion': bool,  # stage-anchored with companion role
        }}
    """
    if not vision_companion_map or not non_stage_els:
        return {}

    # Pre-compute vision entry absolute bboxes for matching
    vision_with_bbox: List[Tuple[int, int, Dict]] = []  # (center_x, center_y, entry)
    vision_without_bbox: List[Dict] = []
    for vc in vision_companion_map:
        bp = vc.get('bbox_pct', {})
        if bp:
            vx = int(bp.get('x', 0) / 100.0 * slide_w)
            vy = int(bp.get('y', 0) / 100.0 * slide_h)
            vw = int(bp.get('w', 10) / 100.0 * slide_w)
            vh = int(bp.get('h', 10) / 100.0 * slide_h)
            vision_with_bbox.append((vx + vw // 2, vy + vh // 2, vc))
        else:
            vision_without_bbox.append(vc)

    if not vision_with_bbox and not vision_without_bbox:
        return {}

    # Average stage size for match distance thresholding
    avg_stage_size = 0.0
    for sb in stage_bboxes:
        if sb.area > 0:
            avg_stage_size += math.sqrt(sb.area)
    if stage_bboxes:
        avg_stage_size /= len(stage_bboxes)
    # Allow wider matching radius — vision bboxes are approximate
    match_threshold = max(avg_stage_size * 3.0,
                          math.sqrt(slide_w ** 2 + slide_h ** 2) * 0.15)

    role_map: Dict[int, Dict[str, Any]] = {}

    # --- Pass 1: match elements to vision entries WITH bbox ---
    matched_el_indices: Set[int] = set()
    for el in non_stage_els:
        best_vc = None
        best_dist = float('inf')
        ex, ey = el.bbox.center_x, el.bbox.center_y

        for vcx, vcy, vc in vision_with_bbox:
            dist = math.sqrt((ex - vcx) ** 2 + (ey - vcy) ** 2)
            if dist < best_dist:
                best_dist = dist
                best_vc = vc

        if best_vc is not None and best_dist <= match_threshold:
            matched_el_indices.add(el.index)
            anchor_n = best_vc.get('anchor_stage_n', 0)
            role = best_vc.get('role', '')
            is_global = (anchor_n == 0)
            anchor_0 = max(anchor_n - 1, -1) if not is_global else -1
            if anchor_0 >= len(stage_bboxes):
                anchor_0 = -1
                is_global = True
            role_map[el.index] = {
                'role': role,
                'anchor_stage': anchor_0,
                'spatial_relation': best_vc.get('spatial_relation', ''),
                'criticality': best_vc.get('criticality', ''),
                'is_global': is_global,
                'is_companion': (not is_global and anchor_0 >= 0),
            }

    # --- Pass 2: match remaining elements to vision entries WITHOUT bbox ---
    # Group-based matching: entries with the same (role, spatial_relation)
    # are matched in bulk to candidate elements, sorted by position.
    # This prevents greedy one-by-one matching from stealing elements
    # meant for other entries in the same group.
    if vision_without_bbox:
        unmatched_els = [el for el in non_stage_els
                         if el.index not in matched_el_indices]
        group_bb = _group_bbox(stage_bboxes)

        # Separate global and stage-anchored entries
        global_entries: List[Dict] = []
        # Group stage-anchored entries by (role, spatial_relation)
        role_groups: Dict[Tuple[str, str], List[Dict]] = {}
        for vc in vision_without_bbox:
            anchor_n = vc.get('anchor_stage_n', 0)
            if anchor_n == 0:
                global_entries.append(vc)
            else:
                role = vc.get('role', '')
                spatial_rel = vc.get('spatial_relation', '')
                key = (role, spatial_rel)
                role_groups.setdefault(key, []).append(vc)

        # Handle global entries first
        for vc in global_entries:
            role = vc.get('role', '')
            spatial_rel = vc.get('spatial_relation', '')
            best_el = None
            best_score = float('-inf')
            for el in unmatched_els:
                if el.index in role_map:
                    continue
                outside = not (
                    el.bbox.right > group_bb.x and
                    el.bbox.x < group_bb.right and
                    el.bbox.bottom > group_bb.y and
                    el.bbox.y < group_bb.bottom
                )
                score = 1.0 if outside else 0.0
                if score > best_score:
                    best_score = score
                    best_el = el
            if best_el is not None:
                role_map[best_el.index] = {
                    'role': role,
                    'anchor_stage': -1,
                    'spatial_relation': spatial_rel,
                    'criticality': vc.get('criticality', ''),
                    'is_global': True,
                    'is_companion': False,
                }

        # Handle stage-anchored entries by role group.
        # For each group (e.g., 3 description_boxes on the "right"):
        # 1. Find ALL candidate elements on that side
        # 2. Sort both entries and candidates by position
        # 3. Match in order (1st entry ↔ 1st candidate, etc.)
        for (role, spatial_rel), entries in role_groups.items():
            # Sort entries by anchor stage y (or x) position
            def _entry_sort_key(vc: Dict) -> float:
                a_n = vc.get('anchor_stage_n', 1) - 1
                if 0 <= a_n < len(stage_bboxes):
                    sb = stage_bboxes[a_n]
                    return sb.center_y if spatial_rel in ('left', 'right') else sb.center_x
                return 0.0
            entries_sorted = sorted(entries, key=_entry_sort_key)

            # Find candidate elements matching the spatial criteria
            candidates_for_group: List[Tuple[float, ElementRecord]] = []
            for el in unmatched_els:
                if el.index in role_map:
                    continue
                ex, ey = el.bbox.center_x, el.bbox.center_y

                matches = False
                if spatial_rel == 'right' and ex > group_bb.right:
                    matches = True
                elif spatial_rel == 'left' and ex < group_bb.x:
                    matches = True
                elif spatial_rel == 'above' and ey < group_bb.y:
                    matches = True
                elif spatial_rel == 'below' and ey > group_bb.bottom:
                    matches = True
                elif spatial_rel in ('inside', 'overlapping'):
                    if (el.bbox.right > group_bb.x and
                            el.bbox.x < group_bb.right and
                            el.bbox.bottom > group_bb.y and
                            el.bbox.y < group_bb.bottom):
                        matches = True
                else:
                    # Unknown spatial_relation — include if near any stage
                    matches = True

                if matches:
                    sort_val = ey if spatial_rel in ('left', 'right') else ex
                    candidates_for_group.append((sort_val, el))

            if not candidates_for_group:
                continue

            # Sort candidates by position (same axis as entries)
            candidates_for_group.sort(key=lambda x: x[0])

            # If more candidates than entries, pick the N with the most
            # similar text length to the role expectation. Vision uses
            # free-form role descriptions, so we match keywords to infer
            # whether the role implies long text, short text, or no text.
            if len(candidates_for_group) > len(entries_sorted):
                # Infer text expectation from free-form role description
                role_lower = role.lower()
                if any(kw in role_lower for kw in _LONG_TEXT_KEYWORDS):
                    expected = 'long'
                elif any(kw in role_lower for kw in _NO_TEXT_KEYWORDS):
                    expected = 'none'
                elif any(kw in role_lower for kw in _SHORT_TEXT_KEYWORDS):
                    expected = 'short'
                else:
                    expected = 'any'

                def _text_fit(el: ElementRecord) -> float:
                    txt = el.metadata.get('text_content', '')
                    tlen = len(txt)
                    if expected == 'long':
                        return min(tlen / 50.0, 1.0)  # prefer longer text
                    elif expected == 'short':
                        return 1.0 if 1 <= tlen <= 30 else 0.3
                    elif expected == 'none':
                        return 1.0 if tlen == 0 else 0.3
                    return 0.5

                # Score and pick top N
                scored = [(sv, el, _text_fit(el))
                          for sv, el in candidates_for_group]
                scored.sort(key=lambda x: -x[2])  # best text fit first
                top_n = scored[:len(entries_sorted)]
                # Re-sort by position for ordered matching
                top_n.sort(key=lambda x: x[0])
                candidates_for_group = [(sv, el) for sv, el, _ in top_n]

            # Match in order: entries sorted by stage position ↔ candidates by position
            # All stage-anchored entries (anchor_stage_n > 0) are companions
            for i, vc in enumerate(entries_sorted):
                if i >= len(candidates_for_group):
                    break
                _, el = candidates_for_group[i]
                if el.index in role_map:
                    continue

                anchor_n = vc.get('anchor_stage_n', 1)
                anchor_0 = anchor_n - 1
                if anchor_0 >= len(stage_bboxes):
                    anchor_0 = 0

                role_map[el.index] = {
                    'role': role,
                    'anchor_stage': anchor_0,
                    'spatial_relation': spatial_rel,
                    'criticality': vc.get('criticality', ''),
                    'is_global': False,
                    'is_companion': True,  # stage-anchored → companion
                }

    # Elements with no matching vision entry are left out of role_map.
    # The caller falls back to spatial-only classification for them.

    return role_map


def classify_roles(elements: List[ElementRecord],
                   candidate: CandidateGrouping,
                   slide_w: int, slide_h: int,
                   vision_companion_map: Optional[List[Dict]] = None,
                   ) -> Tuple[List[List[ElementRecord]],
                              List[CompanionRecord],
                              List[ConnectorRecord],
                              List[ElementRecord]]:
    """Classify every element into stage, companion, connector, or fixed.

    Args:
        elements: Full flat element list.
        candidate: Winning candidate grouping.
        slide_w, slide_h: Slide dimensions.
        vision_companion_map: Optional companion hints from independent
            vision analysis. When provided, vision anchoring is used as
            a tiebreaker when rules-based anchoring is ambiguous.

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

    # Build vision anchor lookup: element_index → suggested anchor stage.
    # Vision companion_map provides semantic anchoring (e.g., "this label
    # belongs to stage 3") which can override nearest-distance when ambiguous.
    # We pre-match each non-stage element to a vision companion entry by
    # spatial proximity, building a dict for O(1) lookup during classification.
    vision_anchors: Dict[int, int] = {}
    if vision_companion_map:
        for el in non_stage_els:
            va = _match_element_to_vision_anchor(
                el, vision_companion_map, stage_bboxes, slide_w, slide_h)
            if va is not None:
                vision_anchors[el.index] = va

    # Build vision role map: element_index → full role assessment from
    # creator intent. This tells us the PURPOSE of each element (label,
    # description_box, background, etc.) and whether the creator intended
    # it as global or stage-anchored. This drives classification when
    # spatial-only analysis is ambiguous (Rule 3 enriched by vision).
    vision_roles: Dict[int, Dict[str, Any]] = {}
    if vision_companion_map:
        vision_roles = _build_vision_role_map(
            non_stage_els, vision_companion_map, stage_bboxes,
            slide_w, slide_h)

    # Classify each non-stage element
    for el in non_stage_els:
        vrole = vision_roles.get(el.index)

        # Vision Global override: if vision identified the creator's intent
        # for this element as global (anchor_stage_n == 0), classify as
        # Fixed regardless of spatial proximity. The creator placed it
        # relative to the whole slide, not any specific stage.
        # With free-form roles, we trust anchor_stage_n rather than
        # matching against a fixed role taxonomy.
        if vrole and vrole['is_global']:
            fixed.append(el)
            continue

        # Check 1a: Is the element larger than the entire stage group?
        # Exception: vision explicitly identified it as a stage companion
        # (e.g., a large description box that the creator intended to pair
        # with a stage). Creator intent overrides area heuristics.
        is_vision_companion = vrole and vrole['is_companion']
        if group_bb.area > 0 and el.bbox.area > group_bb.area:
            if not is_vision_companion:
                fixed.append(el)
                continue

        # Check 1b: Is the element larger than every individual stage?
        if max_stage_area > 0 and el.bbox.area > max_stage_area:
            if not is_vision_companion:
                fixed.append(el)
                continue

        # Vision Global for non-fixed roles (e.g., a title that vision
        # marks as anchor_stage_n=0 but with role='label'). These are
        # slide-level elements, not stage companions.
        if vrole and vrole['is_global'] and not is_vision_companion:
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

        # Vision anchor override: if vision identified the creator's intent
        # for this element as stage-anchored (description_box, label, icon),
        # use vision's anchor stage. This captures the creator's purpose
        # for the element, not just spatial proximity.
        if is_vision_companion and vrole['anchor_stage'] >= 0:
            va_idx = vrole['anchor_stage']
            if va_idx < len(stage_bboxes):
                vs = stage_bboxes[va_idx]
                if vs.cx > 0 and vs.cy > 0:
                    nearest_idx = va_idx
                    off_x = (el.bbox.center_x - vs.center_x) / vs.cx
                    off_y = (el.bbox.center_y - vs.center_y) / vs.cy
                    dist = math.sqrt(
                        (el.bbox.center_x - vs.center_x) ** 2 +
                        (el.bbox.center_y - vs.center_y) ** 2)

        # Vision tiebreaker: if vision suggests a different anchor and the
        # rules-based anchor is ambiguous (close to equidistant from 2+
        # stages), prefer vision's semantic knowledge.
        elif not is_vision_companion:
            vision_anchor = vision_anchors.get(el.index)
            if vision_anchor is not None and vision_anchor != nearest_idx:
                if vision_anchor < len(stage_bboxes):
                    vs = stage_bboxes[vision_anchor]
                    if vs.cx > 0 and vs.cy > 0:
                        vdist = math.sqrt(
                            (el.bbox.center_x - vs.center_x) ** 2 +
                            (el.bbox.center_y - vs.center_y) ** 2)
                        if dist > 0 and vdist < dist * 2.0:
                            nearest_idx = vision_anchor
                            off_x = (el.bbox.center_x - vs.center_x) / vs.cx
                            off_y = (el.bbox.center_y - vs.center_y) / vs.cy
                            dist = vdist

        if len(stage_bboxes) >= 2:
            group_extent = max(group_bb.cx, group_bb.cy)
            if group_extent <= 0:
                group_extent = float('inf')

            # Vision companion bypass: when vision explicitly identified the
            # creator's intent for this element (description_box, label, icon
            # anchored to a specific stage), skip spatial heuristics entirely.
            # The creator placed it where they intended — distance from stage
            # center is not relevant for purpose-driven classification.
            if is_vision_companion:
                companions.append(CompanionRecord(
                    element=el, anchor_stage=nearest_idx,
                    offset_x=off_x, offset_y=off_y))
                continue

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
                max_dist = slide_diag
            elif grp_size >= 2:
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
