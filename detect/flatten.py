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

# Namespaces
_NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
_NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

# Tags we treat as elements
_LEAF_TAGS = {'sp', 'cxnSp', 'pic', 'graphicFrame'}
_GROUP_TAG = 'grpSp'
_ALL_ELEMENT_TAGS = _LEAF_TAGS | {_GROUP_TAG}


def flatten_slide(slide_data: SlideData) -> List[FlatElement]:
    """Flatten all elements in a slide's spTree to slide-space.

    Args:
        slide_data: Ingested slide data containing spTree.

    Returns:
        List of FlatElement, ordered by z-order (draw order in XML).
    """
    elements: List[FlatElement] = []
    z_counter = [0]  # mutable counter for closure

    _walk(
        parent=slide_data.sp_tree,
        elements=elements,
        z_counter=z_counter,
        group_chain=[],
        parent_transform=None,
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
) -> None:
    """Recursively walk spTree and collect flattened elements."""
    for child in parent:
        local_tag = _local_name(child)

        if local_tag in _LEAF_TAGS:
            _process_leaf(
                child, local_tag, elements, z_counter,
                group_chain, parent_transform,
            )

        elif local_tag == _GROUP_TAG:
            _process_group(
                child, elements, z_counter,
                group_chain, parent_transform,
            )


def _process_leaf(
    el: etree._Element,
    tag: str,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
) -> None:
    """Process a leaf element (sp, cxnSp, pic, graphicFrame)."""
    xfrm = _get_xfrm(el, tag)
    if xfrm is None:
        # No transform — skip (e.g., placeholder with no position)
        return

    local_x, local_y, local_cx, local_cy = _read_off_ext(xfrm)
    local_rot = _read_rotation(xfrm)
    local_flip_h = xfrm.get('flipH', '0') == '1'
    local_flip_v = xfrm.get('flipV', '0') == '1'

    # Compose to slide space
    sx, sy, scx, scy = _compose_transforms(
        parent_transform, local_x, local_y, local_cx, local_cy)
    total_rot = _compose_rotation(parent_transform, local_rot)
    total_flip_h, total_flip_v = _compose_flips(
        parent_transform, local_flip_h, local_flip_v)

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
    ))
    z_counter[0] += 1


def _process_group(
    grp_el: etree._Element,
    elements: List[FlatElement],
    z_counter: List[int],
    group_chain: List[etree._Element],
    parent_transform: Optional[_Transform],
) -> None:
    """Process a group shape — extract transform and recurse into children."""
    grp_xfrm = _get_group_xfrm(grp_el)
    if grp_xfrm is None:
        # Group with no transform — just recurse with parent transform
        new_chain = group_chain + [grp_el]
        _walk(grp_el, elements, z_counter, new_chain, parent_transform)
        return

    # Build this group's transform
    off_x, off_y, ext_cx, ext_cy = _read_off_ext(grp_xfrm)
    ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy = _read_child_off_ext(grp_xfrm)
    rot = _read_rotation(grp_xfrm)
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
    ))
    z_counter[0] += 1

    # Recurse into children with chained transform
    new_chain = group_chain + [grp_el]
    _walk(grp_el, elements, z_counter, new_chain, chained)


# ---------------------------------------------------------------------------
#  XML helpers
# ---------------------------------------------------------------------------

def _local_name(el: etree._Element) -> str:
    """Get local tag name without namespace."""
    tag = el.tag
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag


def _get_xfrm(el: etree._Element, tag: str) -> Optional[etree._Element]:
    """Get the a:xfrm element for a leaf shape."""
    # sp, cxnSp: spPr/a:xfrm
    # pic: spPr/a:xfrm (under p:pic or a:pic)
    # graphicFrame: xfrm is directly under graphicFrame (p:xfrm)
    if tag == 'graphicFrame':
        # graphicFrame uses p:xfrm directly
        xfrm = el.find(f'{{{_NS_P}}}xfrm')
        if xfrm is not None:
            return xfrm

    # Standard path: */spPr/a:xfrm
    for child in el:
        child_tag = _local_name(child)
        if child_tag == 'spPr':
            return child.find(f'{{{_NS_A}}}xfrm')

    return None


def _get_group_xfrm(grp_el: etree._Element) -> Optional[etree._Element]:
    """Get the a:xfrm element for a group shape."""
    # grpSp: grpSpPr/a:xfrm
    for child in grp_el:
        child_tag = _local_name(child)
        if child_tag == 'grpSpPr':
            return child.find(f'{{{_NS_A}}}xfrm')
    return None


def _read_off_ext(
    xfrm: etree._Element,
) -> Tuple[int, int, int, int]:
    """Read a:off and a:ext from an xfrm element."""
    off = xfrm.find(f'{{{_NS_A}}}off')
    ext = xfrm.find(f'{{{_NS_A}}}ext')

    x = int(off.get('x', '0')) if off is not None else 0
    y = int(off.get('y', '0')) if off is not None else 0
    cx = int(ext.get('cx', '0')) if ext is not None else 0
    cy = int(ext.get('cy', '0')) if ext is not None else 0

    return x, y, cx, cy


def _read_child_off_ext(
    xfrm: etree._Element,
) -> Tuple[int, int, int, int]:
    """Read a:chOff and a:chExt from a group's xfrm element."""
    ch_off = xfrm.find(f'{{{_NS_A}}}chOff')
    ch_ext = xfrm.find(f'{{{_NS_A}}}chExt')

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
