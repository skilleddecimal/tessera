"""Phase 3: Genome — extract every OOXML property from each element.

Converts FlatElement list to GenomeElement list by parsing the XML blob
on each element and populating 14 objective fields. After this phase,
downstream code never needs to re-parse XML.

Objectives:
     1. Shape Identity          9. Connector Endpoints
     2. Placeholder Info       10. Picture Properties
     3. Shape Geometry         11. Animation Binding
     4. Fill Properties        12. Size Classification
     5. Outline Properties     13. Color Resolution
     6. Visual Effects         14. Visual Boundary Path
     7. Style References
     8. Text Body
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import (
    AnimationEffect, BBox, ColorRef, EffectsInfo, FillInfo,
    FlatElement, GenomeElement, OutlineInfo, SlideData, TextInfo,
    VisualPath,
)
from .genome_color import (
    collect_all_colors, find_color_child, parse_color_element,
)
from .genome_text import extract_text_info
from .genome_path import evaluate_visual_path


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


def _int_attr(el: etree._Element, name: str) -> Optional[int]:
    v = el.get(name)
    if v is None:
        return None
    try:
        return int(v)
    except ValueError:
        return None


def _bool_attr(el: etree._Element, name: str) -> Optional[bool]:
    v = el.get(name)
    if v is None:
        return None
    return v == '1' or v.lower() == 'true'


def _element_to_dict(el: etree._Element) -> Dict[str, Any]:
    d: Dict[str, Any] = dict(el.attrib)
    for child in el:
        tag = _local_name(child)
        if len(child) == 0 and not child.attrib:
            d[tag] = child.text or ''
        else:
            d[tag] = _element_to_dict(child)
    return d


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def extract_genome(
    elements: List[FlatElement],
    slide_data: SlideData,
) -> List[GenomeElement]:
    """Convert FlatElement list to GenomeElement list.

    Extracts all 14 genome objectives from each element's XML.

    Args:
        elements: Phase 2 output (flattened elements).
        slide_data: Phase 1 output (raw slide data).

    Returns:
        List of GenomeElement in the same order as input.
    """
    theme_map = slide_data.theme_map
    color_map = None
    if slide_data.theme_data and slide_data.theme_data.color_map:
        color_map = slide_data.theme_data.color_map

    slide_area = float(slide_data.slide_w) * float(slide_data.slide_h)

    # Pre-compute animation bindings (Obj 11)
    anim_map = _build_animation_map(slide_data.animation_tree)

    genome_elements: List[GenomeElement] = []

    for flat in elements:
        el = flat.xml_element
        tag = flat.tag

        ge = GenomeElement(
            # Copy all FlatElement fields
            index=flat.index,
            xml_element=flat.xml_element,
            tag=flat.tag,
            bbox=flat.bbox,
            rotation=flat.rotation,
            flip_h=flat.flip_h,
            flip_v=flat.flip_v,
            group_chain=flat.group_chain,
            nesting_depth=flat.nesting_depth,
            z_order=flat.z_order,
            source=flat.source,
            semantic_type=flat.semantic_type,
            flags=flat.flags,
            # Gap fields from Phase 2
            local_bbox=flat.local_bbox,
            local_rotation=flat.local_rotation,
            local_flip_h=flat.local_flip_h,
            local_flip_v=flat.local_flip_v,
            parent_group_id=flat.parent_group_id,
            was_alternate_content=flat.was_alternate_content,
            ac_requires=flat.ac_requires,
            rotation_raw=flat.rotation_raw,
            source_namespace=flat.source_namespace,
        )

        # Gap 4: Group xfrm for grpSp elements
        if tag == 'grpSp':
            ge.group_xfrm = _extract_group_xfrm(el)

        # Obj 1: Shape Identity (+ Gap 14: nvPr extras)
        _extract_identity(el, tag, ge)

        # Obj 2: Placeholder Info
        _extract_placeholder(el, tag, ge)

        # Obj 3: Shape Geometry
        _extract_geometry(el, tag, ge)

        # Obj 4: Fill Properties
        ge.fill = _extract_fill(el, tag, theme_map, color_map)

        # Obj 5: Outline Properties
        ge.outline = _extract_outline(el, tag, theme_map, color_map)

        # Obj 6: Visual Effects
        ge.effects = _extract_effects(el, tag, theme_map, color_map)

        # Obj 7: Style References
        ge.style_refs = _extract_style_refs(el, tag, theme_map, color_map)

        # Obj 8: Text Body
        ge.text = extract_text_info(el, theme_map, color_map)

        # Obj 9: Connector Endpoints
        if tag == 'cxnSp':
            ge.connector = _extract_connector(el)

        # Obj 10: Picture Properties
        if tag == 'pic':
            ge.picture = _extract_picture(el)

        # Obj 11: Animation Binding
        shape_id = ge.shape_id
        if shape_id and shape_id in anim_map:
            ge.animation_effects = anim_map[shape_id]

        # Obj 12: Size Classification (metrics — classification done after loop)
        ge.aspect_ratio = flat.bbox.aspect_ratio
        ge.area_pct = (flat.bbox.area / slide_area * 100.0
                       if slide_area > 0 else 0.0)

        # Obj 13: Color Resolution
        ge.resolved_colors = collect_all_colors(
            el, tag, theme_map, color_map)

        # Obj 14: Visual Boundary Path
        ge.visual_path = evaluate_visual_path(
            el, tag,
            flat.bbox.x, flat.bbox.y, flat.bbox.cx, flat.bbox.cy,
            flat.rotation, flat.flip_h, flat.flip_v,
            ge.adj_values if ge.adj_values else None,
        )

        # Gap 15: Unparsed extensions
        ge.extensions = _extract_extensions(el, tag)

        genome_elements.append(ge)

    # Obj 12: Size classification (requires full population for distribution)
    _classify_sizes(genome_elements)

    return genome_elements


# ---------------------------------------------------------------------------
#  Gap 4: Group coordinate system extraction
# ---------------------------------------------------------------------------

def _extract_group_xfrm(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Extract group's full xfrm including child coordinate space mapping."""
    grp_sp_pr = _find_by_local(el, 'grpSpPr')
    if grp_sp_pr is None:
        return None

    xfrm = _find_by_local(grp_sp_pr, 'xfrm')
    if xfrm is None:
        return None

    result: Dict[str, Any] = {}

    # Group's own position/size
    off = _find_by_local(xfrm, 'off')
    ext = _find_by_local(xfrm, 'ext')
    if off is not None:
        result['off_x'] = _int_attr(off, 'x') or 0
        result['off_y'] = _int_attr(off, 'y') or 0
    if ext is not None:
        result['ext_cx'] = _int_attr(ext, 'cx') or 0
        result['ext_cy'] = _int_attr(ext, 'cy') or 0

    # Child coordinate space
    ch_off = _find_by_local(xfrm, 'chOff')
    ch_ext = _find_by_local(xfrm, 'chExt')
    if ch_off is not None:
        result['ch_off_x'] = _int_attr(ch_off, 'x') or 0
        result['ch_off_y'] = _int_attr(ch_off, 'y') or 0
    if ch_ext is not None:
        result['ch_ext_cx'] = _int_attr(ch_ext, 'cx') or 0
        result['ch_ext_cy'] = _int_attr(ch_ext, 'cy') or 0

    # Rotation and flip
    rot_str = xfrm.get('rot', '0')
    try:
        result['rotation'] = int(rot_str) / 60000.0
    except (ValueError, TypeError):
        result['rotation'] = 0.0
    result['flip_h'] = xfrm.get('flipH', '0') == '1'
    result['flip_v'] = xfrm.get('flipV', '0') == '1'

    return result


