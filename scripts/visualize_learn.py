"""Visualize learn phase — render learned model as annotated SVG.

Produces a multi-panel SVG showing:
  Panel 1 (left):  Source slide with detection overlays (what we detected)
  Panel 2 (right): Learned model evaluated at source N (roundtrip proof)
  Panel 3 (bottom): Progression charts for spatial + property progressions

The key insight: Panel 2 reconstructs positions/sizes/colors purely from the
learned TemplateSpec. If it matches Panel 1, learn is accurate.

Usage:
    python scripts/visualize_learn.py D:/Infotrain/Upload/f1.pptx
    python scripts/visualize_learn.py D:/Infotrain/Upload/f1.pptx --target-n 6
    python scripts/visualize_learn.py D:/Infotrain/Upload/*.pptx --output-dir tests/
"""

from __future__ import annotations

import base64
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pptx import Presentation

from detect import detect_slide_genome
from detect.types import DetectionResult, ElementRecord
from detect.vision import pptx_slide_to_image
from detect.render_svg import (
    _get_shape_svg, _extract_fill_color,
)
from learn import learn_template
from learn.property_fitter import evaluate_progression
from learn.types import CompanionSpec, FixedSpec, Progression, TemplateSpec


# ---------------------------------------------------------------------------
#  Constants
# ---------------------------------------------------------------------------

_STAGE_COLORS = [
    '#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4',
    '#FFEAA7', '#DDA0DD', '#98D8C8', '#F7DC6F',
    '#BB8FCE', '#85C1E9', '#F8C471', '#82E0AA',
]

_FONT = 'Segoe UI, Arial, sans-serif'
_BG = '#F8F9FA'
_GRID = '#E8ECEF'
_AXIS = '#999'


# ---------------------------------------------------------------------------
#  Main entry
# ---------------------------------------------------------------------------

def visualize_learn(
    pptx_path: str,
    output_path: Optional[str] = None,
    target_n: Optional[int] = None,
) -> str:
    """Generate a learn visualization SVG for a single file."""
    name = Path(pptx_path).stem
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    slide_w, slide_h = prs.slide_width, prs.slide_height

    # Detect
    result = detect_slide_genome(
        sp_tree, slide_w, slide_h, pptx_path=pptx_path, slide=slide)
    det = result.detection

    if len(det.stages) < 2:
        print(f"  {name}: < 2 stages, skipping")
        return ""

    # Learn
    spec = learn_template(det, det.all_elements, slide_w, slide_h, enriched=result)
    n_source = spec.source_stage_count
    n_target = target_n if target_n else n_source

    # Get slide image
    try:
        img_bytes = pptx_slide_to_image(pptx_path, 0)
    except Exception:
        img_bytes = None

    # Build SVG
    svg = _build_svg(name, det, spec, img_bytes, slide_w, slide_h,
                     n_source, n_target)

    # Save
    if output_path is None:
        output_path = f"{name}_learn.svg"
    Path(output_path).write_text(svg, encoding='utf-8')
    print(f"  {name}: saved to {output_path}")
    return output_path


# ---------------------------------------------------------------------------
#  SVG builder
# ---------------------------------------------------------------------------

def _build_svg(
    name: str,
    det: DetectionResult,
    spec: TemplateSpec,
    img_bytes: Optional[bytes],
    slide_w: int,
    slide_h: int,
    n_source: int,
    n_target: int,
) -> str:
    """Build the complete multi-panel SVG."""
    # Layout
    panel_w = 640
    panel_h = int(panel_w * slide_h / slide_w) if slide_w > 0 else 400
    gap = 30
    chart_h = 220
    margin = 20

    total_w = panel_w * 2 + gap + margin * 2
    total_h = margin + 30 + panel_h + gap + chart_h + margin + 40

    scale_x = panel_w / slide_w if slide_w > 0 else 1.0
    scale_y = panel_h / slide_h if slide_h > 0 else 1.0
    scale = min(scale_x, scale_y)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{total_w}" height="{total_h}" '
        f'viewBox="0 0 {total_w} {total_h}" '
        f'font-family="{_FONT}">',
        f'<rect width="{total_w}" height="{total_h}" fill="white"/>',
    ]

    # Title bar
    parts.append(
        f'<text x="{total_w // 2}" y="{margin + 18}" '
        f'font-size="16" font-weight="bold" fill="#333" text-anchor="middle">'
        f'Learn Validation: {xml_escape(name)} '
        f'({n_source} stages, {spec.pattern_type})'
        f'</text>')

    top_y = margin + 30

    # --- Panel 1: Source detection ---
    p1_x = margin
    parts.append(_render_panel_frame(p1_x, top_y, panel_w, panel_h,
                                     "Source Detection (ground truth)"))
    parts.extend(_render_detection_panel(
        det, img_bytes, p1_x, top_y, panel_w, panel_h, scale, slide_w, slide_h))

    # --- Panel 2: Learned model evaluated ---
    p2_x = margin + panel_w + gap
    panel2_title = (f"Learned Model (evaluated at N={n_target})"
                    if n_target != n_source
                    else f"Learned Model (roundtrip at N={n_source})")
    parts.append(_render_panel_frame(p2_x, top_y, panel_w, panel_h,
                                     panel2_title))
    parts.extend(_render_learned_panel(
        spec, det, p2_x, top_y, panel_w, panel_h,
        scale, slide_w, slide_h, n_source, n_target))

    # --- Panel 3: Progression charts ---
    chart_y = top_y + panel_h + gap
    parts.extend(_render_progression_charts(
        spec, margin, chart_y, total_w - margin * 2, chart_h, n_source, n_target))

    # Footer: accuracy summary
    footer_y = chart_y + chart_h + 20
    accuracy = _compute_accuracy_summary(spec, n_source)
    parts.append(
        f'<text x="{total_w // 2}" y="{footer_y}" '
        f'font-size="11" fill="#666" text-anchor="middle">'
        f'{xml_escape(accuracy)}</text>')

    parts.append('</svg>')
    return '\n'.join(parts)


