"""Generate a rich SVG visualization from genome+nesting vision result.

Combines:
  - Actual PPTX shape geometry (preset shapes, custom freeform paths)
  - Original fill colors extracted from XML
  - Rotation and flip transforms
  - Vision-derived role overlays per element (stage/companion/connector/fixed)
  - Pattern boundary envelopes with nesting indicators
  - Per-pattern axis visualization (linear regression, radial spokes, grid lines)
  - Element index badges with purpose labels
  - Info panel: creator intent, message flow, pattern hierarchy, role counts

Usage:
    python scripts/gen_genome_svg.py <pptx_path> [output.svg]

If output path is omitted, writes to <pptx_stem>_genome_fused.svg.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

# ---------------------------------------------------------------------------
#  Bootstrap: add project root to path so detect/ is importable
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from detect.flatten import flatten_elements
from detect.render_svg import (
    _extract_fill_color, _extract_outline, _extract_text,
    _custgeom_to_svg_path, _preset_to_svg, _get_shape_svg,
    _STAGE_COLORS, _ROLE_STYLES, _AXIS_COLOR, _AXIS_OPACITY,
)
from detect.types import BBox, ElementRecord
from detect.vision_providers import analyze_with_fallback

# ---------------------------------------------------------------------------
#  Constants
# ---------------------------------------------------------------------------

_PATTERN_PALETTE = [
    '#4A90D9', '#E8744F', '#6DBE45', '#C75ACD', '#E6B333', '#45B7D1',
]
_COMPANION_COLOR = '#6BC5A0'
_CONNECTOR_COLOR = '#F5A623'
_FIXED_COLOR = '#888888'


# ---------------------------------------------------------------------------
#  PPTX helpers
# ---------------------------------------------------------------------------

def _open_pptx_slide(pptx_path: str, slide_num: int = 1):
    """Open a PPTX and return (spTree, slide_w, slide_h, slide_part)."""
    from pptx import Presentation
    prs = Presentation(pptx_path)
    slide = prs.slides[slide_num - 1]
    sp_tree = slide._element.find(
        '{http://schemas.openxmlformats.org/presentationml/2006/main}cSld/'
        '{http://schemas.openxmlformats.org/presentationml/2006/main}spTree')
    slide_w = prs.slide_width
    slide_h = prs.slide_height
    return sp_tree, slide_w, slide_h, slide


def _pptx_to_image(pptx_path: str, slide_num: int = 1) -> Optional[bytes]:
    """Render a PPTX slide to PNG bytes."""
    try:
        from detect.vision import pptx_slide_to_image
        return pptx_slide_to_image(pptx_path, slide_num - 1)
    except Exception as exc:
        print(f'  Image render failed: {exc}')
        return None


# ---------------------------------------------------------------------------
#  SmartArt genome extraction (diagrams/data1.xml + drawing1.xml)
# ---------------------------------------------------------------------------

def _extract_smartart_genome(slide, elements: List[ElementRecord]) -> List[dict]:
    """Extract SmartArt internal shapes from diagram parts.

    Returns a list of dicts with {index, x, y, w, h, text, preset, fill, name}
    for shapes inside SmartArt that aren't in the flat element list.
    """
    extra = []
    try:
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from lxml import etree
    except ImportError:
        return extra

    DSP = 'http://schemas.microsoft.com/office/drawing/2008/diagram'
    A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    # Find graphicFrame elements that are SmartArt
    for rel in slide.part.rels.values():
        try:
            if 'diagramDrawing' in str(getattr(rel, 'reltype', '')):
                drawing_part = rel.target_part
                tree = etree.fromstring(drawing_part.blob)
                idx_base = len(elements) + len(extra)

                for sp in tree.iter(f'{{{DSP}}}sp'):
                    # Extract transform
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

                    # Fill color
                    fill = None
                    srgb = sp.find(f'.//{{{A}}}solidFill/{{{A}}}srgbClr')
                    if srgb is not None:
                        fill = f'#{srgb.get("val", "888888")}'

                    # Preset geom
                    prst = sp.find(f'.//{{{A}}}prstGeom')
                    preset = prst.get('prst', '') if prst is not None else ''

                    # Name
                    cnv = sp.find(f'{{{DSP}}}nvSpPr/{{{DSP}}}cNvPr')
                    name = cnv.get('name', '') if cnv is not None else ''

                    extra.append({
                        'index': idx_base + len(extra),
                        'x': x, 'y': y, 'w': w, 'h': h,
                        'text': text, 'preset': preset,
                        'fill': fill, 'name': name,
                    })
        except Exception:
            continue

    return extra


# ---------------------------------------------------------------------------
#  Genome text for vision prompt
# ---------------------------------------------------------------------------

def _build_genome_text(elements: List[ElementRecord],
                       smartart_extra: List[dict],
                       slide_w: int, slide_h: int) -> str:
    """Build the element genome inventory as text for the vision prompt."""
    lines = [f'Slide: {slide_w}x{slide_h} EMU\n']
    lines.append('ELEMENT INVENTORY:')

    for el in elements:
        b = el.bbox
        meta = el.metadata
        rot_str = f' rot={el.rotation:.1f}' if abs(el.rotation) > 0.5 else ''
        flip_str = ''
        if el.flip_h:
            flip_str += ' flipH'
        if el.flip_v:
            flip_str += ' flipV'
        preset = meta.get('preset_geom', '')
        text = meta.get('text_content', '')
        fill = meta.get('fill_color', '')
        tag = el.tag

        line = (f'  [{el.index}] {tag} @ ({b.x},{b.y}) {b.cx}x{b.cy}'
                f'{rot_str}{flip_str}')
        if preset:
            line += f' preset={preset}'
        if fill:
            line += f' fill=#{fill}'
        if text:
            line += f' text="{text[:60]}"'
        if meta.get('has_custgeom'):
            line += ' custGeom'
        if meta.get('child_total', 0) > 0:
            line += f' children={meta["child_total"]}'
        if meta.get('frame_type'):
            line += f' frame={meta["frame_type"]}'
        lines.append(line)

    if smartart_extra:
        lines.append('\nSMARTART INTERNAL SHAPES:')
        for sa in smartart_extra:
            line = (f'  [{sa["index"]}] dsp:sp @ ({sa["x"]},{sa["y"]}) '
                    f'{sa["w"]}x{sa["h"]}')
            if sa['preset']:
                line += f' preset={sa["preset"]}'
            if sa['fill']:
                line += f' fill={sa["fill"]}'
            if sa['text']:
                line += f' text="{sa["text"][:60]}"'
            lines.append(line)

    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  Vision call: genome-enriched nesting analysis
# ---------------------------------------------------------------------------

_NESTING_SCHEMA = {
    'type': 'object',
    'properties': {
        'creator_intent': {'type': 'string',
                           'description': 'What is the creator trying to communicate?'},
        'slide_message': {'type': 'string',
                          'description': 'The message flow in one sentence'},
        'confidence': {'type': 'integer',
                       'description': '1-100 confidence in the analysis'},
        'patterns': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'name': {'type': 'string',
                             'description': 'Descriptive name for this pattern'},
                    'type': {'type': 'string',
                             'description': 'linear_horizontal, linear_vertical, '
                                            'radial, grid, freeform'},
                    'stage_count': {'type': 'integer'},
                    'nested_inside': {
                        'type': 'string',
                        'description': 'Pattern name and stage number this is '
                                       'nested inside, or "top-level"'},
                    'reading_order': {
                        'type': 'array', 'items': {'type': 'integer'},
                        'description': 'Stage numbers in creator intended reading order'},
                    'stages': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'stage_n': {'type': 'integer'},
                                'element_indices': {
                                    'type': 'array', 'items': {'type': 'integer'},
                                    'description': 'Element indices from the genome '
                                                   'that form this stage'},
                                'label': {'type': 'string'},
                            },
                            'required': ['stage_n', 'element_indices', 'label'],
                        },
                    },
                },
                'required': ['name', 'type', 'stage_count', 'stages', 'nested_inside'],
            },
        },
        'element_roles': {
            'type': 'object',
            'additionalProperties': {
                'type': 'object',
                'properties': {
                    'role': {'type': 'string',
                             'description': 'stage, companion, connector, or fixed'},
                    'pattern': {'type': 'string',
                                'description': 'Which pattern this belongs to'},
                    'stage_n': {'type': 'integer',
                                'description': 'Stage number (for stage/companion)'},
                    'purpose': {'type': 'string',
                                'description': 'Brief description of element purpose'},
                },
                'required': ['role', 'purpose'],
            },
        },
    },
    'required': ['creator_intent', 'slide_message', 'confidence',
                 'patterns', 'element_roles'],
}


def _build_nesting_prompt(genome_text: str) -> str:
    return f"""Look at this PowerPoint slide image. Here is the complete element genome:

{genome_text}

QUESTION 1 — PATTERN NESTING:
How many distinct infographic patterns exist on this slide? How are they nested?
A pattern is a set of visually similar elements arranged in a recognizable spatial layout.
One pattern can be NESTED INSIDE a stage of another pattern.
List each pattern with its type, stage count, and which elements form its stages.

QUESTION 2 — ELEMENT MAPPING:
For each numbered element, assign its role relative to the patterns you identified:
  - "stage" — which pattern and stage number
  - "companion" — anchored to which pattern's stage (and purpose)
  - "connector" — between which stages of which pattern
  - "fixed" — global/decorative, not part of any pattern

QUESTION 3 — READING ORDER:
For each pattern, list its stages in the creator's intended reading order."""


def _call_vision(image_bytes: bytes, genome_text: str) -> dict:
    """Call vision with genome-enriched nesting prompt."""
    prompt = _build_nesting_prompt(genome_text)
    result, provider = analyze_with_fallback(
        image_bytes, _NESTING_SCHEMA, prompt)
    result['_provider'] = provider
    return result


# ---------------------------------------------------------------------------
#  SVG rendering: genome-enriched rich visualization
# ---------------------------------------------------------------------------

def _render_genome_svg(
    elements: List[ElementRecord],
    smartart_extra: List[dict],
    vision: dict,
    slide_w: int, slide_h: int,
    pptx_name: str = '',
    slide_image_bytes: Optional[bytes] = None,
) -> str:
    """Render a rich SVG from genome-enriched vision detection result.

    Layers:
      0. Actual slide image (rendered PNG embedded as base64)
      1. Element bounding boxes with role-colored overlays
      2. Element index badges + purpose labels
      3. Pattern boundary envelopes with nesting indicators
      4. Per-pattern axis visualization (linear, radial, grid)
      5. Companion anchor lines
      6. Info panel (intent, message, patterns, roles, element map)

    The slide image provides the real visual fidelity — actual shapes,
    rotations, fills, gradients, images, SmartArt, 3D effects — everything
    PowerPoint renders. The overlays annotate what was detected.
    """
    import base64

    # Scale
    scale = 1400.0 / slide_w if slide_w > 0 else 0.0001
    sw = int(slide_w * scale)
    sh = int(slide_h * scale)

    # Fonts
    font_sm = max(8, int(sh * 0.013))
    font_xs = max(7, int(sh * 0.010))
    font_lg = max(11, int(sh * 0.018))
    stroke_role = max(2, round(sw * 0.002))

    # Build role map from vision result
    patterns = vision.get('patterns', [])
    elem_roles = vision.get('element_roles', {})
    confidence = vision.get('confidence', 0)
    provider = vision.get('_provider', 'unknown')

    # Pattern index → color
    pat_colors = {}
    for i, pat in enumerate(patterns):
        pat_colors[pat['name']] = _PATTERN_PALETTE[i % len(_PATTERN_PALETTE)]

    # Element → (role, color, label, purpose)
    role_map: Dict[int, Tuple[str, str, str, str]] = {}
    for idx_str, info in elem_roles.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        role = info.get('role', 'fixed')
        purpose = info.get('purpose', '')
        pat_name = info.get('pattern', '')
        stage_n = info.get('stage_n', 0)

        if role == 'stage':
            color = pat_colors.get(pat_name, _FIXED_COLOR)
            # Find pattern index for label prefix
            pi = next((i for i, p in enumerate(patterns)
                       if p['name'] == pat_name), 0)
            label = f'P{pi+1}:S{stage_n}'
        elif role == 'companion':
            color = _COMPANION_COLOR
            pi = next((i for i, p in enumerate(patterns)
                       if p['name'] == pat_name), 0)
            label = f'P{pi+1}:C'
        elif role == 'connector':
            color = _CONNECTOR_COLOR
            label = 'X'
        else:
            color = _FIXED_COLOR
            label = 'F'

        role_map[idx] = (role, color, label, purpose)

    # Info panel height
    n_elements = len(elements) + len(smartart_extra)
    elem_rows = math.ceil(n_elements / 5)
    info_h = 120 + elem_rows * 14 + 30

    # SVG header
    total_h = sh + info_h
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{sw}" height="{total_h}" '
        f'viewBox="0 0 {sw} {total_h}" '
        f'font-family="Segoe UI, Arial, sans-serif">',
    ]

    # Defs for markers
    parts.append('<defs>')
    parts.append(
        '<marker id="arrowRed" markerWidth="10" markerHeight="7" '
        'refX="10" refY="3.5" orient="auto" markerUnits="strokeWidth">'
        f'<polygon points="0,0 10,3.5 0,7" fill="{_AXIS_COLOR}"/>'
        '</marker>')
    for i, pat in enumerate(patterns):
        c = pat_colors.get(pat['name'], _FIXED_COLOR)
        parts.append(
            f'<marker id="nestArrow{i}" markerWidth="8" markerHeight="6" '
            f'refX="8" refY="3" orient="auto" markerUnits="strokeWidth">'
            f'<polygon points="0,0 8,3 0,6" fill="{c}"/>'
            '</marker>')
    parts.append('</defs>')

    # Title bar
    parts.append(f'<rect width="{sw}" height="30" fill="#2C3E50"/>')
    parts.append(
        f'<text x="10" y="21" font-size="{font_lg}" fill="white" '
        f'font-weight="bold">Genome-Enriched Vision Detection'
        f'{" \u2014 " + xml_escape(pptx_name) if pptx_name else ""}</text>')
    parts.append(
        f'<text x="{sw-10}" y="21" font-size="{font_sm}" '
        f'fill="#95A5A6" text-anchor="end">'
        f'Confidence: {confidence}% | Provider: {xml_escape(provider)}</text>')

    # Slide area background (offset by title bar)
    ty_off = 30  # title bar offset
    parts.append(
        f'<rect x="0" y="{ty_off}" width="{sw}" height="{sh}" '
        f'fill="#F8F9FA" stroke="#DEE2E6" stroke-width="1"/>')

    # === Layer 0: Actual slide image as background ===
    # This is the REAL visual — all shapes, rotations, fills, gradients,
    # images, SmartArt, 3D effects as PowerPoint renders them.
    if slide_image_bytes:
        parts.append('<!-- Layer 0: Rendered slide image -->')
        b64 = base64.b64encode(slide_image_bytes).decode('ascii')
        parts.append(
            f'<image x="0" y="{ty_off}" width="{sw}" height="{sh}" '
            f'href="data:image/png;base64,{b64}" '
            f'preserveAspectRatio="xMidYMid meet"/>')

    # === Layer 1: Role overlay strokes on bounding boxes ===
    # Semi-transparent colored overlays show what was detected on top
    # of the real slide image.
    parts.append('<!-- Layer 1: Detection role overlays -->')
    for el in elements:
        idx = el.index
        if idx not in role_map:
            # Unassigned elements get a light grey dashed outline
            svg_shape = _get_shape_svg_offset(el, scale, ty_off)
            if svg_shape:
                style_str = ('fill:none;stroke:#999;stroke-width:1;'
                             'stroke-dasharray:2,3;opacity:0.3')
                parts.append(svg_shape.replace('{style}', f'style="{style_str}"'))
            continue

        role, color, label, purpose = role_map[idx]
        style_def = _ROLE_STYLES.get(role, _ROLE_STYLES['fixed'])
        sw_el = stroke_role * style_def['stroke_width_mult']
        fill_op = style_def['fill_opacity'] * 0.6  # reduce opacity over image
        dash = style_def['stroke_dash']

        svg_shape = _get_shape_svg_offset(el, scale, ty_off)
        if svg_shape:
            style_str = (f'fill:{color};fill-opacity:{fill_op};'
                         f'stroke:{color};stroke-width:{sw_el:.1f}')
            if dash:
                style_str += f';stroke-dasharray:{dash}'
            parts.append(svg_shape.replace('{style}', f'style="{style_str}"'))

    # SmartArt overlays
    for sa in smartart_extra:
        idx = sa['index']
        if idx not in role_map:
            continue
        role, color, label, purpose = role_map[idx]
        style_def = _ROLE_STYLES.get(role, _ROLE_STYLES['fixed'])
        sw_el = stroke_role * style_def['stroke_width_mult']
        fill_op = style_def['fill_opacity'] * 0.6
        dash = style_def['stroke_dash']
        x = sa['x'] * scale
        y = sa['y'] * scale + ty_off
        w = sa['w'] * scale
        h = sa['h'] * scale
        style_str = (f'fill:{color};fill-opacity:{fill_op};'
                     f'stroke:{color};stroke-width:{sw_el:.1f}')
        if dash:
            style_str += f';stroke-dasharray:{dash}'
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" '
            f'width="{w:.1f}" height="{h:.1f}" style="{style_str}"/>')

    # === Layer 3: Element index badges + purpose ===
    parts.append('<!-- Layer 3: Element badges -->')
    all_positions = {}  # idx -> (x, y, w, h) in SVG space

    for el in elements:
        x = el.bbox.x * scale
        y = el.bbox.y * scale + ty_off
        w = el.bbox.cx * scale
        h = el.bbox.cy * scale
        all_positions[el.index] = (x, y, w, h)

    for sa in smartart_extra:
        x = sa['x'] * scale
        y = sa['y'] * scale + ty_off
        w = sa['w'] * scale
        h = sa['h'] * scale
        all_positions[sa['index']] = (x, y, w, h)

    for idx in sorted(all_positions.keys()):
        x, y, w, h = all_positions[idx]
        if idx in role_map:
            role, color, label, purpose = role_map[idx]
        else:
            color, label, purpose = _FIXED_COLOR, '?', ''

        # Index badge
        badge_text = str(idx)
        badge_w = max(14, len(badge_text) * 7 + 4)
        parts.append(
            f'<rect x="{x+1:.1f}" y="{y+1:.1f}" '
            f'width="{badge_w}" height="12" '
            f'fill="{color}" rx="2" opacity="0.9"/>')
        parts.append(
            f'<text x="{x+3:.1f}" y="{y+10:.1f}" '
            f'font-size="{font_xs}" fill="white" font-weight="bold">'
            f'{badge_text}</text>')

        # Purpose text (if shape wide enough)
        if w > 60 and purpose:
            purpose_short = purpose[:30] + '\u2026' if len(purpose) > 30 else purpose
            parts.append(
                f'<text x="{x+badge_w+4:.1f}" y="{y+10:.1f}" '
                f'font-size="{font_xs-1}" fill="#333" opacity="0.7">'
                f'{xml_escape(purpose_short)}</text>')

    # === Layer 4: Pattern boundary envelopes ===
    parts.append('<!-- Layer 4: Pattern boundaries -->')
    pattern_envelopes = {}  # pattern name -> (min_x, min_y, max_x, max_y)

    for pi, pat in enumerate(patterns):
        color = pat_colors.get(pat['name'], _FIXED_COLOR)
        # Compute envelope from all stage element positions
        all_x, all_y, all_r, all_b = [], [], [], []
        for stage in pat.get('stages', []):
            for ei in stage.get('element_indices', []):
                if ei in all_positions:
                    x, y, w, h = all_positions[ei]
                    all_x.append(x)
                    all_y.append(y)
                    all_r.append(x + w)
                    all_b.append(y + h)

        if not all_x:
            continue

        pad = 12
        ex = min(all_x) - pad
        ey = min(all_y) - pad
        ew = max(all_r) - ex + pad
        eh = max(all_b) - ey + pad
        pattern_envelopes[pat['name']] = (ex, ey, ew, eh)

        # Boundary rect
        parts.append(
            f'<rect x="{ex:.1f}" y="{ey:.1f}" '
            f'width="{ew:.1f}" height="{eh:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-dasharray="8,4" rx="6" opacity="0.6"/>')

        # Pattern name badge
        badge_text = f'P{pi+1}: {pat["name"]}'
        badge_w = len(badge_text) * 6.5 + 8
        parts.append(
            f'<rect x="{ex+2:.1f}" y="{ey-14:.1f}" '
            f'width="{badge_w:.1f}" height="14" '
            f'fill="{color}" rx="3" opacity="0.85"/>')
        parts.append(
            f'<text x="{ex+6:.1f}" y="{ey-3:.1f}" '
            f'font-size="{font_xs+1}" fill="white" font-weight="bold">'
            f'{xml_escape(badge_text)}</text>')

        # Type + stage count annotation
        nesting = pat.get('nested_inside', 'top-level')
        type_text = f'{pat["type"]} \u00b7 {pat["stage_count"]} stages'
        if nesting != 'top-level':
            type_text += f' \u00b7 nested in {nesting}'
        parts.append(
            f'<text x="{ex+badge_w+6:.1f}" y="{ey-3:.1f}" '
            f'font-size="{font_xs}" fill="{color}" opacity="0.8">'
            f'{xml_escape(type_text)}</text>')

    # Nesting arrows between pattern envelopes
    for pi, pat in enumerate(patterns):
        nesting = pat.get('nested_inside', 'top-level')
        if nesting == 'top-level':
            continue
        # Find parent pattern envelope
        parent_name = nesting.split(' stage')[0].strip()
        if pat['name'] in pattern_envelopes and parent_name in pattern_envelopes:
            child = pattern_envelopes[pat['name']]
            color = pat_colors.get(pat['name'], _FIXED_COLOR)
            # Arrow from child envelope bottom to parent
            cx_child = child[0] + child[2] / 2
            cy_child = child[1] + child[3]
            parts.append(
                f'<text x="{cx_child:.1f}" y="{cy_child+12:.1f}" '
                f'font-size="{font_xs}" fill="{color}" text-anchor="middle" '
                f'opacity="0.7">\u2934 nested</text>')

    # === Layer 5: Per-pattern axis visualization ===
    parts.append('<!-- Layer 5: Pattern axes -->')
    for pi, pat in enumerate(patterns):
        color = pat_colors.get(pat['name'], _FIXED_COLOR)
        stages = pat.get('stages', [])
        if len(stages) < 2:
            continue

        # Compute stage centroids from element positions
        centroids = []
        for stage in stages:
            xs, ys = [], []
            for ei in stage.get('element_indices', []):
                if ei in all_positions:
                    x, y, w, h = all_positions[ei]
                    xs.append(x + w / 2)
                    ys.append(y + h / 2)
            if xs:
                centroids.append((sum(xs) / len(xs), sum(ys) / len(ys)))

        if len(centroids) < 2:
            continue

        pat_type = pat.get('type', '')

        if 'radial' in pat_type or 'circular' in pat_type:
            _draw_radial_axis_genome(parts, centroids, color, font_sm, stages)
        elif 'grid' in pat_type:
            _draw_grid_axis_genome(parts, centroids, color, font_sm, stages)
        else:
            # Linear or unknown
            _draw_linear_axis_genome(parts, centroids, color, font_sm,
                                     sw, sh + ty_off, stages)

    # === Layer 6: Companion anchor lines ===
    parts.append('<!-- Layer 6: Companion anchor lines -->')
    for idx_str, info in elem_roles.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        if info.get('role') != 'companion':
            continue
        if idx not in all_positions:
            continue

        # Find the stage this companion anchors to
        pat_name = info.get('pattern', '')
        stage_n = info.get('stage_n', 0)
        pat = next((p for p in patterns if p['name'] == pat_name), None)
        if pat is None:
            continue
        stage = next((s for s in pat.get('stages', [])
                      if s['stage_n'] == stage_n), None)
        if stage is None:
            continue

        # Centroid of the anchor stage
        sxs, sys_ = [], []
        for ei in stage.get('element_indices', []):
            if ei in all_positions:
                x, y, w, h = all_positions[ei]
                sxs.append(x + w / 2)
                sys_.append(y + h / 2)
        if not sxs:
            continue

        anchor_cx = sum(sxs) / len(sxs)
        anchor_cy = sum(sys_) / len(sys_)
        comp_x, comp_y, comp_w, comp_h = all_positions[idx]
        comp_cx = comp_x + comp_w / 2
        comp_cy = comp_y + comp_h / 2

        parts.append(
            f'<line x1="{comp_cx:.1f}" y1="{comp_cy:.1f}" '
            f'x2="{anchor_cx:.1f}" y2="{anchor_cy:.1f}" '
            f'stroke="{_COMPANION_COLOR}" stroke-width="1" '
            f'stroke-dasharray="3,3" opacity="0.4"/>')

    # === Info panel ===
    parts.append('<!-- Info panel -->')
    panel_y = sh + ty_off
    parts.append(
        f'<rect x="0" y="{panel_y}" width="{sw}" height="{info_h}" fill="white"/>')
    parts.append(
        f'<line x1="0" y1="{panel_y}" x2="{sw}" y2="{panel_y}" '
        f'stroke="#DEE2E6" stroke-width="1"/>')

    # Creator intent
    intent = vision.get('creator_intent', '')
    message = vision.get('slide_message', '')
    cy_text = panel_y + 16
    parts.append(
        f'<text x="10" y="{cy_text}" font-size="{font_sm+1}" '
        f'fill="#2C3E50" font-weight="bold">Creator Intent: '
        f'<tspan font-weight="normal" fill="#555">'
        f'{xml_escape(intent)}</tspan></text>')
    cy_text += 16
    parts.append(
        f'<text x="10" y="{cy_text}" font-size="{font_sm+1}" '
        f'fill="#2C3E50" font-weight="bold">Message Flow: '
        f'<tspan font-weight="normal" fill="#555">'
        f'{xml_escape(message)}</tspan></text>')

    # Pattern summaries
    cy_text += 18
    parts.append(
        f'<text x="10" y="{cy_text}" font-size="{font_sm+1}" '
        f'fill="#2C3E50" font-weight="bold">Patterns:</text>')
    px = 80
    for i, pat in enumerate(patterns):
        color = pat_colors.get(pat['name'], _FIXED_COLOR)
        nesting = pat.get('nested_inside', 'top-level')
        nest_str = f' (nested in {nesting})' if nesting != 'top-level' else ''
        parts.append(
            f'<rect x="{px}" y="{cy_text-9}" width="10" height="10" '
            f'fill="{color}" rx="2"/>')
        parts.append(
            f'<text x="{px+14}" y="{cy_text}" font-size="{font_sm}" fill="#333">'
            f'{xml_escape(pat["name"])} \u2014 {xml_escape(pat["type"])} \u00b7 '
            f'{pat["stage_count"]} stages{xml_escape(nest_str)}</text>')
        px += 420

    # Role counts
    role_counts = {'stage': 0, 'companion': 0, 'connector': 0, 'fixed': 0}
    for info in elem_roles.values():
        r = info.get('role', 'fixed')
        role_counts[r] = role_counts.get(r, 0) + 1

    cy_text += 16
    parts.append(
        f'<text x="10" y="{cy_text}" font-size="{font_sm+1}" '
        f'fill="#2C3E50" font-weight="bold">Roles:</text>')
    rx = 55
    role_display = [
        ('stage', _PATTERN_PALETTE[0]),
        ('companion', _COMPANION_COLOR),
        ('connector', _CONNECTOR_COLOR),
        ('fixed', _FIXED_COLOR),
    ]
    for rname, rcolor in role_display:
        cnt = role_counts.get(rname, 0)
        parts.append(
            f'<rect x="{rx}" y="{cy_text-9}" width="10" height="10" '
            f'fill="{rcolor}" rx="2" opacity="0.7"/>')
        parts.append(
            f'<text x="{rx+14}" y="{cy_text}" font-size="{font_sm}" fill="#555">'
            f'{rname}: {cnt}</text>')
        rx += 25 + len(f'{rname}: {cnt}') * 7

    # Element mapping table
    cy_text += 18
    parts.append(
        f'<text x="10" y="{cy_text}" font-size="{font_sm}" '
        f'fill="#2C3E50" font-weight="bold">'
        f'Element Mapping ({n_elements} elements):</text>')
    cy_text += 4

    cols = 5
    col_w = (sw - 20) / cols
    for idx in range(n_elements):
        info = elem_roles.get(str(idx), {'role': 'fixed', 'purpose': '?'})
        col = idx % cols
        row = idx // cols
        ex = 10 + col * col_w
        ey = cy_text + row * 14 + 12

        role = info.get('role', '?')[0].upper()
        purpose = info.get('purpose', '')
        if len(purpose) > 22:
            purpose = purpose[:21] + '\u2026'

        if idx in role_map:
            color = role_map[idx][1]
        else:
            color = _FIXED_COLOR

        parts.append(
            f'<rect x="{ex:.1f}" y="{ey-8:.1f}" width="8" height="8" '
            f'fill="{color}" rx="1" opacity="0.7"/>')
        parts.append(
            f'<text x="{ex+11:.1f}" y="{ey:.1f}" font-size="{font_xs}" fill="#333">'
            f'<tspan font-weight="bold">{idx}</tspan> '
            f'{role}: {xml_escape(purpose)}</text>')

    # Legend bar
    legend_y = total_h - 18
    parts.append(
        f'<rect x="0" y="{legend_y-4}" width="{sw}" height="22" fill="#F0F0F0"/>')
    lx = 10
    legend_items = [
        ('Stage', _PATTERN_PALETTE[0], ''),
        ('Companion', _COMPANION_COLOR, '6,3'),
        ('Connector', _CONNECTOR_COLOR, '3,3'),
        ('Fixed', _FIXED_COLOR, '2,4'),
        ('Axis', _AXIS_COLOR, '8,4'),
    ]
    for name, color, dash in legend_items:
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
        parts.append(
            f'<rect x="{lx}" y="{legend_y}" width="12" height="12" '
            f'fill="{color}" fill-opacity="0.4" stroke="{color}" '
            f'stroke-width="1.5"{dash_attr} rx="2"/>')
        parts.append(
            f'<text x="{lx+16}" y="{legend_y+10}" font-size="{font_xs+1}" '
            f'fill="#555">{name}</text>')
        lx += len(name) * 7 + 28

    parts.append(
        f'<text x="{sw-10}" y="{legend_y+10}" font-size="{font_xs}" '
        f'fill="#999" text-anchor="end">'
        f'Genome-enriched nesting detection \u00b7 Single vision call</text>')

    parts.append('</svg>')
    return '\n'.join(parts)


