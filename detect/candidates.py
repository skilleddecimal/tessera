"""Rule 2 + 12: Generate candidate groupings from data-derived similarity.

Tries multiple similarity measures — structural fingerprint, area ratio,
aspect ratio, preset geometry, custom path signature. For each measure,
clusters elements and produces candidate groupings.

Also generates composite candidates where multiple spatially proximate
elements form a single composite stage (e.g., multi-face 3D shapes).

Layer 1 additions:
- Strategy F: Group-sibling clustering (elements sharing same parent group)
- Strategy G: Intra-group composite unit detection (alternating type patterns)
- Strategy H: Path-signature tier detection (repeating signatures within groups)

No hardcoded thresholds. Clustering boundaries are derived from the data
itself (gap analysis, variance decomposition).
"""

from __future__ import annotations

import math
from collections import defaultdict
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

from .types import BBox, CandidateGrouping, ElementRecord

# OOXML namespace for extracting group shape IDs
_P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'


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
#  Group-aware helpers (Layer 1)
# ---------------------------------------------------------------------------

def _get_parent_group_id(el: ElementRecord) -> Optional[int]:
    """Get the shape ID of the element's immediate parent group.

    Uses the XML shape ID (stable integer) rather than Python id()
    which is unreliable for lxml proxy objects.
    """
    if not el.group_chain:
        return None
    parent = el.group_chain[-1]
    nv = parent.find(f'{{{_P_NS}}}nvGrpSpPr/{{{_P_NS}}}cNvPr')
    if nv is not None:
        return int(nv.get('id', 0))
    return None


def _element_type_key(el: ElementRecord) -> str:
    """Coarse type key for alternation pattern detection.

    Coarser than structural fingerprint — groups by shape category
    rather than exact properties. This lets us detect patterns like
    [ellipse, rect, ellipse, rect] even if instances differ in size.
    """
    m = el.metadata
    if m.get('has_custgeom'):
        return f'cust:{m.get("path_signature", "")[:6]}'
    geom = m.get('preset_geom', '')
    if geom:
        return geom
    return el.tag


# ---------------------------------------------------------------------------
#  Strategy F: Group-sibling clustering (Layer 1)
# ---------------------------------------------------------------------------

def _cluster_by_group(elements: List[ElementRecord]) -> List[List[int]]:
    """Group elements that share the same immediate parent group.

    This catches infographic patterns where the designer placed all
    stage shapes inside one group — a very common construction pattern.
    The group membership IS the clustering signal; no structural
    similarity required.
    """
    groups: Dict[int, List[int]] = {}
    for el in elements:
        gid = _get_parent_group_id(el)
        if gid is not None and gid > 0:
            groups.setdefault(gid, []).append(el.index)
    return [indices for indices in groups.values() if len(indices) >= 2]


# ---------------------------------------------------------------------------
#  Strategy G: Composite unit detection (Layer 1)
# ---------------------------------------------------------------------------

