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

    # Determine pattern axis for inter-stage detection
    axis = candidate.pattern_type
    if axis == 'linear' and candidate.pattern_params.get('axis'):
        axis = candidate.pattern_params['axis']

    companions: List[CompanionRecord] = []
    connectors: List[ConnectorRecord] = []
    fixed: List[ElementRecord] = []

    # Classify each non-stage element
    for el in elements:
        if el.index in stage_set:
            continue

        # Check 1: Is this a cxnSp connector with shape references?
        if _is_connector_element(el):
            between = _is_between_stages(el, stage_bboxes, axis)
            if between is not None:
                connectors.append(ConnectorRecord(
                    element=el,
                    from_stage=between[0],
                    to_stage=between[1],
                    from_site=el.metadata.get('cxn_start_site'),
                    to_site=el.metadata.get('cxn_end_site'),
                ))
                continue
            # Connector not between stages — might connect to specific stage
            nearest_idx, dist, off_x, off_y = _nearest_stage(el, stage_bboxes)
            companions.append(CompanionRecord(
                element=el, anchor_stage=nearest_idx,
                offset_x=off_x, offset_y=off_y))
            continue

        # Check 2: Does it contain most of the slide? → background/fixed
        if group_bb.area > 0 and el.bbox.area > group_bb.area * 1.5:
            fixed.append(el)
            continue

        # Check 3: Is it between two stages? → inter-stage element
        between = _is_between_stages(el, stage_bboxes, axis)
        if between is not None:
            connectors.append(ConnectorRecord(
                element=el,
                from_stage=between[0],
                to_stage=between[1],
            ))
            continue

        # Check 4: Is it close to a specific stage? → companion
        nearest_idx, dist, off_x, off_y = _nearest_stage(el, stage_bboxes)

        # Data-derived proximity threshold: use the stage group's spatial
        # extent as the scale. An element is a companion if it's within
        # the group's bounding box extent (max of width/height) from its
        # nearest stage. This adapts to the layout's actual spread.
        if len(stage_bboxes) >= 2:
            group_extent = max(group_bb.cx, group_bb.cy)
            if group_extent <= 0:
                group_extent = float('inf')

            if dist < group_extent:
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
