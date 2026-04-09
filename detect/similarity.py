"""Phase 4, Steps 1-3: Structural fingerprinting, similarity scoring, clustering.

Step 1: compute_fingerprints — hash intrinsic properties to group identical elements
Step 2: compute_similarity_matrix — measure pairwise similarity within fingerprint groups
Step 3: cluster_groups — agglomerative clustering to produce candidate similarity groups
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from detect.types import GenomeElement, SimilarityGroup


# ---------------------------------------------------------------------------
#  Step 1: Structural Fingerprinting
# ---------------------------------------------------------------------------

def _text_structure(ge: GenomeElement) -> Tuple[int, int, bool]:
    """Extract text structure tuple: (para_count, total_run_count, has_bullets)."""
    if not ge.text or not ge.text.paragraphs:
        return (0, 0, False)
    para_count = len(ge.text.paragraphs)
    run_count = sum(len(p.runs) for p in ge.text.paragraphs)
    has_bullets = any(
        p.bullet is not None and p.bullet.bullet_type != "none"
        for p in ge.text.paragraphs
    )
    return (para_count, run_count, has_bullets)


def _effects_signature(ge: GenomeElement) -> Tuple[bool, ...]:
    """Boolean tuple of which effect types are present."""
    e = ge.effects
    return (
        e.outer_shadow is not None,
        e.inner_shadow is not None,
        e.glow is not None,
        e.soft_edge is not None,
        e.reflection is not None,
        e.camera is not None,
        e.light_rig is not None,
        e.shape_3d is not None,
    )


def _aspect_bucket(ge: GenomeElement) -> float:
    """Bucket aspect ratio via log2 rounding — no hardcoded threshold."""
    ar = ge.aspect_ratio
    if ar <= 0:
        return 0.0
    return round(math.log2(ar), 1)


def _fingerprint_key(ge: GenomeElement) -> str:
    """Build a structural fingerprint string from intrinsic properties."""
    parts = [
        # Primary
        f"tag={ge.tag}",
        f"preset={ge.preset or 'none'}",
        f"pathsig={ge.path_signature or 'none'}",
        f"ar={_aspect_bucket(ge)}",
        f"fill={ge.fill.fill_type}",
        f"outline={ge.outline.has_outline}",
        f"text={_text_structure(ge)}",
        f"fx={_effects_signature(ge)}",
        # Secondary
        f"sem={ge.semantic_type}",
        f"txbox={ge.is_textbox}",
        f"anchor={ge.text.anchor if ge.text else None}",
        f"vert={ge.text.vertical if ge.text else None}",
        f"dash={ge.outline.dash}",
        f"head={ge.outline.head_end is not None}",
        f"tail={ge.outline.tail_end is not None}",
    ]
    raw = "|".join(parts)
    return hashlib.md5(raw.encode()).hexdigest()[:8]


def compute_fingerprints(
    elements: List[GenomeElement],
) -> Dict[str, List[int]]:
    """Step 1: Group elements by structural fingerprint.

    Returns: {fingerprint_hash: [element_indices]}
    Skips master/layout elements and hidden elements.
    """
    groups: Dict[str, List[int]] = defaultdict(list)

    for ge in elements:
        # Filter: skip master/layout and hidden
        if ge.source in ("master", "layout"):
            continue
        if ge.hidden:
            continue

        fp = _fingerprint_key(ge)
        groups[fp].append(ge.index)

    return dict(groups)


def fingerprint_description(ge: GenomeElement) -> str:
    """Human-readable description of what the fingerprint captures."""
    parts = []
    if ge.preset:
        parts.append(f"preset:{ge.preset}")
    elif ge.path_signature:
        parts.append("custom freeform")
    else:
        parts.append(ge.tag)

    parts.append(f"{ge.fill.fill_type} fill")

    pc, rc, bul = _text_structure(ge)
    if pc > 0:
        parts.append(f"has text ({pc}p/{rc}r)")
    else:
        parts.append("no text")

    if any(_effects_signature(ge)):
        parts.append("has effects")

    return ", ".join(parts)


# ---------------------------------------------------------------------------
#  Step 2: Similarity Scoring
# ---------------------------------------------------------------------------

def _size_score(a: GenomeElement, b: GenomeElement) -> float:
    """Size similarity: min/max of area_pct."""
    if a.area_pct <= 0 or b.area_pct <= 0:
        return 1.0  # both zero-area, treat as equal
    return min(a.area_pct, b.area_pct) / max(a.area_pct, b.area_pct)


def _hex_to_lab(hex_color: str) -> Tuple[float, float, float]:
    """Convert #RRGGBB to CIELAB (approximate, no external deps)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return (50.0, 0.0, 0.0)  # neutral gray fallback

    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0

    # sRGB -> linear
    def linearize(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = linearize(r), linearize(g), linearize(b)

    # Linear RGB -> XYZ (D65)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b

    # XYZ -> Lab
    xn, yn, zn = 0.95047, 1.0, 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x / xn), f(y / yn), f(z / zn)
    L = 116 * fy - 16
    a = 500 * (fx - fy)
    b_val = 200 * (fy - fz)
    return (L, a, b_val)


