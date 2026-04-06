"""Rule 1: Unified Element Space — flatten all elements to slide-space.

Walks the full XML tree recursively, composing group transforms through
the nesting chain. Every sp, cxnSp, pic, and graphicFrame gets an
ElementRecord with its true slide-space bounding box.

Groups themselves are NOT included as elements (their children are).
The group_chain on each element preserves the nesting path for later
reconstruction.
"""

from __future__ import annotations

import hashlib
import io
import math
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import BBox, ElementRecord

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}

# Tags that are leaf elements (not containers)
_LEAF_TAGS = {'sp', 'cxnSp', 'pic', 'graphicFrame'}

# Tags that are group containers
_GROUP_TAGS = {'grpSp'}


# ---------------------------------------------------------------------------
#  Theme color extraction (Rule 12: decisions from the slide's own data)
# ---------------------------------------------------------------------------

def extract_theme_color_map(pptx_path: str) -> Dict[str, str]:
    """Extract scheme color name -> hex color mapping from the PPTX theme.

    Reads the slide's own theme data (Rule 12 compliant).
    Returns e.g. {'accent1': '00CCF2', 'accent2': '3D95F5', ...}
    """
    color_map: Dict[str, str] = {}
    try:
        with open(pptx_path, 'rb') as f:
            pptx_bytes = f.read()
        with zipfile.ZipFile(io.BytesIO(pptx_bytes), 'r') as zf:
            theme_paths = [
                n for n in zf.namelist()
                if n.startswith('ppt/theme/') and n.endswith('.xml')
            ]
            if not theme_paths:
                return color_map

            A = NS['a']
            theme_xml = zf.read(theme_paths[0])
            root = etree.fromstring(theme_xml)

            clr_scheme = root.find(f'.//{{{A}}}clrScheme')
            if clr_scheme is None:
                return color_map

            for slot in clr_scheme:
                slot_name = etree.QName(slot).localname
                srgb = slot.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    val = srgb.get('val', '')
                    if val:
                        color_map[slot_name] = val.upper()
                    continue
                sys_clr = slot.find(f'{{{A}}}sysClr')
                if sys_clr is not None:
                    val = sys_clr.get('lastClr', '') or sys_clr.get('val', '')
                    if val:
                        color_map[slot_name] = val.upper()
    except Exception:
        pass
    return color_map


# ---------------------------------------------------------------------------
#  Transform composition
# ---------------------------------------------------------------------------

@dataclass
class _Transform:
    """Affine transform for a group or shape.

    For groups: maps child-space to parent-space.
    For shapes: just position/size in parent-space.
    """
    off_x: int = 0
    off_y: int = 0
    ext_cx: int = 0
    ext_cy: int = 0
    ch_off_x: int = 0
    ch_off_y: int = 0
    ch_ext_cx: int = 0
    ch_ext_cy: int = 0
    rotation: float = 0.0      # degrees
    flip_h: bool = False
    flip_v: bool = False

    @property
    def scale_x(self) -> float:
        return self.ext_cx / self.ch_ext_cx if self.ch_ext_cx else 1.0

    @property
    def scale_y(self) -> float:
        return self.ext_cy / self.ch_ext_cy if self.ch_ext_cy else 1.0

    @property
    def is_identity(self) -> bool:
        return (self.off_x == self.ch_off_x
                and self.off_y == self.ch_off_y
                and self.ext_cx == self.ch_ext_cx
                and self.ext_cy == self.ch_ext_cy
                and abs(self.rotation) < 0.001
                and not self.flip_h
                and not self.flip_v)


def _read_transform(el: Any, tag: str) -> Optional[_Transform]:
    """Read xfrm from an element.

    Handles the different xfrm locations:
    - grpSp: grpSpPr/a:xfrm (has chOff/chExt)
    - sp/cxnSp/pic: spPr/a:xfrm or p:spPr/a:xfrm
    - graphicFrame: p:xfrm (direct child)
    """
    A, P = NS['a'], NS['p']
    xfrm = None

    if tag == 'grpSp':
        xfrm = el.find(f'{{{P}}}grpSpPr/{{{A}}}xfrm')
    elif tag == 'graphicFrame':
        xfrm = el.find(f'{{{P}}}xfrm')
    else:
        # Try p:spPr first (presentation namespace), then a:spPr
        xfrm = el.find(f'{{{P}}}spPr/{{{A}}}xfrm')
        if xfrm is None:
            xfrm = el.find(f'{{{A}}}spPr/{{{A}}}xfrm')

    if xfrm is None:
        return None

    A = NS['a']
    off = xfrm.find(f'{{{A}}}off')
    ext = xfrm.find(f'{{{A}}}ext')
    if off is None or ext is None:
        return None

    t = _Transform(
        off_x=int(off.get('x', 0)),
        off_y=int(off.get('y', 0)),
        ext_cx=int(ext.get('cx', 0)),
        ext_cy=int(ext.get('cy', 0)),
        rotation=int(xfrm.get('rot', 0)) / 60000.0,
        flip_h=xfrm.get('flipH', '0') in ('1', 'true'),
        flip_v=xfrm.get('flipV', '0') in ('1', 'true'),
    )

    # Child offset/extent (groups only)
    ch_off = xfrm.find(f'{{{A}}}chOff')
    ch_ext = xfrm.find(f'{{{A}}}chExt')
    if ch_off is not None and ch_ext is not None:
        t.ch_off_x = int(ch_off.get('x', 0))
        t.ch_off_y = int(ch_off.get('y', 0))
        t.ch_ext_cx = int(ch_ext.get('cx', 0))
        t.ch_ext_cy = int(ch_ext.get('cy', 0))
    else:
        # Leaf elements: child space = parent space
        t.ch_off_x = t.off_x
        t.ch_off_y = t.off_y
        t.ch_ext_cx = t.ext_cx
        t.ch_ext_cy = t.ext_cy

    return t


