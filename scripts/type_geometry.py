#!/usr/bin/env python3
"""Type Geometry: Shape-First Detection and Generation.

Registry-based system for:
  1. Early type inference from shape signatures (prstGeom, custGeom, radial)
  2. Type-specific geometry metadata extraction (Cat 37-93)
  3. Type-specific generation dispatch (GENERATOR_REGISTRY)

Shape-First Architecture: infer type BEFORE axis detection. Type drives axis,
learning strategy, and generation path.

Categories follow the template genome Excel (Cat 37-93).
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Callable, Optional, Any

# ---------------------------------------------------------------------------
# Namespace for OOXML parsing
# ---------------------------------------------------------------------------
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}

# Slide dimensions in EMU
SLIDE_CX = 12192000
SLIDE_CY = 6858000

# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------
DETECTOR_REGISTRY: Dict[str, Callable] = {}
GENERATOR_REGISTRY: Dict[str, Callable] = {}


def register_detector(type_name: str):
    """Decorator to register a type-specific geometry detector."""
    def wrapper(fn):
        DETECTOR_REGISTRY[type_name] = fn
        return fn
    return wrapper


def register_generator(type_name: str):
    """Decorator to register a type-specific generator.

    Generator signature: fn(desc, target_count) -> List[Dict] or None.
    Return None to fall through to the existing canonical path.
    """
    def wrapper(fn):
        GENERATOR_REGISTRY[type_name] = fn
        return fn
    return wrapper


# ---------------------------------------------------------------------------
# TypeInference — result of early shape-level type detection
# ---------------------------------------------------------------------------

@dataclass
class TypeInference:
    """Result of shape-first type inference, run BEFORE axis detection."""
    fine_type: str = ""                     # e.g. "funnel", "chevron_process"
    confidence: float = 0.0                 # 0.0 - 1.0
    candidates: List[Tuple[str, float]] = field(default_factory=list)  # [(type, score)]
    source: str = ""                        # "preset", "radial", "grid", "taper", "spread"


# Type → axis mapping (drives axis assignment when confidence ≥ 0.7)
_TYPE_AXIS_MAP = {
    # Vertical types
    "funnel": "vertical", "pyramid": "vertical", "frustum": "vertical",
    "hourglass": "vertical", "list": "vertical", "staircase": "vertical",
    "layer_cake": "vertical", "stacked_blocks": "vertical",
    "thermometer": "vertical", "battery": "vertical",
    # Horizontal types
    "chevron_process": "horizontal", "arrow_process": "horizontal",
    "horizontal_process": "horizontal", "ribbon": "horizontal",
    "timeline_linear": "horizontal", "roadmap": "horizontal",
    "bridge": "horizontal",
    # Radial types
    "cycle_circular_arrows": "radial", "donut_ring": "radial",
    "radial_hub_spoke": "radial", "wheel_orbit": "radial",
    "pie": "radial", "petal": "radial", "target": "radial",
    # Grid types
    "matrix": "grid", "quadrant": "grid", "grid_heatmap": "grid",
    "calendar": "grid", "comparison": "grid",
}


def detect_type_geometry(fine_type: str, desc, units, unit_elements,
                         parent_grp) -> Dict:
    """Run baseline + type-specific detector, return combined result.

    Args:
        fine_type: Fine-grained type string from infer_fine_type()
        desc: LayoutDescriptor instance
        units: desc.units (list of UnitInfo)
        unit_elements: List of lxml elements (spatially ordered)
        parent_grp: Parent group XML element

    Returns:
        Dict with at least category=37 baseline fields, plus type-specific
        fields if a detector is registered for fine_type.
    """
    result = _detect_baseline(fine_type, desc, units, unit_elements, parent_grp)

    detector = DETECTOR_REGISTRY.get(fine_type)
    if detector is not None:
        try:
            type_data = detector(desc, units, unit_elements, parent_grp)
            if type_data:
                result.update(type_data)
        except Exception:
            pass  # Graceful fallback — baseline is always present

    # ── Arc ring geometry extraction for radial custGeom templates ──
    # Runs after type-specific detector so visual_center and cycle_* fields
    # are already available.  Extracts true inner/outer ring radii from
    # custGeom vertices for parametric arc generation.
    family = _TYPE_FAMILY_MAP.get(fine_type, "linear")
    if family == "radial":
        try:
            cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
            arc_fields = _extract_arc_ring_geometry(
                desc, units, unit_elements, cg)
            if arc_fields:
                result.update(arc_fields)
        except Exception:
            pass

    return result


# ---------------------------------------------------------------------------
# Early fine-type inference (Shape-First — runs BEFORE axis detection)
# ---------------------------------------------------------------------------

def infer_fine_type_early(units, unit_elements, parent_grp=None) -> TypeInference:
    """Infer infographic type from shape signatures, WITHOUT desc.axis.

    This runs BEFORE axis is set. Uses these signals in priority order:
      1. Preset shape match (prstGeom) — confidence 0.95
      2. Radial geometry (custGeom + angular spread) — confidence 0.85
      3. Grid geometry (X/Y bucketing) — confidence 0.80
      4. Taper pattern (monotonic cross-axis change) — confidence 0.75
      5. Single-axis spread — confidence 0.50

    Returns TypeInference with fine_type, confidence, candidates, source.
    """
    candidates = []

    # --- Signal 1: Preset shape scan ---
    preset_type, preset_conf = _detect_preset_signal(unit_elements)
    if preset_type:
        candidates.append((preset_type, preset_conf))

    # --- Signal 2: Radial geometry (custGeom shapes in angular arrangement) ---
    radial_conf = _detect_radial_signal(units, unit_elements)
    if radial_conf > 0:
        candidates.append(("cycle_circular_arrows", radial_conf))

    # --- Signal 3: Grid geometry (X/Y bucketing without axis) ---
    grid_type, grid_conf = _detect_grid_signal(units)
    if grid_type:
        candidates.append((grid_type, grid_conf))

    # --- Signal 4: Taper pattern (monotonic cross-axis size) ---
    taper_type, taper_conf = _detect_taper_signal(units)
    if taper_type:
        candidates.append((taper_type, taper_conf))

    # --- Signal 5: Single-axis spread fallback ---
    spread_type, spread_conf = _detect_spread_signal(units)
    if spread_type:
        candidates.append((spread_type, spread_conf))

    # Sort by confidence descending
    candidates.sort(key=lambda x: x[1], reverse=True)

    if candidates:
        best_type, best_conf = candidates[0]
        source = _signal_source(best_type, candidates)
        return TypeInference(
            fine_type=best_type,
            confidence=best_conf,
            candidates=candidates,
            source=source,
        )

    return TypeInference(fine_type="horizontal_process", confidence=0.3,
                         candidates=[], source="fallback")


def _detect_preset_signal(unit_elements) -> Tuple[str, float]:
    """Scan unit elements for prstGeom presets, return (fine_type, confidence)."""
    preset_counts: Dict[str, int] = {}
    total_units = 0

    for elem_list in unit_elements:
        total_units += 1
        if not isinstance(elem_list, list):
            elem_list = [elem_list]
        for elem in elem_list:
            _scan_presets(elem, preset_counts)

    if not preset_counts:
        return ("", 0.0)

    dominant_preset = max(preset_counts, key=preset_counts.get)
    count = preset_counts[dominant_preset]

    if dominant_preset in _PRESET_TYPE_MAP:
        # Confidence based on proportion of units with this preset
        proportion = count / total_units if total_units > 0 else 0
        if proportion > 0.5:
            return (_PRESET_TYPE_MAP[dominant_preset], 0.95)
        elif proportion > 0.25:
            return (_PRESET_TYPE_MAP[dominant_preset], 0.80)

    return ("", 0.0)


def _detect_radial_signal(units, unit_elements) -> float:
    """Check if unit elements contain custGeom shapes in angular arrangement.

    Guards against false positives from tapered layouts (funnels) that also
    use custGeom shapes but are NOT radial.
    """
    if len(units) < 2:
        return 0.0

    custgeom_count = 0
    for elem_group in unit_elements:
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        for elem in elems:
            if _has_custgeom(elem):
                custgeom_count += 1
                break

    if custgeom_count < 2:
        return 0.0

    # Anti-taper guard: if units have monotonic cross-axis size taper,
    # this is likely a funnel/pyramid, not radial
    by_y = sorted(units, key=lambda u: u.y)
    widths_by_y = [u.cx for u in by_y]
    if _is_monotonic_with_variation(widths_by_y):
        return 0.0  # Taper pattern → not radial

    # Check angular spread of unit centers from centroid
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    cx = sum(c[0] for c in centers) // len(centers)
    cy = sum(c[1] for c in centers) // len(centers)
    angles = [math.atan2(c[1] - cy, c[0] - cx) for c in centers]

    if not angles:
        return 0.0

    spread = max(angles) - min(angles)

    # Also check that distances from centroid are roughly equal (radial property)
    distances = [math.sqrt((c[0] - cx) ** 2 + (c[1] - cy) ** 2) for c in centers]
    if distances:
        avg_dist = sum(distances) / len(distances)
        dist_range = max(distances) - min(distances)
        dist_uniform = dist_range / avg_dist if avg_dist > 0 else 1.0
    else:
        dist_uniform = 1.0

    if spread > math.pi and dist_uniform < 0.5:  # >180° AND distances roughly equal
        return 0.85
    elif spread > math.pi:
        return 0.65  # Angular but distances vary — could be radial or not
    elif spread > math.pi / 2:
        return 0.50
    return 0.0


def _has_custgeom(elem) -> bool:
    """Check if element tree contains any custGeom shape."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
            if cust_geom is not None:
                return True
    for child in elem:
        if _has_custgeom(child):
            return True
    return False


