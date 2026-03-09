#!/usr/bin/env python3
"""
Template Generator - Phase 2: DB-Only Generation

Generates PPTX purely from the database — no source file required.
Uses the stored LayoutDescriptor + parent group XML to reconstruct
the template and call layout_descriptor.generate().

Usage:
    python template_generator.py generate --template hollow_funnel --stages 3 --output output/test_3stage.pptx
    python template_generator.py generate --template hollow_funnel --stages 5 -v
    python template_generator.py roundtrip --template hollow_funnel -v
"""

import argparse
import json
import re
import sys
from copy import deepcopy
from pathlib import Path

from pptx import Presentation
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import get_db, ShapeElement
from layout_descriptor import (
    LayoutDescriptor, generate as ld_generate,
    compute_target_geometry, NS
)


# =============================================================================
# Callout / Connector Repositioning
# =============================================================================

def _get_stage_slide_positions(new_parent, desc):
    """Extract slide-space positions for each stage from the generated parent group.

    Reads the parent group transform and each stage sub-group's transform,
    converting from group-child-space to slide-space.

    Returns list of dicts: [{"y", "cy", "center_x", "left_x", "right_x"}, ...]
    """
    p_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if p_xfrm is None:
        return []

    p_off = p_xfrm.find('{%s}off' % NS['a'])
    p_ext = p_xfrm.find('{%s}ext' % NS['a'])
    p_choff = p_xfrm.find('{%s}chOff' % NS['a'])
    p_chext = p_xfrm.find('{%s}chExt' % NS['a'])

    px = int(p_off.get('x', 0))
    py = int(p_off.get('y', 0))
    pcx = int(p_ext.get('cx', 0))
    pcy = int(p_ext.get('cy', 0))
    pchx = int(p_choff.get('x', 0))
    pchy = int(p_choff.get('y', 0))
    pchcx = int(p_chext.get('cx', 0))
    pchcy = int(p_chext.get('cy', 0))

    psx = pcx / pchcx if pchcx else 1
    psy = pcy / pchcy if pchcy else 1

    results = []
    stage_groups = new_parent.findall('{%s}grpSp' % NS['p'])

    for sg in stage_groups:
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        if xfrm is None:
            continue
        off = xfrm.find('{%s}off' % NS['a'])
        ext = xfrm.find('{%s}ext' % NS['a'])
        gx = int(off.get('x', 0))
        gy = int(off.get('y', 0))
        gcx = int(ext.get('cx', 0))
        gcy = int(ext.get('cy', 0))

        slide_x = px + (gx - pchx) * psx
        slide_y = py + (gy - pchy) * psy
        slide_cx = gcx * psx
        slide_cy = gcy * psy

        results.append({
            'y': slide_y,
            'cy': slide_cy,
            'center_x': slide_x + slide_cx / 2,
            'left_x': slide_x,
            'right_x': slide_x + slide_cx,
        })

    return results


