"""Stage Progression Model — determine stage order from the slide's own data.

Combines multiple independent signals to determine where stages start,
which direction they flow, and what ordering they follow. Every signal
is derived from the slide's own data (Rule 12). No type knowledge (Rule 11).

Signals (each contributes a score per candidate ordering):
1. Text indicators: explicit numbers ("01", "Step 1", "A") in element text
2. Size progression: monotonic area change implies direction (large→small)
3. Color progression: luminance/hue sequence implies direction
4. Connector direction: cxnSp start→end refs define a directed graph
5. Spatial reading order: left→right or top→bottom (culture default)

The model produces:
- stage_order: List[int] mapping position → stage index
- flow_direction: str describing the spatial flow
- progression_confidence: float (0-1) indicating how consistent the signals are
- signal_details: Dict showing what each signal contributed
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from .types import BBox, CandidateGrouping, DetectionResult, ElementRecord


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def compute_stage_progression(
    result: DetectionResult,
    elements: List[ElementRecord],
    vision_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute the stage progression model from detection results.

    Args:
        result: DetectionResult with stages already identified.
        elements: Full flat element list.
        vision_data: Optional vision response dict (for semantic ordering).

    Returns:
        Dict with:
            stage_order: List[int] — position → stage index
            flow_direction: str — spatial flow description
            progression_confidence: float — 0-1
            signal_details: Dict — per-signal breakdown
            slide_context: Dict — topic, domain, content type (from vision)
    """
    n = len(result.stages)
    if n < 2:
        return {
            'stage_order': list(range(n)),
            'flow_direction': 'none',
            'progression_confidence': 1.0 if n <= 1 else 0.0,
            'signal_details': {},
        }

    # Compute all signals
    text_order, text_conf = _text_indicator_signal(result.stages, elements)
    size_order, size_conf = _size_progression_signal(result.stages)
    color_order, color_conf = _color_progression_signal(result.stages, elements)
    connector_order, conn_conf = _connector_direction_signal(
        result.stages, result.connectors, elements)
    spatial_order, spatial_conf = _spatial_reading_signal(
        result.stages, result.pattern_type, result.pattern_params)

    # Semantic ordering from vision (highest priority when confident)
    semantic_order, semantic_conf = _semantic_ordering_signal(
        n, vision_data)

    # Collect all signals with their confidence weights
    signals = [
        ('semantic_context', semantic_order, semantic_conf),
        ('text_indicators', text_order, text_conf),
        ('size_progression', size_order, size_conf),
        ('color_progression', color_order, color_conf),
        ('connector_direction', connector_order, conn_conf),
        ('spatial_reading', spatial_order, spatial_conf),
    ]

    # Filter to signals that produced a valid ordering
    active = [(name, order, conf) for name, order, conf in signals
              if order is not None and conf > 0.0]

    if not active:
        # No signal has any opinion — use spatial default
        default_order = list(range(n))
        return {
            'stage_order': default_order,
            'flow_direction': _describe_flow(result.stages, default_order,
                                              result.pattern_type),
            'progression_confidence': 0.0,
            'signal_details': {name: {'order': None, 'confidence': 0.0}
                               for name, _, _ in signals},
        }

    # Vote: use confidence-weighted agreement to pick the best ordering.
    # Each signal votes for its ordering. The ordering that accumulates
    # the most confidence weight wins.
    # Group orderings by equivalence (same permutation)
    order_groups: Dict[tuple, float] = {}
    for name, order, conf in active:
        key = tuple(order)
        order_groups[key] = order_groups.get(key, 0.0) + conf

    best_key = max(order_groups, key=order_groups.get)
    best_order = list(best_key)
    best_weight = order_groups[best_key]
    total_weight = sum(conf for _, _, conf in active)

    # Progression confidence = fraction of weighted votes agreeing
    progression_confidence = best_weight / total_weight if total_weight > 0 else 0.0

    # Priority chain: semantic > text indicators > vote winner
    # Semantic ordering from vision (domain knowledge) is the strongest
    # signal when confident — "Qualify Leads" before "Present" regardless
    # of spatial arrangement.
    # Accept semantic ordering when it's better than chance (> 0.5).
    # Accept text ordering only when it's clearly confident (> 0.5 and
    # stronger than the vote winner). These are natural thresholds:
    # 0.5 = better than random.
    if semantic_order is not None and semantic_conf > 0.5:
        best_order = semantic_order
        progression_confidence = max(progression_confidence, semantic_conf)
    elif text_order is not None and text_conf > 0.5:
        best_order = text_order
        progression_confidence = max(progression_confidence, text_conf)

    flow_direction = _describe_flow(result.stages, best_order,
                                     result.pattern_type)

    # Include slide context if available (flattened fields)
    slide_context = {}
    if vision_data:
        slide_context = {
            'topic': vision_data.get('slide_topic', ''),
            'domain': vision_data.get('slide_domain', ''),
            'content_type': vision_data.get('slide_content_type', ''),
            'has_real_content': vision_data.get('has_real_content', True),
        }

    return {
        'stage_order': best_order,
        'flow_direction': flow_direction,
        'progression_confidence': progression_confidence,
        'signal_details': {
            name: {'order': order, 'confidence': conf}
            for name, order, conf in signals
        },
        'slide_context': slide_context,
    }