# ---------------------------------------------------------------------------
#  Objective 1: Shape Identity
# ---------------------------------------------------------------------------

def _extract_identity(el: etree._Element, tag: str, ge: GenomeElement):
    """Extract id, name, description, hyperlinks, lock flags."""
    # Find cNvPr based on element type
    nv_tag_map = {
        'sp': 'nvSpPr', 'pic': 'nvPicPr', 'cxnSp': 'nvCxnSpPr',
        'graphicFrame': 'nvGraphicFramePr', 'grpSp': 'nvGrpSpPr',
        'contentPart': 'nvContentPartPr',
    }
    nv_tag = nv_tag_map.get(tag)
    if nv_tag is None:
        return

    nv_pr_el = _find_by_local(el, nv_tag)
    if nv_pr_el is None:
        return

    cnv_pr = _find_by_local(nv_pr_el, 'cNvPr')
    if cnv_pr is not None:
        ge.shape_id = cnv_pr.get('id')
        ge.shape_name = cnv_pr.get('name')
        ge.description = cnv_pr.get('descr')
        ge.title = cnv_pr.get('title')
        ge.hidden = cnv_pr.get('hidden', '0') == '1'

        # Hyperlinks
        for child in cnv_pr:
            ln = _local_name(child)
            if ln == 'hlinkClick':
                ge.hyperlinks.append(_parse_link(child, 'click'))
            elif ln == 'hlinkHover':
                ge.hyperlinks.append(_parse_link(child, 'hover'))

    # Lock flags
    cnv_sp_pr_tags = {
        'sp': 'cNvSpPr', 'pic': 'cNvPicPr', 'cxnSp': 'cNvCxnSpPr',
        'graphicFrame': 'cNvGraphicFramePr', 'grpSp': 'cNvGrpSpPr',
    }
    cnv_sp_tag = cnv_sp_pr_tags.get(tag)
    if cnv_sp_tag:
        cnv_sp_pr = _find_by_local(nv_pr_el, cnv_sp_tag)
        if cnv_sp_pr is not None:
            # Check for txBox
            if cnv_sp_pr.get('txBox') == '1':
                ge.is_textbox = True
            # Lock elements
            locks = _find_by_local(cnv_sp_pr, 'spLocks')
            if locks is None:
                locks = _find_by_local(cnv_sp_pr, 'cxnSpLocks')
            if locks is None:
                locks = _find_by_local(cnv_sp_pr, 'grpSpLocks')
            if locks is None:
                locks = _find_by_local(cnv_sp_pr, 'picLocks')
            if locks is not None:
                for attr, val in locks.attrib.items():
                    name = attr.split('}')[-1] if '}' in attr else attr
                    ge.lock_flags[name] = val == '1'

    # Gap 14: nvPr child elements (video, audio, custom data)
    nv_pr = _find_by_local(nv_pr_el, 'nvPr')
    if nv_pr is not None:
        for child in nv_pr:
            ln = _local_name(child)
            if ln in ('videoFile', 'video'):
                ge.has_video = True
                for attr_name, attr_val in child.attrib.items():
                    if attr_name.endswith('}link') or attr_name == 'link':
                        ge.video_rId = attr_val
                    elif attr_name.endswith('}id') or attr_name == 'id':
                        ge.video_rId = attr_val
            elif ln in ('audioFile', 'audio'):
                ge.has_audio = True
                for attr_name, attr_val in child.attrib.items():
                    if attr_name.endswith('}link') or attr_name == 'link':
                        ge.audio_rId = attr_val
                    elif attr_name.endswith('}id') or attr_name == 'id':
                        ge.audio_rId = attr_val


