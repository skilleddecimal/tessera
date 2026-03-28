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
import logging
import math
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
    find_repeating_structure, detect_unit_tag, NS,
    compute_element_coverage,
)
from slide_analyzer import (
    classify_elements as sa_classify, compute_metadata as sa_metadata,
    extract_theme_colors, export_svg, Role, SlideMetadata,
)
from enhanced_extraction import (
    extract_gradient_info, extract_effects, extract_typography,
    extract_border_style, extract_curve_aware_path, extract_opacity,
    extract_fill, extract_flip, GradientInfo, ShapeEffects,
    TypographyInfo, BorderStyle,
)
from repeat_family_detector import detect_companion_families

log = logging.getLogger(__name__)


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


def _resolve_scheme_color(scheme_el):
    """Resolve a schemeClr element to hex RGB using the current theme.

    Falls back to standard Office defaults if theme is not available.
    """
    val = scheme_el.get('val', '')
    _SCHEME_DEFAULTS = {
        'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
        'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
        'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
        'bg1': 'FFFFFF', 'bg2': 'E7E6E6', 'tx1': '000000', 'tx2': '44546A',
        'hlink': '0563C1', 'folHlink': '954F72',
    }
    # Try enhanced_extraction's theme color resolver first
    try:
        from enhanced_extraction import get_theme_color
        resolved = get_theme_color(val)
        if resolved:
            return resolved
    except Exception:
        pass
    return _SCHEME_DEFAULTS.get(val, '')


def _get_fill_info(el):
    """Extract fill type and colors from shape.

    C6 Fix: Handles both srgbClr (direct RGB) and schemeClr (theme colors).
    """
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        sp_pr = el.find('{%s}grpSpPr' % NS['p'])
    if sp_pr is None:
        # Also check a: namespace (for elements inside groups)
        sp_pr = el.find('{%s}spPr' % NS['a'])
    if sp_pr is None:
        return 'none', []

    solid = sp_pr.find('{%s}solidFill' % NS['a'])
    if solid is not None:
        srgb = solid.find('{%s}srgbClr' % NS['a'])
        if srgb is not None:
            return 'solid', [srgb.get('val', '000000')]
        scheme = solid.find('{%s}schemeClr' % NS['a'])
        if scheme is not None:
            resolved = _resolve_scheme_color(scheme)
            if resolved:
                return 'solid', [resolved]
        return 'solid', []

    grad = sp_pr.find('{%s}gradFill' % NS['a'])
    if grad is not None:
        colors = []
        for gs in grad.findall('.//{%s}gs' % NS['a']):
            srgb = gs.find('{%s}srgbClr' % NS['a'])
            if srgb is not None:
                colors.append(srgb.get('val', '000000'))
            else:
                scheme = gs.find('{%s}schemeClr' % NS['a'])
                if scheme is not None:
                    resolved = _resolve_scheme_color(scheme)
                    if resolved:
                        colors.append(resolved)
        return 'gradient', colors

    return 'none', []


def _get_text_info(el):
    """Extract text content from shape.

    C6 Fix: Resolves both srgbClr and schemeClr for font colors.
    """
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
        solid_fill = rpr.find('{%s}solidFill' % NS['a'])
        if solid_fill is not None:
            srgb = solid_fill.find('{%s}srgbClr' % NS['a'])
            if srgb is not None:
                font_color = srgb.get('val', '')
            else:
                scheme = solid_fill.find('{%s}schemeClr' % NS['a'])
                if scheme is not None:
                    font_color = _resolve_scheme_color(scheme)
        break  # Use first run

    return text, font_name, font_size, font_color


def _get_rich_text_info(el):
    """Extract rich text properties from shape element.

    Returns dict with:
        text_runs: list of {text, font_name, font_size, font_color, bold, italic, underline}
        paragraph_count: int
        line_spacing: float (points, 0=default)
        space_before: float (points)
        space_after: float (points)
        text_inset: {left, top, right, bottom} in EMU
        text_wrap: str
        auto_fit: str
    """
    A = NS['a']
    P = NS['p']
    result = {
        'text_runs': [],
        'paragraph_count': 0,
        'line_spacing': 0.0,
        'space_before': 0.0,
        'space_after': 0.0,
        'text_inset': {'left': 91440, 'top': 45720, 'right': 91440, 'bottom': 45720},
        'text_wrap': 'wrap',
        'auto_fit': 'normal',
    }

    # txBody can be in p: namespace (sp within slide) or a: namespace (inside groups)
    tx_body = el.find('{%s}txBody' % P)
    if tx_body is None:
        tx_body = el.find('{%s}txBody' % A)
    if tx_body is None:
        tx_body = el.find('.//{%s}txBody' % P)
    if tx_body is None:
        tx_body = el.find('.//{%s}txBody' % A)
    if tx_body is None:
        return result

    # --- Body properties (text inset, wrap, auto-fit) ---
    body_pr = tx_body.find('{%s}bodyPr' % A)
    if body_pr is not None:
        # Text inset (margins)
        for attr, key in [('lIns', 'left'), ('tIns', 'top'), ('rIns', 'right'), ('bIns', 'bottom')]:
            val = body_pr.get(attr)
            if val:
                result['text_inset'][key] = int(val)

        # Wrap mode
        wrap = body_pr.get('wrap')
        if wrap:
            result['text_wrap'] = wrap  # "square", "none"

        # Auto-fit
        if body_pr.find('{%s}spAutoFit' % A) is not None:
            result['auto_fit'] = 'shrink'
        elif body_pr.find('{%s}noAutofit' % A) is not None:
            result['auto_fit'] = 'none'
        else:
            result['auto_fit'] = 'normal'

    # --- Paragraphs ---
    paragraphs = tx_body.findall('{%s}p' % A)
    result['paragraph_count'] = len(paragraphs)

    for p_idx, para in enumerate(paragraphs):
        # Paragraph properties (spacing)
        p_pr = para.find('{%s}pPr' % A)
        if p_pr is not None and p_idx == 0:
            # Line spacing
            lnSpc = p_pr.find('{%s}lnSpc/{%s}spcPts' % (A, A))
            if lnSpc is not None:
                val = lnSpc.get('val')
                if val:
                    result['line_spacing'] = int(val) / 100.0  # hundredths of pt -> pt

            lnSpc_pct = p_pr.find('{%s}lnSpc/{%s}spcPct' % (A, A))
            if lnSpc_pct is not None:
                val = lnSpc_pct.get('val')
                if val:
                    # Store as negative to indicate percentage (e.g., -120 = 120%)
                    result['line_spacing'] = -int(val) / 1000.0

            # Space before
            spc_bef = p_pr.find('{%s}spcBef/{%s}spcPts' % (A, A))
            if spc_bef is not None:
                val = spc_bef.get('val')
                if val:
                    result['space_before'] = int(val) / 100.0

            # Space after
            spc_aft = p_pr.find('{%s}spcAft/{%s}spcPts' % (A, A))
            if spc_aft is not None:
                val = spc_aft.get('val')
                if val:
                    result['space_after'] = int(val) / 100.0

        # Runs within paragraph
        for run in para.findall('{%s}r' % A):
            run_text = ''
            t_el = run.find('{%s}t' % A)
            if t_el is not None and t_el.text:
                run_text = t_el.text

            rpr = run.find('{%s}rPr' % A)
            run_info = {
                'text': run_text,
                'font_name': '',
                'font_size': 0,
                'font_color': '',
                'bold': False,
                'italic': False,
                'underline': False,
            }

            if rpr is not None:
                # Font name
                latin = rpr.find('{%s}latin' % A)
                if latin is not None:
                    run_info['font_name'] = latin.get('typeface', '')

                # Font size
                sz = rpr.get('sz')
                if sz:
                    run_info['font_size'] = int(sz) // 100

                # Font color
                solid = rpr.find('{%s}solidFill/{%s}srgbClr' % (A, A))
                if solid is not None:
                    run_info['font_color'] = solid.get('val', '')

                # Bold
                b = rpr.get('b')
                if b and b in ('1', 'true'):
                    run_info['bold'] = True

                # Italic
                i = rpr.get('i')
                if i and i in ('1', 'true'):
                    run_info['italic'] = True

                # Underline
                u = rpr.get('u')
                if u and u not in ('none', ''):
                    run_info['underline'] = True

            if run_text:
                result['text_runs'].append(run_info)

    return result


