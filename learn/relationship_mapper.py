"""Relationship mapper — compute relative offsets for companions,
connectors, and fixed elements (Rule 6).

All relationships are stored as relative offsets that survive scaling:
- Companions: offset from anchor stage center, normalized by stage size
- Connectors: stage index references + connection site
- Fixed: position relative to stage group bounding box
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from detect.types import (
    BBox, CompanionRecord, ConnectorRecord, DetectionResult, ElementRecord,
)
from .types import CompanionSpec, ConnectorSpec, FixedSpec
from .template_extractor import extract_element_xml
from .property_fitter import fit_property


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def map_companions(
    companions: List[CompanionRecord],
    stages: List[List[ElementRecord]],
) -> List[CompanionSpec]:
    """Map companion elements to their learned specifications.

    Groups companions by structural similarity, then by purpose text.
    Companions that share the same structure and appear at different
    anchor stages are merged into a single per_stage role with
    property progressions.

    Args:
        companions: Companion records from detection.
        stages: Ordered stages from detection.

    Returns:
        List of CompanionSpec, one per unique companion role.
    """
    if not companions:
        return []

    n_stages = len(stages)

    # --- Phase 1: Group by normalized purpose (handles the easy cases) ---
    purpose_groups: Dict[str, List[CompanionRecord]] = {}
    for comp in companions:
        purpose = comp.element.metadata.get("vision_purpose", "")
        key = _normalize_purpose(purpose) if purpose else f"comp_{comp.element.index}"
        purpose_groups.setdefault(key, []).append(comp)

    # Separate into already-grouped (>1 member at different anchors)
    # and ungrouped (singles that purpose normalization failed to merge)
    grouped: Dict[str, List[CompanionRecord]] = {}
    ungrouped: List[CompanionRecord] = []
    for key, group in purpose_groups.items():
        if len(group) > 1:
            anchors = set(c.anchor_stage for c in group)
            if len(anchors) > 1:
                # Purpose normalization worked — keep this group
                grouped[key] = group
            else:
                # All at same anchor despite same purpose — keep as singles
                for c in group:
                    ungrouped.append(c)
        else:
            ungrouped.append(group[0])

    # --- Phase 2: Structural grouping for ungrouped companions ---
    # Companions that purpose normalization couldn't merge (e.g.,
    # "Research icon" vs "Planning icon") but are structurally identical
    # and appear at different stages → merge them.
    if ungrouped and n_stages >= 2:
        struct_groups: Dict[tuple, List[CompanionRecord]] = {}
        for comp in ungrouped:
            skey = _structural_key(comp)
            struct_groups.setdefault(skey, []).append(comp)

        remaining_ungrouped: List[CompanionRecord] = []
        for skey, sgroup in struct_groups.items():
            anchors = set(c.anchor_stage for c in sgroup)

            if len(anchors) >= 2 and len(sgroup) == len(anchors):
                # Clean 1:1 mapping — one companion per anchor stage.
                # This is a single per_stage role.
                merged_key = f"struct_{id(sgroup)}"
                grouped[merged_key] = sgroup

            elif len(anchors) >= 2 and len(sgroup) > len(anchors):
                # Multiple companions per anchor with same structure.
                # Sub-divide by offset direction to separate roles.
                sub_groups = _subdivide_by_offset(sgroup)
                for i, sub in enumerate(sub_groups):
                    sub_anchors = set(c.anchor_stage for c in sub)
                    if len(sub_anchors) >= 2:
                        grouped[f"struct_{id(sgroup)}_{i}"] = sub
                    else:
                        remaining_ungrouped.extend(sub)
            else:
                # All at same anchor — can't merge
                remaining_ungrouped.extend(sgroup)

        ungrouped = remaining_ungrouped

    # Any still-ungrouped companions become single-instance specs
    for c in ungrouped:
        grouped[f"comp_{c.element.index}"] = [c]

    # --- Phase 3: Build specs from groups ---
    specs = []
    for group_key, group in grouped.items():
        if len(group) == 1:
            comp = group[0]
            specs.append(CompanionSpec(
                xml_blob=extract_element_xml(comp.element),
                offset_x=comp.offset_x,
                offset_y=comp.offset_y,
                purpose=comp.element.metadata.get("vision_purpose", ""),
                width=comp.element.bbox.cx,
                height=comp.element.bbox.cy,
                text=comp.element.metadata.get("text_content", ""),
                per_stage=False,
                anchor_stage=comp.anchor_stage,
                z_order=comp.element.index,
            ))
        else:
            specs.append(_build_multi_instance_spec(group))

    return specs


def map_connectors(
    connectors: List[ConnectorRecord],
) -> List[ConnectorSpec]:
    """Map connector elements to their learned specifications.

    Connectors are stored with stage index references and connection
    sites. Generation creates one connector between each adjacent
    stage pair.

    Args:
        connectors: Connector records from detection.

    Returns:
        List of ConnectorSpec (typically one template connector).
    """
    if not connectors:
        return []

    # Group connectors by structural similarity, count instances per type.
    # The instance count tells generation whether to produce N-1 (pair)
    # or N (per-stage) connectors.
    hash_to_conns: Dict[int, List[ConnectorRecord]] = {}
    for conn in connectors:
        xml = extract_element_xml(conn.element)
        xml_hash = hash(xml[:200]) if xml else hash(conn.element.index)
        hash_to_conns.setdefault(xml_hash, []).append(conn)

    specs = []
    for xml_hash, group in hash_to_conns.items():
        # Sort by element index for consistent ordering
        group_sorted = sorted(group, key=lambda c: c.element.index)
        rep = group_sorted[0]
        xml = extract_element_xml(rep.element)
        per_z = [c.element.index for c in group_sorted]
        per_blobs = [extract_element_xml(c.element) for c in group_sorted]
        specs.append(ConnectorSpec(
            xml_blob=xml,
            from_site=rep.from_site,
            to_site=rep.to_site,
            purpose=rep.element.metadata.get("vision_purpose", ""),
            z_order=rep.element.index,
            source_instance_count=len(group),
            per_instance_z_orders=per_z,
            per_instance_blobs=per_blobs,
        ))

    return specs


def map_fixed(
    fixed: List[ElementRecord],
    stages: List[List[ElementRecord]],
    slide_w: int,
    slide_h: int,
) -> List[FixedSpec]:
    """Map fixed elements to positions relative to the stage group bbox.

    Fixed elements (titles, backgrounds, decorative) are positioned
    relative to the bounding box of all stages. This way, when the
    stage group expands/contracts at a different N, fixed elements
    maintain their relative position.

    Args:
        fixed: Fixed element records from detection.
        stages: Ordered stages (for computing group bbox).
        slide_w, slide_h: Slide dimensions in EMU.

    Returns:
        List of FixedSpec with relative positioning.
    """
    if not fixed:
        return []

    # Compute stage group bounding box
    group_bbox = _stage_group_bbox(stages)

    specs = []
    for el in fixed:
        xml = extract_element_xml(el)
        purpose = el.metadata.get("vision_purpose", "")

        if group_bbox is not None:
            gx, gy, gw, gh = group_bbox
            # Relative position within the stage group's coordinate space
            # 0,0 = top-left of group bbox; 1,1 = bottom-right
            rel_x = ((el.bbox.center_x - gx) / gw) if gw > 0 else 0.5
            rel_y = ((el.bbox.center_y - gy) / gh) if gh > 0 else 0.5

            # Residual: difference between actual position and the
            # relative position mapped back to absolute. This captures
            # the exact offset that relative positioning alone can't.
            predicted_x = gx + rel_x * gw
            predicted_y = gy + rel_y * gh
            abs_offset_x = int(el.bbox.center_x - predicted_x)
            abs_offset_y = int(el.bbox.center_y - predicted_y)
        else:
            # No stages — position relative to slide
            rel_x = el.bbox.center_x / slide_w if slide_w > 0 else 0.5
            rel_y = el.bbox.center_y / slide_h if slide_h > 0 else 0.5
            abs_offset_x = 0
            abs_offset_y = 0

        specs.append(FixedSpec(
            xml_blob=xml,
            rel_x=rel_x,
            rel_y=rel_y,
            abs_offset_x=abs_offset_x,
            abs_offset_y=abs_offset_y,
            width=el.bbox.cx,
            height=el.bbox.cy,
            purpose=purpose,
            text=el.metadata.get("text_content", ""),
            z_order=el.index,
        ))

    return specs


# ---------------------------------------------------------------------------
#  Helpers: companion grouping
# ---------------------------------------------------------------------------

def _structural_key(comp: CompanionRecord) -> tuple:
    """Compute a structural fingerprint for grouping companions.

    Companions with the same tag, preset geometry, aspect ratio, and
    approximate size are structurally similar — likely the same visual
    role repeated across stages.
    """
    el = comp.element
    tag = el.tag
    preset = el.metadata.get("preset_geom", "")
    # Aspect ratio bucket (0.25 resolution)
    cy = max(el.bbox.cy, 1)
    aspect = round((el.bbox.cx / cy) * 4) / 4
    has_text = bool(el.metadata.get("text_content", "").strip())
    # Area bucket — log10 with 0.5 resolution
    area_bucket = round(math.log10(max(el.bbox.area, 1)) * 2) / 2
    return (tag, preset, aspect, has_text, area_bucket)


def _subdivide_by_offset(
    companions: List[CompanionRecord],
) -> List[List[CompanionRecord]]:
    """Split a structural group into sub-groups by offset direction.

    When multiple companions share the same structural fingerprint and
    appear at overlapping anchor stages, their offset angle from the
    anchor stage center distinguishes different roles (e.g., a title
    to the right vs a number label overlapping the shape center).
    """
    if len(companions) <= 1:
        return [companions]

    # Compute offset angle for each companion
    angles: List[Tuple[float, CompanionRecord]] = []
    for c in companions:
        angle = math.atan2(c.offset_y, c.offset_x)
        angles.append((angle, c))

    angles.sort(key=lambda x: x[0])

    # Cluster by angle proximity (45 degree tolerance)
    tolerance = math.radians(45)
    groups: List[List[CompanionRecord]] = []
    current: List[CompanionRecord] = [angles[0][1]]
    current_angle = angles[0][0]

    for angle, comp in angles[1:]:
        if abs(angle - current_angle) < tolerance:
            current.append(comp)
        else:
            groups.append(current)
            current = [comp]
            current_angle = angle
    groups.append(current)

    return groups


def _build_multi_instance_spec(
    group: List[CompanionRecord],
) -> CompanionSpec:
    """Build a per_stage CompanionSpec from a group of companions.

    Stores absolute positions and varying properties as progressions
    so the companion can be evaluated at any stage index.
    """
    group_sorted = sorted(group, key=lambda c: c.anchor_stage)

    # Absolute position progressions
    abs_cx = [float(c.element.bbox.center_x) for c in group_sorted]
    abs_cy = [float(c.element.bbox.center_y) for c in group_sorted]
    abs_w = [float(c.element.bbox.cx) for c in group_sorted]
    abs_h = [float(c.element.bbox.cy) for c in group_sorted]

    progs: Dict[str, Any] = {}
    progs["abs_position_x"] = fit_property("abs_position_x", abs_cx)
    progs["abs_position_y"] = fit_property("abs_position_y", abs_cy)
    # Width/height progressions if they vary
    if not all(w == abs_w[0] for w in abs_w):
        progs["abs_width"] = fit_property("abs_width", abs_w)
    if not all(h == abs_h[0] for h in abs_h):
        progs["abs_height"] = fit_property("abs_height", abs_h)

    # Keep average offset for fallback / generation heuristics
    avg_ox = sum(c.offset_x for c in group_sorted) / len(group_sorted)
    avg_oy = sum(c.offset_y for c in group_sorted) / len(group_sorted)

    # Fit text progression if text varies
    texts = [c.element.metadata.get("text_content", "")
             for c in group_sorted]
    if not all(t == texts[0] for t in texts):
        progs["text_content"] = fit_property("text_content", texts)

    # Fit color progression if color varies
    colors = [c.element.metadata.get("fill_color", "")
              for c in group_sorted]
    valid_colors = [c for c in colors if c and len(c) == 6]
    if len(valid_colors) == len(colors) and not all(
            c == valid_colors[0] for c in valid_colors):
        progs["fill_color"] = fit_property("fill_color", valid_colors)

    # Font size progression
    font_sizes = []
    for c in group_sorted:
        runs = c.element.metadata.get("text_runs", [])
        font_sizes.append(
            runs[0].get("font_size_pt") if runs else None)
    if any(f is not None for f in font_sizes) and not all(
            f == font_sizes[0] for f in font_sizes):
        progs["font_size_pt"] = fit_property(
            "font_size_pt", font_sizes)

    # Font color progression
    font_colors = []
    for c in group_sorted:
        runs = c.element.metadata.get("text_runs", [])
        font_colors.append(
            runs[0].get("color", "") if runs else "")
    valid_fc = [c for c in font_colors if c and len(c) == 6]
    if len(valid_fc) == len(font_colors) and not all(
            c == valid_fc[0] for c in valid_fc):
        progs["font_color"] = fit_property("font_color", valid_fc)

    # Outline properties
    outline_widths = [
        (c.element.metadata.get("outline") or {}).get("width_pt")
        for c in group_sorted]
    if any(w is not None for w in outline_widths) and not all(
            w == outline_widths[0] for w in outline_widths):
        progs["outline_width"] = fit_property(
            "outline_width", outline_widths)

    # Effects (shadow, glow as dicts — store as control points)
    effects_list = [c.element.metadata.get("effects", {})
                    for c in group_sorted]
    if not all(e == effects_list[0] for e in effects_list):
        progs["effects"] = fit_property("effects", effects_list)

    # Adjustment params
    adj_list = [c.element.metadata.get("adjustment_params", [])
                for c in group_sorted]
    if not all(a == adj_list[0] for a in adj_list):
        progs["adjustment_params"] = fit_property(
            "adjustment_params", adj_list)

    # Use first element for representative size/text/z-order
    rep = group_sorted[0].element
    # Per-instance z-orders: one per source stage, in stage order.
    # Used by assembler for correct per-instance interleaving.
    per_z = [c.element.index for c in group_sorted]
    return CompanionSpec(
        xml_blob=extract_element_xml(rep),
        offset_x=avg_ox,
        offset_y=avg_oy,
        purpose=rep.metadata.get("vision_purpose", ""),
        progressions=progs,
        width=rep.bbox.cx,
        height=rep.bbox.cy,
        text=rep.metadata.get("text_content", ""),
        z_order=rep.index,
        per_stage_z_orders=per_z,
    )


# ---------------------------------------------------------------------------
#  Helpers: bounding box and normalization
# ---------------------------------------------------------------------------

def _stage_group_bbox(
    stages: List[List[ElementRecord]],
) -> Optional[Tuple[float, float, float, float]]:
    """Compute the bounding box of all stage elements.

    Returns (x, y, width, height) in EMU, or None if no stages.
    """
    all_els = [el for stage in stages for el in stage]
    if not all_els:
        return None

    x_min = min(el.bbox.x for el in all_els)
    y_min = min(el.bbox.y for el in all_els)
    x_max = max(el.bbox.x + el.bbox.cx for el in all_els)
    y_max = max(el.bbox.y + el.bbox.cy for el in all_els)

    return (float(x_min), float(y_min),
            float(x_max - x_min), float(y_max - y_min))


def _normalize_purpose(purpose: str) -> str:
    """Normalize vision_purpose to group similar companions.

    Strips stage-specific identifiers to find the structural role.
    "Stage A description text" -> "stage_description_text"
    "Icon background circle for Planning One" -> "icon_background_circle"
    """
    # Remove stage identifiers (A/B/C, 1/2/3, names)
    normalized = purpose.lower()
    # Remove specific stage references
    normalized = re.sub(
        r'\b(stage|step|phase|choice|planning|research)\s*'
        r'(one|two|three|four|five|six|[a-d]|\d+)\b',
        'stage_N', normalized)
    # Remove "for X" suffixes
    normalized = re.sub(r'\bfor\s+\w+(\s+\w+)?\b', '', normalized)
    # Collapse whitespace and special chars
    normalized = re.sub(r'[^a-z0-9]+', '_', normalized).strip('_')
    return normalized
