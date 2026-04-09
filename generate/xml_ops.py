"""XML operations — deserialize, clone, transform, and apply properties.

All OOXML manipulation happens here. The generation engine calls these
functions to create and modify slide elements from the learned XML blobs.

Uses raw lxml for full fidelity (Rule 9): python-pptx doesn't expose
adj params, custom geometry paths, 3D properties, or effect DAGs.
"""

from __future__ import annotations

import copy
import io
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree


# OOXML namespaces
_NSMAP = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}

# Pre-compile namespace-qualified tag patterns
def _ns(prefix: str, local: str) -> str:
    """Build a Clark notation tag: {namespace}local."""
    return f'{{{_NSMAP[prefix]}}}{local}'


# ---------------------------------------------------------------------------
#  Theme color extraction
# ---------------------------------------------------------------------------

def extract_theme_color_map(pptx_bytes: bytes) -> Dict[str, str]:
    """Extract scheme color name -> hex color mapping from PPTX theme.

    Reads the slide's own theme data (Rule 12 compliant).
    Returns e.g. {'accent1': '4472C4', 'accent2': 'ED7D31', ...}
    """
    color_map: Dict[str, str] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(pptx_bytes), 'r') as zf:
            # Find theme file — typically ppt/theme/theme1.xml
            theme_paths = [
                n for n in zf.namelist()
                if n.startswith('ppt/theme/') and n.endswith('.xml')
            ]
            if not theme_paths:
                return color_map

            theme_xml = zf.read(theme_paths[0])
            root = etree.fromstring(theme_xml)

            # Find a:clrScheme
            clr_scheme = root.find('.//' + _ns('a', 'clrScheme'))
            if clr_scheme is None:
                return color_map

            # Each child of clrScheme is a slot: dk1, lt1, dk2, lt2,
            # accent1-6, hlink, folHlink
            for slot in clr_scheme:
                # Strip namespace to get local name (e.g. 'accent1')
                slot_name = etree.QName(slot).localname

                # Check for srgbClr child
                srgb = slot.find(_ns('a', 'srgbClr'))
                if srgb is not None:
                    val = srgb.get('val', '')
                    if val:
                        color_map[slot_name] = val.upper()
                    continue

                # Check for sysClr child (system colors like dk1, lt1)
                sys_clr = slot.find(_ns('a', 'sysClr'))
                if sys_clr is not None:
                    # lastClr is the resolved hex value
                    last = sys_clr.get('lastClr', '')
                    if last:
                        color_map[slot_name] = last.upper()
                    else:
                        # Fall back to val (system color name, not useful as hex)
                        pass

    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError):
        pass

    return color_map


# ---------------------------------------------------------------------------
#  Deserialization and cloning
# ---------------------------------------------------------------------------

def deserialize_blob(xml_string: str) -> Optional[etree._Element]:
    """Parse a stored XML blob back to an lxml element.

    Returns None if the string is empty or unparseable.
    """
    if not xml_string or not xml_string.strip():
        return None
    try:
        return etree.fromstring(xml_string.encode('utf-8'))
    except etree.XMLSyntaxError:
        return None


def clone_elements(blobs: List[str]) -> List[etree._Element]:
    """Deserialize and deep-copy stage template elements.

    Each blob becomes an independent lxml element tree that can be
    modified without affecting the template.
    """
    elements = []
    for blob in blobs:
        el = deserialize_blob(blob)
        if el is not None:
            elements.append(copy.deepcopy(el))
    return elements


def clone_single(blob: str) -> Optional[etree._Element]:
    """Deserialize and deep-copy a single element."""
    el = deserialize_blob(blob)
    if el is not None:
        return copy.deepcopy(el)
    return None


# ---------------------------------------------------------------------------
#  Transform operations (position, size, rotation)
# ---------------------------------------------------------------------------

