#!/usr/bin/env python3
"""
Slide Analyzer — Element Classification + SlideMetadata + SVG Visualization.

Phase B: Classifies every element on a slide into semantic roles.
Phase C: Exports an annotated SVG showing exactly what was learned.

Usage:
    python slide_analyzer.py <pptx_path> [--slide N] [--output path.svg]
"""

import math
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from pathlib import Path

from lxml import etree
from pptx import Presentation

# OOXML namespaces
NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

# Slide dimensions in EMU
SLIDE_W = 12192000
SLIDE_H = 6858000
EMU_PER_INCH = 914400


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

class Role:
    """Element semantic roles (A-H taxonomy, Phase 21).

    A: TITLE / SUBTITLE   — slide-level headings
    B: UNIT                — primary repeating stage element
    C: CALLOUT             — text near unit (label, card, description)
    D: ICON                — small near-square pictogram, no text
    E: IMAGE               — raster/linked media (pic element)
    F: CONNECTOR           — line/arrow between units (cxnSp)
    G: STRUCTURAL          — grouping frame, bracket, ring, spoke
    H: DECORATOR           — visual-only, no semantic role
    """
    # Phase 21 A-H roles
    TITLE = 'TITLE'              # A: slide title
    SUBTITLE = 'SUBTITLE'        # A: slide subtitle
    UNIT = 'UNIT'                # B: primary repeating element
    CALLOUT = 'CALLOUT'          # C: text near unit
    ICON = 'ICON'                # D: small near-square, no text
    IMAGE = 'IMAGE'              # E: raster/linked media
    CONNECTOR = 'CONNECTOR'      # F: line/arrow
    STRUCTURAL = 'STRUCTURAL'    # G: grouping frame, bracket
    DECORATOR = 'DECORATOR'      # H: visual-only

    # Legacy aliases for backward compatibility
    INFOGRAPHIC_CORE = UNIT
    CALLOUT_CARD = CALLOUT
    ICON_GROUP = ICON
    NUMBER_MARKER = ICON  # number markers are icon sub-type
    SLIDE_TITLE = TITLE
    STAGE_LABEL = CALLOUT  # stage labels are callout sub-type
    FIXED = DECORATOR


@dataclass
class StageBoundary:
    """Defines where a stage starts and ends."""
    stage_index: int
    # For radial layouts (angles in degrees, 0=right, CW positive from top)
    angle_start: float  # degrees from top (CW)
    angle_end: float  # degrees from top (CW)
    angle_center: float  # midpoint angle
    # For linear layouts (EMU coordinates)
    extent_start: int  # x or y start in EMU
    extent_end: int  # x or y end in EMU
    # Common
    color: str  # hex color of this stage


@dataclass
class ClassifiedElement:
    """An element with its classification."""
    element: object  # lxml element
    xml_tag: str  # sp, grpSp, cxnSp, pic
    name: str
    role: str  # from Role.*
    stage_index: int  # 0-based, -1 for non-stage elements
    x: int  # EMU
    y: int  # EMU
    cx: int  # EMU
    cy: int  # EMU
    fill_color: str  # resolved hex (#RRGGBB) or empty
    has_custom_geom: bool
    has_preset_geom: str  # preset name or empty
    has_text: bool
    text_content: str  # first ~50 chars of text
    child_count: int  # for groups
    depth: int  # nesting level (0 = top-level in sp_tree)


@dataclass
class SlideMetadata:
    """Semantic metadata about the slide."""
    layout_type: str  # 'radial', 'linear_h', 'linear_v', 'grid', 'funnel'
    flow_direction: str  # 'CW', 'CCW', 'L2R', 'R2L', 'T2B', 'B2T'
    stage_count: int
    stage_order: List[int]  # element indices in stage reading order
    max_stages: int
    min_stages: int
    template_class: str  # 'process', 'cycle', 'funnel', 'comparison', 'timeline'
    has_connectors: bool
    is_tapered: bool
    radial_center: Optional[Tuple[int, int]]  # (x, y) in EMU for radial layouts
    color_palette: List[str]  # ordered list of hex colors used by stages
    stage_boundaries: List[StageBoundary] = field(default_factory=list)  # per-stage boundaries


# ---------------------------------------------------------------------------
# Theme color resolution
# ---------------------------------------------------------------------------

def extract_theme_colors(prs) -> Dict[str, str]:
    """Extract scheme color name -> hex mapping from the presentation theme."""
    colors = {}
    try:
        master = prs.slides[0].slide_layout.slide_master
        for rel in master.part.rels.values():
            if 'theme' in str(rel.reltype):
                theme_el = etree.fromstring(rel.target_part.blob)
                clr_scheme = theme_el.find('.//{%s}clrScheme' % NS_A)
                if clr_scheme is not None:
                    for child in clr_scheme:
                        tag = child.tag.split('}')[-1]
                        srgb = child.find('{%s}srgbClr' % NS_A)
                        sys_clr = child.find('{%s}sysClr' % NS_A)
                        if srgb is not None:
                            colors[tag] = '#' + srgb.get('val', '000000')
                        elif sys_clr is not None:
                            colors[tag] = '#' + sys_clr.get('lastClr', '000000')
                break
    except Exception:
        pass

    # Map OOXML scheme names to theme element names
    # bg1 -> lt1, bg2 -> lt2, tx1 -> dk1, tx2 -> dk2
    colors['bg1'] = colors.get('lt1', '#FFFFFF')
    colors['bg2'] = colors.get('lt2', '#FFFFFF')
    colors['tx1'] = colors.get('dk1', '#000000')
    colors['tx2'] = colors.get('dk2', '#000000')

    return colors


def resolve_color(scheme_or_hex: str, theme_colors: Dict[str, str]) -> str:
    """Resolve a color string to hex (#RRGGBB)."""
    if not scheme_or_hex:
        return ''
    if scheme_or_hex.startswith('#'):
        return scheme_or_hex
    if scheme_or_hex.startswith('scheme:'):
        name = scheme_or_hex[7:]
        return theme_colors.get(name, '#888888')
    return '#' + scheme_or_hex if len(scheme_or_hex) == 6 else ''


# ---------------------------------------------------------------------------
# Element extraction helpers
# ---------------------------------------------------------------------------

def _get_tag(el) -> str:
    return el.tag.split('}')[-1] if '}' in el.tag else el.tag


def _get_name(el) -> str:
    """Get cNvPr name from an element."""
    for sub in el.iter():
        if _get_tag(sub) == 'cNvPr':
            return sub.get('name', '')
    return ''


def _get_xfrm_vals(el) -> Optional[Tuple[int, int, int, int]]:
    """Extract (x, y, cx, cy) from element's transform."""
    for prefix in ('{%s}spPr' % NS_P, '{%s}spPr' % NS_A, '{%s}grpSpPr' % NS_P):
        xfrm = el.find('%s/{%s}xfrm' % (prefix, NS_A))
        if xfrm is not None:
            off = xfrm.find('{%s}off' % NS_A)
            ext = xfrm.find('{%s}ext' % NS_A)
            if off is not None and ext is not None:
                return (int(off.get('x', 0)), int(off.get('y', 0)),
                        int(ext.get('cx', 0)), int(ext.get('cy', 0)))
    return None


def _get_fill_color_raw(el) -> str:
    """Extract raw fill color string from element."""
    sp_pr = el.find('{%s}spPr' % NS_P)
    if sp_pr is None:
        sp_pr = el.find('{%s}spPr' % NS_A)
    if sp_pr is None:
        return ''

    solid = sp_pr.find('{%s}solidFill' % NS_A)
    if solid is not None:
        srgb = solid.find('{%s}srgbClr' % NS_A)
        schm = solid.find('{%s}schemeClr' % NS_A)
        if srgb is not None:
            return '#' + srgb.get('val', '')
        if schm is not None:
            return 'scheme:' + schm.get('val', '')

    grad = sp_pr.find('{%s}gradFill' % NS_A)
    if grad is not None:
        gs = grad.find('.//{%s}gs' % NS_A)
        if gs is not None:
            srgb = gs.find('{%s}srgbClr' % NS_A)
            schm = gs.find('{%s}schemeClr' % NS_A)
            if srgb is not None:
                return '#' + srgb.get('val', '')
            if schm is not None:
                return 'scheme:' + schm.get('val', '')
    return ''


def _has_custom_geom(el) -> bool:
    return el.find('.//{%s}custGeom' % NS_A) is not None


def _get_preset_geom(el) -> str:
    pg = el.find('.//{%s}prstGeom' % NS_A)
    return pg.get('prst', '') if pg is not None else ''


def _get_text_content(el) -> str:
    """Extract text content from element's txBody."""
    parts = []
    for tx in el.iter():
        if _get_tag(tx) == 't':
            if tx.text:
                parts.append(tx.text)
    return ' '.join(parts)[:80]


def _has_pic_child(el) -> bool:
    """Check if a group contains a pic element."""
    for child in el:
        if _get_tag(child) == 'pic':
            return True
        if _get_tag(child) == 'grpSp':
            if _has_pic_child(child):
                return True
    return False


def _count_content_children(el) -> int:
    """Count non-property children."""
    return sum(1 for c in el if _get_tag(c) not in ('nvGrpSpPr', 'grpSpPr'))


def _get_custgeom_path_d(el, x_off=0, y_off=0, scale_x=1.0, scale_y=1.0,
                         abs_x=None, abs_y=None, abs_cx=None, abs_cy=None) -> str:
    """Convert custGeom path to SVG path d attribute.

    When abs_x/y/cx/cy are provided (absolute slide coordinates from the
    ClassifiedElement), use them for positioning instead of the element's
    local xfrm.  This is critical for elements inside groups with
    non-identity transforms (opaque mode).
    """
    cg = el.find('.//{%s}custGeom' % NS_A)
    if cg is None:
        return ''

    pl = cg.find('{%s}pathLst' % NS_A)
    if pl is None:
        return ''

    # Use absolute coordinates when provided, else fall back to local xfrm
    if abs_x is not None:
        el_x, el_y, el_cx, el_cy = abs_x, abs_y, abs_cx, abs_cy
    else:
        xf = _get_xfrm_vals(el)
        if xf is None:
            return ''
        el_x, el_y, el_cx, el_cy = xf

    d_parts = []
    for path_el in pl.findall('{%s}path' % NS_A):
        pw = int(path_el.get('w', str(el_cx))) or el_cx
        ph = int(path_el.get('h', str(el_cy))) or el_cy

        for cmd_el in path_el:
            cmd_tag = _get_tag(cmd_el)
            pts = cmd_el.findall('{%s}pt' % NS_A)

            if cmd_tag == 'moveTo' and pts:
                px = int(pts[0].get('x', '0'))
                py = int(pts[0].get('y', '0'))
                sx = (el_x + (px / pw) * el_cx) * scale_x + x_off
                sy = (el_y + (py / ph) * el_cy) * scale_y + y_off
                d_parts.append(f'M {sx:.1f} {sy:.1f}')

            elif cmd_tag == 'lnTo':
                for pt in pts:
                    px = int(pt.get('x', '0'))
                    py = int(pt.get('y', '0'))
                    sx = (el_x + (px / pw) * el_cx) * scale_x + x_off
                    sy = (el_y + (py / ph) * el_cy) * scale_y + y_off
                    d_parts.append(f'L {sx:.1f} {sy:.1f}')

            elif cmd_tag == 'cubicBezTo' and len(pts) >= 3:
                coords = []
                for pt in pts[:3]:
                    px = int(pt.get('x', '0'))
                    py = int(pt.get('y', '0'))
                    sx = (el_x + (px / pw) * el_cx) * scale_x + x_off
                    sy = (el_y + (py / ph) * el_cy) * scale_y + y_off
                    coords.append(f'{sx:.1f} {sy:.1f}')
                d_parts.append(f'C {" ".join(coords)}')

            elif cmd_tag == 'close':
                d_parts.append('Z')

    return ' '.join(d_parts)


