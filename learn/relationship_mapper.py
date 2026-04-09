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

    Phase 0 (group coalescence): Before individual grouping, detects
    companion elements that share a common ancestor grpSp per stage.
    When the same group pattern repeats across stages, those elements
    are merged into a single group-level companion whose blob is the
    entire ancestor grpSp XML. This keeps spatially coupled elements
    (e.g., icon oval + donut + graphic) as a single unit.

    Args:
        companions: Companion records from detection.
        stages: Ordered stages from detection.

    Returns:
        List of CompanionSpec, one per unique companion role.
    """
    if not companions:
        return []

    n_stages = len(stages)

    # --- Phase 0: Group coalescence ---
    # Detect companions that share ancestor groups per stage and merge
    # them into group-level companion specs. Also returns container_map
    # for companions in container groups (shared grpSp across stages).
    group_specs, companions, container_map = _coalesce_group_companions(
        companions, stages)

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
            text = comp.element.metadata.get("text_content", "")
            cgid = container_map.get(id(comp), "")
            specs.append(CompanionSpec(
                xml_blob=extract_element_xml(comp.element),
                offset_x=comp.offset_x,
                offset_y=comp.offset_y,
                purpose=comp.element.metadata.get("vision_purpose", ""),
                width=comp.element.bbox.cx,
                height=comp.element.bbox.cy,
                text=text,
                per_stage=False,
                anchor_stage=comp.anchor_stage,
                z_order=comp.element.index,
                anchor_mode="offset",
                text_type=_detect_text_type([text]) if text else "",
                rotation=float(comp.element.rotation),
                group_id=cgid,
            ))
        else:
            spec = _build_multi_instance_spec(group, stages)
            # Propagate container group_id if any source record has one
            for c in group:
                cgid = container_map.get(id(c), "")
                if cgid:
                    spec.group_id = cgid
                    break
            specs.append(spec)

    # Prepend group-level specs from Phase 0
    return group_specs + specs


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

        # R18: Extract connector path and line properties from XML
        path_type, line_width, line_dash, line_color = _extract_connector_props(xml)

        specs.append(ConnectorSpec(
            xml_blob=xml,
            from_site=rep.from_site,
            to_site=rep.to_site,
            purpose=rep.element.metadata.get("vision_purpose", ""),
            z_order=rep.element.index,
            source_instance_count=len(group),
            per_instance_z_orders=per_z,
            per_instance_blobs=per_blobs,
            path_type=path_type,
            line_width=line_width,
            line_dash=line_dash,
            line_color=line_color,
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

        # R16: Detect hub elements — central elements that stages orbit
        is_hub = _detect_hub(el, stages) if group_bbox else False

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
            is_hub=is_hub,
        ))

    return specs


def extract_fixed_group_companions(
    companions: List[CompanionRecord],
    stages: List[List[ElementRecord]],
    slide_w: int,
    slide_h: int,
) -> Tuple[List[FixedSpec], List[CompanionRecord]]:
    """Extract companions that form fixed visual units (e.g., legend groups).

    When multiple companions share a single ancestor grpSp but don't cover
    all stages, they're not per-stage companions — they're a fixed visual
    unit that happens to have members near different stages.  Convert the
    entire ancestor grpSp into a FixedSpec so it survives as one group.

    Args:
        companions: All companion records from detection.
        stages: Ordered stage element lists.
        slide_w, slide_h: Slide dimensions.

    Returns:
        (fixed_specs, remaining_companions)
    """
    if len(stages) < 2 or not companions:
        return [], list(companions)

    n_stages = len(stages)

    # Map each companion to its top ancestor group
    ancestor_map: Dict[int, List[CompanionRecord]] = {}
    ancestor_els: Dict[int, Any] = {}

    for comp in companions:
        chain = comp.element.group_chain
        if not chain:
            continue
        anc = chain[0]
        aid = id(anc)
        ancestor_map.setdefault(aid, []).append(comp)
        ancestor_els[aid] = anc

    # Find single-ancestor groups covering 2+ but < n_stages unique stages
    fixed_specs: List[FixedSpec] = []
    consumed: set = set()

    # Compute stage group bbox for relative positioning
    group_bbox = _stage_group_bbox(stages)

    for aid, comps in ancestor_map.items():
        unique_stages = set(c.anchor_stage for c in comps)
        if len(unique_stages) < 2 or len(unique_stages) >= n_stages:
            continue

        anc_el = ancestor_els[aid]
        bbox = _get_group_bbox(anc_el)
        if bbox is None:
            continue

        # Serialize the entire grpSp as a fixed element
        xml = _serialize_group_xml(anc_el)
        if not xml:
            continue

        purpose = comps[0].element.metadata.get("vision_purpose", "")
        purpose = f"[fixed group] {purpose}" if purpose else "[fixed group]"

        # Position relative to stage group bbox (same as map_fixed)
        if group_bbox is not None:
            gx, gy, gw, gh = group_bbox
            center_x = bbox[0] + bbox[2] / 2.0
            center_y = bbox[1] + bbox[3] / 2.0
            rel_x = ((center_x - gx) / gw) if gw > 0 else 0.5
            rel_y = ((center_y - gy) / gh) if gh > 0 else 0.5
            predicted_x = gx + rel_x * gw
            predicted_y = gy + rel_y * gh
            abs_offset_x = int(center_x - predicted_x)
            abs_offset_y = int(center_y - predicted_y)
        else:
            center_x = bbox[0] + bbox[2] / 2.0
            center_y = bbox[1] + bbox[3] / 2.0
            rel_x = center_x / slide_w if slide_w > 0 else 0.5
            rel_y = center_y / slide_h if slide_h > 0 else 0.5
            abs_offset_x = 0
            abs_offset_y = 0

        # Z-order: minimum index among the group's companions
        z_order = min(c.element.index for c in comps)

        fixed_specs.append(FixedSpec(
            xml_blob=xml,
            rel_x=rel_x,
            rel_y=rel_y,
            abs_offset_x=abs_offset_x,
            abs_offset_y=abs_offset_y,
            width=int(bbox[2]),
            height=int(bbox[3]),
            purpose=purpose,
            text="",
            z_order=z_order,
        ))

        for c in comps:
            consumed.add(id(c))

    remaining = [c for c in companions if id(c) not in consumed]
    return fixed_specs, remaining


# ---------------------------------------------------------------------------
#  Phase 0: Group coalescence — merge companions sharing ancestor groups
# ---------------------------------------------------------------------------

_P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
_A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def _get_top_ancestor_group(comp: CompanionRecord) -> Optional[Any]:
    """Return the top-level ancestor grpSp (closest to spTree) or None."""
    chain = comp.element.group_chain
    if not chain:
        return None
    return chain[0]


def _get_group_id(grp_el: Any) -> int:
    """Get a stable identity for a group element (use id() of lxml proxy)."""
    return id(grp_el)


def _get_group_child_count(grp_el: Any) -> int:
    """Count direct shape children (sp, grpSp, cxnSp, pic) of a group."""
    count = 0
    for child in grp_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            count += 1
    return count


def _get_group_bbox(grp_el: Any) -> Optional[Tuple[float, float, float, float]]:
    """Extract (x, y, cx, cy) from a grpSp's xfrm offset+extent."""
    grpSpPr = grp_el.find('{%s}grpSpPr' % _A_NS)
    if grpSpPr is None:
        grpSpPr = grp_el.find('{%s}grpSpPr' % _P_NS)
    if grpSpPr is None:
        return None
    xfrm = grpSpPr.find('{%s}xfrm' % _A_NS)
    if xfrm is None:
        return None
    off = xfrm.find('{%s}off' % _A_NS)
    ext = xfrm.find('{%s}ext' % _A_NS)
    if off is None or ext is None:
        return None
    try:
        return (
            float(off.get('x', 0)),
            float(off.get('y', 0)),
            float(ext.get('cx', 0)),
            float(ext.get('cy', 0)),
        )
    except (ValueError, TypeError):
        return None


