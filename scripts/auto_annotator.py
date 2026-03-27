#!/usr/bin/env python3
"""
Auto-Annotator — Analyze PPTX structure and suggest semantic names for shapes.

Uses slide_analyzer's classification engine + layout_descriptor's repeating
structure detection to auto-generate naming-convention-compliant shape names.

Usage:
    from auto_annotator import auto_annotate, apply_annotations
    result = auto_annotate('template.pptx')
    apply_annotations('template.pptx', result['annotations'], 'annotated.pptx')
"""

import json
import math
import os
import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from lxml import etree
from pptx import Presentation

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).parent))

from slide_analyzer import (
    NS_A, NS_P, SLIDE_W, SLIDE_H,
    Role, ClassifiedElement, SlideMetadata,
    classify_elements, compute_metadata, extract_theme_colors,
    _get_tag, _get_name, _get_xfrm_vals, _has_custom_geom,
    _get_preset_geom, _get_text_content, _get_custgeom_path_d,
    _svg_escape, resolve_color, ROLE_COLORS,
)
from layout_descriptor import find_repeating_structure, learn as ld_learn

# OOXML namespaces (for sp_tree lookup)
NS = {
    'a': NS_A,
    'p': NS_P,
}

# ---------------------------------------------------------------------------
# Slide-to-PNG rendering via PowerPoint COM
# ---------------------------------------------------------------------------

def render_slide_to_png(pptx_path: str, output_png: str,
                        slide_index: int = 0,
                        width_px: int = 1920):
    """Render a PPTX slide to PNG using PowerPoint COM automation.

    Returns (success: bool, shape_positions: dict).
    shape_positions maps shape_id (str) → (x, y, cx, cy) in EMU,
    giving the ACTUAL rendered position of every shape as PowerPoint sees it.
    """
    try:
        import win32com.client
        import pythoncom
    except ImportError:
        return False, {}

    abs_pptx = str(Path(pptx_path).resolve())
    abs_png = str(Path(output_png).resolve())

    # Ensure output directory exists
    os.makedirs(os.path.dirname(abs_png) or '.', exist_ok=True)

    # 1 point = 12700 EMU
    PT_TO_EMU = 12700

    def _collect_shape_positions(shapes):
        """Recursively collect shape positions in EMU (absolute slide coords).

        PowerPoint COM gives GroupItems positions in absolute slide coordinates
        (not relative to group), so no offset accumulation needed.
        """
        positions = {}
        for i in range(1, shapes.Count + 1):
            shape = shapes(i)
            sid = str(shape.Id)
            positions[sid] = (
                int(shape.Left * PT_TO_EMU),
                int(shape.Top * PT_TO_EMU),
                int(shape.Width * PT_TO_EMU),
                int(shape.Height * PT_TO_EMU),
            )
            # Recurse into groups (try GroupItems regardless of Type)
            try:
                positions.update(_collect_shape_positions(shape.GroupItems))
            except Exception:
                pass
        return positions

    try:
        pythoncom.CoInitialize()
        pp = win32com.client.Dispatch("PowerPoint.Application")
        pres = pp.Presentations.Open(abs_pptx, ReadOnly=True, WithWindow=False)
        slide = pres.Slides(slide_index + 1)  # 1-based

        # Export slide as PNG
        slide.Export(abs_png, "PNG", width_px)

        # Collect shape positions from PowerPoint's layout engine
        shape_positions = _collect_shape_positions(slide.Shapes)

        pres.Close()
        pp.Quit()
        return os.path.exists(abs_png), shape_positions
    except Exception as e:
        print(f"[render_slide_to_png] PowerPoint COM failed: {e}")
        return False, {}
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Template type -> Item keyword mapping
# ---------------------------------------------------------------------------

TYPE_TO_KEYWORD = {
    'funnel': 'Stage',
    'timeline': 'Event',
    'process': 'Step',
    'cycle': 'Phase',
    'comparison': 'Item',
    'hierarchy': 'Level',
    'grid': 'Item',
    'radial': 'Node',
    'pyramid': 'Level',
}


