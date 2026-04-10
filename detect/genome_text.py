"""Genome Objective 8: Text body extraction.

Extracts complete text body properties at three levels:
  - Body level (bodyPr)
  - Paragraph level (pPr, bullet specs)
  - Run level (rPr, every font/color/effect property)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import (
    BulletInfo, ColorRef, TextInfo, TextParagraph, TextRun,
)
from .genome_color import find_color_child, parse_color_element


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


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def extract_text_info(
    el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
    master_style_levels: Optional[List[Dict[str, Any]]] = None,
) -> TextInfo:
    """Extract complete text body from an element's txBody.

    Returns TextInfo with all body/paragraph/run properties populated.
    If no txBody is found, returns an empty TextInfo.

    Args:
        master_style_levels: Per-level defaults from master txStyles matching
            this element's placeholder type (title/body/other). Used to fill
            in run effective_size when the run has no explicit sz and no
            shape-level lstStyle override.
    """
    tx_body = _find_by_local(el, 'txBody')
    if tx_body is None:
        return TextInfo()

    info = TextInfo()

    # Body-level properties
    body_pr = _find_by_local(tx_body, 'bodyPr')
    if body_pr is not None:
        _extract_body_pr(body_pr, info)

    # Gap 23: lstStyle — default text properties per indent level
    lst_style = _find_by_local(tx_body, 'lstStyle')
    if lst_style is not None:
        info.list_style = _extract_list_style(lst_style, theme_map, color_map)

    # Paragraphs
    for child in tx_body:
        if _local_name(child) == 'p':
            para = _extract_paragraph(child, theme_map, color_map)
            info.paragraphs.append(para)

    # Apply normAutofit fontScale to effective run sizes, with inheritance
    # fallback for runs that have no explicit sz attribute.
    # fontScale is in 1000ths of a percent (per OOXML spec); 100000 = 100%.
    scale = None
    if info.autofit == 'normAutofit':
        fs = info.autofit_font_scale
        if fs is not None and fs > 0 and fs != 100000:
            scale = fs / 100000.0

    # Build a per-level size lookup from the shape's own lstStyle (if present).
    shape_lst_size: Dict[int, int] = {}
    if info.list_style:
        for entry in info.list_style:
            level_tag = entry.get('level_tag', '')
            def_rpr = entry.get('defRPr') or {}
            sz = def_rpr.get('sz') if isinstance(def_rpr, dict) else None
            if not sz:
                continue
            try:
                sz_int = int(sz)
            except (TypeError, ValueError):
                continue
            if level_tag == 'defPPr':
                shape_lst_size[-1] = sz_int  # sentinel: applies to all
            elif level_tag.startswith('lvl') and level_tag.endswith('pPr'):
                try:
                    lvl_n = int(level_tag[3:-3]) - 1
                    shape_lst_size[lvl_n] = sz_int
                except ValueError:
                    pass

    def _inherited_size(level: int) -> Optional[int]:
        # 1. Shape lstStyle for this level
        if level in shape_lst_size:
            return shape_lst_size[level]
        if -1 in shape_lst_size:
            return shape_lst_size[-1]
        # 2. Master style for the placeholder type at this level
        if master_style_levels and 0 <= level < len(master_style_levels):
            entry = master_style_levels[level]
            if isinstance(entry, dict):
                v = entry.get('size')
                if isinstance(v, int):
                    return v
        return None

    for para in info.paragraphs:
        level = para.level or 0
        for run in para.runs:
            base = run.size if run.size is not None else _inherited_size(level)
            if base is None:
                continue
            if scale is None:
                run.effective_size = base
            else:
                run.effective_size = int(round(base * scale))

    return info


# ---------------------------------------------------------------------------
#  Body-level extraction (a:bodyPr)
# ---------------------------------------------------------------------------

def _extract_body_pr(body_pr: etree._Element, info: TextInfo):
    """Extract all attributes from a:bodyPr."""
    info.anchor = body_pr.get('anchor')
    info.anchor_ctr = _bool_attr(body_pr, 'anchorCtr')
    info.vertical = body_pr.get('vert')
    info.wrap = body_pr.get('wrap')

    # Insets
    l_ins = _int_attr(body_pr, 'lIns')
    t_ins = _int_attr(body_pr, 'tIns')
    r_ins = _int_attr(body_pr, 'rIns')
    b_ins = _int_attr(body_pr, 'bIns')
    if any(v is not None for v in (l_ins, t_ins, r_ins, b_ins)):
        info.insets = (
            l_ins if l_ins is not None else 91440,  # OOXML default ~0.1"
            t_ins if t_ins is not None else 45720,
            r_ins if r_ins is not None else 91440,
            b_ins if b_ins is not None else 45720,
        )

    info.num_col = _int_attr(body_pr, 'numCol')
    info.spc_col = _int_attr(body_pr, 'spcCol')
    info.rot = body_pr.get('rot')
    if info.rot is not None:
        try:
            info.rot = int(info.rot) / 60000.0
        except ValueError:
            info.rot = None
    info.spc_first_last_para = _bool_attr(body_pr, 'spcFirstLastPara')
    info.vert_overflow = body_pr.get('vertOverflow')
    info.horz_overflow = body_pr.get('horzOverflow')
    info.upright = _bool_attr(body_pr, 'upright')
    info.compat_ln_spc = _bool_attr(body_pr, 'compatLnSpc')
    info.force_aa = _bool_attr(body_pr, 'forceAA')
    info.from_word_art = _bool_attr(body_pr, 'fromWordArt')

    # Autofit
    for child in body_pr:
        tag = _local_name(child)
        if tag == 'spAutoFit':
            info.autofit = 'spAutoFit'
        elif tag == 'noAutofit':
            info.autofit = 'noAutofit'
        elif tag == 'normAutofit':
            info.autofit = 'normAutofit'
            info.autofit_font_scale = _int_attr(child, 'fontScale')
            info.autofit_ln_spc_reduction = _int_attr(child, 'lnSpcReduction')
        elif tag == 'prstTxWarp':
            info.preset_warp = child.get('prst')
            av_lst = _find_by_local(child, 'avLst')
            if av_lst is not None:
                info.warp_adj_values = []
                for gd in av_lst:
                    if _local_name(gd) == 'gd':
                        info.warp_adj_values.append({
                            'name': gd.get('name', ''),
                            'fmla': gd.get('fmla', ''),
                        })
        elif tag == 'scene3d':
            info.scene_3d = _element_to_dict(child)
        elif tag == 'flatTx':
            info.flat_tx = dict(child.attrib)


# ---------------------------------------------------------------------------
#  Paragraph extraction
# ---------------------------------------------------------------------------

def _extract_paragraph(
    p_el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> TextParagraph:
    """Extract a single paragraph with all pPr and run data."""
    para = TextParagraph()

    # Paragraph properties
    pPr = _find_by_local(p_el, 'pPr')
    if pPr is not None:
        _extract_paragraph_props(pPr, para, theme_map, color_map)

    # Runs
    for child in p_el:
        tag = _local_name(child)
        if tag == 'r':
            run = _extract_run(child, theme_map, color_map)
            para.runs.append(run)
        elif tag == 'fld':
            run = _extract_field(child, theme_map, color_map)
            para.runs.append(run)
        elif tag == 'br':
            para.runs.append(TextRun(text='\n'))

    return para


def _extract_paragraph_props(
    pPr: etree._Element,
    para: TextParagraph,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
):
    """Extract all pPr attributes and children."""
    para.alignment = pPr.get('algn')
    para.level = _int_attr(pPr, 'lvl')
    para.indent = _int_attr(pPr, 'indent')
    para.margin_left = _int_attr(pPr, 'marL')
    para.margin_right = _int_attr(pPr, 'marR')

    for child in pPr:
        tag = _local_name(child)

        if tag == 'lnSpc':
            para.line_spacing = _extract_spacing(child)
        elif tag == 'spcBef':
            para.space_before = _extract_spacing(child)
        elif tag == 'spcAft':
            para.space_after = _extract_spacing(child)
        elif tag == 'tabLst':
            para.tabs = []
            for tab in child:
                if _local_name(tab) == 'tab':
                    para.tabs.append({
                        'pos': _int_attr(tab, 'pos'),
                        'algn': tab.get('algn'),
                    })
        elif tag == 'defRPr':
            para.default_run_props = _rpr_to_dict(child, theme_map, color_map)
        elif tag == 'endParaRPr':
            para.end_para_run_props = _rpr_to_dict(child, theme_map, color_map)

        # Bullet specs
        elif tag == 'buNone':
            para.bullet = BulletInfo(bullet_type='none')
        elif tag == 'buChar':
            para.bullet = BulletInfo(
                bullet_type='char', char=child.get('char'))
        elif tag == 'buAutoNum':
            para.bullet = BulletInfo(
                bullet_type='autoNum',
                auto_num_type=child.get('type'),
                start_at=_int_attr(child, 'startAt'),
            )
        elif tag == 'buBlip':
            blip = _find_by_local(child, 'blip')
            rId = None
            if blip is not None:
                # Get rId from any namespace
                for attr_name, attr_val in blip.attrib.items():
                    if attr_name.endswith('}embed') or attr_name == 'embed':
                        rId = attr_val
                        break
            para.bullet = BulletInfo(bullet_type='blip', blip_rId=rId)
        elif tag == 'buFont':
            if para.bullet is None:
                para.bullet = BulletInfo(bullet_type='char')
            para.bullet.font = child.get('typeface')
        elif tag == 'buSzPct':
            if para.bullet is None:
                para.bullet = BulletInfo(bullet_type='char')
            para.bullet.size_pct = _int_attr(child, 'val')
        elif tag == 'buSzPts':
            if para.bullet is None:
                para.bullet = BulletInfo(bullet_type='char')
            para.bullet.size_pts = _int_attr(child, 'val')
        elif tag == 'buClr':
            if para.bullet is None:
                para.bullet = BulletInfo(bullet_type='char')
            para.bullet.color = find_color_child(
                child, theme_map, color_map, context="bullet")


def _extract_spacing(el: etree._Element) -> Optional[Dict[str, Any]]:
    """Extract spacing value from lnSpc/spcBef/spcAft container."""
    for child in el:
        tag = _local_name(child)
        if tag == 'spcPct':
            return {'type': 'pct', 'val': _int_attr(child, 'val')}
        elif tag == 'spcPts':
            return {'type': 'pts', 'val': _int_attr(child, 'val')}
    return None


# ---------------------------------------------------------------------------
#  Run extraction
# ---------------------------------------------------------------------------

def _extract_run(
    r_el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> TextRun:
    """Extract a single text run with all rPr properties."""
    run = TextRun(text='')

    for child in r_el:
        tag = _local_name(child)
        if tag == 't':
            run.text = child.text or ''
        elif tag == 'rPr':
            _apply_rpr(child, run, theme_map, color_map)

    return run


def _extract_field(
    fld_el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> TextRun:
    """Extract a field code (a:fld) as a text run."""
    run = TextRun(text='', is_field=True)
    run.field_type = fld_el.get('type')

    for child in fld_el:
        tag = _local_name(child)
        if tag == 't':
            run.text = child.text or ''
        elif tag == 'rPr':
            _apply_rpr(child, run, theme_map, color_map)

    return run


def _apply_rpr(
    rPr: etree._Element,
    run: TextRun,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
):
    """Apply all rPr attributes and children to a TextRun."""
    run.lang = rPr.get('lang')
    run.alt_lang = rPr.get('altLang')
    run.size = _int_attr(rPr, 'sz')
    run.bold = _bool_attr(rPr, 'b')
    run.italic = _bool_attr(rPr, 'i')
    run.underline = rPr.get('u')
    run.strike = rPr.get('strike')
    run.cap = rPr.get('cap')
    run.baseline = _int_attr(rPr, 'baseline')
    run.spacing = _int_attr(rPr, 'spc')
    run.kern = _int_attr(rPr, 'kern')
    run.normalize_h = _bool_attr(rPr, 'normalizeH')
    run.no_proof = _bool_attr(rPr, 'noProof')

    for child in rPr:
        tag = _local_name(child)
        if tag == 'solidFill':
            run.color = find_color_child(
                child, theme_map, color_map, context="text")
        elif tag == 'gradFill':
            run.gradient_fill = _element_to_dict(child)
        elif tag == 'ln':
            run.text_outline = _element_to_dict(child)
        elif tag in ('effectLst', 'effectDag'):
            run.text_effect_list = _element_to_dict(child)
        elif tag == 'latin':
            run.latin_font = child.get('typeface')
        elif tag == 'ea':
            run.ea_font = child.get('typeface')
        elif tag == 'cs':
            run.cs_font = child.get('typeface')
        elif tag == 'sym':
            run.sym_font = child.get('typeface')
        elif tag == 'hlinkClick':
            run.hyperlink = _extract_link(child)
        elif tag == 'hlinkMouseOver':
            run.hover_link = _extract_link(child)


def _extract_link(link_el: etree._Element) -> Dict[str, str]:
    """Extract hyperlink target and action."""
    result = {}
    # r:id attribute (any namespace)
    for attr_name, attr_val in link_el.attrib.items():
        if attr_name.endswith('}id') or attr_name == 'id':
            result['target'] = attr_val
    result['action'] = link_el.get('action', '')
    result['tooltip'] = link_el.get('tooltip', '')
    return result


def _rpr_to_dict(
    rPr: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Convert rPr to a dict for defRPr/endParaRPr storage."""
    d: Dict[str, Any] = dict(rPr.attrib)
    for child in rPr:
        tag = _local_name(child)
        if tag == 'solidFill':
            d['solidFill'] = _element_to_dict(child)
        elif tag == 'latin':
            d['latin'] = child.get('typeface')
        elif tag == 'ea':
            d['ea'] = child.get('typeface')
        elif tag == 'cs':
            d['cs'] = child.get('typeface')
    return d