def _serialize_group_xml(grp_el: Any) -> str:
    """Serialize an entire grpSp element to XML string."""
    try:
        from lxml import etree
        return etree.tostring(grp_el, encoding="unicode")
    except Exception:
        return ""


def _coalesce_group_companions(
    companions: List[CompanionRecord],
    stages: List[List[ElementRecord]],
) -> Tuple[List[CompanionSpec], List[CompanionRecord], Dict[int, str]]:
    """Detect companions sharing ancestor groups and merge into group specs.

    For each companion, finds the top-level ancestor grpSp (first in
    group_chain).  Groups companions by (anchor_stage, ancestor_id).
    When the same ancestor structure (same child count, similar size)
    appears across 2+ stages, all those companions are consumed and
    replaced by a single group-level CompanionSpec whose blob is the
    entire ancestor grpSp XML.

    Returns:
        (group_specs, remaining_companions, container_map)
        group_specs: CompanionSpec list for coalesced groups
        remaining_companions: companions not consumed by any group
        container_map: id(CompanionRecord) -> container_group_id for
            companions that belong to a container group (one grpSp
            holding companions from multiple stages)
    """
    if len(stages) < 2:
        return [], list(companions)

    # Step 1: Map each companion to its top ancestor group
    # Key: id(ancestor_group) -> list of (comp, ancestor_group)
    ancestor_map: Dict[int, List[Tuple[CompanionRecord, Any]]] = {}
    no_ancestor: List[CompanionRecord] = []

    for comp in companions:
        ancestor = _get_top_ancestor_group(comp)
        if ancestor is None:
            no_ancestor.append(comp)
            continue
        aid = _get_group_id(ancestor)
        ancestor_map.setdefault(aid, []).append((comp, ancestor))

    # Step 2: Group ancestors by stage — find ancestor groups that appear
    # across multiple stages (one group per stage).
    # Build: {ancestor_id: {anchor_stage: (ancestor_el, [comps])}}
    per_stage_ancestors: Dict[int, Dict[int, Tuple[Any, List[CompanionRecord]]]] = {}
    for aid, entries in ancestor_map.items():
        stage_set: Dict[int, Tuple[Any, List[CompanionRecord]]] = {}
        for comp, anc in entries:
            s = comp.anchor_stage
            if s not in stage_set:
                stage_set[s] = (anc, [])
            stage_set[s][1].append(comp)
        per_stage_ancestors[aid] = stage_set

    # Step 3: Find groups of ancestors that represent the same pattern
    # across stages. Different ancestor_ids may represent the same role
    # (e.g., Group 2080 for stage 3, Group 2084 for stage 0).
    #
    # CRITICAL: A single ancestor group containing companions from
    # multiple stages is a CONTAINER (e.g., Group 2079 holds all 4
    # stages' labels). Containers are NOT per-stage groups — they
    # must be left for the normal companion pipeline to handle.
    # Only different ancestor instances at different stages qualify.
    #
    # Signature: (child_count, approx_size) to cluster by role.
    role_clusters: Dict[Tuple[int, int], List[Tuple[int, int, Any, List[CompanionRecord]]]] = {}
    #  ^ (child_count, size_bucket) -> [(anchor_stage, ancestor_id, ancestor_el, comps)]

    container_map: Dict[int, str] = {}  # id(CompanionRecord) -> container_group_id
    container_group_counter = 0

    for aid, stage_set in per_stage_ancestors.items():
        # Skip container groups: one group instance with companions
        # from multiple stages means it's a shared container.
        # Tag each companion with a shared container group_id so
        # generation can re-wrap them into a grpSp.
        if len(stage_set) > 1:
            cgid = f"cg_{container_group_counter}"
            container_group_counter += 1
            for stage_idx, (anc_el, comps) in stage_set.items():
                for c in comps:
                    container_map[id(c)] = cgid
            continue

        # Single stage per ancestor — eligible for cross-stage matching
        for stage_idx, (anc_el, comps) in stage_set.items():
            cc = _get_group_child_count(anc_el)
            bbox = _get_group_bbox(anc_el)
            if bbox is None:
                continue
            # Size bucket: round to nearest 100k EMU for fuzzy matching
            size_bucket = (round(bbox[2] / 100000), round(bbox[3] / 100000))
            sig = (cc, size_bucket[0] * 1000 + size_bucket[1])
            role_clusters.setdefault(sig, []).append(
                (stage_idx, aid, anc_el, comps))

    # Compute stage centers for spatial reassignment
    stage_centers = []
    for stage in stages:
        if stage:
            s_cx = sum(el.bbox.center_x for el in stage) / len(stage)
            s_cy = sum(el.bbox.center_y for el in stage) / len(stage)
            stage_centers.append((s_cx, s_cy))
        else:
            stage_centers.append((0.0, 0.0))

    # Step 4: For each cluster that spans 2+ unique groups, build a group spec.
    # First try using detection's anchor_stage (usually correct with vision).
    # If anchor_stages conflict (e.g., rules-only detection assigns all to
    # stage 0), fall back to spatial reassignment using group bbox centers.
    group_specs: List[CompanionSpec] = []
    consumed_comp_ids: set = set()

    for sig, entries in role_clusters.items():
        if len(entries) < 2:
            continue

        # Strategy A: Use detection's anchor_stage directly
        stage_to_entry: Dict[int, Tuple[int, int, Any, List[CompanionRecord]]] = {}
        anchor_conflict = False
        for entry in entries:
            stage_idx = entry[0]
            if stage_idx in stage_to_entry:
                anchor_conflict = True
                break
            stage_to_entry[stage_idx] = entry

        # Strategy B: Spatial reassignment when anchors conflict
        if anchor_conflict:
            stage_to_entry = {}
            for entry in entries:
                _, aid, anc_el, comps = entry
                bbox = _get_group_bbox(anc_el)
                if bbox is None:
                    continue
                gcx = bbox[0] + bbox[2] / 2
                gcy = bbox[1] + bbox[3] / 2

                best_stage = 0
                best_dist = float('inf')
                for si, (scx, scy) in enumerate(stage_centers):
                    dist = (gcx - scx) ** 2 + (gcy - scy) ** 2
                    if dist < best_dist:
                        best_dist = dist
                        best_stage = si

                if best_stage in stage_to_entry:
                    stage_to_entry = {}
                    break
                stage_to_entry[best_stage] = (best_stage, aid, anc_el, comps)

        if len(stage_to_entry) < 2:
            continue

        # Sort entries by stage index
        sorted_entries = sorted(stage_to_entry.values(), key=lambda e: e[0])

        # Build group-level companion spec
        spec = _build_group_companion_spec(sorted_entries, stages)
        if spec is not None:
            group_specs.append(spec)
            for _, _, _, comps in sorted_entries:
                for c in comps:
                    consumed_comp_ids.add(id(c))

    # Return remaining companions not consumed
    remaining = [c for c in companions if id(c) not in consumed_comp_ids]
    # Also include no-ancestor companions
    # (they're already in the original list, just not consumed)

    return group_specs, remaining, container_map


