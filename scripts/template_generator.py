#!/usr/bin/env python3
"""
Template Generator - Phase 2: DB-Only Generation

Generates PPTX purely from the database — no source file required.
Uses the stored LayoutDescriptor + parent group XML to reconstruct
the template and call layout_descriptor.generate().

Usage:
    python template_generator.py generate --template hollow_funnel --stages 3 --output output/test_3stage.pptx
    python template_generator.py generate --template hollow_funnel --stages 5 -v
    python template_generator.py roundtrip --template hollow_funnel -v
"""

import argparse
import json
import math
import re
import sys
from copy import deepcopy
from pathlib import Path

from pptx import Presentation
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

import logging

from db_schema_v2 import get_db, ShapeElement
from layout_descriptor import LayoutDescriptor, NS
from geometry_engine import (generate as ld_generate, compute_target_geometry,
                             DependencyGraph)

log = logging.getLogger(__name__)

# Phase 17: Name-fallback visibility counters (reset per generate_from_db call)
_NAME_FALLBACK_COUNTS = {"prune_stage": 0, "callout_stage": 0, "callout_pattern": 0}


# =============================================================================
# Callout / Connector Repositioning
# =============================================================================

def _get_stage_slide_positions(new_parent, desc, targets=None):
    """Extract slide-space positions for each stage from the generated parent group.

    Reads the parent group transform and each stage sub-group's transform,
    converting from group-child-space to slide-space.

    If targets is provided (from constraint engine), angle_deg is carried through
    for radial topology callout positioning.

    Returns list of dicts: [{"x", "y", "cx", "cy", "center_x", "center_y", ...}, ...]
    """
    p_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if p_xfrm is None:
        return []

    p_off = p_xfrm.find('{%s}off' % NS['a'])
    p_ext = p_xfrm.find('{%s}ext' % NS['a'])
    p_choff = p_xfrm.find('{%s}chOff' % NS['a'])
    p_chext = p_xfrm.find('{%s}chExt' % NS['a'])

    px = int(p_off.get('x', 0))
    py = int(p_off.get('y', 0))
    pcx = int(p_ext.get('cx', 0))
    pcy = int(p_ext.get('cy', 0))
    pchx = int(p_choff.get('x', 0))
    pchy = int(p_choff.get('y', 0))
    pchcx = int(p_chext.get('cx', 0))
    pchcy = int(p_chext.get('cy', 0))

    psx = pcx / pchcx if pchcx else 1
    psy = pcy / pchcy if pchcy else 1

    results = []
    # Look for grpSp stage children first; fall back to sp children
    # (e.g. circular3 where stages are top-level freeforms, not groups)
    stage_children = new_parent.findall('{%s}grpSp' % NS['p'])
    child_is_group = True
    if not stage_children:
        stage_children = new_parent.findall('{%s}sp' % NS['p'])
        child_is_group = False

    for i, sg in enumerate(stage_children):
        if child_is_group:
            xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        else:
            # sp elements use spPr/xfrm (try both p: and a: namespaces)
            xfrm = sg.find('{%s}spPr/{%s}xfrm' % (NS['p'], NS['a']))
            if xfrm is None:
                xfrm = sg.find('{%s}spPr/{%s}xfrm' % (NS['a'], NS['a']))
        if xfrm is None:
            continue
        off = xfrm.find('{%s}off' % NS['a'])
        ext = xfrm.find('{%s}ext' % NS['a'])
        gx = int(off.get('x', 0))
        gy = int(off.get('y', 0))
        gcx = int(ext.get('cx', 0))
        gcy = int(ext.get('cy', 0))

        slide_x = px + (gx - pchx) * psx
        slide_y = py + (gy - pchy) * psy
        slide_cx = gcx * psx
        slide_cy = gcy * psy

        stage_info = {
            'x': slide_x,
            'y': slide_y,
            'cx': slide_cx,
            'cy': slide_cy,
            'center_x': slide_x + slide_cx / 2,
            'center_y': slide_y + slide_cy / 2,
            'left_x': slide_x,
            'right_x': slide_x + slide_cx,
            'top_y': slide_y,
            'bottom_y': slide_y + slide_cy,
        }

        # Carry through angle_deg and frame from constraint engine targets
        if targets and i < len(targets):
            if 'angle_deg' in targets[i]:
                stage_info['angle_deg'] = targets[i]['angle_deg']
            if 'frame' in targets[i]:
                stage_info['frame'] = targets[i]['frame']

        results.append(stage_info)

    return results


def _prune_group_to_stages(group_el, target_stages, stage_positions=None,
                           axis="vertical", db_elements=None):
    """Remove children from an auxiliary group that reference stages beyond target count.

    Phase 17 Phase 3A: Three-tier stage assignment:
      Tier 1: DB stage_index (from learned elements, matched by z-order + geometry)
      Tier 2: Spatial proximity (geometry-based)
      Tier 3: Name-based extraction (legacy fallback, logged)

    Uses spatial proximity to determine which stage each child belongs to.
    Falls back to name-based extraction when spatial positions aren't available.
    """
    NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
    NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    # Phase 17 Tier 1: Build lookup from DB elements by approximate geometry
    _db_stage_map = {}
    if db_elements and any(e.stage_index is not None for e in db_elements):
        for e in db_elements:
            if e.stage_index is not None:
                # Key by (x, y, width, height) with tolerance
                _db_stage_map[(e.x, e.y, e.width, e.height)] = e.stage_index

    def _get_name(el):
        """Get the name of a shape/group element."""
        for nvpr_tag in ['nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr']:
            nvpr = el.find('{%s}%s' % (NS_P, nvpr_tag))
            if nvpr is not None:
                cnv = nvpr.find('{%s}cNvPr' % (NS_P,))
                if cnv is not None:
                    return cnv.get('name', '')
        return ''

    def _get_position(el):
        """Extract position and size from a shape element."""
        for pr_tag in ['spPr', 'cxnSpPr']:
            sp_pr = el.find('{%s}%s' % (NS_P, pr_tag))
            if sp_pr is not None:
                xfrm = sp_pr.find('{%s}xfrm' % NS_A)
                if xfrm is not None:
                    off = xfrm.find('{%s}off' % NS_A)
                    ext = xfrm.find('{%s}ext' % NS_A)
                    if off is not None and ext is not None:
                        return (int(off.get('x', 0)), int(off.get('y', 0)),
                                int(ext.get('cx', 0)), int(ext.get('cy', 0)))
        # Try group transform
        grp_xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if grp_xfrm is not None:
            off = grp_xfrm.find('{%s}off' % NS_A)
            ext = grp_xfrm.find('{%s}ext' % NS_A)
            if off is not None and ext is not None:
                return (int(off.get('x', 0)), int(off.get('y', 0)),
                        int(ext.get('cx', 0)), int(ext.get('cy', 0)))
        return None

    def _determine_stage(child):
        """Determine which stage index (1-based) this child belongs to, or None."""
        # Tier 1: DB lookup by geometry
        if _db_stage_map:
            pos = _get_position(child)
            if pos:
                # Exact match
                if pos in _db_stage_map:
                    return _db_stage_map[pos]
                # Approximate match (within 5% tolerance)
                x, y, w, h = pos
                for (dx, dy, dw, dh), si in _db_stage_map.items():
                    if (abs(x - dx) < max(w, 1) * 0.05 and
                        abs(y - dy) < max(h, 1) * 0.05 and
                        abs(w - dw) < max(w, 1) * 0.05 and
                        abs(h - dh) < max(h, 1) * 0.05):
                        return si

        # Tier 2: Spatial proximity
        if stage_positions:
            pos = _get_position(child)
            if pos:
                x, y, w, h = pos
                idx = _spatial_stage_index(x, y, w, h, stage_positions, axis)
                if idx is not None:
                    return idx
        # Tier 3: Name-based fallback
        name = _get_name(child)
        idx = _extract_stage_index(name)
        if idx is not None:
            _NAME_FALLBACK_COUNTS["prune_stage"] += 1
            log.debug("NAME_FALLBACK prune: '%s' -> stage %d", name, idx)
        return idx

    def _prune_recursive(parent):
        to_remove = []
        for child in list(parent):
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag in ('sp', 'cxnSp', 'pic'):
                stage_idx = _determine_stage(child)
                if stage_idx is not None and stage_idx > target_stages:
                    to_remove.append(child)
            elif tag == 'grpSp':
                _prune_recursive(child)
                remaining = [c for c in child if c.tag.split('}')[-1] not in ('grpSpPr', 'nvGrpSpPr')]
                if not remaining:
                    to_remove.append(child)
        for el in to_remove:
            parent.remove(el)

    _prune_recursive(group_el)


