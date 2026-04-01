"""Slide Theme Model — extract color palette and visual context.

Analyzes the actual fill colors, gradients, and visual properties of all
elements to build a theme model. This provides:

1. Color palette: the distinct colors used across the slide
2. Stage color sequence: per-stage color with progression type
3. Background vs content distinction: which colors are structural
4. Theme context: overall visual language of the slide

All derived from the slide's own XML data (Rule 12). No type knowledge (Rule 11).
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .types import DetectionResult, ElementRecord


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def compute_slide_theme(
    result: DetectionResult,
    elements: List[ElementRecord],
    slide_w: int,
    slide_h: int,
) -> Dict[str, Any]:
    """Compute the slide theme model from detection results.

    Args:
        result: DetectionResult with stages, companions, fixed identified.
        elements: Full flat element list.
        slide_w, slide_h: Slide dimensions in EMU.

    Returns:
        Dict with:
            palette: List[str] — distinct hex colors used
            stage_colors: List[Optional[str]] — per-stage primary color
            color_progression: Dict — {type, description, confidence}
            background_color: Optional[str] — dominant fixed/background color
            content_colors: List[str] — colors used by stages
            fill_distribution: Dict — counts of fill types across elements
    """
    # Extract all colors from all elements
    all_colors = _collect_all_colors(elements)

    # Stage colors
    stage_colors = _extract_stage_colors(result.stages)

    # Fixed/background colors
    fixed_colors = _extract_element_colors(result.fixed)
    background_color = _detect_background_color(result.fixed, slide_w, slide_h)

    # Color progression across stages
    color_prog = _analyze_color_progression(stage_colors)

    # Build palette (distinct colors, ordered by frequency)
    palette = _build_palette(all_colors)

    # Fill type distribution
    fill_dist = _fill_type_distribution(elements)

    # Content colors (stage colors minus background)
    content_colors = [c for c in stage_colors if c is not None]
    if background_color:
        content_colors = [c for c in content_colors if c != background_color]

    return {
        'palette': palette,
        'stage_colors': stage_colors,
        'color_progression': color_prog,
        'background_color': background_color,
        'content_colors': list(dict.fromkeys(content_colors)),  # dedupe, preserve order
        'fill_distribution': fill_dist,
    }


# ---------------------------------------------------------------------------
#  Color extraction
# ---------------------------------------------------------------------------

def _collect_all_colors(elements: List[ElementRecord]) -> List[str]:
    """Collect all fill colors from all elements."""
    colors = []
    for el in elements:
        c = el.metadata.get('fill_color')
        if c and len(c) == 6:
            colors.append(c)
    return colors


def _extract_stage_colors(
    stages: List[List[ElementRecord]],
) -> List[Optional[str]]:
    """Get primary fill color per stage.

    For each stage, takes the color of the largest element (by area)
    that has a fill color. This is the visually dominant color.
    """
    result = []
    for stage_els in stages:
        # Sort by area descending, pick first with a color
        sorted_els = sorted(stage_els, key=lambda e: e.bbox.area, reverse=True)
        color = None
        for el in sorted_els:
            c = el.metadata.get('fill_color')
            if c and len(c) == 6:
                color = c
                break
        result.append(color)
    return result


def _extract_element_colors(
    elements: List[ElementRecord],
) -> List[str]:
    """Get colors from a list of elements."""
    colors = []
    for el in elements:
        c = el.metadata.get('fill_color')
        if c and len(c) == 6:
            colors.append(c)
    return colors


def _detect_background_color(
    fixed_elements: List[ElementRecord],
    slide_w: int,
    slide_h: int,
) -> Optional[str]:
    """Identify the background color from fixed elements.

    The background is typically the largest fixed element that covers
    a significant portion of the slide. If none found, returns None.
    """
    slide_area = float(slide_w) * float(slide_h)
    if slide_area <= 0:
        return None

    # Find the largest fixed element with a color
    candidates = []
    for el in fixed_elements:
        c = el.metadata.get('fill_color')
        if c and len(c) == 6:
            coverage = el.bbox.area / slide_area
            candidates.append((coverage, c))

    if not candidates:
        return None

    # The largest fixed element covering >20% of the slide is likely background
    candidates.sort(reverse=True)
    best_coverage, best_color = candidates[0]

    # Require significant coverage — a small fixed element isn't background
    if best_coverage > 0.2:
        return best_color

    return None


# ---------------------------------------------------------------------------
#  Color progression analysis
# ---------------------------------------------------------------------------

def _analyze_color_progression(
    stage_colors: List[Optional[str]],
) -> Dict[str, Any]:
    """Analyze how colors change across the ordered stage sequence.

    Detects:
    - fixed: all same color
    - darkening: luminance decreases
    - lightening: luminance increases
    - hue_rotation: hue shifts consistently
    - palette_cycle: repeating color pattern
    - custom: no detectable pattern
    """
    valid = [(i, c) for i, c in enumerate(stage_colors) if c is not None]
    if len(valid) < 2:
        return {'type': 'unknown', 'description': 'insufficient color data',
                'confidence': 0.0}

    colors_hex = [c for _, c in valid]
    hsls = [_hex_to_hsl(c) for c in colors_hex]

    # Check fixed (all same color)
    if len(set(colors_hex)) == 1:
        return {'type': 'fixed', 'description': f'all stages use #{colors_hex[0]}',
                'confidence': 1.0, 'color': colors_hex[0]}

    # Check luminance progression
    lums = [hsl[2] for hsl in hsls]
    lum_result = _check_monotonic(lums)
    if lum_result is not None:
        direction = 'darkening' if lum_result == 'decreasing' else 'lightening'
        return {
            'type': direction,
            'description': f'luminance {lum_result} from {lums[0]:.2f} to {lums[-1]:.2f}',
            'confidence': _monotonic_confidence(lums),
            'start_luminance': lums[0],
            'end_luminance': lums[-1],
        }

    # Check hue rotation
    hue_result = _check_hue_rotation_prog(hsls)
    if hue_result is not None:
        return hue_result

    # Check palette cycle
    cycle_result = _check_palette_cycle(colors_hex)
    if cycle_result is not None:
        return cycle_result

    # Custom: no pattern detected
    return {
        'type': 'custom',
        'description': 'no consistent color pattern',
        'confidence': 0.0,
        'colors': colors_hex,
    }


def _check_monotonic(values: List[float]) -> Optional[str]:
    """Check if a sequence is monotonically increasing or decreasing."""
    if len(values) < 2:
        return None

    diffs = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    n_inc = sum(1 for d in diffs if d > 0.01)
    n_dec = sum(1 for d in diffs if d < -0.01)
    n_flat = sum(1 for d in diffs if abs(d) <= 0.01)
    total = len(diffs)

    # Allow minor violations (75% monotonic)
    if (n_inc + n_flat) / total >= 0.75 and n_inc > 0:
        return 'increasing'
    if (n_dec + n_flat) / total >= 0.75 and n_dec > 0:
        return 'decreasing'
    return None


def _monotonic_confidence(values: List[float]) -> float:
    """Compute confidence of a monotonic sequence."""
    if len(values) < 2:
        return 0.0

    diffs = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    if all(d >= 0 for d in diffs) or all(d <= 0 for d in diffs):
        return 0.9
    # Count violations
    signs = [1 if d > 0 else (-1 if d < 0 else 0) for d in diffs]
    dominant = max(signs.count(1), signs.count(-1))
    return dominant / len(signs)


def _check_hue_rotation_prog(
    hsls: List[Tuple[float, float, float]],
) -> Optional[Dict[str, Any]]:
    """Check for consistent hue rotation across stages."""
    # Filter out near-gray colors (low saturation)
    colored = [(i, hsl) for i, hsl in enumerate(hsls) if hsl[1] > 0.1]
    if len(colored) < 3:
        return None

    hues = [hsl[0] for _, hsl in colored]

    # Compute hue gaps (accounting for wraparound)
    gaps = []
    for i in range(len(hues) - 1):
        gap = hues[i + 1] - hues[i]
        # Normalize to [-180, 180]
        while gap > 180:
            gap -= 360
        while gap < -180:
            gap += 360
        gaps.append(gap)

    if not gaps:
        return None

    # Check if gaps are consistent (same sign and similar magnitude)
    mean_gap = sum(gaps) / len(gaps)
    if abs(mean_gap) < 10:  # less than 10 degrees per step — not a rotation
        return None

    # CV of gaps
    var = sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)
    std = math.sqrt(var)
    cv = std / abs(mean_gap) if abs(mean_gap) > 0 else float('inf')

    if cv < 0.5:  # reasonably consistent rotation
        direction = 'clockwise' if mean_gap > 0 else 'counterclockwise'
        return {
            'type': 'hue_rotation',
            'description': f'hue rotates {direction} ~{abs(mean_gap):.0f}° per stage',
            'confidence': 1.0 / (1.0 + cv),
            'hue_step': mean_gap,
            'direction': direction,
        }

    return None


def _check_palette_cycle(colors: List[str]) -> Optional[Dict[str, Any]]:
    """Check if colors follow a repeating cycle pattern."""
    if len(colors) < 4:
        return None

    # Try cycle periods 2 to len/2
    for period in range(2, len(colors) // 2 + 1):
        cycle = colors[:period]
        matches = 0
        total = 0
        for i, c in enumerate(colors):
            expected = cycle[i % period]
            total += 1
            if c == expected:
                matches += 1

        accuracy = matches / total if total > 0 else 0.0
        if accuracy >= 0.8:
            return {
                'type': 'palette_cycle',
                'description': f'repeating {period}-color cycle',
                'confidence': accuracy,
                'cycle_colors': cycle,
                'cycle_length': period,
            }

    return None


# ---------------------------------------------------------------------------
#  Palette and distribution
# ---------------------------------------------------------------------------

def _build_palette(all_colors: List[str]) -> List[str]:
    """Build a distinct color palette ordered by frequency.

    Groups similar colors (within a perceptual distance threshold)
    before counting.
    """
    if not all_colors:
        return []

    # Group similar colors using simple hex distance
    groups: List[List[str]] = []
    used = set()

    for c in all_colors:
        if c in used:
            # Find which group it belongs to
            for g in groups:
                if c in g:
                    break
            continue

        # Start new group
        group = [c]
        for other in all_colors:
            if other != c and other not in used:
                if _hex_distance(c, other) < 30:  # perceptual similarity
                    group.append(other)
                    used.add(other)
        groups.append(group)
        used.add(c)

    # Representative = most common in each group, ordered by group size
    reps = []
    for g in sorted(groups, key=len, reverse=True):
        counter = Counter(g)
        rep = counter.most_common(1)[0][0]
        reps.append(rep)

    return reps


def _hex_distance(c1: str, c2: str) -> float:
    """Simple RGB Euclidean distance between two hex colors."""
    r1, g1, b1 = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
    r2, g2, b2 = int(c2[0:2], 16), int(c2[2:4], 16), int(c2[4:6], 16)
    return math.sqrt((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2)


def _fill_type_distribution(elements: List[ElementRecord]) -> Dict[str, int]:
    """Count fill types across all elements."""
    dist: Dict[str, int] = {}
    for el in elements:
        ft = el.metadata.get('fill_type', 'unknown')
        dist[ft] = dist.get(ft, 0) + 1
    return dist


# ---------------------------------------------------------------------------
#  Color utilities
# ---------------------------------------------------------------------------

def _hex_to_hsl(hex_color: str) -> Tuple[float, float, float]:
    """Convert hex RGB to HSL."""
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0

    max_c = max(r, g, b)
    min_c = min(r, g, b)
    l = (max_c + min_c) / 2.0

    if max_c == min_c:
        h = s = 0.0
    else:
        d = max_c - min_c
        s = d / (2.0 - max_c - min_c) if l > 0.5 else d / (max_c + min_c)

        if max_c == r:
            h = (g - b) / d + (6.0 if g < b else 0.0)
        elif max_c == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h *= 60.0

    return (h, s, l)