# ---------------------------------------------------------------------------
# Element Classification
# ---------------------------------------------------------------------------

def classify_elements(sp_tree, theme_colors: Dict[str, str],
                      verbose: bool = False,
                      descriptor=None) -> List[ClassifiedElement]:
    """Classify all elements in the slide's shape tree.

    If descriptor (LayoutDescriptor) is provided, stage detection uses
    the descriptor's authoritative unit positions instead of heuristics.
    """
    elements = []
    _walk_tree(sp_tree, theme_colors, elements, depth=0)

    # --- Pass 2: Identify infographic core (largest repeat family of custGeom) ---
    _identify_infographic_core(elements)

    # --- Pass 3: Assign stage indices ---
    if descriptor is not None and hasattr(descriptor, 'units') and descriptor.units:
        _assign_stages_from_descriptor(elements, descriptor)
    else:
        _assign_stage_indices(elements)

    if verbose:
        for e in elements:
            print(f'  [{e.role:20s}] stage={e.stage_index:2d} '
                  f'{e.xml_tag:6s} "{e.name}" '
                  f'{e.cx // 10000}x{e.cy // 10000} '
                  f'fill={e.fill_color} '
                  f'text="{e.text_content[:30]}"')

    return elements


def _get_group_child_transform(grp_el):
    """Extract group's child coordinate transform: (off_x, off_y, ext_cx, ext_cy, chOff_x, chOff_y, chExt_cx, chExt_cy).

    Returns None if not a group or no transform found.
    """
    grp_sp_pr = grp_el.find('{%s}grpSpPr' % NS_P)
    if grp_sp_pr is None:
        grp_sp_pr = grp_el.find('{%s}grpSpPr' % NS_A)
    if grp_sp_pr is None:
        return None
    xfrm = grp_sp_pr.find('{%s}xfrm' % NS_A)
    if xfrm is None:
        return None
    off = xfrm.find('{%s}off' % NS_A)
    ext = xfrm.find('{%s}ext' % NS_A)
    ch_off = xfrm.find('{%s}chOff' % NS_A)
    ch_ext = xfrm.find('{%s}chExt' % NS_A)
    if off is None or ext is None or ch_off is None or ch_ext is None:
        return None
    return (
        int(off.get('x', 0)), int(off.get('y', 0)),
        int(ext.get('cx', 0)), int(ext.get('cy', 0)),
        int(ch_off.get('x', 0)), int(ch_off.get('y', 0)),
        int(ch_ext.get('cx', 0)), int(ch_ext.get('cy', 0)),
    )


def _local_to_absolute(local_x, local_y, local_cx, local_cy, transform_stack):
    """Convert local coordinates to absolute slide coordinates through a stack of group transforms.

    Each entry in transform_stack is (off_x, off_y, ext_cx, ext_cy, chOff_x, chOff_y, chExt_cx, chExt_cy).
    """
    ax, ay, acx, acy = local_x, local_y, local_cx, local_cy
    # Apply transforms from innermost to outermost
    for (off_x, off_y, ext_cx, ext_cy, ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy) in reversed(transform_stack):
        if ch_ext_cx > 0 and ch_ext_cy > 0:
            sx = ext_cx / ch_ext_cx
            sy = ext_cy / ch_ext_cy
            ax = off_x + (ax - ch_off_x) * sx
            ay = off_y + (ay - ch_off_y) * sy
            acx = acx * sx
            acy = acy * sy
        # If chExt is 0, it's effectively identity (shouldn't happen in valid OOXML)
    return int(ax), int(ay), int(acx), int(acy)


def _walk_tree(parent, theme_colors, elements, depth, transform_stack=None):
    """Recursively walk sp_tree and classify elements."""
    if transform_stack is None:
        transform_stack = []

    for el in parent:
        tag = _get_tag(el)
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue

        name = _get_name(el)
        xf = _get_xfrm_vals(el)
        x, y, cx, cy = xf if xf else (0, 0, 0, 0)

        # Convert local coordinates to absolute slide coordinates
        if transform_stack:
            x, y, cx, cy = _local_to_absolute(x, y, cx, cy, transform_stack)
        fill_raw = _get_fill_color_raw(el)
        fill_hex = resolve_color(fill_raw, theme_colors)
        has_cg = _has_custom_geom(el)
        preset = _get_preset_geom(el)
        text = _get_text_content(el)
        has_text = bool(text.strip())
        child_count = _count_content_children(el) if tag == 'grpSp' else 0

        # --- Classification rules (A-H taxonomy, Phase 21) ---
        role = Role.DECORATOR  # default (H)

        if tag == 'cxnSp':
            role = Role.CONNECTOR  # F

        elif tag == 'pic':
            role = Role.IMAGE  # E: raster/linked media

        elif tag == 'grpSp':
            aspect = cx / cy if cy > 0 else 1.0
            # --- Geometry-first classification (Layer B → A) ---
            # D: Icon — small near-square group with pic child
            if (cx < 1500000 and cy < 1500000
                  and 0.6 < aspect < 1.67 and _has_pic_child(el)):
                role = Role.ICON
            # C: Callout — group with roundRect + text
            elif _group_has_roundrect(el) and _group_has_text(el):
                role = Role.CALLOUT
            # B: Unit — large group with custGeom sub-groups
            elif _group_has_custgeom_subgroups_deep(el):
                role = Role.UNIT
            elif _count_custgeom_sp(el) >= 3:
                role = Role.UNIT
            # G: Structural — group with connections or containing infographic shapes
            elif child_count >= 2 and cx > SLIDE_W * 0.3:
                role = Role.STRUCTURAL
            # --- Name-based fallback (Layer C → A, last resort) ---
            elif 'icon' in name.lower():
                role = Role.ICON
            elif _is_callout_by_name(name) and _group_has_text(el):
                role = Role.CALLOUT
            elif _is_connector_by_name(name):
                role = Role.CONNECTOR
            else:
                role = Role.DECORATOR

        elif tag == 'sp':
            area = cx * cy
            min_dim = min(cx, cy)
            aspect = cx / cy if cy > 0 else 1.0

            if has_cg:
                # --- Geometry-first classification (Layer B → A) ---
                # D: Icon — small near-square custGeom with no text
                if (cx < 600000 and cy < 600000
                      and 0.6 < aspect < 1.67 and not has_text):
                    role = Role.ICON
                # B: Unit — large custGeom shape
                elif area > 500000 * 500000 and min_dim > 200000:
                    role = Role.UNIT  # tentative, refined in pass 2
                elif cx < 400000 and cy < 400000:
                    role = Role.ICON if depth > 0 else Role.DECORATOR
                # --- Name-based fallback for ambiguous custGeom ---
                elif 'icon' in name.lower():
                    role = Role.ICON
                else:
                    role = Role.UNIT  # medium shapes still count
            elif preset in ('roundRect',) and has_text:
                role = Role.CALLOUT  # C
            elif has_text and cx < 600000 and cy < 400000 and len(text.strip()) <= 3:
                role = Role.ICON  # D: number markers are icon sub-type
            elif has_text and cx > SLIDE_W * 0.4 and y < SLIDE_H * 0.2:
                role = Role.TITLE  # A
            elif has_text and y < SLIDE_H * 0.2 and cx > SLIDE_W * 0.25:
                role = Role.SUBTITLE  # A
            elif has_text:
                role = Role.CALLOUT  # C: text labels are callout sub-type
            else:
                # G vs H: structural if it has connections or visual-frame-like preset
                if preset in ('rect', 'roundRect', 'snip1Rect') and not has_text:
                    role = Role.STRUCTURAL
                else:
                    role = Role.DECORATOR

        elements.append(ClassifiedElement(
            element=el, xml_tag=tag, name=name, role=role,
            stage_index=-1, x=x, y=y, cx=cx, cy=cy,
            fill_color=fill_hex, has_custom_geom=has_cg,
            has_preset_geom=preset, has_text=has_text,
            text_content=text, child_count=child_count, depth=depth,
        ))

        # Recurse into groups to classify children
        if tag == 'grpSp':
            grp_xf = _get_group_child_transform(el)
            child_stack = transform_stack + [grp_xf] if grp_xf else transform_stack
            _walk_tree(el, theme_colors, elements, depth + 1, child_stack)


def _group_has_roundrect(grp) -> bool:
    for child in grp.iter():
        pg = child.find('{%s}prstGeom' % NS_A)
        if pg is not None and pg.get('prst') == 'roundRect':
            return True
    return False


def _group_has_text(grp) -> bool:
    for child in grp.iter():
        if _get_tag(child) == 't' and child.text and child.text.strip():
            return True
    return False


def _group_has_custgeom_subgroups(grp) -> bool:
    """Check if group has sub-groups that contain custGeom shapes."""
    count = 0
    for child in grp:
        if _get_tag(child) == 'grpSp':
            for sub in child:
                if _get_tag(sub) == 'sp' and _has_custom_geom(sub):
                    count += 1
                    break
    return count >= 2


def _count_custgeom_sp(grp) -> int:
    """Count direct sp children with custGeom."""
    return sum(1 for c in grp
               if _get_tag(c) == 'sp' and _has_custom_geom(c))


def _is_callout_by_name(name: str) -> bool:
    """Check if element name indicates a callout (e.g. 'Stage 1 Callout Text')."""
    import re
    return bool(re.search(r'(?:callout|description|data)\s*(?:text)?',
                           name, re.IGNORECASE))


