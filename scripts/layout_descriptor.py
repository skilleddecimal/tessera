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

    # Cap-to-next-stage relationship
    # Cap children within each stage wrap the next stage with a small overshoot.
    # This ratio = (cap_width - next_stage_width) / next_stage_width
    cap_transition_ratio: float = 1.005
    # Threshold: child width / group width below this = cap child
    cap_width_threshold: float = 0.95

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

    # Detect layout axis — check for grid layout first
    xs = [u.x for u in desc.units]
    ys = [u.y for u in desc.units]
    x_spread = max(xs) - min(xs)
    y_spread = max(ys) - min(ys)

    # Grid detection: bucket X and Y positions, check if cols × rows ≈ unit count
    grid_detected = False
    if len(desc.units) >= 4:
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

    # Sort units by progression-axis position so spatial order matches index order.
    # Store the XML→spatial mapping for source unit lookup.
    sort_key = (lambda u: u.y) if desc.axis == "vertical" else (lambda u: u.x)
    indexed = [(u.index, u) for u in desc.units]
    indexed.sort(key=lambda pair: sort_key(pair[1]))
    desc.unit_xml_order = [pair[0] for pair in indexed]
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


def _compute_opaque_geometry(desc: LayoutDescriptor, target_count: int) -> List[Dict]:
    """Compute target geometry by interpolating/extrapolating source unit transforms.

    For opaque units (non-identity transforms), we preserve the geometric
    relationships between units. Positions and sizes are sampled from
    the source array rather than computed from progression functions.

    Subtractive: evenly sample from source positions.
    Additive: keep all source + extrapolate using last-step deltas.
    """
    src = desc.units
    M = len(src)

    if target_count <= M:
        # Subtractive: select evenly-spaced stages from source
        if target_count == 1:
            indices = [0]
        else:
            indices = [round(i * (M - 1) / (target_count - 1)) for i in range(target_count)]
        return [{"x": src[j].x, "y": src[j].y, "cx": src[j].cx, "cy": src[j].cy}
                for j in indices]

    # Additive: keep all source units + extrapolate additional ones
    targets = [{"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy} for u in src]

    if M >= 2:
        # Use last-step delta for extrapolation
        dx = src[-1].x - src[-2].x
        dy = src[-1].y - src[-2].y
        dcx = src[-1].cx - src[-2].cx
        dcy = src[-1].cy - src[-2].cy

        for j in range(target_count - M):
            targets.append({
                "x": round(targets[-1]["x"] + dx),
                "y": round(targets[-1]["y"] + dy),
                "cx": max(1, round(targets[-1]["cx"] + dcx)),
                "cy": max(1, round(targets[-1]["cy"] + dcy)),
            })
    else:
        for j in range(target_count - M):
            targets.append(targets[0].copy())

    # Bounds clamping: ensure all stages fit within the slide.
    # Slide dimensions: 12192000 x 6858000 EMU (standard 13.33" x 7.5").
    SLIDE_W, SLIDE_H = 12192000, 6858000
    max_right = max(t["x"] + t["cx"] for t in targets)
    max_bottom = max(t["y"] + t["cy"] for t in targets)
    min_left = min(t["x"] for t in targets)
    min_top = min(t["y"] for t in targets)

    # Compute required compression if any stage overflows
    need_compress = False
    x_scale = y_scale = 1.0
    if max_right > SLIDE_W and max_right > 0:
        x_scale = (SLIDE_W - min_left) / (max_right - min_left)
        need_compress = True
    if max_bottom > SLIDE_H and max_bottom > 0:
        y_scale = (SLIDE_H - min_top) / (max_bottom - min_top)
        need_compress = True

    if need_compress:
        for t in targets:
            if x_scale < 1.0:
                t["x"] = round(min_left + (t["x"] - min_left) * x_scale)
                t["cx"] = max(1, round(t["cx"] * x_scale))
            if y_scale < 1.0:
                t["y"] = round(min_top + (t["y"] - min_top) * y_scale)
                t["cy"] = max(1, round(t["cy"] * y_scale))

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

    # Opaque units: interpolate/extrapolate from source positions directly
    if desc.is_opaque:
        return _compute_opaque_geometry(desc, target_count)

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

    # If units are grpSp, also remove direct sp children (labels/decorations)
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
        # Build (xml_index, unit_element) pairs so we can sort by original z-order
        built_pairs = []

        for i in range(target_count):
            ts = targets[i]

            # Select source unit to clone
            if target_count <= source_count:
                # Subtractive: evenly sample from source (spatial indices)
                if target_count == 1:
                    best_src = 0
                else:
                    best_src = round(i * (source_count - 1) / (target_count - 1))
            else:
                # Additive: use source units then clone last for extras
                best_src = min(i, source_count - 1)

            new_unit = deepcopy(source_units[best_src])

            # Recover original XML index for z-order sorting
            xml_idx = desc.unit_xml_order[best_src] if desc.unit_xml_order else best_src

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

            built_pairs.append((xml_idx, new_unit))

        # Append in original XML order to preserve z-ordering
        built_pairs.sort(key=lambda p: p[0])
        for _, u in built_pairs:
            new_parent.append(u)

        # Update parent group bounds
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

        if verbose:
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

        # Pick clone source by role + size
        if i == 0 and desc.has_lid:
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
    if desc.unit_tag == "grpSp" and target_count >= 2 and has_taper:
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

    # Update parent group bounds along progression axis
    if targets:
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