def _parse_link(el: etree._Element, link_type: str) -> Dict[str, str]:
    result = {'type': link_type}
    for attr_name, attr_val in el.attrib.items():
        name = attr_name.split('}')[-1] if '}' in attr_name else attr_name
        result[name] = attr_val
    return result


# ---------------------------------------------------------------------------
#  Objective 2: Placeholder Info
# ---------------------------------------------------------------------------

def _extract_placeholder(el: etree._Element, tag: str, ge: GenomeElement):
    """Extract placeholder type, idx, orient, sz."""
    if tag != 'sp':
        return

    nv_sp_pr = _find_by_local(el, 'nvSpPr')
    if nv_sp_pr is None:
        return
    nv_pr = _find_by_local(nv_sp_pr, 'nvPr')
    if nv_pr is None:
        return
    ph = _find_by_local(nv_pr, 'ph')
    if ph is None:
        return

    ge.placeholder = {
        'type': ph.get('type', 'body'),
        'idx': ph.get('idx'),
        'orient': ph.get('orient'),
        'sz': ph.get('sz'),
        'has_custom_prompt': ph.get('hasCustomPrompt', '0') == '1',
    }


# ---------------------------------------------------------------------------
#  Objective 3: Shape Geometry
# ---------------------------------------------------------------------------

def _extract_geometry(el: etree._Element, tag: str, ge: GenomeElement):
    """Extract preset geometry, adjustment values, custom geometry, path sig."""
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        return

    # Preset geometry
    prst_geom = _find_by_local(sp_pr, 'prstGeom')
    if prst_geom is not None:
        ge.preset = prst_geom.get('prst')
        av_lst = _find_by_local(prst_geom, 'avLst')
        if av_lst is not None:
            ge.adj_values = []
            for gd in av_lst:
                if _local_name(gd) == 'gd':
                    name = gd.get('name', '')
                    fmla = gd.get('fmla', '')
                    val = None
                    parts = fmla.strip().split()
                    if len(parts) >= 2 and parts[0] == 'val':
                        try:
                            val = int(parts[1])
                        except ValueError:
                            pass
                    ge.adj_values.append({
                        'name': name, 'fmla': fmla, 'val': val,
                    })

    # Custom geometry
    cust_geom = _find_by_local(sp_pr, 'custGeom')
    if cust_geom is not None:
        ge.custom_geometry = _parse_custom_geometry(cust_geom)
        # Path signature: hash of the path structure
        sig_data = etree.tostring(cust_geom, method='c14n')
        ge.path_signature = hashlib.md5(sig_data).hexdigest()[:12]

    # txXfrm (text frame transform different from shape)
    tx_xfrm = _find_by_local(sp_pr, 'txXfrm')
    if tx_xfrm is None:
        # Also check under shape itself for some namespaces
        tx_xfrm = _find_by_local(el, 'txXfrm')
    if tx_xfrm is not None:
        ge.tx_xfrm = _element_to_dict(tx_xfrm)

    # Geometry guides
    if cust_geom is not None:
        gd_lst = _find_by_local(cust_geom, 'gdLst')
        if gd_lst is not None:
            ge.geometry_guides = []
            for gd in gd_lst:
                if _local_name(gd) == 'gd':
                    ge.geometry_guides.append({
                        'name': gd.get('name', ''),
                        'fmla': gd.get('fmla', ''),
                    })