def _build_group_companion_spec(
    sorted_entries: List[Tuple[int, int, Any, List[CompanionRecord]]],
    stages: List[List[ElementRecord]],
) -> Optional[CompanionSpec]:
    """Build a CompanionSpec from a set of ancestor groups across stages.

    Each entry is (stage_idx, ancestor_id, ancestor_element, [comps]).
    The group XML becomes the blob; position is the group's bbox center.
    """
    # Collect group bboxes and XML
    group_bboxes = []
    group_blobs = []
    stage_indices = []
    all_z_orders = []

    for stage_idx, aid, anc_el, comps in sorted_entries:
        bbox = _get_group_bbox(anc_el)
        if bbox is None:
            return None  # Can't build without position
        group_bboxes.append(bbox)
        group_blobs.append(_serialize_group_xml(anc_el))
        stage_indices.append(stage_idx)
        # Z-order: use the minimum z-order among the group's companions
        z_orders = [c.element.index for c in comps]
        all_z_orders.append(min(z_orders) if z_orders else 0)

    if not group_blobs or not all(group_blobs):
        return None

    # Build progressions from group center positions
    centers_x = [bbox[0] + bbox[2] / 2 for bbox in group_bboxes]
    centers_y = [bbox[1] + bbox[3] / 2 for bbox in group_bboxes]
    widths = [bbox[2] for bbox in group_bboxes]
    heights = [bbox[3] for bbox in group_bboxes]

    progs: Dict[str, Any] = {}
    progs["abs_position_x"] = fit_property("abs_position_x", centers_x)
    progs["abs_position_y"] = fit_property("abs_position_y", centers_y)
    if not all(w == widths[0] for w in widths):
        progs["abs_width"] = fit_property("abs_width", widths)
    if not all(h == heights[0] for h in heights):
        progs["abs_height"] = fit_property("abs_height", heights)

    # Offset-from-stage progressions
    if stages:
        offset_xs = []
        offset_ys = []
        for i, stage_idx in enumerate(stage_indices):
            if stage_idx < len(stages) and stages[stage_idx]:
                stage = stages[stage_idx]
                s_cx = sum(el.bbox.center_x for el in stage) / len(stage)
                s_cy = sum(el.bbox.center_y for el in stage) / len(stage)
                offset_xs.append(centers_x[i] - s_cx)
                offset_ys.append(centers_y[i] - s_cy)
            else:
                offset_xs.append(0.0)
                offset_ys.append(0.0)

        if offset_xs:
            progs["offset_from_stage_x"] = fit_property(
                "offset_from_stage_x", offset_xs)
            progs["offset_from_stage_y"] = fit_property(
                "offset_from_stage_y", offset_ys)

            if _is_alternating(offset_xs):
                progs["offset_from_stage_x"].variation_type = "periodic"
                progs["offset_from_stage_x"].interpolation_mode = "cycle"
            if _is_alternating(offset_ys):
                progs["offset_from_stage_y"].variation_type = "periodic"
                progs["offset_from_stage_y"].interpolation_mode = "cycle"

    # Representative values
    rep_bbox = group_bboxes[0]
    avg_ox = sum(getattr(progs.get("offset_from_stage_x", None),
                         "source_values", [0.0])) / max(len(stage_indices), 1)
    avg_oy = sum(getattr(progs.get("offset_from_stage_y", None),
                         "source_values", [0.0])) / max(len(stage_indices), 1)

    # Purpose from first entry's first companion
    first_comps = sorted_entries[0][3]
    purpose = first_comps[0].element.metadata.get("vision_purpose", "") if first_comps else ""
    purpose = f"[group] {purpose}" if purpose else "[group companion]"

    return CompanionSpec(
        xml_blob=group_blobs[0],
        offset_x=avg_ox,
        offset_y=avg_oy,
        purpose=purpose,
        progressions=progs,
        width=int(rep_bbox[2]),
        height=int(rep_bbox[3]),
        text="",
        per_stage=True,
        z_order=all_z_orders[0],
        per_stage_z_orders=all_z_orders,
        anchor_mode="absolute",
        per_instance_blobs=group_blobs,
    )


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
    stages: Optional[List[List['ElementRecord']]] = None,
) -> CompanionSpec:
    """Build a per_stage CompanionSpec from a group of companions.

    Stores absolute positions and varying properties as progressions
    so the companion can be evaluated at any stage index.

    Also computes offset-from-stage progressions (Rule 6) so companions
    maintain their spatial relationship to stages when N changes.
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

    # Offset-from-stage progressions (Rule 6: relationships as relative offsets)
    # These capture the companion's position relative to its anchor stage,
    # enabling correct positioning when stages move at different N.
    if stages:
        offset_xs = []
        offset_ys = []
        for c in group_sorted:
            si = c.anchor_stage
            if si < len(stages) and stages[si]:
                stage = stages[si]
                s_cx = sum(el.bbox.center_x for el in stage) / len(stage)
                s_cy = sum(el.bbox.center_y for el in stage) / len(stage)
                offset_xs.append(float(c.element.bbox.center_x - s_cx))
                offset_ys.append(float(c.element.bbox.center_y - s_cy))
            else:
                offset_xs.append(0.0)
                offset_ys.append(0.0)

        if offset_xs:
            progs["offset_from_stage_x"] = fit_property(
                "offset_from_stage_x", offset_xs)
            progs["offset_from_stage_y"] = fit_property(
                "offset_from_stage_y", offset_ys)

            # Detect alternating sign pattern (Rule 5: repeating pattern)
            # If offsets alternate positive/negative, tag as periodic so
            # generation uses cycle-based evaluation instead of interpolation.
            if _is_alternating(offset_xs):
                progs["offset_from_stage_x"].variation_type = "periodic"
                progs["offset_from_stage_x"].interpolation_mode = "cycle"
            if _is_alternating(offset_ys):
                progs["offset_from_stage_y"].variation_type = "periodic"
                progs["offset_from_stage_y"].interpolation_mode = "cycle"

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
    valid_colors = [c for c in colors if c and c != "None" and len(c) == 6]
    if len(valid_colors) == len(colors) and not all(
            c == valid_colors[0] for c in valid_colors):
        progs["fill_color"] = fit_property("fill_color", valid_colors)

    # Scheme color progression (accent1, accent2, ...) — extracted from XML.
    # Covers elements where fill_color metadata is missing/None but XML has
    # schemeClr references. Enables per-stage accent color in generation.
    scheme_colors = []
    for c in group_sorted:
        sc = _extract_scheme_color(c.element)
        scheme_colors.append(sc)
    valid_schemes = [s for s in scheme_colors if s]
    if (len(valid_schemes) == len(scheme_colors)
            and not all(s == valid_schemes[0] for s in valid_schemes)):
        progs["scheme_color"] = fit_property("scheme_color", valid_schemes)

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

    # R2: Invariant map — detect locked aspect ratio and invariant size
    aspect_locked, size_invariant = _detect_invariants(group_sorted)

    # R3: Size policy — determine from width/height variation
    size_policy = _detect_size_policy(abs_w, abs_h)

    # R4: Anchor mode — offset if no abs progressions, absolute if consistent
    anchor_mode = "absolute" if (abs_cx and abs_cy) else "offset"

    # R5: Companion group — derived from structural key + offset direction
    group_id = _compute_group_id(group_sorted)

    # R6: Presence rule — detect if companion only appears at certain stages
    presence_rule = _detect_presence_rule(group_sorted, len(group_sorted))

    # R7: Text sequence type
    text_type = _detect_text_type(texts)

    # Rotation from first element
    rotation = float(group_sorted[0].element.rotation)

    # Per-instance blobs: one XML blob per source instance, in stage order.
    # Generation uses these to clone the correct source instance for each
    # target stage, preserving instance-specific details (icons, accent
    # colors embedded in XML, custom geometry variations).
    instance_blobs = [extract_element_xml(c.element) for c in group_sorted]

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
        aspect_locked=aspect_locked,
        size_invariant=size_invariant,
        size_policy=size_policy,
        anchor_mode=anchor_mode,
        group_id=group_id,
        presence_rule=presence_rule,
        text_type=text_type,
        rotation=rotation,
        per_instance_blobs=instance_blobs,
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


# ---------------------------------------------------------------------------
#  Alternating/periodic pattern detection
# ---------------------------------------------------------------------------

def _extract_scheme_color(el: 'ElementRecord') -> str:
    """Extract the primary scheme color name from an element's XML.

    Looks for the first schemeClr val attribute in the element's fill.
    Returns e.g. 'accent1', 'accent2', 'bg1', or '' if none found.
    """
    xml_el = el.xml_element
    if xml_el is None:
        return ""
    # Look for schemeClr in the shape's spPr fill
    for child in xml_el.iter():
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'schemeClr':
            return child.get('val', '')
    return ""


def _is_alternating(values: List[float], min_abs: float = 10000) -> bool:
    """Detect if values alternate in sign (positive/negative).

    Rule 5 (repeating pattern): identifies a period-2 cycle where
    consecutive values have opposite signs. min_abs is the minimum
    absolute value (in EMU) for a value to be considered non-zero.
    10000 EMU ≈ 0.1 inches — anything larger is a meaningful offset.
    Requires at least 3 values to confirm the pattern.
    """
    if len(values) < 3:
        return False

    # All values must be clearly non-zero
    for v in values:
        if abs(v) < min_abs:
            return False

    # Check if signs alternate: +, -, +, - or -, +, -, +
    signs = [v > 0 for v in values]
    for i in range(1, len(signs)):
        if signs[i] == signs[i - 1]:
            return False

    return True


# ---------------------------------------------------------------------------
#  R2: Invariant detection
# ---------------------------------------------------------------------------

def _detect_invariants(
    group: List[CompanionRecord],
) -> Tuple[bool, bool]:
    """Detect if companion has locked aspect ratio or invariant size.

    Returns (aspect_locked, size_invariant).
    """
    if len(group) < 2:
        return (False, False)

    widths = [c.element.bbox.cx for c in group]
    heights = [c.element.bbox.cy for c in group]

    # Size invariant: all instances have the same size
    size_invariant = (
        all(abs(w - widths[0]) < 100 for w in widths) and
        all(abs(h - heights[0]) < 100 for h in heights)
    )

    # Aspect locked: aspect ratio varies by < 2%
    ratios = [w / max(h, 1) for w, h in zip(widths, heights)]
    if ratios:
        mean_ratio = sum(ratios) / len(ratios)
        aspect_locked = all(
            abs(r - mean_ratio) < mean_ratio * 0.02 for r in ratios
        ) if mean_ratio > 0 else True
    else:
        aspect_locked = True

    return (aspect_locked, size_invariant)


# ---------------------------------------------------------------------------
#  R3: Size policy detection
# ---------------------------------------------------------------------------

def _detect_size_policy(widths: List[float], heights: List[float]) -> str:
    """Determine how companion size relates to stage scaling.

    Returns 'fixed' if all sizes are identical, 'scale' if they vary.
    """
    if not widths or len(widths) < 2:
        return "fixed"

    w_range = max(widths) - min(widths)
    h_range = max(heights) - min(heights)
    avg_w = sum(widths) / len(widths)
    avg_h = sum(heights) / len(heights)

    # If variation is less than 1% of average, treat as fixed
    w_varies = w_range > avg_w * 0.01 if avg_w > 0 else False
    h_varies = h_range > avg_h * 0.01 if avg_h > 0 else False

    if w_varies or h_varies:
        return "scale"
    return "fixed"


# ---------------------------------------------------------------------------
#  R5: Companion group ID
# ---------------------------------------------------------------------------

def _compute_group_id(group: List[CompanionRecord]) -> str:
    """Compute a group identifier for companions that move as a unit.

    Uses structural key + average offset angle to create a stable ID.
    """
    if not group:
        return ""
    skey = _structural_key(group[0])
    avg_angle = sum(
        math.atan2(c.offset_y, c.offset_x) for c in group
    ) / len(group)
    # Bucket angle to 45° increments for stability
    angle_bucket = round(math.degrees(avg_angle) / 45) * 45
    return f"g_{hash(skey) % 10000}_{angle_bucket}"


# ---------------------------------------------------------------------------
#  R6: Presence rule detection
# ---------------------------------------------------------------------------

def _detect_presence_rule(
    group: List[CompanionRecord],
    n_stages: int,
) -> str:
    """Detect if a companion role appears at all stages or a subset.

    Returns 'always', 'first_only', 'last_only', or 'range'.
    """
    if not group:
        return "always"

    anchors = sorted(set(c.anchor_stage for c in group))

    if len(anchors) == 1:
        if anchors[0] == 0:
            return "first_only"
        if anchors[0] == n_stages - 1:
            return "last_only"
        return "range"

    if len(anchors) == n_stages:
        return "always"

    return "range"


# ---------------------------------------------------------------------------
#  R7: Text sequence type detection
# ---------------------------------------------------------------------------

def _detect_text_type(texts: List[str]) -> str:
    """Classify the text sequence pattern.

    Returns: numeric, alphabetic, ordinal, descriptive, or empty string.
    """
    if not texts:
        return ""
    clean = [t.strip() for t in texts if t and t.strip()]
    if not clean:
        return ""

    # Check numeric: "1", "2", "3", ...
    if all(t.isdigit() for t in clean):
        return "numeric"

    # Check alphabetic: "A", "B", "C", ... or "a", "b", "c", ...
    if all(len(t) == 1 and t.isalpha() for t in clean):
        return "alphabetic"

    # Check ordinal: "1st", "2nd", "3rd", ...
    ordinal_pattern = re.compile(r'^\d+(st|nd|rd|th)$', re.IGNORECASE)
    if all(ordinal_pattern.match(t) for t in clean):
        return "ordinal"

    # Default: descriptive text
    return "descriptive"


# ---------------------------------------------------------------------------
#  R16: Hub element detection
# ---------------------------------------------------------------------------

def _detect_hub(
    el: 'ElementRecord',
    stages: List[List['ElementRecord']],
) -> bool:
    """Detect if a fixed element is a hub (central anchor).

    A hub is at the geometric center of the stage group and is
    approximately equidistant from all stage centers.
    """
    if not stages or len(stages) < 3:
        return False

    el_cx = el.bbox.center_x
    el_cy = el.bbox.center_y

    stage_cxs = [
        sum(e.bbox.center_x for e in s) / len(s) for s in stages
    ]
    stage_cys = [
        sum(e.bbox.center_y for e in s) / len(s) for s in stages
    ]

    group_cx = sum(stage_cxs) / len(stage_cxs)
    group_cy = sum(stage_cys) / len(stage_cys)

    # Is element near the group center?
    max_extent = max(
        max(stage_cxs) - min(stage_cxs),
        max(stage_cys) - min(stage_cys),
        1.0
    )
    dist_to_center = math.sqrt(
        (el_cx - group_cx) ** 2 + (el_cy - group_cy) ** 2
    )
    if dist_to_center > max_extent * 0.15:
        return False

    # Are distances to all stages approximately equal?
    dists = [
        math.sqrt((el_cx - sx) ** 2 + (el_cy - sy) ** 2)
        for sx, sy in zip(stage_cxs, stage_cys)
    ]
    mean_dist = sum(dists) / len(dists) if dists else 0
    if mean_dist == 0:
        return False
    cv = (max(dists) - min(dists)) / mean_dist
    return cv < 0.3


# ---------------------------------------------------------------------------
#  R18: Connector property extraction
# ---------------------------------------------------------------------------

def _extract_connector_props(
    xml_blob: str,
) -> Tuple[str, Optional[int], Optional[str], Optional[str]]:
    """Extract connector path type and line properties from XML blob.

    Returns (path_type, line_width, line_dash, line_color).
    """
    path_type = "straight"
    line_width = None
    line_dash = None
    line_color = None

    if not xml_blob:
        return (path_type, line_width, line_dash, line_color)

    try:
        from lxml import etree
        el = etree.fromstring(
            xml_blob.encode('utf-8') if isinstance(xml_blob, str) else xml_blob)

        ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'

        # Path type from preset geometry
        sp_pr = el.find(f'{{{ns_p}}}spPr')
        if sp_pr is not None:
            prst = sp_pr.find(f'{{{ns_a}}}prstGeom')
            if prst is not None:
                prst_name = prst.get('prst', '')
                if 'bentConnector' in prst_name:
                    path_type = "bent"
                elif 'curvedConnector' in prst_name:
                    path_type = "curved"
                elif 'straightConnector' in prst_name:
                    path_type = "straight"

            # Line properties
            ln = sp_pr.find(f'{{{ns_a}}}ln')
            if ln is not None:
                w = ln.get('w')
                if w is not None:
                    try:
                        line_width = int(w)
                    except ValueError:
                        pass

                # Dash style
                prstDash = ln.find(f'{{{ns_a}}}prstDash')
                if prstDash is not None:
                    line_dash = prstDash.get('val', '')

                # Color
                solid = ln.find(f'{{{ns_a}}}solidFill')
                if solid is not None:
                    srgb = solid.find(f'{{{ns_a}}}srgbClr')
                    if srgb is not None:
                        line_color = srgb.get('val', '')

    except Exception:
        pass

    return (path_type, line_width, line_dash, line_color)
