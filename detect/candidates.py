"""Rule 2 + 12: Generate candidate groupings from data-derived similarity.

Tries multiple similarity measures — structural fingerprint, area ratio,
aspect ratio, preset geometry, custom path signature. For each measure,
clusters elements and produces candidate groupings.

Also generates composite candidates where multiple spatially proximate
elements form a single stage (e.g., pyramid tiers made of multiple faces).

No hardcoded thresholds. Clustering boundaries are derived from the data
itself (gap analysis, variance decomposition).
"""

from __future__ import annotations

import math
from collections import defaultdict
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

from .types import BBox, CandidateGrouping, ElementRecord


# ---------------------------------------------------------------------------
#  Similarity measures
# ---------------------------------------------------------------------------

def _structural_fingerprint(el: ElementRecord) -> str:
    """Fingerprint based on structural properties.

    Two elements with the same fingerprint have identical structure
    (same preset geom, same child count, same custGeom path signature,
    same text presence).
    """
    m = el.metadata
    parts = [
        m.get('preset_geom', ''),
        str(m.get('child_sp_count', 0)),
        str(m.get('child_grp_count', 0)),
        str(m.get('has_custgeom', False)),
        m.get('path_signature', ''),
        str(m.get('has_text', False)),
    ]
    return '|'.join(parts)


def _area_similarity(a: ElementRecord, b: ElementRecord) -> float:
    """Similarity based on area ratio. 1.0 = identical size, 0.0 = very different."""
    aa, ab = a.bbox.area, b.bbox.area
    if aa <= 0 or ab <= 0:
        return 0.0
    ratio = min(aa, ab) / max(aa, ab)
    return ratio


def _aspect_similarity(a: ElementRecord, b: ElementRecord) -> float:
    """Similarity based on aspect ratio. 1.0 = identical proportions."""
    ar_a, ar_b = a.bbox.aspect_ratio, b.bbox.aspect_ratio
    if ar_a <= 0 or ar_b <= 0:
        return 0.0
    ratio = min(ar_a, ar_b) / max(ar_a, ar_b)
    return ratio


def _combined_similarity(a: ElementRecord, b: ElementRecord) -> float:
    """Multi-signal similarity combining structure, size, and proportions."""
    struct_match = 1.0 if _structural_fingerprint(a) == _structural_fingerprint(b) else 0.0
    area_sim = _area_similarity(a, b)
    aspect_sim = _aspect_similarity(a, b)
    # Weighted combination — structure matters most
    return struct_match * 0.5 + area_sim * 0.3 + aspect_sim * 0.2


# ---------------------------------------------------------------------------
#  Clustering by natural gaps in the data
# ---------------------------------------------------------------------------