def apply_xfrm(
    element: etree._Element,
    x: int, y: int, cx: int, cy: int,
    rot: Optional[float] = None,
) -> None:
    """Set position/size/rotation on an element's xfrm.

    Handles both sp (shape) and grpSp (group) elements.
    For shapes: updates p:sp/p:spPr/a:xfrm
    For groups: updates p:grpSp/p:grpSpPr/a:xfrm
    """
    # Find the xfrm element
    xfrm = _find_xfrm(element)
    if xfrm is None:
        return

    # Set offset
    off = xfrm.find(_ns('a', 'off'))
    if off is None:
        off = etree.SubElement(xfrm, _ns('a', 'off'))
    off.set('x', str(int(x)))
    off.set('y', str(int(y)))

    # Set extent
    ext = xfrm.find(_ns('a', 'ext'))
    if ext is None:
        ext = etree.SubElement(xfrm, _ns('a', 'ext'))
    ext.set('cx', str(max(1, int(cx))))
    ext.set('cy', str(max(1, int(cy))))

    # Set rotation (in 60,000ths of a degree, OOXML convention)
    if rot is not None and rot != 0.0:
        xfrm.set('rot', str(int(rot * 60000)))
    elif 'rot' in xfrm.attrib:
        # Remove rotation if setting to 0
        if rot == 0.0:
            del xfrm.attrib['rot']


def apply_xfrm_centered(
    element: etree._Element,
    center_x: float, center_y: float,
    width: float, height: float,
    rot: Optional[float] = None,
) -> None:
    """Set position/size using center coordinates (convenience wrapper)."""
    x = int(center_x - width / 2)
    y = int(center_y - height / 2)
    apply_xfrm(element, x, y, int(width), int(height), rot)


def get_xfrm_values(
    element: etree._Element,
) -> Optional[Tuple[int, int, int, int, float]]:
    """Read current xfrm values from an element.

    Returns (x, y, cx, cy, rotation_degrees) or None if no xfrm found.
    """
    xfrm = _find_xfrm(element)
    if xfrm is None:
        return None

    off = xfrm.find(_ns('a', 'off'))
    ext = xfrm.find(_ns('a', 'ext'))
    if off is None or ext is None:
        return None

    x = int(off.get('x', '0'))
    y = int(off.get('y', '0'))
    cx = int(ext.get('cx', '0'))
    cy = int(ext.get('cy', '0'))
    rot_raw = xfrm.get('rot', '0')
    rot = int(rot_raw) / 60000.0

    return (x, y, cx, cy, rot)


def scale_xfrm_relative(
    element: etree._Element,
    ref_cx: float, ref_cy: float,
    ref_w: float, ref_h: float,
    new_cx: float, new_cy: float,
    new_w: float, new_h: float,
) -> None:
    """Scale an element's position/size relative to a reference change.

    Used for sub-elements within a stage: when the stage moves from
    (ref_cx, ref_cy, ref_w, ref_h) to (new_cx, new_cy, new_w, new_h),
    each sub-element scales proportionally.
    """
    vals = get_xfrm_values(element)
    if vals is None:
        return

    el_x, el_y, el_cx, el_cy, el_rot = vals

    # Position relative to reference center
    if ref_w > 0:
        rel_x = (el_x + el_cx / 2 - ref_cx) / ref_w
        scale_x = new_w / ref_w
    else:
        rel_x = 0
        scale_x = 1.0

    if ref_h > 0:
        rel_y = (el_y + el_cy / 2 - ref_cy) / ref_h
        scale_y = new_h / ref_h
    else:
        rel_y = 0
        scale_y = 1.0

    # New position and size
    new_el_cx = int(el_cx * scale_x)
    new_el_cy = int(el_cy * scale_y)
    new_el_center_x = new_cx + rel_x * new_w
    new_el_center_y = new_cy + rel_y * new_h
    new_el_x = int(new_el_center_x - new_el_cx / 2)
    new_el_y = int(new_el_center_y - new_el_cy / 2)

    apply_xfrm(element, new_el_x, new_el_y, new_el_cx, new_el_cy, el_rot)

    # Also scale custom geometry if present
    if scale_x != 1.0 or scale_y != 1.0:
        scale_custom_geometry(element, scale_x, scale_y)


# ---------------------------------------------------------------------------
#  Property application
# ---------------------------------------------------------------------------

