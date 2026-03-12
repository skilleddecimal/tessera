#!/usr/bin/env python3
"""Debug geometry extraction from hollow funnel."""

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from lxml import etree

EMU_PER_INCH = 914400

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}


def get_group_transform(group_element):
    """Extract group transform (off, ext, chOff, chExt)."""
    grp_sp_pr = group_element.find('p:grpSpPr', NS)
    if grp_sp_pr is None:
        return None
    xfrm = grp_sp_pr.find('a:xfrm', NS)
    if xfrm is None:
        return None

    off = xfrm.find('a:off', NS)
    ext = xfrm.find('a:ext', NS)
    ch_off = xfrm.find('a:chOff', NS)
    ch_ext = xfrm.find('a:chExt', NS)

    return {
        'off_x': int(off.get('x', 0)) if off is not None else 0,
        'off_y': int(off.get('y', 0)) if off is not None else 0,
        'ext_cx': int(ext.get('cx', 0)) if ext is not None else 0,
        'ext_cy': int(ext.get('cy', 0)) if ext is not None else 0,
        'ch_off_x': int(ch_off.get('x', 0)) if ch_off is not None else 0,
        'ch_off_y': int(ch_off.get('y', 0)) if ch_off is not None else 0,
        'ch_ext_cx': int(ch_ext.get('cx', 0)) if ch_ext is not None else 0,
        'ch_ext_cy': int(ch_ext.get('cy', 0)) if ch_ext is not None else 0,
    }


def transform_child_pos(child_x, child_y, transform):
    """Apply group transform to get actual slide position."""
    if transform is None:
        return child_x, child_y

    # Scale factors
    scale_x = transform['ext_cx'] / transform['ch_ext_cx'] if transform['ch_ext_cx'] else 1
    scale_y = transform['ext_cy'] / transform['ch_ext_cy'] if transform['ch_ext_cy'] else 1

    # Transform: slide_pos = off + (child_pos - chOff) * scale
    slide_x = transform['off_x'] + (child_x - transform['ch_off_x']) * scale_x
    slide_y = transform['off_y'] + (child_y - transform['ch_off_y']) * scale_y

    return int(slide_x), int(slide_y)


def debug_pptx(pptx_path):
    prs = Presentation(pptx_path)
    slide = prs.slides[0]

    print(f"Slide dimensions: {prs.slide_width/EMU_PER_INCH:.2f}\" x {prs.slide_height/EMU_PER_INCH:.2f}\"")
    print(f"\nTotal shapes: {len(slide.shapes)}")
    print("\n" + "="*80)

    for i, shape in enumerate(slide.shapes):
        x = shape.left / EMU_PER_INCH
        y = shape.top / EMU_PER_INCH
        w = shape.width / EMU_PER_INCH
        h = shape.height / EMU_PER_INCH

        shape_type = str(shape.shape_type).replace('MSO_SHAPE_TYPE.', '')
        is_group = hasattr(shape, 'shapes')

        print(f"\n[{i}] {shape_type} {'(GROUP)' if is_group else ''}")
        print(f"    Position: ({x:.2f}\", {y:.2f}\")")
        print(f"    Size: {w:.2f}\" x {h:.2f}\"")

        if hasattr(shape, 'name'):
            print(f"    Name: {shape.name}")

        if is_group:
            transform = get_group_transform(shape._element)
            if transform:
                is_identity = (transform['off_x'] == transform['ch_off_x'] and
                               transform['off_y'] == transform['ch_off_y'])
                print(f"    Transform: {'IDENTITY' if is_identity else 'SCALED/MOVED'}")

            print(f"    Children: {len(shape.shapes)}")
            for j, child in enumerate(shape.shapes):
                # Get raw child position
                raw_x = child.left
                raw_y = child.top
                cw = child.width / EMU_PER_INCH
                ch = child.height / EMU_PER_INCH

                # Apply transform to get actual position
                actual_x, actual_y = transform_child_pos(raw_x, raw_y, transform)

                child_type = str(child.shape_type).replace('MSO_SHAPE_TYPE.', '')
                print(f"      [{j}] {child_type}: ({actual_x/EMU_PER_INCH:.2f}\", {actual_y/EMU_PER_INCH:.2f}\") {cw:.2f}\" x {ch:.2f}\"")

if __name__ == "__main__":
    import sys
    pptx_path = sys.argv[1] if len(sys.argv) > 1 else "data/uploadfunnel.pptx"
    debug_pptx(pptx_path)