def _detect_item_keyword(template_class: str, template_type: str) -> str:
    """Pick the right Item keyword based on type/class."""
    if template_type != 'auto' and template_type in TYPE_TO_KEYWORD:
        return TYPE_TO_KEYWORD[template_type]
    return TYPE_TO_KEYWORD.get(template_class, 'Stage')


# ---------------------------------------------------------------------------
# Category classification for annotations
# ---------------------------------------------------------------------------

def _annotation_category(role: str, element_type: str) -> str:
    """Map role + element type to an annotation category."""
    if role == Role.INFOGRAPHIC_CORE:
        return 'structural'
    if role == Role.CALLOUT_CARD:
        return 'contextual'
    if role == Role.CONNECTOR:
        return 'structural'
    if role == Role.ICON_GROUP:
        return 'visual'
    if role == Role.NUMBER_MARKER:
        return 'content'
    if role == Role.SLIDE_TITLE:
        return 'content'
    if role == Role.STAGE_LABEL:
        return 'content'
    if 'Decorative' in element_type:
        return 'decorative'
    return 'decorative'


# ---------------------------------------------------------------------------
# Name generation from classified elements
# ---------------------------------------------------------------------------

def _generate_name(ce: ClassifiedElement, keyword: str, metadata: SlideMetadata,
                   all_elements: List[ClassifiedElement],
                   stage_callout_counts: Dict[int, int],
                   stage_icon_counts: Dict[int, int]) -> Tuple[str, float, str]:
    """Generate a suggested annotation name for a classified element.

    Returns (name, confidence, category).
    """
    si = ce.stage_index
    stage_num = si + 1 if si >= 0 else -1

    # --- SLIDE_TITLE ---
    if ce.role == Role.SLIDE_TITLE:
        return 'Title', 0.95, 'content'

    # --- STAGE_LABEL ---
    if ce.role == Role.STAGE_LABEL:
        if stage_num >= 1:
            # Determine if this is a label, value, or date
            txt = ce.text_content.strip()
            if re.match(r'^\d{1,2}[/-]\d{1,2}', txt) or re.search(r'\d{4}', txt):
                return f'{keyword} {stage_num} Date', 0.80, 'content'
            if re.match(r'^[\d$%,.]+$', txt) and len(txt) <= 10:
                return f'{keyword} {stage_num} Value', 0.80, 'content'
            return f'{keyword} {stage_num} Label Text', 0.85, 'content'
        return f'{keyword} Label Text', 0.50, 'content'

    # --- NUMBER_MARKER ---
    if ce.role == Role.NUMBER_MARKER:
        if stage_num >= 1:
            return f'{keyword} {stage_num} Label Symbol', 0.85, 'content'
        return 'Label Symbol', 0.50, 'content'

    # --- CONNECTOR ---
    if ce.role == Role.CONNECTOR:
        if stage_num >= 1:
            return f'{keyword} {stage_num} Connector Out', 0.80, 'structural'
        return 'Connector', 0.50, 'structural'

    # --- ICON_GROUP ---
    if ce.role == Role.ICON_GROUP:
        if stage_num >= 1:
            cnt = stage_icon_counts.get(si, 0)
            stage_icon_counts[si] = cnt + 1
            if cnt == 0:
                return f'{keyword} {stage_num} Icon Group', 0.80, 'visual'
            return f'{keyword} {stage_num} Icon {cnt + 1}', 0.75, 'visual'
        return 'Icon', 0.40, 'visual'

    # --- CALLOUT_CARD ---
    if ce.role == Role.CALLOUT_CARD:
        if stage_num >= 1:
            cnt = stage_callout_counts.get(si, 0)
            stage_callout_counts[si] = cnt + 1
            if cnt == 0:
                return f'{keyword} {stage_num} Callout', 0.85, 'contextual'
            return f'{keyword} {stage_num} Callout {cnt + 1}', 0.80, 'contextual'
        return 'Callout', 0.50, 'contextual'

    # --- INFOGRAPHIC_CORE ---
    if ce.role == Role.INFOGRAPHIC_CORE:
        if ce.xml_tag == 'grpSp':
            # Container group
            if ce.depth == 0 and ce.child_count > 3:
                return 'Full Infographic', 0.90, 'structural'
            if stage_num >= 1:
                return f'{keyword} {stage_num} Container', 0.75, 'structural'
            return 'Infographic Group', 0.60, 'structural'
        if ce.xml_tag == 'sp':
            if ce.has_custom_geom:
                if stage_num >= 1:
                    return f'{keyword} {stage_num} Shape', 0.90, 'structural'
                # Large shape spanning multiple stages = decorative
                if ce.cx > SLIDE_W * 0.6 or ce.cy > SLIDE_H * 0.6:
                    return 'Infographic Decorative', 0.70, 'decorative'
                return 'Shape', 0.50, 'structural'

    # --- Check original name for icon/connector/title hints (annotated templates) ---
    orig_lower = (ce.name or '').lower()
    if 'icon' in orig_lower:
        if stage_num >= 1:
            cnt = stage_icon_counts.get(si, 0)
            stage_icon_counts[si] = cnt + 1
            suffix = 'Decorative' if 'decorat' in orig_lower else ''
            if cnt == 0:
                return f'{keyword} {stage_num} Icon {suffix}'.strip(), 0.80, 'visual'
            return f'{keyword} {stage_num} Icon {suffix} {cnt + 1}'.strip(), 0.75, 'visual'
        return 'Icon', 0.40, 'visual'

    # --- FIXED (default) ---
    if ce.xml_tag == 'sp':
        area = ce.cx * ce.cy
        # Large background shape
        if area > (SLIDE_W * 0.5) * (SLIDE_H * 0.5):
            if not ce.has_text:
                return 'Decorative Background', 0.65, 'decorative'
        if ce.has_text:
            txt = ce.text_content.strip()
            if stage_num >= 1:
                if len(txt) > 30:
                    return f'{keyword} {stage_num} Description', 0.70, 'content'
                return f'{keyword} {stage_num} Label Text', 0.60, 'content'
            return f'Text Element', 0.40, 'content'
        if stage_num >= 1:
            return f'{keyword} {stage_num} Decorative', 0.55, 'decorative'
        return 'Decorative Element', 0.40, 'decorative'

    if ce.xml_tag == 'grpSp':
        if stage_num >= 1:
            return f'{keyword} {stage_num} Group', 0.50, 'structural'
        return 'Group', 0.35, 'structural'

    if ce.xml_tag == 'pic':
        if stage_num >= 1:
            return f'{keyword} {stage_num} Image', 0.70, 'visual'
        return 'Image', 0.50, 'visual'

    if ce.xml_tag == 'cxnSp':
        if stage_num >= 1:
            return f'{keyword} {stage_num} Connector', 0.75, 'structural'
        return 'Connector', 0.50, 'structural'

    return ce.name or 'Unknown', 0.20, 'other'