# ---------------------------------------------------------------------------
#  Panel renderers
# ---------------------------------------------------------------------------

def _render_panel_frame(x: int, y: int, w: int, h: int, title: str) -> str:
    """Render a labeled panel frame."""
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
        f'fill="{_BG}" stroke="#CCC" stroke-width="1" rx="4"/>'
        f'<text x="{x + w // 2}" y="{y - 5}" font-size="11" '
        f'fill="#555" text-anchor="middle" font-weight="600">'
        f'{xml_escape(title)}</text>'
    )


def _get_element_fill(el: ElementRecord) -> str:
    """Get fill color as #RRGGBB for any element (normal or SmartArt).

    Prefers metadata fill_color (set during detection with actual theme colors)
    over re-extracting from XML (which may lack theme context).
    """
    fc = el.metadata.get('fill_color')
    if fc:
        return f'#{fc}' if not fc.startswith('#') else fc
    color = _extract_fill_color(el.xml_element)
    if color:
        return color
    return '#D0D0D0'


def _render_element_shape(
    el: ElementRecord, scale: float, ox: float, oy: float,
    fill_color: str, fill_opacity: float,
    stroke_color: str, stroke_width: float,
    stroke_dash: str = '',
) -> List[str]:
    """Render a single element's actual shape geometry with given style.

    Args:
        el: The element to render.
        scale: EMU-to-pixel scale factor.
        ox, oy: Pixel offset to add (panel origin).
        fill_color, fill_opacity: Fill styling.
        stroke_color, stroke_width: Stroke styling.
        stroke_dash: Optional stroke-dasharray value.

    Returns:
        List of SVG strings.
    """
    parts = []
    svg_shape = _get_shape_svg(el, scale)
    if svg_shape is None:
        return parts

    style = (f'fill:{fill_color};fill-opacity:{fill_opacity};'
             f'stroke:{stroke_color};stroke-width:{stroke_width:.1f}')
    if stroke_dash:
        style += f';stroke-dasharray:{stroke_dash}'

    # Wrap in translate group for panel offset
    styled = svg_shape.replace('{style}', f'style="{style}"')
    if abs(ox) > 0.01 or abs(oy) > 0.01:
        parts.append(f'<g transform="translate({ox:.1f},{oy:.1f})">')
        parts.append(styled)
        parts.append('</g>')
    else:
        parts.append(styled)
    return parts