# ---------------------------------------------------------------------------
#  Signal 0: Semantic ordering (from vision domain knowledge)
# ---------------------------------------------------------------------------

def _semantic_ordering_signal(
    n_stages: int,
    vision_data: Optional[Dict[str, Any]],
) -> Tuple[Optional[List[int]], float]:
    """Extract semantic stage ordering from vision's domain knowledge.

    Vision reads the text content on each stage and uses domain knowledge
    to determine the logical sequence: "Find Leads" → "Qualify" → "Present"
    → "Close the Deal".

    This is the strongest ordering signal when available with high confidence,
    because it reflects the actual meaning of the content rather than just
    spatial or visual properties.
    """
    if vision_data is None:
        return None, 0.0

    # Read flattened schema fields
    ordered = vision_data.get('semantic_stage_order', [])
    confidence = vision_data.get('semantic_order_confidence', 0)
    source = vision_data.get('semantic_order_source', 'indeterminate')

    # Don't trust if confidence is low or source is just spatial
    if confidence < 5 or source in ('spatial_only', 'indeterminate'):
        return None, 0.0

    if not ordered or not isinstance(ordered, list) or len(ordered) < 2:
        return None, 0.0

    # Convert 1-based vision stage numbers to 0-based indices
    order = [s - 1 for s in ordered if isinstance(s, int) and 1 <= s <= n_stages]

    if len(order) < 2:
        return None, 0.0

    # Add any missing stages at the end
    covered = set(order)
    for i in range(n_stages):
        if i not in covered:
            order.append(i)

    # Scale confidence from 1-10 to 0-1, with a floor
    # domain_knowledge and causal_chain get a boost
    norm_conf = confidence / 10.0
    if source in ('domain_knowledge', 'causal_chain'):
        norm_conf = min(norm_conf * 1.2, 1.0)
    elif source == 'temporal_sequence':
        norm_conf = min(norm_conf * 1.1, 1.0)

    # Creator intent: when the slide's purpose implies a natural sequence,
    # ordering is inherent in the layout structure — even placeholder text
    # sits on a structure the creator designed to show progression.
    intent = vision_data.get('creator_intent', 'unknown')
    sequential_intents = ('show_progress', 'explain_process', 'show_cycle',
                          'show_hierarchy')

    # Check if content is real (not placeholder)
    has_real = vision_data.get('has_real_content', True)
    if has_real is False:
        if intent in sequential_intents:
            # Creator designed this as a sequential layout — the structure
            # itself implies ordering even with placeholder text.
            norm_conf *= 0.7
        else:
            norm_conf *= 0.3  # heavy discount for placeholder text

    # Creator intent boost for sequential intents
    if intent in sequential_intents:
        norm_conf = min(norm_conf * 1.15, 1.0)

    return order, norm_conf


