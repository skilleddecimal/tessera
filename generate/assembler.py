"""PPTX assembler — reconstruct spTree and package into PPTX.

Strategy: modify a copy of the source PPTX rather than building from
scratch. This preserves masters, layouts, themes, media, and all
non-slide content without needing to reconstruct them.

Z-order: when a TemplateSpec is provided, elements are placed in the
spTree in the same relative order they appeared in the source slide.
This preserves the visual layering (front-to-back) faithfully.
"""

from __future__ import annotations

import copy
import io
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from learn.types import TemplateSpec
from .engine import _map_to_source_index


# OOXML namespaces
_NSMAP = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}


def _ns(prefix: str, local: str) -> str:
    return f'{{{_NSMAP[prefix]}}}{local}'


def build_sp_tree(
    stage_element_groups: List[List[etree._Element]],
    companion_elements: List[etree._Element],
    connector_elements: List[etree._Element],
    fixed_elements: List[etree._Element],
    original_sp_tree: Optional[etree._Element] = None,
    spec: Optional[TemplateSpec] = None,
    companion_group_ids: Optional[List[str]] = None,
) -> etree._Element:
    """Assemble all generated elements into a single spTree.

    For roundtrip (target_n == source_n), clones the original spTree
    directly to preserve group structure, z-order, rotation centers,
    and element count exactly. Content modifications (text, color) are
    applied by mapping generated elements to source leaves.

    For scaling, uses z-order metadata to interleave generated elements.
    Falls back to role-based ordering when no z-order metadata exists.

    Args:
        stage_element_groups: Per-stage lists of lxml elements.
        companion_elements: All companion elements.
        connector_elements: All connector elements.
        fixed_elements: All fixed elements.
        original_sp_tree: Optional source spTree to copy attributes from.
        spec: Optional TemplateSpec with z-order metadata.

    Returns:
        Complete spTree lxml element.
    """
    target_n = len(stage_element_groups)

    # Roundtrip passthrough: clone source spTree to preserve groups,
    # z-order, rotation centers, and original element count exactly.
    if (original_sp_tree is not None and spec is not None and
            target_n == spec.source_stage_count and
            spec.stage_element_z_orders):
        return _build_roundtrip_passthrough(
            original_sp_tree, spec,
            stage_element_groups, companion_elements,
            connector_elements, fixed_elements)

    # R10 (Structural Fidelity): For scaling, z-order interleaving
    # preserves the source's visual layering. When group structure
    # metadata is available, elements are wrapped in grpSp containers
    # to preserve selection behavior and group transforms.
    sp_tree = _create_sp_tree_shell(original_sp_tree)

    if spec and spec.stage_z_orders:
        _append_z_ordered(
            sp_tree, stage_element_groups, companion_elements,
            connector_elements, fixed_elements, spec)
    else:
        _append_role_order(
            sp_tree, stage_element_groups, companion_elements,
            connector_elements, fixed_elements)

    # Wrap stage elements in groups. When a container rotation exists,
    # _wrap_stage_container handles both inner per-stage groups AND the
    # outer rotated container in one pass (avoids nested identity-mapping
    # complications). Otherwise, _wrap_stage_groups handles per-stage groups.
    if spec and spec.stage_container_rotation != 0.0:
        _wrap_stage_container(sp_tree, stage_element_groups, spec)
    elif spec and spec.stage_group_structure:
        _wrap_stage_groups(sp_tree, stage_element_groups, spec)

    # Wrap companion elements that shared a container group in the source
    if companion_group_ids and any(companion_group_ids):
        _wrap_companion_groups(sp_tree, companion_elements, companion_group_ids)

    return sp_tree


# ---------------------------------------------------------------------------
#  Roundtrip passthrough — preserve source spTree exactly
# ---------------------------------------------------------------------------

_LEAF_TAGS = frozenset({'sp', 'cxnSp', 'pic', 'graphicFrame'})


def _collect_leaves(sp_tree: etree._Element) -> List[etree._Element]:
    """Collect leaf elements in depth-first walk order.

    This mirrors the order used by detect/flatten.py, so leaf[i]
    corresponds to ElementRecord with index i.
    """
    leaves: List[etree._Element] = []

    def walk(parent: etree._Element) -> None:
        for child in parent:
            tag = etree.QName(child).localname
            if tag in _LEAF_TAGS:
                leaves.append(child)
            elif tag == 'grpSp':
                walk(child)

    walk(sp_tree)
    return leaves


def _transfer_text(src_el: etree._Element, tgt_el: etree._Element) -> None:
    """Transfer text content from a generated element to a target leaf.

    Walks source and target text runs in parallel and copies text values.
    Preserves target formatting (font, size, color, etc.) — only text
    content changes.
    """
    ns_a = _NSMAP['a']
    src_body = src_el.find(f'.//{{{ns_a}}}txBody')
    tgt_body = tgt_el.find(f'.//{{{ns_a}}}txBody')
    if src_body is None or tgt_body is None:
        return

    src_runs = list(src_body.iter(f'{{{ns_a}}}t'))
    tgt_runs = list(tgt_body.iter(f'{{{ns_a}}}t'))
    if not src_runs or not tgt_runs:
        return

    # Collect all source text
    src_text = ''.join((t.text or '') for t in src_runs)
    if not src_text.strip():
        return

    # Apply to target runs: first run gets all text, rest cleared
    tgt_runs[0].text = src_text
    for t in tgt_runs[1:]:
        t.text = ''


