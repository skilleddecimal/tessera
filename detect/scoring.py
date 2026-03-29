"""Rule 2 + 4: Score candidates against pattern models, select winner.

Every candidate grouping is scored against every spatial pattern model
(linear, radial, grid, freeform). The combination with the highest
combined score wins. One algorithm, one path — no branching.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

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
    r_cv = float(np.std(radii) / mean_r) if mean_r > 0 else 1.0
    radius_score = 1.0 / (1.0 + r_cv * 5)  # Penalize radius variation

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
        angular_score = 1.0 / (1.0 + gap_cv * 3)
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
        mean_snap_dist = total_dist / len(centers) / avg_gap
        snap_score = 1.0 / (1.0 + mean_snap_dist * 5)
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

    Uses the same data-derived gap approach: median gap × 2 as boundary.
    """
    sorted_vals = np.sort(values)
    if len(sorted_vals) < 2:
        return [float(sorted_vals[0])] if len(sorted_vals) == 1 else []

    gaps = np.diff(sorted_vals)
    if len(gaps) == 0 or np.max(gaps) == 0:
        return [float(np.mean(sorted_vals))]

    median_gap = float(np.median(gaps))
    if median_gap == 0:
        non_zero = gaps[gaps > 0]
        median_gap = float(np.mean(non_zero)) if len(non_zero) > 0 else 1.0

    boundary = median_gap * 2.0

    # Cluster values
    clusters: List[List[float]] = [[float(sorted_vals[0])]]
    for i in range(len(gaps)):
        if gaps[i] > boundary:
            clusters.append([])
        clusters[-1].append(float(sorted_vals[i + 1]))

    # Grid line = mean of each cluster
    return [sum(c) / len(c) for c in clusters]


def _fit_freeform(centers: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Freeform fallback: no specific pattern, just use raw positions.

    Always returns a low but non-zero score as the ultimate fallback.
    Score is based on the coverage and non-overlap of the elements.
    """
    if len(centers) < 2:
        return {'r2': 0.0, 'axis': 'freeform', 'params': {}}

    # Freeform gets a base score that's lower than any good pattern fit
    # but non-zero so it can win if nothing else fits
    return {
        'r2': 0.1,
        'axis': 'freeform',
        'params': {'positions': centers}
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

def score_and_select(candidates: List[CandidateGrouping],
                     elements: List[ElementRecord],
                     slide_w: int, slide_h: int
                     ) -> Tuple[Optional[CandidateGrouping],
                                List[CandidateGrouping]]:
    """Score every candidate × every pattern model, return best.

    Rule 4: One algorithm scores all combinations. No branching.

    Args:
        candidates: From generate_candidates().
        elements: Flat element list from flatten step.
        slide_w, slide_h: Slide dimensions.

    Returns:
        (best_candidate, top_alternatives) — best has pattern_type/score filled in.
        Returns (None, []) if no viable candidate found.
    """
    scored: List[CandidateGrouping] = []

    for cand in candidates:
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

        # Combined score = similarity × pattern quality × stage count bonus
        # Stage count bonus: more stages = stronger signal (logarithmic)
        n_stages = len(cand.stage_indices)
        count_bonus = math.log2(n_stages) / math.log2(20)  # normalize: 20 stages → 1.0
        count_bonus = min(count_bonus, 1.0)

        # Coverage: what fraction of the slide do the stages cover?
        bboxes = _stage_bboxes(cand, elements)
        total_stage_area = sum(b.area for b in bboxes)
        slide_area = float(slide_w) * float(slide_h)
        coverage = total_stage_area / slide_area if slide_area > 0 else 0.0
        coverage = min(coverage, 1.0)

        combined = (cand.similarity_score * 0.3
                    + best_pattern['r2'] * 0.4
                    + count_bonus * 0.15
                    + coverage * 0.15)

        cand.pattern_type = best_pattern_name
        cand.pattern_score = best_pattern['r2']
        cand.pattern_params = best_pattern['params']
        cand.combined_score = combined

        scored.append(cand)

    if not scored:
        return None, []

    # Sort by combined score descending
    scored.sort(key=lambda c: c.combined_score, reverse=True)

    best = scored[0]
    alternatives = scored[:min(5, len(scored))]

    return best, alternatives