def _extract_stage_index(name):
    """Extract stage index from element name like 'Stage 2 Callout Text' or 'Event 3 Icon'.
    Legacy name-based fallback — prefer _spatial_stage_index when positions are available.
    """
    m = re.match(r'(?:Stage|Step|Phase|Level|Item|Event|Point|Card|Column|Row|Node|Slice|Bar|Metric|Option|Tab|Tier|Category|Quadrant|Section)\s+(\d+)', name, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _axis_keys(axis):
    """Return parametric axis keys: (p_pos, p_size, c_pos, c_size, p_center, c_center).

    p = primary (progression) axis, c = cross axis.
    Vertical: progression is Y, cross is X.
    Horizontal: progression is X, cross is Y.
    """
    if axis == "vertical":
        return 'y', 'cy', 'x', 'cx', 'center_y', 'center_x'
    else:
        return 'x', 'cx', 'y', 'cy', 'center_x', 'center_y'


def _spatial_stage_index(elem_x, elem_y, elem_w, elem_h,
                         stage_positions, axis="vertical",
                         visual_center=None):
    """Assign element to nearest stage by spatial proximity.

    Strategy (in priority order):
      1. Containment — element center falls inside a stage bbox → instant match
      2. Progression-axis band — element overlaps a stage's band on the progression axis
      3. Weighted 2D distance — progression-axis weighted 3× vs cross-axis
      4. Ambiguity guard — if top two candidates are within 10% of each other, return None
         so the name-based fallback can handle it

    For radial: uses angular distance from visual center.
    For grid: uses Euclidean distance.

    Returns 1-based stage index, or None if no stages or ambiguous.
    """
    if not stage_positions:
        return None

    elem_cx = elem_x + elem_w / 2
    elem_cy = elem_y + elem_h / 2

    if axis == "radial" and visual_center:
        # Angular distance from visual center
        vc_x = visual_center.get("x", 0)
        vc_y = visual_center.get("y", 0)
        elem_angle = math.degrees(math.atan2(elem_cy - vc_y, elem_cx - vc_x))
        distances = []
        for s in stage_positions:
            if 'angle_deg' in s:
                s_angle = s['angle_deg']
            else:
                s_angle = math.degrees(math.atan2(
                    s['center_y'] - vc_y, s['center_x'] - vc_x))
            d = abs(elem_angle - s_angle)
            if d > 180:
                d = 360 - d
            distances.append(d)
        return distances.index(min(distances)) + 1  # 1-based

    if axis == "grid":
        distances = [math.hypot(elem_cx - s['center_x'], elem_cy - s['center_y'])
                     for s in stage_positions]
        return distances.index(min(distances)) + 1  # 1-based

    # --- Linear (vertical / horizontal) ---
    p_pos, p_size, c_pos, c_size, p_center, c_center = _axis_keys(axis)

    # Pass 1: Containment — element center inside a stage bbox
    for i, s in enumerate(stage_positions):
        if (s[p_pos] <= elem_cx <= s[p_pos] + s[p_size] if axis == "horizontal"
                else s[p_pos] <= elem_cy <= s[p_pos] + s[p_size]):
            if (s[c_pos] <= elem_cy <= s[c_pos] + s[c_size] if axis == "horizontal"
                    else s[c_pos] <= elem_cx <= s[c_pos] + s[c_size]):
                return i + 1

    # Pass 2: Progression-axis band overlap — element's progression range
    # intersects a stage's progression range
    if axis == "horizontal":
        elem_p_start, elem_p_end = elem_x, elem_x + elem_w
    else:
        elem_p_start, elem_p_end = elem_y, elem_y + elem_h

    band_matches = []
    for i, s in enumerate(stage_positions):
        s_p_start = s[p_pos]
        s_p_end = s[p_pos] + s[p_size]
        # Check overlap on progression axis
        overlap = min(elem_p_end, s_p_end) - max(elem_p_start, s_p_start)
        if overlap > 0:
            band_matches.append((i, overlap))

    if len(band_matches) == 1:
        return band_matches[0][0] + 1
    elif len(band_matches) > 1:
        # Multiple band overlaps: pick the one with most overlap
        band_matches.sort(key=lambda x: x[1], reverse=True)
        if band_matches[0][1] > band_matches[1][1] * 1.5:
            return band_matches[0][0] + 1
        # Close overlap — fall through to weighted distance

    # Pass 3: Weighted 2D distance (progression-axis 3×, cross-axis 1×)
    elem_pos = {'center_x': elem_cx, 'center_y': elem_cy}
    distances = []
    for s in stage_positions:
        dp = abs(elem_pos[p_center] - s[p_center])
        dc = abs(elem_pos[c_center] - s[c_center])
        distances.append(dp * 3.0 + dc)

    # Ambiguity guard: if top two are within 10%, defer to name-based fallback
    if len(distances) >= 2:
        sorted_d = sorted(distances)
        if sorted_d[0] > 0 and (sorted_d[1] - sorted_d[0]) / sorted_d[0] < 0.10:
            return None  # ambiguous — let name fallback handle it

    return distances.index(min(distances)) + 1  # 1-based


def _learn_callout_patterns(elements, source_stage_positions, axis="vertical",
                            visual_center=None):
    """Learn callout/connector positioning patterns from source elements.

    Unified strategy for ALL topologies:
    - Computes (dx, dy) from each callout's center to its nearest stage's center
    - Normalizes offsets relative to stage size for scale-invariant positioning
    - Detects placement pattern: alternating sides, same side, or fanning
    - Stores per-stage assignments and XML templates for each pattern

    Works for linear (horizontal/vertical), radial, and grid topologies.

    Returns dict keyed by semantic_pattern with learned placement data.
    """
    if not source_stage_positions:
        return {}

    # Compute average stage size for normalization
    avg_stage_cx = sum(s['cx'] for s in source_stage_positions) / len(source_stage_positions)
    avg_stage_cy = sum(s['cy'] for s in source_stage_positions) / len(source_stage_positions)

    # Collect per-callout data grouped by semantic pattern
    pattern_data = {}

    for elem in elements:
        # Role-based filter: only process companions
        if elem.element_role:
            if elem.element_role not in ('stage_companion', 'external_companion'):
                continue
        else:
            if elem.parent_id is not None:
                continue
            if elem.element_category == 'structural':
                continue
            if not elem.is_repeatable:
                continue

        # Phase 17 Tier 0: Use DB stage_index when available
        stage_idx = None
        if elem.stage_index is not None and elem.stage_index >= 1:
            stage_idx = elem.stage_index
        # Tier 1: Spatial assignment
        if stage_idx is None:
            stage_idx = _spatial_stage_index(
                elem.x, elem.y, elem.width, elem.height,
                source_stage_positions, axis, visual_center=visual_center)
        # Tier 2: Name fallback
        if stage_idx is None:
            stage_idx = _extract_stage_index(elem.semantic_name)
            if stage_idx is not None:
                _NAME_FALLBACK_COUNTS["callout_stage"] += 1
                log.debug("NAME_FALLBACK callout_stage: '%s' -> stage %d",
                          elem.semantic_name, stage_idx)
        if stage_idx is None or stage_idx < 1:
            continue
        if stage_idx > len(source_stage_positions):
            continue

        stage = source_stage_positions[stage_idx - 1]

        # Core: compute (dx, dy) from stage center to callout center
        elem_cx = elem.x + elem.width / 2
        elem_cy = elem.y + elem.height / 2
        dx = elem_cx - stage['center_x']
        dy = elem_cy - stage['center_y']

        # Normalize offsets relative to stage size
        dx_ratio = dx / avg_stage_cx if avg_stage_cx > 0 else 0
        dy_ratio = dy / avg_stage_cy if avg_stage_cy > 0 else 0

        # Group by semantic pattern (Phase 17: prefer companion_family_id over names)
        if elem.companion_family_id is not None:
            pattern = f"family_{elem.companion_family_id}"
        else:
            pattern = elem.semantic_pattern or elem.semantic_name
            if pattern == elem.semantic_name:
                _NAME_FALLBACK_COUNTS["callout_pattern"] += 1
                log.debug("NAME_FALLBACK callout_pattern: '%s' used as grouping key",
                          elem.semantic_name)
        clean_pattern = re.sub(r'^(?:Stage|Event|Step|Phase|Item)\s+\{N\}\s+', '', pattern)
        if (clean_pattern in pattern_data and
                abs(elem.width - pattern_data[clean_pattern]['width']) > elem.width * 0.3):
            clean_pattern = f"{clean_pattern}_alt"

        if clean_pattern not in pattern_data:
            pattern_data[clean_pattern] = {
                'placements': [],  # list of {stage_idx, dx, dy, dx_ratio, dy_ratio, elem}
                'width': elem.width,
                'height': elem.height,
            }

        pattern_data[clean_pattern]['placements'].append({
            'stage_idx': stage_idx,
            'dx': dx,
            'dy': dy,
            'dx_ratio': dx_ratio,
            'dy_ratio': dy_ratio,
            'elem': elem,
        })

    # Analyze each pattern: detect placement strategy and build templates
    result = {}
    for pat, data in pattern_data.items():
        placements = data['placements']
        if not placements:
            continue

        # Sort placements by stage index
        placements.sort(key=lambda p: p['stage_idx'])

        # Detect placement pattern by analyzing dx sign sequence
        # (positive = right/below of stage center, negative = left/above)
        dx_signs = [1 if p['dx'] >= 0 else -1 for p in placements]

        if len(set(dx_signs)) == 1:
            placement_rule = "same_side"  # all on same side
        elif len(placements) >= 2:
            # Check if alternating
            is_alternating = all(
                dx_signs[i] != dx_signs[i - 1]
                for i in range(1, len(dx_signs)))
            placement_rule = "alternating" if is_alternating else "per_stage"
        else:
            placement_rule = "same_side"

        # Average (dx_ratio, dy_ratio) — represents the "canonical" offset
        avg_dx_ratio = sum(p['dx_ratio'] for p in placements) / len(placements)
        avg_dy_ratio = sum(p['dy_ratio'] for p in placements) / len(placements)

        # For alternating patterns, compute separate A/B averages
        side_a = [p for p in placements if p['dx'] >= 0]
        side_b = [p for p in placements if p['dx'] < 0]

        avg_dx_ratio_a = (sum(p['dx_ratio'] for p in side_a) / len(side_a)) if side_a else avg_dx_ratio
        avg_dy_ratio_a = (sum(p['dy_ratio'] for p in side_a) / len(side_a)) if side_a else avg_dy_ratio
        avg_dx_ratio_b = (sum(p['dx_ratio'] for p in side_b) / len(side_b)) if side_b else -avg_dx_ratio
        avg_dy_ratio_b = (sum(p['dy_ratio'] for p in side_b) / len(side_b)) if side_b else -avg_dy_ratio

        # Normalize companion size relative to average stage size
        width_ratio = data['width'] / avg_stage_cx if avg_stage_cx > 0 else 1.0
        height_ratio = data['height'] / avg_stage_cy if avg_stage_cy > 0 else 1.0

        # Pick representative XML templates from each side
        template_a = side_a[0]['elem'] if side_a else (side_b[0]['elem'] if side_b else None)
        template_b = side_b[0]['elem'] if side_b else (side_a[0]['elem'] if side_a else None)

        result[pat] = {
            'placement_rule': placement_rule,
            # Side A offsets (right/below of stage center)
            'dx_ratio_a': avg_dx_ratio_a,
            'dy_ratio_a': avg_dy_ratio_a,
            # Side B offsets (left/above of stage center)
            'dx_ratio_b': avg_dx_ratio_b,
            'dy_ratio_b': avg_dy_ratio_b,
            # Averaged offsets (for same_side or fallback)
            'dx_ratio': avg_dx_ratio,
            'dy_ratio': avg_dy_ratio,
            # Size ratios
            'width_ratio': width_ratio,
            'height_ratio': height_ratio,
            'width': data['width'],
            'height': data['height'],
            # XML templates
            'template_a': template_a,
            'template_b': template_b,
            # First stage's side for alternating pattern (which side does stage 1 go on?)
            'first_side_a': dx_signs[0] >= 0 if dx_signs else True,
        }

    return result


def _reposition_callout_elements(elements, source_stage_positions,
                                  target_stage_positions, target_count,
                                  axis="vertical", verbose=False,
                                  visual_center=None):
    """Generate repositioned callout/connector elements for scaled variants.

    Unified topology-aware callout positioning:
    - Linear (V/H): translate (dx, dy) scaled by size ratio to target stage center
    - Radial: rotate the (dx, dy) offset vector by angular difference between
      source and target stage, maintaining the same radial relationship
    - Grid: translate to target cell position with same offset

    Returns list of XML elements to add to the slide.
    """
    patterns = _learn_callout_patterns(
        elements, source_stage_positions, axis, visual_center=visual_center)

    if not patterns:
        return []

    if verbose:
        print(f"\n  Callout patterns learned ({len(patterns)}):")
        for pat, data in patterns.items():
            print(f"    {pat}: rule={data['placement_rule']}, "
                  f"dx_ratio_A={data['dx_ratio_a']:+.3f}, dy_ratio_A={data['dy_ratio_a']:+.3f}, "
                  f"dx_ratio_B={data['dx_ratio_b']:+.3f}, dy_ratio_B={data['dy_ratio_b']:+.3f}, "
                  f"size={data['width']:,}x{data['height']:,}")

    # Compute scale factors: average target stage size / average source stage size
    avg_src_cx = sum(s['cx'] for s in source_stage_positions) / len(source_stage_positions)
    avg_src_cy = sum(s['cy'] for s in source_stage_positions) / len(source_stage_positions)
    avg_tgt_cx = sum(s['cx'] for s in target_stage_positions) / len(target_stage_positions)
    avg_tgt_cy = sum(s['cy'] for s in target_stage_positions) / len(target_stage_positions)

    scale_x = avg_tgt_cx / avg_src_cx if avg_src_cx > 0 else 1.0
    scale_y = avg_tgt_cy / avg_src_cy if avg_src_cy > 0 else 1.0

    # For radial: compute source stage angles (from source positions)
    source_angles = []
    if axis == "radial" and visual_center:
        vc_x = visual_center.get("x", 0)
        vc_y = visual_center.get("y", 0)
        for s in source_stage_positions:
            if 'angle_deg' in s:
                source_angles.append(s['angle_deg'])
            else:
                source_angles.append(math.degrees(math.atan2(
                    s['center_y'] - vc_y, s['center_x'] - vc_x)))

    output_elements = []

    for stage_idx in range(1, target_count + 1):
        if stage_idx > len(target_stage_positions):
            break

        target_stage = target_stage_positions[stage_idx - 1]

        for pat, data in patterns.items():
            # Determine which side this stage gets (for alternating patterns)
            rule = data['placement_rule']
            if rule == "alternating":
                # Preserve original pattern: stage 1 gets the same side as source stage 1
                is_side_a = ((stage_idx % 2 == 1) == data['first_side_a'])
            elif rule == "same_side":
                is_side_a = True  # always use side A offsets
            else:
                # per_stage: use side A for odd, B for even
                is_side_a = (stage_idx % 2 == 1)

            # Pick template element
            template_elem = data['template_a'] if is_side_a else data['template_b']
            if template_elem is None:
                template_elem = data['template_b'] if is_side_a else data['template_a']
            if template_elem is None:
                continue

            # Get the offset ratios for this side
            dx_ratio = data['dx_ratio_a'] if is_side_a else data['dx_ratio_b']
            dy_ratio = data['dy_ratio_a'] if is_side_a else data['dy_ratio_b']

            # Compute absolute offset scaled to target stage size
            dx = dx_ratio * avg_tgt_cx
            dy = dy_ratio * avg_tgt_cy

            if axis == "radial" and visual_center and source_angles:
                # Radial transform: rotate the (dx, dy) vector by the angular
                # difference between source and target stage positions.
                # This preserves the callout's radial relationship to its stage.

                # Find which source stage this callout pattern was learned from
                # (use stage_idx mapped to source, clamped)
                src_idx = min(stage_idx, len(source_angles)) - 1
                src_angle = math.radians(source_angles[src_idx])

                tgt_angle_deg = target_stage.get('angle_deg')
                if tgt_angle_deg is None:
                    tgt_angle_deg = math.degrees(math.atan2(
                        target_stage['center_y'] - vc_y,
                        target_stage['center_x'] - vc_x))
                tgt_angle = math.radians(tgt_angle_deg)

                # Angular difference
                d_angle = tgt_angle - src_angle

                # Rotate the offset vector
                cos_da = math.cos(d_angle)
                sin_da = math.sin(d_angle)
                rotated_dx = dx * cos_da - dy * sin_da
                rotated_dy = dx * sin_da + dy * cos_da

                new_x = round(target_stage['center_x'] + rotated_dx - data['width'] / 2)
                new_y = round(target_stage['center_y'] + rotated_dy - data['height'] / 2)
            else:
                # Linear / grid: translate offset to target stage center
                new_x = round(target_stage['center_x'] + dx - data['width'] / 2)
                new_y = round(target_stage['center_y'] + dy - data['height'] / 2)

            # Clamp to slide bounds (12192000 x 6858000 EMU)
            new_x = max(0, min(new_x, 12192000 - data['width']))
            new_y = max(0, min(new_y, 6858000 - data['height']))

            try:
                el_xml = etree.fromstring(template_elem.xml_blob)
                _update_group_position(el_xml, new_x, new_y)
                _update_shape_name_stage(el_xml, stage_idx)
                output_elements.append(el_xml)

                if verbose:
                    side_label = 'A' if is_side_a else 'B'
                    print(f"    Stage {stage_idx} [{side_label}] "
                          f"{pat}: ({new_x:,}, {new_y:,})")
            except Exception as e:
                if verbose:
                    print(f"    Stage {stage_idx} {pat}: ERROR {e}")

    return output_elements


def _update_group_position(el, new_x, new_y):
    """Update position of a group or shape element.

    For groups with non-identity transforms (off != chOff), only update
    off — the chOff/children define the group's internal geometry in
    child-space and must not be translated.  Translating both off AND
    chOff/children produced negative child coordinates for companion
    groups whose chOff differed from off.

    For identity-transform groups (off == chOff), translate everything
    so the children stay in their expected slide-space positions.
    """
    # Try group transform first
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is not None:
        off = xfrm.find('{%s}off' % NS['a'])
        ch_off = xfrm.find('{%s}chOff' % NS['a'])
        if off is not None:
            old_x = int(off.get('x', 0))
            old_y = int(off.get('y', 0))
            dx = new_x - old_x
            dy = new_y - old_y
            off.set('x', str(new_x))
            off.set('y', str(new_y))

            # Detect non-identity transform: off != chOff means children
            # live in a separate child-space that must not be touched.
            is_identity = True
            if ch_off is not None:
                co_x = int(ch_off.get('x', 0))
                co_y = int(ch_off.get('y', 0))
                if co_x != old_x or co_y != old_y:
                    is_identity = False

            if not is_identity:
                # Non-identity: only off moves.  chOff and all children
                # stay in their original child-space coordinates.
                return

            # Identity transform: children ARE in slide-space, translate all.
            if ch_off is not None:
                ch_off.set('x', str(int(ch_off.get('x', 0)) + dx))
                ch_off.set('y', str(int(ch_off.get('y', 0)) + dy))
            # Translate all child shapes
            for child_sp in el.findall('.//{%s}sp' % NS['p']):
                child_off = child_sp.find('.//{%s}off' % NS['a'])
                if child_off is not None:
                    child_off.set('x', str(int(child_off.get('x', 0)) + dx))
                    child_off.set('y', str(int(child_off.get('y', 0)) + dy))
            # Translate nested groups
            for nested in el.findall('.//{%s}grpSp' % NS['p']):
                n_xfrm = nested.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
                if n_xfrm is not None:
                    n_off = n_xfrm.find('{%s}off' % NS['a'])
                    n_choff = n_xfrm.find('{%s}chOff' % NS['a'])
                    if n_off is not None:
                        n_off.set('x', str(int(n_off.get('x', 0)) + dx))
                        n_off.set('y', str(int(n_off.get('y', 0)) + dy))
                    if n_choff is not None:
                        n_choff.set('x', str(int(n_choff.get('x', 0)) + dx))
                        n_choff.set('y', str(int(n_choff.get('y', 0)) + dy))
            # Translate connector shapes
            for cxn in el.findall('.//{%s}cxnSp' % NS['p']):
                cxn_off = cxn.find('.//{%s}off' % NS['a'])
                if cxn_off is not None:
                    cxn_off.set('x', str(int(cxn_off.get('x', 0)) + dx))
                    cxn_off.set('y', str(int(cxn_off.get('y', 0)) + dy))
            # Translate pictures
            for pic in el.findall('.//{%s}pic' % NS['p']):
                pic_off = pic.find('.//{%s}off' % NS['a'])
                if pic_off is not None:
                    pic_off.set('x', str(int(pic_off.get('x', 0)) + dx))
                    pic_off.set('y', str(int(pic_off.get('y', 0)) + dy))
        return

    # Regular shape
    sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is not None:
        xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if xfrm is not None:
            off = xfrm.find('{%s}off' % NS['a'])
            if off is not None:
                off.set('x', str(new_x))
                off.set('y', str(new_y))


def _update_shape_name_stage(el, stage_idx):
    """Update stage number in shape name: 'Event 2 ...' -> 'Event N ...'."""
    for nv_tag in ['nvGrpSpPr', 'nvSpPr', 'nvCxnSpPr', 'nvPicPr']:
        nv = el.find('{%s}%s/{%s}cNvPr' % (NS['p'], nv_tag, NS['p']))
        if nv is not None:
            old_name = nv.get('name', '')
            new_name = re.sub(
                r'(Stage|Step|Phase|Level|Item|Event|Point|Card|Column|Row|Node)\s+\d+',
                lambda m: f'{m.group(1)} {stage_idx}',
                old_name
            )
            nv.set('name', new_name)
            return


def _clamp_to_safe_region(x, y, width, height, protected_regions=None):
    """Phase 14d: Shift companion position to avoid protected regions
    and slide boundaries.

    Type-agnostic: reads protected_regions from genome (title/footer/
    infographic bounding boxes detected during learning). Pushes companions
    out of overlapping regions along the shortest escape direction.
    """
    SLIDE_W = 12192000
    SLIDE_H = 6858000

    if protected_regions:
        for region in protected_regions:
            ry_min = region.get('y_min', 0)
            ry_max = region.get('y_max', 0)
            rx_min = region.get('x_min', 0)
            rx_max = region.get('x_max', 0)

            # Check overlap with this region
            if y < ry_max and y + height > ry_min:
                if x < rx_max and x + width > rx_min:
                    # Compute escape distances in all 4 directions
                    push_right = rx_max - x
                    push_left = (x + width) - rx_min
                    push_down = ry_max - y
                    push_up = (y + height) - ry_min

                    # Pick shortest escape direction
                    min_push = min(push_right, push_left, push_down, push_up)
                    if min_push == push_right:
                        x = rx_max
                    elif min_push == push_left:
                        x = rx_min - width
                    elif min_push == push_down:
                        y = ry_max
                    else:
                        y = ry_min - height

    # Final slide bounds clamp — never place outside the slide
    x = max(0, min(x, SLIDE_W - width))
    y = max(0, min(y, SLIDE_H - height))
    return x, y


def _reposition_connector_to_port(el_xml, elem, target_stage,
                                  source_stage_positions, src_member_idx,
                                  members):
    """Phase 3: Reposition a cxnSp connector using port-based re-solving.

    Instead of generic center+offset, align the connector to the target stage's
    port (top/bottom center). Preserves the connector's length and direction.
    """
    A = NS['a']
    P = NS['p']

    xfrm = el_xml.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is None or ext is None:
        return

    old_x = int(off.get('x', 0))
    old_y = int(off.get('y', 0))
    cxn_cx = int(ext.get('cx', 0))
    cxn_cy = int(ext.get('cy', 0))

    # Determine which port this connector uses by its position relative
    # to its source stage
    member = members[src_member_idx] if src_member_idx < len(members) else None
    src_stage_idx = (member.get('stage_index', 1) - 1) if member else 0
    if src_stage_idx < len(source_stage_positions):
        src_stage = source_stage_positions[src_stage_idx]
        src_cx = src_stage['center_x']
        src_cy = src_stage['center_y']
        src_top = src_cy - src_stage['cy'] / 2
        src_bot = src_cy + src_stage['cy'] / 2
    else:
        # Fallback: use element's original position
        src_cx = old_x + cxn_cx / 2
        src_cy = old_y + cxn_cy / 2
        src_top = src_cy - 500000
        src_bot = src_cy + 500000

    # Determine port direction from connector position relative to source stage
    tgt_cx = target_stage['center_x']
    tgt_cy = target_stage['center_y']
    tgt_half_h = target_stage['cy'] / 2
    tgt_half_w = target_stage['cx'] / 2

    is_vertical = (cxn_cx < cxn_cy) if cxn_cy > 0 else True
    connector_midpoint_y = old_y + cxn_cy / 2
    connector_midpoint_x = old_x + cxn_cx / 2

    # Determine which port (normalized 0-1) this connector attaches to
    if is_vertical:
        port_nx, port_ny = (0.5, 0.0) if connector_midpoint_y < src_cy else (0.5, 1.0)
    else:
        port_nx, port_ny = (0.0, 0.5) if connector_midpoint_x < src_cx else (1.0, 0.5)

    # Solution2: Use frame.transform_port() if available, else manual rotation
    frame = target_stage.get('frame')
    if frame is not None:
        # Frame-based port transform (universal formula)
        port_world = frame.transform_port(port_nx, port_ny)
        # Offset connector endpoint beyond the port by half connector extent
        if is_vertical:
            if port_ny < 0.5:  # top port
                new_x = round(port_world[0] - cxn_cx / 2)
                new_y = round(port_world[1] - cxn_cy)
            else:  # bottom port
                new_x = round(port_world[0] - cxn_cx / 2)
                new_y = round(port_world[1])
        else:
            if port_nx < 0.5:  # left port
                new_x = round(port_world[0] - cxn_cx)
                new_y = round(port_world[1] - cxn_cy / 2)
            else:  # right port
                new_x = round(port_world[0])
                new_y = round(port_world[1] - cxn_cy / 2)
    else:
        # Fallback: manual rotation for stages without frames
        if is_vertical:
            if connector_midpoint_y < src_cy:
                port_offset_x, port_offset_y = 0, -tgt_half_h - cxn_cy / 2
            else:
                port_offset_x, port_offset_y = 0, tgt_half_h + cxn_cy / 2
        else:
            if connector_midpoint_x < src_cx:
                port_offset_x, port_offset_y = -tgt_half_w - cxn_cx / 2, 0
            else:
                port_offset_x, port_offset_y = tgt_half_w + cxn_cx / 2, 0

        target_angle = target_stage.get('angle_deg')
        if target_angle is not None:
            angle_rad = math.radians(target_angle)
            cos_a = math.cos(angle_rad)
            sin_a = math.sin(angle_rad)
            rot_ox = port_offset_x * cos_a - port_offset_y * sin_a
            rot_oy = port_offset_x * sin_a + port_offset_y * cos_a
            port_offset_x, port_offset_y = rot_ox, rot_oy
        new_x = round(tgt_cx + port_offset_x - cxn_cx / 2)
        new_y = round(tgt_cy + port_offset_y - cxn_cy / 2)

    off.set('x', str(max(0, new_x)))
    off.set('y', str(max(0, new_y)))

    # Solution2 §connector-routing: Rotate curved connector tangent handles
    # For curved connectors (custGeom with cubicBezTo), rotate control points
    # through the frame's rotation so arcs stay correctly oriented.
    # Formula: world_handle = R(θ) · local_handle
    _rotate_connector_path(el_xml, frame, target_stage.get('angle_deg'))


def _rotate_connector_path(el_xml, frame, angle_deg):
    """Rotate custGeom path vertices in a connector through frame rotation.

    Solution2: "For curved connectors, use rotated tangent directions as control
    handles. If local handle direction is d_local, then world handle is R(θ)·d_local."

    This ensures curved arrows and bezier connectors maintain their curvature
    direction after the parent stage rotates.
    """
    A = NS['a']
    P = NS['p']

    # Determine rotation angle from frame or explicit angle
    rot_deg = 0.0
    if frame is not None and abs(frame.rotation_deg) > 0.1:
        rot_deg = frame.rotation_deg
    elif angle_deg is not None and abs(angle_deg) > 0.1:
        rot_deg = angle_deg

    if abs(rot_deg) < 0.1:
        return  # No rotation needed

    sp_pr = el_xml.find('{%s}spPr' % P)
    if sp_pr is None:
        return

    cust_geom = sp_pr.find('{%s}custGeom' % A)
    if cust_geom is None:
        return

    cos_a = math.cos(math.radians(rot_deg))
    sin_a = math.sin(math.radians(rot_deg))

    for path_el in cust_geom.findall('.//{%s}path' % A):
        pw = int(path_el.get('w', 0))
        ph = int(path_el.get('h', 0))
        if pw <= 0 or ph <= 0:
            continue

        # Rotate all path control points around path center
        cx_p, cy_p = pw / 2.0, ph / 2.0

        for cmd in path_el:
            for pt in cmd.findall('{%s}pt' % A):
                ox = int(pt.get('x', 0))
                oy = int(pt.get('y', 0))
                dx = ox - cx_p
                dy = oy - cy_p
                nx = cos_a * dx - sin_a * dy + cx_p
                ny = sin_a * dx + cos_a * dy + cy_p
                pt.set('x', str(round(max(0, min(pw, nx)))))
                pt.set('y', str(round(max(0, min(ph, ny)))))

    # Also handle preset geometry adjustment guides that control curvature
    # (e.g., curvedConnector3, curvedConnector5 with adj guides)
    prst_geom = sp_pr.find('{%s}prstGeom' % A)
    if prst_geom is not None:
        prst = prst_geom.get('prst', '')
        if 'curved' in prst.lower() or 'arc' in prst.lower():
            # Curved preset connectors use adj guides for handle positions.
            # The connector's xfrm already handles spatial rotation,
            # but if flipH/flipV are needed for direction, set them.
            xfrm = sp_pr.find('{%s}xfrm' % A)
            if xfrm is not None:
                # Propagate rotation to OOXML xfrm/@rot (in 60000ths of degree)
                existing_rot = int(xfrm.get('rot', '0'))
                new_rot = existing_rot + round(rot_deg * 60000)
                xfrm.set('rot', str(new_rot))


def _generate_companion_families(companion_families, source_stage_positions,
                                  target_stage_positions, target_count,
                                  elements, visual_center=None,
                                  protected_regions=None, verbose=False):
    """Generate companion elements using structural family detection + transform inference.

    Phase 13c: Replaces semantic_pattern-based grouping with structural families.
    For each companion family, generates one instance per target stage using the
    inferred transform pattern (constant, alternating, progressive, rotational, etc.).

    Args:
        companion_families: List of family dicts from canonical_geometry["companion_families"]
        source_stage_positions: Source stage positions with center_x/center_y
        target_stage_positions: Target stage positions
        target_count: Number of target stages
        elements: All DB ShapeElement objects (for looking up xml_blob by element_id)
        visual_center: Optional {x, y} for radial transforms
        verbose: Print debug info

    Returns: List of XML elements to add to the slide.
    """
    # Build element lookup by ID
    elem_by_id = {e.id: e for e in elements}

    # Compute scale factors
    avg_src_cx = sum(s['cx'] for s in source_stage_positions) / len(source_stage_positions)
    avg_src_cy = sum(s['cy'] for s in source_stage_positions) / len(source_stage_positions)
    avg_tgt_cx = sum(s['cx'] for s in target_stage_positions) / len(target_stage_positions)
    avg_tgt_cy = sum(s['cy'] for s in target_stage_positions) / len(target_stage_positions)

    output_elements = []

    for family in companion_families:
        rel = family.get('count_relationship', '')
        if rel not in ('1:1', '2:1', 'partial'):
            continue

        members = family.get('members', [])
        if not members:
            continue

        pattern = family.get('transform_pattern', 'per_instance')
        params = family.get('transform_params', {})
        source_count = family.get('source_count', len(members))

        if verbose:
            print(f"\n  Companion family {family['family_id']}: "
                  f"{source_count} members, rel={rel}, pattern={pattern}")

        for target_idx in range(target_count):
            if target_idx >= len(target_stage_positions):
                break

            target_stage = target_stage_positions[target_idx]

            # Pick source member by proportional index mapping
            if source_count <= 1:
                src_member_idx = 0
            else:
                src_member_idx = round(target_idx * (source_count - 1) / max(1, target_count - 1))
            src_member_idx = min(src_member_idx, len(members) - 1)
            member = members[src_member_idx]

            # Look up the element
            elem = elem_by_id.get(member.get('element_id'))
            if elem is None:
                continue

            # Compute offset based on transform pattern
            dx_ratio = member.get('dx_ratio', 0)
            dy_ratio = member.get('dy_ratio', 0)

            if pattern == 'alternating':
                # Use side A/B based on stage parity
                first_side_a = params.get('first_side_a', True)
                is_side_a = ((target_idx % 2 == 0) == first_side_a)
                if is_side_a:
                    offset = params.get('offset_a', {'dx_ratio': dx_ratio, 'dy_ratio': dy_ratio})
                else:
                    offset = params.get('offset_b', {'dx_ratio': -dx_ratio, 'dy_ratio': dy_ratio})
                dx = offset.get('dx_ratio', dx_ratio) * avg_tgt_cx
                dy = offset.get('dy_ratio', dy_ratio) * avg_tgt_cy

            elif pattern == 'constant':
                const_dx = params.get('dx_ratio', dx_ratio)
                const_dy = params.get('dy_ratio', dy_ratio)
                dx = const_dx * avg_tgt_cx
                dy = const_dy * avg_tgt_cy

            elif pattern == 'slide_anchored':
                # Companions at fixed slide positions, assigned to nearest stage.
                # Each target stage picks the closest UNUSED source position.
                # When target_count > source_count, positions are reused via
                # angular/spatial interpolation between existing positions.
                positions = params.get('positions', [])
                if positions:
                    tgt_cx = target_stage['center_x']
                    tgt_cy = target_stage['center_y']

                    if target_count <= len(positions):
                        # Fewer or equal targets: greedy nearest assignment
                        # Use a simple nearest-position approach
                        best_pos = min(positions, key=lambda p:
                            math.hypot(p['abs_x'] - tgt_cx, p['abs_y'] - tgt_cy))
                    else:
                        # Perimeter interpolation: works for ALL topologies.
                        # Sort source positions by angle around a reference
                        # point, then interpolate along the perimeter arc to
                        # find the position matching the target stage's angle.
                        # This follows the actual geometry of source positions
                        # (rectangular, circular, L-shaped, etc.) instead of
                        # assuming a linear ordering.
                        if visual_center:
                            ref_x = visual_center.get('x', 0)
                            ref_y = visual_center.get('y', 0)
                        else:
                            # Fallback: centroid of source positions
                            ref_x = sum(p['abs_x'] for p in positions) / len(positions)
                            ref_y = sum(p['abs_y'] for p in positions) / len(positions)

                        sp_with_angle = []
                        for sp in positions:
                            a = math.atan2(sp['abs_y'] - ref_y, sp['abs_x'] - ref_x)
                            sp_with_angle.append((a, sp))
                        sp_with_angle.sort(key=lambda x: x[0])
                        n_src = len(sp_with_angle)

                        tgt_angle = math.atan2(tgt_cy - ref_y, tgt_cx - ref_x)

                        best_pos = None
                        for k in range(n_src):
                            a1, p1 = sp_with_angle[k]
                            a2, p2 = sp_with_angle[(k + 1) % n_src]
                            if k == n_src - 1:
                                a2 = a2 + 2 * math.pi
                            ta = tgt_angle
                            if ta < a1:
                                ta += 2 * math.pi
                            if a1 <= ta <= a2:
                                span = a2 - a1
                                t = (ta - a1) / span if span > 1e-6 else 0.5
                                best_pos = {
                                    'abs_x': p1['abs_x'] + t * (p2['abs_x'] - p1['abs_x']),
                                    'abs_y': p1['abs_y'] + t * (p2['abs_y'] - p1['abs_y']),
                                }
                                break
                        if best_pos is None:
                            best_pos = min(positions, key=lambda p:
                                math.hypot(p['abs_x'] - tgt_cx, p['abs_y'] - tgt_cy))

                    # Use absolute position directly (not stage-relative)
                    new_x = round(best_pos['abs_x'] - elem.width / 2)
                    new_y = round(best_pos['abs_y'] - elem.height / 2)
                    new_x, new_y = _clamp_to_safe_region(
                        new_x, new_y, elem.width, elem.height, protected_regions)
                    # Skip the normal offset computation below
                    try:
                        el_xml = etree.fromstring(elem.xml_blob)
                        _update_group_position(el_xml, new_x, new_y)
                        _update_shape_name_stage(el_xml, target_idx + 1)
                        output_elements.append(el_xml)
                        if verbose:
                            print(f"    Stage {target_idx + 1}: ({new_x:,}, {new_y:,})")
                    except Exception as e:
                        if verbose:
                            print(f"    Stage {target_idx + 1}: ERROR {e}")
                    continue  # skip the normal position computation

            elif pattern == 'progressive':
                # Interpolate between start and end offsets
                t = target_idx / max(1, target_count - 1)
                start_dx = params.get('start_dx_ratio', dx_ratio)
                end_dx = params.get('end_dx_ratio', dx_ratio)
                start_dy = params.get('start_dy_ratio', dy_ratio)
                end_dy = params.get('end_dy_ratio', dy_ratio)
                dx = (start_dx + t * (end_dx - start_dx)) * avg_tgt_cx
                dy = (start_dy + t * (end_dy - start_dy)) * avg_tgt_cy

            elif pattern == 'rotational' and visual_center:
                # Rotate offset vector by angular difference
                vc_x = visual_center.get('x', 0)
                vc_y = visual_center.get('y', 0)

                # Source angle from member's stage
                src_stage_idx = member.get('stage_index', 1) - 1
                if src_stage_idx < len(source_stage_positions):
                    src_stage = source_stage_positions[src_stage_idx]
                    src_angle = src_stage.get('angle_deg')
                    if src_angle is None:
                        src_angle = math.degrees(math.atan2(
                            src_stage['center_y'] - vc_y, src_stage['center_x'] - vc_x))
                else:
                    src_angle = 0

                tgt_angle = target_stage.get('angle_deg')
                if tgt_angle is None:
                    tgt_angle = math.degrees(math.atan2(
                        target_stage['center_y'] - vc_y, target_stage['center_x'] - vc_x))

                d_angle = math.radians(tgt_angle - src_angle)
                raw_dx = dx_ratio * avg_tgt_cx
                raw_dy = dy_ratio * avg_tgt_cy
                dx = raw_dx * math.cos(d_angle) - raw_dy * math.sin(d_angle)
                dy = raw_dx * math.sin(d_angle) + raw_dy * math.cos(d_angle)

            elif pattern == 'radial_outward' and visual_center:
                # Place companion along outward vector from center through stage
                vc_x = visual_center.get('x', 0)
                vc_y = visual_center.get('y', 0)
                dir_x = target_stage['center_x'] - vc_x
                dir_y = target_stage['center_y'] - vc_y
                dist = math.hypot(dir_x, dir_y) or 1
                unit_x = dir_x / dist
                unit_y = dir_y / dist
                radial_r = params.get('radial_distance_ratio', 1.0)
                dx = unit_x * radial_r * avg_tgt_cx
                dy = unit_y * radial_r * avg_tgt_cy

            elif pattern == 'per_instance':
                # Interpolate between stored offsets for new stage counts
                offsets = params.get('offsets', [])
                if offsets and len(offsets) >= 2:
                    t = target_idx / max(1, target_count - 1)
                    src_t = t * (len(offsets) - 1)
                    lo = int(src_t)
                    hi = min(lo + 1, len(offsets) - 1)
                    frac = src_t - lo
                    dx = ((1 - frac) * offsets[lo]['dx_ratio']
                          + frac * offsets[hi]['dx_ratio']) * avg_tgt_cx
                    dy = ((1 - frac) * offsets[lo]['dy_ratio']
                          + frac * offsets[hi]['dy_ratio']) * avg_tgt_cy
                else:
                    dx = dx_ratio * avg_tgt_cx
                    dy = dy_ratio * avg_tgt_cy

            else:
                # mirrored / clustered / unknown fallback
                dx = dx_ratio * avg_tgt_cx
                dy = dy_ratio * avg_tgt_cy

            new_x = round(target_stage['center_x'] + dx - elem.width / 2)
            new_y = round(target_stage['center_y'] + dy - elem.height / 2)

            # Clamp to safe region (avoids title/footer overlap)
            new_x, new_y = _clamp_to_safe_region(
                new_x, new_y, elem.width, elem.height, protected_regions
            )

            try:
                el_xml = etree.fromstring(elem.xml_blob)

                # Phase 3: Port-aware connector re-solving
                # For cxnSp (connector shapes), align to stage port instead of
                # generic center+offset. Preserves connector length and direction.
                is_cxn = elem.shape_type == 'connector' or (
                    el_xml.tag.endswith('}cxnSp') if '}' in el_xml.tag
                    else el_xml.tag == 'cxnSp')
                if is_cxn:
                    _reposition_connector_to_port(
                        el_xml, elem, target_stage, source_stage_positions,
                        src_member_idx, members)

                else:
                    _update_group_position(el_xml, new_x, new_y)
                _update_shape_name_stage(el_xml, target_idx + 1)
                output_elements.append(el_xml)

                if verbose:
                    print(f"    Stage {target_idx + 1}: ({new_x:,}, {new_y:,})")
            except Exception as e:
                if verbose:
                    print(f"    Stage {target_idx + 1}: ERROR {e}")

    return output_elements


def _generate_orphaned_companions(after_parent, companion_families,
                                  source_stage_positions, target_stage_positions,
                                  target_count, verbose=False):
    """Emit external_companion elements that are not in any companion family.

    These are elements (connectors, icons, decoratives) stored with
    element_role='external_companion' and companion_family_id=None.
    They are repositioned using their stage_index and the offset between
    their source position and the source stage center.

    This is a universal fallback: any element with a stage_index gets
    proportionally mapped to the corresponding target stage.
    """
    # Collect element IDs already covered by companion families
    covered_ids = set()
    for fam in (companion_families or []):
        for member in fam.get('members', []):
            covered_ids.add(member.get('element_id'))

    source_count = len(source_stage_positions)
    output_elements = []

    for elem in after_parent:
        if elem.id in covered_ids:
            continue
        if elem.element_role not in ('external_companion', 'stage_companion'):
            continue
        if not elem.xml_blob:
            continue

        # Determine which target stages this element maps to
        src_stage_idx = (elem.stage_index or 1) - 1  # 0-based
        if src_stage_idx >= source_count:
            src_stage_idx = source_count - 1

        src_stage = source_stage_positions[src_stage_idx]

        # Compute offset from source stage center
        dx = elem.x - (src_stage['center_x'] - src_stage['cx'] // 2)
        dy = elem.y - (src_stage['center_y'] - src_stage['cy'] // 2)
        # Normalize by source stage size for scale-invariant repositioning
        dx_ratio = dx / max(1, src_stage['cx']) if src_stage['cx'] else 0
        dy_ratio = dy / max(1, src_stage['cy']) if src_stage['cy'] else 0

        for target_idx in range(target_count):
            if target_idx >= len(target_stage_positions):
                break

            # Proportional clone source mapping
            if source_count <= 1:
                mapped_src = 0
            else:
                mapped_src = round(target_idx * (source_count - 1) /
                                   max(1, target_count - 1))
            # Only emit if this target maps to our source stage
            if mapped_src != src_stage_idx:
                continue

            tgt_stage = target_stage_positions[target_idx]

            # Reposition using offset ratios
            new_x = round(tgt_stage['center_x'] - tgt_stage['cx'] // 2
                          + dx_ratio * tgt_stage['cx'])
            new_y = round(tgt_stage['center_y'] - tgt_stage['cy'] // 2
                          + dy_ratio * tgt_stage['cy'])

            try:
                el_xml = etree.fromstring(elem.xml_blob)
                _update_group_position(el_xml, new_x, new_y)
                _update_shape_name_stage(el_xml, target_idx + 1)
                output_elements.append(el_xml)
                if verbose:
                    print(f"    Orphan companion {elem.semantic_name} → "
                          f"stage {target_idx + 1}: ({new_x:,}, {new_y:,})")
            except Exception as e:
                if verbose:
                    print(f"    Orphan companion {elem.semantic_name}: ERROR {e}")

    return output_elements


def _mirror_group_horizontal(el, slide_center_x):
    """Mirror a group element horizontally around the slide center.

    Used when a right-side template is used for a left-side position (or vice versa).
    Flips X positions of the group and all children.
    """
    xfrm = el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % NS['a'])
    ext = xfrm.find('{%s}ext' % NS['a'])
    if off is None or ext is None:
        return

    old_x = int(off.get('x', 0))
    width = int(ext.get('cx', 0))
    # Mirror: new_x = 2*center - old_x - width
    new_x = round(2 * slide_center_x - old_x - width)

    # Apply flip attribute to the xfrm
    current_flipH = xfrm.get('flipH', '0')
    xfrm.set('flipH', '0' if current_flipH == '1' else '1')

    off.set('x', str(new_x))


# =============================================================================
# Phase 11: Animation & Transition Preservation
# =============================================================================

def _inject_animations_and_transitions(slide, template, new_parent, parent_grp,
                                       desc, target_stages, verbose=False):
    """Phase 11: Inject animations and transitions into the generated slide.

    - Transitions are per-slide (no shape references) → deepcopy directly
    - Animations reference shape IDs that may have changed → remap spTgt/@spid
    """
    P = NS['p']

    if not template.animations_json:
        return

    try:
        anim_data = json.loads(template.animations_json)
    except (json.JSONDecodeError, TypeError):
        return

    # Phase 11C: Transition preservation (simple deepcopy, no ID remapping)
    transition_xml = anim_data.get('transition_xml')
    if transition_xml:
        try:
            trans_el = etree.fromstring(transition_xml)
            slide._element.append(trans_el)
            if verbose:
                print("  Added slide transition")
        except Exception:
            pass

    # Phase 11B: Animation timing with shape ID remapping
    timing_xml = anim_data.get('timing_xml')
    if not timing_xml:
        return

    try:
        timing_el = etree.fromstring(timing_xml)
    except Exception:
        return

    # Build shape ID map: walk old parent and new parent in parallel
    from geometry_engine import _build_shape_id_map
    shape_id_map = _build_shape_id_map(parent_grp, new_parent, desc.unit_tag)

    if shape_id_map:
        # Remap all spTgt references
        for sp_tgt in timing_el.iter('{%s}spTgt' % P):
            old_spid = sp_tgt.get('spid', '')
            if old_spid in shape_id_map:
                sp_tgt.set('spid', shape_id_map[old_spid])
            elif old_spid:
                # Shape was removed (downscaling) — mark for removal
                sp_tgt.set('_remove', '1')

        # Remove animation nodes targeting deleted shapes
        _remove_orphaned_animations(timing_el, P)

    slide._element.append(timing_el)
    if verbose:
        remapped = len(shape_id_map) if shape_id_map else 0
        print(f"  Added animations (remapped {remapped} shape IDs)")


def _remove_orphaned_animations(timing_el, P):
    """Remove animation nodes whose spTgt references deleted shapes."""
    # Walk bottom-up: find par/seq nodes containing orphaned spTgt and remove them
    to_remove = []
    for sp_tgt in timing_el.iter('{%s}spTgt' % P):
        if sp_tgt.get('_remove') == '1':
            # Walk up to find the nearest par (animation group) to remove
            parent = sp_tgt.getparent()
            while parent is not None and parent is not timing_el:
                tag = parent.tag.split('}')[-1] if '}' in parent.tag else parent.tag
                if tag == 'par':
                    to_remove.append((parent.getparent(), parent))
                    break
                parent = parent.getparent()

    for container, child in to_remove:
        if container is not None and child in container:
            container.remove(child)


# =============================================================================
# Flatten-on-Output: Unwrap VirtualWrapper / CompositeBand at emit time
# =============================================================================

def _is_virtual_wrapper(el):
    """Check if an element is a _VirtualWrapper synthetic group."""
    cnv = el.find('{%s}nvGrpSpPr/{%s}cNvPr' % (NS['p'], NS['p']))
    return cnv is not None and cnv.get('name') == '_VirtualWrapper'


def _is_composite_band(el):
    """Check if an element is a _CompositeBand synthetic group."""
    cnv = el.find('{%s}nvGrpSpPr/{%s}cNvPr' % (NS['p'], NS['p']))
    return cnv is not None and cnv.get('name') == '_CompositeBand'


def _apply_group_transform_to_child(child, grp_off_x, grp_off_y,
                                     grp_ext_cx, grp_ext_cy,
                                     grp_ch_off_x, grp_ch_off_y,
                                     grp_ch_ext_cx, grp_ch_ext_cy):
    """Apply a parent group's transform to a child element's position.

    For identity transforms (off==chOff, ext==chExt), this is a no-op.
    For non-identity, scales and translates the child's position from
    child-space into the parent's slide-space.
    """
    # Compute scale factors
    sx = grp_ext_cx / grp_ch_ext_cx if grp_ch_ext_cx else 1.0
    sy = grp_ext_cy / grp_ch_ext_cy if grp_ch_ext_cy else 1.0

    # Identity transform — no adjustment needed
    if (abs(sx - 1.0) < 1e-6 and abs(sy - 1.0) < 1e-6
            and grp_off_x == grp_ch_off_x and grp_off_y == grp_ch_off_y):
        return

    # Determine child tag to find xfrm
    A = NS['a']
    tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
    if tag == 'grpSp':
        xfrm = child.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], A))
    elif tag in ('sp', 'pic', 'cxnSp'):
        xfrm = child.find('{%s}spPr/{%s}xfrm' % (NS['p'], A))
        if xfrm is None:
            xfrm = child.find('{%s}spPr/{%s}xfrm' % (A, A))
    else:
        return

    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is None or ext is None:
        return

    # Transform: slide_pos = grp_off + (child_pos - grp_ch_off) * scale
    cx = int(off.get('x', 0))
    cy_val = int(off.get('y', 0))
    new_x = int(grp_off_x + (cx - grp_ch_off_x) * sx)
    new_y = int(grp_off_y + (cy_val - grp_ch_off_y) * sy)
    off.set('x', str(new_x))
    off.set('y', str(new_y))

    ecx = int(ext.get('cx', 0))
    ecy = int(ext.get('cy', 0))
    ext.set('cx', str(int(ecx * sx)))
    ext.set('cy', str(int(ecy * sy)))


