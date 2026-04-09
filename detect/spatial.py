"""Phase 4, Step 4: Spatial pattern discovery.

Runs independently of Track A (fingerprinting/similarity). Finds positional
regularity among elements regardless of appearance. Scores every group of
elements against all spatial models (linear, radial, grid, freeform).
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from detect.types import BBox, GenomeElement, SimilarityGroup, SpatialPattern


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

def _centers(elements: List[GenomeElement], indices: List[int]) -> List[Tuple[float, float]]:
    """Get bbox centers for the given indices."""
    idx_map = {ge.index: ge for ge in elements}
    pts = []
    for i in indices:
        ge = idx_map.get(i)
        if ge is not None:
            cx, cy = ge.bbox.center
            pts.append((float(cx), float(cy)))
    return pts


def _cv(values: List[float]) -> float:
    """Coefficient of variation. Returns 0 if mean is 0 or single value."""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    if abs(mean) < 1e-9:
        return 0.0
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance) / abs(mean)


def _pairwise_spacings(pts_1d: List[float]) -> List[float]:
    """Sorted adjacent spacings along a 1D axis."""
    s = sorted(pts_1d)
    return [s[i + 1] - s[i] for i in range(len(s) - 1)]


# ---------------------------------------------------------------------------
#  Linear model
# ---------------------------------------------------------------------------

def _score_linear(
    centers: List[Tuple[float, float]],
) -> Tuple[float, Dict[str, Any]]:
    """Score a linear arrangement: PCA to find axis, measure spacing regularity.

    Returns (fit_score, parameters).
    """
    n = len(centers)
    if n < 2:
        return 0.0, {}

    # Mean center
    mx = sum(c[0] for c in centers) / n
    my = sum(c[1] for c in centers) / n

    # PCA via covariance
    cxx = sum((c[0] - mx) ** 2 for c in centers) / n
    cyy = sum((c[1] - my) ** 2 for c in centers) / n
    cxy = sum((c[0] - mx) * (c[1] - my) for c in centers) / n

    # Eigenvector of largest eigenvalue
    trace = cxx + cyy
    det = cxx * cyy - cxy * cxy
    disc = max(0, trace * trace / 4 - det)
    lam1 = trace / 2 + math.sqrt(disc)

    if lam1 < 1e-9:
        return 0.0, {}

    # Direction vector
    if abs(cxy) > 1e-9:
        dx, dy = lam1 - cyy, cxy
    elif cxx >= cyy:
        dx, dy = 1.0, 0.0
    else:
        dx, dy = 0.0, 1.0

    mag = math.sqrt(dx * dx + dy * dy)
    if mag < 1e-9:
        return 0.0, {}
    dx, dy = dx / mag, dy / mag

    # Project onto axis
    projections = [(c[0] - mx) * dx + (c[1] - my) * dy for c in centers]

    # Residuals (distance from axis)
    residuals = [abs((c[0] - mx) * (-dy) + (c[1] - my) * dx) for c in centers]

    # Spacing regularity
    sorted_proj = sorted(projections)
    spacings = [sorted_proj[i + 1] - sorted_proj[i] for i in range(n - 1)]
    if not spacings:
        return 0.0, {}

    spacing_cv = _cv(spacings)
    spacing_score = max(0.0, 1.0 - spacing_cv)

    # Linearity: ratio of variance explained by first PC
    lam2 = max(0, trace / 2 - math.sqrt(disc))
    explained = lam1 / (lam1 + lam2) if (lam1 + lam2) > 0 else 0

    # Combined score
    fit = spacing_score * explained

    # Determine axis
    angle = math.degrees(math.atan2(dy, dx)) % 180
    if angle < 30 or angle > 150:
        axis = "horizontal"
    elif 60 < angle < 120:
        axis = "vertical"
    else:
        axis = "diagonal"

    params = {
        "axis": axis,
        "angle": angle,
        "direction": (dx, dy),
        "mean_spacing": sum(spacings) / len(spacings) if spacings else 0,
        "spacing_cv": spacing_cv,
        "explained_variance": explained,
        "center": (mx, my),
    }

    return fit, params


# ---------------------------------------------------------------------------
#  Radial model
# ---------------------------------------------------------------------------

def _score_radial(
    centers: List[Tuple[float, float]],
) -> Tuple[float, Dict[str, Any]]:
    """Score a radial arrangement: common center, uniform radius & angular spacing."""
    n = len(centers)
    if n < 3:
        return 0.0, {}

    # Estimate center as centroid
    cx = sum(c[0] for c in centers) / n
    cy = sum(c[1] for c in centers) / n

    # Radii
    radii = [math.sqrt((c[0] - cx) ** 2 + (c[1] - cy) ** 2) for c in centers]
    radius_cv = _cv(radii)
    radius_score = max(0.0, 1.0 - radius_cv)

    # Angles
    angles = [math.atan2(c[1] - cy, c[0] - cx) for c in centers]
    sorted_angles = sorted(angles)

    # Angular spacings (including wrap-around)
    angular_spacings = []
    for i in range(len(sorted_angles) - 1):
        angular_spacings.append(sorted_angles[i + 1] - sorted_angles[i])
    if len(sorted_angles) >= 2:
        angular_spacings.append(
            2 * math.pi - (sorted_angles[-1] - sorted_angles[0])
        )

    angular_cv = _cv(angular_spacings) if angular_spacings else 1.0
    angular_score = max(0.0, 1.0 - angular_cv)

    fit = radius_score * angular_score

    params = {
        "center": (cx, cy),
        "mean_radius": sum(radii) / len(radii) if radii else 0,
        "radius_cv": radius_cv,
        "angular_step_deg": (
            math.degrees(sum(angular_spacings) / len(angular_spacings))
            if angular_spacings else 0
        ),
        "angular_cv": angular_cv,
    }

    return fit, params


# ---------------------------------------------------------------------------
#  Grid model
# ---------------------------------------------------------------------------

def _detect_grid_gaps(values: List[float], n: int) -> Optional[List[float]]:
    """Detect regular grid lines in 1D values.

    Returns sorted unique grid positions if regularity is found, else None.
    """
    if n < 2:
        return None

    sorted_vals = sorted(set(round(v, -2) for v in values))  # round to nearest 100 EMU
    if len(sorted_vals) < 2:
        return None

    return sorted_vals


def _score_grid(
    centers: List[Tuple[float, float]],
) -> Tuple[float, Dict[str, Any]]:
    """Score a grid arrangement: detect row/col alignment."""
    n = len(centers)
    if n < 4:
        return 0.0, {}

    xs = [c[0] for c in centers]
    ys = [c[1] for c in centers]

    col_lines = _detect_grid_gaps(xs, n)
    row_lines = _detect_grid_gaps(ys, n)

    if not col_lines or not row_lines or len(col_lines) < 2 or len(row_lines) < 2:
        return 0.0, {}

    # Score: how many points snap to a grid intersection?
    snapped = 0
    col_spacings = _pairwise_spacings(col_lines)
    row_spacings = _pairwise_spacings(row_lines)

    col_cv = _cv(col_spacings) if col_spacings else 0
    row_cv = _cv(row_spacings) if row_spacings else 0

    # Snap tolerance: mean spacing / 4
    col_tol = (sum(col_spacings) / len(col_spacings) / 4) if col_spacings else 1e9
    row_tol = (sum(row_spacings) / len(row_spacings) / 4) if row_spacings else 1e9

    for cx, cy in centers:
        col_snap = any(abs(cx - cl) < col_tol for cl in col_lines)
        row_snap = any(abs(cy - rl) < row_tol for rl in row_lines)
        if col_snap and row_snap:
            snapped += 1

    completeness = snapped / n
    col_score = max(0.0, 1.0 - col_cv)
    row_score = max(0.0, 1.0 - row_cv)

    fit = col_score * row_score * completeness

    params = {
        "cols": len(col_lines),
        "rows": len(row_lines),
        "col_spacing_cv": col_cv,
        "row_spacing_cv": row_cv,
        "completeness": completeness,
        "col_spacing": sum(col_spacings) / len(col_spacings) if col_spacings else 0,
        "row_spacing": sum(row_spacings) / len(row_spacings) if row_spacings else 0,
    }

    return fit, params


# ---------------------------------------------------------------------------
#  Freeform model (fallback)
# ---------------------------------------------------------------------------

def _score_freeform(
    centers: List[Tuple[float, float]],
) -> Tuple[float, Dict[str, Any]]:
    """Freeform spatial cohesion: how clustered are the points?"""
    n = len(centers)
    if n < 2:
        return 0.0, {}

    # Mean distance to centroid
    cx = sum(c[0] for c in centers) / n
    cy = sum(c[1] for c in centers) / n

    dists = [math.sqrt((c[0] - cx) ** 2 + (c[1] - cy) ** 2) for c in centers]
    mean_dist = sum(dists) / len(dists)

    # Normalize by slide diagonal (approximate)
    max_dist = max(dists) if dists else 1
    cohesion = 1.0 - _cv(dists) if _cv(dists) < 1.0 else 0.1

    # Freeform always scores lower than structured models
    fit = cohesion * 0.5

    params = {
        "centroid": (cx, cy),
        "mean_distance": mean_dist,
        "max_distance": max_dist,
        "cohesion": cohesion,
    }

    return fit, params


# ---------------------------------------------------------------------------
#  Additional signals
# ---------------------------------------------------------------------------

def _z_order_correlation(
    elements: List[GenomeElement],
    indices: List[int],
    spatial_order: List[int],
) -> float:
    """How well z-order correlates with spatial order. Returns 0-1."""
    idx_map = {ge.index: ge for ge in elements}
    z_orders = []
    for i in spatial_order:
        ge = idx_map.get(i)
        if ge:
            z_orders.append(ge.z_order)

    if len(z_orders) < 2:
        return 0.0

    # Spearman-like: count concordant pairs
    concordant = 0
    total = 0
    for i in range(len(z_orders)):
        for j in range(i + 1, len(z_orders)):
            total += 1
            if z_orders[i] < z_orders[j]:
                concordant += 1

    return concordant / total if total > 0 else 0.0


def _size_progression(
    elements: List[GenomeElement],
    indices: List[int],
    spatial_order: List[int],
) -> Optional[str]:
    """Detect if sizes follow a monotonic trend along spatial order."""
    idx_map = {ge.index: ge for ge in elements}
    areas = []
    for i in spatial_order:
        ge = idx_map.get(i)
        if ge:
            areas.append(ge.bbox.area)

    if len(areas) < 3:
        return None

    increasing = all(areas[i] <= areas[i + 1] for i in range(len(areas) - 1))
    decreasing = all(areas[i] >= areas[i + 1] for i in range(len(areas) - 1))

    if increasing:
        return "increasing"
    elif decreasing:
        return "decreasing"
    return None


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

_MODELS = [
    ("linear", _score_linear),
    ("radial", _score_radial),
    ("grid", _score_grid),
    ("freeform", _score_freeform),
]


def _discover_for_group(
    elements: List[GenomeElement],
    indices: List[int],
    slide_w: int,
    slide_h: int,
) -> List[SpatialPattern]:
    """Score one group of indices against all spatial models."""
    if len(indices) < 2:
        return []

    pts = _centers(elements, indices)
    if len(pts) < 2:
        return []

    patterns = []
    for model_name, score_fn in _MODELS:
        fit, params = score_fn(pts)
        if fit <= 0:
            continue

        axis = params.get("axis")

        # Compute spatial ordering for additional signals
        if model_name == "linear" and "direction" in params:
            dx, dy = params["direction"]
            idx_map = {ge.index: ge for ge in elements}
            def proj_key(i):
                ge = idx_map.get(i)
                if ge is None:
                    return 0
                cx, cy = ge.bbox.center
                return cx * dx + cy * dy
            spatial_order = sorted(indices, key=proj_key)
        else:
            spatial_order = list(indices)

        # Z-order correlation bonus
        z_corr = _z_order_correlation(elements, indices, spatial_order)
        if z_corr > 0.5:
            fit = min(1.0, fit * (1.0 + (z_corr - 0.5) * 0.2))

        # Size progression info
        size_prog = _size_progression(elements, indices, spatial_order)
        if size_prog:
            params["size_progression"] = size_prog

        params["z_order_correlation"] = z_corr

        # Compute per-member residuals
        residuals = []
        if model_name == "linear" and "direction" in params:
            dx, dy = params["direction"]
            center = params.get("center", (0, 0))
            for pt in pts:
                residuals.append(abs((pt[0] - center[0]) * (-dy) +
                                     (pt[1] - center[1]) * dx))
        elif model_name == "radial" and "mean_radius" in params:
            rc = params.get("center", (0, 0))
            mr = params["mean_radius"]
            for pt in pts:
                r = math.sqrt((pt[0] - rc[0]) ** 2 + (pt[1] - rc[1]) ** 2)
                residuals.append(abs(r - mr))
        else:
            residuals = [0.0] * len(pts)

        patterns.append(SpatialPattern(
            pattern_id=f"sp_{uuid.uuid4().hex[:6]}",
            member_indices=list(indices),
            model=model_name,
            axis=axis,
            fit_score=fit,
            parameters=params,
            residuals=residuals,
        ))

    return patterns


def discover_spatial_patterns(
    elements: List[GenomeElement],
    similarity_groups: List[SimilarityGroup],
    slide_w: int,
    slide_h: int,
) -> List[SpatialPattern]:
    """Step 4: Discover spatial patterns.

    Runs spatial analysis on:
      (a) Each similarity group from Step 3
      (b) All slide elements together (scoped by parent_group_id)

    Returns all discovered patterns sorted by fit_score descending.
    """
    all_patterns: List[SpatialPattern] = []

    # (a) Each similarity group
    for sg in similarity_groups:
        if len(sg.member_indices) < 2:
            continue
        patterns = _discover_for_group(
            elements, sg.member_indices, slide_w, slide_h
        )
        for p in patterns:
            p.parameters["source"] = f"similarity_group:{sg.group_label}"
        all_patterns.extend(patterns)

    # (b) All slide elements, scoped by parent_group_id
    slide_elements = [
        ge for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    ]

    # Group by parent
    by_parent: Dict[Optional[int], List[int]] = defaultdict(list)
    for ge in slide_elements:
        by_parent[ge.parent_group_id].append(ge.index)

    for parent_id, indices in by_parent.items():
        if len(indices) < 3:
            continue
        patterns = _discover_for_group(elements, indices, slide_w, slide_h)
        for p in patterns:
            p.parameters["source"] = f"parent_group:{parent_id}"
        all_patterns.extend(patterns)

    # Deduplicate by member set + model
    seen = set()
    deduped = []
    for p in all_patterns:
        key = (tuple(sorted(p.member_indices)), p.model)
        if key not in seen:
            seen.add(key)
            deduped.append(p)

    deduped.sort(key=lambda p: -p.fit_score)
    return deduped
