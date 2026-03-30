"""Generate 'unseen' stress slides — patterns NOT in the original 22.

These test whether the detection system generalizes beyond its training data.
Each slide exercises a different edge case or pattern combination.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import List, Tuple

UNSEEN_DIR = Path(__file__).resolve().parent / 'unseen_slides'

# Minimal OOXML boilerplate
CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>
</Types>'''

RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
</Relationships>'''

PRESENTATION = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
  <p:sldSz cx="12192000" cy="6858000" type="screen4x3"/>
  <p:sldIdLst>
    <p:sldId id="256" r:id="rId2"/>
  </p:sldIdLst>
</p:presentation>'''

PPT_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
</Relationships>'''

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

SLIDE_HEADER = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="{A}" xmlns:p="{P}" xmlns:r="{R}">
<p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
'''

SLIDE_FOOTER = '''</p:spTree></p:cSld></p:sld>'''


def _sp(id_: int, name: str, x: int, y: int, cx: int, cy: int,
        preset: str = 'rect', fill: str = '4472C4') -> str:
    return f'''<p:sp>
  <p:nvSpPr><p:cNvPr id="{id_}" name="{name}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
    <a:prstGeom prst="{preset}"><a:avLst/></a:prstGeom>
    <a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>
  </p:spPr>
</p:sp>'''


def _cxn(id_: int, name: str, x: int, y: int, cx: int, cy: int) -> str:
    return f'''<p:cxnSp>
  <p:nvCxnSpPr><p:cNvPr id="{id_}" name="{name}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
    <a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>
    <a:ln w="12700"><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>
  </p:spPr>
</p:cxnSp>'''


def _grp(id_: int, name: str, x: int, y: int, cx: int, cy: int,
         children: str) -> str:
    return f'''<p:grpSp>
  <p:nvGrpSpPr><p:cNvPr id="{id_}" name="{name}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
  <p:grpSpPr>
    <a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>
      <a:chOff x="{x}" y="{y}"/><a:chExt cx="{cx}" cy="{cy}"/></a:xfrm>
  </p:grpSpPr>
  {children}
</p:grpSp>'''


def _write_pptx(name: str, slide_body: str):
    pptx_path = UNSEEN_DIR / f'{name}.pptx'
    slide_xml = SLIDE_HEADER + slide_body + SLIDE_FOOTER
    with zipfile.ZipFile(pptx_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', CONTENT_TYPES)
        zf.writestr('_rels/.rels', RELS)
        zf.writestr('ppt/presentation.xml', PRESENTATION)
        zf.writestr('ppt/_rels/presentation.xml.rels', PPT_RELS)
        zf.writestr('ppt/slides/slide1.xml', slide_xml)


# ---------------------------------------------------------------------------
#  Unseen slides
# ---------------------------------------------------------------------------

def gen_u01_pyramid_4():
    """4 trapezoids stacked vertically, widening from top to bottom.
    Tests: tapering width progression, vertical linear."""
    shapes = []
    widths = [1500000, 2500000, 3500000, 4500000]
    for i, w in enumerate(widths):
        x = 6096000 - w // 2  # center on slide
        y = 800000 + i * 1400000
        shapes.append(_sp(i + 2, f'Trapezoid {i+1}', x, y, w, 1200000,
                          preset='trapezoid'))
    _write_pptx('u01_pyramid_4', '\n'.join(shapes))


def gen_u02_chevron_6():
    """6 chevrons in a horizontal row — classic process flow.
    Tests: pentagon shapes, horizontal linear, tight spacing."""
    shapes = []
    w, h = 1600000, 1200000
    gap = 200000
    start_x = 500000
    for i in range(6):
        x = start_x + i * (w + gap)
        shapes.append(_sp(i + 2, f'Chevron {i+1}', x, 2800000, w, h,
                          preset='chevron'))
    _write_pptx('u02_chevron_6', '\n'.join(shapes))


def gen_u03_mixed_shapes_linear():
    """5 shapes of DIFFERENT presets but same size, horizontal linear.
    Tests: structural fingerprint similarity handles mixed presets."""
    presets = ['rect', 'ellipse', 'roundRect', 'diamond', 'hexagon']
    shapes = []
    for i, pr in enumerate(presets):
        x = 600000 + i * 2200000
        shapes.append(_sp(i + 2, f'Shape {i+1}', x, 2800000, 1800000, 1200000,
                          preset=pr))
    _write_pptx('u03_mixed_shapes_linear', '\n'.join(shapes))


def gen_u04_radial_8_with_center():
    """8 circles arranged radially around a center circle.
    Tests: radial detection with center hub, more stages than stress test."""
    import math
    shapes = []
    cx, cy = 6096000, 3429000  # slide center
    radius = 2200000
    r_shape = 500000
    # Center hub
    shapes.append(_sp(2, 'Center', cx - 400000, cy - 400000, 800000, 800000,
                      preset='ellipse', fill='FF6B6B'))
    for i in range(8):
        angle = 2 * math.pi * i / 8
        sx = int(cx + radius * math.cos(angle) - r_shape // 2)
        sy = int(cy + radius * math.sin(angle) - r_shape // 2)
        shapes.append(_sp(i + 3, f'Node {i+1}', sx, sy, r_shape, r_shape,
                          preset='ellipse'))
    _write_pptx('u04_radial_8_with_center', '\n'.join(shapes))


def gen_u05_staircase():
    """5 rectangles forming a staircase pattern (diagonal with steps).
    Tests: diagonal progression detection."""
    shapes = []
    for i in range(5):
        x = 800000 + i * 2000000
        y = 5000000 - i * 1000000
        shapes.append(_sp(i + 2, f'Step {i+1}', x, y, 1500000, 800000))
    _write_pptx('u05_staircase', '\n'.join(shapes))


def gen_u06_two_rows():
    """8 rectangles in 2 rows of 4 — a clear grid.
    Tests: 2-row grid detection, even distribution."""
    shapes = []
    idx = 2
    for row in range(2):
        for col in range(4):
            x = 600000 + col * 2800000
            y = 1500000 + row * 2400000
            shapes.append(_sp(idx, f'Cell {idx-1}', x, y, 2200000, 1800000))
            idx += 1
    _write_pptx('u06_two_rows', '\n'.join(shapes))


def gen_u07_groups_as_stages():
    """3 group elements, each containing 2 shapes — tests group flattening.
    The groups should be detected as stages."""
    shapes = []
    idx = 2
    for i in range(3):
        gx = 800000 + i * 3600000
        gy = 2000000
        # Each group has a rectangle and an oval
        rect = _sp(idx, f'Rect {i+1}', gx, gy, 2800000, 2000000, fill='4472C4')
        idx += 1
        oval = _sp(idx, f'Icon {i+1}', gx + 1100000, gy + 200000,
                   600000, 600000, preset='ellipse', fill='FFFFFF')
        idx += 1
        shapes.append(_grp(idx, f'Group {i+1}', gx, gy, 2800000, 2000000,
                           rect + oval))
        idx += 1
    _write_pptx('u07_groups_as_stages', '\n'.join(shapes))


def gen_u08_connectors_bent():
    """4 rectangles with 3 cxnSp connectors between them.
    Tests: connector detection with actual cxnSp elements."""
    shapes = []
    for i in range(4):
        x = 800000 + i * 2800000
        shapes.append(_sp(i + 2, f'Box {i+1}', x, 2800000, 2000000, 1200000))
    # Add connectors between adjacent boxes
    for i in range(3):
        x1 = 800000 + i * 2800000 + 2000000  # right edge of box i
        x2 = 800000 + (i + 1) * 2800000  # left edge of box i+1
        cx = x2 - x1
        shapes.append(_cxn(i + 6, f'Connector {i+1}', x1, 3400000, cx, 0))
    _write_pptx('u08_connectors_bent', '\n'.join(shapes))


def gen_u09_varied_sizes_grid():
    """6 rectangles in a 2x3 grid but with varied sizes.
    Tests: grid detection with non-uniform element sizes."""
    shapes = []
    idx = 2
    sizes = [
        (2000000, 1500000), (1800000, 1300000), (2200000, 1600000),
        (1900000, 1400000), (2100000, 1500000), (1700000, 1200000),
    ]
    for row in range(2):
        for col in range(3):
            i = row * 3 + col
            w, h = sizes[i]
            x = 600000 + col * 3600000 + (3000000 - w) // 2  # center in cell
            y = 1200000 + row * 2800000 + (2200000 - h) // 2
            shapes.append(_sp(idx, f'Item {idx-1}', x, y, w, h))
            idx += 1
    _write_pptx('u09_varied_sizes_grid', '\n'.join(shapes))


def gen_u10_single_row_with_labels():
    """3 circles in a horizontal row, each with a text label below.
    Tests: companion detection — labels below stages."""
    shapes = []
    for i in range(3):
        cx = 1500000 + i * 3500000
        # Stage circle
        shapes.append(_sp(i * 2 + 2, f'Circle {i+1}',
                          cx, 2000000, 1200000, 1200000,
                          preset='ellipse'))
        # Label below
        shapes.append(_sp(i * 2 + 3, f'Label {i+1}',
                          cx + 100000, 3400000, 1000000, 400000,
                          fill='FFFFFF'))
    _write_pptx('u10_single_row_with_labels', '\n'.join(shapes))


def gen_u11_funnel_3():
    """3 trapezoids stacked and tapering — funnel pattern.
    Tests: vertical linear with consistent tapering."""
    shapes = []
    widths = [4000000, 2800000, 1600000]
    for i, w in enumerate(widths):
        x = 6096000 - w // 2
        y = 1000000 + i * 1600000
        shapes.append(_sp(i + 2, f'Funnel {i+1}', x, y, w, 1200000,
                          preset='trapezoid'))
    _write_pptx('u11_funnel_3', '\n'.join(shapes))


def gen_u12_venn_3():
    """3 overlapping circles — Venn diagram pattern.
    Tests: radial-like detection with overlapping shapes."""
    import math
    shapes = []
    cx, cy = 6096000, 3429000
    radius = 800000
    r_shape = 1600000
    for i in range(3):
        angle = 2 * math.pi * i / 3 - math.pi / 2  # start from top
        sx = int(cx + radius * math.cos(angle) - r_shape // 2)
        sy = int(cy + radius * math.sin(angle) - r_shape // 2)
        shapes.append(_sp(i + 2, f'Circle {i+1}', sx, sy, r_shape, r_shape,
                          preset='ellipse'))
    _write_pptx('u12_venn_3', '\n'.join(shapes))


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def main():
    UNSEEN_DIR.mkdir(parents=True, exist_ok=True)

    generators = [
        gen_u01_pyramid_4,
        gen_u02_chevron_6,
        gen_u03_mixed_shapes_linear,
        gen_u04_radial_8_with_center,
        gen_u05_staircase,
        gen_u06_two_rows,
        gen_u07_groups_as_stages,
        gen_u08_connectors_bent,
        gen_u09_varied_sizes_grid,
        gen_u10_single_row_with_labels,
        gen_u11_funnel_3,
        gen_u12_venn_3,
    ]

    print(f'Generating {len(generators)} unseen test slides...')
    for gen_fn in generators:
        name = gen_fn.__name__.replace('gen_', '')
        gen_fn()
        print(f'  {name}')

    print(f'\nAll slides written to {UNSEEN_DIR}')


if __name__ == '__main__':
    main()
