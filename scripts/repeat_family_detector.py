#!/usr/bin/env python3
"""
Repeat Family Detector - Detect multiple coupled element sets on a slide.

Given a slide's spTree, clusters ALL elements by structural similarity,
determines the consensus stage count N, and tags each cluster as:
  - Repeat Family (count matches N, N-1, 2N, etc.) with a multiplier
  - Fixed (count doesn't match N — copy unchanged)

Architecture:
  - Works alongside find_repeating_structure() which finds the PRIMARY family
  - This module finds ALL families (primary + companions)
  - Each family gets its own LayoutDescriptor for independent learn/generate
"""

from copy import deepcopy
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Any

from lxml import etree

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}


# ---------------------------------------------------------------------------
# Element signature — structural fingerprint for clustering
# ---------------------------------------------------------------------------

@dataclass
class ElementSignature:
    """Structural fingerprint of an element for similarity clustering."""
    tag: str               # 'grpSp', 'sp', 'cxnSp', 'pic'
    n_children_grp: int    # count of grpSp children
    n_children_sp: int     # count of sp children
    n_children_cxn: int    # count of cxnSp children
    n_children_pic: int    # count of pic children
    approx_cx: int         # width rounded to nearest 50000 EMU (~0.55 inch)
    approx_cy: int         # height rounded to nearest 50000 EMU
    prst_geom: str         # preset geometry type (rect, roundRect, etc.)

    def similarity_key(self) -> tuple:
        """Key for exact-match clustering."""
        return (self.tag, self.n_children_grp, self.n_children_sp,
                self.n_children_cxn, self.n_children_pic,
                self.approx_cx, self.approx_cy, self.prst_geom)

    def loose_key(self) -> tuple:
        """Key for loose clustering (ignores size)."""
        return (self.tag, self.n_children_grp, self.n_children_sp,
                self.n_children_cxn, self.n_children_pic, self.prst_geom)

    def mid_key(self) -> tuple:
        """Key for mid-level clustering: structure + size class.

        Uses coarse size buckets (150000 EMU ~ 1.6 inch) so that groups
        with slightly different sizes cluster together (taper), but
        structurally identical groups with very different sizes (callouts
        vs. icons) stay separate.
        """
        size_bucket = 150000
        coarse_cx = round(self.approx_cx / size_bucket) * size_bucket
        coarse_cy = round(self.approx_cy / size_bucket) * size_bucket
        return (self.tag, self.n_children_grp, self.n_children_sp,
                self.n_children_cxn, self.n_children_pic,
                coarse_cx, coarse_cy, self.prst_geom)


def _round_emu(val: int, bucket: int = 50000) -> int:
    """Round EMU value to nearest bucket for approximate size matching."""
    return round(val / bucket) * bucket


def _get_prst_geom(el) -> str:
    """Extract preset geometry type from a shape element."""
    A = NS['a']
    P = NS['p']
    sp_pr = el.find('{%s}spPr' % P)
    if sp_pr is None:
        sp_pr = el.find('{%s}spPr' % A)
    if sp_pr is None:
        # Try inside grpSpPr
        return ""
    prst = sp_pr.find('{%s}prstGeom' % A)
    if prst is not None:
        return prst.get('prst', '')
    # Check for custom geometry
    cust = sp_pr.find('{%s}custGeom' % A)
    if cust is not None:
        return '__custom'
    return ''


def _read_element_xfrm(el) -> Optional[Dict]:
    """Read transform from any element type."""
    A = NS['a']
    P = NS['p']

    # Try grpSp transform
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (A, A))
    if xfrm is None:
        return None

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is None or ext is None:
        return None

    return {
        'x': int(off.get('x', 0)),
        'y': int(off.get('y', 0)),
        'cx': int(ext.get('cx', 0)),
        'cy': int(ext.get('cy', 0)),
    }