def _is_connector_by_name(name: str) -> bool:
    """Check if element name indicates a decorative connector group."""
    import re
    return bool(re.search(r'(?:decorative\s*)?connector', name, re.IGNORECASE))


def _group_has_custgeom_subgroups_deep(grp) -> bool:
    """Check if group has sub-groups that contain custGeom shapes at ANY depth."""
    count = 0
    for child in grp:
        if _get_tag(child) == 'grpSp':
            # Check descendants (not just direct children)
            for desc in child.iter():
                if _get_tag(desc) == 'sp' and _has_custom_geom(desc):
                    count += 1
                    break
    return count >= 2


def _identify_infographic_core(elements: List[ClassifiedElement]):
    """Refine INFOGRAPHIC_CORE classification using size/structure analysis.

    Downgrades custGeom shapes that are clearly icon decorations (small,
    inside icon groups at depth > 1) rather than actual infographic shapes.
    """
    # Find the infographic container group (largest INFOGRAPHIC_CORE group)
    core_groups = [e for e in elements
                   if e.role == Role.INFOGRAPHIC_CORE and e.xml_tag == 'grpSp']

    # Find icon groups to exclude their custGeom children from core
    icon_groups = [e for e in elements if e.role == Role.ICON_GROUP]
    icon_elements = set()
    for ig in icon_groups:
        for child in ig.element.iter():
            icon_elements.add(id(child))

    for e in elements:
        if e.role == Role.INFOGRAPHIC_CORE and e.xml_tag == 'sp':
            # If this sp is inside an icon group, downgrade it
            if id(e.element) in icon_elements:
                e.role = Role.FIXED
                continue
            # Very small custGeom at high depth = likely decoration/separator
            min_dim = min(e.cx, e.cy)
            if e.depth >= 3 and (min_dim < 300000 or (e.cx < 1200000 and e.cy < 1200000)):
                e.role = Role.FIXED