# ---------------------------------------------------------------------------
#  Generic XML -> dict helper
# ---------------------------------------------------------------------------

def _element_to_dict(el: etree._Element) -> Dict[str, Any]:
    """Recursively convert an XML element to a dict."""
    d: Dict[str, Any] = dict(el.attrib)
    for child in el:
        tag = _local_name(child)
        if len(child) == 0 and not child.attrib:
            d[tag] = child.text or ''
        else:
            d[tag] = _element_to_dict(child)
    return d


# ---------------------------------------------------------------------------
#  Gap 23: lstStyle extraction
# ---------------------------------------------------------------------------

def _extract_list_style(
    lst_style: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Extract per-level default text properties from a:lstStyle.

    lstStyle contains lvl1pPr through lvl9pPr, each defining default
    paragraph and run properties for that indentation level.
    """
    levels: List[Dict[str, Any]] = []

    level_tags = [f'lvl{i}pPr' for i in range(1, 10)]
    # Also check defPPr (default for all levels)
    level_tags.insert(0, 'defPPr')

    for level_tag in level_tags:
        pPr = _find_by_local(lst_style, level_tag)
        if pPr is None:
            continue
        level_data: Dict[str, Any] = {
            'level_tag': level_tag,
            'attrs': dict(pPr.attrib),
        }
        # Extract defRPr within this level
        def_rpr = _find_by_local(pPr, 'defRPr')
        if def_rpr is not None:
            level_data['defRPr'] = _rpr_to_dict(def_rpr, theme_map, color_map)

        # Extract bullet specs at this level
        for child in pPr:
            ctag = _local_name(child)
            if ctag.startswith('bu'):
                level_data.setdefault('bullets', {})[ctag] = _element_to_dict(child) if len(child) > 0 or child.attrib else child.text or ''
            elif ctag in ('lnSpc', 'spcBef', 'spcAft'):
                level_data[ctag] = _element_to_dict(child)

        levels.append(level_data)

    return levels
