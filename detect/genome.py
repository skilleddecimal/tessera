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
    theme_data = slide_data.theme_data

    # Per-source color maps: master/layout/slide each resolve colors through
    # their own clrMap inheritance chain. The merged color_map retained as
    # fallback for sources outside those three (e.g., smartart child drawings).
    def _color_map_for(source: str) -> Optional[Dict[str, str]]:
        if theme_data is None:
            return None
        if source == 'master':
            return theme_data.master_color_map or None
        if source == 'layout':
            return theme_data.layout_color_map or None
        # slide / smartart / fallback
        return (theme_data.slide_color_map
                or theme_data.color_map
                or None)

    slide_area = float(slide_data.slide_w) * float(slide_data.slide_h)

    # Pre-compute animation bindings (Obj 11)
    anim_map = _build_animation_map(slide_data.animation_tree)

    genome_elements: List[GenomeElement] = []

    for flat in elements:
        el = flat.xml_element
        tag = flat.tag
        color_map = _color_map_for(flat.source)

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

        # Obj 4: Fill Properties (with grpFill resolution up the chain)
        ge.fill = _extract_fill(
            el, tag, theme_map, color_map,
            group_chain=flat.group_chain,
        )

        # Obj 5: Outline Properties
        ge.outline = _extract_outline(el, tag, theme_map, color_map)

        # Obj 6: Visual Effects
        ge.effects = _extract_effects(el, tag, theme_map, color_map)

        # Obj 7: Style References
        ge.style_refs = _extract_style_refs(el, tag, theme_map, color_map)

        # Resolve unset fill/outline/effects from theme fmtScheme via style refs.
        # Must happen after Obj 4/5/6 so explicit values take precedence.
        _resolve_unset_from_style_refs(
            ge, el, theme_data, theme_map, color_map)

        # Obj 8: Text Body — with master txStyles inheritance fallback
        master_levels = _pick_master_style(theme_data, ge.placeholder)
        ge.text = extract_text_info(
            el, theme_map, color_map,
            master_style_levels=master_levels)

        # Obj 9: Connector Endpoints
        if tag == 'cxnSp':
            ge.connector = _extract_connector(el)

        # Obj 10: Picture Properties
        if tag == 'pic':
            ge.picture = _extract_picture(el)

        # B-5: graphicFrame content (chart / table / OLE / SmartArt)
        if tag == 'graphicFrame':
            ge.graphic_frame = _extract_graphic_frame(el)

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

    # Obj 9 post-pass: resolve connector endpoints to slide-space coordinates.
    # Done after the main loop so every target shape is available.
    _resolve_connector_endpoints(genome_elements)

    # B-4: Resolve the slide's effective background fill (slide → layout →
    # master precedence) and stash it on SlideData so downstream phases can
    # use it for role detection (background-vs-foreground) and generation.
    slide_data.effective_background = _resolve_effective_background(
        slide_data, theme_map)

    return genome_elements


