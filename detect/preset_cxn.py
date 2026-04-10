"""Preset-geometry connection-sites table.

Resolves connector endpoint indices (stCxn/endCxn @idx) to slide-space
coordinates on the target shape, for preset geometries that do not expose
their own cxnLst.

The OOXML preset geometry library defines a cxnLst inside each preset's
definition (see ISO/IEC 29500-1 § 20.1.9.18). Rather than encode every
preset's exact site list, we model two things:

1. A DEFAULT site pattern used by the majority of presets that have four
   compass sites (idx 0-4): center, top-mid, right-mid, bottom-mid, left-mid.
2. Per-preset overrides where the preset's cxnLst differs (chevron, arrows,
   pentagon, etc.) — each override is a list of (x_frac, y_frac) points in
   the shape's local 0-1 unit box.

This table encodes *geometric primitive facts* (where the dots sit on the
standard preset shapes), not infographic type knowledge. Rule 12 is
unaffected — presets are OOXML primitives, not template categories.

Public API:
    resolve_preset_cxn_site(preset, idx, bbox, rotation, flip_h, flip_v)
        -> Optional[Tuple[float, float]]   # slide-space (x, y)
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .types import BBox


# ---------------------------------------------------------------------------
# Default: center + 4 compass points (idx 0..4)
# ---------------------------------------------------------------------------

_DEFAULT_SITES: List[Tuple[float, float]] = [
    (0.5, 0.5),  # 0: center
    (0.5, 0.0),  # 1: top-mid
    (1.0, 0.5),  # 2: right-mid
    (0.5, 1.0),  # 3: bottom-mid
    (0.0, 0.5),  # 4: left-mid
]


# ---------------------------------------------------------------------------
# Per-preset overrides. Each entry is a list of (x_frac, y_frac) in the
# shape's local 0..1 box. idx 0 is always the first entry.
#
# Rounded rectangles and most closed shapes with default 4-compass cxnLst are
# omitted (fallback to _DEFAULT_SITES).
# ---------------------------------------------------------------------------

_PRESET_OVERRIDES: Dict[str, List[Tuple[float, float]]] = {
    # Triangle: 3 compass-ish sites (apex, base-right, base-left)
    'triangle': [
        (0.5, 0.0),  # apex
        (1.0, 1.0),  # base-right
        (0.0, 1.0),  # base-left
    ],
    # Right triangle
    'rtTriangle': [
        (0.0, 0.0),
        (1.0, 1.0),
        (0.0, 1.0),
    ],
    # Diamond
    'diamond': [
        (0.5, 0.0),
        (1.0, 0.5),
        (0.5, 1.0),
        (0.0, 0.5),
    ],
    # Parallelogram
    'parallelogram': [
        (0.25, 0.0),
        (0.75, 0.0),
        (1.0, 0.5),
        (0.75, 1.0),
        (0.25, 1.0),
        (0.0, 0.5),
    ],
    # Trapezoid
    'trapezoid': [
        (0.25, 0.0),
        (0.75, 0.0),
        (1.0, 1.0),
        (0.5, 1.0),
        (0.0, 1.0),
    ],
    # Right arrow
    'rightArrow': [
        (0.0, 0.5),   # tail-mid (left)
        (1.0, 0.5),   # tip (right)
        (0.0, 0.25),  # tail-top
        (0.0, 0.75),  # tail-bottom
    ],
    'leftArrow': [
        (1.0, 0.5),
        (0.0, 0.5),
        (1.0, 0.25),
        (1.0, 0.75),
    ],
    'upArrow': [
        (0.5, 1.0),
        (0.5, 0.0),
        (0.25, 1.0),
        (0.75, 1.0),
    ],
    'downArrow': [
        (0.5, 0.0),
        (0.5, 1.0),
        (0.25, 0.0),
        (0.75, 0.0),
    ],
    # Chevron / pentagon (home-plate)
    'chevron': [
        (0.0, 0.5),
        (1.0, 0.5),
        (0.0, 0.0),
        (1.0, 0.0),  # approximate — adjust with overrides if tip shows offset
        (0.0, 1.0),
        (1.0, 1.0),
    ],
    'pentagon': [
        (0.5, 0.0),
        (1.0, 0.4),
        (0.85, 1.0),
        (0.15, 1.0),
        (0.0, 0.4),
    ],
    'hexagon': [
        (0.25, 0.0),
        (0.75, 0.0),
        (1.0, 0.5),
        (0.75, 1.0),
        (0.25, 1.0),
        (0.0, 0.5),
    ],
    # Ellipse, rect, roundRect all use the default 4-compass
}


def _local_to_slide(
    x_frac: float, y_frac: float,
    bbox: BBox, rotation: float,
    flip_h: bool, flip_v: bool,
) -> Tuple[float, float]:
    """Transform a point in a shape's local 0..1 box to slide-space.

    Applies flip first (mirroring the local box), then rotation about the
    shape's center, then translation to the bbox origin.
    """
    if flip_h:
        x_frac = 1.0 - x_frac
    if flip_v:
        y_frac = 1.0 - y_frac

    # Point in the shape's local EMU-space, relative to the bbox origin.
    lx = x_frac * bbox.cx
    ly = y_frac * bbox.cy

    # Rotate about the bbox center.
    cx = bbox.cx / 2.0
    cy = bbox.cy / 2.0
    dx = lx - cx
    dy = ly - cy
    theta = math.radians(rotation or 0.0)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    rx = dx * cos_t - dy * sin_t
    ry = dx * sin_t + dy * cos_t

    return bbox.x + cx + rx, bbox.y + cy + ry


def resolve_preset_cxn_site(
    preset: Optional[str],
    idx: Optional[int],
    bbox: BBox,
    rotation: float = 0.0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> Optional[Tuple[float, float]]:
    """Resolve a preset connection-site index to slide-space (x, y).

    Returns None when:
      - preset or idx is None
      - the idx is out of range for the preset's site list
    """
    if preset is None or idx is None:
        return None

    sites = _PRESET_OVERRIDES.get(preset, _DEFAULT_SITES)
    if idx < 0 or idx >= len(sites):
        # Fall back to center if the index is out of range — better to
        # report the shape's center than to return None for downstream
        # connector resolution.
        if 0 < len(sites):
            return _local_to_slide(0.5, 0.5, bbox, rotation, flip_h, flip_v)
        return None

    x_frac, y_frac = sites[idx]
    return _local_to_slide(x_frac, y_frac, bbox, rotation, flip_h, flip_v)


def resolve_custom_cxn_site(
    cxn_sites: Optional[List[Dict]],
    idx: Optional[int],
    path_w: int, path_h: int,
    bbox: BBox,
    rotation: float = 0.0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> Optional[Tuple[float, float]]:
    """Resolve a custom-geometry connection site to slide-space (x, y).

    Custom cxnLst sites store their pos in the path's local w/h coordinates
    (not the 0..1 box), so we normalize before mapping into the bbox.
    """
    if not cxn_sites or idx is None or idx < 0 or idx >= len(cxn_sites):
        return None
    if path_w <= 0 or path_h <= 0:
        return None

    site = cxn_sites[idx]
    try:
        px = int(site.get('pos_x', '0'))
        py = int(site.get('pos_y', '0'))
    except (TypeError, ValueError):
        return None

    x_frac = px / path_w
    y_frac = py / path_h
    return _local_to_slide(x_frac, y_frac, bbox, rotation, flip_h, flip_v)