# ---------------------------------------------------------------------------
#  Signal 1: Text indicators
# ---------------------------------------------------------------------------

def _text_indicator_signal(
    stages: List[List[ElementRecord]],
    elements: List[ElementRecord],
) -> Tuple[Optional[List[int]], float]:
    """Extract stage ordering from explicit text content.

    Looks for sequential numbers (01, 02...), letters (A, B, C...),
    or ordinal text (Step 1, Phase 2...) within stage elements.
    """
    # Collect (stage_index, numeric_value) pairs
    indicators: List[Tuple[int, int]] = []

    for si, stage_els in enumerate(stages):
        best_num = None
        for el in stage_els:
            text = el.metadata.get('text_content', '')
            if not text:
                continue
            num = _extract_ordinal(text)
            if num is not None:
                best_num = num
                break

        # Also check companions anchored to this stage? No — we only
        # look at stage elements themselves. Companions may have their
        # own numbering that doesn't reflect stage order.
        if best_num is not None:
            indicators.append((si, best_num))

    if len(indicators) < 2:
        return None, 0.0

    # Sort by numeric value — this is the intended order
    indicators.sort(key=lambda x: x[1])

    # Check monotonic increase
    nums = [ind[1] for ind in indicators]
    if not all(nums[i] < nums[i + 1] for i in range(len(nums) - 1)):
        return None, 0.0

    # Build order
    order = [ind[0] for ind in indicators]

    # Append any stages without indicators at the end
    covered = set(order)
    for i in range(len(stages)):
        if i not in covered:
            order.append(i)

    # Confidence based on coverage: more stages with indicators = higher conf
    coverage = len(indicators) / len(stages)
    # Check if numbering is contiguous (1,2,3 vs 1,5,9)
    expected_step = nums[1] - nums[0] if len(nums) >= 2 else 1
    contiguous = all(nums[i + 1] - nums[i] == expected_step
                     for i in range(len(nums) - 1))

    confidence = coverage * (1.0 if contiguous else 0.7)
    return order, confidence


def _extract_ordinal(text: str) -> Optional[int]:
    """Extract a numeric ordinal from text content.

    Recognizes: "01", "1", "Step 1", "#1", "Phase 1", "CHOICE 01",
    standalone letters "A", "B", etc.
    """
    # Try numeric patterns first
    m = re.search(r'(\d+)', text)
    if m:
        return int(m.group(1))

    # Try single letter: A=1, B=2, etc.
    stripped = text.strip()
    if len(stripped) == 1 and stripped.isalpha():
        return ord(stripped.upper()) - ord('A') + 1

    return None


# ---------------------------------------------------------------------------
#  Signal 2: Size progression
# ---------------------------------------------------------------------------

def _size_progression_signal(
    stages: List[List[ElementRecord]],
) -> Tuple[Optional[List[int]], float]:
    """Detect ordering from monotonic size change.

    A tapering infographic (large→small) implies stage 1 is the largest.
    An expanding one implies stage 1 is the smallest.
    """
    if len(stages) < 3:
        return None, 0.0

    # Compute total area per stage
    areas = []
    for stage_els in stages:
        total = sum(el.bbox.area for el in stage_els)
        areas.append(total)

    if not areas or max(areas) == 0:
        return None, 0.0

    # Check if areas are all similar (CV < 0.1 = no progression)
    mean_a = sum(areas) / len(areas)
    if mean_a > 0:
        cv = math.sqrt(sum((a - mean_a) ** 2 for a in areas) / len(areas)) / mean_a
    else:
        cv = 0.0
    if cv < 0.1:
        return None, 0.0

    # Sort by area descending (large first = typical stage 1)
    indexed = list(enumerate(areas))
    indexed_desc = sorted(indexed, key=lambda x: x[1], reverse=True)
    order_desc = [i for i, _ in indexed_desc]

    # Check monotonicity of the areas in this order
    sorted_areas = [areas[i] for i in order_desc]
    is_monotonic = all(sorted_areas[i] >= sorted_areas[i + 1]
                       for i in range(len(sorted_areas) - 1))

    if not is_monotonic:
        return None, 0.0

    # Confidence: how strong is the taper?
    # Ratio of max to min area. Higher ratio = stronger signal.
    ratio = max(areas) / min(areas) if min(areas) > 0 else 1.0
    # Normalize: ratio of 2x gives ~0.5, ratio of 5x gives ~0.8
    confidence = 1.0 - 1.0 / ratio if ratio > 1 else 0.0
    confidence = min(confidence, 0.9)  # cap: size alone isn't definitive

    return order_desc, confidence


