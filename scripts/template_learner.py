#!/usr/bin/env python3
"""
Template Learner - Phase 1: Core Storage & Name Parsing

Opens an annotated PPTX template, learns its layout descriptor,
parses all shape names, extracts XML blobs, and stores everything
in the database for source-file-free generation.

Usage:
    python template_learner.py learn data/uploadfunnel.pptx --name hollow_funnel --verbose
    python template_learner.py list
    python template_learner.py info hollow_funnel
"""

import argparse
import json
import re
import sys
import uuid
from copy import deepcopy
from pathlib import Path

from pptx import Presentation
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import TemplateDB, Template, ShapeElement, get_db
from name_parser import parse_shape_name
from layout_descriptor import (
    LayoutDescriptor, learn as ld_learn, find_parent_group,
    detect_unit_tag, NS
)


# =============================================================================
# Shape XML Extraction
# =============================================================================

def _get_shape_name(el) -> str:
    """Get shape name from XML element."""
    # grpSp
    nv = el.find('{%s}nvGrpSpPr/{%s}cNvPr' % (NS['p'], NS['p']))
    if nv is not None:
        return nv.get('name', '')
    # sp
    nv = el.find('{%s}nvSpPr/{%s}cNvPr' % (NS['p'], NS['p']))
    if nv is not None:
        return nv.get('name', '')
    # cxnSp
    nv = el.find('{%s}nvCxnSpPr/{%s}cNvPr' % (NS['p'], NS['p']))
    if nv is not None:
        return nv.get('name', '')
    # pic
    nv = el.find('{%s}nvPicPr/{%s}cNvPr' % (NS['p'], NS['p']))
    if nv is not None:
        return nv.get('name', '')
    return ''