def _estimate_max_chars(width_emu, height_emu, font_size_pt, line_spacing=0.0):
    """Estimate max characters that fit in a text box.

    Uses approximate character width based on font size.
    Average character width ~ 0.5 * font_size in points.
    1 point = 12700 EMU.
    """
    if not font_size_pt or font_size_pt < 4:
        font_size_pt = 12  # default assumption

    EMU_PER_PT = 12700
    char_width_emu = int(font_size_pt * 0.55 * EMU_PER_PT)  # avg char width

    if line_spacing and line_spacing > 0:
        line_height_emu = int(line_spacing * EMU_PER_PT)
    else:
        line_height_emu = int(font_size_pt * 1.2 * EMU_PER_PT)  # 120% default

    if char_width_emu <= 0 or line_height_emu <= 0:
        return 0

    chars_per_line = max(1, width_emu // char_width_emu)
    num_lines = max(1, height_emu // line_height_emu)

    return int(chars_per_line * num_lines)


def _infer_content_hint(zone_type, font_size, text_content, width_emu, height_emu, stage_idx):
    """Infer the content_hint from zone_type, font_size, and context.

    Returns one of: title, subtitle, heading, body, label, date, number, description,
                    callout_title, callout_body
    """
    # Direct zone_type mappings
    zone_map = {
        'title': 'title',
        'subtitle': 'subtitle',
        'date': 'date',
        'value': 'number',
        'callout_title': 'callout_title',
        'callout_description': 'callout_body',
        'footer': 'body',
        'photo': 'image',
        'icon': 'icon',
        'decorative': 'decorative',
        'container': 'structural',
    }
    if zone_type in zone_map:
        return zone_map[zone_type]

    # For 'label' and 'description' zones, refine based on font size
    if zone_type == 'label':
        if font_size and font_size >= 20:
            return 'heading'
        if font_size and font_size >= 14:
            return 'label'
        return 'label'

    if zone_type == 'description':
        return 'description'

    if zone_type == 'callout':
        # Mixed callout - could be title+body
        return 'callout_title'

    # Fallback: use font size
    if font_size:
        if font_size >= 24:
            return 'title'
        if font_size >= 18:
            return 'heading' if stage_idx is not None else 'subtitle'
        if font_size >= 12:
            return 'label' if stage_idx is not None else 'body'
        return 'description'

    return ''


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


def _extract_connector_topology(el):
    """Phase 2A: Extract connector topology from a cxnSp element.

    Reads stCxn/endCxn attributes to determine which shapes the connector
    links and at which connection site index.

    Returns:
        dict with keys: start_id, end_id, start_site, end_site, connector_type
        or empty dict if not a connector.
    """
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag != 'cxnSp':
        return {}

    A = NS['a']
    P = NS['p']
    result = {}

    # Read connection references from nvCxnSpPr/cNvCxnSpPr
    nv = el.find('{%s}nvCxnSpPr/{%s}cNvCxnSpPr' % (P, P))
    if nv is not None:
        st_cxn = nv.find('{%s}stCxn' % A)
        if st_cxn is not None:
            result['start_id'] = st_cxn.get('id', '')
            result['start_site'] = int(st_cxn.get('idx', 0))
        end_cxn = nv.find('{%s}endCxn' % A)
        if end_cxn is not None:
            result['end_id'] = end_cxn.get('id', '')
            result['end_site'] = int(end_cxn.get('idx', 0))

    # Read connector preset type
    sp_pr = el.find('{%s}spPr' % P)
    if sp_pr is not None:
        prst_geom = sp_pr.find('{%s}prstGeom' % A)
        if prst_geom is not None:
            result['connector_type'] = prst_geom.get('prst', '')

    return result


def _extract_text_scaling_rules(el, xf):
    """Phase 3A: Extract text scaling rules from a shape element.

    Computes font_to_area_ratio, source_font_size, and autofit_type.

    Args:
        el: The XML element (sp, grpSp, etc.)
        xf: Dict with cx, cy keys (shape dimensions in EMU).

    Returns:
        (font_to_area_ratio, source_font_size, autofit_type) tuple.
        Values are None when no text is present.
    """
    A = NS['a']
    P = NS['p']

    # Find all text runs and extract max font size
    max_font_size = 0
    for rpr in el.iter('{%s}rPr' % A):
        sz = rpr.get('sz')
        if sz:
            try:
                max_font_size = max(max_font_size, int(sz))
            except (ValueError, TypeError):
                pass

    if max_font_size == 0:
        return None, None, None

    # Compute area and ratio
    area = xf.get('cx', 0) * xf.get('cy', 0)
    if area <= 0:
        return None, max_font_size, None

    import math as _math
    font_to_area_ratio = max_font_size / _math.sqrt(area)

    # Detect autofit type
    autofit_type = "none"
    for body_pr in el.iter('{%s}bodyPr' % A):
        if body_pr.find('{%s}spAutoFit' % A) is not None:
            autofit_type = "spAutoFit"
        elif body_pr.find('{%s}normAutofit' % A) is not None:
            autofit_type = "normAutofit"
        break

    return font_to_area_ratio, max_font_size, autofit_type


def _extract_graphicframe_info(el):
    """Phase 4A: Classify graphicFrame element by subtype.

    Returns:
        dict with keys: graphicframe_type, smartart_node_count
        or empty dict if not a graphicFrame.
    """
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag != 'graphicFrame':
        return {}

    A = NS['a']
    P = NS['p']
    result = {'graphicframe_type': 'other', 'smartart_node_count': 0}

    # Check graphic child for URI-based classification
    graphic = el.find('{%s}graphic' % A)
    if graphic is not None:
        graphic_data = graphic.find('{%s}graphicData' % A)
        if graphic_data is not None:
            uri = graphic_data.get('uri', '')
            if 'diagram' in uri:
                result['graphicframe_type'] = 'smartart'
            elif 'chart' in uri:
                result['graphicframe_type'] = 'chart'
            elif 'table' in uri:
                result['graphicframe_type'] = 'table'

    # Check for a:tbl (table without URI hint)
    if result['graphicframe_type'] == 'other':
        if el.find('.//{%s}tbl' % A) is not None:
            result['graphicframe_type'] = 'table'

    return result


def _extract_animations(slide_el):
    """Phase 11A: Extract animation and transition data from a slide element.

    Parses p:timing tree and p:transition, returning a serializable dict.

    Args:
        slide_el: The slide XML element (p:sld)

    Returns:
        dict with 'timing_xml' (raw XML string of p:timing),
        'transition_xml' (raw XML string of p:transition),
        'animation_targets' (list of {spid, effect_type} dicts),
        or empty dict if no animations/transitions found.
    """
    P = NS['p']
    result = {}

    # Extract p:timing (animation tree)
    timing = slide_el.find('{%s}timing' % P)
    if timing is not None:
        try:
            timing_xml = etree.tostring(timing, encoding='unicode')
            result['timing_xml'] = timing_xml

            # Parse animation targets for remapping
            targets = []
            for sp_tgt in timing.iter('{%s}spTgt' % P):
                spid = sp_tgt.get('spid', '')
                if spid:
                    # Try to determine animation type from parent context
                    targets.append({'spid': spid})
            result['animation_targets'] = targets
        except Exception:
            pass

    # Extract p:transition
    transition = slide_el.find('{%s}transition' % P)
    if transition is not None:
        try:
            result['transition_xml'] = etree.tostring(transition, encoding='unicode')
        except Exception:
            pass

    return result


def _extract_enhanced(el, prs=None):
    """Extract enhanced metadata from a shape element using enhanced_extraction.

    Returns a dict with:
      - path_data_json: JSON string with path ops + enhanced metadata
      - fill_angle: gradient angle (float)
      - stroke_color: border color (str)
      - stroke_width: border width (float)
      - opacity: fill opacity (float)
      - text_anchor: text alignment (str)
      - text_valign: vertical alignment (str)
      - rotation: rotation angle (float)
    """
    result = {
        'path_data_json': '',
        'fill_angle': 0.0,
        'stroke_color': '',
        'stroke_width': 0.0,
        'opacity': 1.0,
        'text_anchor': '',
        'text_valign': '',
        'rotation': 0.0,
    }

    # Build a python-pptx shape proxy for enhanced_extraction functions.
    # Those functions expect a python-pptx shape object, not raw lxml.
    # We work with lxml directly since we have raw XML elements.
    enhanced_meta = {}

    # --- Path operations (for freeform/custGeom shapes) ---
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        sp_pr = el.find('{%s}grpSpPr' % NS['p'])

    if sp_pr is not None:
        cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
        if cust_geom is not None:
            path_ops = _extract_path_ops_from_xml(cust_geom)
            if path_ops:
                enhanced_meta['path_ops'] = path_ops

        # --- Gradient info ---
        grad_fill = sp_pr.find('{%s}gradFill' % NS['a'])
        if grad_fill is not None:
            grad_info = _parse_gradient_xml(grad_fill)
            if grad_info:
                enhanced_meta['gradient'] = grad_info
                result['fill_angle'] = grad_info.get('angle', 0.0)

        # --- Border/stroke ---
        ln = sp_pr.find('{%s}ln' % NS['a'])
        if ln is not None:
            border = _parse_border_xml(ln)
            if border:
                enhanced_meta['border'] = border
                result['stroke_color'] = border.get('color', '')
                result['stroke_width'] = border.get('width', 0.0)

        # --- Opacity ---
        solid_fill = sp_pr.find('{%s}solidFill' % NS['a'])
        if solid_fill is not None:
            alpha_el = solid_fill.find('.//{%s}alpha' % NS['a'])
            if alpha_el is not None:
                val = alpha_el.get('val', '100000')
                result['opacity'] = int(val) / 100000.0
        if grad_fill is not None:
            # Use first stop's alpha
            for gs in grad_fill.findall('.//{%s}gs' % NS['a']):
                alpha_el = gs.find('.//{%s}alpha' % NS['a'])
                if alpha_el is not None:
                    val = alpha_el.get('val', '100000')
                    result['opacity'] = int(val) / 100000.0
                    break

        # --- Effects (shadow, glow, 3D) ---
        effect_lst = sp_pr.find('{%s}effectLst' % NS['a'])
        if effect_lst is not None:
            effects = _parse_effects_xml(effect_lst)
            if effects:
                enhanced_meta['effects'] = effects

        # --- 3D scene/shape properties ---
        scene3d = sp_pr.find('{%s}scene3d' % NS['a'])
        sp3d = sp_pr.find('{%s}sp3d' % NS['a'])
        if scene3d is not None or sp3d is not None:
            effect_3d = _parse_3d_xml(scene3d, sp3d)
            if effect_3d:
                enhanced_meta.setdefault('effects', {})['3d'] = effect_3d

        # --- Preset geometry type ---
        prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
        if prst_geom is not None:
            prst_name = prst_geom.get('prst', '')
            if prst_name:
                enhanced_meta['preset_geom'] = prst_name
                # Extract adjustment guides
                avLst = prst_geom.find('{%s}avLst' % NS['a'])
                if avLst is not None:
                    guides = {}
                    for gd in avLst.findall('{%s}gd' % NS['a']):
                        guides[gd.get('name', '')] = gd.get('fmla', '')
                    if guides:
                        enhanced_meta['adj_guides'] = guides

    # --- Rotation ---
    xfrm = el.find('{%s}spPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is None:
        xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is not None:
        rot = xfrm.get('rot')
        if rot:
            result['rotation'] = int(rot) / 60000.0  # 60000ths of a degree → degrees
        flip_h = xfrm.get('flipH', '0')
        flip_v = xfrm.get('flipV', '0')
        if flip_h == '1':
            enhanced_meta['flip_h'] = True
        if flip_v == '1':
            enhanced_meta['flip_v'] = True

    # --- Text formatting ---
    txBody = el.find('.//{%s}txBody' % NS['a'])
    if txBody is not None:
        body_pr = txBody.find('{%s}bodyPr' % NS['a'])
        if body_pr is not None:
            anchor = body_pr.get('anchor', '')
            if anchor:
                result['text_valign'] = anchor  # t, ctr, b
            wrap = body_pr.get('wrap', '')
            inset = {}
            for attr in ('lIns', 'tIns', 'rIns', 'bIns'):
                v = body_pr.get(attr)
                if v:
                    inset[attr] = int(v)
            if inset:
                enhanced_meta['text_insets'] = inset

        # Typography details from first paragraph
        for p in txBody.findall('{%s}p' % NS['a']):
            pPr = p.find('{%s}pPr' % NS['a'])
            if pPr is not None:
                algn = pPr.get('algn', '')
                if algn:
                    result['text_anchor'] = algn  # l, ctr, r, just
                lnSpc = pPr.find('{%s}lnSpc/{%s}spcPct' % (NS['a'], NS['a']))
                if lnSpc is not None:
                    enhanced_meta['line_spacing'] = int(lnSpc.get('val', '100000')) / 1000.0

            # Run properties (bold, italic, etc.)
            for r in p.findall('{%s}r' % NS['a']):
                rPr = r.find('{%s}rPr' % NS['a'])
                if rPr is not None:
                    if rPr.get('b') == '1':
                        enhanced_meta['font_bold'] = True
                    if rPr.get('i') == '1':
                        enhanced_meta['font_italic'] = True
                    if rPr.get('u') and rPr.get('u') != 'none':
                        enhanced_meta['font_underline'] = rPr.get('u')
                    spc = rPr.get('spc')
                    if spc:
                        enhanced_meta['char_spacing'] = int(spc)
                    break  # Use first run
            break  # Use first paragraph

    # --- Classify treatment type ---
    treatment = _classify_treatment(enhanced_meta, el)
    if treatment != 'unknown':
        enhanced_meta['treatment_type'] = treatment

    # Build the JSON payload
    if enhanced_meta:
        result['path_data_json'] = json.dumps(enhanced_meta)

    return result


def _extract_path_ops_from_xml(cust_geom):
    """Extract path operations from custGeom XML into structured list.

    Returns list of dicts like:
      [{"op": "moveTo", "x": 0, "y": 0},
       {"op": "lnTo", "x": 100, "y": 0},
       {"op": "cubicBezTo", "cp1": [x1,y1], "cp2": [x2,y2], "end": [x3,y3]},
       {"op": "arcTo", "hR": 50, "wR": 50, "stAng": 0, "swAng": 180},
       {"op": "close"}]
    Coordinates are in the path's own coordinate system (from pathLst).
    """
    NS_A = NS['a']
    path_lst = cust_geom.find('{%s}pathLst' % NS_A)
    if path_lst is None:
        return []

    all_path_ops = []
    for path_el in path_lst.findall('{%s}path' % NS_A):
        # Get the path's viewbox (w, h attributes)
        vw = int(path_el.get('w', 0))
        vh = int(path_el.get('h', 0))
        ops = []

        for child in path_el:
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag

            if tag == 'moveTo':
                pt = child.find('{%s}pt' % NS_A)
                if pt is not None:
                    ops.append({
                        'op': 'moveTo',
                        'x': int(pt.get('x', 0)),
                        'y': int(pt.get('y', 0)),
                    })
            elif tag == 'lnTo':
                pt = child.find('{%s}pt' % NS_A)
                if pt is not None:
                    ops.append({
                        'op': 'lnTo',
                        'x': int(pt.get('x', 0)),
                        'y': int(pt.get('y', 0)),
                    })
            elif tag == 'cubicBezTo':
                pts = child.findall('{%s}pt' % NS_A)
                if len(pts) >= 3:
                    ops.append({
                        'op': 'cubicBezTo',
                        'cp1': [int(pts[0].get('x', 0)), int(pts[0].get('y', 0))],
                        'cp2': [int(pts[1].get('x', 0)), int(pts[1].get('y', 0))],
                        'end': [int(pts[2].get('x', 0)), int(pts[2].get('y', 0))],
                    })
            elif tag == 'quadBezTo':
                pts = child.findall('{%s}pt' % NS_A)
                if len(pts) >= 2:
                    ops.append({
                        'op': 'quadBezTo',
                        'cp': [int(pts[0].get('x', 0)), int(pts[0].get('y', 0))],
                        'end': [int(pts[1].get('x', 0)), int(pts[1].get('y', 0))],
                    })
            elif tag == 'arcTo':
                ops.append({
                    'op': 'arcTo',
                    'wR': int(child.get('wR', 0)),
                    'hR': int(child.get('hR', 0)),
                    'stAng': int(child.get('stAng', 0)),
                    'swAng': int(child.get('swAng', 0)),
                })
            elif tag == 'close':
                ops.append({'op': 'close'})

        if ops:
            all_path_ops.append({
                'viewbox': {'w': vw, 'h': vh},
                'ops': ops,
            })

    return all_path_ops


def _parse_gradient_xml(grad_fill):
    """Parse gradient fill XML into structured dict."""
    NS_A = NS['a']
    info = {'type': 'linear', 'angle': 0.0, 'stops': []}

    # Linear gradient angle
    lin = grad_fill.find('{%s}lin' % NS_A)
    if lin is not None:
        ang = lin.get('ang', '0')
        info['angle'] = int(ang) / 60000.0  # 60000ths of a degree
        info['type'] = 'linear'

    # Radial/path gradient
    path = grad_fill.find('{%s}path' % NS_A)
    if path is not None:
        info['type'] = path.get('path', 'rect')  # rect, circle, shape

    # Gradient stops
    gs_lst = grad_fill.find('{%s}gsLst' % NS_A)
    if gs_lst is not None:
        for gs in gs_lst.findall('{%s}gs' % NS_A):
            stop = {'position': int(gs.get('pos', '0')) / 1000.0}
            srgb = gs.find('{%s}srgbClr' % NS_A)
            if srgb is not None:
                stop['color'] = srgb.get('val', '000000')
                alpha_el = srgb.find('{%s}alpha' % NS_A)
                if alpha_el is not None:
                    stop['alpha'] = int(alpha_el.get('val', '100000')) / 100000.0
                else:
                    stop['alpha'] = 1.0
            else:
                scheme = gs.find('{%s}schemeClr' % NS_A)
                if scheme is not None:
                    stop['scheme'] = scheme.get('val', '')
                    stop['alpha'] = 1.0
                    # Check for transforms (lumMod, lumOff, etc.)
                    for mod in scheme:
                        mod_tag = mod.tag.split('}')[-1]
                        stop[mod_tag] = int(mod.get('val', '0')) / 1000.0
            info['stops'].append(stop)

    return info if info['stops'] else None


def _parse_border_xml(ln):
    """Parse line/border XML into structured dict."""
    NS_A = NS['a']
    border = {'width': 0.0, 'color': '', 'dash': 'solid'}

    w = ln.get('w')
    if w:
        border['width'] = int(w) / 12700.0  # EMU → pt

    solid = ln.find('{%s}solidFill/{%s}srgbClr' % (NS_A, NS_A))
    if solid is not None:
        border['color'] = solid.get('val', '')
    else:
        solid = ln.find('{%s}solidFill/{%s}schemeClr' % (NS_A, NS_A))
        if solid is not None:
            border['scheme_color'] = solid.get('val', '')

    prst_dash = ln.find('{%s}prstDash' % NS_A)
    if prst_dash is not None:
        border['dash'] = prst_dash.get('val', 'solid')

    return border if border['width'] > 0 or border['color'] else None


def _parse_effects_xml(effect_lst):
    """Parse effectLst XML into structured dict."""
    NS_A = NS['a']
    effects = {}

    # Outer shadow
    outer = effect_lst.find('{%s}outerShdw' % NS_A)
    if outer is not None:
        shadow = {
            'type': 'outer',
            'blur': int(outer.get('blurRad', '0')) / 12700.0,
            'dist': int(outer.get('dist', '0')) / 12700.0,
            'dir': int(outer.get('dir', '0')) / 60000.0,
        }
        srgb = outer.find('{%s}srgbClr' % NS_A)
        if srgb is not None:
            shadow['color'] = srgb.get('val', '000000')
            alpha_el = srgb.find('{%s}alpha' % NS_A)
            if alpha_el is not None:
                shadow['alpha'] = int(alpha_el.get('val', '100000')) / 100000.0
        effects['shadow'] = shadow

    # Inner shadow
    inner = effect_lst.find('{%s}innerShdw' % NS_A)
    if inner is not None:
        shadow = {
            'type': 'inner',
            'blur': int(inner.get('blurRad', '0')) / 12700.0,
            'dist': int(inner.get('dist', '0')) / 12700.0,
            'dir': int(inner.get('dir', '0')) / 60000.0,
        }
        srgb = inner.find('{%s}srgbClr' % NS_A)
        if srgb is not None:
            shadow['color'] = srgb.get('val', '000000')
        effects['inner_shadow'] = shadow

    # Glow
    glow = effect_lst.find('{%s}glow' % NS_A)
    if glow is not None:
        glow_info = {'radius': int(glow.get('rad', '0')) / 12700.0}
        srgb = glow.find('{%s}srgbClr' % NS_A)
        if srgb is not None:
            glow_info['color'] = srgb.get('val', 'FFFF00')
        effects['glow'] = glow_info

    # Soft edges
    soft = effect_lst.find('{%s}softEdge' % NS_A)
    if soft is not None:
        effects['soft_edges'] = int(soft.get('rad', '0')) / 12700.0

    # Reflection
    reflection = effect_lst.find('{%s}reflection' % NS_A)
    if reflection is not None:
        effects['reflection'] = {
            'blur': int(reflection.get('blurRad', '0')) / 12700.0,
            'dist': int(reflection.get('dist', '0')) / 12700.0,
            'dir': int(reflection.get('dir', '0')) / 60000.0,
        }

    return effects if effects else None


def _parse_3d_xml(scene3d, sp3d):
    """Parse 3D scene and shape properties."""
    NS_A = NS['a']
    info = {}

    if sp3d is not None:
        bevel_t = sp3d.find('{%s}bevelT' % NS_A)
        if bevel_t is not None:
            info['bevel'] = {
                'type': bevel_t.get('prst', 'circle'),
                'width': int(bevel_t.get('w', '0')) / 12700.0,
                'height': int(bevel_t.get('h', '0')) / 12700.0,
            }
        depth = sp3d.get('extrusionH')
        if depth:
            info['depth'] = int(depth) / 12700.0

    if scene3d is not None:
        light_rig = scene3d.find('{%s}lightRig' % NS_A)
        if light_rig is not None:
            info['lighting'] = light_rig.get('rig', 'balanced')
            info['lighting_dir'] = light_rig.get('dir', 'tl')

    return info if info else None


def _classify_treatment(enhanced_meta, el):
    """Classify the visual treatment type from extracted metadata.

    Returns one of: flat, outline, gradient, glass, neon, 3d, duotone, unknown
    """
    has_gradient = 'gradient' in enhanced_meta
    has_effects = 'effects' in enhanced_meta
    has_shadow = has_effects and 'shadow' in enhanced_meta.get('effects', {})
    has_glow = has_effects and 'glow' in enhanced_meta.get('effects', {})
    has_3d = has_effects and '3d' in enhanced_meta.get('effects', {})
    has_border = 'border' in enhanced_meta

    # Check fill type from the element
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        sp_pr = el.find('{%s}grpSpPr' % NS['p'])
    has_solid_fill = sp_pr is not None and sp_pr.find('{%s}solidFill' % NS['a']) is not None
    has_no_fill = sp_pr is not None and sp_pr.find('{%s}noFill' % NS['a']) is not None

    # 3D treatment (bevel, extrusion, or 3D lighting)
    if has_3d:
        return '3d'

    # Neon/glow treatment
    if has_glow:
        return 'neon'

    # Glass treatment (gradient with high-alpha overlay patterns)
    if has_gradient:
        grad = enhanced_meta.get('gradient', {})
        stops = grad.get('stops', [])
        # Glass typically has stops with varying alpha
        has_alpha_variation = any(s.get('alpha', 1.0) < 0.8 for s in stops)
        if has_alpha_variation:
            return 'glass'
        return 'gradient'

    # Outline treatment (no fill + visible border)
    if has_no_fill and has_border:
        return 'outline'

    # Flat (solid fill, no effects)
    if has_solid_fill and not has_effects:
        return 'flat'

    # 3D via shadow sub-shapes (layered shapes creating depth)
    if has_shadow:
        return '3d'

    return 'unknown'


# =============================================================================
# Phase 17: Scope, Attachment, Confidence, Normalized Names
# =============================================================================

def _compute_element_scope(elem_xf, stage_positions, slide_w=12192000, slide_h=6858000):
    """Returns ("slide"|"local"|"global", proximity_score).

    Phase 17 Phase 2B: Determine spatial scope of an element relative to
    the infographic hull.
    """
    if not stage_positions:
        return "global", 0.0

    # Infographic hull = AABB of all stage positions + 20% margin
    hull_x_min = min(s['x'] for s in stage_positions)
    hull_y_min = min(s['y'] for s in stage_positions)
    hull_x_max = max(s['x'] + s['cx'] for s in stage_positions)
    hull_y_max = max(s['y'] + s['cy'] for s in stage_positions)

    hull_w = hull_x_max - hull_x_min
    hull_h = hull_y_max - hull_y_min
    margin_x = hull_w * 0.20
    margin_y = hull_h * 0.20

    hull_x_min -= margin_x
    hull_y_min -= margin_y
    hull_x_max += margin_x
    hull_y_max += margin_y

    # Element center
    cx = elem_xf['x'] + elem_xf['cx'] / 2
    cy = elem_xf['y'] + elem_xf['cy'] / 2

    # Slide regions: top 15% or bottom 10%
    if cy < slide_h * 0.15 or cy > slide_h * 0.90:
        return "slide", 1.0

    # Inside hull → local
    if hull_x_min <= cx <= hull_x_max and hull_y_min <= cy <= hull_y_max:
        # Proximity score: distance from hull center, normalized
        hull_cx = (hull_x_min + hull_x_max) / 2
        hull_cy = (hull_y_min + hull_y_max) / 2
        dist = ((cx - hull_cx) ** 2 + (cy - hull_cy) ** 2) ** 0.5
        max_dist = ((hull_w / 2 + margin_x) ** 2 + (hull_h / 2 + margin_y) ** 2) ** 0.5
        score = 1.0 - (dist / max_dist if max_dist else 0)
        return "local", score

    return "global", 0.0


def _compute_membership_score(elem_xf, stage_positions, stage_elements, desc,
                               all_elements=None, elem_category=None):
    """Phase 20: Compute infographic membership score (0.0-1.0).

    5 components:
    1. Group affinity — shares parent group with known units
    2. Proximity to hull — distance to nearest unit or infographic hull
    3. Alignment with family — on progression axis band
    4. Repeatability — feature vector similarity to siblings
    5. Style coherence — (simplified: non-decorative category bonus)
    """
    if not stage_positions:
        return 0.0

    # -- Component 1: Group affinity (simplified: stage_unit/companion = 1.0) --
    group_affinity = 0.0
    if elem_category in ('content', 'visual'):
        group_affinity = 0.7
    elif elem_category == 'structural':
        group_affinity = 0.4

    # -- Component 2: Proximity to hull --
    hull_x_min = min(s['x'] for s in stage_positions)
    hull_y_min = min(s['y'] for s in stage_positions)
    hull_x_max = max(s['x'] + s['cx'] for s in stage_positions)
    hull_y_max = max(s['y'] + s['cy'] for s in stage_positions)
    hull_w = hull_x_max - hull_x_min
    hull_h = hull_y_max - hull_y_min

    cx = elem_xf['x'] + elem_xf['cx'] / 2
    cy = elem_xf['y'] + elem_xf['cy'] / 2

    # Clamp to hull edges to compute distance
    nearest_x = max(hull_x_min, min(cx, hull_x_max))
    nearest_y = max(hull_y_min, min(cy, hull_y_max))
    dist_to_hull = ((cx - nearest_x) ** 2 + (cy - nearest_y) ** 2) ** 0.5
    scale_factor = max(hull_w, hull_h, 1) * 0.5
    proximity = 1.0 / (1.0 + dist_to_hull / scale_factor)

    # -- Component 3: Alignment with family --
    alignment = 0.0
    axis = getattr(desc, 'axis', 'horizontal')
    if axis == 'horizontal':
        # Check if Y falls within the vertical band of stages
        if hull_y_min <= cy <= hull_y_max:
            alignment = 1.0
        elif dist_to_hull < hull_h * 0.3:
            alignment = 0.5
    elif axis == 'vertical':
        if hull_x_min <= cx <= hull_x_max:
            alignment = 1.0
        elif dist_to_hull < hull_w * 0.3:
            alignment = 0.5
    else:
        # Radial/grid: check if within hull + margin
        margin = max(hull_w, hull_h) * 0.2
        if (hull_x_min - margin <= cx <= hull_x_max + margin and
                hull_y_min - margin <= cy <= hull_y_max + margin):
            alignment = 0.8

    # -- Component 4: Repeatability --
    repeatability = 0.0
    if all_elements and len(all_elements) > 1:
        elem_area = elem_xf['cx'] * elem_xf['cy']
        similar = 0
        for other in all_elements:
            if other is elem_xf:
                continue
            other_area = other.get('cx', 0) * other.get('cy', 0)
            if other_area > 0 and elem_area > 0:
                ratio = min(elem_area, other_area) / max(elem_area, other_area)
                if ratio > 0.7:  # within 30% size
                    similar += 1
        if similar > 0:
            repeatability = min(1.0, similar / max(len(all_elements) - 1, 1))

    # -- Component 5: Style coherence (simplified) --
    style_coherence = 0.5  # default neutral
    if elem_category == 'decorative':
        style_coherence = 0.2
    elif elem_category in ('content', 'visual'):
        style_coherence = 0.7

    # Combine with weights [0.15, 0.25, 0.25, 0.20, 0.15]
    score = (0.15 * group_affinity + 0.25 * proximity + 0.25 * alignment
             + 0.20 * repeatability + 0.15 * style_coherence)
    return round(min(1.0, max(0.0, score)), 4)


def _compute_attachment_target(elem_xf, stage_elements, desc):
    """Returns (stage_element_id, confidence) or (None, 0.0).

    Phase 22: Family-aware attachment — layout-specific distance metrics.
    Linear: axis-projected distance (progression-axis band + cross proximity)
    Radial: angular distance from visual_center + radial distance
    Grid: nearest row/col assignment
    Hierarchy: level match + parent span containment
    """
    if not stage_elements:
        return None, 0.0

    import math

    elem_cx = elem_xf['x'] + elem_xf['cx'] / 2
    elem_cy = elem_xf['y'] + elem_xf['cy'] / 2

    best_id = None
    best_dist = float('inf')

    axis = getattr(desc, 'axis', 'vertical')

    if axis == "radial":
        # Phase 22: Angular + radial distance from visual center
        cg = getattr(desc, 'canonical_geometry', None) or {}
        vc_x = cg.get('visual_center_x', 0)
        vc_y = cg.get('visual_center_y', 0)
        if not vc_x and not vc_y:
            # Fallback: centroid of all stages
            vc_x = sum(se.x + se.width / 2 for se in stage_elements) / len(stage_elements)
            vc_y = sum(se.y + se.height / 2 for se in stage_elements) / len(stage_elements)

        elem_angle = math.atan2(elem_cy - vc_y, elem_cx - vc_x)
        elem_r = math.sqrt((elem_cx - vc_x) ** 2 + (elem_cy - vc_y) ** 2)

        for se in stage_elements:
            s_cx = se.x + se.width / 2
            s_cy = se.y + se.height / 2
            s_angle = math.atan2(s_cy - vc_y, s_cx - vc_x)
            s_r = math.sqrt((s_cx - vc_x) ** 2 + (s_cy - vc_y) ** 2)

            # Angular distance (wrapped to [-pi, pi])
            angle_diff = abs(elem_angle - s_angle)
            if angle_diff > math.pi:
                angle_diff = 2 * math.pi - angle_diff
            # Normalize angular distance to [0, 1] (pi = max)
            angular_dist = angle_diff / math.pi
            # Radial distance normalized by mean radius
            mean_r = max(s_r, 1)
            radial_dist = abs(elem_r - s_r) / mean_r

            # Combined: 0.7 * angular + 0.3 * radial
            dist = 0.7 * angular_dist + 0.3 * radial_dist
            if dist < best_dist:
                best_dist = dist
                best_id = se.id

    elif axis == "grid":
        # Phase 22: Nearest row/col assignment
        # Build row/col centers from stage positions
        row_ys = sorted(set(se.y + se.height / 2 for se in stage_elements))
        col_xs = sorted(set(se.x + se.width / 2 for se in stage_elements))
        # Cluster row/col centers with tolerance
        row_centers = _bucket_values(row_ys, 300000)
        col_centers = _bucket_values(col_xs, 300000)

        # Find which row/col the element belongs to
        elem_row = min(range(len(row_centers)), key=lambda i: abs(elem_cy - row_centers[i]))
        elem_col = min(range(len(col_centers)), key=lambda i: abs(elem_cx - col_centers[i]))

        for se in stage_elements:
            s_cx = se.x + se.width / 2
            s_cy = se.y + se.height / 2
            s_row = min(range(len(row_centers)), key=lambda i: abs(s_cy - row_centers[i]))
            s_col = min(range(len(col_centers)), key=lambda i: abs(s_cx - col_centers[i]))
            # Manhattan distance in row/col space
            dist = abs(elem_row - s_row) + abs(elem_col - s_col)
            if dist < best_dist:
                best_dist = dist
                best_id = se.id

    else:
        # Linear (horizontal/vertical): axis-weighted distance
        for se in stage_elements:
            s_cx = se.x + se.width / 2
            s_cy = se.y + se.height / 2

            if axis == "vertical":
                dist = ((elem_cy - s_cy) * 3) ** 2 + (elem_cx - s_cx) ** 2
            else:  # horizontal
                dist = ((elem_cx - s_cx) * 3) ** 2 + (elem_cy - s_cy) ** 2

            if dist < best_dist:
                best_dist = dist
                best_id = se.id

    # Confidence: inverse of distance, normalized to [0, 1]
    half_diag = ((12192000 / 2) ** 2 + (6858000 / 2) ** 2) ** 0.5
    if axis == "radial":
        # best_dist is already 0-1 range
        confidence = max(0.0, 1.0 - best_dist)
    elif axis == "grid":
        confidence = max(0.0, 1.0 - best_dist * 0.3)
    else:
        confidence = max(0.0, 1.0 - (best_dist ** 0.5) / half_diag)
    return best_id, confidence


def _bucket_values(values, tolerance):
    """Cluster sorted values within tolerance, return cluster centers."""
    if not values:
        return []
    clusters = [[values[0]]]
    for v in values[1:]:
        if abs(v - clusters[-1][-1]) < tolerance:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(c) / len(c) for c in clusters]


def _ensure_semantic_pattern(pattern, elem_category, zone_type, shape_type):
    """Phase 17 Phase 2D: Ensure semantic_pattern is never empty."""
    if pattern:
        return pattern
    parts = [elem_category or "unknown", zone_type or "element", shape_type or "shape"]
    return "_".join(p for p in parts if p)


def _derive_normalized_name(elem, desc=None):
    """Derive normalized name from canonical fields.

    Phase 22 format: [family].[subtype].[role].[scope].[stage].[index].[variant]

    Examples:
      primary.chevron.stage_unit.local.3.body.0
      companion_1.chevron.stage_companion.local.2.callout.0
      fixed.chevron.fixed.slide.none.title.0
    """
    if elem.companion_family_id is not None:
        family = f"companion_{elem.companion_family_id}"
    elif elem.element_role in ('stage_unit', 'stage_internal'):
        family = "primary"
    else:
        family = "fixed"
    # subtype from descriptor fine_type
    subtype = ""
    if desc:
        ft = getattr(desc, 'fine_type', None) or getattr(desc, 'template_type', None)
        if ft:
            subtype = str(ft)
    if not subtype:
        subtype = "generic"
    role = elem.element_role or "unknown"
    scope = elem.scope or "local"
    stage = str(elem.stage_index) if elem.stage_index is not None else "none"
    index = elem.zone_type or "element"
    variant = str(getattr(elem, 'variant_index', 0) or 0)
    return ".".join([family, subtype, role, scope, stage, index, variant])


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


# =============================================================================
# Slide Analyzer Integration — semantic classification overlay
# =============================================================================

# Map slide_analyzer Role → (element_category, zone_type)
# Phase 21: A-H taxonomy mapping
_ROLE_TO_CATEGORY = {
    Role.UNIT:        ('structural', 'infographic'),  # B
    Role.CALLOUT:     ('contextual', 'callout'),       # C
    Role.CONNECTOR:   ('contextual', 'connector'),     # F
    Role.ICON:        ('contextual', 'icon'),           # D
    Role.IMAGE:       ('visual', 'image'),              # E
    Role.TITLE:       ('content', 'title'),             # A
    Role.SUBTITLE:    ('content', 'subtitle'),          # A
    Role.STRUCTURAL:  ('structural', 'frame'),          # G
    Role.DECORATOR:   ('decorative', ''),               # H
}


def _run_semantic_classification(prs, sp_tree, verbose=False, descriptor=None):
    """Run slide_analyzer on the slide and return classification + metadata.

    If descriptor (LayoutDescriptor) is provided, stage detection uses
    the descriptor's authoritative unit positions instead of heuristics.

    Returns:
        sa_by_name_pos: dict keyed by (name, x, y) → {element_category, zone_type,
                        stage_index, role, is_repeatable}
        metadata: SlideMetadata object
    """
    theme_colors = extract_theme_colors(prs)
    elements = sa_classify(sp_tree, theme_colors, verbose=False,
                           descriptor=descriptor)
    metadata = sa_metadata(elements, descriptor=descriptor)

    if verbose:
        print(f"\n  Semantic classification (slide_analyzer):")
        print(f"    Layout: {metadata.layout_type} ({metadata.flow_direction})")
        print(f"    Template class: {metadata.template_class}")
        print(f"    Stages: {metadata.stage_count}")
        print(f"    Palette: {metadata.color_palette}")

    # Build lookup by (name, x, y) for merging with existing pipeline
    sa_by_name_pos = {}
    for ce in elements:
        cat, zone = _ROLE_TO_CATEGORY.get(ce.role, ('other', ''))

        # Refine STAGE_LABEL zone based on text content length and patterns
        if ce.role == Role.STAGE_LABEL and ce.has_text:
            txt = ce.text_content.strip()
            txt_len = len(txt)
            import re
            if re.match(r'^(Q[1-4]\s*)?\d{4}$', txt.lower()) or \
               re.match(r'^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)', txt.lower()) or \
               re.match(r'^\d{1,2}[/\-\.]\d{2,4}', txt.lower()):
                zone = 'date'
            elif re.match(r'^[\$€£]?\d[\d,.]*[%MBKk]?$', txt.replace(' ', '')):
                zone = 'value'
            elif txt_len >= 40:
                zone = 'description'
            # else stays 'label'

        is_rep = ce.role in (Role.CALLOUT_CARD, Role.CONNECTOR,
                             Role.ICON_GROUP, Role.NUMBER_MARKER,
                             Role.STAGE_LABEL)
        key = (ce.name, ce.x, ce.y)
        sa_by_name_pos[key] = {
            'element_category': cat,
            'zone_type': zone,
            # SA uses 0-based; rest of pipeline uses 1-based
            'stage_index': (ce.stage_index + 1) if ce.stage_index >= 0 else None,
            'role': ce.role,
            'is_repeatable': is_rep and ce.stage_index >= 0,
        }

        if verbose and ce.depth == 0:
            stage_str = f"stage={ce.stage_index}" if ce.stage_index >= 0 else "fixed"
            print(f"    {ce.name:<40s} → {cat:<12s} {zone:<12s} {stage_str}")

    return sa_by_name_pos, metadata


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
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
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
        text_len = len(text_content.strip())

        if font_size >= 20:
            if stage_idx is not None:
                if text_len >= 40:
                    return 'description', 'text', 0.65
                return 'label', 'text', 0.75
            return 'title', 'text', 0.80
        elif font_size >= 12:
            if stage_idx is not None:
                if text_len >= 40:
                    return 'description', 'text', 0.70
                return 'label', 'text', 0.70
            return 'subtitle', 'text', 0.70
        else:
            if text_len >= 40:
                return 'description', 'text', 0.65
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
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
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
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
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

def _compute_parent_offset(child_xf, parent_xf):
    """Compute parent_offset dict for a child relative to a parent bounding box.

    Args:
        child_xf: dict with x, y, cx, cy of the child
        parent_xf: dict with x, y, cx, cy of the parent

    Returns:
        dict with x, y, x_ratio, y_ratio, width_ratio, height_ratio
    """
    off_x = child_xf['x'] - parent_xf['x']
    off_y = child_xf['y'] - parent_xf['y']
    return {
        'x': off_x,
        'y': off_y,
        'x_ratio': off_x / parent_xf['cx'] if parent_xf['cx'] else 0,
        'y_ratio': off_y / parent_xf['cy'] if parent_xf['cy'] else 0,
        'width_ratio': child_xf['cx'] / parent_xf['cx'] if parent_xf['cx'] else 0,
        'height_ratio': child_xf['cy'] / parent_xf['cy'] if parent_xf['cy'] else 0,
    }


def _enrich_path_data_with_offset(path_data_json, parent_offset):
    """Merge parent_offset into path_data JSON string. Returns updated JSON string."""
    if path_data_json:
        try:
            pd = json.loads(path_data_json)
            pd['parent_offset'] = parent_offset
            return json.dumps(pd)
        except (json.JSONDecodeError, TypeError):
            pass
    # No existing path data — create minimal JSON with offset
    if parent_offset.get('x') or parent_offset.get('y'):
        return json.dumps({'parent_offset': parent_offset})
    return path_data_json


def _store_grpsp_children(grp_el, grp_xf, grp_elem_id, template_id,
                          stage_index, desc, db, z_order_start, verbose=False,
                          sa_by_name_pos=None):
    """Store all child shapes of a grpSp element with parent_offset ratios.

    Args:
        grp_el: the grpSp lxml element
        grp_xf: dict with x, y, cx, cy of the group
        grp_elem_id: DB id of the parent ShapeElement
        template_id: template ID
        stage_index: stage index (1-based) or None
        desc: LayoutDescriptor
        db: TemplateDB
        z_order_start: starting z_order for children
        verbose: print debug info

    Returns:
        (element_count, next_z_order)
    """
    element_count = 0
    z_order = z_order_start

    for child in grp_el:
        ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if ctag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            continue

        child_name = _get_shape_name(child)
        if not child_name:
            child_name = f"Child {element_count + 1}"

        child_parsed = parse_shape_name(child_name)
        child_xf = _get_xfrm(child)
        child_ft, child_fc = _get_fill_info(child)
        child_text, cfn, cfs, cfc = _get_text_info(child)
        child_type = _detect_shape_type(child)
        child_enh = _extract_enhanced(child)

        child_category = child_parsed.get('category', 'other')
        child_zone = child_parsed.get('zone_type', '')
        if child_category == 'other' and child_zone:
            child_category = 'content'

        # Check SA results for better category/zone
        sa_key = (child_name, child_xf['x'], child_xf['y'])
        sa_child = (sa_by_name_pos or {}).get(sa_key, {})
        if child_category == 'other' and sa_child.get('element_category') and sa_child['element_category'] != 'other':
            child_category = sa_child['element_category']
        if not child_zone and sa_child.get('zone_type'):
            child_zone = sa_child['zone_type']

        # Final fallback: infer from name and shape type (Phase 17: log when name fires)
        if child_category == 'other':
            name_lower = child_name.lower()
            _name_inferred = False
            if 'decorat' in name_lower or 'background' in name_lower:
                child_category = 'decorative'
                _name_inferred = True
            elif 'icon' in name_lower or 'image' in name_lower:
                child_category = 'visual'
                _name_inferred = True
            elif 'connector' in name_lower:
                child_category = 'structural'
                _name_inferred = True
            elif child_text:
                child_category = 'content'
            elif child_type in ('picture',):
                child_category = 'visual'
            elif child_type in ('freeform',) and not child_text:
                child_category = 'structural'
            else:
                child_category = 'decorative'
            if _name_inferred:
                log.debug("NAME_CATEGORY grpsp_child: '%s' -> %s", child_name, child_category)

        # Compute offset relative to the parent group
        parent_offset = _compute_parent_offset(child_xf, grp_xf)
        child_path_data = _enrich_path_data_with_offset(
            child_enh['path_data_json'], parent_offset)

        # For grpSp children, also store child count in path_data
        if ctag == 'grpSp':
            sub_children = [c for c in child
                            if (c.tag.split('}')[-1] if '}' in c.tag else c.tag)
                            in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame')]
            try:
                pd = json.loads(child_path_data) if child_path_data else {}
            except (json.JSONDecodeError, TypeError):
                pd = {}
            pd['children'] = len(sub_children)
            child_path_data = json.dumps(pd)

        child_rich = _get_rich_text_info(child)
        child_max_chars = _estimate_max_chars(child_xf['cx'], child_xf['cy'], cfs, child_rich['line_spacing'])
        child_content_hint = _infer_content_hint(child_zone, cfs, child_text, child_xf['cx'], child_xf['cy'], stage_index)

        child_elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=child_name,
            semantic_pattern=_ensure_semantic_pattern(
                _make_semantic_pattern(child_parsed), child_category, child_zone, child_type),
            element_category=child_category,
            zone_type=child_zone,
            is_repeatable=stage_index is not None,
            stage_index=stage_index,
            repeat_axis=desc.axis,
            x=child_xf['x'], y=child_xf['y'],
            width=child_xf['cx'], height=child_xf['cy'],
            rotation=child_enh['rotation'],
            # Phase 8: stage-relative ratios for children
            x_ratio=parent_offset['x_ratio'],
            y_ratio=parent_offset['y_ratio'],
            width_ratio=parent_offset['width_ratio'],
            height_ratio=parent_offset['height_ratio'],
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=child_ft, fill_colors=child_fc,
            fill_angle=child_enh['fill_angle'],
            stroke_color=child_enh['stroke_color'],
            stroke_width=child_enh['stroke_width'],
            opacity=child_enh['opacity'],
            shape_type=child_type,
            xml_blob=etree.tostring(child, encoding='unicode'),
            path_data=child_path_data,
            has_text=bool(child_text),
            placeholder_text=child_text,
            text_anchor=child_enh['text_anchor'],
            text_valign=child_enh['text_valign'],
            font_name=cfn, font_size=cfs, font_color=cfc,
            text_runs=json.dumps(child_rich['text_runs']),
            paragraph_count=child_rich['paragraph_count'],
            line_spacing=child_rich['line_spacing'],
            space_before=child_rich['space_before'],
            space_after=child_rich['space_after'],
            text_inset=json.dumps(child_rich['text_inset']),
            text_wrap=child_rich['text_wrap'],
            auto_fit=child_rich['auto_fit'],
            max_chars=child_max_chars,
            content_hint=child_content_hint,
            parent_id=grp_elem_id,
            z_order=z_order,
            element_role='stage_internal',
            scope='local',
            source_name=child_name,
            membership_score=1.0,  # Stage internals inherit stage membership
        )
        db.save_element(child_elem)
        element_count += 1
        z_order += 1

        if verbose:
            print(f"      [{element_count}] {child_name} ({child_type})")

    return element_count, z_order


def _detect_opaque_internal_companions(all_elements, desc):
    """Phase 14b: Detect callout sub-groups inside opaque stage groups.

    For opaque templates, callouts are children of the stage groups (not
    top-level siblings). This function identifies internal children that
    appear structurally similar across stages but at varying positions,
    detects their cross-stage placement pattern (alternating, constant),
    and returns the pattern for post-assembly repositioning.

    Type-agnostic: identifies companions by structural signature comparison,
    not by name or template type.
    """
    if not desc.is_opaque:
        return []

    # Find stage units and their children
    stage_units = sorted(
        [e for e in all_elements if e.element_role == 'stage_unit'],
        key=lambda e: e.stage_index or 0)

    if len(stage_units) < 2:
        return []

    axis = getattr(desc, 'axis', 'vertical') or 'vertical'

    # For each stage, get direct children
    stage_children = {}
    for s in stage_units:
        children = [e for e in all_elements if str(e.parent_id) == str(s.id)]
        stage_children[s.stage_index] = (s, children)

    # Compare structural signatures of children across stages
    def _child_signature(child, all_elems):
        grandchildren = [e for e in all_elems if str(e.parent_id) == str(child.id)]
        gc_types = sorted([getattr(gc, 'shape_type', '') or '' for gc in grandchildren])
        return tuple(gc_types)

    # Collect all unique signatures from the first stage's children
    first_stage_idx = stage_units[0].stage_index
    if first_stage_idx not in stage_children:
        return []
    _, first_children = stage_children[first_stage_idx]

    internal_companions = []

    for ref_child_idx, ref_child in enumerate(first_children):
        ref_sig = _child_signature(ref_child, all_elements)

        # Find matching child by SIGNATURE in each stage (not by index)
        child_positions = []
        matches_all = True

        for s in stage_units:
            si = s.stage_index
            if si not in stage_children:
                matches_all = False
                break
            parent, children = stage_children[si]
            # Find child with matching signature
            matched_child = None
            for ch in children:
                if _child_signature(ch, all_elements) == ref_sig:
                    matched_child = ch
                    break
            if matched_child is None:
                matches_all = False
                break

            # For opaque groups, children are positioned in the parent's
            # chOff/chExt internal space. We need TWO representations:
            #   1. SLIDE-space position (for variability check — is this child
            #      structurally consistent or does it move?)
            #   2. chOff/chExt ratio (for actually repositioning during generation)
            p_ch_off_x, p_ch_off_y = 0, 0
            p_ch_cx = float(parent.width) if parent.width else 1.0
            p_ch_cy = float(parent.height) if parent.height else 1.0
            p_off_x = float(parent.x or 0)
            p_off_y = float(parent.y or 0)
            p_ext_cx = float(parent.width) if parent.width else 1.0
            p_ext_cy = float(parent.height) if parent.height else 1.0
            if parent.xml_blob:
                try:
                    p_xml = etree.fromstring(parent.xml_blob)
                    p_xfrm = p_xml.find(
                        '{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
                    if p_xfrm is not None:
                        _co = p_xfrm.find('{%s}chOff' % NS['a'])
                        _ce = p_xfrm.find('{%s}chExt' % NS['a'])
                        if _co is not None:
                            p_ch_off_x = int(_co.get('x', 0))
                            p_ch_off_y = int(_co.get('y', 0))
                        if _ce is not None:
                            p_ch_cx = float(_ce.get('cx', 1))
                            p_ch_cy = float(_ce.get('cy', 1))
                except Exception:
                    pass
            cx = float(matched_child.x or 0)
            cy = float(matched_child.y or 0)
            # chOff/chExt-space ratio (for generation repositioning)
            x_ratio = (cx - p_ch_off_x) / p_ch_cx if p_ch_cx > 0 else 0
            y_ratio = (cy - p_ch_off_y) / p_ch_cy if p_ch_cy > 0 else 0
            # Slide-space position of child's center (for variability check)
            scale_x = p_ext_cx / p_ch_cx if p_ch_cx > 0 else 1
            scale_y = p_ext_cy / p_ch_cy if p_ch_cy > 0 else 1
            child_w = float(matched_child.width or 0)
            child_h = float(matched_child.height or 0)
            slide_cx = p_off_x + (cx - p_ch_off_x) * scale_x + child_w * scale_x / 2
            slide_cy = p_off_y + (cy - p_ch_off_y) * scale_y + child_h * scale_y / 2
            child_positions.append({
                "stage_index": si,
                "x_ratio": x_ratio,
                "y_ratio": y_ratio,
                "slide_cx": slide_cx,
                "slide_cy": slide_cy,
            })

        if not matches_all or len(child_positions) < 2:
            continue

        # Use ABSOLUTE SLIDE-SPACE center positions for variability check.
        # The structural core has consistent absolute slide position on the
        # cross-axis (e.g., always centered at x≈6100000 for a vertical
        # funnel), while callouts alternate left/right across the slide.
        # chOff/chExt ratios are unreliable because each stage has a
        # completely different internal coordinate system.
        slide_cxs = [p['slide_cx'] for p in child_positions]
        slide_cys = [p['slide_cy'] for p in child_positions]
        # Normalize spread as fraction of slide dimensions
        SLIDE_W = 12192000  # standard PPTX width in EMU
        SLIDE_H = 6858000   # standard PPTX height in EMU
        cross_axis_slide = slide_cxs if axis == 'vertical' else slide_cys
        cross_dim = SLIDE_W if axis == 'vertical' else SLIDE_H
        cross_spread = (max(cross_axis_slide) - min(cross_axis_slide)) / cross_dim if cross_dim > 0 else 0

        if cross_spread < 0.05:
            continue  # Consistent cross-axis slide position = structural core

        # This child varies across stages — it's an internal companion
        # Detect its placement pattern using slide-space cross-axis positions
        # Use median as center since absolute positions aren't zero-centered
        cross_axis_vals_slide = cross_axis_slide
        median_cv = sorted(cross_axis_vals_slide)[len(cross_axis_vals_slide) // 2]
        if len(cross_axis_vals_slide) % 2 == 0:
            sv = sorted(cross_axis_vals_slide)
            median_cv = (sv[len(sv) // 2 - 1] + sv[len(sv) // 2]) / 2.0
        signs = [1 if v > median_cv else -1 for v in cross_axis_vals_slide]
        is_alternating = (len(signs) >= 3 and
                          all(signs[i] != signs[i+1] for i in range(len(signs)-1)))

        # For 2 stages, check if they're on opposite sides
        if len(signs) == 2:
            is_alternating = (signs[0] != signs[1])

        if is_alternating:
            # Store the sign of the first stage so generation knows
            # whether even stages are "right" (+1) or "left" (-1).
            # Generation uses MIRRORING, not absolute positioning,
            # so we only need to know the starting side pattern.
            pattern = "alternating"
            params = {
                "first_stage_sign": signs[0],
                "mirror_axis": "x" if axis == 'vertical' else "y",
            }
        else:
            pattern = "per_instance"
            params = {}

        internal_companions.append({
            "family_id": len(internal_companions),
            "child_index_in_stage": ref_child_idx,
            "signature": list(ref_sig),
            "placement_pattern": pattern,
            "placement_params": params,
            "source_positions": child_positions,
        })

    return internal_companions


def _detect_protected_regions(all_elements):
    """Phase 14d: Detect title/footer/fixed element regions that companions
    should not overlap. Returns list of {role, y_min, y_max, x_min, x_max}.

    Type-agnostic: identifies regions by element_role / content_role, not by
    template type. Works for any template that has title/footer elements.
    """
    regions = []
    for elem in all_elements:
        role = getattr(elem, 'element_role', '') or ''
        content_role = getattr(elem, 'content_role', '') or ''
        name = (getattr(elem, 'name', '') or '').lower()
        x = float(getattr(elem, 'x', 0) or 0)
        y = float(getattr(elem, 'y', 0) or 0)
        w = float(getattr(elem, 'width', 0) or getattr(elem, 'cx', 0) or 0)
        h = float(getattr(elem, 'height', 0) or getattr(elem, 'cy', 0) or 0)

        if w < 1 or h < 1:
            continue

        region_role = None
        if content_role in ('title', 'subtitle') or 'title' in name:
            region_role = 'title'
        elif content_role == 'footer' or 'footer' in name:
            region_role = 'footer'
        elif 'slide number' in name or content_role == 'slide_number':
            region_role = 'slide_number'

        if region_role:
            regions.append({
                "role": region_role,
                "x_min": int(x),
                "y_min": int(y),
                "x_max": int(x + w),
                "y_max": int(y + h),
            })

    # Also detect the infographic's own bounding box from stage_unit elements.
    # Companions should not overlap the main infographic body.
    stage_elems = [e for e in all_elements
                   if (getattr(e, 'element_role', '') or '') == 'stage_unit']
    if stage_elems:
        ig_x_min = min(float(e.x or 0) for e in stage_elems)
        ig_y_min = min(float(e.y or 0) for e in stage_elems)
        ig_x_max = max(float(e.x or 0) + float(e.width or 0) for e in stage_elems)
        ig_y_max = max(float(e.y or 0) + float(e.height or 0) for e in stage_elems)
        if ig_x_max > ig_x_min and ig_y_max > ig_y_min:
            regions.append({
                "role": "infographic",
                "x_min": int(ig_x_min),
                "y_min": int(ig_y_min),
                "x_max": int(ig_x_max),
                "y_max": int(ig_y_max),
            })

    return regions


def _detect_and_store_companion_families(template_id, desc, parent_grp,
                                          stage_positions, db, verbose=False):
    """Phase 13b: Detect companion families and store results in the genome.

    Runs after all elements are saved. Detects structural clusters among
    non-stage elements that track stage positions, then:
      1. Stores companion_families in canonical_geometry
      2. Sets companion_family_id / companion_member_idx on DB elements
      3. Re-saves the updated layout_descriptor_json
    """
    # Load all elements for this template from DB
    all_elements = db.get_elements(template_id)
    if not all_elements:
        if verbose:
            print("  Phase 13b: No elements found, skipping companion detection")
        return

    # Build stage element ID set
    stage_element_ids = {e.id for e in all_elements if e.element_role == 'stage_unit'}

    # Get visual_center from canonical_geometry
    visual_center = None
    if hasattr(desc, 'canonical_geometry') and desc.canonical_geometry:
        vc = desc.canonical_geometry.get('visual_center')
        if vc:
            visual_center = vc

    # Augment stage_positions with angle_deg ONLY for radial topologies
    is_radial_topo = (hasattr(desc, 'axis') and desc.axis == 'radial')
    if is_radial_topo and visual_center and stage_positions:
        vc_x = visual_center.get('x', 0)
        vc_y = visual_center.get('y', 0)
        for sp in stage_positions:
            if 'angle_deg' not in sp:
                sp['angle_deg'] = math.degrees(math.atan2(
                    sp['center_y'] - vc_y, sp['center_x'] - vc_x))
    elif not is_radial_topo:
        # Non-radial: don't pass visual_center to avoid false radial detection
        visual_center = None


    # Detect companion families (pass axis for cross-axis aware detection)
    template_axis = getattr(desc, 'axis', 'vertical') or 'vertical'
    companion_families = detect_companion_families(
        elements=all_elements,
        stage_elements=stage_element_ids,
        stage_positions=stage_positions,
        stage_count=desc.source_unit_count,
        visual_center=visual_center,
        axis=template_axis,
    )

    if verbose:
        print(f"  Phase 13b: Detected {len(companion_families)} companion families")

    # Build serializable companion family data for canonical_geometry
    cf_data = []
    for cf in (companion_families or []):
        sig_key = str(cf.signature.similarity_key()) if cf.signature else ""
        cf_entry = {
            "family_id": cf.family_id,
            "signature_hash": sig_key,
            "source_count": cf.source_count,
            "count_relationship": cf.count_relationship,
            "transform_pattern": cf.transform_pattern,
            "transform_params": cf.transform_params if cf.transform_params else {},
            "members": [
                {
                    "element_id": m.element_id,
                    "stage_index": m.stage_index,
                    "dx": m.dx,
                    "dy": m.dy,
                    "dx_ratio": m.dx_ratio,
                    "dy_ratio": m.dy_ratio,
                }
                for m in cf.members
            ],
        }
        cf_data.append(cf_entry)

        if verbose:
            print(f"    Family {cf.family_id}: {cf.source_count} members, "
                  f"{cf.count_relationship}, pattern={cf.transform_pattern}")
            for m in cf.members:
                print(f"      Stage {m.stage_index}: dx_ratio={m.dx_ratio:+.3f}, "
                      f"dy_ratio={m.dy_ratio:+.3f}")

    # Detect protected regions from title/footer/fixed elements (Phase 14d)
    protected_regions = _detect_protected_regions(all_elements)

    # Detect opaque internal companions (Phase 14b)
    internal_companions = _detect_opaque_internal_companions(all_elements, desc)
    if internal_companions and verbose:
        print(f"  Phase 14b: Detected {len(internal_companions)} opaque internal companions")
        for ic in internal_companions:
            print(f"    Child {ic['child_index_in_stage']}: pattern={ic['placement_pattern']}")

    # Update canonical_geometry on the descriptor
    if not hasattr(desc, 'canonical_geometry') or desc.canonical_geometry is None:
        desc.canonical_geometry = {}
    if cf_data:
        desc.canonical_geometry["companion_families"] = cf_data
    if protected_regions:
        desc.canonical_geometry["protected_regions"] = protected_regions
    if internal_companions:
        desc.canonical_geometry["opaque_internal_companions"] = internal_companions

    # Only update DB if we have something to store
    if cf_data or protected_regions or internal_companions:
        # Re-serialize and update the template's layout_descriptor_json
        updated_desc_json = json.dumps(desc.to_dict(), indent=2)
        db.update_template_descriptor(template_id, updated_desc_json)

    # Update individual elements with family_id and member_idx
    for cf in (companion_families or []):
        for idx, m in enumerate(cf.members):
            db.update_element_field(m.element_id, 'companion_family_id', cf.family_id)
            db.update_element_field(m.element_id, 'companion_member_idx', idx)

    if verbose:
        if cf_data:
            print(f"  Phase 13b: Stored {len(cf_data)} companion families in genome")
        if internal_companions:
            print(f"  Phase 14b: Stored {len(internal_companions)} internal companions in genome")
        if protected_regions:
            print(f"  Phase 14d: Stored {len(protected_regions)} protected regions in genome")


def _compute_and_store_design_language(template_id, desc, stage_groups,
                                        stage_positions, db, verbose=False):
    """DLM: Compute design language model and persist to DB + canonical_geometry.

    Runs after all elements are stored and companion families detected.
    Populates:
      1. canonical_geometry["design_language"] — size classes, scale contract
      2. shape_elements DLM columns — size_class_id, geometry_identity, etc.
      3. element_relationships — size_class_peer, interleave, spacing rules
    """
    from type_geometry import (
        compute_design_language, _extract_anchor_points,
    )
    from db_schema_v2 import ElementRelationship

    # Gather units and elements for DLM
    units = desc.units if hasattr(desc, 'units') else []
    unit_elements = list(stage_groups) if stage_groups else []
    axis = getattr(desc, 'axis', 'vertical') or 'vertical'

    if not units or not unit_elements:
        if verbose:
            print("  DLM: No units/elements, skipping design language")
        return

    # Get visual center and stage angles for radial
    cg = getattr(desc, 'canonical_geometry', None) or {}
    center = cg.get('visual_center')
    stage_angles = None
    if axis == 'radial' and center:
        import math as _math
        vc_x = center.get('x', 0)
        vc_y = center.get('y', 0)
        stage_angles = []
        for u in units:
            cx = u.x + u.cx // 2
            cy = u.y + u.cy // 2
            angle = _math.degrees(_math.atan2(cy - vc_y, cx - vc_x)) % 360
            stage_angles.append(round(angle, 2))

    # Compute full design language
    dl = compute_design_language(
        units, unit_elements, axis,
        center=center, stage_angles=stage_angles)

    # Remove transient data before serialization
    raw_size_classes = dl.pop("_raw_size_classes", [])

    # Store in canonical_geometry
    if not hasattr(desc, 'canonical_geometry') or desc.canonical_geometry is None:
        desc.canonical_geometry = {}
    desc.canonical_geometry["design_language"] = dl

    # Re-serialize and update the template's layout_descriptor_json
    updated_desc_json = json.dumps(desc.to_dict(), indent=2)
    db.update_template_descriptor(template_id, updated_desc_json)

    # Update DLM columns on stage elements in DB
    all_elements = db.get_elements(template_id)
    stage_elements = [e for e in all_elements if e.element_role == 'stage_unit']

    for sc in raw_size_classes:
        for idx in sc["indices"]:
            if idx < len(stage_elements):
                elem = stage_elements[idx]
                db.update_element_field(elem.id, 'size_class_id', sc["class_id"])
                db.update_element_field(elem.id, 'size_class_label', sc["label"])
                db.update_element_field(elem.id, 'geometry_identity', sc["geometry_identity"])
                db.update_element_field(elem.id, 'geometry_hash', sc["geometry_hash"])
                db.update_element_field(elem.id, 'area_ratio', sc["area_ratio"])

    # Compute and store anchor points for each stage element
    for idx, el in enumerate(unit_elements):
        if idx < len(stage_elements):
            anchors = _extract_anchor_points(el)
            db.update_element_field(
                stage_elements[idx].id, 'anchor_points_json',
                json.dumps(anchors))

    # --- Populate element_relationships ---
    db.clear_relationships(template_id)
    rels = []

    # 1. size_class_peer: link accent elements to nearest body element
    if len(raw_size_classes) >= 2:
        primary = raw_size_classes[0]
        for sc in raw_size_classes[1:]:
            for accent_idx in sc["indices"]:
                if accent_idx >= len(units):
                    continue
                accent_u = units[accent_idx]
                accent_cx = accent_u.x + accent_u.cx // 2
                accent_cy = accent_u.y + accent_u.cy // 2
                # Find nearest primary element
                best_body_idx = None
                best_dist = float('inf')
                for body_idx in primary["indices"]:
                    if body_idx >= len(units):
                        continue
                    body_u = units[body_idx]
                    body_cx = body_u.x + body_u.cx // 2
                    body_cy = body_u.y + body_u.cy // 2
                    d = ((accent_cx - body_cx) ** 2 + (accent_cy - body_cy) ** 2) ** 0.5
                    if d < best_dist:
                        best_dist = d
                        best_body_idx = body_idx

                if best_body_idx is not None and accent_idx < len(stage_elements) and best_body_idx < len(stage_elements):
                    meta = {"distance": round(best_dist, 0)}
                    if axis == 'radial' and stage_angles:
                        meta["angular_offset"] = round(
                            abs(stage_angles[accent_idx] - stage_angles[best_body_idx]) % 360, 2)
                    elif axis in ('vertical', 'horizontal'):
                        if axis == 'vertical':
                            meta["axis_offset"] = accent_u.x - units[best_body_idx].x
                        else:
                            meta["axis_offset"] = accent_u.y - units[best_body_idx].y
                    rels.append(ElementRelationship(
                        id=str(uuid.uuid4()),
                        template_id=template_id,
                        source_element_id=stage_elements[accent_idx].id,
                        target_element_id=stage_elements[best_body_idx].id,
                        relationship_type="size_class_peer",
                        metadata=meta,
                    ))

    # 2. interleave_pattern: template-level relationship
    interleave = dl.get("interleave_pattern", "none")
    if interleave != "none" and stage_elements:
        rels.append(ElementRelationship(
            id=str(uuid.uuid4()),
            template_id=template_id,
            source_element_id=stage_elements[0].id,
            target_element_id=stage_elements[0].id,
            relationship_type="interleave_pattern",
            metadata={"pattern": interleave},
        ))

    # 3. size_invariant: area ratios between classes
    sc_data = dl.get("scale_contract", {}).get("invariants", {})
    area_ratios = sc_data.get("class_area_ratios", {})
    for key, ratio in area_ratios.items():
        parts = key.split(":")
        if len(parts) == 2 and stage_elements:
            rels.append(ElementRelationship(
                id=str(uuid.uuid4()),
                template_id=template_id,
                source_element_id=stage_elements[0].id,
                target_element_id=stage_elements[0].id,
                relationship_type="size_invariant",
                metadata={"class_pair": key, "area_ratio": ratio},
            ))

    # 4. spacing_rule: inter-stage gaps (linear/taper only)
    if axis in ('vertical', 'horizontal') and len(units) >= 2:
        for i in range(len(units) - 1):
            if i + 1 >= len(stage_elements):
                break
            if axis == 'vertical':
                gap = units[i + 1].y - (units[i].y + units[i].cy)
            else:
                gap = units[i + 1].x - (units[i].x + units[i].cx)
            rels.append(ElementRelationship(
                id=str(uuid.uuid4()),
                template_id=template_id,
                source_element_id=stage_elements[i].id,
                target_element_id=stage_elements[i + 1].id,
                relationship_type="spacing_rule",
                metadata={"gap_emu": round(gap, 0), "axis": axis},
            ))

    # 5. anchor_attachment: companions to stages
    companion_elements = [e for e in all_elements
                          if e.element_role in ('stage_companion', 'external_companion')]
    for comp in companion_elements:
        if comp.attachment_target_id:
            comp_cx = comp.x + comp.width // 2
            comp_cy = comp.y + comp.height // 2
            target = next((e for e in stage_elements if e.id == comp.attachment_target_id), None)
            if target:
                # Compute offset ratio
                t_cx = target.x + target.width // 2
                t_cy = target.y + target.height // 2
                dx_ratio = (comp_cx - t_cx) / target.width if target.width > 0 else 0
                dy_ratio = (comp_cy - t_cy) / target.height if target.height > 0 else 0
                rels.append(ElementRelationship(
                    id=str(uuid.uuid4()),
                    template_id=template_id,
                    source_element_id=comp.id,
                    target_element_id=target.id,
                    relationship_type="anchor_attachment",
                    metadata={
                        "offset_ratio": [round(dx_ratio, 4), round(dy_ratio, 4)],
                    },
                ))

    # Batch save all relationships
    if rels:
        db.save_relationships_batch(rels)

    if verbose:
        print(f"  DLM: {len(raw_size_classes)} size classes, "
              f"interleave={interleave}, {len(rels)} relationships stored")

    # ML feature collection (opt-in via environment variable)
    import os
    if os.environ.get("INFOGRAPHAI_COLLECT_FEATURES") == "1":
        _collect_ml_features(template_id, desc, dl, units, db, verbose=verbose)


def _collect_ml_features(template_id, desc, design_language, units, db,
                          verbose=False):
    """Collect ML training features and append to CSV.

    Only runs when INFOGRAPHAI_COLLECT_FEATURES=1.
    """
    from type_geometry import extract_dl_features
    import csv
    import os

    dl_features = extract_dl_features(design_language, units)

    # Get template metadata
    template = db.get_template(template_id)
    if not template:
        return

    # Build row
    row = {
        "template_name": template.name,
        "template_type": template.template_type,
        "axis": getattr(desc, 'axis', ''),
        "fine_type": getattr(desc, 'fine_type', ''),
        "stage_count": template.stage_count,
    }
    row.update(dl_features)

    # Append to CSV
    output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                              "data", "training")
    os.makedirs(output_dir, exist_ok=True)
    csv_path = os.path.join(output_dir, "feature_vectors.csv")

    file_exists = os.path.exists(csv_path)
    with open(csv_path, 'a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=sorted(row.keys()))
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

    if verbose:
        print(f"  DLM-ML: Logged {len(dl_features)} features to {csv_path}")


def learn_template(pptx_path: str, template_name: str = None,
                   template_type: str = 'funnel',
                   verbose: bool = False,
                   slide_index: int = 0) -> str:
    """
    Learn a template from an annotated PPTX file.

    1. Opens the PPTX and finds the parent group
    2. Runs layout_descriptor.learn() to get the descriptor
    3. Parses all shape names
    4. Stores everything in the database

    Args:
        pptx_path: Path to source PPTX file.
        template_name: Name for the template (default: stem of filename).
        template_type: Type hint (may be overridden by detection).
        verbose: Print debug info.
        slide_index: Which slide to learn from (default: 0).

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
    slide = prs.slides[slide_index]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))

    # Find parent group (the main infographic group)
    # Use find_repeating_structure which handles:
    #   Strategy 1: Real wrapper group with nested sub-groups
    #   Strategy 2: Virtual wrapper for top-level sibling stages
    #   Strategy 3: Cluster by structural similarity + size matching
    slide_w = prs.slide_width
    slide_h = prs.slide_height
    parent_grp, is_virtual, original_elements = find_repeating_structure(
        sp_tree, slide_w=slide_w, slide_h=slide_h)

    # Clean up temporary _origIdx tags from the live spTree.
    # find_repeating_structure tags every child for z-order preservation;
    # the tags survive deepcopy into VirtualWrapper/CompositeBand children,
    # so the originals on the live slide are no longer needed.
    for _el in sp_tree:
        if _el.get('_origIdx') is not None:
            del _el.attrib['_origIdx']

    # Phase 1B: Detect identity passthrough (Strategy 5 fired)
    identity_passthrough = False
    if parent_grp is None:
        raise ValueError("No repeating structure found in slide. "
                         "Could not identify stage groups.")

    # Check if Strategy 5 was used: virtual wrapper with mixed element types
    if is_virtual and original_elements:
        tags = set()
        for el in original_elements:
            tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
            tags.add(tag)
        # Strategy 5 wraps everything including mixed types (sp + grpSp + cxnSp etc.)
        if len(tags) > 2 or len(original_elements) < 2:
            identity_passthrough = True

    parent_name = _get_shape_name(parent_grp)
    virt_tag = " (virtual wrapper)" if is_virtual else ""
    ident_tag = " [IDENTITY PASSTHROUGH]" if identity_passthrough else ""
    print(f"  Found parent group: '{parent_name}'{virt_tag}{ident_tag}")

    # Learn the layout descriptor
    desc = ld_learn(parent_grp, source_template=str(pptx_path),
                    source_slide=0, verbose=verbose,
                    sp_tree=sp_tree if is_virtual else None,
                    slide_w=slide_w, slide_h=slide_h,
                    identity_passthrough=identity_passthrough)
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

    # Phase 2b: Semantic classification (slide_analyzer)
    # Pass the descriptor so SA uses authoritative stage/layout detection
    sa_by_name_pos, sa_metadata_obj = _run_semantic_classification(
        prs, sp_tree, verbose=verbose, descriptor=desc)

    # Merge semantic results into spatial — SA overrides spatial when available
    for key, sa_info in sa_by_name_pos.items():
        existing = spatial_by_name_z.get(key, {})
        # SA takes priority for element_category and zone_type
        if sa_info.get('element_category') and sa_info['element_category'] != 'other':
            existing['element_category'] = sa_info['element_category']
        if sa_info.get('zone_type'):
            existing['zone_type'] = sa_info['zone_type']
        if sa_info.get('stage_index') is not None:
            existing['stage_index'] = sa_info['stage_index']
        if sa_info.get('is_repeatable'):
            existing['is_repeatable'] = True
        spatial_by_name_z[key] = existing

    # Export diagnostic SVG so user can visually verify what was learned
    svg_path = pptx_path.with_suffix('.learned.svg')
    try:
        theme_colors = extract_theme_colors(prs)
        sa_elements = sa_classify(sp_tree, theme_colors, verbose=False)
        export_svg(sa_elements, sa_metadata_obj,
                   theme_colors, str(pptx_path), str(svg_path))
        print(f"  Diagnostic SVG: {svg_path}")
    except Exception as e:
        print(f"  Warning: SVG export failed: {e}")

    # Phase 3: Content mapping (infer content roles)
    if verbose:
        print(f"\n  Content role inference:")
    content_roles = _infer_content_roles_batch(
        sp_tree, parent_grp, desc, stage_positions,
        spatial_by_name_z, verbose=verbose)

    # Serialize parent group XML
    parent_xml = etree.tostring(parent_grp, encoding='unicode')

    # Extract colors — prefer slide_analyzer palette, fall back to XML extraction
    color_palette = list(sa_metadata_obj.color_palette) if sa_metadata_obj.color_palette else []
    accent_colors = []
    if not color_palette:
        for unit_el in parent_grp.findall('{%s}grpSp' % NS['p']):
            fill_type, colors = _get_fill_info(unit_el)
            if colors:
                color_palette.extend(colors)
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

    # Derive orientation — use descriptor axis when available (authoritative),
    # fall back to SA metadata for backward compatibility
    if desc:
        sa_orientation = desc.axis  # 'vertical', 'horizontal', 'grid'
    else:
        sa_orientation = 'vertical'
        if sa_metadata_obj.layout_type == 'linear_h':
            sa_orientation = 'horizontal'
        elif sa_metadata_obj.layout_type == 'radial':
            sa_orientation = 'radial'
        elif sa_metadata_obj.layout_type == 'grid':
            sa_orientation = 'grid'

    # Use SA template_class for type if user passed default 'funnel'
    effective_type = template_type
    if sa_metadata_obj.template_class and template_type == 'funnel':
        effective_type = sa_metadata_obj.template_class

    # Classify dominant treatment type from stage shapes.
    # Gap 4: Weight by area so visually dominant shapes (stage shapes) win
    # over small icons/decoratives. This is generic — the largest shapes
    # in any template are always the stage shapes.
    # Use the same unit_tag logic as the stage storage loop to identify stages.
    _treat_unit_tag = detect_unit_tag(parent_grp)
    if _treat_unit_tag == 'grpSp':
        _treat_stage_els = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        _treat_stage_els = parent_grp.findall('{%s}sp' % NS['p'])
    treatment_area_weights = {}  # treatment_type → total area weight
    for stage_el_t in _treat_stage_els:
        stage_xf_t = _get_xfrm(stage_el_t)
        stage_area = max(stage_xf_t['cx'] * stage_xf_t['cy'], 1)
        enh_t = _extract_enhanced(stage_el_t)
        if enh_t['path_data_json']:
            try:
                meta_t = json.loads(enh_t['path_data_json'])
                tt = meta_t.get('treatment_type', 'unknown')
                treatment_area_weights[tt] = treatment_area_weights.get(tt, 0) + stage_area
            except (json.JSONDecodeError, TypeError):
                pass
        # Also check children for treatment, weighted by their own area
        for child_t in stage_el_t:
            ctag = child_t.tag.split('}')[-1] if '}' in child_t.tag else child_t.tag
            if ctag not in ('sp', 'grpSp'):
                continue
            child_xf_t = _get_xfrm(child_t)
            child_area = max(child_xf_t['cx'] * child_xf_t['cy'], 1)
            enh_ct = _extract_enhanced(child_t)
            if enh_ct['path_data_json']:
                try:
                    meta_ct = json.loads(enh_ct['path_data_json'])
                    tt = meta_ct.get('treatment_type', 'unknown')
                    treatment_area_weights[tt] = treatment_area_weights.get(tt, 0) + child_area
                except (json.JSONDecodeError, TypeError):
                    pass

    dominant_treatment = 'flat'
    if treatment_area_weights:
        # Prefer non-unknown treatments
        known = {k: v for k, v in treatment_area_weights.items() if k != 'unknown'}
        if known:
            dominant_treatment = max(known, key=known.get)
        elif 'unknown' in treatment_area_weights:
            dominant_treatment = 'flat'  # Default when we can't tell

    if verbose:
        print(f"  Treatment classification: {dominant_treatment} (area weights: {treatment_area_weights})")

    # Extract feature vector for genome matching
    feature_vector_json = ""
    try:
        from feature_extractor import extract_slide_features
        from element_classifier import get_stage_elements
        stages_ec, all_elems_ec = get_stage_elements(sp_tree, prs.slide_width, prs.slide_height)
        stage_els_raw = [s.element for s in stages_ec]
        all_els_raw = [e.element for e in all_elems_ec]
        fv = extract_slide_features(sp_tree, prs.slide_width, prs.slide_height,
                                    stage_els_raw, all_els_raw)
        feature_vector_json = json.dumps(fv)
    except Exception:
        pass

    # Extract theme blob for scheme color fidelity
    theme_blob = b""
    try:
        master_part = slide.slide_layout.slide_master.part
        theme_part = master_part.part_related_by(
            'http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme')
        if theme_part:
            theme_blob = theme_part.blob
    except Exception:
        pass

    # Phase 1A: Compute element coverage
    _unit_tag_cov = detect_unit_tag(parent_grp)
    if _unit_tag_cov == 'grpSp':
        _source_units_cov = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        _source_units_cov = parent_grp.findall('{%s}sp' % NS['p'])
    coverage = compute_element_coverage(sp_tree, parent_grp, _source_units_cov)
    coverage_json = json.dumps(coverage)
    if coverage['dropped'] > 0:
        import logging as _logging
        _logging.getLogger(__name__).warning(
            f"Element coverage: {coverage['dropped']} elements dropped "
            f"(total={coverage['total']}, processed={coverage['processed']}, "
            f"fixed={coverage['fixed']})")
    if verbose:
        print(f"  Element coverage: total={coverage['total']}, "
              f"processed={coverage['processed']}, fixed={coverage['fixed']}, "
              f"dropped={coverage['dropped']}")

    # Phase 11A: Extract animations and transitions from slide
    _animations_json = ""
    try:
        _anim_data = _extract_animations(slide._element)
        if _anim_data:
            _animations_json = json.dumps(_anim_data)
    except Exception:
        pass

    # Phase 9: Extract color progression from DLM for template-level storage
    _cp_type = ""
    _cp_params_json = ""
    _cp_seq_json = ""
    try:
        _dl = desc.canonical_geometry.get("design_language", {}) if desc.canonical_geometry else {}
        _cp = _dl.get("color_progression", {})
        if _cp:
            _cp_type = _cp.get("type", "")
            _cp_params = _cp.get("params", {})
            _cp_seq = _cp.get("color_sequence", [])
            _cp_params_json = json.dumps(_cp_params) if _cp_params else ""
            _cp_seq_json = json.dumps(_cp_seq) if _cp_seq else ""
    except Exception:
        pass

    # Create template record
    template = Template(
        id=template_id,
        name=template_name,
        template_type=effective_type,
        tags=[effective_type, 'infographic', dominant_treatment],
        use_cases=[f'{effective_type} visualization'],
        industry=['general'],
        description=f'{effective_type.capitalize()} template with {desc.source_unit_count} stages',
        slide_width=prs.slide_width,
        slide_height=prs.slide_height,
        stage_count=desc.source_unit_count,
        min_stages=2,
        max_stages=10,
        orientation=sa_orientation,
        color_palette=color_palette[:10],  # Cap at 10
        accent_colors=accent_colors[:10],
        title_font=title_font,
        title_size=title_size,
        body_font=body_font,
        body_size=body_size,
        layout_descriptor_json=desc_json,
        parent_group_xml=parent_xml,
        feature_vector=feature_vector_json,
        theme_blob=theme_blob,
        element_coverage=coverage_json,
        color_progression_type=_cp_type,
        color_progression_params=_cp_params_json,
        color_sequence=_cp_seq_json,
        animations_json=_animations_json,
    )

    # Save to DB
    db = get_db()
    db.save_template(template)
    print(f"  Saved template: {template_id}")

    # Extract and store all shapes
    element_count = 0
    z_order = 0

    # Build set of elements that are children of parent_grp (handled by
    # stage loop + non-stage loop below). Skip them in the top-level loop
    # to avoid duplicates. For virtual wrappers, original_elements are the
    # actual sp_tree children that were wrapped.
    # C13 Fix: Use `el is other_el` identity instead of id() which is unstable for lxml
    _parent_grp_children = [parent_grp]
    for child in parent_grp:
        ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if ctag in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            _parent_grp_children.append(child)
    # For virtual wrappers, the original sp_tree elements are tracked
    for orig_el in original_elements:
        _parent_grp_children.append(orig_el)

    def _is_parent_child(el):
        return any(el is pc for pc in _parent_grp_children)

    # First: store all top-level shapes in the slide (outside the parent group)
    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
        if _is_parent_child(top_el):
            continue  # Skip: handled by stage/non-stage loops below
        if tag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            continue

        name = _get_shape_name(top_el)
        if not name:
            continue

        parsed = parse_shape_name(name)
        xf = _get_xfrm(top_el)
        fill_type, fill_colors = _get_fill_info(top_el)
        text, font_name, font_size, font_color = _get_text_info(top_el)
        shape_type = _detect_shape_type(top_el)
        enh = _extract_enhanced(top_el)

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

        # Force zero-size elements and placeholders to fixed (never repeat them)
        if (xf['cx'] == 0 and xf['cy'] == 0) or 'placeholder' in name.lower():
            elem_repeatable = False
            elem_stage_idx = None

        rich_text = _get_rich_text_info(top_el)
        max_chars = _estimate_max_chars(xf['cx'], xf['cy'], font_size, rich_text['line_spacing'])
        content_hint = _infer_content_hint(elem_zone, font_size, text, xf['cx'], xf['cy'], elem_stage_idx)

        # Phase 8: Add stage-anchor ratios for companion elements
        if elem_repeatable and elem_stage_idx and stage_positions and elem_stage_idx <= len(stage_positions):
            anchor_stage = stage_positions[elem_stage_idx - 1]
            anchor_ratios = {
                'anchor_stage_index': elem_stage_idx,
                'p_ratio': ((xf['x'] - anchor_stage['x']) / anchor_stage['cx']
                           if anchor_stage['cx'] else 0) if desc.axis == "horizontal"
                          else ((xf['y'] - anchor_stage['y']) / anchor_stage['cy']
                               if anchor_stage['cy'] else 0),
                'c_offset_ratio': ((xf['y'] - anchor_stage['y']) / anchor_stage['cy']
                                  if anchor_stage['cy'] else 0) if desc.axis == "horizontal"
                                else ((xf['x'] - anchor_stage['x']) / anchor_stage['cx']
                                     if anchor_stage['cx'] else 0),
                'width_ratio_to_stage': xf['cx'] / anchor_stage['cx'] if anchor_stage['cx'] else 0,
                'height_ratio_to_stage': xf['cy'] / anchor_stage['cy'] if anchor_stage['cy'] else 0,
            }
            # Merge into path_data
            pd = json.loads(enh['path_data_json']) if enh['path_data_json'] else {}
            pd['stage_anchor'] = anchor_ratios
            enh['path_data_json'] = json.dumps(pd)

        # Phase 17: Compute scope and semantic_pattern guarantee
        _el_scope, _el_prox = _compute_element_scope(xf, stage_positions,
                                                      prs.slide_width, prs.slide_height)
        _el_sem_pat = _ensure_semantic_pattern(
            _make_semantic_pattern(parsed), elem_category, elem_zone, shape_type)
        _el_role = 'external_companion' if elem_repeatable else 'fixed'
        # Phase 20: Membership score (stage_elements not yet available at this point)
        _el_membership = _compute_membership_score(
            xf, stage_positions, [], desc,
            elem_category=elem_category)

        # Phase 2A: Connector topology + Phase 3A: Text scaling rules
        _cxn_topo = _extract_connector_topology(top_el)
        _font_area_ratio, _src_font_sz, _autofit = _extract_text_scaling_rules(top_el, xf)

        elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=name,
            semantic_pattern=_el_sem_pat,
            element_category=elem_category,
            zone_type=elem_zone,
            is_repeatable=elem_repeatable,
            stage_index=elem_stage_idx,
            repeat_axis=desc.axis,
            x=xf['x'], y=xf['y'], width=xf['cx'], height=xf['cy'],
            rotation=enh['rotation'],
            x_ratio=xf['x'] / prs.slide_width if prs.slide_width else 0,
            y_ratio=xf['y'] / prs.slide_height if prs.slide_height else 0,
            width_ratio=xf['cx'] / prs.slide_width if prs.slide_width else 0,
            height_ratio=xf['cy'] / prs.slide_height if prs.slide_height else 0,
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=fill_type,
            fill_colors=fill_colors,
            fill_angle=enh['fill_angle'],
            stroke_color=enh['stroke_color'],
            stroke_width=enh['stroke_width'],
            opacity=enh['opacity'],
            shape_type=shape_type,
            xml_blob=etree.tostring(top_el, encoding='unicode'),
            path_data=enh['path_data_json'],
            has_text=bool(text),
            placeholder_text=text,
            text_anchor=enh['text_anchor'],
            text_valign=enh['text_valign'],
            font_name=font_name, font_size=font_size, font_color=font_color,
            text_runs=json.dumps(rich_text['text_runs']),
            paragraph_count=rich_text['paragraph_count'],
            line_spacing=rich_text['line_spacing'],
            space_before=rich_text['space_before'],
            space_after=rich_text['space_after'],
            text_inset=json.dumps(rich_text['text_inset']),
            text_wrap=rich_text['text_wrap'],
            auto_fit=rich_text['auto_fit'],
            max_chars=max_chars,
            content_hint=content_hint,
            parent_id=None,
            z_order=z_order,
            element_role=_el_role,
            scope=_el_scope,
            source_name=name,
            membership_score=_el_membership,
            connector_start_ref=_cxn_topo.get('start_id'),
            connector_end_ref=_cxn_topo.get('end_id'),
            connector_start_site=_cxn_topo.get('start_site'),
            connector_end_site=_cxn_topo.get('end_site'),
            connector_type=_cxn_topo.get('connector_type'),
            font_to_area_ratio=_font_area_ratio,
            source_font_size=_src_font_sz,
            autofit_type=_autofit,
        )
        db.save_element(elem)
        element_count += 1
        z_order += 1

        if verbose:
            print(f"  [{element_count}] {name} ({shape_type}) at ({xf['x']},{xf['y']}) {xf['cx']}x{xf['cy']}")

        # Gap 2: For top-level grpSp (e.g. callout groups), store children with
        # parent_offset ratios so generation can reconstruct them accurately.
        if tag == 'grpSp':
            child_count, z_order = _store_grpsp_children(
                top_el, xf, elem.id, template_id,
                elem_stage_idx, desc, db, z_order, verbose=verbose,
                sa_by_name_pos=sa_by_name_pos)
            element_count += child_count

    # Second: store shapes INSIDE the parent group's stage sub-groups
    unit_tag = detect_unit_tag(parent_grp)
    if unit_tag == 'grpSp':
        all_stage_candidates = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        all_stage_candidates = parent_grp.findall('{%s}sp' % NS['p'])

    # Build XML index → spatial index mapping from the descriptor.
    # For horizontal layouts, XML order may differ from left-to-right spatial order.
    # unit_xml_order[spatial_idx] = xml_idx, so invert it:
    xml_to_spatial = {}
    if desc.unit_xml_order:
        for spatial_idx, xml_idx in enumerate(desc.unit_xml_order):
            xml_to_spatial[xml_idx] = spatial_idx

    # Filter stage_groups to only include elements the descriptor identified as
    # actual stages. This prevents non-stage groups (e.g. "Full Infographic"
    # wrapper, companion groups) from being treated as repeatable stages.
    if desc.unit_xml_order and len(all_stage_candidates) > desc.source_unit_count:
        valid_xml_indices = set(desc.unit_xml_order)
        stage_groups = [el for i, el in enumerate(all_stage_candidates)
                        if i in valid_xml_indices]
        if verbose:
            skipped = len(all_stage_candidates) - len(stage_groups)
            print(f"  Filtered stage groups: {len(stage_groups)} of {len(all_stage_candidates)} "
                  f"({skipped} non-stage groups skipped)")
    else:
        stage_groups = all_stage_candidates

    for si, stage_el in enumerate(stage_groups):
        stage_name = _get_shape_name(stage_el)
        xf = _get_xfrm(stage_el)
        fill_type, fill_colors = _get_fill_info(stage_el)
        text, font_name, font_size, font_color = _get_text_info(stage_el)
        shape_type = _detect_shape_type(stage_el)
        enh = _extract_enhanced(stage_el)

        # Parse the stage group name
        if not stage_name:
            stage_name = f"Stage {si + 1} Group"
        parsed = parse_shape_name(stage_name)

        # Use spatial order for stage index (handles horizontal templates where
        # XML order is reversed). Falls back to XML order if no mapping.
        spatial_stage = xml_to_spatial.get(si, si) + 1

        stage_rich = _get_rich_text_info(stage_el)
        stage_max_chars = _estimate_max_chars(xf['cx'], xf['cy'], font_size, stage_rich['line_spacing'])
        stage_content_hint = _infer_content_hint('', font_size, text, xf['cx'], xf['cy'], spatial_stage)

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
            rotation=enh['rotation'],
            x_ratio=xf['x'] / prs.slide_width if prs.slide_width else 0,
            y_ratio=xf['y'] / prs.slide_height if prs.slide_height else 0,
            width_ratio=xf['cx'] / prs.slide_width if prs.slide_width else 0,
            height_ratio=xf['cy'] / prs.slide_height if prs.slide_height else 0,
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=fill_type, fill_colors=fill_colors,
            fill_angle=enh['fill_angle'],
            stroke_color=enh['stroke_color'],
            stroke_width=enh['stroke_width'],
            opacity=enh['opacity'],
            shape_type=shape_type,
            xml_blob=etree.tostring(stage_el, encoding='unicode'),
            path_data=enh['path_data_json'],
            has_text=bool(text),
            placeholder_text=text,
            text_anchor=enh['text_anchor'],
            text_valign=enh['text_valign'],
            font_name=font_name, font_size=font_size, font_color=font_color,
            text_runs=json.dumps(stage_rich['text_runs']),
            paragraph_count=stage_rich['paragraph_count'],
            line_spacing=stage_rich['line_spacing'],
            space_before=stage_rich['space_before'],
            space_after=stage_rich['space_after'],
            text_inset=json.dumps(stage_rich['text_inset']),
            text_wrap=stage_rich['text_wrap'],
            auto_fit=stage_rich['auto_fit'],
            max_chars=stage_max_chars,
            content_hint=stage_content_hint,
            parent_id=None,
            z_order=z_order,
            element_role='stage_unit',
            scope='local',
            stage_confidence=1.0,
            source_name=stage_name,
            membership_score=1.0,  # Stage units are definitionally infographic members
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
            # Collect ALL child elements: sp, grpSp, cxnSp, pic (not just sp)
            stage_children = []
            for child in stage_el:
                ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                if ctag in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
                    stage_children.append(child)
            for child in stage_children:
                child_name = _get_shape_name(child)
                if not child_name:
                    child_name = f"Stage {spatial_stage} Child"
                child_parsed = parse_shape_name(child_name)
                child_xf = _get_xfrm(child)
                child_ft, child_fc = _get_fill_info(child)
                child_text, cfn, cfs, cfc = _get_text_info(child)
                child_type = _detect_shape_type(child)
                child_enh = _extract_enhanced(child)

                # Phase 3: Use inferred role when annotation is absent
                child_zone = child_parsed.get('zone_type', '')
                if not child_zone:
                    role = child_roles.get(child_name, {})
                    child_zone = role.get('zone_type', '')
                child_category = child_parsed.get('category', 'other')
                if child_category == 'other' and child_zone:
                    child_category = 'content'

                # Check SA results for better category/zone
                sa_key = (child_name, child_xf['x'], child_xf['y'])
                sa_child = sa_by_name_pos.get(sa_key, {})
                if child_category == 'other' and sa_child.get('element_category') and sa_child['element_category'] != 'other':
                    child_category = sa_child['element_category']
                if not child_zone and sa_child.get('zone_type'):
                    child_zone = sa_child['zone_type']

                # Final fallback: infer from name and shape type (Phase 17: log name usage)
                if child_category == 'other':
                    name_lower = child_name.lower()
                    _name_inferred = False
                    if 'decorat' in name_lower or 'background' in name_lower:
                        child_category = 'decorative'
                        _name_inferred = True
                    elif 'icon' in name_lower or 'image' in name_lower:
                        child_category = 'visual'
                        _name_inferred = True
                    elif 'connector' in name_lower:
                        child_category = 'structural'
                        _name_inferred = True
                    elif child_text:
                        child_category = 'content'
                    elif child_type in ('picture',):
                        child_category = 'visual'
                    elif child_type in ('freeform',) and not child_text:
                        child_category = 'structural'
                    else:
                        child_category = 'decorative'
                    if _name_inferred:
                        log.debug("NAME_CATEGORY stage_child: '%s' -> %s", child_name, child_category)

                # Compute sub-shape offset relative to parent stage group
                parent_offset = _compute_parent_offset(child_xf, xf)
                child_path_data = _enrich_path_data_with_offset(
                    child_enh['path_data_json'], parent_offset)

                # Gap 1: For grpSp children of stages, store child count
                child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                if child_tag == 'grpSp':
                    sub_children = [c for c in child
                                    if (c.tag.split('}')[-1] if '}' in c.tag else c.tag)
                                    in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame')]
                    try:
                        pd = json.loads(child_path_data) if child_path_data else {}
                    except (json.JSONDecodeError, TypeError):
                        pd = {}
                    pd['children'] = len(sub_children)
                    child_path_data = json.dumps(pd)

                sc_rich = _get_rich_text_info(child)
                sc_max_chars = _estimate_max_chars(child_xf['cx'], child_xf['cy'], cfs, sc_rich['line_spacing'])
                sc_content_hint = _infer_content_hint(child_zone, cfs, child_text, child_xf['cx'], child_xf['cy'], spatial_stage)

                child_elem = ShapeElement(
                    id=str(uuid.uuid4()),
                    template_id=template_id,
                    semantic_name=child_name,
                    semantic_pattern=_ensure_semantic_pattern(
                        _make_semantic_pattern(child_parsed), child_category, child_zone, child_type),
                    element_category=child_category,
                    zone_type=child_zone,
                    is_repeatable=True,
                    stage_index=spatial_stage,
                    repeat_axis=desc.axis,
                    x=child_xf['x'], y=child_xf['y'],
                    width=child_xf['cx'], height=child_xf['cy'],
                    rotation=child_enh['rotation'],
                    # Phase 8: stage-relative ratios for non-stage children
                    x_ratio=parent_offset['x_ratio'],
                    y_ratio=parent_offset['y_ratio'],
                    width_ratio=parent_offset['width_ratio'],
                    height_ratio=parent_offset['height_ratio'],
                    progression_x_delta=0, progression_y_delta=0,
                    progression_width_scale=1.0, progression_height_scale=1.0,
                    fill_type=child_ft, fill_colors=child_fc,
                    fill_angle=child_enh['fill_angle'],
                    stroke_color=child_enh['stroke_color'],
                    stroke_width=child_enh['stroke_width'],
                    opacity=child_enh['opacity'],
                    shape_type=child_type,
                    xml_blob=etree.tostring(child, encoding='unicode'),
                    path_data=child_path_data,
                    has_text=bool(child_text),
                    placeholder_text=child_text,
                    text_anchor=child_enh['text_anchor'],
                    text_valign=child_enh['text_valign'],
                    font_name=cfn, font_size=cfs, font_color=cfc,
                    text_runs=json.dumps(sc_rich['text_runs']),
                    paragraph_count=sc_rich['paragraph_count'],
                    line_spacing=sc_rich['line_spacing'],
                    space_before=sc_rich['space_before'],
                    space_after=sc_rich['space_after'],
                    text_inset=json.dumps(sc_rich['text_inset']),
                    text_wrap=sc_rich['text_wrap'],
                    auto_fit=sc_rich['auto_fit'],
                    max_chars=sc_max_chars,
                    content_hint=sc_content_hint,
                    parent_id=stage_elem.id,
                    z_order=z_order,
                    element_role='stage_internal',
                    scope='local',
                    source_name=child_name,
                    membership_score=1.0,
                )
                db.save_element(child_elem)
                element_count += 1
                z_order += 1

                if verbose:
                    print(f"    [{element_count}] {child_name} ({child_type})")

                # Gap 1: For grpSp children of stage groups, recursively
                # store their sub-children with parent_offset ratios.
                if child_tag == 'grpSp':
                    sub_count, z_order = _store_grpsp_children(
                        child, child_xf, child_elem.id, template_id,
                        spatial_stage, desc, db, z_order, verbose=verbose,
                        sa_by_name_pos=sa_by_name_pos)
                    element_count += sub_count

    # Gap 1 + Gap 3: Store non-stage children of the parent group.
    # These are sp/grpSp/cxnSp/pic elements that are siblings of the stage
    # groups but are NOT stages themselves (e.g. icons, arrows, decoratives).
    # For each, compute parent_offset relative to the nearest stage (Gap 3).
    stage_group_set = set()
    for sg in stage_groups:
        stage_group_set.add(id(sg))

    non_stage_children = []
    for child in parent_grp:
        if id(child) in stage_group_set:
            continue
        ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if ctag not in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            continue
        non_stage_children.append(child)

    if non_stage_children and verbose:
        print(f"\n  Non-stage children of infographic group: {len(non_stage_children)}")

    # Build stage xform list (in spatial order) for nearest-stage lookup
    stage_xforms_spatial = []  # list of (spatial_index_1based, xf_dict)
    for si_ns, sg_ns in enumerate(stage_groups):
        sp_idx = xml_to_spatial.get(si_ns, si_ns) + 1
        sg_xf = _get_xfrm(sg_ns)
        stage_xforms_spatial.append((sp_idx, sg_xf))
    stage_xforms_spatial.sort(key=lambda t: t[0])

    for nsc in non_stage_children:
        nsc_name = _get_shape_name(nsc)
        if not nsc_name:
            nsc_tag = nsc.tag.split('}')[-1] if '}' in nsc.tag else nsc.tag
            nsc_name = f"InfographicChild {nsc_tag}"
        nsc_parsed = parse_shape_name(nsc_name)
        nsc_xf = _get_xfrm(nsc)
        nsc_ft, nsc_fc = _get_fill_info(nsc)
        nsc_text, nsc_fn, nsc_fs, nsc_fcolor = _get_text_info(nsc)
        nsc_type = _detect_shape_type(nsc)
        nsc_enh = _extract_enhanced(nsc)

        # Find nearest stage by progression-axis center distance (Gap 3)
        # Parametric: use Y for vertical, X for horizontal
        anchor_stage = None
        nearest_stage_xf = None
        if stage_xforms_spatial:
            p_pos = 'y' if desc.axis == 'vertical' else 'x'
            p_size = 'cy' if desc.axis == 'vertical' else 'cx'
            nsc_center = nsc_xf[p_pos] + nsc_xf[p_size] / 2
            best = min(stage_xforms_spatial,
                       key=lambda t: abs((t[1][p_pos] + t[1][p_size] / 2) - nsc_center))
            anchor_stage = best[0]
            nearest_stage_xf = best[1]

        # Compute parent_offset relative to the anchor stage
        nsc_offset = {}
        if nearest_stage_xf:
            nsc_offset = _compute_parent_offset(nsc_xf, nearest_stage_xf)
            nsc_offset['anchor_stage'] = anchor_stage
        nsc_path_data = _enrich_path_data_with_offset(
            nsc_enh['path_data_json'], nsc_offset)

        # Phase 8: Add stage_anchor ratios for non-stage children
        if anchor_stage and nearest_stage_xf:
            anchor_ratios = {
                'anchor_stage_index': anchor_stage,
                'p_ratio': ((nsc_xf['x'] - nearest_stage_xf['x']) / nearest_stage_xf['cx']
                           if nearest_stage_xf['cx'] else 0) if desc.axis == "horizontal"
                          else ((nsc_xf['y'] - nearest_stage_xf['y']) / nearest_stage_xf['cy']
                               if nearest_stage_xf['cy'] else 0),
                'c_offset_ratio': ((nsc_xf['y'] - nearest_stage_xf['y']) / nearest_stage_xf['cy']
                                  if nearest_stage_xf['cy'] else 0) if desc.axis == "horizontal"
                                else ((nsc_xf['x'] - nearest_stage_xf['x']) / nearest_stage_xf['cx']
                                     if nearest_stage_xf['cx'] else 0),
                'width_ratio_to_stage': nsc_xf['cx'] / nearest_stage_xf['cx'] if nearest_stage_xf['cx'] else 0,
                'height_ratio_to_stage': nsc_xf['cy'] / nearest_stage_xf['cy'] if nearest_stage_xf['cy'] else 0,
            }
            pd = json.loads(nsc_path_data) if nsc_path_data else {}
            pd['stage_anchor'] = anchor_ratios
            nsc_path_data = json.dumps(pd)

        # For grpSp, store child count in path_data
        nsc_tag_str = nsc.tag.split('}')[-1] if '}' in nsc.tag else nsc.tag
        if nsc_tag_str == 'grpSp':
            sub_children = [c for c in nsc
                            if (c.tag.split('}')[-1] if '}' in c.tag else c.tag)
                            in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame')]
            try:
                pd = json.loads(nsc_path_data) if nsc_path_data else {}
            except (json.JSONDecodeError, TypeError):
                pd = {}
            pd['children'] = len(sub_children)
            nsc_path_data = json.dumps(pd)

        nsc_category = nsc_parsed.get('category', 'structural')
        if nsc_category == 'other':
            nsc_category = 'structural'

        nsc_zone = nsc_parsed.get('zone_type', '')
        nsc_rich = _get_rich_text_info(nsc)
        nsc_max_chars = _estimate_max_chars(nsc_xf['cx'], nsc_xf['cy'], nsc_fs, nsc_rich['line_spacing'])
        nsc_content_hint = _infer_content_hint(nsc_zone, nsc_fs, nsc_text, nsc_xf['cx'], nsc_xf['cy'], anchor_stage)

        # Phase 17: Compute scope for non-stage children
        _nsc_scope, _ = _compute_element_scope(nsc_xf, stage_positions,
                                                prs.slide_width, prs.slide_height)
        _nsc_role = ('stage_companion' if anchor_stage is not None
                     else 'structural_decoration')
        # Phase 20: Membership score (stage_elements not yet available at this point)
        _nsc_membership = _compute_membership_score(
            nsc_xf, stage_positions, [], desc,
            elem_category=nsc_category)

        nsc_elem = ShapeElement(
            id=str(uuid.uuid4()),
            template_id=template_id,
            semantic_name=nsc_name,
            semantic_pattern=_ensure_semantic_pattern(
                _make_semantic_pattern(nsc_parsed), nsc_category, nsc_zone, nsc_type),
            element_category=nsc_category,
            zone_type=nsc_zone,
            is_repeatable=anchor_stage is not None,
            stage_index=anchor_stage,
            repeat_axis=desc.axis,
            x=nsc_xf['x'], y=nsc_xf['y'],
            width=nsc_xf['cx'], height=nsc_xf['cy'],
            rotation=nsc_enh['rotation'],
            x_ratio=nsc_xf['x'] / prs.slide_width if prs.slide_width else 0,
            y_ratio=nsc_xf['y'] / prs.slide_height if prs.slide_height else 0,
            width_ratio=nsc_xf['cx'] / prs.slide_width if prs.slide_width else 0,
            height_ratio=nsc_xf['cy'] / prs.slide_height if prs.slide_height else 0,
            progression_x_delta=0, progression_y_delta=0,
            progression_width_scale=1.0, progression_height_scale=1.0,
            fill_type=nsc_ft, fill_colors=nsc_fc,
            fill_angle=nsc_enh['fill_angle'],
            stroke_color=nsc_enh['stroke_color'],
            stroke_width=nsc_enh['stroke_width'],
            opacity=nsc_enh['opacity'],
            shape_type=nsc_type,
            xml_blob=etree.tostring(nsc, encoding='unicode'),
            path_data=nsc_path_data,
            has_text=bool(nsc_text),
            placeholder_text=nsc_text,
            text_anchor=nsc_enh['text_anchor'],
            text_valign=nsc_enh['text_valign'],
            font_name=nsc_fn, font_size=nsc_fs, font_color=nsc_fcolor,
            text_runs=json.dumps(nsc_rich['text_runs']),
            paragraph_count=nsc_rich['paragraph_count'],
            line_spacing=nsc_rich['line_spacing'],
            space_before=nsc_rich['space_before'],
            space_after=nsc_rich['space_after'],
            text_inset=json.dumps(nsc_rich['text_inset']),
            text_wrap=nsc_rich['text_wrap'],
            auto_fit=nsc_rich['auto_fit'],
            max_chars=nsc_max_chars,
            content_hint=nsc_content_hint,
            parent_id=None,
            z_order=z_order,
            element_role=_nsc_role,
            scope=_nsc_scope,
            source_name=nsc_name,
            membership_score=_nsc_membership,
        )
        db.save_element(nsc_elem)
        element_count += 1
        z_order += 1

        if verbose:
            anchor_str = f" (anchor=stage {anchor_stage})" if anchor_stage else ""
            print(f"  [{element_count}] {nsc_name} ({nsc_type}){anchor_str}")

        # Gap 1: For grpSp non-stage children, also store their sub-children
        if nsc_tag_str == 'grpSp':
            child_count, z_order = _store_grpsp_children(
                nsc, nsc_xf, nsc_elem.id, template_id,
                anchor_stage, desc, db, z_order, verbose=verbose,
                sa_by_name_pos=sa_by_name_pos)
            element_count += child_count

    print(f"  Total elements stored: {element_count}")

    # Phase 13b: Detect companion families and store in genome
    _detect_and_store_companion_families(
        template_id, desc, parent_grp, stage_positions, db, verbose=verbose)

    # DLM: Compute design language model and store in canonical_geometry
    _compute_and_store_design_language(
        template_id, desc, stage_groups, stage_positions, db, verbose=verbose)

    # Phase 17: Post-storage enrichment (attachment targets + normalized names)
    # Run after companion family detection so companion_family_id is available.
    all_elements = db.get_elements(template_id)
    stage_elements = [e for e in all_elements if e.element_role == 'stage_unit']
    companion_elements = [e for e in all_elements
                          if e.element_role in ('stage_companion', 'external_companion')]

    # Phase 2C: Compute attachment targets for companions
    for elem in companion_elements:
        target_id, confidence = _compute_attachment_target(
            {'x': elem.x, 'y': elem.y, 'cx': elem.width, 'cy': elem.height},
            stage_elements, desc)
        if target_id:
            db.update_element_field(elem.id, 'attachment_target_id', target_id)
            db.update_element_field(elem.id, 'stage_confidence', confidence)

    # Phase 4: Derive normalized names for all elements
    # Re-read to pick up attachment updates
    all_elements = db.get_elements(template_id)
    p17_count = 0
    for elem in all_elements:
        norm_name = _derive_normalized_name(elem, desc)
        db.update_element_field(elem.id, 'normalized_name', norm_name)
        p17_count += 1

    if verbose:
        print(f"  Phase 17: Enriched {p17_count} elements "
              f"({len(companion_elements)} attachment targets, {p17_count} normalized names)")

    print(f"  Database: {db.db_path}")
    return template_id


def check_genome_completeness(template_name: str) -> dict:
    """Check if a template's genome has all mandatory fields populated.

    Returns:
        {
            "complete": bool,
            "missing": [{"field": str, "description": str, "category": str}],
            "populated": [{"field": str, "value": any, "category": str}],
            "score": float,  # 0.0-1.0 completeness ratio
        }
    """
    db = get_db()
    template = db.get_template_by_name(template_name)
    if not template:
        return {"complete": False, "missing": [{"field": "template",
                "description": "Template not found", "category": "system"}],
                "populated": [], "score": 0.0}

    # Parse layout descriptor
    desc_dict = {}
    if template.layout_descriptor_json:
        try:
            desc_dict = json.loads(template.layout_descriptor_json)
        except (json.JSONDecodeError, TypeError):
            pass

    cg = desc_dict.get("canonical_geometry", {})

    # Define mandatory genome fields with descriptions
    MANDATORY_FIELDS = [
        # Template-level (from DB record)
        ("stage_count", "Number of repeating stages", "structure",
         lambda: template.stage_count),
        ("progression_axis", "Layout axis (vertical/horizontal/radial/grid)", "structure",
         lambda: desc_dict.get("axis")),

        # Canonical geometry (from layout descriptor)
        ("visual_center", "Visual center point of infographic", "geometry",
         lambda: cg.get("visual_center")),
        ("envelope", "Bounding envelope of infographic region", "geometry",
         lambda: cg.get("envelope")),
        ("width_ratios", "Per-stage width as ratio of max (0-1)", "geometry",
         lambda: cg.get("width_ratios")),
        ("height_ratios", "Per-stage height as ratio of max (0-1)", "geometry",
         lambda: cg.get("height_ratios")),
        ("taper_type", "Taper pattern (none/linear/custom)", "geometry",
         lambda: cg.get("taper_type")),
        ("centering_rule", "How stages align on cross-axis", "geometry",
         lambda: cg.get("centering_rule")),
        ("spacing_mode", "How stages are spaced (uniform/overlap/proportional)", "geometry",
         lambda: cg.get("spacing_mode")),
    ]

    missing = []
    populated = []

    for field_name, description, category, getter in MANDATORY_FIELDS:
        value = getter()
        if value is None or value == "" or value == [] or value == {}:
            missing.append({
                "field": field_name,
                "description": description,
                "category": category,
            })
        else:
            populated.append({
                "field": field_name,
                "value": value if not isinstance(value, list) or len(value) <= 10
                         else f"[{len(value)} items]",
                "category": category,
            })

    total = len(MANDATORY_FIELDS)
    score = len(populated) / total if total > 0 else 0.0

    return {
        "complete": len(missing) == 0,
        "missing": missing,
        "populated": populated,
        "score": score,
    }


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
