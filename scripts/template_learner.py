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
# Phase 2: Spatial Auto-Classification
# =============================================================================

def _compute_stage_slide_positions(parent_grp, desc):
    """Compute slide-space bounding boxes for each stage from the parent group.

    Returns list of dicts (sorted by spatial order): [{x, y, cx, cy, center_x, center_y}, ...]
    """
    p_xfrm = parent_grp.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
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

    sx = pcx / pchcx if pchcx else 1
    sy = pcy / pchcy if pchcy else 1

    unit_tag = detect_unit_tag(parent_grp)
    if unit_tag == 'grpSp':
        stage_els = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        stage_els = parent_grp.findall('{%s}sp' % NS['p'])

    # Build raw positions (xml order)
    raw = []
    for el in stage_els:
        xf = _get_xfrm(el)
        gx, gy, gcx, gcy = xf['x'], xf['y'], xf['cx'], xf['cy']
        slide_x = px + (gx - pchx) * sx
        slide_y = py + (gy - pchy) * sy
        slide_cx = gcx * sx
        slide_cy = gcy * sy
        raw.append({
            'x': slide_x, 'y': slide_y,
            'cx': slide_cx, 'cy': slide_cy,
            'center_x': slide_x + slide_cx / 2,
            'center_y': slide_y + slide_cy / 2,
            'top_y': slide_y, 'bottom_y': slide_y + slide_cy,
            'left_x': slide_x, 'right_x': slide_x + slide_cx,
        })

    # Sort by spatial order (progression axis)
    if desc.axis == 'vertical':
        raw.sort(key=lambda s: s['center_y'])
    else:
        raw.sort(key=lambda s: s['center_x'])

    return raw


def _compute_stage_band(stage_positions, axis):
    """Compute the bounding box of the 'stage band' — the region covered by all stages.

    Returns dict: {min_x, max_x, min_y, max_y, center_x, center_y}
    """
    if not stage_positions:
        return None
    return {
        'min_x': min(s['x'] for s in stage_positions),
        'max_x': max(s['x'] + s['cx'] for s in stage_positions),
        'min_y': min(s['y'] for s in stage_positions),
        'max_y': max(s['y'] + s['cy'] for s in stage_positions),
        'center_x': sum(s['center_x'] for s in stage_positions) / len(stage_positions),
        'center_y': sum(s['center_y'] for s in stage_positions) / len(stage_positions),
    }


def _spatial_assign_stage(elem_x, elem_y, elem_w, elem_h, stage_positions, axis):
    """Assign element to nearest stage by progression-axis proximity. Returns 1-based index."""
    if not stage_positions:
        return None
    if axis == 'vertical':
        elem_center = elem_y + elem_h / 2
        distances = [abs(elem_center - s['center_y']) for s in stage_positions]
    else:
        elem_center = elem_x + elem_w / 2
        distances = [abs(elem_center - s['center_x']) for s in stage_positions]
    return distances.index(min(distances)) + 1


def _detect_repeating_cluster(elements_with_xf, stage_count, axis, tolerance=0.15):
    """Detect if a set of same-size elements form a repeating pattern.

    Groups elements by size similarity, then checks if count matches stage_count
    and offsets along the progression axis are roughly regular.

    Args:
        elements_with_xf: list of (element, xform_dict) tuples
        stage_count: expected number of stages
        axis: 'vertical' or 'horizontal'
        tolerance: size similarity tolerance (fraction of size)

    Returns:
        list of clusters, each a dict with:
          - elements: list of (element, xf) in the cluster
          - is_repeating: bool
          - confidence: float 0-1
    """
    if not elements_with_xf:
        return []

    # Group by size similarity
    clusters = []
    used = set()

    for i, (elem_i, xf_i) in enumerate(elements_with_xf):
        if i in used:
            continue
        cluster = [(elem_i, xf_i)]
        used.add(i)

        for j, (elem_j, xf_j) in enumerate(elements_with_xf):
            if j in used:
                continue
            w_diff = abs(xf_i['cx'] - xf_j['cx']) / max(xf_i['cx'], 1)
            h_diff = abs(xf_i['cy'] - xf_j['cy']) / max(xf_i['cy'], 1)
            if w_diff <= tolerance and h_diff <= tolerance:
                cluster.append((elem_j, xf_j))
                used.add(j)

        clusters.append(cluster)

    # Evaluate each cluster
    results = []
    for cluster in clusters:
        count = len(cluster)
        is_repeating = False
        confidence = 0.0

        if count == stage_count:
            # Perfect count match — check regularity of offsets
            if axis == 'vertical':
                centers = sorted([xf['y'] + xf['cy'] / 2 for _, xf in cluster])
            else:
                centers = sorted([xf['x'] + xf['cx'] / 2 for _, xf in cluster])

            if count >= 2:
                gaps = [centers[i+1] - centers[i] for i in range(count - 1)]
                avg_gap = sum(gaps) / len(gaps)
                if avg_gap > 0:
                    regularity = 1.0 - sum(abs(g - avg_gap) / avg_gap for g in gaps) / len(gaps)
                    confidence = max(0, regularity)
                    is_repeating = confidence >= 0.5
                else:
                    is_repeating = False
        elif count > 1 and count == stage_count * 2:
            # Double-count (e.g. alternating left/right per stage)
            confidence = 0.7
            is_repeating = True
        elif count > stage_count and count % stage_count == 0:
            # Multiple per stage
            confidence = 0.6
            is_repeating = True

        results.append({
            'elements': cluster,
            'is_repeating': is_repeating,
            'confidence': confidence,
            'count': count,
        })

    return results