def apply_fill_color(element: etree._Element, color_hex: str) -> None:
    """Set solid fill color on a shape.

    Finds the solidFill element and updates the srgbClr value.
    If no solidFill exists but there's a fill of another type,
    replaces it with solidFill.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    # Find existing solidFill
    solid = sp_pr.find(_ns('a', 'solidFill'))
    if solid is not None:
        _set_srgb_color(solid, color_hex)
        return

    # Check for other fill types and replace
    for fill_tag in ('gradFill', 'pattFill', 'blipFill', 'noFill'):
        existing = sp_pr.find(_ns('a', fill_tag))
        if existing is not None:
            sp_pr.remove(existing)
            break

    # Create solidFill
    solid = etree.SubElement(sp_pr, _ns('a', 'solidFill'))
    _set_srgb_color(solid, color_hex)


def apply_fill_color_theme_aware(
    element: etree._Element,
    color_hex: str,
    theme_map: Dict[str, str],
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> None:
    """Set fill color, preserving scheme references when possible.

    Uses two lookup strategies to find a matching scheme color name:
    1. hex_to_scheme: maps detected hex values to scheme ref names,
       built from the source slide's own stage data (Rule 12).
    2. theme_map: maps scheme slot names to theme hex values,
       used as a reverse lookup fallback.

    If a match is found, updates the schemeClr val attribute in place
    (Rule 9). Otherwise falls back to apply_fill_color().
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        apply_fill_color(element, color_hex)
        return

    solid = sp_pr.find(_ns('a', 'solidFill'))
    if solid is not None:
        scheme_clr = solid.find(_ns('a', 'schemeClr'))
        if scheme_clr is not None:
            current_ref = scheme_clr.get('val', '')
            target = color_hex.lstrip('#').upper()

            # Rule 9: Don't modify scheme refs that belong to a different
            # color family (e.g., tx1/dk1 shadow overlays should not be
            # changed by the fill_color progression which targets accents).
            target_family = ''
            if hex_to_scheme and target in hex_to_scheme:
                target_family = ''.join(
                    c for c in hex_to_scheme[target] if not c.isdigit())
            current_family = ''.join(
                c for c in current_ref if not c.isdigit())
            if current_family and target_family and current_family != target_family:
                # Different families — leave this element untouched
                return

            # Strategy 1: Use source-data-derived hex→scheme map
            if hex_to_scheme and target in hex_to_scheme:
                scheme_clr.set('val', hex_to_scheme[target])
                return

            # Strategy 2: Reverse lookup from theme XML
            reverse_map = {v: k for k, v in theme_map.items()}
            if target in reverse_map:
                scheme_clr.set('val', reverse_map[target])
                return

    # No scheme match or no existing schemeClr — fall back to hex
    apply_fill_color(element, color_hex)


