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
            "canonical_geometry": self.canonical_geometry,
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
            canonical_geometry=d.get("canonical_geometry", {}),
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

    # Check linear
    deltas = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    delta_avg = sum(deltas) / len(deltas)
    return ProgressionFunction("linear", {
        "start": values[0],
        "step": int(delta_avg),
    })


# ---------------------------------------------------------------------------
# Learning: extract LayoutDescriptor from PPTX XML
# ---------------------------------------------------------------------------

def _read_xfrm(el, tag_prefix: str) -> Optional[Dict]:
    """Read xfrm transform from a grpSpPr or spPr element."""
    if tag_prefix == "grpSp":
        xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a'])
    else:
        xfrm_path = '{%s}spPr/{%s}xfrm' % (NS['p'], NS['a'])

    xfrm = el.find(xfrm_path)
    if xfrm is None:
        return None

    off = xfrm.find('{%s}off' % NS['a'])
    ext = xfrm.find('{%s}ext' % NS['a'])
    if off is None or ext is None:
        return None

    result = {
        'x': int(off.get('x', 0)), 'y': int(off.get('y', 0)),
        'cx': int(ext.get('cx', 0)), 'cy': int(ext.get('cy', 0)),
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
                n_custom = sum(1 for sp in direct_sps
                               if sp.find('.//{%s}custGeom' % A) is not None)
                # Skip purely decorative freeform groups (no preset shapes at all)
                # BUT allow groups where custGeom shapes are stage shapes
                # (annotated with "Stage" or "Shape" in name, or named "Infographic")
                if n_custom > len(direct_sps) * 0.5:
                    # Check if this is an annotated infographic container
                    grp_name = _grp_name(grp_el).lower()
                    if 'infographic' not in grp_name:
                        # Check if children have stage-like names
                        stage_names = sum(1 for sp in direct_sps
                                          if 'stage' in _grp_name(sp).lower()
                                          or 'shape' in _grp_name(sp).lower())
                        if stage_names < 2:
                            continue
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
        xf = _read_xfrm(g, "grpSp")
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


def find_repeating_structure(sp_tree):
    """Find repeating units in the slide tree.

    Tries strategies in order:
    1. Real wrapper group (existing find_parent_group logic)
    2. Virtual wrapper for top-level sibling groups

    Strategy 1 is preferred because if a template has an explicit wrapper
    group (e.g., "Full Infographic"), that's the correct parent. Strategy 2
    only fires when no real wrapper exists (stages are direct sp_tree children).

    Returns:
        (parent_grp, is_virtual, original_elements)
        - parent_grp: Group containing repeating units (real or virtual wrapper)
        - is_virtual: True if parent_grp is a synthetic wrapper over top-level siblings
        - original_elements: List of original sp_tree children that were wrapped (empty if not virtual)
    """
    # Collect all top-level grpSp elements and their structural signatures
    top_groups = []
    sig_map = {}
    for el in sp_tree:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag == 'grpSp':
            top_groups.append(el)
            n_grp = len(el.findall('{%s}grpSp' % NS['p']))
            n_sp = len(el.findall('{%s}sp' % NS['p']))
            sig = (n_grp, n_sp)
            if sig not in sig_map:
                sig_map[sig] = []
            sig_map[sig].append(el)

    # Strategy 1 & 2: try existing logic first (real wrapper groups)
    parent = find_parent_group(sp_tree)

    if parent is not None:
        # Check: is this "parent" actually one of several similar top-level
        # siblings? If so, it's a STAGE not a container. The virtual wrapper
        # with all similar siblings is the correct grouping.
        is_top_level = any(parent is g for g in top_groups)
        if is_top_level and sig_map:
            parent_n_grp = len(parent.findall('{%s}grpSp' % NS['p']))
            parent_n_sp = len(parent.findall('{%s}sp' % NS['p']))
            parent_sig = (parent_n_grp, parent_n_sp)
            similar_siblings = sig_map.get(parent_sig, [])
            # If there are more similar siblings than sub-groups inside
            # the parent, the siblings ARE the stages, not the parent's children
            if len(similar_siblings) > parent_n_grp and len(similar_siblings) >= 2:
                wrapper = _make_virtual_wrapper(similar_siblings)
                return wrapper, True, similar_siblings

        return parent, False, []

    # Strategy 3: Virtual wrapper for top-level sibling groups.
    # Only fires when no real wrapper group exists.
    if sig_map:
        # Among clusters with ≥2 members, prefer the one whose groups are
        # LARGEST by area. Card groups (stages) are typically much bigger
        # than icon groups or decorative sub-elements.
        candidate_clusters = [c for c in sig_map.values() if len(c) >= 2]
        if candidate_clusters:
            def _cluster_avg_area(cluster):
                areas = []
                for g in cluster:
                    gxf = _read_xfrm(g, "grpSp")
                    if gxf:
                        areas.append(gxf['cx'] * gxf['cy'])
                return sum(areas) / len(areas) if areas else 0

            best_cluster = max(candidate_clusters, key=_cluster_avg_area)

            # Expand cluster: include any other top-level elements with matching
            # SIZE even if their internal structure or tag differs.
            # Card groups in the same infographic typically share the same
            # bounding box size even when internal layout varies. Some cards
            # are standalone sp (roundRect backgrounds) rather than grpSp.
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
                # Some templates have card backgrounds as standalone sp (roundRect)
                # alongside grouped cards. Wrap them in synthetic grpSp so the
                # virtual wrapper has uniform children.
                # Track the original sp elements so auto_scaler can skip them
                # in the output loop (the synthetic grpSp won't match via `is`).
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
                        # Wrap sp in a synthetic grpSp with matching transform
                        synth = _wrap_sp_as_group(el, sxf)
                        best_cluster.append(synth)
                        cluster_set.add(id(synth))
                        wrapped_sp_originals.append(el)

            # original_elements must contain elements from the actual sp_tree
            # so auto_scaler's `is` identity check works. This includes:
            # - Real grpSp elements (from sig_map and grpSp expansion)
            # - Original sp elements that were wrapped in synthetic grpSp
            # Exclude synthetic grpSp (not in sp_tree).
            sp_tree_originals = [g for g in best_cluster
                                 if any(g is tg for tg in top_groups)]
            sp_tree_originals.extend(wrapped_sp_originals)
            wrapper = _make_virtual_wrapper(best_cluster)
            return wrapper, True, sp_tree_originals

    return None, False, []


def find_all_repeating_structures(sp_tree):
    """Find ALL repeating families on a slide (Phase 4A: multi-family support).

    Returns a list of (parent_grp, is_virtual, original_elements, family_index)
    tuples. The first entry (family_index=0) is the primary family (largest by area).
    Additional entries are secondary families that can be independently scaled.

    Currently returns a single family (delegates to find_repeating_structure).
    Future: detect multiple independent repeating structures on the same slide.
    """
    primary = find_repeating_structure(sp_tree)
    if primary[0] is None:
        return []
    return [(primary[0], primary[1], primary[2], 0)]


def detect_unit_tag(parent_grp) -> str:
    """Detect whether repeating units are grpSp (sub-groups) or sp (direct shapes)."""
    sub_groups = parent_grp.findall('{%s}grpSp' % NS['p'])
    if sub_groups and len(sub_groups) >= 2:
        return "grpSp"
    return "sp"


def _detect_repeating_pattern(values: List[int], tolerance: float = 0.03) -> bool:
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


def _detect_grid(units: List[UnitInfo], tolerance_emu: int = 300000) -> Tuple[bool, int, int, List[int], List[int]]:
    """Detect if units form a 2D grid layout.

    Buckets X and Y positions with tolerance, then checks if
    n_cols × n_rows == n_units (or close to it, for partially-filled grids).

    Args:
        units: List of UnitInfo
        tolerance_emu: Max EMU difference to consider two positions the same column/row
                       (~0.33 inches, handles slight misalignment)

    Returns:
        (is_grid, n_cols, n_rows, col_positions, row_positions)
        col_positions and row_positions are sorted representative X/Y values.
    """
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
          envelope_bottom_width: int = 0, verbose: bool = False) -> LayoutDescriptor:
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

    # Detect non-identity transforms (chExt != ext).
    # When present, generate() uses the opaque path: only change off/ext,
    # never touch children. PowerPoint handles scaling via ext:chExt ratio.
    desc.is_opaque = any(
        u.ch_cx != u.cx or u.ch_cy != u.cy
        for u in desc.units
    )

    # ── Early radial check (before grid detection) ──
    # Radial layouts can appear grid-like (e.g., 4 cards in 2×2).
    # Check radial signal first to prevent false grid detection.
    _early_radial = False
    try:
        from type_geometry import infer_fine_type_early, _TYPE_AXIS_MAP
        _early_type = infer_fine_type_early(desc.units, unit_elements, parent_grp)
        if _early_type and _early_type.confidence >= 0.7:
            _mapped = _TYPE_AXIS_MAP.get(_early_type.fine_type)
            if _mapped == "radial":
                _early_radial = True
                if verbose:
                    print(f"  Early radial detected: {_early_type.fine_type} "
                          f"(conf={_early_type.confidence:.2f}), skipping grid check")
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
        grid_detected, g_cols, g_rows, col_pos, row_pos = _detect_grid(desc.units)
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

            # Grid path: store XML order and return early.
            # Grid layouts don't use progression functions/overlap/regions.
            desc.unit_xml_order = list(range(len(desc.units)))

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

    # ── Shape-First Type Detection + Radial Geometry (Phase 10B) ──
    # Runs AFTER canonical_geometry so visual_center is available.
    try:
        from type_geometry import infer_fine_type_early, detect_type_geometry
        type_inf = infer_fine_type_early(desc.units, unit_elements_spatial, parent_grp)
        if type_inf and type_inf.confidence >= 0.7:
            desc.fine_type = type_inf.fine_type
            desc.type_confidence = type_inf.confidence
            # Set axis to radial if type inference says so
            from type_geometry import _TYPE_AXIS_MAP
            mapped_axis = _TYPE_AXIS_MAP.get(type_inf.fine_type)
            if mapped_axis == "radial":
                desc.axis = "radial"
                # Fix 1: Circle-fit center for radial templates.
                # The linear median formula is wrong for radial — use
                # least-squares circle fit through stage bbox centers.
                fitted = _circle_fit_center(desc.units)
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
        if desc.is_opaque:
            # For opaque templates (3D perspective), alternating X positions are
            # a transform artifact, not real L/R layout. The visual intent is
            # always centered. Use mean center as the visual center.
            mean_center = sum(cross_centers) // len(cross_centers)
            if desc.axis == "vertical":
                visual_center["x"] = mean_center
            else:
                visual_center["y"] = mean_center
            # Keep centering_rule — opaque alternating is NOT real de-centering
        else:
            centering_rule = "none"  # Not centered (e.g., alternating L/R)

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