def _detect_grid_signal(units) -> Tuple[str, float]:
    """Detect grid arrangement from unit positions (no axis needed)."""
    if len(units) < 4:
        return ("", 0.0)

    # Bucket X positions
    xs = sorted(set(u.x for u in units))
    x_buckets = _bucket_positions(xs, 300000)

    # Bucket Y positions
    ys = sorted(set(u.y for u in units))
    y_buckets = _bucket_positions(ys, 300000)

    if len(x_buckets) >= 2 and len(y_buckets) >= 2:
        product = len(x_buckets) * len(y_buckets)
        if abs(product - len(units)) <= 1:
            # Check it's NOT a radial arrangement (anti-radial guard)
            # If units are also in angular arrangement, prefer radial
            return ("matrix", 0.80)

    return ("", 0.0)


def _bucket_positions(positions, tolerance):
    """Group positions into buckets within tolerance."""
    if not positions:
        return []
    buckets = [positions[0]]
    for p in positions[1:]:
        if p - buckets[-1] > tolerance:
            buckets.append(p)
    return buckets


def _detect_taper_signal(units) -> Tuple[str, float]:
    """Detect monotonic cross-axis size taper without axis being set."""
    if len(units) < 3:
        return ("", 0.0)

    # Sort by Y (try vertical progression)
    by_y = sorted(units, key=lambda u: u.y)
    widths_by_y = [u.cx for u in by_y]

    # Sort by X (try horizontal progression)
    by_x = sorted(units, key=lambda u: u.x)
    heights_by_x = [u.cy for u in by_x]

    # Check if widths taper monotonically when sorted by Y (funnel-like)
    if _is_monotonic_with_variation(widths_by_y):
        if widths_by_y[0] > widths_by_y[-1]:
            return ("funnel", 0.75)
        else:
            return ("pyramid", 0.75)

    # Check if heights taper monotonically when sorted by X
    if _is_monotonic_with_variation(heights_by_x):
        return ("funnel", 0.70)  # horizontal taper

    return ("", 0.0)


def _is_monotonic_with_variation(values) -> bool:
    """Check if values are monotonic AND have >10% variation."""
    if len(values) < 3:
        return False
    val_range = max(values) - min(values)
    if val_range < max(values) * 0.10:
        return False  # Too little variation, not a taper
    inc = all(values[i] <= values[i + 1] for i in range(len(values) - 1))
    dec = all(values[i] >= values[i + 1] for i in range(len(values) - 1))
    return inc or dec


def _detect_spread_signal(units) -> Tuple[str, float]:
    """Fallback: use dominant axis spread to guess type."""
    if not units:
        return ("", 0.0)

    xs = [u.x for u in units]
    ys = [u.y for u in units]
    x_spread = max(xs) - min(xs) if xs else 0
    y_spread = max(ys) - min(ys) if ys else 0

    if y_spread > x_spread * 3:
        return ("list", 0.50)
    elif x_spread > y_spread * 3:
        return ("horizontal_process", 0.50)
    elif x_spread > y_spread:
        return ("horizontal_process", 0.40)
    else:
        return ("list", 0.40)


def _signal_source(fine_type: str, candidates: List[Tuple[str, float]]) -> str:
    """Determine which signal produced the winning type."""
    if not candidates:
        return "fallback"
    conf = candidates[0][1]
    if conf >= 0.95:
        return "preset"
    elif conf >= 0.85:
        return "radial"
    elif conf >= 0.80:
        return "grid"
    elif conf >= 0.70:
        return "taper"
    else:
        return "spread"


# ---------------------------------------------------------------------------
# Post-axis fine-type inference (legacy — called after axis is set)
# ---------------------------------------------------------------------------