def _transfer_fill(src_el: etree._Element, tgt_el: etree._Element) -> None:
    """Transfer fill color from a generated element to a target leaf.

    Only transfers if the source has an explicit solidFill that differs
    from the target's existing fill.
    """
    ns_a = _NSMAP['a']
    src_spPr = src_el.find(f'.//{{{ns_a}}}spPr')
    tgt_spPr = tgt_el.find(f'.//{{{ns_a}}}spPr')
    if src_spPr is None or tgt_spPr is None:
        return

    src_fill = src_spPr.find(f'{{{ns_a}}}solidFill')
    if src_fill is None:
        return

    tgt_fill = tgt_spPr.find(f'{{{ns_a}}}solidFill')
    if tgt_fill is not None:
        idx = list(tgt_spPr).index(tgt_fill)
        tgt_spPr.remove(tgt_fill)
        tgt_spPr.insert(idx, copy.deepcopy(src_fill))


def _build_roundtrip_passthrough(
    original_sp_tree: etree._Element,
    spec: TemplateSpec,
    stage_groups: List[List[etree._Element]],
    comp_els: List[etree._Element],
    conn_els: List[etree._Element],
    fixed_els: List[etree._Element],
) -> etree._Element:
    """Build spTree by cloning the source for roundtrip fidelity.

    Deep-copies the original spTree to preserve group structure, z-order,
    rotation centers, and element count exactly. Then maps generated
    elements back to source leaves to apply content modifications (text,
    color) that the contract requested.

    The mapping uses stage_element_z_orders (which store flat-list indices
    for each stage element), companion z-orders, connector z-orders, and
    fixed z-orders to find the corresponding leaf in the cloned tree.
    """
    sp_tree = copy.deepcopy(original_sp_tree)
    leaves = _collect_leaves(sp_tree)

    # --- Transfer stage content ---
    for i, gen_group in enumerate(stage_groups):
        if i >= len(spec.stage_element_z_orders):
            break
        z_indices = spec.stage_element_z_orders[i]
        for j, gen_el in enumerate(gen_group):
            if j >= len(z_indices):
                break
            leaf_idx = z_indices[j]
            if leaf_idx < len(leaves):
                _transfer_text(gen_el, leaves[leaf_idx])
                _transfer_fill(gen_el, leaves[leaf_idx])

    # --- Transfer companion content ---
    comp_idx = 0
    for comp_spec in spec.companions:
        if comp_spec.per_stage:
            z_list = comp_spec.per_stage_z_orders
            for stage_i in range(len(stage_groups)):
                if comp_idx >= len(comp_els):
                    break
                if z_list and stage_i < len(z_list):
                    leaf_idx = z_list[stage_i]
                    if leaf_idx < len(leaves):
                        _transfer_text(comp_els[comp_idx], leaves[leaf_idx])
                        _transfer_fill(comp_els[comp_idx], leaves[leaf_idx])
                comp_idx += 1
        else:
            if comp_idx < len(comp_els):
                leaf_idx = comp_spec.z_order
                if leaf_idx < len(leaves):
                    _transfer_text(comp_els[comp_idx], leaves[leaf_idx])
                    _transfer_fill(comp_els[comp_idx], leaves[leaf_idx])
                comp_idx += 1

    # --- Transfer connector content (rare, but for completeness) ---
    conn_idx = 0
    for conn_spec in spec.connectors:
        z_list = conn_spec.per_instance_z_orders
        if z_list:
            for inst_i in range(len(z_list)):
                if conn_idx >= len(conn_els):
                    break
                leaf_idx = z_list[inst_i]
                if leaf_idx < len(leaves):
                    _transfer_text(conn_els[conn_idx], leaves[leaf_idx])
                conn_idx += 1
        else:
            conn_idx += 1

    # --- Transfer fixed content ---
    for fix_i, gen_el in enumerate(fixed_els):
        if fix_i >= len(spec.fixed):
            break
        leaf_idx = spec.fixed[fix_i].z_order
        if leaf_idx < len(leaves):
            _transfer_text(gen_el, leaves[leaf_idx])

    return sp_tree


# ---------------------------------------------------------------------------
#  spTree shell
# ---------------------------------------------------------------------------

def _create_sp_tree_shell(
    original_sp_tree: Optional[etree._Element],
) -> etree._Element:
    """Create spTree with nvGrpSpPr and grpSpPr from original or defaults."""
    sp_tree = etree.Element(_ns('p', 'spTree'))

    if original_sp_tree is not None:
        nv = original_sp_tree.find(_ns('p', 'nvGrpSpPr'))
        if nv is not None:
            sp_tree.append(copy.deepcopy(nv))
        grp_pr = original_sp_tree.find(_ns('p', 'grpSpPr'))
        if grp_pr is not None:
            sp_tree.append(copy.deepcopy(grp_pr))
    else:
        nv = etree.SubElement(sp_tree, _ns('p', 'nvGrpSpPr'))
        cNvPr = etree.SubElement(nv, _ns('p', 'cNvPr'))
        cNvPr.set('id', '1')
        cNvPr.set('name', '')
        etree.SubElement(nv, _ns('p', 'cNvGrpSpPr'))
        etree.SubElement(nv, _ns('p', 'nvPr'))
        etree.SubElement(sp_tree, _ns('p', 'grpSpPr'))

    return sp_tree


# ---------------------------------------------------------------------------
#  Z-order-aware assembly
# ---------------------------------------------------------------------------

