"""Phase 4, Step 5: Compound unit discovery.

Discovers multi-element units that repeat as a whole. Four detection methods:
  1. XML group membership — elements sharing a parent group that repeats
  2. Satellite offsets — non-group elements consistently offset from group members
  3. Z-order blocks — fingerprint patterns repeating in z-order
  4. Spatial partitioning — Voronoi-like regions seeded by similarity group members
"""

from __future__ import annotations

import math
import uuid
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from detect.types import CompoundUnit, GenomeElement, SimilarityGroup, SpatialPattern


# ---------------------------------------------------------------------------
#  Method 1: XML group membership
# ---------------------------------------------------------------------------

def _discover_xml_groups(
    elements: List[GenomeElement],
    fingerprints: Dict[str, List[int]],
) -> List[CompoundUnit]:
    """Find groups that contain the same fingerprint pattern across instances."""
    idx_map = {ge.index: ge for ge in elements}

    # Map parent_group_id -> list of child indices
    children_by_parent: Dict[int, List[int]] = defaultdict(list)
    for ge in elements:
        if ge.source in ("master", "layout") or ge.hidden:
            continue
        if ge.parent_group_id is not None:
            children_by_parent[ge.parent_group_id].append(ge.index)

    if not children_by_parent:
        return []

    # Build fingerprint for each element
    fp_map: Dict[int, str] = {}
    for fp_hash, indices in fingerprints.items():
        for idx in indices:
            fp_map[idx] = fp_hash

    # For each parent group, compute its "child fingerprint pattern"
    # (sorted tuple of child fingerprints)
    parent_patterns: Dict[int, Tuple[str, ...]] = {}
    for parent_id, child_indices in children_by_parent.items():
        child_fps = tuple(sorted(fp_map.get(ci, "?") for ci in child_indices))
        parent_patterns[parent_id] = child_fps

    # Group parents with the same child pattern
    pattern_to_parents: Dict[Tuple[str, ...], List[int]] = defaultdict(list)
    for parent_id, pattern in parent_patterns.items():
        if len(pattern) >= 1:  # at least one child
            pattern_to_parents[pattern].append(parent_id)

    units: List[CompoundUnit] = []
    for pattern, parent_ids in pattern_to_parents.items():
        if len(parent_ids) < 2:
            continue

        # Each parent is one instance
        instances = []
        for pid in parent_ids:
            instances.append(sorted(children_by_parent[pid]))

        # Constituent indices from first instance
        constituent = sorted(children_by_parent[parent_ids[0]])

        # Confidence based on pattern consistency
        pattern_counts = Counter(
            parent_patterns[pid] for pid in parent_ids
        )
        most_common_count = pattern_counts.most_common(1)[0][1]
        confidence = most_common_count / len(parent_ids)

        units.append(CompoundUnit(
            unit_id=f"cu_{uuid.uuid4().hex[:6]}",
            constituent_indices=constituent,
            instances=instances,
            discovery_method="xml_group",
            confidence=confidence,
        ))

    return units


# ---------------------------------------------------------------------------
#  Method 2: Satellite offsets
# ---------------------------------------------------------------------------