def _spatial_classify_element(elem_x, elem_y, elem_w, elem_h,
                              stage_band, stage_positions, axis):
    """Classify an element's category based on spatial relationship to the stage band.

    Returns: (category, zone_type)
      - 'structural': overlaps significantly with stage band
      - 'content': fixed text-like element (small, outside stage band)
      - 'contextual': callout-like element near stages
      - 'decorative': large background or border element
    """
    if not stage_band:
        return 'other', ''

    # Check overlap with stage band
    overlap_x = max(0, min(elem_x + elem_w, stage_band['max_x']) - max(elem_x, stage_band['min_x']))
    overlap_y = max(0, min(elem_y + elem_h, stage_band['max_y']) - max(elem_y, stage_band['min_y']))
    overlap_area = overlap_x * overlap_y
    elem_area = max(elem_w * elem_h, 1)
    band_area = max(
        (stage_band['max_x'] - stage_band['min_x']) * (stage_band['max_y'] - stage_band['min_y']),
        1
    )

    overlap_ratio = overlap_area / elem_area

    # Large element covering most of the slide → decorative background
    slide_area = 12192000 * 6858000  # standard slide
    if elem_area > slide_area * 0.5:
        return 'decorative', ''

    # Significantly inside the stage band
    if overlap_ratio > 0.5:
        return 'structural', ''

    # Small element well outside the stage band → contextual (callout)
    if overlap_ratio < 0.1:
        # Check if it's near the stage band (within 2x stage height/width)
        if axis == 'vertical':
            band_height = stage_band['max_y'] - stage_band['min_y']
            dist = min(abs(elem_y - stage_band['max_y']),
                       abs(elem_y + elem_h - stage_band['min_y']))
            if dist < band_height * 0.5:
                return 'contextual', 'callout'
        else:
            band_width = stage_band['max_x'] - stage_band['min_x']
            dist = min(abs(elem_x - stage_band['max_x']),
                       abs(elem_x + elem_w - stage_band['min_x']))
            if dist < band_width * 0.5:
                return 'contextual', 'callout'

    return 'other', ''