def _interpolate_z(
    source_z_orders: List[int],
    target_index: int,
    target_n: int,
    source_n: int,
) -> float:
    """Map a target stage index to a source z-order value.

    For roundtrip (target_n == source_n), returns the exact source z-order.
    For scaling, interpolates in rank-space to handle non-monotonic z-orders
    (e.g., Pyramid1 where stage 0 is drawn last for 3D overlap: [18,2,3,4,5]).
    """
    if not source_z_orders:
        return float(target_index * 1000)
    if target_n <= 1 or source_n <= 1:
        return float(source_z_orders[0])

    # Roundtrip: exact source value
    if target_n == source_n and target_index < len(source_z_orders):
        return float(source_z_orders[target_index])

    # For scaling: interpolate in rank-space.
    # Non-monotonic z-orders (like [18,2,3,4,5]) break simple linear
    # interpolation. Instead, map target index → source index → z value.
    t = target_index * (source_n - 1) / (target_n - 1)
    i = int(t)
    if i >= len(source_z_orders) - 1:
        return float(source_z_orders[-1])
    frac = t - i
    return source_z_orders[i] * (1.0 - frac) + source_z_orders[i + 1] * frac


def _append_z_ordered(
    sp_tree: etree._Element,
    stage_groups: List[List[etree._Element]],
    comp_els: List[etree._Element],
    conn_els: List[etree._Element],
    fixed_els: List[etree._Element],
    spec: TemplateSpec,
) -> None:
    """Append all elements to spTree sorted by learned z-order.

    Reconstructs the source slide's element ordering so that generated
    output preserves the same visual layering (e.g., companions
    interleaved with stages, background behind everything, titles on top).
    """
    tagged: List[Tuple[float, etree._Element]] = []

    target_n = len(stage_groups)
    source_n = spec.source_stage_count

    # 1. Stage elements — each element gets its own z-order from the source.
    # Per-element z-orders preserve complex interleaving (e.g., 3D pyramid
    # where one stage's band is at z=2 but its 3D face is at z=15).
    has_per_el_z = (spec.stage_element_z_orders and
                    len(spec.stage_element_z_orders) == source_n)

    for i, group in enumerate(stage_groups):
        if has_per_el_z and target_n == source_n and i < len(spec.stage_element_z_orders):
            # Roundtrip: use exact per-element z-orders from source
            src_z_list = spec.stage_element_z_orders[i]
            for j, el in enumerate(group):
                if j < len(src_z_list):
                    tagged.append((float(src_z_list[j]), el))
                else:
                    # Extra element beyond source — place after last known
                    z_fallback = float(src_z_list[-1]) + (j - len(src_z_list) + 1) * 0.001 if src_z_list else float(i * 1000 + j)
                    tagged.append((z_fallback, el))
        elif has_per_el_z:
            # Scaling: interpolate per-element z-orders from closest source stage
            src_idx = _map_to_source_index(i, target_n, source_n)
            src_z_list = spec.stage_element_z_orders[src_idx]
            for j, el in enumerate(group):
                if j < len(src_z_list):
                    tagged.append((float(src_z_list[j]), el))
                else:
                    z_fallback = float(src_z_list[-1]) + (j - len(src_z_list) + 1) * 0.001 if src_z_list else 9000.0
                    tagged.append((z_fallback, el))
        else:
            # Legacy fallback: use stage-level z-base
            z_base = _interpolate_z(spec.stage_z_orders, i, target_n, source_n)
            for j, el in enumerate(group):
                tagged.append((z_base + j * 0.001, el))

    # 2. Companion elements — reconstruct mapping from generation order
    comp_idx = 0
    for comp_spec in spec.companions:
        if comp_spec.per_stage:
            if comp_spec.per_stage_z_orders:
                # Use per-instance z-orders directly (from multi-instance learn).
                # For roundtrip: exact z-order per source stage.
                # For scaling: interpolate per-instance z in source space.
                for stage_i in range(target_n):
                    if comp_idx >= len(comp_els):
                        break
                    z = _interpolate_z(
                        comp_spec.per_stage_z_orders, stage_i, target_n, source_n)
                    tagged.append((z, comp_els[comp_idx]))
                    comp_idx += 1
            else:
                # Fallback: compute z-offset from anchor stage
                anchor = min(comp_spec.anchor_stage, len(spec.stage_z_orders) - 1)
                anchor = max(0, anchor)
                anchor_z = spec.stage_z_orders[anchor] if spec.stage_z_orders else 0
                z_offset = comp_spec.z_order - anchor_z

                for stage_i in range(target_n):
                    if comp_idx >= len(comp_els):
                        break
                    stage_z = _interpolate_z(
                        spec.stage_z_orders, stage_i, target_n, source_n)
                    z = stage_z + z_offset
                    tagged.append((z, comp_els[comp_idx]))
                    comp_idx += 1
        else:
            if comp_idx < len(comp_els):
                tagged.append((float(comp_spec.z_order), comp_els[comp_idx]))
                comp_idx += 1

    # Any remaining companions not matched to specs (safety)
    while comp_idx < len(comp_els):
        tagged.append((9998.0, comp_els[comp_idx]))
        comp_idx += 1

    # 3. Connector elements — use per-instance z-orders when available
    conn_idx = 0
    for conn_spec in spec.connectors:
        # Determine instance count (same logic as generate_connectors)
        if conn_spec.source_instance_count > 0:
            src_count = conn_spec.source_instance_count
            if src_count == source_n - 1:
                n_inst = max(0, target_n - 1)
            elif src_count == source_n:
                n_inst = target_n
            else:
                ratio = src_count / max(source_n, 1)
                n_inst = max(1, round(target_n * ratio))
        else:
            n_inst = target_n

        for inst_i in range(n_inst):
            if conn_idx >= len(conn_els):
                break
            if (conn_spec.per_instance_z_orders and
                    target_n == source_n and
                    inst_i < len(conn_spec.per_instance_z_orders)):
                # Roundtrip: exact per-instance z
                z = float(conn_spec.per_instance_z_orders[inst_i])
            elif conn_spec.per_instance_z_orders:
                # Scaling: interpolate
                z = _interpolate_z(
                    conn_spec.per_instance_z_orders, inst_i,
                    n_inst, len(conn_spec.per_instance_z_orders))
            else:
                z = float(conn_spec.z_order) + inst_i * 0.0001
            tagged.append((z, conn_els[conn_idx]))
            conn_idx += 1

    # Remaining connectors
    while conn_idx < len(conn_els):
        z = float(spec.connectors[-1].z_order) if spec.connectors else 9997.0
        tagged.append((z + conn_idx * 0.0001, conn_els[conn_idx]))
        conn_idx += 1

    # 4. Fixed elements — use their stored z_order directly
    for fix_i, el in enumerate(fixed_els):
        if fix_i < len(spec.fixed):
            z = float(spec.fixed[fix_i].z_order)
        else:
            z = 9999.0
        tagged.append((z, el))

    # Sort by z-order and append to spTree
    tagged.sort(key=lambda x: x[0])
    for _, el in tagged:
        sp_tree.append(el)