def build_hex_to_scheme_map(
    stage_xml_blobs: List[str],
    source_values: List[Any],
    template_source_index: int,
    source_stage_count: int,
) -> Dict[str, str]:
    """Build a mapping from detected hex colors to scheme ref names.

    Extracts scheme color references from the template blobs (which
    represent one source stage), then maps each source stage's detected
    hex value to its scheme ref. This uses only the slide's own data
    (Rule 12 compliant).

    Strategy: The blobs come from template_source_index. We read their
    scheme refs. For all source stages, the fill_color progression gives
    hex values. The template stage's hex maps to the blob's scheme ref.
    If the scheme refs follow a numbered pattern (accent1..N), we can
    extrapolate the mapping for all stages.

    Args:
        stage_xml_blobs: Serialized XML from the template stage.
        source_values: Per-stage hex colors from fill_color progression.
        template_source_index: Which source stage the blobs came from.
        source_stage_count: Total source stages.

    Returns:
        Dict mapping hex color (uppercase, no #) to scheme ref name.
    """
    hex_to_scheme: Dict[str, str] = {}

    if not stage_xml_blobs or not source_values:
        return hex_to_scheme

    # Extract scheme refs from template blobs
    blob_scheme_refs = set()
    for blob in stage_xml_blobs:
        if not blob:
            continue
        try:
            el = etree.fromstring(blob.encode('utf-8') if isinstance(blob, str) else blob)
            for sf in el.iter():
                if sf.tag.endswith('}solidFill'):
                    sc = sf.find(_ns('a', 'schemeClr'))
                    if sc is not None:
                        ref = sc.get('val', '')
                        if ref:
                            blob_scheme_refs.add(ref)
        except etree.XMLSyntaxError:
            continue

    if not blob_scheme_refs:
        return hex_to_scheme

    # Find the dominant accent-type scheme ref in the blobs
    accent_refs = sorted(r for r in blob_scheme_refs if 'accent' in r)
    if not accent_refs:
        # Non-accent scheme refs (e.g., tx1) — can't extrapolate
        return hex_to_scheme

    # The blob's accent ref belongs to template_source_index
    blob_accent = accent_refs[0]

    # Extract the numeric suffix: "accent2" → 2
    try:
        base_num = int(''.join(c for c in blob_accent if c.isdigit()))
    except ValueError:
        return hex_to_scheme

    # Map: template_source_index has accent{base_num}
    # So stage 0 has accent{base_num - template_source_index}
    # stage i has accent{base_num - template_source_index + i}
    base_for_stage0 = base_num - template_source_index

    for i, hex_val in enumerate(source_values):
        if hex_val is None:
            continue
        scheme_num = base_for_stage0 + i
        if scheme_num < 1:
            continue
        scheme_name = f"accent{scheme_num}"
        hex_clean = str(hex_val).lstrip('#').upper()
        hex_to_scheme[hex_clean] = scheme_name

    return hex_to_scheme


def apply_text_content(
    element: etree._Element,
    text: str,
) -> None:
    """Replace text content while preserving paragraph/run structure.

    Sets the text of the first text run in the first paragraph.
    Preserves all formatting (font, size, color, etc.) from the original run.
    """
    txBody = _find_text_body(element)
    if txBody is None:
        return

    # Find first paragraph with a run
    for p in txBody.findall(_ns('a', 'p')):
        runs = p.findall(_ns('a', 'r'))
        if runs:
            # Set text on first run
            t = runs[0].find(_ns('a', 't'))
            if t is not None:
                t.text = text
            else:
                t = etree.SubElement(runs[0], _ns('a', 't'))
                t.text = text
            # Remove extra runs if we're setting a single string
            for extra_run in runs[1:]:
                p.remove(extra_run)
            return

    # No runs found — create one in the first paragraph
    paragraphs = txBody.findall(_ns('a', 'p'))
    if paragraphs:
        r = etree.SubElement(paragraphs[0], _ns('a', 'r'))
        t = etree.SubElement(r, _ns('a', 't'))
        t.text = text


def apply_font_size(element: etree._Element, size_pt: float) -> None:
    """Set font size on all text runs in the element.

    Size is in points; OOXML stores it in hundredths of a point.
    """
    txBody = _find_text_body(element)
    if txBody is None:
        return

    size_cpt = str(int(size_pt * 100))

    for p in txBody.findall(_ns('a', 'p')):
        for r in p.findall(_ns('a', 'r')):
            rPr = r.find(_ns('a', 'rPr'))
            if rPr is None:
                rPr = etree.SubElement(r, _ns('a', 'rPr'))
                # Insert before the text element
                t = r.find(_ns('a', 't'))
                if t is not None:
                    r.remove(rPr)
                    r.insert(list(r).index(t), rPr)
            rPr.set('sz', size_cpt)


def apply_font_color(element: etree._Element, color_hex: str) -> None:
    """Set font color on all text runs."""
    txBody = _find_text_body(element)
    if txBody is None:
        return

    for p in txBody.findall(_ns('a', 'p')):
        for r in p.findall(_ns('a', 'r')):
            rPr = r.find(_ns('a', 'rPr'))
            if rPr is None:
                rPr = etree.SubElement(r, _ns('a', 'rPr'))
            solid = rPr.find(_ns('a', 'solidFill'))
            if solid is None:
                solid = etree.SubElement(rPr, _ns('a', 'solidFill'))
            _set_srgb_color(solid, color_hex)