def _discover_satellite_offsets(
    elements: List[GenomeElement],
    similarity_groups: List[SimilarityGroup],
) -> List[CompoundUnit]:
    """Find non-group elements consistently offset from each group member."""
    idx_map = {ge.index: ge for ge in elements}
    slide_elements = [
        ge for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    ]

    units: List[CompoundUnit] = []

    for sg in similarity_groups:
        if len(sg.member_indices) < 2:
            continue

        members = [idx_map[i] for i in sg.member_indices if i in idx_map]
        if len(members) < 2:
            continue

        # For each non-member element, compute offset from each member
        other_elements = [
            ge for ge in slide_elements
            if ge.index not in set(sg.member_indices)
        ]

        # Group "other" elements by their fingerprint-like characteristics
        # to find consistent satellites
        satellite_candidates: Dict[int, List[Tuple[float, float]]] = {}
        for oe in other_elements:
            offsets = []
            for m in members:
                mcx, mcy = m.bbox.center
                ocx, ocy = oe.bbox.center
                offsets.append((ocx - mcx, ocy - mcy))
            satellite_candidates[oe.index] = offsets

        # Now look for pairs of other-elements where each is closest to a
        # different member and the offset vectors are consistent
        # Simple approach: for each other element, find its nearest member
        assignments: Dict[int, List[int]] = defaultdict(list)  # member_idx -> [other_indices]
        for oe_idx, offsets in satellite_candidates.items():
            # Find which member this element is closest to
            dists = [math.sqrt(dx * dx + dy * dy) for dx, dy in offsets]
            nearest_idx = sg.member_indices[dists.index(min(dists))]
            assignments[nearest_idx].append(oe_idx)

        # Check if assignments form a consistent pattern
        # Each member should have the same number of satellites
        counts = [len(v) for v in assignments.values()]
        if not counts or max(counts) == 0:
            continue

        # Find the most common count
        count_freq = Counter(counts)
        target_count = count_freq.most_common(1)[0][1]
        if target_count < 2:
            continue

        # Build instances from members that have the right satellite count
        # (each instance = member + its satellites)
        instances = []
        for m_idx in sg.member_indices:
            sats = assignments.get(m_idx, [])
            if len(sats) > 0:
                instance = sorted([m_idx] + sats)
                instances.append(instance)

        if len(instances) < 2:
            continue

        # Verify offset consistency across instances
        ref_offsets = None
        consistent_count = 0
        for inst in instances:
            m_idx = [i for i in inst if i in set(sg.member_indices)][0]
            m = idx_map[m_idx]
            mcx, mcy = m.bbox.center
            curr_offsets = []
            for s_idx in inst:
                if s_idx != m_idx:
                    scx, scy = idx_map[s_idx].bbox.center
                    curr_offsets.append((scx - mcx, scy - mcy))
            curr_offsets.sort()

            if ref_offsets is None:
                ref_offsets = curr_offsets
                consistent_count += 1
            else:
                # Compare with reference
                if len(curr_offsets) == len(ref_offsets):
                    total_dev = 0
                    for (rx, ry), (cx, cy) in zip(ref_offsets, curr_offsets):
                        total_dev += math.sqrt((rx - cx) ** 2 + (ry - cy) ** 2)
                    # Normalize by member spacing
                    member_spacing = math.sqrt(
                        (members[0].bbox.center[0] - members[1].bbox.center[0]) ** 2 +
                        (members[0].bbox.center[1] - members[1].bbox.center[1]) ** 2
                    )
                    if member_spacing > 0:
                        rel_dev = total_dev / (len(curr_offsets) * member_spacing)
                        if rel_dev < 0.3:
                            consistent_count += 1

        confidence = consistent_count / len(instances) if instances else 0

        if confidence > 0.3 and len(instances) >= 2:
            units.append(CompoundUnit(
                unit_id=f"cu_{uuid.uuid4().hex[:6]}",
                constituent_indices=sorted(instances[0]),
                instances=instances,
                discovery_method="offset_satellite",
                confidence=confidence,
            ))

    return units


# ---------------------------------------------------------------------------
#  Method 3: Z-order blocks
# ---------------------------------------------------------------------------

