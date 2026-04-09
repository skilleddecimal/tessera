"""Template extractor — pick representative stage and serialize XML.

Selects one stage as the clone template, serializes its XML elements,
and computes a structural hash for roundtrip validation.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Tuple

from detect.types import ElementRecord


def extract_stage_template(
    stages: List[List[ElementRecord]],
) -> Tuple[List[str], str, int]:
    """Extract the clone-ready XML blobs from the representative stage.

    Picks the stage with the median element count as the template.
    Serializes each element's XML to a string.

    Args:
        stages: Ordered stage list from detection.

    Returns:
        (xml_blobs, structural_hash, template_source_index) where
        xml_blobs is one serialized XML string per element,
        structural_hash is a fingerprint for roundtrip validation,
        and template_source_index is which stage the blobs came from.
    """
    if not stages:
        return [], "", 0

    # Pick the stage with the median element count (most representative)
    # If all equal, pick stage 0 (the "first" in order)
    counts = [len(s) for s in stages]
    median_count = sorted(counts)[len(counts) // 2]

    template_idx = 0
    for i, s in enumerate(stages):
        if len(s) == median_count:
            template_idx = i
            break

    template_stage = stages[template_idx]
    xml_blobs = []
    hash_parts = []

    for el in template_stage:
        blob = _serialize_element_xml(el)
        xml_blobs.append(blob)
        hash_parts.append(blob)

    structural_hash = hashlib.sha256(
        "|".join(hash_parts).encode("utf-8")
    ).hexdigest()[:16]

    return xml_blobs, structural_hash, template_idx


def extract_all_stage_blobs(
    stages: List[List[ElementRecord]],
) -> List[List[str]]:
    """Extract XML blobs from every source stage.

    Each source stage's elements are serialized independently, preserving
    their unique custom geometry, fills, and effects (Rule 9). Generation
    uses the closest source stage's blobs for each target stage — this
    gives exact geometry for roundtrip and the best approximation for
    extrapolation.

    Args:
        stages: Ordered stage list from detection.

    Returns:
        List of blob lists — one inner list per source stage.
    """
    all_blobs: List[List[str]] = []
    for stage in stages:
        blobs = [_serialize_element_xml(el) for el in stage]
        all_blobs.append(blobs)
    return all_blobs


def extract_element_xml(el: ElementRecord) -> str:
    """Serialize a single element's XML to string."""
    return _serialize_element_xml(el)


def extract_group_structure(
    stages: List[List[ElementRecord]],
) -> List[List[Tuple[str, List[int], Dict[str, Any]]]]:
    """Extract group membership structure for each stage.

    For each stage, identifies which elements share a parent grpSp
    container. Elements inside the same group get the same group_key.
    Elements with no group parent (direct children of spTree) get no
    group entry.

    The group_key is derived from the group's structural fingerprint
    so the same group role across different stages shares a key.

    Returns:
        Per-stage list of (group_key, [blob_indices], xfrm_data) tuples.
        xfrm_data contains {"rotation": float_deg, "flip_h": bool, "flip_v": bool}.
        Empty list for stages with no groups.
    """
    all_structures: List[List[Tuple[str, List[int], Dict[str, Any]]]] = []

    for stage in stages:
        # Map: id(immediate_parent_grpSp) → list of (blob_index, element)
        group_map: Dict[int, List[int]] = {}
        parent_el_map: Dict[int, Any] = {}  # id(parent) → parent element
        ungrouped: List[int] = []

        for j, el in enumerate(stage):
            if el.group_chain:
                # The immediate parent grpSp is the last element in chain
                parent = el.group_chain[-1]
                parent_id = id(parent)
                parent_el_map[parent_id] = parent
                group_map.setdefault(parent_id, []).append(j)
            else:
                ungrouped.append(j)

        if not group_map:
            all_structures.append([])
            continue

        # Build stable group keys from member count + sorted blob indices
        # This key is stage-independent: same structural group across
        # different stages will have the same member count and order.
        groups: List[Tuple[str, List[int], Dict[str, Any]]] = []
        for parent_id, members in group_map.items():
            # Key: "g<member_count>_<relative_position>" — identifies the
            # group role by how many elements it contains and where it sits
            # within the stage's element list
            key = f"g{len(members)}_{members[0]}"
            xfrm_data = _read_group_xfrm(parent_el_map[parent_id])
            groups.append((key, members, xfrm_data))

        # Sort groups by first member index for consistency
        groups.sort(key=lambda g: g[1][0])
        all_structures.append(groups)

    return all_structures


def _read_group_xfrm(grp_el) -> Dict[str, Any]:
    """Read rotation and flip from a grpSp's xfrm.

    Args:
        grp_el: The grpSp lxml element.

    Returns:
        {"rotation": float_deg, "flip_h": bool, "flip_v": bool}
    """
    result: Dict[str, Any] = {"rotation": 0.0, "flip_h": False, "flip_v": False}
    try:
        from lxml import etree
        ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        grp_sp_pr = grp_el.find(f'{{{ns_a}}}grpSpPr')
        if grp_sp_pr is None:
            # Try p:grpSpPr namespace
            ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'
            grp_sp_pr = grp_el.find(f'{{{ns_p}}}grpSpPr')
        if grp_sp_pr is None:
            return result

        xfrm = grp_sp_pr.find(f'{{{ns_a}}}xfrm')
        if xfrm is None:
            return result

        rot_str = xfrm.get('rot', '0')
        try:
            rot_emu = int(rot_str)
            result["rotation"] = rot_emu / 60000.0
        except (ValueError, TypeError):
            pass

        result["flip_h"] = xfrm.get('flipH', '0') in ('1', 'true')
        result["flip_v"] = xfrm.get('flipV', '0') in ('1', 'true')
    except Exception:
        pass

    return result


def _serialize_element_xml(el: ElementRecord) -> str:
    """Serialize an element's XML to a UTF-8 string.

    Handles both lxml elements and the case where xml_element is None
    (e.g., SmartArt synthetic elements).
    """
    xml_el = el.xml_element
    if xml_el is None:
        return ""

    try:
        from lxml import etree
        return etree.tostring(xml_el, encoding="unicode")
    except Exception:
        return ""
