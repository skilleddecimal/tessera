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
            'x': slide_x,
            'y': slide_y,
            'cx': slide_cx,
            'cy': slide_cy,
            'center_x': slide_x + slide_cx / 2,
            'center_y': slide_y + slide_cy / 2,
            'left_x': slide_x,
            'right_x': slide_x + slide_cx,
            'top_y': slide_y,
            'bottom_y': slide_y + slide_cy,
        })

    return results


def _prune_group_to_stages(group_el, target_stages, stage_positions=None, axis="vertical"):
    """Remove children from an auxiliary group that reference stages beyond target count.

    Uses spatial proximity to determine which stage each child belongs to.
    Falls back to name-based extraction when spatial positions aren't available.
    """
    NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
    NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    def _get_name(el):
        """Get the name of a shape/group element."""
        for nvpr_tag in ['nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr']:
            nvpr = el.find('{%s}%s' % (NS_P, nvpr_tag))
            if nvpr is not None:
                cnv = nvpr.find('{%s}cNvPr' % (NS_P,))
                if cnv is not None:
                    return cnv.get('name', '')
        return ''

    def _get_position(el):
        """Extract position and size from a shape element."""
        for pr_tag in ['spPr', 'cxnSpPr']:
            sp_pr = el.find('{%s}%s' % (NS_P, pr_tag))
            if sp_pr is not None:
                xfrm = sp_pr.find('{%s}xfrm' % NS_A)
                if xfrm is not None:
                    off = xfrm.find('{%s}off' % NS_A)
                    ext = xfrm.find('{%s}ext' % NS_A)
                    if off is not None and ext is not None:
                        return (int(off.get('x', 0)), int(off.get('y', 0)),
                                int(ext.get('cx', 0)), int(ext.get('cy', 0)))
        # Try group transform
        grp_xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if grp_xfrm is not None:
            off = grp_xfrm.find('{%s}off' % NS_A)
            ext = grp_xfrm.find('{%s}ext' % NS_A)
            if off is not None and ext is not None:
                return (int(off.get('x', 0)), int(off.get('y', 0)),
                        int(ext.get('cx', 0)), int(ext.get('cy', 0)))
        return None

    def _determine_stage(child):
        """Determine which stage index (1-based) this child belongs to, or None."""
        # Try spatial first
        if stage_positions:
            pos = _get_position(child)
            if pos:
                x, y, w, h = pos
                idx = _spatial_stage_index(x, y, w, h, stage_positions, axis)
                if idx is not None:
                    return idx
        # Fallback to name-based
        name = _get_name(child)
        return _extract_stage_index(name)

    def _prune_recursive(parent):
        to_remove = []
        for child in list(parent):
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag in ('sp', 'cxnSp', 'pic'):
                stage_idx = _determine_stage(child)
                if stage_idx is not None and stage_idx > target_stages:
                    to_remove.append(child)
            elif tag == 'grpSp':
                _prune_recursive(child)
                remaining = [c for c in child if c.tag.split('}')[-1] not in ('grpSpPr', 'nvGrpSpPr')]
                if not remaining:
                    to_remove.append(child)
        for el in to_remove:
            parent.remove(el)

    _prune_recursive(group_el)