# ---------------------------------------------------------------------------
#  Group wrapping — reconstruct grpSp containers for N+/N-
# ---------------------------------------------------------------------------

def _inverse_rotate_into_group(
    members: List[etree._Element],
    rot_deg: float,
) -> Tuple[int, int, int, int]:
    """Inverse-rotate children from parent-local space into group-local space.

    When a group has its own rotation, children are positioned in the
    parent's coordinate space (which includes the group rotation composed
    through). To reconstruct the group, we need to inverse-rotate child
    positions around the group's center to find where they sit in the
    group's local (pre-rotation) space.

    Modifies member xfrms in-place. Returns (grp_x, grp_y, grp_cx, grp_cy)
    for the group's local bounding box.
    """
    import math
    from .xml_ops import get_xfrm_values, apply_xfrm

    rot_rad = math.radians(rot_deg)
    cos_r = math.cos(rot_rad)
    sin_r = math.sin(rot_rad)

    # Read positions from members
    slide_data = []
    for el in members:
        vals = get_xfrm_values(el)
        slide_data.append(vals)

    valid = [sd for sd in slide_data if sd is not None]
    if not valid:
        return (0, 0, 1, 1)

    # Initial pivot: center of bounding box
    s_min_x = min(sd[0] for sd in valid)
    s_min_y = min(sd[1] for sd in valid)
    s_max_x = max(sd[0] + sd[2] for sd in valid)
    s_max_y = max(sd[1] + sd[3] for sd in valid)
    pivot_x = (s_min_x + s_max_x) / 2.0
    pivot_y = (s_min_y + s_max_y) / 2.0

    # Iterate: inverse-rotate around pivot, compute local bbox, update pivot
    local_data = [None] * len(slide_data)
    l_min_x = l_min_y = l_max_x = l_max_y = 0.0

    for _ in range(10):
        for i, sd in enumerate(slide_data):
            if sd is None:
                continue
            ex, ey, ecx, ecy, el_rot = sd
            dx = ex - pivot_x
            dy = ey - pivot_y
            # Rot(-θ): x' = dx·cosθ + dy·sinθ, y' = -dx·sinθ + dy·cosθ
            lx = pivot_x + dx * cos_r + dy * sin_r
            ly = pivot_y - dx * sin_r + dy * cos_r
            local_data[i] = (lx, ly, ecx, ecy, el_rot)

        local_valid = [ld for ld in local_data if ld is not None]
        l_min_x = min(ld[0] for ld in local_valid)
        l_min_y = min(ld[1] for ld in local_valid)
        l_max_x = max(ld[0] + ld[2] for ld in local_valid)
        l_max_y = max(ld[1] + ld[3] for ld in local_valid)

        new_px = (l_min_x + l_max_x) / 2.0
        new_py = (l_min_y + l_max_y) / 2.0
        if abs(new_px - pivot_x) < 1.0 and abs(new_py - pivot_y) < 1.0:
            break
        pivot_x = new_px
        pivot_y = new_py

    grp_x = int(l_min_x)
    grp_y = int(l_min_y)
    grp_cx = max(1, int(l_max_x - l_min_x))
    grp_cy = max(1, int(l_max_y - l_min_y))

    # Apply local positions and subtract group rotation from child rotations
    for el, ld in zip(members, local_data):
        if ld is None:
            continue
        lx, ly, ecx, ecy, el_rot = ld
        child_rot = (el_rot - rot_deg) % 360.0
        if abs(child_rot) < 0.001 or abs(child_rot - 360.0) < 0.001:
            child_rot = 0.0
        apply_xfrm(el, int(lx), int(ly), ecx, ecy, child_rot)

    return (grp_x, grp_y, grp_cx, grp_cy)