def _resolve_effective_background(
    slide_data: SlideData,
    theme_map: Dict[str, str],
) -> Optional[Dict[str, Any]]:
    """Walk slide → layout → master background overrides and return the
    first non-empty bg element's parsed FillInfo.

    In OOXML, the slide's own p:bg (if present) fully overrides the layout
    background; the layout's p:bg fully overrides the master background.
    """
    td = slide_data.theme_data
    # Priority order: slide > layout > master
    candidates = [
        ('slide', slide_data.slide_background, theme_map,
         td.slide_color_map if td else None),
        ('layout', td.layout_background if td else None, theme_map,
         td.layout_color_map if td else None),
        ('master', td.master_background if td else None, theme_map,
         td.master_color_map if td else None),
    ]
    for source, bg_el, tmap, cmap in candidates:
        if bg_el is None:
            continue
        # Background can contain bgPr (with a fill child) or bgRef (theme style ref)
        bg_pr = _find_by_local(bg_el, 'bgPr')
        if bg_pr is not None:
            for child in bg_pr:
                ctag = _local_name(child)
                if ctag in _FILL_TAGS:
                    fi = _parse_fill_element(child, tmap, cmap)
                    if fi is not None:
                        return {
                            'source': source,
                            'fill_type': fi.fill_type,
                            'color': fi.color.__dict__ if fi.color else None,
                            'gradient_stops': list(fi.gradient_stops) if fi.gradient_stops else None,
                            'explicit_no_fill': fi.explicit_no_fill,
                        }
        bg_ref = _find_by_local(bg_el, 'bgRef')
        if bg_ref is not None and td is not None:
            # bgRef idx resolves into bgFillStyleLst
            try:
                idx = int(bg_ref.get('idx', '0'))
            except (TypeError, ValueError):
                idx = 0
            if idx >= 1001 and td.bg_fill_style_lst:
                i = idx - 1001
                if 0 <= i < len(td.bg_fill_style_lst):
                    tpl = td.bg_fill_style_lst[i]
                    ref_color = find_color_child(bg_ref, tmap, cmap, 'bgRef')
                    if ref_color is not None and ref_color.resolved_hex:
                        # Substitute phClr with the bgRef's color
                        hex_val = ref_color.resolved_hex.lstrip('#')
                        ref_color_el = etree.fromstring(
                            f'<a:srgbClr xmlns:a="{_NS_A}" val="{hex_val}"/>'
                        )
                        resolved_tpl = _substitute_phclr(tpl, ref_color_el)
                    else:
                        resolved_tpl = tpl
                    fi = _parse_fill_element(resolved_tpl, tmap, cmap)
                    if fi is not None:
                        return {
                            'source': source,
                            'fill_type': fi.fill_type,
                            'color': fi.color.__dict__ if fi.color else None,
                            'gradient_stops': list(fi.gradient_stops) if fi.gradient_stops else None,
                            'explicit_no_fill': fi.explicit_no_fill,
                            'from_bg_ref': True,
                        }
    return None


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
        # Canonical path signature: scale-invariant hash of path topology.
        # Normalizes coordinates into each path's local w/h box so two
        # visually identical shapes at different sizes (or with different
        # absolute integer coordinates) produce the same signature.
        ge.path_signature = _canonical_path_signature(ge.custom_geometry)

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


def _canonical_path_signature(custom_geometry: Dict[str, Any]) -> str:
    """Build a scale-invariant hash of a custom-geometry path structure.

    The signature ignores absolute coordinates and instead encodes the path
    topology (command sequence) plus normalized positions within each path's
    own w/h coordinate box. Two visually identical shapes at different sizes,
    or stored with different integer coordinate ranges, produce the same
    signature.

    Rotations, flips, and slide-space position are handled upstream — the
    caller compares signatures within a fingerprint bucket.
    """
    paths = custom_geometry.get('paths') or []
    if not paths:
        return hashlib.md5(b'empty').hexdigest()[:12]

    def _f(v: str, denom: int) -> str:
        if denom <= 0:
            return '0.0000'
        try:
            return f"{int(v) / denom:.4f}"
        except (TypeError, ValueError):
            return '0.0000'

    parts: List[str] = []
    for path in paths:
        w = path.get('w') or 0
        h = path.get('h') or 0
        parts.append(f"P{path.get('fill', 'norm')}{int(bool(path.get('stroke')))}")
        for cmd in path.get('commands', []):
            ctype = cmd.get('type', '')
            if ctype in ('moveTo', 'lnTo'):
                parts.append(f"{ctype[:1].upper()}{_f(cmd.get('x', '0'), w)},{_f(cmd.get('y', '0'), h)}")
            elif ctype in ('cubicBezTo', 'quadBezTo'):
                tag = 'C' if ctype == 'cubicBezTo' else 'Q'
                coords = ','.join(
                    f"{_f(p.get('x', '0'), w)},{_f(p.get('y', '0'), h)}"
                    for p in cmd.get('points', [])
                )
                parts.append(f"{tag}{coords}")
            elif ctype == 'arcTo':
                parts.append(
                    f"A{_f(cmd.get('wR', '0'), w)},{_f(cmd.get('hR', '0'), h)},"
                    f"{cmd.get('stAng', '0')},{cmd.get('swAng', '0')}"
                )
            elif ctype == 'close':
                parts.append('Z')
            else:
                parts.append(ctype)

    canonical = '|'.join(parts).encode('utf-8')
    return hashlib.md5(canonical).hexdigest()[:12]


# ---------------------------------------------------------------------------
#  Objective 4: Fill Properties
# ---------------------------------------------------------------------------