def _read_group_xfrm(grp_el):
    """Read off, ext, chOff, chExt from a grpSp element. Returns dict or None."""
    A = NS['a']
    xfrm = grp_el.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], A))
    if xfrm is None:
        return None
    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    ch_off = xfrm.find('{%s}chOff' % A)
    ch_ext = xfrm.find('{%s}chExt' % A)
    if off is None or ext is None:
        return None
    return {
        'off_x': int(off.get('x', 0)), 'off_y': int(off.get('y', 0)),
        'ext_cx': int(ext.get('cx', 0)), 'ext_cy': int(ext.get('cy', 0)),
        'ch_off_x': int(ch_off.get('x', 0)) if ch_off is not None else int(off.get('x', 0)),
        'ch_off_y': int(ch_off.get('y', 0)) if ch_off is not None else int(off.get('y', 0)),
        'ch_ext_cx': int(ch_ext.get('cx', 0)) if ch_ext is not None else int(ext.get('cx', 0)),
        'ch_ext_cy': int(ch_ext.get('cy', 0)) if ch_ext is not None else int(ext.get('cy', 0)),
    }


def _flatten_to_sptree(sp_tree, new_parent, verbose=False):
    """Emit generated elements into sp_tree, flattening virtual wrappers.

    If new_parent is a _VirtualWrapper, its children are emitted directly
    into sp_tree (unwrapped). If any child is a _CompositeBand, its
    grandchildren (the actual shapes) are emitted directly.

    For non-virtual parents, new_parent is appended as-is (existing behavior).

    Z-order restoration: CompositeBand children may carry ``_origIdx``
    attributes recording their original position in the source spTree.
    After collecting all flattened elements, we sort by _origIdx (when
    present) so cross-band interleaving (e.g. 3D pyramid layering) is
    preserved.  The _origIdx attribute is stripped before emitting to
    keep the output OOXML clean.

    This ensures the output PPTX matches the original structural topology:
    templates that had flat sp siblings remain flat, not wrapped in synthetic groups.
    """
    if not _is_virtual_wrapper(new_parent):
        # Normal case: parent is a real group, append as-is
        sp_tree.append(new_parent)
        return

    # VirtualWrapper: collect all children, then sort by original z-order
    wrapper_xf = _read_group_xfrm(new_parent)
    collected = []  # list of (orig_idx, element)

    for child in list(new_parent):
        child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag

        # Skip nvGrpSpPr and grpSpPr (wrapper metadata, not content)
        if child_tag in ('nvGrpSpPr', 'grpSpPr'):
            continue

        if child_tag == 'grpSp' and _is_composite_band(child):
            # CompositeBand: extract grandchildren (the actual shapes)
            band_xf = _read_group_xfrm(child)
            for grandchild in list(child):
                gc_tag = grandchild.tag.split('}')[-1] if '}' in grandchild.tag else grandchild.tag
                if gc_tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue
                gc = deepcopy(grandchild)
                # Apply CompositeBand transform if non-identity
                if band_xf:
                    _apply_group_transform_to_child(
                        gc, band_xf['off_x'], band_xf['off_y'],
                        band_xf['ext_cx'], band_xf['ext_cy'],
                        band_xf['ch_off_x'], band_xf['ch_off_y'],
                        band_xf['ch_ext_cx'], band_xf['ch_ext_cy'])
                # Apply VirtualWrapper transform if non-identity
                if wrapper_xf:
                    _apply_group_transform_to_child(
                        gc, wrapper_xf['off_x'], wrapper_xf['off_y'],
                        wrapper_xf['ext_cx'], wrapper_xf['ext_cy'],
                        wrapper_xf['ch_off_x'], wrapper_xf['ch_off_y'],
                        wrapper_xf['ch_ext_cx'], wrapper_xf['ch_ext_cy'])
                # Read original XML index if tagged
                orig_idx = gc.get('_origIdx')
                idx_val = int(orig_idx) if orig_idx is not None else None
                collected.append((idx_val, gc))
        else:
            # Regular child (sp, cxnSp, pic, real grpSp): emit directly
            el = deepcopy(child)
            # Apply VirtualWrapper transform if non-identity
            if wrapper_xf:
                _apply_group_transform_to_child(
                    el, wrapper_xf['off_x'], wrapper_xf['off_y'],
                    wrapper_xf['ext_cx'], wrapper_xf['ext_cy'],
                    wrapper_xf['ch_off_x'], wrapper_xf['ch_off_y'],
                    wrapper_xf['ch_ext_cx'], wrapper_xf['ch_ext_cy'])
            orig_idx = el.get('_origIdx')
            idx_val = int(orig_idx) if orig_idx is not None else None
            collected.append((idx_val, el))

    # Sort by original XML index to restore cross-band interleaving.
    # Elements without _origIdx keep their relative order (stable sort,
    # assigned a large index so they appear after indexed elements).
    has_indices = any(idx is not None for idx, _ in collected)
    if has_indices:
        fallback = max((idx for idx, _ in collected if idx is not None),
                       default=0) + 1
        collected.sort(key=lambda pair: pair[0] if pair[0] is not None else fallback)

    # Emit to sp_tree, stripping the temporary _origIdx attribute
    for _, el in collected:
        if el.get('_origIdx') is not None:
            del el.attrib['_origIdx']
        sp_tree.append(el)

    if verbose:
        sorted_tag = " (z-order restored)" if has_indices else ""
        print(f"  Flattened VirtualWrapper: {len(collected)} elements emitted directly to spTree{sorted_tag}")