def apply_font_family(element: etree._Element, family_name: str) -> None:
    """Set font family on all text runs."""
    txBody = _find_text_body(element)
    if txBody is None:
        return

    for p in txBody.findall(_ns('a', 'p')):
        for r in p.findall(_ns('a', 'r')):
            rPr = r.find(_ns('a', 'rPr'))
            if rPr is None:
                rPr = etree.SubElement(r, _ns('a', 'rPr'))
                t = r.find(_ns('a', 't'))
                if t is not None:
                    r.remove(rPr)
                    r.insert(list(r).index(t), rPr)
            # Set latin typeface
            latin = rPr.find(_ns('a', 'latin'))
            if latin is None:
                latin = etree.SubElement(rPr, _ns('a', 'latin'))
            latin.set('typeface', family_name)
            # Set complex script fallback
            cs = rPr.find(_ns('a', 'cs'))
            if cs is None:
                cs = etree.SubElement(rPr, _ns('a', 'cs'))
            cs.set('typeface', family_name)


def apply_font_bold(element: etree._Element, is_bold: bool) -> None:
    """Set bold on all text runs."""
    txBody = _find_text_body(element)
    if txBody is None:
        return

    for p in txBody.findall(_ns('a', 'p')):
        for r in p.findall(_ns('a', 'r')):
            rPr = r.find(_ns('a', 'rPr'))
            if rPr is None:
                rPr = etree.SubElement(r, _ns('a', 'rPr'))
                t = r.find(_ns('a', 't'))
                if t is not None:
                    r.remove(rPr)
                    r.insert(list(r).index(t), rPr)
            rPr.set('b', '1' if is_bold else '0')


def apply_font_italic(element: etree._Element, is_italic: bool) -> None:
    """Set italic on all text runs."""
    txBody = _find_text_body(element)
    if txBody is None:
        return

    for p in txBody.findall(_ns('a', 'p')):
        for r in p.findall(_ns('a', 'r')):
            rPr = r.find(_ns('a', 'rPr'))
            if rPr is None:
                rPr = etree.SubElement(r, _ns('a', 'rPr'))
                t = r.find(_ns('a', 't'))
                if t is not None:
                    r.remove(rPr)
                    r.insert(list(r).index(t), rPr)
            rPr.set('i', '1' if is_italic else '0')


# ---------------------------------------------------------------------------
#  Outline property application
# ---------------------------------------------------------------------------

def _find_or_create_ln(sp_pr: etree._Element) -> etree._Element:
    """Find or create a:ln under spPr."""
    ln = sp_pr.find(_ns('a', 'ln'))
    if ln is None:
        ln = etree.SubElement(sp_pr, _ns('a', 'ln'))
    return ln


def apply_outline_width(element: etree._Element, width_emu: int) -> None:
    """Set outline width on a shape (in EMUs)."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    ln = _find_or_create_ln(sp_pr)
    ln.set('w', str(int(width_emu)))


def apply_outline_color(element: etree._Element, color_hex: str) -> None:
    """Set outline color on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    ln = _find_or_create_ln(sp_pr)
    solid = ln.find(_ns('a', 'solidFill'))
    if solid is None:
        solid = etree.SubElement(ln, _ns('a', 'solidFill'))
    _set_srgb_color(solid, color_hex)