def _assign_stages_from_descriptor(elements: List[ClassifiedElement],
                                    descriptor) -> None:
    """Assign stage indices using authoritative descriptor unit positions.

    The descriptor's units[] list contains the bounding boxes of each stage
    as detected by layout_descriptor.learn(). We match each INFOGRAPHIC_CORE
    element to its closest unit by center-point proximity.
    """
    if not descriptor.units:
        return

    # Build unit center points from descriptor
    unit_centers = []
    for u in descriptor.units:
        unit_centers.append((u.x + u.cx // 2, u.y + u.cy // 2))

    # Assign INFOGRAPHIC_CORE grpSp/sp elements to nearest unit
    for e in elements:
        if e.role != Role.INFOGRAPHIC_CORE:
            continue
        if e.xml_tag not in ('grpSp', 'sp'):
            continue

        el_cx = e.x + e.cx // 2
        el_cy = e.y + e.cy // 2

        best_idx = -1
        best_dist = float('inf')
        for i, (ux, uy) in enumerate(unit_centers):
            dist = (el_cx - ux)**2 + (el_cy - uy)**2
            if dist < best_dist:
                best_dist = dist
                best_idx = i

        if best_idx >= 0:
            e.stage_index = best_idx

    # Reuse existing propagation/linking logic
    _propagate_stage_indices(elements)
    _reorder_stages_from_signals(elements)
    _link_elements_to_nearest_stage(elements)


def _assign_stage_indices(elements: List[ClassifiedElement]):
    """Assign stage indices based on layout analysis (heuristic fallback)."""
    import re

    # Find all INFOGRAPHIC_CORE groups — these define stages
    core_groups = [e for e in elements
                   if e.role == Role.INFOGRAPHIC_CORE and e.xml_tag == 'grpSp']

    if core_groups:
        if len(core_groups) == 1:
            # Single container group — look inside it for stage sub-groups
            container = core_groups[0]
            _assign_stages_from_container(container, elements)
        else:
            # Multiple core groups at same level — they ARE the stages
            # (virtual wrapper scenario, e.g. funnel1 with 4 sibling stage groups)
            positions = [(e.x + e.cx // 2, e.y + e.cy // 2) for e in core_groups]
            x_range = max(p[0] for p in positions) - min(p[0] for p in positions)
            y_range = max(p[1] for p in positions) - min(p[1] for p in positions)
            if x_range >= y_range:
                order = sorted(range(len(core_groups)), key=lambda i: positions[i][0])
            else:
                order = sorted(range(len(core_groups)), key=lambda i: positions[i][1])
            for stage_idx, item_idx in enumerate(order):
                core_groups[item_idx].stage_index = stage_idx
    else:
        # No container group — check for top-level custGeom shapes as stages
        core_shapes = [e for e in elements
                       if e.role == Role.INFOGRAPHIC_CORE and e.xml_tag == 'sp']
        if core_shapes:
            _assign_stages_from_shapes(core_shapes, elements)

    # --- Propagate stage indices to children ---
    # If a grpSp has a stage_index, all its descendant elements inherit it
    _propagate_stage_indices(elements)

    # --- Detect correct starting position and reorder stages ---
    # Must run BEFORE linking so that link targets use correct stage indices
    _reorder_stages_from_signals(elements)

    # --- Link unassigned callouts, markers, icons to nearest stage ---
    _link_elements_to_nearest_stage(elements)


def _assign_stages_from_container(container: ClassifiedElement,
                                  all_elements: List[ClassifiedElement]):
    """Assign stage indices from an infographic container group."""
    # Analyze the container's children to detect sub-groups or flat shapes
    child_els = []
    for child in container.element:
        tag = _get_tag(child)
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue
        xf = _get_xfrm_vals(child)
        if xf:
            child_els.append((child, tag, xf))

    if not child_els:
        return

    # Check if children are sub-groups (Pattern A) or flat shapes (Pattern B)
    sub_groups = [(c, t, xf) for c, t, xf in child_els if t == 'grpSp']
    flat_custgeom = [(c, t, xf) for c, t, xf in child_els
                     if t == 'sp' and _has_custom_geom(c)]

    if len(sub_groups) >= 2:
        # Pattern A: sub-groups are stages
        _assign_stages_by_position(sub_groups, container, all_elements)
    elif len(flat_custgeom) >= 3:
        # Pattern B: flat shapes — group by color then assign
        _assign_stages_by_color_groups(flat_custgeom, container, all_elements)


def _assign_stages_by_position(items, container, all_elements):
    """Assign stage indices by angular or positional ordering.

    For radial layouts, we sort by angle CW from top as a default ordering.
    The actual direction (CW vs CCW) is detected independently later using
    number markers and text content as ground truth signals.
    """
    # Compute centroid
    positions = [(xf[0] + xf[2] // 2, xf[1] + xf[3] // 2) for _, _, xf in items]
    cent_x = sum(p[0] for p in positions) // len(positions)
    cent_y = sum(p[1] for p in positions) // len(positions)

    # Check if radial (angular coverage > 180°)
    angles = [math.degrees(math.atan2(p[1] - cent_y, p[0] - cent_x))
              for p in positions]
    sorted_a = sorted(angles)
    max_gap = 0
    for i in range(len(sorted_a)):
        j = (i + 1) % len(sorted_a)
        gap = (sorted_a[j] - sorted_a[i]) % 360
        if gap == 0 and i != j:
            gap = 360
        max_gap = max(max_gap, gap)
    coverage = 360 - max_gap if max_gap < 360 else 0

    if coverage > 150:
        # Radial: sort by angle clockwise from top (-90°)
        angle_from_top = [(math.degrees(math.atan2(
            p[1] - cent_y, p[0] - cent_x)) + 90) % 360
            for p in positions]
        order = sorted(range(len(items)), key=lambda i: angle_from_top[i])
    else:
        # Linear: sort by primary axis
        x_range = max(p[0] for p in positions) - min(p[0] for p in positions)
        y_range = max(p[1] for p in positions) - min(p[1] for p in positions)
        if x_range >= y_range:
            order = sorted(range(len(items)), key=lambda i: positions[i][0])
        else:
            order = sorted(range(len(items)), key=lambda i: positions[i][1])

    # Assign stage indices
    container.stage_index = -1  # container itself is not a stage
    for stage_idx, item_idx in enumerate(order):
        el, tag, xf = items[item_idx]
        # Find the matching ClassifiedElement
        for ce in all_elements:
            if ce.element is el:
                ce.stage_index = stage_idx
                break


def _assign_stages_by_color_groups(items, container, all_elements):
    """Group flat custGeom shapes by color, assign stages per color group."""
    # Filter out decorative and icon shapes — they are not stages
    stage_items = []
    for el, tag, xf in items:
        name = _get_name(el).lower()
        if 'decorative' in name or 'icon' in name:
            continue
        stage_items.append((el, tag, xf))
    if not stage_items:
        stage_items = list(items)  # fallback: use all if filtering removes everything

    # Group by fill color
    color_groups = {}
    for el, tag, xf in stage_items:
        fill = _get_fill_color_raw(el)
        if fill not in color_groups:
            color_groups[fill] = []
        color_groups[fill].append((el, tag, xf))

    # Sort color groups by average angle (radial) or position (linear)
    positions_by_color = {}
    for color, group in color_groups.items():
        avg_x = sum(xf[0] + xf[2] // 2 for _, _, xf in group) // len(group)
        avg_y = sum(xf[1] + xf[3] // 2 for _, _, xf in group) // len(group)
        positions_by_color[color] = (avg_x, avg_y)

    # Compute centroid
    all_pos = list(positions_by_color.values())
    cent_x = sum(p[0] for p in all_pos) // len(all_pos)
    cent_y = sum(p[1] for p in all_pos) // len(all_pos)

    # Sort by angle from top (clockwise)
    sorted_colors = sorted(color_groups.keys(),
                           key=lambda c: (math.degrees(math.atan2(
                               positions_by_color[c][1] - cent_y,
                               positions_by_color[c][0] - cent_x
                           )) + 90) % 360)

    # Assign stage indices
    for stage_idx, color in enumerate(sorted_colors):
        for el, tag, xf in color_groups[color]:
            for ce in all_elements:
                if ce.element is el:
                    ce.stage_index = stage_idx
                    break


def _assign_stages_from_shapes(core_shapes, all_elements):
    """Assign stages from top-level custGeom shapes."""
    positions = [(e.x + e.cx // 2, e.y + e.cy // 2) for e in core_shapes]
    if not positions:
        return

    x_range = max(p[0] for p in positions) - min(p[0] for p in positions)
    y_range = max(p[1] for p in positions) - min(p[1] for p in positions)

    if x_range >= y_range:
        order = sorted(range(len(core_shapes)), key=lambda i: positions[i][0])
    else:
        order = sorted(range(len(core_shapes)), key=lambda i: positions[i][1])

    for stage_idx, item_idx in enumerate(order):
        core_shapes[item_idx].stage_index = stage_idx


def _propagate_stage_indices(elements: List[ClassifiedElement]):
    """Propagate stage indices from groups to their descendant elements."""
    # Collect staged groups
    staged_groups = [e for e in elements
                     if e.stage_index >= 0 and e.xml_tag == 'grpSp']

    # For each staged group, build set of descendant element objects
    for sg in staged_groups:
        descendant_els = set()
        for desc in sg.element.iter():
            descendant_els.add(id(desc))

        # Assign stage index to all elements that are descendants
        for e in elements:
            if e.stage_index < 0 and id(e.element) in descendant_els:
                e.stage_index = sg.stage_index


def _link_elements_to_nearest_stage(elements: List[ClassifiedElement]):
    """Link unassigned callouts, markers, icons, labels to nearest stage by proximity.

    Only links TOP-LEVEL elements (depth <= 1) since their coordinates are
    absolute slide positions. Nested elements get group-local coordinates
    which can't be compared across groups. After linking top-level elements,
    we propagate stage indices down to their children.
    """
    # Collect staged elements to compute per-stage centroids
    staged = [e for e in elements if e.stage_index >= 0]
    if not staged:
        return

    stage_count = max(e.stage_index for e in staged) + 1
    stage_centroids = {}
    for si in range(stage_count):
        si_els = [e for e in staged
                  if e.stage_index == si and e.role == Role.INFOGRAPHIC_CORE]
        if not si_els:
            si_els = [e for e in staged if e.stage_index == si]
        if si_els:
            cx = sum(e.x + e.cx // 2 for e in si_els) // len(si_els)
            cy = sum(e.y + e.cy // 2 for e in si_els) // len(si_els)
            stage_centroids[si] = (cx, cy)

    if not stage_centroids:
        return

    import re as _re

    # Only link TOP-LEVEL unassigned elements (depth 0) — their xfrm is absolute
    linkable_roles = {Role.CALLOUT_CARD, Role.CONNECTOR, Role.ICON_GROUP,
                      Role.NUMBER_MARKER, Role.STAGE_LABEL}

    # Strategy 0: Name-based linking — "Stage N ...", "Event N ...", "Step N ..." in name
    # Name-based is reliable regardless of depth (names are unique signals)
    for e in elements:
        if e.stage_index >= 0:
            continue
        m = _re.search(r'(?:Stage|Event|Step)\s*(\d+)', e.name, _re.IGNORECASE)
        if m:
            num = int(m.group(1))
            target = num - 1  # 1-based to 0-based
            if 0 <= target < stage_count:
                e.stage_index = target

    # Propagate from name-linked parent groups to children
    _propagate_stage_indices(elements)

    # Strategy 1: Content-based linking for callout groups containing number markers
    # If a group contains a "01"/"02" etc., map directly to that stage
    for e in elements:
        if e.stage_index >= 0 or e.depth > 0:
            continue
        if e.role != Role.CALLOUT_CARD or e.xml_tag != 'grpSp':
            continue

        # Search for a number marker inside this callout group
        for child_e in elements:
            if child_e.role == Role.NUMBER_MARKER and child_e.stage_index < 0:
                # Check if this marker is inside this callout group
                is_descendant = False
                for desc in e.element.iter():
                    if desc is child_e.element:
                        is_descendant = True
                        break
                if is_descendant:
                    m = _re.match(r'^0*(\d+)$', child_e.text_content.strip())
                    if m:
                        num = int(m.group(1))
                        target_stage = num - 1  # 1-based to 0-based
                        if 0 <= target_stage < stage_count:
                            e.stage_index = target_stage
                            break

    # Strategy 2: Color-based linking for icon groups matching stage palette
    for e in elements:
        if e.stage_index >= 0 or e.depth > 0:
            continue
        if e.role != Role.ICON_GROUP:
            continue
        # Check if any child shape's fill matches a stage's core color
        for child_e in elements:
            if child_e.fill_color and child_e.stage_index < 0:
                is_desc = False
                for desc in e.element.iter():
                    if desc is child_e.element:
                        is_desc = True
                        break
                if is_desc and child_e.fill_color:
                    # Find which stage uses this color
                    for si in range(stage_count):
                        si_core = [x for x in staged
                                   if x.stage_index == si
                                   and x.role == Role.INFOGRAPHIC_CORE
                                   and x.fill_color]
                        for sc in si_core:
                            if sc.fill_color == child_e.fill_color:
                                e.stage_index = si
                                break
                        if e.stage_index >= 0:
                            break
                if e.stage_index >= 0:
                    break

    # Strategy 3: Proximity-based for remaining unlinked elements
    for e in elements:
        if e.stage_index >= 0:
            continue
        if e.role not in linkable_roles:
            continue
        if e.depth > 0:
            continue  # skip nested elements; they'll get stage from parent

        ex = e.x + e.cx // 2
        ey = e.y + e.cy // 2

        best_si = -1
        best_dist = float('inf')
        for si, (sx, sy) in stage_centroids.items():
            dist = math.hypot(ex - sx, ey - sy)
            if dist < best_dist:
                best_dist = dist
                best_si = si

        if best_si >= 0:
            e.stage_index = best_si

    # Propagate from newly-linked parent groups to their children
    _propagate_stage_indices(elements)


def _reorder_stages_from_signals(elements: List[ClassifiedElement]):
    """Detect the correct stage 0 starting position using group names and number markers.

    Signals used (priority order):
    1. Group names: "Step 1", "Step 2" etc. — direct mapping
    2. Number markers: "01", "02" etc. — ordinal numbers indicate intended order
    3. OOXML element order in the source file — authoring order
    """
    import re

    staged = [e for e in elements if e.stage_index >= 0]
    if not staged:
        return
    stage_count = max(e.stage_index for e in staged) + 1
    if stage_count < 2:
        return

    # --- Signal 1: Group names with "Step N" / "Stage N" ---
    name_to_stage = {}  # intended_order -> current_stage_index
    for e in elements:
        if e.stage_index >= 0 and e.xml_tag == 'grpSp':
            m = re.search(r'(?:Step|Stage|Event)\s*(\d+)', e.name, re.IGNORECASE)
            if m:
                intended = int(m.group(1)) - 1  # 0-based
                if intended not in name_to_stage:
                    name_to_stage[intended] = e.stage_index

    if len(name_to_stage) >= stage_count:
        # Build remapping: current_stage_index -> intended_stage_index
        remap = {}
        for intended, current in name_to_stage.items():
            remap[current] = intended

        if remap and any(k != v for k, v in remap.items()):
            for e in elements:
                if e.stage_index >= 0 and e.stage_index in remap:
                    e.stage_index = remap[e.stage_index]
            return

    # --- Signal 2: Number markers (ordinal numbers like "01", "1") ---
    marker_to_stage = {}  # number_value -> current_stage_index
    for e in elements:
        if e.role == Role.NUMBER_MARKER and e.stage_index >= 0:
            txt = e.text_content.strip()
            m = re.match(r'^0*(\d+)$', txt)  # pure numbers: "01", "1", "001"
            if m:
                num = int(m.group(1))
                if num >= 1 and num not in marker_to_stage:
                    marker_to_stage[num] = e.stage_index

    if len(marker_to_stage) >= stage_count:
        remap = {}
        for num, current in marker_to_stage.items():
            intended = num - 1  # 1-based to 0-based
            remap[current] = intended

        if remap and any(k != v for k, v in remap.items()):
            for e in elements:
                if e.stage_index >= 0 and e.stage_index in remap:
                    e.stage_index = remap[e.stage_index]
            return

    # --- Signal 3: "Start" label near a stage — that stage becomes stage 0 ---
    start_stage = None
    for e in elements:
        if e.has_text and e.text_content.strip().lower() in ('start', 'begin'):
            # Find which stage is nearest to this label
            ex, ey = e.x + e.cx // 2, e.y + e.cy // 2
            best_si, best_dist = -1, float('inf')
            for si in range(stage_count):
                si_els = [x for x in elements
                          if x.stage_index == si and x.role == Role.INFOGRAPHIC_CORE]
                if si_els:
                    sc = max(si_els, key=lambda x: x.cx * x.cy)
                    dist = math.hypot(ex - (sc.x + sc.cx // 2),
                                      ey - (sc.y + sc.cy // 2))
                    if dist < best_dist:
                        best_dist = dist
                        best_si = si
            if best_si >= 0:
                start_stage = best_si
                break

    if start_stage is not None and start_stage != 0:
        # Rotate all stage indices so start_stage becomes 0
        for e in elements:
            if e.stage_index >= 0:
                e.stage_index = (e.stage_index - start_stage) % stage_count


# ---------------------------------------------------------------------------
# SlideMetadata computation
# ---------------------------------------------------------------------------

def compute_metadata(elements: List[ClassifiedElement],
                     descriptor=None) -> SlideMetadata:
    """Compute slide-level metadata from classified elements.

    If descriptor (LayoutDescriptor) is provided, layout_type, is_tapered,
    and template_class are derived from the descriptor's authoritative
    geometry instead of heuristic detection.
    """
    core_elements = [e for e in elements if e.role == Role.INFOGRAPHIC_CORE]
    staged = [e for e in elements if e.stage_index >= 0]
    connectors = [e for e in elements if e.role == Role.CONNECTOR]

    # Determine stage count from max stage_index
    stage_count = max((e.stage_index for e in staged), default=-1) + 1

    # Stage positions — use the largest INFOGRAPHIC_CORE element per stage
    # (more accurate than averaging all elements)
    stage_centers = {}
    for si in range(stage_count):
        si_core = [e for e in staged
                    if e.stage_index == si and e.role == Role.INFOGRAPHIC_CORE]
        if not si_core:
            si_core = [e for e in staged if e.stage_index == si]
        if si_core:
            best = max(si_core, key=lambda e: e.cx * e.cy)
            stage_centers[si] = (best.x + best.cx // 2, best.y + best.cy // 2)

    # Collect stage bounding boxes for overlap detection
    stage_boxes = {}
    for si in range(stage_count):
        si_core = [e for e in staged
                    if e.stage_index == si and e.role == Role.INFOGRAPHIC_CORE]
        if not si_core:
            si_core = [e for e in staged if e.stage_index == si]
        if si_core:
            best = max(si_core, key=lambda e: e.cx * e.cy)
            stage_boxes[si] = (best.x, best.y, best.cx, best.cy)

    # --- Layout type, taper, and classification ---
    if descriptor is not None:
        # Authoritative: derive from descriptor geometry
        layout_type, flow_dir_geometric, radial_center = \
            _layout_type_from_descriptor(descriptor)
        is_tapered = _is_tapered_from_descriptor(descriptor)
        template_class = _template_class_from_descriptor(
            descriptor, bool(connectors))
    else:
        # Heuristic fallback
        layout_type, flow_dir_geometric, radial_center = _detect_layout_type(
            stage_centers, stage_boxes)
        # Check if tapered (widths decrease)
        stage_widths = {}
        for e in staged:
            if e.stage_index not in stage_widths:
                stage_widths[e.stage_index] = 0
            stage_widths[e.stage_index] = max(stage_widths[e.stage_index], e.cx)
        widths = [stage_widths.get(i, 0) for i in range(stage_count)]
        is_tapered = len(widths) >= 3 and all(
            widths[i] >= widths[i + 1] for i in range(len(widths) - 1))
        template_class = _classify_template(layout_type, is_tapered,
                                             bool(connectors), stage_count)

    # --- Independent direction detection using text/number signals ---
    flow_dir = _detect_direction_from_content(elements, stage_centers,
                                               layout_type, radial_center)
    if not flow_dir:
        flow_dir = flow_dir_geometric  # fall back to geometric guess

    # Color palette — extract the most distinctive color per stage
    # Priority: INFOGRAPHIC_CORE sp > largest non-white/non-black sp
    palette = []
    skip_colors = {'#FFFFFF', '#000000', '#262626', '#ffffff', '#000000'}
    for i in range(stage_count):
        stage_els = [e for e in staged if e.stage_index == i and e.fill_color]
        if stage_els:
            # Try INFOGRAPHIC_CORE shapes with distinctive colors first
            core_fills = [e for e in stage_els
                          if e.role == Role.INFOGRAPHIC_CORE
                          and e.xml_tag == 'sp'
                          and e.fill_color.upper() not in {c.upper() for c in skip_colors}]
            if core_fills:
                best = max(core_fills, key=lambda e: e.cx * e.cy)
                palette.append(best.fill_color)
            else:
                # Fall back to any shape with a distinctive color
                distinctive = [e for e in stage_els
                               if e.fill_color.upper() not in {c.upper() for c in skip_colors}]
                if distinctive:
                    best = max(distinctive, key=lambda e: e.cx * e.cy)
                    palette.append(best.fill_color)
                else:
                    # Use whatever we have
                    best = max(stage_els, key=lambda e: e.cx * e.cy)
                    palette.append(best.fill_color)

    # --- Compute stage boundaries ---
    boundaries = _compute_stage_boundaries(
        stage_centers, stage_count, layout_type, flow_dir,
        radial_center, palette)

    # Max/min stages
    if layout_type == 'radial':
        max_stages = 12
        min_stages = 2
    elif layout_type in ('linear_h', 'grid'):
        max_stages = 10
        min_stages = 2
    elif layout_type == 'linear_v':
        max_stages = 8
        min_stages = 2
    else:
        max_stages = 8
        min_stages = 2

    return SlideMetadata(
        layout_type=layout_type,
        flow_direction=flow_dir,
        stage_count=stage_count,
        stage_order=list(range(stage_count)),
        max_stages=max_stages,
        min_stages=min_stages,
        template_class=template_class,
        has_connectors=bool(connectors),
        is_tapered=is_tapered,
        radial_center=radial_center,
        color_palette=palette,
        stage_boundaries=boundaries,
    )


def _detect_direction_from_content(
        elements: List[ClassifiedElement],
        stage_centers: Dict[int, Tuple[int, int]],
        layout_type: str,
        radial_center: Optional[Tuple[int, int]]) -> str:
    """Detect flow direction using number markers and text as independent signals.

    Instead of relying on the stage ordering we assigned (which is always CW),
    we look at actual number/text content near each stage to determine if
    the template intends CW or CCW (for radial) or L2R vs R2L (for linear).
    """
    import re

    # Strategy 1: Number markers — extract numeric value and position
    number_markers = [e for e in elements if e.role == Role.NUMBER_MARKER]
    numbered = []
    for nm in number_markers:
        txt = nm.text_content.strip()
        # Extract leading number: "01", "1", "1.", "Step 1" etc.
        m = re.search(r'(\d+)', txt)
        if m:
            num = int(m.group(1))
            cx = nm.x + nm.cx // 2
            cy = nm.y + nm.cy // 2
            numbered.append((num, cx, cy))

    # Strategy 2: Stage labels with ordinal numbers
    if len(numbered) < 2:
        for e in elements:
            if e.role == Role.STAGE_LABEL and e.has_text:
                txt = e.text_content.strip()
                m = re.search(r'(?:step|stage|phase|#)\s*(\d+)', txt, re.IGNORECASE)
                if not m:
                    m = re.search(r'^(\d+)\b', txt)
                if m:
                    num = int(m.group(1))
                    cx = e.x + e.cx // 2
                    cy = e.y + e.cy // 2
                    numbered.append((num, cx, cy))

    # Strategy 3: "Start" / "Finish" labels — indicates direction
    start_pos = None
    finish_pos = None
    for e in elements:
        if e.has_text:
            txt = e.text_content.strip().lower()
            if txt in ('start', 'begin', 'beginning'):
                start_pos = (e.x + e.cx // 2, e.y + e.cy // 2)
            elif txt in ('finish', 'end', 'ending', 'final'):
                finish_pos = (e.x + e.cx // 2, e.y + e.cy // 2)

    if start_pos and finish_pos and layout_type == 'radial' and radial_center:
        rc_x, rc_y = radial_center
        a_start = (math.degrees(math.atan2(
            start_pos[1] - rc_y, start_pos[0] - rc_x)) + 90) % 360
        a_finish = (math.degrees(math.atan2(
            finish_pos[1] - rc_y, finish_pos[0] - rc_x)) + 90) % 360
        # CW if finish is clockwise from start
        diff = (a_finish - a_start) % 360
        return 'CW' if diff < 180 else 'CCW'

    if len(numbered) < 2:
        return ''  # not enough signals

    # Sort by numeric value to get the intended order
    numbered.sort(key=lambda t: t[0])

    if layout_type == 'radial' and radial_center:
        rc_x, rc_y = radial_center
        # Compute angle from center for each numbered element
        angles_from_top = []
        for num, cx, cy in numbered:
            angle = (math.degrees(math.atan2(cy - rc_y, cx - rc_x)) + 90) % 360
            angles_from_top.append((num, angle))

        # Check if numbers increase with angle (CW) or decrease (CCW)
        # Compare consecutive numbered items
        cw_votes = 0
        ccw_votes = 0
        for i in range(len(angles_from_top) - 1):
            n1, a1 = angles_from_top[i]
            n2, a2 = angles_from_top[i + 1]
            # Angle difference going CW
            diff = (a2 - a1) % 360
            if diff < 180:
                cw_votes += 1  # next number is CW from previous
            else:
                ccw_votes += 1  # next number is CCW from previous

        if cw_votes > ccw_votes:
            return 'CW'
        elif ccw_votes > cw_votes:
            return 'CCW'
        return 'CW'  # tie = default CW

    elif layout_type == 'linear_h':
        # Check if numbers increase left-to-right or right-to-left
        if numbered[0][1] < numbered[-1][1]:
            return 'L2R'
        else:
            return 'R2L'

    elif layout_type == 'linear_v':
        if numbered[0][2] < numbered[-1][2]:
            return 'T2B'
        else:
            return 'B2T'

    return ''


def _compute_stage_boundaries(
        stage_centers: Dict[int, Tuple[int, int]],
        stage_count: int,
        layout_type: str,
        flow_dir: str,
        radial_center: Optional[Tuple[int, int]],
        palette: List[str]) -> List['StageBoundary']:
    """Compute start/end boundaries for each stage.

    For radial: angular extent (degrees from top, CW).
    For linear: positional extent (EMU along primary axis).
    """
    boundaries = []

    if stage_count < 1:
        return boundaries

    if layout_type == 'radial' and radial_center:
        rc_x, rc_y = radial_center
        # Compute angle from top for each stage center
        stage_angles = []  # (stage_idx, angle_from_top)
        for si in sorted(stage_centers.keys()):
            cx, cy = stage_centers[si]
            angle = (math.degrees(math.atan2(cy - rc_y, cx - rc_x)) + 90) % 360
            stage_angles.append((si, angle))

        # Sort by angle
        stage_angles.sort(key=lambda t: t[1])

        # Compute boundaries: midpoints between consecutive stage centers
        # form the stage boundaries
        n = len(stage_angles)
        for i in range(n):
            si, a_center = stage_angles[i]

            # Previous stage's angle
            prev_si, a_prev = stage_angles[(i - 1) % n]
            next_si, a_next = stage_angles[(i + 1) % n]

            # Boundary = midpoint between this and adjacent stages
            gap_before = (a_center - a_prev) % 360
            gap_after = (a_next - a_center) % 360

            a_start = (a_center - gap_before / 2) % 360
            a_end = (a_center + gap_after / 2) % 360

            color = palette[si] if si < len(palette) else ''
            boundaries.append(StageBoundary(
                stage_index=si,
                angle_start=round(a_start, 1),
                angle_end=round(a_end, 1),
                angle_center=round(a_center, 1),
                extent_start=0, extent_end=0,
                color=color,
            ))

        # Sort boundaries by stage_index for consistent output
        boundaries.sort(key=lambda b: b.stage_index)

    elif layout_type in ('linear_h', 'linear_v'):
        is_horizontal = layout_type == 'linear_h'
        # Sort stages along the primary axis
        sorted_stages = sorted(stage_centers.items(),
                                key=lambda t: t[1][0] if is_horizontal else t[1][1])

        for i, (si, pos) in enumerate(sorted_stages):
            primary = pos[0] if is_horizontal else pos[1]

            if i == 0:
                prev_primary = 0
            else:
                prev_pos = sorted_stages[i - 1][1]
                prev_primary = (prev_pos[0] if is_horizontal else prev_pos[1])

            if i == len(sorted_stages) - 1:
                next_primary = SLIDE_W if is_horizontal else SLIDE_H
            else:
                next_pos = sorted_stages[i + 1][1]
                next_primary = (next_pos[0] if is_horizontal else next_pos[1])

            ext_start = (prev_primary + primary) // 2 if i > 0 else 0
            ext_end = ((primary + next_primary) // 2
                       if i < len(sorted_stages) - 1
                       else (SLIDE_W if is_horizontal else SLIDE_H))

            color = palette[si] if si < len(palette) else ''
            boundaries.append(StageBoundary(
                stage_index=si,
                angle_start=0, angle_end=0, angle_center=0,
                extent_start=ext_start, extent_end=ext_end,
                color=color,
            ))

        boundaries.sort(key=lambda b: b.stage_index)

    return boundaries


def _verify_axis_from_descriptor(descriptor) -> str:
    """Verify descriptor axis by checking which sort order gives monotonic
    size progression.  When the descriptor's coordinate-space axis is wrong
    (e.g. opaque transforms), the axis that yields monotonic tapering in one
    dimension is the correct visual axis."""
    units = descriptor.units
    axis = descriptor.axis
    if axis == 'grid' or axis == 'radial' or len(units) < 3:
        return axis

    def _monotonicity(values):
        """Score 0-1: how monotonic is the sequence?
        Near-constant sequences (< 5 % range) score 0 so they don't
        dominate the comparison.  Requires at least 2 strict changes
        in the dominant direction to avoid false positives from step
        functions (e.g. two-row chevrons sorted by Y)."""
        if len(values) < 2:
            return 0.0
        if max(values) == 0 or max(values) / min(values) < 1.05:
            return 0.0  # too little variation to judge
        n = len(values) - 1
        strict_inc = sum(1 for a, b in zip(values, values[1:]) if b > a)
        strict_dec = sum(1 for a, b in zip(values, values[1:]) if b < a)
        if max(strict_inc, strict_dec) < 2:
            return 0.0  # single step change, not a real progression
        inc = sum(1 for a, b in zip(values, values[1:]) if b >= a)
        dec = sum(1 for a, b in zip(values, values[1:]) if b <= a)
        return max(inc, dec) / n

    by_x = sorted(units, key=lambda u: u.x)
    h_score = max(_monotonicity([u.cx for u in by_x]),
                  _monotonicity([u.cy for u in by_x]))

    by_y = sorted(units, key=lambda u: u.y)
    v_score = max(_monotonicity([u.cx for u in by_y]),
                  _monotonicity([u.cy for u in by_y]))

    if v_score > h_score + 0.1:
        return 'vertical'
    elif h_score > v_score + 0.1:
        return 'horizontal'
    return axis  # keep original when ambiguous


def _layout_type_from_descriptor(descriptor) -> Tuple[str, str, Optional[Tuple[int, int]]]:
    """Derive layout_type from descriptor axis, verified by monotonicity."""
    axis = _verify_axis_from_descriptor(descriptor)
    if axis == 'horizontal':
        return ('linear_h', 'L2R', None)
    elif axis == 'vertical':
        return ('linear_v', 'T2B', None)
    elif axis == 'grid':
        return ('grid', 'L2R', None)
    elif axis == 'radial':
        return ('radial', 'CW', None)
    return ('unknown', '', None)


def _is_tapered_from_descriptor(descriptor) -> bool:
    """Check actual unit sizes for significant monotonic tapering.
    Robust against alternating patterns (e.g. chevron ABABAB) that the
    progression fitter may misclassify as geometric."""
    units = descriptor.units
    if not units or len(units) < 3:
        return False

    def _has_monotonic_taper(values, min_ratio=1.20, min_mono=0.75):
        if not values or min(values) == 0:
            return False
        if max(values) / min(values) < min_ratio:
            return False
        n = len(values) - 1
        inc = sum(1 for a, b in zip(values, values[1:]) if b >= a)
        dec = sum(1 for a, b in zip(values, values[1:]) if b <= a)
        return max(inc, dec) / n >= min_mono

    # Try units sorted by both axes — the wrong axis won't give monotonic
    # size progression, so it naturally falls through.
    by_x = sorted(units, key=lambda u: u.x)
    by_y = sorted(units, key=lambda u: u.y)

    for sorted_units in (by_x, by_y):
        cxs = [u.cx for u in sorted_units]
        cys = [u.cy for u in sorted_units]
        if _has_monotonic_taper(cxs) or _has_monotonic_taper(cys):
            return True
    return False


def _template_class_from_descriptor(descriptor, has_connectors: bool = False) -> str:
    """Derive template class from descriptor geometry."""
    axis = _verify_axis_from_descriptor(descriptor)
    if axis == 'radial':
        return 'cycle'
    if axis == 'grid':
        return 'comparison'
    if _is_tapered_from_descriptor(descriptor):
        return 'funnel'
    if has_connectors:
        return 'timeline'
    return 'process'


def _detect_layout_type(stage_centers: Dict[int, Tuple[int, int]],
                        stage_boxes: Dict[int, Tuple[int, int, int, int]] = None) \
        -> Tuple[str, str, Optional[Tuple[int, int]]]:
    """Detect layout type from stage center positions.

    stage_boxes: optional dict {stage_idx: (x, y, cx, cy)} for overlap detection.
    """
    if len(stage_centers) < 2:
        return ('unknown', '', None)

    positions = [stage_centers[i] for i in sorted(stage_centers.keys())]
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]

    x_range = max(xs) - min(xs)
    y_range = max(ys) - min(ys)

    cent_x = sum(xs) // len(xs)
    cent_y = sum(ys) // len(ys)

    # Check radial: compute angular coverage
    angles = [math.degrees(math.atan2(p[1] - cent_y, p[0] - cent_x))
              for p in positions]
    sorted_a = sorted(angles)
    max_gap = 0
    for i in range(len(sorted_a)):
        j = (i + 1) % len(sorted_a)
        gap = (sorted_a[j] - sorted_a[i]) % 360
        if gap == 0 and i != j:
            gap = 360
        max_gap = max(max_gap, gap)
    coverage = 360 - max_gap

    if coverage > 200:
        # Guard: if stages have very similar aspect ratios AND the center
        # spread is small relative to stage size, this is a stacked linear
        # layout (e.g. funnel) where X offsets create false angular spread.
        # True radials have stages arranged around a ring with centers well
        # separated relative to their size, or stages with varied aspect ratios
        # (e.g. alternating tall/wide cards in a circular arrangement).
        has_heavy_overlap = False
        if stage_boxes and len(stage_boxes) >= 2:
            aspects = []
            avg_size = 0
            for bx, by, bcx, bcy in stage_boxes.values():
                aspects.append(bcx / max(bcy, 1))
                avg_size += (bcx + bcy) / 2
            avg_size /= len(stage_boxes)
            # Check aspect ratio consistency — all similar = likely stacked
            min_asp = min(aspects)
            max_asp = max(aspects)
            aspect_variation = max_asp / max(min_asp, 0.01)
            # Check center spread relative to average stage size
            spread = math.sqrt(x_range**2 + y_range**2)
            spread_ratio = spread / max(avg_size, 1)
            # Stacked linear: uniform aspect + small spread relative to size
            if aspect_variation < 2.0 and spread_ratio < 1.5:
                has_heavy_overlap = True

        if not has_heavy_overlap:
            # Check clockwise vs CCW: are stages ordered CW from top?
            angles_from_top = [(a + 90) % 360 for a in angles]
            is_cw = all(angles_from_top[i] <= angles_from_top[i + 1]
                         for i in range(len(angles_from_top) - 1))
            return ('radial', 'CW' if is_cw else 'CCW', (cent_x, cent_y))

    # Linear vs grid
    # When aspect ratio is close to 1, check if stages overlap heavily along
    # one axis — that indicates a tapered linear layout (funnel) where each
    # stage is offset diagonally. Use the overlap axis to determine orientation.
    if x_range > y_range * 1.5:
        direction = 'L2R' if xs[0] < xs[-1] else 'R2L'
        return ('linear_h', direction, None)
    elif y_range > x_range * 1.5:
        direction = 'T2B' if ys[0] < ys[-1] else 'B2T'
        return ('linear_v', direction, None)
    elif stage_boxes and len(stage_boxes) >= 2:
        # Ambiguous aspect — check overlap pattern to break tie
        sorted_stages = sorted(stage_boxes.keys())
        x_overlaps = []
        y_overlaps = []
        for i in range(len(sorted_stages)):
            for j in range(i + 1, len(sorted_stages)):
                bx1, by1, bcx1, bcy1 = stage_boxes[sorted_stages[i]]
                bx2, by2, bcx2, bcy2 = stage_boxes[sorted_stages[j]]
                x_ov = max(0, min(bx1 + bcx1, bx2 + bcx2) - max(bx1, bx2))
                y_ov = max(0, min(by1 + bcy1, by2 + bcy2) - max(by1, by2))
                min_w = min(bcx1, bcx2)
                min_h = min(bcy1, bcy2)
                x_overlaps.append(x_ov / min_w if min_w > 0 else 0)
                y_overlaps.append(y_ov / min_h if min_h > 0 else 0)
        avg_x_ov = sum(x_overlaps) / len(x_overlaps) if x_overlaps else 0
        avg_y_ov = sum(y_overlaps) / len(y_overlaps) if y_overlaps else 0
        # Heavy X overlap → stages stacked vertically (funnel/linear_v)
        # Heavy Y overlap → stages stacked horizontally (linear_h)
        if avg_x_ov > 0.3 or avg_y_ov > 0.3:
            if avg_x_ov > avg_y_ov:
                direction = 'T2B' if ys[0] < ys[-1] else 'B2T'
                return ('linear_v', direction, None)
            else:
                direction = 'L2R' if xs[0] < xs[-1] else 'R2L'
                return ('linear_h', direction, None)
        return ('grid', 'L2R', None)
    else:
        return ('grid', 'L2R', None)


def _classify_template(layout_type, is_tapered, has_connectors, stage_count) -> str:
    """Classify template into a semantic category."""
    if is_tapered:
        return 'funnel'
    if layout_type == 'radial':
        return 'cycle'
    if has_connectors:
        return 'timeline'
    if layout_type == 'linear_h':
        return 'process'
    if layout_type == 'linear_v':
        return 'process'
    if layout_type == 'grid':
        return 'comparison'
    return 'process'


# ---------------------------------------------------------------------------
# SVG Export
# ---------------------------------------------------------------------------

# Role colors for annotation
ROLE_COLORS = {
    Role.INFOGRAPHIC_CORE: '#E74C3C',
    Role.CALLOUT_CARD: '#3498DB',
    Role.CONNECTOR: '#E67E22',
    Role.ICON_GROUP: '#2ECC71',
    Role.NUMBER_MARKER: '#9B59B6',
    Role.SLIDE_TITLE: '#1ABC9C',
    Role.STAGE_LABEL: '#F39C12',
    Role.FIXED: '#95A5A6',
}

ROLE_LABELS = {
    Role.INFOGRAPHIC_CORE: 'Core',
    Role.CALLOUT_CARD: 'Callout',
    Role.CONNECTOR: 'Connector',
    Role.ICON_GROUP: 'Icon',
    Role.NUMBER_MARKER: 'Number',
    Role.SLIDE_TITLE: 'Title',
    Role.STAGE_LABEL: 'Label',
    Role.FIXED: 'Fixed',
}


def export_svg(elements: List[ClassifiedElement], metadata: SlideMetadata,
               theme_colors: Dict[str, str], pptx_path: str,
               output_path: str):
    """Export an annotated SVG showing what was learned."""
    # SVG viewport — scale EMU to reasonable pixel size
    # Slide is 12192000 x 6858000 EMU. Map to ~1200 x 675 px.
    svg_w = 1200
    svg_h = 675
    margin = 30  # margin for annotations
    panel_w = 280  # right panel width for metadata
    draw_w = svg_w - panel_w - margin * 2
    draw_h = svg_h - margin * 2

    scale_x = draw_w / SLIDE_W
    scale_y = draw_h / SLIDE_H
    scale = min(scale_x, scale_y)

    # Center the slide in the drawing area
    off_x = margin + (draw_w - SLIDE_W * scale) / 2
    off_y = margin + (draw_h - SLIDE_H * scale) / 2

    def emu_to_svg(ex, ey):
        return (off_x + ex * scale, off_y + ey * scale)

    lines = []
    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" '
                 f'width="{svg_w}" height="{svg_h}" '
                 f'viewBox="0 0 {svg_w} {svg_h}" '
                 f'style="background:#F8F9FA; font-family:Segoe UI,Arial,sans-serif;">')

    # Background slide rectangle
    sx, sy = emu_to_svg(0, 0)
    sw = SLIDE_W * scale
    sh = SLIDE_H * scale
    lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" '
                 f'height="{sh:.1f}" fill="white" stroke="#DDD" stroke-width="1"/>')

    # --- Render stage boundary indicators ---
    if metadata.layout_type == 'radial' and metadata.radial_center and metadata.stage_boundaries:
        rc_x, rc_y = metadata.radial_center
        rc_sx, rc_sy = emu_to_svg(rc_x, rc_y)
        # Draw boundary lines from center outward
        boundary_radius = min(SLIDE_W, SLIDE_H) * 0.42 * scale  # visual radius
        for sb in metadata.stage_boundaries:
            # Draw start boundary line
            a_rad = math.radians(sb.angle_start - 90)  # convert from "from top" to math angle
            bx = rc_sx + math.cos(a_rad) * boundary_radius
            by = rc_sy + math.sin(a_rad) * boundary_radius
            lines.append(f'  <line x1="{rc_sx:.1f}" y1="{rc_sy:.1f}" '
                         f'x2="{bx:.1f}" y2="{by:.1f}" '
                         f'stroke="#FFF" stroke-width="0.5" opacity="0.3" '
                         f'stroke-dasharray="3,3"/>')

            # Draw stage number at the center angle, just outside the infographic
            ca_rad = math.radians(sb.angle_center - 90)
            label_r = boundary_radius * 1.08
            lx = rc_sx + math.cos(ca_rad) * label_r
            ly = rc_sy + math.sin(ca_rad) * label_r
            color = sb.color if sb.color else '#888'
            lines.append(f'  <circle cx="{lx:.1f}" cy="{ly:.1f}" r="8" '
                         f'fill="{color}" stroke="#FFF" stroke-width="1" opacity="0.9"/>')
            lines.append(f'  <text x="{lx:.1f}" y="{ly + 3:.1f}" '
                         f'text-anchor="middle" font-size="8" '
                         f'fill="#FFF" font-weight="700">{sb.stage_index + 1}</text>')

        # Draw direction arrow arc
        if len(metadata.stage_boundaries) >= 2:
            arrow_r = boundary_radius * 1.18
            # Draw a small arc arrow indicating CW or CCW
            sb0 = metadata.stage_boundaries[0]
            a0 = sb0.angle_center - 90  # to math degrees
            if metadata.flow_direction == 'CW':
                a_arc_start = a0
                a_arc_end = a0 + 60
            else:
                a_arc_start = a0
                a_arc_end = a0 - 60
            # SVG arc
            sx_arc = rc_sx + math.cos(math.radians(a_arc_start)) * arrow_r
            sy_arc = rc_sy + math.sin(math.radians(a_arc_start)) * arrow_r
            ex_arc = rc_sx + math.cos(math.radians(a_arc_end)) * arrow_r
            ey_arc = rc_sy + math.sin(math.radians(a_arc_end)) * arrow_r
            sweep = 1 if metadata.flow_direction == 'CW' else 0
            lines.append(f'  <path d="M {sx_arc:.1f} {sy_arc:.1f} '
                         f'A {arrow_r:.1f} {arrow_r:.1f} 0 0 {sweep} '
                         f'{ex_arc:.1f} {ey_arc:.1f}" '
                         f'fill="none" stroke="#E74C3C" stroke-width="2" '
                         f'marker-end="url(#arrowhead)" opacity="0.8"/>')
            # Arrow marker definition
            lines.insert(1, '  <defs><marker id="arrowhead" markerWidth="8" '
                         'markerHeight="6" refX="7" refY="3" orient="auto">'
                         '<polygon points="0 0, 8 3, 0 6" fill="#E74C3C"/>'
                         '</marker></defs>')

    elif metadata.layout_type in ('linear_h', 'linear_v') and metadata.stage_boundaries:
        # Draw stage boundary dividers
        is_h = metadata.layout_type == 'linear_h'
        for sb in metadata.stage_boundaries:
            color = sb.color if sb.color else '#888'
            if is_h:
                bx, _ = emu_to_svg(sb.extent_start, 0)
                ex, _ = emu_to_svg(sb.extent_end, 0)
                _, y_top = emu_to_svg(0, 0)
                _, y_bot = emu_to_svg(0, SLIDE_H)
                # Start boundary line
                lines.append(f'  <line x1="{bx:.1f}" y1="{y_top:.1f}" '
                             f'x2="{bx:.1f}" y2="{y_bot:.1f}" '
                             f'stroke="#FFF" stroke-width="0.5" opacity="0.3" '
                             f'stroke-dasharray="3,3"/>')
                # Stage number label
                mid_x = (bx + ex) / 2
                lines.append(f'  <circle cx="{mid_x:.1f}" cy="{y_top - 10:.1f}" r="8" '
                             f'fill="{color}" stroke="#FFF" stroke-width="1" opacity="0.9"/>')
                lines.append(f'  <text x="{mid_x:.1f}" y="{y_top - 7:.1f}" '
                             f'text-anchor="middle" font-size="8" '
                             f'fill="#FFF" font-weight="700">{sb.stage_index + 1}</text>')
            else:
                _, by = emu_to_svg(0, sb.extent_start)
                _, ey = emu_to_svg(0, sb.extent_end)
                x_left, _ = emu_to_svg(0, 0)
                x_right, _ = emu_to_svg(SLIDE_W, 0)
                lines.append(f'  <line x1="{x_left:.1f}" y1="{by:.1f}" '
                             f'x2="{x_right:.1f}" y2="{by:.1f}" '
                             f'stroke="#FFF" stroke-width="0.5" opacity="0.3" '
                             f'stroke-dasharray="3,3"/>')
                mid_y = (by + ey) / 2
                lines.append(f'  <circle cx="{x_left - 10:.1f}" cy="{mid_y:.1f}" r="8" '
                             f'fill="{color}" stroke="#FFF" stroke-width="1" opacity="0.9"/>')
                lines.append(f'  <text x="{x_left - 10:.1f}" y="{mid_y + 3:.1f}" '
                             f'text-anchor="middle" font-size="8" '
                             f'fill="#FFF" font-weight="700">{sb.stage_index + 1}</text>')

    # --- Determine which elements to render ---
    # Rule: render shapes that give the clearest visual representation
    # 1. custGeom sp with INFOGRAPHIC_CORE role — always render (the actual shapes)
    # 2. Depth-0 elements with non-FIXED roles — render as outlines/rects
    # 3. Depth-0 FIXED grpSp — skip (these are wrapper groups that just clutter)
    # 4. Skip all deeply nested children (they overlap parents)
    renderable = set()
    annotatable = set()  # elements that get a text label

    for i, ce in enumerate(elements):
        # Always render INFOGRAPHIC_CORE custGeom shapes (the actual shapes)
        if ce.role == Role.INFOGRAPHIC_CORE and ce.has_custom_geom:
            renderable.add(i)
            continue

        # Render depth-0 elements with meaningful roles
        if ce.depth == 0:
            if ce.role == Role.FIXED and ce.xml_tag == 'grpSp':
                continue  # skip wrapper groups
            if ce.role == Role.FIXED and not ce.fill_color and not ce.has_text:
                continue  # skip invisible fixed elements
            renderable.add(i)
            # Annotate only role-significant depth-0 elements
            if ce.role not in (Role.FIXED,):
                annotatable.add(i)
            continue

        # Render depth-1+ elements that are stage containers, callouts, or icons
        if ce.depth >= 1 and ce.role in (Role.CALLOUT_CARD, Role.CONNECTOR,
                                          Role.ICON_GROUP, Role.NUMBER_MARKER):
            renderable.add(i)
            annotatable.add(i)
            continue

        # Render depth-1 custGeom children of infographic groups (icons, decorative)
        if ce.depth >= 1 and ce.has_custom_geom and ce.role == Role.INFOGRAPHIC_CORE:
            renderable.add(i)

    # For each stage, pick one representative element for the stage label
    stage_label_placed = set()  # stage_index -> True if label placed

    # --- Render elements ---
    # Sort renderable elements by position so annotations appear in visual order
    render_order = sorted(
        [i for i in renderable if elements[i].cx >= 1000 and elements[i].cy >= 1000],
        key=lambda i: (elements[i].y, elements[i].x)
    )

    for i in render_order:
        ce = elements[i]

        sx, sy = emu_to_svg(ce.x, ce.y)
        sw = ce.cx * scale
        sh = ce.cy * scale
        role_color = ROLE_COLORS.get(ce.role, '#888')

        if ce.xml_tag == 'cxnSp':
            x1, y1 = emu_to_svg(ce.x, ce.y + ce.cy // 2)
            x2, y2 = emu_to_svg(ce.x + ce.cx, ce.y + ce.cy // 2)
            lines.append(f'  <line x1="{x1:.1f}" y1="{y1:.1f}" '
                         f'x2="{x2:.1f}" y2="{y2:.1f}" '
                         f'stroke="{role_color}" stroke-width="2" '
                         f'stroke-dasharray="4,2" opacity="0.8"/>')
        elif ce.has_custom_geom:
            d = _get_custgeom_path_d(ce.element, x_off=off_x, y_off=off_y,
                                      scale_x=scale, scale_y=scale,
                                      abs_x=ce.x, abs_y=ce.y,
                                      abs_cx=ce.cx, abs_cy=ce.cy)
            if d:
                fill = ce.fill_color if ce.fill_color else '#CCC'
                lines.append(f'  <path d="{d}" fill="{fill}" '
                             f'stroke="{role_color}" stroke-width="1" '
                             f'opacity="0.85"/>')
            else:
                fill = ce.fill_color if ce.fill_color else '#EEE'
                lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" '
                             f'width="{sw:.1f}" height="{sh:.1f}" '
                             f'fill="{fill}" stroke="{role_color}" '
                             f'stroke-width="1" opacity="0.7" rx="3"/>')
        elif ce.has_preset_geom == 'roundRect':
            fill = ce.fill_color if ce.fill_color else '#F5F5F5'
            r = min(sw, sh) * 0.15
            lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" '
                         f'width="{sw:.1f}" height="{sh:.1f}" '
                         f'fill="{fill}" stroke="{role_color}" '
                         f'stroke-width="1.5" opacity="0.7" rx="{r:.1f}"/>')
        elif ce.xml_tag == 'grpSp':
            lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" '
                         f'width="{sw:.1f}" height="{sh:.1f}" '
                         f'fill="none" stroke="{role_color}" '
                         f'stroke-width="1" stroke-dasharray="6,3" '
                         f'opacity="0.5"/>')
        elif ce.xml_tag == 'pic':
            lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" '
                         f'width="{sw:.1f}" height="{sh:.1f}" '
                         f'fill="#E8E8E8" stroke="{role_color}" '
                         f'stroke-width="1" opacity="0.5"/>')
        else:
            fill = ce.fill_color if ce.fill_color else 'none'
            lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" '
                         f'width="{sw:.1f}" height="{sh:.1f}" '
                         f'fill="{fill}" stroke="{role_color}" '
                         f'stroke-width="1" opacity="0.6" rx="2"/>')

        # Show text content for text-bearing elements
        if ce.has_text and sw > 25 and sh > 10 and ce.depth == 0:
            txt = ce.text_content[:20]
            tx = sx + sw / 2
            ty = sy + sh / 2 + 3
            font_size = max(6, min(10, sw / 10))
            lines.append(f'  <text x="{tx:.1f}" y="{ty:.1f}" '
                         f'text-anchor="middle" font-size="{font_size:.0f}" '
                         f'fill="#333" opacity="0.9">{_svg_escape(txt)}</text>')

    # --- Annotation labels — only for annotatable elements, one per stage ---
    anno_order = sorted(
        [i for i in annotatable if elements[i].cx >= 1000 and elements[i].cy >= 1000],
        key=lambda i: (elements[i].y, elements[i].x)
    )
    for i in anno_order:
        ce = elements[i]

        sx, sy = emu_to_svg(ce.x, ce.y)
        sw = ce.cx * scale
        sh = ce.cy * scale
        role_color = ROLE_COLORS.get(ce.role, '#888')

        # Build label
        role_label = ROLE_LABELS.get(ce.role, '?')
        if ce.stage_index >= 0:
            label = f'{role_label} / S{ce.stage_index + 1}'
        else:
            label = role_label

        # Place label above the element
        lx = sx + sw / 2
        ly = sy - 6
        if ly < margin + 5:
            ly = sy + sh + 12

        lines.append(f'  <text x="{lx:.1f}" y="{ly:.1f}" '
                     f'text-anchor="middle" font-size="7" '
                     f'fill="{role_color}" font-weight="600" '
                     f'opacity="0.9">{_svg_escape(label)}</text>')

    # --- Right panel: metadata ---
    px = svg_w - panel_w + 10
    py = 20

    lines.append(f'  <rect x="{svg_w - panel_w}" y="0" width="{panel_w}" '
                 f'height="{svg_h}" fill="#2C3E50" opacity="0.95"/>')

    def _panel_text(text, y, size=11, color='#ECF0F1', bold=False):
        weight = 'font-weight="700"' if bold else ''
        lines.append(f'  <text x="{px}" y="{y}" font-size="{size}" '
                     f'fill="{color}" {weight}>{_svg_escape(text)}</text>')
        return y + size + 4

    py = _panel_text(Path(pptx_path).name, py + 15, size=13, bold=True,
                     color='#FFFFFF')
    py = _panel_text('', py, size=4)  # spacer

    py = _panel_text('METADATA', py + 5, size=9, color='#3498DB', bold=True)
    py = _panel_text(f'Layout: {metadata.layout_type}', py + 2, size=10)
    py = _panel_text(f'Flow: {metadata.flow_direction}', py, size=10)
    py = _panel_text(f'Template: {metadata.template_class}', py, size=10)
    py = _panel_text(f'Stages: {metadata.stage_count} '
                     f'(min {metadata.min_stages}, max {metadata.max_stages})',
                     py, size=10)
    py = _panel_text(f'Connectors: {"Yes" if metadata.has_connectors else "No"}',
                     py, size=10)
    py = _panel_text(f'Tapered: {"Yes" if metadata.is_tapered else "No"}',
                     py, size=10)
    if metadata.radial_center:
        cx_in = metadata.radial_center[0] / EMU_PER_INCH
        cy_in = metadata.radial_center[1] / EMU_PER_INCH
        py = _panel_text(f'Radial center: ({cx_in:.2f}", {cy_in:.2f}")',
                         py, size=10)

    # Stage boundaries
    py = _panel_text('', py + 5, size=4)
    py = _panel_text('STAGE BOUNDARIES', py + 5, size=9, color='#3498DB', bold=True)
    for sb in metadata.stage_boundaries:
        color = sb.color if sb.color else '#888'
        cx_swatch = px
        cy_swatch = py + 2
        lines.append(f'  <rect x="{cx_swatch}" y="{cy_swatch}" '
                     f'width="12" height="10" fill="{color}" '
                     f'stroke="#555" stroke-width="0.5" rx="1"/>')
        if metadata.layout_type == 'radial':
            label = (f'Stage {sb.stage_index + 1}: '
                     f'{sb.angle_start:.0f}\u00b0\u2192{sb.angle_end:.0f}\u00b0 '
                     f'(c={sb.angle_center:.0f}\u00b0)')
        else:
            s_in = sb.extent_start / EMU_PER_INCH
            e_in = sb.extent_end / EMU_PER_INCH
            label = f'Stage {sb.stage_index + 1}: {s_in:.1f}"\u2192{e_in:.1f}"'
        lines.append(f'  <text x="{cx_swatch + 16}" y="{cy_swatch + 9}" '
                     f'font-size="8" fill="#ECF0F1">{_svg_escape(label)}</text>')
        py += 14

    # Color palette
    py = _panel_text('', py + 5, size=4)
    py = _panel_text('COLOR PALETTE', py + 5, size=9, color='#3498DB', bold=True)
    for i, color in enumerate(metadata.color_palette):
        cx_swatch = px
        cy_swatch = py + 2
        lines.append(f'  <rect x="{cx_swatch}" y="{cy_swatch}" '
                     f'width="16" height="12" fill="{color}" '
                     f'stroke="#555" stroke-width="0.5" rx="2"/>')
        lines.append(f'  <text x="{cx_swatch + 22}" y="{cy_swatch + 10}" '
                     f'font-size="9" fill="#ECF0F1">Stage {i + 1}: {color}</text>')
        py += 18

    # Element counts by role
    py = _panel_text('', py + 5, size=4)
    py = _panel_text('ELEMENT CLASSIFICATION', py + 5, size=9,
                     color='#3498DB', bold=True)
    role_counts = {}
    for e in elements:
        role_counts[e.role] = role_counts.get(e.role, 0) + 1
    for role_name, count in sorted(role_counts.items(), key=lambda x: -x[1]):
        color = ROLE_COLORS.get(role_name, '#888')
        cx_dot = px
        cy_dot = py + 2
        lines.append(f'  <rect x="{cx_dot}" y="{cy_dot}" '
                     f'width="10" height="10" fill="{color}" rx="2"/>')
        label = ROLE_LABELS.get(role_name, role_name)
        lines.append(f'  <text x="{cx_dot + 16}" y="{cy_dot + 9}" '
                     f'font-size="9" fill="#ECF0F1">'
                     f'{label}: {count}</text>')
        py += 16

    # Legend
    py = _panel_text('', py + 10, size=4)
    py = _panel_text('LEGEND', py + 5, size=9, color='#3498DB', bold=True)
    for role, color in ROLE_COLORS.items():
        label = ROLE_LABELS.get(role, role)
        cx_dot = px
        cy_dot = py + 2
        lines.append(f'  <rect x="{cx_dot}" y="{cy_dot}" '
                     f'width="10" height="10" fill="{color}" rx="2"/>')
        lines.append(f'  <text x="{cx_dot + 16}" y="{cy_dot + 9}" '
                     f'font-size="8" fill="#BDC3C7">{label}</text>')
        py += 14

    lines.append('</svg>')

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f'SVG exported: {output_path}')


def _svg_escape(text: str) -> str:
    """Escape text for SVG XML content."""
    return (text.replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def analyze_slide(pptx_path: str, slide_idx: int = 0,
                  output_svg: str = None, verbose: bool = False):
    """Full analysis pipeline: classify + metadata + SVG."""
    prs = Presentation(pptx_path)
    slide = prs.slides[slide_idx]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    theme_colors = extract_theme_colors(prs)
    if verbose:
        print(f'Theme colors: {theme_colors}')

    print(f'\nAnalyzing: {pptx_path} (slide {slide_idx + 1})')
    print('=' * 60)

    elements = classify_elements(sp_tree, theme_colors, verbose=verbose)

    metadata = compute_metadata(elements)
    print(f'\nSlide Metadata:')
    print(f'  Layout: {metadata.layout_type} ({metadata.flow_direction})')
    print(f'  Template class: {metadata.template_class}')
    print(f'  Stages: {metadata.stage_count} (min={metadata.min_stages}, max={metadata.max_stages})')
    print(f'  Connectors: {metadata.has_connectors}')
    print(f'  Tapered: {metadata.is_tapered}')
    print(f'  Color palette: {metadata.color_palette}')
    if metadata.radial_center:
        print(f'  Radial center: ({metadata.radial_center[0]:,}, {metadata.radial_center[1]:,})')

    if output_svg is None:
        output_svg = str(Path(pptx_path).with_suffix('.analyzed.svg'))

    export_svg(elements, metadata, theme_colors, pptx_path, output_svg)

    return elements, metadata


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Slide Analyzer + SVG Visualizer')
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=0, help='Slide index (0-based)')
    parser.add_argument('--output', '-o', help='Output SVG path')
    parser.add_argument('--verbose', '-v', action='store_true')
    args = parser.parse_args()

    analyze_slide(args.pptx, args.slide, args.output, args.verbose)
