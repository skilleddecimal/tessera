"""Rule 1: Unified Element Space — flatten all elements to slide-space.

Walks the full XML tree recursively, composing group transforms through
the nesting chain. Every sp, cxnSp, pic, and graphicFrame gets an
ElementRecord with its true slide-space bounding box.

Groups themselves are NOT included as elements (their children are).
The group_chain on each element preserves the nesting path for later
reconstruction.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import BBox, ElementRecord

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}

# Tags that are leaf elements (not containers)
_LEAF_TAGS = {'sp', 'cxnSp', 'pic', 'graphicFrame'}

# Tags that are group containers
_GROUP_TAGS = {'grpSp'}


# ---------------------------------------------------------------------------
#  Transform composition
# ---------------------------------------------------------------------------

@dataclass
class _Transform:
    """Affine transform for a group or shape.

    For groups: maps child-space to parent-space.
    For shapes: just position/size in parent-space.
    """
    off_x: int = 0
    off_y: int = 0
    ext_cx: int = 0
    ext_cy: int = 0
    ch_off_x: int = 0
    ch_off_y: int = 0
    ch_ext_cx: int = 0
    ch_ext_cy: int = 0
    rotation: float = 0.0      # degrees
    flip_h: bool = False
    flip_v: bool = False

    @property
    def scale_x(self) -> float:
        return self.ext_cx / self.ch_ext_cx if self.ch_ext_cx else 1.0

    @property
    def scale_y(self) -> float:
        return self.ext_cy / self.ch_ext_cy if self.ch_ext_cy else 1.0

    @property
    def is_identity(self) -> bool:
        return (self.off_x == self.ch_off_x
                and self.off_y == self.ch_off_y
                and self.ext_cx == self.ch_ext_cx
                and self.ext_cy == self.ch_ext_cy
                and abs(self.rotation) < 0.001
                and not self.flip_h
                and not self.flip_v)


def _read_transform(el: Any, tag: str) -> Optional[_Transform]:
    """Read xfrm from an element.

    Handles the different xfrm locations:
    - grpSp: grpSpPr/a:xfrm (has chOff/chExt)
    - sp/cxnSp/pic: spPr/a:xfrm or p:spPr/a:xfrm
    - graphicFrame: p:xfrm (direct child)
    """
    A, P = NS['a'], NS['p']
    xfrm = None

    if tag == 'grpSp':
        xfrm = el.find(f'{{{P}}}grpSpPr/{{{A}}}xfrm')
    elif tag == 'graphicFrame':
        xfrm = el.find(f'{{{P}}}xfrm')
    else:
        # Try p:spPr first (presentation namespace), then a:spPr
        xfrm = el.find(f'{{{P}}}spPr/{{{A}}}xfrm')
        if xfrm is None:
            xfrm = el.find(f'{{{A}}}spPr/{{{A}}}xfrm')

    if xfrm is None:
        return None

    A = NS['a']
    off = xfrm.find(f'{{{A}}}off')
    ext = xfrm.find(f'{{{A}}}ext')
    if off is None or ext is None:
        return None

    t = _Transform(
        off_x=int(off.get('x', 0)),
        off_y=int(off.get('y', 0)),
        ext_cx=int(ext.get('cx', 0)),
        ext_cy=int(ext.get('cy', 0)),
        rotation=int(xfrm.get('rot', 0)) / 60000.0,
        flip_h=xfrm.get('flipH', '0') in ('1', 'true'),
        flip_v=xfrm.get('flipV', '0') in ('1', 'true'),
    )

    # Child offset/extent (groups only)
    ch_off = xfrm.find(f'{{{A}}}chOff')
    ch_ext = xfrm.find(f'{{{A}}}chExt')
    if ch_off is not None and ch_ext is not None:
        t.ch_off_x = int(ch_off.get('x', 0))
        t.ch_off_y = int(ch_off.get('y', 0))
        t.ch_ext_cx = int(ch_ext.get('cx', 0))
        t.ch_ext_cy = int(ch_ext.get('cy', 0))
    else:
        # Leaf elements: child space = parent space
        t.ch_off_x = t.off_x
        t.ch_off_y = t.off_y
        t.ch_ext_cx = t.ext_cx
        t.ch_ext_cy = t.ext_cy

    return t


def _compose_transform(parent: _Transform, child_bbox: BBox,
                        child_rot: float, child_flip_h: bool,
                        child_flip_v: bool) -> Tuple[BBox, float, bool, bool]:
    """Transform a child bounding box from child-space to parent-space.

    Applies the parent group's coordinate mapping:
        parent_x = parent.off_x + (child_x - parent.ch_off_x) * scale_x
        parent_y = parent.off_y + (child_y - parent.ch_off_y) * scale_y
        parent_w = child_w * scale_x
        parent_h = child_h * scale_y

    Rotation and flips compose additively/xor.
    """
    sx = parent.scale_x
    sy = parent.scale_y

    new_x = int(parent.off_x + (child_bbox.x - parent.ch_off_x) * sx)
    new_y = int(parent.off_y + (child_bbox.y - parent.ch_off_y) * sy)
    new_cx = int(child_bbox.cx * sx)
    new_cy = int(child_bbox.cy * sy)

    # Handle parent flips — flip reverses the coordinate axis
    if parent.flip_h:
        new_x = int(parent.off_x + parent.ext_cx
                     - (child_bbox.x - parent.ch_off_x) * sx - new_cx)
    if parent.flip_v:
        new_y = int(parent.off_y + parent.ext_cy
                     - (child_bbox.y - parent.ch_off_y) * sy - new_cy)

    new_bbox = BBox(x=new_x, y=new_y, cx=max(new_cx, 0), cy=max(new_cy, 0))

    # Rotation composes additively
    new_rot = child_rot + parent.rotation
    # Flips compose via XOR
    new_flip_h = child_flip_h ^ parent.flip_h
    new_flip_v = child_flip_v ^ parent.flip_v

    return new_bbox, new_rot, new_flip_h, new_flip_v


# ---------------------------------------------------------------------------
#  Metadata extraction
# ---------------------------------------------------------------------------

def _extract_metadata(el: Any, tag: str) -> Dict[str, Any]:
    """Extract structural metadata from an element.

    Per Rule 8/11: name is stored but NEVER used for detection decisions.
    """
    A, P = NS['a'], NS['p']
    meta: Dict[str, Any] = {}

    # Element name (stored, not used for decisions)
    for nv_tag in ('nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr', 'nvPicPr',
                    'nvGraphicFramePr'):
        nv = el.find(f'{{{P}}}{nv_tag}/{{{P}}}cNvPr')
        if nv is not None:
            meta['name'] = nv.get('name', '')
            meta['shape_id'] = int(nv.get('id', 0))
            break

    # Preset geometry
    prst_geom = el.find(f'{{{P}}}spPr/{{{A}}}prstGeom')
    if prst_geom is None:
        prst_geom = el.find(f'{{{A}}}spPr/{{{A}}}prstGeom')
    if prst_geom is not None:
        meta['preset_geom'] = prst_geom.get('prst', '')
    else:
        meta['preset_geom'] = ''

    # Custom geometry
    cust_geom = el.find(f'{{{P}}}spPr/{{{A}}}custGeom')
    if cust_geom is None:
        cust_geom = el.find(f'{{{A}}}spPr/{{{A}}}custGeom')
    meta['has_custgeom'] = cust_geom is not None

    if cust_geom is not None:
        meta['path_signature'] = _hash_custgeom(cust_geom)
    else:
        meta['path_signature'] = ''

    # Text presence
    meta['has_text'] = _has_text(el)

    # Child counts (for groups)
    if tag == 'grpSp':
        meta['child_sp_count'] = len(el.findall(f'{{{P}}}sp'))
        meta['child_grp_count'] = len(el.findall(f'{{{P}}}grpSp'))
        meta['child_total'] = meta['child_sp_count'] + meta['child_grp_count']
    else:
        meta['child_sp_count'] = 0
        meta['child_grp_count'] = 0
        meta['child_total'] = 0

    # Connector refs (for cxnSp)
    if tag == 'cxnSp':
        _read_connector_refs(el, meta)

    # graphicFrame subtype
    if tag == 'graphicFrame':
        meta['frame_type'] = _classify_graphic_frame(el)

    # Fill type
    meta['fill_type'] = _detect_fill_type(el)

    return meta


def _hash_custgeom(cust_geom: Any) -> str:
    """Create a fingerprint of custom geometry path commands.

    Two shapes with identical custGeom paths get the same hash,
    even if they differ in position/size.
    """
    A = NS['a']
    path_list = cust_geom.find(f'{{{A}}}pathLst')
    if path_list is None:
        return ''

    # Serialize path commands (type + relative coordinates)
    parts = []
    for path in path_list:
        for cmd in path:
            cmd_tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
            parts.append(cmd_tag)
            # Include point structure but normalize to relative positions
            for pt in cmd:
                pt_tag = pt.tag.split('}')[-1] if '}' in pt.tag else pt.tag
                parts.append(pt_tag)

    sig = '|'.join(parts)
    return hashlib.md5(sig.encode()).hexdigest()[:12]


def _has_text(el: Any) -> bool:
    """Check if element has non-empty text content."""
    P, A = NS['p'], NS['a']
    for ns in (P, A):
        tx_body = el.find(f'{{{ns}}}txBody')
        if tx_body is not None:
            for r in tx_body.iter(f'{{{A}}}t'):
                if r.text and r.text.strip():
                    return True
    return False


def _read_connector_refs(el: Any, meta: Dict) -> None:
    """Read connector start/end shape references."""
    A = NS['a']
    sp_pr = el.find(f'{{{NS["p"]}}}spPr')
    if sp_pr is None:
        sp_pr = el.find(f'{{{A}}}spPr')
    if sp_pr is None:
        meta['cxn_start_id'] = None
        meta['cxn_end_id'] = None
        return

    # stCxn and endCxn are on the cxnSp element itself, not in spPr
    # They're under nvCxnSpPr/cNvCxnSpPr
    cnv = el.find(f'{{{NS["p"]}}}nvCxnSpPr/{{{NS["p"]}}}cNvCxnSpPr')
    if cnv is not None:
        st = cnv.find(f'{{{A}}}stCxn')
        end = cnv.find(f'{{{A}}}endCxn')
        meta['cxn_start_id'] = int(st.get('id')) if st is not None else None
        meta['cxn_start_site'] = int(st.get('idx', 0)) if st is not None else None
        meta['cxn_end_id'] = int(end.get('id')) if end is not None else None
        meta['cxn_end_site'] = int(end.get('idx', 0)) if end is not None else None
    else:
        meta['cxn_start_id'] = None
        meta['cxn_end_id'] = None


def _classify_graphic_frame(el: Any) -> str:
    """Classify graphicFrame subtype by content URI."""
    graphic = el.find(f'{{{NS["a"]}}}graphic')
    if graphic is None:
        return 'unknown'
    graphic_data = graphic.find(f'{{{NS["a"]}}}graphicData')
    if graphic_data is None:
        return 'unknown'
    uri = graphic_data.get('uri', '')
    if 'table' in uri or el.find(f'.//{{{NS["a"]}}}tbl') is not None:
        return 'table'
    if 'chart' in uri:
        return 'chart'
    if 'diagram' in uri:
        return 'smartart'
    return 'unknown'


def _detect_fill_type(el: Any) -> str:
    """Detect the primary fill type of an element."""
    A, P = NS['a'], NS['p']
    for ns in (P, A):
        sp_pr = el.find(f'{{{ns}}}spPr')
        if sp_pr is not None:
            if sp_pr.find(f'{{{A}}}solidFill') is not None:
                return 'solid'
            if sp_pr.find(f'{{{A}}}gradFill') is not None:
                return 'gradient'
            if sp_pr.find(f'{{{A}}}pattFill') is not None:
                return 'pattern'
            if sp_pr.find(f'{{{A}}}blipFill') is not None:
                return 'image'
            if sp_pr.find(f'{{{A}}}noFill') is not None:
                return 'none'
    return 'unknown'


# ---------------------------------------------------------------------------
#  Main flattener
# ---------------------------------------------------------------------------

def flatten_elements(sp_tree: Any, slide_w: int, slide_h: int
                     ) -> List[ElementRecord]:
    """Flatten all slide elements to slide-space bounding boxes.

    Recursively walks the spTree, composing group transforms at each level.
    Returns a flat list of ElementRecord — one per leaf element (sp, cxnSp,
    pic, graphicFrame). Groups are not included as elements; their children
    are promoted to slide-space.

    Args:
        sp_tree: The p:spTree lxml element.
        slide_w: Slide width in EMU.
        slide_h: Slide height in EMU.

    Returns:
        List of ElementRecord sorted by original XML document order.
    """
    result: List[ElementRecord] = []
    _index = [0]  # mutable counter for document order

    def _walk(container: Any, transform_chain: List[_Transform],
              group_chain: List[Any]) -> None:
        """Recursively process elements, composing transforms."""
        for child in container:
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag

            if tag in _LEAF_TAGS:
                xf = _read_transform(child, tag)
                if xf is None:
                    # Element without transform — skip (malformed)
                    continue

                # Start with element's own position/size
                bbox = BBox(x=xf.off_x, y=xf.off_y,
                            cx=xf.ext_cx, cy=xf.ext_cy)
                rot = xf.rotation
                flip_h = xf.flip_h
                flip_v = xf.flip_v

                # Compose through transform chain (innermost → outermost)
                for parent_xf in reversed(transform_chain):
                    bbox, rot, flip_h, flip_v = _compose_transform(
                        parent_xf, bbox, rot, flip_h, flip_v)

                meta = _extract_metadata(child, tag)

                result.append(ElementRecord(
                    index=_index[0],
                    bbox=bbox,
                    rotation=rot,
                    flip_h=flip_h,
                    flip_v=flip_v,
                    xml_element=child,
                    tag=tag,
                    group_chain=list(group_chain),
                    metadata=meta,
                ))
                _index[0] += 1

            elif tag in _GROUP_TAGS:
                grp_xf = _read_transform(child, tag)
                if grp_xf is None:
                    # Group without transform — treat as identity, still walk children
                    _walk(child, transform_chain, group_chain + [child])
                    continue

                # Push this group's transform onto the chain
                _walk(child, transform_chain + [grp_xf],
                      group_chain + [child])

    # The spTree itself may have a transform (usually identity)
    sp_tree_xf = _read_transform(sp_tree, 'grpSp')
    initial_chain: List[_Transform] = []
    if sp_tree_xf is not None and not sp_tree_xf.is_identity:
        initial_chain = [sp_tree_xf]

    _walk(sp_tree, initial_chain, [])

    return result