def _wrap_stage_groups(
    sp_tree: etree._Element,
    stage_groups: List[List[etree._Element]],
    spec: TemplateSpec,
) -> None:
    """Wrap flat stage elements into grpSp containers using learned structure.

    For each stage, looks up the group structure (which elements belong
    together in a grpSp) and replaces the flat elements with a grpSp
    wrapper. The wrapper's xfrm is computed as the bounding box of its
    children, with an identity child-space mapping (chOff = off, chExt = ext).

    Elements not in any group remain flat in the spTree.
    """
    if not spec.stage_group_structure:
        return

    ns_a = _NSMAP['a']
    ns_p = _NSMAP['p']
    source_n = spec.source_stage_count

    for i, group_els in enumerate(stage_groups):
        if not group_els:
            continue

        # Get group structure for the closest source stage
        if i < len(spec.stage_group_structure):
            groups = spec.stage_group_structure[i]
        else:
            src_idx = _map_to_source_index(i, len(stage_groups), source_n)
            if src_idx < len(spec.stage_group_structure):
                groups = spec.stage_group_structure[src_idx]
            else:
                continue

        if not groups:
            continue

        # Collect stage elements currently in the spTree
        el_set = set(id(el) for el in group_els)
        sp_tree_children = list(sp_tree)
        stage_in_tree = [(idx, child) for idx, child in enumerate(sp_tree_children)
                         if id(child) in el_set]

        if not stage_in_tree:
            continue

        # For each group in the structure, find matching elements and wrap
        for group_key, member_indices, group_xfrm in groups:
            # Collect the elements that belong to this group
            members = []
            for mi in member_indices:
                if mi < len(group_els):
                    members.append(group_els[mi])

            if len(members) < 2:
                continue  # Don't wrap single elements

            # Compute bounding box of member elements
            from .xml_ops import get_xfrm_values
            min_x, min_y = float('inf'), float('inf')
            max_x, max_y = float('-inf'), float('-inf')

            for mel in members:
                vals = get_xfrm_values(mel)
                if vals:
                    ex, ey, ecx, ecy, _ = vals
                    min_x = min(min_x, ex)
                    min_y = min(min_y, ey)
                    max_x = max(max_x, ex + ecx)
                    max_y = max(max_y, ey + ecy)

            if min_x == float('inf'):
                continue

            # Apply inner group rotation if present
            ig_rot = group_xfrm.get("rotation", 0.0) if group_xfrm else 0.0
            if abs(ig_rot) > 0.001:
                grp_x, grp_y, grp_cx, grp_cy = _inverse_rotate_into_group(
                    members, ig_rot)
            else:
                grp_x = int(min_x)
                grp_y = int(min_y)
                grp_cx = int(max_x - min_x)
                grp_cy = int(max_y - min_y)

            # Create grpSp wrapper
            grp_sp = etree.Element(_ns('p', 'grpSp'))

            # nvGrpSpPr
            nv = etree.SubElement(grp_sp, _ns('p', 'nvGrpSpPr'))
            cNvPr = etree.SubElement(nv, _ns('p', 'cNvPr'))
            cNvPr.set('id', '0')
            cNvPr.set('name', '')
            etree.SubElement(nv, _ns('p', 'cNvGrpSpPr'))
            etree.SubElement(nv, _ns('p', 'nvPr'))

            # grpSpPr with identity transform (chOff = off, chExt = ext)
            grp_pr = etree.SubElement(grp_sp, _ns('p', 'grpSpPr'))
            xfrm = etree.SubElement(grp_pr, _ns('a', 'xfrm'))

            # Set inner group rotation and flips
            if abs(ig_rot) > 0.001:
                xfrm.set('rot', str(int(ig_rot * 60000)))
            if group_xfrm and group_xfrm.get("flip_h"):
                xfrm.set('flipH', '1')
            if group_xfrm and group_xfrm.get("flip_v"):
                xfrm.set('flipV', '1')

            off = etree.SubElement(xfrm, _ns('a', 'off'))
            off.set('x', str(grp_x))
            off.set('y', str(grp_y))
            ext = etree.SubElement(xfrm, _ns('a', 'ext'))
            ext.set('cx', str(grp_cx))
            ext.set('cy', str(grp_cy))
            chOff = etree.SubElement(xfrm, _ns('a', 'chOff'))
            chOff.set('x', str(grp_x))
            chOff.set('y', str(grp_y))
            chExt = etree.SubElement(xfrm, _ns('a', 'chExt'))
            chExt.set('cx', str(grp_cx))
            chExt.set('cy', str(grp_cy))

            # Find insertion point: position of the first member in spTree
            first_member_idx = None
            for tree_idx, tree_child in enumerate(list(sp_tree)):
                if id(tree_child) in set(id(m) for m in members):
                    if first_member_idx is None:
                        first_member_idx = tree_idx

            # Remove members from spTree and add to group
            for mel in members:
                try:
                    sp_tree.remove(mel)
                except ValueError:
                    pass
                grp_sp.append(mel)

            # Insert group at the first member's position
            if first_member_idx is not None:
                sp_tree.insert(first_member_idx, grp_sp)
            else:
                sp_tree.append(grp_sp)


# ---------------------------------------------------------------------------
#  Stage container wrapper
# ---------------------------------------------------------------------------