def _get_xfrm(el):
    """Get position and size from element's transform."""
    # grpSp
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is not None:
        off = xfrm.find('{%s}off' % NS['a'])
        ext = xfrm.find('{%s}ext' % NS['a'])
        if off is not None and ext is not None:
            return {
                'x': int(off.get('x', 0)),
                'y': int(off.get('y', 0)),
                'cx': int(ext.get('cx', 0)),
                'cy': int(ext.get('cy', 0)),
            }
    # sp / cxnSp / pic
    xfrm = el.find('{%s}spPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is not None:
        off = xfrm.find('{%s}off' % NS['a'])
        ext = xfrm.find('{%s}ext' % NS['a'])
        if off is not None and ext is not None:
            return {
                'x': int(off.get('x', 0)),
                'y': int(off.get('y', 0)),
                'cx': int(ext.get('cx', 0)),
                'cy': int(ext.get('cy', 0)),
            }
    return {'x': 0, 'y': 0, 'cx': 0, 'cy': 0}


def _get_fill_info(el):
    """Extract fill type and colors from shape."""
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        sp_pr = el.find('{%s}grpSpPr' % NS['p'])
    if sp_pr is None:
        return 'none', []

    solid = sp_pr.find('{%s}solidFill' % NS['a'])
    if solid is not None:
        srgb = solid.find('{%s}srgbClr' % NS['a'])
        if srgb is not None:
            return 'solid', [srgb.get('val', '000000')]
        return 'solid', []

    grad = sp_pr.find('{%s}gradFill' % NS['a'])
    if grad is not None:
        colors = []
        for gs in grad.findall('.//{%s}gs' % NS['a']):
            srgb = gs.find('{%s}srgbClr' % NS['a'])
            if srgb is not None:
                colors.append(srgb.get('val', '000000'))
        return 'gradient', colors

    return 'none', []


def _get_text_info(el):
    """Extract text content from shape."""
    texts = []
    for t in el.findall('.//{%s}t' % NS['a']):
        if t.text:
            texts.append(t.text)
    text = ' '.join(texts).strip()

    font_name = ''
    font_size = 0
    font_color = ''
    for rpr in el.findall('.//{%s}rPr' % NS['a']):
        latin = rpr.find('{%s}latin' % NS['a'])
        if latin is not None:
            font_name = latin.get('typeface', '')
        sz = rpr.get('sz')
        if sz:
            font_size = int(sz) // 100  # hundredths of point -> pt
        solid = rpr.find('{%s}solidFill/{%s}srgbClr' % (NS['a'], NS['a']))
        if solid is not None:
            font_color = solid.get('val', '')
        break  # Use first run

    return text, font_name, font_size, font_color


def _detect_shape_type(el):
    """Detect shape type from XML."""
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag == 'grpSp':
        return 'group'
    if tag == 'cxnSp':
        return 'connector'
    if tag == 'pic':
        return 'picture'
    # sp - check for custom geometry
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is not None:
        if sp_pr.find('{%s}custGeom' % NS['a']) is not None:
            return 'freeform'
        prst = sp_pr.find('{%s}prstGeom' % NS['a'])
        if prst is not None:
            return 'auto_shape'
    # Check for text frame
    if el.find('.//{%s}txBody' % NS['a']) is not None:
        return 'text_box'
    return 'auto_shape'


def _make_semantic_pattern(parsed_name):
    """Convert parsed name to semantic pattern like 'Stage {N} Shape'."""
    if parsed_name.get('is_repeating') and parsed_name.get('item_keyword'):
        parts = [parsed_name['item_keyword'], '{N}']
        if parsed_name.get('element_type'):
            parts.append(parsed_name['element_type'])
        if parsed_name.get('sub_type'):
            parts.append(parsed_name['sub_type'])
        if parsed_name.get('modifier'):
            parts.append(parsed_name['modifier'])
        return ' '.join(parts)
    return parsed_name.get('full_name', '')


# =============================================================================
# Learning Pipeline
# =============================================================================

def learn_template(pptx_path: str, template_name: str = None,
                   template_type: str = 'funnel',
                   verbose: bool = False) -> str:
    """
    Learn a template from an annotated PPTX file.

    1. Opens the PPTX and finds the parent group
    2. Runs layout_descriptor.learn() to get the descriptor
    3. Parses all shape names
    4. Stores everything in the database

    Returns the template ID.
    """
    pptx_path = Path(pptx_path)
    if not pptx_path.exists():
        raise FileNotFoundError(f"PPTX not found: {pptx_path}")

    if not template_name:
        template_name = pptx_path.stem

    template_id = f"tpl_{template_name}"

    print(f"Learning template from: {pptx_path}")
    print(f"  Template name: {template_name}")
    print(f"  Template type: {template_type}")

    # Open PPTX
    prs = Presentation(str(pptx_path))
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))

    # Find parent group (the main infographic group)
    parent_grp = find_parent_group(sp_tree)
    if parent_grp is None:
        raise ValueError("No parent group found in slide. Is this an annotated template?")

    parent_name = _get_shape_name(parent_grp)
    print(f"  Found parent group: '{parent_name}'")

    # Learn the layout descriptor
    desc = ld_learn(parent_grp, source_template=str(pptx_path),
                    source_slide=0, verbose=verbose)
    desc_json = json.dumps(desc.to_dict(), indent=2)

    if verbose:
        print(f"  Descriptor: {len(desc_json)} bytes")
        print(f"  Units: {desc.source_unit_count}, has_lid: {desc.has_lid}")

    # Serialize parent group XML
    parent_xml = etree.tostring(parent_grp, encoding='unicode')

    # Extract colors from stages
    color_palette = []
    accent_colors = []
    for unit_el in parent_grp.findall('{%s}grpSp' % NS['p']):
        fill_type, colors = _get_fill_info(unit_el)
        if colors:
            color_palette.extend(colors)
        # Also check child shapes
        for sp in unit_el.findall('{%s}sp' % NS['p']):
            ft, cols = _get_fill_info(sp)
            if cols and cols[0] not in color_palette:
                accent_colors.extend(cols)

    # Extract typography from any text element
    title_font, title_size, body_font, body_size = 'Arial', 44, 'Arial', 14
    for el in sp_tree.iter():
        text, fn, fs, fc = _get_text_info(el)
        if fn and fs > 0:
            if fs >= 20:
                title_font, title_size = fn, fs
            else:
                body_font, body_size = fn, fs

    # Create template record
    template = Template(
        id=template_id,
        name=template_name,
        template_type=template_type,
        tags=[template_type, 'infographic'],
        use_cases=[f'{template_type} visualization'],
        industry=['general'],
        description=f'{template_type.capitalize()} template with {desc.source_unit_count} stages',
        slide_width=prs.slide_width,
        slide_height=prs.slide_height,
        stage_count=desc.source_unit_count,
        min_stages=2,
        max_stages=10,
        orientation='vertical',
        color_palette=color_palette[:10],  # Cap at 10
        accent_colors=accent_colors[:10],
        title_font=title_font,
        title_size=title_size,
        body_font=body_font,
        body_size=body_size,
        layout_descriptor_json=desc_json,
        parent_group_xml=parent_xml,
    )

    # Save to DB
    db = get_db()
    db.save_template(template)
    print(f"  Saved template: {template_id}")

    # Extract and store all shapes
    element_count = 0
    z_order = 0

    # First: store all top-level shapes in the slide (outside the parent group)
    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
        if top_el is parent_grp:
            continue  # Skip the parent group itself (handled below)
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic'):
            continue

        name = _get_shape_name(top_el)
        if not name:
            continue

        parsed = parse_shape_name(name)
        xf = _get_xfrm(top_el)
        fill_type, fill_colors = _get_fill_info(top_el)
        text, font_name, font_size, font_color = _get_text_info(top_el)
        shape_type = _detect_shape_type(top_el)

        elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=name,
            semantic_pattern=_make_semantic_pattern(parsed),
            element_category=parsed.get('category', 'other'),
            zone_type=parsed.get('zone_type', ''),
            is_repeatable=parsed.get('is_repeating', False),
            stage_index=parsed.get('item_index'),
            repeat_axis='vertical',
            x=xf['x'], y=xf['y'], width=xf['cx'], height=xf['cy'],
            rotation=0,
            x_ratio=xf['x'] / prs.slide_width if prs.slide_width else 0,
            y_ratio=xf['y'] / prs.slide_height if prs.slide_height else 0,
            width_ratio=xf['cx'] / prs.slide_width if prs.slide_width else 0,
            height_ratio=xf['cy'] / prs.slide_height if prs.slide_height else 0,
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=fill_type,
            fill_colors=fill_colors,
            fill_angle=0,
            stroke_color='', stroke_width=0, opacity=1.0,
            shape_type=shape_type,
            xml_blob=etree.tostring(top_el, encoding='unicode'),
            path_data='',
            has_text=bool(text),
            placeholder_text=text,
            text_anchor='', text_valign='',
            font_name=font_name, font_size=font_size, font_color=font_color,
            parent_id=None,
            z_order=z_order,
        )
        db.save_element(elem)
        element_count += 1
        z_order += 1

        if verbose:
            print(f"  [{element_count}] {name} ({shape_type}) at ({xf['x']},{xf['y']}) {xf['cx']}x{xf['cy']}")

    # Second: store shapes INSIDE the parent group's stage sub-groups
    unit_tag = detect_unit_tag(parent_grp)
    if unit_tag == 'grpSp':
        stage_groups = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        stage_groups = parent_grp.findall('{%s}sp' % NS['p'])

    for si, stage_el in enumerate(stage_groups):
        stage_name = _get_shape_name(stage_el)
        xf = _get_xfrm(stage_el)
        fill_type, fill_colors = _get_fill_info(stage_el)
        text, font_name, font_size, font_color = _get_text_info(stage_el)
        shape_type = _detect_shape_type(stage_el)

        # Parse the stage group name
        if not stage_name:
            stage_name = f"Stage {si + 1} Group"
        parsed = parse_shape_name(stage_name)

        stage_elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=stage_name,
            semantic_pattern=_make_semantic_pattern(parsed) or f"Stage {{N}} Group",
            element_category='structural',
            zone_type='',
            is_repeatable=True,
            stage_index=si + 1,
            repeat_axis='vertical',
            x=xf['x'], y=xf['y'], width=xf['cx'], height=xf['cy'],
            rotation=0,
            x_ratio=xf['x'] / prs.slide_width if prs.slide_width else 0,
            y_ratio=xf['y'] / prs.slide_height if prs.slide_height else 0,
            width_ratio=xf['cx'] / prs.slide_width if prs.slide_width else 0,
            height_ratio=xf['cy'] / prs.slide_height if prs.slide_height else 0,
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=fill_type, fill_colors=fill_colors, fill_angle=0,
            stroke_color='', stroke_width=0, opacity=1.0,
            shape_type=shape_type,
            xml_blob=etree.tostring(stage_el, encoding='unicode'),
            path_data='',
            has_text=bool(text),
            placeholder_text=text,
            text_anchor='', text_valign='',
            font_name=font_name, font_size=font_size, font_color=font_color,
            parent_id=None,
            z_order=z_order,
        )
        db.save_element(stage_elem)
        element_count += 1
        z_order += 1

        if verbose:
            print(f"  [{element_count}] Stage {si+1}: {stage_name} ({shape_type})")

        # Store child shapes of this stage group
        if unit_tag == 'grpSp':
            for child in stage_el.findall('{%s}sp' % NS['p']):
                child_name = _get_shape_name(child)
                if not child_name:
                    continue
                child_parsed = parse_shape_name(child_name)
                child_xf = _get_xfrm(child)
                child_ft, child_fc = _get_fill_info(child)
                child_text, cfn, cfs, cfc = _get_text_info(child)
                child_type = _detect_shape_type(child)

                child_elem = ShapeElement(
                    id=str(uuid.uuid4()),
                    template_id=template_id,
                    semantic_name=child_name,
                    semantic_pattern=_make_semantic_pattern(child_parsed),
                    element_category=child_parsed.get('category', 'other'),
                    zone_type=child_parsed.get('zone_type', ''),
                    is_repeatable=True,
                    stage_index=si + 1,
                    repeat_axis='vertical',
                    x=child_xf['x'], y=child_xf['y'],
                    width=child_xf['cx'], height=child_xf['cy'],
                    rotation=0,
                    x_ratio=0, y_ratio=0, width_ratio=0, height_ratio=0,
                    progression_x_delta=0, progression_y_delta=0,
                    progression_width_scale=1.0, progression_height_scale=1.0,
                    fill_type=child_ft, fill_colors=child_fc, fill_angle=0,
                    stroke_color='', stroke_width=0, opacity=1.0,
                    shape_type=child_type,
                    xml_blob=etree.tostring(child, encoding='unicode'),
                    path_data='',
                    has_text=bool(child_text),
                    placeholder_text=child_text,
                    text_anchor='', text_valign='',
                    font_name=cfn, font_size=cfs, font_color=cfc,
                    parent_id=stage_elem.id,
                    z_order=z_order,
                )
                db.save_element(child_elem)
                element_count += 1
                z_order += 1

                if verbose:
                    print(f"    [{element_count}] {child_name} ({child_type})")

    print(f"  Total elements stored: {element_count}")
    print(f"  Database: {db.db_path}")
    return template_id


