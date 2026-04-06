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

import math


# ---------------------------------------------------------------------------
#  Arc visual bbox computation
# ---------------------------------------------------------------------------

def _arc_visual_bbox(
    x: int, y: int, w: int, h: int,
    adj_params: dict, preset: str,
) -> tuple:
    """Compute a representative bbox at an arc shape's visual center.

    SmartArt arc-based presets (circularArrow, blockArc, pie, chord, arc)
    share the same container bounding box but differ by adjustment params.
    This function computes a small bbox at each arc's visual midpoint so
    spatial pattern detection sees unique positions.

    OOXML angle convention:
    - Units: 60000ths of a degree (e.g., 5400000 = 90 degrees)
    - 0 degrees = 3 o'clock (east)
    - Positive = clockwise

    Args:
        x, y, w, h: Container bounding box in EMU.
        adj_params: Dict of adjustment params. Uses adj3 (start angle)
            and adj4 (arc span) when available.
        preset: Preset geometry name.

    Returns:
        (arc_x, arc_y, arc_w, arc_h) — a small bbox centered at the
        arc's visual midpoint.
    """
    # Extract angles — adj3 = start angle, adj4 = END angle (not sweep)
    start_angle_emu = adj_params.get('adj3', 0)
    end_angle_emu = adj_params.get('adj4', 0)

    # Convert from 60000ths of a degree to degrees
    start_deg = start_angle_emu / 60000.0
    end_deg = end_angle_emu / 60000.0

    # Compute shortest arc between start and end
    sweep_deg = (end_deg - start_deg) % 360
    if sweep_deg > 180:
        sweep_deg = sweep_deg - 360

    # If sweep is negligible, estimate from the preset's typical arc span
    if abs(sweep_deg) < 1.0:
        sweep_deg = 60.0  # reasonable default for 6-stage cycles

    # Arc midpoint angle (OOXML: 0=east, positive=clockwise)
    mid_deg = start_deg + sweep_deg / 2.0
    mid_rad = math.radians(mid_deg)

    # Container center and radii
    cx = x + w / 2.0
    cy = y + h / 2.0
    rx = w / 2.0
    ry = h / 2.0

    # For blockArc/circularArrow, the visual center is between
    # inner and outer radii. adj1 typically controls the outer radius
    # ratio, adj2 controls inner radius. Use ~70% of radius as the
    # midpoint between inner and outer arcs.
    radius_fraction = 0.7
    if 'adj1' in adj_params and 'adj2' in adj_params:
        # adj1 and adj2 are typically in 0-100000 range (percentage * 1000)
        outer_frac = min(adj_params['adj1'] / 100000.0, 1.0)
        inner_frac = min(adj_params['adj2'] / 100000.0, 1.0)
        if outer_frac > 0 and inner_frac > 0:
            radius_fraction = (outer_frac + inner_frac) / 2.0
        elif outer_frac > 0:
            radius_fraction = outer_frac * 0.7

    # Visual center point on the arc
    # OOXML: cos for x (0=east), sin for y (positive=down=clockwise)
    arc_cx = cx + rx * radius_fraction * math.cos(mid_rad)
    arc_cy = cy + ry * radius_fraction * math.sin(mid_rad)

    # Create a small representative bbox (5% of container size)
    rep_w = max(int(w * 0.05), 1)
    rep_h = max(int(h * 0.05), 1)
    arc_x = int(arc_cx - rep_w / 2)
    arc_y = int(arc_cy - rep_h / 2)

    return arc_x, arc_y, rep_w, rep_h


# ---------------------------------------------------------------------------
#  SmartArt genome extraction
# ---------------------------------------------------------------------------