# =============================================================================
# Core Generation
# =============================================================================

def generate_from_db(template_name: str, target_stages: int,
                     output_path: str = None, verbose: bool = False) -> str:
    """
    Generate a PPTX from a learned template in the database.

    No source PPTX file is needed.
    Returns: output file path
    """
    # Reset Phase 17 name-fallback counters for this generation run
    global _NAME_FALLBACK_COUNTS
    _NAME_FALLBACK_COUNTS = {"prune_stage": 0, "callout_stage": 0, "callout_pattern": 0}

    db = get_db()

    # Find template
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    if not template.layout_descriptor_json:
        raise ValueError(f"Template '{template_name}' has no layout descriptor. Re-learn it.")
    if not template.parent_group_xml:
        raise ValueError(f"Template '{template_name}' has no parent group XML. Re-learn it.")

    print(f"Generating from DB: {template.name}")
    print(f"  Source stages: {template.stage_count}")
    print(f"  Target stages: {target_stages}")

    # Reconstruct LayoutDescriptor from stored JSON
    desc_dict = json.loads(template.layout_descriptor_json)
    desc = LayoutDescriptor.from_dict(desc_dict)

    if verbose:
        print(f"  Descriptor loaded: {desc.source_unit_count} units, "
              f"lid={desc.has_lid}, overlap={desc.overlap_ratio:.4f}")

    # Reconstruct parent group XML element
    parent_grp = etree.fromstring(template.parent_group_xml)

    # Extract source units from parent group
    if desc.unit_tag == "grpSp":
        source_units = parent_grp.findall('{%s}grpSp' % NS['p'])
    else:
        source_units = parent_grp.findall('{%s}sp' % NS['p'])

    # If descriptor has fewer units than sp children, some sp are non-stage
    # structural elements (spines, bars). Filter source_units to match desc.units.
    if desc.unit_tag == "sp" and len(source_units) > desc.source_unit_count:
        _unit_positions = set()
        for u in desc.units:
            _unit_positions.add((u.x, u.y, u.cx, u.cy))
        _filtered = []
        for su in source_units:
            _xfrm = su.find('{%s}spPr/{%s}xfrm' % (NS['p'], NS['a']))
            if _xfrm is None:
                _xfrm = su.find('{%s}spPr/{%s}xfrm' % (NS['a'], NS['a']))
            if _xfrm is not None:
                _off = _xfrm.find('{%s}off' % NS['a'])
                _ext = _xfrm.find('{%s}ext' % NS['a'])
                if _off is not None and _ext is not None:
                    _pos = (int(_off.get('x')), int(_off.get('y')),
                            int(_ext.get('cx')), int(_ext.get('cy')))
                    if _pos in _unit_positions:
                        _filtered.append(su)
        if len(_filtered) == desc.source_unit_count:
            source_units = _filtered

    if verbose:
        print(f"  Source units from XML: {len(source_units)}")

    # Phase 1C: Progressive degradation — never crash, always produce output
    degradation_level = 0
    degradation_reason = ""
    new_parent = None

    # Level 0: Full solve (canonical + DLM + companions + text scaling + connectors)
    try:
        new_parent = ld_generate(desc, target_stages, source_units, parent_grp,
                                 verbose=verbose)
    except Exception as e:
        degradation_reason = f"Full solve failed: {e}"
        log.warning(degradation_reason)

    # Level 1: Legacy solve (progression functions only, no DLM)
    if new_parent is None:
        degradation_level = 1
        try:
            fallback_desc = deepcopy(desc)
            fallback_desc.canonical_geometry = {}  # strip DLM
            new_parent = ld_generate(fallback_desc, target_stages, source_units,
                                     parent_grp, verbose=verbose)
            log.warning(f"Degraded to level 1 (legacy solve): {degradation_reason}")
        except Exception as e:
            degradation_reason += f"; Legacy solve failed: {e}"
            log.warning(degradation_reason)

    # Level 2: Identity pass-through (deepcopy source at original positions)
    if new_parent is None:
        degradation_level = 2
        try:
            from copy import deepcopy as dc2
            identity_parent = dc2(parent_grp)
            new_parent = identity_parent
            log.warning(f"Degraded to level 2 (identity pass-through): {degradation_reason}")
        except Exception as e:
            degradation_reason += f"; Identity failed: {e}"
            log.warning(degradation_reason)

    # Level 3: Return source slide unchanged with error report
    if new_parent is None:
        degradation_level = 3
        new_parent = deepcopy(parent_grp)
        log.error(f"Degraded to level 3 (raw copy): {degradation_reason}")

    if degradation_level > 0 and verbose:
        print(f"  *** DEGRADATION LEVEL {degradation_level} ***")
        print(f"  Reason: {degradation_reason}")

    # Build PPTX
    if not output_path:
        output_path = f"output/funnel_{target_stages}stage_db.pptx"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = template.slide_width
    prs.slide_height = template.slide_height

    # C1 Fix: Copy theme blob so scheme colors resolve correctly
    if template.theme_blob:
        try:
            dst_theme = None
            for rel in prs.slide_masters[0].part.rels.values():
                if 'theme' in rel.reltype:
                    dst_theme = rel.target_part
                    break
            if dst_theme is not None:
                dst_theme._blob = template.theme_blob
        except Exception as _te:
            log.warning(f"Could not copy theme: {_te}")

    # Use blank layout (index 6 is conventional, fall back to last layout)
    try:
        blank_layout = prs.slide_layouts[6]
    except IndexError:
        blank_layout = prs.slide_layouts[-1]
    slide = prs.slides.add_slide(blank_layout)
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))

    # Load all elements from DB
    elements = db.get_elements(template.id)
    is_roundtrip = (target_stages == template.stage_count)

    # --- Phase 23: Build dependency graph for ordering + closure pruning ---
    dep_graph = DependencyGraph()
    dep_graph.build_from_db_elements(elements)

    # Dependency closure pruning: when reducing stages, remove elements
    # owned by pruned stages (stage_index > target_stages).
    # Companion family members are excluded from pruning — they serve as
    # clone sources for proportional mapping to target stages.
    if not is_roundtrip:
        cg = json.loads(template.layout_descriptor_json).get(
            'canonical_geometry', {}) if template.layout_descriptor_json else {}
        companion_member_ids = set()
        for fam in cg.get('companion_families', []):
            for m in fam.get('members', []):
                companion_member_ids.add(m.get('element_id'))

        pruned_ids = set()
        for elem in elements:
            si = elem.stage_index
            if si is not None and si > target_stages:
                if elem.id not in companion_member_ids:
                    pruned_ids.add(elem.id)
        # Also prune dependents of pruned elements (closure).
        # Companion members are protected from closure pruning too.
        changed = True
        while changed:
            changed = False
            for nid, node in dep_graph.nodes.items():
                if nid not in pruned_ids and nid not in companion_member_ids:
                    for dep in node.depends_on:
                        if dep in pruned_ids:
                            pruned_ids.add(nid)
                            changed = True
        if pruned_ids and verbose:
            print(f"  Dependency closure: pruned {len(pruned_ids)} elements "
                  f"from stages > {target_stages}")
        elements = [e for e in elements if e.id not in pruned_ids]

    # --- Z-ORDER AWARE ASSEMBLY ---
    # Separate elements into: before-parent (low z), and after-parent (high z).
    # The parent group (Full Infographic) should sit right after non-structural,
    # non-repeating elements and before callout/connector elements.

    # Role-based dispatch: classify top-level elements into before/after parent.
    top_elements = [e for e in elements if e.parent_id is None]
    top_elements.sort(key=lambda e: (e.z_order or 0))

    before_parent = []
    after_parent = []
    for elem in top_elements:
        if elem.element_role:
            # Phase 2: role-based dispatch
            if elem.element_role in ('stage_unit', 'stage_internal'):
                continue  # Skip: inside parent group
            elif elem.element_role == 'fixed':
                before_parent.append(elem)
            elif elem.element_role == 'structural_decoration':
                before_parent.append(elem)
            elif elem.element_role in ('stage_companion', 'external_companion'):
                after_parent.append(elem)
            else:
                before_parent.append(elem)
        else:
            # Legacy fallback for elements without role
            if elem.element_category == 'structural' and elem.is_repeatable:
                continue
            if not elem.is_repeatable and elem.element_category not in ('decorative', 'visual'):
                before_parent.append(elem)
            else:
                after_parent.append(elem)

    # Compute source stage positions for spatial assignment in pruning
    # Include constraint engine targets for radial angle awareness
    _src_targets = compute_target_geometry(desc, template.stage_count)
    source_stage_positions = _get_stage_slide_positions(
        etree.fromstring(template.parent_group_xml), desc, targets=_src_targets)

    # 1. Add pre-parent elements (Subtitle, Title, Group 34, etc.)
    for elem in before_parent:
        try:
            el_xml = etree.fromstring(elem.xml_blob)
            if not is_roundtrip and elem.shape_type == 'group':
                _prune_group_to_stages(el_xml, target_stages,
                                       stage_positions=source_stage_positions,
                                       axis=desc.axis, db_elements=elements)
                if verbose:
                    print(f"  Added auxiliary group: {elem.semantic_name}")
            else:
                if verbose:
                    print(f"  Added element: {elem.semantic_name}")
            sp_tree.append(el_xml)
        except Exception as e:
            print(f"  Warning: Could not add {elem.semantic_name}: {e}")

    # 2. Add the generated parent group (Full Infographic) at correct z-position
    # Flatten-on-output: if new_parent is a VirtualWrapper (synthetic container
    # for templates with flat sp siblings), unwrap children directly into spTree
    # so the output matches the original structural topology.
    _flatten_to_sptree(sp_tree, new_parent, verbose=verbose)

    # 3. Add post-parent elements (callouts, icons, descriptions)
    if is_roundtrip:
        for elem in after_parent:
            try:
                el_xml = etree.fromstring(elem.xml_blob)
                sp_tree.append(el_xml)
                if verbose:
                    print(f"  Added element: {elem.semantic_name}")
            except Exception as e:
                print(f"  Warning: Could not add {elem.semantic_name}: {e}")
    else:
        # For scaled output: reposition per-stage callout elements
        # Extract visual_center and companion_families from genome
        cg = desc.canonical_geometry or {}
        visual_center = cg.get("visual_center")
        companion_families = cg.get("companion_families", [])
        protected_regions = cg.get("protected_regions", [])

        # Compute constraint engine targets to get angle_deg for radial stages
        source_targets = compute_target_geometry(desc, template.stage_count)
        target_targets = compute_target_geometry(desc, target_stages)

        source_stage_positions = _get_stage_slide_positions(
            etree.fromstring(template.parent_group_xml), desc, targets=source_targets)
        target_stage_positions = _get_stage_slide_positions(
            new_parent, desc, targets=target_targets)

        if source_stage_positions and target_stage_positions:
            if companion_families:
                # Phase 13c: Family-based generation (structural clustering + transform inference)
                callout_elements = _generate_companion_families(
                    companion_families, source_stage_positions, target_stage_positions,
                    target_stages, elements, visual_center=visual_center,
                    protected_regions=protected_regions, verbose=verbose)
            else:
                # Fallback: legacy semantic_pattern-based generation
                callout_elements = _reposition_callout_elements(
                    elements, source_stage_positions, target_stage_positions,
                    target_stages, axis=desc.axis, verbose=verbose,
                    visual_center=visual_center)
            for el_xml in callout_elements:
                sp_tree.append(el_xml)
            if verbose and callout_elements:
                print(f"  Added {len(callout_elements)} repositioned callout/connector elements")

            # Emit orphaned companions (external_companion with no family)
            orphan_elements = _generate_orphaned_companions(
                after_parent, companion_families,
                source_stage_positions, target_stage_positions,
                target_stages, verbose=verbose)
            for el_xml in orphan_elements:
                sp_tree.append(el_xml)
            if verbose and orphan_elements:
                print(f"  Added {len(orphan_elements)} orphaned companion elements")

    # Phase 11: Animation & Transition Preservation
    _inject_animations_and_transitions(
        slide, template, new_parent, parent_grp, desc,
        target_stages, verbose)

    prs.save(str(output_path))
    print(f"  Output: {output_path}")

    # Phase 17: Report name-fallback usage
    if verbose and any(_NAME_FALLBACK_COUNTS.values()):
        print(f"  Name fallbacks: {_NAME_FALLBACK_COUNTS}")

    return str(output_path)


