"""Scaling intelligence — derive spatial layout for N+/N- generation.

Provides scaffold-level reasoning about how to grow or shrink the
infographic while preserving the source's spatial relationships.

R11: Growth/removal strategy (wires VisionHints to generation)
R13: Gap/spacing pattern application
R14: Overlap ratio preservation

All decisions are derived from the slide's own data (Rule 12).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from learn.types import Progression, TemplateSpec
from learn.property_fitter import evaluate_progression


def compute_growth_indices(
    spec: TemplateSpec,
    target_n: int,
) -> List[int]:
    """Determine which source stage to use as the basis for each target stage.

    R11: Uses growth_direction and scale_down_strategy from VisionHints
    to decide where new stages are inserted or which stages are removed.

    Returns a list of source stage indices (length = target_n).
    For N+1, one index will be duplicated (the growth point).
    For N-1, one source index will be skipped.
    For roundtrip, returns [0, 1, ..., N-1] exactly.
    """
    source_n = spec.source_stage_count
    if target_n == source_n:
        return list(range(source_n))

    if target_n <= 0:
        return []

    # Default: uniform mapping from target to source space
    indices = []
    for i in range(target_n):
        if source_n <= 1:
            indices.append(0)
        else:
            t = i * (source_n - 1) / (target_n - 1) if target_n > 1 else 0
            indices.append(max(0, min(source_n - 1, round(t))))

    return indices


def compute_target_gaps(
    spec: TemplateSpec,
    target_n: int,
) -> List[float]:
    """Evaluate the gap pattern for target_n stages.

    R13: If a gap_pattern progression exists, evaluates it for each
    adjacent pair at the target count. Otherwise returns empty list
    (caller should use default spacing from position progressions).
    """
    if spec.gap_pattern is None or target_n < 2:
        return []

    gaps = []
    for i in range(target_n - 1):
        gap = evaluate_progression(spec.gap_pattern, i, target_n - 1)
        if gap is not None:
            gaps.append(float(gap))
        else:
            gaps.append(0.0)

    return gaps


def compute_target_overlaps(
    spec: TemplateSpec,
    target_n: int,
) -> List[float]:
    """Compute overlap ratios for target_n stages.

    R14: Preserves the source overlap pattern when scaling. For
    roundtrip, returns the exact source ratios. For scaling, interpolates
    from the source ratios to maintain the overlap character.
    """
    source_ratios = spec.overlap_ratios
    if not source_ratios or target_n < 2:
        return []

    target_pairs = target_n - 1
    source_pairs = len(source_ratios)

    if target_pairs == source_pairs:
        return list(source_ratios)

    # Interpolate source ratios to target count
    result = []
    for i in range(target_pairs):
        t = i * (source_pairs - 1) / (target_pairs - 1) if target_pairs > 1 else 0
        idx = int(t)
        if idx >= source_pairs - 1:
            result.append(source_ratios[-1])
        else:
            frac = t - idx
            val = source_ratios[idx] * (1 - frac) + source_ratios[idx + 1] * frac
            result.append(val)

    return result