def _wrap_stage_container(
    sp_tree: etree._Element,
    stage_groups: List[List[etree._Element]],
    spec: TemplateSpec,
) -> None:
    """Wrap all stage elements in a rotated container grpSp.

    When the source slide had a rotated container group wrapping all stages
    (e.g., Group 2078 at 345° in a funnel), this function reconstructs that
    structure for N+/N- output.  Also handles per-stage inner groups when
    stage_group_structure is present (replaces _wrap_stage_groups to avoid
    nested identity-mapping complications).

    The engine places children in absolute slide-space (composed coordinates
    including the source container's rotation).  We must:
    1. Inverse-rotate positions from slide-space to the container's local space
    2. Subtract the container rotation from each element's own rotation
       (the engine stores the composed absolute rotation)
    3. Set container off/ext to the LOCAL bbox (not the slide-space bbox)

    The pivot for inverse rotation must equal the container's center
    (off + ext/2).  Since the bbox depends on local positions which depend
    on the pivot, we iterate until convergence.

    With identity mapping (chOff=off, chExt=ext), the forward transform is:
        slide = center + Rot(local - center)
    Inverse:
        local = center + Rot_inv(slide - center)
    """
    import math

    ns_a = _NSMAP['a']
    ns_p = _NSMAP['p']

    from .xml_ops import get_xfrm_values, apply_xfrm

    rot_deg = spec.stage_container_rotation
    rot_rad = math.radians(rot_deg)
    cos_r = math.cos(rot_rad)
    sin_r = math.sin(rot_rad)

    # Collect all stage elements currently in spTree (flat, before grouping)
    stage_el_ids = set(id(el) for group in stage_groups for el in group)
    stage_in_tree = [child for child in list(sp_tree)
                     if id(child) in stage_el_ids]

    if len(stage_in_tree) < 2:
        return

    # Read slide-space positions
    slide_data = []  # (x, y, cx, cy, rot_deg) per element
    for el in stage_in_tree:
        vals = get_xfrm_values(el)
        slide_data.append(vals)

    valid = [sd for sd in slide_data if sd is not None]
    if not valid:
        return

    # Initial pivot: center of slide-space bounding box
    s_min_x = min(sd[0] for sd in valid)
    s_min_y = min(sd[1] for sd in valid)
    s_max_x = max(sd[0] + sd[2] for sd in valid)
    s_max_y = max(sd[1] + sd[3] for sd in valid)
    pivot_x = (s_min_x + s_max_x) / 2.0
    pivot_y = (s_min_y + s_max_y) / 2.0

    # Iterate: inverse-rotate around pivot, compute local bbox, update pivot
    local_data = [None] * len(slide_data)  # (lx, ly, cx, cy, el_rot)
    l_min_x = l_min_y = l_max_x = l_max_y = 0.0

    for _ in range(10):
        for i, sd in enumerate(slide_data):
            if sd is None:
                continue
            ex, ey, ecx, ecy, el_rot = sd
            dx = ex - pivot_x
            dy = ey - pivot_y
            # Rot(-θ): x' = dx·cosθ + dy·sinθ, y' = -dx·sinθ + dy·cosθ
            lx = pivot_x + dx * cos_r + dy * sin_r
            ly = pivot_y - dx * sin_r + dy * cos_r
            local_data[i] = (lx, ly, ecx, ecy, el_rot)

        local_valid = [ld for ld in local_data if ld is not None]
        l_min_x = min(ld[0] for ld in local_valid)
        l_min_y = min(ld[1] for ld in local_valid)
        l_max_x = max(ld[0] + ld[2] for ld in local_valid)
        l_max_y = max(ld[1] + ld[3] for ld in local_valid)

        new_px = (l_min_x + l_max_x) / 2.0
        new_py = (l_min_y + l_max_y) / 2.0
        if abs(new_px - pivot_x) < 1.0 and abs(new_py - pivot_y) < 1.0:
            break
        pivot_x = new_px
        pivot_y = new_py

    # Container off/ext from LOCAL bbox
    grp_x = int(l_min_x)
    grp_y = int(l_min_y)
    grp_cx = max(1, int(l_max_x - l_min_x))
    grp_cy = max(1, int(l_max_y - l_min_y))

    # Apply local positions and subtract container rotation
    for el, ld in zip(stage_in_tree, local_data):
        if ld is None:
            continue
        lx, ly, ecx, ecy, el_rot = ld
        child_rot = (el_rot - rot_deg) % 360.0
        if abs(child_rot) < 0.001 or abs(child_rot - 360.0) < 0.001:
            child_rot = 0.0
        apply_xfrm(el, int(lx), int(ly), ecx, ecy, child_rot)

    # --- Per-stage inner groups (replaces _wrap_stage_groups) ---
    # Build a map from element id → stage index for group wrapping
    el_to_stage: Dict[int, int] = {}
    for i, group in enumerate(stage_groups):
        for el in group:
            el_to_stage[id(el)] = i

    if spec.stage_group_structure:
        source_n = spec.source_stage_count
        for i, group_els in enumerate(stage_groups):
            if not group_els:
                continue
            if i < len(spec.stage_group_structure):
                groups = spec.stage_group_structure[i]
            else:
                src_idx = _map_to_source_index(i, len(stage_groups), source_n)
                if src_idx < len(spec.stage_group_structure):
                    groups = spec.stage_group_structure[src_idx]
                else:
                    continue
            if not groups:
                continue

            for group_key, member_indices, group_xfrm in groups:
                members = [group_els[mi] for mi in member_indices
                           if mi < len(group_els)]
                if len(members) < 2:
                    continue

                # Inner group rotation from learned structure
                ig_rot = group_xfrm.get("rotation", 0.0) if group_xfrm else 0.0

                if abs(ig_rot) > 0.001:
                    # Inverse-rotate children to compute local bbox
                    ig_x, ig_y, ig_cx, ig_cy = _inverse_rotate_into_group(
                        members, ig_rot)
                else:
                    # Compute bbox of member elements (already in local space)
                    ig_min_x, ig_min_y = float('inf'), float('inf')
                    ig_max_x, ig_max_y = float('-inf'), float('-inf')
                    for mel in members:
                        vals = get_xfrm_values(mel)
                        if vals:
                            mx, my, mcx, mcy, _ = vals
                            ig_min_x = min(ig_min_x, mx)
                            ig_min_y = min(ig_min_y, my)
                            ig_max_x = max(ig_max_x, mx + mcx)
                            ig_max_y = max(ig_max_y, my + mcy)
                    if ig_min_x == float('inf'):
                        continue

                    ig_x = int(ig_min_x)
                    ig_y = int(ig_min_y)
                    ig_cx = max(1, int(ig_max_x - ig_min_x))
                    ig_cy = max(1, int(ig_max_y - ig_min_y))

                # Create inner grpSp with rotation from learned structure
                inner = etree.Element(_ns('p', 'grpSp'))
                nv = etree.SubElement(inner, _ns('p', 'nvGrpSpPr'))
                cNvPr = etree.SubElement(nv, _ns('p', 'cNvPr'))
                cNvPr.set('id', '0')
                cNvPr.set('name', '')
                etree.SubElement(nv, _ns('p', 'cNvGrpSpPr'))
                etree.SubElement(nv, _ns('p', 'nvPr'))

                ig_pr = etree.SubElement(inner, _ns('p', 'grpSpPr'))
                ig_xfrm = etree.SubElement(ig_pr, _ns('a', 'xfrm'))

                # Set inner group rotation and flips
                if abs(ig_rot) > 0.001:
                    ig_xfrm.set('rot', str(int(ig_rot * 60000)))
                if group_xfrm and group_xfrm.get("flip_h"):
                    ig_xfrm.set('flipH', '1')
                if group_xfrm and group_xfrm.get("flip_v"):
                    ig_xfrm.set('flipV', '1')

                ig_off = etree.SubElement(ig_xfrm, _ns('a', 'off'))
                ig_off.set('x', str(ig_x))
                ig_off.set('y', str(ig_y))
                ig_ext = etree.SubElement(ig_xfrm, _ns('a', 'ext'))
                ig_ext.set('cx', str(ig_cx))
                ig_ext.set('cy', str(ig_cy))
                ig_chOff = etree.SubElement(ig_xfrm, _ns('a', 'chOff'))
                ig_chOff.set('x', str(ig_x))
                ig_chOff.set('y', str(ig_y))
                ig_chExt = etree.SubElement(ig_xfrm, _ns('a', 'chExt'))
                ig_chExt.set('cx', str(ig_cx))
                ig_chExt.set('cy', str(ig_cy))

                # Replace members in stage_in_tree with the inner group
                first_member_pos = None
                for idx, sit_el in enumerate(stage_in_tree):
                    if sit_el in members:
                        if first_member_pos is None:
                            first_member_pos = idx
                        break

                for mel in members:
                    if mel in stage_in_tree:
                        stage_in_tree.remove(mel)
                    inner.append(mel)

                if first_member_pos is not None:
                    stage_in_tree.insert(first_member_pos, inner)
                else:
                    stage_in_tree.append(inner)

    # --- Create outer container grpSp ---
    container = etree.Element(_ns('p', 'grpSp'))

    nv = etree.SubElement(container, _ns('p', 'nvGrpSpPr'))
    cNvPr = etree.SubElement(nv, _ns('p', 'cNvPr'))
    cNvPr.set('id', '0')
    cNvPr.set('name', '')
    etree.SubElement(nv, _ns('p', 'cNvGrpSpPr'))
    etree.SubElement(nv, _ns('p', 'nvPr'))

    grp_pr = etree.SubElement(container, _ns('p', 'grpSpPr'))
    xfrm = etree.SubElement(grp_pr, _ns('a', 'xfrm'))
    rot_emu = int(rot_deg * 60000)
    if rot_emu != 0:
        xfrm.set('rot', str(rot_emu))

    off = etree.SubElement(xfrm, _ns('a', 'off'))
    off.set('x', str(grp_x))
    off.set('y', str(grp_y))
    ext = etree.SubElement(xfrm, _ns('a', 'ext'))
    ext.set('cx', str(grp_cx))
    ext.set('cy', str(grp_cy))
    chOff = etree.SubElement(xfrm, _ns('a', 'chOff'))
    chOff.set('x', str(grp_x))
    chOff.set('y', str(grp_y))
    chExt = etree.SubElement(xfrm, _ns('a', 'chExt'))
    chExt.set('cx', str(grp_cx))
    chExt.set('cy', str(grp_cy))

    # Find insertion point (earliest stage element position in spTree)
    sp_tree_children = list(sp_tree)
    stage_set = set(id(el) for el in stage_in_tree)
    first_idx = None
    for idx, child in enumerate(sp_tree_children):
        if id(child) in stage_set or id(child) in stage_el_ids:
            first_idx = idx
            break

    # Remove elements from spTree and add to container
    for el in stage_in_tree:
        try:
            sp_tree.remove(el)
        except ValueError:
            pass
        container.append(el)

    # Also remove any remaining flat stage elements that were wrapped
    # into inner groups (they're already inside stage_in_tree's grpSps)
    for child in list(sp_tree):
        if id(child) in stage_el_ids:
            try:
                sp_tree.remove(child)
            except ValueError:
                pass

    if first_idx is not None:
        sp_tree.insert(first_idx, container)
    else:
        sp_tree.append(container)