# ---------------------------------------------------------------------------
#  Shape SVG with vertical offset (for title bar)
# ---------------------------------------------------------------------------

def _get_shape_svg_offset(el: ElementRecord, scale: float,
                          y_offset: float) -> Optional[str]:
    """Get shape SVG with a vertical offset applied for the title bar."""
    svg = _get_shape_svg(el, scale)
    if svg is None:
        return None

    # We need to wrap in a group with translate for the offset
    if y_offset != 0:
        return f'<g transform="translate(0,{y_offset:.1f})">{svg}</g>'
    return svg


# ---------------------------------------------------------------------------
#  Axis drawing for genome patterns
# ---------------------------------------------------------------------------

def _draw_linear_axis_genome(parts, centroids, color, font_sm,
                              sw, sh, stages):
    """Draw linear axis: regression line + order numbers."""
    xs = [c[0] for c in centroids]
    ys = [c[1] for c in centroids]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)

    x_range = max(xs) - min(xs) if len(xs) > 1 else 1
    y_range = max(ys) - min(ys) if len(ys) > 1 else 1
    is_horizontal = x_range >= y_range

    # Regression
    if is_horizontal:
        num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
        den = sum((x - mean_x) ** 2 for x in xs)
        m = num / den if den > 0 else 0
        b = mean_y - m * mean_x
        pad = x_range * 0.12
        lx1, ly1 = min(xs) - pad, m * (min(xs) - pad) + b
        lx2, ly2 = max(xs) + pad, m * (max(xs) + pad) + b
    else:
        num = sum((y - mean_y) * (x - mean_x) for x, y in zip(xs, ys))
        den = sum((y - mean_y) ** 2 for y in ys)
        m = num / den if den > 0 else 0
        b = mean_x - m * mean_y
        pad = y_range * 0.12
        lx1, ly1 = m * (min(ys) - pad) + b, min(ys) - pad
        lx2, ly2 = m * (max(ys) + pad) + b, max(ys) + pad

    # Clamp
    lx1 = max(0, min(lx1, sw))
    ly1 = max(0, min(ly1, sh))
    lx2 = max(0, min(lx2, sw))
    ly2 = max(0, min(ly2, sh))

    # Axis line
    parts.append(
        f'<line x1="{lx1:.1f}" y1="{ly1:.1f}" '
        f'x2="{lx2:.1f}" y2="{ly2:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
        f'stroke-dasharray="8,4" opacity="{_AXIS_OPACITY * 0.6}" '
        f'marker-end="url(#arrowRed)"/>')

    # Order numbers at centroids
    for i, (cx, cy) in enumerate(centroids):
        sn = stages[i]['stage_n'] if i < len(stages) else i + 1
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{cx:.1f}" y="{cy+font_sm*0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{sn}</text>')


def _draw_radial_axis_genome(parts, centroids, color, font_sm, stages):
    """Draw radial axis: center crosshair + radius circle + spokes."""
    # Center = average of all centroids
    cx = sum(c[0] for c in centroids) / len(centroids)
    cy = sum(c[1] for c in centroids) / len(centroids)

    # Radius = average distance from center
    dists = [math.sqrt((c[0]-cx)**2 + (c[1]-cy)**2) for c in centroids]
    r = sum(dists) / len(dists) if dists else 50

    cross = 10

    # Center crosshair
    parts.append(
        f'<line x1="{cx-cross:.1f}" y1="{cy:.1f}" '
        f'x2="{cx+cross:.1f}" y2="{cy:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
        f'opacity="{_AXIS_OPACITY}"/>')
    parts.append(
        f'<line x1="{cx:.1f}" y1="{cy-cross:.1f}" '
        f'x2="{cx:.1f}" y2="{cy+cross:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
        f'opacity="{_AXIS_OPACITY}"/>')

    # Radius circle
    parts.append(
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" '
        f'fill="none" stroke="{_AXIS_COLOR}" stroke-width="1" '
        f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY*0.4}"/>')

    # Spokes + order numbers
    for i, (sx, sy) in enumerate(centroids):
        sn = stages[i]['stage_n'] if i < len(stages) else i + 1
        # Spoke
        parts.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" '
            f'x2="{sx:.1f}" y2="{sy:.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1" '
            f'stroke-dasharray="4,3" opacity="{_AXIS_OPACITY*0.35}"/>')
        # Order number
        parts.append(
            f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{sx:.1f}" y="{sy+font_sm*0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{sn}</text>')

    # Center label
    parts.append(
        f'<text x="{cx:.1f}" y="{cy-cross-3:.1f}" '
        f'font-size="{font_sm-1}" fill="{_AXIS_COLOR}" '
        f'text-anchor="middle" opacity="{_AXIS_OPACITY}">\u2316 center</text>')


def _draw_grid_axis_genome(parts, centroids, color, font_sm, stages):
    """Draw grid axis: column + row guides."""
    xs = sorted(set(round(c[0]) for c in centroids))
    ys = sorted(set(round(c[1]) for c in centroids))

    # Cluster close positions (within 5% of range)
    def cluster(vals, threshold):
        if not vals:
            return vals
        groups = [[vals[0]]]
        for v in vals[1:]:
            if v - groups[-1][-1] < threshold:
                groups[-1].append(v)
            else:
                groups.append([v])
        return [sum(g)/len(g) for g in groups]

    x_range = max(xs) - min(xs) if len(xs) > 1 else 100
    y_range = max(ys) - min(ys) if len(ys) > 1 else 100
    col_positions = cluster(xs, x_range * 0.05)
    row_positions = cluster(ys, y_range * 0.05)

    y_min = min(c[1] for c in centroids)
    y_max = max(c[1] for c in centroids)
    x_min = min(c[0] for c in centroids)
    x_max = max(c[0] for c in centroids)
    pad = 20

    # Column lines
    for i, cx in enumerate(col_positions):
        parts.append(
            f'<line x1="{cx:.1f}" y1="{y_min-pad:.1f}" '
            f'x2="{cx:.1f}" y2="{y_max+pad:.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1" '
            f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY*0.4}"/>')
        parts.append(
            f'<text x="{cx:.1f}" y="{y_min-pad-4:.1f}" '
            f'font-size="{font_sm-1}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" opacity="{_AXIS_OPACITY}">C{i+1}</text>')

    # Row lines
    for i, ry in enumerate(row_positions):
        parts.append(
            f'<line x1="{x_min-pad:.1f}" y1="{ry:.1f}" '
            f'x2="{x_max+pad:.1f}" y2="{ry:.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1" '
            f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY*0.4}"/>')
        parts.append(
            f'<text x="{x_min-pad-4:.1f}" y="{ry+font_sm*0.35:.1f}" '
            f'font-size="{font_sm-1}" fill="{_AXIS_COLOR}" '
            f'text-anchor="end" opacity="{_AXIS_OPACITY}">R{i+1}</text>')

    # Order numbers
    for i, (cx, cy) in enumerate(centroids):
        sn = stages[i]['stage_n'] if i < len(stages) else i + 1
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{cx:.1f}" y="{cy+font_sm*0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{sn}</text>')


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def main():
    if len(sys.argv) < 2:
        print('Usage: python gen_genome_svg.py <pptx_path> [output.svg]')
        sys.exit(1)

    pptx_path = sys.argv[1]
    pptx_name = Path(pptx_path).stem

    if len(sys.argv) >= 3:
        out_path = sys.argv[2]
    else:
        out_path = f'{pptx_name}_genome_fused.svg'

    print(f'Opening {pptx_path}...')
    sp_tree, slide_w, slide_h, slide = _open_pptx_slide(pptx_path)

    print(f'Flattening elements ({slide_w}x{slide_h} EMU)...')
    elements = flatten_elements(sp_tree, slide_w, slide_h)
    print(f'  {len(elements)} elements flattened')

    print('Extracting SmartArt internals...')
    smartart_extra = _extract_smartart_genome(slide, elements)
    print(f'  {len(smartart_extra)} SmartArt shapes found')

    print('Building genome text...')
    genome_text = _build_genome_text(elements, smartart_extra, slide_w, slide_h)

    print('Rendering slide to image...')
    image_bytes = _pptx_to_image(pptx_path)
    if image_bytes is None:
        print('ERROR: Could not render slide image')
        sys.exit(1)
    print(f'  {len(image_bytes)} bytes')

    print('Calling vision with genome-enriched nesting prompt...')
    vision = _call_vision(image_bytes, genome_text)
    print(f'  Provider: {vision.get("_provider", "?")}')
    print(f'  Confidence: {vision.get("confidence", 0)}%')
    print(f'  Patterns: {len(vision.get("patterns", []))}')
    for pat in vision.get('patterns', []):
        print(f'    {pat["name"]}: {pat["type"]} x{pat["stage_count"]} '
              f'({pat.get("nested_inside", "top-level")})')
    print(f'  Element roles: {len(vision.get("element_roles", {}))}')

    print('Generating rich SVG...')
    svg = _render_genome_svg(
        elements, smartart_extra, vision, slide_w, slide_h, pptx_name,
        slide_image_bytes=image_bytes)
    Path(out_path).write_text(svg, encoding='utf-8')
    print(f'SVG written to {out_path}')

    # Also save the vision result as JSON for reference
    json_path = out_path.replace('.svg', '.json')
    Path(json_path).write_text(
        json.dumps(vision, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'Vision JSON saved to {json_path}')


if __name__ == '__main__':
    main()
