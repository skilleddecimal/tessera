#!/usr/bin/env python3
"""
LayoutDescriptor - Shape-agnostic template learning and generation.

Extracts layout rules from ANY PPTX infographic template into a serializable
descriptor, then uses that descriptor to generate scaled versions.

Two phases:
  1. LEARN: template XML -> LayoutDescriptor (JSON-serializable)
  2. GENERATE: LayoutDescriptor + target_count -> scaled XML
"""

import json
import math
from copy import deepcopy
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import List, Dict, Optional, Tuple

from lxml import etree

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}


# ---------------------------------------------------------------------------
# Progression functions
# ---------------------------------------------------------------------------

class ProgressionKind(str, Enum):
    CONSTANT = "constant"
    LINEAR = "linear"
    GEOMETRIC = "geometric"
    TWO_CLASS = "two_class"
    CENTERED = "centered"
    PIECEWISE_LINEAR = "piecewise_linear"


@dataclass
class ProgressionFunction:
    """A fitted function that maps (slot_index, total_count) -> value."""
    kind: str
    params: Dict[str, float] = field(default_factory=dict)

    def evaluate(self, i: int, N: int, context: Optional[Dict] = None) -> int:
        p = self.params

        if self.kind == "constant":
            return round(p["value"])

        elif self.kind == "linear":
            return round(p["start"] + i * p["step"])

        elif self.kind == "geometric":
            fwc_source = int(p.get("full_width_count", 1))
            source_n = int(p.get("source_N", fwc_source + 1))
            start = p["start"]
            last = p["last_value"]

            # Scale full-width count proportionally
            target_fwc = max(1, round((fwc_source / source_n) * N))
            target_taper = N - target_fwc

            if i < target_fwc:
                return round(start)

            if target_taper <= 0:
                return round(start)

            taper_idx = i - target_fwc + 1
            ratio = (last / start) ** (1 / target_taper)
            return round(start * (ratio ** taper_idx))

        elif self.kind == "two_class":
            # Needs context with region_top, region_bottom, overlap_ratio
            if context is None:
                # Fallback: use stored values directly
                if i == 0:
                    return round(p["class0_value"])
                return round(p["classN_value"])

            region_top = context["region_top"]
            region_bottom = context["region_bottom"]
            overlap_ratio = context["overlap_ratio"]
            lid_ratio = p["class0_ratio"]
            total = region_bottom - region_top

            body_count = N - 1
            if body_count > 0:
                denom = lid_ratio + body_count * (1 - overlap_ratio)
            else:
                denom = 1.0
            body_h = total / denom
            lid_h = body_h * lid_ratio

            if i == 0:
                return round(lid_h)
            return round(body_h)

        elif self.kind == "centered":
            # Needs width at this index from context
            cx = context["width_at_i"] if context else round(p.get("fallback_width", 0))
            center = round(p["center_x"])
            # Use round() instead of // to avoid ±1 EMU error on odd widths
            return round(center - cx / 2.0)

        elif self.kind == "piecewise_linear":
            # Phase 5A: Interpolate between stored control points
            control_points = p.get("control_points", [])
            if not control_points:
                return 0
            if N <= 1:
                return round(control_points[0][1])
            t = i / (N - 1)
            # Find bracketing control points
            for k in range(len(control_points) - 1):
                t0, v0 = control_points[k]
                t1, v1 = control_points[k + 1]
                if t0 <= t <= t1:
                    frac = (t - t0) / (t1 - t0) if (t1 - t0) > 1e-9 else 0.5
                    return round(v0 + frac * (v1 - v0))
            # Extrapolate using last 2 points (clamped to ±2× slope)
            if t > control_points[-1][0] and len(control_points) >= 2:
                t0, v0 = control_points[-2]
                t1, v1 = control_points[-1]
                slope = (v1 - v0) / (t1 - t0) if (t1 - t0) > 1e-9 else 0
                max_slope = abs(slope) * 2
                slope = max(-max_slope, min(max_slope, slope))
                return round(v1 + slope * (t - t1))
            return round(control_points[0][1])

        return 0

    def to_dict(self) -> Dict:
        return {"kind": self.kind, "params": self.params}

    @classmethod
    def from_dict(cls, d: Dict) -> 'ProgressionFunction':
        return cls(kind=d["kind"], params=d.get("params", {}))


# ---------------------------------------------------------------------------
# Unit roles and info
# ---------------------------------------------------------------------------

class UnitRole(str, Enum):
    LID = "lid"
    BODY = "body"