def apply_outline_dash(element: etree._Element, dash_style: str) -> None:
    """Set outline dash style on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    ln = _find_or_create_ln(sp_pr)
    prstDash = ln.find(_ns('a', 'prstDash'))
    if prstDash is None:
        prstDash = etree.SubElement(ln, _ns('a', 'prstDash'))
    prstDash.set('val', dash_style)


# ---------------------------------------------------------------------------
#  Opacity and gradient stop application
# ---------------------------------------------------------------------------

def apply_opacity(element: etree._Element, opacity_pct: float) -> None:
    """Set opacity on a shape's fill.

    opacity_pct is 0.0–100.0. OOXML alpha is in 1/1000ths of a percent.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    alpha_val = str(int(opacity_pct * 1000))

    # Apply to solidFill
    solid = sp_pr.find(_ns('a', 'solidFill'))
    if solid is not None:
        for color_tag in ('srgbClr', 'schemeClr'):
            color_el = solid.find(_ns('a', color_tag))
            if color_el is not None:
                alpha = color_el.find(_ns('a', 'alpha'))
                if alpha is None:
                    alpha = etree.SubElement(color_el, _ns('a', 'alpha'))
                alpha.set('val', alpha_val)
        return

    # Apply to gradFill stops
    grad = sp_pr.find(_ns('a', 'gradFill'))
    if grad is not None:
        gsLst = grad.find(_ns('a', 'gsLst'))
        if gsLst is not None:
            for gs in gsLst.findall(_ns('a', 'gs')):
                for color_tag in ('srgbClr', 'schemeClr'):
                    color_el = gs.find(_ns('a', color_tag))
                    if color_el is not None:
                        alpha = color_el.find(_ns('a', 'alpha'))
                        if alpha is None:
                            alpha = etree.SubElement(color_el, _ns('a', 'alpha'))
                        alpha.set('val', alpha_val)


def apply_gradient_stops(element: etree._Element, stops: list) -> None:
    """Replace gradient stops on a shape.

    Each stop: {pos: int, color: str, alpha: Optional[float]}.
    Only applies if the shape already has a gradFill.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    grad = sp_pr.find(_ns('a', 'gradFill'))
    if grad is None:
        return

    gsLst = grad.find(_ns('a', 'gsLst'))
    if gsLst is None:
        return

    # Clear existing stops
    for gs in list(gsLst.findall(_ns('a', 'gs'))):
        gsLst.remove(gs)

    # Rebuild from stops list
    for stop in stops:
        gs = etree.SubElement(gsLst, _ns('a', 'gs'))
        gs.set('pos', str(int(stop.get('pos', 0))))
        color_hex = str(stop.get('color', 'FFFFFF')).lstrip('#').upper()
        srgb = etree.SubElement(gs, _ns('a', 'srgbClr'))
        srgb.set('val', color_hex)
        alpha = stop.get('alpha')
        if alpha is not None:
            a_el = etree.SubElement(srgb, _ns('a', 'alpha'))
            a_el.set('val', str(int(float(alpha) * 1000)))


def apply_gradient_angle(element: etree._Element, angle_deg: float) -> None:
    """Set gradient rotation angle on a shape.

    angle_deg is in degrees (0–360). OOXML stores gradient angle in
    60,000ths of a degree on the a:lin element within a:gradFill.
    Only applies if the shape already has a gradFill with a:lin.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    grad = sp_pr.find(_ns('a', 'gradFill'))
    if grad is None:
        return

    lin = grad.find(_ns('a', 'lin'))
    if lin is None:
        return

    lin.set('ang', str(int(angle_deg * 60000)))


# ---------------------------------------------------------------------------
#  Effect application
# ---------------------------------------------------------------------------

def _find_or_create_effect_lst(sp_pr: etree._Element) -> etree._Element:
    """Find or create a:effectLst under spPr."""
    eLst = sp_pr.find(_ns('a', 'effectLst'))
    if eLst is None:
        eLst = etree.SubElement(sp_pr, _ns('a', 'effectLst'))
    return eLst


def apply_shadow_blur(element: etree._Element, blur_rad: int) -> None:
    """Set shadow blur radius on an existing outer shadow.

    Only modifies blurRad on an existing a:outerShdw — does not create
    a shadow from scratch (Rule 9: don't invent properties).
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    eLst = sp_pr.find(_ns('a', 'effectLst'))
    if eLst is None:
        return
    shdw = eLst.find(_ns('a', 'outerShdw'))
    if shdw is None:
        return
    shdw.set('blurRad', str(int(blur_rad)))


def apply_effect_shadow(element: etree._Element, shadow_dict: dict) -> None:
    """Set outer shadow effect on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    eLst = _find_or_create_effect_lst(sp_pr)

    # Remove existing outer shadow
    existing = eLst.find(_ns('a', 'outerShdw'))
    if existing is not None:
        eLst.remove(existing)

    shdw = etree.SubElement(eLst, _ns('a', 'outerShdw'))
    for attr in ('blurRad', 'dist', 'dir', 'algn'):
        if attr in shadow_dict:
            shdw.set(attr, str(shadow_dict[attr]))
    if 'rotWithShape' in shadow_dict:
        shdw.set('rotWithShape', '1' if shadow_dict['rotWithShape'] else '0')
    if 'color' in shadow_dict:
        srgb = etree.SubElement(shdw, _ns('a', 'srgbClr'))
        srgb.set('val', str(shadow_dict['color']).lstrip('#').upper())


