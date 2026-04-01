"""Rule 2 + 4: Score candidates against pattern models, select winner.

Every candidate grouping is scored against every spatial pattern model
(linear, radial, grid, freeform). The combination with the highest
combined score wins. One algorithm, one path — no branching.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from collections import Counter

from .types import BBox, CandidateGrouping, ElementRecord


# ---------------------------------------------------------------------------
#  Pattern models — each computes a fit score for a set of stage positions
# ---------------------------------------------------------------------------

def _stage_centers(candidate: CandidateGrouping,
                   elements: List[ElementRecord]) -> List[Tuple[float, float]]:
    """Get center positions of each stage in the candidate."""
    el_map = {el.index: el for el in elements}
    centers = []
    for stage in candidate.stage_indices:
        xs, ys = [], []
        for idx in stage:
            if idx in el_map:
                el = el_map[idx]
                xs.append(el.bbox.center_x)
                ys.append(el.bbox.center_y)
        if xs:
            centers.append((sum(xs) / len(xs), sum(ys) / len(ys)))
    return centers


def _stage_bboxes(candidate: CandidateGrouping,
                  elements: List[ElementRecord]) -> List[BBox]:
    """Get bounding box of each stage (union of its elements)."""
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
    return bboxes


def _fit_linear(centers: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Fit a linear (1D) pattern: stages arranged along one axis.

    Tries both horizontal and vertical. Returns best fit.
    The R² is computed from the residuals of a linear regression
    of the secondary axis against the primary axis.
    """
    if len(centers) < 2:
        return {'r2': 0.0, 'axis': 'horizontal', 'params': {}}

    xs = np.array([c[0] for c in centers])
    ys = np.array([c[1] for c in centers])

    best = {'r2': 0.0, 'axis': 'horizontal', 'params': {}}

    for primary, secondary, axis_name in [(xs, ys, 'horizontal'),
                                           (ys, xs, 'vertical')]:
        # Sort by primary axis
        order = np.argsort(primary)
        p_sorted = primary[order]
        s_sorted = secondary[order]

        # Primary axis regularity: how evenly spaced?
        gap_cv = 0.0
        if len(p_sorted) >= 2:
            gaps = np.diff(p_sorted)
            if len(gaps) > 0 and np.std(gaps) > 0:
                # Coefficient of variation of gaps — lower = more regular
                gap_cv = float(np.std(gaps) / np.mean(gaps)) if np.mean(gaps) > 0 else 1.0
                spacing_score = 1.0 / (1.0 + gap_cv)
            else:
                spacing_score = 1.0  # All identical gaps = perfect
        else:
            spacing_score = 0.0

        # Secondary axis regularity: how aligned?
        if len(s_sorted) >= 2:
            s_range = float(np.ptp(s_sorted))
            p_range = float(np.ptp(p_sorted))
            if p_range > 0:
                # Ratio of secondary spread to primary spread
                # Low ratio = well aligned along primary axis
                alignment = 1.0 - min(s_range / p_range, 1.0)
            else:
                alignment = 1.0
        else:
            alignment = 0.0

        r2 = spacing_score * alignment

        if r2 > best['r2']:
            best = {
                'r2': r2,
                'axis': axis_name,
                'params': {
                    'order': order.tolist(),
                    'spacing_score': spacing_score,
                    'alignment': alignment,
                    'gap_cv': gap_cv if len(p_sorted) >= 2 and np.mean(gaps) > 0 else 0.0,
                }
            }

    return best