# ---------------------------------------------------------------------------
#  Signal 3: Color progression
# ---------------------------------------------------------------------------

def _color_progression_signal(
    stages: List[List[ElementRecord]],
    elements: List[ElementRecord],
) -> Tuple[Optional[List[int]], float]:
    """Detect ordering from color sequence across stages.

    Looks for hue rotation, luminance progression, or saturation sequence.
    """
    if len(stages) < 3:
        return None, 0.0

    # Get primary color per stage (first element with a fill color)
    stage_colors: List[Optional[Tuple[float, float, float]]] = []
    for stage_els in stages:
        color = None
        for el in stage_els:
            hex_color = el.metadata.get('fill_color')
            if hex_color and len(hex_color) == 6:
                color = _hex_to_hsl(hex_color)
                break
        stage_colors.append(color)

    # Need colors for most stages
    valid = [c for c in stage_colors if c is not None]
    if len(valid) < len(stages) * 0.6:
        return None, 0.0

    # Check luminance progression
    lum_order, lum_conf = _check_monotonic_component(
        stage_colors, component_idx=2)  # L in HSL
    if lum_order is not None and lum_conf > 0.3:
        return lum_order, lum_conf * 0.7  # discount: luminance alone is weak

    # Check hue rotation
    hue_order, hue_conf = _check_hue_rotation(stage_colors)
    if hue_order is not None and hue_conf > 0.3:
        return hue_order, hue_conf * 0.6  # discount: hue rotation is ambiguous

    return None, 0.0


def _check_monotonic_component(
    colors: List[Optional[Tuple[float, float, float]]],
    component_idx: int,
) -> Tuple[Optional[List[int]], float]:
    """Check if an HSL component changes monotonically across stages."""
    vals = []
    indices = []
    for i, c in enumerate(colors):
        if c is not None:
            vals.append(c[component_idx])
            indices.append(i)

    if len(vals) < 3:
        return None, 0.0

    # Check increasing
    inc_count = sum(1 for i in range(len(vals) - 1) if vals[i] <= vals[i + 1])
    dec_count = sum(1 for i in range(len(vals) - 1) if vals[i] >= vals[i + 1])

    total_pairs = len(vals) - 1
    if total_pairs == 0:
        return None, 0.0

    if inc_count / total_pairs >= 0.75:
        # Increasing — order by component value ascending
        sorted_idx = sorted(indices, key=lambda i: colors[i][component_idx])
        remaining = [i for i in range(len(colors)) if i not in indices]
        confidence = inc_count / total_pairs
        return sorted_idx + remaining, confidence

    if dec_count / total_pairs >= 0.75:
        # Decreasing — order by component value descending
        sorted_idx = sorted(indices, key=lambda i: colors[i][component_idx],
                            reverse=True)
        remaining = [i for i in range(len(colors)) if i not in indices]
        confidence = dec_count / total_pairs
        return sorted_idx + remaining, confidence

    return None, 0.0