def apply_effect_glow(element: etree._Element, glow_dict: dict) -> None:
    """Set glow effect on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    eLst = _find_or_create_effect_lst(sp_pr)

    existing = eLst.find(_ns('a', 'glow'))
    if existing is not None:
        eLst.remove(existing)

    glow = etree.SubElement(eLst, _ns('a', 'glow'))
    if 'rad' in glow_dict:
        glow.set('rad', str(glow_dict['rad']))
    if 'color' in glow_dict:
        srgb = etree.SubElement(glow, _ns('a', 'srgbClr'))
        srgb.set('val', str(glow_dict['color']).lstrip('#').upper())


def apply_effect_reflection(element: etree._Element, ref_dict: dict) -> None:
    """Set reflection effect on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    eLst = _find_or_create_effect_lst(sp_pr)

    existing = eLst.find(_ns('a', 'reflection'))
    if existing is not None:
        eLst.remove(existing)

    refl = etree.SubElement(eLst, _ns('a', 'reflection'))
    for attr in ('blurRad', 'stA', 'endA', 'endPos', 'dist', 'dir', 'algn'):
        if attr in ref_dict:
            refl.set(attr, str(ref_dict[attr]))


def apply_effect_soft_edge(element: etree._Element, se_dict: dict) -> None:
    """Set soft edge effect on a shape."""
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return
    eLst = _find_or_create_effect_lst(sp_pr)

    existing = eLst.find(_ns('a', 'softEdge'))
    if existing is not None:
        eLst.remove(existing)

    se = etree.SubElement(eLst, _ns('a', 'softEdge'))
    if 'rad' in se_dict:
        se.set('rad', str(se_dict['rad']))


# ---------------------------------------------------------------------------
#  Adjustment parameter application
# ---------------------------------------------------------------------------

def apply_adjustment_params(element: etree._Element, adj_dict: dict) -> None:
    """Set adjustment parameters on a preset geometry shape.

    adj_dict maps parameter names to values, e.g. {'adj1': 50000, 'adj2': 25000}.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    prstGeom = sp_pr.find(_ns('a', 'prstGeom'))
    if prstGeom is None:
        return

    avLst = prstGeom.find(_ns('a', 'avLst'))
    if avLst is None:
        return

    for gd in avLst.findall(_ns('a', 'gd')):
        name = gd.get('name', '')
        if name in adj_dict:
            gd.set('fmla', f'val {adj_dict[name]}')


# ---------------------------------------------------------------------------
#  Custom geometry scaling
# ---------------------------------------------------------------------------

def scale_custom_geometry(
    element: etree._Element,
    scale_x: float,
    scale_y: float,
) -> None:
    """Proportionally scale custom geometry path coordinates.

    Rule 8: custom geometry vertices scale proportionally with the
    bounding box. No vertices are added, removed, or repositioned
    beyond proportional scaling.
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    custGeom = sp_pr.find(_ns('a', 'custGeom'))
    if custGeom is None:
        return

    pathLst = custGeom.find(_ns('a', 'pathLst'))
    if pathLst is None:
        return

    for path in pathLst.findall(_ns('a', 'path')):
        # Scale path width/height attributes
        pw = path.get('w')
        ph = path.get('h')
        if pw:
            path.set('w', str(int(float(pw) * scale_x)))
        if ph:
            path.set('h', str(int(float(ph) * scale_y)))

        # Scale all coordinate-bearing child elements
        for child in path:
            _scale_path_point(child, scale_x, scale_y)


# ---------------------------------------------------------------------------
#  R15: 3D effect scaling
# ---------------------------------------------------------------------------