def _parse_custom_geometry(cust_geom: etree._Element) -> Dict[str, Any]:
    """Parse a:custGeom into a structured dict."""
    result: Dict[str, Any] = {'paths': [], 'guides': []}

    # Guides
    gd_lst = _find_by_local(cust_geom, 'gdLst')
    if gd_lst is not None:
        for gd in gd_lst:
            if _local_name(gd) == 'gd':
                result['guides'].append({
                    'name': gd.get('name', ''),
                    'fmla': gd.get('fmla', ''),
                })

    # Paths
    path_lst = _find_by_local(cust_geom, 'pathLst')
    if path_lst is not None:
        for path_el in path_lst:
            if _local_name(path_el) != 'path':
                continue
            path_data = {
                'w': _int_attr(path_el, 'w'),
                'h': _int_attr(path_el, 'h'),
                'fill': path_el.get('fill', 'norm'),
                'stroke': path_el.get('stroke', '1') != '0',
                'extrusionOk': path_el.get('extrusionOk', '1') != '0',
                'commands': [],
            }
            for cmd in path_el:
                cmd_tag = _local_name(cmd)
                cmd_data: Dict[str, Any] = {'type': cmd_tag}

                if cmd_tag in ('moveTo', 'lnTo'):
                    pt = _find_by_local(cmd, 'pt')
                    if pt is not None:
                        cmd_data['x'] = pt.get('x', '0')
                        cmd_data['y'] = pt.get('y', '0')

                elif cmd_tag in ('cubicBezTo', 'quadBezTo'):
                    pts = []
                    for pt in cmd:
                        if _local_name(pt) == 'pt':
                            pts.append({
                                'x': pt.get('x', '0'),
                                'y': pt.get('y', '0'),
                            })
                    cmd_data['points'] = pts

                elif cmd_tag == 'arcTo':
                    cmd_data['wR'] = cmd.get('wR', '0')
                    cmd_data['hR'] = cmd.get('hR', '0')
                    cmd_data['stAng'] = cmd.get('stAng', '0')
                    cmd_data['swAng'] = cmd.get('swAng', '0')

                path_data['commands'].append(cmd_data)

            result['paths'].append(path_data)

    # Gap 9: Connection sites (cxnLst)
    cxn_lst = _find_by_local(cust_geom, 'cxnLst')
    if cxn_lst is not None:
        result['cxn_sites'] = []
        for cxn in cxn_lst:
            if _local_name(cxn) == 'cxn':
                site: Dict[str, Any] = {'ang': cxn.get('ang', '0')}
                pos = _find_by_local(cxn, 'pos')
                if pos is not None:
                    site['pos_x'] = pos.get('x', '0')
                    site['pos_y'] = pos.get('y', '0')
                result['cxn_sites'].append(site)

    # Gap 10: Text rectangle
    rect = _find_by_local(cust_geom, 'rect')
    if rect is not None:
        result['text_rect'] = {
            'l': rect.get('l', 'l'),
            't': rect.get('t', 't'),
            'r': rect.get('r', 'r'),
            'b': rect.get('b', 'b'),
        }

    # Gap 11: Adjust handles (ahLst)
    ah_lst = _find_by_local(cust_geom, 'ahLst')
    if ah_lst is not None:
        result['adjust_handles'] = []
        for ah in ah_lst:
            ah_tag = _local_name(ah)
            if ah_tag == 'ahXY':
                handle: Dict[str, Any] = {'type': 'xy'}
                handle.update(dict(ah.attrib))
                pos = _find_by_local(ah, 'pos')
                if pos is not None:
                    handle['pos_x'] = pos.get('x', '0')
                    handle['pos_y'] = pos.get('y', '0')
                result['adjust_handles'].append(handle)
            elif ah_tag == 'ahPolar':
                handle = {'type': 'polar'}
                handle.update(dict(ah.attrib))
                pos = _find_by_local(ah, 'pos')
                if pos is not None:
                    handle['pos_x'] = pos.get('x', '0')
                    handle['pos_y'] = pos.get('y', '0')
                result['adjust_handles'].append(handle)

    return result


# ---------------------------------------------------------------------------
#  Objective 4: Fill Properties
# ---------------------------------------------------------------------------