def _delta_e_76(lab1: Tuple[float, float, float],
                lab2: Tuple[float, float, float]) -> float:
    """CIE76 color difference."""
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(lab1, lab2)))


def _color_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Color similarity: pair resolved_colors by context, compute mean delta-E."""
    if not a.resolved_colors or not b.resolved_colors:
        return None  # no color data — skip this component

    # Group by context
    a_by_ctx = {}
    for c in a.resolved_colors:
        if c.resolved_hex and c.context:
            a_by_ctx.setdefault(c.context, []).append(c.resolved_hex)

    b_by_ctx = {}
    for c in b.resolved_colors:
        if c.resolved_hex and c.context:
            b_by_ctx.setdefault(c.context, []).append(c.resolved_hex)

    shared_ctxs = set(a_by_ctx) & set(b_by_ctx)
    if not shared_ctxs:
        return None

    deltas = []
    for ctx in shared_ctxs:
        a_hexes = a_by_ctx[ctx]
        b_hexes = b_by_ctx[ctx]
        # Pair first color of each context
        lab_a = _hex_to_lab(a_hexes[0])
        lab_b = _hex_to_lab(b_hexes[0])
        deltas.append(_delta_e_76(lab_a, lab_b))

    if not deltas:
        return None

    # Normalize: delta-E of 100 is max perceptual difference
    mean_delta = sum(deltas) / len(deltas)
    return max(0.0, 1.0 - mean_delta / 100.0)


def _adj_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Adjustment value similarity for same-preset parametric families."""
    if not a.adj_values or not b.adj_values:
        return None
    if a.preset != b.preset:
        return None

    # Pair by name
    a_map = {av["name"]: av.get("val", 0) for av in a.adj_values}
    b_map = {av["name"]: av.get("val", 0) for av in b.adj_values}

    shared = set(a_map) & set(b_map)
    if not shared:
        return None

    diffs = []
    for name in shared:
        va, vb = a_map[name], b_map[name]
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            max_val = max(abs(va), abs(vb), 1)
            diffs.append(1.0 - abs(va - vb) / max_val)

    return sum(diffs) / len(diffs) if diffs else None


def _fill_detail_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Fill detail similarity: gradient stops, angle, pattern preset."""
    fa, fb = a.fill, b.fill
    if fa.fill_type != fb.fill_type:
        return 0.0

    if fa.fill_type == "gradient":
        scores = []
        # Stop count
        a_stops = len(fa.gradient_stops or [])
        b_stops = len(fb.gradient_stops or [])
        if max(a_stops, b_stops) > 0:
            scores.append(min(a_stops, b_stops) / max(a_stops, b_stops))
        # Angle
        if fa.gradient_angle is not None and fb.gradient_angle is not None:
            diff = abs(fa.gradient_angle - fb.gradient_angle)
            scores.append(max(0.0, 1.0 - diff / 180.0))
        return sum(scores) / len(scores) if scores else None

    if fa.fill_type == "pattern":
        return 1.0 if fa.pattern_preset == fb.pattern_preset else 0.0

    return None  # solid/none — no extra detail to compare


def _outline_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Outline detail similarity: width ratio, color distance."""
    oa, ob = a.outline, b.outline
    if not oa.has_outline and not ob.has_outline:
        return None  # both no outline, skip

    scores = []
    # Width ratio
    if oa.width and ob.width:
        scores.append(min(oa.width, ob.width) / max(oa.width, ob.width))
    elif oa.width != ob.width:
        scores.append(0.0)

    # Color
    if oa.color and ob.color and oa.color.resolved_hex and ob.color.resolved_hex:
        lab_a = _hex_to_lab(oa.color.resolved_hex)
        lab_b = _hex_to_lab(ob.color.resolved_hex)
        scores.append(max(0.0, 1.0 - _delta_e_76(lab_a, lab_b) / 100.0))

    return sum(scores) / len(scores) if scores else None


