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

    # Standard path for scaling (target_n != source_n)
    sp_tree = _create_sp_tree_shell(original_sp_tree)

    if spec and spec.stage_z_orders:
        _append_z_ordered(
            sp_tree, stage_element_groups, companion_elements,
            connector_elements, fixed_elements, spec)
    else:
        _append_role_order(
            sp_tree, stage_element_groups, companion_elements,
            connector_elements, fixed_elements)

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
