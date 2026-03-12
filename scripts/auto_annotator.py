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

# OOXML namespaces (for sp_tree lookup)
NS = {
    'a': NS_A,
    'p': NS_P,
}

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
    elements = classify_elements(sp_tree, theme_colors, verbose=False)
    metadata = compute_metadata(elements)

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


# ---------------------------------------------------------------------------
# Interactive SVG generation with data attributes
# ---------------------------------------------------------------------------

def export_interactive_svg(pptx_path: str, annotations: list,
                           metadata_info: dict) -> str:
    """Generate an interactive SVG string with data attributes on each shape.

    Each shape element gets:
      - data-shape-id
      - data-name (current suggested name)
      - data-category
      - data-stage
      - class="anno-shape"

    Returns the SVG as a string.
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS_P, NS_P))
    theme_colors = extract_theme_colors(prs)
    elements = classify_elements(sp_tree, theme_colors, verbose=False)
    metadata = compute_metadata(elements)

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
        if ce.xml_tag == 'cxnSp':
            if ce.cx < 1000:
                # Vertical connector (zero width)
                x1, y1 = emu_to_svg(ce.x, ce.y)
                x2, y2 = emu_to_svg(ce.x, ce.y + ce.cy)
            elif ce.cy < 1000:
                # Horizontal connector (zero height)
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
                                     scale_x=scale, scale_y=scale)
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

        # Show short text for text-bearing elements
        if ce.has_text and sw_el > 30 and sh_el > 12:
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