def _extract_stage_index(name):
    """Extract stage index from element name like 'Stage 2 Callout Text'."""
    m = re.match(r'Stage\s+(\d+)', name, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _learn_callout_patterns(elements, source_stage_positions):
    """Learn callout/connector positioning patterns from source elements.

    For each per-stage element outside the funnel group, learns:
    - y_ratio: (element_y - stage_y) / stage_cy
    - x_gap: distance from funnel edge (positive = outside)
    - side: 'right' or 'left'
    - element_type: 'callout', 'small_conn', 'large_conn'

    Groups by semantic pattern to identify distinct element types.

    Returns dict keyed by semantic_pattern with learned ratios.
    """
    if not source_stage_positions:
        return {}

    # Get funnel center from first stage
    funnel_center_x = source_stage_positions[0]['center_x']

    patterns = {}

    for elem in elements:
        if elem.parent_id is not None:
            continue
        if elem.element_category == 'structural':
            continue
        if not elem.is_repeatable:
            continue

        stage_idx = _extract_stage_index(elem.semantic_name)
        if stage_idx is None or stage_idx < 1:
            continue
        if stage_idx > len(source_stage_positions):
            continue

        stage = source_stage_positions[stage_idx - 1]
        elem_center_x = elem.x + elem.width / 2
        is_right = elem_center_x > funnel_center_x

        # Y positioning relative to stage
        y_ratio = (elem.y - stage['y']) / stage['cy'] if stage['cy'] > 0 else 0

        # X positioning relative to funnel edge
        if is_right:
            x_gap = elem.x - stage['right_x']
        else:
            x_gap = stage['left_x'] - (elem.x + elem.width)

        # Determine element type for grouping
        pattern = elem.semantic_pattern or elem.semantic_name
        # Normalize: "Stage {N} Callout Text" → "Callout Text"
        clean_pattern = re.sub(r'^Stage\s+\{N\}\s+', '', pattern)
        # Disambiguate elements that share the same pattern but differ in size
        # (e.g., small circle connector vs large swoosh connector)
        if clean_pattern in patterns and abs(elem.width - patterns[clean_pattern]['width']) > elem.width * 0.3:
            clean_pattern = f"{clean_pattern}_alt"

        if clean_pattern not in patterns:
            patterns[clean_pattern] = {
                'y_ratios': [],
                'x_gaps_right': [],
                'x_gaps_left': [],
                'width': elem.width,
                'height': elem.height,
                'samples_right': [],
                'samples_left': [],
            }

        p = patterns[clean_pattern]
        p['y_ratios'].append(y_ratio)
        if is_right:
            p['x_gaps_right'].append(x_gap)
            p['samples_right'].append(elem)
        else:
            p['x_gaps_left'].append(x_gap)
            p['samples_left'].append(elem)

    # Average the learned ratios
    result = {}
    for pat, data in patterns.items():
        result[pat] = {
            'y_ratio': sum(data['y_ratios']) / len(data['y_ratios']),
            'x_gap_right': (sum(data['x_gaps_right']) / len(data['x_gaps_right'])
                            if data['x_gaps_right'] else 0),
            'x_gap_left': (sum(data['x_gaps_left']) / len(data['x_gaps_left'])
                           if data['x_gaps_left'] else 0),
            'width': data['width'],
            'height': data['height'],
            'template_right': data['samples_right'][0] if data['samples_right'] else None,
            'template_left': data['samples_left'][0] if data['samples_left'] else None,
        }

    return result


def _reposition_callout_elements(elements, source_stage_positions,
                                  target_stage_positions, target_count,
                                  verbose=False):
    """Generate repositioned callout/connector elements for scaled variants.

    Uses learned patterns from source elements and applies them to new stage
    positions. Alternates left/right: odd stages on right, even on left.

    Returns list of XML elements to add to the slide.
    """
    patterns = _learn_callout_patterns(elements, source_stage_positions)

    if not patterns:
        return []

    if verbose:
        print(f"\n  Callout patterns learned ({len(patterns)}):")
        for pat, data in patterns.items():
            print(f"    {pat}: y_ratio={data['y_ratio']:.3f}, "
                  f"x_gap_R={data['x_gap_right']:+,.0f}, "
                  f"x_gap_L={data['x_gap_left']:+,.0f}, "
                  f"size={data['width']:,}x{data['height']:,}")

    output_elements = []

    for stage_idx in range(1, target_count + 1):
        if stage_idx > len(target_stage_positions):
            break

        stage = target_stage_positions[stage_idx - 1]
        is_right = (stage_idx % 2 == 1)  # Odd = right, even = left

        for pat, data in patterns.items():
            # Pick the template element for this side
            template_elem = data['template_right'] if is_right else data['template_left']
            if template_elem is None:
                # Fall back to the other side's template
                template_elem = data['template_left'] if is_right else data['template_right']
            if template_elem is None:
                continue

            # Compute new Y position
            new_y = round(stage['y'] + data['y_ratio'] * stage['cy'])

            # Compute new X position
            if is_right:
                new_x = round(stage['right_x'] + data['x_gap_right'])
            else:
                new_x = round(stage['left_x'] - data['x_gap_left'] - data['width'])

            # Clone the template XML and reposition
            try:
                el_xml = etree.fromstring(template_elem.xml_blob)
                _update_group_position(el_xml, new_x, new_y)

                # Update the shape name to reflect the new stage
                _update_shape_name_stage(el_xml, stage_idx)

                output_elements.append(el_xml)

                if verbose:
                    print(f"    Stage {stage_idx} [{('R' if is_right else 'L')}] "
                          f"{pat}: ({new_x:,}, {new_y:,})")
            except Exception as e:
                if verbose:
                    print(f"    Stage {stage_idx} {pat}: ERROR {e}")

    return output_elements


def _update_group_position(el, new_x, new_y):
    """Update position of a group or shape element, translating all children."""
    # Try group transform first
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is not None:
        off = xfrm.find('{%s}off' % NS['a'])
        ch_off = xfrm.find('{%s}chOff' % NS['a'])
        if off is not None:
            old_x = int(off.get('x', 0))
            old_y = int(off.get('y', 0))
            dx = new_x - old_x
            dy = new_y - old_y
            off.set('x', str(new_x))
            off.set('y', str(new_y))
            # Translate child origin by same delta
            if ch_off is not None:
                ch_off.set('x', str(int(ch_off.get('x', 0)) + dx))
                ch_off.set('y', str(int(ch_off.get('y', 0)) + dy))
            # Translate all child shapes
            for child_sp in el.findall('.//{%s}sp' % NS['p']):
                child_off = child_sp.find('.//{%s}off' % NS['a'])
                if child_off is not None:
                    child_off.set('x', str(int(child_off.get('x', 0)) + dx))
                    child_off.set('y', str(int(child_off.get('y', 0)) + dy))
            # Translate nested groups
            for nested in el.findall('.//{%s}grpSp' % NS['p']):
                n_xfrm = nested.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
                if n_xfrm is not None:
                    n_off = n_xfrm.find('{%s}off' % NS['a'])
                    n_choff = n_xfrm.find('{%s}chOff' % NS['a'])
                    if n_off is not None:
                        n_off.set('x', str(int(n_off.get('x', 0)) + dx))
                        n_off.set('y', str(int(n_off.get('y', 0)) + dy))
                    if n_choff is not None:
                        n_choff.set('x', str(int(n_choff.get('x', 0)) + dx))
                        n_choff.set('y', str(int(n_choff.get('y', 0)) + dy))
            # Translate connector shapes
            for cxn in el.findall('.//{%s}cxnSp' % NS['p']):
                cxn_off = cxn.find('.//{%s}off' % NS['a'])
                if cxn_off is not None:
                    cxn_off.set('x', str(int(cxn_off.get('x', 0)) + dx))
                    cxn_off.set('y', str(int(cxn_off.get('y', 0)) + dy))
            # Translate pictures
            for pic in el.findall('.//{%s}pic' % NS['p']):
                pic_off = pic.find('.//{%s}off' % NS['a'])
                if pic_off is not None:
                    pic_off.set('x', str(int(pic_off.get('x', 0)) + dx))
                    pic_off.set('y', str(int(pic_off.get('y', 0)) + dy))
        return

    # Regular shape
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is not None:
        xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if xfrm is not None:
            off = xfrm.find('{%s}off' % NS['a'])
            if off is not None:
                off.set('x', str(new_x))
                off.set('y', str(new_y))


def _update_shape_name_stage(el, stage_idx):
    """Update stage number in shape name: 'Stage 2 ...' -> 'Stage N ...'."""
    for nv_tag in ['nvGrpSpPr', 'nvSpPr', 'nvCxnSpPr', 'nvPicPr']:
        nv = el.find('{%s}%s/{%s}cNvPr' % (NS['p'], nv_tag, NS['p']))
        if nv is not None:
            old_name = nv.get('name', '')
            new_name = re.sub(r'Stage\s+\d+', f'Stage {stage_idx}', old_name)
            nv.set('name', new_name)
            return


def _mirror_group_horizontal(el, slide_center_x):
    """Mirror a group element horizontally around the slide center.

    Used when a right-side template is used for a left-side position (or vice versa).
    Flips X positions of the group and all children.
    """
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % NS['a'])
    ext = xfrm.find('{%s}ext' % NS['a'])
    if off is None or ext is None:
        return

    old_x = int(off.get('x', 0))
    width = int(ext.get('cx', 0))
    # Mirror: new_x = 2*center - old_x - width
    new_x = round(2 * slide_center_x - old_x - width)

    # Apply flip attribute to the xfrm
    current_flipH = xfrm.get('flipH', '0')
    xfrm.set('flipH', '0' if current_flipH == '1' else '1')

    off.set('x', str(new_x))