def _render_role_overlays(
    det: DetectionResult,
    parts: List[str],
    ox: float, oy: float, scale: float,
    prefix: str = '',
    stage_color_offset: int = 0,
) -> None:
    """Render role overlays (stages, companions, connectors, fixed) for a detection.

    Draws actual shape geometry with role-coded colors and badges.
    Handles nested detections recursively.

    Args:
        det: DetectionResult to render.
        parts: SVG parts list to append to.
        ox, oy: Panel offset in pixels.
        scale: EMU-to-pixel scale.
        prefix: Label prefix for nested patterns (e.g., "N1.").
        stage_color_offset: Offset into _STAGE_COLORS for nested patterns.
    """
    n_primary = len(det.stages)

    # --- Stage elements (rendered in document z-order) ---
    # Collect all stage elements with their stage index for z-order rendering
    stage_items = []
    for si, stage_els in enumerate(det.stages):
        for el in stage_els:
            stage_items.append((el, si))
    # Sort by element index (XML document order) for correct z-layering
    stage_items.sort(key=lambda item: item[0].index)

    for el, si in stage_items:
        color = _STAGE_COLORS[(si + stage_color_offset) % len(_STAGE_COLORS)]
        # Fill: actual element color
        fill = _get_element_fill(el)
        parts.extend(_render_element_shape(
            el, scale, ox, oy,
            fill_color=fill, fill_opacity=0.6,
            stroke_color=color, stroke_width=2.5))
        # Stage badge
        bx = ox + el.bbox.x * scale + 3
        by = oy + el.bbox.y * scale + 11
        label = f'{prefix}S{si + 1}'
        badge_w = len(label) * 6.5 + 4
        parts.append(
            f'<rect x="{bx - 1:.1f}" y="{by - 9:.1f}" '
            f'width="{badge_w:.0f}" height="11" '
            f'fill="{color}" rx="2" opacity="0.85"/>')
        parts.append(
            f'<text x="{bx:.1f}" y="{by:.1f}" '
            f'font-size="8" fill="white" font-weight="bold">'
            f'{xml_escape(label)}</text>')
        # Text preview
        text = el.metadata.get('text_content', '')
        if text:
            tx = ox + el.bbox.center_x * scale
            ty = oy + el.bbox.center_y * scale + 4
            display = text.replace('\n', ' | ')
            preview = display[:18] + ('..' if len(display) > 18 else '')
            parts.append(
                f'<text x="{tx:.1f}" y="{ty:.1f}" '
                f'font-size="7" fill="#333" text-anchor="middle" '
                f'opacity="0.9">{xml_escape(preview)}</text>')

    # --- Companion elements ---
    for comp in det.companions:
        el = comp.element
        fill = _get_element_fill(el)
        parts.extend(_render_element_shape(
            el, scale, ox, oy,
            fill_color=fill, fill_opacity=0.4,
            stroke_color='#F39C12', stroke_width=1.5,
            stroke_dash='4,2'))
        # Anchor line
        if 0 <= comp.anchor_stage < n_primary:
            stage_els = det.stages[comp.anchor_stage]
            scx = ox + sum(e.bbox.center_x for e in stage_els) / len(stage_els) * scale
            scy = oy + sum(e.bbox.center_y for e in stage_els) / len(stage_els) * scale
            ecx = ox + el.bbox.center_x * scale
            ecy = oy + el.bbox.center_y * scale
            parts.append(
                f'<line x1="{scx:.1f}" y1="{scy:.1f}" '
                f'x2="{ecx:.1f}" y2="{ecy:.1f}" '
                f'stroke="#F39C12" stroke-width="0.7" '
                f'stroke-dasharray="2,2" opacity="0.5"/>')
        # Purpose badge
        purpose = el.metadata.get('vision_purpose', '')
        badge = f'{prefix}{_companion_badge(purpose)}'
        bx = ox + el.bbox.x * scale + 3
        by = oy + el.bbox.y * scale + 9
        parts.append(
            f'<text x="{bx:.1f}" y="{by:.1f}" '
            f'font-size="7" fill="#E67E22" font-weight="bold">'
            f'{xml_escape(badge)}</text>')
        # Text preview
        text = el.metadata.get('text_content', '')
        if text and el.bbox.cx * scale > 20:
            display = text.replace('\n', ' | ')
            preview = display[:15] + ('..' if len(display) > 15 else '')
            tx = ox + el.bbox.center_x * scale
            ty = oy + el.bbox.center_y * scale + 3
            parts.append(
                f'<text x="{tx:.1f}" y="{ty:.1f}" '
                f'font-size="6" fill="#C0392B" text-anchor="middle" '
                f'opacity="0.8">{xml_escape(preview)}</text>')

    # --- Connector elements ---
    for conn in det.connectors:
        el = conn.element
        fill = _get_element_fill(el)
        parts.extend(_render_element_shape(
            el, scale, ox, oy,
            fill_color=fill, fill_opacity=0.3,
            stroke_color='#FF8C00', stroke_width=1.2,
            stroke_dash='3,3'))
        bx = ox + el.bbox.x * scale + 3
        by = oy + el.bbox.y * scale + 9
        parts.append(
            f'<text x="{bx:.1f}" y="{by:.1f}" '
            f'font-size="7" fill="#FF8C00" font-weight="bold">'
            f'{prefix}X</text>')

    # --- Fixed elements ---
    for el in det.fixed:
        purpose = el.metadata.get('vision_purpose', '').lower()
        if 'title' in purpose and 'sub' not in purpose:
            badge, color = 'TITLE', '#6A0DAD'
        elif 'subtitle' in purpose or 'category' in purpose:
            badge, color = 'SUB', '#9B59B6'
        elif 'description' in purpose:
            badge, color = 'DESC', '#7F8C8D'
        elif 'decorat' in purpose or 'background' in purpose:
            badge, color = 'BG', '#95A5A6'
        else:
            badge, color = 'FIXED', '#888'
        fill = _get_element_fill(el)
        parts.extend(_render_element_shape(
            el, scale, ox, oy,
            fill_color=fill, fill_opacity=0.15,
            stroke_color=color, stroke_width=1.0,
            stroke_dash='2,3'))
        bx = ox + el.bbox.x * scale + 3
        by = oy + el.bbox.y * scale + 10
        parts.append(
            f'<text x="{bx:.1f}" y="{by:.1f}" '
            f'font-size="7" fill="{color}" font-weight="bold">'
            f'{prefix}{badge}</text>')
        text = el.metadata.get('text_content', '')
        if text and el.bbox.cx * scale > 30:
            display = text.replace('\n', ' | ')
            preview = display[:25] + ('..' if len(display) > 25 else '')
            tx = ox + el.bbox.center_x * scale
            ty = oy + el.bbox.center_y * scale + 3
            parts.append(
                f'<text x="{tx:.1f}" y="{ty:.1f}" '
                f'font-size="7" fill="{color}" text-anchor="middle" '
                f'opacity="0.7">{xml_escape(preview)}</text>')

    # --- Nested patterns ---
    nested_dets = getattr(det, 'nested_detections', {})
    for parent_idx, nested_det in nested_dets.items():
        # Draw boundary around nested pattern
        all_nested_els = ([e for s in nested_det.stages for e in s]
                          + [c.element for c in nested_det.companions]
                          + [c.element for c in nested_det.connectors])
        if all_nested_els:
            nx1 = min(e.bbox.x for e in all_nested_els)
            ny1 = min(e.bbox.y for e in all_nested_els)
            nx2 = max(e.bbox.right for e in all_nested_els)
            ny2 = max(e.bbox.bottom for e in all_nested_els)
            rx = ox + nx1 * scale - 4
            ry = oy + ny1 * scale - 12
            rw = (nx2 - nx1) * scale + 8
            rh = (ny2 - ny1) * scale + 16
            parts.append(
                f'<rect x="{rx:.1f}" y="{ry:.1f}" '
                f'width="{rw:.1f}" height="{rh:.1f}" '
                f'fill="none" stroke="#8E44AD" stroke-width="1.5" '
                f'stroke-dasharray="6,3" rx="4" opacity="0.7"/>')
            pat_name = nested_det.pattern_params.get(
                'vision_pattern_name', 'Nested')
            pat_type = nested_det.pattern_type
            parts.append(
                f'<text x="{rx + 4:.1f}" y="{ry + 9:.1f}" '
                f'font-size="7" fill="#8E44AD" font-weight="bold">'
                f'NESTED: {xml_escape(pat_name)} ({pat_type})</text>')

        # Render nested elements with offset color palette
        nest_prefix = f'N{parent_idx + 1}.'
        _render_role_overlays(
            nested_det, parts, ox, oy, scale,
            prefix=nest_prefix,
            stage_color_offset=n_primary)