def _compose_transform(parent: _Transform, child_bbox: BBox,
                        child_rot: float, child_flip_h: bool,
                        child_flip_v: bool) -> Tuple[BBox, float, bool, bool]:
    """Transform a child bounding box from child-space to parent-space.

    Applies the parent group's coordinate mapping:
        parent_x = parent.off_x + (child_x - parent.ch_off_x) * scale_x
        parent_y = parent.off_y + (child_y - parent.ch_off_y) * scale_y
        parent_w = child_w * scale_x
        parent_h = child_h * scale_y

    Rotation and flips compose additively/xor.
    """
    sx = parent.scale_x
    sy = parent.scale_y

    new_x = int(parent.off_x + (child_bbox.x - parent.ch_off_x) * sx)
    new_y = int(parent.off_y + (child_bbox.y - parent.ch_off_y) * sy)
    new_cx = int(child_bbox.cx * sx)
    new_cy = int(child_bbox.cy * sy)

    # Handle parent flips — flip reverses the coordinate axis
    if parent.flip_h:
        new_x = int(parent.off_x + parent.ext_cx
                     - (child_bbox.x - parent.ch_off_x) * sx - new_cx)
    if parent.flip_v:
        new_y = int(parent.off_y + parent.ext_cy
                     - (child_bbox.y - parent.ch_off_y) * sy - new_cy)

    new_bbox = BBox(x=new_x, y=new_y, cx=max(new_cx, 0), cy=max(new_cy, 0))

    # Rotation composes additively, normalized to [0, 360)
    new_rot = (child_rot + parent.rotation) % 360.0
    # Flips compose via XOR
    new_flip_h = child_flip_h ^ parent.flip_h
    new_flip_v = child_flip_v ^ parent.flip_v

    return new_bbox, new_rot, new_flip_h, new_flip_v


# ---------------------------------------------------------------------------
#  Metadata extraction
# ---------------------------------------------------------------------------