# =============================================================================
# Core Generation
# =============================================================================

def generate_from_db(template_name: str, target_stages: int,
                     output_path: str = None, verbose: bool = False) -> str:
    """
    Generate a PPTX from a learned template in the database.

    No source PPTX file is needed.
    Returns: output file path
    """
    db = get_db()

    # Find template
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    if not template.layout_descriptor_json:
        raise ValueError(f"Template '{template_name}' has no layout descriptor. Re-learn it.")
    if not template.parent_group_xml:
        raise ValueError(f"Template '{template_name}' has no parent group XML. Re-learn it.")

    print(f"Generating from DB: {template.name}")
    print(f"  Source stages: {template.stage_count}")
    print(f"  Target stages: {target_stages}")

    # Reconstruct LayoutDescriptor from stored JSON
    desc_dict = json.loads(template.layout_descriptor_json)
    desc = LayoutDescriptor.from_dict(desc_dict)

    if verbose:
        print(f"  Descriptor loaded: {desc.source_unit_count} units, "
              f"lid={desc.has_lid}, overlap={desc.overlap_ratio:.4f}")

    # Reconstruct parent group XML element
    parent_grp = etree.fromstring(template.parent_group_xml)

    # Extract source units from parent group
    if desc.unit_tag == "grpSp":
        source_units = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        source_units = parent_grp.findall('{%s}sp' % NS['p'])

    if verbose:
        print(f"  Source units from XML: {len(source_units)}")

    # Generate scaled funnel group
    new_parent = ld_generate(desc, target_stages, source_units, parent_grp,
                             verbose=verbose)

    # Build PPTX
    if not output_path:
        output_path = f"output/funnel_{target_stages}stage_db.pptx"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = template.slide_width
    prs.slide_height = template.slide_height

    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))

    # Add the generated parent group to the slide
    sp_tree.append(new_parent)

    # Load all elements from DB
    elements = db.get_elements(template.id)
    is_roundtrip = (target_stages == template.stage_count)

    if is_roundtrip:
        # For roundtrip, add all top-level non-structural elements as-is
        for elem in elements:
            if elem.parent_id is not None:
                continue
            if elem.element_category == 'structural':
                continue
            try:
                el_xml = etree.fromstring(elem.xml_blob)
                sp_tree.append(el_xml)
                if verbose:
                    print(f"  Added element: {elem.semantic_name}")
            except Exception as e:
                print(f"  Warning: Could not add {elem.semantic_name}: {e}")
    else:
        # For scaled output: add fixed elements, reposition per-stage elements

        # Add fixed (non-repeating) elements
        for elem in elements:
            if elem.parent_id is not None:
                continue
            if elem.element_category == 'structural':
                continue
            if elem.is_repeatable:
                continue
            try:
                el_xml = etree.fromstring(elem.xml_blob)
                sp_tree.append(el_xml)
                if verbose:
                    print(f"  Added fixed element: {elem.semantic_name}")
            except Exception as e:
                print(f"  Warning: Could not add {elem.semantic_name}: {e}")

        # Reposition callouts and connectors for new stage positions
        # Need source and target stage slide-space positions
        source_stage_positions = _get_stage_slide_positions(
            etree.fromstring(template.parent_group_xml), desc)
        target_stage_positions = _get_stage_slide_positions(new_parent, desc)

        if source_stage_positions and target_stage_positions:
            callout_elements = _reposition_callout_elements(
                elements, source_stage_positions, target_stage_positions,
                target_stages, verbose=verbose)
            for el_xml in callout_elements:
                sp_tree.append(el_xml)
            if verbose and callout_elements:
                print(f"  Added {len(callout_elements)} repositioned callout/connector elements")

    prs.save(str(output_path))
    print(f"  Output: {output_path}")
    return str(output_path)