def compute_signature(el) -> Optional[ElementSignature]:
    """Compute structural signature for an element."""
    P = NS['p']
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag

    if tag in ('nvGrpSpPr', 'grpSpPr', 'nvSpPr', 'spPr', 'extLst'):
        return None  # Skip metadata elements

    xf = _read_element_xfrm(el)
    if xf is None:
        return None

    n_grp = len(el.findall('{%s}grpSp' % P))
    n_sp = len(el.findall('{%s}sp' % P))
    n_cxn = len(el.findall('{%s}cxnSp' % P))
    n_pic = len(el.findall('{%s}pic' % P))
    prst = _get_prst_geom(el) if tag == 'sp' else ''

    return ElementSignature(
        tag=tag,
        n_children_grp=n_grp,
        n_children_sp=n_sp,
        n_children_cxn=n_cxn,
        n_children_pic=n_pic,
        approx_cx=_round_emu(xf['cx']),
        approx_cy=_round_emu(xf['cy']),
        prst_geom=prst,
    )


# ---------------------------------------------------------------------------
# Repeat Family data structures
# ---------------------------------------------------------------------------

@dataclass
class RepeatFamily:
    """A set of structurally similar elements that scale together."""
    family_id: int
    signature: ElementSignature
    elements: list = field(default_factory=list)     # lxml elements
    positions: list = field(default_factory=list)     # list of {x, y, cx, cy}
    count: int = 0
    multiplier: float = 1.0    # relative to consensus N (1.0 = N, 0.5 = N/2, etc.)
    relationship: str = "1:1"  # "1:1", "N-1", "2N", "fixed"
    is_primary: bool = False   # True if this is the main stage family


@dataclass
class SlideAnalysis:
    """Complete analysis of all repeat families on a slide."""
    consensus_n: int = 0                     # Detected stage count
    families: List[RepeatFamily] = field(default_factory=list)
    fixed_elements: list = field(default_factory=list)  # Non-repeating elements
    primary_family_id: int = -1


# ---------------------------------------------------------------------------
# Core detection algorithm
# ---------------------------------------------------------------------------

def _collect_top_level_elements(sp_tree) -> List[Tuple[Any, Optional[ElementSignature], Dict]]:
    """Collect all meaningful top-level elements from spTree with signatures."""
    results = []
    P = NS['p']

    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue

        sig = compute_signature(el)
        xf = _read_element_xfrm(el)
        if xf is None:
            xf = {'x': 0, 'y': 0, 'cx': 0, 'cy': 0}

        results.append((el, sig, xf))

    return results


def _cluster_smart(elements: List[Tuple]) -> Dict[tuple, List[int]]:
    """Cluster elements using type-appropriate matching.

    Groups (grpSp) use MID keys (structure + coarse size class) because:
    - Stage groups taper in size but share child structure → need loose size
    - Different-role groups may share child signature but differ in size
      (callout boxes vs icon circles) → need some size discrimination
    Shapes (sp) and others use EXACT keys (same-size = same role).

    If mid-level clustering for groups produces only singletons for a
    signature, falls back to loose key (full size independence).

    Returns:
        Dict mapping cluster key -> list of indices into elements
    """
    # First pass: groups with mid key, shapes with exact key
    clusters = {}
    group_loose_fallback = {}  # loose_key -> [indices] for groups

    for idx, (el, sig, xf) in enumerate(elements):
        if sig is None:
            continue
        if sig.tag in ('grpSp',):
            key = ('mid',) + sig.mid_key()
            # Also track loose key for fallback
            lk = ('loose',) + sig.loose_key()
            if lk not in group_loose_fallback:
                group_loose_fallback[lk] = []
            group_loose_fallback[lk].append(idx)
        else:
            key = ('exact',) + sig.similarity_key()
        if key not in clusters:
            clusters[key] = []
        clusters[key].append(idx)

    # Second pass: merge singleton mid-key groups into loose clusters
    # if the loose cluster has >= 2 members
    mid_singletons = {k: v for k, v in clusters.items()
                      if k[0] == 'mid' and len(v) == 1}
    if mid_singletons:
        for lk, indices in group_loose_fallback.items():
            if len(indices) >= 2:
                # Check if any of these are mid-key singletons
                singleton_indices = set()
                for mk, mv in mid_singletons.items():
                    if mv[0] in indices:
                        singleton_indices.add(mv[0])
                if len(singleton_indices) >= 2:
                    # Promote to loose cluster: remove mid singletons, add loose
                    for mk in list(mid_singletons.keys()):
                        if clusters[mk][0] in indices:
                            del clusters[mk]
                    clusters[lk] = indices

    return clusters


