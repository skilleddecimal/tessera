"""Phase 2: Flatten — resolve every element to slide-space bounding boxes.

Walks the spTree recursively, composing group transforms through the full
nesting chain (offset, scale, rotation, flip at each level) to produce
slide-space bounding boxes for every leaf element.

Group shapes (grpSp) are included in the output as well — they may be
assigned roles (dependent, container) by downstream phases.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from lxml import etree

from .types import BBox, FlatElement, SlideData
from .overlay_colors import classify_element, classify_flags

# Namespaces
_NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
_NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
_NS_MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'

# Tags we treat as elements
_LEAF_TAGS = {'sp', 'cxnSp', 'pic', 'graphicFrame', 'contentPart'}
_GROUP_TAG = 'grpSp'
_ALL_ELEMENT_TAGS = _LEAF_TAGS | {_GROUP_TAG}

# Tags that are transparent wrappers — walk into their children
_TRANSPARENT_TAGS = {'AlternateContent', 'Choice', 'Fallback'}


def flatten_slide(slide_data: SlideData) -> List[FlatElement]:
    """Flatten all elements in a slide's spTree to slide-space.

    Flattens three layers in draw order (back to front):
      1. Master shapes (if showMasterShapes is true)
      2. Layout shapes
      3. Slide shapes (including SmartArt and resolved placeholders)

    Each element is tagged with its source ("master", "layout", "slide",
    or "smartart") so downstream phases can separate the organizational
    theme layer from slide content.

    Args:
        slide_data: Ingested slide data containing spTree.

    Returns:
        List of FlatElement, ordered by z-order (draw order in XML).
    """
    elements: List[FlatElement] = []
    z_counter = [0]  # mutable counter for closure

    # Collect slide-level placeholder types so we can skip overridden
    # placeholders from master/layout
    slide_ph_types = _collect_placeholder_types(slide_data.sp_tree)

    # 1. Master shapes (drawn first, behind everything)
    td = slide_data.theme_data
    if td and td.show_master_shapes and td.master_sp_tree is not None:
        _walk(
            parent=td.master_sp_tree,
            elements=elements,
            z_counter=z_counter,
            group_chain=[],
            parent_transform=None,
            slide_data=slide_data,
            source="master",
            skip_placeholders=slide_ph_types,
        )

    # 2. Layout shapes (drawn on top of master, behind slide content)
    if td and td.layout_sp_tree is not None:
        _walk(
            parent=td.layout_sp_tree,
            elements=elements,
            z_counter=z_counter,
            group_chain=[],
            parent_transform=None,
            slide_data=slide_data,
            source="layout",
            skip_placeholders=slide_ph_types,
        )

    # 3. Slide shapes (actual content, on top)
    _walk(
        parent=slide_data.sp_tree,
        elements=elements,
        z_counter=z_counter,
        group_chain=[],
        parent_transform=None,
        slide_data=slide_data,
    )

    return elements


# ---------------------------------------------------------------------------
#  Transform composition
# ---------------------------------------------------------------------------

class _Transform:
    """Affine-like transform for composing group nesting.

    Stores the mapping from child-local coordinates to parent coordinates.
    For a grpSp, this is derived from:
      - grpSpPr/a:xfrm/a:off (group position in parent)
      - grpSpPr/a:xfrm/a:ext (group extent in parent)
      - grpSpPr/a:xfrm/a:chOff (child coordinate origin)
      - grpSpPr/a:xfrm/a:chExt (child coordinate extent)
      - grpSpPr/a:xfrm/@rot (rotation)
      - grpSpPr/a:xfrm/@flipH, @flipV (flips)
    """

    def __init__(
        self,
        off_x: int = 0, off_y: int = 0,
        ext_cx: int = 1, ext_cy: int = 1,
        ch_off_x: int = 0, ch_off_y: int = 0,
        ch_ext_cx: int = 1, ch_ext_cy: int = 1,
        rotation: float = 0.0,
        flip_h: bool = False,
        flip_v: bool = False,
    ):
        self.off_x = off_x
        self.off_y = off_y
        self.ext_cx = ext_cx
        self.ext_cy = ext_cy
        self.ch_off_x = ch_off_x
        self.ch_off_y = ch_off_y
        self.ch_ext_cx = ch_ext_cx
        self.ch_ext_cy = ch_ext_cy
        self.rotation = rotation
        self.flip_h = flip_h
        self.flip_v = flip_v

        # Scale factors from child space to parent space
        self.scale_x = ext_cx / ch_ext_cx if ch_ext_cx != 0 else 1.0
        self.scale_y = ext_cy / ch_ext_cy if ch_ext_cy != 0 else 1.0

    def child_to_parent(
        self, x: int, y: int, cx: int, cy: int,
    ) -> Tuple[int, int, int, int]:
        """Map a child-space rect (x, y, cx, cy) to parent-space.

        Handles offset translation, scaling, and flip.
        Rotation is handled separately via the rotation accumulation.
        """
        # Translate: subtract child origin
        lx = x - self.ch_off_x
        ly = y - self.ch_off_y

        # Flip within child extent
        if self.flip_h:
            lx = self.ch_ext_cx - lx - cx
        if self.flip_v:
            ly = self.ch_ext_cy - ly - cy

        # Scale to parent extent
        px = self.off_x + lx * self.scale_x
        py = self.off_y + ly * self.scale_y
        pcx = cx * self.scale_x
        pcy = cy * self.scale_y

        return int(px), int(py), int(pcx), int(pcy)


def _compose_transforms(
    parent_transform: Optional[_Transform],
    child_x: int, child_y: int, child_cx: int, child_cy: int,
) -> Tuple[int, int, int, int]:
    """Apply the transform chain to get slide-space coordinates."""
    if parent_transform is None:
        return child_x, child_y, child_cx, child_cy
    return parent_transform.child_to_parent(child_x, child_y, child_cx, child_cy)


def _compose_rotation(
    parent_transform: Optional[_Transform],
    local_rotation: float,
) -> float:
    """Compose rotation through the group chain."""
    parent_rot = parent_transform.rotation if parent_transform else 0.0
    total = parent_rot + local_rotation
    return total % 360.0


def _compose_flips(
    parent_transform: Optional[_Transform],
    local_flip_h: bool,
    local_flip_v: bool,
) -> Tuple[bool, bool]:
    """Compose flips through the group chain (XOR)."""
    if parent_transform is None:
        return local_flip_h, local_flip_v
    return (
        parent_transform.flip_h ^ local_flip_h,
        parent_transform.flip_v ^ local_flip_v,
    )


def _chain_transforms(
    parent_transform: Optional[_Transform],
    group_transform: _Transform,
) -> _Transform:
    """Chain a group's transform onto the parent transform.

    Returns a new _Transform that maps from the group's child space
    directly to slide space.
    """
    if parent_transform is None:
        return group_transform

    # The group's off/ext in its parent's child space need to be
    # mapped through the parent transform to get slide-space values.
    sx, sy, scx, scy = parent_transform.child_to_parent(
        group_transform.off_x, group_transform.off_y,
        group_transform.ext_cx, group_transform.ext_cy,
    )

    return _Transform(
        off_x=sx, off_y=sy,
        ext_cx=scx, ext_cy=scy,
        ch_off_x=group_transform.ch_off_x,
        ch_off_y=group_transform.ch_off_y,
        ch_ext_cx=group_transform.ch_ext_cx,
        ch_ext_cy=group_transform.ch_ext_cy,
        rotation=(
            (parent_transform.rotation if parent_transform else 0.0)
            + group_transform.rotation
        ) % 360.0,
        flip_h=parent_transform.flip_h ^ group_transform.flip_h,
        flip_v=parent_transform.flip_v ^ group_transform.flip_v,
    )


# ---------------------------------------------------------------------------
#  Tree walking
# ---------------------------------------------------------------------------

def _walk(
    parent: etree._Element,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
    slide_data: Optional[SlideData] = None,
    source: str = "slide",
    skip_placeholders: Optional[set] = None,
    is_alternate_content: bool = False,
    ac_requires: Optional[str] = None,
) -> None:
    """Recursively walk spTree and collect flattened elements.

    Handles mc:AlternateContent transparently — prefers Choice, falls back
    to Fallback. This ensures shapes wrapped in compatibility markup are
    never silently dropped.

    Args:
        source: Origin tag for elements ("slide", "master", "layout").
        skip_placeholders: Set of (ph_type, ph_idx) tuples to skip
            (placeholders already defined on the slide override inherited ones).
        is_alternate_content: True if walking inside mc:AlternateContent.
        ac_requires: The Requires namespace from mc:Choice, if any.
    """
    for child in parent:
        local_tag = _local_name(child)

        # mc:AlternateContent — unwrap and process the best branch
        if local_tag == 'AlternateContent':
            _process_alternate_content(
                child, elements, z_counter,
                group_chain, parent_transform, slide_data,
                source, skip_placeholders,
            )
            continue

        # Skip placeholder shapes that are overridden by the slide
        if skip_placeholders and local_tag == 'sp':
            ph_key = _get_placeholder_key(child)
            if ph_key is not None and ph_key in skip_placeholders:
                continue

        if local_tag == 'graphicFrame' and slide_data and \
                _get_smartart_key(child) in slide_data.smartart_trees:
            _process_smartart_frame(
                child, elements, z_counter,
                group_chain, parent_transform, slide_data,
                source,
            )

        elif local_tag in _LEAF_TAGS:
            _process_leaf(
                child, local_tag, elements, z_counter,
                group_chain, parent_transform, slide_data,
                source, is_alternate_content, ac_requires,
            )

        elif local_tag == _GROUP_TAG:
            _process_group(
                child, elements, z_counter,
                group_chain, parent_transform, slide_data,
                source, skip_placeholders,
                is_alternate_content, ac_requires,
            )


def _process_leaf(
    el: etree._Element,
    tag: str,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
    slide_data: Optional[SlideData] = None,
    source: str = "slide",
    is_alternate_content: bool = False,
    ac_requires: Optional[str] = None,
) -> None:
    """Process a leaf element (sp, cxnSp, pic, graphicFrame, contentPart)."""
    # Gap 5: Resolve parent group ID
    parent_gid = _get_group_id(group_chain[-1]) if group_chain else None
    # Gap 19: Source namespace
    src_ns = _get_namespace(el)

    xfrm = _get_xfrm(el, tag)
    if xfrm is None:
        # Try placeholder resolution for shapes without xfrm
        if tag == 'sp' and slide_data:
            resolved = _resolve_placeholder_xfrm(el, slide_data)
            if resolved is not None:
                local_x, local_y, local_cx, local_cy = resolved[:4]
                # Gap 17: Placeholder rotation and flip
                ph_rot = resolved[4] if len(resolved) > 4 else 0.0
                ph_flip_h = resolved[5] if len(resolved) > 5 else False
                ph_flip_v = resolved[6] if len(resolved) > 6 else False
                sx, sy, scx, scy = _compose_transforms(
                    parent_transform, local_x, local_y, local_cx, local_cy)
                total_rot = _compose_rotation(parent_transform, ph_rot)
                total_flip_h, total_flip_v = _compose_flips(
                    parent_transform, ph_flip_h, ph_flip_v)
                sem = classify_element(el, tag, source)
                fl = classify_flags(el, total_rot, total_flip_h, total_flip_v)
                elements.append(FlatElement(
                    index=len(elements),
                    xml_element=el,
                    tag=tag,
                    bbox=BBox(x=sx, y=sy, cx=scx, cy=scy),
                    rotation=total_rot,
                    flip_h=total_flip_h,
                    flip_v=total_flip_v,
                    group_chain=list(group_chain),
                    nesting_depth=len(group_chain),
                    z_order=z_counter[0],
                    source=source,
                    semantic_type=sem,
                    flags=fl,
                    local_bbox=BBox(x=local_x, y=local_y, cx=local_cx, cy=local_cy),
                    local_rotation=ph_rot,
                    local_flip_h=ph_flip_h,
                    local_flip_v=ph_flip_v,
                    parent_group_id=parent_gid,
                    was_alternate_content=is_alternate_content,
                    ac_requires=ac_requires,
                    rotation_raw=int(ph_rot * 60000),
                    source_namespace=src_ns,
                ))
                z_counter[0] += 1
                return
        # No transform and no placeholder resolution — skip
        return

    local_x, local_y, local_cx, local_cy = _read_off_ext(xfrm)
    local_rot = _read_rotation(xfrm)
    local_rot_raw = _read_rotation_raw(xfrm)
    local_flip_h = xfrm.get('flipH', '0') == '1'
    local_flip_v = xfrm.get('flipV', '0') == '1'

    # Compose to slide space
    sx, sy, scx, scy = _compose_transforms(
        parent_transform, local_x, local_y, local_cx, local_cy)
    total_rot = _compose_rotation(parent_transform, local_rot)
    total_flip_h, total_flip_v = _compose_flips(
        parent_transform, local_flip_h, local_flip_v)

    sem = classify_element(el, tag, source)
    fl = classify_flags(el, total_rot, total_flip_h, total_flip_v)

    elements.append(FlatElement(
        index=len(elements),
        xml_element=el,
        tag=tag,
        bbox=BBox(x=sx, y=sy, cx=scx, cy=scy),
        rotation=total_rot,
        flip_h=total_flip_h,
        flip_v=total_flip_v,
        group_chain=list(group_chain),
        nesting_depth=len(group_chain),
        z_order=z_counter[0],
        source=source,
        semantic_type=sem,
        flags=fl,
        local_bbox=BBox(x=local_x, y=local_y, cx=local_cx, cy=local_cy),
        local_rotation=local_rot,
        local_flip_h=local_flip_h,
        local_flip_v=local_flip_v,
        parent_group_id=parent_gid,
        was_alternate_content=is_alternate_content,
        ac_requires=ac_requires,
        rotation_raw=local_rot_raw,
        source_namespace=src_ns,
    ))
    z_counter[0] += 1


def _process_group(
    grp_el: etree._Element,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
    slide_data: Optional[SlideData] = None,
    source: str = "slide",
    skip_placeholders: Optional[set] = None,
    is_alternate_content: bool = False,
    ac_requires: Optional[str] = None,
) -> None:
    """Process a group shape — extract transform and recurse into children."""
    # Gap 5: Resolve parent group ID for this group itself
    parent_gid = _get_group_id(group_chain[-1]) if group_chain else None
    # Gap 19: Source namespace
    src_ns = _get_namespace(grp_el)

    grp_xfrm = _get_group_xfrm(grp_el)
    if grp_xfrm is None:
        # Group with no transform — just recurse with parent transform
        new_chain = group_chain + [grp_el]
        _walk(grp_el, elements, z_counter, new_chain, parent_transform,
              slide_data, source, skip_placeholders)
        return

    # Build this group's transform
    off_x, off_y, ext_cx, ext_cy = _read_off_ext(grp_xfrm)
    ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy = _read_child_off_ext(grp_xfrm)
    rot = _read_rotation(grp_xfrm)
    rot_raw = _read_rotation_raw(grp_xfrm)
    flip_h = grp_xfrm.get('flipH', '0') == '1'
    flip_v = grp_xfrm.get('flipV', '0') == '1'

    grp_transform = _Transform(
        off_x=off_x, off_y=off_y,
        ext_cx=ext_cx, ext_cy=ext_cy,
        ch_off_x=ch_off_x, ch_off_y=ch_off_y,
        ch_ext_cx=ch_ext_cx, ch_ext_cy=ch_ext_cy,
        rotation=rot,
        flip_h=flip_h,
        flip_v=flip_v,
    )

    # Chain with parent transform to get slide-space mapping
    chained = _chain_transforms(parent_transform, grp_transform)

    # Also add the group itself as an element (for dependent/container detection)
    sx, sy, scx, scy = _compose_transforms(
        parent_transform, off_x, off_y, ext_cx, ext_cy)
    total_rot = _compose_rotation(parent_transform, rot)
    total_flip_h, total_flip_v = _compose_flips(
        parent_transform, flip_h, flip_v)

    sem = classify_element(grp_el, 'grpSp', source)
    fl = classify_flags(grp_el, total_rot, total_flip_h, total_flip_v)

    elements.append(FlatElement(
        index=len(elements),
        xml_element=grp_el,
        tag='grpSp',
        bbox=BBox(x=sx, y=sy, cx=scx, cy=scy),
        rotation=total_rot,
        flip_h=total_flip_h,
        flip_v=total_flip_v,
        group_chain=list(group_chain),
        nesting_depth=len(group_chain),
        z_order=z_counter[0],
        source=source,
        semantic_type=sem,
        flags=fl,
        local_bbox=BBox(x=off_x, y=off_y, cx=ext_cx, cy=ext_cy),
        local_rotation=rot,
        local_flip_h=flip_h,
        local_flip_v=flip_v,
        parent_group_id=parent_gid,
        was_alternate_content=is_alternate_content,
        ac_requires=ac_requires,
        rotation_raw=rot_raw,
        source_namespace=src_ns,
    ))
    z_counter[0] += 1

    # Recurse into children with chained transform
    new_chain = group_chain + [grp_el]
    _walk(grp_el, elements, z_counter, new_chain, chained, slide_data,
          source, skip_placeholders)


# ---------------------------------------------------------------------------
#  mc:AlternateContent handling
# ---------------------------------------------------------------------------

def _process_alternate_content(
    ac_el: etree._Element,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
    slide_data: Optional[SlideData] = None,
    source: str = "slide",
    skip_placeholders: Optional[set] = None,
) -> None:
    """Process mc:AlternateContent — prefer Choice, fall back to Fallback.

    Modern PPTX files wrap shapes in AlternateContent for backward
    compatibility. Choice contains the preferred (newer) content,
    Fallback contains the compatible (older) version. We prefer Choice
    because it has the richest data. If Choice contains no recognizable
    shapes, we try Fallback.

    Gap 8: Elements processed from AlternateContent are flagged so
    generation can re-wrap them if needed.
    """
    choice = None
    fallback = None
    ac_requires_ns = None

    for child in ac_el:
        tag = _local_name(child)
        if tag == 'Choice':
            choice = child
            ac_requires_ns = child.get('Requires')
        elif tag == 'Fallback':
            fallback = child

    # Try Choice first — walk into it as if it were a transparent wrapper
    branch = choice if choice is not None else fallback
    if branch is not None:
        _walk(branch, elements, z_counter, group_chain,
              parent_transform, slide_data, source, skip_placeholders,
              is_alternate_content=True, ac_requires=ac_requires_ns)


# ---------------------------------------------------------------------------
#  SmartArt processing
# ---------------------------------------------------------------------------

def _process_smartart_frame(
    gf_el: etree._Element,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
    slide_data: SlideData,
    source: str = "slide",
) -> None:
    """Process a graphicFrame containing SmartArt — flatten diagram shapes.

    The graphicFrame's xfrm defines where the SmartArt sits on the slide.
    The diagram drawing shapes use EMU coordinates relative to the
    graphicFrame's origin (1:1 mapping, offset only — no scaling needed).
    """
    # Get graphicFrame's xfrm for position on slide
    gf_xfrm = _get_xfrm(gf_el, 'graphicFrame')

    # Resolve parent group ID for the graphicFrame itself
    parent_gid = _get_group_id(group_chain[-1]) if group_chain else None
    src_ns = _get_namespace(gf_el)

    # Add the graphicFrame itself as a container element
    if gf_xfrm is not None:
        gf_x, gf_y, gf_cx, gf_cy = _read_off_ext(gf_xfrm)
        gf_rot = _read_rotation(gf_xfrm)
        gf_rot_raw = _read_rotation_raw(gf_xfrm)
        gf_flip_h = gf_xfrm.get('flipH', '0') == '1'
        gf_flip_v = gf_xfrm.get('flipV', '0') == '1'

        sx, sy, scx, scy = _compose_transforms(
            parent_transform, gf_x, gf_y, gf_cx, gf_cy)
        gf_total_rot = _compose_rotation(parent_transform, gf_rot)
        gf_total_flip_h, gf_total_flip_v = _compose_flips(
            parent_transform, gf_flip_h, gf_flip_v)

        sem = classify_element(gf_el, 'graphicFrame', source)
        fl = classify_flags(gf_el, gf_total_rot, gf_total_flip_h, gf_total_flip_v)

        elements.append(FlatElement(
            index=len(elements),
            xml_element=gf_el,
            tag='graphicFrame',
            bbox=BBox(x=sx, y=sy, cx=scx, cy=scy),
            rotation=gf_total_rot,
            flip_h=gf_total_flip_h,
            flip_v=gf_total_flip_v,
            group_chain=list(group_chain),
            nesting_depth=len(group_chain),
            z_order=z_counter[0],
            source=source,
            semantic_type=sem,
            flags=fl,
            local_bbox=BBox(x=gf_x, y=gf_y, cx=gf_cx, cy=gf_cy),
            local_rotation=gf_rot,
            local_flip_h=gf_flip_h,
            local_flip_v=gf_flip_v,
            parent_group_id=parent_gid,
            rotation_raw=gf_rot_raw,
            source_namespace=src_ns,
        ))
        z_counter[0] += 1
    else:
        gf_x, gf_y, gf_cx, gf_cy = 0, 0, 0, 0

    # Build a transform that maps diagram coordinates to slide space.
    # Diagram shapes are in the graphicFrame's coordinate space (1:1 EMU).
    # So the transform is a pure offset by the graphicFrame's slide-space position.
    if parent_transform is not None:
        # graphicFrame is inside a group — compose through parent
        gf_slide_x, gf_slide_y, _, _ = parent_transform.child_to_parent(
            gf_x, gf_y, gf_cx, gf_cy)
    else:
        gf_slide_x, gf_slide_y = gf_x, gf_y

    # Create an offset-only transform for diagram shapes
    diagram_transform = _Transform(
        off_x=gf_slide_x, off_y=gf_slide_y,
        ext_cx=1, ext_cy=1,
        ch_off_x=0, ch_off_y=0,
        ch_ext_cx=1, ch_ext_cy=1,
    )

    # Walk the diagram's spTree.
    # SmartArt children are expanded into the same level as the graphicFrame —
    # they should NOT have the graphicFrame in their group chain, because it's
    # not a real group container. Use the original group_chain so children
    # become siblings of the graphicFrame (top-level or inside the same parent).
    drawing_sp_tree = slide_data.smartart_trees[_get_smartart_key(gf_el)]

    pre_count = len(elements)
    _walk(
        parent=drawing_sp_tree,
        elements=elements,
        z_counter=z_counter,
        group_chain=list(group_chain),
        parent_transform=diagram_transform,
        slide_data=slide_data,
        source="smartart",
    )

    # SmartArt children are top-level (no parent group). Their local_bbox
    # contains diagram-local coordinates, but with no parent group to provide
    # the offset mapping, local_bbox must equal the slide-space bbox.
    for fe in elements[pre_count:]:
        if fe.parent_group_id is None:
            fe.local_bbox = fe.bbox
            fe.local_rotation = fe.rotation
            fe.local_flip_h = fe.flip_h
            fe.local_flip_v = fe.flip_v


# ---------------------------------------------------------------------------
#  Placeholder helpers
# ---------------------------------------------------------------------------

def _collect_placeholder_types(sp_tree: etree._Element) -> set:
    """Collect all placeholder (type, idx) keys present on the slide.

    Used to skip inherited placeholders from master/layout that the
    slide overrides with its own version.
    """
    result = set()
    for child in sp_tree:
        key = _get_placeholder_key(child)
        if key is not None:
            result.add(key)
    return result


def _get_placeholder_key(el: etree._Element) -> Optional[tuple]:
    """Get the (ph_type, ph_idx) key for a shape, or None if not a placeholder."""
    if _local_name(el) != 'sp':
        return None
    for child in el:
        if _local_name(child) in ('nvSpPr',):
            for sub in child:
                if _local_name(sub) == 'nvPr':
                    for ph in sub:
                        if _local_name(ph) == 'ph':
                            return (ph.get('type', 'body'), ph.get('idx'))
    return None


# ---------------------------------------------------------------------------
#  Placeholder resolution
# ---------------------------------------------------------------------------

def _resolve_placeholder_xfrm(
    el: etree._Element,
    slide_data: SlideData,
) -> Optional[tuple]:
    """Try to resolve a placeholder shape's position from layout/master.

    Returns (x, y, cx, cy, rot, flip_h, flip_v) if found, None otherwise.
    """
    if not slide_data.placeholder_xfrms:
        return None

    # Find the ph element
    nv_sp_pr = el.find(f'{{{_NS_P}}}nvSpPr')
    if nv_sp_pr is None:
        return None
    nv_pr = nv_sp_pr.find(f'{{{_NS_P}}}nvPr')
    if nv_pr is None:
        return None
    ph = nv_pr.find(f'{{{_NS_P}}}ph')
    if ph is None:
        return None

    ph_type = ph.get('type', 'body')
    ph_idx = ph.get('idx')

    # Look up in the placeholder xfrm map
    key = (ph_type, ph_idx)
    if key in slide_data.placeholder_xfrms:
        return slide_data.placeholder_xfrms[key]

    # Try without idx for type-only match (e.g., "title" with no idx)
    key_no_idx = (ph_type, None)
    if ph_idx is not None and key_no_idx in slide_data.placeholder_xfrms:
        return slide_data.placeholder_xfrms[key_no_idx]

    return None


# ---------------------------------------------------------------------------
#  XML helpers
# ---------------------------------------------------------------------------

def _get_smartart_key(el: etree._Element) -> str:
    """Get the stable key for a graphicFrame to match against smartart_trees.

    Must match the key used by _get_shape_name() in ingest.py.
    """
    for nv_tag in ['nvGraphicFramePr', 'nvSpPr']:
        for ns in [_NS_P, _NS_A]:
            nv = el.find(f'{{{ns}}}{nv_tag}')
            if nv is not None:
                cnv_pr = nv.find(f'{{{ns}}}cNvPr')
                if cnv_pr is not None:
                    name = cnv_pr.get('name', '')
                    sid = cnv_pr.get('id', '')
                    if name:
                        return f"{name}_{sid}"
                    if sid:
                        return f"shape_{sid}"
    return f"unknown_{hash(etree.tostring(el))}"


def _local_name(el: etree._Element) -> str:
    """Get local tag name without namespace."""
    tag = el.tag
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag


def _get_xfrm(el: etree._Element, tag: str) -> Optional[etree._Element]:
    """Get the a:xfrm element for a leaf shape.

    Handles shapes from standard (p:), drawing (a:), and diagram (dsp:)
    namespaces by matching on local tag names.
    """
    if tag == 'graphicFrame':
        # graphicFrame uses p:xfrm directly (or dsp:xfrm in diagrams)
        for child in el:
            if _local_name(child) == 'xfrm':
                return child

    # Standard path: */spPr/a:xfrm (works for p:spPr, a:spPr, dsp:spPr)
    for child in el:
        if _local_name(child) == 'spPr':
            # xfrm may be a:xfrm or under any namespace
            for sub in child:
                if _local_name(sub) == 'xfrm':
                    return sub
            return None

    return None


def _get_group_xfrm(grp_el: etree._Element) -> Optional[etree._Element]:
    """Get the a:xfrm element for a group shape.

    Handles groups from standard (p:), drawing (a:), and diagram (dsp:)
    namespaces by matching on local tag names.
    """
    for child in grp_el:
        if _local_name(child) == 'grpSpPr':
            for sub in child:
                if _local_name(sub) == 'xfrm':
                    return sub
            return None
    return None


def _read_off_ext(
    xfrm: etree._Element,
) -> Tuple[int, int, int, int]:
    """Read off and ext from an xfrm element (namespace-agnostic)."""
    off = None
    ext = None
    for child in xfrm:
        tag = _local_name(child)
        if tag == 'off':
            off = child
        elif tag == 'ext':
            ext = child

    x = int(off.get('x', '0')) if off is not None else 0
    y = int(off.get('y', '0')) if off is not None else 0
    cx = int(ext.get('cx', '0')) if ext is not None else 0
    cy = int(ext.get('cy', '0')) if ext is not None else 0

    return x, y, cx, cy


def _read_child_off_ext(
    xfrm: etree._Element,
) -> Tuple[int, int, int, int]:
    """Read chOff and chExt from a group's xfrm element (namespace-agnostic)."""
    ch_off = None
    ch_ext = None
    for child in xfrm:
        tag = _local_name(child)
        if tag == 'chOff':
            ch_off = child
        elif tag == 'chExt':
            ch_ext = child

    x = int(ch_off.get('x', '0')) if ch_off is not None else 0
    y = int(ch_off.get('y', '0')) if ch_off is not None else 0
    cx = int(ch_ext.get('cx', '0')) if ch_ext is not None else 0
    cy = int(ch_ext.get('cy', '0')) if ch_ext is not None else 0

    return x, y, cx, cy