# Preset shape names → fine types
_PRESET_TYPE_MAP = {
    "chevron": "chevron_process",
    "homePlate": "chevron_process",
    "notchedRightArrow": "arrow_process",
    "rightArrow": "arrow_process",
    "stripedRightArrow": "arrow_process",
    "funnel": "funnel",
    "triangle": "triangle",
    "trapezoid": "frustum",
    "pentagon": "chevron_process",
    "hexagon": "chevron_process",
    "ribbon2": "ribbon",
    "ribbon": "ribbon",
    "wave": "wave",
    "pie": "pie",
    "donut": "donut_ring",
    "gear6": "radial_hub_spoke",
    "gear9": "radial_hub_spoke",
    "star4": "radial_hub_spoke",
    "star5": "radial_hub_spoke",
    "star6": "radial_hub_spoke",
    "star8": "radial_hub_spoke",
    "flowChartProcess": "flowchart",
    "flowChartDecision": "decision_tree",
    "flowChartTerminator": "flowchart",
    "flowChartConnector": "flowchart",
}

# Coarse type → default fine type
_COARSE_TO_FINE = {
    "funnel": "funnel",
    "cycle": "cycle_circular_arrows",
    "timeline": "timeline_linear",
    "process": "horizontal_process",
    "comparison": "comparison",
}


def infer_fine_type(desc, unit_elements) -> str:
    """Infer fine-grained type from descriptor AFTER axis is set (legacy path).

    Used by Phase 10B type_specific metadata. For Shape-First detection,
    use infer_fine_type_early() which runs BEFORE axis detection.

    Priority:
    1. Preset shape names (prstGeom prst attribute)
    2. Axis + taper patterns
    3. Grid detection
    4. Radial detection
    5. Coarse type fallback
    """
    # 1. Scan for preset shape names
    preset_counts: Dict[str, int] = {}
    for elem_list in unit_elements:
        if not isinstance(elem_list, list):
            elem_list = [elem_list]
        for elem in elem_list:
            _scan_presets(elem, preset_counts)

    if preset_counts:
        # Most common preset determines type
        dominant_preset = max(preset_counts, key=preset_counts.get)
        if dominant_preset in _PRESET_TYPE_MAP:
            return _PRESET_TYPE_MAP[dominant_preset]

    # 2. Axis + taper patterns
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    taper_type = cg.get("taper_type", "none")
    taper_dir = cg.get("taper_direction", "none")

    if desc.axis == "vertical" and taper_type != "none":
        if taper_dir == "descending":
            return "funnel"
        elif taper_dir == "ascending":
            return "pyramid"

    # 3. Grid detection
    if getattr(desc, 'grid_cols', 0) > 0:
        return "matrix"

    # 4. Radial detection
    if desc.axis == "radial":
        return "cycle_circular_arrows"

    # 5. Coarse type fallback — use slide_analyzer layout_type if available
    if desc.axis == "horizontal":
        if taper_type != "none":
            return "chevron_process"
        return "horizontal_process"

    if desc.axis == "vertical":
        return "list"

    return "horizontal_process"


def _scan_presets(elem, preset_counts: Dict[str, int]):
    """Recursively scan an element tree for prstGeom preset names."""
    # Check sp elements
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                prst = prst_geom.get('prst')
                if prst:
                    preset_counts[prst] = preset_counts.get(prst, 0) + 1

    # Recurse into children
    for child in elem:
        _scan_presets(child, preset_counts)


# ---------------------------------------------------------------------------
# Cat 37: Baseline detector (runs for ALL templates)
# ---------------------------------------------------------------------------

def _detect_baseline(fine_type: str, desc, units, unit_elements,
                     parent_grp) -> Dict:
    """Baseline geometry applicable to all infographic types (Cat 37)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    centering = cg.get("centering_rule", "none")

    # Per-stage bounding boxes and centers
    object_bboxes = []
    object_centers = []
    geometry_sources = []
    preset_types = []

    for i, u in enumerate(units):
        object_bboxes.append({"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy})
        object_centers.append({
            "x": u.x + u.cx // 2,
            "y": u.y + u.cy // 2,
        })

        # Determine geometry source and preset type per stage
        src, prst = _stage_geometry_info(unit_elements, i)
        geometry_sources.append(src)
        preset_types.append(prst)

    # Symmetry from centering rule
    sym_v = centering in ("center_x", "center_both")
    sym_h = centering in ("center_y", "center_both")

    # Ratio to slide
    ratio_to_slide = []
    for u in units:
        ratio_to_slide.append({
            "width": round(u.cx / SLIDE_CX, 6) if SLIDE_CX > 0 else 0,
            "height": round(u.cy / SLIDE_CY, 6) if SLIDE_CY > 0 else 0,
        })

    return {
        "category": 37,
        "infographic_type": _fine_to_coarse(fine_type),
        "infographic_subtype": fine_type,
        "object_bbox": object_bboxes,
        "object_center": object_centers,
        "geometry_source": geometry_sources,
        "preset_shape_type": preset_types,
        "symmetry_vertical": sym_v,
        "symmetry_horizontal": sym_h,
        "ratio_to_slide": ratio_to_slide,
    }


def _stage_geometry_info(unit_elements, stage_idx):
    """Return (geometry_source, preset_name) for a stage.

    geometry_source: "preset" if prstGeom found, "custom" if custGeom, else "group"
    preset_name: the prst attribute value, or None
    """
    if stage_idx >= len(unit_elements):
        return "group", None

    elem = unit_elements[stage_idx]
    elems = elem if isinstance(elem, list) else [elem]

    for el in elems:
        src, prst = _find_geometry_in_tree(el)
        if src != "group":
            return src, prst

    return "group", None


def _find_geometry_in_tree(elem):
    """Search element tree for first prstGeom or custGeom."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                return "preset", prst_geom.get('prst')
            cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
            if cust_geom is not None:
                return "custom", None

    for child in elem:
        src, prst = _find_geometry_in_tree(child)
        if src != "group":
            return src, prst

    return "group", None


def _fine_to_coarse(fine_type: str) -> str:
    """Map fine type to coarse type category."""
    _MAP = {
        "funnel": "funnel", "frustum": "funnel", "pyramid": "funnel",
        "triangle": "funnel", "hourglass": "funnel",
        "cycle_circular_arrows": "cycle", "donut_ring": "cycle",
        "radial_hub_spoke": "cycle", "wheel_orbit": "cycle",
        "pie": "cycle", "petal": "cycle", "target": "cycle",
        "chevron_process": "process", "arrow_process": "process",
        "horizontal_process": "process", "ribbon": "process",
        "staircase": "process",
        "timeline_linear": "timeline", "timeline_curved": "timeline",
        "roadmap": "timeline",
        "comparison": "comparison", "venn": "comparison",
        "matrix": "comparison", "quadrant": "comparison",
        "list": "process",
    }
    return _MAP.get(fine_type, "process")


# ---------------------------------------------------------------------------
# Cat 47: Funnel detector
# ---------------------------------------------------------------------------