def _spatial_auto_classify(sp_tree, parent_grp, desc, stage_positions,
                           slide_width, slide_height, verbose=False):
    """Run spatial auto-classification on all top-level elements.

    Returns (elements_list, results_by_index) where:
      - elements_list: list of (element, xform) tuples in sp_tree order
      - results_by_index: dict keyed by index into elements_list with:
        {'is_repeatable': bool, 'element_category': str, 'stage_index': int|None, ...}

    The caller should iterate elements_list and look up results by index
    rather than using id() — lxml proxy objects can have unstable id() values.
    """
    stage_band = _compute_stage_band(stage_positions, desc.axis)
    if not stage_band:
        return [], {}

    # Collect all top-level elements (excluding parent group)
    top_elements = []
    for el in sp_tree:
        if el is parent_grp:
            continue
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic'):
            continue
        xf = _get_xfrm(el)
        top_elements.append((el, xf))

    if verbose:
        print(f"\n  Spatial auto-classification ({len(top_elements)} top-level elements):")
        print(f"    Stage band: x=[{stage_band['min_x']:,}..{stage_band['max_x']:,}], "
              f"y=[{stage_band['min_y']:,}..{stage_band['max_y']:,}]")

    # Detect repeating clusters
    clusters = _detect_repeating_cluster(top_elements, desc.source_unit_count,
                                          desc.axis)

    # Build element-index→cluster mapping (stable, no id() dependency)
    elem_idx_to_cluster = {}
    # Map element objects to their index in top_elements
    el_obj_to_idx = {id(el): i for i, (el, _) in enumerate(top_elements)}
    for cluster in clusters:
        for el, xf in cluster['elements']:
            idx = el_obj_to_idx.get(id(el))
            if idx is not None:
                elem_idx_to_cluster[idx] = cluster

    results = {}
    for i, (el, xf) in enumerate(top_elements):
        name = _get_shape_name(el)
        cluster = elem_idx_to_cluster.get(i)

        # Spatial classification
        cat, zone = _spatial_classify_element(
            xf['x'], xf['y'], xf['cx'], xf['cy'],
            stage_band, stage_positions, desc.axis)

        is_repeating = False
        stage_idx = None
        confidence = 0.0

        if cluster and cluster['is_repeating']:
            is_repeating = True
            confidence = cluster['confidence']
            stage_idx = _spatial_assign_stage(
                xf['x'], xf['y'], xf['cx'], xf['cy'],
                stage_positions, desc.axis)
            if cat == 'other':
                cat = 'contextual'

        results[i] = {
            'is_repeatable': is_repeating,
            'element_category': cat,
            'stage_index': stage_idx,
            'zone_type': zone,
            'confidence': confidence,
        }

        if verbose:
            rep_label = f"REPEAT(stage={stage_idx}, conf={confidence:.2f})" if is_repeating else "FIXED"
            print(f"    {name:<35} → {cat:<12} {rep_label}")

    return top_elements, results


# =============================================================================
# Phase 3: Content Mapping (Spatial + Heuristic + LLM fallback)
# =============================================================================

def _infer_content_role(el, xf, stage_positions, stage_idx, desc,
                        shape_type, has_text, text_content, font_size):
    """Infer the content role of an element using spatial and visual heuristics.

    Returns: (zone_type, content_type, confidence)
      zone_type: 'title', 'subtitle', 'description', 'date', 'value',
                 'label', 'icon', 'callout', 'callout_title', 'callout_description'
      content_type: 'text', 'number', 'date', 'image', 'icon'
      confidence: 0.0 - 1.0
    """
    # 1. Shape-type based inference
    if shape_type == 'picture':
        return 'photo', 'image', 0.95
    if shape_type == 'freeform' and not has_text:
        # Freeform without text → likely an icon/decorative shape
        area = xf['cx'] * xf['cy']
        if area < 500000 * 500000:  # small freeform
            return 'icon', 'icon', 0.80
        return 'decorative', 'shape', 0.70

    # 2. Text content heuristics
    if has_text and text_content:
        text_lower = text_content.lower().strip()

        # Date patterns: "2024", "Jan 2024", "Q1 2024", "01/2024"
        import re
        if re.match(r'^(Q[1-4]\s*)?\d{4}$', text_lower) or \
           re.match(r'^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)', text_lower) or \
           re.match(r'^\d{1,2}[/\-\.]\d{2,4}', text_lower):
            return 'date', 'date', 0.90

        # Number patterns: "$1.2M", "42%", "1,234"
        if re.match(r'^[\$€£]?\d[\d,.]*[%MBKk]?$', text_lower.replace(' ', '')):
            return 'value', 'number', 0.85

    # 3. Font-size based inference (within a stage context)
    if has_text and font_size:
        if font_size >= 20:
            # Large text → likely a title or label
            if stage_idx is not None:
                return 'label', 'text', 0.75
            return 'title', 'text', 0.80
        elif font_size >= 12:
            if stage_idx is not None:
                return 'label', 'text', 0.70
            return 'subtitle', 'text', 0.70
        else:
            # Small text → description, date, or value
            return 'description', 'text', 0.60

    # 4. Size-based inference relative to stage
    if stage_idx is not None and stage_positions and stage_idx <= len(stage_positions):
        stage = stage_positions[stage_idx - 1]
        elem_area = xf['cx'] * xf['cy']
        stage_area = stage['cx'] * stage['cy']

        if stage_area > 0:
            area_ratio = elem_area / stage_area
            if area_ratio > 0.5:
                return 'container', 'shape', 0.60
            elif area_ratio < 0.05:
                return 'icon', 'icon', 0.65
            else:
                if has_text:
                    return 'description', 'text', 0.55

    # 5. Position-based inference for top-level elements
    if stage_idx is None:
        # Check if near top of slide (title region)
        if xf['y'] < 1200000:  # top ~1.3 inches
            if font_size and font_size >= 20:
                return 'title', 'text', 0.85
            elif font_size and font_size >= 12:
                return 'subtitle', 'text', 0.75
        # Check if near bottom (footer/source region)
        if xf['y'] > 5500000:  # bottom ~1.5 inches
            return 'footer', 'text', 0.65

    return '', '', 0.0