def _render_detection_panel(
    det: DetectionResult,
    img_bytes: Optional[bytes],
    px: int, py: int, pw: int, ph: int,
    scale: float,
    slide_w: int, slide_h: int,
) -> List[str]:
    """Render Panel 1: source detection with slide image + overlays."""
    parts = []

    # Clip region
    clip_id = "clip-panel1"
    parts.append(
        f'<defs><clipPath id="{clip_id}">'
        f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4"/>'
        f'</clipPath></defs>')
    parts.append(f'<g clip-path="url(#{clip_id})">')

    # Slide image background
    if img_bytes:
        b64 = base64.b64encode(img_bytes).decode('utf-8')
        parts.append(
            f'<image x="{px}" y="{py}" width="{pw}" height="{ph}" '
            f'href="data:image/png;base64,{b64}" '
            f'preserveAspectRatio="xMidYMid meet" opacity="0.6"/>')

    # All role overlays (stages, companions, fixed, nested)
    _render_role_overlays(det, parts, px, py, scale)

    parts.append('</g>')
    return parts


def _render_learned_panel(
    spec: TemplateSpec,
    det: DetectionResult,
    px: int, py: int, pw: int, ph: int,
    scale: float,
    slide_w: int, slide_h: int,
    n_source: int,
    n_target: int,
) -> List[str]:
    """Render Panel 2: learned model — actual shapes prove we captured everything.

    At roundtrip (n_target == n_source): renders every detected element with
    its real shape geometry, fill color, and role badge. This proves that
    detection captured all elements and learning preserved their structure.

    At extrapolation (n_target != n_source): uses progression-evaluated
    positions with simplified shapes (rectangles) since exact geometry
    for extrapolated stages is a generation concern.
    """
    parts = []

    clip_id = "clip-panel2"
    parts.append(
        f'<defs><clipPath id="{clip_id}">'
        f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4"/>'
        f'</clipPath></defs>')
    parts.append(f'<g clip-path="url(#{clip_id})">')

    if n_target == n_source:
        # --- ROUNDTRIP MODE ---
        # Render every element from the source detection with actual shapes.
        # This is the definitive verification: what we detected = what we show.
        _render_role_overlays(det, parts, px, py, scale)
    else:
        # --- EXTRAPOLATION MODE ---
        # Use progression-evaluated positions (simplified rectangles).
        _render_learned_extrapolation(
            spec, parts, px, py, pw, ph, scale,
            slide_w, slide_h, n_source, n_target)

    parts.append('</g>')

    # Roundtrip accuracy annotations (right side of panel)
    ann_x = px + pw - 8
    ann_y = py + 16
    for sp_name in ("position_x", "position_y", "size_cx", "size_cy"):
        prog = getattr(spec, sp_name)
        max_err = _max_roundtrip_error(prog, n_source)
        status = "OK" if max_err < 0.001 else f"{max_err:.2%}"
        color = "#2ECC71" if max_err < 0.001 else "#E74C3C"
        parts.append(
            f'<text x="{ann_x}" y="{ann_y}" font-size="8" '
            f'fill="{color}" text-anchor="end" font-weight="bold">'
            f'{sp_name.split("_")[-1]}: {status}</text>')
        ann_y += 12

    return parts


