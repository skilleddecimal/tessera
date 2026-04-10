"""Phase 2: Flatten — resolve every element to slide-space bounding boxes.

Walks the spTree recursively, composing group transforms through the full
nesting chain (offset, scale, rotation, flip at each level) to produce
slide-space bounding boxes for every leaf element.

Group shapes (grpSp) are included in the output as well — they may be
assigned roles (dependent, container) by downstream phases.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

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

    # C-6: Build immutable group-chain snapshots. Capture per-level group
    # metadata (cNvPr id, name, local rotation/flip, off/ext) as plain dicts
    # so downstream code can reason about group hierarchy even if the XML
    # tree is later mutated or re-serialized.
    for fe in elements:
        fe.group_chain_snapshot = [
            _snapshot_group_level(g) for g in fe.group_chain
        ]

    return elements


# ---------------------------------------------------------------------------
#  Transform composition
# ---------------------------------------------------------------------------

class _Transform:
    """Affine transform carrying a 3x3 matrix plus semantic rotation/flip state.

    The matrix ``M`` maps child-local coordinates directly into slide-space.
    Rotation, flips and nested scaling are all encoded in ``M``, so positional
    composition through nested groups is a single matrix product.

    ``total_rotation``, ``total_flip_h`` and ``total_flip_v`` are carried
    separately because the FlatElement model stores an axis-aligned
    unrotated bbox plus a rotation field — downstream code needs to know
    the accumulated angle/flip state to render the element correctly.
    """

    def __init__(
        self,
        M: Optional[List[List[float]]] = None,
        total_rotation: float = 0.0,
        total_flip_h: bool = False,
        total_flip_v: bool = False,
    ):
        self.M = M or [[1.0, 0.0, 0.0],
                       [0.0, 1.0, 0.0],
                       [0.0, 0.0, 1.0]]
        self.total_rotation = total_rotation % 360.0
        self.total_flip_h = total_flip_h
        self.total_flip_v = total_flip_v

    # --- back-compat properties for any legacy callers ---
    @property
    def rotation(self) -> float:
        return self.total_rotation

    @property
    def flip_h(self) -> bool:
        return self.total_flip_h

    @property
    def flip_v(self) -> bool:
        return self.total_flip_v

    @staticmethod
    def identity() -> "_Transform":
        return _Transform()

    @staticmethod
    def _matmul(A, B):
        return [
            [
                A[0][0]*B[0][0] + A[0][1]*B[1][0] + A[0][2]*B[2][0],
                A[0][0]*B[0][1] + A[0][1]*B[1][1] + A[0][2]*B[2][1],
                A[0][0]*B[0][2] + A[0][1]*B[1][2] + A[0][2]*B[2][2],
            ],
            [
                A[1][0]*B[0][0] + A[1][1]*B[1][0] + A[1][2]*B[2][0],
                A[1][0]*B[0][1] + A[1][1]*B[1][1] + A[1][2]*B[2][1],
                A[1][0]*B[0][2] + A[1][1]*B[1][2] + A[1][2]*B[2][2],
            ],
            [0.0, 0.0, 1.0],
        ]

    @staticmethod
    def _translate(tx: float, ty: float):
        return [[1.0, 0.0, tx], [0.0, 1.0, ty], [0.0, 0.0, 1.0]]

    @staticmethod
    def _scale(sx: float, sy: float):
        return [[sx, 0.0, 0.0], [0.0, sy, 0.0], [0.0, 0.0, 1.0]]

    @staticmethod
    def _rotate(deg: float):
        t = math.radians(deg)
        c, s = math.cos(t), math.sin(t)
        return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]

    def apply_point(self, x: float, y: float) -> Tuple[float, float]:
        """Map a point through the matrix."""
        M = self.M
        return (M[0][0]*x + M[0][1]*y + M[0][2],
                M[1][0]*x + M[1][1]*y + M[1][2])

    def scales(self) -> Tuple[float, float]:
        """Return absolute scale factors along each local axis."""
        M = self.M
        sx = math.hypot(M[0][0], M[1][0])
        sy = math.hypot(M[0][1], M[1][1])
        return sx, sy

    def map_rect(
        self, x: int, y: int, cx: int, cy: int,
    ) -> Tuple[int, int, int, int]:
        """Map a child-space unrotated rect to its slide-space unrotated rect.

        The returned rect is the axis-aligned rectangle of the element
        WITHOUT its accumulated rotation (rotation lives in ``total_rotation``
        and is applied at render time around the returned rect's center).
        """
        # Transform the center through the full affine
        cx_c = x + cx / 2.0
        cy_c = y + cy / 2.0
        sx_c, sy_c = self.apply_point(cx_c, cy_c)

        # Size scales uniformly along each local axis (no shear in OOXML)
        scale_x, scale_y = self.scales()
        new_cx = cx * scale_x
        new_cy = cy * scale_y

        new_x = sx_c - new_cx / 2.0
        new_y = sy_c - new_cy / 2.0
        return int(round(new_x)), int(round(new_y)), int(round(new_cx)), int(round(new_cy))


def _build_group_local_matrix(
    off_x: int, off_y: int, ext_cx: int, ext_cy: int,
    ch_off_x: int, ch_off_y: int, ch_ext_cx: int, ch_ext_cy: int,
    rotation: float, flip_h: bool, flip_v: bool,
) -> List[List[float]]:
    """Build the affine that maps this group's child-space into its parent-space.

    Composition (applied right-to-left to an incoming child point):
      1. Translate by -ch_off          — move child origin to zero
      2. Apply flip inside ch_ext      — mirror within child extent
      3. Scale by ext/ch_ext           — resize to group extent
      4. Translate by off              — position inside parent
      5. Rotate around group center    — apply group rotation around
                                         (off + ext/2) in parent space
    """
    sx = ext_cx / ch_ext_cx if ch_ext_cx else 1.0
    sy = ext_cy / ch_ext_cy if ch_ext_cy else 1.0

    # Step 1: translate by -ch_off
    M = _Transform._translate(-ch_off_x, -ch_off_y)

    # Step 2: flip inside child extent
    # flipH: x' = ch_ext_cx - x   ==>  scale(-1,1) then translate(ch_ext_cx, 0)
    # Applied to an already-translated point (x - ch_off_x)
    if flip_h:
        M = _Transform._matmul(
            _Transform._matmul(
                _Transform._translate(ch_ext_cx, 0.0),
                _Transform._scale(-1.0, 1.0),
            ),
            M,
        )
    if flip_v:
        M = _Transform._matmul(
            _Transform._matmul(
                _Transform._translate(0.0, ch_ext_cy),
                _Transform._scale(1.0, -1.0),
            ),
            M,
        )

    # Step 3: scale to parent extent
    M = _Transform._matmul(_Transform._scale(sx, sy), M)

    # Step 4: translate by off
    M = _Transform._matmul(_Transform._translate(off_x, off_y), M)

    # Step 5: rotate around group center in parent space
    if rotation:
        gcx = off_x + ext_cx / 2.0
        gcy = off_y + ext_cy / 2.0
        R = _Transform._matmul(
            _Transform._translate(gcx, gcy),
            _Transform._matmul(
                _Transform._rotate(rotation),
                _Transform._translate(-gcx, -gcy),
            ),
        )
        M = _Transform._matmul(R, M)

    return M


def _compose_transforms(
    parent_transform: Optional[_Transform],
    child_x: int, child_y: int, child_cx: int, child_cy: int,
) -> Tuple[int, int, int, int]:
    """Apply the transform chain to get slide-space coordinates."""
    if parent_transform is None:
        return child_x, child_y, child_cx, child_cy
    return parent_transform.map_rect(child_x, child_y, child_cx, child_cy)


def _compose_rotation(
    parent_transform: Optional[_Transform],
    local_rotation: float,
) -> float:
    """Compose rotation through the group chain.

    When the parent chain has odd flip parity (exactly one of flip_h/flip_v
    is true), a flip reverses angular direction, so the child's local
    rotation must be negated before being added to the parent rotation.
    """
    if parent_transform is None:
        return local_rotation % 360.0
    parent_rot = parent_transform.total_rotation
    parent_odd_flip = parent_transform.total_flip_h ^ parent_transform.total_flip_v
    effective_local = -local_rotation if parent_odd_flip else local_rotation
    return (parent_rot + effective_local) % 360.0


def _compose_flips(
    parent_transform: Optional[_Transform],
    local_flip_h: bool,
    local_flip_v: bool,
) -> Tuple[bool, bool]:
    """Compose flips through the group chain (XOR)."""
    if parent_transform is None:
        return local_flip_h, local_flip_v
    return (
        parent_transform.total_flip_h ^ local_flip_h,
        parent_transform.total_flip_v ^ local_flip_v,
    )


def _chain_transforms(
    parent_transform: Optional[_Transform],
    off_x: int, off_y: int, ext_cx: int, ext_cy: int,
    ch_off_x: int, ch_off_y: int, ch_ext_cx: int, ch_ext_cy: int,
    rotation: float, flip_h: bool, flip_v: bool,
) -> _Transform:
    """Chain a group's local transform onto the parent transform.

    Returns a new _Transform whose matrix maps the group's child-space
    directly into slide-space.
    """
    local_M = _build_group_local_matrix(
        off_x, off_y, ext_cx, ext_cy,
        ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy,
        rotation, flip_h, flip_v,
    )

    if parent_transform is None:
        return _Transform(
            M=local_M,
            total_rotation=rotation,
            total_flip_h=flip_h,
            total_flip_v=flip_v,
        )

    # Flip parity reverses angular direction for descendants.
    parent_odd_flip = parent_transform.total_flip_h ^ parent_transform.total_flip_v
    effective_local_rot = -rotation if parent_odd_flip else rotation
    return _Transform(
        M=_Transform._matmul(parent_transform.M, local_M),
        total_rotation=(parent_transform.total_rotation + effective_local_rot) % 360.0,
        total_flip_h=parent_transform.total_flip_h ^ flip_h,
        total_flip_v=parent_transform.total_flip_v ^ flip_v,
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
        # No transform and no placeholder resolution — still emit the element
        # with a zero-extent bbox so downstream phases see it. Dropping
        # elements silently loses content (e.g. decorative shapes that
        # inherit only from a parent group's implicit layout).
        total_rot = _compose_rotation(parent_transform, 0.0)
        total_flip_h, total_flip_v = _compose_flips(
            parent_transform, False, False)
        sx, sy, scx, scy = _compose_transforms(parent_transform, 0, 0, 0, 0)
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
            local_bbox=BBox(x=0, y=0, cx=0, cy=0),
            local_rotation=0.0,
            local_flip_h=False,
            local_flip_v=False,
            parent_group_id=parent_gid,
            was_alternate_content=is_alternate_content,
            ac_requires=ac_requires,
            rotation_raw=0,
            source_namespace=src_ns,
        ))
        z_counter[0] += 1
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
        # Group without an explicit xfrm is an identity transform — children
        # render at their own xfrm coordinates directly (parent_transform
        # passes through unchanged). We emit the group itself as a
        # placeholder element so role detection can see it; its bbox is
        # computed as the union of its descendants' bboxes after recursion.
        if parent_transform is not None:
            total_rot_p = parent_transform.total_rotation
            total_fh_p = parent_transform.total_flip_h
            total_fv_p = parent_transform.total_flip_v
        else:
            total_rot_p = 0.0
            total_fh_p = total_fv_p = False

        sem = classify_element(grp_el, 'grpSp', source)
        fl = classify_flags(grp_el, total_rot_p, total_fh_p, total_fv_p)
        placeholder_index = len(elements)
        elements.append(FlatElement(
            index=placeholder_index,
            xml_element=grp_el,
            tag='grpSp',
            bbox=BBox(x=0, y=0, cx=0, cy=0),  # filled in after recursion
            rotation=total_rot_p,
            flip_h=total_fh_p,
            flip_v=total_fv_p,
            group_chain=list(group_chain),
            nesting_depth=len(group_chain),
            z_order=z_counter[0],
            source=source,
            semantic_type=sem,
            flags=fl,
            local_bbox=BBox(x=0, y=0, cx=0, cy=0),
            local_rotation=0.0,
            local_flip_h=False,
            local_flip_v=False,
            parent_group_id=parent_gid,
            was_alternate_content=is_alternate_content,
            ac_requires=ac_requires,
            rotation_raw=0,
            source_namespace=src_ns,
        ))
        z_counter[0] += 1
        new_chain = group_chain + [grp_el]
        children_start = len(elements)
        _walk(grp_el, elements, z_counter, new_chain, parent_transform,
              slide_data, source, skip_placeholders)
        # Union of descendant bboxes → group placeholder bbox.
        if len(elements) > children_start:
            min_x = min_y = None
            max_x = max_y = None
            for child in elements[children_start:]:
                b = child.bbox
                if b.cx <= 0 or b.cy <= 0:
                    continue
                cx1, cy1 = b.x, b.y
                cx2, cy2 = b.x + b.cx, b.y + b.cy
                if min_x is None or cx1 < min_x: min_x = cx1
                if min_y is None or cy1 < min_y: min_y = cy1
                if max_x is None or cx2 > max_x: max_x = cx2
                if max_y is None or cy2 > max_y: max_y = cy2
            if min_x is not None:
                elements[placeholder_index].bbox = BBox(
                    x=min_x, y=min_y,
                    cx=max_x - min_x, cy=max_y - min_y,
                )
        return

    # Build this group's transform
    off_x, off_y, ext_cx, ext_cy = _read_off_ext(grp_xfrm)
    ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy = _read_child_off_ext(grp_xfrm)
    rot = _read_rotation(grp_xfrm)
    rot_raw = _read_rotation_raw(grp_xfrm)
    flip_h = grp_xfrm.get('flipH', '0') == '1'
    flip_v = grp_xfrm.get('flipV', '0') == '1'

    # Chain with parent transform to get slide-space mapping
    chained = _chain_transforms(
        parent_transform,
        off_x, off_y, ext_cx, ext_cy,
        ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy,
        rot, flip_h, flip_v,
    )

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

    # Build a transform that maps diagram coordinates (1:1 EMU in the
    # graphicFrame's local space) to slide space. When the graphicFrame
    # itself is inside a (possibly rotated) group, we chain through the
    # parent transform so diagram shapes inherit group-level positioning.
    diagram_transform = _chain_transforms(
        parent_transform,
        gf_x, gf_y, gf_cx or 1, gf_cy or 1,
        0, 0, gf_cx or 1, gf_cy or 1,
        0.0, False, False,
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

    # Tier 1: exact (type, idx) match.
    key = (ph_type, ph_idx)
    if key in slide_data.placeholder_xfrms:
        return slide_data.placeholder_xfrms[key]

    # Tier 2: same type with no idx in the map (e.g., a layout that
    # declares "title" without an idx attribute).
    key_no_idx = (ph_type, None)
    if ph_idx is not None and key_no_idx in slide_data.placeholder_xfrms:
        return slide_data.placeholder_xfrms[key_no_idx]

    # Tier 3: type-only wildcard — any entry in the map matching this
    # placeholder type, regardless of idx. Picks the first one in sorted
    # idx order for determinism. This covers layouts that define
    # placeholders with different idx values than the slide uses.
    candidates = [
        v for (t, _i), v in slide_data.placeholder_xfrms.items()
        if t == ph_type
    ]
    if candidates:
        return candidates[0]

    # Tier 4: family match — title/ctrTitle and body/subTitle are
    # semantically interchangeable in OOXML. Treat them as fallbacks for
    # each other so a slide that uses "ctrTitle" can still resolve to a
    # layout "title" and vice versa.
    _family = {
        'title': ('title', 'ctrTitle'),
        'ctrTitle': ('ctrTitle', 'title'),
        'body': ('body', 'subTitle'),
        'subTitle': ('subTitle', 'body'),
    }
    if ph_type in _family:
        for alt in _family[ph_type]:
            if alt == ph_type:
                continue
            alt_key = (alt, ph_idx)
            if alt_key in slide_data.placeholder_xfrms:
                return slide_data.placeholder_xfrms[alt_key]
            alt_any = [
                v for (t, _i), v in slide_data.placeholder_xfrms.items()
                if t == alt
            ]
            if alt_any:
                return alt_any[0]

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


def _snapshot_group_level(grp_el: etree._Element) -> Dict[str, Any]:
    """Capture immutable metadata for one group level.

    Reads cNvPr id/name and the group's own xfrm (off/ext/chOff/chExt/rot/
    flip) into a plain dict that survives later XML mutation.
    """
    snap: Dict[str, Any] = {
        'tag': _local_name(grp_el),
        'id': None,
        'name': None,
        'off_x': None, 'off_y': None,
        'ext_cx': None, 'ext_cy': None,
        'ch_off_x': None, 'ch_off_y': None,
        'ch_ext_cx': None, 'ch_ext_cy': None,
        'rotation': 0.0,
        'flip_h': False,
        'flip_v': False,
    }
    for child in grp_el:
        tag = _local_name(child)
        if tag in ('nvGrpSpPr', 'nvGraphicFramePr', 'nvSpPr', 'nvCxnSpPr'):
            for sub in child:
                if _local_name(sub) == 'cNvPr':
                    sid = sub.get('id')
                    if sid:
                        try:
                            snap['id'] = int(sid)
                        except ValueError:
                            pass
                    snap['name'] = sub.get('name')
    xfrm = _get_group_xfrm(grp_el)
    if xfrm is not None:
        snap['off_x'], snap['off_y'], snap['ext_cx'], snap['ext_cy'] = _read_off_ext(xfrm)
        (snap['ch_off_x'], snap['ch_off_y'],
         snap['ch_ext_cx'], snap['ch_ext_cy']) = _read_child_off_ext(xfrm)
        snap['rotation'] = _read_rotation(xfrm)
        snap['flip_h'] = xfrm.get('flipH', '0') == '1'
        snap['flip_v'] = xfrm.get('flipV', '0') == '1'
    return snap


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