def scale_3d_properties(
    element: etree._Element,
    scale_x: float,
    scale_y: float,
) -> None:
    """Proportionally scale 3D properties when the bounding box changes.

    Rule 8: 3D extrusion depth, bevel dimensions, and contour width
    scale with the shape's bounding box to maintain visual proportions.
    Only modifies numeric dimensions — materials, lighting, camera
    angles, and other non-dimensional 3D properties are preserved
    exactly (Rule 9).
    """
    sp_pr = _find_sp_pr(element)
    if sp_pr is None:
        return

    # Use the average scale factor for uniform 3D scaling
    scale = (abs(scale_x) + abs(scale_y)) / 2.0
    if abs(scale - 1.0) < 0.001:
        return  # No scaling needed

    # a:sp3d — the main 3D shape properties container
    sp3d = sp_pr.find(_ns('a', 'sp3d'))
    if sp3d is None:
        return

    # Scale extrusionH (extrusion depth)
    ext_h = sp3d.get('extrusionH')
    if ext_h is not None:
        try:
            sp3d.set('extrusionH', str(int(float(ext_h) * scale)))
        except ValueError:
            pass

    # Scale contourW (contour/outline width around the 3D shape)
    contour_w = sp3d.get('contourW')
    if contour_w is not None:
        try:
            sp3d.set('contourW', str(int(float(contour_w) * scale)))
        except ValueError:
            pass

    # Scale bevel dimensions (top and bottom)
    for bevel_tag in ('bevelT', 'bevelB'):
        bevel = sp3d.find(_ns('a', bevel_tag))
        if bevel is not None:
            for attr in ('w', 'h'):
                val = bevel.get(attr)
                if val is not None:
                    try:
                        bevel.set(attr, str(int(float(val) * scale)))
                    except ValueError:
                        pass


# ---------------------------------------------------------------------------
#  Internal helpers
# ---------------------------------------------------------------------------

def _find_xfrm(element: etree._Element) -> Optional[etree._Element]:
    """Find the a:xfrm element within a shape or group."""
    # p:sp/p:spPr/a:xfrm
    for pr_tag in ('spPr', 'grpSpPr'):
        pr = element.find(_ns('p', pr_tag))
        if pr is not None:
            xfrm = pr.find(_ns('a', 'xfrm'))
            if xfrm is not None:
                return xfrm
    # Also check direct a:xfrm (for some element types)
    return element.find('.//' + _ns('a', 'xfrm'))


def _find_sp_pr(element: etree._Element) -> Optional[etree._Element]:
    """Find the shape properties element."""
    sp_pr = element.find(_ns('p', 'spPr'))
    if sp_pr is not None:
        return sp_pr
    # For cxnSp
    return element.find(_ns('p', 'spPr'))


def _find_text_body(element: etree._Element) -> Optional[etree._Element]:
    """Find the text body element."""
    txBody = element.find(_ns('p', 'txBody'))
    if txBody is not None:
        return txBody
    # Also check a:txBody
    return element.find('.//' + _ns('a', 'txBody'))


def _set_srgb_color(fill_element: etree._Element, color_hex: str) -> None:
    """Set an sRGB color on a fill element."""
    # Remove existing color children
    for child in list(fill_element):
        fill_element.remove(child)

    # Clean the hex value
    color = color_hex.lstrip('#').upper()
    if len(color) != 6:
        return

    srgb = etree.SubElement(fill_element, _ns('a', 'srgbClr'))
    srgb.set('val', color)


def _scale_path_point(
    element: etree._Element,
    scale_x: float,
    scale_y: float,
) -> None:
    """Scale x/y coordinates on a path command element."""
    # moveTo, lnTo, cubicBezTo points
    for pt in element.findall(_ns('a', 'pt')):
        x = pt.get('x')
        y = pt.get('y')
        if x is not None:
            pt.set('x', str(int(float(x) * scale_x)))
        if y is not None:
            pt.set('y', str(int(float(y) * scale_y)))

    # Direct x/y on the element itself
    x = element.get('x')
    y = element.get('y')
    if x is not None:
        element.set('x', str(int(float(x) * scale_x)))
    if y is not None:
        element.set('y', str(int(float(y) * scale_y)))