def roundtrip_test(template_name: str, output_path: str = None,
                   verbose: bool = False) -> str:
    """Roundtrip test: generate with same stage count as source."""
    db = get_db()
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    if not output_path:
        output_path = f"output/funnel_{template.stage_count}stage_roundtrip_db.pptx"

    print(f"Roundtrip test: {template.name} ({template.stage_count} stages)")
    return generate_from_db(template_name, template.stage_count,
                            output_path, verbose)


def batch_generate(template_name: str, stage_counts: list,
                   verbose: bool = False):
    """Generate multiple stage variants."""
    for count in stage_counts:
        output = f"output/funnel_{count}stage_db.pptx"
        try:
            generate_from_db(template_name, count, output, verbose)
        except Exception as e:
            print(f"  ERROR generating {count}-stage: {e}")


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Template Generator - Phase 2: DB-Only Generation"
    )
    sub = parser.add_subparsers(dest='command')

    gen_p = sub.add_parser('generate', help='Generate PPTX from DB')
    gen_p.add_argument('--template', '-t', required=True, help='Template name')
    gen_p.add_argument('--stages', '-s', type=int, required=True, help='Target stage count')
    gen_p.add_argument('--output', '-o', help='Output PPTX path')
    gen_p.add_argument('--verbose', '-v', action='store_true')

    rt_p = sub.add_parser('roundtrip', help='Roundtrip test (same stage count)')
    rt_p.add_argument('--template', '-t', required=True, help='Template name')
    rt_p.add_argument('--output', '-o', help='Output PPTX path')
    rt_p.add_argument('--verbose', '-v', action='store_true')

    batch_p = sub.add_parser('batch', help='Generate multiple variants')
    batch_p.add_argument('--template', '-t', required=True, help='Template name')
    batch_p.add_argument('--stages', nargs='+', type=int, default=[3, 4, 5, 7],
                         help='Stage counts to generate')
    batch_p.add_argument('--verbose', '-v', action='store_true')

    args = parser.parse_args()

    if args.command == 'generate':
        generate_from_db(args.template, args.stages, args.output, args.verbose)
    elif args.command == 'roundtrip':
        roundtrip_test(args.template, args.output, args.verbose)
    elif args.command == 'batch':
        batch_generate(args.template, args.stages, args.verbose)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