def _determine_consensus(clusters: Dict[tuple, List[int]],
                         min_family_size: int = 2) -> int:
    """Determine consensus stage count N from cluster sizes.

    Strategy:
    1. Count frequency of each cluster size (how many clusters have that size)
    2. Score = frequency * size — this ensures a single large cluster (e.g., 5)
       can outweigh many small clusters (e.g., five 2-element clusters)
    3. On score ties, prefer the LARGER N

    This balances "many families of the same size" (pure frequency) with
    "one large family" (the stage count itself is the signal).
    """
    from collections import Counter

    # Filter to clusters with enough members
    sizes = [len(indices) for indices in clusters.values() if len(indices) >= min_family_size]

    if not sizes:
        return 0

    # Count frequency of each cluster size
    size_counts = Counter(sizes)

    # Score each size: frequency * size
    scored = [(size, freq, freq * size) for size, freq in size_counts.items()]
    max_score = max(s[2] for s in scored)

    # Among all sizes with the highest score, pick the largest
    candidates = [size for size, freq, score in scored if score == max_score]
    return max(candidates)


def _classify_relationship(count: int, n: int) -> Tuple[str, float]:
    """Classify a cluster's relationship to consensus N.

    Returns (relationship_str, multiplier).
    """
    if n <= 0:
        return "fixed", 0.0

    if count == n:
        return "1:1", 1.0
    elif count == n - 1:
        return "N-1", 1.0  # generates target_count - 1
    elif count == n + 1:
        return "N+1", 1.0  # generates target_count + 1
    elif count == 2 * n:
        return "2N", 2.0
    elif count == 2 * n - 1:
        return "2N-1", 2.0
    elif n >= 2 and count == n // 2:
        return "N/2", 0.5
    else:
        return "fixed", 0.0