def _discover_z_order_blocks(
    elements: List[GenomeElement],
    fingerprints: Dict[str, List[int]],
) -> List[CompoundUnit]:
    """Find fingerprint patterns repeating in z-order (A,B,C,A,B,C)."""
    slide_elements = sorted(
        [ge for ge in elements
         if ge.source not in ("master", "layout") and not ge.hidden],
        key=lambda ge: ge.z_order,
    )

    if len(slide_elements) < 4:
        return []

    # Build fingerprint sequence
    fp_map: Dict[int, str] = {}
    for fp_hash, indices in fingerprints.items():
        for idx in indices:
            fp_map[idx] = fp_hash

    fp_sequence = [(ge.index, fp_map.get(ge.index, f"unique_{ge.index}"))
                   for ge in slide_elements]

    units: List[CompoundUnit] = []

    # Try block sizes from 2 up to n/2
    for block_size in range(2, len(fp_sequence) // 2 + 1):
        # Slide a window and look for repeating fp patterns
        blocks: List[Tuple[Tuple[str, ...], List[int]]] = []
        for start in range(0, len(fp_sequence) - block_size + 1, block_size):
            block_indices = [fp_sequence[start + j][0] for j in range(block_size)]
            block_fps = tuple(fp_sequence[start + j][1] for j in range(block_size))
            blocks.append((block_fps, block_indices))

        if len(blocks) < 2:
            continue

        # Check how many consecutive blocks share the same fingerprint pattern
        ref_fps = blocks[0][0]
        matching = [blocks[0][1]]
        for i in range(1, len(blocks)):
            if blocks[i][0] == ref_fps:
                matching.append(blocks[i][1])

        if len(matching) >= 2 and all("unique_" not in fp for fp in ref_fps):
            confidence = len(matching) / len(blocks)
            units.append(CompoundUnit(
                unit_id=f"cu_{uuid.uuid4().hex[:6]}",
                constituent_indices=matching[0],
                instances=matching,
                discovery_method="z_cluster",
                confidence=confidence,
            ))

    # Deduplicate: keep highest confidence for same instance set
    seen_instances: Dict[str, CompoundUnit] = {}
    for cu in units:
        key = str(sorted(tuple(sorted(inst)) for inst in cu.instances))
        if key not in seen_instances or cu.confidence > seen_instances[key].confidence:
            seen_instances[key] = cu

    return list(seen_instances.values())


# ---------------------------------------------------------------------------
#  Method 4: Spatial partitioning
# ---------------------------------------------------------------------------

def _cv(values: List[float]) -> float:
    """Coefficient of variation."""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    if abs(mean) < 1e-9:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(var) / abs(mean)


def _discover_spatial_partitions(
    elements: List[GenomeElement],
    similarity_groups: List[SimilarityGroup],
    spatial_patterns: List[SpatialPattern],
) -> List[CompoundUnit]:
    """Partition all slide elements into regions seeded by similarity group members.

    For each similarity group with a spatial pattern:
      1. Use members as seed points (region centers)
      2. Assign every other slide element to the nearest seed's region
      3. Validate: do regions have consistent element counts?
      4. Validate: do elements within each region have consistent relative positions?
      5. If valid, produce a CompoundUnit with each region as an instance
    """
    idx_map = {ge.index: ge for ge in elements}
    slide_elements = [
        ge for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    ]
    slide_set = {ge.index for ge in slide_elements}

    # Build lookup: which spatial patterns match which similarity groups
    sg_to_spatial: Dict[str, SpatialPattern] = {}
    for sg in similarity_groups:
        member_set = set(sg.member_indices)
        best_sp = None
        best_score = -1.0
        for sp in spatial_patterns:
            if set(sp.member_indices) == member_set and sp.fit_score > best_score:
                best_sp = sp
                best_score = sp.fit_score
        if best_sp is not None:
            sg_to_spatial[sg.group_label] = best_sp

    units: List[CompoundUnit] = []

    for sg in similarity_groups:
        if len(sg.member_indices) < 2:
            continue

        sp = sg_to_spatial.get(sg.group_label)
        if sp is None or sp.fit_score < 0.5:
            continue

        seeds = sg.member_indices
        seed_set = set(seeds)

        # Get seed centers
        seed_centers = {}
        for s in seeds:
            ge = idx_map.get(s)
            if ge:
                seed_centers[s] = ge.bbox.center

        if len(seed_centers) < 2:
            continue

        # Assign every non-seed slide element to nearest seed
        regions: Dict[int, List[int]] = {s: [s] for s in seeds}

        for ge in slide_elements:
            if ge.index in seed_set:
                continue

            ecx, ecy = ge.bbox.center
            best_seed = None
            best_dist = float('inf')
            for s, (scx, scy) in seed_centers.items():
                d = math.sqrt((ecx - scx) ** 2 + (ecy - scy) ** 2)
                if d < best_dist:
                    best_dist = d
                    best_seed = s

            if best_seed is not None:
                regions[best_seed].append(ge.index)

        # Validation 1: consistent region sizes
        region_sizes = [len(v) for v in regions.values()]
        size_cv = _cv([float(s) for s in region_sizes])

        # Validation 2: consistent relative positions within regions
        # Compute relative positions (offset from seed center) for each region
        region_rel_positions: Dict[int, List[Tuple[float, float]]] = {}
        for seed_idx, member_indices in regions.items():
            scx, scy = seed_centers[seed_idx]
            rel_pos = []
            for idx in sorted(member_indices):
                if idx == seed_idx:
                    continue
                ge = idx_map.get(idx)
                if ge:
                    rel_pos.append((ge.bbox.center[0] - scx, ge.bbox.center[1] - scy))
            region_rel_positions[seed_idx] = rel_pos

        # Measure structural consistency across regions:
        # For each pair of regions, check if their relative position distributions
        # are similar (same number of elements at similar relative offsets)
        consistent_pairs = 0
        total_pairs = 0
        seed_list = list(seeds)
        for i in range(len(seed_list)):
            for j in range(i + 1, len(seed_list)):
                total_pairs += 1
                rp_i = region_rel_positions[seed_list[i]]
                rp_j = region_rel_positions[seed_list[j]]

                # Same count?
                if len(rp_i) != len(rp_j):
                    # Allow off-by-one for edge regions
                    if abs(len(rp_i) - len(rp_j)) <= 1:
                        consistent_pairs += 0.5
                    continue

                if not rp_i:
                    consistent_pairs += 1
                    continue

                # Match elements by nearest relative position
                # Sort by distance from origin for rough pairing
                si = sorted(rp_i, key=lambda p: p[0] ** 2 + p[1] ** 2)
                sj = sorted(rp_j, key=lambda p: p[0] ** 2 + p[1] ** 2)

                # Compute mean offset deviation between paired elements
                deviations = []
                for (ax, ay), (bx, by) in zip(si, sj):
                    deviations.append(math.sqrt((ax - bx) ** 2 + (ay - by) ** 2))

                if deviations:
                    # Normalize by seed spacing
                    si_center = seed_centers[seed_list[i]]
                    sj_center = seed_centers[seed_list[j]]
                    seed_dist = math.sqrt(
                        (si_center[0] - sj_center[0]) ** 2 +
                        (si_center[1] - sj_center[1]) ** 2
                    )
                    mean_dev = sum(deviations) / len(deviations)
                    if seed_dist > 0:
                        rel_dev = mean_dev / seed_dist
                        if rel_dev < 0.5:
                            consistent_pairs += 1.0 - rel_dev
                    else:
                        consistent_pairs += 1

        consistency = consistent_pairs / total_pairs if total_pairs > 0 else 0.0

        # Confidence combines size regularity and structural consistency
        size_regularity = max(0.0, 1.0 - size_cv)
        confidence = size_regularity * 0.4 + consistency * 0.6

        if confidence < 0.2:
            continue

        # Build instances (each region = one instance)
        instances = [sorted(regions[s]) for s in seeds]

        units.append(CompoundUnit(
            unit_id=f"cu_{uuid.uuid4().hex[:6]}",
            constituent_indices=instances[0],
            instances=instances,
            discovery_method="spatial_partition",
            confidence=confidence,
        ))

    # Deduplicate: prefer higher confidence for overlapping instance sets
    # Two partitions overlap if they share the same set of seed elements
    seen_seeds: Dict[str, CompoundUnit] = {}
    for cu in units:
        # Key by the seed elements (the intersection of all instances)
        all_inst_sets = [set(inst) for inst in cu.instances]
        if all_inst_sets:
            common = set.intersection(*all_inst_sets) if len(all_inst_sets) > 1 else all_inst_sets[0]
            key = str(sorted(common))
        else:
            key = cu.unit_id
        if key not in seen_seeds or cu.confidence > seen_seeds[key].confidence:
            seen_seeds[key] = cu

    return list(seen_seeds.values())


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def discover_compound_units(
    elements: List[GenomeElement],
    fingerprints: Dict[str, List[int]],
    similarity_groups: List[SimilarityGroup],
    spatial_patterns: Optional[List[SpatialPattern]] = None,
) -> List[CompoundUnit]:
    """Step 5: Discover compound units using all four methods.

    Returns all discovered compound units sorted by confidence descending.
    """
    all_units: List[CompoundUnit] = []

    all_units.extend(_discover_xml_groups(elements, fingerprints))
    all_units.extend(_discover_satellite_offsets(elements, similarity_groups))
    all_units.extend(_discover_z_order_blocks(elements, fingerprints))

    if spatial_patterns is not None:
        all_units.extend(
            _discover_spatial_partitions(elements, similarity_groups, spatial_patterns)
        )

    all_units.sort(key=lambda cu: -cu.confidence)
    return all_units