def _extract_stage_index(name):
    """Extract stage index from element name like 'Stage 2 Callout Text' or 'Event 3 Icon'.
    Legacy name-based fallback — prefer _spatial_stage_index when positions are available.
    """
    m = re.match(r'(?:Stage|Step|Phase|Level|Item|Event|Point|Card|Column|Row|Node|Slice|Bar|Metric|Option|Tab|Tier|Category|Quadrant|Section)\s+(\d+)', name, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _axis_keys(axis):
    """Return parametric axis keys: (p_pos, p_size, c_pos, c_size, p_center, c_center).

    p = primary (progression) axis, c = cross axis.
    Vertical: progression is Y, cross is X.
    Horizontal: progression is X, cross is Y.
    """
    if axis == "vertical":
        return 'y', 'cy', 'x', 'cx', 'center_y', 'center_x'
    else:
        return 'x', 'cx', 'y', 'cy', 'center_x', 'center_y'


def _spatial_stage_index(elem_x, elem_y, elem_w, elem_h,
                         stage_positions, axis="vertical"):
    """Assign element to nearest stage by spatial proximity (progression-axis distance).

    Returns 1-based stage index, or None if no stages available.
    """
    if not stage_positions:
        return None

    _, _, _, _, p_center, _ = _axis_keys(axis)
    elem_pos = {'x': elem_x, 'y': elem_y, 'cx': elem_w, 'cy': elem_h,
                'center_x': elem_x + elem_w / 2, 'center_y': elem_y + elem_h / 2}
    distances = [abs(elem_pos[p_center] - s[p_center]) for s in stage_positions]

    return distances.index(min(distances)) + 1  # 1-based


def _learn_callout_patterns(elements, source_stage_positions, axis="vertical"):
    """Learn callout/connector positioning patterns from source elements.

    Uses parametric axis abstraction:
    - p_ratio: (element_p - stage_p) / stage_p_size (position along primary axis)
    - c_gap: distance from stage edge on cross axis (positive = outside)
    - side: 'A' or 'B' (right/above vs left/below, alternating)

    Returns dict keyed by semantic_pattern with learned ratios.
    """
    if not source_stage_positions:
        return {}

    p_pos, p_size, c_pos, c_size, p_center, c_center = _axis_keys(axis)

    patterns = {}
    center_ref = source_stage_positions[0][c_center]

    for elem in elements:
        # Role-based filter: only process companions
        if elem.element_role:
            if elem.element_role not in ('stage_companion', 'external_companion'):
                continue
        else:
            if elem.parent_id is not None:
                continue
            if elem.element_category == 'structural':
                continue
            if not elem.is_repeatable:
                continue

        # Spatial assignment: find nearest stage
        stage_idx = _spatial_stage_index(
            elem.x, elem.y, elem.width, elem.height,
            source_stage_positions, axis)
        if stage_idx is None:
            stage_idx = _extract_stage_index(elem.semantic_name)
        if stage_idx is None or stage_idx < 1:
            continue
        if stage_idx > len(source_stage_positions):
            continue

        stage = source_stage_positions[stage_idx - 1]

        # Parametric axis: compute position ratio and cross-axis gap
        elem_dict = {'x': elem.x, 'y': elem.y, 'cx': elem.width, 'cy': elem.height,
                     'center_x': elem.x + elem.width / 2,
                     'center_y': elem.y + elem.height / 2}

        elem_c_center = elem_dict[c_center]
        is_side_a = (elem_c_center > center_ref) if axis == "vertical" else (elem_c_center < center_ref)

        stage_p = stage[p_pos]
        stage_ps = stage[p_size]
        pos_ratio = (elem_dict[p_pos] - stage_p) / stage_ps if stage_ps > 0 else 0

        # Cross-axis gap from stage edge
        stage_c = stage[c_pos]
        stage_cs = stage[c_size]
        if is_side_a:
            # Side A: right of stage (vertical) or above stage (horizontal)
            if axis == "vertical":
                gap = elem.x - (stage_c + stage_cs)  # gap from right edge
            else:
                gap = stage_c - (elem.y + elem.height)  # gap above top edge
        else:
            if axis == "vertical":
                gap = stage_c - (elem.x + elem.width)  # gap from left edge
            else:
                gap = elem.y - (stage_c + stage_cs)  # gap below bottom edge

        # Group by semantic pattern
        pattern = elem.semantic_pattern or elem.semantic_name
        clean_pattern = re.sub(r'^(?:Stage|Event|Step|Phase|Item)\s+\{N\}\s+', '', pattern)
        if clean_pattern in patterns and abs(elem.width - patterns[clean_pattern]['width']) > elem.width * 0.3:
            clean_pattern = f"{clean_pattern}_alt"

        if clean_pattern not in patterns:
            patterns[clean_pattern] = {
                'pos_ratios': [],
                'gaps_a': [],
                'gaps_b': [],
                'width': elem.width,
                'height': elem.height,
                'samples_a': [],
                'samples_b': [],
            }

        p = patterns[clean_pattern]
        p['pos_ratios'].append(pos_ratio)
        if is_side_a:
            p['gaps_a'].append(gap)
            p['samples_a'].append(elem)
        else:
            p['gaps_b'].append(gap)
            p['samples_b'].append(elem)

    # Average the learned ratios and normalize gaps to stage-relative ratios
    # (Phase 7: companion normalization — ratios instead of absolute offsets)
    result = {}
    for pat, data in patterns.items():
        avg_pos_ratio = sum(data['pos_ratios']) / len(data['pos_ratios'])
        avg_gap_a = (sum(data['gaps_a']) / len(data['gaps_a'])
                     if data['gaps_a'] else 0)
        avg_gap_b = (sum(data['gaps_b']) / len(data['gaps_b'])
                     if data['gaps_b'] else 0)

        # Compute average stage cross-size for normalization
        avg_stage_cs = sum(s[c_size] for s in source_stage_positions) / len(source_stage_positions)
        avg_stage_ps = sum(s[p_size] for s in source_stage_positions) / len(source_stage_positions)

        # Normalize: gap_ratio = gap / stage_cross_size
        gap_ratio_a = avg_gap_a / avg_stage_cs if avg_stage_cs > 0 else 0
        gap_ratio_b = avg_gap_b / avg_stage_cs if avg_stage_cs > 0 else 0

        # Normalize companion size relative to stage size
        width_ratio = data['width'] / avg_stage_cs if avg_stage_cs > 0 else 1.0
        height_ratio = data['height'] / avg_stage_ps if avg_stage_ps > 0 else 1.0

        result[pat] = {
            'pos_ratio': avg_pos_ratio,
            # Phase 7: normalized ratios (used by default)
            'gap_ratio_a': gap_ratio_a,
            'gap_ratio_b': gap_ratio_b,
            'width_ratio': width_ratio,
            'height_ratio': height_ratio,
            # Raw values preserved for reference
            'gap_a': avg_gap_a,
            'gap_b': avg_gap_b,
            'width': data['width'],
            'height': data['height'],
            'template_a': data['samples_a'][0] if data['samples_a'] else None,
            'template_b': data['samples_b'][0] if data['samples_b'] else None,
        }

    return result


def _reposition_callout_elements(elements, source_stage_positions,
                                  target_stage_positions, target_count,
                                  axis="vertical", verbose=False):
    """Generate repositioned callout/connector elements for scaled variants.

    Uses parametric axis: alternates side A/B (right/left for vertical,
    above/below for horizontal). Odd stages = side A, even = side B.

    Returns list of XML elements to add to the slide.
    """
    patterns = _learn_callout_patterns(elements, source_stage_positions, axis)

    if not patterns:
        return []

    p_pos, p_size, c_pos, c_size, _, _ = _axis_keys(axis)

    if verbose:
        print(f"\n  Callout patterns learned ({len(patterns)}):")
        for pat, data in patterns.items():
            print(f"    {pat}: p_ratio={data['pos_ratio']:.3f}, "
                  f"gap_A={data['gap_a']:+,.0f}, "
                  f"gap_B={data['gap_b']:+,.0f}, "
                  f"size={data['width']:,}x{data['height']:,}")

    output_elements = []

    for stage_idx in range(1, target_count + 1):
        if stage_idx > len(target_stage_positions):
            break

        stage = target_stage_positions[stage_idx - 1]
        is_side_a = (stage_idx % 2 == 1)

        for pat, data in patterns.items():
            template_elem = data['template_a'] if is_side_a else data['template_b']
            if template_elem is None:
                template_elem = data['template_b'] if is_side_a else data['template_a']
            if template_elem is None:
                continue

            # Primary axis: position from ratio
            new_p = round(stage[p_pos] + data['pos_ratio'] * stage[p_size])

            # Cross axis: use normalized gap ratios (Phase 7)
            # Gap scales proportionally with target stage cross-size
            stage_c = stage[c_pos]
            stage_cs = stage[c_size]
            gap_a = round(data['gap_ratio_a'] * stage_cs)
            gap_b = round(data['gap_ratio_b'] * stage_cs)

            if is_side_a:
                if axis == "vertical":
                    new_c = round(stage_c + stage_cs + gap_a)  # right of stage
                else:
                    new_c = round(stage_c - gap_a - data['height'])  # above stage
            else:
                if axis == "vertical":
                    new_c = round(stage_c - gap_b - data['width'])  # left of stage
                else:
                    new_c = round(stage_c + stage_cs + gap_b)  # below stage

            # Map back to x, y
            if axis == "vertical":
                new_x, new_y = new_c, new_p
            else:
                new_x, new_y = new_p, new_c

            try:
                el_xml = etree.fromstring(template_elem.xml_blob)
                _update_group_position(el_xml, new_x, new_y)
                _update_shape_name_stage(el_xml, stage_idx)
                output_elements.append(el_xml)

                if verbose:
                    side_label = 'A' if is_side_a else 'B'
                    print(f"    Stage {stage_idx} [{side_label}] "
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
    """Update stage number in shape name: 'Event 2 ...' -> 'Event N ...'."""
    for nv_tag in ['nvGrpSpPr', 'nvSpPr', 'nvCxnSpPr', 'nvPicPr']:
        nv = el.find('{%s}%s/{%s}cNvPr' % (NS['p'], nv_tag, NS['p']))
        if nv is not None:
            old_name = nv.get('name', '')
            new_name = re.sub(
                r'(Stage|Step|Phase|Level|Item|Event|Point|Card|Column|Row|Node)\s+\d+',
                lambda m: f'{m.group(1)} {stage_idx}',
                old_name
            )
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

    # Load all elements from DB
    elements = db.get_elements(template.id)
    is_roundtrip = (target_stages == template.stage_count)

    # --- Z-ORDER AWARE ASSEMBLY ---
    # Separate elements into: before-parent (low z), and after-parent (high z).
    # The parent group (Full Infographic) should sit right after non-structural,
    # non-repeating elements and before callout/connector elements.

    # Role-based dispatch: classify top-level elements into before/after parent.
    top_elements = [e for e in elements if e.parent_id is None]
    top_elements.sort(key=lambda e: (e.z_order or 0))

    before_parent = []
    after_parent = []
    for elem in top_elements:
        if elem.element_role:
            # Phase 2: role-based dispatch
            if elem.element_role in ('stage_unit', 'stage_internal'):
                continue  # Skip: inside parent group
            elif elem.element_role == 'fixed':
                before_parent.append(elem)
            elif elem.element_role == 'structural_decoration':
                before_parent.append(elem)
            elif elem.element_role in ('stage_companion', 'external_companion'):
                after_parent.append(elem)
            else:
                before_parent.append(elem)
        else:
            # Legacy fallback for elements without role
            if elem.element_category == 'structural' and elem.is_repeatable:
                continue
            if not elem.is_repeatable and elem.element_category not in ('decorative', 'visual'):
                before_parent.append(elem)
            else:
                after_parent.append(elem)

    # Compute source stage positions for spatial assignment in pruning
    source_stage_positions = _get_stage_slide_positions(
        etree.fromstring(template.parent_group_xml), desc)

    # 1. Add pre-parent elements (Subtitle, Title, Group 34, etc.)
    for elem in before_parent:
        try:
            el_xml = etree.fromstring(elem.xml_blob)
            if not is_roundtrip and elem.shape_type == 'group':
                _prune_group_to_stages(el_xml, target_stages,
                                       stage_positions=source_stage_positions,
                                       axis=desc.axis)
                if verbose:
                    print(f"  Added auxiliary group: {elem.semantic_name}")
            else:
                if verbose:
                    print(f"  Added element: {elem.semantic_name}")
            sp_tree.append(el_xml)
        except Exception as e:
            print(f"  Warning: Could not add {elem.semantic_name}: {e}")

    # 2. Add the generated parent group (Full Infographic) at correct z-position
    sp_tree.append(new_parent)

    # 3. Add post-parent elements (callouts, icons, descriptions)
    if is_roundtrip:
        for elem in after_parent:
            try:
                el_xml = etree.fromstring(elem.xml_blob)
                sp_tree.append(el_xml)
                if verbose:
                    print(f"  Added element: {elem.semantic_name}")
            except Exception as e:
                print(f"  Warning: Could not add {elem.semantic_name}: {e}")
    else:
        # For scaled output: reposition per-stage callout elements
        source_stage_positions = _get_stage_slide_positions(
            etree.fromstring(template.parent_group_xml), desc)
        target_stage_positions = _get_stage_slide_positions(new_parent, desc)

        if source_stage_positions and target_stage_positions:
            callout_elements = _reposition_callout_elements(
                elements, source_stage_positions, target_stage_positions,
                target_stages, axis=desc.axis, verbose=verbose)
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