def _infer_content_roles_batch(sp_tree, parent_grp, desc, stage_positions,
                                spatial_metadata, verbose=False):
    """Infer content roles for all top-level elements.

    Uses annotations (name parser zone_type) when available.
    Falls back to spatial/visual/heuristic inference.

    Returns: dict keyed by element id(el) → {zone_type, content_type, confidence}
    """
    results = {}

    for el in sp_tree:
        if el is parent_grp:
            continue
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic'):
            continue

        name = _get_shape_name(el)
        xf = _get_xfrm(el)
        shape_type = _detect_shape_type(el)
        text, font_name, font_size, font_color = _get_text_info(el)
        has_text = bool(text)

        # Get spatial metadata using (name, x, y) key
        key = (name, xf['x'], xf['y'])
        spatial = spatial_metadata.get(key, {})
        stage_idx = spatial.get('stage_index')

        # Try annotation first (from name parser)
        parsed = parse_shape_name(name)
        anno_zone = parsed.get('zone_type', '')
        anno_content = parsed.get('content_type', '')

        if anno_zone:
            results[key] = {
                'zone_type': anno_zone,
                'content_type': anno_content or 'text',
                'confidence': 1.0,
                'source': 'annotation',
            }
            if verbose:
                print(f"    {name:<35} → {anno_zone} (annotation)")
            continue

        # Fall back to spatial/heuristic inference
        zone, content, conf = _infer_content_role(
            el, xf, stage_positions, stage_idx, desc,
            shape_type, has_text, text, font_size)

        if zone:
            results[key] = {
                'zone_type': zone,
                'content_type': content,
                'confidence': conf,
                'source': 'spatial_heuristic',
            }
            if verbose:
                print(f"    {name:<35} → {zone} ({content}, conf={conf:.2f})")
        else:
            results[key] = {
                'zone_type': '',
                'content_type': '',
                'confidence': 0.0,
                'source': 'unknown',
            }
            if verbose:
                print(f"    {name:<35} → UNKNOWN")

    return results