def roundtrip_test(template_name: str, output_path: str = None,
                   verbose: bool = False) -> str:
    """Roundtrip test: generate with same stage count as source."""
    db = get_db()
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    if not output_path:
        output_path = f"output/funnel_{template.stage_count}stage_roundtrip_db.pptx"

    print(f"Roundtrip test: {template.name} ({template.stage_count} stages)")
    return generate_from_db(template_name, template.stage_count,
                            output_path, verbose)


def batch_generate(template_name: str, stage_counts: list,
                   verbose: bool = False):
    """Generate multiple stage variants."""
    for count in stage_counts:
        output = f"output/funnel_{count}stage_db.pptx"
        try:
            generate_from_db(template_name, count, output, verbose)
        except Exception as e:
            print(f"  ERROR generating {count}-stage: {e}")


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Template Generator - Phase 2: DB-Only Generation"
    )
    sub = parser.add_subparsers(dest='command')

    gen_p = sub.add_parser('generate', help='Generate PPTX from DB')
    gen_p.add_argument('--template', '-t', required=True, help='Template name')
    gen_p.add_argument('--stages', '-s', type=int, required=True, help='Target stage count')
    gen_p.add_argument('--output', '-o', help='Output PPTX path')
    gen_p.add_argument('--verbose', '-v', action='store_true')

    rt_p = sub.add_parser('roundtrip', help='Roundtrip test (same stage count)')
    rt_p.add_argument('--template', '-t', required=True, help='Template name')
    rt_p.add_argument('--output', '-o', help='Output PPTX path')
    rt_p.add_argument('--verbose', '-v', action='store_true')

    batch_p = sub.add_parser('batch', help='Generate multiple variants')
    batch_p.add_argument('--template', '-t', required=True, help='Template name')
    batch_p.add_argument('--stages', nargs='+', type=int, default=[3, 4, 5, 7],
                         help='Stage counts to generate')
    batch_p.add_argument('--verbose', '-v', action='store_true')

    args = parser.parse_args()

    if args.command == 'generate':
        generate_from_db(args.template, args.stages, args.output, args.verbose)
    elif args.command == 'roundtrip':
        roundtrip_test(args.template, args.output, args.verbose)
    elif args.command == 'batch':
        batch_generate(args.template, args.stages, args.verbose)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