def _style_ref_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Style reference similarity: proportion of matching refs."""
    if not a.style_refs and not b.style_refs:
        return None
    if not a.style_refs or not b.style_refs:
        return 0.0

    keys = set(a.style_refs) | set(b.style_refs)
    if not keys:
        return None

    matches = 0
    for k in keys:
        va = a.style_refs.get(k)
        vb = b.style_refs.get(k)
        if va is not None and vb is not None:
            # Compare idx values
            if isinstance(va, dict) and isinstance(vb, dict):
                if va.get("idx") == vb.get("idx"):
                    matches += 1
            elif va == vb:
                matches += 1

    return matches / len(keys)


def _animation_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Animation similarity: same effect types and presets."""
    if not a.animation_effects and not b.animation_effects:
        return None
    if not a.animation_effects or not b.animation_effects:
        return 0.0

    if len(a.animation_effects) != len(b.animation_effects):
        return min(len(a.animation_effects), len(b.animation_effects)) / max(
            len(a.animation_effects), len(b.animation_effects)
        )

    matches = 0
    for ea, eb in zip(a.animation_effects, b.animation_effects):
        if ea.effect_type == eb.effect_type and ea.preset_class == eb.preset_class:
            matches += 1

    return matches / len(a.animation_effects)


def _text_pattern_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Text structure similarity: paragraph count, run count, bullets."""
    ta = _text_structure(a)
    tb = _text_structure(b)
    if ta == (0, 0, False) and tb == (0, 0, False):
        return None  # both no text

    scores = []
    # Para count
    if max(ta[0], tb[0]) > 0:
        scores.append(min(ta[0], tb[0]) / max(ta[0], tb[0]))
    # Run count
    if max(ta[1], tb[1]) > 0:
        scores.append(min(ta[1], tb[1]) / max(ta[1], tb[1]))
    # Bullets
    scores.append(1.0 if ta[2] == tb[2] else 0.0)

    return sum(scores) / len(scores) if scores else None


def _depth_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Nesting depth similarity."""
    if a.nesting_depth == b.nesting_depth:
        return 1.0
    return 0.0