def _extract_fill(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> FillInfo:
    """Extract fill from spPr or grpSpPr."""
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        sp_pr = _find_by_local(el, 'grpSpPr')
    if sp_pr is None:
        return FillInfo(fill_type='none')

    for child in sp_pr:
        ftag = _local_name(child)

        if ftag == 'noFill':
            return FillInfo(fill_type='none')

        if ftag == 'solidFill':
            color = find_color_child(child, theme_map, color_map, 'fill')
            return FillInfo(fill_type='solid', color=color)

        if ftag == 'gradFill':
            return _parse_gradient_fill(child, theme_map, color_map)

        if ftag == 'pattFill':
            return _parse_pattern_fill(child, theme_map, color_map)

        if ftag == 'blipFill':
            return _parse_blip_fill(child)

        if ftag == 'grpFill':
            return FillInfo(fill_type='group')

    return FillInfo(fill_type='none')


def _parse_gradient_fill(
    el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> FillInfo:
    info = FillInfo(fill_type='gradient')
    info.gradient_rotate_with_shape = _bool_attr(el, 'rotWithShape')
    info.gradient_flip = el.get('flip')

    # Gradient stops
    gs_lst = _find_by_local(el, 'gsLst')
    if gs_lst is not None:
        info.gradient_stops = []
        for gs in gs_lst:
            if _local_name(gs) == 'gs':
                pos = _int_attr(gs, 'pos')
                color = find_color_child(
                    gs, theme_map, color_map,
                    f'gradient_stop_{pos}')
                info.gradient_stops.append({
                    'position': pos, 'color': color,
                })

    # Linear or path
    lin = _find_by_local(el, 'lin')
    if lin is not None:
        info.gradient_type = 'linear'
        ang = _int_attr(lin, 'ang')
        if ang is not None:
            info.gradient_angle = ang / 60000.0

    path = _find_by_local(el, 'path')
    if path is not None:
        info.gradient_type = 'path'
        info.gradient_path_type = path.get('path')
        fill_to = _find_by_local(path, 'fillToRect')
        if fill_to is not None:
            info.gradient_tile_rect = {
                'l': _int_attr(fill_to, 'l') or 0,
                't': _int_attr(fill_to, 't') or 0,
                'r': _int_attr(fill_to, 'r') or 0,
                'b': _int_attr(fill_to, 'b') or 0,
            }

    tile_rect = _find_by_local(el, 'tileRect')
    if tile_rect is not None:
        info.gradient_tile_rect = {
            'l': _int_attr(tile_rect, 'l') or 0,
            't': _int_attr(tile_rect, 't') or 0,
            'r': _int_attr(tile_rect, 'r') or 0,
            'b': _int_attr(tile_rect, 'b') or 0,
        }

    return info


def _parse_pattern_fill(
    el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> FillInfo:
    info = FillInfo(fill_type='pattern')
    info.pattern_preset = el.get('prst')

    fg = _find_by_local(el, 'fgClr')
    if fg is not None:
        info.pattern_fg_color = find_color_child(
            fg, theme_map, color_map, 'pattern_fg')

    bg = _find_by_local(el, 'bgClr')
    if bg is not None:
        info.pattern_bg_color = find_color_child(
            bg, theme_map, color_map, 'pattern_bg')

    return info


def _parse_blip_fill(el: etree._Element) -> FillInfo:
    info = FillInfo(fill_type='picture')

    blip = _find_by_local(el, 'blip')
    if blip is not None:
        for attr, val in blip.attrib.items():
            name = attr.split('}')[-1] if '}' in attr else attr
            if name == 'embed':
                info.blip_rId = val
            elif name == 'cstate':
                info.blip_compression = val

    src_rect = _find_by_local(el, 'srcRect')
    if src_rect is not None:
        info.blip_src_rect = {
            'l': _pct_attr(src_rect, 'l'),
            't': _pct_attr(src_rect, 't'),
            'r': _pct_attr(src_rect, 'r'),
            'b': _pct_attr(src_rect, 'b'),
        }

    stretch = _find_by_local(el, 'stretch')
    if stretch is not None:
        fill_rect = _find_by_local(stretch, 'fillRect')
        if fill_rect is not None:
            info.stretch_fill_rect = {
                'l': _int_attr(fill_rect, 'l') or 0,
                't': _int_attr(fill_rect, 't') or 0,
                'r': _int_attr(fill_rect, 'r') or 0,
                'b': _int_attr(fill_rect, 'b') or 0,
            }

    tile = _find_by_local(el, 'tile')
    if tile is not None:
        info.tile_mode = dict(tile.attrib)

    return info


def _pct_attr(el: etree._Element, name: str) -> float:
    v = el.get(name)
    if v is None:
        return 0.0
    try:
        return int(v) / 1000.0
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------
#  Objective 5: Outline Properties
# ---------------------------------------------------------------------------

def _extract_outline(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> OutlineInfo:
    """Extract outline (a:ln) from spPr."""
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        sp_pr = _find_by_local(el, 'grpSpPr')
    if sp_pr is None:
        return OutlineInfo()

    ln = _find_by_local(sp_pr, 'ln')
    if ln is None:
        return OutlineInfo()

    info = OutlineInfo(has_outline=True)
    info.width = _int_attr(ln, 'w')
    info.compound = ln.get('cmpd')
    info.cap = ln.get('cap')

    for child in ln:
        ctag = _local_name(child)

        if ctag == 'noFill':
            info.no_fill = True
        elif ctag == 'solidFill':
            info.color = find_color_child(
                child, theme_map, color_map, 'outline')
        elif ctag == 'gradFill':
            # Gap 18: Gradient fill on outline
            info.gradient_fill = _element_to_dict(child)
        elif ctag == 'pattFill':
            # Gap 18: Pattern fill on outline
            info.pattern_fill = _element_to_dict(child)
        elif ctag == 'prstDash':
            info.dash = child.get('val')
        elif ctag == 'custDash':
            info.custom_dash = []
            for ds in child:
                if _local_name(ds) == 'ds':
                    info.custom_dash.append({
                        'd': _int_attr(ds, 'd') or 0,
                        'sp': _int_attr(ds, 'sp') or 0,
                    })
        elif ctag == 'round':
            info.join = 'round'
        elif ctag == 'bevel':
            info.join = 'bevel'
        elif ctag == 'miter':
            info.join = 'miter'
            info.miter_limit = _int_attr(child, 'lim')
        elif ctag == 'headEnd':
            info.head_end = {
                'type': child.get('type', 'none'),
                'w': child.get('w', 'med'),
                'len': child.get('len', 'med'),
            }
        elif ctag == 'tailEnd':
            info.tail_end = {
                'type': child.get('type', 'none'),
                'w': child.get('w', 'med'),
                'len': child.get('len', 'med'),
            }

    return info


# ---------------------------------------------------------------------------
#  Objective 6: Visual Effects
# ---------------------------------------------------------------------------

def _extract_effects(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> EffectsInfo:
    """Extract effects from spPr."""
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        return EffectsInfo()

    info = EffectsInfo()

    effect_lst = _find_by_local(sp_pr, 'effectLst')
    if effect_lst is not None:
        for child in effect_lst:
            ctag = _local_name(child)
            if ctag == 'outerShdw':
                info.outer_shadow = _parse_shadow(child, theme_map, color_map)
            elif ctag == 'innerShdw':
                info.inner_shadow = _parse_shadow(child, theme_map, color_map)
            elif ctag == 'glow':
                d = dict(child.attrib)
                clr = find_color_child(child, theme_map, color_map, 'effect.glow')
                if clr:
                    d['color'] = {
                        'resolved_hex': clr.resolved_hex,
                        'raw_type': clr.raw_type,
                        'raw_value': clr.raw_value,
                    }
                info.glow = d
            elif ctag == 'softEdge':
                info.soft_edge = dict(child.attrib)
            elif ctag == 'reflection':
                info.reflection = dict(child.attrib)

    effect_dag = _find_by_local(sp_pr, 'effectDag')
    if effect_dag is not None:
        info.effect_dag = _element_to_dict(effect_dag)

    # 3D properties
    scene3d = _find_by_local(sp_pr, 'scene3d')
    if scene3d is not None:
        info.camera = _extract_3d_camera(scene3d)
        info.light_rig = _extract_3d_light(scene3d)

    sp3d = _find_by_local(sp_pr, 'sp3d')
    if sp3d is not None:
        info.shape_3d = _parse_shape_3d(sp3d)

    return info


def _parse_shadow(
    el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Dict[str, Any]:
    d: Dict[str, Any] = dict(el.attrib)
    clr = find_color_child(el, theme_map, color_map, 'effect.shadow')
    if clr:
        d['color'] = {
            'resolved_hex': clr.resolved_hex,
            'raw_type': clr.raw_type,
            'raw_value': clr.raw_value,
            'modifiers': clr.modifiers,
        }
    return d


def _extract_3d_camera(scene3d: etree._Element) -> Optional[Dict[str, Any]]:
    camera = _find_by_local(scene3d, 'camera')
    if camera is None:
        return None
    d: Dict[str, Any] = dict(camera.attrib)
    rot = _find_by_local(camera, 'rot')
    if rot is not None:
        d['rot'] = dict(rot.attrib)
    return d


def _extract_3d_light(scene3d: etree._Element) -> Optional[Dict[str, Any]]:
    rig = _find_by_local(scene3d, 'lightRig')
    if rig is None:
        return None
    d: Dict[str, Any] = dict(rig.attrib)
    rot = _find_by_local(rig, 'rot')
    if rot is not None:
        d['rot'] = dict(rot.attrib)
    return d


def _parse_shape_3d(sp3d: etree._Element) -> Dict[str, Any]:
    d: Dict[str, Any] = dict(sp3d.attrib)
    for child in sp3d:
        tag = _local_name(child)
        if tag in ('bevelT', 'bevelB'):
            d[tag] = dict(child.attrib)
        elif tag in ('extrusionClr', 'contourClr'):
            d[tag] = _element_to_dict(child)
    return d


# ---------------------------------------------------------------------------
#  Objective 7: Style References
# ---------------------------------------------------------------------------

def _extract_style_refs(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Optional[Dict[str, Any]]:
    """Extract style references (lnRef, fillRef, effectRef, fontRef)."""
    style = _find_by_local(el, 'style')
    if style is None:
        return None

    refs: Dict[str, Any] = {}
    for child in style:
        ctag = _local_name(child)
        if ctag in ('lnRef', 'fillRef', 'effectRef', 'fontRef'):
            idx = _int_attr(child, 'idx')
            clr = find_color_child(child, theme_map, color_map, f'style.{ctag}')
            refs[ctag] = {
                'idx': idx,
                'color': {
                    'resolved_hex': clr.resolved_hex,
                    'raw_type': clr.raw_type,
                    'raw_value': clr.raw_value,
                } if clr else None,
            }

    return refs if refs else None


# ---------------------------------------------------------------------------
#  Objective 9: Connector Endpoints
# ---------------------------------------------------------------------------

def _extract_connector(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Extract connector start/end shape references."""
    nv = _find_by_local(el, 'nvCxnSpPr')
    if nv is None:
        return None

    cnv_pr = _find_by_local(nv, 'cNvCxnSpPr')
    if cnv_pr is None:
        return None

    result: Dict[str, Any] = {}

    st_cxn = _find_by_local(cnv_pr, 'stCxn')
    if st_cxn is not None:
        result['start_id'] = st_cxn.get('id')
        result['start_idx'] = _int_attr(st_cxn, 'idx')

    end_cxn = _find_by_local(cnv_pr, 'endCxn')
    if end_cxn is not None:
        result['end_id'] = end_cxn.get('id')
        result['end_idx'] = _int_attr(end_cxn, 'idx')

    # Connector preset type
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is not None:
        prst_geom = _find_by_local(sp_pr, 'prstGeom')
        if prst_geom is not None:
            result['connector_type'] = prst_geom.get('prst')

    return result if result else None


# ---------------------------------------------------------------------------
#  Objective 10: Picture Properties
# ---------------------------------------------------------------------------

def _extract_picture(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Extract picture-specific properties."""
    result: Dict[str, Any] = {}

    blip_fill = _find_by_local(el, 'blipFill')
    if blip_fill is None:
        return None

    blip = _find_by_local(blip_fill, 'blip')
    if blip is not None:
        for attr, val in blip.attrib.items():
            name = attr.split('}')[-1] if '}' in attr else attr
            if name == 'embed':
                result['blip_embed_rId'] = val
            elif name == 'link':
                result['blip_link_rId'] = val
            elif name == 'cstate':
                result['compression'] = val

        # Image transforms
        for child in blip:
            ctag = _local_name(child)
            if ctag == 'duotone':
                result['duotone'] = _element_to_dict(child)
            elif ctag == 'grayscl':
                result['grayscale'] = True
            elif ctag == 'biLevel':
                result['bi_level'] = child.get('thresh')
            elif ctag == 'alphaModFix':
                result['alpha_mod'] = _int_attr(child, 'amt')
            elif ctag == 'clrChange':
                result['color_change'] = _element_to_dict(child)
            elif ctag == 'clrRepl':
                result['color_replace'] = _element_to_dict(child)
            elif ctag == 'extLst':
                for ext in child:
                    if _local_name(ext) == 'ext':
                        for sub in ext:
                            if _local_name(sub) in ('svgBlip', 'SVGBlip'):
                                for sattr, sval in sub.attrib.items():
                                    if sattr.endswith('}embed'):
                                        result['svg_rId'] = sval
                                    elif sattr == 'embed':
                                        result['svg_rId'] = sval

    # Source rect (crop)
    src_rect = _find_by_local(blip_fill, 'srcRect')
    if src_rect is not None:
        result['src_rect'] = {
            'l': _pct_attr(src_rect, 'l'),
            't': _pct_attr(src_rect, 't'),
            'r': _pct_attr(src_rect, 'r'),
            'b': _pct_attr(src_rect, 'b'),
        }

    # Fill mode
    stretch = _find_by_local(blip_fill, 'stretch')
    if stretch is not None:
        result['fill_mode'] = 'stretch'
    tile = _find_by_local(blip_fill, 'tile')
    if tile is not None:
        result['fill_mode'] = 'tile'
        result['tile_params'] = dict(tile.attrib)

    return result if result else None


# ---------------------------------------------------------------------------
#  Objective 11: Animation Binding
# ---------------------------------------------------------------------------

_NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
_NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def _build_animation_map(
    anim_tree: Optional[etree._Element],
) -> Dict[str, List[AnimationEffect]]:
    """Parse p:timing into a map of shape_id -> [AnimationEffect].

    Walks the timing tree to find all par/seq/anim* nodes and binds
    each effect to its target shape ID.
    """
    result: Dict[str, List[AnimationEffect]] = {}
    if anim_tree is None:
        return result

    seq_idx = [0]

    def _walk(node: etree._Element, trigger: str = 'onClick'):
        for child in node:
            tag = _local_name(child)

            if tag == 'par':
                _walk(child, trigger)
            elif tag == 'seq':
                _walk(child, trigger)
            elif tag == 'childTnLst':
                _walk(child, trigger)
            elif tag == 'tnLst':
                _walk(child, trigger)

            elif tag in ('anim', 'animEffect', 'animMotion', 'animRot',
                         'animScale', 'animClr', 'set'):
                effect = _parse_anim_effect(child, trigger, seq_idx[0])
                if effect:
                    # Find target shape ID
                    tgt_id = _find_anim_target(child)
                    if tgt_id:
                        result.setdefault(tgt_id, []).append(effect)
                        seq_idx[0] += 1

            elif tag == 'cTn':
                # Common time node — may contain stCondLst with trigger info
                new_trigger = trigger
                st_cond = _find_by_local(child, 'stCondLst')
                if st_cond is not None:
                    for cond in st_cond:
                        if _local_name(cond) == 'cond':
                            evt = cond.get('evt')
                            if evt == 'onClick':
                                new_trigger = 'onClick'
                            elif cond.get('delay') == '0':
                                new_trigger = 'withPrev'
                            else:
                                new_trigger = 'afterPrev'
                _walk(child, new_trigger)

    _walk(anim_tree)
    return result


def _parse_anim_effect(
    el: etree._Element,
    trigger: str,
    seq_idx: int,
) -> Optional[AnimationEffect]:
    """Parse a single animation effect element."""
    tag = _local_name(el)

    cTn = _find_by_local(el, 'cBhvr')
    if cTn is not None:
        inner_cTn = _find_by_local(cTn, 'cTn')
    else:
        inner_cTn = _find_by_local(el, 'cTn')

    dur = None
    preset_class = None
    preset_id = None
    preset_subtype = None

    if inner_cTn is not None:
        dur_str = inner_cTn.get('dur')
        if dur_str and dur_str != 'indefinite':
            try:
                dur = int(dur_str)
            except ValueError:
                pass
        preset_class = inner_cTn.get('presetClass')
        preset_id_str = inner_cTn.get('presetID')
        if preset_id_str:
            try:
                preset_id = int(preset_id_str)
            except ValueError:
                pass
        preset_subtype_str = inner_cTn.get('presetSubtype')
        if preset_subtype_str:
            try:
                preset_subtype = int(preset_subtype_str)
            except ValueError:
                pass

    # Map tag to effect type
    type_map = {
        'anim': 'property',
        'animEffect': 'effect',
        'animMotion': 'motion',
        'animRot': 'rotation',
        'animScale': 'scale',
        'animClr': 'color',
        'set': 'set',
    }
    effect_type = type_map.get(tag, 'unknown')
    if preset_class:
        class_map = {
            'entr': 'entrance', 'exit': 'exit',
            'emph': 'emphasis', 'path': 'motion',
            'mediacall': 'mediacall',
        }
        effect_type = class_map.get(preset_class, effect_type)

    # Gap 20: Extract additional animation detail from existing fields
    repeat_count = None
    auto_reverse = None
    speed = None
    accelerate = None
    decelerate = None
    build_type = None
    animated_property = None
    motion_path = None

    if inner_cTn is not None:
        rpt = inner_cTn.get('repeatCount')
        if rpt:
            repeat_count = rpt  # "indefinite" or numeric string
        auto_reverse = inner_cTn.get('autoRev') == '1' if inner_cTn.get('autoRev') else None
        spd_str = inner_cTn.get('spd')
        if spd_str:
            try:
                speed = float(spd_str)
            except ValueError:
                pass
        accel_str = inner_cTn.get('accel')
        if accel_str:
            try:
                accelerate = int(accel_str) / 100000.0
            except ValueError:
                pass
        decel_str = inner_cTn.get('decel')
        if decel_str:
            try:
                decelerate = int(decel_str) / 100000.0
            except ValueError:
                pass
        build_type = inner_cTn.get('grpId')

    # Animated property name (from cBhvr/attrNameLst)
    if cTn is not None:
        attr_name_lst = _find_by_local(cTn, 'attrNameLst')
        if attr_name_lst is not None:
            for attr_name_el in attr_name_lst:
                if _local_name(attr_name_el) == 'attrName':
                    animated_property = attr_name_el.text
                    break

    # Motion path (from animMotion)
    if tag == 'animMotion':
        motion_path = el.get('path')

    return AnimationEffect(
        effect_type=effect_type,
        preset_class=preset_class,
        preset_id=preset_id,
        preset_subtype=preset_subtype,
        duration_ms=dur,
        trigger=trigger,
        sequence_index=seq_idx,
        repeat_count=repeat_count,
        auto_reverse=auto_reverse,
        speed=speed,
        accelerate=accelerate,
        decelerate=decelerate,
        build_type=build_type,
        motion_path=motion_path,
        animated_property=animated_property,
    )


def _find_anim_target(el: etree._Element) -> Optional[str]:
    """Find the target shape ID from an animation element."""
    # Walk to find spTgt
    for desc in el.iter():
        if _local_name(desc) == 'spTgt':
            return desc.get('spid')
    return None


# ---------------------------------------------------------------------------
#  Objective 12: Size Classification
# ---------------------------------------------------------------------------

def _classify_sizes(elements: List[GenomeElement]):
    """Classify element sizes based on the distribution of areas.

    Uses percentile-based classification derived from the slide's own
    element population (Rule 13: no hardcoded thresholds).
    """
    if not elements:
        return

    areas = [(i, e.bbox.area) for i, e in enumerate(elements) if e.bbox.area > 0]
    if not areas:
        return

    # Sort by area for rank assignment
    areas.sort(key=lambda x: x[1])
    total = len(areas)

    for rank, (idx, area) in enumerate(areas):
        elements[idx].area_rank = rank + 1

    # Percentile-based classification
    for rank, (idx, area) in enumerate(areas):
        pct = rank / total
        if pct < 0.15:
            elements[idx].size_class = 'tiny'
        elif pct < 0.40:
            elements[idx].size_class = 'small'
        elif pct < 0.75:
            elements[idx].size_class = 'medium'
        else:
            elements[idx].size_class = 'large'


# ---------------------------------------------------------------------------
#  Gap 15: Extension extraction
# ---------------------------------------------------------------------------

def _extract_extensions(
    el: etree._Element, tag: str,
) -> Optional[List[Dict[str, Any]]]:
    """Extract unparsed extension lists from an element."""
    extensions = []

    # Check spPr/extLst and grpSpPr/extLst
    for pr_tag in ('spPr', 'grpSpPr'):
        pr = _find_by_local(el, pr_tag)
        if pr is not None:
            ext_lst = _find_by_local(pr, 'extLst')
            if ext_lst is not None:
                for ext in ext_lst:
                    if _local_name(ext) == 'ext':
                        uri = ext.get('uri', '')
                        content_xml = etree.tostring(
                            ext, encoding='unicode')
                        extensions.append({
                            'uri': uri,
                            'content_xml': content_xml,
                            'location': pr_tag,
                        })

    # Check element-level extLst (direct child)
    ext_lst = _find_by_local(el, 'extLst')
    if ext_lst is not None:
        for ext in ext_lst:
            if _local_name(ext) == 'ext':
                uri = ext.get('uri', '')
                content_xml = etree.tostring(ext, encoding='unicode')
                extensions.append({
                    'uri': uri,
                    'content_xml': content_xml,
                    'location': 'element',
                })

    return extensions if extensions else None
