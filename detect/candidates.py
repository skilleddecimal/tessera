"""Phase 4, Step 7: Candidate packaging.

Assembles all analysis into ranked CandidateGrouping objects. Scores each
candidate on similarity coherence, spatial fit, completeness, role consistency,
and parsimony. Includes a null candidate (no pattern).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from detect.types import (
    CandidateGrouping, CompoundUnit, GenomeElement, RoleAssignment,
    SimilarityGroup, SpatialPattern,
)


def _find_best_spatial(
    sg: SimilarityGroup,
    spatial_patterns: List[SpatialPattern],
) -> Optional[SpatialPattern]:
    """Find the best spatial pattern matching this similarity group."""
    member_set = set(sg.member_indices)
    best = None
    best_score = -1.0

    for sp in spatial_patterns:
        if set(sp.member_indices) == member_set and sp.fit_score > best_score:
            best = sp
            best_score = sp.fit_score

        # Also accept superset patterns that contain all members
        if member_set.issubset(set(sp.member_indices)):
            adj_score = sp.fit_score * (len(member_set) / len(sp.member_indices))
            if adj_score > best_score:
                best = sp
                best_score = adj_score

    return best


def _find_matching_compounds(
    sg: SimilarityGroup,
    compound_units: List[CompoundUnit],
) -> List[CompoundUnit]:
    """Find compound units whose instances overlap with group members."""
    member_set = set(sg.member_indices)
    matches = []

    for cu in compound_units:
        # Check if instances contain group members
        for instance in cu.instances:
            if any(idx in member_set for idx in instance):
                matches.append(cu)
                break

    return matches


def package_candidates(
    elements: List[GenomeElement],
    similarity_groups: List[SimilarityGroup],
    spatial_patterns: List[SpatialPattern],
    compound_units: List[CompoundUnit],
    role_map: Dict[str, List[RoleAssignment]],
    slide_w: int,
    slide_h: int,
) -> List[CandidateGrouping]:
    """Step 7: Package all analysis into ranked CandidateGrouping objects.

    Returns candidates sorted by score descending. Always includes a null
    candidate (no pattern, everything independent).
    """
    total_elements = len([
        ge for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    ])

    candidates: List[CandidateGrouping] = []

    for sg in similarity_groups:
        if len(sg.member_indices) < 2:
            continue

        # Factor 1: Similarity coherence
        sim_coherence = sg.similarity_score

        # Factor 2: Spatial fit
        best_spatial = _find_best_spatial(sg, spatial_patterns)
        spatial_score = best_spatial.fit_score if best_spatial else 0.0
        pattern_type = best_spatial.model if best_spatial else None
        axis = best_spatial.axis if best_spatial else None
        spatial_fit_data = best_spatial.parameters if best_spatial else None

        # Factor 3: Completeness — fraction of elements with clear roles
        assignments = role_map.get(sg.group_label, [])
        if assignments and total_elements > 0:
            non_independent = sum(
                1 for ra in assignments
                if ra.role != "independent" and ra.score > 0.3
            )
            completeness = non_independent / total_elements
        else:
            completeness = 0.0

        # Factor 4: Role consistency — average role score
        role_scores = [ra.score for ra in assignments if ra.score > 0]
        role_consistency = sum(role_scores) / len(role_scores) if role_scores else 0.0

        # Factor 5: Parsimony — how simply the pattern explains the slide
        # Ratio of repeat_units to total non-independent elements
        n_repeat = sum(1 for ra in assignments if ra.role == "repeat_unit")
        n_explained = sum(1 for ra in assignments if ra.role != "independent")
        parsimony = n_repeat / n_explained if n_explained > 0 else 0.0

        # Compound units
        matching_compounds = _find_matching_compounds(sg, compound_units)

        # Build units: each member as a single-element unit
        units = [[idx] for idx in sg.member_indices]

        # If compound units exist, replace single-element units with compounds
        if matching_compounds:
            for cu in matching_compounds:
                # Check if compound instances align with group members
                new_units = []
                for instance in cu.instances:
                    member_in_instance = [
                        idx for idx in instance
                        if idx in set(sg.member_indices)
                    ]
                    if member_in_instance:
                        new_units.append(sorted(instance))
                if len(new_units) >= 2:
                    units = new_units
                    break

        # Final score: product of factors (each in [0, 1])
        # Add small epsilon to avoid zero products killing valid candidates
        eps = 0.01
        final_score = (
            (sim_coherence + eps) *
            (max(spatial_score, 0.1) + eps) *
            (completeness + eps) *
            (role_consistency + eps) *
            (parsimony + eps)
        )

        # Pattern type string
        pt_str = pattern_type
        if pt_str and axis:
            pt_str = f"{pt_str}:{axis}"

        candidates.append(CandidateGrouping(
            group_id=sg.group_label,
            units=units,
            similarity_score=sim_coherence,
            similarity_type=sg.similarity_type,
            pattern_score=spatial_score,
            pattern_type=pt_str,
            spatial_fit=spatial_fit_data,
            compound_units=matching_compounds,
            role_assignments=assignments,
            completeness_score=completeness,
        ))

    # Null candidate: no pattern, everything independent
    null_assignments = [
        RoleAssignment(
            element_index=ge.index,
            role="independent",
            target_group="null",
            evidence={"reason": "null_candidate"},
            score=1.0,
        )
        for ge in elements
        if ge.source not in ("master", "layout") and not ge.hidden
    ]

    candidates.append(CandidateGrouping(
        group_id="null",
        units=[],
        similarity_score=0.0,
        similarity_type="none",
        pattern_score=None,
        pattern_type=None,
        spatial_fit=None,
        compound_units=[],
        role_assignments=null_assignments,
        completeness_score=0.0,
    ))

    # Sort by composite score
    def _sort_key(c: CandidateGrouping) -> float:
        if c.group_id == "null":
            return 0.0
        eps = 0.01
        return (
            (c.similarity_score + eps) *
            (max(c.pattern_score or 0.0, 0.1) + eps) *
            (c.completeness_score + eps)
        )

    candidates.sort(key=lambda c: -_sort_key(c))

    return candidates


# ---------------------------------------------------------------------------
#  Public API — full pipeline entry point
# ---------------------------------------------------------------------------

def analyze_similarity(
    elements: List[GenomeElement],
    slide_w: int,
    slide_h: int,
) -> Tuple[List[GenomeElement], List[CandidateGrouping]]:
    """Run the complete Phase 4 similarity pipeline.

    Returns (enriched_elements, ranked_candidates).
    Elements are returned with similarity_group set on each.
    """
    from detect.similarity import (
        compute_fingerprints,
        compute_similarity_matrix,
        cluster_groups,
    )
    from detect.spatial import discover_spatial_patterns
    from detect.compound import discover_compound_units
    from detect.roles import measure_relationships

    # Steps 1-3
    fingerprints = compute_fingerprints(elements)
    sim_matrix, _ = compute_similarity_matrix(elements, fingerprints)
    sim_groups = cluster_groups(elements, fingerprints, sim_matrix)

    # Step 4
    spatial_patterns = discover_spatial_patterns(
        elements, sim_groups, slide_w, slide_h
    )

    # Step 5
    compound_units = discover_compound_units(
        elements, fingerprints, sim_groups, spatial_patterns
    )

    # Step 6
    role_map = measure_relationships(
        elements, sim_groups, spatial_patterns, compound_units,
        slide_w, slide_h,
    )

    # Step 7
    candidates = package_candidates(
        elements, sim_groups, spatial_patterns, compound_units,
        role_map, slide_w, slide_h,
    )

    # Enrich elements with top candidate's similarity group
    if candidates and candidates[0].group_id != "null":
        top = candidates[0]
        member_set = set()
        for unit in top.units:
            member_set.update(unit)
        for ge in elements:
            if ge.index in member_set:
                ge.similarity_group = top.group_id

    return elements, candidates