def extract_smartart_genome(
    slide: Any,
    elements: List[ElementRecord],
    theme_map: Optional[Dict[str, str]] = None,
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

    # Scheme color fallbacks for SmartArt shapes — use theme_map first,
    # fall back to Office defaults when theme is unavailable
    _SCHEME_FALLBACKS = {
        'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
        'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
        'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
        'hlink': '0563C1', 'folHlink': '954F72',
        'tx1': '000000', 'tx2': '44546A', 'bg1': 'FFFFFF', 'bg2': 'E7E6E6',
    }

    def _resolve_scheme(val: str) -> Optional[str]:
        """Resolve scheme color name to hex using theme_map or fallback."""
        if theme_map and val in theme_map:
            return theme_map[val]
        return _SCHEME_FALLBACKS.get(val)

    # Build a mapping from diagram relationship to owning graphicFrame bbox.
    # SmartArt internal shapes use diagram-relative coordinates; we need
    # to add the owning graphicFrame's (x, y) offset to convert to slide-space.
    _rel_to_frame_offset: Dict[str, Tuple[int, int]] = {}
    for el in elements:
        meta = el.metadata
        if meta.get('frame_type') == 'smartart':
            # The graphicFrame's slide-space bbox gives us the offset
            _rel_to_frame_offset[id(el)] = (el.bbox.x, el.bbox.y)

    # We need to match each diagramDrawing rel to its graphicFrame.
    # Walk slide rels and find graphicFrame elements that reference diagrams.
    smartart_frames = [el for el in elements
                       if el.metadata.get('frame_type') == 'smartart']
    frame_idx = 0  # Track which SmartArt frame we're processing

    for rel in slide.part.rels.values():
        try:
            if 'diagramDrawing' not in str(getattr(rel, 'reltype', '')):
                continue

            drawing_part = rel.target_part
            tree = etree.fromstring(drawing_part.blob)
            idx_base = len(elements) + len(extra)

            # Get the owning graphicFrame's offset and extent for coordinate
            # conversion. SmartArt diagram drawing may use a different
            # coordinate space than the graphicFrame's slide-space extent.
            frame_off_x, frame_off_y = 0, 0
            frame_ext_cx, frame_ext_cy = 0, 0
            if frame_idx < len(smartart_frames):
                frame = smartart_frames[frame_idx]
                frame_off_x = frame.bbox.x
                frame_off_y = frame.bbox.y
                frame_ext_cx = frame.bbox.cx
                frame_ext_cy = frame.bbox.cy
                frame_idx += 1

            # First pass: collect all raw shape positions to compute
            # the diagram drawing's internal bounding box for scaling.
            raw_shapes = []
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
                rx = int(off.get('x', 0))
                ry = int(off.get('y', 0))
                rw = int(ext.get('cx', 0))
                rh = int(ext.get('cy', 0))
                if rw <= 0 or rh <= 0:
                    continue
                raw_shapes.append((sp, rx, ry, rw, rh))

            if not raw_shapes:
                continue

            # Compute diagram drawing's internal bounding box
            diag_min_x = min(s[1] for s in raw_shapes)
            diag_min_y = min(s[2] for s in raw_shapes)
            diag_max_x = max(s[1] + s[3] for s in raw_shapes)
            diag_max_y = max(s[2] + s[4] for s in raw_shapes)
            diag_w = diag_max_x - diag_min_x
            diag_h = diag_max_y - diag_min_y

            # Scale factor from diagram space to slide space.
            # Use uniform scaling (same factor for both axes) to
            # preserve aspect ratio. Center the shapes within the
            # graphicFrame if the frame is larger in one dimension.
            scale = 1.0
            offset_x_extra = 0
            offset_y_extra = 0
            if frame_ext_cx > 0 and frame_ext_cy > 0 and diag_w > 0 and diag_h > 0:
                sx = frame_ext_cx / diag_w
                sy = frame_ext_cy / diag_h
                scale = min(sx, sy)
                # Center in the larger dimension
                scaled_w = diag_w * scale
                scaled_h = diag_h * scale
                offset_x_extra = int((frame_ext_cx - scaled_w) / 2)
                offset_y_extra = int((frame_ext_cy - scaled_h) / 2)

            for sp, raw_x, raw_y, raw_w, raw_h in raw_shapes:
                xfrm = sp.find(f'{{{DSP}}}spPr/{{{A}}}xfrm')
                if xfrm is None:
                    xfrm = sp.find(f'.//{{{A}}}xfrm')

                # Apply uniform coordinate space scaling + centering
                x = int((raw_x - diag_min_x) * scale) + frame_off_x + offset_x_extra
                y = int((raw_y - diag_min_y) * scale) + frame_off_y + offset_y_extra
                w = int(raw_w * scale)
                h = int(raw_h * scale)
                if w <= 0 or h <= 0:
                    continue

                # Text — preserve paragraph boundaries and runs
                paragraphs = []
                text_runs = []
                for p in sp.iter(f'{{{A}}}p'):
                    p_texts = []
                    for r in p.iter(f'{{{A}}}r'):
                        t_el = r.find(f'{{{A}}}t')
                        if t_el is not None and t_el.text and t_el.text.strip():
                            t_text = t_el.text.strip()
                            p_texts.append(t_text)
                            # Extract run properties
                            rPr = r.find(f'{{{A}}}rPr')
                            run_info: Dict[str, Any] = {'text': t_text}
                            if rPr is not None:
                                sz = rPr.get('sz')
                                if sz:
                                    run_info['font_size_pt'] = int(sz) / 100.0
                                if rPr.get('b') in ('1', 'true'):
                                    run_info['bold'] = True
                                if rPr.get('i') in ('1', 'true'):
                                    run_info['italic'] = True
                                if rPr.get('u') and rPr.get('u') != 'none':
                                    run_info['underline'] = True
                                # Font color
                                sf = rPr.find(f'{{{A}}}solidFill')
                                if sf is not None:
                                    srgb = sf.find(f'{{{A}}}srgbClr')
                                    if srgb is not None:
                                        run_info['color'] = srgb.get('val', '333333')
                                    else:
                                        scm = sf.find(f'{{{A}}}schemeClr')
                                        if scm is not None:
                                            run_info['color'] = _resolve_scheme(
                                                scm.get('val', '')) or '333333'
                                # Font family
                                latin = rPr.find(f'{{{A}}}latin')
                                if latin is not None:
                                    run_info['font_family'] = latin.get('typeface', 'Segoe UI')
                            text_runs.append(run_info)
                    if p_texts:
                        paragraphs.append(' '.join(p_texts))
                    elif text_runs:
                        # Paragraph break — add newline marker to last run
                        text_runs.append({'text': '\n'})
                text = '\n'.join(paragraphs)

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
                            fill_color = _resolve_scheme(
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
                                    fill_color = _resolve_scheme(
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

                # Adjustment params (for arc-based shapes)
                adj_params = {}
                if prst is not None:
                    for gd in prst.findall(f'{{{A}}}avLst/{{{A}}}gd'):
                        adj_name = gd.get('name', '')
                        adj_fmla = gd.get('fmla', '')
                        if adj_fmla.startswith('val '):
                            try:
                                adj_params[adj_name] = int(
                                    adj_fmla.split()[1])
                            except (ValueError, IndexError):
                                pass

                # Rotation
                rot = int(xfrm.get('rot', 0)) / 60000.0
                flip_h = xfrm.get('flipH', '0') in ('1', 'true')
                flip_v = xfrm.get('flipV', '0') in ('1', 'true')

                # For arc-based presets (circularArrow, blockArc, pie,
                # chord), multiple shapes share the same container bbox
                # but differ by adjustment params (arc start angle).
                # Compute a representative bbox at the arc's visual
                # center so each shape gets a unique position for
                # spatial pattern detection.
                arc_x, arc_y, arc_w, arc_h = x, y, w, h
                if (preset in ('circularArrow', 'blockArc', 'pie',
                                'chord', 'arc')
                        and 'adj3' in adj_params):
                    arc_x, arc_y, arc_w, arc_h = _arc_visual_bbox(
                        x, y, w, h, adj_params, preset)

                idx = idx_base + len(extra)
                extra.append(ElementRecord(
                    index=idx,
                    bbox=BBox(x=arc_x, y=arc_y, cx=arc_w, cy=arc_h),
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
                        'text_runs': text_runs if text_runs else [],
                        'fill_color': fill_color,
                        'fill_type': fill_type,
                        'path_signature': '',
                        'smartart': True,
                        'adjustment_params': adj_params,
                        'container_bbox': (x, y, w, h),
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
    theme_map: Optional[Dict[str, str]] = None,
) -> Tuple[List[ElementRecord], str, List[ElementRecord]]:
    """Build the complete genome for a slide.

    Calls flatten_elements(), extract_smartart_genome(), and build_genome_text()
    in sequence.

    Args:
        sp_tree: The p:spTree lxml element.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.
        slide: python-pptx slide object (for SmartArt extraction). Optional.
        theme_map: Optional scheme color -> hex mapping from the PPTX theme.

    Returns:
        (elements, genome_text, smartart_extra) where elements is the flat
        element list and smartart_extra contains additional SmartArt
        ElementRecords (indices starting after elements).
    """
    elements = flatten_elements(sp_tree, slide_w, slide_h, theme_map)
    smartart_extra = extract_smartart_genome(
        slide, elements, theme_map) if slide else []
    genome_text = build_genome_text(elements, slide_w, slide_h, smartart_extra)
    return elements, genome_text, smartart_extra