def _render_learned_extrapolation(
    spec: TemplateSpec,
    parts: List[str],
    px: int, py: int, pw: int, ph: int,
    scale: float,
    slide_w: int, slide_h: int,
    n_source: int,
    n_target: int,
) -> None:
    """Render extrapolated stages using learned progressions."""
    has_el_progs = (
        spec.element_progressions
        and len(spec.element_progressions) == len(spec.stage_xml_blobs)
    )

    for i in range(n_target):
        # Stage-level bbox (for badge positioning and fallback)
        pos_x = evaluate_progression(spec.position_x, i, n_target)
        pos_y = evaluate_progression(spec.position_y, i, n_target)
        size_cx = evaluate_progression(spec.size_cx, i, n_target)
        size_cy = evaluate_progression(spec.size_cy, i, n_target)

        color = _STAGE_COLORS[i % len(_STAGE_COLORS)]

        fill_hex = None
        if "fill_color" in spec.progressions:
            fc = evaluate_progression(
                spec.progressions["fill_color"], i, n_target)
            if fc and isinstance(fc, str) and len(fc) == 6:
                fill_hex = f"#{fc}"

        if has_el_progs:
            # Render each element individually from its own progression
            for j, el_progs in enumerate(spec.element_progressions):
                if not el_progs:
                    continue
                el_x = evaluate_progression(el_progs['position_x'], i, n_target)
                el_y = evaluate_progression(el_progs['position_y'], i, n_target)
                el_w = evaluate_progression(el_progs['size_cx'], i, n_target)
                el_h = evaluate_progression(el_progs['size_cy'], i, n_target)
                if any(v is None for v in (el_x, el_y, el_w, el_h)):
                    continue

                erx = px + el_x * scale
                ery = py + el_y * scale
                erw = max(1, el_w * scale)
                erh = max(1, el_h * scale)

                el_fill = fill_hex or color
                parts.append(
                    f'<rect x="{erx:.1f}" y="{ery:.1f}" '
                    f'width="{erw:.1f}" height="{erh:.1f}" '
                    f'fill="{el_fill}" fill-opacity="0.3" '
                    f'stroke="{color}" stroke-width="1" rx="1"/>')
        else:
            # Fallback: single rect per stage
            rx = px + (pos_x - size_cx / 2) * scale
            ry = py + (pos_y - size_cy / 2) * scale
            rw = max(2, size_cx * scale)
            rh = max(2, size_cy * scale)

            fill = fill_hex or color
            parts.append(
                f'<rect x="{rx:.1f}" y="{ry:.1f}" '
                f'width="{rw:.1f}" height="{rh:.1f}" '
                f'fill="{fill}" fill-opacity="0.35" '
                f'stroke="{color}" stroke-width="2.5" rx="3"/>')

        # Stage badge at stage bbox center
        badge_x = px + pos_x * scale
        badge_y = py + pos_y * scale
        parts.append(
            f'<circle cx="{badge_x:.1f}" cy="{badge_y:.1f}" r="12" '
            f'fill="{color}" opacity="0.85"/>')
        parts.append(
            f'<text x="{badge_x:.1f}" y="{badge_y + 4:.1f}" '
            f'font-size="11" fill="white" text-anchor="middle" '
            f'font-weight="bold">S{i + 1}</text>')

        if "text_content" in spec.progressions:
            tc = evaluate_progression(
                spec.progressions["text_content"], i, n_target)
            if tc:
                label = str(tc)[:20]
                parts.append(
                    f'<text x="{badge_x:.1f}" y="{badge_y + 20:.1f}" '
                    f'font-size="9" fill="#555" text-anchor="middle">'
                    f'{xml_escape(label)}</text>')

    # Companions
    for cs in spec.companions:
        badge = _companion_badge(cs.purpose)
        if cs.per_stage:
            stage_indices = list(range(n_target))
        else:
            mapped = round(cs.anchor_stage * (n_target - 1)
                           / max(n_source - 1, 1))
            stage_indices = [min(mapped, n_target - 1)]

        has_abs_pos = ("abs_position_x" in cs.progressions
                       and "abs_position_y" in cs.progressions)

        for i in stage_indices:
            stage_cx = evaluate_progression(spec.position_x, i, n_target)
            stage_cy = evaluate_progression(spec.position_y, i, n_target)
            stage_w = evaluate_progression(spec.size_cx, i, n_target)
            stage_h = evaluate_progression(spec.size_cy, i, n_target)

            if has_abs_pos:
                comp_cx = evaluate_progression(
                    cs.progressions["abs_position_x"], i, n_target)
                comp_cy = evaluate_progression(
                    cs.progressions["abs_position_y"], i, n_target)
            else:
                comp_cx = stage_cx + cs.offset_x * stage_w
                comp_cy = stage_cy + cs.offset_y * stage_h

            comp_w = (evaluate_progression(cs.progressions["abs_width"], i, n_target)
                      if "abs_width" in cs.progressions
                      else (cs.width or stage_w * 0.3))
            comp_h = (evaluate_progression(cs.progressions["abs_height"], i, n_target)
                      if "abs_height" in cs.progressions
                      else (cs.height or stage_h * 0.3))

            cx_px = px + comp_cx * scale
            cy_px = py + comp_cy * scale
            comp_w_px = max(8, comp_w * scale)
            comp_h_px = max(6, comp_h * scale)

            stage_cx_px = px + stage_cx * scale
            stage_cy_px = py + stage_cy * scale
            parts.append(
                f'<line x1="{stage_cx_px:.1f}" y1="{stage_cy_px:.1f}" '
                f'x2="{cx_px:.1f}" y2="{cy_px:.1f}" '
                f'stroke="#F39C12" stroke-width="0.7" '
                f'stroke-dasharray="2,2" opacity="0.4"/>')

            crx = cx_px - comp_w_px / 2
            cry = cy_px - comp_h_px / 2
            parts.append(
                f'<rect x="{crx:.1f}" y="{cry:.1f}" '
                f'width="{comp_w_px:.1f}" height="{comp_h_px:.1f}" '
                f'fill="#F39C12" fill-opacity="0.12" '
                f'stroke="#F39C12" stroke-width="1.2" '
                f'stroke-dasharray="3,2" rx="2"/>')
            parts.append(
                f'<text x="{crx + 2:.1f}" y="{cry + 8:.1f}" '
                f'font-size="6" fill="#E67E22" font-weight="bold">'
                f'{xml_escape(badge)}</text>')

    # Fixed
    stage_positions = []
    for i in range(n_target):
        sx = evaluate_progression(spec.position_x, i, n_target)
        sy = evaluate_progression(spec.position_y, i, n_target)
        sw_s = evaluate_progression(spec.size_cx, i, n_target)
        sh_s = evaluate_progression(spec.size_cy, i, n_target)
        stage_positions.append((sx - sw_s / 2, sy - sh_s / 2,
                                sx + sw_s / 2, sy + sh_s / 2))

    if stage_positions:
        gx = min(s[0] for s in stage_positions)
        gy = min(s[1] for s in stage_positions)
        gx2 = max(s[2] for s in stage_positions)
        gy2 = max(s[3] for s in stage_positions)
        gw = max(1, gx2 - gx)
        gh = max(1, gy2 - gy)
    else:
        gx, gy, gw, gh = 0, 0, slide_w, slide_h

    for fs in spec.fixed:
        purpose = fs.purpose.lower()
        if "title" in purpose and "sub" not in purpose:
            badge, color = "TITLE", "#6A0DAD"
        elif "subtitle" in purpose or "category" in purpose:
            badge, color = "SUB", "#9B59B6"
        elif "description" in purpose:
            badge, color = "DESC", "#7F8C8D"
        else:
            badge, color = "FIXED", "#888"

        fw = max(10, fs.width * scale) if fs.width else 40
        fh = max(8, fs.height * scale) if fs.height else 16
        abs_cx = gx + fs.rel_x * gw + fs.abs_offset_x
        abs_cy = gy + fs.rel_y * gh + fs.abs_offset_y
        fx = px + abs_cx * scale - fw / 2
        fy = py + abs_cy * scale - fh / 2

        parts.append(
            f'<rect x="{fx:.1f}" y="{fy:.1f}" '
            f'width="{fw:.1f}" height="{fh:.1f}" '
            f'fill="{color}" fill-opacity="0.08" '
            f'stroke="{color}" stroke-width="1" '
            f'stroke-dasharray="2,3" rx="2"/>')
        parts.append(
            f'<text x="{fx + 3:.1f}" y="{fy + 10:.1f}" '
            f'font-size="7" fill="{color}" font-weight="bold">'
            f'{badge}</text>')
        if fs.text and fw > 30:
            preview = fs.text[:20] + (".." if len(fs.text) > 20 else "")
            parts.append(
                f'<text x="{fx + fw / 2:.1f}" y="{fy + fh / 2 + 3:.1f}" '
                f'font-size="7" fill="{color}" text-anchor="middle" '
                f'opacity="0.7">{xml_escape(preview)}</text>')