# ---------------------------------------------------------------------------
#  Companion container group wrapping
# ---------------------------------------------------------------------------

def _wrap_companion_groups(
    sp_tree: etree._Element,
    comp_els: List[etree._Element],
    group_ids: List[str],
) -> None:
    """Wrap companion elements sharing a container group_id into grpSp.

    When the source slide had a container grpSp holding companions from
    multiple stages (e.g., 4 ovals + 4 textboxes in one group), this
    function re-wraps them after generation to preserve group structure.
    """
    from collections import defaultdict
    from .xml_ops import get_xfrm_values

    groups: Dict[str, List[etree._Element]] = defaultdict(list)
    for el, gid in zip(comp_els, group_ids):
        if gid:
            groups[gid].append(el)

    ns_a = _NSMAP['a']
    ns_p = _NSMAP['p']

    for gid, members in groups.items():
        if len(members) < 2:
            continue

        # Compute bounding box from children
        min_x, min_y = float('inf'), float('inf')
        max_x, max_y = float('-inf'), float('-inf')
        for mel in members:
            vals = get_xfrm_values(mel)
            if vals:
                ex, ey, ecx, ecy, _ = vals
                min_x = min(min_x, ex)
                min_y = min(min_y, ey)
                max_x = max(max_x, ex + ecx)
                max_y = max(max_y, ey + ecy)

        if min_x == float('inf'):
            continue

        grp_x = int(min_x)
        grp_y = int(min_y)
        grp_cx = max(1, int(max_x - min_x))
        grp_cy = max(1, int(max_y - min_y))

        # Create grpSp with identity mapping
        grp_sp = etree.Element(_ns('p', 'grpSp'))

        nv = etree.SubElement(grp_sp, _ns('p', 'nvGrpSpPr'))
        cNvPr = etree.SubElement(nv, _ns('p', 'cNvPr'))
        cNvPr.set('id', '0')
        cNvPr.set('name', '')
        etree.SubElement(nv, _ns('p', 'cNvGrpSpPr'))
        etree.SubElement(nv, _ns('p', 'nvPr'))

        grp_pr = etree.SubElement(grp_sp, _ns('p', 'grpSpPr'))
        xfrm = etree.SubElement(grp_pr, _ns('a', 'xfrm'))
        off = etree.SubElement(xfrm, _ns('a', 'off'))
        off.set('x', str(grp_x))
        off.set('y', str(grp_y))
        ext = etree.SubElement(xfrm, _ns('a', 'ext'))
        ext.set('cx', str(grp_cx))
        ext.set('cy', str(grp_cy))
        chOff = etree.SubElement(xfrm, _ns('a', 'chOff'))
        chOff.set('x', str(grp_x))
        chOff.set('y', str(grp_y))
        chExt = etree.SubElement(xfrm, _ns('a', 'chExt'))
        chExt.set('cx', str(grp_cx))
        chExt.set('cy', str(grp_cy))

        # Find insertion point (first member's position in spTree)
        first_member_idx = None
        for tree_idx, tree_child in enumerate(list(sp_tree)):
            if id(tree_child) in set(id(m) for m in members):
                if first_member_idx is None:
                    first_member_idx = tree_idx
                    break

        # Remove members from spTree and add to group
        for mel in members:
            try:
                sp_tree.remove(mel)
            except ValueError:
                pass
            grp_sp.append(mel)

        if first_member_idx is not None:
            sp_tree.insert(first_member_idx, grp_sp)
        else:
            sp_tree.append(grp_sp)