def _rotation_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Rotation similarity — same or differs by angular quantum."""
    if a.rotation == b.rotation:
        return 1.0
    # Check if difference divides evenly into 360
    diff = abs(a.rotation - b.rotation) % 360
    if diff < 0.1:
        return 1.0
    # Check if it's a regular angular step
    for n in range(2, 13):
        step = 360.0 / n
        if abs(diff % step) < 1.0 or abs(step - (diff % step)) < 1.0:
            return 0.8
    return 0.3


def _guide_score(a: GenomeElement, b: GenomeElement) -> Optional[float]:
    """Geometry guide similarity."""
    if not a.geometry_guides and not b.geometry_guides:
        return None
    if not a.geometry_guides or not b.geometry_guides:
        return 0.0
    if len(a.geometry_guides) != len(b.geometry_guides):
        return min(len(a.geometry_guides), len(b.geometry_guides)) / max(
            len(a.geometry_guides), len(b.geometry_guides)
        )
    # Compare formula patterns
    matches = 0
    for ga, gb in zip(a.geometry_guides, b.geometry_guides):
        if ga.get("fmla") == gb.get("fmla"):
            matches += 1
    return matches / len(a.geometry_guides)


# All scoring components
_SCORE_COMPONENTS = [
    ("size", _size_score),
    ("color", _color_score),
    ("adj", _adj_score),
    ("fill_detail", _fill_detail_score),
    ("outline", _outline_score),
    ("style_ref", _style_ref_score),
    ("animation", _animation_score),
    ("text_pattern", _text_pattern_score),
    ("depth", _depth_score),
    ("rotation", _rotation_score),
    ("guide", _guide_score),
]


@dataclass
class PairScore:
    """Detailed similarity score for an element pair."""
    idx_a: int
    idx_b: int
    total: float
    components: Dict[str, Optional[float]]
    weights: Dict[str, float]


def compute_similarity_matrix(
    elements: List[GenomeElement],
    fingerprints: Dict[str, List[int]],
) -> Tuple[Dict[Tuple[int, int], float], List[PairScore]]:
    """Step 2: Score pairwise similarity within fingerprint groups.

    Returns:
        - Simple matrix: {(idx_a, idx_b): total_score}
        - Detailed scores: list of PairScore for readout
    """
    idx_map = {ge.index: ge for ge in elements}
    all_pair_components: Dict[str, List[float]] = defaultdict(list)
    raw_pairs: List[Tuple[int, int, Dict[str, Optional[float]]]] = []

    # Compute raw component scores for all pairs within fingerprint groups
    for fp_hash, indices in fingerprints.items():
        if len(indices) < 2:
            continue
        for i in range(len(indices)):
            for j in range(i + 1, len(indices)):
                a = idx_map.get(indices[i])
                b = idx_map.get(indices[j])
                if a is None or b is None:
                    continue

                comps = {}
                for name, fn in _SCORE_COMPONENTS:
                    val = fn(a, b)
                    comps[name] = val
                    if val is not None:
                        all_pair_components[name].append(val)

                raw_pairs.append((indices[i], indices[j], comps))

    # Derive weights from variance (Rule 13)
    variances: Dict[str, float] = {}
    for name, values in all_pair_components.items():
        if len(values) < 2:
            variances[name] = 0.0
            continue
        mean = sum(values) / len(values)
        variances[name] = sum((v - mean) ** 2 for v in values) / len(values)

    total_var = sum(variances.values())
    weights: Dict[str, float] = {}
    if total_var > 0:
        for name, var in variances.items():
            weights[name] = var / total_var
    else:
        # All components identical — equal weight
        active = [n for n in variances if n in all_pair_components]
        if active:
            for name in active:
                weights[name] = 1.0 / len(active)

    # Compute weighted totals
    matrix: Dict[Tuple[int, int], float] = {}
    details: List[PairScore] = []

    for idx_a, idx_b, comps in raw_pairs:
        weighted_sum = 0.0
        weight_sum = 0.0
        for name, val in comps.items():
            if val is not None and name in weights:
                w = weights[name]
                weighted_sum += val * w
                weight_sum += w

        total = weighted_sum / weight_sum if weight_sum > 0 else 1.0
        # Fingerprint match gives a base — these are structurally identical
        # The score refines within the group
        key = (min(idx_a, idx_b), max(idx_a, idx_b))
        matrix[key] = total
        details.append(PairScore(
            idx_a=idx_a, idx_b=idx_b, total=total,
            components=comps, weights=weights,
        ))

    return matrix, details


# ---------------------------------------------------------------------------
#  Step 3: Candidate Group Clustering
# ---------------------------------------------------------------------------

def _agglom_cluster(
    indices: List[int],
    sim_matrix: Dict[Tuple[int, int], float],
    linkage: str,
) -> List[List[int]]:
    """Agglomerative clustering with the given linkage.

    Returns groups at every merge level where size >= 2.
    """
    # Start: each element is its own cluster
    clusters: Dict[int, List[int]] = {i: [i] for i in indices}
    emitted: List[List[int]] = []

    def _pair_sim(a: int, b: int) -> float:
        key = (min(a, b), max(a, b))
        return sim_matrix.get(key, 0.0)

    def _cluster_sim(c1: List[int], c2: List[int]) -> float:
        sims = [_pair_sim(a, b) for a in c1 for b in c2]
        if not sims:
            return 0.0
        if linkage == "complete":
            return min(sims)
        elif linkage == "single":
            return max(sims)
        else:  # average
            return sum(sims) / len(sims)

    while len(clusters) > 1:
        # Find best merge
        best_sim = -1.0
        best_pair = None
        cids = list(clusters.keys())

        for i in range(len(cids)):
            for j in range(i + 1, len(cids)):
                s = _cluster_sim(clusters[cids[i]], clusters[cids[j]])
                if s > best_sim:
                    best_sim = s
                    best_pair = (cids[i], cids[j])

        if best_pair is None or best_sim <= 0:
            break

        # Merge
        ci, cj = best_pair
        merged = clusters[ci] + clusters[cj]
        del clusters[ci]
        del clusters[cj]

        new_id = max(indices) + len(emitted) + 1000
        clusters[new_id] = merged

        if len(merged) >= 2:
            emitted.append(sorted(merged))

    return emitted


def cluster_groups(
    elements: List[GenomeElement],
    fingerprints: Dict[str, List[int]],
    sim_matrix: Dict[Tuple[int, int], float],
) -> List[SimilarityGroup]:
    """Step 3: Agglomerative clustering with multiple linkage variants.

    Produces candidate similarity groups from complete, average, and single linkage.
    Prunes duplicate member sets.
    """
    idx_map = {ge.index: ge for ge in elements}
    all_groups: List[SimilarityGroup] = []
    seen_sets: set = set()
    label_counter = 0

    for linkage in ("complete", "average", "single"):
        # Cluster within each fingerprint group
        for fp_hash, indices in fingerprints.items():
            if len(indices) < 2:
                continue

            clusters = _agglom_cluster(indices, sim_matrix, linkage)

            for members in clusters:
                member_key = tuple(sorted(members))
                if member_key in seen_sets:
                    continue
                seen_sets.add(member_key)

                # Compute average pairwise similarity
                pair_sims = []
                for i in range(len(members)):
                    for j in range(i + 1, len(members)):
                        key = (min(members[i], members[j]),
                               max(members[i], members[j]))
                        pair_sims.append(sim_matrix.get(key, 0.0))

                avg_sim = sum(pair_sims) / len(pair_sims) if pair_sims else 0.0

                label = chr(ord('A') + label_counter % 26)
                if label_counter >= 26:
                    label = f"{label}{label_counter // 26}"
                label_counter += 1

                all_groups.append(SimilarityGroup(
                    group_label=f"{linkage}_{label}",
                    member_indices=list(member_key),
                    similarity_score=avg_sim,
                    similarity_type=f"fingerprint+{linkage}",
                ))

    # Sort by score descending
    all_groups.sort(key=lambda g: (-g.similarity_score, len(g.member_indices)))

    return all_groups
