"""Rule 13: Honest confidence reporting.

Computes confidence score, generates SVG overlay for visual validation,
and produces CLI text report.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .types import (BBox, CandidateGrouping, CompanionRecord,
                    ConnectorRecord, DetectionResult, ElementRecord)


def build_report(stages: List[List[ElementRecord]],
                 companions: List[CompanionRecord],
                 connectors: List[ConnectorRecord],
                 fixed: List[ElementRecord],
                 best: CandidateGrouping,
                 alternatives: List[CandidateGrouping],
                 all_elements: List[ElementRecord],
                 slide_w: int, slide_h: int) -> DetectionResult:
    """Build DetectionResult with confidence scoring.

    Confidence = gap between best and second-best candidate scores.
    Large gap = high confidence (clear winner).
    Small gap = low confidence (ambiguous detection).
    """
    # Confidence from multiple convergent signals (Rule 13).
    # 1. Score gap: large gap between best and runner-up = clear winner.
    # 2. Pattern quality: how well the data fits the detected pattern.
    # 3. Stage count: more stages = more evidence for the pattern.
    # These are blended using their own variance (data-derived weighting).

    signals = []

    # Signal 1: Score gap (discriminability)
    if len(alternatives) >= 2:
        gap = alternatives[0].combined_score - alternatives[1].combined_score
        max_score = alternatives[0].combined_score
        gap_signal = min(gap / max_score, 1.0) if max_score > 0 else 0.0
    elif len(alternatives) == 1:
        gap_signal = 1.0  # no competition = maximum discriminability
    else:
        gap_signal = 0.0
    signals.append(gap_signal)

    # Signal 2: Pattern quality (how well the data fits)
    signals.append(min(best.pattern_score, 1.0))

    # Signal 3: Stage count evidence (log-scaled)
    n_stages = len(stages)
    if n_stages >= 2:
        count_signal = math.log2(n_stages) / math.log2(n_stages + 1)
    else:
        count_signal = 0.0
    signals.append(count_signal)

    # Blend signals by their variance (signals that agree get
    # higher weight; high variance means disagreement).
    # This is the "convergent confidence" principle.
    mean_sig = sum(signals) / len(signals)
    sig_variance = sum((s - mean_sig)**2 for s in signals) / len(signals)

    # When signals converge (low variance), confidence is near the mean.
    # When they diverge, confidence drops. The penalty factor uses
    # the variance directly — no arbitrary constant.
    convergence = 1.0 / (1.0 + sig_variance)
    confidence = mean_sig * convergence

    return DetectionResult(
        stages=stages,
        companions=companions,
        connectors=connectors,
        fixed=fixed,
        pattern_type=best.pattern_type,
        pattern_params=best.pattern_params,
        confidence=confidence,
        alternatives=alternatives,
        all_elements=all_elements,
    )


# ---------------------------------------------------------------------------
#  SVG overlay for visual validation
# ---------------------------------------------------------------------------

_STAGE_COLORS = [
    '#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4',
    '#FFEAA7', '#DDA0DD', '#98D8C8', '#F7DC6F',
    '#BB8FCE', '#85C1E9', '#F8C471', '#82E0AA',
]


def render_svg(result: DetectionResult, slide_w: int, slide_h: int,
               scale: float = 0.0) -> str:
    """Render detection result as SVG overlay.

    Stages are colored rectangles with labels.
    Companions are dashed outlines with anchor lines.
    Connectors are dotted outlines.
    Fixed elements are grey.

    Args:
        result: DetectionResult from detect_slide().
        slide_w, slide_h: Slide dimensions in EMU.
        scale: Scale factor EMU→px. 0 = auto (fits to ~1300px wide).

    Returns:
        SVG string.
    """
    if scale <= 0:
        scale = 1300.0 / slide_w if slide_w > 0 else 0.0001
    sw = int(slide_w * scale)
    sh = int(slide_h * scale)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{sw}" height="{sh}" viewBox="0 0 {sw} {sh}">',
        f'<rect width="{sw}" height="{sh}" fill="white"/>',
    ]

    # Scaled sizes for labels and strokes
    font_sm = max(8, int(sh * 0.015))
    font_lg = max(10, int(sh * 0.02))
    stroke_w = max(1, round(sw * 0.0015))
    stroke_thin = max(1, round(sw * 0.001))
    dash_a = f'{max(3, stroke_w * 2)},{max(2, stroke_w)}'
    dash_b = f'{max(2, stroke_w)},{max(2, stroke_w)}'

    def _rect(bbox: BBox, color: str, label: str = '',
              dash: str = '', opacity: float = 0.3) -> str:
        x = int(bbox.x * scale)
        y = int(bbox.y * scale)
        w = max(1, int(bbox.cx * scale))
        h = max(1, int(bbox.cy * scale))
        style = f'fill:{color};fill-opacity:{opacity};stroke:{color};stroke-width:{stroke_w}'
        if dash:
            style += f';stroke-dasharray:{dash}'
        r = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" style="{style}"/>'
        if label:
            tx = x + 3
            ty = y + font_sm + 2
            r += (f'<text x="{tx}" y="{ty}" font-size="{font_sm}" '
                  f'fill="{color}" font-weight="bold">{label}</text>')
        return r

    # Draw fixed elements (grey, semi-transparent)
    for el in result.fixed:
        parts.append(_rect(el.bbox, '#999999', opacity=0.1))

    # Draw stages (colored)
    for i, stage_els in enumerate(result.stages):
        color = _STAGE_COLORS[i % len(_STAGE_COLORS)]
        for el in stage_els:
            parts.append(_rect(el.bbox, color, f'S{i+1}', opacity=0.3))

    # Draw companions (dashed, with anchor line)
    for comp in result.companions:
        el = comp.element
        color = _STAGE_COLORS[comp.anchor_stage % len(_STAGE_COLORS)]
        parts.append(_rect(el.bbox, color, 'C', dash=dash_a, opacity=0.2))
        # Draw line to anchor stage
        if comp.anchor_stage < len(result.stages) and result.stages[comp.anchor_stage]:
            anchor = result.stages[comp.anchor_stage][0]
            x1 = int(el.bbox.center_x * scale)
            y1 = int(el.bbox.center_y * scale)
            x2 = int(anchor.bbox.center_x * scale)
            y2 = int(anchor.bbox.center_y * scale)
            parts.append(
                f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                f'stroke="{color}" stroke-width="{stroke_thin}" '
                f'stroke-dasharray="{dash_b}" opacity="0.5"/>')

    # Draw connectors (dotted)
    for conn in result.connectors:
        el = conn.element
        parts.append(_rect(el.bbox, '#FF8C00', 'X', dash=dash_b, opacity=0.2))

    # Info box
    parts.append(
        f'<text x="10" y="{sh - font_lg * 3}" font-size="{font_lg}" fill="black">'
        f'Stages: {len(result.stages)} | '
        f'Companions: {len(result.companions)} | '
        f'Connectors: {len(result.connectors)} | '
        f'Fixed: {len(result.fixed)}'
        f'</text>')
    parts.append(
        f'<text x="10" y="{sh - font_lg}" font-size="{font_lg}" fill="black">'
        f'Pattern: {result.pattern_type} | '
        f'Confidence: {result.confidence:.0%}'
        f'</text>')

    parts.append('</svg>')
    return '\n'.join(parts)


# ---------------------------------------------------------------------------
#  CLI text report
# ---------------------------------------------------------------------------

def text_report(result: DetectionResult, slide_w: int, slide_h: int) -> str:
    """Generate CLI text report of detection results."""
    lines = [
        '=' * 60,
        'DETECTION REPORT',
        '=' * 60,
        f'Total elements:  {len(result.all_elements)}',
        f'Stages:          {len(result.stages)}',
        f'Companions:      {len(result.companions)}',
        f'Connectors:      {len(result.connectors)}',
        f'Fixed:           {len(result.fixed)}',
        f'Pattern:         {result.pattern_type}',
        f'Confidence:      {result.confidence:.1%}',
        '',
    ]

    # Stage details
    for i, stage_els in enumerate(result.stages):
        el_desc = ', '.join(
            f'{el.tag}({el.metadata.get("preset_geom", "?")})'
            for el in stage_els)
        bbox = stage_els[0].bbox if stage_els else BBox(0, 0, 0, 0)
        lines.append(
            f'  Stage {i+1}: [{el_desc}] '
            f'at ({bbox.x}, {bbox.y}) size ({bbox.cx}, {bbox.cy})')

    if result.companions:
        lines.append('')
        lines.append('Companions:')
        for comp in result.companions:
            el = comp.element
            lines.append(
                f'  {el.tag}({el.metadata.get("preset_geom", "?")}) '
                f'-> Stage {comp.anchor_stage + 1} '
                f'offset ({comp.offset_x:.2f}, {comp.offset_y:.2f})')

    if result.connectors:
        lines.append('')
        lines.append('Connectors:')
        for conn in result.connectors:
            el = conn.element
            lines.append(
                f'  {el.tag} Stage {conn.from_stage + 1} -> '
                f'Stage {conn.to_stage + 1}')

    # Alternatives
    if len(result.alternatives) > 1:
        lines.append('')
        lines.append('Alternative candidates:')
        for i, alt in enumerate(result.alternatives):
            marker = ' <-- SELECTED' if i == 0 else ''
            n_stages = len(alt.stage_indices)
            lines.append(
                f'  #{i+1}: {n_stages} stages, '
                f'similarity={alt.similarity_score:.2f}, '
                f'pattern={alt.pattern_type}({alt.pattern_score:.2f}), '
                f'combined={alt.combined_score:.3f}{marker}')

    # Stage progression
    prog = result.progression
    if prog:
        lines.append('')
        lines.append('Stage Progression:')
        order = prog.get('stage_order', [])
        flow = prog.get('flow_direction', 'unknown')
        p_conf = prog.get('progression_confidence', 0.0)
        lines.append(f'  Order: {[i+1 for i in order]}')
        lines.append(f'  Flow:  {flow}')
        lines.append(f'  Confidence: {p_conf:.1%}')

        # Slide context from vision
        ctx = prog.get('slide_context', {})
        if ctx:
            topic = ctx.get('topic', '')
            domain = ctx.get('domain', '')
            ctype = ctx.get('content_type', '')
            real = ctx.get('has_real_content', None)
            if topic:
                lines.append(f'  Context: {topic} ({domain}, {ctype})')
                if real is not None:
                    lines.append(f'  Real content: {real}')

        details = prog.get('signal_details', {})
        if details:
            active = [(k, v) for k, v in details.items()
                      if v.get('confidence', 0) > 0]
            if active:
                lines.append('  Signals:')
                for name, info in active:
                    lines.append(
                        f'    {name}: conf={info["confidence"]:.2f}')

    # Slide theme
    theme = result.theme
    if theme:
        lines.append('')
        lines.append('Slide Theme:')
        palette = theme.get('palette', [])
        if palette:
            lines.append(f'  Palette: {["#" + c for c in palette[:8]]}')

        stage_colors = theme.get('stage_colors', [])
        if any(c is not None for c in stage_colors):
            color_strs = [f'#{c}' if c else '?' for c in stage_colors]
            lines.append(f'  Stage colors: {color_strs}')

        cp = theme.get('color_progression', {})
        if cp and cp.get('type') != 'unknown':
            lines.append(
                f'  Color progression: {cp.get("type", "?")} '
                f'({cp.get("description", "")})')

        bg = theme.get('background_color')
        if bg:
            lines.append(f'  Background: #{bg}')

        fill_dist = theme.get('fill_distribution', {})
        if fill_dist:
            lines.append(f'  Fill types: {fill_dist}')

    # Confidence assessment
    lines.append('')
    if result.confidence > 0.7:
        lines.append('Assessment: HIGH confidence — clear winner')
    elif result.confidence > 0.3:
        lines.append('Assessment: MEDIUM confidence — review recommended')
    else:
        lines.append('Assessment: LOW confidence — user confirmation needed')

    lines.append('=' * 60)
    return '\n'.join(lines)