def _infer_stage_child_roles(stage_el, spatial_stage_idx, desc, stage_positions,
                              verbose=False):
    """Infer content roles for children within a stage group.

    Returns dict keyed by child name → {zone_type, content_type, confidence}
    """
    results = {}
    children = []

    for child in stage_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic'):
            continue
        children.append(child)

    if not children:
        return results

    for child in children:
        name = _get_shape_name(child)
        xf = _get_xfrm(child)
        shape_type = _detect_shape_type(child)
        text, font_name, font_size, font_color = _get_text_info(child)
        has_text = bool(text)

        # Try annotation first
        parsed = parse_shape_name(name)
        anno_zone = parsed.get('zone_type', '')

        if anno_zone:
            results[name] = {
                'zone_type': anno_zone,
                'content_type': parsed.get('content_type', 'text'),
                'confidence': 1.0,
                'source': 'annotation',
            }
            continue

        # Heuristic inference for stage children
        zone, content, conf = _infer_content_role(
            child, xf, stage_positions, spatial_stage_idx, desc,
            shape_type, has_text, text, font_size)

        results[name] = {
            'zone_type': zone or '',
            'content_type': content or '',
            'confidence': conf,
            'source': 'spatial_heuristic' if zone else 'unknown',
        }

    return results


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

    # Phase 2: Spatial auto-classification
    stage_positions = _compute_stage_slide_positions(parent_grp, desc)
    classified_elements, spatial_by_index = _spatial_auto_classify(
        sp_tree, parent_grp, desc, stage_positions,
        prs.slide_width, prs.slide_height, verbose=verbose)

    # Build a name→spatial lookup for use by the element storage loop.
    # Use (name, z_position) as key to handle duplicate names.
    spatial_by_name_z = {}
    for idx, (el, xf) in enumerate(classified_elements):
        name = _get_shape_name(el)
        meta = spatial_by_index.get(idx, {})
        key = (name, xf['x'], xf['y'])
        spatial_by_name_z[key] = meta

    # Phase 3: Content mapping (infer content roles)
    if verbose:
        print(f"\n  Content role inference:")
    content_roles = _infer_content_roles_batch(
        sp_tree, parent_grp, desc, stage_positions,
        spatial_by_name_z, verbose=verbose)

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

        # Phase 2: Use spatial metadata when available, name-parsed as fallback
        spatial_key = (name, xf['x'], xf['y'])
        spatial = spatial_by_name_z.get(spatial_key, {})
        elem_category = spatial.get('element_category') or parsed.get('category', 'other')
        elem_repeatable = spatial.get('is_repeatable', parsed.get('is_repeating', False))
        elem_stage_idx = spatial.get('stage_index') or parsed.get('item_index')
        elem_zone = spatial.get('zone_type') or parsed.get('zone_type', '')

        # Phase 3: Content role inference (annotation → spatial heuristic)
        content_role = content_roles.get(spatial_key, {})
        if content_role.get('zone_type') and not elem_zone:
            elem_zone = content_role['zone_type']

        # If name parser found specific info, prefer it (annotations are authoritative)
        if parsed.get('is_repeating') and parsed.get('item_index'):
            elem_repeatable = True
            elem_stage_idx = parsed['item_index']
        if parsed.get('category') not in (None, 'other'):
            elem_category = parsed['category']
        if parsed.get('zone_type'):
            elem_zone = parsed['zone_type']

        elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=name,
            semantic_pattern=_make_semantic_pattern(parsed),
            element_category=elem_category,
            zone_type=elem_zone,
            is_repeatable=elem_repeatable,
            stage_index=elem_stage_idx,
            repeat_axis=desc.axis,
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

    # Build XML index → spatial index mapping from the descriptor.
    # For horizontal layouts, XML order may differ from left-to-right spatial order.
    # unit_xml_order[spatial_idx] = xml_idx, so invert it:
    xml_to_spatial = {}
    if desc.unit_xml_order:
        for spatial_idx, xml_idx in enumerate(desc.unit_xml_order):
            xml_to_spatial[xml_idx] = spatial_idx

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

        # Use spatial order for stage index (handles horizontal templates where
        # XML order is reversed). Falls back to XML order if no mapping.
        spatial_stage = xml_to_spatial.get(si, si) + 1

        stage_elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=stage_name,
            semantic_pattern=_make_semantic_pattern(parsed) or f"Stage {{N}} Group",
            element_category='structural',
            zone_type='',
            is_repeatable=True,
            stage_index=spatial_stage,
            repeat_axis=desc.axis,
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
            print(f"  [{element_count}] Stage {spatial_stage}: {stage_name} ({shape_type})")

        # Store child shapes of this stage group
        # Phase 3: Infer content roles for stage children
        child_roles = _infer_stage_child_roles(
            stage_el, spatial_stage, desc, stage_positions,
            verbose=verbose)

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

                # Phase 3: Use inferred role when annotation is absent
                child_zone = child_parsed.get('zone_type', '')
                if not child_zone:
                    role = child_roles.get(child_name, {})
                    child_zone = role.get('zone_type', '')
                child_category = child_parsed.get('category', 'other')
                if child_category == 'other' and child_zone:
                    child_category = 'content'

                child_elem = ShapeElement(
                    id=str(uuid.uuid4()),
                    template_id=template_id,
                    semantic_name=child_name,
                    semantic_pattern=_make_semantic_pattern(child_parsed),
                    element_category=child_category,
                    zone_type=child_zone,
                    is_repeatable=True,
                    stage_index=spatial_stage,
                    repeat_axis=desc.axis,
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