def _interpolate_ratios(ratios: List[float], target_count: int) -> List[float]:
    """Interpolate a list of ratios from source count to target count.

    Uses piecewise linear interpolation to produce smooth progression
    at any target count.
    """
    N = len(ratios)
    if N == 0:
        return [1.0] * target_count
    if target_count == 1:
        return [ratios[N // 2]]  # Middle value for single stage
    if N == 1:
        return [ratios[0]] * target_count

    result = []
    for i in range(target_count):
        t = i / (target_count - 1)  # 0.0 to 1.0
        src_t = t * (N - 1)         # 0.0 to N-1
        lo = min(int(src_t), N - 2)
        hi = lo + 1
        frac = src_t - lo
        result.append(ratios[lo] + (ratios[hi] - ratios[lo]) * frac)
    return result


def _interpolate_values_raw(values: List, target_count: int) -> List:
    """Interpolate arbitrary numeric values (not just 0-1 ratios) to target count.

    Same piecewise linear interpolation as _interpolate_ratios but works
    with any range (e.g., cross-center offsets that can be negative).
    """
    N = len(values)
    if N == 0:
        return [0] * target_count
    if target_count == 1:
        return [values[N // 2]]
    if N == 1:
        return [values[0]] * target_count

    result = []
    for i in range(target_count):
        t = i / (target_count - 1)
        src_t = t * (N - 1)
        lo = min(int(src_t), N - 2)
        hi = lo + 1
        frac = src_t - lo
        result.append(values[lo] + (values[hi] - values[lo]) * frac)
    return result


def _compute_canonical_targets(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Compute target geometry from canonical normalized ratios.

    This replaces raw coordinate interpolation with simple arithmetic
    on normalized values. Works correctly for ALL template types including
    non-identity transforms (3D perspective funnels).

    Algorithm:
        1. Interpolate width_ratios and height_ratios to target_count
        2. Compute absolute sizes from ratios * max observed sizes
        3. Position along progression axis using spacing_mode
        4. Center on cross axis using centering_rule + visual_center
    """
    cg = desc.canonical_geometry
    if not cg:
        return None

    raw = cg.get("raw_positions", [])
    if not raw:
        return None

    is_vertical = (desc.axis == "vertical")

    # ── Reference dimensions from source ──
    if is_vertical:
        max_cross = max(r["cx"] for r in raw)       # max width
        max_progress = max(r["cy"] for r in raw)     # max height
    else:
        max_cross = max(r["cy"] for r in raw)        # max height (cross for horizontal)
        max_progress = max(r["cx"] for r in raw)     # max width (progress for horizontal)

    # ── Interpolate ratios to target count ──
    target_w_ratios = _interpolate_ratios(cg["width_ratios"], target_count)
    target_h_ratios = _interpolate_ratios(cg["height_ratios"], target_count)

    # ── Compute absolute sizes ──
    cross_sizes = [max(1, round(r * max_cross)) for r in target_w_ratios]
    progress_sizes = [max(1, round(r * max_progress)) for r in target_h_ratios]

    # ── Progression-axis positioning ──
    envelope = cg["envelope"]
    overlap_ratio = cg.get("overlap_ratio", 0.0)

    if is_vertical:
        region_start = envelope["y"]
        region_span = envelope["cy"]
    else:
        region_start = envelope["x"]
        region_span = envelope["cx"]

    # Compute body size for overlap
    body_progress = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
    body_avg = sum(body_progress) / len(body_progress) if body_progress else progress_sizes[0]
    overlap = round(body_avg * overlap_ratio)

    # Lay out stages along progression axis
    progress_positions = []
    for i in range(target_count):
        if i == 0:
            progress_positions.append(region_start)
        else:
            progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # ── Region stretch: fill the learned region ──
    if target_count >= 2:
        last_end = progress_positions[-1] + progress_sizes[-1]
        actual_span = last_end - region_start
        if region_span > 0 and actual_span > 0 and abs(actual_span - region_span) / region_span > 0.02:
            stretch = region_span / actual_span
            progress_sizes = [max(1, round(s * stretch)) for s in progress_sizes]
            # Recompute overlap and positions with stretched sizes
            body_progress = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
            body_avg = sum(body_progress) / len(body_progress) if body_progress else progress_sizes[0]
            overlap = round(body_avg * overlap_ratio)
            progress_positions = []
            for i in range(target_count):
                if i == 0:
                    progress_positions.append(region_start)
                else:
                    progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # ── Clone source selection for opaque templates ──
    # (Computed early because structural core centering needs clone indices)
    clone_indices = None
    if desc.is_opaque:
        source_w_ratios = cg["width_ratios"]
        source_count = len(source_w_ratios)

        # Clone selection by positional proximity.  Each target maps to the
        # nearest source by fractional position.  Clone indices MUST be
        # monotonically non-decreasing: opaque children (rings, 3D shapes)
        # occupy different fractions of each source's child space, so going
        # back to a wider source after a narrower one creates visual scale
        # inversions even when ext.cx is perfectly monotonic.
        clone_indices = []
        for i in range(target_count):
            src_t = i * (source_count - 1) / max(target_count - 1, 1)
            best = min(max(round(src_t), 0), source_count - 1)
            # Enforce monotonically non-decreasing
            if clone_indices and best < clone_indices[-1]:
                best = clone_indices[-1]
            clone_indices.append(best)

    # ── Cross-axis positioning ──
    vc = cg.get("visual_center", {})
    centering = cg.get("centering_rule", "none")

    if is_vertical:
        center_cross = vc.get("x", envelope["x"] + envelope["cx"] // 2)
    else:
        center_cross = vc.get("y", envelope["y"] + envelope["cy"] // 2)

    cross_positions = []
    opaque_xf = cg.get("opaque_transforms")

    if centering in ("center_x", "center_y", "center_both"):
        # Fix 2: Unified centering — always use simple geometric centering.
        # For opaque 3D perspective templates (funnel1), structural_core_ratios
        # alternate L/R due to perspective transforms. Using them for GROUP
        # positioning causes zigzag. The groups should be geometrically centered;
        # the perspective is a visual illusion handled by PowerPoint's ext:chExt.
        # Formula: off = center_cross - size / 2
        for cs in cross_sizes:
            cross_positions.append(center_cross - cs // 2)
    else:
        # Not centered: use x_fn from descriptor (preserves original behavior)
        for i, cs in enumerate(cross_sizes):
            pos = desc.x_fn.evaluate(i, target_count, context={"width_at_i": cs})
            cross_positions.append(pos)

    # ── Assemble targets ──
    targets = []
    for i in range(target_count):
        if is_vertical:
            targets.append({
                "x": cross_positions[i], "y": progress_positions[i],
                "cx": cross_sizes[i], "cy": progress_sizes[i],
            })
        else:
            targets.append({
                "x": progress_positions[i], "y": cross_positions[i],
                "cx": progress_sizes[i], "cy": cross_sizes[i],
            })

    # ── Attach clone source indices to targets ──
    if clone_indices:
        for i, t in enumerate(targets):
            t["clone_source"] = clone_indices[i]

    return targets


def _compute_grid_geometry(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Compute target geometry for a grid layout.

    Distributes target_count items into a grid, filling positions in
    column-major order (top-left → bottom-left → top-right → bottom-right).

    Scaling strategy:
    - Keep source grid dimensions (col/row positions, cell size)
    - For subtractive (fewer items): fill existing positions, skip extras
    - For additive (more items): add columns if needed, interpolating X positions

    The grid is balanced: tries to maintain the source aspect ratio (cols:rows).
    """
    src_cols = desc.grid_cols
    src_rows = desc.grid_rows
    col_pos = list(desc.grid_col_positions)
    row_pos = list(desc.grid_row_positions)
    cx = desc.grid_cell_cx
    cy = desc.grid_cell_cy

    # Determine target grid dimensions
    if target_count <= src_cols * src_rows:
        # Subtractive or exact: fit into existing grid, filling column-by-column
        t_cols = src_cols
        t_rows = src_rows
    else:
        # Additive: expand grid to accommodate more items.
        # Try to maintain the source aspect ratio.
        import math
        ratio = src_cols / src_rows if src_rows > 0 else 1.0
        t_rows = max(src_rows, math.ceil(math.sqrt(target_count / ratio)))
        t_cols = math.ceil(target_count / t_rows)

    # Generate column positions for any new columns
    while len(col_pos) < t_cols:
        if len(col_pos) >= 2:
            step = col_pos[-1] - col_pos[-2]
        else:
            step = cx + 100000  # default gap
        col_pos.append(col_pos[-1] + step)

    # Generate row positions for any new rows
    while len(row_pos) < t_rows:
        if len(row_pos) >= 2:
            step = row_pos[-1] - row_pos[-2]
        else:
            step = cy + 100000
        row_pos.append(row_pos[-1] + step)

    # Fill grid positions: column-major order
    # (fills left column top-to-bottom, then right column, etc.)
    targets = []
    filled = 0
    for col_idx in range(t_cols):
        for row_idx in range(t_rows):
            if filled >= target_count:
                break
            targets.append({
                "x": col_pos[col_idx],
                "y": row_pos[row_idx],
                "cx": cx,
                "cy": cy,
            })
            filled += 1
        if filled >= target_count:
            break

    return targets


def _compute_radial_targets(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Compute target geometry for radial layout using polar parametric model.

    Core radial system (universal for ALL radial subtypes):
      θᵢ = θ₀ + i · 360°/N          (equal angular distribution)
      x = Cx + R·cos(θᵢ) - w/2      (center-aligned placement)
      y = Cy + R·sin(θᵢ) - h/2

    The placement radius R, center (Cx, Cy), start angle θ₀, gap angle,
    and flow direction all come from genome type_specific fields.

    Returns targets with 'angle_deg' and 'clone_source' for downstream
    polar vertex transform.
    """
    cg = desc.canonical_geometry
    ts = cg.get("type_specific", {})
    if not ts:
        return None

    # ── Core parameters from genome ──
    vc = cg.get("visual_center", {})
    center_x = vc.get("x", 0)
    center_y = vc.get("y", 0)
    # Fix 5: If visual_center missing, compute from unit bboxes
    if center_x == 0 and center_y == 0 and desc.units:
        fitted = _circle_fit_center(desc.units)
        if fitted:
            center_x, center_y = fitted[0], fitted[1]
        else:
            return None

    outer_r = ts.get("cycle_outer_radius", 0)
    inner_r = ts.get("cycle_inner_radius", 0)
    gap_angle = ts.get("cycle_gap_angle", 0)
    flow_dir = ts.get("cycle_flow_direction", "clockwise")
    source_angles = ts.get("cycle_stage_angles", [])

    # Placement radius: use arc_mid_radius if available (arc ring templates),
    # otherwise midpoint of outer/inner, or outer alone
    arc_mid = ts.get("arc_mid_radius", 0)
    if arc_mid > 0:
        avg_radius = arc_mid
    elif inner_r > 0:
        avg_radius = (outer_r + inner_r) / 2
    else:
        avg_radius = outer_r

    if avg_radius <= 0:
        return None

    N = target_count

    # ── θᵢ = θ₀ + i · (360/N) — equal angular distribution ──
    total_gap = gap_angle * N
    if total_gap >= 360:
        total_gap = 0
        gap_angle = 0
    sweep = (360.0 - total_gap) / N if N > 0 else 360.0

    # Start angle θ₀
    start_angle = ts.get("arc_start_angle",
                         source_angles[0] if source_angles else 0.0)

    # Fallback dimensions
    raw = cg.get("raw_positions", [])
    bboxes = cg.get("object_bbox", raw)
    if bboxes:
        fallback_cx = round(sum(b["cx"] for b in bboxes) / len(bboxes))
        fallback_cy = round(sum(b["cy"] for b in bboxes) / len(bboxes))
    else:
        fallback_cx = fallback_cy = round(avg_radius / 2)

    # Circular distance helper
    def _circ_dist(a, b):
        d = abs(a - b) % 360
        return min(d, 360 - d)

    source_count = len(source_angles) if source_angles else len(desc.units)

    targets = []
    for i in range(N):
        if flow_dir == "counterclockwise":
            angle_deg = start_angle - i * (sweep + gap_angle)
        else:
            angle_deg = start_angle + i * (sweep + gap_angle)
        angle_rad = math.radians(angle_deg)

        # Clone source: closest source stage by angular distance
        if source_angles:
            clone_idx = min(range(len(source_angles)),
                            key=lambda j: _circ_dist(angle_deg, source_angles[j]))
        else:
            clone_idx = i % source_count

        # Dimensions from clone source
        if bboxes and clone_idx < len(bboxes):
            s_cx = bboxes[clone_idx]["cx"]
            s_cy = bboxes[clone_idx]["cy"]
        else:
            s_cx, s_cy = fallback_cx, fallback_cy

        # x = Cx + R·cos(θ) - w/2,  y = Cy + R·sin(θ) - h/2
        cx_pos = round(center_x + avg_radius * math.cos(angle_rad) - s_cx / 2)
        cy_pos = round(center_y + avg_radius * math.sin(angle_rad) - s_cy / 2)

        targets.append({
            "x": cx_pos, "y": cy_pos, "cx": s_cx, "cy": s_cy,
            "rot": 0.0,
            "clone_source": clone_idx,
            "angle_deg": angle_deg,
        })

    return targets


def compute_target_geometry(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Evaluate the descriptor's progression functions to get target slot geometry."""

    # === EXACT ROUNDTRIP: when target == source count, use exact source values ===
    if target_count == desc.source_unit_count and desc.units:
        targets = []
        for u in desc.units:
            targets.append({"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy})
        return targets

    # Grid layout: distribute into rows × columns
    if desc.axis == "grid":
        return _compute_grid_geometry(desc, target_count)

    # Radial layout: distribute around a center point
    if desc.axis == "radial" and desc.canonical_geometry:
        radial_targets = _compute_radial_targets(desc, target_count)
        if radial_targets is not None:
            return radial_targets

    # === CANONICAL PATH (Phase 9): genome is authoritative for ALL templates ===
    # The canonical path handles both opaque and non-opaque templates uniformly.
    # For opaque templates, it includes perspective offsets and clone source indices.
    if desc.canonical_geometry:
        canonical_targets = _compute_canonical_targets(desc, target_count)
        if canonical_targets is not None:
            return canonical_targets

    return _compute_geometry_unified(desc, target_count)


def _compute_geometry_unified(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Axis-neutral geometry computation. Works for any orientation.

    Uses two dimensions:
    - progress_dim: the dimension along which units are laid out (Y for vertical, X for horizontal)
    - cross_dim: the perpendicular dimension (X for vertical, Y for horizontal)

    Detects from data whether cross-axis values should be interpolated (taper)
    or cycled (repeating pattern). No axis-specific branching.
    """
    is_vertical = (desc.axis == "vertical")

    # --- PROGRESSION AXIS (the axis units are laid out along) ---
    # height_fn = progression-axis size, region_top/bottom = progression-axis bounds

    progress_context = {
        "region_top": desc.region_top,
        "region_bottom": desc.region_bottom,
        "overlap_ratio": desc.overlap_ratio,
    }

    # Compute progression-axis sizes
    progress_sizes = []
    for i in range(target_count):
        s = desc.height_fn.evaluate(i, target_count, context=progress_context)
        progress_sizes.append(s)

    # Overlap (along progression axis)
    body_sizes = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
    body_s = body_sizes[0] if body_sizes else progress_sizes[0]
    overlap = round(body_s * desc.overlap_ratio)

    # Progression-axis positions
    progress_positions = []
    for i in range(target_count):
        if i == 0:
            progress_positions.append(desc.region_top)
        elif desc.has_lid and i == 1:
            progress_positions.append(progress_positions[0] + progress_sizes[0] - overlap)
        else:
            progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # --- CROSS AXIS (the perpendicular dimension) ---
    # Detect behavior: pattern (cycle) vs taper (interpolate from envelope or progression)

    cross_pattern = desc.cross_axis_heights  # stored cross-axis sizes from source
    cross_pos_pattern = desc.cross_axis_positions  # stored cross-axis positions

    has_cross_pattern = bool(cross_pattern) and _detect_repeating_pattern(cross_pattern)
    has_cross_pos_pattern = bool(cross_pos_pattern) and _detect_repeating_pattern(cross_pos_pattern)

    # Cross-axis sizes
    if has_cross_pattern:
        cross_sizes = [cross_pattern[i % len(cross_pattern)] for i in range(target_count)]
    else:
        # Use envelope interpolation if available, otherwise width_fn progression
        total_span = desc.region_bottom - desc.region_top
        first_cross = cross_pattern[0] if cross_pattern else (
            desc.units[0].cx if is_vertical else desc.units[0].cy) if desc.units else 0
        use_envelope = bool(desc.envelope_curve) and total_span > 0 and first_cross > 0

        cross_sizes = []
        for i in range(target_count):
            if use_envelope:
                frac = (progress_positions[i] - desc.region_top) / total_span
                cross_sizes.append(_envelope_width_at_y(desc.envelope_curve, frac, first_cross))
            else:
                cross_sizes.append(desc.width_fn.evaluate(i, target_count))

    # Cross-axis positions
    if has_cross_pos_pattern:
        cross_positions = [cross_pos_pattern[i % len(cross_pos_pattern)] for i in range(target_count)]
    else:
        # Center each unit on the cross axis
        cross_positions = []
        for i in range(target_count):
            pos = desc.x_fn.evaluate(i, target_count, context={"width_at_i": cross_sizes[i]})
            cross_positions.append(pos)

    # --- REGION STRETCH ---
    # If the computed units don't fill the learned region, scale progression-axis
    # sizes uniformly so they do.  This handles e.g. 8→5 chevrons where constant-
    # size units would leave half the slide empty.
    if target_count >= 1:
        region_span = desc.region_bottom - desc.region_top
        last_end = progress_positions[-1] + progress_sizes[-1]
        actual_span = last_end - desc.region_top
        if region_span > 0 and actual_span > 0 and abs(actual_span - region_span) / region_span > 0.02:
            stretch = region_span / actual_span
            # Scale each progression size
            progress_sizes = [round(s * stretch) for s in progress_sizes]
            # Recompute overlap with new body size (using adaptive ratio)
            body_sizes = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
            body_s = body_sizes[0] if body_sizes else progress_sizes[0]
            overlap = round(body_s * desc.overlap_ratio)
            # Recompute positions
            progress_positions = []
            for i in range(target_count):
                if i == 0:
                    progress_positions.append(desc.region_top)
                elif desc.has_lid and i == 1:
                    progress_positions.append(progress_positions[0] + progress_sizes[0] - overlap)
                else:
                    progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # --- ASSEMBLE OUTPUT ---
    targets = []
    for i in range(target_count):
        if is_vertical:
            targets.append({
                "x": cross_positions[i], "y": progress_positions[i],
                "cx": cross_sizes[i], "cy": progress_sizes[i],
            })
        else:
            targets.append({
                "x": progress_positions[i], "y": cross_positions[i],
                "cx": progress_sizes[i], "cy": cross_sizes[i],
            })

    return targets


def _rescale_children(group_el, old_ch_x, old_ch_y, old_ch_cx, old_ch_cy,
                      new_ch_x, new_ch_y, new_ch_cx, new_ch_cy):
    """Rescale all child shape positions/sizes when changing the group's child coordinate space.

    Maps each child from (old_ch_x, old_ch_y, old_ch_cx, old_ch_cy) to
    (new_ch_x, new_ch_y, new_ch_cx, new_ch_cy) proportionally.
    Handles sp, cxnSp, pic, and grpSp children recursively.
    Uses round() for sub-EMU precision (max 1 EMU error per value).
    """
    if old_ch_cx == 0 or old_ch_cy == 0:
        return

    sx = new_ch_cx / old_ch_cx
    sy = new_ch_cy / old_ch_cy

    def _remap(old_x, old_y):
        return (round(new_ch_x + (old_x - old_ch_x) * sx),
                round(new_ch_y + (old_y - old_ch_y) * sy))

    def _rescale_sp(child):
        """Rescale a shape (sp, cxnSp, pic) child."""
        for pr_tag in ['spPr', 'cxnSpPr', 'picPr']:
            sp_pr = child.find('{%s}%s' % (NS['p'], pr_tag))
            if sp_pr is not None:
                break
        else:
            return
        child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if child_xfrm is None:
            return
        child_off = child_xfrm.find('{%s}off' % NS['a'])
        child_ext = child_xfrm.find('{%s}ext' % NS['a'])
        if child_off is not None:
            nx, ny = _remap(int(child_off.get('x', 0)), int(child_off.get('y', 0)))
            child_off.set('x', str(nx))
            child_off.set('y', str(ny))
        if child_ext is not None:
            old_cx = int(child_ext.get('cx', 0))
            old_cy = int(child_ext.get('cy', 0))
            new_cx = round(old_cx * sx)
            new_cy = round(old_cy * sy)
            child_ext.set('cx', str(new_cx))
            child_ext.set('cy', str(new_cy))

            # Strategy C: Scale adj guides for preset geometry shapes.
            # When a chevron/arrow gets wider, the notch point depth should
            # increase proportionally to maintain visual balance.
            if old_cx > 0 and new_cx != old_cx:
                prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
                if prst_geom is not None:
                    av_lst = prst_geom.find('{%s}avLst' % NS['a'])
                    if av_lst is not None:
                        for gd in av_lst.findall('{%s}gd' % NS['a']):
                            adj_name = gd.get('name', '')
                            fmla = gd.get('fmla', '')
                            # adj values use "val N" format where N is in
                            # 1/50000th units relative to shape width
                            if fmla.startswith('val '):
                                try:
                                    old_val = int(fmla.split()[1])
                                    # Scale by width ratio to maintain
                                    # proportional notch depth
                                    new_val = round(old_val * (old_cx / new_cx))
                                    gd.set('fmla', f'val {new_val}')
                                except (ValueError, IndexError):
                                    pass

    def _rescale_grp(child):
        """Rescale a sub-group (grpSp) child adaptively.

        Uses SIZE RATIO to decide strategy:
        - Large sub-groups (>40% of parent in either axis): structural,
          scale fully with (sx, sy) and recurse into children.
        - Small sub-groups (<=40%): decorative accents, reposition only
          and preserve original dimensions to avoid distortion.
        """
        grp_xfrm = child.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        if grp_xfrm is None:
            return
        g_off = grp_xfrm.find('{%s}off' % NS['a'])
        g_ext = grp_xfrm.find('{%s}ext' % NS['a'])
        g_ch_off = grp_xfrm.find('{%s}chOff' % NS['a'])
        g_ch_ext = grp_xfrm.find('{%s}chExt' % NS['a'])

        if g_off is None or g_ext is None:
            return

        old_gx = int(g_off.get('x', 0))
        old_gy = int(g_off.get('y', 0))
        old_gcx = int(g_ext.get('cx', 0))
        old_gcy = int(g_ext.get('cy', 0))

        # Compute size ratio relative to parent child-space
        ratio_x = old_gcx / old_ch_cx if old_ch_cx > 0 else 0
        ratio_y = old_gcy / old_ch_cy if old_ch_cy > 0 else 0
        is_structural = (ratio_x > 0.4 or ratio_y > 0.4)

        if is_structural:
            # Full scale: remap position AND size, recurse into children
            new_gx, new_gy = _remap(old_gx, old_gy)
            new_gcx = round(old_gcx * sx)
            new_gcy = round(old_gcy * sy)

            g_off.set('x', str(new_gx))
            g_off.set('y', str(new_gy))
            g_ext.set('cx', str(new_gcx))
            g_ext.set('cy', str(new_gcy))

            if g_ch_off is not None and g_ch_ext is not None:
                old_sub_ch_x = int(g_ch_off.get('x', 0))
                old_sub_ch_y = int(g_ch_off.get('y', 0))
                old_sub_ch_cx = int(g_ch_ext.get('cx', 0))
                old_sub_ch_cy = int(g_ch_ext.get('cy', 0))

                new_sub_ch_x = new_gx
                new_sub_ch_y = new_gy
                new_sub_ch_cx = new_gcx
                new_sub_ch_cy = new_gcy
                g_ch_off.set('x', str(new_sub_ch_x))
                g_ch_off.set('y', str(new_sub_ch_y))
                g_ch_ext.set('cx', str(new_sub_ch_cx))
                g_ch_ext.set('cy', str(new_sub_ch_cy))

                _rescale_children(child,
                                  old_sub_ch_x, old_sub_ch_y, old_sub_ch_cx, old_sub_ch_cy,
                                  new_sub_ch_x, new_sub_ch_y, new_sub_ch_cx, new_sub_ch_cy)
        else:
            # Decorative: reposition only, preserve original dimensions
            new_gx, new_gy = _remap(old_gx, old_gy)
            g_off.set('x', str(new_gx))
            g_off.set('y', str(new_gy))

    # Process all direct children
    for child in list(group_el):
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'sp' or tag == 'cxnSp' or tag == 'pic':
            _rescale_sp(child)
        elif tag == 'grpSp':
            _rescale_grp(child)




def _adjust_caps_to_next_stage(unit_el, next_group_cx, center_x,
                               cap_transition_ratio):
    """Adjust cap children within a stage to match the next stage's width.

    Uses the learned cross-group transition ratio to compute cap width
    directly from the next stage's group width:
        cap_cx = next_group_cx * cap_transition_ratio

    This replaces the shell-bottom-vertex-derived approach with a simple
    ratio that generalizes across stage counts and template types.

    Caps are identified as non-widest shapes within the group.
    """
    cap_cx = round(next_group_cx * cap_transition_ratio)
    cap_x = round(center_x - cap_cx / 2.0)

    # Identify caps: collect all shape widths, widest is the shell, rest are caps
    shapes_with_cx = []
    for child in unit_el.findall('{%s}sp' % NS['p']):
        sp_pr = child.find('{%s}spPr' % NS['p'])
        if sp_pr is None:
            continue
        child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if child_xfrm is None:
            continue
        child_off = child_xfrm.find('{%s}off' % NS['a'])
        child_ext = child_xfrm.find('{%s}ext' % NS['a'])
        if child_off is None or child_ext is None:
            continue
        c_cx = int(child_ext.get('cx', 0))
        shapes_with_cx.append((c_cx, child_off, child_ext))

    if not shapes_with_cx:
        return

    max_shape_cx = max(s[0] for s in shapes_with_cx)
    for c_cx, child_off, child_ext in shapes_with_cx:
        if c_cx < max_shape_cx:
            child_off.set('x', str(cap_x))
            child_ext.set('cx', str(cap_cx))


def _adjust_shell_taper(unit_el, ext_cx, desired_bottom_cx, cap_width_threshold):
    """Adjust freeform path vertices in shell shapes so the bottom width matches
    the next stage's width.

    The freeform path inside a shell shape has a baked-in taper ratio from the
    source template. When we change the stage width, that ratio becomes wrong.
    This function progressively scales path x-coordinates by y-position to
    achieve the correct bottom width.

    With identity transforms (ext == chExt), children are directly in group
    coordinate space. Shell shapes have cx close to ext_cx.

    Args:
        unit_el: The group element containing child shapes
        ext_cx: The group's width (ext.cx == chExt.cx with identity)
        desired_bottom_cx: The desired bottom width
        cap_width_threshold: Ratio to distinguish shell from cap shapes
    """
    if ext_cx <= 0:
        return

    for child in unit_el.findall('{%s}sp' % NS['p']):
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
        # Shell shapes are full-width (>= threshold * group width)
        if c_cx < ext_cx * cap_width_threshold:
            continue

        cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
        if cust_geom is None:
            continue

        for path_el in cust_geom.findall('.//{%s}path' % NS['a']):
            pw = int(path_el.get('w', 0))
            ph = int(path_el.get('h', 0))
            if pw == 0 or ph == 0:
                continue

            # Current baked-in bottom width ratio
            all_pts = []
            for cmd in path_el:
                for pt in cmd.findall('{%s}pt' % NS['a']):
                    all_pts.append((int(pt.get('x', 0)), int(pt.get('y', 0)), pt))

            if not all_pts:
                continue

            # Find baked-in bottom width from path
            bottom_pts = [(px, py) for px, py, _ in all_pts if py > ph * 0.85]
            top_pts = [(px, py) for px, py, _ in all_pts if py < ph * 0.15]

            if not bottom_pts or not top_pts:
                continue

            top_width = max(p[0] for p in top_pts) - min(p[0] for p in top_pts)
            bottom_min_x = min(p[0] for p in bottom_pts)
            bottom_max_x = max(p[0] for p in bottom_pts)
            baked_bottom_width = bottom_max_x - bottom_min_x

            if top_width == 0 or baked_bottom_width == 0:
                continue

            # Desired bottom width in path coordinates.
            # Path coords map to child ext via (path_x / pw) * c_cx.
            # Child ext maps to slide via (c_cx / ch_ext_cx) * ext_cx... but
            # since c_cx == ch_ext_cx for full-width shells, slide_width of
            # the path = (path_w_range / pw) * ext_cx.
            # So: desired_path_bottom = pw * desired_bottom_cx / ext_cx
            desired_bottom_path_width = round(pw * desired_bottom_cx / ext_cx)

            if desired_bottom_path_width == baked_bottom_width:
                continue  # No adjustment needed

            # Apply progressive x-scaling: vertices at y=0 stay, y=ph get full adjustment
            path_center_x = pw / 2.0

            for px, py, pt_el in all_pts:
                y_frac = py / ph  # 0 at top, 1 at bottom

                # At this y level, what's the current width and desired width?
                current_half_w = path_center_x * (1 - y_frac) + (baked_bottom_width / 2.0) * y_frac
                desired_half_w = path_center_x * (1 - y_frac) + (desired_bottom_path_width / 2.0) * y_frac

                if current_half_w == 0:
                    continue

                # Scale the x offset from center
                dx = px - path_center_x
                new_dx = dx * (desired_half_w / current_half_w)
                new_px = round(path_center_x + new_dx)

                # Clamp to valid range
                new_px = max(0, min(pw, new_px))
                pt_el.set('x', str(new_px))


def _recompute_group_bounds(grp_el):
    """Recompute a grpSp's xfrm off/ext/chOff/chExt from its children."""
    A = NS['a']
    P = NS['p']

    min_x = float('inf')
    min_y = float('inf')
    max_x = float('-inf')
    max_y = float('-inf')

    for child in grp_el:
        if child.tag not in ('{%s}sp' % P, '{%s}grpSp' % P, '{%s}pic' % P):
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
        return

    new_x = min_x
    new_y = min_y
    new_cx = max(1, max_x - min_x)
    new_cy = max(1, max_y - min_y)

    xfrm = grp_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    chOff = xfrm.find('{%s}chOff' % A)
    chExt = xfrm.find('{%s}chExt' % A)

    if off is not None:
        off.set('x', str(new_x))
        off.set('y', str(new_y))
    if ext is not None:
        ext.set('cx', str(new_cx))
        ext.set('cy', str(new_cy))
    if chOff is not None:
        chOff.set('x', str(new_x))
        chOff.set('y', str(new_y))
    if chExt is not None:
        chExt.set('cx', str(new_cx))
        chExt.set('cy', str(new_cy))


def _apply_polar_vertex_transform(built_units, targets, desc, verbose=False):
    """Transform custGeom vertices using polar coordinate remapping.

    Shape-agnostic: works for ANY custGeom (arrows, blunt, rounded, petals,
    donuts) by remapping source vertices from source angle/sweep to target
    angle/sweep.  Radii are preserved exactly — only angles change.

    The universal polar parametric model:
      x(θ) = Cx + r(θ)·cos(θ)
      y(θ) = Cy + r(θ)·sin(θ)
    where r(θ) is implicitly defined by the source template's vertices.

    For each target stage:
    1. Deep-copy source → flatten group to slide-space (identity transform)
    2. For custGeom children: polar vertex transform via _transform_path_radial
    3. For non-custGeom children: rotate position around visual center
    4. Recompute group bounds
    """
    from radial_engine import _transform_path_radial

    A = NS['a']
    P = NS['p']

    cg = desc.canonical_geometry
    ts_fields = cg.get("type_specific", {})
    vc = cg.get("visual_center", {})
    center_x = vc.get("x", 0)
    center_y = vc.get("y", 0)

    source_angles = ts_fields.get("cycle_stage_angles", [])
    source_count = len(source_angles) if source_angles else len(desc.units)
    target_count = len(targets)
    gap_angle = ts_fields.get("cycle_gap_angle", 0)

    # Source sweep per stage
    total_gap_src = gap_angle * source_count
    if total_gap_src >= 360:
        total_gap_src = 0
    source_sweep = (360.0 - total_gap_src) / source_count if source_count > 0 else 90.0

    # Target sweep per stage
    total_gap_tgt = gap_angle * target_count
    if total_gap_tgt >= 360:
        total_gap_tgt = 0
    target_sweep = (360.0 - total_gap_tgt) / target_count if target_count > 0 else 90.0

    angular_scale = target_sweep / source_sweep if abs(source_sweep) > 1e-10 else 1.0

    if verbose:
        print(f"\n  POLAR VERTEX TRANSFORM: {target_count} stages, "
              f"source_sweep={source_sweep:.1f} deg, target_sweep={target_sweep:.1f} deg, "
              f"angular_scale={angular_scale:.3f}, center=({center_x}, {center_y})")

    new_built = []
    for i, unit_el in enumerate(built_units):
        t = targets[i]
        target_angle_deg = t.get('angle_deg', 0)
        clone_idx = t.get('clone_source', i % source_count)

        # Source center angle
        if source_angles and clone_idx < len(source_angles):
            source_angle_deg = source_angles[clone_idx]
        else:
            source_angle_deg = target_angle_deg

        source_angle_rad = math.radians(source_angle_deg)
        target_angle_rad = math.radians(target_angle_deg)
        rotation_rad = target_angle_rad - source_angle_rad

        # ── Flatten group to source slide-space ──
        # The unit was cloned from source. Its group xfrm maps child-space
        # to source slide-space.  Flatten children to slide-space, then
        # set group to identity so _transform_path_radial works correctly.
        grp_xfrm = unit_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
        if grp_xfrm is None:
            new_built.append(unit_el)
            continue

        grp_off = grp_xfrm.find('{%s}off' % A)
        grp_ext = grp_xfrm.find('{%s}ext' % A)
        grp_chOff = grp_xfrm.find('{%s}chOff' % A)
        grp_chExt = grp_xfrm.find('{%s}chExt' % A)
        if grp_off is None or grp_ext is None:
            new_built.append(unit_el)
            continue

        # Source slide position from the ORIGINAL source unit (not the opaque-modified one)
        if clone_idx < len(desc.units):
            src = desc.units[clone_idx]
            src_off_x, src_off_y = src.x, src.y
            src_ext_cx, src_ext_cy = src.cx, src.cy
        else:
            src_off_x = int(grp_off.get('x', 0))
            src_off_y = int(grp_off.get('y', 0))
            src_ext_cx = int(grp_ext.get('cx', 1))
            src_ext_cy = int(grp_ext.get('cy', 1))

        # Child-space origin and extent (unchanged by opaque assembly)
        cox = int(grp_chOff.get('x', 0)) if grp_chOff is not None else src_off_x
        coy = int(grp_chOff.get('y', 0)) if grp_chOff is not None else src_off_y
        ccx = int(grp_chExt.get('cx', 1)) if grp_chExt is not None else src_ext_cx
        ccy = int(grp_chExt.get('cy', 1)) if grp_chExt is not None else src_ext_cy

        # Scale: child-space → source slide-space
        scale_x = src_ext_cx / ccx if ccx else 1.0
        scale_y = src_ext_cy / ccy if ccy else 1.0

        # ── Two-pass child processing ──
        # Pass 1: Transform custGeom shapes (the structural anchors)
        # Pass 2: Reposition non-custGeom children (text, icons) relative to
        #         the anchor's new position. This preserves their spatial
        #         relationship to the arc/shape they belong to.

        # Collect children info
        child_infos = []  # (child_el, ch_xfrm, ch_off, ch_ext, slide_x, slide_y, slide_cx, slide_cy, has_cust)
        for child in list(unit_el):
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag not in ('sp', 'grpSp', 'pic', 'cxnSp'):
                continue

            ch_xfrm = None
            for xp in ('{%s}spPr/{%s}xfrm' % (P, A),
                       '{%s}grpSpPr/{%s}xfrm' % (P, A)):
                ch_xfrm = child.find(xp)
                if ch_xfrm is not None:
                    break
            if ch_xfrm is None:
                continue

            ch_off = ch_xfrm.find('{%s}off' % A)
            ch_ext = ch_xfrm.find('{%s}ext' % A)
            if ch_off is None or ch_ext is None:
                continue

            child_x = int(ch_off.get('x'))
            child_y = int(ch_off.get('y'))
            child_cx = int(ch_ext.get('cx'))
            child_cy = int(ch_ext.get('cy'))

            # Convert to SOURCE slide-space
            slide_x = round(src_off_x + (child_x - cox) * scale_x)
            slide_y = round(src_off_y + (child_y - coy) * scale_y)
            slide_cx = max(1, round(child_cx * scale_x))
            slide_cy = max(1, round(child_cy * scale_y))

            has_cust = child.find('.//{%s}custGeom' % A) is not None
            child_infos.append((child, ch_xfrm, ch_off, ch_ext,
                                slide_x, slide_y, slide_cx, slide_cy, has_cust))

        # Pass 1: Transform custGeom (anchor) shapes, record their movement
        anchor_old_center = None  # (cx, cy) before transform
        anchor_new_center = None  # (cx, cy) after transform
        for (child, ch_xfrm, ch_off, ch_ext,
             slide_x, slide_y, slide_cx, slide_cy, has_cust) in child_infos:
            if not has_cust:
                continue

            # Record anchor center before transform
            anchor_old_center = (slide_x + slide_cx / 2.0,
                                 slide_y + slide_cy / 2.0)

            # Set xfrm to source slide-space for _transform_path_radial
            ch_off.set('x', str(slide_x))
            ch_off.set('y', str(slide_y))
            ch_ext.set('cx', str(slide_cx))
            ch_ext.set('cy', str(slide_cy))

            # Polar vertex transform
            result = _transform_path_radial(
                child, center_x, center_y,
                source_angle_rad, angular_scale, rotation_rad)

            # Record anchor center after transform
            if result:
                new_x, new_y, new_cx, new_cy = result
                anchor_new_center = (new_x + new_cx / 2.0,
                                     new_y + new_cy / 2.0)
            else:
                # _transform_path_radial returns None if no custGeom found
                anchor_new_center = anchor_old_center

        # Pass 2: Reposition non-custGeom children relative to anchor
        for (child, ch_xfrm, ch_off, ch_ext,
             slide_x, slide_y, slide_cx, slide_cy, has_cust) in child_infos:
            if has_cust:
                continue

            if anchor_old_center and anchor_new_center:
                # Preserve offset from anchor center
                dx = slide_x + slide_cx / 2.0 - anchor_old_center[0]
                dy = slide_y + slide_cy / 2.0 - anchor_old_center[1]

                # Rotate the offset by the same rotation_rad
                cos_r = math.cos(rotation_rad)
                sin_r = math.sin(rotation_rad)
                new_dx = dx * cos_r - dy * sin_r
                new_dy = dx * sin_r + dy * cos_r

                new_cx_center = anchor_new_center[0] + new_dx
                new_cy_center = anchor_new_center[1] + new_dy
            else:
                # No anchor — rotate around visual center (fallback)
                child_cx_center = slide_x + slide_cx / 2.0
                child_cy_center = slide_y + slide_cy / 2.0

                dx = child_cx_center - center_x
                dy = child_cy_center - center_y
                r = math.hypot(dx, dy)
                theta = math.atan2(dy, dx)
                theta_new = theta + rotation_rad

                new_cx_center = center_x + r * math.cos(theta_new)
                new_cy_center = center_y + r * math.sin(theta_new)

            ch_off.set('x', str(round(new_cx_center - slide_cx / 2)))
            ch_off.set('y', str(round(new_cy_center - slide_cy / 2)))
            ch_ext.set('cx', str(slide_cx))
            ch_ext.set('cy', str(slide_cy))

            # Update chOff/chExt if group child
            ch_chOff = ch_xfrm.find('{%s}chOff' % A)
            if ch_chOff is not None:
                ch_chOff.set('x', ch_off.get('x'))
                ch_chOff.set('y', ch_off.get('y'))
            ch_chExt = ch_xfrm.find('{%s}chExt' % A)
            if ch_chExt is not None:
                ch_chExt.set('cx', str(slide_cx))
                ch_chExt.set('cy', str(slide_cy))

        # Recompute group bounds from transformed children
        _recompute_group_bounds(unit_el)
        new_built.append(unit_el)

    if verbose:
        print(f"  Transformed {len(new_built)} stages via polar vertex remapping")

    return new_built


def generate(desc: LayoutDescriptor, target_count: int,
             source_units: List, parent_grp,
             verbose: bool = False):
    """
    Generate a scaled parent group from the descriptor.

    Args:
        desc: The LayoutDescriptor
        target_count: Number of units to generate
        source_units: List of source XML elements (the original units)
        parent_grp: The original parent group XML element
        verbose: Print debug info

    Returns:
        New parent group XML element with scaled units
    """
    targets = compute_target_geometry(desc, target_count)
    is_roundtrip = (target_count == desc.source_unit_count)

    # Keep original XML-ordered units for roundtrip z-order preservation
    source_units_xml_order = list(source_units)

    # Reorder source_units to match descriptor's spatial order.
    # For horizontal layouts, XML order may differ from left-to-right order.
    if desc.unit_xml_order and len(desc.unit_xml_order) == len(source_units):
        source_units = [source_units[xml_idx] for xml_idx in desc.unit_xml_order]

    if verbose:
        if is_roundtrip:
            print(f"\n  ROUNDTRIP MODE: target_count == source_count ({target_count}), using exact source geometry")
        body_heights = [t['cy'] for t in targets[1:]] if desc.has_lid else [t['cy'] for t in targets]
        body_h = body_heights[0] if body_heights else targets[0]['cy']
        overlap = round(body_h * desc.overlap_ratio)
        lid_h = targets[0]['cy'] if desc.has_lid else body_h
        print(f"\n  Target stages (overlap={overlap:,}, lid_h={lid_h:,}, body_h={body_h:,}):")
        for i, ts in enumerate(targets):
            print(f"    Stage {i + 1}: pos=({ts['x']:,}, {ts['y']:,}) size=({ts['cx']:,} x {ts['cy']:,})")

    # Clone parent group
    new_parent = deepcopy(parent_grp)

    # Remove all existing units from clone
    if desc.unit_tag == "grpSp":
        old_units = new_parent.findall('{%s}grpSp' % NS['p'])
    else:
        old_units = new_parent.findall('{%s}sp' % NS['p'])
    for old in old_units:
        new_parent.remove(old)

    # If units are grpSp, remove non-stage sp children (icons, labels, decorations)
    # from the clone. These elements are stored in DB and handled by
    # template_generator._reposition_callout_elements() instead.
    if desc.unit_tag == "grpSp":
        old_labels = new_parent.findall('{%s}sp' % NS['p'])
        for old_lbl in old_labels:
            new_parent.remove(old_lbl)

    # Detect if source XML had stages in reverse spatial order (e.g., chevron:
    # XML order 8→1 so that leftmost/first stage is LAST child = front in z-order).
    # When true, we append generated stages in reverse spatial order to preserve
    # the overlap z-ordering (earlier stages render on top at overlap junctions).
    _reverse_z = False
    if desc.unit_xml_order and len(desc.unit_xml_order) >= 2:
        _reverse_z = desc.unit_xml_order[0] > desc.unit_xml_order[-1]

    # === EXACT ROUNDTRIP: clone each source stage 1:1, no rescaling ===
    if is_roundtrip:
        # Use original XML order to preserve exact z-ordering from source
        for unit in source_units_xml_order:
            new_parent.append(deepcopy(unit))

        # Update parent group bounds along progression axis (roundtrip)
        if targets:
            last_target = targets[-1]
            _is_vert = (desc.axis == "vertical")
            _pk = 'y' if _is_vert else 'x'
            _sk = 'cy' if _is_vert else 'cx'
            _origin = desc.parent_y if _is_vert else desc.parent_x
            _new_extent = (last_target[_pk] + last_target[_sk]) - _origin

            np_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
            if np_xfrm is not None:
                np_ext = np_xfrm.find('{%s}ext' % NS['a'])
                np_ch_ext = np_xfrm.find('{%s}chExt' % NS['a'])
                if np_ext is not None:
                    np_ext.set(_sk, str(_new_extent))
                if np_ch_ext is not None:
                    np_ch_ext.set(_sk, str(_new_extent))


        return new_parent

    # === GRID PATH: distribute units into a 2D grid ===
    if desc.axis == "grid":
        source_count = len(source_units)

        for i in range(target_count):
            ts = targets[i]
            # Pick source unit: cycle through available sources
            src_idx = i % source_count
            new_unit = deepcopy(source_units[src_idx])

            # Set position (keep original cell size — grid cells are uniform)
            if desc.unit_tag == "grpSp":
                xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a'])
            else:
                xfrm_path = '{%s}spPr/{%s}xfrm' % (NS['p'], NS['a'])

            unit_xfrm = new_unit.find(xfrm_path)
            if unit_xfrm is not None:
                off = unit_xfrm.find('{%s}off' % NS['a'])
                ext = unit_xfrm.find('{%s}ext' % NS['a'])
                if off is not None:
                    off.set('x', str(ts['x']))
                    off.set('y', str(ts['y']))
                if ext is not None:
                    ext.set('cx', str(ts['cx']))
                    ext.set('cy', str(ts['cy']))
                # For identity transforms, also update chOff/chExt
                ch_off = unit_xfrm.find('{%s}chOff' % NS['a'])
                ch_ext = unit_xfrm.find('{%s}chExt' % NS['a'])
                if ch_off is not None and ch_ext is not None:
                    # Check if this was identity transform
                    orig_off = unit_xfrm.find('{%s}off' % NS['a'])
                    if ch_off.get('x') == orig_off.get('x'):
                        ch_off.set('x', str(ts['x']))
                        ch_off.set('y', str(ts['y']))

            new_parent.append(new_unit)

        # Update parent bounds to span all grid cells
        if targets:
            all_right = max(t['x'] + t['cx'] for t in targets)
            all_bottom = max(t['y'] + t['cy'] for t in targets)
            min_x = min(t['x'] for t in targets)
            min_y = min(t['y'] for t in targets)

            np_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
            if np_xfrm is not None:
                np_off = np_xfrm.find('{%s}off' % NS['a'])
                np_ext = np_xfrm.find('{%s}ext' % NS['a'])
                np_ch_off = np_xfrm.find('{%s}chOff' % NS['a'])
                np_ch_ext = np_xfrm.find('{%s}chExt' % NS['a'])
                if np_off is not None:
                    np_off.set('x', str(min_x))
                    np_off.set('y', str(min_y))
                if np_ext is not None:
                    np_ext.set('cx', str(all_right - min_x))
                    np_ext.set('cy', str(all_bottom - min_y))
                if np_ch_off is not None:
                    np_ch_off.set('x', str(min_x))
                    np_ch_off.set('y', str(min_y))
                if np_ch_ext is not None:
                    np_ch_ext.set('cx', str(all_right - min_x))
                    np_ch_ext.set('cy', str(all_bottom - min_y))

        if verbose:
            print(f"\n  GRID MODE: {desc.grid_cols}×{desc.grid_rows} -> "
                  f"{target_count} items")


        return new_parent

    # === OPAQUE PATH: only change position/display size, never touch internals ===
    if desc.is_opaque:
        source_count = len(source_units)

        # Targets from canonical path are in spatial order (sorted by Y for vertical)
        # (sorted by unit_xml_order before interpolation). Reorder source
        # units to match so that cloning picks the correct visual style.
        if desc.unit_xml_order and len(desc.unit_xml_order) == source_count:
            # source_units is currently in spatial order (reordered at line 1802).
            # Sort to XML order (depth progression) to match target ordering.
            src_xml_ordered = [None] * source_count
            for spatial_idx in range(source_count):
                xml_pos = desc.unit_xml_order[spatial_idx]
                src_xml_ordered[xml_pos] = source_units[spatial_idx]
            clone_sources = src_xml_ordered
        else:
            clone_sources = source_units

        # --- Build units: targets and clone sources are both in depth order ---
        built_units = []  # list of unit XML elements, in depth/XML order

        for i in range(target_count):
            ts = targets[i]

            # Select source unit to clone: prefer genome-driven width-ratio
            # matching (Phase 9C), fall back to linear index mapping.
            if 'clone_source' in ts:
                # clone_source index is in spatial order (from canonical path).
                # source_units is also in spatial order — use it directly.
                best_src = ts['clone_source']
                new_unit = deepcopy(source_units[best_src])
            else:
                if target_count == 1:
                    best_src = 0
                else:
                    src_t = i * (source_count - 1) / (target_count - 1)
                    best_src = min(round(src_t), source_count - 1)
                new_unit = deepcopy(clone_sources[best_src])

            # Only set off (position) and ext (display size).
            # Leave chOff and chExt UNTOUCHED — PowerPoint scales
            # children via the ext:chExt ratio automatically.
            if desc.unit_tag == "grpSp":
                xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a'])
            else:
                xfrm_path = '{%s}spPr/{%s}xfrm' % (NS['p'], NS['a'])

            unit_xfrm = new_unit.find(xfrm_path)
            if unit_xfrm is not None:
                off = unit_xfrm.find('{%s}off' % NS['a'])
                ext = unit_xfrm.find('{%s}ext' % NS['a'])
                if off is not None:
                    off.set('x', str(ts['x']))
                    off.set('y', str(ts['y']))
                if ext is not None:
                    ext.set('cx', str(ts['cx']))
                    ext.set('cy', str(ts['cy']))

            built_units.append(new_unit)

        # ── Radial polar vertex transform (opaque path) ──
        # For radial templates with custGeom: apply polar coordinate
        # remapping to transform source-angle vertices → target-angle.
        # This fires BEFORE appending to parent so bounds are correct.
        _is_radial = (desc.axis == "radial"
                      and any(t.get('angle_deg') is not None for t in targets))
        if _is_radial:
            geom_src = desc.canonical_geometry.get("type_specific", {}).get(
                "geometry_source", desc.canonical_geometry.get("geometry_source", ""))
            has_custom = "custom" in str(geom_src).lower()
            # Even without explicit geometry_source, check for custGeom in source units
            if not has_custom and source_units:
                for su in source_units[:1]:
                    if su.find('.//{%s}custGeom' % NS['a']) is not None:
                        has_custom = True
                        break
            if has_custom:
                built_units = _apply_polar_vertex_transform(
                    built_units, targets, desc, verbose)

        # Append units in correct z-order.  built_units are in spatial
        # order (top→bottom / left→right).  Use the same _reverse_z flag
        # as the identity path: if the source's first spatial stage had a
        # higher XML index than the last, reverse the append order so that
        # earlier spatial stages end up later in XML (= rendered in front).
        if _reverse_z:
            for u in reversed(built_units):
                new_parent.append(u)
        else:
            for u in built_units:
                new_parent.append(u)

        # ── Parent bounds update ──
        if _is_radial:
            # Radial: recompute parent bounds from all children
            _recompute_group_bounds(new_parent)
        elif targets:
            # Linear: preserve parent off/chOff, only expand ext/chExt if needed
            np_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
            if np_xfrm is not None:
                np_off = np_xfrm.find('{%s}off' % NS['a'])
                np_ext = np_xfrm.find('{%s}ext' % NS['a'])
                np_ch_ext = np_xfrm.find('{%s}chExt' % NS['a'])

                if np_off is not None and np_ext is not None:
                    orig_off_x = int(np_off.get('x'))
                    orig_off_y = int(np_off.get('y'))
                    orig_cx = int(np_ext.get('cx'))
                    orig_cy = int(np_ext.get('cy'))

                    max_right = max(t['x'] + t['cx'] for t in targets)
                    max_bottom = max(t['y'] + t['cy'] for t in targets)
                    needed_cx = max_right - orig_off_x
                    needed_cy = max_bottom - orig_off_y

                    if needed_cx > orig_cx:
                        np_ext.set('cx', str(needed_cx))
                        if np_ch_ext is not None:
                            np_ch_ext.set('cx', str(needed_cx))
                    if needed_cy > orig_cy:
                        np_ext.set('cy', str(needed_cy))
                        if np_ch_ext is not None:
                            np_ch_ext.set('cy', str(needed_cy))

        if verbose:
            if _is_radial:
                print(f"\n  OPAQUE+RADIAL MODE: polar vertex transform applied")
            else:
                print(f"\n  OPAQUE MODE: Preserved internal transforms, only changed off/ext")


        return new_parent

    # === IDENTITY PATH: identity transform + explicit child rescaling ===
    # (For templates where chOff=off, chExt=ext)

    # Add target units (non-roundtrip: identity transform + explicit rescaling)
    # Build all units first, then append in correct z-order.
    source_count = len(source_units)
    built_units = []  # (spatial_index, xml_element) pairs
    for i in range(target_count):
        ts = targets[i]

        # Pick clone source
        if 'clone_source' in ts:
            # Radial targets provide explicit clone source from angular proximity
            best_src = ts['clone_source']
        elif i == 0 and desc.has_lid:
            best_src = 0
        else:
            # Body: match from body sources by closest primary-axis size
            body_start = 1 if desc.has_lid else 0
            candidates = range(body_start, source_count)
            if not list(candidates):
                candidates = range(source_count)
            # Match clone source by closest cross-axis size (works for any axis)
            _cross_key = 'cx' if desc.axis == "vertical" else 'cy'
            best_src = min(candidates,
                           key=lambda j: abs(
                               (desc.units[j].cx if desc.axis == "vertical" else desc.units[j].cy)
                               - ts[_cross_key]))

        # Clone
        new_unit = deepcopy(source_units[best_src])
        src_info = desc.units[best_src]

        # IDENTITY TRANSFORM approach:
        # 1. Read source child coordinate space (chOff, chExt)
        # 2. Set off = target position, ext = target size
        # 3. Set chOff = off, chExt = ext (identity: scale = 1.0)
        # 4. Rescale all children from source space to target space
        #
        # This ensures PowerPoint applies NO hidden scaling. All children
        # are positioned explicitly with max 1 EMU rounding error per value.
        if desc.unit_tag == "grpSp":
            xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a'])
        else:
            xfrm_path = '{%s}spPr/{%s}xfrm' % (NS['p'], NS['a'])

        unit_xfrm = new_unit.find(xfrm_path)
        if unit_xfrm is not None:
            # Read source child coordinate space
            old_ch_off = unit_xfrm.find('{%s}chOff' % NS['a'])
            old_ch_ext = unit_xfrm.find('{%s}chExt' % NS['a'])
            old_ch_x = int(old_ch_off.get('x', 0)) if old_ch_off is not None else src_info.x
            old_ch_y = int(old_ch_off.get('y', 0)) if old_ch_off is not None else src_info.y
            old_ch_cx = int(old_ch_ext.get('cx', 0)) if old_ch_ext is not None else src_info.cx
            old_ch_cy = int(old_ch_ext.get('cy', 0)) if old_ch_ext is not None else src_info.cy

            # Set position and size
            off = unit_xfrm.find('{%s}off' % NS['a'])
            ext = unit_xfrm.find('{%s}ext' % NS['a'])
            if off is not None:
                off.set('x', str(ts['x']))
                off.set('y', str(ts['y']))
            if ext is not None:
                ext.set('cx', str(ts['cx']))
                ext.set('cy', str(ts['cy']))

            # For radial templates, skip identity transform and child rescaling.
            # The polar vertex transform handles coordinate mapping directly.
            _skip_rescale = (desc.axis == "radial"
                             and ts.get('angle_deg') is not None)
            if not _skip_rescale:
                # Set identity transform: chOff = off, chExt = ext
                if old_ch_off is not None:
                    old_ch_off.set('x', str(ts['x']))
                    old_ch_off.set('y', str(ts['y']))
                if old_ch_ext is not None:
                    old_ch_ext.set('cx', str(ts['cx']))
                    old_ch_ext.set('cy', str(ts['cy']))

                # Rescale all children from source child space to target child space
                if desc.unit_tag == "grpSp":
                    _rescale_children(
                        new_unit,
                        old_ch_x, old_ch_y, old_ch_cx, old_ch_cy,
                        ts['x'], ts['y'], ts['cx'], ts['cy'],
                    )

        built_units.append(new_unit)

    # ── Radial polar vertex transform (identity path) ──
    _is_radial_id = (desc.axis == "radial"
                     and any(t.get('angle_deg') is not None for t in targets))
    if _is_radial_id:
        has_custom_id = False
        if source_units:
            for su in source_units[:1]:
                if su.find('.//{%s}custGeom' % NS['a']) is not None:
                    has_custom_id = True
                    break
        if not has_custom_id:
            geom_src = desc.canonical_geometry.get("type_specific", {}).get(
                "geometry_source", desc.canonical_geometry.get("geometry_source", ""))
            has_custom_id = "custom" in str(geom_src).lower()
        if has_custom_id:
            built_units = _apply_polar_vertex_transform(
                built_units, targets, desc, verbose)

    # Append units to parent in correct z-order.
    # If source had reverse spatial ordering, append in reverse so that
    # earlier stages (left/top) render on top at overlap junctions.
    if _reverse_z:
        for u in reversed(built_units):
            new_parent.append(u)
    else:
        for u in built_units:
            new_parent.append(u)

    # Post-process: adjust shell taper and cap alignment.
    # Only applies when cross-axis has taper (envelope exists), not for pattern-based layouts.
    has_taper = bool(desc.envelope_curve) and desc.cap_transition_ratio != 1.0
    # Seam alignment is for LINEAR layouts (funnels/pyramids) where stages stack
    # and need caps to match the next stage's width. Skip for radial — stages
    # are arranged in a circle, not stacked.
    if desc.unit_tag == "grpSp" and target_count >= 2 and has_taper and desc.axis != "radial":
        center_x = desc.x_fn.params.get("center_x", targets[0]['x'] + targets[0]['cx'] // 2)
        new_units = new_parent.findall('{%s}grpSp' % NS['p'])

        # Precompute next_t for each stage (used by both passes)
        next_targets = []
        for i in range(target_count):
            if i < target_count - 1:
                next_t = targets[i + 1]
            else:
                last_cx = targets[i]['cx']
                if i >= 2:
                    ratio = targets[i]['cx'] / targets[i - 1]['cx'] if targets[i - 1]['cx'] > 0 else 1.0
                    virtual_next_cx = round(last_cx * ratio)
                else:
                    virtual_next_cx = desc.envelope_bottom_width if desc.envelope_bottom_width > 0 else last_cx
                next_t = {"cx": virtual_next_cx, "x": round(center_x - virtual_next_cx / 2.0)}
            next_targets.append(next_t)

        # Pass 1: Adjust shell tapers (freeform path vertices)
        for i in range(target_count):
            if i == 0 and desc.has_lid:
                continue
            if i < len(new_units):
                _adjust_shell_taper(
                    new_units[i], targets[i]['cx'], next_targets[i]['cx'],
                    desc.cap_width_threshold,
                )

        # Pass 2: Adjust cap widths using cross-group transition ratio
        for i in range(target_count):
            if i == 0 and desc.has_lid:
                continue
            if i < len(new_units):
                _adjust_caps_to_next_stage(
                    new_units[i], next_targets[i]['cx'], center_x,
                    desc.cap_transition_ratio,
                )

        if verbose:
            print(f"\n  Seam alignment (transition ratio={desc.cap_transition_ratio:.4f}):")
            for i, nu in enumerate(new_units):
                shape_info = []
                for child in nu.findall('{%s}sp' % NS['p']):
                    sp_pr = child.find('{%s}spPr' % NS['p'])
                    if sp_pr is None:
                        continue
                    cxf = sp_pr.find('{%s}xfrm' % NS['a'])
                    if cxf is None:
                        continue
                    ce = cxf.find('{%s}ext' % NS['a'])
                    if ce is None:
                        continue
                    ccx = int(ce.get('cx', 0))
                    nv = child.find('{%s}nvSpPr' % NS['p'])
                    nm = ''
                    if nv is not None:
                        cnv = nv.find('{%s}cNvPr' % NS['p'])
                        if cnv is not None:
                            nm = cnv.get('name', '')
                    shape_info.append((ccx, nm))
                if not shape_info:
                    continue
                max_cx = max(s[0] for s in shape_info)
                next_cx = next_targets[i]['cx'] if i < len(next_targets) else 0
                for ccx, nm in shape_info:
                    if ccx < max_cx:
                        expected = round(next_cx * desc.cap_transition_ratio)
                        print(f"    Stage {i+1} {nm}: cx={ccx} expected={expected} next_group={next_cx}")

    # Update parent group bounds
    if _is_radial_id:
        # Radial: recompute parent bounds from all children
        _recompute_group_bounds(new_parent)
    elif targets:
        last_target = targets[-1]
        is_vertical = (desc.axis == "vertical")
        # Progression axis: y/cy for vertical, x/cx for horizontal
        p_key = 'y' if is_vertical else 'x'
        ps_key = 'cy' if is_vertical else 'cx'
        attr_key = ps_key  # 'cy' or 'cx'
        parent_origin = desc.parent_y if is_vertical else desc.parent_x

        new_end = last_target[p_key] + last_target[ps_key]
        new_parent_extent = new_end - parent_origin

        np_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        if np_xfrm is not None:
            np_ext = np_xfrm.find('{%s}ext' % NS['a'])
            np_ch_ext = np_xfrm.find('{%s}chExt' % NS['a'])

            if np_ext is not None:
                np_ext.set(attr_key, str(new_parent_extent))
            if np_ch_ext is not None:
                np_ch_ext.set(attr_key, str(new_parent_extent))


    return new_parent