@dataclass
class UnitInfo:
    """Observed geometry of a single repeating unit in the source template."""
    index: int
    role: str  # "lid" or "body"
    x: int
    y: int
    cx: int
    cy: int
    ch_x: int
    ch_y: int
    ch_cx: int
    ch_cy: int
    child_count: int = 0  # number of child shapes in this unit

    def to_dict(self) -> Dict:
        return {
            "index": self.index, "role": self.role,
            "x": self.x, "y": self.y, "cx": self.cx, "cy": self.cy,
            "ch_x": self.ch_x, "ch_y": self.ch_y,
            "ch_cx": self.ch_cx, "ch_cy": self.ch_cy,
            "child_count": self.child_count,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> 'UnitInfo':
        return cls(**d)


# ---------------------------------------------------------------------------
# LayoutDescriptor
# ---------------------------------------------------------------------------

@dataclass
class LayoutDescriptor:
    """Shape-agnostic description of how an infographic template is laid out."""

    # Metadata
    source_template: str = ""
    source_slide: int = 0
    source_unit_count: int = 0
    unit_tag: str = "grpSp"  # "grpSp" or "sp"

    # Layout axis
    axis: str = "vertical"  # "vertical" or "horizontal"

    # Spatial ordering: maps spatial index → XML index.
    # For vertical: same as XML order. For horizontal: sorted by X ascending.
    # This allows generate() to pick the right source unit for each target slot.
    unit_xml_order: List[int] = field(default_factory=list)

    # Parent group transform
    parent_x: int = 0
    parent_y: int = 0
    parent_cx: int = 0
    parent_cy: int = 0

    # Observed units
    units: List[UnitInfo] = field(default_factory=list)

    # Role detection
    has_lid: bool = False
    lid_ratio: float = 1.0

    # Progression functions
    width_fn: ProgressionFunction = field(default_factory=lambda: ProgressionFunction("constant", {"value": 0}))
    height_fn: ProgressionFunction = field(default_factory=lambda: ProgressionFunction("constant", {"value": 0}))
    x_fn: ProgressionFunction = field(default_factory=lambda: ProgressionFunction("constant", {"value": 0}))
    y_fn: ProgressionFunction = field(default_factory=lambda: ProgressionFunction("constant", {"value": 0}))

    # Overlap
    overlap_ratio: float = 0.0
    overlap_ratios: list = field(default_factory=list)  # per-pair overlap fractions

    # Bounding region
    region_top: int = 0
    region_bottom: int = 0

    # Envelope info (for width taper target)
    envelope_bottom_width: int = 0

    # Envelope curve: list of (y_fraction, width_fraction) points normalized to [0,1].
    # y_fraction = (y - region_top) / (region_bottom - region_top)
    # width_fraction = width / top_width
    # This defines the continuous taper profile of the infographic's silhouette.
    envelope_curve: List[Tuple[float, float]] = field(default_factory=list)

    # Cross-axis position pattern for horizontal layouts.
    # Stores the Y positions of source units to capture alternating patterns
    # (e.g., chevrons alternating above/below a centerline).
    cross_axis_positions: List[int] = field(default_factory=list)
    # Paired height pattern for horizontal layouts (matches cross_axis_positions).
    cross_axis_heights: List[int] = field(default_factory=list)

    # Opaque unit mode: when True, units have non-identity transforms
    # (chExt != ext). Generate only changes off/ext, never children.
    is_opaque: bool = False

    # Grid layout: when axis == "grid", units are arranged in a 2D grid
    # (e.g., 2×2 cards around a central diagram).
    grid_cols: int = 0
    grid_rows: int = 0
    grid_col_positions: List[int] = field(default_factory=list)  # X position per column
    grid_row_positions: List[int] = field(default_factory=list)  # Y position per row
    grid_cell_cx: int = 0   # uniform cell width
    grid_cell_cy: int = 0   # uniform cell height

    # Phase 7A: Grid cell spanning (irregular grids)
    # List of {unit_idx, col, row, col_span, row_span} dicts
    grid_cell_spans: List[Dict] = field(default_factory=list)

    # Shape-First type inference (Phase 10B)
    fine_type: str = ""
    type_confidence: float = 0.0

    # Cap-to-next-stage relationship
    # Cap children within each stage wrap the next stage with a small overshoot.
    # This ratio = (cap_width - next_stage_width) / next_stage_width
    cap_transition_ratio: float = 1.005
    # Threshold: child width / group width below this = cap child
    cap_width_threshold: float = 0.95

    # ── Canonical Geometry (Phase 5) ──
    # Normalized representation extracted at learn time. Generation uses these
    # ratios instead of raw coordinate interpolation. This fixes the entire class
    # of bugs where raw EMU interpolation breaks for non-identity transforms.
    canonical_geometry: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "source_template": self.source_template,
            "source_slide": self.source_slide,
            "source_unit_count": self.source_unit_count,
            "unit_tag": self.unit_tag,
            "axis": self.axis,
            "unit_xml_order": self.unit_xml_order,
            "parent_x": self.parent_x, "parent_y": self.parent_y,
            "parent_cx": self.parent_cx, "parent_cy": self.parent_cy,
            "units": [u.to_dict() for u in self.units],
            "has_lid": self.has_lid,
            "lid_ratio": self.lid_ratio,
            "width_fn": self.width_fn.to_dict(),
            "height_fn": self.height_fn.to_dict(),
            "x_fn": self.x_fn.to_dict(),
            "y_fn": self.y_fn.to_dict(),
            "overlap_ratio": self.overlap_ratio,
            "overlap_ratios": self.overlap_ratios,
            "region_top": self.region_top,
            "region_bottom": self.region_bottom,
            "envelope_bottom_width": self.envelope_bottom_width,
            "envelope_curve": self.envelope_curve,
            "cross_axis_positions": self.cross_axis_positions,
            "cross_axis_heights": self.cross_axis_heights,
            "cap_transition_ratio": self.cap_transition_ratio,
            "cap_width_threshold": self.cap_width_threshold,
            "is_opaque": self.is_opaque,
            "grid_cols": self.grid_cols,
            "grid_rows": self.grid_rows,
            "grid_col_positions": self.grid_col_positions,
            "grid_row_positions": self.grid_row_positions,
            "grid_cell_cx": self.grid_cell_cx,
            "grid_cell_cy": self.grid_cell_cy,
            "grid_cell_spans": self.grid_cell_spans,
            "canonical_geometry": self.canonical_geometry,
            "fine_type": self.fine_type,
            "type_confidence": self.type_confidence,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> 'LayoutDescriptor':
        desc = cls(
            source_template=d.get("source_template", ""),
            source_slide=d.get("source_slide", 0),
            source_unit_count=d.get("source_unit_count", 0),
            unit_tag=d.get("unit_tag", "grpSp"),
            axis=d.get("axis", "vertical"),
            unit_xml_order=d.get("unit_xml_order", []),
            parent_x=d.get("parent_x", 0),
            parent_y=d.get("parent_y", 0),
            parent_cx=d.get("parent_cx", 0),
            parent_cy=d.get("parent_cy", 0),
            units=[UnitInfo.from_dict(u) for u in d.get("units", [])],
            has_lid=d.get("has_lid", False),
            lid_ratio=d.get("lid_ratio", 1.0),
            width_fn=ProgressionFunction.from_dict(d.get("width_fn", {"kind": "constant", "params": {"value": 0}})),
            height_fn=ProgressionFunction.from_dict(d.get("height_fn", {"kind": "constant", "params": {"value": 0}})),
            x_fn=ProgressionFunction.from_dict(d.get("x_fn", {"kind": "constant", "params": {"value": 0}})),
            y_fn=ProgressionFunction.from_dict(d.get("y_fn", {"kind": "constant", "params": {"value": 0}})),
            overlap_ratio=d.get("overlap_ratio", 0.0),
            overlap_ratios=d.get("overlap_ratios", []),
            region_top=d.get("region_top", 0),
            region_bottom=d.get("region_bottom", 0),
            envelope_bottom_width=d.get("envelope_bottom_width", 0),
            envelope_curve=[tuple(p) for p in d.get("envelope_curve", [])],
            cross_axis_positions=d.get("cross_axis_positions", []),
            cross_axis_heights=d.get("cross_axis_heights", []),
            cap_transition_ratio=d.get("cap_transition_ratio", 1.005),
            cap_width_threshold=d.get("cap_width_threshold", 0.95),
            is_opaque=d.get("is_opaque", False),
            grid_cols=d.get("grid_cols", 0),
            grid_rows=d.get("grid_rows", 0),
            grid_col_positions=d.get("grid_col_positions", []),
            grid_row_positions=d.get("grid_row_positions", []),
            grid_cell_cx=d.get("grid_cell_cx", 0),
            grid_cell_cy=d.get("grid_cell_cy", 0),
            grid_cell_spans=d.get("grid_cell_spans", []),
            canonical_geometry=d.get("canonical_geometry", {}),
            fine_type=d.get("fine_type", ""),
            type_confidence=d.get("type_confidence", 0.0),
        )
        return desc

    def to_json(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def from_json(cls, path: str) -> 'LayoutDescriptor':
        with open(path) as f:
            return cls.from_dict(json.load(f))


# ---------------------------------------------------------------------------
# Progression fitting
# ---------------------------------------------------------------------------

def fit_progression(values: List[int], name: str = "") -> ProgressionFunction:
    """Fit the best ProgressionFunction to a list of observed values."""
    if not values:
        return ProgressionFunction("constant", {"value": 0})

    if len(values) == 1:
        return ProgressionFunction("constant", {"value": values[0]})

    # Check constant (all within 2%)
    spread = max(values) - min(values)
    if spread < values[0] * 0.02:
        return ProgressionFunction("constant", {"value": values[0]})

    # Check two_class (first value is an outlier, rest are uniform)
    if len(values) >= 3:
        body = values[1:]
        body_avg = sum(body) / len(body)
        body_spread = max(body) - min(body)
        if body_avg > 0 and body_spread < body_avg * 0.05:
            ratio = values[0] / body_avg
            if abs(ratio - 1.0) > 0.10:
                return ProgressionFunction("two_class", {
                    "class0_value": values[0],
                    "classN_value": int(body_avg),
                    "class0_ratio": ratio,
                })

    # Check for leading full-width plateau then taper (geometric)
    full_count = 1
    for i in range(1, len(values)):
        if abs(values[i] - values[0]) < values[0] * 0.02:
            full_count += 1
        else:
            break

    taper_values = values[full_count:]
    if taper_values and values[-1] != values[0]:
        ratio = (values[-1] / values[0]) ** (1 / max(1, len(taper_values)))
        return ProgressionFunction("geometric", {
            "start": values[0],
            "last_value": values[-1],
            "ratio": ratio,
            "full_width_count": full_count,
            "source_N": len(values),
        })

    # Check linear — verify R² is reasonable
    deltas = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    delta_avg = sum(deltas) / len(deltas)

    # Compute R² for linear fit
    _linear_pred = [values[0] + i * delta_avg for i in range(len(values))]
    _mean = sum(values) / len(values)
    _ss_res = sum((v - p) ** 2 for v, p in zip(values, _linear_pred))
    _ss_tot = sum((v - _mean) ** 2 for v in values)
    _r2 = 1 - (_ss_res / _ss_tot) if _ss_tot > 0 else 1.0

    if _r2 >= 0.95:
        return ProgressionFunction("linear", {
            "start": values[0],
            "step": int(delta_avg),
        })

    # Phase 5A: Piecewise-linear fallback — store raw values as control points
    N = len(values)
    control_points = [(i / max(1, N - 1), values[i]) for i in range(N)]
    return ProgressionFunction("piecewise_linear", {
        "control_points": control_points,
    })


# ---------------------------------------------------------------------------
# Learning: extract LayoutDescriptor from PPTX XML
# ---------------------------------------------------------------------------

def _read_xfrm(el, tag_prefix: str) -> Optional[Dict]:
    """Read xfrm transform from a grpSpPr, spPr, or direct p:xfrm element.

    C4 Fix: graphicFrame elements store their transform at p:xfrm directly,
    not inside spPr. Try multiple paths.
    """
    if tag_prefix == "grpSp":
        xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a'])
    elif tag_prefix == "graphicFrame":
        xfrm_path = '{%s}xfrm' % NS['p']
    else:
        xfrm_path = '{%s}spPr/{%s}xfrm' % (NS['p'], NS['a'])

    xfrm = el.find(xfrm_path)
    # Fallback: try other common paths
    if xfrm is None and tag_prefix != "grpSp":
        xfrm = el.find('{%s}xfrm' % NS['p'])  # graphicFrame direct
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (NS['a'], NS['a']))  # a: ns inside groups
    if xfrm is None:
        return None

    off = xfrm.find('{%s}off' % NS['a'])
    ext = xfrm.find('{%s}ext' % NS['a'])
    if off is None or ext is None:
        return None

    # Rotation in OOXML is 60,000ths of a degree
    rot_raw = xfrm.get('rot', '0')
    rot_deg = int(rot_raw) / 60000.0

    result = {
        'x': int(off.get('x', 0)), 'y': int(off.get('y', 0)),
        'cx': int(ext.get('cx', 0)), 'cy': int(ext.get('cy', 0)),
        'rot': rot_deg,
    }

    # Child offset/extent (only for groups)
    ch_off = xfrm.find('{%s}chOff' % NS['a'])
    ch_ext = xfrm.find('{%s}chExt' % NS['a'])
    if ch_off is not None and ch_ext is not None:
        result['ch_x'] = int(ch_off.get('x', 0))
        result['ch_y'] = int(ch_off.get('y', 0))
        result['ch_cx'] = int(ch_ext.get('cx', 0))
        result['ch_cy'] = int(ch_ext.get('cy', 0))
    else:
        result['ch_x'] = result['x']
        result['ch_y'] = result['y']
        result['ch_cx'] = result['cx']
        result['ch_cy'] = result['cy']

    return result


def _count_children(el, unit_tag: str) -> int:
    """Count child shapes inside a unit."""
    if unit_tag == "grpSp":
        return len(el.findall('{%s}sp' % NS['p']))
    return 0


def find_parent_group(sp_tree, max_depth: int = 10) -> Optional[etree._Element]:
    """Find the parent group containing repeating units (nested sub-groups or similar shapes).

    Searches recursively up to max_depth levels. Prefers the group with the
    MOST sub-groups to correctly identify the main infographic container.
    At each level, checks both Strategy 1 (sub-groups) and Strategy 2
    (similar sp children) before descending deeper.
    """
    P, A = NS['p'], NS['a']

    def _grp_name(el):
        """Get the name of a group or shape element."""
        for nv_tag in ('nvGrpSpPr', 'nvSpPr'):
            nvp = el.find('{%s}%s/{%s}cNvPr' % (P, nv_tag, P))
            if nvp is not None:
                return nvp.get('name', '')
        return ''

    def _check_level(container, depth):
        """Check groups at this level, then recurse into children."""
        if depth > max_depth:
            return None

        grp_children = []
        for el in container:
            tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
            if tag == 'grpSp':
                grp_children.append(el)

        # Strategy 1: Find group with the most nested sub-groups (>= 2)
        best_grp = None
        best_count = 0
        for grp_el in grp_children:
            sub_groups = grp_el.findall('{%s}grpSp' % P)
            if sub_groups and len(sub_groups) >= 2 and len(sub_groups) > best_count:
                best_grp = grp_el
                best_count = len(sub_groups)
        if best_grp is not None:
            return best_grp

        # Strategy 2: Group with multiple similar direct sp children
        for grp_el in grp_children:
            direct_sps = grp_el.findall('{%s}sp' % P)
            if len(direct_sps) >= 3:
                # Reject groups where ALL children are plain rect (text layout)
                _trivial_prst = {'rect', 'line', 'straightConnector1', ''}
                n_nontrivial = sum(
                    1 for sp in direct_sps
                    if sp.find('.//{%s}custGeom' % A) is not None
                    or (sp.find('.//{%s}prstGeom' % A) is not None
                        and sp.find('.//{%s}prstGeom' % A).get('prst', '')
                        not in _trivial_prst))
                if n_nontrivial == 0:
                    continue
                n_custom = sum(1 for sp in direct_sps
                               if sp.find('.//{%s}custGeom' % A) is not None)
                # C12 Fix: Removed name-dependent custGeom rejection.
                # Freeform shapes ARE valid stage elements in professional templates.
                # The old gate required names containing "infographic"/"stage"/"shape"
                # which is anti-universal. The downstream consensus count and
                # structural similarity checks are sufficient to filter decoratives.
                direct_grps = grp_el.findall('{%s}grpSp' % P)
                if direct_grps:
                    # Allow mixed groups if they are annotated infographic containers
                    # or have multiple stage-named children (icons are just companions)
                    grp_name = _grp_name(grp_el).lower()
                    stage_sps = sum(1 for sp in direct_sps
                                    if 'stage' in _grp_name(sp).lower())
                    if 'infographic' not in grp_name and stage_sps < 2:
                        continue
                return grp_el

        # Recurse into each group child
        for grp_el in grp_children:
            result = _check_level(grp_el, depth + 1)
            if result is not None:
                return result

        return None

    return _check_level(sp_tree, 0)


def _has_meaningful_content(grp_el) -> bool:
    """Check whether a grpSp candidate has meaningful content for an infographic stage.

    A valid stage group should have at least one of:
    - Text content (txBody with non-empty runs)
    - Multiple child shapes (>=2)
    - Nested groups with geometry
    A single decorative shape with no text is not a stage.
    """
    P, A = NS['p'], NS['a']
    # Count child shapes and groups
    child_sps = grp_el.findall('{%s}sp' % P)
    child_grps = grp_el.findall('{%s}grpSp' % P)
    total_children = len(child_sps) + len(child_grps)
    if total_children >= 2:
        return True
    # Check for text in any descendant
    for tx in grp_el.iter('{%s}txBody' % A):
        for r_el in tx.iter('{%s}r' % A):
            t_el = r_el.find('{%s}t' % A)
            if t_el is not None and t_el.text and t_el.text.strip():
                return True
    for tx in grp_el.iter('{%s}txBody' % P):
        for r_el in tx.iter('{%s}r' % A):
            t_el = r_el.find('{%s}t' % A)
            if t_el is not None and t_el.text and t_el.text.strip():
                return True
    # Nested groups with geometry
    if child_grps:
        return True
    return False


def _are_similar_groups(groups) -> bool:
    """Check if groups have the same structural signature (child counts by type)."""
    if len(groups) < 2:
        return False
    signatures = []
    for g in groups:
        n_grp = len(g.findall('{%s}grpSp' % NS['p']))
        n_sp = len(g.findall('{%s}sp' % NS['p']))
        signatures.append((n_grp, n_sp))
    # All must share the same signature
    return len(set(signatures)) == 1


# ---------------------------------------------------------------------------
#  Composite Stage Detection — universal multi-shape stage grouping
# ---------------------------------------------------------------------------

def _create_composite_grpSp(elements):
    """Create a virtual grpSp wrapping a band of sp elements into one stage.

    The group gets identity transform (chOff=off, chExt=ext) so children
    are in slide space.  Generation rescales via ext:chExt ratio.

    Elements are expected to already carry ``_origIdx`` attributes (tagged
    by find_repeating_structure on the live spTree before detection runs).
    deepcopy preserves these so flatten-on-output can restore z-order.
    """
    P, A = NS['p'], NS['a']
    xfs = [_read_xfrm(el, "sp") for el in elements]
    xfs = [xf for xf in xfs if xf is not None]
    if not xfs:
        return None

    min_x = min(xf['x'] for xf in xfs)
    min_y = min(xf['y'] for xf in xfs)
    max_x = max(xf['x'] + xf['cx'] for xf in xfs)
    max_y = max(xf['y'] + xf['cy'] for xf in xfs)
    cx = int(max_x - min_x)
    cy = int(max_y - min_y)
    ox, oy = int(min_x), int(min_y)

    grp = etree.Element('{%s}grpSp' % P)
    nv = etree.SubElement(grp, '{%s}nvGrpSpPr' % P)
    cnv = etree.SubElement(nv, '{%s}cNvPr' % P)
    cnv.set('id', '99990')
    cnv.set('name', '_CompositeBand')
    etree.SubElement(nv, '{%s}cNvGrpSpPr' % P)
    etree.SubElement(nv, '{%s}nvPr' % P)

    grp_sp_pr = etree.SubElement(grp, '{%s}grpSpPr' % P)
    xfrm = etree.SubElement(grp_sp_pr, '{%s}xfrm' % A)
    off = etree.SubElement(xfrm, '{%s}off' % A)
    off.set('x', str(ox)); off.set('y', str(oy))
    ext = etree.SubElement(xfrm, '{%s}ext' % A)
    ext.set('cx', str(cx)); ext.set('cy', str(cy))
    ch_off = etree.SubElement(xfrm, '{%s}chOff' % A)
    ch_off.set('x', str(ox)); ch_off.set('y', str(oy))
    ch_ext = etree.SubElement(xfrm, '{%s}chExt' % A)
    ch_ext.set('cx', str(cx)); ch_ext.set('cy', str(cy))

    for el in elements:
        grp.append(deepcopy(el))
    return grp


def _try_composite_detection(sp_elements, slide_w=0, slide_h=0, verbose=False):
    """Universal composite stage detection for bare sp elements.

    When many ungrouped shapes form visual 'stages' (e.g., pyramid tiers,
    layered diagrams), detect the composite structure and wrap each stage's
    shapes into a virtual grpSp.

    Two complementary strategies:
      A) Annotation marker detection — find evenly-spaced uniform shapes that
         mark stage positions, then group body shapes by proximity to markers.
      B) Spatial band clustering — cluster body shapes into bands along the
         primary axis using gap analysis.

    Elements are expected to already carry ``_origIdx`` attributes (tagged
    by find_repeating_structure).  These survive deepcopy into CompositeBands.

    Returns (virtual_groups, originals) or (None, None).
    """
    if len(sp_elements) < 6:
        return None, None

    slide_area = slide_w * slide_h if slide_w and slide_h else 0

    # ── Read transforms, filter tiny / zero-area shapes ──
    xfs = []
    valid = []
    for el in sp_elements:
        xf = _read_xfrm(el, "sp")
        if xf is None or xf['cx'] <= 0 or xf['cy'] <= 0:
            continue
        area = xf['cx'] * xf['cy']
        if slide_area and area < slide_area * 0.0005:
            continue
        xfs.append(xf)
        valid.append(el)

    if len(valid) < 6:
        return None, None

    # ── Strategy A: Annotation Marker Detection ──
    # Group shapes by approximate dimensions (5 % bucket)
    bucket_w_unit = max(slide_w * 0.05, 100000) if slide_w else 100000
    bucket_h_unit = max(slide_h * 0.05, 100000) if slide_h else 100000
    dim_groups = {}
    for i, xf in enumerate(xfs):
        key = (round(xf['cx'] / bucket_w_unit), round(xf['cy'] / bucket_h_unit))
        dim_groups.setdefault(key, []).append(i)

    best_markers = None
    best_marker_score = 0

    for key, member_indices in dim_groups.items():
        if len(member_indices) < 3:
            continue
        for axis in ('y', 'x'):
            dim_key = 'cy' if axis == 'y' else 'cx'
            positions = sorted(
                (xfs[i][axis] + xfs[i][dim_key] / 2, i) for i in member_indices)
            gaps = [positions[j + 1][0] - positions[j][0]
                    for j in range(len(positions) - 1)]
            if not gaps:
                continue
            avg_gap = sum(gaps) / len(gaps)
            if avg_gap <= 0:
                continue
            # All gaps within 35 % of average → evenly spaced
            max_dev = max(abs(g - avg_gap) for g in gaps)
            gap_cv = max_dev / avg_gap
            if gap_cv < 0.35:
                score = len(member_indices) * (1 - gap_cv)
                if score > best_marker_score:
                    best_marker_score = score
                    best_markers = {
                        'axis': axis,
                        'count': len(member_indices),
                        'positions': [p[0] for p in positions],
                        'member_indices': set(p[1] for p in positions),
                    }

    if best_markers is not None and best_markers['count'] >= 3:
        n_stages = best_markers['count']
        marker_pos = best_markers['positions']
        axis = best_markers['axis']
        marker_idx = best_markers['member_indices']
        dim_key = 'cy' if axis == 'y' else 'cx'

        body = [(valid[i], xfs[i]) for i in range(len(valid))
                if i not in marker_idx]

        if len(body) >= n_stages:
            bands = [[] for _ in range(n_stages)]
            for el, xf in body:
                center = xf[axis] + xf[dim_key] / 2
                best_b = min(range(n_stages),
                             key=lambda b: abs(center - marker_pos[b]))
                bands[best_b].append(el)

            non_empty = sum(1 for b in bands if b)
            if non_empty >= max(2, n_stages * 0.7):
                vgroups = []
                consumed_ids = set()
                for band_els in bands:
                    if not band_els:
                        continue
                    vg = _create_composite_grpSp(band_els)
                    if vg is not None:
                        vgroups.append(vg)
                        for el in band_els:
                            consumed_ids.add(id(el))
                if len(vgroups) >= 2:
                    if verbose:
                        print(f"  Composite detection (markers): {n_stages} stages "
                              f"from {len(valid)} shapes, "
                              f"{len(marker_idx)} markers on {axis}-axis")
                    consumed = [el for el in sp_elements
                                if id(el) in consumed_ids]
                    return vgroups, consumed

    # ── Strategy B: Spatial Band Clustering (fallback) ──
    # Try both axes; for each, find the K that best separates bands.
    best_result = None
    best_band_score = 0

    for axis in ('y', 'x'):
        dim_key = 'cy' if axis == 'y' else 'cx'
        centers = sorted(
            (xfs[i][axis] + xfs[i][dim_key] / 2, i) for i in range(len(valid)))
        if len(centers) < 4:
            continue

        gaps = [(centers[j + 1][0] - centers[j][0], j)
                for j in range(len(centers) - 1)]

        # Try different K values (number of bands)
        for K in range(2, min(len(valid) // 2 + 1, 13)):
            if K - 1 > len(gaps):
                break
            # Pick the K-1 largest gaps as band boundaries
            sorted_gaps = sorted(gaps, key=lambda g: -g[0])
            boundary_positions = sorted(g[1] for g in sorted_gaps[:K - 1])

            # Form bands
            bands = []
            start = 0
            for bp in boundary_positions:
                band_indices = [centers[j][1] for j in range(start, bp + 1)]
                bands.append(band_indices)
                start = bp + 1
            bands.append([centers[j][1] for j in range(start, len(centers))])

            # Score: avg shapes per band (want >1) × consistency
            sizes = [len(b) for b in bands]
            avg_per_band = sum(sizes) / len(sizes)
            if avg_per_band < 1.8:
                continue
            # Consistency: coefficient of variation of band sizes
            mean_s = avg_per_band
            std_s = (sum((s - mean_s) ** 2 for s in sizes) / len(sizes)) ** 0.5
            cv = std_s / mean_s if mean_s > 0 else 1.0
            # Between-gap / within-spread ratio
            boundary_gap_sum = sum(sorted_gaps[i][0] for i in range(min(K - 1, len(sorted_gaps))))
            remaining_gap_sum = sum(g[0] for g in gaps) - boundary_gap_sum
            ratio = boundary_gap_sum / max(remaining_gap_sum, 1)

            score = avg_per_band * (1 - cv * 0.5) * ratio
            if score > best_band_score:
                best_band_score = score
                best_result = (axis, K, bands)

    if best_result is not None:
        axis, K, bands = best_result
        vgroups = []
        for band_indices in bands:
            band_els = [valid[i] for i in band_indices]
            if not band_els:
                continue
            vg = _create_composite_grpSp(band_els)
            if vg is not None:
                vgroups.append(vg)
        if len(vgroups) >= 2:
            if verbose:
                print(f"  Composite detection (bands): {len(vgroups)} stages "
                      f"from {len(valid)} shapes on {axis}-axis")
            # Return only elements that ended up in bands (all valid in
            # Strategy B), not elements filtered by size/area.
            consumed_ids = set()
            for band_indices in bands:
                for i in band_indices:
                    consumed_ids.add(id(valid[i]))
            consumed = [el for el in sp_elements
                        if id(el) in consumed_ids]
            return vgroups, consumed

    return None, None


def _wrap_sp_as_group(sp_el, xf_dict):
    """Wrap a standalone sp element in a synthetic grpSp with matching transform.

    This allows card-like sp elements (e.g., roundRect backgrounds) to be
    included in the virtual wrapper alongside proper grpSp card groups.
    """
    P, A = NS['p'], NS['a']
    grp = etree.Element('{%s}grpSp' % P)

    nv = etree.SubElement(grp, '{%s}nvGrpSpPr' % P)
    cnv = etree.SubElement(nv, '{%s}cNvPr' % P)
    cnv.set('id', '99998')
    cnv.set('name', '_SynthCardGroup')
    etree.SubElement(nv, '{%s}cNvGrpSpPr' % P)
    etree.SubElement(nv, '{%s}nvPr' % P)

    grp_sp_pr = etree.SubElement(grp, '{%s}grpSpPr' % P)
    xfrm = etree.SubElement(grp_sp_pr, '{%s}xfrm' % A)
    off = etree.SubElement(xfrm, '{%s}off' % A)
    off.set('x', str(xf_dict['x'])); off.set('y', str(xf_dict['y']))
    ext = etree.SubElement(xfrm, '{%s}ext' % A)
    ext.set('cx', str(xf_dict['cx'])); ext.set('cy', str(xf_dict['cy']))
    ch_off = etree.SubElement(xfrm, '{%s}chOff' % A)
    ch_off.set('x', str(xf_dict['x'])); ch_off.set('y', str(xf_dict['y']))
    ch_ext = etree.SubElement(xfrm, '{%s}chExt' % A)
    ch_ext.set('cx', str(xf_dict['cx'])); ch_ext.set('cy', str(xf_dict['cy']))

    grp.append(deepcopy(sp_el))
    return grp


def _make_virtual_wrapper(stage_groups):
    """Create a virtual wrapper group containing deep copies of the stage groups.

    The wrapper has an identity transform (chOff=off, chExt=ext) that spans
    the bounding box of all stage groups. This lets learn() and generate()
    treat top-level siblings as children of a single parent.
    """
    min_x = min_y = float('inf')
    max_r = max_b = 0
    for g in stage_groups:
        tag = g.tag.split('}')[-1] if '}' in g.tag else g.tag
        xf = _read_xfrm(g, "grpSp" if tag == "grpSp" else "sp")
        if xf:
            min_x = min(min_x, xf['x'])
            min_y = min(min_y, xf['y'])
            max_r = max(max_r, xf['x'] + xf['cx'])
            max_b = max(max_b, xf['y'] + xf['cy'])

    x, y = int(min_x), int(min_y)
    cx, cy = int(max_r - min_x), int(max_b - min_y)

    P, A = NS['p'], NS['a']
    wrapper = etree.Element('{%s}grpSp' % P)

    nv = etree.SubElement(wrapper, '{%s}nvGrpSpPr' % P)
    cnv = etree.SubElement(nv, '{%s}cNvPr' % P)
    cnv.set('id', '99999')
    cnv.set('name', '_VirtualWrapper')
    etree.SubElement(nv, '{%s}cNvGrpSpPr' % P)
    etree.SubElement(nv, '{%s}nvPr' % P)

    grp_sp_pr = etree.SubElement(wrapper, '{%s}grpSpPr' % P)
    xfrm = etree.SubElement(grp_sp_pr, '{%s}xfrm' % A)
    off = etree.SubElement(xfrm, '{%s}off' % A)
    off.set('x', str(x)); off.set('y', str(y))
    ext = etree.SubElement(xfrm, '{%s}ext' % A)
    ext.set('cx', str(cx)); ext.set('cy', str(cy))
    ch_off = etree.SubElement(xfrm, '{%s}chOff' % A)
    ch_off.set('x', str(x)); ch_off.set('y', str(y))
    ch_ext = etree.SubElement(xfrm, '{%s}chExt' % A)
    ch_ext.set('cx', str(cx)); ch_ext.set('cy', str(cy))

    for g in stage_groups:
        wrapper.append(deepcopy(g))

    return wrapper


# ---------------------------------------------------------------------------
#  Convergence Point Model — radial detection helpers
# ---------------------------------------------------------------------------

def _get_path_signature(sp):
    """Rotation-invariant structural fingerprint for any sp shape.

    For custGeom: sequence of command_type:point_count (path data is in local
    coordinates, so rotation doesn't change the signature).
    For prstGeom: 'prst:<type_name>' — shapes with the same preset type are
    structurally identical (e.g. 'prst:ellipse', 'prst:blockArc').
    Returns None for shapes with neither geometry type.
    """
    A = NS['a']
    cg = sp.find('.//{%s}custGeom' % A)
    if cg is not None:
        pl = cg.find('{%s}pathLst' % A)
        if pl is None:
            return None
        sig_parts = []
        for path_el in pl.findall('{%s}path' % A):
            for child in path_el:
                cmd = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                n_pts = len(child.findall('{%s}pt' % A))
                sig_parts.append(f'{cmd}:{n_pts}')
        return '|'.join(sig_parts) if sig_parts else None

    # prstGeom — preset geometry shapes (ellipse, pie, blockArc, etc.)
    # Exclude generic/text-box presets that are too common to be infographic stages.
    _PRST_EXCLUDE = {
        'rect', 'line', 'straightConnector1', 'bentConnector3',
    }
    pg = sp.find('.//{%s}prstGeom' % A)
    if pg is not None:
        prst_type = pg.get('prst', '')
        if prst_type and prst_type not in _PRST_EXCLUDE:
            return f'prst:{prst_type}'

    return None


def _circle_fit_radial(centers):
    """Fit circle to N >= 3 centers.  Returns (cx, cy, mean_r, r_cv, gap_cv) or None.

    r_cv  = coefficient of variation of radii  (0 = perfect circle)
    gap_cv = coefficient of variation of angular gaps (0 = perfectly even spacing)
    """
    n = len(centers)
    if n < 3:
        return None
    cx = sum(c[0] for c in centers) / n
    cy = sum(c[1] for c in centers) / n
    radii = [math.hypot(c[0] - cx, c[1] - cy) for c in centers]
    mean_r = sum(radii) / n
    if mean_r == 0:
        return None
    r_cv = (sum((r - mean_r) ** 2 for r in radii) / n) ** 0.5 / mean_r

    angles = sorted([math.degrees(math.atan2(c[1] - cy, c[0] - cx))
                     for c in centers])
    gaps = []
    for j in range(n):
        gap = angles[(j + 1) % n] - angles[j]
        if gap <= 0:
            gap += 360
        gaps.append(gap)
    mean_gap = 360 / n
    gap_cv = (sum((g - mean_gap) ** 2 for g in gaps) / n) ** 0.5 / mean_gap

    return cx, cy, mean_r, r_cv, gap_cv


def _effective_bbox(sxf):
    """Compute effective axis-aligned bounding box for a possibly-rotated shape.

    When a shape has a rotation attribute, the axis-aligned bounding box of
    the rotated corners differs from the raw x/y/cx/cy.  Returns
    (eff_x, eff_y, eff_cx, eff_cy) — always in EMU.
    """
    import math
    x, y, cx, cy = sxf['x'], sxf['y'], sxf['cx'], sxf['cy']
    rot_deg = sxf.get('rot', 0)
    if rot_deg == 0:
        return x, y, cx, cy
    rot_rad = math.radians(rot_deg)
    cos_r, sin_r = math.cos(rot_rad), math.sin(rot_rad)
    center_x, center_y = x + cx / 2, y + cy / 2
    corners = [(x, y), (x + cx, y), (x + cx, y + cy), (x, y + cy)]
    rot_corners = []
    for px, py in corners:
        dx, dy = px - center_x, py - center_y
        rot_corners.append((center_x + dx * cos_r - dy * sin_r,
                            center_y + dx * sin_r + dy * cos_r))
    eff_x = min(c[0] for c in rot_corners)
    eff_y = min(c[1] for c in rot_corners)
    eff_cx = max(c[0] for c in rot_corners) - eff_x
    eff_cy = max(c[1] for c in rot_corners) - eff_y
    return eff_x, eff_y, eff_cx, eff_cy


def _spatial_density_filter(elements_with_xfrm):
    """Keep only the largest spatially-connected cluster of shapes.

    Builds a connectivity graph using effective (rotated) bounding boxes
    with 25% gap tolerance, then returns only the shapes in the largest
    connected component.  Isolated decorative shapes are filtered out.

    Args:
        elements_with_xfrm: list of (element, sxf_dict) tuples

    Returns:
        Filtered list of (element, sxf_dict) tuples — largest connected component.
    """
    if len(elements_with_xfrm) < 2:
        return elements_with_xfrm

    # Compute effective bboxes
    ebbs = []
    for el, sxf in elements_with_xfrm:
        ex, ey, ecx, ecy = _effective_bbox(sxf)
        ebbs.append((ex, ey, ecx, ecy))

    # Gap tolerance: 25% of average effective shape dimension
    avg_dim = sum(e[2] + e[3] for e in ebbs) / (2 * len(ebbs))
    gap = avg_dim * 0.25

    # Build adjacency via bbox overlap (with gap tolerance)
    neighbors = [[] for _ in range(len(ebbs))]
    for i in range(len(ebbs)):
        ax1, ay1 = ebbs[i][0] - gap, ebbs[i][1] - gap
        ax2 = ebbs[i][0] + ebbs[i][2] + gap
        ay2 = ebbs[i][1] + ebbs[i][3] + gap
        for j in range(i + 1, len(ebbs)):
            bx1, by1 = ebbs[j][0], ebbs[j][1]
            bx2 = ebbs[j][0] + ebbs[j][2]
            by2 = ebbs[j][1] + ebbs[j][3]
            if ax1 <= bx2 and ax2 >= bx1 and ay1 <= by2 and ay2 >= by1:
                neighbors[i].append(j)
                neighbors[j].append(i)

    # BFS — find all connected components
    visited = [False] * len(ebbs)
    components = []
    for start in range(len(ebbs)):
        if visited[start]:
            continue
        queue = [start]
        visited[start] = True
        component = []
        while queue:
            node = queue.pop(0)
            component.append(node)
            for nb in neighbors[node]:
                if not visited[nb]:
                    visited[nb] = True
                    queue.append(nb)
        components.append(component)

    largest = max(components, key=len)
    return [elements_with_xfrm[i] for i in largest]


def _collect_training_sample(sp_tree, slide_w, slide_h, label, source,
                             slide_index=0, confidence=0.0):
    """Auto-collect a labeled feature vector for ML training.

    Runs the universal element_classifier → feature_extractor pipeline on
    the spTree, pairs the resulting 90-feature vector with the detected
    label, and appends to data/training/auto_collected.json.

    Called automatically at the end of learn().  Silently swallows all
    errors so it never disrupts the learn pipeline.
    """
    import json as _json
    import os as _os

    out_dir = _os.path.join(_os.path.dirname(__file__), '..', 'data', 'training')
    out_path = _os.path.join(out_dir, 'auto_collected.json')
    _os.makedirs(out_dir, exist_ok=True)

    # Extract features via universal path
    from scripts.element_classifier import get_stage_elements
    from scripts.feature_extractor import extract_slide_features

    stages, all_elems = get_stage_elements(sp_tree, slide_w or 12192000,
                                            slide_h or 6858000)
    if len(stages) < 1:
        return

    stage_els = [s.element for s in stages]
    all_els = [e.element for e in all_elems]
    feats = extract_slide_features(sp_tree, slide_w or 12192000,
                                   slide_h or 6858000, stage_els, all_els)

    # Map fine_type to family label for training
    _FINE_TO_FAMILY = {
        'chevron_process': 'chevron', 'chevron': 'chevron',
        'funnel': 'funnel', 'pyramid': 'pyramid',
        'horizontal_process': 'linear', 'list': 'list',
        'cycle_circular_arrows': 'cycle', 'radial_hub_spoke': 'radial',
        'matrix': 'matrix', 'quadrant': 'grid',
        'hierarchy': 'hierarchy', 'org_chart': 'hierarchy',
        'network': 'network', 'timeline_linear': 'timeline',
    }
    family_label = _FINE_TO_FAMILY.get(label, label)

    record = dict(feats)
    record['_label'] = family_label
    record['_source'] = f"{_os.path.basename(str(source))}_slide{slide_index}"
    record['_confidence'] = confidence

    # Append to JSON array (read-modify-write)
    existing = []
    if _os.path.exists(out_path):
        try:
            with open(out_path, 'r') as f:
                existing = _json.load(f)
        except (ValueError, _json.JSONDecodeError):
            existing = []

    # Dedup by source key
    source_key = record['_source']
    existing = [r for r in existing if r.get('_source') != source_key]
    existing.append(record)

    with open(out_path, 'w') as f:
        _json.dump(existing, f, indent=2)


def find_repeating_structure(sp_tree, slide_w=0, slide_h=0):
    """Find repeating units in the slide tree.

    Tries strategies in order:
    1. Real wrapper group (existing find_parent_group logic)
    2. Virtual wrapper for top-level sibling groups

    Strategy 1 is preferred because if a template has an explicit wrapper
    group (e.g., "Full Infographic"), that's the correct parent. Strategy 2
    only fires when no real wrapper exists (stages are direct sp_tree children).

    Args:
        sp_tree: The spTree element from the slide XML.
        slide_w: Slide width in EMU (for background filtering). 0 = skip filter.
        slide_h: Slide height in EMU (for background filtering). 0 = skip filter.

    Returns:
        (parent_grp, is_virtual, original_elements)
        - parent_grp: Group containing repeating units (real or virtual wrapper)
        - is_virtual: True if parent_grp is a synthetic wrapper over top-level siblings
        - original_elements: List of original sp_tree children that were wrapped (empty if not virtual)
    """
    slide_area = slide_w * slide_h if slide_w and slide_h else 0

    # Tag every top-level element with its original XML index directly
    # on the element.  This survives lxml proxy instability (id() is NOT
    # stable) and deepcopy operations.  _create_composite_grpSp preserves
    # these tags so _flatten_to_sptree can restore interleaved z-order.
    _sp_idx = 0
    for _oiel in sp_tree:
        _otag = _oiel.tag.split('}')[-1] if '}' in _oiel.tag else _oiel.tag
        if _otag in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            _oiel.set('_origIdx', str(_sp_idx))
            _sp_idx += 1

    # Collect all top-level grpSp elements and their structural signatures
    # Phase 18: Size-aware clustering — sub-cluster by area within each
    # (n_grp, n_sp) bucket so groups with same child counts but very
    # different sizes (e.g. stage units vs icon groups) stay separate.
    top_groups = []
    _raw_sig_map = {}  # (n_grp, n_sp) -> [(el, area), ...]
    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag == 'grpSp':
            gxf = _read_xfrm(el, "grpSp")
            area = gxf['cx'] * gxf['cy'] if gxf else 0
            # I-1: Skip full-slide background groups (>70% of slide area)
            if slide_area and area > slide_area * 0.70:
                continue
            top_groups.append(el)
            n_grp = len(el.findall('{%s}grpSp' % NS['p']))
            n_sp = len(el.findall('{%s}sp' % NS['p']))
            sig = (n_grp, n_sp)
            if sig not in _raw_sig_map:
                _raw_sig_map[sig] = []
            _raw_sig_map[sig].append((el, area))

    # Sub-cluster each signature bucket by area: sort by area, split where
    # consecutive ratio exceeds 2x.  This separates e.g. 1.5M×1.5M stage
    # groups from 550K×550K icon groups even though both have sig (0, 2).
    sig_map = {}
    _el_to_sig = {}  # el id -> sig key (for parent_sig lookup)
    for base_sig, members in _raw_sig_map.items():
        members.sort(key=lambda x: x[1])
        cluster_start = 0
        sub_idx = 0
        for i in range(1, len(members)):
            prev_area = members[i - 1][1] if members[i - 1][1] > 0 else 1
            if members[i][1] / prev_area > 2.0:
                key = (*base_sig, sub_idx)
                sig_map[key] = [m[0] for m in members[cluster_start:i]]
                for m in members[cluster_start:i]:
                    _el_to_sig[id(m[0])] = key
                cluster_start = i
                sub_idx += 1
        key = (*base_sig, sub_idx)
        sig_map[key] = [m[0] for m in members[cluster_start:]]
        for m in members[cluster_start:]:
            _el_to_sig[id(m[0])] = key

    # Pre-compute element classifier stage count for Strategy 4 validation.
    # This runs once and is reused both as a validation check and as a fallback.
    _ec_stages = []
    try:
        from element_classifier import get_stage_elements as _ec_get_stages
        _ec_stages, _ = _ec_get_stages(sp_tree, slide_w or 12192000,
                                       slide_h or 6858000)
    except Exception:
        pass

    # --- Early radial sp detection ---
    # Run Convergence Point + cross-signature merge on top-level sp shapes
    # BEFORE Strategy 1/2, so radial freeforms take precedence over grpSp
    # companion groups that happen to match find_parent_group.
    _early_radial_sp = None  # (originals_list, avg_area) if radial found
    _early_top_sp = []
    _early_sp_min_area = int(slide_area * 0.001) if slide_area else 200000 * 200000
    for _el in sp_tree:
        _tag = _el.tag.split('}')[-1] if '}' in _el.tag else _el.tag
        if _tag == 'sp':
            _sxf = _read_xfrm(_el, "sp")
            if _sxf and _sxf['cx'] > 0 and _sxf['cy'] > 0:
                _a = _sxf['cx'] * _sxf['cy']
                if slide_area and _a > slide_area * 0.70:
                    continue
                if _a < _early_sp_min_area:
                    continue
                _early_top_sp.append((_el, _sxf))

    if len(_early_top_sp) >= 3:
        import hashlib
        from collections import defaultdict as _ddict
        _early_by_sig = _ddict(list)
        for _el, _sxf in _early_top_sp:
            _sig = _get_path_signature(_el)
            if _sig is not None:
                _sh = hashlib.md5(_sig.encode()).hexdigest()[:8]
                _ctr = (_sxf['x'] + _sxf['cx'] / 2.0,
                        _sxf['y'] + _sxf['cy'] / 2.0)
                _early_by_sig[_sh].append((_el, _sxf, _ctr))

        # Per-signature check
        _early_best = None
        _early_best_n = 0
        _early_best_area = 0
        for _sh, _mems in _early_by_sig.items():
            if len(_mems) < 3:
                continue
            _ctrs = [m[2] for m in _mems]
            _fit = _circle_fit_radial(_ctrs)
            if _fit is None:
                continue
            if _fit[3] < 0.10 and _fit[4] < 0.25:
                _avg_a = sum(m[1]['cx'] * m[1]['cy'] for m in _mems) / len(_mems)
                if (len(_mems) > _early_best_n or
                        (len(_mems) == _early_best_n and _avg_a > _early_best_area)):
                    _early_best = [m[0] for m in _mems]
                    _early_best_n = len(_mems)
                    _early_best_area = _avg_a

        # Cross-signature merge
        _all_cg = [(el, sxf, ctr) for mems in _early_by_sig.values()
                    for (el, sxf, ctr) in mems]
        if len(_all_cg) >= 4:
            _sorted_cg = sorted(_all_cg, key=lambda m: m[1]['cx'] * m[1]['cy'])
            _aclusters = [[_sorted_cg[0]]]
            for _m in _sorted_cg[1:]:
                _pa = _aclusters[-1][-1][1]['cx'] * _aclusters[-1][-1][1]['cy']
                _ca = _m[1]['cx'] * _m[1]['cy']
                if _pa > 0 and _ca / _pa > 1.4:
                    _aclusters.append([_m])
                else:
                    _aclusters[-1].append(_m)
            for _ac in _aclusters:
                if len(_ac) < 3:
                    continue
                if _early_best is not None and len(_ac) < _early_best_n:
                    continue
                _ctrs = [m[2] for m in _ac]
                _fit = _circle_fit_radial(_ctrs)
                if _fit is None:
                    continue
                if _fit[3] < 0.12 and _fit[4] < 0.30:
                    _avg_a = sum(m[1]['cx'] * m[1]['cy'] for m in _ac) / len(_ac)
                    if (len(_ac) > _early_best_n or
                            (len(_ac) == _early_best_n and _avg_a > _early_best_area)):
                        _early_best = [m[0] for m in _ac]
                        _early_best_n = len(_ac)
                        _early_best_area = _avg_a

        if _early_best is not None and _early_best_n >= 3:
            _early_radial_sp = (_early_best, _early_best_area)

    # Strategy 1 & 2: try existing logic first (real wrapper groups)
    parent = find_parent_group(sp_tree)

    if parent is not None:
        # Check: is this "parent" actually one of several similar top-level
        # siblings? If so, it's a STAGE not a container. The virtual wrapper
        # with all similar siblings is the correct grouping.
        is_top_level = any(parent is g for g in top_groups)
        if is_top_level and sig_map:
            # Phase 18: Use area-aware sig from _el_to_sig
            parent_sig = _el_to_sig.get(id(parent))
            similar_siblings = sig_map.get(parent_sig, []) if parent_sig else []
            # If there are more similar siblings than sub-groups inside
            # the parent, the siblings ARE the stages, not the parent's children
            parent_n_grp = len(parent.findall('{%s}grpSp' % NS['p']))
            if len(similar_siblings) > parent_n_grp and len(similar_siblings) >= 2:
                # Override: if early radial detection found more sp stages
                # than this grpSp sibling cluster, prefer the radial shapes
                if (_early_radial_sp is not None and
                        _early_radial_sp[0] is not None and
                        len(_early_radial_sp[0]) > len(similar_siblings)):
                    wrapper = _make_virtual_wrapper(_early_radial_sp[0])
                    return wrapper, True, _early_radial_sp[0]
                wrapper = _make_virtual_wrapper(similar_siblings)
                return wrapper, True, similar_siblings

        # Strategy 4a: Validate Strategy 1 against element classifier.
        # Only fires when the parent contains ONLY flat sp children (no grpSp
        # sub-groups).  When grpSp children exist, Strategy 1 already found
        # structured stage groups and should be trusted.
        parent_n_grp = len(parent.findall('{%s}grpSp' % NS['p']))
        if _ec_stages and parent_n_grp < 2:
            parent_sp = parent.findall('{%s}sp' % NS['p'])
            if len(_ec_stages) > len(parent_sp) and len(_ec_stages) >= 3:
                ec_originals = [s.element for s in _ec_stages]
                wrapper = _make_virtual_wrapper(ec_originals)
                return wrapper, True, ec_originals

        return parent, False, []

    # Strategy 3: Virtual wrapper for top-level sibling groups/shapes.
    # Only fires when no real wrapper group exists.

    # 3a: Find best grpSp cluster
    best_grp_cluster = None
    best_grp_area = 0
    if sig_map:
        candidate_clusters = [c for c in sig_map.values() if len(c) >= 2]
        # I-6: Filter each cluster to only include groups with meaningful content
        candidate_clusters = [
            [g for g in c if _has_meaningful_content(g)]
            for c in candidate_clusters
        ]
        candidate_clusters = [c for c in candidate_clusters if len(c) >= 2]
        if candidate_clusters:
            def _cluster_avg_area(cluster):
                areas = []
                for g in cluster:
                    gxf = _read_xfrm(g, "grpSp")
                    if gxf:
                        areas.append(gxf['cx'] * gxf['cy'])
                return sum(areas) / len(areas) if areas else 0

            best_grp_cluster = max(candidate_clusters, key=_cluster_avg_area)
            best_grp_area = _cluster_avg_area(best_grp_cluster)

    # 3b: Find best sp cluster.
    #
    # First try Convergence Point Model (path signature + circle-fit) for
    # radial detection — this handles rotated custGeom stages where dimension
    # clustering fails.  Falls through to dimension clustering if no radial
    # cluster is found.
    best_sp_cluster = None
    best_sp_originals = []
    best_sp_area = 0
    _sp_is_radial = False  # True when sp cluster found via circle-fit
    _top_sp = []
    # I-5: Slide-relative minimum area (0.1% of slide) instead of absolute EMU
    _sp_min_area = int(slide_area * 0.001) if slide_area else 200000 * 200000
    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag == 'sp':
            sxf = _read_xfrm(el, "sp")
            if sxf and sxf['cx'] > 0 and sxf['cy'] > 0:
                area = sxf['cx'] * sxf['cy']
                # I-1: Skip full-slide background shapes (>70% of slide area)
                if slide_area and area > slide_area * 0.70:
                    continue
                # I-5: Skip shapes below relative minimum area
                if area < _sp_min_area:
                    continue
                _top_sp.append((el, sxf))

    # --- Convergence Point: Path Signature + Circle-Fit ---
    if len(_top_sp) >= 3:
        import hashlib
        from collections import defaultdict as _ddict
        _by_sig = _ddict(list)
        for el, sxf in _top_sp:
            # Area filtering already done above (I-1, I-5)
            sig = _get_path_signature(el)
            if sig is not None:
                sig_hash = hashlib.md5(sig.encode()).hexdigest()[:8]
                center = (sxf['x'] + sxf['cx'] / 2.0,
                          sxf['y'] + sxf['cy'] / 2.0)
                _by_sig[sig_hash].append((el, sxf, center))

        # Check each signature group for radial arrangement
        _best_radial = None
        _best_radial_n = 0
        for _sig_h, members in _by_sig.items():
            if len(members) < 3:
                continue
            _centers = [m[2] for m in members]
            _fit = _circle_fit_radial(_centers)
            if _fit is None:
                continue
            _cx, _cy, _mean_r, _r_cv, _gap_cv = _fit
            if _r_cv < 0.10 and _gap_cv < 0.25:
                # Valid radial ring — prefer largest group, then outermost
                if (len(members) > _best_radial_n or
                    (len(members) == _best_radial_n and
                     _best_radial is not None and _mean_r > _best_radial[4])):
                    _best_radial = (_sig_h, members, _cx, _cy, _mean_r,
                                   _r_cv, _gap_cv)
                    _best_radial_n = len(members)

        if _best_radial is not None:
            _sig_h, members, _, _, _, _r_cv, _gap_cv = _best_radial
            best_sp_originals = [m[0] for m in members]
            best_sp_cluster = [(m[0], m[1]) for m in members]
            best_sp_area = sum(m[1]['cx'] * m[1]['cy']
                               for m in members) / len(members)
            _sp_is_radial = True

        # --- Cross-signature radial merge ---
        # When path signatures split visually identical shapes (e.g., one
        # extra cubicBezTo segment due to PowerPoint re-tessellation), the
        # per-signature groups are too small.  Merge shapes by area
        # similarity and re-check circle-fit to recover the full ring.
        _all_custgeom = [(el, sxf, ctr) for members in _by_sig.values()
                         for (el, sxf, ctr) in members]
        if len(_all_custgeom) >= 4:
            # Cluster by area (40% ratio threshold)
            _sorted = sorted(_all_custgeom, key=lambda m: m[1]['cx'] * m[1]['cy'])
            _area_clusters = [[_sorted[0]]]
            for _m in _sorted[1:]:
                _prev_a = _area_clusters[-1][-1][1]['cx'] * _area_clusters[-1][-1][1]['cy']
                _cur_a = _m[1]['cx'] * _m[1]['cy']
                if _prev_a > 0 and _cur_a / _prev_a > 1.4:
                    _area_clusters.append([_m])
                else:
                    _area_clusters[-1].append(_m)

            for _ac in _area_clusters:
                if len(_ac) < 3:
                    continue
                # Skip if this cluster has fewer members than the current best
                if (best_sp_cluster is not None and
                        len(_ac) < len(best_sp_cluster)):
                    continue
                _ac_centers = [m[2] for m in _ac]
                _ac_fit = _circle_fit_radial(_ac_centers)
                if _ac_fit is None:
                    continue
                _ac_cx, _ac_cy, _ac_mr, _ac_rcv, _ac_gcv = _ac_fit
                if _ac_rcv < 0.12 and _ac_gcv < 0.30:
                    _ac_area = sum(m[1]['cx'] * m[1]['cy']
                                   for m in _ac) / len(_ac)
                    # Prefer: more members, then larger avg area
                    _cur_n = len(best_sp_cluster) if best_sp_cluster else 0
                    if (len(_ac) > _cur_n or
                            (len(_ac) == _cur_n and _ac_area > best_sp_area)):
                        best_sp_originals = [m[0] for m in _ac]
                        best_sp_cluster = [(m[0], m[1]) for m in _ac]
                        best_sp_area = _ac_area
                        _sp_is_radial = True

        # Stacked concentric detection: shapes with the same signature at
        # the same center (e.g., concentric blockArcs, pie slices, stacked
        # ellipses). Circle-fit returns None because mean_r=0 for these.
        if best_sp_cluster is None:
            for _sig_h, members in _by_sig.items():
                if len(members) < 3:
                    continue
                _centers = [m[2] for m in members]
                mcx = sum(c[0] for c in _centers) / len(_centers)
                mcy = sum(c[1] for c in _centers) / len(_centers)
                # Check if all centers are within 5% of average shape dim
                avg_dim = sum(m[1]['cx'] + m[1]['cy']
                              for m in members) / (2 * len(members))
                if avg_dim == 0:
                    continue
                max_spread = max(
                    math.hypot(c[0] - mcx, c[1] - mcy) for c in _centers)
                if max_spread < avg_dim * 0.05:
                    # All shapes at same center — stacked concentric
                    if len(members) > (len(best_sp_cluster) if best_sp_cluster else 0):
                        best_sp_originals = [m[0] for m in members]
                        best_sp_cluster = [(m[0], m[1]) for m in members]
                        best_sp_area = sum(
                            m[1]['cx'] * m[1]['cy']
                            for m in members) / len(members)

    # --- Fallback: Dimension clustering (for funnels/pyramids) ---
    if len(_top_sp) >= 3 and best_sp_cluster is None:
        dim_tol = 0.05  # 5% tolerance on the shared dimension

        A = NS['a']

        def _has_infographic_geometry(cluster):
            """Check that at least one shape in the cluster has non-trivial
            geometry (custGeom, or a prstGeom that isn't a plain rect/line).
            Clusters of only plain rectangles are text layouts, not infographics.
            """
            _trivial = {'rect', 'line', 'straightConnector1', 'bentConnector3'}
            for el, _ in cluster:
                if el.find('.//{%s}custGeom' % A) is not None:
                    return True
                pg = el.find('.//{%s}prstGeom' % A)
                if pg is not None:
                    prst = pg.get('prst', '')
                    if prst and prst not in _trivial:
                        return True
            return False

        for dim_key, other_key in [('cy', 'cx'), ('cx', 'cy')]:
            # Group by shared dimension (area filtering already done above)
            _by_dim = {}
            for el, sxf in _top_sp:
                val = sxf[dim_key]
                placed = False
                for ref_val in list(_by_dim.keys()):
                    if abs(val - ref_val) / max(ref_val, 1) < dim_tol:
                        _by_dim[ref_val].append((el, sxf))
                        placed = True
                        break
                if not placed:
                    _by_dim[val] = [(el, sxf)]

            for _dim_val, members in _by_dim.items():
                if len(members) < 3:
                    continue
                # Reject clusters of only plain rectangles (text layouts)
                if not _has_infographic_geometry(members):
                    continue
                avg_area = sum(s['cx'] * s['cy'] for _, s in members) / len(members)
                if avg_area > best_sp_area:
                    best_sp_area = avg_area
                    best_sp_originals = [el for el, _ in members]
                    best_sp_cluster = members

    # I-2: Apply spatial density filter to sp cluster — keep only the
    # largest spatially-connected component, discard isolated decoratives
    if best_sp_cluster is not None and len(best_sp_cluster) >= 3:
        filtered = _spatial_density_filter(best_sp_cluster)
        if len(filtered) >= 2:
            best_sp_cluster = filtered
            best_sp_originals = [el for el, _ in filtered]
            best_sp_area = sum(s['cx'] * s['cy']
                               for _, s in filtered) / len(filtered)

    # 3c: Choose grpSp cluster or sp cluster based on total area.
    # Radial sp clusters (detected via circle-fit) override the 2x area
    # requirement — radial freeforms are the primary structure even when
    # grpSp companion groups have larger bounding boxes.
    use_sp_cluster = (best_sp_cluster is not None and
                      (best_grp_cluster is None or
                       _sp_is_radial or
                       best_sp_area > best_grp_area * 2))

    if use_sp_cluster:
        # Strategy 4a: If element classifier found more stages than the sp
        # cluster, prefer the broader view (e.g. multi-ring radials where
        # Strategy 3's single-signature match catches only one ring).
        if len(_ec_stages) > len(best_sp_originals) and len(_ec_stages) >= 3:
            ec_originals = [s.element for s in _ec_stages]
            # Composite detection: many bare sp may be composite stages
            if not _sp_is_radial and len(ec_originals) >= 8:
                comp, consumed = _try_composite_detection(ec_originals, slide_w, slide_h)
                if comp is not None:
                    wrapper = _make_virtual_wrapper(comp)
                    return wrapper, True, consumed
            wrapper = _make_virtual_wrapper(ec_originals)
            return wrapper, True, ec_originals
        # Composite detection: many bare sp may be composite stages
        if not _sp_is_radial and len(best_sp_originals) >= 8:
            comp, consumed = _try_composite_detection(best_sp_originals, slide_w, slide_h)
            if comp is not None:
                wrapper = _make_virtual_wrapper(comp)
                return wrapper, True, consumed
        # Wrap sp elements as virtual wrapper (unit_tag will be "sp")
        wrapper = _make_virtual_wrapper(best_sp_originals)
        return wrapper, True, best_sp_originals

    if best_grp_cluster is not None:
        best_cluster = best_grp_cluster

        # Expand cluster: include any other top-level elements with matching
        # SIZE even if their internal structure or tag differs.
        wrapped_sp_originals = []
        ref_xf = _read_xfrm(best_cluster[0], "grpSp")
        if ref_xf:
            ref_cx, ref_cy = ref_xf['cx'], ref_xf['cy']
            size_tol = 0.05  # 5% tolerance
            cluster_set = set(id(g) for g in best_cluster)

            # Check other grpSp elements
            for g in top_groups:
                if id(g) in cluster_set:
                    continue
                gxf = _read_xfrm(g, "grpSp")
                if gxf is None:
                    continue
                cx_ratio = abs(gxf['cx'] - ref_cx) / max(ref_cx, 1)
                cy_ratio = abs(gxf['cy'] - ref_cy) / max(ref_cy, 1)
                if cx_ratio < size_tol and cy_ratio < size_tol:
                    best_cluster.append(g)
                    cluster_set.add(id(g))

            # Also check top-level sp elements with matching size.
            wrapped_sp_originals = []
            for el in sp_tree:
                tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
                if tag != 'sp' or id(el) in cluster_set:
                    continue
                sxf = _read_xfrm(el, "sp")
                if sxf is None:
                    continue
                cx_ratio = abs(sxf['cx'] - ref_cx) / max(ref_cx, 1)
                cy_ratio = abs(sxf['cy'] - ref_cy) / max(ref_cy, 1)
                if cx_ratio < size_tol and cy_ratio < size_tol:
                    synth = _wrap_sp_as_group(el, sxf)
                    best_cluster.append(synth)
                    cluster_set.add(id(synth))
                    wrapped_sp_originals.append(el)

        sp_tree_originals = [g for g in best_cluster
                             if any(g is tg for tg in top_groups)]
        sp_tree_originals.extend(wrapped_sp_originals)
        wrapper = _make_virtual_wrapper(best_cluster)
        return wrapper, True, sp_tree_originals

    # Strategy 4b: Element classifier fallback (pure).
    # Fires when strategies 1-3 all failed.  Uses pre-computed _ec_stages.
    if len(_ec_stages) >= 2:
        ec_originals = [s.element for s in _ec_stages]
        # Composite detection: many bare sp may be composite stages
        if len(ec_originals) >= 8:
            comp, consumed = _try_composite_detection(ec_originals, slide_w, slide_h)
            if comp is not None:
                wrapper = _make_virtual_wrapper(comp)
                return wrapper, True, consumed
        wrapper = _make_virtual_wrapper(ec_originals)
        return wrapper, True, ec_originals

    # Strategy 5: Identity pass-through — wrap ALL top-level elements as a
    # single virtual group. Detection failed, but pipeline should never crash.
    # The resulting descriptor will have axis="identity" and generation will
    # deepcopy elements unchanged.
    all_top = []
    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            all_top.append(el)
    if all_top:
        log.warning("Strategies 1-4 failed; using identity pass-through (Strategy 5)")
        wrapper = _make_virtual_wrapper(all_top)
        return wrapper, True, all_top

    return None, False, []


def compute_element_coverage(sp_tree, parent_grp, source_units, companion_elements=None):
    """Phase 1A: Compute element coverage report for a slide.

    Walks the spTree and classifies every element as processed (part of
    primary/companion family), fixed (preserved as-is), or dropped.

    Args:
        sp_tree: The slide spTree element.
        parent_grp: The detected parent group (may be virtual).
        source_units: List of unit elements in the primary family.
        companion_elements: Optional list of companion XML elements.

    Returns:
        dict: {total, processed, fixed, dropped, by_type: {tag: {total, processed, fixed, dropped}}}
    """
    P = NS['p']
    TAG_NAMES = {'sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'}

    # Collect all top-level elements from spTree
    all_elements = []
    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag in TAG_NAMES:
            all_elements.append((el, tag))

    # Build identity sets for classification
    processed_ids = set()
    # All elements inside the parent group are "processed"
    if parent_grp is not None:
        for el in parent_grp.iter():
            processed_ids.add(id(el))
        processed_ids.add(id(parent_grp))

    # Source units
    for u in (source_units or []):
        processed_ids.add(id(u))
        for child in u.iter():
            processed_ids.add(id(child))

    # Companion elements
    for ce in (companion_elements or []):
        processed_ids.add(id(ce))
        if hasattr(ce, 'iter'):
            for child in ce.iter():
                processed_ids.add(id(child))

    # Classify
    by_type = {}
    total = processed = fixed = dropped = 0

    for el, tag in all_elements:
        total += 1
        if tag not in by_type:
            by_type[tag] = {"total": 0, "processed": 0, "fixed": 0, "dropped": 0}
        by_type[tag]["total"] += 1

        if id(el) in processed_ids:
            processed += 1
            by_type[tag]["processed"] += 1
        else:
            # Elements not in primary/companion family are "fixed" (preserved as-is)
            # unless they're completely invisible or decorative
            fixed += 1
            by_type[tag]["fixed"] += 1

    return {
        "total": total,
        "processed": processed,
        "fixed": fixed,
        "dropped": dropped,
        "by_type": by_type,
    }


def find_all_repeating_structures(sp_tree, slide_w=0, slide_h=0):
    """Find ALL repeating families on a slide (Phase 4A: multi-family support).

    Returns a list of (parent_grp, is_virtual, original_elements, family_index)
    tuples. The first entry (family_index=0) is the primary family (largest by area).
    Additional entries are secondary families that can be independently scaled.

    Currently returns a single family (delegates to find_repeating_structure).
    Future: detect multiple independent repeating structures on the same slide.
    """
    primary = find_repeating_structure(sp_tree, slide_w=slide_w, slide_h=slide_h)
    if primary[0] is None:
        return []
    return [(primary[0], primary[1], primary[2], 0)]


def detect_unit_tag(parent_grp) -> str:
    """Detect whether repeating units are grpSp (sub-groups) or sp (direct shapes)."""
    sub_groups = parent_grp.findall('{%s}grpSp' % NS['p'])
    if sub_groups and len(sub_groups) >= 2:
        return "grpSp"
    return "sp"


def _detect_repeating_pattern(values: List[int], tolerance: float = 0.10) -> bool:
    """Detect if values follow a repeating pattern (e.g., [A, B, A, B, ...])
    rather than a monotonic progression (e.g., [100, 90, 80, 70, ...]).

    Returns True if the values repeat with a period of 1 or 2,
    False if they vary monotonically or irregularly.
    """
    if len(values) <= 2:
        return False

    # Check period-1: all same (within tolerance)
    avg = sum(values) / len(values)
    if avg > 0 and all(abs(v - avg) / avg < tolerance for v in values):
        return False  # Constant is not a "pattern", it's just constant

    # Check period-2: alternating between two values
    evens = values[0::2]
    odds = values[1::2]
    if evens and odds:
        even_avg = sum(evens) / len(evens)
        odd_avg = sum(odds) / len(odds)
        if even_avg > 0 and odd_avg > 0:
            even_ok = all(abs(v - even_avg) / even_avg < tolerance for v in evens)
            odd_ok = all(abs(v - odd_avg) / odd_avg < tolerance for v in odds)
            if even_ok and odd_ok and abs(even_avg - odd_avg) / max(even_avg, odd_avg) > tolerance:
                return True  # Alternating pattern detected

    return False


def _is_monotonic(values: List, tolerance: float = 0.02) -> bool:
    """True if values are monotonically increasing OR decreasing within tolerance.

    Tolerance is relative to the range of values. Used by opaque axis detection
    to identify taper patterns (e.g., funnel widths decreasing along Y).
    """
    if len(values) < 2:
        return True
    val_range = max(values) - min(values)
    if val_range == 0:
        return True  # constant sequence is monotonic
    diffs = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    norm_diffs = [d / val_range for d in diffs]
    return (all(d >= -tolerance for d in norm_diffs) or
            all(d <= tolerance for d in norm_diffs))


def _circle_fit_center(units: List) -> Optional[Tuple[int, int, float]]:
    """Least-squares circle fit through stage bbox centers (Kåsa method).

    Returns (center_x, center_y, radius) in EMU, or None if underdetermined.
    Geometry-aware: pure math, no shape knowledge needed.
    """
    import numpy as np
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    n = len(centers)
    if n < 3:
        # For 2 points, use midpoint as center
        if n == 2:
            cx = (centers[0][0] + centers[1][0]) // 2
            cy = (centers[0][1] + centers[1][1]) // 2
            r = math.hypot(centers[0][0] - cx, centers[0][1] - cy)
            return (cx, cy, r)
        return None
    # Kåsa algebraic circle fit: solve A·[Cx, Cy, D]^T = b
    # where Ai = [2xi, 2yi, 1], bi = xi^2 + yi^2, R = sqrt(Cx^2 + Cy^2 + D)
    A = []
    b = []
    for x, y in centers:
        A.append([2.0 * x, 2.0 * y, 1.0])
        b.append(float(x * x + y * y))
    A = np.array(A)
    b = np.array(b)
    try:
        result, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
        cx = round(result[0])
        cy = round(result[1])
        r = math.sqrt(max(0, result[0] ** 2 + result[1] ** 2 + result[2]))
        return (cx, cy, r)
    except (np.linalg.LinAlgError, ValueError):
        return None


def _detect_structural_core_ratios(
    unit_elements: List, units: List[UnitInfo], axis: str,
    visual_center: Optional[Dict] = None,
) -> Optional[List[float]]:
    """Detect the structural core child within each opaque stage group.

    For opaque templates (non-identity transforms), the stage group's bounding
    box may include both the structural core shape (e.g., funnel ring) and
    companion elements (e.g., callout boxes). The bbox center is skewed by
    companions, breaking centering.

    This function finds the structural core child in each stage group — the
    child whose slide-space cross-axis center is closest to the visual center —
    and returns its position ratio within the child coordinate space.

    Args:
        unit_elements: XML elements for each stage group (spatial order)
        units: UnitInfo list (spatial order, matching unit_elements)
        axis: "vertical" or "horizontal"
        visual_center: Dict with "x" and "y" keys (from canonical_geometry).
                       If None, falls back to mean of group centers.

    Returns:
        List of ratios (one per stage): the structural core's cross-axis center
        position as a fraction of chExt. Used during generation to center the
        structural core (not the bbox) at visual_center.
        Returns None if structural core detection is not applicable (e.g., all
        children are similarly centered — bbox centering is fine).
    """
    is_vertical = (axis == "vertical")
    N = len(units)
    if N == 0:
        return None

    # Fix 3: Use the canonical visual_center if provided (consistent with
    # _compute_canonical_geometry). Fall back to mean of group centers.
    if visual_center:
        visual_center_cross = visual_center.get("x" if is_vertical else "y", 0)
    else:
        if is_vertical:
            group_centers = [u.x + u.cx // 2 for u in units]
        else:
            group_centers = [u.y + u.cy // 2 for u in units]
        visual_center_cross = sum(group_centers) / len(group_centers)

    core_ratios = []
    has_significant_offset = False

    for idx, (el, u) in enumerate(zip(unit_elements, units)):
        if is_vertical:
            off = u.x
            ext = u.cx
            chOff = u.ch_x
            chExt = u.ch_cx
        else:
            off = u.y
            ext = u.cy
            chOff = u.ch_y
            chExt = u.ch_cy

        if chExt == 0 or ext == 0:
            core_ratios.append(0.5)  # fallback: center of bbox
            continue

        # Find children of this group element
        child_tags = [
            '{%s}grpSp' % NS['p'],
            '{%s}sp' % NS['p'],
        ]
        children_xfrms = []
        for tag in child_tags:
            for child_el in el.findall(tag):
                child_xf = _read_xfrm(child_el, "grpSp" if "grpSp" in tag else "sp")
                if child_xf:
                    children_xfrms.append(child_xf)

        if not children_xfrms:
            core_ratios.append(0.5)
            continue

        # Map each child's cross-axis center to slide coordinates
        best_child_ratio = 0.5
        best_distance = float('inf')

        for cxf in children_xfrms:
            if is_vertical:
                child_center_child = cxf['x'] + cxf['cx'] // 2
                child_center_slide = off + (child_center_child - chOff) * ext / chExt
            else:
                child_center_child = cxf['y'] + cxf['cy'] // 2
                child_center_slide = off + (child_center_child - chOff) * ext / chExt

            distance = abs(child_center_slide - visual_center_cross)
            if distance < best_distance:
                best_distance = distance
                # Compute ratio: where this child's center sits within child space
                best_child_ratio = (child_center_child - chOff) / chExt

        core_ratios.append(round(best_child_ratio, 6))

        # Check if the structural core position differs significantly from bbox center (0.5)
        if abs(best_child_ratio - 0.5) > 0.05:
            has_significant_offset = True

    # Only return ratios if they actually differ from bbox centering.
    # If all ratios are ~0.5, bbox centering works fine — no need for core ratios.
    if not has_significant_offset:
        return None

    return core_ratios


def _detect_grid(units: List[UnitInfo], tolerance_emu: int = 300000,
                  slide_w: int = 0, slide_h: int = 0) -> Tuple[bool, int, int, List[int], List[int]]:
    """Detect if units form a 2D grid layout.

    Buckets X and Y positions with tolerance, then checks if
    n_cols × n_rows == n_units (or close to it, for partially-filled grids).

    Args:
        units: List of UnitInfo
        tolerance_emu: Max EMU difference to consider two positions the same column/row.
                       Overridden by slide-relative 2.5% if slide_w/slide_h provided.
        slide_w: Slide width in EMU (for relative tolerance). 0 = use tolerance_emu.
        slide_h: Slide height in EMU (for relative tolerance). 0 = use tolerance_emu.

    Returns:
        (is_grid, n_cols, n_rows, col_positions, row_positions)
        col_positions and row_positions are sorted representative X/Y values.
    """
    # Use slide-relative tolerance when slide dimensions are available
    if slide_w > 0:
        tolerance_emu = max(tolerance_emu, round(slide_w * 0.025))
    if len(units) < 4:
        return False, 0, 0, [], []

    # Bucket X positions
    xs = sorted(u.x for u in units)
    col_buckets = []
    for x in xs:
        placed = False
        for bucket in col_buckets:
            if abs(x - bucket[0]) <= tolerance_emu:
                bucket.append(x)
                placed = True
                break
        if not placed:
            col_buckets.append([x])

    # Bucket Y positions
    ys = sorted(u.y for u in units)
    row_buckets = []
    for y in ys:
        placed = False
        for bucket in row_buckets:
            if abs(y - bucket[0]) <= tolerance_emu:
                bucket.append(y)
                placed = True
                break
        if not placed:
            row_buckets.append([y])

    n_cols = len(col_buckets)
    n_rows = len(row_buckets)
    n_units = len(units)

    # Grid requires at least 2 columns AND 2 rows
    if n_cols < 2 or n_rows < 2:
        return False, 0, 0, [], []

    # Check if grid can explain the unit count:
    # Perfect grid: cols × rows == units
    # Partial grid: cols × rows >= units AND units > max(cols, rows)
    # (i.e., not just a single row or column)
    if n_cols * n_rows < n_units:
        return False, 0, 0, [], []

    # Make sure it's genuinely 2D, not just a slightly-misaligned row/column
    # Each column should have at least 1 unit, each row at least 1 unit
    if any(len(b) == 0 for b in col_buckets) or any(len(b) == 0 for b in row_buckets):
        return False, 0, 0, [], []

    # Check for tapering/centering: if center-X positions cluster into fewer
    # columns than left-edge X positions, this is a centered linear layout
    # (e.g., funnel stages with decreasing widths), NOT a grid.
    center_xs = sorted(u.x + u.cx // 2 for u in units)
    center_col_buckets = []
    for cx in center_xs:
        placed = False
        for bucket in center_col_buckets:
            if abs(cx - bucket[0]) <= tolerance_emu:
                bucket.append(cx)
                placed = True
                break
        if not placed:
            center_col_buckets.append([cx])
    if len(center_col_buckets) < n_cols:
        # Elements are center-aligned but have varying widths (tapering).
        # Not a true grid — it's a centered linear layout.
        return False, 0, 0, [], []

    # Representative positions (average of each bucket)
    col_positions = [round(sum(b) / len(b)) for b in col_buckets]
    row_positions = [round(sum(b) / len(b)) for b in row_buckets]

    return True, n_cols, n_rows, sorted(col_positions), sorted(row_positions)


def learn(parent_grp, source_template: str = "", source_slide: int = 0,
          envelope_bottom_width: int = 0, verbose: bool = False,
          sp_tree=None, slide_w: int = 0, slide_h: int = 0,
          identity_passthrough: bool = False) -> LayoutDescriptor:
    """
    Extract a LayoutDescriptor from a parent group element.

    Args:
        parent_grp: The XML element of the parent group
        source_template: Path to source PPTX (for metadata)
        source_slide: Slide index (for metadata)
        envelope_bottom_width: True bottom width from outer contour (if known)
        verbose: Print debug info
    """
    desc = LayoutDescriptor()
    desc.source_template = source_template
    desc.source_slide = source_slide

    # Detect unit type
    desc.unit_tag = detect_unit_tag(parent_grp)

    # Read parent transform
    p_xfrm = _read_xfrm(parent_grp, "grpSp")
    if p_xfrm:
        desc.parent_x = p_xfrm['x']
        desc.parent_y = p_xfrm['y']
        desc.parent_cx = p_xfrm['cx']
        desc.parent_cy = p_xfrm['cy']

    # Find repeating units
    if desc.unit_tag == "grpSp":
        unit_elements = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        unit_elements = parent_grp.findall('{%s}sp' % NS['p'])

    # Filter out structural outliers (e.g., a spine mixed with stage bands).
    # If all units are sp, check aspect ratios: elements whose orientation
    # class (portrait vs landscape) differs from the majority are structural,
    # not stages.  Only filter when there's a clear majority (≥3 in one class).
    # Skip for radial-like arrangements where mixed orientations are expected.
    if desc.unit_tag == "sp" and len(unit_elements) >= 3:
        _orientations = []  # (element, 'L'andscape or 'P'ortrait)
        _xf_list = []
        for _el in unit_elements:
            _xf = _read_xfrm(_el, "sp")
            if _xf and _xf['cx'] > 0 and _xf['cy'] > 0:
                _aspect = _xf['cx'] / _xf['cy']
                _orientations.append((_el, 'L' if _aspect >= 1.0 else 'P'))
                _xf_list.append(_xf)
            else:
                _orientations.append((_el, '?'))
        _l_count = sum(1 for _, o in _orientations if o == 'L')
        _p_count = sum(1 for _, o in _orientations if o == 'P')

        # Detect radial-like arrangement: if both X and Y spreads are
        # significant, the shapes are arranged in 2D (radial/grid), not
        # along a single axis.  Orientation filtering is only valid for
        # predominantly linear layouts.
        _is_2d = False
        if len(_xf_list) >= 3:
            _xs = [xf['x'] + xf['cx'] / 2 for xf in _xf_list]
            _ys = [xf['y'] + xf['cy'] / 2 for xf in _xf_list]
            _x_spread = max(_xs) - min(_xs)
            _y_spread = max(_ys) - min(_ys)
            _max_spread = max(_x_spread, _y_spread, 1)
            _min_spread = min(_x_spread, _y_spread)
            # 2D if minor axis is at least 30% of major axis
            if _min_spread > _max_spread * 0.30:
                _is_2d = True

        # Only filter if dominant class has ≥3 members and outliers exist
        if not _is_2d:
            if _l_count >= 3 and _p_count >= 1 and _p_count <= len(unit_elements) // 3:
                unit_elements = [el for el, o in _orientations if o == 'L']
            elif _p_count >= 3 and _l_count >= 1 and _l_count <= len(unit_elements) // 3:
                unit_elements = [el for el, o in _orientations if o == 'P']

    desc.source_unit_count = len(unit_elements)

    # Extract geometry for each unit
    for idx, el in enumerate(unit_elements):
        xf = _read_xfrm(el, desc.unit_tag)
        if xf is None:
            continue
        child_count = _count_children(el, desc.unit_tag)
        unit = UnitInfo(
            index=idx, role="body",
            x=xf['x'], y=xf['y'], cx=xf['cx'], cy=xf['cy'],
            ch_x=xf['ch_x'], ch_y=xf['ch_y'],
            ch_cx=xf['ch_cx'], ch_cy=xf['ch_cy'],
            child_count=child_count,
        )
        desc.units.append(unit)

    if not desc.units:
        return desc

    # Phase 1B: Identity pass-through — no repeating structure detected,
    # just store raw positions for deepcopy at generation time.
    if identity_passthrough:
        desc.axis = "identity"
        desc.unit_xml_order = list(range(len(desc.units)))
        if verbose:
            print(f"  IDENTITY PASS-THROUGH: {len(desc.units)} elements stored as-is")
        return desc

    # Detect non-identity transforms (chExt != ext).
    # When present, generate() uses the opaque path: only change off/ext,
    # never touch children. PowerPoint handles scaling via ext:chExt ratio.
    desc.is_opaque = any(
        u.ch_cx != u.cx or u.ch_cy != u.cy
        for u in desc.units
    )

    # ── Extract structural elements (non-unit siblings) for corroboration ──
    # These are arcs, rings, connectors etc. that are NOT stage units.
    # Used as tiebreaker evidence for radial classification.
    _unit_set = set(id(el) for el in unit_elements)
    _structural_elements = []
    for _ch in parent_grp:
        if id(_ch) not in _unit_set:
            _ch_tag = _ch.tag.split('}')[-1] if '}' in _ch.tag else _ch.tag
            if _ch_tag in ('sp', 'grpSp', 'cxnSp'):
                _structural_elements.append(_ch)
    # Also check sp_tree siblings (for virtual wrappers where arcs are
    # top-level sp elements outside the wrapper group).
    # Walk up from parent_grp to find sp_tree, or use passed-in sp_tree.
    _sp_tree = parent_grp.getparent() if hasattr(parent_grp, 'getparent') else None
    if _sp_tree is not None:
        _sp_tree_tag = _sp_tree.tag.split('}')[-1] if '}' in _sp_tree.tag else _sp_tree.tag
        if _sp_tree_tag != 'spTree':
            _sp_tree = None  # parent wasn't spTree, try fallback
    if _sp_tree is None and sp_tree is not None:
        # Virtual wrapper case: parent_grp is detached, use passed-in sp_tree
        _sp_tree = sp_tree
    if _sp_tree is not None:
        _parent_id = id(parent_grp)
        for _ch in _sp_tree:
            if id(_ch) != _parent_id and id(_ch) not in _unit_set:
                _ch_tag = _ch.tag.split('}')[-1] if '}' in _ch.tag else _ch.tag
                if _ch_tag in ('sp', 'cxnSp'):
                    _structural_elements.append(_ch)

    # ── Early radial check (before grid detection) ──
    # Radial layouts can appear grid-like (e.g., 4 cards in 2×2).
    # Check radial signal first to prevent false grid detection.
    # BUT: validate with circle-fit quality — 3D perspective funnels/pyramids
    # have alternating offsets that fool the ML classifier into saying "radial".
    _early_radial = False
    try:
        from type_geometry import infer_fine_type_early, _TYPE_AXIS_MAP
        _early_type = infer_fine_type_early(desc.units, unit_elements, parent_grp,
                                            structural_elements=_structural_elements,
                                            slide_w=slide_w, slide_h=slide_h)
        if _early_type and _early_type.confidence >= 0.7:
            _mapped = _TYPE_AXIS_MAP.get(_early_type.fine_type)
            if _mapped == "radial":
                # Validate: stages must actually lie on a circle
                _fitted_early = _circle_fit_center(desc.units)
                _radial_valid = False
                if _fitted_early and len(desc.units) >= 3:
                    import numpy as _np_early
                    _radii_early = [math.hypot(u.x + u.cx // 2 - _fitted_early[0],
                                               u.y + u.cy // 2 - _fitted_early[1])
                                    for u in desc.units]
                    _r_cv_early = (_np_early.std(_radii_early) /
                                   _np_early.mean(_radii_early)
                                   if _np_early.mean(_radii_early) > 0 else 999)
                    _radial_valid = (_r_cv_early < 0.15)

                    # Additional check: if stages taper (widths or heights
                    # monotonically change along one spatial axis), this is
                    # a linear layout with perspective, not truly radial.
                    # Funnels/pyramids trigger this — their 3D offsets can
                    # accidentally fit a circle.
                    if _radial_valid:
                        _by_y = sorted(desc.units, key=lambda u: u.y)
                        _by_x = sorted(desc.units, key=lambda u: u.x)
                        _cxs_by_y = [u.cx for u in _by_y]
                        _cys_by_x = [u.cy for u in _by_x]
                        _cx_mono = _is_monotonic(_cxs_by_y)
                        _cy_mono = _is_monotonic(_cys_by_x)
                        _cx_var = (max(_cxs_by_y) - min(_cxs_by_y)) / max(1, sum(_cxs_by_y) / len(_cxs_by_y))
                        _cy_var = (max(_cys_by_x) - min(_cys_by_x)) / max(1, sum(_cys_by_x) / len(_cys_by_x))
                        # Taper = monotonic + >5% variation
                        if (_cx_mono and _cx_var > 0.05) or (_cy_mono and _cy_var > 0.05):
                            _radial_valid = False
                            if verbose:
                                _taper_axis = "Y" if (_cx_mono and _cx_var > 0.05) else "X"
                                print(f"  Radial rejected (taper along {_taper_axis}): "
                                      f"cx_mono={_cx_mono} cx_var={_cx_var:.3f}, "
                                      f"cy_mono={_cy_mono} cy_var={_cy_var:.3f}")
                elif _fitted_early:
                    _radial_valid = (_early_type.confidence >= 0.95)

                if _radial_valid:
                    _early_radial = True
                    if verbose:
                        print(f"  Early radial detected: {_early_type.fine_type} "
                              f"(conf={_early_type.confidence:.2f}), skipping grid check")
                elif verbose:
                    _cv_str = f"{_r_cv_early:.3f}" if '_r_cv_early' in dir() else "N/A"
                    print(f"  Early radial rejected: {_early_type.fine_type} "
                          f"(conf={_early_type.confidence:.2f}), radius CV={_cv_str} "
                          f"> 0.15 — not a true radial")
    except ImportError:
        pass

    # Detect layout axis — check for grid layout first
    xs = [u.x for u in desc.units]
    ys = [u.y for u in desc.units]
    x_spread = max(xs) - min(xs)
    y_spread = max(ys) - min(ys)

    # Grid detection: bucket X and Y positions, check if cols × rows ≈ unit count
    grid_detected = False
    if len(desc.units) >= 4 and not _early_radial:
        grid_detected, g_cols, g_rows, col_pos, row_pos = _detect_grid(
            desc.units, slide_w=slide_w, slide_h=slide_h)
        if grid_detected:
            desc.axis = "grid"
            desc.grid_cols = g_cols
            desc.grid_rows = g_rows
            desc.grid_col_positions = col_pos
            desc.grid_row_positions = row_pos
            # Cell size: average of all units
            desc.grid_cell_cx = round(sum(u.cx for u in desc.units) / len(desc.units))
            desc.grid_cell_cy = round(sum(u.cy for u in desc.units) / len(desc.units))
            if verbose:
                print(f"  Grid detected: {g_cols}×{g_rows} = {g_cols*g_rows} cells")
                print(f"  Col positions: {col_pos}")
                print(f"  Row positions: {row_pos}")

            # Grid path: store XML order.
            # Grid layouts don't use progression functions/overlap/regions.
            desc.unit_xml_order = list(range(len(desc.units)))

            # C8 Fix: Compute canonical_geometry + DLM for grid layouts
            # (previously returned early, leaving grid templates with no geometry model)
            desc.canonical_geometry = {
                "raw_positions": [{"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy}
                                  for u in desc.units],
            }
            try:
                from type_geometry import compute_design_language
                dl = compute_design_language(
                    desc.units, unit_elements_spatial, desc.axis,
                )
                dl.pop("_raw_size_classes", None)
                desc.canonical_geometry["design_language"] = dl
            except Exception:
                pass

            if verbose:
                print(f"LayoutDescriptor learned:")
                print(f"  Units: {desc.source_unit_count} ({desc.unit_tag})")
                print(f"  Axis: grid ({g_cols}×{g_rows})")
                print(f"  Cell size: {desc.grid_cell_cx}×{desc.grid_cell_cy}")
                print(f"  Opaque: {desc.is_opaque}")

            return desc

    if not grid_detected:
        desc.axis = "vertical" if y_spread >= x_spread else "horizontal"

        # Opaque axis correction: raw off.x/off.y spread is unreliable for 3D
        # perspective templates (e.g., funnel1) because perspective transforms
        # shift units L/R, inflating X spread artificially.
        # Fix: check if cross-axis sizes taper monotonically when sorted by
        # each axis position. The axis that shows taper is the progression axis.
        if desc.is_opaque:
            by_y = sorted(desc.units, key=lambda u: u.y)
            by_x = sorted(desc.units, key=lambda u: u.x)

            cx_by_y = [u.cx for u in by_y]  # widths sorted by Y
            cy_by_x = [u.cy for u in by_x]  # heights sorted by X

            # A sequence "tapers" if it is monotonic AND has meaningful variation.
            # Constant sequences (all heights equal) are monotonic but do NOT taper.
            def _has_taper(values):
                if not _is_monotonic(values):
                    return False
                val_range = max(values) - min(values)
                avg = sum(values) / len(values)
                return avg > 0 and val_range / avg > 0.05  # >5% variation

            cx_tapers = _has_taper(cx_by_y)
            cy_tapers = _has_taper(cy_by_x)

            if cx_tapers and not cy_tapers:
                desc.axis = "vertical"
            elif cy_tapers and not cx_tapers:
                desc.axis = "horizontal"
            # else: both or neither taper — keep spread-based detection

    # Sort units by progression-axis position so spatial order matches index order.
    # Store the XML→spatial mapping for source unit lookup.
    sort_key = (lambda u: u.y) if desc.axis == "vertical" else (lambda u: u.x)
    indexed = [(u.index, u) for u in desc.units]
    indexed.sort(key=lambda pair: sort_key(pair[1]))
    desc.unit_xml_order = [pair[0] for pair in indexed]
    # Sort unit_elements to match spatial order (needed for structural core detection)
    unit_elements_spatial = [unit_elements[pair[0]] for pair in indexed]
    # Check if sorting changed anything (skip reindex if already in order)
    if desc.unit_xml_order != list(range(len(desc.units))):
        desc.units = []
        for new_idx, (_, u) in enumerate(indexed):
            u.index = new_idx
            desc.units.append(u)
    else:
        desc.unit_xml_order = list(range(len(desc.units)))

    # Role detection: is unit[0] structurally different?
    # Use the primary-axis size (cy for vertical, cx for horizontal)
    _primary_sizes = [u.cy if desc.axis == "vertical" else u.cx for u in desc.units]
    if len(desc.units) >= 3:
        body_sizes = _primary_sizes[1:]
        body_avg = sum(body_sizes) / len(body_sizes)
        if body_avg > 0:
            ratio = _primary_sizes[0] / body_avg
            if abs(ratio - 1.0) > 0.15:
                desc.has_lid = True
                desc.lid_ratio = ratio
                desc.units[0].role = "lid"

        # Also check child count difference
        body_child_counts = [u.child_count for u in desc.units[1:]]
        if body_child_counts:
            body_cc_avg = sum(body_child_counts) / len(body_child_counts)
            if body_cc_avg > 0 and desc.units[0].child_count != int(body_cc_avg):
                desc.has_lid = True
                desc.units[0].role = "lid"
                if not (abs(desc.lid_ratio - 1.0) > 0.15):
                    desc.lid_ratio = _primary_sizes[0] / body_avg if body_avg > 0 else 1.0

    # --- AXIS-NEUTRAL LEARNING ---
    # Use accessor functions so all logic works for any axis.
    # progress_dim: the dimension units are laid out along (Y for vertical, X for horizontal)
    # cross_dim: the perpendicular dimension (X for vertical, Y for horizontal)
    if desc.axis == "vertical":
        _p_pos = lambda u: u.y      # progression position
        _p_size = lambda u: u.cy    # progression size
        _c_pos = lambda u: u.x      # cross-axis position
        _c_size = lambda u: u.cx    # cross-axis size
    else:
        _p_pos = lambda u: u.x
        _p_size = lambda u: u.cx
        _c_pos = lambda u: u.y
        _c_size = lambda u: u.cy

    # Region bounds (along progression axis)
    desc.region_top = _p_pos(desc.units[0])
    last = desc.units[-1]
    desc.region_bottom = _p_pos(last) + _p_size(last)

    # Cross-axis sizes and positions
    cross_sizes = [_c_size(u) for u in desc.units]
    cross_positions = [_c_pos(u) for u in desc.units]
    progress_sizes = [_p_size(u) for u in desc.units]

    # Detect cross-axis behavior: PATTERN (alternating/repeating) vs TAPER (monotonic change)
    # A pattern cycles when scaling; a taper interpolates.
    _is_cross_pattern = _detect_repeating_pattern(cross_sizes)
    _is_cross_pos_pattern = _detect_repeating_pattern(cross_positions)

    # Always store cross-axis positions and sizes for pattern cycling
    desc.cross_axis_positions = cross_positions
    desc.cross_axis_heights = cross_sizes

    # Envelope curve: only if cross-axis sizes vary monotonically (taper, not pattern)
    if not _is_cross_pattern:
        total_span = desc.region_bottom - desc.region_top
        top_cross = cross_sizes[0]
        if total_span > 0 and top_cross > 0:
            curve = []
            for u in desc.units:
                frac = (_p_pos(u) - desc.region_top) / total_span
                s_frac = _c_size(u) / top_cross
                curve.append((round(frac, 6), round(s_frac, 6)))
            # Envelope bottom
            if envelope_bottom_width > 0:
                desc.envelope_bottom_width = envelope_bottom_width
            else:
                desc.envelope_bottom_width = cross_sizes[-1]
            bottom_frac = desc.envelope_bottom_width / top_cross if top_cross > 0 else 0
            curve.append((1.0, round(bottom_frac, 6)))
            desc.envelope_curve = curve
    else:
        desc.envelope_bottom_width = 0
        desc.envelope_curve = []

    # Fit progression-axis size function (height for vertical, width for horizontal)
    desc.height_fn = fit_progression(progress_sizes, "progress_size")

    # Fit cross-axis size function (width for vertical, height for horizontal)
    if not _is_cross_pattern:
        if desc.envelope_bottom_width > 0 and desc.envelope_bottom_width != cross_sizes[-1]:
            desc.width_fn = _fit_width_with_envelope(cross_sizes, desc.envelope_bottom_width)
        else:
            desc.width_fn = fit_progression(cross_sizes, "cross_size")
    else:
        desc.width_fn = fit_progression(cross_sizes, "cross_size")

    # Cross-axis centering
    center_cross = _c_pos(desc.units[0]) + _c_size(desc.units[0]) // 2
    desc.x_fn = ProgressionFunction("centered", {"center_x": center_cross})

    # Overlap calculation (along progression axis)
    overlaps = []
    for i in range(len(desc.units) - 1):
        curr_end = _p_pos(desc.units[i]) + _p_size(desc.units[i])
        next_start = _p_pos(desc.units[i + 1])
        overlaps.append(curr_end - next_start)

    if overlaps:
        body_units = [u for u in desc.units if u.role == "body"]
        if body_units:
            body_p_avg = sum(_p_size(u) for u in body_units) / len(body_units)
        else:
            body_p_avg = _p_size(desc.units[0])
        desc.overlap_ratio = (sum(overlaps) / len(overlaps)) / body_p_avg if body_p_avg > 0 else 0.0

        # Per-pair overlap ratios: overlap_i / cy_i (fraction of current stage height)
        desc.overlap_ratios = []
        for i, ovlp in enumerate(overlaps):
            cy_i = _p_size(desc.units[i])
            desc.overlap_ratios.append(ovlp / cy_i if cy_i > 0 else 0.0)

    # Cap transition ratio: only learn if cross-axis has taper (not pattern)
    if not _is_cross_pattern:
        _learn_cap_transition_ratio(desc, parent_grp)
    else:
        desc.cap_transition_ratio = 1.0

    # ── Compute Canonical Geometry (Phase 5) ──
    desc.canonical_geometry = _compute_canonical_geometry(
        desc, _p_pos, _p_size, _c_pos, _c_size,
        unit_elements=unit_elements_spatial,
    )

    # ── Compute Design Language Model (DLM) ──
    # Adds cross_axis_rule, size_classes, interleave_pattern, scale_contract.
    # Uses structural centers (primary geometry shapes) instead of bbox
    # centers to avoid callout-inflated bounding boxes in opaque groups.
    try:
        from type_geometry import compute_design_language
        dl = compute_design_language(
            desc.units, unit_elements_spatial, desc.axis,
            center=desc.canonical_geometry.get("visual_center"),
        )
        # Remove transient data not suitable for JSON serialization
        dl.pop("_raw_size_classes", None)
        desc.canonical_geometry["design_language"] = dl
    except Exception as e:
        if verbose:
            print(f"  DLM computation skipped: {e}")

    # ── Shape-First Type Detection + Radial Geometry (Phase 10B) ──
    # Runs AFTER canonical_geometry so visual_center is available.
    try:
        from type_geometry import infer_fine_type_early, detect_type_geometry
        type_inf = infer_fine_type_early(desc.units, unit_elements_spatial, parent_grp,
                                            structural_elements=_structural_elements,
                                            slide_w=slide_w, slide_h=slide_h)
        if type_inf and type_inf.confidence >= 0.7:
            desc.fine_type = type_inf.fine_type
            desc.type_confidence = type_inf.confidence
            # Set axis to radial if type inference says so, but validate
            # with circle-fit quality first.  ML classifiers can misidentify
            # 3D perspective funnels/pyramids as radial because the
            # alternating offsets look like circular placement.
            from type_geometry import _TYPE_AXIS_MAP
            mapped_axis = _TYPE_AXIS_MAP.get(type_inf.fine_type)
            if mapped_axis == "radial":
                fitted = _circle_fit_center(desc.units)
                # Validate: compute radius CV (coefficient of variation).
                # True radial layouts have CV < 0.10.  Funnels/pyramids
                # with alternating offsets have CV >> 0.10.
                _accept_radial = False
                if fitted and len(desc.units) >= 3:
                    _cx, _cy, _R = fitted
                    import numpy as _np
                    _radii = [math.hypot(u.x + u.cx // 2 - _cx,
                                         u.y + u.cy // 2 - _cy)
                              for u in desc.units]
                    _r_cv = (_np.std(_radii) / _np.mean(_radii)
                             if _np.mean(_radii) > 0 else 999)
                    if _r_cv < 0.15:
                        _accept_radial = True
                        # Taper check: monotonic size change along one axis
                        # indicates a linear layout with perspective, not radial
                        _by_y2 = sorted(desc.units, key=lambda u: u.y)
                        _by_x2 = sorted(desc.units, key=lambda u: u.x)
                        _cxs2 = [u.cx for u in _by_y2]
                        _cys2 = [u.cy for u in _by_x2]
                        _cx_m2 = _is_monotonic(_cxs2)
                        _cy_m2 = _is_monotonic(_cys2)
                        _cx_v2 = (max(_cxs2) - min(_cxs2)) / max(1, sum(_cxs2) / len(_cxs2))
                        _cy_v2 = (max(_cys2) - min(_cys2)) / max(1, sum(_cys2) / len(_cys2))
                        if (_cx_m2 and _cx_v2 > 0.05) or (_cy_m2 and _cy_v2 > 0.05):
                            _accept_radial = False
                            if verbose:
                                print(f"  Radial override rejected (taper): "
                                      f"cx_mono={_cx_m2} cx_var={_cx_v2:.3f}, "
                                      f"cy_mono={_cy_m2} cy_var={_cy_v2:.3f}")
                    elif verbose:
                        print(f"  Radial override rejected: radius CV={_r_cv:.3f} "
                              f"> 0.15 (ML said {type_inf.fine_type}, "
                              f"keeping axis={desc.axis})")
                elif fitted:
                    # < 3 units: accept if ML confidence is very high
                    _accept_radial = (type_inf.confidence >= 0.95)

                if _accept_radial:
                    desc.axis = "radial"
                    if fitted:
                        desc.canonical_geometry["visual_center"] = {
                            "x": fitted[0], "y": fitted[1]}
                        if verbose:
                            print(f"  Circle-fit center: ({fitted[0]}, {fitted[1]}) "
                                  f"R={fitted[2]:.0f}")
            # Extract type-specific geometry (cycle_*, arc_* fields for radials)
            # For radial: runs AFTER circle-fit so angles/radii use correct center.
            type_data = detect_type_geometry(
                type_inf.fine_type, desc, desc.units,
                unit_elements_spatial, parent_grp)
            if type_data:
                desc.canonical_geometry["type_specific"] = type_data
            if verbose:
                print(f"  Shape-First: axis={desc.axis} from fine_type="
                      f"{type_inf.fine_type} (conf={type_inf.confidence:.2f})")
            # ── Training data auto-collection (always-on) ──
            # Collects feature vectors from both the legacy path (units from
            # find_repeating_structure) and the universal path (all spTree
            # elements via element_classifier).  Appends to
            # data/training/auto_collected.json for continuous ML improvement.
            try:
                _collect_training_sample(
                    sp_tree=sp_tree if sp_tree is not None else parent_grp,
                    slide_w=slide_w, slide_h=slide_h,
                    label=type_inf.fine_type,
                    source=desc.source_template,
                    slide_index=desc.source_slide,
                    confidence=type_inf.confidence,
                )
            except Exception:
                pass
    except ImportError:
        pass

    if verbose:
        print(f"LayoutDescriptor learned:")
        print(f"  Units: {desc.source_unit_count} ({desc.unit_tag})")
        print(f"  Axis: {desc.axis}")
        print(f"  Has lid: {desc.has_lid} (ratio={desc.lid_ratio:.2f})")
        print(f"  Width fn: {desc.width_fn.kind} {desc.width_fn.params}")
        print(f"  Height fn: {desc.height_fn.kind} {desc.height_fn.params}")
        print(f"  Overlap ratio: {desc.overlap_ratio:.3f}")
        if desc.cap_transition_ratio and desc.cap_transition_ratio != 1.0:
            print(f"  Cap transition ratio: {desc.cap_transition_ratio:.4f}")
        print(f"  Region: {desc.region_top} -> {desc.region_bottom}")
        if desc.envelope_bottom_width:
            print(f"  Envelope bottom: {desc.envelope_bottom_width:,}")
        if desc.cross_axis_positions:
            print(f"  Cross-axis pattern: {desc.cross_axis_positions}")
        if desc.canonical_geometry:
            cg = desc.canonical_geometry
            print(f"  Canonical geometry:")
            print(f"    width_ratios: {cg.get('width_ratios')}")
            print(f"    height_ratios: {cg.get('height_ratios')}")
            print(f"    taper_type: {cg.get('taper_type')}")
            print(f"    centering_rule: {cg.get('centering_rule')}")
            print(f"    spacing_mode: {cg.get('spacing_mode')}")

    return desc


def _learn_cap_transition_ratio(desc: LayoutDescriptor, parent_grp):
    """Learn the cross-group transition ratio: cap_cx / next_group_cx.

    This ratio defines how cap widths in one stage relate to the next stage's
    group width. It's a stable cross-group invariant (~1.005 for typical funnels)
    that replaces the shell-bottom-derived cap width approach.

    By learning this as a direct ratio rather than an overshoot percentage,
    cap widths are computed simply as: next_stage_cx * transition_ratio.
    This generalizes to any template where one group's children visually
    connect to the next group.
    """
    if desc.unit_tag != "grpSp" or len(desc.units) < 2:
        return

    unit_elements = parent_grp.findall('{%s}grpSp' % NS['p'])
    if len(unit_elements) < 2:
        return

    ratios = []
    cap_thresholds = []

    for idx in range(len(unit_elements) - 1):
        grp = unit_elements[idx]
        unit = desc.units[idx]
        next_unit = desc.units[idx + 1]

        if unit.role == "lid":
            continue

        ch_cx = unit.ch_cx
        if ch_cx <= 0 or next_unit.cx <= 0:
            continue

        for child in grp.findall('{%s}sp' % NS['p']):
            sp_pr = child.find('{%s}spPr' % NS['p'])
            if sp_pr is None:
                continue
            child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
            if child_xfrm is None:
                continue
            child_ext = child_xfrm.find('{%s}ext' % NS['a'])
            if child_ext is None:
                continue

            c_cx = int(child_ext.get('cx', 0))
            width_ratio = c_cx / ch_cx if ch_cx > 0 else 1.0

            if width_ratio < 0.95:
                cap_thresholds.append(width_ratio)
                # cap_cx / next_group_cx
                ratios.append(c_cx / next_unit.cx)

    if ratios:
        desc.cap_transition_ratio = sum(ratios) / len(ratios)

    if cap_thresholds:
        # Set threshold just above the max cap ratio observed
        max_cap_ratio = max(cap_thresholds)
        desc.cap_width_threshold = min(0.95, max_cap_ratio + 0.03)


def _fit_width_with_envelope(widths: List[int], envelope_bottom: int) -> ProgressionFunction:
    """Fit width progression using envelope's true bottom width as the taper target."""
    # Count leading full-width
    full_count = 1
    for i in range(1, len(widths)):
        if abs(widths[i] - widths[0]) < widths[0] * 0.02:
            full_count += 1
        else:
            break

    return ProgressionFunction("geometric", {
        "start": widths[0],
        "last_value": envelope_bottom,
        "ratio": (envelope_bottom / widths[0]) ** (1 / max(1, len(widths) - full_count)),
        "full_width_count": full_count,
        "source_N": len(widths),
    })


# ---------------------------------------------------------------------------
# Generation: LayoutDescriptor + target_count -> scaled XML
# ---------------------------------------------------------------------------

def _envelope_width_at_y(curve: List[Tuple[float, float]], y_frac: float, top_w: int) -> int:
    """Interpolate the envelope curve to get width at a given y_fraction.

    Args:
        curve: List of (y_fraction, width_fraction) control points, sorted by y.
        y_frac: The normalized y position [0.0 = top, 1.0 = bottom].
        top_w: The top width in EMU (used to denormalize width_fraction).

    Returns:
        Width in EMU at the given y position.
    """
    if not curve:
        return top_w

    # Clamp
    y_frac = max(0.0, min(1.0, y_frac))

    # Find bracketing points
    for j in range(len(curve) - 1):
        y0, w0 = curve[j]
        y1, w1 = curve[j + 1]
        if y0 <= y_frac <= y1:
            if y1 == y0:
                return round(w0 * top_w)
            t = (y_frac - y0) / (y1 - y0)
            return round((w0 + (w1 - w0) * t) * top_w)

    # Beyond range: use nearest endpoint
    if y_frac <= curve[0][0]:
        return round(curve[0][1] * top_w)
    return round(curve[-1][1] * top_w)


def _compute_canonical_geometry(desc, _p_pos, _p_size, _c_pos, _c_size,
                                unit_elements=None):
    """Compute canonical (normalized) geometry from observed source units.

    Extracts intent-level ratios from the raw EMU coordinates so that
    generation can work with normalized values instead of raw interpolation.

    Returns a dict with:
        width_ratios:   Per-stage cross-axis size as ratio of max (0.0-1.0)
        height_ratios:  Per-stage progress-axis size as ratio of max (0.0-1.0)
        taper_type:     none / linear / custom
        taper_direction: ascending / descending / none
        centering_rule: center_x / center_y / center_both / none
        visual_center:  {x, y} in EMU
        spacing_mode:   uniform / proportional / overlap
        spacing_ratios: Gap between stages as ratio of total span
        overlap_ratio:  Same as desc.overlap_ratio (duplicated for self-containment)
        envelope:       {x, y, cx, cy} bounding box in EMU
        z_order_rule:   back_to_front / front_to_back / xml_order
        raw_positions:  Original [{x, y, cx, cy}] per stage (preserved)
    """
    units = desc.units
    if not units:
        return {}

    N = len(units)

    # ── Cross-axis sizes (widths for vertical, heights for horizontal) ──
    cross_sizes = [_c_size(u) for u in units]
    max_cross = max(cross_sizes) if cross_sizes else 1
    width_ratios = [round(s / max_cross, 6) if max_cross > 0 else 1.0 for s in cross_sizes]

    # ── Progress-axis sizes (heights for vertical, widths for horizontal) ──
    progress_sizes = [_p_size(u) for u in units]
    max_progress = max(progress_sizes) if progress_sizes else 1
    height_ratios = [round(s / max_progress, 6) if max_progress > 0 else 1.0 for s in progress_sizes]

    # ── Taper detection ──
    if N >= 2 and max_cross > 0:
        monotonic_inc = all(cross_sizes[i] <= cross_sizes[i + 1] for i in range(N - 1))
        monotonic_dec = all(cross_sizes[i] >= cross_sizes[i + 1] for i in range(N - 1))
        all_equal = all(abs(s - cross_sizes[0]) / max_cross < 0.02 for s in cross_sizes)

        if all_equal:
            taper_type = "none"
            taper_direction = "none"
        elif monotonic_inc or monotonic_dec:
            # Check if linear: compare to ideal linear progression
            ideal = [cross_sizes[0] + (cross_sizes[-1] - cross_sizes[0]) * i / (N - 1) for i in range(N)]
            max_dev = max(abs(cross_sizes[i] - ideal[i]) / max_cross for i in range(N))
            taper_type = "linear" if max_dev < 0.05 else "custom"
            taper_direction = "ascending" if monotonic_inc else "descending"
        else:
            taper_type = "custom"
            taper_direction = "none"
    else:
        taper_type = "none"
        taper_direction = "none"

    # ── Visual center ──
    # Cross-axis center: median of bounding-box centers
    cross_centers = [_c_pos(u) + _c_size(u) // 2 for u in units]
    median_cross_center = sorted(cross_centers)[N // 2]

    # Progress-axis center: midpoint of envelope
    p_min = _p_pos(units[0])
    p_max = _p_pos(units[-1]) + _p_size(units[-1])
    progress_center = (p_min + p_max) // 2

    if desc.axis == "vertical":
        visual_center = {"x": median_cross_center, "y": progress_center}
        centering_rule = "center_x"
    else:
        visual_center = {"x": progress_center, "y": median_cross_center}
        centering_rule = "center_y"

    # Check if actually centered: are all cross-axis centers within 5% of median?
    cross_range = max(cross_centers) - min(cross_centers) if cross_centers else 0
    if max_cross > 0 and cross_range / max_cross > 0.05:
        # Stages are NOT centered on a single axis.  Use mean center as
        # the visual center (spine), but set centering_rule = "none" so
        # enforce_constraints does NOT re-center them.  The DLM's
        # cross_axis_rule (learned later) captures the actual positioning
        # pattern (alternating_offset, monotonic, etc.) and drives generation.
        mean_center = sum(cross_centers) // len(cross_centers)
        if desc.axis == "vertical":
            visual_center["x"] = mean_center
        else:
            visual_center["y"] = mean_center
        centering_rule = "none"

    # ── Envelope ──
    all_x = [u.x for u in units]
    all_y = [u.y for u in units]
    all_x2 = [u.x + u.cx for u in units]
    all_y2 = [u.y + u.cy for u in units]
    envelope = {
        "x": min(all_x), "y": min(all_y),
        "cx": max(all_x2) - min(all_x), "cy": max(all_y2) - min(all_y),
    }

    # ── Spacing ──
    spacing_ratios = []
    total_span = p_max - p_min
    if N >= 2 and total_span > 0:
        for i in range(N - 1):
            gap = _p_pos(units[i + 1]) - (_p_pos(units[i]) + _p_size(units[i]))
            spacing_ratios.append(round(gap / total_span, 6))

    # Classify spacing mode
    if desc.overlap_ratio > 0.01:
        spacing_mode = "overlap"
    elif spacing_ratios:
        avg_sp = sum(spacing_ratios) / len(spacing_ratios)
        max_dev = max(abs(s - avg_sp) for s in spacing_ratios) if spacing_ratios else 0
        spacing_mode = "uniform" if max_dev < 0.02 else "proportional"
    else:
        spacing_mode = "uniform"

    # ── Z-order rule ──
    if desc.unit_xml_order == list(range(N)):
        z_order_rule = "xml_order"
    elif desc.unit_xml_order == list(range(N - 1, -1, -1)):
        z_order_rule = "front_to_back"
    else:
        z_order_rule = "back_to_front"

    # ── Raw positions (preserved for fallback) ──
    raw_positions = [{"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy} for u in units]

    # ── Opaque transform metadata (Phase 9B) ──
    opaque_transforms = None
    if desc.is_opaque:
        transform_scales = []
        cross_center_offsets = []
        is_vertical = (desc.axis == "vertical")
        vc_cross = visual_center["x"] if is_vertical else visual_center["y"]

        for u in units:
            sx = u.ch_cx / u.cx if u.cx > 0 else 1.0
            sy = u.ch_cy / u.cy if u.cy > 0 else 1.0
            transform_scales.append({"scale_x": round(sx, 6), "scale_y": round(sy, 6)})

            # Cross-axis center offset from visual center
            if is_vertical:
                center = u.x + u.cx // 2
            else:
                center = u.y + u.cy // 2
            cross_center_offsets.append(center - vc_cross)

        # Detect structural core within each opaque stage group (Phase 9E).
        # The structural core is the child whose slide-space center is most
        # consistent (closest to visual_center). Its position ratio within the
        # child space is used for centering instead of the bbox center.
        structural_core_ratios = None
        if unit_elements is not None:
            structural_core_ratios = _detect_structural_core_ratios(
                unit_elements, units, desc.axis,
                visual_center=visual_center,
            )

        opaque_transforms = {
            "transform_scales": transform_scales,
            "mean_scale_x": round(sum(s["scale_x"] for s in transform_scales) / N, 6),
            "mean_scale_y": round(sum(s["scale_y"] for s in transform_scales) / N, 6),
            "cross_center_offsets": cross_center_offsets,
        }
        if structural_core_ratios:
            opaque_transforms["structural_core_ratios"] = structural_core_ratios

    result = {
        "width_ratios": width_ratios,
        "height_ratios": height_ratios,
        "taper_type": taper_type,
        "taper_direction": taper_direction,
        "centering_rule": centering_rule,
        "visual_center": visual_center,
        "spacing_mode": spacing_mode,
        "spacing_ratios": spacing_ratios,
        "overlap_ratio": desc.overlap_ratio,
        "overlap_ratios": desc.overlap_ratios,
        "envelope": envelope,
        "z_order_rule": z_order_rule,
        "raw_positions": raw_positions,
    }
    if opaque_transforms:
        result["opaque_transforms"] = opaque_transforms
    return result


def _detect_pattern_period(values: List[float]) -> int:
    """Detect the repeating period in a list of values.

    Returns 2 if values alternate (e.g., [0.3, 0.7, 0.3, 0.7]).
    Returns 0 if no clear period is detected.

    Uses a tolerance-based check: values at positions i and i+period must
    be closer to each other than to their immediate neighbors.
    """
    N = len(values)
    if N < 2:
        return 0

    # Check period 2: values[0]≈values[2]≈values[4]... and values[1]≈values[3]...
    if N >= 3:
        even_vals = [values[i] for i in range(0, N, 2)]
        odd_vals = [values[i] for i in range(1, N, 2)]

        # Check that within-group variance is much smaller than between-group difference
        even_spread = max(even_vals) - min(even_vals) if len(even_vals) > 1 else 0
        odd_spread = max(odd_vals) - min(odd_vals) if len(odd_vals) > 1 else 0
        between_diff = abs(sum(even_vals) / len(even_vals) - sum(odd_vals) / len(odd_vals))

        # Period-2 if groups are internally tight and differ from each other
        if between_diff > 0.05 and even_spread < between_diff * 0.5 and odd_spread < between_diff * 0.5:
            return 2

    # Check period 2 for length-2 (simple alternation of two distinct values)
    if N == 2 and abs(values[0] - values[1]) > 0.05:
        return 2

    return 0


# Backward-compat re-export: generation functions moved to geometry_engine.py
def compute_target_geometry(desc, target_count):
    from geometry_engine import compute_target_geometry as _ctg
    return _ctg(desc, target_count)


def _scan_child_bounds(grp_el):
    """Scan all direct children of a group and return child-space bounding box.

    Returns (min_x, min_y, width, height) in child-space coordinates,
    or None if no children with transforms are found.
    """
    A = NS['a']
    P = NS['p']

    min_x = float('inf')
    min_y = float('inf')
    max_x = float('-inf')
    max_y = float('-inf')

    for child in grp_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag not in ('sp', 'grpSp', 'pic', 'cxnSp'):
            continue
        for xfrm_path in ('{%s}spPr/{%s}xfrm' % (P, A),
                          '{%s}grpSpPr/{%s}xfrm' % (P, A)):
            xfrm = child.find(xfrm_path)
            if xfrm is not None:
                break
        else:
            continue
        off = xfrm.find('{%s}off' % A)
        ext = xfrm.find('{%s}ext' % A)
        if off is None or ext is None:
            continue
        cx = int(off.get('x'))
        cy = int(off.get('y'))
        ccx = int(ext.get('cx'))
        ccy = int(ext.get('cy'))
        min_x = min(min_x, cx)
        min_y = min(min_y, cy)
        max_x = max(max_x, cx + ccx)
        max_y = max(max_y, cy + ccy)

    if min_x == float('inf'):
        return None

    return (min_x, min_y, max(1, max_x - min_x), max(1, max_y - min_y))


def _update_group_bounds(grp_el, *, child_bounds=None, mode="keep_origin",
                         axis=None, expand_only=False):
    """Update a group's off/ext/chOff/chExt while preserving the ext:chExt ratio.

    This is the single correct way to update group bounds. It respects the
    coordinate-space hierarchy: child positions are in child-space, and the
    ext:chExt ratio maps child-space to slide-space. Destroying that ratio
    (e.g. setting chExt = ext) destroys visual scaling like 3D perspective.

    Parameters:
        grp_el: The grpSp XML element.
        child_bounds: (min_x, min_y, width, height) in child-space.
                      If None, scans children via _scan_child_bounds().
        mode: "keep_origin" (linear — anchor at current off position) or
              "keep_center" (radial — keep slide-space center stable).
        axis: "x", "y", or None (both). Restricts update to one axis only.
        expand_only: If True, only grow extent, never shrink.
    """
    A = NS['a']
    P = NS['p']

    xfrm = grp_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        return

    off_el = xfrm.find('{%s}off' % A)
    ext_el = xfrm.find('{%s}ext' % A)
    chOff_el = xfrm.find('{%s}chOff' % A)
    chExt_el = xfrm.find('{%s}chExt' % A)

    if not all(e is not None for e in [off_el, ext_el, chOff_el, chExt_el]):
        return

    # Read old values
    old_off_x = int(off_el.get('x'))
    old_off_y = int(off_el.get('y'))
    old_ext_cx = int(ext_el.get('cx')) or 1
    old_ext_cy = int(ext_el.get('cy')) or 1
    old_chOff_x = int(chOff_el.get('x'))
    old_chOff_y = int(chOff_el.get('y'))
    old_chExt_cx = int(chExt_el.get('cx')) or 1
    old_chExt_cy = int(chExt_el.get('cy')) or 1

    # Compute scale ratios (the visual scale factor to preserve)
    sx = old_ext_cx / old_chExt_cx
    sy = old_ext_cy / old_chExt_cy

    # Get child-space bounds
    if child_bounds is None:
        child_bounds = _scan_child_bounds(grp_el)
    if child_bounds is None:
        return

    cb_x, cb_y, cb_cx, cb_cy = child_bounds

    # Compute new values per axis
    new_chOff_x = cb_x
    new_chOff_y = cb_y
    new_chExt_cx = max(1, cb_cx)
    new_chExt_cy = max(1, cb_cy)
    new_ext_cx = max(1, round(new_chExt_cx * sx))
    new_ext_cy = max(1, round(new_chExt_cy * sy))

    if expand_only:
        # Only grow, never shrink
        if new_ext_cx < old_ext_cx:
            new_ext_cx = old_ext_cx
            new_chExt_cx = max(1, round(new_ext_cx / sx)) if sx else old_chExt_cx
        if new_ext_cy < old_ext_cy:
            new_ext_cy = old_ext_cy
            new_chExt_cy = max(1, round(new_ext_cy / sy)) if sy else old_chExt_cy

    # Compute new off based on mode
    if mode == "keep_center":
        old_center_x = old_off_x + old_ext_cx // 2
        old_center_y = old_off_y + old_ext_cy // 2
        new_off_x = old_center_x - new_ext_cx // 2
        new_off_y = old_center_y - new_ext_cy // 2
    else:
        # keep_origin: anchor at the position corresponding to chOff
        # off maps to chOff, so: new_off = old_off + (new_chOff - old_chOff) * sx
        new_off_x = round(old_off_x + (new_chOff_x - old_chOff_x) * sx)
        new_off_y = round(old_off_y + (new_chOff_y - old_chOff_y) * sy)

    # Write values (respecting axis restriction)
    if axis != "y":
        off_el.set('x', str(new_off_x))
        ext_el.set('cx', str(new_ext_cx))
        chOff_el.set('x', str(new_chOff_x))
        chExt_el.set('cx', str(new_chExt_cx))
    if axis != "x":
        off_el.set('y', str(new_off_y))
        ext_el.set('cy', str(new_ext_cy))
        chOff_el.set('y', str(new_chOff_y))
        chExt_el.set('cy', str(new_chExt_cy))


def _recompute_group_bounds(grp_el):
    """Recompute a grpSp's xfrm from its children, preserving ext:chExt ratio."""
    _update_group_bounds(grp_el, mode="keep_center")



# _apply_polar_vertex_transform and generate() moved to geometry_engine.py