def _check_hue_rotation(
    colors: List[Optional[Tuple[float, float, float]]],
) -> Tuple[Optional[List[int]], float]:
    """Check if hues rotate consistently (e.g., red→orange→yellow→green)."""
    hues = []
    indices = []
    for i, c in enumerate(colors):
        if c is not None and c[1] > 0.1:  # skip near-gray (low saturation)
            hues.append(c[0])
            indices.append(i)

    if len(hues) < 3:
        return None, 0.0

    # Compute angular gaps between adjacent hues
    # Sort by hue to find the natural rotation
    sorted_pairs = sorted(zip(hues, indices))
    sorted_hues = [h for h, _ in sorted_pairs]

    # Check if hue gaps are roughly equal (consistent rotation)
    gaps = []
    for i in range(len(sorted_hues) - 1):
        gap = sorted_hues[i + 1] - sorted_hues[i]
        gaps.append(gap)

    if not gaps:
        return None, 0.0

    mean_gap = sum(gaps) / len(gaps)
    if mean_gap <= 0:
        return None, 0.0

    cv = math.sqrt(sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)) / mean_gap
    regularity = 1.0 / (1.0 + cv)

    if regularity > 0.5:
        order = [i for _, i in sorted_pairs]
        remaining = [i for i in range(len(colors)) if i not in indices]
        return order + remaining, regularity

    return None, 0.0


# ---------------------------------------------------------------------------
#  Signal 4: Connector direction
# ---------------------------------------------------------------------------

def _connector_direction_signal(
    stages: List[List[ElementRecord]],
    connectors: List,  # ConnectorRecord
    elements: List[ElementRecord],
) -> Tuple[Optional[List[int]], float]:
    """Extract ordering from connector start→end references.

    Connectors (cxnSp) have explicit start/end shape IDs. If these form
    a consistent chain (shape A→B→C), that defines the stage order.
    """
    if not connectors or len(stages) < 2:
        return None, 0.0

    # Build shape_id → stage_index mapping
    shape_to_stage: Dict[int, int] = {}
    for si, stage_els in enumerate(stages):
        for el in stage_els:
            sid = el.metadata.get('shape_id')
            if sid is not None:
                shape_to_stage[sid] = si

    # Build directed edges from connector refs
    edges: List[Tuple[int, int]] = []  # (from_stage, to_stage)
    for conn in connectors:
        el = conn.element
        start_id = el.metadata.get('cxn_start_id')
        end_id = el.metadata.get('cxn_end_id')
        if start_id is not None and end_id is not None:
            from_stage = shape_to_stage.get(start_id)
            to_stage = shape_to_stage.get(end_id)
            if from_stage is not None and to_stage is not None and from_stage != to_stage:
                edges.append((from_stage, to_stage))

    if not edges:
        return None, 0.0

    # Try to find a linear chain through the edges
    # Build adjacency: from_stage → [to_stages]
    adj: Dict[int, List[int]] = {}
    for f, t in edges:
        adj.setdefault(f, []).append(t)

    # Find start node (appears as 'from' but not as 'to')
    all_from = {f for f, _ in edges}
    all_to = {t for _, t in edges}
    starts = all_from - all_to

    if not starts:
        # Cycle — pick the one with the most outgoing edges
        starts = {max(adj, key=lambda k: len(adj[k]))}

    # Walk the chain from each start
    best_chain: List[int] = []
    for start in starts:
        chain = [start]
        visited = {start}
        current = start
        while current in adj:
            nexts = [n for n in adj[current] if n not in visited]
            if not nexts:
                break
            current = nexts[0]
            chain.append(current)
            visited.add(current)
        if len(chain) > len(best_chain):
            best_chain = chain

    if len(best_chain) < 2:
        return None, 0.0

    # Add uncovered stages at the end
    covered = set(best_chain)
    for i in range(len(stages)):
        if i not in covered:
            best_chain.append(i)

    # Confidence: fraction of stages covered by the chain
    coverage = (len(best_chain) - len([i for i in best_chain if i not in covered])) / len(stages)
    return best_chain, coverage


# ---------------------------------------------------------------------------
#  Signal 5: Spatial reading order
# ---------------------------------------------------------------------------

