"""Phase 4, Step 6: Relationship measurement / role assignment.

For each candidate similarity group, classify every OTHER element into a role:
  - anchor: consistent offset from each group member
  - link: positioned between adjacent members
  - dependent: encloses/tracks group bounding box
  - independent: no strong relationship
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from detect.types import (
    BBox, CompoundUnit, GenomeElement, RoleAssignment,
    SimilarityGroup, SpatialPattern,
)


# ---------------------------------------------------------------------------
#  Scoring functions for each role
# ---------------------------------------------------------------------------

def _anchor_score(
    element: GenomeElement,
    members: List[GenomeElement],
) -> Tuple[float, Dict[str, Any]]:
    """Score how well element acts as an anchor to the group members.

    Anchor = consistent offset vector from each member center.
    """
    if len(members) < 2:
        return 0.0, {}

    ecx, ecy = element.bbox.center
    offsets = []
    for m in members:
        mcx, mcy = m.bbox.center
        offsets.append((ecx - mcx, ecy - mcy))

    # Find which member this is closest to
    dists = [math.sqrt(dx * dx + dy * dy) for dx, dy in offsets]
    min_dist = min(dists)
    nearest_idx = members[dists.index(min_dist)].index

    # Check if the offset from nearest member is consistent across members
    # by measuring the relative offset normalized by member spacing
    member_spacings = []
    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            mi, mj = members[i], members[j]
            d = math.sqrt(
                (mi.bbox.center[0] - mj.bbox.center[0]) ** 2 +
                (mi.bbox.center[1] - mj.bbox.center[1]) ** 2
            )
            member_spacings.append(d)

    mean_spacing = sum(member_spacings) / len(member_spacings) if member_spacings else 1

    # Proximity score: element should be close to at least one member
    proximity = max(0.0, 1.0 - min_dist / mean_spacing) if mean_spacing > 0 else 0.0

    # Per-unit anchor: check if offset is similar for each member
    # Compute variance of offsets
    mean_dx = sum(o[0] for o in offsets) / len(offsets)
    mean_dy = sum(o[1] for o in offsets) / len(offsets)
    var = sum((o[0] - mean_dx) ** 2 + (o[1] - mean_dy) ** 2 for o in offsets) / len(offsets)
    consistency = max(0.0, 1.0 - math.sqrt(var) / mean_spacing) if mean_spacing > 0 else 0.0

    # Text presence boosts anchor likelihood
    text_boost = 1.1 if element.text and element.text.plain_text.strip() else 1.0

    score = min(1.0, proximity * text_boost * 0.6 + consistency * 0.4)

    evidence = {
        "nearest_member": nearest_idx,
        "min_distance": min_dist,
        "mean_offset": (mean_dx, mean_dy),
        "offset_consistency": consistency,
        "proximity": proximity,
    }

    return score, evidence


def _link_score(
    element: GenomeElement,
    members: List[GenomeElement],
    spatial_order: Optional[List[int]] = None,
) -> Tuple[float, Dict[str, Any]]:
    """Score how well element acts as a link between adjacent members.

    Link = positioned between two adjacent members in spatial order.
    """
    if len(members) < 2:
        return 0.0, {}

    ecx, ecy = element.bbox.center

    # Use spatial order if available, else sort by position
    if spatial_order:
        ordered = [m for m in sorted(members, key=lambda m: spatial_order.index(m.index))
                   if m.index in spatial_order]
        if len(ordered) < len(members):
            ordered = members
    else:
        ordered = sorted(members, key=lambda m: m.bbox.center[0] + m.bbox.center[1])

    # Check if element lies between any adjacent pair
    best_between_score = 0.0
    best_pair = None

    for i in range(len(ordered) - 1):
        m1, m2 = ordered[i], ordered[i + 1]
        m1cx, m1cy = m1.bbox.center
        m2cx, m2cy = m2.bbox.center

        # Project element onto the line between m1 and m2
        dx = m2cx - m1cx
        dy = m2cy - m1cy
        seg_len = math.sqrt(dx * dx + dy * dy)
        if seg_len < 1:
            continue

        # Parameter t along the segment
        t = ((ecx - m1cx) * dx + (ecy - m1cy) * dy) / (seg_len * seg_len)

        # Distance from the line
        perp_dist = abs((ecx - m1cx) * (-dy) + (ecy - m1cy) * dx) / seg_len

        # Between score: t should be in [0, 1], perp_dist should be small
        if 0.0 <= t <= 1.0:
            between = 1.0 - perp_dist / seg_len if seg_len > 0 else 0.0
            between = max(0.0, between)
            if between > best_between_score:
                best_between_score = between
                best_pair = (m1.index, m2.index)

    # Connector tag boost
    is_connector = element.tag == "cxnSp"
    connector_boost = 1.3 if is_connector else 1.0

    # Arrow endpoint boost
    has_arrows = (
        (element.outline.head_end is not None) or
        (element.outline.tail_end is not None)
    )
    arrow_boost = 1.1 if has_arrows else 1.0

    score = min(1.0, best_between_score * connector_boost * arrow_boost)

    evidence = {
        "best_pair": best_pair,
        "between_score": best_between_score,
        "is_connector": is_connector,
        "has_arrows": has_arrows,
    }

    return score, evidence


def _dependent_score(
    element: GenomeElement,
    members: List[GenomeElement],
) -> Tuple[float, Dict[str, Any]]:
    """Score how well element acts as a dependent (encloses/tracks group bbox).

    Dependent = single element that contains or tracks the entire group.
    """
    if len(members) < 2:
        return 0.0, {}

    # Compute group bounding box
    min_x = min(m.bbox.x for m in members)
    min_y = min(m.bbox.y for m in members)
    max_x = max(m.bbox.right for m in members)
    max_y = max(m.bbox.bottom for m in members)

    group_area = (max_x - min_x) * (max_y - min_y)
    if group_area <= 0:
        return 0.0, {}

    eb = element.bbox
    # Containment: what fraction of the group bbox does this element cover?
    overlap_x = max(0, min(eb.right, max_x) - max(eb.x, min_x))
    overlap_y = max(0, min(eb.bottom, max_y) - max(eb.y, min_y))
    overlap_area = overlap_x * overlap_y

    containment = overlap_area / group_area if group_area > 0 else 0.0

    # Element should be larger than the group
    elem_area = eb.area
    size_ratio = elem_area / group_area if group_area > 0 else 0.0

    # Score: high containment + element is bigger than group
    score = containment * min(1.0, size_ratio)

    evidence = {
        "containment_pct": containment,
        "size_ratio": size_ratio,
        "group_bbox": (min_x, min_y, max_x - min_x, max_y - min_y),
    }

    return score, evidence


def _independent_score(
    element: GenomeElement,
    anchor_s: float,
    link_s: float,
    dependent_s: float,
) -> Tuple[float, Dict[str, Any]]:
    """Score independence — inverse of other role scores.

    Also boosted by master/layout source, title/background semantic types.
    """
    max_other = max(anchor_s, link_s, dependent_s)
    base = max(0.0, 1.0 - max_other)

    # Boost for master/layout elements
    source_boost = 1.0
    if element.source in ("master", "layout"):
        source_boost = 1.5

    # Boost for title, subtitle, background
    sem_boost = 1.0
    if element.semantic_type in ("title", "subtitle", "background",
                                  "slide_number", "date_placeholder",
                                  "footer_placeholder"):
        sem_boost = 1.3

    # Elements with no animation among animated groups
    # (handled at group level, not here)

    score = min(1.0, base * source_boost * sem_boost)

    evidence = {
        "max_other_role_score": max_other,
        "source": element.source,
        "semantic_type": element.semantic_type,
    }

    return score, evidence


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def _build_partition_map(
    similarity_groups: List[SimilarityGroup],
    compound_units: List[CompoundUnit],
) -> Dict[str, Dict[int, int]]:
    """Build a lookup: for each similarity group, map element_index -> seed_index.

    Uses spatial_partition compound units to determine which region each element
    belongs to. Returns {group_label: {element_idx: seed_idx}}.
    """
    result: Dict[str, Dict[int, int]] = {}

    # Find spatial_partition compound units and match them to similarity groups
    partition_units = [cu for cu in compound_units if cu.discovery_method == "spatial_partition"]

    for sg in similarity_groups:
        seed_set = set(sg.member_indices)
        for cu in partition_units:
            # Check if this partition's seeds match this group's members
            cu_seeds = set()
            for instance in cu.instances:
                for idx in instance:
                    if idx in seed_set:
                        cu_seeds.add(idx)

            if cu_seeds == seed_set:
                # Build the map: for each instance, the seed is the member
                # that belongs to the similarity group
                elem_to_seed: Dict[int, int] = {}
                for instance in cu.instances:
                    seed_in_instance = [idx for idx in instance if idx in seed_set]
                    if seed_in_instance:
                        seed = seed_in_instance[0]
                        for idx in instance:
                            elem_to_seed[idx] = seed
                result[sg.group_label] = elem_to_seed
                break

    return result


def measure_relationships(
    elements: List[GenomeElement],
    similarity_groups: List[SimilarityGroup],
    spatial_patterns: List[SpatialPattern],
    compound_units: List[CompoundUnit],
    slide_w: int,
    slide_h: int,
) -> Dict[str, List[RoleAssignment]]:
    """Step 6: Measure role scores for every element relative to each candidate group.

    Uses spatial partition membership to boost anchor scores for elements that
    fall within a repeat unit's region.

    Returns: {group_label: [RoleAssignment, ...]}
    """
    idx_map = {ge.index: ge for ge in elements}

    # Build spatial order lookup per group
    spatial_orders: Dict[str, List[int]] = {}
    for sp in spatial_patterns:
        for sg in similarity_groups:
            if set(sp.member_indices) == set(sg.member_indices):
                if sp.model == "linear" and "direction" in sp.parameters:
                    dx, dy = sp.parameters["direction"]
                    order = sorted(
                        sp.member_indices,
                        key=lambda i: (
                            idx_map[i].bbox.center[0] * dx +
                            idx_map[i].bbox.center[1] * dy
                        ) if i in idx_map else 0,
                    )
                    spatial_orders[sg.group_label] = order

    # Build partition membership maps
    partition_maps = _build_partition_map(similarity_groups, compound_units)

    all_slide_indices = set(
        ge.index for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    )

    result: Dict[str, List[RoleAssignment]] = {}

    for sg in similarity_groups:
        if len(sg.member_indices) < 2:
            continue

        members = [idx_map[i] for i in sg.member_indices if i in idx_map]
        if len(members) < 2:
            continue

        spatial_order = spatial_orders.get(sg.group_label)
        partition_map = partition_maps.get(sg.group_label, {})
        assignments: List[RoleAssignment] = []

        # Score every element
        for ge in elements:
            if ge.hidden:
                continue

            if ge.index in set(sg.member_indices):
                # Members are repeat_units
                assignments.append(RoleAssignment(
                    element_index=ge.index,
                    role="repeat_unit",
                    target_group=sg.group_label,
                    evidence={"member_of_group": True},
                    score=1.0,
                ))
                continue

            # Score all four roles
            a_score, a_evidence = _anchor_score(ge, members)
            l_score, l_evidence = _link_score(ge, members, spatial_order)
            d_score, d_evidence = _dependent_score(ge, members)

            # Spatial partition boost: if this element is in a partition region,
            # it's spatially associated with a specific seed. Boost anchor score.
            if ge.index in partition_map:
                seed_idx = partition_map[ge.index]
                a_evidence["partition_seed"] = seed_idx
                a_evidence["in_partition"] = True
                # Boost: being in the region means spatial proximity to a specific
                # repeat unit. Scale the boost by the partition confidence.
                partition_boost = 0.3
                a_score = min(1.0, a_score + partition_boost)

            i_score, i_evidence = _independent_score(ge, a_score, l_score, d_score)

            # Pick best role
            role_scores = [
                ("anchor", a_score, a_evidence),
                ("link", l_score, l_evidence),
                ("dependent", d_score, d_evidence),
                ("independent", i_score, i_evidence),
            ]
            role_scores.sort(key=lambda x: -x[1])
            best_role, best_score, best_evidence = role_scores[0]

            assignments.append(RoleAssignment(
                element_index=ge.index,
                role=best_role,
                target_group=sg.group_label,
                evidence=best_evidence,
                score=best_score,
            ))

        result[sg.group_label] = assignments

    return result
