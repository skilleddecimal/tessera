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

    # Data-derived axis detection (Rule 11: no type names in code).
    # Determine the dominant spatial arrangement from the centroids
    # themselves, not from the pattern_type string.
    xs = [c[0] for c in centroids]
    ys = [c[1] for c in centroids]
    x_range = max(xs) - min(xs)
    y_range = max(ys) - min(ys)

    # Detect radial arrangement: if centroids are roughly equidistant
    # from their median center, it's radial. Measure by comparing the
    # coefficient of variation of radii: CV < 0.5 means distances
    # from center are more uniform than varied (natural threshold:
    # CV of 0.5 means std is half the mean).
    xs_sorted = sorted(xs)
    ys_sorted = sorted(ys)
    gcx = xs_sorted[n // 2]
    gcy = ys_sorted[n // 2]
    radii = [math.sqrt((cx - gcx) ** 2 + (cy - gcy) ** 2)
             for cx, cy, _ in centroids]
    mean_r = sum(radii) / n if n > 0 else 0
    if mean_r > 0:
        var_r = sum((r - mean_r) ** 2 for r in radii) / n
        cv_r = math.sqrt(var_r) / mean_r
    else:
        cv_r = float('inf')

    is_radial = cv_r < 0.5 and mean_r > 0

    if is_radial:
        # Sort by angle clockwise from top
        sort_key = []
        for cx, cy, orig_idx in centroids:
            angle = math.atan2(cy - gcy, cx - gcx)
            angle_cw = (angle + math.pi / 2) % (2 * math.pi)
            sort_key.append((angle_cw, orig_idx))
        sort_key.sort()
        new_order = [orig_idx for _, orig_idx in sort_key]

    elif x_range > 0 and y_range > 0 and min(x_range, y_range) / max(x_range, y_range) > 0.3:
        # Both axes have significant spread — grid-like arrangement.
        # Sort by row (y cluster) then column (x within row).
        # Use gap-of-gaps to find natural row boundaries instead of
        # hardcoded rounding.
        y_vals = sorted((cy, orig_idx) for _, cy, orig_idx in centroids)
        y_gaps = [y_vals[i+1][0] - y_vals[i][0] for i in range(len(y_vals)-1)]
        if y_gaps and max(y_gaps) > 0:
            sorted_gaps = sorted(y_gaps)
            best_jump = 0.0
            best_boundary = sorted_gaps[-1]  # default: biggest gap
            for k in range(len(sorted_gaps) - 1):
                jump = sorted_gaps[k+1] - sorted_gaps[k]
                if jump > best_jump:
                    best_jump = jump
                    best_boundary = (sorted_gaps[k] + sorted_gaps[k+1]) / 2.0
            # Assign rows
            row = 0
            row_assignments = {y_vals[0][1]: 0}
            for i in range(len(y_gaps)):
                if y_gaps[i] > best_boundary:
                    row += 1
                row_assignments[y_vals[i+1][1]] = row
            indexed = []
            for cx, cy, orig_idx in centroids:
                r = row_assignments.get(orig_idx, 0)
                indexed.append((r, cx, orig_idx))
            indexed.sort()
            new_order = [orig_idx for _, _, orig_idx in indexed]
        else:
            new_order = list(range(n))

    elif x_range >= y_range:
        # Dominantly horizontal — sort by center_x
        indexed = [(cx, orig_idx) for cx, cy, orig_idx in centroids]
        indexed.sort()
        new_order = [orig_idx for _, orig_idx in indexed]

    else:
        # Dominantly vertical — sort by center_y
        indexed = [(cy, orig_idx) for cx, cy, orig_idx in centroids]
        indexed.sort()
        new_order = [orig_idx for _, orig_idx in indexed]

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

    # Data-derived axis weighting (Rule 12): instead of a hardcoded
    # 0.3 threshold, weight each axis by its discriminative power.
    # An axis where all stages are at the same distance contributes
    # no information — its weight naturally drops to zero.
    # Weight = range / (range + min_distance) — this is 0 when range
    # is 0 (no discrimination) and approaches 1 when range dominates.
    wx = dx_range / (dx_range + min_dx) if (dx_range + min_dx) > 0 else 0.5
    wy = dy_range / (dy_range + min_dy) if (dy_range + min_dy) > 0 else 0.5
    # Normalize so weights sum to 1
    w_total = wx + wy
    if w_total > 0:
        wx /= w_total
        wy /= w_total
    else:
        wx, wy = 0.5, 0.5

    best_idx = None
    best_dist = float('inf')
    for stage_idx, dx, dy in stage_dists:
        dist = wx * dx * dx + wy * dy * dy
        if dist < best_dist:
            best_dist = dist
            best_idx = stage_idx
    return best_idx


# ---------------------------------------------------------------------------
#  Post-vision geometric validation
# ---------------------------------------------------------------------------

def _validate_and_repair_roles(
    stages: List[List[ElementRecord]],
    companions: List[CompanionRecord],
    connectors: List[ConnectorRecord],
    fixed: List[ElementRecord],
    elements: List[ElementRecord],
) -> Tuple[
    List[List[ElementRecord]],
    List[CompanionRecord],
    List[ConnectorRecord],
    List[ElementRecord],
]:
    """Validate and repair vision role assignments using geometric checks.

    Runs after vision_to_roles() to catch and fix common vision errors:
    1. Stage homogeneity — outlier stages that are likely misclassified
    2. Companion re-anchoring — verify each companion is near its anchor
    3. Companion purpose consistency — spatial consistency across stages

    Returns corrected (stages, companions, connectors, fixed).
    """
    if len(stages) < 2:
        return stages, companions, connectors, fixed

    # --- 1. Stage homogeneity check ---
    # Verify all stages have similar total area. Outliers (whitespace, wrong
    # element) get demoted to fixed.
    # Uses Tukey's IQR fence — a standard statistical outlier test where
    # values outside [Q1 - 1.5*IQR, Q3 + 1.5*IQR] are outliers.
    # The 1.5 multiplier is a mathematical convention, not a tuned constant.
    stage_areas = []
    for stage_els in stages:
        total_area = sum(el.bbox.area for el in stage_els)
        stage_areas.append(total_area)

    if len(stage_areas) >= 3:
        sorted_areas = sorted(stage_areas)
        n_areas = len(sorted_areas)
        q1 = sorted_areas[n_areas // 4]
        q3 = sorted_areas[(3 * n_areas) // 4]
        iqr = q3 - q1

        demote_indices = set()
        if iqr > 0:
            lower_fence = q1 - 1.5 * iqr
            upper_fence = q3 + 1.5 * iqr
            for idx, area in enumerate(stage_areas):
                if area < lower_fence or area > upper_fence:
                    demote_indices.add(idx)
        else:
            # All areas are identical or nearly so — check for
            # extreme outliers using median ratio instead.
            # IQR=0 means the middle 50% are identical, so any
            # value far from that consensus is an outlier.
            median_area = sorted_areas[n_areas // 2]
            if median_area > 0:
                for idx, area in enumerate(stage_areas):
                    ratio = area / median_area
                    if ratio < 0.1 or ratio > 10.0:
                        # Order-of-magnitude different from consensus
                        demote_indices.add(idx)

        # Spatial outlier check: if removing a stage significantly
        # improves the spatial pattern fit AND that stage is an area
        # outlier relative to the remaining stages' IQR, demote it.
        if len(stages) >= 4 and not demote_indices:
            centroids = []
            for stage_els in stages:
                cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
                cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
                centroids.append((cx, cy))

            def _linear_r2(points):
                """Quick R² for a set of (x, y) points against best-fit line."""
                n = len(points)
                if n < 3:
                    return 1.0
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                mx, my = sum(xs) / n, sum(ys) / n
                ss_tot = sum((y - my) ** 2 for y in ys)
                if ss_tot == 0:
                    ss_tot = sum((x - mx) ** 2 for x in xs)
                    if ss_tot == 0:
                        return 1.0
                    xs, ys = ys, xs
                    mx, my = sum(xs) / n, sum(ys) / n
                    ss_tot = sum((y - my) ** 2 for y in ys)
                sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
                sxx = sum((x - mx) ** 2 for x in xs)
                b = sxy / sxx if sxx > 0 else 0
                a = my - b * mx
                ss_res = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
                return 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0

            base_r2 = _linear_r2(centroids)
            for idx in range(len(centroids)):
                reduced = [c for i, c in enumerate(centroids) if i != idx]
                reduced_r2 = _linear_r2(reduced)
                # Removing this stage must improve R² AND this stage's
                # area must be an outlier in the REMAINING stages' IQR
                if reduced_r2 - base_r2 > 0:
                    remaining_areas = sorted(
                        a for i, a in enumerate(stage_areas) if i != idx)
                    rq1 = remaining_areas[len(remaining_areas) // 4]
                    rq3 = remaining_areas[(3 * len(remaining_areas)) // 4]
                    riqr = rq3 - rq1
                    if riqr > 0:
                        if (stage_areas[idx] < rq1 - 1.5 * riqr
                                or stage_areas[idx] > rq3 + 1.5 * riqr):
                            demote_indices.add(idx)

        if demote_indices and len(stages) - len(demote_indices) >= 2:
            new_stages = []
            for i, stage_els in enumerate(stages):
                if i in demote_indices:
                    fixed.extend(stage_els)
                else:
                    new_stages.append(stage_els)
            stages = new_stages

    # --- 2. Companion re-anchoring by proximity ---
    # For every companion, verify it's closest to its assigned anchor.
    # If the nearest stage is significantly closer, re-anchor.
    # BUT: if companions are in a spatially separate zone from all stages,
    # trust vision's semantic assignment instead of re-anchoring.
    if stages and companions:
        # Recompute stage bboxes after possible stage changes
        stage_bboxes: Dict[int, Tuple[int, int, int, int]] = {}
        stage_centroids: Dict[int, Tuple[float, float, float, float]] = {}
        for i, stage_els in enumerate(stages):
            if stage_els:
                cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
                cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
                avg_w = sum(el.bbox.cx for el in stage_els) / len(stage_els)
                avg_h = sum(el.bbox.cy for el in stage_els) / len(stage_els)
                stage_centroids[i] = (cx, cy, avg_w, avg_h)
                x1 = min(el.bbox.x for el in stage_els)
                y1 = min(el.bbox.y for el in stage_els)
                x2 = max(el.bbox.x + el.bbox.cx for el in stage_els)
                y2 = max(el.bbox.y + el.bbox.cy for el in stage_els)
                stage_bboxes[i] = (x1, y1, x2, y2)

        # Compute inter-stage distance distribution for spatial separation.
        # A companion is "spatially separate" if its nearest-stage distance
        # is a statistical outlier (above Q3 + 1.5*IQR) relative to the
        # distribution of all companion-to-nearest-stage distances.
        stage_centers = [
            (stage_centroids[i][0], stage_centroids[i][1])
            for i in range(len(stages)) if i in stage_centroids
        ]

        # Compute each companion's min distance to any stage
        comp_min_dists = []
        for comp in companions:
            if stage_centers:
                min_d = min(
                    math.sqrt(
                        (comp.element.bbox.center_x - sc[0]) ** 2
                        + (comp.element.bbox.center_y - sc[1]) ** 2)
                    for sc in stage_centers)
                comp_min_dists.append(min_d)
            else:
                comp_min_dists.append(0.0)

        # IQR fence on companion-to-stage distances
        separation_fence = float('inf')
        if len(comp_min_dists) >= 3:
            sorted_dists = sorted(comp_min_dists)
            nd = len(sorted_dists)
            dq1 = sorted_dists[nd // 4]
            dq3 = sorted_dists[(3 * nd) // 4]
            diqr = dq3 - dq1
            if diqr > 0:
                separation_fence = dq3 + 1.5 * diqr

        repaired_companions = []
        for ci, comp in enumerate(companions):
            # Spatial separation test: if this companion's distance to
            # its nearest stage is an IQR outlier among all companions,
            # it's in a separate zone — trust vision's semantic assignment.
            if (ci < len(comp_min_dists)
                    and comp_min_dists[ci] > separation_fence):
                repaired_companions.append(comp)
                continue

            nearest = _find_nearest_stage(comp.element, stage_bboxes)
            if nearest is None:
                nearest = comp.anchor_stage

            # If nearest stage is different and significantly closer,
            # re-anchor the companion
            if nearest != comp.anchor_stage and nearest in stage_centroids:
                cx_old, cy_old, _, _ = stage_centroids.get(
                    comp.anchor_stage, (0, 0, 1, 1))
                dist_old = ((comp.element.bbox.center_x - cx_old) ** 2
                            + (comp.element.bbox.center_y - cy_old) ** 2)
                cx_new, cy_new, _, _ = stage_centroids[nearest]
                dist_new = ((comp.element.bbox.center_x - cx_new) ** 2
                            + (comp.element.bbox.center_y - cy_new) ** 2)
                # Re-anchor if nearest is at least 40% closer
                if dist_new < dist_old * 0.6:
                    sw = stage_centroids[nearest][2]
                    sh = stage_centroids[nearest][3]
                    new_offset_x = ((comp.element.bbox.center_x - cx_new) / sw
                                    if sw > 0 else 0.0)
                    new_offset_y = ((comp.element.bbox.center_y - cy_new) / sh
                                    if sh > 0 else 0.0)
                    comp = CompanionRecord(
                        element=comp.element,
                        anchor_stage=nearest,
                        offset_x=new_offset_x,
                        offset_y=new_offset_y,
                    )
            repaired_companions.append(comp)
        companions = repaired_companions

    # --- 3. Companion purpose consistency ---
    # For each purpose (TTL, DSC, ICN), verify that the spatial relationship
    # (above/below/left/right of stage) is consistent across all stages.
    # If inconsistent, reassign based on majority spatial pattern.
    if stages and companions and len(stages) >= 2:
        companions = _repair_companion_purposes(
            companions, stages, stage_centroids)

    return stages, companions, connectors, fixed


def _repair_companion_purposes(
    companions: List[CompanionRecord],
    stages: List[List[ElementRecord]],
    stage_centroids: Dict[int, Tuple[float, float, float, float]],
) -> List[CompanionRecord]:
    """Repair companion purpose assignments for spatial consistency.

    Groups companions by purpose, checks if their spatial offset direction
    (above/below/left/right of anchor stage) is consistent. If not,
    swaps assignments so that the same purpose always has the same
    relative position to its anchor stage.
    """
    from collections import defaultdict

    # Group companions by purpose
    purpose_groups: Dict[str, List[int]] = defaultdict(list)
    for i, comp in enumerate(companions):
        purpose = comp.element.metadata.get('vision_purpose', '')
        if purpose:
            purpose_groups[purpose].append(i)

    # For each purpose group, compute the dominant offset direction
    # and re-anchor any outliers
    for purpose, indices in purpose_groups.items():
        if len(indices) < 2:
            continue

        # Compute offset direction for each companion in this purpose group
        offset_dirs = []  # (comp_idx, offset_x_sign, offset_y_sign)
        for ci in indices:
            comp = companions[ci]
            ox_sign = 1 if comp.offset_x > 0 else (-1 if comp.offset_x < 0 else 0)
            oy_sign = 1 if comp.offset_y > 0 else (-1 if comp.offset_y < 0 else 0)
            offset_dirs.append((ci, ox_sign, oy_sign))

        # Find majority direction
        from collections import Counter
        dir_counter = Counter((d[1], d[2]) for d in offset_dirs)
        majority_dir = dir_counter.most_common(1)[0][0]

        # Check how many are inconsistent
        inconsistent = [ci for ci, ox, oy in offset_dirs
                        if (ox, oy) != majority_dir]

        # If majority is a strict majority (more than half), fix outliers.
        # Using > 50% (natural majority) instead of a tuned constant.
        majority_count = dir_counter[majority_dir]
        if majority_count > len(indices) * 0.5 and inconsistent:
            # These companions may be anchored to wrong stages
            # Re-anchor each inconsistent companion to nearest stage
            # that would produce the majority direction
            for ci in inconsistent:
                comp = companions[ci]
                best_anchor = comp.anchor_stage
                best_dist = float('inf')
                for si in range(len(stages)):
                    if si not in stage_centroids:
                        continue
                    cx, cy, sw, sh = stage_centroids[si]
                    ox = ((comp.element.bbox.center_x - cx) / sw
                          if sw > 0 else 0)
                    oy = ((comp.element.bbox.center_y - cy) / sh
                          if sh > 0 else 0)
                    ox_s = 1 if ox > 0 else (-1 if ox < 0 else 0)
                    oy_s = 1 if oy > 0 else (-1 if oy < 0 else 0)
                    if (ox_s, oy_s) == majority_dir:
                        dist = ox ** 2 + oy ** 2
                        if dist < best_dist:
                            best_dist = dist
                            best_anchor = si

                if best_anchor != comp.anchor_stage:
                    cx, cy, sw, sh = stage_centroids[best_anchor]
                    new_ox = ((comp.element.bbox.center_x - cx) / sw
                              if sw > 0 else 0)
                    new_oy = ((comp.element.bbox.center_y - cy) / sh
                              if sh > 0 else 0)
                    companions[ci] = CompanionRecord(
                        element=comp.element,
                        anchor_stage=best_anchor,
                        offset_x=new_ox,
                        offset_y=new_oy,
                    )

    return companions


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

    # Collect nested pattern names so we can exclude their elements
    # from the primary pattern processing.
    nested_pattern_names: set = set()
    for pat in patterns:
        nested_inside = pat.get('nested_inside', 'top-level')
        if nested_inside != 'top-level':
            nested_pattern_names.add(pat.get('name', ''))

    # Collect element indices that belong to nested patterns.
    # These must NOT participate as stages, companions, or connectors
    # of the primary pattern — they belong exclusively to the nested
    # pattern's own detect→learn→generate cycle.
    nested_indices: set = set()
    for idx, info in role_lookup.items():
        if info.get('pattern', '') in nested_pattern_names:
            nested_indices.add(idx)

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
                if idx in nested_indices:
                    continue  # belongs to nested pattern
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

    def _make_companion(idx: int, stage_n: int,
                        use_nearest: bool = False) -> None:
        """Create a CompanionRecord for element idx anchored to stage_n.

        Trusts vision's semantic anchor assignment. No offset cap —
        companions in separate spatial zones (e.g., description grid
        next to a radial diagram) have legitimately large offsets.
        The anomaly detector (revalidate.py) flags statistical outliers
        for revalidation instead of silently overriding.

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

        # Trust vision's semantic assignment. Anomaly detection
        # (revalidate.py) flags outliers for revalidation with vision
        # instead of silently overriding here.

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

    # Process all element_roles for elements not yet assigned.
    # Skip nested pattern elements — they are handled separately.
    for idx_str, info in elem_roles.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        if idx < 0 or idx >= n_elements or idx in stage_indices:
            continue
        if idx in nested_indices:
            stage_indices.add(idx)  # mark as handled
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

    # Any element not mentioned in roles and not in nested patterns → fixed
    for el in elements:
        if el.index not in stage_indices and el.index not in nested_indices:
            fixed.append(el)

    # --- Connector companion detection ---
    # Check if any fixed elements are spatially closer to a connector
    # midpoint than to any stage. Uses the ratio of (dist_to_connector /
    # dist_to_stage) for each fixed element, then applies IQR outlier
    # detection — only elements whose ratio is an outlier on the LOW end
    # (statistically much closer to connectors than to stages) are
    # reclassified as connector companions.
    if connectors and fixed and stage_centroids:
        conn_mids = []
        for conn in connectors:
            mid_x = conn.element.bbox.center_x
            mid_y = conn.element.bbox.center_y
            conn_mids.append((mid_x, mid_y, conn.from_stage))

        # Compute distance ratios for all fixed elements
        fixed_ratios = []  # (element, ratio, conn_anchor, nearest_stage)
        for el in fixed:
            ex, ey = el.bbox.center_x, el.bbox.center_y

            min_stage_dist_sq = float('inf')
            nearest_stage = 0
            for si, (scx, scy, _, _) in stage_centroids.items():
                d = (ex - scx) ** 2 + (ey - scy) ** 2
                if d < min_stage_dist_sq:
                    min_stage_dist_sq = d
                    nearest_stage = si

            min_conn_dist_sq = float('inf')
            conn_anchor = 0
            for cmx, cmy, from_s in conn_mids:
                d = (ex - cmx) ** 2 + (ey - cmy) ** 2
                if d < min_conn_dist_sq:
                    min_conn_dist_sq = d
                    conn_anchor = from_s

            # Ratio of distances (using sqrt for proper scaling)
            stage_d = math.sqrt(min_stage_dist_sq) if min_stage_dist_sq > 0 else 1.0
            conn_d = math.sqrt(min_conn_dist_sq)
            ratio = conn_d / stage_d if stage_d > 0 else float('inf')
            fixed_ratios.append((el, ratio, conn_anchor, nearest_stage))

        # IQR fence on the low end of distance ratios
        # Elements with ratio below Q1 - 1.5*IQR are statistically
        # much closer to connectors than to stages
        ratios = sorted(r[1] for r in fixed_ratios)
        conn_companion_fence = 0.0  # default: no reclassification
        if len(ratios) >= 3:
            nr = len(ratios)
            rq1 = ratios[nr // 4]
            rq3 = ratios[(3 * nr) // 4]
            riqr = rq3 - rq1
            if riqr > 0:
                conn_companion_fence = rq1 - 1.5 * riqr
            # fence could be negative — that means no outliers on low end

        remaining_fixed = []
        for el, ratio, conn_anchor, nearest_stage in fixed_ratios:
            # Reclassify only if ratio is below the IQR fence AND
            # the element is actually closer to a connector than a stage
            if ratio < conn_companion_fence and ratio < 1.0:
                anchor = conn_anchor
                if anchor in stage_centroids:
                    scx, scy, sw, sh = stage_centroids[anchor]
                    ox = (el.bbox.center_x - scx) / sw if sw > 0 else 0.0
                    oy = (el.bbox.center_y - scy) / sh if sh > 0 else 0.0
                else:
                    ox, oy = 0.0, 0.0
                companions.append(CompanionRecord(
                    element=el,
                    anchor_stage=anchor,
                    offset_x=ox,
                    offset_y=oy,
                ))
            else:
                remaining_fixed.append(el)
        fixed = remaining_fixed

    return stages, companions, connectors, fixed


# ---------------------------------------------------------------------------
#  Nested pattern detection
# ---------------------------------------------------------------------------

def _build_nested_detections(
    vision_result: dict,
    elements: List[ElementRecord],
    nested_patterns: List[dict],
    primary_stages: List[List[ElementRecord]],
    primary_pattern_name: str,
    slide_w: int,
    slide_h: int,
) -> Dict[int, DetectionResult]:
    """Build DetectionResult for each nested pattern.

    Each nested pattern gets the same role-classification treatment as
    the primary pattern: its stages, companions, connectors, and fixed
    elements are determined from vision's element_roles, scoped to
    only the elements that belong to this nested pattern.

    Args:
        vision_result: Full genome vision response.
        elements: All flattened elements.
        nested_patterns: List of nested pattern dicts from vision.
        primary_stages: Primary pattern's stage lists (for parent mapping).
        primary_pattern_name: Name of the primary pattern.
        slide_w, slide_h: Slide dimensions.

    Returns:
        Dict mapping parent_stage_index → DetectionResult for each
        nested pattern.
    """
    import re
    from .progression import compute_stage_progression
    from .theme import compute_slide_theme

    nested_detections: Dict[int, DetectionResult] = {}
    elem_roles = vision_result.get('element_roles', {})

    for nested_pat in nested_patterns:
        nested_name = nested_pat.get('name', '')
        nested_inside = nested_pat.get('nested_inside', '')
        pattern_type = nested_pat.get('type', 'freeform')

        # Determine which primary stage this is nested inside
        m = re.search(r'stage\s+(\d+)\s*$', nested_inside, re.IGNORECASE)
        if not m:
            continue
        parent_stage_n = int(m.group(1))
        # Convert vision's 1-based stage_n to 0-based index
        parent_stage_idx = parent_stage_n - 1
        if parent_stage_idx < 0 or parent_stage_idx >= len(primary_stages):
            continue

        # Collect element indices belonging to this nested pattern
        nested_element_indices: set = set()
        for idx_str, info in elem_roles.items():
            try:
                idx = int(idx_str)
            except ValueError:
                continue
            if info.get('pattern', '') == nested_name:
                nested_element_indices.add(idx)

        if not nested_element_indices:
            continue

        # Build stages from the nested pattern's stage definitions
        nested_stages: Dict[int, List[ElementRecord]] = {}
        nested_companions_list: List[CompanionRecord] = []
        nested_connectors_list: List[ConnectorRecord] = []
        nested_fixed_list: List[ElementRecord] = []

        n_elements = len(elements)

        for stage_def in nested_pat.get('stages', []):
            stage_n = stage_def.get('stage_n', 0)
            for idx in stage_def.get('element_indices', []):
                if idx < 0 or idx >= n_elements:
                    continue
                if idx not in nested_element_indices:
                    continue
                role_info = {}
                for idx_str2, info2 in elem_roles.items():
                    try:
                        if int(idx_str2) == idx:
                            role_info = info2
                            break
                    except ValueError:
                        pass
                role = role_info.get('role', 'stage')
                if role == 'stage':
                    nested_stages.setdefault(stage_n, []).append(
                        elements[idx])

        # Order stages
        if nested_stages:
            stage_keys = sorted(nested_stages.keys())
            ordered_stages = [nested_stages[k] for k in stage_keys]
            stage_n_to_idx = {k: i for i, k in enumerate(stage_keys)}
        else:
            ordered_stages = []
            stage_n_to_idx = {}

        if len(ordered_stages) < 2:
            continue

        # Geometric reorder for smooth spatial progressions
        ordered_stages, stage_n_to_idx = _geometric_reorder(
            ordered_stages, stage_n_to_idx, pattern_type)

        # Compute stage centroids for companion anchoring
        stage_centroids: Dict[int, Tuple[float, float, float, float]] = {}
        stage_bboxes: Dict[int, Tuple[int, int, int, int]] = {}
        stage_assigned: set = set()
        for i, stage_els in enumerate(ordered_stages):
            cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
            cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
            avg_w = sum(el.bbox.cx for el in stage_els) / len(stage_els)
            avg_h = sum(el.bbox.cy for el in stage_els) / len(stage_els)
            stage_centroids[i] = (cx, cy, avg_w, avg_h)
            x1 = min(el.bbox.x for el in stage_els)
            y1 = min(el.bbox.y for el in stage_els)
            x2 = max(el.bbox.x + el.bbox.cx for el in stage_els)
            y2 = max(el.bbox.y + el.bbox.cy for el in stage_els)
            stage_bboxes[i] = (x1, y1, x2, y2)
            for el in stage_els:
                stage_assigned.add(el.index)

        # Classify remaining nested elements as companions/connectors/fixed
        for idx in nested_element_indices:
            if idx < 0 or idx >= n_elements or idx in stage_assigned:
                continue
            el = elements[idx]
            role_info = {}
            for idx_str3, info3 in elem_roles.items():
                try:
                    if int(idx_str3) == idx:
                        role_info = info3
                        break
                except ValueError:
                    pass
            role = role_info.get('role', 'fixed')

            if role == 'companion':
                anchor = _find_nearest_stage(el, stage_bboxes)
                if anchor is None:
                    anchor = 0
                anchor = max(0, min(anchor, len(ordered_stages) - 1))
                offset_x, offset_y = 0.0, 0.0
                if anchor in stage_centroids:
                    cx, cy, sw, sh = stage_centroids[anchor]
                    offset_x = (el.bbox.center_x - cx) / sw if sw > 0 else 0.0
                    offset_y = (el.bbox.center_y - cy) / sh if sh > 0 else 0.0
                nested_companions_list.append(CompanionRecord(
                    element=el, anchor_stage=anchor,
                    offset_x=offset_x, offset_y=offset_y))

            elif role == 'connector':
                from_s = max(0, (role_info.get('stage_n') or 1) - 1)
                to_s = min(len(ordered_stages) - 1, from_s + 1)
                nested_connectors_list.append(ConnectorRecord(
                    element=el, from_stage=from_s, to_stage=to_s))

            else:
                nested_fixed_list.append(el)

        nested_det = DetectionResult(
            stages=ordered_stages,
            companions=nested_companions_list,
            connectors=nested_connectors_list,
            fixed=nested_fixed_list,
            pattern_type=pattern_type,
            pattern_params={
                'vision_pattern_name': nested_name,
                'vision_stage_count': nested_pat.get(
                    'stage_count', len(ordered_stages)),
                'parent_stage_index': parent_stage_idx,
            },
            confidence=vision_result.get('confidence', 50) / 100.0,
            alternatives=[],
            all_elements=[elements[i] for i in sorted(nested_element_indices)
                          if i < n_elements],
        )

        nested_det.progression = compute_stage_progression(
            nested_det, elements)
        nested_det.theme = compute_slide_theme(
            nested_det, elements, slide_w, slide_h)

        nested_detections[parent_stage_idx] = nested_det

    return nested_detections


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
) -> Tuple[DetectionResult, List[Dict[str, Any]]]:
    """Convert a genome vision result into a DetectionResult.

    Identifies the primary pattern (top-level, not nested), builds stages
    and roles from vision's element mapping, and computes progression/theme.

    Returns a tuple of (DetectionResult, anomalies) where anomalies is a
    list of statistical outliers detected by IQR. The caller uses anomalies
    to decide whether to request a revalidation pass from vision.

    Args:
        vision_result: Parsed genome vision response.
        elements: Flattened element list.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        n_genome_elements: Total genome count (elements + SmartArt extras).

    Returns:
        (DetectionResult, anomalies) — anomalies is empty when vision
        output is statistically clean.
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
        return result, []

    primary_name = primary.get('name', '')

    # Stamp vision role/purpose onto element metadata so downstream
    # consumers (learn, generate, SVG renderer) can access it.
    _stamp_vision_roles(vision_result, elements)

    # Build roles
    stages, companions, connectors, fixed = vision_to_roles(
        vision_result, elements, primary_name,
        pattern_type=primary.get('type', 'freeform'))

    # Anomaly detection (replaces old _validate_and_repair_roles which
    # silently overrode vision assignments and caused regressions).
    # Anomalies are returned to the caller for revalidation with vision.
    from .revalidate import detect_anomalies
    _anomalies = detect_anomalies(stages, companions, connectors, fixed)

    if len(stages) < 2:
        result = DetectionResult.empty(elements)
        result.nested_patterns = nested_patterns
        return result, _anomalies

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

    # Build nested detections — each nested pattern gets its own
    # DetectionResult built from the same vision data but scoped to
    # that pattern's elements only.
    result.nested_detections = _build_nested_detections(
        vision_result, elements, nested_patterns, stages,
        primary_name, slide_w, slide_h)

    # Compute progression and theme
    from .progression import compute_stage_progression
    from .theme import compute_slide_theme

    result.progression = compute_stage_progression(result, elements)
    result.theme = compute_slide_theme(result, elements, slide_w, slide_h)

    return result, _anomalies