def _read_rotation(xfrm: etree._Element) -> float:
    """Read rotation from xfrm in degrees (0-360)."""
    rot_str = xfrm.get('rot', '0')
    try:
        rot_60k = int(rot_str)
    except (ValueError, TypeError):
        return 0.0
    deg = rot_60k / 60000.0
    return deg % 360.0


def _read_rotation_raw(xfrm: etree._Element) -> int:
    """Read rotation as original OOXML integer (60000ths of degree)."""
    rot_str = xfrm.get('rot', '0')
    try:
        return int(rot_str)
    except (ValueError, TypeError):
        return 0


def _get_group_id(grp_el: etree._Element) -> Optional[int]:
    """Get the cNvPr id of a group element for parent_group_id tracking."""
    for child in grp_el:
        if _local_name(child) in ('nvGrpSpPr', 'nvGraphicFramePr'):
            for sub in child:
                if _local_name(sub) == 'cNvPr':
                    sid = sub.get('id')
                    if sid:
                        try:
                            return int(sid)
                        except ValueError:
                            return None
    return None


def _get_namespace(el: etree._Element) -> Optional[str]:
    """Extract namespace URI from an element's tag."""
    tag = el.tag
    if tag.startswith('{'):
        return tag[1:tag.index('}')]
    return None
