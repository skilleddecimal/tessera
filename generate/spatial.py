"""Spatial operations — evaluate progressions and compute element positions.

Wraps the learned progression evaluation from property_fitter and provides
coordinate computation for the generation engine. All positions are in EMU
(English Metric Units, OOXML's native coordinate system).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from learn.types import Progression, TemplateSpec
from learn.property_fitter import evaluate_progression


def evaluate_stage_position(
    spec: TemplateSpec,
    stage_index: int,
    total_stages: int,
) -> Tuple[float, float, float, float, float]:
    """Compute position, size, and rotation for a stage.

    Returns:
        (center_x, center_y, width, height, rotation) all in EMU.
    """
    cx = evaluate_progression(spec.position_x, stage_index, total_stages)
    cy = evaluate_progression(spec.position_y, stage_index, total_stages)
    w = evaluate_progression(spec.size_cx, stage_index, total_stages)
    h = evaluate_progression(spec.size_cy, stage_index, total_stages)
    rot = evaluate_progression(spec.rotation, stage_index, total_stages)

    # Clamp to reasonable bounds (prevent extrapolation divergence)
    w = _clamp_spatial(w, spec.size_cx)
    h = _clamp_spatial(h, spec.size_cy)

    # Ensure position stays within slide bounds
    cx = max(w / 2, min(cx, spec.slide_width - w / 2))
    cy = max(h / 2, min(cy, spec.slide_height - h / 2))

    return (
        cx if cx is not None else 0.0,
        cy if cy is not None else 0.0,
        w if w is not None else 0.0,
        h if h is not None else 0.0,
        rot if rot is not None else 0.0,
    )


def evaluate_property(
    spec: TemplateSpec,
    prop_name: str,
    stage_index: int,
    total_stages: int,
) -> Any:
    """Evaluate a property progression at a given stage index.

    Returns None if the property has no progression (i.e., it's constant
    across the source and should be preserved from the template XML).
    """
    prog = spec.progressions.get(prop_name)
    if prog is None:
        return None
    return evaluate_progression(prog, stage_index, total_stages)


def compute_group_bbox(
    stage_positions: List[Tuple[float, float, float, float]],
) -> Tuple[float, float, float, float]:
    """Compute the bounding box enclosing all stages.

    Args:
        stage_positions: List of (center_x, center_y, width, height) per stage.

    Returns:
        (x, y, width, height) of the enclosing bbox.
    """
    if not stage_positions:
        return (0, 0, 0, 0)

    min_x = min(cx - w / 2 for cx, cy, w, h in stage_positions)
    min_y = min(cy - h / 2 for cx, cy, w, h in stage_positions)
    max_x = max(cx + w / 2 for cx, cy, w, h in stage_positions)
    max_y = max(cy + h / 2 for cx, cy, w, h in stage_positions)

    return (min_x, min_y, max_x - min_x, max_y - min_y)


def compute_companion_position(
    stage_cx: float,
    stage_cy: float,
    stage_w: float,
    stage_h: float,
    offset_x: float,
    offset_y: float,
    comp_w: int,
    comp_h: int,
) -> Tuple[int, int]:
    """Compute companion element position from stage center + normalized offset.

    Args:
        stage_cx, stage_cy: Stage center in EMU.
        stage_w, stage_h: Stage dimensions in EMU.
        offset_x, offset_y: Normalized offset (fraction of stage size).
        comp_w, comp_h: Companion dimensions in EMU.

    Returns:
        (x, y) top-left corner of companion in EMU.
    """
    # Offset is normalized by stage size
    abs_offset_x = offset_x * stage_w
    abs_offset_y = offset_y * stage_h

    # Companion position is center-based offset from stage center
    comp_cx = stage_cx + abs_offset_x
    comp_cy = stage_cy + abs_offset_y

    # Convert center to top-left
    x = int(comp_cx - comp_w / 2)
    y = int(comp_cy - comp_h / 2)

    return (x, y)


def compute_connector_endpoints(
    stage_a_cx: float, stage_a_cy: float,
    stage_a_w: float, stage_a_h: float,
    stage_b_cx: float, stage_b_cy: float,
    stage_b_w: float, stage_b_h: float,
) -> Tuple[int, int, int, int]:
    """Compute connector start and end points between two stages.

    Uses the edge midpoints facing each other.

    Returns:
        (start_x, start_y, end_x, end_y) in EMU.
    """
    dx = stage_b_cx - stage_a_cx
    dy = stage_b_cy - stage_a_cy

    # Determine primary axis
    if abs(dx) >= abs(dy):
        # Horizontal connection
        if dx >= 0:
            start_x = int(stage_a_cx + stage_a_w / 2)
            end_x = int(stage_b_cx - stage_b_w / 2)
        else:
            start_x = int(stage_a_cx - stage_a_w / 2)
            end_x = int(stage_b_cx + stage_b_w / 2)
        start_y = int(stage_a_cy)
        end_y = int(stage_b_cy)
    else:
        # Vertical connection
        if dy >= 0:
            start_y = int(stage_a_cy + stage_a_h / 2)
            end_y = int(stage_b_cy - stage_b_h / 2)
        else:
            start_y = int(stage_a_cy - stage_a_h / 2)
            end_y = int(stage_b_cy + stage_b_h / 2)
        start_x = int(stage_a_cx)
        end_x = int(stage_b_cx)

    return (start_x, start_y, end_x, end_y)


def compute_fixed_position(
    rel_x: float,
    rel_y: float,
    abs_offset_x: int,
    abs_offset_y: int,
    group_bbox: Tuple[float, float, float, float],
    elem_w: int,
    elem_h: int,
) -> Tuple[int, int]:
    """Compute fixed element position relative to stage group bounding box.

    Args:
        rel_x, rel_y: Relative position (0-1) within group bbox.
        abs_offset_x, abs_offset_y: Residual absolute offset in EMU.
        group_bbox: (x, y, w, h) of stage group.
        elem_w, elem_h: Element dimensions.

    Returns:
        (x, y) top-left corner in EMU.
    """
    gx, gy, gw, gh = group_bbox
    x = int(gx + rel_x * gw + abs_offset_x)
    y = int(gy + rel_y * gh + abs_offset_y)
    return (x, y)


# ---------------------------------------------------------------------------
#  Internal helpers
# ---------------------------------------------------------------------------

def _clamp_spatial(value: Any, progression: Progression) -> float:
    """Clamp a spatial value to prevent extrapolation divergence.

    Uses the source values' range to define safe bounds:
    [min_source * 0.3, max_source * 3.0]
    """
    if value is None:
        return 0.0
    val = float(value)

    source = progression.source_values
    if not source:
        return val

    numeric = [v for v in source if isinstance(v, (int, float)) and v > 0]
    if not numeric:
        return val

    min_src = min(numeric)
    max_src = max(numeric)

    # Allow generous range but prevent sign flips and extreme extrapolation
    lower = min_src * 0.3
    upper = max_src * 3.0
    return max(lower, min(val, upper))
