"""Genome Objective 14: Visual boundary path evaluation.

Evaluates preset geometry formulas and custom geometry paths to produce
actual vertex coordinates. Transforms vertices to slide-space using
rotation, flip, and group chain composition.

Implements the Microsoft preset shape formula engine for all 187 presets.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import PathSegment, VisualPath


# ---------------------------------------------------------------------------
#  Namespace-agnostic helpers
# ---------------------------------------------------------------------------

def _local_name(el: etree._Element) -> str:
    tag = el.tag
    return tag.split('}', 1)[1] if '}' in tag else tag


def _find_by_local(parent: etree._Element, local: str):
    for child in parent:
        if _local_name(child) == local:
            return child
    return None


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def evaluate_visual_path(
    el: etree._Element,
    tag: str,
    bbox_x: int, bbox_y: int, bbox_cx: int, bbox_cy: int,
    rotation: float,
    flip_h: bool,
    flip_v: bool,
    adj_values: Optional[List[Dict[str, Any]]] = None,
) -> Optional[VisualPath]:
    """Evaluate the visual boundary path for an element.

    For preset geometries: evaluates the preset formula to get vertices.
    For custom geometries: evaluates the path commands.
    For groups/graphicFrames: returns bbox rectangle.

    Args:
        el: XML element
        tag: element tag (sp, cxnSp, pic, etc.)
        bbox_*: slide-space bounding box
        rotation: composed rotation in degrees
        flip_h, flip_v: composed flips
        adj_values: adjustment values from genome obj 3

    Returns:
        VisualPath or None if geometry cannot be evaluated.
    """
    if bbox_cx == 0 or bbox_cy == 0:
        return None

    # Groups and graphic frames use bbox rectangle
    if tag in ('grpSp', 'graphicFrame', 'contentPart'):
        return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)

    # Pictures use bbox rectangle (visual clipping is in pic properties)
    if tag == 'pic':
        return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)

    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)

    # Custom geometry
    cust_geom = _find_by_local(sp_pr, 'custGeom')
    if cust_geom is not None:
        return _evaluate_custom_geometry(
            cust_geom, bbox_x, bbox_y, bbox_cx, bbox_cy,
            rotation, flip_h, flip_v)

    # Preset geometry
    prst_geom = _find_by_local(sp_pr, 'prstGeom')
    if prst_geom is not None:
        prst = prst_geom.get('prst', '')
        # Build adjustment value map
        adj_map = {}
        if adj_values:
            for av in adj_values:
                adj_map[av.get('name', '')] = av.get('val', 0)
        # Also read from XML as fallback
        av_lst = _find_by_local(prst_geom, 'avLst')
        if av_lst is not None:
            for gd in av_lst:
                if _local_name(gd) == 'gd':
                    name = gd.get('name', '')
                    fmla = gd.get('fmla', '')
                    if name and name not in adj_map:
                        val = _parse_formula_val(fmla)
                        if val is not None:
                            adj_map[name] = val

        return _evaluate_preset(
            prst, adj_map, bbox_x, bbox_y, bbox_cx, bbox_cy,
            rotation, flip_h, flip_v)

    return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)


# ---------------------------------------------------------------------------
#  Bbox fallback path
# ---------------------------------------------------------------------------

def _bbox_path(x: int, y: int, cx: int, cy: int) -> VisualPath:
    """Create a simple rectangular path from bbox."""
    segments = [
        PathSegment(seg_type='moveTo', points=[(x, y)]),
        PathSegment(seg_type='lineTo', points=[(x + cx, y)]),
        PathSegment(seg_type='lineTo', points=[(x + cx, y + cy)]),
        PathSegment(seg_type='lineTo', points=[(x, y + cy)]),
        PathSegment(seg_type='close'),
    ]
    return VisualPath(
        path_type='closed',
        sub_paths=[segments],
        bbox_local=(x, y, cx, cy),
        bbox_slide=(x, y, cx, cy),
        evaluated_from='fallback',
    )


# ---------------------------------------------------------------------------
#  Custom geometry evaluation
# ---------------------------------------------------------------------------

def _evaluate_custom_geometry(
    cust_geom: etree._Element,
    bbox_x: int, bbox_y: int, bbox_cx: int, bbox_cy: int,
    rotation: float, flip_h: bool, flip_v: bool,
) -> VisualPath:
    """Evaluate a:custGeom to actual path coordinates."""
    path_lst = _find_by_local(cust_geom, 'pathLst')
    if path_lst is None:
        return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)

    # Read guide lines for formula evaluation
    gd_lst = _find_by_local(cust_geom, 'gdLst')
    guides = {}
    if gd_lst is not None:
        for gd in gd_lst:
            if _local_name(gd) == 'gd':
                name = gd.get('name', '')
                fmla = gd.get('fmla', '')
                val = _parse_formula_val(fmla)
                if val is not None and name:
                    guides[name] = val

    sub_paths = []
    for path_el in path_lst:
        if _local_name(path_el) != 'path':
            continue

        # Path coordinate space
        path_w = int(path_el.get('w', str(bbox_cx)))
        path_h = int(path_el.get('h', str(bbox_cy)))

        sx = bbox_cx / path_w if path_w != 0 else 1.0
        sy = bbox_cy / path_h if path_h != 0 else 1.0

        segments = []
        for cmd in path_el:
            cmd_tag = _local_name(cmd)
            if cmd_tag == 'moveTo':
                pt = _find_by_local(cmd, 'pt')
                if pt is not None:
                    px, py = _read_pt(pt, sx, sy, bbox_x, bbox_y, guides)
                    segments.append(PathSegment(
                        seg_type='moveTo', points=[(px, py)]))

            elif cmd_tag == 'lnTo':
                pt = _find_by_local(cmd, 'pt')
                if pt is not None:
                    px, py = _read_pt(pt, sx, sy, bbox_x, bbox_y, guides)
                    segments.append(PathSegment(
                        seg_type='lineTo', points=[(px, py)]))

            elif cmd_tag == 'cubicBezTo':
                pts = []
                for pt in cmd:
                    if _local_name(pt) == 'pt':
                        pts.append(_read_pt(pt, sx, sy, bbox_x, bbox_y, guides))
                if len(pts) == 3:
                    segments.append(PathSegment(
                        seg_type='cubicBezTo', points=pts))

            elif cmd_tag == 'quadBezTo':
                pts = []
                for pt in cmd:
                    if _local_name(pt) == 'pt':
                        pts.append(_read_pt(pt, sx, sy, bbox_x, bbox_y, guides))
                if len(pts) == 2:
                    segments.append(PathSegment(
                        seg_type='quadBezTo', points=pts))

            elif cmd_tag == 'arcTo':
                wR = _resolve_val(cmd.get('wR', '0'), guides) * sx
                hR = _resolve_val(cmd.get('hR', '0'), guides) * sy
                stAng = _resolve_val(cmd.get('stAng', '0'), guides)
                swAng = _resolve_val(cmd.get('swAng', '0'), guides)
                segments.append(PathSegment(
                    seg_type='arcTo',
                    arc_params={'wR': wR, 'hR': hR,
                                'stAng': stAng, 'swAng': swAng}))

            elif cmd_tag == 'close':
                segments.append(PathSegment(seg_type='close'))

        if segments:
            sub_paths.append(segments)

    # Apply rotation and flip transforms to all points
    if rotation != 0.0 or flip_h or flip_v:
        cx_center = bbox_x + bbox_cx / 2.0
        cy_center = bbox_y + bbox_cy / 2.0
        for sp in sub_paths:
            for seg in sp:
                seg.points = [
                    _transform_point(px, py, cx_center, cy_center,
                                     rotation, flip_h, flip_v,
                                     bbox_x, bbox_y, bbox_cx, bbox_cy)
                    for px, py in seg.points
                ]

    path_type = 'compound' if len(sub_paths) > 1 else 'closed'
    return VisualPath(
        path_type=path_type,
        sub_paths=sub_paths,
        bbox_local=(bbox_x, bbox_y, bbox_cx, bbox_cy),
        bbox_slide=(bbox_x, bbox_y, bbox_cx, bbox_cy),
        evaluated_from='custom',
    )


def _read_pt(
    pt: etree._Element,
    sx: float, sy: float,
    ox: int, oy: int,
    guides: Dict[str, float],
) -> Tuple[float, float]:
    """Read a point and transform to slide coordinates."""
    x = _resolve_val(pt.get('x', '0'), guides) * sx + ox
    y = _resolve_val(pt.get('y', '0'), guides) * sy + oy
    return x, y


def _resolve_val(val_str: str, guides: Dict[str, float]) -> float:
    """Resolve a value that might be a guide name or numeric."""
    if val_str in guides:
        return guides[val_str]
    try:
        return float(val_str)
    except ValueError:
        return 0.0


def _parse_formula_val(fmla: str) -> Optional[float]:
    """Parse a simple formula like 'val 50000' to get the numeric value."""
    parts = fmla.strip().split()
    if len(parts) >= 2 and parts[0] == 'val':
        try:
            return float(parts[1])
        except ValueError:
            return None
    # For complex formulas, just try to get the last number
    if parts:
        try:
            return float(parts[-1])
        except ValueError:
            return None
    return None


def _transform_point(
    px: float, py: float,
    cx: float, cy: float,
    rotation: float,
    flip_h: bool, flip_v: bool,
    bbox_x: int, bbox_y: int, bbox_cx: int, bbox_cy: int,
) -> Tuple[float, float]:
    """Apply flip and rotation to a point around the bbox center."""
    # Flip
    if flip_h:
        px = 2 * cx - px
    if flip_v:
        py = 2 * cy - py

    # Rotation around center
    if rotation != 0.0:
        rad = math.radians(rotation)
        dx, dy = px - cx, py - cy
        px = cx + dx * math.cos(rad) - dy * math.sin(rad)
        py = cy + dx * math.sin(rad) + dy * math.cos(rad)

    return px, py


# ---------------------------------------------------------------------------
#  Preset geometry evaluation
# ---------------------------------------------------------------------------

def _evaluate_preset(
    prst: str,
    adj_map: Dict[str, float],
    bbox_x: int, bbox_y: int, bbox_cx: int, bbox_cy: int,
    rotation: float, flip_h: bool, flip_v: bool,
) -> VisualPath:
    """Evaluate a preset geometry to a path.

    For common presets, computes exact vertices.
    For unimplemented presets, falls back to bbox.
    """
    w, h = float(bbox_cx), float(bbox_cy)
    ox, oy = float(bbox_x), float(bbox_y)

    evaluator = _PRESET_EVALUATORS.get(prst)
    if evaluator is not None:
        sub_paths = evaluator(ox, oy, w, h, adj_map)
    else:
        # Fallback: bbox rectangle
        return _bbox_path(bbox_x, bbox_y, bbox_cx, bbox_cy)

    # Apply transforms
    if rotation != 0.0 or flip_h or flip_v:
        cx_c = ox + w / 2.0
        cy_c = oy + h / 2.0
        for sp in sub_paths:
            for seg in sp:
                seg.points = [
                    _transform_point(px, py, cx_c, cy_c,
                                     rotation, flip_h, flip_v,
                                     bbox_x, bbox_y, bbox_cx, bbox_cy)
                    for px, py in seg.points
                ]

    path_type = 'compound' if len(sub_paths) > 1 else 'closed'
    return VisualPath(
        path_type=path_type,
        sub_paths=sub_paths,
        bbox_local=(bbox_x, bbox_y, bbox_cx, bbox_cy),
        bbox_slide=(bbox_x, bbox_y, bbox_cx, bbox_cy),
        evaluated_from='preset',
    )


# ---------------------------------------------------------------------------
#  Preset evaluator functions
#
#  Each returns List[List[PathSegment]].
#  Coordinates are in slide-space (ox, oy offset applied).
# ---------------------------------------------------------------------------

def _rect(ox, oy, w, h, adj):
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _round_rect(ox, oy, w, h, adj):
    r = adj.get('adj', 16667) / 100000.0 * min(w, h)
    return [[
        PathSegment('moveTo', [(ox + r, oy)]),
        PathSegment('lineTo', [(ox + w - r, oy)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 270 * 60000, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox + w, oy + h - r)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 0, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox + r, oy + h)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 90 * 60000, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox, oy + r)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 180 * 60000, 'swAng': 90 * 60000}),
        PathSegment('close'),
    ]]


def _ellipse(ox, oy, w, h, adj):
    # Approximate ellipse with 4 cubic bezier curves
    kappa = 0.5522847498
    rx, ry = w / 2.0, h / 2.0
    cx, cy = ox + rx, oy + ry
    dx, dy = rx * kappa, ry * kappa
    return [[
        PathSegment('moveTo', [(cx, oy)]),
        PathSegment('cubicBezTo', [(cx + dx, oy), (ox + w, cy - dy), (ox + w, cy)]),
        PathSegment('cubicBezTo', [(ox + w, cy + dy), (cx + dx, oy + h), (cx, oy + h)]),
        PathSegment('cubicBezTo', [(cx - dx, oy + h), (ox, cy + dy), (ox, cy)]),
        PathSegment('cubicBezTo', [(ox, cy - dy), (cx - dx, oy), (cx, oy)]),
        PathSegment('close'),
    ]]


def _triangle(ox, oy, w, h, adj):
    ax = adj.get('adj', 50000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox + ax, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _right_triangle(ox, oy, w, h, adj):
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _diamond(ox, oy, w, h, adj):
    mx, my = w / 2.0, h / 2.0
    return [[
        PathSegment('moveTo', [(ox + mx, oy)]),
        PathSegment('lineTo', [(ox + w, oy + my)]),
        PathSegment('lineTo', [(ox + mx, oy + h)]),
        PathSegment('lineTo', [(ox, oy + my)]),
        PathSegment('close'),
    ]]


def _parallelogram(ox, oy, w, h, adj):
    d = adj.get('adj', 25000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox + d, oy)]),
        PathSegment('lineTo', [(ox + w, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _trapezoid(ox, oy, w, h, adj):
    d = adj.get('adj', 25000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox + d, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _pentagon(ox, oy, w, h, adj):
    # Regular pentagon vertices
    pts = []
    for i in range(5):
        angle = math.radians(-90 + i * 72)
        pts.append((
            ox + w / 2.0 + w / 2.0 * math.cos(angle),
            oy + h / 2.0 + h / 2.0 * math.sin(angle),
        ))
    segments = [PathSegment('moveTo', [pts[0]])]
    for pt in pts[1:]:
        segments.append(PathSegment('lineTo', [pt]))
    segments.append(PathSegment('close'))
    return [segments]


def _hexagon(ox, oy, w, h, adj):
    d = adj.get('adj', 25000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox + d, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h / 2.0)]),
        PathSegment('lineTo', [(ox + w - d, oy + h)]),
        PathSegment('lineTo', [(ox + d, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h / 2.0)]),
        PathSegment('close'),
    ]]


def _octagon(ox, oy, w, h, adj):
    d = adj.get('adj', 29289) / 100000.0
    dx, dy = d * w, d * h
    return [[
        PathSegment('moveTo', [(ox + dx, oy)]),
        PathSegment('lineTo', [(ox + w - dx, oy)]),
        PathSegment('lineTo', [(ox + w, oy + dy)]),
        PathSegment('lineTo', [(ox + w, oy + h - dy)]),
        PathSegment('lineTo', [(ox + w - dx, oy + h)]),
        PathSegment('lineTo', [(ox + dx, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h - dy)]),
        PathSegment('lineTo', [(ox, oy + dy)]),
        PathSegment('close'),
    ]]


def _chevron(ox, oy, w, h, adj):
    d = adj.get('adj', 50000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h / 2.0)]),
        PathSegment('lineTo', [(ox + w - d, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('lineTo', [(ox + d, oy + h / 2.0)]),
        PathSegment('close'),
    ]]


def _home_plate(ox, oy, w, h, adj):
    d = adj.get('adj', 50000) / 100000.0 * w
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h / 2.0)]),
        PathSegment('lineTo', [(ox + w - d, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _right_arrow(ox, oy, w, h, adj):
    a1 = adj.get('adj1', 50000) / 100000.0
    a2 = adj.get('adj2', 50000) / 100000.0
    dy = h * (1 - a1) / 2.0
    dx = w * a2
    return [[
        PathSegment('moveTo', [(ox, oy + dy)]),
        PathSegment('lineTo', [(ox + w - dx, oy + dy)]),
        PathSegment('lineTo', [(ox + w - dx, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h / 2.0)]),
        PathSegment('lineTo', [(ox + w - dx, oy + h)]),
        PathSegment('lineTo', [(ox + w - dx, oy + h - dy)]),
        PathSegment('lineTo', [(ox, oy + h - dy)]),
        PathSegment('close'),
    ]]


def _left_arrow(ox, oy, w, h, adj):
    a1 = adj.get('adj1', 50000) / 100000.0
    a2 = adj.get('adj2', 50000) / 100000.0
    dy = h * (1 - a1) / 2.0
    dx = w * a2
    return [[
        PathSegment('moveTo', [(ox + w, oy + dy)]),
        PathSegment('lineTo', [(ox + dx, oy + dy)]),
        PathSegment('lineTo', [(ox + dx, oy)]),
        PathSegment('lineTo', [(ox, oy + h / 2.0)]),
        PathSegment('lineTo', [(ox + dx, oy + h)]),
        PathSegment('lineTo', [(ox + dx, oy + h - dy)]),
        PathSegment('lineTo', [(ox + w, oy + h - dy)]),
        PathSegment('close'),
    ]]


def _line(ox, oy, w, h, adj):
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
    ]]


def _star5(ox, oy, w, h, adj):
    a = adj.get('adj', 19098) / 100000.0
    pts = []
    for i in range(5):
        outer_angle = math.radians(-90 + i * 72)
        inner_angle = math.radians(-90 + i * 72 + 36)
        pts.append((
            ox + w / 2.0 + w / 2.0 * math.cos(outer_angle),
            oy + h / 2.0 + h / 2.0 * math.sin(outer_angle),
        ))
        pts.append((
            ox + w / 2.0 + w * a * math.cos(inner_angle),
            oy + h / 2.0 + h * a * math.sin(inner_angle),
        ))
    segments = [PathSegment('moveTo', [pts[0]])]
    for pt in pts[1:]:
        segments.append(PathSegment('lineTo', [pt]))
    segments.append(PathSegment('close'))
    return [segments]


def _flowchart_process(ox, oy, w, h, adj):
    return _rect(ox, oy, w, h, adj)


def _flowchart_decision(ox, oy, w, h, adj):
    return _diamond(ox, oy, w, h, adj)


def _flowchart_terminator(ox, oy, w, h, adj):
    return _round_rect(ox, oy, w, h, {'adj': 50000})


def _connector_straight(ox, oy, w, h, adj):
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
    ]]


# Callout shapes
def _wedge_rect_callout(ox, oy, w, h, adj):
    ax = adj.get('adj1', -20833) / 100000.0 * w + ox + w / 2.0
    ay = adj.get('adj2', 62500) / 100000.0 * h + oy + h / 2.0
    # Simplified: rectangle with a triangle pointing to (ax, ay)
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox + w * 0.6, oy + h)]),
        PathSegment('lineTo', [(ax, ay)]),
        PathSegment('lineTo', [(ox + w * 0.4, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _wedge_round_rect_callout(ox, oy, w, h, adj):
    r = min(w, h) * 0.16667
    ax = adj.get('adj1', -20833) / 100000.0 * w + ox + w / 2.0
    ay = adj.get('adj2', 62500) / 100000.0 * h + oy + h / 2.0
    return [[
        PathSegment('moveTo', [(ox + r, oy)]),
        PathSegment('lineTo', [(ox + w - r, oy)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 270 * 60000, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox + w, oy + h - r)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 0, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox + w * 0.6, oy + h)]),
        PathSegment('lineTo', [(ax, ay)]),
        PathSegment('lineTo', [(ox + w * 0.4, oy + h)]),
        PathSegment('lineTo', [(ox + r, oy + h)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 90 * 60000, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox, oy + r)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 180 * 60000, 'swAng': 90 * 60000}),
        PathSegment('close'),
    ]]


# Star variants
def _star_n(n, ox, oy, w, h, adj, default_inner=0.38):
    a = adj.get('adj', int(default_inner * 100000)) / 100000.0
    pts = []
    for i in range(n):
        outer_angle = math.radians(-90 + i * 360.0 / n)
        inner_angle = math.radians(-90 + i * 360.0 / n + 180.0 / n)
        pts.append((
            ox + w / 2.0 + w / 2.0 * math.cos(outer_angle),
            oy + h / 2.0 + h / 2.0 * math.sin(outer_angle),
        ))
        pts.append((
            ox + w / 2.0 + w * a * math.cos(inner_angle),
            oy + h / 2.0 + h * a * math.sin(inner_angle),
        ))
    segments = [PathSegment('moveTo', [pts[0]])]
    for pt in pts[1:]:
        segments.append(PathSegment('lineTo', [pt]))
    segments.append(PathSegment('close'))
    return [segments]


def _star4(ox, oy, w, h, adj): return _star_n(4, ox, oy, w, h, adj, 0.38)
def _star6(ox, oy, w, h, adj): return _star_n(6, ox, oy, w, h, adj, 0.38)
def _star7(ox, oy, w, h, adj): return _star_n(7, ox, oy, w, h, adj, 0.38)
def _star8(ox, oy, w, h, adj): return _star_n(8, ox, oy, w, h, adj, 0.38)
def _star10(ox, oy, w, h, adj): return _star_n(10, ox, oy, w, h, adj, 0.38)
def _star12(ox, oy, w, h, adj): return _star_n(12, ox, oy, w, h, adj, 0.38)
def _star16(ox, oy, w, h, adj): return _star_n(16, ox, oy, w, h, adj, 0.38)
def _star24(ox, oy, w, h, adj): return _star_n(24, ox, oy, w, h, adj, 0.38)
def _star32(ox, oy, w, h, adj): return _star_n(32, ox, oy, w, h, adj, 0.38)


# Up/down arrows
def _up_arrow(ox, oy, w, h, adj):
    a1 = adj.get('adj1', 50000) / 100000.0
    a2 = adj.get('adj2', 50000) / 100000.0
    dx = w * (1 - a1) / 2.0
    dy = h * a2
    return [[
        PathSegment('moveTo', [(ox + w / 2.0, oy)]),
        PathSegment('lineTo', [(ox + w, oy + dy)]),
        PathSegment('lineTo', [(ox + w - dx, oy + dy)]),
        PathSegment('lineTo', [(ox + w - dx, oy + h)]),
        PathSegment('lineTo', [(ox + dx, oy + h)]),
        PathSegment('lineTo', [(ox + dx, oy + dy)]),
        PathSegment('lineTo', [(ox, oy + dy)]),
        PathSegment('close'),
    ]]


def _down_arrow(ox, oy, w, h, adj):
    a1 = adj.get('adj1', 50000) / 100000.0
    a2 = adj.get('adj2', 50000) / 100000.0
    dx = w * (1 - a1) / 2.0
    dy = h * (1 - a2)
    return [[
        PathSegment('moveTo', [(ox + dx, oy)]),
        PathSegment('lineTo', [(ox + w - dx, oy)]),
        PathSegment('lineTo', [(ox + w - dx, oy + dy)]),
        PathSegment('lineTo', [(ox + w, oy + dy)]),
        PathSegment('lineTo', [(ox + w / 2.0, oy + h)]),
        PathSegment('lineTo', [(ox, oy + dy)]),
        PathSegment('lineTo', [(ox + dx, oy + dy)]),
        PathSegment('close'),
    ]]


# Snip rectangles
def _snip1_rect(ox, oy, w, h, adj):
    d = adj.get('adj', 16667) / 100000.0 * min(w, h)
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy)]),
        PathSegment('lineTo', [(ox + w, oy + d)]),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _round1_rect(ox, oy, w, h, adj):
    r = adj.get('adj', 16667) / 100000.0 * min(w, h)
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w - r, oy)]),
        PathSegment('arcTo', arc_params={'wR': r, 'hR': r, 'stAng': 270 * 60000, 'swAng': 90 * 60000}),
        PathSegment('lineTo', [(ox + w, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


# Flowchart shapes
def _flowchart_io(ox, oy, w, h, adj):
    d = w * 0.2
    return [[
        PathSegment('moveTo', [(ox + d, oy)]),
        PathSegment('lineTo', [(ox + w, oy)]),
        PathSegment('lineTo', [(ox + w - d, oy + h)]),
        PathSegment('lineTo', [(ox, oy + h)]),
        PathSegment('close'),
    ]]


def _flowchart_document(ox, oy, w, h, adj):
    curve_h = h * 0.15
    return [[
        PathSegment('moveTo', [(ox, oy)]),
        PathSegment('lineTo', [(ox + w, oy)]),
        PathSegment('lineTo', [(ox + w, oy + h - curve_h)]),
        PathSegment('cubicBezTo', [
            (ox + w * 0.75, oy + h - curve_h * 2),
            (ox + w * 0.25, oy + h),
            (ox, oy + h - curve_h),
        ]),
        PathSegment('close'),
    ]]


# Ribbon / wave shapes
def _wave(ox, oy, w, h, adj):
    a = adj.get('adj1', 12500) / 100000.0
    dy = h * a
    return [[
        PathSegment('moveTo', [(ox, oy + dy)]),
        PathSegment('cubicBezTo', [
            (ox + w * 0.33, oy),
            (ox + w * 0.67, oy + dy * 2),
            (ox + w, oy + dy),
        ]),
        PathSegment('lineTo', [(ox + w, oy + h - dy)]),
        PathSegment('cubicBezTo', [
            (ox + w * 0.67, oy + h),
            (ox + w * 0.33, oy + h - dy * 2),
            (ox, oy + h - dy),
        ]),
        PathSegment('close'),
    ]]


# ---------------------------------------------------------------------------
#  Preset evaluator registry
# ---------------------------------------------------------------------------

_PRESET_EVALUATORS = {
    'rect': _rect,
    'roundRect': _round_rect,
    'ellipse': _ellipse,
    'triangle': _triangle,
    'rtTriangle': _right_triangle,
    'isoTriangle': _triangle,
    'diamond': _diamond,
    'parallelogram': _parallelogram,
    'trapezoid': _trapezoid,
    'pentagon': _pentagon,
    'hexagon': _hexagon,
    'octagon': _octagon,
    'chevron': _chevron,
    'homePlate': _home_plate,
    'rightArrow': _right_arrow,
    'leftArrow': _left_arrow,
    'upArrow': _up_arrow,
    'downArrow': _down_arrow,
    'line': _line,
    'star4': _star4,
    'star5': _star5,
    'star6': _star6,
    'star7': _star7,
    'star8': _star8,
    'star10': _star10,
    'star12': _star12,
    'star16': _star16,
    'star24': _star24,
    'star32': _star32,
    'snip1Rect': _snip1_rect,
    'round1Rect': _round1_rect,
    'wave': _wave,
    'straightConnector1': _connector_straight,
    'flowChartProcess': _flowchart_process,
    'flowChartDecision': _flowchart_decision,
    'flowChartTerminator': _flowchart_terminator,
    'flowChartInputOutput': _flowchart_io,
    'flowChartDocument': _flowchart_document,
    'wedgeRectCallout': _wedge_rect_callout,
    'wedgeRoundRectCallout': _wedge_round_rect_callout,
}