def _extract_metadata(
    el: Any,
    tag: str,
    theme_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Extract structural metadata from an element.

    Per Rule 8/11: name is stored but NEVER used for detection decisions.
    """
    A, P = NS['a'], NS['p']
    meta: Dict[str, Any] = {}

    # Element name (stored, not used for decisions)
    for nv_tag in ('nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr', 'nvPicPr',
                    'nvGraphicFramePr'):
        nv = el.find(f'{{{P}}}{nv_tag}/{{{P}}}cNvPr')
        if nv is not None:
            meta['name'] = nv.get('name', '')
            meta['shape_id'] = int(nv.get('id', 0))
            break

    # Preset geometry
    prst_geom = el.find(f'{{{P}}}spPr/{{{A}}}prstGeom')
    if prst_geom is None:
        prst_geom = el.find(f'{{{A}}}spPr/{{{A}}}prstGeom')
    if prst_geom is not None:
        meta['preset_geom'] = prst_geom.get('prst', '')
    else:
        meta['preset_geom'] = ''

    # Custom geometry
    cust_geom = el.find(f'{{{P}}}spPr/{{{A}}}custGeom')
    if cust_geom is None:
        cust_geom = el.find(f'{{{A}}}spPr/{{{A}}}custGeom')
    meta['has_custgeom'] = cust_geom is not None

    if cust_geom is not None:
        meta['path_signature'] = _hash_custgeom(cust_geom)
    else:
        meta['path_signature'] = ''

    # Text presence and content
    meta['has_text'] = _has_text(el)
    meta['text_content'] = _extract_text(el)

    # Placeholder type (if applicable)
    ph_type = el.get('_ph_type', '') if hasattr(el, 'get') else ''
    if ph_type:
        meta['placeholder_type'] = ph_type

    # Fill color (actual RGB value, not just type)
    meta['fill_color'] = _extract_fill_color(el, theme_map)

    # Child counts (for groups)
    if tag == 'grpSp':
        meta['child_sp_count'] = len(el.findall(f'{{{P}}}sp'))
        meta['child_grp_count'] = len(el.findall(f'{{{P}}}grpSp'))
        meta['child_total'] = meta['child_sp_count'] + meta['child_grp_count']
    else:
        meta['child_sp_count'] = 0
        meta['child_grp_count'] = 0
        meta['child_total'] = 0

    # Connector refs (for cxnSp)
    if tag == 'cxnSp':
        _read_connector_refs(el, meta)

    # graphicFrame subtype
    if tag == 'graphicFrame':
        meta['frame_type'] = _classify_graphic_frame(el)

    # Fill type
    meta['fill_type'] = _detect_fill_type(el)

    # --- Variable properties (for generation) ---

    # Text runs with per-run formatting
    text_runs = _extract_text_runs(el)
    if text_runs:
        meta['text_runs'] = text_runs

    # Text body properties (anchor, autofit, insets)
    body_props = _extract_text_body_props(el)
    if body_props:
        meta['text_body_props'] = body_props

    # Paragraph-level formatting (alignment, bullets, spacing)
    para_props = _extract_paragraph_props(el)
    if para_props:
        meta['paragraph_props'] = para_props

    # Gradient definition (stops, angle, type)
    gradient = _extract_gradient(el)
    if gradient:
        meta['gradient'] = gradient

    # Outline/border (width, color, dash)
    outline = _extract_outline(el)
    if outline:
        meta['outline'] = outline

    # Effects (shadow, glow, reflection, softEdge, 3D)
    effects = _extract_effects(el)
    if effects:
        meta['effects'] = effects

    # Adjustment parameters (corner radius, arrow width, etc.)
    adj_params = _extract_adjustment_params(el)
    if adj_params:
        meta['adjustment_params'] = adj_params

    # Image/blip fill reference
    image_fill = _extract_image_fill(el)
    if image_fill:
        meta['image_fill'] = image_fill

    return meta


def _hash_custgeom(cust_geom: Any) -> str:
    """Create a fingerprint of custom geometry path commands.

    Two shapes with identical custGeom paths get the same hash,
    even if they differ in position/size.
    """
    A = NS['a']
    path_list = cust_geom.find(f'{{{A}}}pathLst')
    if path_list is None:
        return ''

    # Serialize path commands (type + relative coordinates)
    parts = []
    for path in path_list:
        for cmd in path:
            cmd_tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
            parts.append(cmd_tag)
            # Include point structure but normalize to relative positions
            for pt in cmd:
                pt_tag = pt.tag.split('}')[-1] if '}' in pt.tag else pt.tag
                parts.append(pt_tag)

    sig = '|'.join(parts)
    return hashlib.md5(sig.encode()).hexdigest()[:12]


def _has_text(el: Any) -> bool:
    """Check if element has non-empty text content."""
    P, A = NS['p'], NS['a']
    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is not None:
            for r in tx_body.iter(f'{{{A}}}t'):
                if r.text and r.text.strip():
                    return True
    return False


def _extract_text(el: Any) -> str:
    """Extract text content preserving paragraph boundaries.

    Groups a:t runs by their parent a:p paragraph, joining runs within
    a paragraph with spaces and paragraphs with newlines. This preserves
    bulleted list structure and multi-paragraph text.
    """
    P, A = NS['p'], NS['a']
    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is not None:
            paragraphs = []
            for p in tx_body.findall(f'{{{A}}}p'):
                runs = []
                for t in p.iter(f'{{{A}}}t'):
                    if t.text and t.text.strip():
                        runs.append(t.text.strip())
                if runs:
                    paragraphs.append(' '.join(runs))
            if paragraphs:
                return '\n'.join(paragraphs)
    return ''


def _extract_fill_color(
    el: Any,
    theme_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Extract the primary fill color as an RGB hex string (e.g. "FF6600").

    Handles:
    - solidFill/srgbClr: direct RGB
    - solidFill/schemeClr: resolve via theme or approximate via defaults
    - gradFill: first gradient stop color
    - No fill / pattern / image: returns None

    Returns None when color cannot be determined.
    """
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue

        # solidFill
        solid = sp_pr.find(f'{{{A}}}solidFill')
        if solid is not None:
            return _color_from_fill_child(solid, theme_map)

        # gradFill — use first stop
        grad = sp_pr.find(f'{{{A}}}gradFill')
        if grad is not None:
            gs_lst = grad.find(f'{{{A}}}gsLst')
            if gs_lst is not None:
                stops = gs_lst.findall(f'{{{A}}}gs')
                if stops:
                    return _color_from_fill_child(stops[0], theme_map)

    return None


def _color_from_fill_child(
    fill_el: Any,
    theme_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Extract RGB hex from a fill element's color child.

    Handles srgbClr (direct hex) and schemeClr (resolved from theme or
    approximated via defaults). Uses the slide's own theme when available
    (Rule 12 compliant).
    """
    A = NS['a']

    # Direct RGB
    srgb = fill_el.find(f'{{{A}}}srgbClr')
    if srgb is not None:
        return srgb.get('val', '').upper()

    # Scheme color — resolve from actual theme, fall back to defaults
    scheme = fill_el.find(f'{{{A}}}schemeClr')
    if scheme is not None:
        val = scheme.get('val', '')
        # Rule 12: Use the slide's own theme data first
        if theme_map and val in theme_map:
            base_hex = theme_map[val]
        else:
            base_hex = _SCHEME_COLOR_DEFAULTS.get(val)
        if base_hex is None:
            return None
        # Apply color modifiers (tint, shade) for accurate visual color
        return _apply_color_modifiers(base_hex, scheme)

    return None


def _apply_color_modifiers(hex_color: str, scheme_el: Any) -> str:
    """Apply OOXML color modifiers (tint, shade, lumMod, lumOff) to a base hex.

    These modifiers transform the base scheme color to produce the actual
    visual color. Without applying them, accent1 with 40% tint would be
    reported as the raw accent1 color instead of the lightened version.
    """
    A = NS['a']
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)

    # Tint: blend towards white
    tint_el = scheme_el.find(f'{{{A}}}tint')
    if tint_el is not None:
        t = int(tint_el.get('val', '100000')) / 100000.0
        r = int(r * t + 255 * (1 - t))
        g = int(g * t + 255 * (1 - t))
        b = int(b * t + 255 * (1 - t))

    # Shade: blend towards black
    shade_el = scheme_el.find(f'{{{A}}}shade')
    if shade_el is not None:
        s = int(shade_el.get('val', '100000')) / 100000.0
        r = int(r * s)
        g = int(g * s)
        b = int(b * s)

    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    return f'{r:02X}{g:02X}{b:02X}'


# Common scheme color approximations (PowerPoint default theme).
# These are fallbacks — the actual theme may differ, but having
# approximate values is far better than None for progression detection.
_SCHEME_COLOR_DEFAULTS = {
    'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
    'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
    'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
    'hlink': '0563C1', 'folHlink': '954F72',
    'tx1': '000000', 'tx2': '44546A', 'bg1': 'FFFFFF', 'bg2': 'E7E6E6',
}


def _read_connector_refs(el: Any, meta: Dict) -> None:
    """Read connector start/end shape references."""
    A = NS['a']
    sp_pr = el.find(f'{{{NS["p"]}}}spPr')
    if sp_pr is None:
        sp_pr = el.find(f'{{{A}}}spPr')
    if sp_pr is None:
        meta['cxn_start_id'] = None
        meta['cxn_end_id'] = None
        return

    # stCxn and endCxn are on the cxnSp element itself, not in spPr
    # They're under nvCxnSpPr/cNvCxnSpPr
    cnv = el.find(f'{{{NS["p"]}}}nvCxnSpPr/{{{NS["p"]}}}cNvCxnSpPr')
    if cnv is not None:
        st = cnv.find(f'{{{A}}}stCxn')
        end = cnv.find(f'{{{A}}}endCxn')
        meta['cxn_start_id'] = int(st.get('id')) if st is not None else None
        meta['cxn_start_site'] = int(st.get('idx', 0)) if st is not None else None
        meta['cxn_end_id'] = int(end.get('id')) if end is not None else None
        meta['cxn_end_site'] = int(end.get('idx', 0)) if end is not None else None
    else:
        meta['cxn_start_id'] = None
        meta['cxn_end_id'] = None


def _classify_graphic_frame(el: Any) -> str:
    """Classify graphicFrame subtype by content URI."""
    graphic = el.find(f'{{{NS["a"]}}}graphic')
    if graphic is None:
        return 'unknown'
    graphic_data = graphic.find(f'{{{NS["a"]}}}graphicData')
    if graphic_data is None:
        return 'unknown'
    uri = graphic_data.get('uri', '')
    if 'table' in uri or el.find(f'.//{{{NS["a"]}}}tbl') is not None:
        return 'table'
    if 'chart' in uri:
        return 'chart'
    if 'diagram' in uri:
        return 'smartart'
    return 'unknown'


def _detect_fill_type(el: Any) -> str:
    """Detect the primary fill type of an element."""
    A, P = NS['a'], NS['p']
    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is not None:
            if sp_pr.find(f'{{{A}}}solidFill') is not None:
                return 'solid'
            if sp_pr.find(f'{{{A}}}gradFill') is not None:
                return 'gradient'
            if sp_pr.find(f'{{{A}}}pattFill') is not None:
                return 'pattern'
            if sp_pr.find(f'{{{A}}}blipFill') is not None:
                return 'image'
            if sp_pr.find(f'{{{A}}}noFill') is not None:
                return 'none'
    return 'unknown'


# ---------------------------------------------------------------------------
#  Variable property extraction (for generation)
# ---------------------------------------------------------------------------

def _extract_text_runs(el: Any) -> List[Dict[str, Any]]:
    """Extract per-run text formatting: font, size, bold, italic, color, underline.

    Returns a list of dicts, one per text run, preserving the original
    run structure so generation can modify individual properties (e.g.,
    change font family, recolor) while preserving the rest.
    """
    A, P = NS['a'], NS['p']
    runs = []

    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is None:
            continue

        for para in tx_body.findall(f'{{{A}}}p'):
            para_runs = []
            for r in para.findall(f'{{{A}}}r'):
                t_el = r.find(f'{{{A}}}t')
                text = t_el.text if t_el is not None and t_el.text else ''
                rpr = r.find(f'{{{A}}}rPr')

                run_info: Dict[str, Any] = {'text': text}
                if rpr is not None:
                    sz = rpr.get('sz')
                    if sz:
                        try:
                            run_info['font_size_pt'] = int(sz) / 100.0
                        except ValueError:
                            pass
                    if rpr.get('b') in ('1', 'true'):
                        run_info['bold'] = True
                    if rpr.get('i') in ('1', 'true'):
                        run_info['italic'] = True
                    u = rpr.get('u')
                    if u and u != 'none':
                        run_info['underline'] = u
                    if rpr.get('strike') and rpr.get('strike') != 'noStrike':
                        run_info['strikethrough'] = True
                    kern = rpr.get('kern')
                    if kern:
                        try:
                            run_info['kerning'] = int(kern)
                        except ValueError:
                            pass
                    spc = rpr.get('spc')
                    if spc:
                        try:
                            run_info['spacing'] = int(spc)
                        except ValueError:
                            pass

                    # Font family
                    latin = rpr.find(f'{{{A}}}latin')
                    if latin is not None:
                        run_info['font_family'] = latin.get('typeface', '')
                    ea = rpr.find(f'{{{A}}}ea')
                    if ea is not None:
                        run_info['font_family_ea'] = ea.get('typeface', '')
                    cs = rpr.find(f'{{{A}}}cs')
                    if cs is not None:
                        run_info['font_family_cs'] = cs.get('typeface', '')

                    # Text color
                    solid = rpr.find(f'{{{A}}}solidFill')
                    if solid is not None:
                        srgb = solid.find(f'{{{A}}}srgbClr')
                        if srgb is not None:
                            run_info['color'] = srgb.get('val', '').upper()
                        else:
                            scheme = solid.find(f'{{{A}}}schemeClr')
                            if scheme is not None:
                                run_info['color_scheme'] = scheme.get('val', '')
                                resolved = _SCHEME_COLOR_DEFAULTS.get(
                                    scheme.get('val', ''))
                                if resolved:
                                    run_info['color'] = resolved

                para_runs.append(run_info)

            if para_runs:
                runs.extend(para_runs)

        if runs:
            break  # found text in this namespace

    return runs


def _extract_text_body_props(el: Any) -> Optional[Dict[str, Any]]:
    """Extract text body properties: anchor, autofit, insets, wrap, vertical.

    These control how text is laid out within the shape and must be
    preserved during generation.
    """
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is None:
            continue
        bp = tx_body.find(f'{{{A}}}bodyPr')
        if bp is None:
            continue

        props: Dict[str, Any] = {}

        # Anchor (vertical alignment within shape)
        anchor = bp.get('anchor')
        if anchor:
            props['anchor'] = anchor  # t, ctr, b, just, dist

        # Vertical text
        vert = bp.get('vert')
        if vert:
            props['vertical'] = vert

        # Wrap
        wrap = bp.get('wrap')
        if wrap:
            props['wrap'] = wrap

        # Autofit
        if bp.find(f'{{{A}}}spAutoFit') is not None:
            props['autofit'] = 'shape'
        elif bp.find(f'{{{A}}}normAutofit') is not None:
            naf = bp.find(f'{{{A}}}normAutofit')
            props['autofit'] = 'normal'
            fs = naf.get('fontScale')
            if fs:
                props['autofit_font_scale'] = fs
        elif bp.find(f'{{{A}}}noAutofit') is not None:
            props['autofit'] = 'none'

        # Insets (margins)
        for attr, key in [('lIns', 'inset_left'), ('tIns', 'inset_top'),
                          ('rIns', 'inset_right'), ('bIns', 'inset_bottom')]:
            val = bp.get(attr)
            if val is not None:
                try:
                    props[key] = int(val)
                except ValueError:
                    pass

        # Columns
        num_col = bp.get('numCol')
        if num_col and num_col != '1':
            props['columns'] = int(num_col)

        # Text warp (e.g., arch, wave)
        prst_txwarp = bp.find(f'{{{A}}}prstTxWarp')
        if prst_txwarp is not None:
            props['text_warp'] = prst_txwarp.get('prst', '')

        return props if props else None

    return None


def _extract_paragraph_props(el: Any) -> Optional[List[Dict[str, Any]]]:
    """Extract per-paragraph formatting: alignment, spacing, indent, bullets.

    Returns one dict per paragraph with non-default properties.
    """
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is None:
            continue

        paras = []
        for para in tx_body.findall(f'{{{A}}}p'):
            ppr = para.find(f'{{{A}}}pPr')
            if ppr is None:
                continue

            info: Dict[str, Any] = {}

            algn = ppr.get('algn')
            if algn:
                info['alignment'] = algn  # l, ctr, r, just, dist

            lvl = ppr.get('lvl')
            if lvl and lvl != '0':
                info['level'] = int(lvl)

            indent = ppr.get('indent')
            if indent:
                try:
                    info['indent'] = int(indent)
                except ValueError:
                    pass

            mar_l = ppr.get('marL')
            if mar_l:
                try:
                    info['margin_left'] = int(mar_l)
                except ValueError:
                    pass

            # Line spacing
            ln_spc = ppr.find(f'{{{A}}}lnSpc')
            if ln_spc is not None:
                spc_pct = ln_spc.find(f'{{{A}}}spcPct')
                spc_pts = ln_spc.find(f'{{{A}}}spcPts')
                if spc_pct is not None:
                    info['line_spacing_pct'] = int(spc_pct.get('val', 0))
                elif spc_pts is not None:
                    info['line_spacing_pts'] = int(spc_pts.get('val', 0))

            # Space before/after
            spc_bef = ppr.find(f'{{{A}}}spcBef')
            if spc_bef is not None:
                pts = spc_bef.find(f'{{{A}}}spcPts')
                if pts is not None:
                    info['space_before'] = int(pts.get('val', 0))

            spc_aft = ppr.find(f'{{{A}}}spcAft')
            if spc_aft is not None:
                pts = spc_aft.find(f'{{{A}}}spcPts')
                if pts is not None:
                    info['space_after'] = int(pts.get('val', 0))

            # Bullet
            bu_none = ppr.find(f'{{{A}}}buNone')
            bu_char = ppr.find(f'{{{A}}}buChar')
            bu_auto = ppr.find(f'{{{A}}}buAutoNum')
            if bu_none is not None:
                info['bullet'] = 'none'
            elif bu_char is not None:
                info['bullet'] = 'char'
                info['bullet_char'] = bu_char.get('char', '')
            elif bu_auto is not None:
                info['bullet'] = 'auto'
                info['bullet_type'] = bu_auto.get('type', '')

            if info:
                paras.append(info)

        return paras if paras else None

    return None


def _extract_gradient(el: Any) -> Optional[Dict[str, Any]]:
    """Extract full gradient definition: stops (position, color), type, angle.

    Captures everything needed to recreate or recolor the gradient.
    """
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue
        grad = sp_pr.find(f'{{{A}}}gradFill')
        if grad is None:
            continue

        result: Dict[str, Any] = {}

        # Gradient type and angle
        lin = grad.find(f'{{{A}}}lin')
        if lin is not None:
            result['type'] = 'linear'
            ang = lin.get('ang')
            if ang:
                result['angle'] = int(ang) / 60000.0
            result['scaled'] = lin.get('scaled', '0') in ('1', 'true')

        path = grad.find(f'{{{A}}}path')
        if path is not None:
            result['type'] = path.get('path', 'shape')  # rect, circle, shape

        # Gradient stops
        gs_lst = grad.find(f'{{{A}}}gsLst')
        if gs_lst is not None:
            stops = []
            for gs in gs_lst.findall(f'{{{A}}}gs'):
                stop: Dict[str, Any] = {
                    'position': int(gs.get('pos', 0)) / 1000.0,  # → percentage
                }
                srgb = gs.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    stop['color'] = srgb.get('val', '').upper()
                    # Check for alpha modifier
                    alpha = srgb.find(f'{{{A}}}alpha')
                    if alpha is not None:
                        stop['alpha'] = int(alpha.get('val', 100000)) / 1000.0
                else:
                    scheme = gs.find(f'{{{A}}}schemeClr')
                    if scheme is not None:
                        stop['color_scheme'] = scheme.get('val', '')
                        resolved = _SCHEME_COLOR_DEFAULTS.get(
                            scheme.get('val', ''))
                        if resolved:
                            stop['color'] = resolved
                        # Check for tint/shade/alpha modifiers
                        tint = scheme.find(f'{{{A}}}tint')
                        if tint is not None:
                            stop['tint'] = int(tint.get('val', 100000)) / 1000.0
                        shade = scheme.find(f'{{{A}}}shade')
                        if shade is not None:
                            stop['shade'] = int(shade.get('val', 100000)) / 1000.0
                        alpha = scheme.find(f'{{{A}}}alpha')
                        if alpha is not None:
                            stop['alpha'] = int(alpha.get('val', 100000)) / 1000.0
                stops.append(stop)
            result['stops'] = stops

        return result

    return None


def _extract_outline(el: Any) -> Optional[Dict[str, Any]]:
    """Extract outline/border properties: width, color, dash style."""
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue
        ln = sp_pr.find(f'{{{A}}}ln')
        if ln is None:
            continue

        # Explicit noFill = no outline
        if ln.find(f'{{{A}}}noFill') is not None:
            return {'visible': False}

        result: Dict[str, Any] = {'visible': True}

        w = ln.get('w')
        if w:
            try:
                result['width_emu'] = int(w)
                result['width_pt'] = int(w) / 12700.0
            except ValueError:
                pass

        # Cap and join
        cap = ln.get('cap')
        if cap:
            result['cap'] = cap
        cmpd = ln.get('cmpd')
        if cmpd:
            result['compound'] = cmpd

        # Dash
        prst_dash = ln.find(f'{{{A}}}prstDash')
        if prst_dash is not None:
            result['dash'] = prst_dash.get('val', 'solid')

        # Color
        solid = ln.find(f'{{{A}}}solidFill')
        if solid is not None:
            srgb = solid.find(f'{{{A}}}srgbClr')
            if srgb is not None:
                result['color'] = srgb.get('val', '').upper()
            else:
                scheme = solid.find(f'{{{A}}}schemeClr')
                if scheme is not None:
                    result['color_scheme'] = scheme.get('val', '')
                    resolved = _SCHEME_COLOR_DEFAULTS.get(
                        scheme.get('val', ''))
                    if resolved:
                        result['color'] = resolved

        return result

    return None


def _extract_effects(el: Any) -> Optional[Dict[str, Any]]:
    """Extract visual effects: shadow, glow, reflection, softEdge, 3D.

    Captures the parameters needed to preserve or modify effects during
    generation.
    """
    A, P = NS['a'], NS['p']
    effects: Dict[str, Any] = {}

    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue

        # Effect list (effectLst)
        eff_lst = sp_pr.find(f'{{{A}}}effectLst')
        if eff_lst is not None:
            # Outer shadow
            shdw = eff_lst.find(f'{{{A}}}outerShdw')
            if shdw is not None:
                shadow: Dict[str, Any] = {}
                for attr in ('blurRad', 'dist', 'dir', 'sx', 'sy',
                             'kx', 'ky', 'algn'):
                    val = shdw.get(attr)
                    if val is not None:
                        try:
                            shadow[attr] = int(val)
                        except ValueError:
                            shadow[attr] = val
                # Shadow color
                srgb = shdw.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    shadow['color'] = srgb.get('val', '').upper()
                    alpha = srgb.find(f'{{{A}}}alpha')
                    if alpha is not None:
                        shadow['alpha'] = int(alpha.get('val', 100000)) / 1000.0
                effects['shadow'] = shadow

            # Inner shadow
            inner = eff_lst.find(f'{{{A}}}innerShdw')
            if inner is not None:
                ishdw: Dict[str, Any] = {}
                for attr in ('blurRad', 'dist', 'dir'):
                    val = inner.get(attr)
                    if val is not None:
                        try:
                            ishdw[attr] = int(val)
                        except ValueError:
                            ishdw[attr] = val
                srgb = inner.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    ishdw['color'] = srgb.get('val', '').upper()
                effects['inner_shadow'] = ishdw

            # Glow
            glow = eff_lst.find(f'{{{A}}}glow')
            if glow is not None:
                glow_info: Dict[str, Any] = {}
                rad = glow.get('rad')
                if rad:
                    glow_info['radius'] = int(rad)
                srgb = glow.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    glow_info['color'] = srgb.get('val', '').upper()
                    alpha = srgb.find(f'{{{A}}}alpha')
                    if alpha is not None:
                        glow_info['alpha'] = int(alpha.get('val', 100000)) / 1000.0
                effects['glow'] = glow_info

            # Reflection
            refl = eff_lst.find(f'{{{A}}}reflection')
            if refl is not None:
                refl_info: Dict[str, Any] = {}
                for attr in ('blurRad', 'stA', 'endA', 'endPos',
                             'dist', 'dir', 'fadeDir', 'sx', 'sy',
                             'kx', 'ky', 'algn'):
                    val = refl.get(attr)
                    if val is not None:
                        try:
                            refl_info[attr] = int(val)
                        except ValueError:
                            refl_info[attr] = val
                effects['reflection'] = refl_info

            # Soft edge
            soft = eff_lst.find(f'{{{A}}}softEdge')
            if soft is not None:
                rad = soft.get('rad')
                effects['soft_edge'] = {'radius': int(rad)} if rad else {}

        # Effect DAG (effectDag) — store presence flag, too complex to decompose
        eff_dag = sp_pr.find(f'{{{A}}}effectDag')
        if eff_dag is not None:
            effects['has_effect_dag'] = True

        # 3D scene (camera)
        scene3d = sp_pr.find(f'{{{A}}}scene3d')
        if scene3d is not None:
            cam = scene3d.find(f'{{{A}}}camera')
            if cam is not None:
                cam_info: Dict[str, Any] = {
                    'preset': cam.get('prst', ''),
                }
                fov = cam.get('fov')
                if fov:
                    cam_info['fov'] = int(fov)
                rot = cam.find(f'{{{A}}}rot')
                if rot is not None:
                    cam_info['rotation'] = {
                        'lat': int(rot.get('lat', 0)),
                        'lon': int(rot.get('lon', 0)),
                        'rev': int(rot.get('rev', 0)),
                    }
                effects['camera_3d'] = cam_info

            light = scene3d.find(f'{{{A}}}lightRig')
            if light is not None:
                effects['light_rig'] = {
                    'rig': light.get('rig', ''),
                    'dir': light.get('dir', ''),
                }

        # 3D shape properties
        sp3d = sp_pr.find(f'{{{A}}}sp3d')
        if sp3d is not None:
            shape3d: Dict[str, Any] = {}
            for attr in ('extrusionH', 'contourW', 'prstMaterial', 'z'):
                val = sp3d.get(attr)
                if val is not None:
                    try:
                        shape3d[attr] = int(val)
                    except ValueError:
                        shape3d[attr] = val

            bevel_t = sp3d.find(f'{{{A}}}bevelT')
            if bevel_t is not None:
                shape3d['bevel_top'] = {
                    'w': int(bevel_t.get('w', 0)),
                    'h': int(bevel_t.get('h', 0)),
                    'prst': bevel_t.get('prst', ''),
                }
            bevel_b = sp3d.find(f'{{{A}}}bevelB')
            if bevel_b is not None:
                shape3d['bevel_bottom'] = {
                    'w': int(bevel_b.get('w', 0)),
                    'h': int(bevel_b.get('h', 0)),
                    'prst': bevel_b.get('prst', ''),
                }
            extrusion_clr = sp3d.find(f'{{{A}}}extrusionClr')
            if extrusion_clr is not None:
                srgb = extrusion_clr.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    shape3d['extrusion_color'] = srgb.get('val', '').upper()
            contour_clr = sp3d.find(f'{{{A}}}contourClr')
            if contour_clr is not None:
                srgb = contour_clr.find(f'{{{A}}}srgbClr')
                if srgb is not None:
                    shape3d['contour_color'] = srgb.get('val', '').upper()

            effects['shape_3d'] = shape3d

        if effects:
            break  # found effects in this namespace

    return effects if effects else None


def _extract_adjustment_params(el: Any) -> Optional[List[Dict[str, Any]]]:
    """Extract preset geometry adjustment guides (adj params).

    These control shape-specific parameters like roundRect corner radius,
    arrow head width, chevron angle, etc.
    """
    A, P = NS['a'], NS['p']

    for ns in (P, A):
        prst_geom = el.find(f'{{{ns}}}spPr/{{{A}}}prstGeom')
        if prst_geom is None:
            continue
        av_lst = prst_geom.find(f'{{{A}}}avLst')
        if av_lst is None:
            return None

        guides = []
        for gd in av_lst.findall(f'{{{A}}}gd'):
            name = gd.get('name', '')
            fmla = gd.get('fmla', '')
            if name:
                # Parse "val N" formula to get the numeric value
                val = None
                if fmla.startswith('val '):
                    try:
                        val = int(fmla.split(' ', 1)[1])
                    except (ValueError, IndexError):
                        pass
                guides.append({'name': name, 'fmla': fmla, 'value': val})

        return guides if guides else None

    return None


def _extract_image_fill(el: Any) -> Optional[Dict[str, Any]]:
    """Extract image/blip fill reference and tiling properties.

    Captures the relationship ID for the embedded image and any
    stretch/tile configuration.
    """
    A, P = NS['a'], NS['p']
    R = NS['r']

    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue
        blip_fill = sp_pr.find(f'{{{A}}}blipFill')
        if blip_fill is None:
            continue

        result: Dict[str, Any] = {}

        blip = blip_fill.find(f'{{{A}}}blip')
        if blip is not None:
            r_embed = blip.get(f'{{{R}}}embed')
            if r_embed:
                result['r_embed'] = r_embed
            r_link = blip.get(f'{{{R}}}link')
            if r_link:
                result['r_link'] = r_link
            # Compression state
            cstate = blip.get('cstate')
            if cstate:
                result['compression'] = cstate

        # Stretch
        stretch = blip_fill.find(f'{{{A}}}stretch')
        if stretch is not None:
            result['mode'] = 'stretch'
            fill_rect = stretch.find(f'{{{A}}}fillRect')
            if fill_rect is not None:
                result['fill_rect'] = {
                    k: fill_rect.get(k, '0')
                    for k in ('l', 't', 'r', 'b')
                }

        # Tile
        tile = blip_fill.find(f'{{{A}}}tile')
        if tile is not None:
            result['mode'] = 'tile'
            for attr in ('tx', 'ty', 'sx', 'sy', 'flip', 'algn'):
                val = tile.get(attr)
                if val:
                    result[f'tile_{attr}'] = val

        return result if result else None

    return None


# ---------------------------------------------------------------------------
#  Placeholder support
# ---------------------------------------------------------------------------

def _is_text_placeholder(el: Any) -> bool:
    """Check if element is a placeholder shape with actual text content."""
    P = NS['p']
    nv_sp_pr = el.find(f'{{{P}}}nvSpPr')
    if nv_sp_pr is None:
        return False
    nv_pr = nv_sp_pr.find(f'{{{P}}}nvPr')
    if nv_pr is None:
        return False
    ph = nv_pr.find(f'{{{P}}}ph')
    if ph is None:
        return False
    # Only include if it has actual text
    return _has_text(el)


def _placeholder_fallback_xfrm(el: Any, slide_w: int, slide_h: int
                                ) -> Optional[_Transform]:
    """Create a fallback transform for placeholder shapes without xfrm.

    Uses placeholder type to estimate position. These shapes inherit
    their actual position from the slide layout, which we approximate.
    """
    P = NS['p']
    nv_pr = el.find(f'{{{P}}}nvSpPr/{{{P}}}nvPr')
    if nv_pr is None:
        return None
    ph = nv_pr.find(f'{{{P}}}ph')
    if ph is None:
        return None

    ph_type = ph.get('type', '')
    ph_idx = ph.get('idx', '')

    # Store placeholder info for metadata
    el.set('_ph_type', ph_type)
    el.set('_ph_idx', ph_idx)

    # Approximate positions based on common OOXML placeholder conventions
    margin_x = int(slide_w * 0.04)
    if ph_type in ('title', 'ctrTitle'):
        # Title: top area, full width minus margins
        return _Transform(
            off_x=margin_x,
            off_y=int(slide_h * 0.02),
            ext_cx=slide_w - 2 * margin_x,
            ext_cy=int(slide_h * 0.13),
        )
    elif ph_type in ('subTitle', 'body'):
        return _Transform(
            off_x=margin_x,
            off_y=int(slide_h * 0.16),
            ext_cx=slide_w - 2 * margin_x,
            ext_cy=int(slide_h * 0.7),
        )
    else:
        # Generic: use top strip as reasonable default
        return _Transform(
            off_x=margin_x,
            off_y=int(slide_h * 0.02),
            ext_cx=slide_w - 2 * margin_x,
            ext_cy=int(slide_h * 0.1),
        )


# ---------------------------------------------------------------------------
#  Main flattener
# ---------------------------------------------------------------------------

def flatten_elements(sp_tree: Any, slide_w: int, slide_h: int,
                     theme_map: Optional[Dict[str, str]] = None,
                     ) -> List[ElementRecord]:
    """Flatten all slide elements to slide-space bounding boxes.

    Recursively walks the spTree, composing group transforms at each level.
    Returns a flat list of ElementRecord — one per leaf element (sp, cxnSp,
    pic, graphicFrame). Groups are not included as elements; their children
    are promoted to slide-space.

    Args:
        sp_tree: The p:spTree lxml element.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        theme_map: Optional scheme color -> hex mapping from the PPTX theme.
            When provided, scheme colors are resolved to the actual theme
            values (Rule 12). Falls back to Office defaults when None.

    Returns:
        List of ElementRecord sorted by original XML document order.
    """
    result: List[ElementRecord] = []
    _index = [0]  # mutable counter for document order

    def _walk(container: Any, transform_chain: List[_Transform],
              group_chain: List[Any]) -> None:
        """Recursively process elements, composing transforms."""
        for child in container:
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag

            if tag in _LEAF_TAGS:
                xf = _read_transform(child, tag)
                if xf is None:
                    # Check if this is a text-bearing placeholder (title, subtitle)
                    # that inherits position from slide layout
                    if tag == 'sp' and _is_text_placeholder(child):
                        xf = _placeholder_fallback_xfrm(child, slide_w, slide_h)
                    if xf is None:
                        continue

                # Start with element's own position/size
                bbox = BBox(x=xf.off_x, y=xf.off_y,
                            cx=xf.ext_cx, cy=xf.ext_cy)
                rot = xf.rotation
                flip_h = xf.flip_h
                flip_v = xf.flip_v

                # Compose through transform chain (innermost → outermost)
                for parent_xf in reversed(transform_chain):
                    bbox, rot, flip_h, flip_v = _compose_transform(
                        parent_xf, bbox, rot, flip_h, flip_v)

                meta = _extract_metadata(child, tag, theme_map)

                result.append(ElementRecord(
                    index=_index[0],
                    bbox=bbox,
                    rotation=rot,
                    flip_h=flip_h,
                    flip_v=flip_v,
                    xml_element=child,
                    tag=tag,
                    group_chain=list(group_chain),
                    metadata=meta,
                ))
                _index[0] += 1

            elif tag in _GROUP_TAGS:
                grp_xf = _read_transform(child, tag)
                if grp_xf is None:
                    # Group without transform — treat as identity, still walk children
                    _walk(child, transform_chain, group_chain + [child])
                    continue

                # Push this group's transform onto the chain
                _walk(child, transform_chain + [grp_xf],
                      group_chain + [child])

    # The spTree itself may have a transform (usually identity)
    sp_tree_xf = _read_transform(sp_tree, 'grpSp')
    initial_chain: List[_Transform] = []
    if sp_tree_xf is not None and not sp_tree_xf.is_identity:
        initial_chain = [sp_tree_xf]

    _walk(sp_tree, initial_chain, [])

    return result