def detect_families(sp_tree, verbose: bool = False,
                    override_n: int = 0) -> SlideAnalysis:
    """Detect all repeat families on a slide.

    Algorithm:
    1. Collect all top-level elements and compute signatures
    2. Cluster by structural similarity (exact match first, loose fallback)
    3. Determine consensus N from cluster sizes (or use override_n)
    4. Classify each cluster as a repeat family or fixed

    Args:
        sp_tree: The slide's spTree XML element
        verbose: Print debug info
        override_n: If > 0, use this as the consensus stage count instead of
                    auto-detecting. Useful when the layout descriptor has already
                    determined the correct stage count from structural analysis.

    Returns:
        SlideAnalysis with all detected families
    """
    analysis = SlideAnalysis()

    # Step 1: Collect elements
    elements = _collect_top_level_elements(sp_tree)
    if verbose:
        print(f"\n=== Repeat Family Detection ===")
        print(f"  Total top-level elements: {len(elements)}")

    if not elements:
        return analysis

    # Step 2: Smart clustering — loose for groups, exact for shapes
    clusters = _cluster_smart(elements)

    if verbose:
        print(f"  Clusters: {len(clusters)}")
        for key, indices in sorted(clusters.items(), key=lambda x: -len(x[1])):
            sig = elements[indices[0]][1]
            tag = sig.tag if sig else '?'
            mode = key[0]  # 'loose' or 'exact'
            print(f"    {tag} x{len(indices)} [{mode}] — {key[1:]}")

    # Step 3: Consensus N
    if override_n > 0:
        analysis.consensus_n = override_n
        if verbose:
            print(f"  Consensus N: {analysis.consensus_n} (override from layout descriptor)")
    else:
        analysis.consensus_n = _determine_consensus(clusters)
        if verbose:
            print(f"  Consensus N: {analysis.consensus_n}")

    if analysis.consensus_n == 0:
        # No repeating structure found — everything is fixed
        analysis.fixed_elements = [el for el, sig, xf in elements]
        return analysis

    # Step 4: Classify clusters into families
    family_id = 0
    assigned_indices = set()
    primary_size = 0

    for key, indices in sorted(clusters.items(), key=lambda x: -len(x[1])):
        count = len(indices)
        if count < 2:
            continue

        relationship, multiplier = _classify_relationship(count, analysis.consensus_n)

        if relationship == "fixed":
            # Cluster count doesn't match any known relationship to N
            # Still add elements to fixed list
            for idx in indices:
                analysis.fixed_elements.append(elements[idx][0])
                assigned_indices.add(idx)
            continue

        sig = elements[indices[0]][1]
        family = RepeatFamily(
            family_id=family_id,
            signature=sig,
            elements=[elements[idx][0] for idx in indices],
            positions=[elements[idx][2] for idx in indices],
            count=count,
            multiplier=multiplier,
            relationship=relationship,
        )

        # Primary family = the one with count == N and largest elements
        if count == analysis.consensus_n and count > primary_size:
            # Compute total area to pick the most prominent family
            total_area = sum(p['cx'] * p['cy'] for p in family.positions)
            if family_id == 0 or total_area > primary_size:
                if analysis.primary_family_id >= 0:
                    # Demote previous primary
                    analysis.families[analysis.primary_family_id].is_primary = False
                family.is_primary = True
                analysis.primary_family_id = family_id
                primary_size = total_area

        analysis.families.append(family)
        for idx in indices:
            assigned_indices.add(idx)
        family_id += 1

        if verbose:
            print(f"  Family {family.family_id}: {sig.tag} x{count} "
                  f"({relationship}, mult={multiplier})"
                  f"{' [PRIMARY]' if family.is_primary else ''}")

    # Unassigned singletons go to fixed
    for idx, (el, sig, xf) in enumerate(elements):
        if idx not in assigned_indices:
            analysis.fixed_elements.append(el)

    if verbose:
        print(f"  Fixed elements: {len(analysis.fixed_elements)}")
        print(f"  Total families: {len(analysis.families)}")

    return analysis