def _parse_fill_element(
    fill_el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Optional[FillInfo]:
    """Parse a top-level fill element (a:solidFill, a:gradFill, ...).

    Returns None for a:grpFill (caller must resolve via parent).
    """
    ftag = _local_name(fill_el)
    if ftag == 'noFill':
        return FillInfo(fill_type='none', explicit_no_fill=True)
    if ftag == 'solidFill':
        color = find_color_child(fill_el, theme_map, color_map, 'fill')
        return FillInfo(fill_type='solid', color=color)
    if ftag == 'gradFill':
        return _parse_gradient_fill(fill_el, theme_map, color_map)
    if ftag == 'pattFill':
        return _parse_pattern_fill(fill_el, theme_map, color_map)
    if ftag == 'blipFill':
        return _parse_blip_fill(fill_el)
    if ftag == 'grpFill':
        return None  # signal: resolve from parent
    return None


_FILL_TAGS = ('noFill', 'solidFill', 'gradFill', 'pattFill', 'blipFill', 'grpFill')


def _extract_fill(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
    group_chain: Optional[List[etree._Element]] = None,
) -> FillInfo:
    """Extract fill from spPr or grpSpPr.

    If the element declares a:grpFill, walk outward through group_chain
    (innermost → outermost) until a concrete fill is found. This matches
    OOXML semantics — grpFill means "inherit the enclosing group's fill".
    """
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is None:
        sp_pr = _find_by_local(el, 'grpSpPr')
    if sp_pr is None:
        return FillInfo(fill_type='none')

    def _parse(container: etree._Element) -> Optional[FillInfo]:
        for child in container:
            if _local_name(child) in _FILL_TAGS:
                return _parse_fill_element(child, theme_map, color_map)
        return None

    fill = _parse(sp_pr)
    if fill is not None:
        return fill

    # grpFill (or no fill element at all) — walk outward through groups
    if group_chain:
        for grp in reversed(group_chain):
            g_sp_pr = _find_by_local(grp, 'grpSpPr')
            if g_sp_pr is None:
                continue
            resolved = _parse(g_sp_pr)
            if resolved is not None:
                resolved.inherited_from_group = True
                return resolved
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

    return _parse_outline_ln(ln, theme_map, color_map)


def _parse_outline_ln(
    ln: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> OutlineInfo:
    """Parse an a:ln element into an OutlineInfo."""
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
        _populate_effect_lst(info, effect_lst, theme_map, color_map)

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


def _populate_effect_lst(
    info: EffectsInfo,
    effect_lst: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> None:
    """Populate an EffectsInfo from an a:effectLst element."""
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
#  Theme fmtScheme resolution — apply fillRef/lnRef/effectRef from theme
# ---------------------------------------------------------------------------

_NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
_COLOR_TAGS_SET = {
    'srgbClr', 'schemeClr', 'hslClr', 'sysClr', 'prstClr', 'scrgbClr',
}


def _find_raw_color_child(parent: etree._Element) -> Optional[etree._Element]:
    """Return the first color-element child (srgbClr/schemeClr/...) unparsed."""
    for child in parent:
        if _local_name(child) in _COLOR_TAGS_SET:
            return child
    return None


def _deep_copy_el(src: etree._Element) -> etree._Element:
    """Create a detached deep copy of an element preserving namespaces."""
    return etree.fromstring(etree.tostring(src))


def _substitute_phclr(
    template_el: etree._Element,
    ref_color_el: etree._Element,
) -> etree._Element:
    """Deep-copy template_el, replace every schemeClr[val='phClr'] with ref_color_el.

    Modifiers inside the phClr schemeClr are appended to the replacement color
    so theme tint/shade/lumMod are preserved (this is how PowerPoint applies
    theme style references).
    """
    new_root = _deep_copy_el(template_el)
    # iter finds phClr anywhere inside the subtree
    ph_clr_tag = f'{{{_NS_A}}}schemeClr'
    to_replace: List[etree._Element] = []
    for sch in new_root.iter(ph_clr_tag):
        if sch.get('val') == 'phClr':
            to_replace.append(sch)

    for sch in to_replace:
        replacement = _deep_copy_el(ref_color_el)
        # Append any modifier children that were inside the phClr placeholder
        for mod in list(sch):
            replacement.append(_deep_copy_el(mod))
        parent = sch.getparent()
        if parent is None:
            # phClr was the root — return replacement directly
            return replacement
        idx = list(parent).index(sch)
        parent.remove(sch)
        parent.insert(idx, replacement)

    return new_root


def _lookup_style_template(
    idx: Optional[int],
    normal_list: List[etree._Element],
    bg_list: Optional[List[etree._Element]] = None,
) -> Optional[etree._Element]:
    """Look up a style template by 1-based idx.

    idx 1-999 → normal_list[idx-1]
    idx 1000+ → bg_list[idx-1001] (fillRef only; other refs have no bg variant)
    """
    if idx is None or idx < 1:
        return None
    if idx >= 1000:
        if bg_list is None:
            return None
        bg_idx = idx - 1001
        if 0 <= bg_idx < len(bg_list):
            return bg_list[bg_idx]
        return None
    n_idx = idx - 1
    if 0 <= n_idx < len(normal_list):
        return normal_list[n_idx]
    return None


def _resolve_fill_style_ref(
    fill_ref: etree._Element,
    theme_data: Any,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Optional[FillInfo]:
    """Resolve an a:fillRef against theme fmtScheme into a FillInfo."""
    if theme_data is None:
        return None
    idx = _int_attr(fill_ref, 'idx')
    template = _lookup_style_template(
        idx, theme_data.fill_style_lst, theme_data.bg_fill_style_lst)
    if template is None:
        return None
    ref_color = _find_raw_color_child(fill_ref)
    if ref_color is None:
        resolved_el = _deep_copy_el(template)
    else:
        resolved_el = _substitute_phclr(template, ref_color)
    fill = _parse_fill_element(resolved_el, theme_map, color_map)
    if fill is not None:
        fill.inherited_from_style_ref = True
    return fill


def _resolve_line_style_ref(
    ln_ref: etree._Element,
    theme_data: Any,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Optional[OutlineInfo]:
    """Resolve an a:lnRef against theme fmtScheme into an OutlineInfo."""
    if theme_data is None:
        return None
    idx = _int_attr(ln_ref, 'idx')
    template = _lookup_style_template(idx, theme_data.line_style_lst, None)
    if template is None:
        return None
    ref_color = _find_raw_color_child(ln_ref)
    if ref_color is None:
        resolved_el = _deep_copy_el(template)
    else:
        resolved_el = _substitute_phclr(template, ref_color)
    outline = _parse_outline_ln(resolved_el, theme_map, color_map)
    outline.inherited_from_style_ref = True
    return outline


def _resolve_effect_style_ref(
    effect_ref: etree._Element,
    theme_data: Any,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> Optional[EffectsInfo]:
    """Resolve an a:effectRef against theme fmtScheme into an EffectsInfo.

    Each entry in effect_style_lst is an a:effectStyle wrapper containing
    an a:effectLst (and optionally a:scene3d, a:sp3d).
    """
    if theme_data is None:
        return None
    idx = _int_attr(effect_ref, 'idx')
    template = _lookup_style_template(idx, theme_data.effect_style_lst, None)
    if template is None:
        return None
    ref_color = _find_raw_color_child(effect_ref)
    if ref_color is None:
        resolved_el = _deep_copy_el(template)
    else:
        resolved_el = _substitute_phclr(template, ref_color)

    info = EffectsInfo()
    info.inherited_from_style_ref = True

    # Walk the resolved effectStyle wrapper for effectLst / scene3d / sp3d
    for child in resolved_el.iter():
        ctag = _local_name(child)
        if ctag == 'effectLst' and child is not resolved_el:
            _populate_effect_lst(info, child, theme_map, color_map)
        elif ctag == 'scene3d' and child is not resolved_el:
            info.camera = _extract_3d_camera(child)
            info.light_rig = _extract_3d_light(child)
        elif ctag == 'sp3d' and child is not resolved_el:
            info.shape_3d = _parse_shape_3d(child)
    return info


def _pick_master_style(
    theme_data: Any,
    placeholder: Optional[Dict[str, Any]],
) -> Optional[List[Dict[str, Any]]]:
    """Select the appropriate master txStyles levels for an element.

    title placeholders (title, ctrTitle) → master_title_style
    body-like placeholders (body, subTitle)  → master_body_style
    everything else (including non-placeholder shapes) → master_other_style
    """
    if theme_data is None:
        return None
    ph_type: Optional[str] = None
    if placeholder and isinstance(placeholder, dict):
        ph_type = placeholder.get('type')

    if ph_type in ('title', 'ctrTitle'):
        levels = theme_data.master_title_style
    elif ph_type in ('body', 'subTitle'):
        levels = theme_data.master_body_style
    else:
        levels = theme_data.master_other_style
    return levels or None


def _resolve_unset_from_style_refs(
    ge: GenomeElement,
    el: etree._Element,
    theme_data: Any,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]],
) -> None:
    """Post-pass: if fill/outline/effects were unset on the shape,
    resolve them from theme fmtScheme via the shape's p:style refs.

    Explicit `a:noFill` beats fillRef. Explicit spPr/ln beats lnRef.
    Existing effectLst/effectDag beats effectRef.
    """
    if theme_data is None:
        return
    style = _find_by_local(el, 'style')
    if style is None:
        return

    # Fill
    needs_fill = (
        ge.fill is not None
        and ge.fill.fill_type == 'none'
        and not ge.fill.explicit_no_fill
        and not ge.fill.inherited_from_group
    )
    if needs_fill:
        fill_ref = _find_by_local(style, 'fillRef')
        if fill_ref is not None:
            resolved = _resolve_fill_style_ref(
                fill_ref, theme_data, theme_map, color_map)
            if resolved is not None:
                ge.fill = resolved

    # Outline
    if ge.outline is None or not ge.outline.has_outline:
        ln_ref = _find_by_local(style, 'lnRef')
        if ln_ref is not None:
            resolved_ol = _resolve_line_style_ref(
                ln_ref, theme_data, theme_map, color_map)
            if resolved_ol is not None:
                ge.outline = resolved_ol

    # Effects — only fill from style ref if nothing was set
    eff = ge.effects
    needs_effects = eff is None or (
        eff.outer_shadow is None and eff.inner_shadow is None
        and eff.glow is None and eff.soft_edge is None
        and eff.reflection is None and eff.effect_dag is None
        and eff.camera is None and eff.light_rig is None
        and eff.shape_3d is None
    )
    if needs_effects:
        eff_ref = _find_by_local(style, 'effectRef')
        if eff_ref is not None:
            resolved_ef = _resolve_effect_style_ref(
                eff_ref, theme_data, theme_map, color_map)
            if resolved_ef is not None:
                ge.effects = resolved_ef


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


def _resolve_connector_endpoints(elements: List[GenomeElement]) -> None:
    """Map each connector's stCxn/endCxn references to slide-space points.

    Populates connector['start_pt'], ['end_pt'], ['start_target_index'],
    ['end_target_index']. When stCxn/endCxn are absent, falls back to the
    connector shape's own bbox endpoints (first/last visual_path point).
    """
    from .preset_cxn import resolve_preset_cxn_site, resolve_custom_cxn_site

    # Build shape_id -> GenomeElement index lookup
    by_shape_id: Dict[str, int] = {}
    for i, ge in enumerate(elements):
        if ge.shape_id:
            by_shape_id[ge.shape_id] = i

    def _endpoint_for(target_idx: int, site_idx: Optional[int]) -> Optional[Tuple[float, float]]:
        tgt = elements[target_idx]
        # Prefer custom cxn sites when available
        if tgt.custom_geometry:
            sites = tgt.custom_geometry.get('cxn_sites')
            if sites:
                paths = tgt.custom_geometry.get('paths') or []
                if paths:
                    pw = paths[0].get('w') or 0
                    ph = paths[0].get('h') or 0
                    pt = resolve_custom_cxn_site(
                        sites, site_idx, pw, ph,
                        tgt.bbox, tgt.rotation, tgt.flip_h, tgt.flip_v,
                    )
                    if pt is not None:
                        return pt
        # Fall back to preset sites
        return resolve_preset_cxn_site(
            tgt.preset, site_idx,
            tgt.bbox, tgt.rotation, tgt.flip_h, tgt.flip_v,
        )

    def _bbox_endpoint(ge: GenomeElement, which: str) -> Tuple[float, float]:
        """Fallback when no cxn reference exists: use the connector shape's
        own bbox corner based on its flip state. 'start' = top-left,
        'end' = bottom-right by convention unless flipped.
        """
        b = ge.bbox
        if which == 'start':
            x = b.x + (b.cx if ge.flip_h else 0)
            y = b.y + (b.cy if ge.flip_v else 0)
        else:
            x = b.x + (0 if ge.flip_h else b.cx)
            y = b.y + (0 if ge.flip_v else b.cy)
        return float(x), float(y)

    for ge in elements:
        if ge.tag != 'cxnSp' or not ge.connector:
            continue
        conn = ge.connector

        start_id = conn.get('start_id')
        start_idx = conn.get('start_idx')
        if start_id and start_id in by_shape_id:
            ti = by_shape_id[start_id]
            conn['start_target_index'] = ti
            pt = _endpoint_for(ti, start_idx)
            conn['start_pt'] = pt if pt is not None else _bbox_endpoint(ge, 'start')
        else:
            conn['start_pt'] = _bbox_endpoint(ge, 'start')

        end_id = conn.get('end_id')
        end_idx = conn.get('end_idx')
        if end_id and end_id in by_shape_id:
            ti = by_shape_id[end_id]
            conn['end_target_index'] = ti
            pt = _endpoint_for(ti, end_idx)
            conn['end_pt'] = pt if pt is not None else _bbox_endpoint(ge, 'end')
        else:
            conn['end_pt'] = _bbox_endpoint(ge, 'end')


# ---------------------------------------------------------------------------
#  B-5: graphicFrame content extraction (chart, table, OLE, diagram)
# ---------------------------------------------------------------------------

_GFRAME_URI_CHART = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
_GFRAME_URI_TABLE = 'http://schemas.openxmlformats.org/drawingml/2006/table'
_GFRAME_URI_DIAGRAM = 'http://schemas.openxmlformats.org/drawingml/2006/diagram'
_GFRAME_URI_OLE = 'http://schemas.openxmlformats.org/presentationml/2006/ole'


def _extract_graphic_frame(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Extract content from a p:graphicFrame.

    Classifies the frame by its a:graphicData/@uri and extracts kind-specific
    information (table rows/cells, chart rId, diagram rId, OLE prog_id).
    """
    graphic = _find_by_local(el, 'graphic')
    if graphic is None:
        return None
    graphic_data = _find_by_local(graphic, 'graphicData')
    if graphic_data is None:
        return None

    uri = graphic_data.get('uri', '')
    result: Dict[str, Any] = {
        'uri': uri,
        'kind': 'other',
        'rId': None,
        'table': None,
        'chart_type': None,
        'ole_prog_id': None,
    }

    if uri == _GFRAME_URI_CHART:
        result['kind'] = 'chart'
        # Chart is referenced via <c:chart r:id="rIdX"/>
        for desc in graphic_data.iter():
            lname = _local_name(desc)
            if lname == 'chart':
                for attr in desc.attrib:
                    if attr.endswith('}id') or attr == 'id':
                        result['rId'] = desc.attrib[attr]
                        break
                break
    elif uri == _GFRAME_URI_TABLE:
        result['kind'] = 'table'
        tbl = _find_by_local(graphic_data, 'tbl')
        if tbl is not None:
            result['table'] = _parse_table(tbl)
    elif uri == _GFRAME_URI_DIAGRAM:
        result['kind'] = 'diagram'
        # Diagram has multiple rIds (data, layout, style, colors)
        rids: Dict[str, str] = {}
        for desc in graphic_data.iter():
            lname = _local_name(desc)
            if lname in ('relIds',):
                for attr, val in desc.attrib.items():
                    name = attr.split('}')[-1]
                    rids[name] = val
        result['diagram_rIds'] = rids if rids else None
    elif 'ole' in uri.lower() or 'oleObject' in uri:
        result['kind'] = 'ole'
        for desc in graphic_data.iter():
            lname = _local_name(desc)
            if lname in ('oleObj', 'OLEObject'):
                result['ole_prog_id'] = desc.get('progId')
                for attr in desc.attrib:
                    if attr.endswith('}id'):
                        result['rId'] = desc.attrib[attr]
                        break
                break

    return result


def _parse_table(tbl: etree._Element) -> Dict[str, Any]:
    """Parse an a:tbl element into a structured representation.

    Captures grid column widths, row heights, and per-cell text content plus
    merge/span information so learn/generate can reconstruct the table.
    """
    result: Dict[str, Any] = {
        'grid_cols': [],
        'rows': [],
        'table_props': {},
    }

    tbl_grid = _find_by_local(tbl, 'tblGrid')
    if tbl_grid is not None:
        for gc in tbl_grid:
            if _local_name(gc) == 'gridCol':
                try:
                    result['grid_cols'].append(int(gc.get('w', '0')))
                except (TypeError, ValueError):
                    result['grid_cols'].append(0)

    tbl_pr = _find_by_local(tbl, 'tblPr')
    if tbl_pr is not None:
        result['table_props'] = dict(tbl_pr.attrib)

    for tr in tbl:
        if _local_name(tr) != 'tr':
            continue
        row: Dict[str, Any] = {
            'height': 0,
            'cells': [],
        }
        try:
            row['height'] = int(tr.get('h', '0'))
        except (TypeError, ValueError):
            pass
        for tc in tr:
            if _local_name(tc) != 'tc':
                continue
            cell: Dict[str, Any] = {
                'row_span': int(tc.get('rowSpan', '1') or '1'),
                'grid_span': int(tc.get('gridSpan', '1') or '1'),
                'h_merge': tc.get('hMerge') == '1',
                'v_merge': tc.get('vMerge') == '1',
                'text': '',
            }
            # Extract cell text
            tx_body = _find_by_local(tc, 'txBody')
            if tx_body is not None:
                parts: List[str] = []
                for p in tx_body:
                    if _local_name(p) != 'p':
                        continue
                    para_text: List[str] = []
                    for run in p:
                        if _local_name(run) == 'r':
                            t = _find_by_local(run, 't')
                            if t is not None and t.text:
                                para_text.append(t.text)
                    parts.append(''.join(para_text))
                cell['text'] = '\n'.join(parts)
            row['cells'].append(cell)
        result['rows'].append(row)

    return result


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
                    # Find target shape ID (+ target type metadata)
                    tgt_info = _find_anim_target_info(child)
                    if tgt_info and tgt_info.get('shape_id'):
                        effect.target_type = tgt_info.get('target_type')
                        effect.target_paragraph_indices = tgt_info.get('paragraphs')
                        effect.target_bg = tgt_info.get('bg', False)
                        effect.target_oleChartEl_type = tgt_info.get('oleChartEl_type')
                        result.setdefault(tgt_info['shape_id'], []).append(effect)
                        seq_idx[0] += 1

            elif tag == 'cTn':
                # Common time node — stCondLst holds the trigger for its
                # direct children. nodeType attribute also disambiguates
                # withEffect / afterEffect / mainSeq, etc. A cond with
                # evt=onClick forces onClick, delay=0 means withPrev,
                # anything else is afterPrev. nodeType takes precedence
                # over heuristic delay interpretation when present.
                new_trigger = trigger
                node_type = child.get('nodeType')
                if node_type == 'clickEffect':
                    new_trigger = 'onClick'
                elif node_type in ('withEffect',):
                    new_trigger = 'withPrev'
                elif node_type in ('afterEffect',):
                    new_trigger = 'afterPrev'
                else:
                    st_cond = _find_by_local(child, 'stCondLst')
                    if st_cond is not None:
                        for cond in st_cond:
                            if _local_name(cond) != 'cond':
                                continue
                            evt = cond.get('evt')
                            delay = cond.get('delay')
                            if evt == 'onClick':
                                new_trigger = 'onClick'
                                break
                            # Only a bare cond with no evt and delay=0
                            # means withPrev. Any cond with a non-zero
                            # delay or no delay attribute implies
                            # afterPrev semantics.
                            if delay == '0':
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
    """Find the target shape ID from an animation element (legacy)."""
    info = _find_anim_target_info(el)
    return info['shape_id'] if info else None


def _find_anim_target_info(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Resolve an animation target to its shape_id plus target-type metadata.

    OOXML animation targets can be:
      - spTgt            → whole shape
      - spTgt/txEl       → specific paragraphs in the shape's text body
      - spTgt/subSp      → a subshape in a grouped shape (spid)
      - spTgt/oleChartEl → a data point in an embedded chart
      - spTgt/graphicEl  → a graphic element (SmartArt node, etc.)
      - spTgt/bg         → the shape's background
      - inkTgt           → ink trace target

    The shape_id is always the p:spTgt/@spid. Additional data is stored so
    downstream learn/generate can target the correct subelement.
    """
    for desc in el.iter():
        if _local_name(desc) != 'spTgt':
            continue
        info: Dict[str, Any] = {
            'shape_id': desc.get('spid'),
            'target_type': 'sp',
        }
        # Inspect children for specialized target descriptors.
        for child in desc:
            ctag = _local_name(child)
            if ctag == 'txEl':
                info['target_type'] = 'txEl'
                # pRg gives paragraph range: st..end (inclusive)
                p_rg = _find_by_local(child, 'pRg')
                if p_rg is not None:
                    try:
                        st = int(p_rg.get('st', '0'))
                        en = int(p_rg.get('end', str(st)))
                        info['paragraphs'] = list(range(st, en + 1))
                    except (TypeError, ValueError):
                        pass
                # charRg (character range) also possible — preserve as-is
                c_rg = _find_by_local(child, 'charRg')
                if c_rg is not None:
                    info['char_range'] = {
                        'st': c_rg.get('st'), 'end': c_rg.get('end'),
                    }
            elif ctag == 'subSp':
                info['target_type'] = 'subSp'
                info['shape_id'] = child.get('spid') or info['shape_id']
            elif ctag == 'oleChartEl':
                info['target_type'] = 'oleChartEl'
                info['oleChartEl_type'] = child.get('type')
                info['oleChartEl_lvl'] = child.get('lvl')
            elif ctag == 'graphicEl':
                info['target_type'] = 'graphicEl'
            elif ctag == 'bg':
                info['bg'] = True
        return info
    return None


# ---------------------------------------------------------------------------
#  Objective 12: Size Classification
# ---------------------------------------------------------------------------

def _classify_sizes(elements: List[GenomeElement]):
    """Classify element sizes using natural breaks in the slide's distribution.

    Rule 13: no hardcoded thresholds. The boundaries between size classes
    come from the slide's own log-area distribution — we find the largest
    gaps between consecutive elements and use those as the class breaks.

    Produces up to four classes (tiny/small/medium/large). Slides with fewer
    than four distinct sizes collapse into correspondingly fewer classes.
    """
    if not elements:
        return

    # Zero-area (degenerate, connectors collapsed to a point, empty groups
    # whose children resolved to empty bboxes, etc.) get an explicit 'zero'
    # class and are excluded from the distribution-based classification.
    for idx, e in enumerate(elements):
        if e.bbox.area <= 0:
            e.size_class = 'zero'

    areas = [(i, e.bbox.area) for i, e in enumerate(elements) if e.bbox.area > 0]
    if not areas:
        return

    # Sort by area and assign ranks
    areas.sort(key=lambda x: x[1])
    total = len(areas)
    for rank, (idx, _) in enumerate(areas):
        elements[idx].area_rank = rank + 1

    # Trivial cases: fewer than 4 elements → assign classes by relative rank
    class_names = ['tiny', 'small', 'medium', 'large']
    if total == 1:
        elements[areas[0][0]].size_class = 'medium'
        return
    if total <= 4:
        for rank, (idx, _) in enumerate(areas):
            elements[idx].size_class = class_names[
                min(rank * len(class_names) // total, len(class_names) - 1)
            ]
        return

    # Natural-breaks classification on log(area):
    # 1. Compute consecutive log-area gaps
    # 2. Take the three largest gaps as class boundaries
    # 3. Each element is classified by which side of the boundaries it falls on
    log_areas = [math.log(a) for _, a in areas]
    gaps = [
        (i, log_areas[i + 1] - log_areas[i])
        for i in range(len(log_areas) - 1)
    ]
    # Sort gaps descending; take up to 3 as break points
    gaps.sort(key=lambda g: g[1], reverse=True)
    break_ranks = sorted(g[0] + 1 for g in gaps[:3])  # rank-space boundaries

    def _class_for_rank(r: int) -> str:
        cls = 0
        for b in break_ranks:
            if r >= b:
                cls += 1
        return class_names[min(cls, len(class_names) - 1)]

    for rank, (idx, _) in enumerate(areas):
        elements[idx].size_class = _class_for_rank(rank)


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