def list_templates():
    """List all learned templates."""
    db = get_db()
    templates = db.list_templates()
    if not templates:
        print("No templates in database.")
        return
    print(f"\n{'ID':<30} {'Name':<20} {'Type':<10} {'Stages':<8} {'Elements'}")
    print('-' * 80)
    for t in templates:
        elems = db.get_elements(t.id)
        print(f"{t.id:<30} {t.name:<20} {t.template_type:<10} {t.stage_count:<8} {len(elems)}")


def show_info(template_name: str):
    """Show detailed info about a template."""
    db = get_db()
    template = db.get_template_by_name(template_name)
    if not template:
        print(f"Template not found: {template_name}")
        return

    print(f"\nTemplate: {template.name}")
    print(f"  ID: {template.id}")
    print(f"  Type: {template.template_type}")
    print(f"  Slide: {template.slide_width}x{template.slide_height} EMU")
    print(f"  Stages: {template.stage_count}")
    print(f"  Colors: {template.color_palette}")
    print(f"  Fonts: {template.title_font}/{template.title_size}pt, {template.body_font}/{template.body_size}pt")
    print(f"  Has descriptor: {'Yes' if template.layout_descriptor_json else 'No'}")
    print(f"  Has parent XML: {'Yes' if template.parent_group_xml else 'No'}")

    elements = db.get_elements(template.id)
    print(f"\n  Elements ({len(elements)}):")
    for e in elements:
        parent_info = f" (child of {e.parent_id[:8]}...)" if e.parent_id else ""
        print(f"    [{e.z_order:2d}] {e.semantic_name:<30} {e.shape_type:<12} "
              f"{e.width:>8}x{e.height:<8} {e.element_category}{parent_info}")

    if template.layout_descriptor_json:
        desc_dict = json.loads(template.layout_descriptor_json)
        print(f"\n  Layout Descriptor:")
        print(f"    Unit tag: {desc_dict.get('unit_tag')}")
        print(f"    Source units: {desc_dict.get('source_unit_count')}")
        print(f"    Has lid: {desc_dict.get('has_lid')}")
        print(f"    Width fn: {desc_dict.get('width_fn')}")
        print(f"    Height fn: {desc_dict.get('height_fn')}")
        print(f"    Overlap ratio: {desc_dict.get('overlap_ratio', 0):.4f}")
        print(f"    Cap transition ratio: {desc_dict.get('cap_transition_ratio', 0):.4f}")


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Template Learner - Phase 1")
    sub = parser.add_subparsers(dest='command')

    # learn
    learn_p = sub.add_parser('learn', help='Learn a template from PPTX')
    learn_p.add_argument('pptx', help='Path to annotated PPTX file')
    learn_p.add_argument('--name', help='Template name (default: filename stem)')
    learn_p.add_argument('--type', default='funnel', help='Template type (funnel, timeline, etc.)')
    learn_p.add_argument('--verbose', '-v', action='store_true')

    # list
    sub.add_parser('list', help='List all templates')

    # info
    info_p = sub.add_parser('info', help='Show template info')
    info_p.add_argument('name', help='Template name')

    args = parser.parse_args()

    if args.command == 'learn':
        learn_template(args.pptx, template_name=args.name,
                       template_type=args.type, verbose=args.verbose)
    elif args.command == 'list':
        list_templates()
    elif args.command == 'info':
        show_info(args.name)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