def compute_family_target_count(family: RepeatFamily, target_n: int) -> int:
    """Compute how many elements a family should have for target stage count N."""
    rel = family.relationship
    if rel == "1:1":
        return target_n
    elif rel == "N-1":
        return max(0, target_n - 1)
    elif rel == "N+1":
        return target_n + 1
    elif rel == "2N":
        return 2 * target_n
    elif rel == "2N-1":
        return max(0, 2 * target_n - 1)
    elif rel == "N/2":
        return max(1, target_n // 2)
    else:
        return family.count  # fixed — keep original count


# ---------------------------------------------------------------------------
# Companion family scaling
# ---------------------------------------------------------------------------

def _sort_positions_by_axis(positions: List[Dict]) -> Tuple[str, List[int]]:
    """Determine axis and return sorted indices for a family's positions.

    Returns (axis, sorted_indices) where axis is 'horizontal' or 'vertical'.
    """
    if len(positions) < 2:
        return 'horizontal', list(range(len(positions)))

    xs = [p['x'] for p in positions]
    ys = [p['y'] for p in positions]
    x_spread = max(xs) - min(xs)
    y_spread = max(ys) - min(ys)

    if x_spread >= y_spread:
        # Sort by x ascending
        indices = sorted(range(len(positions)), key=lambda i: positions[i]['x'])
        return 'horizontal', indices
    else:
        # Sort by y ascending
        indices = sorted(range(len(positions)), key=lambda i: positions[i]['y'])
        return 'vertical', indices


def extract_stage_positions(group_el) -> List[Dict]:
    """Extract child unit positions from a wrapper group element.

    Returns list of {x, y, cx, cy, midx, midy} dicts sorted by primary axis.
    """
    A = NS['a']
    P = NS['p']
    positions = []

    for child in group_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue

        xfrm = child.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
        if xfrm is None:
            xfrm = child.find('{%s}spPr/{%s}xfrm' % (P, A))
        if xfrm is None:
            xfrm = child.find('{%s}spPr/{%s}xfrm' % (A, A))
        if xfrm is None:
            continue

        off = xfrm.find('{%s}off' % A)
        ext = xfrm.find('{%s}ext' % A)
        if off is None or ext is None:
            continue

        x = int(off.get('x', 0))
        y = int(off.get('y', 0))
        cx = int(ext.get('cx', 0))
        cy = int(ext.get('cy', 0))
        positions.append({
            'x': x, 'y': y, 'cx': cx, 'cy': cy,
            'midx': x + cx // 2, 'midy': y + cy // 2,
        })

    return positions


def scale_companion_family(family: RepeatFamily, target_count: int,
                           source_stage_pos: List[Dict] = None,
                           target_stage_pos: List[Dict] = None,
                           verbose: bool = False) -> List:
    """Generate scaled elements for a companion family.

    If source_stage_pos and target_stage_pos are provided, companions are
    anchored to primary stage positions (computing offsets from source stages
    and applying them to target stages). Otherwise falls back to basic
    position interpolation.

    Args:
        family: The companion RepeatFamily
        target_count: How many elements to produce
        source_stage_pos: List of source stage {x,y,cx,cy,midx,midy} dicts
        target_stage_pos: List of target stage {x,y,cx,cy,midx,midy} dicts
        verbose: Print debug info

    Returns:
        List of lxml elements for the generated companions
    """
    source = family.elements
    positions = family.positions
    M = len(source)

    if M == 0 or target_count == 0:
        return []

    # Sort companions by spatial axis
    axis, sorted_idx = _sort_positions_by_axis(positions)
    sorted_pos = [positions[i] for i in sorted_idx]
    sorted_els = [source[i] for i in sorted_idx]

    if verbose:
        print(f"    Companion family: {M} -> {target_count} ({axis})")

    # --- Stage-anchored positioning ---
    if (source_stage_pos is not None and target_stage_pos is not None
            and len(source_stage_pos) >= 2 and len(target_stage_pos) >= 1):
        return _scale_anchored(
            sorted_pos, sorted_els, target_count, axis,
            source_stage_pos, target_stage_pos, verbose
        )

    # --- Fallback: basic interpolation ---
    target_positions = _interpolate_positions(sorted_pos, target_count, axis)

    results = []
    for i, tp in enumerate(target_positions):
        src_idx = _pick_source_idx(i, target_count, M)
        new_el = deepcopy(sorted_els[src_idx])
        _set_element_position(new_el, tp['x'], tp['y'], tp['cx'], tp['cy'])
        results.append(new_el)

    return results


def _pick_source_idx(i: int, target_count: int, source_count: int) -> int:
    """Pick which source element to clone for target index i."""
    if target_count <= source_count:
        if target_count == 1:
            return 0
        return round(i * (source_count - 1) / (target_count - 1))
    return min(i, source_count - 1)


def _scale_anchored(sorted_pos, sorted_els, target_count, companion_axis,
                    source_stage_pos, target_stage_pos, verbose):
    """Position companions anchored to primary stage positions.

    Determines the stage progression axis from stage positions (not companion
    positions, which may alternate left/right). Matches each companion to its
    closest source stage, computes the offset, and applies to target stages.

    Supports 2D grid layouts (e.g. circular templates with 2x2 card grids)
    by using Euclidean distance matching when both axes have significant spread.
    """
    M = len(sorted_pos)

    # Determine axis from STAGE positions (not companions, which may alternate)
    is_grid = False
    if len(source_stage_pos) >= 2:
        stage_xs = [s['x'] for s in source_stage_pos]
        stage_ys = [s['y'] for s in source_stage_pos]
        stage_x_spread = max(stage_xs) - min(stage_xs)
        stage_y_spread = max(stage_ys) - min(stage_ys)
        # Grid detection: stages form a 2D grid (e.g. 2×2, 2×3).
        # A true grid has N stages filling rows×cols positions, so
        # (distinct_x_groups × distinct_y_groups) should be close to N.
        # A funnel has N distinct Y positions but gradually tapering X
        # (3 x-groups × 4 y-groups = 12 >> 4 stages = NOT a grid).
        N_stages = len(source_stage_pos)
        def _count_distinct(vals, tolerance_frac=0.05):
            if not vals:
                return 0
            spread = max(vals) - min(vals)
            tol = spread * tolerance_frac if spread > 0 else 1
            sorted_v = sorted(vals)
            groups = 1
            for k in range(1, len(sorted_v)):
                if sorted_v[k] - sorted_v[k - 1] > tol:
                    groups += 1
            return groups
        n_x_groups = _count_distinct(stage_xs)
        n_y_groups = _count_distinct(stage_ys)
        grid_cells = n_x_groups * n_y_groups
        if (n_x_groups >= 2 and n_y_groups >= 2
                and grid_cells <= N_stages * 1.5):
            is_grid = True
        stage_axis = 'horizontal' if stage_x_spread >= stage_y_spread else 'vertical'
    else:
        stage_axis = companion_axis

    if verbose and is_grid:
        print(f"    Grid layout detected for companion anchoring (2D matching)")

    # --- 2D grid mode: match by Euclidean distance ---
    if is_grid:
        return _scale_anchored_2d(sorted_pos, sorted_els, target_count,
                                  source_stage_pos, target_stage_pos, verbose)

    pk = 'y' if stage_axis == 'vertical' else 'x'
    mpk = 'midy' if stage_axis == 'vertical' else 'midx'

    # Sort stages by primary axis
    src_stages = sorted(source_stage_pos, key=lambda s: s.get(pk, 0))
    tgt_stages = sorted(target_stage_pos, key=lambda s: s.get(pk, 0))

    # Sort companions by Y (for vertical stages) to match stage ordering
    comp_sorted_idx = sorted(range(M), key=lambda i: sorted_pos[i][pk])
    comp_by_stage = [sorted_pos[comp_sorted_idx[i]] for i in range(M)]
    els_by_stage = [sorted_els[comp_sorted_idx[i]] for i in range(M)]

    # Compute offsets: match each companion to closest source stage
    offsets = []
    for i, cp in enumerate(comp_by_stage):
        comp_mid = cp[pk] + cp['cy' if stage_axis == 'vertical' else 'cx'] // 2
        best_j = 0
        best_dist = abs(comp_mid - src_stages[0].get(mpk, 0))
        for j, sp in enumerate(src_stages):
            d = abs(comp_mid - sp.get(mpk, 0))
            if d < best_dist:
                best_dist = d
                best_j = j
        off_x = cp['x'] - src_stages[best_j]['x']
        off_y = cp['y'] - src_stages[best_j]['y']
        offsets.append({
            'stage_idx': best_j,
            'off_x': off_x,
            'off_y': off_y,
            'cx': cp['cx'],
            'cy': cp['cy'],
        })

    # Detect alternating left/right pattern (common in funnels)
    # Check if companions paired with consecutive stages alternate X sides
    has_alternating = False
    if M >= 2:
        # Use stage-sorted order to check alternation
        x_vals = [comp_by_stage[i]['x'] for i in range(M)]
        x_center = sum(x_vals) / M
        sides = ['L' if x < x_center else 'R' for x in x_vals]
        if all(sides[i] != sides[i + 1] for i in range(len(sides) - 1)):
            has_alternating = True

    # Generate target companions
    results = []
    N_tgt = len(tgt_stages)

    for i in range(target_count):
        # Map target index to stage index (1:1 when counts match)
        if N_tgt == 0:
            stage_idx = 0
        elif target_count == N_tgt:
            stage_idx = i
        else:
            stage_idx = min(round(i * (N_tgt - 1) / max(1, target_count - 1)),
                            N_tgt - 1)

        # Pick source companion to clone
        src_idx = _pick_source_idx(i, target_count, M)
        new_el = deepcopy(els_by_stage[src_idx])

        tgt_stage = tgt_stages[stage_idx]

        if has_alternating and M >= 2:
            # Use alternating offsets: even indices use first pattern,
            # odd indices use second pattern
            ref_idx = 0 if (i % 2 == 0) else min(1, M - 1)
            ref_off = offsets[ref_idx]
            new_x = tgt_stage['x'] + ref_off['off_x']
            new_y = tgt_stage['y'] + ref_off['off_y']
            cx, cy = ref_off['cx'], ref_off['cy']
        else:
            off = offsets[src_idx]
            new_x = tgt_stage['x'] + off['off_x']
            new_y = tgt_stage['y'] + off['off_y']
            cx, cy = off['cx'], off['cy']

        _set_element_position(new_el, new_x, new_y, cx, cy)
        results.append(new_el)

    return results


def _scale_anchored_2d(sorted_pos, sorted_els, target_count,
                       source_stage_pos, target_stage_pos, verbose):
    """2D grid-aware companion anchoring for circular/grid layouts.

    Uses Euclidean distance to match each companion to its nearest source
    stage, computes (dx, dy) offset, then applies the same offset relative
    to the corresponding target stage.
    """
    import math
    M = len(sorted_pos)

    def _midpoint(p):
        return (p['x'] + p['cx'] // 2, p['y'] + p['cy'] // 2)

    # Match each companion to nearest source stage by 2D distance
    offsets = []
    for i in range(M):
        cp = sorted_pos[i]
        cmx, cmy = _midpoint(cp)
        best_j = 0
        best_dist = float('inf')
        for j, sp in enumerate(source_stage_pos):
            smx = sp.get('midx', sp['x'] + sp['cx'] // 2)
            smy = sp.get('midy', sp['y'] + sp['cy'] // 2)
            d = math.hypot(cmx - smx, cmy - smy)
            if d < best_dist:
                best_dist = d
                best_j = j
        offsets.append({
            'stage_idx': best_j,
            'off_x': cp['x'] - source_stage_pos[best_j]['x'],
            'off_y': cp['y'] - source_stage_pos[best_j]['y'],
            'cx': cp['cx'],
            'cy': cp['cy'],
        })

    if verbose:
        stage_map = {}
        for i, o in enumerate(offsets):
            stage_map.setdefault(o['stage_idx'], []).append(i)
        print(f"    2D companion->stage mapping: {stage_map}")

    # Build spatial ordering of source stages using angle from centroid
    def _angle_order(stage_list):
        if len(stage_list) <= 1:
            return list(range(len(stage_list)))
        cx_avg = sum(s.get('midx', s['x'] + s['cx'] // 2)
                     for s in stage_list) / len(stage_list)
        cy_avg = sum(s.get('midy', s['y'] + s['cy'] // 2)
                     for s in stage_list) / len(stage_list)
        angles = []
        for idx, s in enumerate(stage_list):
            sx = s.get('midx', s['x'] + s['cx'] // 2) - cx_avg
            sy = s.get('midy', s['y'] + s['cy'] // 2) - cy_avg
            angles.append((math.atan2(sy, sx), idx))
        angles.sort()
        return [idx for _, idx in angles]

    src_order = _angle_order(source_stage_pos)
    tgt_order = _angle_order(target_stage_pos)
    N_src = len(source_stage_pos)
    N_tgt = len(target_stage_pos)

    # Build source stage index -> target stage index mapping
    src_to_tgt = {}
    for k in range(N_src):
        if N_tgt == N_src:
            tgt_k = k
        else:
            tgt_k = min(round(k * (N_tgt - 1) / max(1, N_src - 1)), N_tgt - 1)
        src_to_tgt[src_order[k]] = tgt_order[tgt_k]

    # Generate target companions
    results = []
    for i in range(target_count):
        src_idx = _pick_source_idx(i, target_count, M)
        new_el = deepcopy(sorted_els[src_idx])

        off = offsets[src_idx]
        src_stage_j = off['stage_idx']

        # Map source stage to target stage
        tgt_stage_j = src_to_tgt.get(src_stage_j, 0)
        tgt_stage = target_stage_pos[tgt_stage_j]

        new_x = tgt_stage['x'] + off['off_x']
        new_y = tgt_stage['y'] + off['off_y']

        _set_element_position(new_el, new_x, new_y, off['cx'], off['cy'])
        results.append(new_el)

    return results


def _interpolate_positions(sorted_pos: List[Dict], target_count: int,
                           axis: str) -> List[Dict]:
    """Interpolate/extrapolate positions for target count."""
    M = len(sorted_pos)

    if target_count == M:
        return [dict(p) for p in sorted_pos]

    if target_count == 1:
        # Use the center position
        mid = sorted_pos[M // 2]
        return [dict(mid)]

    if target_count <= M:
        # Subtractive: evenly sample
        indices = [round(i * (M - 1) / (target_count - 1)) for i in range(target_count)]
        return [dict(sorted_pos[j]) for j in indices]

    # Additive: compute spacing from source, then extend
    targets = [dict(p) for p in sorted_pos]

    if M >= 2:
        pk = 'x' if axis == 'horizontal' else 'y'
        sk = 'cx' if axis == 'horizontal' else 'cy'

        # Average step along primary axis
        steps = [sorted_pos[i+1][pk] - sorted_pos[i][pk] for i in range(M - 1)]
        avg_step = sum(steps) / len(steps)

        # Size from last element
        last = sorted_pos[-1]

        for j in range(target_count - M):
            new_pos = dict(last)
            new_pos[pk] = round(targets[-1][pk] + avg_step)
            targets.append(new_pos)
    else:
        for j in range(target_count - M):
            targets.append(dict(sorted_pos[0]))

    return targets


def _set_element_position(el, x: int, y: int, cx: int, cy: int):
    """Set an element's position and size."""
    A = NS['a']
    P = NS['p']

    # Try grpSp transform
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (A, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is not None:
        off.set('x', str(x))
        off.set('y', str(y))
    if ext is not None:
        ext.set('cx', str(cx))
        ext.set('cy', str(cy))

    # For groups, also update chOff/chExt if this is identity transform
    ch_off = xfrm.find('{%s}chOff' % A)
    ch_ext = xfrm.find('{%s}chExt' % A)
    if ch_off is not None and ch_ext is not None:
        # Check if identity (chOff == off, chExt == ext before our change)
        old_off_x = off.get('x') if off is not None else None
        old_off_y = off.get('y') if off is not None else None
        # Just set it — for companion families we keep the display transform
        pass


# ---------------------------------------------------------------------------
# Debug / test utility
# ---------------------------------------------------------------------------

def analyze_pptx(pptx_path: str, slide_index: int = 0, verbose: bool = True) -> SlideAnalysis:
    """Convenience function to analyze a PPTX file directly."""
    from pptx import Presentation
    prs = Presentation(pptx_path)
    slide = prs.slides[slide_index]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS['p'], NS['p'])
    )
    return detect_families(sp_tree, verbose=verbose)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: repeat_family_detector.py <pptx_path> [slide_index]")
        sys.exit(1)

    path = sys.argv[1]
    slide_idx = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    analysis = analyze_pptx(path, slide_idx, verbose=True)
    print(f"\nResult: consensus_n={analysis.consensus_n}, "
          f"families={len(analysis.families)}, "
          f"fixed={len(analysis.fixed_elements)}")