def _get_shape_id(el) -> str:
    """Get the cNvPr id attribute from an element."""
    for sub in el.iter():
        if _get_tag(sub) == 'cNvPr':
            return sub.get('id', '')
    return ''


# ---------------------------------------------------------------------------
# Main auto_annotate function
# ---------------------------------------------------------------------------

def auto_annotate(pptx_path: str, template_type: str = 'auto') -> dict:
    """Auto-annotate a PPTX file.

    Returns:
        {
            'annotations': [
                {
                    'shape_id': str,
                    'current_name': str,
                    'suggested_name': str,
                    'confidence': float,
                    'category': str,
                    'x': int, 'y': int, 'cx': int, 'cy': int,
                    'depth': int,
                    'stage_index': int,
                    'role': str,
                    'xml_tag': str,
                    'fill_color': str,
                    'has_text': bool,
                    'text_preview': str,
                },
                ...
            ],
            'template_type': str,
            'stage_count': int,
            'layout_type': str,
            'item_keyword': str,
        }
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    theme_colors = extract_theme_colors(prs)

    # Run descriptor analysis first — authoritative structure detection
    descriptor = None
    try:
        parent_grp, is_virtual, _ = find_repeating_structure(
            sp_tree, slide_w=prs.slide_width, slide_h=prs.slide_height)
        descriptor = ld_learn(parent_grp, source_template=pptx_path)
    except Exception:
        pass  # Fallback to heuristic path

    elements = classify_elements(sp_tree, theme_colors, verbose=False,
                                 descriptor=descriptor)
    metadata = compute_metadata(elements, descriptor=descriptor)

    # Determine item keyword
    keyword = _detect_item_keyword(metadata.template_class, template_type)

    # Resolve template_type if auto
    resolved_type = template_type
    if template_type == 'auto':
        resolved_type = metadata.template_class

    # Generate annotations
    annotations = []
    stage_callout_counts = {}
    stage_icon_counts = {}
    seen_names = {}  # track duplicates

    for ce in elements:
        shape_id = _get_shape_id(ce.element)
        if not shape_id:
            continue

        name, confidence, category = _generate_name(
            ce, keyword, metadata, elements,
            stage_callout_counts, stage_icon_counts)

        # Deduplicate names by appending a number suffix
        if name in seen_names:
            seen_names[name] += 1
            # Only suffix if it would be ambiguous
            if not re.search(r'\d+$', name):
                name = f'{name} {seen_names[name]}'
        else:
            seen_names[name] = 1

        annotations.append({
            'shape_id': shape_id,
            'current_name': ce.name,
            'suggested_name': name,
            'confidence': round(confidence, 2),
            'category': category,
            'x': ce.x,
            'y': ce.y,
            'cx': ce.cx,
            'cy': ce.cy,
            'depth': ce.depth,
            'stage_index': ce.stage_index,
            'role': ce.role,
            'xml_tag': ce.xml_tag,
            'fill_color': ce.fill_color,
            'has_text': ce.has_text,
            'text_preview': ce.text_content[:50],
        })

    return {
        'annotations': annotations,
        'template_type': resolved_type,
        'stage_count': metadata.stage_count,
        'layout_type': metadata.layout_type,
        'item_keyword': keyword,
    }


# ---------------------------------------------------------------------------
# Apply annotations to PPTX
# ---------------------------------------------------------------------------

def apply_annotations(pptx_path: str, annotations: list, output_path: str):
    """Apply name annotations to a PPTX file and save.

    Args:
        pptx_path: Source PPTX file
        annotations: List of dicts with 'shape_id' and 'suggested_name' keys
        output_path: Where to save the renamed PPTX
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    # Build id -> new_name lookup
    id_to_name = {}
    for ann in annotations:
        sid = str(ann.get('shape_id', ''))
        new_name = ann.get('suggested_name', '')
        if sid and new_name:
            id_to_name[sid] = new_name

    # Walk the tree and rename
    renamed = 0
    for el in sp_tree.iter():
        if _get_tag(el) == 'cNvPr':
            eid = el.get('id', '')
            if eid in id_to_name:
                el.set('name', id_to_name[eid])
                renamed += 1

    prs.save(output_path)
    print(f'Applied {renamed} annotations, saved to {output_path}')
    return renamed