def _cluster_by_value(values: List[Tuple[float, int]]) -> List[List[int]]:
    """Cluster sorted (value, index) pairs by finding natural gaps.

    The gap threshold is derived from the data: the median gap between
    consecutive values. Gaps larger than 2× the median start a new cluster.

    Returns list of clusters (each cluster = list of original indices).
    """
    if len(values) < 2:
        return [[idx for _, idx in values]] if values else []

    sorted_vals = sorted(values, key=lambda x: x[0])
    gaps = [sorted_vals[i + 1][0] - sorted_vals[i][0]
            for i in range(len(sorted_vals) - 1)]

    if not gaps or max(gaps) == 0:
        return [[idx for _, idx in sorted_vals]]

    # Data-derived boundary: median gap × 2
    sorted_gaps = sorted(gaps)
    median_gap = sorted_gaps[len(sorted_gaps) // 2]

    # If median is zero (many identical values), use mean of non-zero gaps
    if median_gap == 0:
        non_zero = [g for g in gaps if g > 0]
        median_gap = sum(non_zero) / len(non_zero) if non_zero else 1.0

    boundary = median_gap * 2.0

    clusters: List[List[int]] = [[sorted_vals[0][1]]]
    for i in range(len(gaps)):
        if gaps[i] > boundary:
            clusters.append([])
        clusters[-1].append(sorted_vals[i + 1][1])

    return clusters


def _cluster_by_fingerprint(elements: List[ElementRecord]) -> List[List[int]]:
    """Group elements with identical structural fingerprints."""
    groups: Dict[str, List[int]] = {}
    for el in elements:
        fp = _structural_fingerprint(el)
        groups.setdefault(fp, []).append(el.index)
    return [indices for indices in groups.values() if len(indices) >= 2]


def _cluster_by_area(elements: List[ElementRecord]) -> List[List[int]]:
    """Cluster elements by area using natural gap detection."""
    values = [(el.bbox.area, el.index) for el in elements if el.bbox.area > 0]
    clusters = _cluster_by_value(values)
    return [c for c in clusters if len(c) >= 2]


def _cluster_by_aspect(elements: List[ElementRecord]) -> List[List[int]]:
    """Cluster elements by aspect ratio using natural gap detection."""
    values = [(el.bbox.aspect_ratio, el.index) for el in elements
              if el.bbox.aspect_ratio > 0]
    clusters = _cluster_by_value(values)
    return [c for c in clusters if len(c) >= 2]


def _cluster_by_combined(elements: List[ElementRecord]) -> List[List[int]]:
    """Cluster elements using pairwise combined similarity.

    Build an affinity graph and find connected components where
    similarity exceeds the data-derived threshold.
    """
    n = len(elements)
    if n < 2:
        return []

    # Compute all pairwise similarities
    sims = []
    for i, j in combinations(range(n), 2):
        s = _combined_similarity(elements[i], elements[j])
        sims.append((s, i, j))

    if not sims:
        return []

    # Data-derived threshold: median of all pairwise similarities
    sorted_sims = sorted(s for s, _, _ in sims)
    median_sim = sorted_sims[len(sorted_sims) // 2]

    # Elements connected if similarity > median (top half of pairs)
    # Use union-find to build clusters
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        px, py = find(x), find(y)
        if px != py:
            parent[px] = py

    for s, i, j in sims:
        if s > median_sim:
            union(i, j)

    # Collect clusters
    groups: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(elements[i].index)

    return [indices for indices in groups.values() if len(indices) >= 2]


# ---------------------------------------------------------------------------
#  Composite spatial band clustering
# ---------------------------------------------------------------------------

def _cluster_into_spatial_bands(elements: List[ElementRecord]
                                ) -> List[List[List[int]]]:
    """Group elements into spatial bands along each axis.

    A spatial band is a set of elements that occupy the same region along
    one axis (their projections onto that axis overlap significantly).
    Elements within a band form one composite stage.

    This handles infographics where each visual stage is built from
    multiple shapes (e.g., pyramid tiers made of front+side faces,
    3D objects from multiple polygons).

    Returns a list of band groupings. Each grouping is List[List[int]]
    where each inner list is the element indices forming one composite stage.
    Only returns groupings with >=2 bands of >=2 elements each.
    """
    if len(elements) < 4:
        return []

    results: List[List[List[int]]] = []

    for axis_name, pos_fn, size_fn in [
        ('horizontal', lambda e: e.bbox.center_x, lambda e: e.bbox.cx),
        ('vertical', lambda e: e.bbox.center_y, lambda e: e.bbox.cy),
    ]:
        bands = _band_cluster_along_axis(elements, pos_fn, size_fn)
        if bands is not None:
            results.append(bands)

    return results


def _band_cluster_along_axis(
    elements: List[ElementRecord],
    pos_fn,
    size_fn,
) -> Optional[List[List[int]]]:
    """Cluster elements into bands along one axis by finding structural gaps.

    The key insight: we want the few LARGE gaps that separate visual tiers,
    not the many small gaps between elements within a tier. We find these
    by looking for gaps that are statistical outliers — significantly larger
    than the typical within-band gap.

    Method: Sort gaps, find the largest jump in the gap sequence itself
    (the "gap of gaps"). Everything above that jump is a band boundary.
    This is data-derived (Rule 12) and naturally adapts to any element
    distribution.

    Only returns a result if it produces >=2 bands each with >=2 elements.
    """
    positioned = sorted(
        [(pos_fn(el), el.index, el) for el in elements],
        key=lambda x: x[0],
    )

    if len(positioned) < 4:
        return None

    centers = [p[0] for p in positioned]
    gaps = [centers[i + 1] - centers[i] for i in range(len(centers) - 1)]

    if not gaps or max(gaps) == 0:
        return None

    # Find the natural boundary between "small within-band gaps" and
    # "large between-band gaps" using the largest jump in sorted gaps.
    sorted_gaps = sorted(gaps)

    # Find the biggest relative jump in the sorted gap sequence.
    # This separates the two populations of gaps (within-band vs between-band).
    best_boundary = None
    best_jump = 0.0
    for i in range(len(sorted_gaps) - 1):
        jump = sorted_gaps[i + 1] - sorted_gaps[i]
        if jump > best_jump:
            best_jump = jump
            # Boundary is the midpoint between the two gap populations
            best_boundary = (sorted_gaps[i] + sorted_gaps[i + 1]) / 2.0

    if best_boundary is None or best_boundary <= 0:
        return None

    # Count how many gaps exceed the boundary
    n_splits = sum(1 for g in gaps if g > best_boundary)

    # Need at least 1 split (2 bands) but not too many
    # (if everything is a "large gap", there's no band structure)
    if n_splits < 1 or n_splits >= len(gaps):
        return None

    # Split into bands at large gaps
    bands: List[List[int]] = [[positioned[0][1]]]
    for i in range(len(gaps)):
        if gaps[i] > best_boundary:
            bands.append([])
        bands[-1].append(positioned[i + 1][1])

    # Filter: need >=2 bands with >=2 elements each
    multi_element_bands = [b for b in bands if len(b) >= 2]
    if len(multi_element_bands) < 2:
        return None

    return bands


# ---------------------------------------------------------------------------
#  Candidate generation
# ---------------------------------------------------------------------------

def _make_candidate(stages: List[List[int]], elements: List[ElementRecord],
                    similarity_type: str) -> CandidateGrouping:
    """Create a candidate from a list of stages (each stage = list of element indices).

    Similarity is computed as the mean pairwise combined similarity between
    stage representative elements (first element of each stage).
    """
    el_map = {el.index: el for el in elements}

    # Use first element of each stage as representative for similarity
    reps = []
    for stage in stages:
        for idx in stage:
            if idx in el_map:
                reps.append(el_map[idx])
                break

    if len(reps) < 2:
        sim = 0.0
    else:
        pair_sims = []
        for i, j in combinations(range(len(reps)), 2):
            pair_sims.append(_combined_similarity(reps[i], reps[j]))
        sim = sum(pair_sims) / len(pair_sims) if pair_sims else 0.0

    return CandidateGrouping(
        stage_indices=stages,
        similarity_type=similarity_type,
        similarity_score=sim,
    )


def _make_single_element_candidate(cluster: List[int],
                                   elements: List[ElementRecord],
                                   similarity_type: str) -> CandidateGrouping:
    """Create a candidate where each element index is its own stage."""
    stages = [[idx] for idx in cluster]
    return _make_candidate(stages, elements, similarity_type)


def generate_candidates(elements: List[ElementRecord]) -> List[CandidateGrouping]:
    """Generate all plausible candidate groupings.

    Tries multiple similarity measures per Rule 2. Each produces one or
    more candidate groupings. No filtering — scoring (next step) picks
    the winner.

    Args:
        elements: Flat list of slide-space ElementRecord from flatten step.

    Returns:
        List of CandidateGrouping, each representing a possible stage set.
    """
    # Filter out likely background elements (those that contain most other elements)
    # This is data-derived: an element that contains >50% of all other elements
    # by area overlap is likely a background
    slide_elements = []
    for el in elements:
        if el.bbox.area <= 0:
            continue
        contains_count = sum(
            1 for other in elements
            if other is not el and el.bbox.contains(other.bbox))
        # Data-derived: if it contains more than half the other elements, skip
        if contains_count > len(elements) // 2 and len(elements) > 2:
            continue
        slide_elements.append(el)

    if len(slide_elements) < 2:
        return []

    candidates: List[CandidateGrouping] = []

    # Strategy A: Structural fingerprint clusters
    for cluster in _cluster_by_fingerprint(slide_elements):
        candidates.append(_make_single_element_candidate(cluster, elements, 'structural'))

    # Strategy B: Area-based clusters
    for cluster in _cluster_by_area(slide_elements):
        candidates.append(_make_single_element_candidate(cluster, elements, 'area'))

    # Strategy C: Aspect ratio clusters
    for cluster in _cluster_by_aspect(slide_elements):
        candidates.append(_make_single_element_candidate(cluster, elements, 'aspect'))

    # Strategy D: Combined similarity clusters
    for cluster in _cluster_by_combined(slide_elements):
        candidates.append(_make_single_element_candidate(cluster, elements, 'combined'))

    # Strategy E: Composite spatial band candidates
    # Groups spatially proximate elements into multi-element stages
    for bands in _cluster_into_spatial_bands(slide_elements):
        candidates.append(_make_candidate(bands, elements, 'spatial_band'))

    # Deduplicate candidates with identical stage sets
    seen = set()
    unique: List[CandidateGrouping] = []
    for c in candidates:
        key = tuple(sorted(tuple(sorted(s)) for s in c.stage_indices))
        if key not in seen:
            seen.add(key)
            unique.append(c)

    return unique