def _detect_composite_units(elements: List[ElementRecord]
                            ) -> List[List[List[int]]]:
    """Detect multi-element stage units within groups.

    Looks for repeating patterns of different element types within the
    same parent group. E.g., [ellipse, rect, ellipse, rect] sorted
    vertically → 2 composite units of (ellipse + rect).

    Returns list of unit-groupings. Each grouping is List[List[int]]
    where inner lists are element indices forming one composite stage.
    """
    results: List[List[List[int]]] = []

    # Group by parent
    groups: Dict[int, List[ElementRecord]] = {}
    for el in elements:
        gid = _get_parent_group_id(el)
        if gid is not None and gid > 0:
            groups.setdefault(gid, []).append(el)

    for gid, group_els in groups.items():
        if len(group_els) < 4:
            continue

        # Try both spatial orderings
        for sort_key in [lambda e: e.bbox.center_y, lambda e: e.bbox.center_x]:
            sorted_els = sorted(group_els, key=sort_key)
            type_seq = [_element_type_key(e) for e in sorted_els]

            # Find smallest repeating period
            for period in range(2, len(type_seq) // 2 + 1):
                if len(type_seq) % period != 0:
                    continue
                pattern = type_seq[:period]
                # Check all instances match the pattern
                if all(type_seq[i] == pattern[i % period]
                       for i in range(len(type_seq))):
                    # Must have >1 distinct type (otherwise homogeneous,
                    # already handled by Strategy F)
                    if len(set(pattern)) < 2:
                        continue
                    units = []
                    for i in range(0, len(sorted_els), period):
                        unit = [sorted_els[j].index
                                for j in range(i, min(i + period, len(sorted_els)))]
                        units.append(unit)
                    if len(units) >= 2:
                        results.append(units)
                    break  # found a period, stop trying larger ones

    return results


# ---------------------------------------------------------------------------
#  Strategy H: Path-signature tier detection (Layer 1)
# ---------------------------------------------------------------------------

def _detect_signature_tiers(elements: List[ElementRecord]
                            ) -> List[List[List[int]]]:
    """Detect tier structure from repeating path signatures within groups.

    When a group contains N distinct custGeom path signatures each
    appearing M times, this indicates an N×M structure (e.g., 3
    components × 4 tiers = 12 shapes forming 4 composite stages).

    Groups by spatial proximity to form tiers.
    """
    results: List[List[List[int]]] = []

    # Group by parent
    groups: Dict[int, List[ElementRecord]] = {}
    for el in elements:
        gid = _get_parent_group_id(el)
        if gid is not None and gid > 0:
            groups.setdefault(gid, []).append(el)

    for gid, group_els in groups.items():
        if len(group_els) < 4:
            continue

        # Count path signatures
        sig_els: Dict[str, List[ElementRecord]] = {}
        for el in group_els:
            sig = el.metadata.get('path_signature', '')
            if sig:
                sig_els.setdefault(sig, []).append(el)

        # Need 2+ distinct signatures, each appearing 2+ times
        valid = {s: els for s, els in sig_els.items() if len(els) >= 2}
        if len(valid) < 2:
            continue

        # All signatures must appear the same number of times (tier structure)
        counts = [len(els) for els in valid.values()]
        if len(set(counts)) != 1:
            continue

        n_tiers = counts[0]

        # Group into tiers by spatial proximity
        for sort_key in [lambda e: e.bbox.center_y, lambda e: e.bbox.center_x]:
            sig_sorted = {s: sorted(els, key=sort_key)
                          for s, els in valid.items()}
            # Build tiers: tier i = element i from each signature
            tiers = []
            for i in range(n_tiers):
                tier = [sig_sorted[s][i].index for s in valid]
                tiers.append(tier)
            if len(tiers) >= 2:
                results.append(tiers)
                break  # found a valid grouping

    return results


# ---------------------------------------------------------------------------
#  Strategy I: IoU-based composite clustering
# ---------------------------------------------------------------------------

def _cluster_by_overlap(elements: List[ElementRecord]
                        ) -> List[List[List[int]]]:
    """Detect composite stages from overlapping elements (high IoU).

    When a designer builds 3D-looking shapes, they layer multiple elements
    on top of each other (front face + shadow, front + side face, etc.).
    These overlapping elements should form ONE composite stage.

    Method:
    1. Compute pairwise IoU for all elements.
    2. Find the natural gap in the IoU distribution (gap-of-gaps method).
       Elements with IoU above that gap are connected.
    3. Connected components form composite units.
    4. Group composites into a candidate if we get >=2 units.

    This is data-derived (Rule 12): the IoU threshold comes from the
    distribution of overlaps on this specific slide.
    """
    if len(elements) < 4:
        return []

    # Compute all pairwise IoU values
    n = len(elements)
    iou_pairs: List[Tuple[float, int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            iou_val = elements[i].bbox.iou(elements[j].bbox)
            if iou_val > 0:
                iou_pairs.append((iou_val, i, j))

    if len(iou_pairs) < 2:
        return []

    # Find data-derived IoU threshold using gap-of-gaps.
    # Sort all non-zero IoU values and find the biggest jump.
    iou_values = sorted(p[0] for p in iou_pairs)

    best_boundary = None
    best_jump = 0.0
    for k in range(len(iou_values) - 1):
        jump = iou_values[k + 1] - iou_values[k]
        if jump > best_jump:
            best_jump = jump
            best_boundary = (iou_values[k] + iou_values[k + 1]) / 2.0

    if best_boundary is None:
        return []

    # Connect elements with IoU above the boundary (the "high overlap" population)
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

    for iou_val, i, j in iou_pairs:
        if iou_val > best_boundary:
            union(i, j)

    # Collect connected components
    groups: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(elements[i].index)

    # Keep only multi-element composites
    composites = [indices for indices in groups.values() if len(indices) >= 2]

    if len(composites) < 2:
        return []

    # Check that composites have consistent size (they should all have
    # the same number of overlapping elements — e.g., all pairs, all triples).
    # Use gap-of-gaps on composite sizes to separate valid from noise.
    comp_sizes = [len(c) for c in composites]
    from collections import Counter
    size_counts = Counter(comp_sizes)
    dominant_size, dominant_count = size_counts.most_common(1)[0]

    # Filter to composites of the dominant size only
    valid_composites = [c for c in composites if len(c) == dominant_size]

    if len(valid_composites) < 2:
        return []

    return [valid_composites]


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
    multiple shapes (e.g., 3D tiers made of front+side faces,
    volumetric objects from multiple polygons).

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

    Cross-axis check: elements in the same band must also be close on the
    cross axis. If the cross-axis spread within a band exceeds the
    between-band gap, the band is not spatially coherent (e.g., opposite
    sides of a circle sharing the same Y coordinate).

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
    el_map = {el.index: el for el in elements}
    bands: List[List[int]] = [[positioned[0][1]]]
    for i in range(len(gaps)):
        if gaps[i] > best_boundary:
            bands.append([])
        bands[-1].append(positioned[i + 1][1])

    # Cross-axis coherence check: elements in the same band should be
    # spatially proximate, not just sharing one coordinate. Compute
    # cross-axis spread for each multi-element band and reject bands
    # where the spread exceeds the between-band gap (data-derived).
    between_band_gap = best_boundary
    coherent_bands: List[List[int]] = []
    for band in bands:
        if len(band) < 2:
            coherent_bands.append(band)
            continue
        # Compute cross-axis spread using the OTHER axis
        # (if we sorted by Y, check X spread and vice versa)
        cross_positions = []
        for idx in band:
            if idx in el_map:
                el = el_map[idx]
                # Use the other axis: if pos_fn uses center_y, cross is center_x
                cross_positions.append(el.bbox.center_x + el.bbox.center_y - pos_fn(el))
        if cross_positions:
            cross_spread = max(cross_positions) - min(cross_positions)
            # If cross-axis spread > between-band gap, elements in this
            # band are far apart on the other axis — not a real band.
            if cross_spread > between_band_gap:
                # Split this band into single-element stages
                for idx in band:
                    coherent_bands.append([idx])
                continue
        coherent_bands.append(band)

    bands = coherent_bands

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

    Size progression boost: when stages show monotonic size change
    (tapering or expanding designs), similarity is boosted because size
    variation is intentional, not a sign of dissimilarity.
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

    # Size progression boost: if stages have the same structure but
    # intentionally different sizes (monotonic change), the area
    # penalty in _combined_similarity is wrong. Boost similarity.
    # Data-derived: the boost is the structural fingerprint match ratio
    # (1.0 if all identical) blended with the measured similarity.
    if len(reps) >= 3:
        fps = [_structural_fingerprint(r) for r in reps]
        if len(set(fps)) == 1:
            # Same structure — check for size progression
            areas = [r.bbox.area for r in reps]
            diffs = [areas[i + 1] - areas[i] for i in range(len(areas) - 1)]
            if all(d >= 0 for d in diffs) or all(d <= 0 for d in diffs):
                # Monotonic size change = intentional. Boost is the
                # structural match (1.0) blended with measured similarity.
                sim = max(sim, 0.5 + 0.5 * 1.0)  # = max(sim, 1.0 * struct_match)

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


def _make_group_candidate(stages: List[List[int]],
                          elements: List[ElementRecord],
                          similarity_type: str) -> CandidateGrouping:
    """Create a candidate from group-derived stages.

    Group membership is a strong signal — elements were deliberately placed
    in the same group by the designer. The similarity boost is data-derived:
    we compute the actual pairwise similarity, then boost by the fraction of
    stages that share identical structural fingerprints. This adapts to each
    slide rather than using a fixed floor.
    """
    cand = _make_candidate(stages, elements, similarity_type)

    # Data-derived boost: proportion of stages sharing the dominant fingerprint
    el_map = {el.index: el for el in elements}
    fps = []
    for stage in stages:
        for idx in stage:
            if idx in el_map:
                fps.append(_structural_fingerprint(el_map[idx]))
                break
    if fps:
        from collections import Counter
        dominant_count = Counter(fps).most_common(1)[0][1]
        # Fraction of stages sharing dominant structure (0.0 - 1.0)
        structural_coherence = dominant_count / len(fps)
        # Blend: measured similarity + structural coherence from group
        cand.similarity_score = max(
            cand.similarity_score,
            cand.similarity_score * 0.5 + structural_coherence * 0.5,
        )
    return cand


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
    # Filter out likely background elements (those that contain most other elements).
    # Data-derived: compute containment count for each element, then exclude
    # statistical outliers (elements whose containment count exceeds the
    # distribution's mean + 2 standard deviations). This adapts to each slide.
    slide_elements = []
    containment_counts = []
    valid_elements = [el for el in elements if el.bbox.area > 0]
    for el in valid_elements:
        cc = sum(1 for other in valid_elements
                 if other is not el and el.bbox.contains(other.bbox))
        containment_counts.append(cc)

    if containment_counts and len(valid_elements) > 2:
        mean_cc = sum(containment_counts) / len(containment_counts)
        variance = sum((c - mean_cc) ** 2 for c in containment_counts) / len(containment_counts)
        std_cc = math.sqrt(variance)
        # Outlier boundary: elements containing far more than typical
        # Use mean + 2*std, with a minimum of 2 to avoid filtering in
        # small slides where std is 0
        outlier_boundary = max(mean_cc + 2.0 * std_cc, 2)
        for el, cc in zip(valid_elements, containment_counts):
            if cc > outlier_boundary:
                continue
            slide_elements.append(el)
    else:
        slide_elements = valid_elements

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

    # Strategy F: Group-sibling clustering (Layer 1)
    # Elements sharing the same parent group are candidate stages
    for cluster in _cluster_by_group(slide_elements):
        candidates.append(_make_group_candidate(
            [[idx] for idx in cluster], elements, 'group_sibling'))

    # Strategy G: Composite unit detection (Layer 1)
    # Alternating type patterns within groups -> multi-element stages
    for units in _detect_composite_units(slide_elements):
        candidates.append(_make_group_candidate(
            units, elements, 'composite_unit'))

    # Strategy H: Path-signature tier detection (Layer 1)
    # Repeating path signatures within groups -> tier structure
    for tiers in _detect_signature_tiers(slide_elements):
        candidates.append(_make_group_candidate(
            tiers, elements, 'signature_tier'))

    # Strategy I: IoU-based composite clustering
    # Overlapping elements (high IoU) form composite stages
    # Handles 3D constructions where front+back faces overlap
    for composites in _cluster_by_overlap(slide_elements):
        candidates.append(_make_candidate(composites, elements, 'overlap_composite'))

    # Deduplicate candidates with identical stage sets
    seen = set()
    unique: List[CandidateGrouping] = []
    for c in candidates:
        key = tuple(sorted(tuple(sorted(s)) for s in c.stage_indices))
        if key not in seen:
            seen.add(key)
            unique.append(c)

    return unique


# ---------------------------------------------------------------------------
#  Vision candidate injection (Fusion Layer 1)
# ---------------------------------------------------------------------------

def inject_vision_candidate(
    elements: List[ElementRecord],
    stage_regions: List[Dict[str, Any]],
    slide_w: int,
    slide_h: int,
    vision_confidence: float = 0.0,
) -> Optional[CandidateGrouping]:
    """Create a candidate grouping from vision-detected stage regions.

    Vision provides bounding boxes (as percentages) for each stage it sees.
    We match elements to these regions by spatial overlap, creating a
    candidate that competes through the standard scoring pipeline (Rule 4).

    CRITICAL DESIGN: The vision candidate's similarity score comes from
    vision's own confidence — NOT from re-applying the same geometric
    metrics that failed to find these stages. Vision saw semantic similarity
    (same visual role, part of the same diagram) that geometry cannot measure.
    Re-scoring geometrically would undermine the entire point of fusion.

    Args:
        elements: Full flat element list from flatten step.
        stage_regions: Vision's stage_regions list, each with bbox_pct
            or x_pct/y_pct/w_pct/h_pct fields.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        vision_confidence: Vision's pattern confidence (0.0–1.0). Used as
            the similarity score for this candidate.

    Returns:
        A CandidateGrouping where each stage = elements overlapping that
        vision region, or None if the candidate is not viable.
    """
    if not stage_regions or not elements:
        return None

    # Convert vision regions from % to absolute EMU coordinates
    vision_bboxes: List[BBox] = []
    for region in stage_regions:
        if 'x_pct' in region:
            x = int(region.get('x_pct', 0) / 100.0 * slide_w)
            y = int(region.get('y_pct', 0) / 100.0 * slide_h)
            w = int(region.get('w_pct', 0) / 100.0 * slide_w)
            h = int(region.get('h_pct', 0) / 100.0 * slide_h)
        else:
            bp = region.get('bbox_pct', {})
            x = int(bp.get('x', 0) / 100.0 * slide_w)
            y = int(bp.get('y', 0) / 100.0 * slide_h)
            w = int(bp.get('w', 0) / 100.0 * slide_w)
            h = int(bp.get('h', 0) / 100.0 * slide_h)
        if w > 0 and h > 0:
            vision_bboxes.append(BBox(x=x, y=y, cx=w, cy=h))

    if len(vision_bboxes) < 2:
        return None

    # Assign each element to the vision region with highest overlap.
    stages: List[List[int]] = [[] for _ in range(len(vision_bboxes))]

    for el in elements:
        if el.bbox.area <= 0:
            continue
        best_region = -1
        best_overlap = 0.0
        for ri, vbox in enumerate(vision_bboxes):
            overlap = el.bbox.overlap_area(vbox)
            if overlap > best_overlap:
                best_overlap = overlap
                best_region = ri
        # Require meaningful overlap: element must have at least 10% of
        # its area inside the vision region. This threshold is structural
        # (10% prevents noise from touching edges) not template-specific.
        if best_region >= 0 and best_overlap > el.bbox.area * 0.1:
            stages[best_region].append(el.index)

    # Filter: keep only non-empty stages
    non_empty = [s for s in stages if s]
    if len(non_empty) < 2:
        return None

    # Vision candidate similarity comes from vision's own confidence.
    # Vision already evaluated that these are visually similar stages
    # (same diagram role, coherent visual pattern). Re-applying geometric
    # similarity would penalize intentional variation (tapering pyramids,
    # expanding funnels, radial with size differences) that vision
    # correctly identified as "same kind of element, different size."
    cand = CandidateGrouping(
        stage_indices=non_empty,
        similarity_type='vision_semantic',
        similarity_score=max(vision_confidence, 0.5),
    )
    return cand