def apply_shape_modifications(pptx_path: str, operations: list,
                              output_path: str) -> int:
    """Apply structural modifications (delete/group/ungroup) to a PPTX file.

    Args:
        pptx_path: Source PPTX file
        operations: List of operation dicts:
            - {'op': 'delete', 'shape_ids': [str, ...]}
            - {'op': 'group', 'shape_ids': [str, ...], 'group_name': str}
            - {'op': 'ungroup', 'shape_ids': [str]}  (single grpSp id)
        output_path: Where to save the modified PPTX

    Returns:
        Number of modifications applied
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    mod_count = 0

    def _find_element_by_id(root, shape_id):
        """Find the sp/grpSp/cxnSp/pic element whose cNvPr has the given id."""
        for el in root.iter():
            tag = _get_tag(el)
            if tag in ('sp', 'grpSp', 'cxnSp', 'pic'):
                for child in el:
                    if _get_tag(child) in ('nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr', 'nvPicPr'):
                        cnv = child.find('{%s}cNvPr' % NS_P)
                        if cnv is None:
                            cnv = child.find('{%s}cNvPr' % NS_A)
                        if cnv is not None and cnv.get('id') == str(shape_id):
                            return el
        return None

    def _find_parent(root, target):
        """Find the parent element of target in the XML tree."""
        for el in root.iter():
            for child in el:
                if child is target:
                    return el
        return None

    for op in operations:
        op_type = op.get('op')
        shape_ids = op.get('shape_ids', [])

        if op_type == 'delete':
            for sid in shape_ids:
                el = _find_element_by_id(sp_tree, sid)
                if el is not None:
                    parent = _find_parent(sp_tree, el)
                    if parent is not None:
                        parent.remove(el)
                        mod_count += 1
                        print(f'  Deleted shape id={sid}')

        elif op_type == 'group':
            group_name = op.get('group_name', 'Group')
            elements_to_group = []
            for sid in shape_ids:
                el = _find_element_by_id(sp_tree, sid)
                if el is not None:
                    elements_to_group.append((sid, el))

            if len(elements_to_group) < 2:
                continue

            # Find the common parent (should all be siblings)
            parents = set()
            for _, el in elements_to_group:
                p = _find_parent(sp_tree, el)
                if p is not None:
                    parents.add(id(p))

            if len(parents) != 1:
                print(f'  Warning: Cannot group shapes from different parents, skipping')
                continue

            common_parent = _find_parent(sp_tree, elements_to_group[0][1])

            # Compute bounding box in EMU
            xs, ys, x2s, y2s = [], [], [], []
            for _, el in elements_to_group:
                xf = _get_xfrm_vals(el)
                if xf:
                    xs.append(xf[0]); ys.append(xf[1])
                    x2s.append(xf[0] + xf[2]); y2s.append(xf[1] + xf[3])
            if not xs:
                continue
            grp_x = min(xs); grp_y = min(ys)
            grp_cx = max(x2s) - grp_x; grp_cy = max(y2s) - grp_y

            # Find insertion index (where the first element currently is)
            first_el = elements_to_group[0][1]
            insert_idx = list(common_parent).index(first_el)

            # Build grpSp XML
            A = NS_A
            P = NS_P
            nsmap = {
                'a': A,
                'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
                'p': P,
            }

            # Allocate a new unique id for the group
            max_id = 0
            for cnv in sp_tree.iter('{%s}cNvPr' % P):
                try:
                    max_id = max(max_id, int(cnv.get('id', '0')))
                except ValueError:
                    pass
            for cnv in sp_tree.iter('{%s}cNvPr' % A):
                try:
                    max_id = max(max_id, int(cnv.get('id', '0')))
                except ValueError:
                    pass
            new_id = max_id + 1

            grp_sp = etree.SubElement(common_parent, '{%s}grpSp' % P)
            # nvGrpSpPr
            nv = etree.SubElement(grp_sp, '{%s}nvGrpSpPr' % P)
            cnvpr = etree.SubElement(nv, '{%s}cNvPr' % P)
            cnvpr.set('id', str(new_id))
            cnvpr.set('name', group_name)
            etree.SubElement(nv, '{%s}cNvGrpSpPr' % P)
            etree.SubElement(nv, '{%s}nvPr' % P)

            # grpSpPr with transform
            grp_sp_pr = etree.SubElement(grp_sp, '{%s}grpSpPr' % P)
            xfrm = etree.SubElement(grp_sp_pr, '{%s}xfrm' % A)
            off = etree.SubElement(xfrm, '{%s}off' % A)
            off.set('x', str(grp_x)); off.set('y', str(grp_y))
            ext = etree.SubElement(xfrm, '{%s}ext' % A)
            ext.set('cx', str(grp_cx)); ext.set('cy', str(grp_cy))
            ch_off = etree.SubElement(xfrm, '{%s}chOff' % A)
            ch_off.set('x', str(grp_x)); ch_off.set('y', str(grp_y))
            ch_ext = etree.SubElement(xfrm, '{%s}chExt' % A)
            ch_ext.set('cx', str(grp_cx)); ch_ext.set('cy', str(grp_cy))

            # Move elements into group (remove from parent, append to grpSp)
            for _, el in elements_to_group:
                common_parent.remove(el)
                grp_sp.append(el)

            # Move grpSp to the correct position
            common_parent.remove(grp_sp)
            common_parent.insert(insert_idx, grp_sp)

            mod_count += 1
            print(f'  Grouped {len(elements_to_group)} shapes into "{group_name}" (id={new_id})')

        elif op_type == 'ungroup':
            if not shape_ids:
                continue
            sid = shape_ids[0]
            grp_el = _find_element_by_id(sp_tree, sid)
            if grp_el is None or _get_tag(grp_el) != 'grpSp':
                print(f'  Warning: Shape id={sid} is not a grpSp, cannot ungroup')
                continue

            parent = _find_parent(sp_tree, grp_el)
            if parent is None:
                continue

            # Get insertion position
            insert_idx = list(parent).index(grp_el)

            # Collect children (skip nvGrpSpPr, grpSpPr — only shape elements)
            children = []
            for child in list(grp_el):
                ctag = _get_tag(child)
                if ctag in ('sp', 'grpSp', 'cxnSp', 'pic'):
                    children.append(child)

            # Remove group, insert children at its position
            parent.remove(grp_el)
            for i, child in enumerate(children):
                grp_el.remove(child)  # detach from old parent
                parent.insert(insert_idx + i, child)

            mod_count += 1
            print(f'  Ungrouped "{sid}": {len(children)} children promoted')

    prs.save(output_path)
    print(f'Applied {mod_count} shape modifications, saved to {output_path}')
    return mod_count


# ---------------------------------------------------------------------------
# Interactive SVG generation with data attributes
# ---------------------------------------------------------------------------

def export_interactive_svg(pptx_path: str, annotations: list,
                           metadata_info: dict,
                           bg_image_url: str = None,
                           shape_positions: dict = None) -> str:
    """Generate an interactive SVG string with data attributes on each shape.

    Each shape element gets:
      - data-shape-id
      - data-name (current suggested name)
      - data-category
      - data-stage
      - class="anno-shape"

    When bg_image_url is provided, the slide is rendered as a background image
    and all shape overlays become transparent (visible only on hover/select).

    Returns the SVG as a string.
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS_P, NS_P))
    theme_colors = extract_theme_colors(prs)

    # Run descriptor analysis for authoritative stage/layout detection
    descriptor = None
    try:
        parent_grp, is_virtual, _ = find_repeating_structure(
            sp_tree, slide_w=prs.slide_width, slide_h=prs.slide_height)
        descriptor = ld_learn(parent_grp, source_template=pptx_path)
    except Exception:
        pass

    elements = classify_elements(sp_tree, theme_colors, verbose=False,
                                 descriptor=descriptor)
    metadata = compute_metadata(elements, descriptor=descriptor)

    # Build lookup: shape_id -> annotation
    ann_map = {}
    for ann in annotations:
        ann_map[str(ann['shape_id'])] = ann

    # SVG viewport
    svg_w = 900
    svg_h = 506
    margin = 20
    draw_w = svg_w - margin * 2
    draw_h = svg_h - margin * 2

    scale_x = draw_w / SLIDE_W
    scale_y = draw_h / SLIDE_H
    scale = min(scale_x, scale_y)

    off_x = margin + (draw_w - SLIDE_W * scale) / 2
    off_y = margin + (draw_h - SLIDE_H * scale) / 2

    def emu_to_svg(ex, ey):
        return (off_x + ex * scale, off_y + ey * scale)

    # Category colors
    CAT_COLORS = {
        'structural': '#E74C3C',
        'content': '#3498DB',
        'visual': '#27AE60',
        'decorative': '#95A5A6',
        'contextual': '#1ABC9C',
        'other': '#8E44AD',
    }

    lines = []
    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" '
                 f'width="{svg_w}" height="{svg_h}" '
                 f'viewBox="0 0 {svg_w} {svg_h}" '
                 f'id="annotationSvg" '
                 f'style="background:#1a1a2e; font-family:Segoe UI,Arial,sans-serif;">')

    # Slide background
    sx, sy = emu_to_svg(0, 0)
    sw = SLIDE_W * scale
    sh = SLIDE_H * scale

    if bg_image_url:
        # Background image mode: render the actual slide image
        # pointer-events:none so clicks pass through to shape overlays
        lines.append(f'  <image href="{bg_image_url}" '
                     f'x="{sx:.1f}" y="{sy:.1f}" '
                     f'width="{sw:.1f}" height="{sh:.1f}" '
                     f'preserveAspectRatio="xMidYMid meet" '
                     f'pointer-events="none"/>')
        # Hover/selection styles for transparent overlays
        lines.append('  <style>')
        lines.append('    .anno-shape { pointer-events: all; cursor: pointer; }')
        lines.append('    .anno-shape:hover { fill: currentColor; fill-opacity: 0.18; '
                     'stroke-opacity: 1; stroke-width: 2.5; }')
        lines.append('    .anno-shape.selected { fill: #3b82f6; fill-opacity: 0.25; '
                     'stroke: #3b82f6; stroke-width: 2.5; }')
        lines.append('  </style>')
    else:
        # Fallback: white slide background
        lines.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" '
                     f'height="{sh:.1f}" fill="#ffffff" stroke="#444" stroke-width="1"/>')

    # Render each element as an interactive shape
    for i, ce in enumerate(elements):
        # Skip truly invisible elements, but keep zero-width connectors (vertical lines)
        if ce.cx < 1000 and ce.cy < 1000:
            continue
        if ce.cx < 1000 and ce.xml_tag != 'cxnSp':
            continue
        if ce.cy < 1000 and ce.xml_tag != 'cxnSp':
            continue

        shape_id = _get_shape_id(ce.element)
        if not shape_id:
            continue

        ann = ann_map.get(shape_id)
        if not ann:
            continue

        # Use PowerPoint COM positions when available (pixel-perfect alignment
        # with the background image), fall back to classifier coordinates
        if shape_positions and shape_id in shape_positions:
            pp_x, pp_y, pp_cx, pp_cy = shape_positions[shape_id]
            sx_el, sy_el = emu_to_svg(pp_x, pp_y)
            sw_el = pp_cx * scale
            sh_el = pp_cy * scale
        else:
            sx_el, sy_el = emu_to_svg(ce.x, ce.y)
            sw_el = ce.cx * scale
            sh_el = ce.cy * scale
        cat = ann.get('category', 'other')
        cat_color = CAT_COLORS.get(cat, '#888')
        suggested = _svg_escape(ann.get('suggested_name', ''))
        current = _svg_escape(ann.get('current_name', ''))
        confidence = ann.get('confidence', 0)

        # Data attributes
        data_attrs = (
            f'data-shape-id="{shape_id}" '
            f'data-name="{suggested}" '
            f'data-current="{current}" '
            f'data-category="{cat}" '
            f'data-confidence="{confidence}" '
            f'data-stage="{ce.stage_index}" '
            f'class="anno-shape"'
        )

        # Render based on element type
        if bg_image_url:
            # Image background mode: all shapes are transparent bounding boxes.
            # The CSS <style> block handles hover/selection highlighting.
            color_attr = f'color="{cat_color}"'  # for currentColor on hover
            if ce.xml_tag == 'cxnSp':
                if ce.cx < 1000:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x, ce.y + ce.cy)
                elif ce.cy < 1000:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x + ce.cx, ce.y)
                else:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x + ce.cx, ce.y + ce.cy)
                lines.append(
                    f'  <line x1="{x1:.1f}" y1="{y1:.1f}" '
                    f'x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="{cat_color}" stroke-width="3" '
                    f'opacity="0.4" {color_attr} {data_attrs}/>')
            else:
                lines.append(
                    f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                    f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                    f'fill="none" stroke="{cat_color}" '
                    f'stroke-width="1" opacity="0.3" rx="2" '
                    f'{color_attr} {data_attrs}/>')
        else:
            # Fallback mode: render shapes with fills (original behavior)
            if ce.xml_tag == 'cxnSp':
                if ce.cx < 1000:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x, ce.y + ce.cy)
                elif ce.cy < 1000:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x + ce.cx, ce.y)
                else:
                    x1, y1 = emu_to_svg(ce.x, ce.y)
                    x2, y2 = emu_to_svg(ce.x + ce.cx, ce.y + ce.cy)
                lines.append(
                    f'  <line x1="{x1:.1f}" y1="{y1:.1f}" '
                    f'x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="{cat_color}" stroke-width="3" '
                    f'opacity="0.8" style="cursor:pointer" {data_attrs}/>')
            elif ce.has_custom_geom:
                d = _get_custgeom_path_d(ce.element, x_off=off_x, y_off=off_y,
                                         scale_x=scale, scale_y=scale,
                                         abs_x=ce.x, abs_y=ce.y,
                                         abs_cx=ce.cx, abs_cy=ce.cy)
                if d:
                    fill = ce.fill_color if ce.fill_color else '#CCC'
                    lines.append(
                        f'  <path d="{d}" fill="{fill}" '
                        f'stroke="{cat_color}" stroke-width="1.5" '
                        f'opacity="0.85" style="cursor:pointer" {data_attrs}/>')
                else:
                    fill = ce.fill_color if ce.fill_color else '#EEE'
                    lines.append(
                        f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                        f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                        f'fill="{fill}" stroke="{cat_color}" '
                        f'stroke-width="1.5" opacity="0.7" rx="3" '
                        f'style="cursor:pointer" {data_attrs}/>')
            elif ce.has_preset_geom == 'roundRect':
                fill = ce.fill_color if ce.fill_color else '#F5F5F5'
                r = min(sw_el, sh_el) * 0.15
                lines.append(
                    f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                    f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                    f'fill="{fill}" stroke="{cat_color}" '
                    f'stroke-width="1.5" opacity="0.7" rx="{r:.1f}" '
                    f'style="cursor:pointer" {data_attrs}/>')
            elif ce.xml_tag == 'grpSp':
                lines.append(
                    f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                    f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                    f'fill="none" stroke="{cat_color}" '
                    f'stroke-width="1.5" stroke-dasharray="6,3" '
                    f'opacity="0.6" style="cursor:pointer" {data_attrs}/>')
            elif ce.xml_tag == 'pic':
                lines.append(
                    f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                    f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                    f'fill="#E8E8E8" stroke="{cat_color}" '
                    f'stroke-width="1.5" opacity="0.5" '
                    f'style="cursor:pointer" {data_attrs}/>')
            else:
                fill = ce.fill_color if ce.fill_color else 'none'
                fill_attr = f'fill="{fill}"' if fill != 'none' else 'fill="rgba(200,200,200,0.1)"'
                lines.append(
                    f'  <rect x="{sx_el:.1f}" y="{sy_el:.1f}" '
                    f'width="{sw_el:.1f}" height="{sh_el:.1f}" '
                    f'{fill_attr} stroke="{cat_color}" '
                    f'stroke-width="1.5" opacity="0.6" rx="2" '
                    f'style="cursor:pointer" {data_attrs}/>')

        # Show short text for text-bearing elements (skip in image mode)
        if not bg_image_url and ce.has_text and sw_el > 30 and sh_el > 12:
            txt = ce.text_content[:18]
            tx = sx_el + sw_el / 2
            ty = sy_el + sh_el / 2 + 3
            font_size = max(6, min(9, sw_el / 12))
            lines.append(
                f'  <text x="{tx:.1f}" y="{ty:.1f}" '
                f'text-anchor="middle" font-size="{font_size:.0f}" '
                f'fill="#333" opacity="0.8" pointer-events="none">'
                f'{_svg_escape(txt)}</text>')

    lines.append('</svg>')
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# CLI test
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Auto-annotate PPTX shapes')
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--type', '-t', default='auto', help='Template type')
    parser.add_argument('--apply', '-a', action='store_true',
                        help='Apply annotations and save annotated copy')
    args = parser.parse_args()

    result = auto_annotate(args.pptx, args.type)

    print(f'\nTemplate: {result["template_type"]}')
    print(f'Stages: {result["stage_count"]}')
    print(f'Layout: {result["layout_type"]}')
    print(f'Keyword: {result["item_keyword"]}')
    print(f'\nAnnotations ({len(result["annotations"])}):')
    for ann in result['annotations']:
        conf = ann['confidence']
        marker = '***' if conf >= 0.8 else '** ' if conf >= 0.6 else '*  '
        print(f'  {marker} [{ann["shape_id"]:>4s}] '
              f'{ann["current_name"]:30s} -> {ann["suggested_name"]:30s} '
              f'({ann["category"]}, conf={conf:.2f}, '
              f'stage={ann["stage_index"]}, depth={ann["depth"]})')

    if args.apply:
        out = str(Path(args.pptx).with_suffix('.annotated.pptx'))
        apply_annotations(args.pptx, result['annotations'], out)