def _spatial_reading_signal(
    stages: List[List[ElementRecord]],
    pattern_type: str,
    pattern_params: Dict[str, Any],
) -> Tuple[Optional[List[int]], float]:
    """Order stages by spatial position (reading order).

    For linear: left→right or top→bottom (whichever is the primary axis).
    For radial: clockwise from top.
    For grid: left→right, top→bottom (reading order).
    """
    if len(stages) < 2:
        return None, 0.0

    centers = []
    for stage_els in stages:
        cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
        cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
        centers.append((cx, cy))

    axis = pattern_params.get('axis', pattern_type)

    if axis in ('horizontal',):
        # Sort left to right
        order = sorted(range(len(centers)), key=lambda i: centers[i][0])
        return order, 0.4  # spatial is a weak default

    if axis in ('vertical',):
        # Sort top to bottom
        order = sorted(range(len(centers)), key=lambda i: centers[i][1])
        return order, 0.4

    if axis in ('radial',):
        # Clockwise from top (angle from center, starting at -pi/2)
        cx_mean = sum(c[0] for c in centers) / len(centers)
        cy_mean = sum(c[1] for c in centers) / len(centers)
        angles = [math.atan2(c[1] - cy_mean, c[0] - cx_mean) for c in centers]
        # Rotate so top (angle=-pi/2) is 0, then sort clockwise
        adjusted = [(a + math.pi / 2) % (2 * math.pi) for a in angles]
        order = sorted(range(len(centers)), key=lambda i: adjusted[i])
        return order, 0.4

    if axis in ('grid',):
        # Reading order: top→bottom, then left→right within each row
        row_positions = pattern_params.get('row_positions', [])
        if row_positions:
            # Assign each stage to nearest row, then sort by column within row
            def _sort_key(i):
                c = centers[i]
                nearest_row = min(range(len(row_positions)),
                                  key=lambda r: abs(c[1] - row_positions[r]))
                return (nearest_row, c[0])
            order = sorted(range(len(centers)), key=_sort_key)
        else:
            order = sorted(range(len(centers)), key=lambda i: (centers[i][1], centers[i][0]))
        return order, 0.4

    # Fallback: left→right
    order = sorted(range(len(centers)), key=lambda i: centers[i][0])
    return order, 0.3


# ---------------------------------------------------------------------------
#  Flow description
# ---------------------------------------------------------------------------

def _describe_flow(
    stages: List[List[ElementRecord]],
    order: List[int],
    pattern_type: str,
) -> str:
    """Generate a human-readable flow direction description."""
    if len(stages) < 2 or len(order) < 2:
        return 'none'

    first = order[0]
    last = order[-1]

    first_center = (
        sum(el.bbox.center_x for el in stages[first]) / len(stages[first]),
        sum(el.bbox.center_y for el in stages[first]) / len(stages[first]),
    )
    last_center = (
        sum(el.bbox.center_x for el in stages[last]) / len(stages[last]),
        sum(el.bbox.center_y for el in stages[last]) / len(stages[last]),
    )

    dx = last_center[0] - first_center[0]
    dy = last_center[1] - first_center[1]

    if pattern_type == 'radial':
        # Determine clockwise vs counterclockwise
        if len(stages) >= 3 and len(order) >= 3:
            centers = []
            for si in order[:3]:
                cx = sum(el.bbox.center_x for el in stages[si]) / len(stages[si])
                cy = sum(el.bbox.center_y for el in stages[si]) / len(stages[si])
                centers.append((cx, cy))
            # Cross product to determine winding
            v1 = (centers[1][0] - centers[0][0], centers[1][1] - centers[0][1])
            v2 = (centers[2][0] - centers[1][0], centers[2][1] - centers[1][1])
            cross = v1[0] * v2[1] - v1[1] * v2[0]
            return 'clockwise' if cross > 0 else 'counterclockwise'
        return 'radial'

    # Linear / grid
    if abs(dx) > abs(dy) * 2:
        return 'left_to_right' if dx > 0 else 'right_to_left'
    elif abs(dy) > abs(dx) * 2:
        return 'top_to_bottom' if dy > 0 else 'bottom_to_top'
    else:
        # Diagonal
        h = 'right' if dx > 0 else 'left'
        v = 'down' if dy > 0 else 'up'
        return f'{v}_{h}'


# ---------------------------------------------------------------------------
#  Color utilities
# ---------------------------------------------------------------------------

def _hex_to_hsl(hex_color: str) -> Tuple[float, float, float]:
    """Convert hex RGB (e.g. "FF6600") to HSL (h=0-360, s=0-1, l=0-1)."""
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