def _fit_radial(centers: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Fit a radial pattern: stages arranged on a circle.

    Computes centroid, fits radius, checks angular regularity.
    """
    if len(centers) < 3:
        return {'r2': 0.0, 'axis': 'radial', 'params': {}}

    xs = np.array([c[0] for c in centers])
    ys = np.array([c[1] for c in centers])

    # Centroid
    cx_mean = float(np.mean(xs))
    cy_mean = float(np.mean(ys))

    # Radii from centroid
    radii = np.sqrt((xs - cx_mean) ** 2 + (ys - cy_mean) ** 2)
    mean_r = float(np.mean(radii))

    if mean_r == 0:
        return {'r2': 0.0, 'axis': 'radial', 'params': {}}

    # Radius regularity: coefficient of variation
    # CV naturally ranges 0 (perfect circle) to 1+ (scattered).
    # No arbitrary multiplier — CV is self-normalizing.
    r_cv = float(np.std(radii) / mean_r) if mean_r > 0 else 1.0
    radius_score = 1.0 / (1.0 + r_cv)

    # Angular regularity: are angles evenly spaced?
    angles = np.arctan2(ys - cy_mean, xs - cx_mean)
    angles_sorted = np.sort(angles)
    angular_gaps = np.diff(angles_sorted)
    # Add wraparound gap
    wrap_gap = (2 * math.pi + angles_sorted[0]) - angles_sorted[-1]
    all_gaps = np.append(angular_gaps, wrap_gap)

    mean_gap = float(np.mean(all_gaps))
    if mean_gap > 0:
        gap_cv = float(np.std(all_gaps) / mean_gap)
        angular_score = 1.0 / (1.0 + gap_cv)
    else:
        angular_score = 0.0

    r2 = radius_score * angular_score

    return {
        'r2': r2,
        'axis': 'radial',
        'params': {
            'center': (cx_mean, cy_mean),
            'radius': mean_r,
            'radius_cv': r_cv,
            'angular_cv': gap_cv if mean_gap > 0 else 1.0,
        }
    }


def _fit_grid(centers: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Fit a grid pattern: stages arranged in rows and columns.

    Detects natural row/column structure by clustering X and Y coordinates.
    Requires >=2 rows AND >=2 columns (mathematical minimum for a grid).
    """
    if len(centers) < 4:
        return {'r2': 0.0, 'axis': 'grid', 'params': {}}

    xs = np.array([c[0] for c in centers])
    ys = np.array([c[1] for c in centers])

    # Cluster X coordinates to find columns
    cols = _find_grid_lines(xs)
    # Cluster Y coordinates to find rows
    rows = _find_grid_lines(ys)

    if len(cols) < 2 or len(rows) < 2:
        return {'r2': 0.0, 'axis': 'grid', 'params': {}}

    # Score: how well do the centers snap to the grid intersections?
    total_dist = 0.0
    for x, y in zip(xs, ys):
        # Distance to nearest grid intersection
        nearest_col = min(cols, key=lambda c: abs(x - c))
        nearest_row = min(rows, key=lambda r: abs(y - r))
        dist = math.sqrt((x - nearest_col) ** 2 + (y - nearest_row) ** 2)
        total_dist += dist

    # Normalize by average stage spacing
    avg_col_gap = float(np.mean(np.diff(sorted(cols)))) if len(cols) >= 2 else 1.0
    avg_row_gap = float(np.mean(np.diff(sorted(rows)))) if len(rows) >= 2 else 1.0
    avg_gap = (avg_col_gap + avg_row_gap) / 2.0

    if avg_gap > 0:
        # mean_snap_dist is already normalized by avg_gap (0 = on grid,
        # 1 = one full cell off). No arbitrary multiplier needed.
        mean_snap_dist = total_dist / len(centers) / avg_gap
        snap_score = 1.0 / (1.0 + mean_snap_dist)
    else:
        snap_score = 0.0

    # Grid completeness: what fraction of grid cells are filled?
    expected = len(cols) * len(rows)
    fill_ratio = len(centers) / expected if expected > 0 else 0.0

    r2 = snap_score * min(fill_ratio, 1.0)

    return {
        'r2': r2,
        'axis': 'grid',
        'params': {
            'n_cols': len(cols),
            'n_rows': len(rows),
            'col_positions': sorted(cols),
            'row_positions': sorted(rows),
            'fill_ratio': fill_ratio,
        }
    }


def _find_grid_lines(values: np.ndarray) -> List[float]:
    """Find grid line positions by clustering 1D values.

    Uses gap analysis to distinguish "same-line" positions (near-zero gap)
    from "different-line" positions (significant gap). The boundary between
    these two populations is data-derived using the gap-of-gaps method.

    Special case: when all gaps are similar (uniform spacing), each unique
    position is its own grid line — this IS what a regular grid looks like.
    """
    sorted_vals = np.sort(values)
    if len(sorted_vals) < 2:
        return [float(sorted_vals[0])] if len(sorted_vals) == 1 else []

    gaps = np.diff(sorted_vals)
    if len(gaps) == 0 or np.max(gaps) == 0:
        return [float(np.mean(sorted_vals))]

    # Check for uniform spacing: if the coefficient of variation of gaps
    # is low, all gaps are similar — each value is a separate grid line.
    # CV is self-normalizing: CV < 0.5 means std is less than half the mean.
    non_zero_gaps = gaps[gaps > 0]
    if len(non_zero_gaps) >= 2:
        gap_mean = float(np.mean(non_zero_gaps))
        gap_std = float(np.std(non_zero_gaps))
        gap_cv = gap_std / gap_mean if gap_mean > 0 else 0.0
        if gap_cv < 0.5:
            # Uniform spacing — each position cluster is a grid line.
            # Still cluster near-identical values (e.g., floating point jitter)
            # using a tight boundary: the minimum non-zero gap / 2
            tight_boundary = float(np.min(non_zero_gaps)) / 2.0
            clusters: List[List[float]] = [[float(sorted_vals[0])]]
            for i in range(len(gaps)):
                if gaps[i] > tight_boundary:
                    clusters.append([])
                clusters[-1].append(float(sorted_vals[i + 1]))
            return [sum(c) / len(c) for c in clusters]

    # Non-uniform gaps: use gap-of-gaps to find the boundary between
    # "within-line" gaps and "between-line" gaps.
    sorted_gaps = np.sort(gaps)
    best_jump = 0.0
    best_boundary = None
    for k in range(len(sorted_gaps) - 1):
        jump = sorted_gaps[k + 1] - sorted_gaps[k]
        if jump > best_jump:
            best_jump = jump
            best_boundary = (sorted_gaps[k] + sorted_gaps[k + 1]) / 2.0

    if best_boundary is None:
        # No gap structure found — treat each value as its own line
        return [float(v) for v in sorted_vals]

    # Cluster values: gaps above boundary start new clusters
    clusters = [[float(sorted_vals[0])]]
    for i in range(len(gaps)):
        if gaps[i] > best_boundary:
            clusters.append([])
        clusters[-1].append(float(sorted_vals[i + 1]))

    # Grid line = mean of each cluster
    return [sum(c) / len(c) for c in clusters]


def _size_progression_score(bboxes: List[BBox]) -> float:
    """Score intentional size variation across stages.

    Detects three patterns (Rule 5):
    - Monotonic progression (tapering/expanding)
    - Repeating cycle (alternating large/small)
    - Constant size (all same)

    Returns 0.0-1.0: 1.0 = perfectly consistent size pattern.
    """
    areas = [b.area for b in bboxes if b.area > 0]
    if len(areas) < 3:
        return 0.0

    # Pattern 1: All same size (CV near zero)
    mean_area = sum(areas) / len(areas)
    if mean_area > 0:
        area_cv = math.sqrt(sum((a - mean_area)**2 for a in areas) / len(areas)) / mean_area
    else:
        area_cv = 0.0
    if area_cv < 0.1:
        return 0.3  # constant size — weak but valid signal

    # Pattern 2: Monotonic increase or decrease
    diffs = [areas[i + 1] - areas[i] for i in range(len(areas) - 1)]
    increasing = all(d >= 0 for d in diffs)
    decreasing = all(d <= 0 for d in diffs)

    if increasing or decreasing:
        abs_diffs = [abs(d) for d in diffs if d != 0]
        if not abs_diffs:
            return 0.3  # all same size
        # Check: is this "mostly constant with one outlier"?
        # If most diffs are zero and only 1-2 are non-zero, it's not
        # a true progression — it's constant + noise.
        n_nonzero = len(abs_diffs)
        n_total = len(diffs)
        active_ratio = n_nonzero / n_total
        if active_ratio < 0.5:
            # Fewer than half the steps have actual change = not a progression
            return 0.3
        md = sum(abs_diffs) / len(abs_diffs)
        variance = sum((d - md) ** 2 for d in abs_diffs) / len(abs_diffs)
        cv = math.sqrt(variance) / md if md > 0 else 0.0
        return 1.0 / (1.0 + cv)

    # Pattern 3: Repeating cycle (e.g., large/small/large/small)
    # Try cycle periods from 2 to len/2
    best_cycle_score = 0.0
    for period in range(2, len(areas) // 2 + 1):
        if len(areas) % period != 0 and len(areas) % period > period // 2:
            # Allow incomplete last cycle only if > half filled
            pass
        # Extract one cycle and check if it repeats
        cycle = areas[:period]
        residuals = []
        for i, a in enumerate(areas):
            expected = cycle[i % period]
            if expected > 0:
                residuals.append(abs(a - expected) / expected)
        if residuals:
            mean_residual = sum(residuals) / len(residuals)
            cycle_score = 1.0 / (1.0 + mean_residual)
            if cycle_score > best_cycle_score:
                best_cycle_score = cycle_score

    if best_cycle_score > 0.5:
        return best_cycle_score * 0.8  # repeating cycle slightly below monotonic

    # Pattern 4: Check width/height separately (tapering in one dimension)
    widths = [b.cx for b in bboxes if b.cx > 0]
    heights = [b.cy for b in bboxes if b.cy > 0]
    for vals in [widths, heights]:
        if len(vals) >= 3:
            vdiffs = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
            if all(d >= 0 for d in vdiffs) or all(d <= 0 for d in vdiffs):
                return 0.5  # partial progression

    return 0.0


def _fit_freeform(centers: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Freeform fallback: no specific pattern, just use raw positions.

    Score is derived from the data: measures how well-distributed the
    elements are (non-overlapping, good spread). Higher spread relative
    to element count = more intentional layout.
    """
    if len(centers) < 2:
        return {'r2': 0.0, 'axis': 'freeform', 'params': {}}

    # Data-derived score: compute the average nearest-neighbor distance
    # normalized by the bounding box diagonal. Well-distributed elements
    # have high normalized NND; clustered elements have low NND.
    xs = np.array([c[0] for c in centers])
    ys = np.array([c[1] for c in centers])
    bbox_diag = math.sqrt(float(np.ptp(xs))**2 + float(np.ptp(ys))**2)

    if bbox_diag == 0:
        return {'r2': 0.0, 'axis': 'freeform', 'params': {}}

    nn_dists = []
    for i in range(len(centers)):
        min_d = float('inf')
        for j in range(len(centers)):
            if i != j:
                d = math.sqrt((centers[i][0] - centers[j][0])**2 +
                              (centers[i][1] - centers[j][1])**2)
                min_d = min(min_d, d)
        nn_dists.append(min_d)

    avg_nnd = sum(nn_dists) / len(nn_dists)
    # Normalize: expected NND for random uniform distribution in a square
    # of side L with N points is approximately L / (2 * sqrt(N)).
    # Using bbox diagonal as L proxy.
    expected_nnd = bbox_diag / (2.0 * math.sqrt(len(centers)))
    # Ratio of actual to expected: >1 = regular, <1 = clustered
    nnd_ratio = avg_nnd / expected_nnd if expected_nnd > 0 else 0.0

    # Convert to 0-1 score. Freeform should always score below a good
    # structured pattern. Cap at the reciprocal of pattern count (1/4 = 0.25)
    # since we have 4 pattern models and freeform is the weakest signal.
    # Cap freeform score: a well-distributed freeform layout should
    # still score below any structured pattern. Use 0.25 as ceiling
    # (1/4 — mathematical: one of 4 pattern types is the least structured).
    r2 = min(nnd_ratio / (1.0 + nnd_ratio), 0.25)

    return {
        'r2': r2,
        'axis': 'freeform',
        'params': {'positions': centers, 'nnd_ratio': nnd_ratio}
    }


# ---------------------------------------------------------------------------
#  Pattern model registry
# ---------------------------------------------------------------------------

_PATTERN_MODELS = [
    ('linear', _fit_linear),
    ('radial', _fit_radial),
    ('grid', _fit_grid),
    ('freeform', _fit_freeform),
]


# ---------------------------------------------------------------------------
#  Scoring and selection (Rule 4: one path, all scored)
# ---------------------------------------------------------------------------

def _vision_corroboration(candidate: CandidateGrouping,
                          elements: List[ElementRecord],
                          vision_stage_bboxes: Optional[List[BBox]],
                          ) -> float:
    """Compute how well a candidate's stages align with vision's stage regions.

    Returns 0.0–1.0: the mean overlap ratio between each candidate stage
    and its best-matching vision region. Higher = vision agrees with this
    grouping. When vision data is absent, returns 0.0 (which produces
    zero variance across candidates → zero weight → naturally drops out).

    This is the key fusion signal: geometric scoring evaluates spatial
    quality, vision corroboration evaluates semantic plausibility.
    Both contribute through the same variance-weighted framework.
    """
    if not vision_stage_bboxes:
        return 0.0

    el_map = {el.index: el for el in elements}
    cand_bboxes = _stage_bboxes(candidate, elements)

    if not cand_bboxes or not vision_stage_bboxes:
        return 0.0

    # For each candidate stage, find the vision region with maximum overlap
    overlap_ratios = []
    matched_vision = set()

    for cb in cand_bboxes:
        if cb.area <= 0:
            continue
        best_overlap = 0.0
        best_vi = -1
        for vi, vb in enumerate(vision_stage_bboxes):
            if vb.area <= 0:
                continue
            overlap = cb.overlap_area(vb)
            # Overlap ratio relative to the smaller box (Jaccard-like)
            min_area = min(cb.area, vb.area)
            ratio = overlap / min_area if min_area > 0 else 0.0
            if ratio > best_overlap:
                best_overlap = ratio
                best_vi = vi
        overlap_ratios.append(best_overlap)
        if best_vi >= 0:
            matched_vision.add(best_vi)

    if not overlap_ratios:
        return 0.0

    # Score combines three signals:
    # 1. Mean overlap quality (how well stages match vision regions)
    mean_overlap = sum(overlap_ratios) / len(overlap_ratios)
    # 2. Coverage: what fraction of vision regions were matched?
    coverage = len(matched_vision) / len(vision_stage_bboxes)
    # 3. Count agreement: does this candidate have the same number of
    #    stages as vision? A candidate with 5 stages matching 5 vision
    #    regions should score much higher than one with 3 matching 3-of-5.
    #    This is the key signal that lets vision's stage count influence
    #    the final selection.
    n_cand_stages = len([s for s in candidate.stage_indices if s])
    n_vision_stages = len(vision_stage_bboxes)
    if n_vision_stages > 0:
        count_ratio = min(n_cand_stages, n_vision_stages) / max(n_cand_stages, n_vision_stages)
    else:
        count_ratio = 0.0

    # Geometric mean of all three signals
    product = mean_overlap * coverage * count_ratio
    if product > 0:
        return product ** (1.0 / 3.0)
    return 0.0


def score_and_select(candidates: List[CandidateGrouping],
                     elements: List[ElementRecord],
                     slide_w: int, slide_h: int,
                     vision_stage_bboxes: Optional[List[BBox]] = None,
                     vision_stage_count: int = 0,
                     vision_semantic_min: int = 0,
                     vision_semantic_max: int = 0,
                     vision_pattern_type: str = '',
                     vision_shapes_per_stage: int = 0,
                     vision_spatial_min: int = 0,
                     vision_spatial_max: int = 0,
                     ) -> Tuple[Optional[CandidateGrouping],
                                List[CandidateGrouping]]:
    """Score every candidate × every pattern model, return best.

    Rule 4: One algorithm scores all combinations. No branching.

    Args:
        candidates: From generate_candidates().
        elements: Flat element list from flatten step.
        slide_w, slide_h: Slide dimensions.
        vision_stage_bboxes: Optional stage bounding boxes from independent
            vision analysis. When provided, vision corroboration becomes the
            7th scoring signal. When absent, this signal is 0.0 for all
            candidates → zero variance → zero weight → naturally drops out
            of the variance-weighted scoring (Rule 12 compliant).
        vision_stage_count: Stage count from vision (0 = not available).
            When provided, stage-count agreement becomes the 8th signal.
        vision_semantic_min: Minimum meaningful stage count from vision (0 = N/A).
            Candidates below this are penalized (9th signal).
        vision_semantic_max: Maximum meaningful stage count from vision (0 = N/A).
            Candidates above this are penalized (10th signal).
        vision_pattern_type: Pattern type from vision ('radial', 'grid', etc.).
            When provided, pattern type agreement becomes the 11th signal.
            Candidates whose best-fit pattern matches vision get 1.0,
            partial matches 0.5, mismatches 0.0. When absent, signal is
            0.0 for all → zero variance → drops out.
        vision_shapes_per_stage: Elements per stage from vision (0 = N/A).
            When provided, candidates whose average elements-per-stage
            match vision get 1.0 (12th signal). Helps distinguish
            composite stages (3 shapes each) from simple ones (1 each).
        vision_spatial_min: Physical layout minimum stages (0 = N/A).
            Candidates below this spatial bound are penalized (13th signal).
        vision_spatial_max: Physical layout maximum stages (0 = N/A).
            Candidates above this spatial bound are penalized (14th signal).

    Returns:
        (best_candidate, top_alternatives) — best has pattern_type/score filled in.
        Returns (None, []) if no viable candidate found.
    """
    # PASS 1: Compute all component values for every candidate.
    # We need to see the full distribution before we can derive weights.
    component_data: List[Dict[str, Any]] = []
    el_map = {el.index: el for el in elements}

    # Generate refinement candidates: for each candidate with >=4 stages,
    # try removing the single element whose removal most improves the
    # pattern fit. This handles cases like a center element in a radial
    # ring or a title mixed in with content stages.
    refined: List[CandidateGrouping] = []
    for cand in candidates:
        if len(cand.stage_indices) < 4:
            continue
        centers = _stage_centers(cand, elements)
        if len(centers) < 4:
            continue
        # Score the full candidate
        base_r2 = 0.0
        for _, fit_fn in _PATTERN_MODELS:
            r = fit_fn(centers)
            base_r2 = max(base_r2, r['r2'])
        # Try removing each stage and see if pattern improves
        best_improvement = 0.0
        best_drop_idx = -1
        for drop in range(len(cand.stage_indices)):
            sub_stages = [s for i, s in enumerate(cand.stage_indices) if i != drop]
            sub_centers = _stage_centers(
                CandidateGrouping(stage_indices=sub_stages, similarity_type='', similarity_score=0.0),
                elements)
            if len(sub_centers) < 2:
                continue
            sub_r2 = 0.0
            for _, fit_fn in _PATTERN_MODELS:
                r = fit_fn(sub_centers)
                sub_r2 = max(sub_r2, r['r2'])
            improvement = sub_r2 - base_r2
            if improvement > best_improvement:
                best_improvement = improvement
                best_drop_idx = drop
        # Only create refinement if dropping one stage meaningfully improves fit
        # "Meaningfully" = improvement exceeds the per-stage contribution
        # (1/N of the base score). This is data-derived from the candidate itself.
        if best_drop_idx >= 0 and best_improvement > base_r2 / len(cand.stage_indices):
            sub_stages = [s for i, s in enumerate(cand.stage_indices) if i != best_drop_idx]
            refined.append(CandidateGrouping(
                stage_indices=sub_stages,
                similarity_type=cand.similarity_type + '_refined',
                similarity_score=cand.similarity_score,
            ))

    all_candidates = list(candidates) + refined

    for cand in all_candidates:
        centers = _stage_centers(cand, elements)
        if len(centers) < 2:
            continue

        # Score against every pattern model
        best_pattern = {'r2': 0.0, 'axis': 'freeform', 'params': {}}
        best_pattern_name = 'freeform'

        for pattern_name, fit_fn in _PATTERN_MODELS:
            result = fit_fn(centers)
            if result['r2'] > best_pattern['r2']:
                best_pattern = result
                best_pattern_name = pattern_name

        n_stages = len(cand.stage_indices)
        # Log-scale bonus: >=2 stages required (mathematical identity).
        # log2(n)/log2(n+1) ranges from 0.63 (n=2) to ~1.0 (large n).
        count_bonus = math.log2(n_stages) / math.log2(n_stages + 1)

        bboxes = _stage_bboxes(cand, elements)
        total_stage_area = sum(b.area for b in bboxes)
        slide_area = float(slide_w) * float(slide_h)
        coverage = min(total_stage_area / slide_area if slide_area > 0 else 0.0, 1.0)

        # Size progression bonus (Layer 1): monotonic size change is a
        # POSITIVE signal for linear patterns (tapering/expanding designs).
        size_prog_bonus = _size_progression_score(bboxes)

        # Stage homogeneity: what fraction of stage elements share the
        # dominant structural fingerprint? A candidate where all stages
        # have the same structure is more likely correct than one mixing
        # different element types. Data-derived from the candidate itself.
        #
        # Exception: vision candidates. Vision already confirmed these are
        # visually similar stages. Re-penalizing for structural diversity
        # (e.g., different custom shapes in a tapering pyramid) undermines
        # fusion. Vision candidates get homogeneity from vision's confidence.
        from .candidates import _structural_fingerprint
        if cand.similarity_type == 'vision_semantic':
            # Vision's confidence IS the homogeneity signal
            homogeneity = cand.similarity_score
        else:
            stage_fps = []
            for stage in cand.stage_indices:
                for idx in stage:
                    if idx in el_map:
                        stage_fps.append(_structural_fingerprint(el_map[idx]))
                        break  # one representative per stage
            if stage_fps:
                dominant_count = Counter(stage_fps).most_common(1)[0][1]
                homogeneity = dominant_count / len(stage_fps)
            else:
                homogeneity = 0.0

        # Vision corroboration: how well do this candidate's stages
        # align with what vision independently identified?
        vision_corr = _vision_corroboration(cand, elements, vision_stage_bboxes)

        # Vision stage-count agreement: does this candidate match
        # what vision independently counted? This is the most reliable
        # vision signal — Gemini's stage count is accurate even when
        # its bbox positions are imprecise. When vision_stage_count is 0,
        # this signal is 0 for all candidates → zero variance → drops out.
        if vision_stage_count > 0:
            n_cand = len(cand.stage_indices)
            count_agreement = min(n_cand, vision_stage_count) / max(n_cand, vision_stage_count)
        else:
            count_agreement = 0.0

        # Semantic capacity signals: penalize candidates whose stage count
        # falls outside the meaningful range identified by vision.
        # When vision_semantic_min/max is 0, signal is 1.0 for all candidates
        # → zero variance → zero weight → naturally drops out.
        n_cand_stages = len(cand.stage_indices)
        if vision_semantic_min > 0 and n_cand_stages < vision_semantic_min:
            sem_min_score = max(0.0, 1.0 - (vision_semantic_min - n_cand_stages) / vision_semantic_min)
        else:
            sem_min_score = 1.0  # at or above minimum → no penalty

        if vision_semantic_max > 0 and n_cand_stages > vision_semantic_max:
            sem_max_score = max(0.0, 1.0 - (n_cand_stages - vision_semantic_max) / n_cand_stages)
        else:
            sem_max_score = 1.0  # at or below maximum → no penalty

        # Vision pattern agreement: does this candidate's best-fit pattern
        # match what vision independently assessed? When vision is absent,
        # signal is 0.0 for all → zero variance → drops out.
        if vision_pattern_type:
            vp = vision_pattern_type.lower()
            bp = best_pattern_name.lower()
            # Compatible pairs (vision may say 'radial', rules model says 'radial')
            _linear_set = {'linear', 'linear_horizontal', 'linear_vertical'}
            if bp == vp:
                pattern_agreement = 1.0
            elif bp in _linear_set and vp in _linear_set:
                pattern_agreement = 1.0
            elif (bp in _linear_set and vp in ('horizontal', 'vertical')) or \
                 (vp in _linear_set and bp in ('horizontal', 'vertical')):
                pattern_agreement = 1.0
            elif bp == 'freeform' or vp == 'unknown':
                pattern_agreement = 0.3  # neutral — freeform is a fallback
            else:
                pattern_agreement = 0.0
        else:
            pattern_agreement = 0.0

        # Shapes-per-stage agreement: does this candidate's average element
        # count per stage match what vision independently observed?
        # Helps distinguish "3 composite stages with 5 sub-elements" from
        # "5 simple stages with 1 element each". When vision_shapes_per_stage
        # is 0, signal is 0.0 for all → zero variance → drops out.
        if vision_shapes_per_stage > 0:
            total_els = sum(len(stage) for stage in cand.stage_indices)
            n_cand_s = len(cand.stage_indices)
            avg_els = total_els / max(n_cand_s, 1)
            # Ratio comparison: 1.0 when equal, decays toward 0 with divergence
            shapes_agreement = min(avg_els, vision_shapes_per_stage) / max(avg_els, vision_shapes_per_stage)
        else:
            shapes_agreement = 0.0

        # Spatial capacity signals: penalize candidates whose stage count
        # falls outside the physical layout bounds identified by vision.
        # These are distinct from semantic min/max — spatial bounds reflect
        # how many stages the layout can physically accommodate, while
        # semantic bounds reflect content meaning.
        if vision_spatial_min > 0 and n_cand_stages < vision_spatial_min:
            spatial_min_score = max(0.0, 1.0 - (vision_spatial_min - n_cand_stages) / vision_spatial_min)
        else:
            spatial_min_score = 1.0  # at or above minimum → no penalty

        if vision_spatial_max > 0 and n_cand_stages > vision_spatial_max:
            spatial_max_score = max(0.0, 1.0 - (n_cand_stages - vision_spatial_max) / n_cand_stages)
        else:
            spatial_max_score = 1.0  # at or below maximum → no penalty

        component_data.append({
            'cand': cand,
            'pattern_name': best_pattern_name,
            'pattern': best_pattern,
            'components': [
                cand.similarity_score,   # 0: similarity
                best_pattern['r2'],      # 1: pattern quality
                count_bonus,             # 2: stage count
                coverage,                # 3: coverage
                size_prog_bonus,         # 4: size progression
                homogeneity,             # 5: stage homogeneity
                vision_corr,             # 6: vision corroboration
                count_agreement,         # 7: vision stage-count agreement
                sem_min_score,           # 8: semantic min capacity
                sem_max_score,           # 9: semantic max capacity
                pattern_agreement,       # 10: vision pattern type agreement
                shapes_agreement,        # 11: shapes-per-stage agreement
                spatial_min_score,       # 12: spatial min capacity
                spatial_max_score,       # 13: spatial max capacity
            ],
        })

    if not component_data:
        return None, []

    # PASS 2: Derive weights from the data — signals that discriminate
    # between candidates get higher weight. Signals that are uniform across
    # all candidates don't help pick a winner, so they get low weight.
    # This is variance-based weighting (Rule 12: from the slide's own data).
    #
    # Entropy regularization: blend variance-derived weights with uniform
    # weights to prevent any single signal from dominating. The blend
    # ratio is data-derived: more candidates → more reliable variance
    # estimates → less regularization needed.
    n_components = 14
    uniform_weight = 1.0 / n_components

    variances = []
    for i in range(n_components):
        vals = [d['components'][i] for d in component_data]
        mean_v = sum(vals) / len(vals) if vals else 0.0
        var_v = sum((v - mean_v) ** 2 for v in vals) / len(vals) if vals else 0.0
        variances.append(var_v)

    total_var = sum(variances)
    if total_var > 0:
        raw_weights = [v / total_var for v in variances]
        # Regularization strength: 1/sqrt(N_candidates). More candidates
        # = more reliable variance = less regularization. This is the
        # standard shrinkage estimator from statistics.
        n_cands = len(component_data)
        reg_strength = 1.0 / math.sqrt(max(n_cands, 1))
        weights = [
            (1.0 - reg_strength) * rw + reg_strength * uniform_weight
            for rw in raw_weights
        ]
        # Renormalize
        w_sum = sum(weights)
        weights = [w / w_sum for w in weights]
    else:
        # All candidates identical on all signals — equal weight
        weights = [uniform_weight] * n_components

    # PASS 3: Compute combined scores with data-derived weights.
    scored: List[CandidateGrouping] = []
    for d in component_data:
        cand = d['cand']
        combined = sum(w * c for w, c in zip(weights, d['components']))

        cand.pattern_type = d['pattern_name']
        cand.pattern_score = d['pattern']['r2']
        cand.pattern_params = d['pattern'].get('params', {})
        cand.combined_score = combined

        scored.append(cand)

    # Sort by combined score descending
    scored.sort(key=lambda c: c.combined_score, reverse=True)

    best = scored[0]
    alternatives = scored[:min(5, len(scored))]

    return best, alternatives