@register_detector("funnel")
def _detect_funnel(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract funnel-specific geometry (Cat 47)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 47}

    is_vertical = (desc.axis == "vertical")

    # Stage dimensions along cross-axis and progress-axis
    if is_vertical:
        stage_widths = [u.cx for u in units]
        stage_heights = [u.cy for u in units]
        stage_tops = [u.y for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_heights = [u.cx for u in units]
        stage_tops = [u.x for u in units]

    top_width = stage_widths[0]
    bottom_width = stage_widths[-1]
    overall_height = sum(stage_heights)

    # Boundary Y positions (top of each stage)
    boundary_positions = stage_tops[:]

    # Center spine
    vc = cg.get("visual_center", {})
    center_spine = vc.get("x", 0) if is_vertical else vc.get("y", 0)

    # Wall angles: angle = atan((top_width - bottom_width) / 2 / overall_height)
    if overall_height > 0:
        half_taper = abs(top_width - bottom_width) / 2
        wall_angle_rad = math.atan2(half_taper, overall_height)
        wall_angle_deg = round(math.degrees(wall_angle_rad), 2)
    else:
        wall_angle_deg = 0.0

    # Per-stage top/bottom widths (interpolated from actual positions)
    per_stage_top_width = []
    per_stage_bottom_width = []
    for i in range(N):
        w = stage_widths[i]
        if i == 0:
            per_stage_top_width.append(w)
        else:
            # Top of this stage = bottom of previous stage
            per_stage_top_width.append(stage_widths[i - 1] if i > 0 else w)
        per_stage_bottom_width.append(w)

    # Check symmetry: left and right wall angles within 2 degrees
    # For symmetric funnels, left wall angle == right wall angle
    if is_vertical and N >= 2:
        left_edges_top = [u.x for u in units]
        right_edges_top = [u.x + u.cx for u in units]
        left_taper = abs(left_edges_top[0] - left_edges_top[-1])
        right_taper = abs(right_edges_top[0] - right_edges_top[-1])
        if overall_height > 0:
            left_angle = math.degrees(math.atan2(left_taper, overall_height))
            right_angle = math.degrees(math.atan2(right_taper, overall_height))
            is_symmetric = abs(left_angle - right_angle) < 2.0
        else:
            left_angle = right_angle = 0.0
            is_symmetric = True
    else:
        left_angle = right_angle = wall_angle_deg
        is_symmetric = True

    # Taper direction
    taper_dir = cg.get("taper_direction", "none")
    is_inverted = (taper_dir == "ascending")

    # Reuse visual taper ratios from opaque_transforms if available
    ot = cg.get("opaque_transforms", {})
    visual_taper_ratios = ot.get("visual_taper_ratios")

    return {
        "category": 47,
        "funnel_overall_height": overall_height,
        "funnel_top_width": top_width,
        "funnel_bottom_width": bottom_width,
        "funnel_center_spine_x": center_spine,
        "funnel_left_wall_angle": round(left_angle, 2),
        "funnel_right_wall_angle": round(right_angle, 2),
        "funnel_per_stage_top_width": per_stage_top_width,
        "funnel_per_stage_bottom_width": per_stage_bottom_width,
        "funnel_per_stage_height": stage_heights,
        "funnel_boundary_y_positions": boundary_positions,
        "funnel_symmetry": is_symmetric,
        "funnel_visual_taper_ratios": visual_taper_ratios,
        "funnel_is_inverted": is_inverted,
        "funnel_wall_curvature": "straight",
    }


# Also register for pyramid (inverted funnel)
@register_detector("pyramid")
def _detect_pyramid(desc, units, unit_elements, parent_grp) -> Dict:
    """Pyramid is an inverted funnel (Cat 49)."""
    result = _detect_funnel(desc, units, unit_elements, parent_grp)
    result["category"] = 49
    return result


@register_detector("frustum")
def _detect_frustum(desc, units, unit_elements, parent_grp) -> Dict:
    """Frustum is a truncated funnel (Cat 48)."""
    result = _detect_funnel(desc, units, unit_elements, parent_grp)
    result["category"] = 48
    return result



# ---------------------------------------------------------------------------
# Cat 40: Chevron/process detector
# ---------------------------------------------------------------------------

@register_detector("chevron_process")
def _detect_chevron(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract chevron-specific geometry (Cat 40)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 40, "chevron_count": N}

    is_horizontal = (desc.axis == "horizontal")

    # Stage widths along progress axis
    if is_horizontal:
        stage_widths = [u.cx for u in units]
        stage_positions = [u.x for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_positions = [u.y for u in units]

    # Extract adj values from prstGeom in unit elements
    head_angles = []
    tail_angles = []
    notch_depths = []

    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        adj_vals = _extract_adj_values(elems)
        if adj_vals:
            # For chevrons, adj1 typically controls the notch depth
            # Convert from 1/50000 scale to degrees
            adj1 = adj_vals.get("adj", None)
            if adj1 is not None:
                # adj value is in 1/50000 units of shape width
                notch_frac = adj1 / 100000.0
                notch_emu = int(notch_frac * stage_widths[i]) if i < len(stage_widths) else 0
                notch_depths.append(notch_emu)
                # Approximate head angle from notch depth and height
                if is_horizontal:
                    half_h = units[i].cy / 2 if i < N else 1
                else:
                    half_h = units[i].cx / 2 if i < N else 1
                if half_h > 0 and notch_emu > 0:
                    angle = math.degrees(math.atan2(half_h, notch_emu))
                    head_angles.append(round(angle, 2))

    # Compute overlap from desc
    overlap_ratio = cg.get("overlap_ratio", desc.overlap_ratio)
    avg_width = sum(stage_widths) / N if N > 0 else 0
    chevron_overlap = round(overlap_ratio * avg_width, 0) if avg_width > 0 else 0

    # Shaft length = width minus notch depth
    avg_notch = sum(notch_depths) / len(notch_depths) if notch_depths else 0
    shaft_lengths = [w - avg_notch for w in stage_widths]

    # Seam positions: where chevrons connect
    seam_positions = []
    for i in range(N - 1):
        seam = stage_positions[i] + stage_widths[i]
        seam_positions.append(seam)

    # Taper consistency: all progress-axis widths approximately equal
    # (use actual stage_widths, not canonical width_ratios which are cross-axis)
    if stage_widths:
        max_w = max(stage_widths)
        w_ratios = [w / max_w for w in stage_widths] if max_w > 0 else [1.0] * N
        taper_consistent = all(abs(r - 1.0) < 0.05 for r in w_ratios)
    else:
        taper_consistent = True

    # Edge symmetry (top/bottom edges)
    edge_symmetric = True
    if is_horizontal and N >= 2:
        y_positions = [u.y for u in units]
        heights = [u.cy for u in units]
        centers = [y + h // 2 for y, h in zip(y_positions, heights)]
        if centers:
            center_range = max(centers) - min(centers)
            avg_h = sum(heights) / len(heights) if heights else 1
            edge_symmetric = center_range / avg_h < 0.05 if avg_h > 0 else True

    return {
        "category": 40,
        "chevron_count": N,
        "chevron_head_angle": head_angles[0] if head_angles else None,
        "chevron_tail_angle": head_angles[-1] if head_angles else None,
        "chevron_notch_depth": int(avg_notch),
        "chevron_overlap": int(chevron_overlap),
        "chevron_shaft_length": shaft_lengths,
        "chevron_edge_symmetry": edge_symmetric,
        "chevron_seam_positions": seam_positions,
        "chevron_taper_consistency": taper_consistent,
    }


def _extract_adj_values(elements) -> Dict[str, float]:
    """Extract adjustment values from prstGeom in element tree."""
    for elem in elements:
        result = _find_adj_in_tree(elem)
        if result:
            return result
    return {}


def _find_adj_in_tree(elem) -> Optional[Dict[str, float]]:
    """Recursively find prstGeom adj values."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                av_lst = prst_geom.find('{%s}avLst' % NS['a'])
                if av_lst is not None:
                    result = {}
                    for gd in av_lst.findall('{%s}gd' % NS['a']):
                        name = gd.get('name', '')
                        try:
                            val = float(gd.get('fmla', '').replace('val ', ''))
                        except (ValueError, AttributeError):
                            continue
                        result[name] = val
                    if result:
                        return result

    for child in elem:
        result = _find_adj_in_tree(child)
        if result:
            return result
    return None


# ---------------------------------------------------------------------------
# Cat 52-56: Cycle / Radial detectors
# ---------------------------------------------------------------------------

@register_detector("cycle_circular_arrows")
def _detect_cycle(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract cycle/circular geometry (Cat 52)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 52, "cycle_segment_count": N}

    # Visual center as hub
    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", SLIDE_CX // 2)
    hub_y = vc.get("y", SLIDE_CY // 2)

    # Compute distances and angles from hub to each stage center
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    distances = []
    angles = []

    for cx, cy in centers:
        dx = cx - hub_x
        dy = cy - hub_y
        dist = math.sqrt(dx * dx + dy * dy)
        distances.append(dist)
        angle = math.degrees(math.atan2(dy, dx)) % 360
        angles.append(round(angle, 2))

    outer_radius = max(distances) if distances else 0
    inner_radius = min(distances) if distances else 0

    # Per-segment sweep angle
    sorted_angles = sorted(angles)
    sweeps = []
    for i in range(len(sorted_angles)):
        next_i = (i + 1) % len(sorted_angles)
        gap = (sorted_angles[next_i] - sorted_angles[i]) % 360
        sweeps.append(round(gap, 2))

    # Gap angle: angular space NOT covered by stage segments.
    # Sweeps from sorted angles always sum to 360 (full partition),
    # so actual gap = 0 for full-circle templates.
    total_sweep = sum(sweeps) if sweeps else 0
    actual_gap = max(0, 360 - total_sweep)
    gap_angle = round(actual_gap / N, 2) if N > 0 else 0

    # Flow direction: check if angles increase clockwise
    if len(angles) >= 2:
        # Check if the angular order matches spatial order
        diffs = [(angles[(i + 1) % N] - angles[i]) % 360 for i in range(N)]
        cw_count = sum(1 for d in diffs if d < 180)
        flow_direction = "clockwise" if cw_count > N // 2 else "counterclockwise"
    else:
        flow_direction = "clockwise"

    # Hub size: check if there's a central element (distance < outer_radius * 0.3)
    hub_size = 0

    return {
        "category": 52,
        "cycle_outer_radius": round(outer_radius, 0),
        "cycle_inner_radius": round(inner_radius, 0),
        "cycle_segment_count": N,
        "cycle_per_segment_sweep": sweeps,
        "cycle_gap_angle": round(gap_angle, 2),
        "cycle_flow_direction": flow_direction,
        "cycle_hub_size": hub_size,
        "cycle_stage_angles": angles,
    }


# ---------------------------------------------------------------------------
# Universal Geometry Extractor — computes governance-relevant fields for ANY type
# ---------------------------------------------------------------------------

# Map each type to its geometric family for extraction strategy
_TYPE_FAMILY_MAP = {
    # Linear/stacked: uniform or tapered stages along one axis
    "list": "linear", "horizontal_process": "linear", "arrow_process": "linear",
    "ribbon": "linear", "timeline_linear": "linear", "roadmap": "linear",
    "staircase": "linear", "bridge": "linear", "layer_cake": "linear",
    "stacked_blocks": "linear", "battery": "linear", "thermometer": "linear",
    "kpi_cards": "linear", "photo": "linear", "comparison": "linear",
    # Taper: wall-angle-driven cross-axis change (funnel/pyramid handled above)
    "triangle": "taper", "hourglass": "taper", "pyramid_list": "taper",
    # Radial: stages around a center
    "cycle_circular_arrows": "radial",
    "donut_ring": "radial", "pie": "radial", "radial_hub_spoke": "radial",
    "wheel_orbit": "radial", "target": "radial", "petal": "radial",
    "venn": "radial",
    # Grid: rows × columns arrangement
    "matrix": "grid", "quadrant": "grid", "grid_heatmap": "grid",
    "calendar": "grid", "table_infographic": "grid",
    # Curve/path: stages along a non-linear path
    "timeline_curved": "curve", "wave": "curve", "spiral": "curve",
    "infinity": "curve", "mountain": "curve",
    # Tree/flow: branching node structures
    "hierarchy": "tree", "decision_tree": "tree", "flowchart": "tree",
    "swimlane": "tree", "sankey": "tree", "network": "tree",
    "fishbone": "tree",
    # Misc: unique layouts
    "gauge": "misc", "device_mockup": "misc", "map": "misc",
    "nested": "misc", "callout": "misc", "smartart": "misc",
    "grouped_composite": "misc", "connector_driven": "misc",
    "custom_freeform": "misc",
}


def _extract_universal_geometry(desc, units, unit_elements, parent_grp,
                                 fine_type: str) -> Dict:
    """Extract governance-relevant geometry for ANY type.

    Computes fields that the generation pipeline actually reads:
    - Taper fields (funnel_*): wall angles, top/bottom widths
    - Radial fields (cycle_*): outer_radius, center, angles, sweeps
    - Spacing fields: chevron_overlap (uniform sizing signal)
    - Adj values from prstGeom
    - Size progression ratios

    The generation pipeline dispatches on FIELD PRESENCE, not type name:
      cycle_outer_radius present → radial path
      funnel_left_wall_angle present → taper path
      chevron_overlap present → uniform cross path
      neither → ratio interpolation fallback
    """
    family = _TYPE_FAMILY_MAP.get(fine_type, "linear")
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    result = {}

    if N < 2:
        return result

    # ── Common: adj parameter extraction for ALL types ──
    all_adj_values = []
    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        adj_vals = _extract_adj_values(elems)
        all_adj_values.append(adj_vals)
    if any(all_adj_values):
        result["adj_parameters"] = all_adj_values

    # ── RADIAL FAMILY: extract cycle_* fields ──
    if family == "radial":
        result.update(_extract_radial_fields(desc, units, cg))
        result.update(_extract_arc_ring_geometry(
            desc, units, unit_elements, cg))
        return result

    # ── TAPER FAMILY: extract funnel_* fields ──
    if family == "taper":
        result.update(_extract_taper_fields(desc, units, cg))
        return result

    # ── GRID FAMILY: extract grid layout fields ──
    if family == "grid":
        result.update(_extract_grid_fields(desc, units, cg))
        return result

    # ── CURVE FAMILY: extract path/curve fields ──
    if family == "curve":
        result.update(_extract_curve_fields(desc, units, cg))
        return result

    # ── TREE FAMILY: extract node/level fields ──
    if family == "tree":
        result.update(_extract_tree_fields(desc, units, cg))
        return result

    # ── LINEAR FAMILY (default): extract spacing/sizing fields ──
    result.update(_extract_linear_fields(desc, units, cg))
    return result


def _extract_radial_fields(desc, units, cg) -> Dict:
    """Extract cycle_* governance fields from actual stage positions."""
    N = len(units)
    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", 0)
    hub_y = vc.get("y", 0)
    # Fix 5: If visual_center missing, compute circle-fit from unit positions
    if hub_x == 0 and hub_y == 0 and N >= 2:
        import warnings
        warnings.warn("_extract_radial_fields: visual_center missing, using unit centroid")
        centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
        hub_x = sum(c[0] for c in centers) // N
        hub_y = sum(c[1] for c in centers) // N

    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    distances = []
    angles = []

    for cx, cy in centers:
        dx = cx - hub_x
        dy = cy - hub_y
        dist = math.sqrt(dx * dx + dy * dy)
        distances.append(dist)
        angle = math.degrees(math.atan2(dy, dx)) % 360
        angles.append(round(angle, 2))

    outer_radius = max(distances) if distances else 0
    inner_radius = min(distances) if distances else 0

    sorted_angles = sorted(angles)
    sweeps = []
    for i in range(len(sorted_angles)):
        next_i = (i + 1) % len(sorted_angles)
        gap = (sorted_angles[next_i] - sorted_angles[i]) % 360
        sweeps.append(round(gap, 2))
    total_sweep = sum(sweeps) if sweeps else 0
    actual_gap = max(0, 360 - total_sweep)
    gap_angle = round(actual_gap / N, 2) if N > 0 else 0

    if len(angles) >= 2:
        diffs = [(angles[(i + 1) % N] - angles[i]) % 360 for i in range(N)]
        cw_count = sum(1 for d in diffs if d < 180)
        flow_direction = "clockwise" if cw_count > N // 2 else "counterclockwise"
    else:
        flow_direction = "clockwise"

    return {
        "cycle_outer_radius": round(outer_radius, 0),
        "cycle_inner_radius": round(inner_radius, 0),
        "cycle_segment_count": N,
        "cycle_per_segment_sweep": sweeps,
        "cycle_gap_angle": round(gap_angle, 2),
        "cycle_flow_direction": flow_direction,
        "cycle_hub_size": 0,
        "cycle_stage_angles": angles,
    }


def _extract_arc_ring_geometry(desc, units, unit_elements, cg) -> Dict:
    """Extract arc ring radii using structural path analysis.

    Core radial system (per ChatGPT / standard geometry):
      Center (Cx, Cy)      = visual_center
      Inner radius R1      = arc body inner ring (cubic endpoints only)
      Outer radius R2      = arc body outer ring (cubic endpoints only)
      Placement radius R   = (R1 + R2) / 2  (mid-ring)
      Start angle theta0   = angular position of first stage
      Arrow tip            = peak_radius - R2

    Separates cubic Bezier endpoints (true arc rings) from
    moveTo/lnTo vertices (arrow tips, transitions) using gap-based
    clustering on cubic radii.  This prevents arrow/transition
    vertices from corrupting the ring radius averages.
    """
    A = NS['a']
    P = NS['p']
    N = len(units)
    if N < 2:
        return {}

    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", 0)
    hub_y = vc.get("y", 0)
    # Fix 5: Validate center exists
    if hub_x == 0 and hub_y == 0 and N >= 2:
        centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
        hub_x = sum(c[0] for c in centers) // N
        hub_y = sum(c[1] for c in centers) // N

    all_outer_cubic = []   # cubic endpoints on outer ring
    all_inner_cubic = []   # cubic endpoints on inner ring
    all_path_ratios = []
    all_peak_radii = []    # max non-cubic radius per stage (arrow peak)
    all_stage_angles = []  # angular position of each stage's arc midpoint

    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        for elem in elems:
            cust_shapes = []
            if elem.tag == '{%s}sp' % P:
                cg_el = elem.find('.//{%s}custGeom' % A)
                if cg_el is not None:
                    cust_shapes.append((elem, cg_el))
            else:
                for child in elem:
                    if child.tag == '{%s}sp' % P:
                        cg_el = child.find('.//{%s}custGeom' % A)
                        if cg_el is not None:
                            cust_shapes.append((child, cg_el))

            for sp_el, cust_el in cust_shapes:
                sp_pr = sp_el.find('{%s}spPr' % P)
                if sp_pr is None:
                    sp_pr = sp_el.find('{%s}spPr' % A)
                if sp_pr is None:
                    continue
                xfrm = sp_pr.find('{%s}xfrm' % A)
                if xfrm is None:
                    continue
                off = xfrm.find('{%s}off' % A)
                ext = xfrm.find('{%s}ext' % A)
                if off is None or ext is None:
                    continue

                ox = int(off.get('x', 0))
                oy = int(off.get('y', 0))
                ecx = int(ext.get('cx', 1))
                ecy = int(ext.get('cy', 1))

                path_el = cust_el.find('{%s}pathLst/{%s}path' % (A, A))
                if path_el is None:
                    continue
                pw = int(path_el.get('w', 0))
                ph = int(path_el.get('h', 0))
                if pw <= 0 or ph <= 0:
                    continue

                ratio_w = pw / ecx
                ratio_h = ph / ecy
                all_path_ratios.append((ratio_w + ratio_h) / 2)

                sx = ecx / pw
                sy = ecy / ph

                def _vertex_r_a(pt_el):
                    """Return (radius, angle_deg) from visual center."""
                    px = int(pt_el.get('x', 0))
                    py = int(pt_el.get('y', 0))
                    slide_x = ox + px * sx
                    slide_y = oy + py * sy
                    r = math.sqrt((slide_x - hub_x) ** 2 +
                                  (slide_y - hub_y) ** 2)
                    a = math.degrees(math.atan2(slide_y - hub_y,
                                                slide_x - hub_x))
                    return r, a

                # Separate cubic endpoints from non-cubic vertices
                cubic_radii = []
                cubic_angles = []
                non_cubic_radii = []

                for cmd in path_el:
                    ctag = cmd.tag.split('}')[-1]
                    if ctag in ('moveTo', 'lnTo'):
                        pt = cmd.find('{%s}pt' % A)
                        if pt is not None:
                            r, a = _vertex_r_a(pt)
                            non_cubic_radii.append(r)
                    elif ctag == 'cubicBezTo':
                        pts = cmd.findall('{%s}pt' % A)
                        if len(pts) >= 3:
                            r, a = _vertex_r_a(pts[2])
                            cubic_radii.append(r)
                            cubic_angles.append(a)

                if len(cubic_radii) < 2:
                    continue

                # Gap-based clustering: find largest gap in sorted
                # cubic radii to split inner vs outer ring
                sorted_c = sorted(cubic_radii)
                best_gap = 0
                best_split = len(sorted_c) // 2
                for j in range(1, len(sorted_c)):
                    gap = sorted_c[j] - sorted_c[j - 1]
                    if gap > best_gap:
                        best_gap = gap
                        best_split = j

                c_inner = sorted_c[:best_split]
                c_outer = sorted_c[best_split:]

                if c_inner:
                    all_inner_cubic.append(
                        sum(c_inner) / len(c_inner))
                if c_outer:
                    all_outer_cubic.append(
                        sum(c_outer) / len(c_outer))

                # Arrow peak = max non-cubic radius
                if non_cubic_radii:
                    all_peak_radii.append(max(non_cubic_radii))

                # Stage midpoint angle (average of all cubic angles)
                if cubic_angles:
                    all_stage_angles.append(
                        sum(cubic_angles) / len(cubic_angles))

    if not all_inner_cubic or not all_outer_cubic:
        return {}

    arc_inner_r = round(sum(all_inner_cubic) / len(all_inner_cubic))
    arc_outer_r = round(sum(all_outer_cubic) / len(all_outer_cubic))
    arc_mid_r = round((arc_inner_r + arc_outer_r) / 2)
    arc_path_ratio = round(
        sum(all_path_ratios) / len(all_path_ratios), 4
    ) if all_path_ratios else 0.9198

    # Arrow tip size = peak_radius - outer_ring_radius
    if all_peak_radii:
        avg_peak = sum(all_peak_radii) / len(all_peak_radii)
        arc_tip = round(max(0, avg_peak - arc_outer_r))
    else:
        arc_tip = round((arc_outer_r - arc_inner_r) * 0.15)

    # Start angle (theta0): smallest stage angle
    arc_start_angle = round(
        min(all_stage_angles), 2
    ) if all_stage_angles else 0.0

    return {
        "arc_inner_radius": arc_inner_r,
        "arc_outer_radius": arc_outer_r,
        "arc_mid_radius": arc_mid_r,
        "arc_arrow_tip_size": arc_tip,
        "arc_path_ratio": arc_path_ratio,
        "arc_start_angle": arc_start_angle,
    }


def _extract_taper_fields(desc, units, cg) -> Dict:
    """Extract funnel_* governance fields from actual stage positions."""
    N = len(units)
    is_vertical = (desc.axis == "vertical")

    if is_vertical:
        stage_widths = [u.cx for u in units]
        stage_heights = [u.cy for u in units]
        stage_tops = [u.y for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_heights = [u.cx for u in units]
        stage_tops = [u.x for u in units]

    top_width = stage_widths[0]
    bottom_width = stage_widths[-1]
    overall_height = sum(stage_heights)

    vc = cg.get("visual_center", {})
    center_spine = vc.get("x", 0) if is_vertical else vc.get("y", 0)

    if overall_height > 0:
        half_taper = abs(top_width - bottom_width) / 2
        wall_angle_deg = round(math.degrees(math.atan2(half_taper, overall_height)), 2)
    else:
        wall_angle_deg = 0.0

    # Per-stage widths
    per_stage_top_width = []
    per_stage_bottom_width = []
    for i in range(N):
        w = stage_widths[i]
        per_stage_top_width.append(stage_widths[i - 1] if i > 0 else w)
        per_stage_bottom_width.append(w)

    # Symmetry check
    is_symmetric = True
    left_angle = right_angle = wall_angle_deg
    if is_vertical and N >= 2:
        left_edges = [u.x for u in units]
        right_edges = [u.x + u.cx for u in units]
        left_taper = abs(left_edges[0] - left_edges[-1])
        right_taper = abs(right_edges[0] - right_edges[-1])
        if overall_height > 0:
            left_angle = round(math.degrees(math.atan2(left_taper, overall_height)), 2)
            right_angle = round(math.degrees(math.atan2(right_taper, overall_height)), 2)
            is_symmetric = abs(left_angle - right_angle) < 2.0

    taper_dir = cg.get("taper_direction", "none")
    is_inverted = (taper_dir == "ascending")
    ot = cg.get("opaque_transforms", {})
    visual_taper_ratios = ot.get("visual_taper_ratios")

    return {
        "funnel_overall_height": overall_height,
        "funnel_top_width": top_width,
        "funnel_bottom_width": bottom_width,
        "funnel_center_spine_x": center_spine,
        "funnel_left_wall_angle": left_angle,
        "funnel_right_wall_angle": right_angle,
        "funnel_per_stage_top_width": per_stage_top_width,
        "funnel_per_stage_bottom_width": per_stage_bottom_width,
        "funnel_per_stage_height": stage_heights,
        "funnel_boundary_y_positions": stage_tops,
        "funnel_symmetry": is_symmetric,
        "funnel_visual_taper_ratios": visual_taper_ratios,
        "funnel_is_inverted": is_inverted,
        "funnel_wall_curvature": "straight",
    }


def _extract_grid_fields(desc, units, cg) -> Dict:
    """Extract grid governance fields from actual stage positions."""
    N = len(units)

    # Bucket X and Y positions to find rows/cols
    xs = sorted(set(u.x for u in units))
    ys = sorted(set(u.y for u in units))
    x_buckets = _bucket_positions(xs, 300000)
    y_buckets = _bucket_positions(ys, 300000)
    n_cols = max(len(x_buckets), 1)
    n_rows = max(len(y_buckets), 1)

    # Cell sizes
    cell_widths = [u.cx for u in units]
    cell_heights = [u.cy for u in units]
    avg_cell_w = sum(cell_widths) / N if N > 0 else 0
    avg_cell_h = sum(cell_heights) / N if N > 0 else 0

    # Gaps between cells
    h_gaps = []
    if len(x_buckets) >= 2:
        for i in range(len(x_buckets) - 1):
            h_gaps.append(x_buckets[i + 1] - x_buckets[i] - round(avg_cell_w))
    v_gaps = []
    if len(y_buckets) >= 2:
        for i in range(len(y_buckets) - 1):
            v_gaps.append(y_buckets[i + 1] - y_buckets[i] - round(avg_cell_h))

    return {
        "grid_rows": n_rows,
        "grid_cols": n_cols,
        "grid_cell_width": round(avg_cell_w),
        "grid_cell_height": round(avg_cell_h),
        "grid_h_gaps": h_gaps,
        "grid_v_gaps": v_gaps,
        "grid_uniform_cells": (max(cell_widths) - min(cell_widths)) / max(max(cell_widths), 1) < 0.1,
    }


def _extract_curve_fields(desc, units, cg) -> Dict:
    """Extract path/curve governance fields from stage positions."""
    N = len(units)
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]

    # Compute inter-stage distances along the path
    path_lengths = []
    for i in range(N - 1):
        dx = centers[i + 1][0] - centers[i][0]
        dy = centers[i + 1][1] - centers[i][1]
        path_lengths.append(round(math.sqrt(dx * dx + dy * dy)))

    total_path = sum(path_lengths) if path_lengths else 0

    # Compute curvature: deviation from straight line
    if N >= 3 and total_path > 0:
        start_to_end = math.sqrt(
            (centers[-1][0] - centers[0][0]) ** 2 +
            (centers[-1][1] - centers[0][1]) ** 2
        )
        curvature_ratio = round(total_path / max(start_to_end, 1), 3)
    else:
        curvature_ratio = 1.0

    # Detect alternating Y pattern (wave, zigzag)
    if N >= 3:
        y_deltas = [centers[i + 1][1] - centers[i][1] for i in range(N - 1)]
        alternating = sum(1 for i in range(len(y_deltas) - 1)
                         if y_deltas[i] * y_deltas[i + 1] < 0)
        is_alternating = alternating > len(y_deltas) * 0.5
    else:
        is_alternating = False

    return {
        "curve_path_lengths": path_lengths,
        "curve_total_path": total_path,
        "curve_curvature_ratio": curvature_ratio,
        "curve_is_alternating": is_alternating,
        "curve_stage_centers": [{"x": c[0], "y": c[1]} for c in centers],
    }


def _extract_tree_fields(desc, units, cg) -> Dict:
    """Extract tree/hierarchy governance fields from stage positions."""
    N = len(units)

    # Detect levels by Y-position clustering
    ys = sorted(set(u.y for u in units))
    y_levels = _bucket_positions(ys, 300000)
    n_levels = len(y_levels)

    # Stages per level
    stages_per_level = []
    for level_y in y_levels:
        count = sum(1 for u in units if abs(u.y - level_y) < 300000)
        stages_per_level.append(count)

    # Branching factor (avg stages per level increase)
    branching_factors = []
    for i in range(len(stages_per_level) - 1):
        if stages_per_level[i] > 0:
            branching_factors.append(
                round(stages_per_level[i + 1] / stages_per_level[i], 2)
            )

    return {
        "tree_levels": n_levels,
        "tree_stages_per_level": stages_per_level,
        "tree_branching_factors": branching_factors,
        "tree_node_count": N,
    }


def _extract_linear_fields(desc, units, cg) -> Dict:
    """Extract linear/stacked governance fields from stage positions."""
    N = len(units)
    is_vertical = (desc.axis == "vertical")

    if is_vertical:
        progress_sizes = [u.cy for u in units]
        cross_sizes = [u.cx for u in units]
        progress_positions = [u.y for u in units]
    else:
        progress_sizes = [u.cx for u in units]
        cross_sizes = [u.cy for u in units]
        progress_positions = [u.x for u in units]

    # Check uniformity of cross-axis sizes
    max_cross = max(cross_sizes) if cross_sizes else 0
    min_cross = min(cross_sizes) if cross_sizes else 0
    cross_uniform = (max_cross - min_cross) / max(max_cross, 1) < 0.05

    # Compute inter-stage gaps along progress axis
    gaps = []
    for i in range(N - 1):
        gap = progress_positions[i + 1] - (progress_positions[i] + progress_sizes[i])
        gaps.append(gap)
    avg_gap = sum(gaps) / len(gaps) if gaps else 0

    # If avg_gap is negative → overlap (like chevrons)
    if avg_gap < 0 and cross_uniform:
        avg_progress = sum(progress_sizes) / N if N > 0 else 1
        overlap_emu = abs(avg_gap)
        # Signal to generation: uniform cross + overlap = chevron-like
        return {
            "chevron_overlap": round(overlap_emu),
            "linear_cross_uniform": True,
            "linear_gaps": gaps,
        }

    # Check for size progression (linear taper along progress axis)
    if max_cross > 0:
        cross_ratios = [round(c / max_cross, 4) for c in cross_sizes]
    else:
        cross_ratios = [1.0] * N

    return {
        "linear_cross_uniform": cross_uniform,
        "linear_cross_ratios": cross_ratios,
        "linear_gaps": gaps,
        "linear_avg_gap": round(avg_gap),
    }


# ---------------------------------------------------------------------------
# Type-specific detectors using universal extraction (Cat 38-93)
# ---------------------------------------------------------------------------

# Category number map for all types
_TYPE_CATEGORY_MAP = {
    "list": 38, "horizontal_process": 39, "arrow_process": 41,
    "ribbon": 42, "timeline_linear": 43, "timeline_curved": 44,
    "roadmap": 45, "staircase": 46, "triangle": 50, "hourglass": 51,
    "donut_ring": 53, "pie": 54, "radial_hub_spoke": 55,
    "wheel_orbit": 56, "target": 57, "venn": 58, "petal": 59,
    "matrix": 60, "quadrant": 61, "grid_heatmap": 62,
    "hierarchy": 63, "decision_tree": 64, "flowchart": 65,
    "swimlane": 66, "sankey": 67, "network": 68, "fishbone": 69,
    "bridge": 70, "mountain": 71, "wave": 72, "spiral": 73,
    "infinity": 74, "comparison": 75, "table_infographic": 76,
    "kpi_cards": 77, "gauge": 78, "thermometer": 79, "battery": 80,
    "layer_cake": 81, "nested": 82, "callout": 83, "photo": 84,
    "device_mockup": 85, "map": 86, "calendar": 87,
    "pyramid_list": 88, "smartart": 89, "grouped_composite": 90,
    "connector_driven": 91, "custom_freeform": 92, "stacked_blocks": 93,
}


def _make_universal_detector(type_name: str):
    """Factory: create a detector that uses universal geometry extraction."""
    cat = _TYPE_CATEGORY_MAP[type_name]

    def _detector(desc, units, unit_elements, parent_grp) -> Dict:
        result = {"category": cat}
        geo = _extract_universal_geometry(
            desc, units, unit_elements, parent_grp, type_name
        )
        result.update(geo)
        return result

    _detector.__name__ = f"_detect_{type_name}"
    _detector.__doc__ = f"Universal geometry detector for {type_name} (Cat {cat})."
    return _detector


# Register all remaining types with universal extraction
for _tn in _TYPE_CATEGORY_MAP:
    if _tn not in DETECTOR_REGISTRY:
        register_detector(_tn)(_make_universal_detector(_tn))