def _render_progression_charts(
    spec: TemplateSpec,
    x: int, y: int, w: int, h: int,
    n_source: int,
    n_target: int,
) -> List[str]:
    """Render progression mini-charts along the bottom."""
    parts = []

    # Collect all progressions to chart
    progs_to_chart = []

    # Spatial progressions
    for sp_name in ("position_x", "position_y", "size_cx", "size_cy"):
        prog = getattr(spec, sp_name)
        if prog.source_values and prog.fit_type != "constant":
            progs_to_chart.append((sp_name, prog, True))

    # Property progressions (only non-trivial ones)
    for name, prog in spec.progressions.items():
        if prog.source_values and prog.fit_type != "constant":
            # Only chart numeric progressions
            if all(isinstance(v, (int, float)) for v in prog.source_values if v is not None):
                progs_to_chart.append((name, prog, False))

    if not progs_to_chart:
        parts.append(
            f'<text x="{x + w // 2}" y="{y + h // 2}" '
            f'font-size="11" fill="#999" text-anchor="middle">'
            f'No varying numeric progressions to chart</text>')
        return parts

    # Color progressions shown as swatches — only actual hex color values
    color_progs = []
    for name, prog in spec.progressions.items():
        if prog.source_values and prog.fit_type != "constant":
            # Check that values are actually hex color strings
            hex_count = sum(
                1 for v in prog.source_values
                if v is not None and isinstance(v, str) and len(v) == 6
                and all(c in '0123456789ABCDEFabcdef' for c in v))
            if hex_count >= 2:
                color_progs.append((name, prog))

    n_charts = len(progs_to_chart) + (1 if color_progs else 0)
    if n_charts == 0:
        return parts

    chart_w = min(200, (w - 20) // max(n_charts, 1))
    chart_inner_h = h - 50

    # Section label
    parts.append(
        f'<text x="{x + 10}" y="{y - 5}" font-size="11" '
        f'fill="#555" font-weight="600">Progressions</text>')

    for ci, (pname, prog, is_spatial) in enumerate(progs_to_chart):
        cx = x + 10 + ci * (chart_w + 15)
        cy = y + 20

        parts.extend(_render_mini_chart(
            pname, prog, cx, cy, chart_w - 10, chart_inner_h,
            n_source, n_target, is_spatial))

    # Color swatches
    if color_progs:
        cx = x + 10 + len(progs_to_chart) * (chart_w + 15)
        cy = y + 20
        parts.extend(_render_color_swatches(
            color_progs, cx, cy, chart_w - 10, chart_inner_h,
            n_source, n_target))

    return parts


def _render_mini_chart(
    name: str,
    prog: Progression,
    x: int, y: int, w: int, h: int,
    n_source: int,
    n_target: int,
    is_spatial: bool,
) -> List[str]:
    """Render a small line chart for a numeric progression."""
    parts = []

    # Chart area
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
        f'fill="white" stroke="#DDD" stroke-width="0.5" rx="3"/>')

    # Label
    display_name = name.replace("_", " ")
    if len(display_name) > 18:
        display_name = display_name[:16] + ".."
    parts.append(
        f'<text x="{x + w // 2}" y="{y - 3}" font-size="8" '
        f'fill="#777" text-anchor="middle">{xml_escape(display_name)}'
        f' ({prog.fit_type})</text>')

    source_vals = [v for v in prog.source_values if isinstance(v, (int, float))]
    if not source_vals:
        return parts

    # Value range
    all_vals = list(source_vals)
    # Also evaluate at target N to show extrapolation
    if n_target != n_source:
        for i in range(n_target):
            v = evaluate_progression(prog, i, n_target)
            if isinstance(v, (int, float)):
                all_vals.append(v)

    v_min = min(all_vals)
    v_max = max(all_vals)
    v_range = v_max - v_min
    if v_range == 0:
        v_range = 1

    pad = 8
    inner_w = w - pad * 2
    inner_h = h - pad * 2

    # Grid lines
    for gi in range(5):
        gy = y + pad + inner_h * gi / 4
        parts.append(
            f'<line x1="{x + pad}" y1="{gy:.1f}" '
            f'x2="{x + w - pad}" y2="{gy:.1f}" '
            f'stroke="{_GRID}" stroke-width="0.5"/>')

    # Source points (dots)
    src_points = []
    for i, v in enumerate(source_vals):
        px = x + pad + inner_w * i / max(n_source - 1, 1)
        py_val = y + pad + inner_h * (1 - (v - v_min) / v_range)
        src_points.append((px, py_val))
        parts.append(
            f'<circle cx="{px:.1f}" cy="{py_val:.1f}" r="3" '
            f'fill="#3498DB" stroke="white" stroke-width="1"/>')

    # Source line
    if len(src_points) > 1:
        line_pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in src_points)
        parts.append(
            f'<polyline points="{line_pts}" '
            f'fill="none" stroke="#3498DB" stroke-width="1.5"/>')

    # Evaluated curve (dashed, in a different color if extrapolating)
    eval_points = []
    n_eval = max(n_target, n_source) * 3  # smooth curve
    max_idx = max(n_target, n_source) - 1
    for ei in range(n_eval + 1):
        t_idx = ei * max_idx / n_eval
        # Evaluate as if at total = max(n_target, n_source)
        eval_total = max(n_target, n_source)
        stage_i = round(t_idx) if t_idx == int(t_idx) else t_idx
        # Use integer index evaluation
        if ei <= n_eval:
            idx_f = ei * max_idx / n_eval
            idx_int = min(int(round(idx_f)), max_idx)
            v = evaluate_progression(prog, idx_int, eval_total)
            if isinstance(v, (int, float)):
                epx = x + pad + inner_w * idx_int / max(max_idx, 1)
                epy = y + pad + inner_h * (1 - (v - v_min) / v_range)
                eval_points.append((epx, epy))

    # De-duplicate consecutive identical x positions
    if eval_points:
        unique_pts = [eval_points[0]]
        for pt in eval_points[1:]:
            if abs(pt[0] - unique_pts[-1][0]) > 0.5:
                unique_pts.append(pt)
        if len(unique_pts) > 1:
            eval_line = " ".join(f"{px:.1f},{py:.1f}" for px, py in unique_pts)
            is_extrapolating = n_target != n_source
            stroke_color = "#E74C3C" if is_extrapolating else "#2ECC71"
            parts.append(
                f'<polyline points="{eval_line}" '
                f'fill="none" stroke="{stroke_color}" '
                f'stroke-width="1" stroke-dasharray="3,2"/>')

    # Fit quality annotation
    r2_color = "#2ECC71" if prog.r_squared >= 0.99 else (
        "#F39C12" if prog.r_squared >= 0.9 else "#E74C3C")
    parts.append(
        f'<text x="{x + w - 4}" y="{y + h - 3}" font-size="7" '
        f'fill="{r2_color}" text-anchor="end">R2={prog.r_squared:.3f}</text>')

    return parts