# ---------------------------------------------------------------------------
#  Fallback: role-based ordering (backward compatible)
# ---------------------------------------------------------------------------

def _append_role_order(
    sp_tree: etree._Element,
    stage_groups: List[List[etree._Element]],
    comp_els: List[etree._Element],
    conn_els: List[etree._Element],
    fixed_els: List[etree._Element],
) -> None:
    """Append elements in fixed role order (no z-order metadata available).

    Order: fixed → stages → connectors → companions.
    """
    for el in fixed_els:
        sp_tree.append(el)

    for stage_els in stage_groups:
        for el in stage_els:
            sp_tree.append(el)

    for el in conn_els:
        sp_tree.append(el)

    for el in comp_els:
        sp_tree.append(el)


# ---------------------------------------------------------------------------
#  PPTX packaging
# ---------------------------------------------------------------------------

def replace_slide_sp_tree(
    pptx_bytes: bytes,
    new_sp_tree: etree._Element,
    slide_index: int = 0,
) -> bytes:
    """Replace the spTree in a copy of the source PPTX.

    Preserves all non-slide content: masters, layouts, themes, media,
    relationships, etc.

    Args:
        pptx_bytes: Source PPTX file as bytes.
        new_sp_tree: The generated spTree to inject.
        slide_index: Which slide to replace (0-based).

    Returns:
        Modified PPTX as bytes.
    """
    slide_path = f'ppt/slides/slide{slide_index + 1}.xml'

    output = io.BytesIO()

    with zipfile.ZipFile(io.BytesIO(pptx_bytes), 'r') as zin:
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)

                if item.filename == slide_path:
                    slide_xml = etree.fromstring(data)

                    old_sp_tree = slide_xml.find(
                        _ns('p', 'cSld') + '/' + _ns('p', 'spTree'))
                    if old_sp_tree is not None:
                        cSld = slide_xml.find(_ns('p', 'cSld'))
                        cSld_idx = list(cSld).index(old_sp_tree)
                        cSld.remove(old_sp_tree)
                        cSld.insert(cSld_idx, new_sp_tree)

                    data = etree.tostring(
                        slide_xml,
                        xml_declaration=True,
                        encoding='UTF-8',
                        standalone=True,
                    )

                zout.writestr(item, data)

    return output.getvalue()


def extract_original_sp_tree(
    pptx_bytes: bytes,
    slide_index: int = 0,
) -> Optional[etree._Element]:
    """Extract the spTree from a PPTX file for reference.

    Useful for getting the original spTree structure (nvGrpSpPr, grpSpPr)
    to preserve in the generated output.
    """
    slide_path = f'ppt/slides/slide{slide_index + 1}.xml'

    try:
        with zipfile.ZipFile(io.BytesIO(pptx_bytes), 'r') as z:
            data = z.read(slide_path)
            slide_xml = etree.fromstring(data)
            return slide_xml.find(
                _ns('p', 'cSld') + '/' + _ns('p', 'spTree'))
    except (KeyError, etree.XMLSyntaxError):
        return None
