"""Genome builder — element inventory for vision-enriched detection.

Extracts a complete element inventory (positions, shapes, text, fills,
SmartArt internals) and formats it as a text block for the vision prompt.
Vision receives this genome alongside the slide image, enabling it to
reference elements by index rather than approximate bounding boxes.

Each element line includes classification-critical signals:
- Tag type (sp, pic, cxnSp, graphicFrame)
- Position, size, rotation, flip
- Relative area (% of slide) — distinguishes titles from icons
- Preset geometry and custom geometry flag
- Fill type (solid/gradient/none/image) and fill color
- Outline presence
- Text content with font size and bold flag
- Connector start/end shape references (cxnSp)
- Frame subtype (table/chart/smartart)

Public API:
    build_genome_text(elements, slide_w, slide_h, smartart_extra)
    extract_smartart_genome(slide, elements)
    build_genome_for_slide(sp_tree, slide_w, slide_h, slide)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .types import BBox, ElementRecord
from .flatten import flatten_elements, NS


# ---------------------------------------------------------------------------
#  SmartArt genome extraction
# ---------------------------------------------------------------------------

def extract_smartart_genome(
    slide: Any,
    elements: List[ElementRecord],
) -> List[ElementRecord]:
    """Extract SmartArt internal shapes as first-class ElementRecords.

    Walks slide.part.rels for diagramDrawing relationships. Parses dsp:sp
    shapes and creates ElementRecord objects with full metadata — position,
    size, preset geometry, text content, fill colors (including scheme colors).

    These records are appended to the flat element list so the rest of the
    pipeline (stages, companions, SVG rendering) can use them identically
    to normal slide elements.

    Args:
        slide: python-pptx slide object (has .part.rels).
        elements: Already-flattened elements (for index offset).

    Returns:
        List of ElementRecord for SmartArt internal shapes.
    """
    extra: List[ElementRecord] = []
    if slide is None:
        return extra

    try:
        from lxml import etree
    except ImportError:
        return extra

    DSP = 'http://schemas.microsoft.com/office/drawing/2008/diagram'
    A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    # Scheme color fallbacks for SmartArt shapes
    _SCHEME_DEFAULTS = {
        'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
        'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
        'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
        'hlink': '0563C1', 'folHlink': '954F72',
        'tx1': '000000', 'tx2': '44546A', 'bg1': 'FFFFFF', 'bg2': 'E7E6E6',
    }

    for rel in slide.part.rels.values():
        try:
            if 'diagramDrawing' not in str(getattr(rel, 'reltype', '')):
                continue

            drawing_part = rel.target_part
            tree = etree.fromstring(drawing_part.blob)
            idx_base = len(elements) + len(extra)

            for sp in tree.iter(f'{{{DSP}}}sp'):
                xfrm = sp.find(f'{{{DSP}}}spPr/{{{A}}}xfrm')
                if xfrm is None:
                    xfrm = sp.find(f'.//{{{A}}}xfrm')
                if xfrm is None:
                    continue

                off = xfrm.find(f'{{{A}}}off')
                ext = xfrm.find(f'{{{A}}}ext')
                if off is None or ext is None:
                    continue

                x = int(off.get('x', 0))
                y = int(off.get('y', 0))
                w = int(ext.get('cx', 0))
                h = int(ext.get('cy', 0))
                if w <= 0 or h <= 0:
                    continue

                # Text
                texts = []
                for t in sp.iter(f'{{{A}}}t'):
                    if t.text:
                        texts.append(t.text.strip())
                text = ' '.join(texts)

                # Fill color — check srgbClr, then schemeClr
                fill_color = None
                fill_type = 'unknown'
                solid = sp.find(f'.//{{{A}}}solidFill')
                if solid is not None:
                    fill_type = 'solid'
                    srgb = solid.find(f'{{{A}}}srgbClr')
                    if srgb is not None:
                        fill_color = srgb.get('val', '').upper()
                    else:
                        scheme = solid.find(f'{{{A}}}schemeClr')
                        if scheme is not None:
                            fill_color = _SCHEME_DEFAULTS.get(
                                scheme.get('val', ''))

                grad = sp.find(f'.//{{{A}}}gradFill')
                if grad is not None and fill_type == 'unknown':
                    fill_type = 'gradient'
                    gs_lst = grad.find(f'{{{A}}}gsLst')
                    if gs_lst is not None:
                        stops = list(gs_lst)
                        if stops:
                            srgb = stops[0].find(f'{{{A}}}srgbClr')
                            if srgb is not None:
                                fill_color = srgb.get('val', '').upper()
                            else:
                                scheme = stops[0].find(f'{{{A}}}schemeClr')
                                if scheme is not None:
                                    fill_color = _SCHEME_DEFAULTS.get(
                                        scheme.get('val', ''))

                no_fill = sp.find(f'.//{{{A}}}noFill')
                if no_fill is not None and fill_type == 'unknown':
                    fill_type = 'none'

                # Preset geom
                prst = sp.find(f'.//{{{A}}}prstGeom')
                preset = prst.get('prst', '') if prst is not None else ''

                # Custom geom
                cust_geom = sp.find(f'.//{{{A}}}custGeom')
                has_custgeom = cust_geom is not None

                # Name
                cnv = sp.find(f'{{{DSP}}}nvSpPr/{{{DSP}}}cNvPr')
                name = cnv.get('name', '') if cnv is not None else ''
                shape_id = int(cnv.get('id', 0)) if cnv is not None else 0

                # Rotation
                rot = int(xfrm.get('rot', 0)) / 60000.0
                flip_h = xfrm.get('flipH', '0') in ('1', 'true')
                flip_v = xfrm.get('flipV', '0') in ('1', 'true')

                idx = idx_base + len(extra)
                extra.append(ElementRecord(
                    index=idx,
                    bbox=BBox(x=x, y=y, cx=w, cy=h),
                    rotation=rot,
                    flip_h=flip_h,
                    flip_v=flip_v,
                    xml_element=sp,
                    tag='dsp:sp',
                    group_chain=[],
                    metadata={
                        'name': name,
                        'shape_id': shape_id,
                        'preset_geom': preset,
                        'has_custgeom': has_custgeom,
                        'has_text': bool(text),
                        'text_content': text,
                        'fill_color': fill_color,
                        'fill_type': fill_type,
                        'path_signature': '',
                        'smartart': True,
                    },
                ))
        except Exception:
            continue

    return extra


# ---------------------------------------------------------------------------
#  Genome text builder
# ---------------------------------------------------------------------------

def _extract_font_info(xml_el: Any) -> Optional[str]:
    """Extract dominant font size and bold flag from an element's text runs.

    Returns a compact string like "14pt bold" or "10pt" or None.
    """
    A = NS['a']
    sizes = []
    has_bold = False

    for rpr in xml_el.iter(f'{{{A}}}rPr'):
        sz = rpr.get('sz')
        if sz:
            try:
                sizes.append(int(sz) / 100)  # hundredths of a point → pt
            except ValueError:
                pass
        if rpr.get('b') in ('1', 'true'):
            has_bold = True

    if not sizes:
        return None

    # Use the most common font size (dominant)
    dominant = max(set(sizes), key=sizes.count)
    result = f'{dominant:.0f}pt'
    if has_bold:
        result += ' bold'
    return result


def _has_outline(xml_el: Any) -> bool:
    """Check whether the element has a visible outline/border."""
    A_ns = NS['a']
    P_ns = NS['p']

    for ns in (P_ns, A_ns):
        sp_pr = xml_el.find(f'{{{ns}}}spPr')
        if sp_pr is None:
            continue
        ln = sp_pr.find(f'{{{A_ns}}}ln')
        if ln is None:
            continue
        # Has a line element — check it's not explicitly noFill
        no_fill = ln.find(f'{{{A_ns}}}noFill')
        if no_fill is not None:
            return False
        # Has solid fill or no noFill → it has an outline
        w = ln.get('w')
        if w and int(w) > 0:
            return True
        # Default line width is nonzero
        return True

    return False


def build_genome_text(
    elements: List[ElementRecord],
    slide_w: int,
    slide_h: int,
    smartart_extra: Optional[List[ElementRecord]] = None,
) -> str:
    """Build the element genome inventory as text for the vision prompt.

    For each element emits a rich line with classification-critical signals:
    - Tag, position, size, rotation, flips
    - Area as % of slide (importance/scale indicator)
    - Preset geometry and custom geometry flag
    - Fill type and color
    - Outline presence
    - Text content with font size and bold
    - Connector references (cxnSp)
    - Frame subtype (graphicFrame)

    Args:
        elements: Flattened ElementRecord list from flatten_elements().
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        smartart_extra: Additional SmartArt ElementRecords from extract_smartart_genome().

    Returns:
        Multi-line text block — the genome for the vision prompt.
    """
    slide_area = float(slide_w) * float(slide_h) if slide_w > 0 and slide_h > 0 else 1.0

    lines = [f'Slide: {slide_w}x{slide_h} EMU\n']
    lines.append('ELEMENT INVENTORY:')

    for el in elements:
        b = el.bbox
        meta = el.metadata
        tag = el.tag

        # --- Core geometry ---
        rot_str = f' rot={el.rotation:.1f}' if abs(el.rotation) > 0.5 else ''
        flip_str = ''
        if el.flip_h:
            flip_str += ' flipH'
        if el.flip_v:
            flip_str += ' flipV'

        # Relative area (% of slide)
        area_pct = b.area / slide_area * 100

        line = (f'  [{el.index}] {tag} @ ({b.x},{b.y}) {b.cx}x{b.cy}'
                f' area={area_pct:.1f}%{rot_str}{flip_str}')

        # --- Shape definition ---
        preset = meta.get('preset_geom', '')
        if preset:
            line += f' preset={preset}'
        if meta.get('has_custgeom'):
            line += ' custGeom'

        # --- Fill type and color ---
        fill_type = meta.get('fill_type', '')
        fill_color = meta.get('fill_color', '')
        if fill_type and fill_type != 'unknown':
            line += f' fill_type={fill_type}'
        if fill_color:
            line += f' fill=#{fill_color}'

        # --- Outline ---
        if _has_outline(el.xml_element):
            line += ' outlined'

        # --- Text content with font info ---
        text = meta.get('text_content', '')
        if text:
            line += f' text="{text[:60]}"'
            font_info = _extract_font_info(el.xml_element)
            if font_info:
                line += f' font={font_info}'

        # --- Connector references (cxnSp) ---
        if tag == 'cxnSp':
            start_id = meta.get('cxn_start_id')
            end_id = meta.get('cxn_end_id')
            if start_id is not None or end_id is not None:
                line += f' connects={start_id}->{end_id}'

        # --- graphicFrame subtype ---
        if meta.get('frame_type'):
            line += f' frame={meta["frame_type"]}'

        # --- Group children count ---
        if meta.get('child_total', 0) > 0:
            line += f' children={meta["child_total"]}'

        # --- Size hint for vision ---
        if area_pct < 0.1:
            line += ' [tiny]'
        elif area_pct > 10:
            line += ' [large]'

        lines.append(line)

    if smartart_extra:
        lines.append('\nSMARTART INTERNAL SHAPES:')
        for sa in smartart_extra:
            b = sa.bbox
            meta = sa.metadata
            sa_area_pct = b.area / slide_area * 100

            rot_str = f' rot={sa.rotation:.1f}' if abs(sa.rotation) > 0.5 else ''
            flip_str = ''
            if sa.flip_h:
                flip_str += ' flipH'
            if sa.flip_v:
                flip_str += ' flipV'

            line = (f'  [{sa.index}] dsp:sp @ ({b.x},{b.y}) '
                    f'{b.cx}x{b.cy} area={sa_area_pct:.1f}%{rot_str}{flip_str}')

            preset = meta.get('preset_geom', '')
            if preset:
                line += f' preset={preset}'
            if meta.get('has_custgeom'):
                line += ' custGeom'

            fill_type = meta.get('fill_type', '')
            fill_color = meta.get('fill_color', '')
            if fill_type and fill_type != 'unknown':
                line += f' fill_type={fill_type}'
            if fill_color:
                line += f' fill=#{fill_color}'

            text = meta.get('text_content', '')
            if text:
                line += f' text="{text[:60]}"'

            if sa_area_pct < 0.1:
                line += ' [tiny]'
            elif sa_area_pct > 10:
                line += ' [large]'
            lines.append(line)

    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  Convenience: full genome for a slide
# ---------------------------------------------------------------------------

def build_genome_for_slide(
    sp_tree: Any,
    slide_w: int,
    slide_h: int,
    slide: Any = None,
) -> Tuple[List[ElementRecord], str, List[ElementRecord]]:
    """Build the complete genome for a slide.

    Calls flatten_elements(), extract_smartart_genome(), and build_genome_text()
    in sequence.

    Args:
        sp_tree: The p:spTree lxml element.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        slide: python-pptx slide object (for SmartArt extraction). Optional.

    Returns:
        (elements, genome_text, smartart_extra) where elements is the flat
        element list and smartart_extra contains additional SmartArt
        ElementRecords (indices starting after elements).
    """
    elements = flatten_elements(sp_tree, slide_w, slide_h)
    smartart_extra = extract_smartart_genome(slide, elements) if slide else []
    genome_text = build_genome_text(elements, slide_w, slide_h, smartart_extra)
    return elements, genome_text, smartart_extra