def _render_color_swatches(
    color_progs: List[Tuple[str, Progression]],
    x: int, y: int, w: int, h: int,
    n_source: int,
    n_target: int,
) -> List[str]:
    """Render color progression as swatches."""
    parts = []

    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
        f'fill="white" stroke="#DDD" stroke-width="0.5" rx="3"/>')
    parts.append(
        f'<text x="{x + w // 2}" y="{y - 3}" font-size="8" '
        f'fill="#777" text-anchor="middle">Color Progressions</text>')

    swatch_h = min(16, (h - 20) // max(len(color_progs), 1))
    pad = 6

    for pi, (pname, prog) in enumerate(color_progs):
        sy = y + pad + pi * (swatch_h + 12)

        # Label
        parts.append(
            f'<text x="{x + pad}" y="{sy}" font-size="7" fill="#999">'
            f'{xml_escape(pname)}</text>')
        sy += 4

        # Source swatches
        swatch_w = min(24, (w - pad * 2) // max(n_target, 1))
        for i in range(n_target):
            val = evaluate_progression(prog, i, n_target)
            if val and isinstance(val, str) and len(val) == 6:
                sx = x + pad + i * (swatch_w + 2)
                parts.append(
                    f'<rect x="{sx}" y="{sy}" '
                    f'width="{swatch_w}" height="{swatch_h}" '
                    f'fill="#{val}" stroke="#CCC" stroke-width="0.5" rx="2"/>')
                # Stage number
                parts.append(
                    f'<text x="{sx + swatch_w / 2:.0f}" '
                    f'y="{sy + swatch_h + 8:.0f}" '
                    f'font-size="6" fill="#AAA" text-anchor="middle">'
                    f'{i + 1}</text>')

    return parts


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

def _companion_badge(purpose: str) -> str:
    """Short badge string for a companion's purpose."""
    p = purpose.lower()
    if "icon" in p:
        return "ICN"
    if "label" in p or "identifier" in p:
        return "LBL"
    if "description" in p:
        return "DSC"
    if "number" in p or "badge" in p:
        return "NUM"
    if "ring" in p or "circle" in p or "background" in p:
        return "BG"
    if "bullet" in p or "indicator" in p:
        return "IND"
    if "title" in p:
        return "TTL"
    if purpose:
        # First word, truncated
        word = purpose.split()[0][:4].upper()
        return word
    return "C"


def _max_roundtrip_error(prog: Progression, n: int) -> float:
    """Compute max roundtrip error for a progression."""
    if not prog.source_values:
        return 0.0
    max_err = 0.0
    for i in range(min(n, len(prog.source_values))):
        predicted = evaluate_progression(prog, i, n)
        actual = prog.source_values[i]
        if isinstance(actual, (int, float)) and isinstance(predicted, (int, float)):
            if actual != 0:
                err = abs(predicted - actual) / abs(actual)
            else:
                err = abs(predicted - actual)
            max_err = max(max_err, err)
    return max_err


def _compute_accuracy_summary(spec: TemplateSpec, n: int) -> str:
    """One-line accuracy summary."""
    # Spatial roundtrip
    spatial_ok = True
    for sp_name in ("position_x", "position_y", "size_cx", "size_cy"):
        prog = getattr(spec, sp_name)
        if _max_roundtrip_error(prog, n) >= 0.001:
            spatial_ok = False

    # Property roundtrip
    prop_total = len(spec.progressions)
    prop_pass = 0
    for prog in spec.progressions.values():
        if not prog.source_values:
            prop_pass += 1
            continue
        ok = True
        for i in range(min(n, len(prog.source_values))):
            if evaluate_progression(prog, i, n) != prog.source_values[i]:
                ok = False
                break
        if ok:
            prop_pass += 1

    parts = []
    parts.append(f"Spatial: {'PASS' if spatial_ok else 'FAIL'}")
    parts.append(f"Properties: {prop_pass}/{prop_total} roundtrip")
    parts.append(f"Companions: {len(spec.companions)} specs")
    parts.append(f"Fixed: {len(spec.fixed)} specs")
    parts.append(f"Variables: {len(spec.variables)}")
    nested = getattr(spec, 'nested_templates', {})
    if nested:
        for pidx, ns in nested.items():
            parts.append(
                f"Nested@S{pidx + 1}: {ns.source_stage_count} stages, "
                f"{len(ns.companions)} comp")
    return "  |  ".join(parts)


# ---------------------------------------------------------------------------
#  CLI
# ---------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    output_dir = None
    target_n = None
    pptx_paths = []

    i = 0
    while i < len(args):
        if args[i] == '--output-dir' and i + 1 < len(args):
            output_dir = args[i + 1]
            i += 2
        elif args[i] == '--target-n' and i + 1 < len(args):
            target_n = int(args[i + 1])
            i += 2
        else:
            pptx_paths.append(args[i])
            i += 1

    if not pptx_paths:
        print("Usage: python scripts/visualize_learn.py <pptx>... "
              "[--output-dir DIR] [--target-n N]")
        sys.exit(1)

    for path in pptx_paths:
        if not Path(path).exists():
            print(f"File not found: {path}")
            continue

        name = Path(path).stem
        suffix = f"_n{target_n}" if target_n else ""
        if output_dir:
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            out = str(Path(output_dir) / f"{name}_learn{suffix}.svg")
        else:
            out = f"{name}_learn{suffix}.svg"

        visualize_learn(path, out, target_n)


if __name__ == "__main__":
    main()
