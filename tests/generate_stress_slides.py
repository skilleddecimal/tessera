"""Generate synthetic PPTX slides for stress-testing the detection pipeline.

Creates slides across multiple layout patterns, companion configurations,
and fringe cases. Each slide is a known-answer test: we know exactly how
many stages, what pattern, what companions, etc.

NO infographic type names in this code per Rule 11.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple

from pptx import Presentation
from pptx.util import Inches, Emu, Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor

# Slide dimensions in EMU
SLIDE_W = 12192000  # 13.33 inches
SLIDE_H = 6858000   # 7.5 inches

OUT_DIR = Path(__file__).parent.parent / 'tests' / 'stress_slides'


@dataclass
class ExpectedResult:
    """What the detection should find."""
    stage_count: int
    pattern: str  # linear, radial, grid, freeform
    companion_count: int = 0
    connector_count: int = 0
    fixed_count: int = 0
    notes: str = ""


def _add_shape(slide, left, top, width, height, shape_type=MSO_SHAPE.RECTANGLE,
               fill_color=None, text=None, text_color=None, name=None):
    """Add a shape to the slide."""
    shape = slide.shapes.add_shape(shape_type, left, top, width, height)
    if fill_color:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*fill_color)
    else:
        shape.fill.background()
    shape.line.fill.background()
    if text:
        tf = shape.text_frame
        tf.text = text
        if text_color:
            for para in tf.paragraphs:
                for run in para.runs:
                    run.font.color.rgb = RGBColor(*text_color)
                    run.font.size = Pt(10)
    if name:
        shape.name = name
    return shape


def _add_oval(slide, cx, cy, radius, fill_color=None, text=None, name=None):
    """Add a circle centered at (cx, cy)."""
    return _add_shape(slide, cx - radius, cy - radius, radius * 2, radius * 2,
                      MSO_SHAPE.OVAL, fill_color, text, name=name)


def _add_connector(slide, x1, y1, x2, y2):
    """Add a line connector."""
    connector = slide.shapes.add_connector(
        1,  # straight connector
        x1, y1, x2, y2)
    return connector


# ============================================================================
#  SLIDE GENERATORS
# ============================================================================

def gen_horizontal_equal(prs: Presentation) -> ExpectedResult:
    """3 equal-sized rectangles in a horizontal line."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C)]
    w, h = Emu(2000000), Emu(1500000)
    gap = Emu(500000)
    start_x = Emu(1500000)
    y = Emu(2500000)
    for i in range(3):
        x = start_x + i * (w + gap)
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"Stage {i+1}")
    return ExpectedResult(stage_count=3, pattern="linear",
                          notes="3 equal horizontal rectangles — simplest case")


def gen_horizontal_5_with_arrows(prs: Presentation) -> ExpectedResult:
    """5 stages with arrow connectors between them."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12)]
    w, h = Emu(1600000), Emu(1200000)
    gap = Emu(400000)
    start_x = Emu(800000)
    y = Emu(2800000)
    for i in range(5):
        x = start_x + i * (w + gap)
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"{i+1}")
    # Arrows between stages
    for i in range(4):
        x1 = start_x + (i + 1) * (w + gap) - gap // 2
        _add_shape(slide, x1 - Emu(150000), y + h // 2 - Emu(100000),
                   Emu(300000), Emu(200000),
                   MSO_SHAPE.RIGHT_ARROW, fill_color=(0x95, 0xA5, 0xA6))
    # Title
    _add_shape(slide, Emu(800000), Emu(500000), Emu(5000000), Emu(600000),
               text="Process Flow Title", name="Title")
    return ExpectedResult(stage_count=5, pattern="linear",
                          companion_count=0, connector_count=4, fixed_count=1,
                          notes="5 horizontal stages + 4 arrow connectors + title")


def gen_vertical_tapering(prs: Presentation) -> ExpectedResult:
    """4 rectangles tapering from wide to narrow (top to bottom)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C), (0x9B, 0x59, 0xB6)]
    h = Emu(1000000)
    gap = Emu(300000)
    center_x = SLIDE_W // 2
    for i in range(4):
        w = Emu(4000000 - i * 800000)
        x = center_x - w // 2
        y = Emu(800000) + i * (h + gap)
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"Level {i+1}")
    return ExpectedResult(stage_count=4, pattern="linear",
                          notes="4 vertical tapering rectangles — tests size progression")


def gen_vertical_with_side_descriptions(prs: Presentation) -> ExpectedResult:
    """3 stages on left with description boxes on right — like f2."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C)]
    stage_w, stage_h = Emu(1500000), Emu(1200000)
    desc_w, desc_h = Emu(3500000), Emu(1000000)
    gap_y = Emu(400000)
    stage_x = Emu(1000000)
    desc_x = Emu(4000000)
    for i in range(3):
        y = Emu(1000000) + i * (stage_h + gap_y)
        _add_shape(slide, stage_x, y, stage_w, stage_h,
                   MSO_SHAPE.OVAL, fill_color=colors[i], text=f"{i+1}")
        _add_shape(slide, desc_x, y + Emu(100000), desc_w, desc_h,
                   MSO_SHAPE.ROUNDED_RECTANGLE, fill_color=colors[i],
                   text=f"Description for stage {i+1}")
    # Title
    _add_shape(slide, Emu(1000000), Emu(200000), Emu(5000000), Emu(500000),
               text="Title Goes Here", name="Title")
    return ExpectedResult(stage_count=3, pattern="linear",
                          companion_count=3, fixed_count=1,
                          notes="3 stages + 3 remote description boxes — tests Offset Coherence")


def gen_radial_6(prs: Presentation) -> ExpectedResult:
    """6 circles arranged in a ring."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12), (0x1A, 0xBC, 0x9C)]
    cx, cy = SLIDE_W // 2, SLIDE_H // 2
    radius = Emu(2200000)
    stage_r = Emu(500000)
    for i in range(6):
        angle = 2 * math.pi * i / 6 - math.pi / 2
        sx = cx + int(radius * math.cos(angle))
        sy = cy + int(radius * math.sin(angle))
        _add_oval(slide, sx, sy, stage_r, fill_color=colors[i], text=f"{i+1}")
    # Center element
    _add_oval(slide, cx, cy, Emu(600000), fill_color=(0x2C, 0x3E, 0x50), text="Center")
    return ExpectedResult(stage_count=6, pattern="radial",
                          fixed_count=1,
                          notes="6 circles in ring + center element")


def gen_radial_4_with_labels(prs: Presentation) -> ExpectedResult:
    """4 circles in a ring, each with a label box below."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB),
              (0x2E, 0xCC, 0x71), (0x9B, 0x59, 0xB6)]
    cx, cy = SLIDE_W // 2, SLIDE_H // 2
    radius = Emu(2000000)
    stage_r = Emu(500000)
    label_w, label_h = Emu(1200000), Emu(400000)
    for i in range(4):
        angle = 2 * math.pi * i / 4 - math.pi / 2
        sx = cx + int(radius * math.cos(angle))
        sy = cy + int(radius * math.sin(angle))
        _add_oval(slide, sx, sy, stage_r, fill_color=colors[i], text=f"S{i+1}")
        # Label offset consistently below each circle
        _add_shape(slide, sx - label_w // 2, sy + stage_r + Emu(100000),
                   label_w, label_h, fill_color=colors[i],
                   text=f"Label {i+1}")
    return ExpectedResult(stage_count=4, pattern="radial",
                          companion_count=4,
                          notes="4 radial stages + 4 label companions — tests radial companion anchoring")


def gen_grid_2x3(prs: Presentation) -> ExpectedResult:
    """6 rectangles in a 2-row × 3-column grid."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12), (0x1A, 0xBC, 0x9C)]
    w, h = Emu(2500000), Emu(1800000)
    gap_x, gap_y = Emu(400000), Emu(400000)
    start_x = Emu(1300000)
    start_y = Emu(1000000)
    idx = 0
    for row in range(2):
        for col in range(3):
            x = start_x + col * (w + gap_x)
            y = start_y + row * (h + gap_y)
            _add_shape(slide, x, y, w, h, fill_color=colors[idx], text=f"{idx+1}")
            idx += 1
    return ExpectedResult(stage_count=6, pattern="grid",
                          notes="2×3 grid — tests grid pattern detection")


def gen_grid_3x3_with_icons(prs: Presentation) -> ExpectedResult:
    """9 rectangles in 3×3 grid, each with a small icon circle inside."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    w, h = Emu(2200000), Emu(1400000)
    gap = Emu(300000)
    start_x = Emu(600000)
    start_y = Emu(600000)
    idx = 0
    for row in range(3):
        for col in range(3):
            x = start_x + col * (w + gap)
            y = start_y + row * (h + gap)
            c = ((0x34 + idx * 30) % 256, (0x98 - idx * 20) % 256, (0xDB - idx * 15) % 256)
            _add_shape(slide, x, y, w, h, fill_color=c, text=f"Item {idx+1}")
            # Small icon circle inside
            icon_r = Emu(200000)
            _add_oval(slide, x + Emu(200000), y + Emu(200000), icon_r,
                      fill_color=(255, 255, 255))
            idx += 1
    return ExpectedResult(stage_count=9, pattern="grid",
                          companion_count=9,
                          notes="3×3 grid + 9 icon companions — tests grid + companion anchoring")


# ============================================================================
#  FRINGE / EDGE CASES
# ============================================================================

def gen_ornament_paradox(prs: Presentation) -> ExpectedResult:
    """3 large irregular stages + 3 small identical indicator dots.
    The dots form a stronger pattern than the stages.
    Tests Visual Mass — stages should win despite weaker structural similarity.
    """
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C)]
    # Large stages with DIFFERENT shapes (pentagon, hexagon, oval)
    shapes = [MSO_SHAPE.PENTAGON, MSO_SHAPE.HEXAGON, MSO_SHAPE.OVAL]
    widths = [Emu(2500000), Emu(2200000), Emu(2800000)]
    y = Emu(1500000)
    h = Emu(2500000)
    x_pos = Emu(500000)
    for i in range(3):
        _add_shape(slide, x_pos, y, widths[i], h,
                   shapes[i], fill_color=colors[i], text=f"Stage {i+1}")
        # Small identical indicator dot above each stage
        dot_x = x_pos + widths[i] // 2 - Emu(150000)
        _add_oval(slide, dot_x + Emu(150000), Emu(800000), Emu(150000),
                  fill_color=(0x95, 0xA5, 0xA6))
        x_pos += widths[i] + Emu(400000)
    return ExpectedResult(stage_count=3, pattern="linear",
                          companion_count=3,
                          notes="ORNAMENT PARADOX: 3 different-shape stages + 3 identical dots. "
                                "Dots form stronger pattern but stages are the real answer.")


def gen_overlapping_3d(prs: Presentation) -> ExpectedResult:
    """4 stages each built from 2 overlapping shapes (front + shadow)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C), (0x9B, 0x59, 0xB6)]
    w, h = Emu(1800000), Emu(1400000)
    gap = Emu(500000)
    start_x = Emu(800000)
    y = Emu(2500000)
    shadow_offset = Emu(100000)
    for i in range(4):
        x = start_x + i * (w + gap)
        # Shadow (darker, offset)
        dark = tuple(max(0, c - 60) for c in colors[i])
        _add_shape(slide, x + shadow_offset, y + shadow_offset, w, h,
                   MSO_SHAPE.ROUNDED_RECTANGLE, fill_color=dark)
        # Front face
        _add_shape(slide, x, y, w, h,
                   MSO_SHAPE.ROUNDED_RECTANGLE, fill_color=colors[i], text=f"{i+1}")
    return ExpectedResult(stage_count=4, pattern="linear",
                          notes="COMPOSITE 3D: 4 stages × 2 overlapping shapes = 8 total. "
                                "Tests IoU composite clustering.")


def gen_2_stages_minimal(prs: Presentation) -> ExpectedResult:
    """Minimum viable: just 2 rectangles."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_shape(slide, Emu(2000000), Emu(2500000), Emu(3000000), Emu(2000000),
               fill_color=(0x34, 0x98, 0xDB), text="A")
    _add_shape(slide, Emu(7000000), Emu(2500000), Emu(3000000), Emu(2000000),
               fill_color=(0x2E, 0xCC, 0x71), text="B")
    return ExpectedResult(stage_count=2, pattern="linear",
                          notes="MINIMAL: just 2 elements — boundary case for pattern detection")


def gen_single_stage(prs: Presentation) -> ExpectedResult:
    """Single element — should detect 0 stages (can't have a pattern with 1)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_shape(slide, Emu(3000000), Emu(2000000), Emu(5000000), Emu(3000000),
               fill_color=(0x34, 0x98, 0xDB), text="Solo")
    return ExpectedResult(stage_count=0, pattern="none",
                          fixed_count=1,
                          notes="SINGLE ELEMENT: no pattern possible, everything is fixed")


def gen_many_stages_crowded(prs: Presentation) -> ExpectedResult:
    """12 small rectangles in a horizontal line — crowded."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    w = Emu(800000)
    h = Emu(1500000)
    gap = Emu(100000)
    start_x = Emu(300000)
    y = Emu(2500000)
    for i in range(12):
        x = start_x + i * (w + gap)
        c = ((0x34 + i * 20) % 256, (0x98 + i * 10) % 256, (0xDB - i * 15) % 256)
        _add_shape(slide, x, y, w, h, fill_color=c, text=f"{i+1}")
    return ExpectedResult(stage_count=12, pattern="linear",
                          notes="CROWDED: 12 stages in tight horizontal line")


def gen_diagonal_layout(prs: Presentation) -> ExpectedResult:
    """5 stages arranged diagonally (top-left to bottom-right)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12)]
    w, h = Emu(1500000), Emu(1000000)
    for i in range(5):
        x = Emu(500000) + i * Emu(2200000)
        y = Emu(500000) + i * Emu(1200000)
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"{i+1}")
    return ExpectedResult(stage_count=5, pattern="linear",
                          notes="DIAGONAL: 5 stages on a diagonal — tests non-axis-aligned linear")


def gen_mixed_sizes_no_pattern(prs: Presentation) -> ExpectedResult:
    """5 rectangles with random sizes and positions — no clear pattern."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    # Deliberately irregular
    specs = [
        (Emu(500000), Emu(500000), Emu(2000000), Emu(1500000)),
        (Emu(8000000), Emu(300000), Emu(1500000), Emu(1000000)),
        (Emu(3000000), Emu(4000000), Emu(3000000), Emu(2000000)),
        (Emu(7500000), Emu(4500000), Emu(1800000), Emu(1200000)),
        (Emu(1000000), Emu(2500000), Emu(1200000), Emu(800000)),
    ]
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12)]
    for i, (x, y, w, h) in enumerate(specs):
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"{i+1}")
    return ExpectedResult(stage_count=0, pattern="freeform",
                          notes="SCATTERED: 5 random positions/sizes — should score low on all patterns")


def gen_nested_groups(prs: Presentation) -> ExpectedResult:
    """3 stages, each is a group of (rectangle + circle + text).
    Tests Rule 1 group transform composition.
    """
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C)]
    w, h = Emu(2500000), Emu(2000000)
    gap = Emu(400000)
    start_x = Emu(1000000)
    y = Emu(2000000)
    for i in range(3):
        x = start_x + i * (w + gap)
        # Background rect
        _add_shape(slide, x, y, w, h, fill_color=colors[i])
        # Icon circle inside
        _add_oval(slide, x + w // 2, y + Emu(400000), Emu(300000),
                  fill_color=(255, 255, 255))
        # Text below icon
        _add_shape(slide, x + Emu(200000), y + Emu(900000),
                   w - Emu(400000), Emu(800000),
                   text=f"Stage {i+1}", text_color=(255, 255, 255))
    return ExpectedResult(stage_count=3, pattern="linear",
                          companion_count=6,
                          notes="3 stages each with icon + text — tests multi-component companion detection")


def gen_alternating_sizes(prs: Presentation) -> ExpectedResult:
    """6 stages alternating large/small — tests interleave pattern."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    y = Emu(2000000)
    x = Emu(400000)
    for i in range(6):
        if i % 2 == 0:
            w, h = Emu(1500000), Emu(2500000)
            color = (0x34, 0x98, 0xDB)
        else:
            w, h = Emu(800000), Emu(1500000)
            color = (0x95, 0xA5, 0xA6)
        _add_shape(slide, x, y + (Emu(2500000) - h) // 2, w, h,
                   fill_color=color, text=f"{i+1}")
        x += w + Emu(200000)
    return ExpectedResult(stage_count=6, pattern="linear",
                          notes="ALTERNATING: large/small interleave — tests size class detection")


def gen_reverse_numbered(prs: Presentation) -> ExpectedResult:
    """4 stages numbered 4,3,2,1 left-to-right — tests ordering."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x9B, 0x59, 0xB6), (0x2E, 0xCC, 0x71), (0x34, 0x98, 0xDB)]
    w, h = Emu(2000000), Emu(1500000)
    gap = Emu(500000)
    start_x = Emu(1000000)
    y = Emu(2500000)
    numbers = [4, 3, 2, 1]  # reverse order
    for i in range(4):
        x = start_x + i * (w + gap)
        _add_shape(slide, x, y, w, h, fill_color=colors[i], text=f"Step {numbers[i]}")
    return ExpectedResult(stage_count=4, pattern="linear",
                          notes="REVERSE ORDER: numbered 4→1 left-to-right — tests text-based ordering")


def gen_donut_indicators_with_large_stages(prs: Presentation) -> ExpectedResult:
    """Like f2: small identical donuts + large different background shapes.
    The donuts form a stronger pattern. Tests Visual Mass.
    """
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71), (0xE7, 0x4C, 0x3C)]
    # Large background shapes (custom-ish, different sizes)
    bg_widths = [Emu(4000000), Emu(3500000), Emu(3000000)]
    bg_h = Emu(1500000)
    y_start = Emu(800000)
    gap = Emu(300000)
    center_x = Emu(5000000)

    for i in range(3):
        y = y_start + i * (bg_h + gap)
        # Large background shape (the real stage)
        w = bg_widths[i]
        _add_shape(slide, center_x - w // 2, y, w, bg_h,
                   MSO_SHAPE.ROUNDED_RECTANGLE, fill_color=colors[i],
                   text=f"Content {i+1}")
        # Small identical donut indicator
        _add_oval(slide, Emu(1500000), y + bg_h // 2, Emu(200000),
                  fill_color=(0x95, 0xA5, 0xA6))
        # Description box to the right
        _add_shape(slide, Emu(8000000), y + Emu(200000),
                   Emu(3000000), Emu(1000000),
                   fill_color=colors[i], text=f"Description {i+1}")
    # Title
    _add_shape(slide, Emu(1000000), Emu(200000), Emu(5000000), Emu(400000),
               text="Title Here")
    return ExpectedResult(stage_count=3, pattern="linear",
                          companion_count=6, fixed_count=1,
                          notes="F2-LIKE: tapering stages + identical indicator dots + remote descriptions. "
                                "Tests Visual Mass + Offset Coherence together.")


def gen_all_same_shapes_no_stage(prs: Presentation) -> ExpectedResult:
    """8 identical small rectangles scattered — could be decorative grid, not stages."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    w, h = Emu(500000), Emu(500000)
    positions = [
        (Emu(1000000), Emu(1000000)), (Emu(3000000), Emu(1000000)),
        (Emu(5000000), Emu(1000000)), (Emu(7000000), Emu(1000000)),
        (Emu(1000000), Emu(3000000)), (Emu(3000000), Emu(3000000)),
        (Emu(5000000), Emu(3000000)), (Emu(7000000), Emu(3000000)),
    ]
    # One big shape that's clearly "the content"
    _add_shape(slide, Emu(1000000), Emu(4500000), Emu(10000000), Emu(1500000),
               fill_color=(0x2C, 0x3E, 0x50), text="Main Content Area")
    for x, y in positions:
        _add_shape(slide, x, y, w, h, fill_color=(0x95, 0xA5, 0xA6))
    return ExpectedResult(stage_count=8, pattern="grid",
                          fixed_count=1,
                          notes="AMBIGUOUS: 8 identical small squares in grid + 1 big content area. "
                                "Tests whether system picks grid of squares vs single large content.")


def gen_concentric_rings(prs: Presentation) -> ExpectedResult:
    """3 concentric circles — tests nested/overlapping detection."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    cx, cy = SLIDE_W // 2, SLIDE_H // 2
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71)]
    radii = [Emu(2500000), Emu(1800000), Emu(1100000)]
    for i in range(3):
        _add_oval(slide, cx, cy, radii[i], fill_color=colors[i], text=f"Ring {i+1}")
    return ExpectedResult(stage_count=3, pattern="freeform",
                          notes="CONCENTRIC: 3 nested circles — tests overlap_intent=nested, "
                                "IoU-based compositing should NOT merge these")


def gen_l_shaped_layout(prs: Presentation) -> ExpectedResult:
    """5 stages in an L-shape: 3 horizontal then 2 vertical."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    colors = [(0xE7, 0x4C, 0x3C), (0x34, 0x98, 0xDB), (0x2E, 0xCC, 0x71),
              (0x9B, 0x59, 0xB6), (0xF3, 0x9C, 0x12)]
    w, h = Emu(1800000), Emu(1200000)
    gap = Emu(300000)
    # First 3: horizontal
    for i in range(3):
        x = Emu(500000) + i * (w + gap)
        _add_shape(slide, x, Emu(1000000), w, h, fill_color=colors[i], text=f"{i+1}")
    # Next 2: vertical below the rightmost
    last_x = Emu(500000) + 2 * (w + gap)
    for i in range(2):
        y = Emu(1000000) + (i + 1) * (h + gap)
        _add_shape(slide, last_x, y, w, h, fill_color=colors[3 + i], text=f"{4 + i}")
    return ExpectedResult(stage_count=5, pattern="freeform",
                          notes="L-SHAPE: 3 horizontal + 2 vertical turn — tests non-standard layouts")


# ============================================================================
#  MAIN
# ============================================================================

GENERATORS = [
    ("01_horizontal_equal", gen_horizontal_equal),
    ("02_horizontal_5_arrows", gen_horizontal_5_with_arrows),
    ("03_vertical_tapering", gen_vertical_tapering),
    ("04_vertical_side_descriptions", gen_vertical_with_side_descriptions),
    ("05_radial_6", gen_radial_6),
    ("06_radial_4_labels", gen_radial_4_with_labels),
    ("07_grid_2x3", gen_grid_2x3),
    ("08_grid_3x3_icons", gen_grid_3x3_with_icons),
    ("09_ornament_paradox", gen_ornament_paradox),
    ("10_overlapping_3d", gen_overlapping_3d),
    ("11_minimal_2", gen_2_stages_minimal),
    ("12_single_element", gen_single_stage),
    ("13_crowded_12", gen_many_stages_crowded),
    ("14_diagonal", gen_diagonal_layout),
    ("15_scattered_no_pattern", gen_mixed_sizes_no_pattern),
    ("16_nested_groups", gen_nested_groups),
    ("17_alternating_sizes", gen_alternating_sizes),
    ("18_reverse_numbered", gen_reverse_numbered),
    ("19_donut_indicators", gen_donut_indicators_with_large_stages),
    ("20_ambiguous_grid", gen_all_same_shapes_no_stage),
    ("21_concentric", gen_concentric_rings),
    ("22_l_shaped", gen_l_shaped_layout),
]


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    manifest = []
    for name, gen_fn in GENERATORS:
        prs = Presentation()
        prs.slide_width = SLIDE_W
        prs.slide_height = SLIDE_H
        expected = gen_fn(prs)

        out_path = OUT_DIR / f"{name}.pptx"
        prs.save(str(out_path))

        manifest.append({
            'name': name,
            'path': str(out_path),
            'expected': expected,
        })
        print(f"  Created {name}.pptx — {expected.notes[:80]}")

    # Write manifest
    manifest_path = OUT_DIR / 'manifest.txt'
    with open(manifest_path, 'w', encoding='utf-8') as f:
        f.write(f"{'Name':<35} {'Stages':>6} {'Pattern':<10} {'Companions':>10} {'Notes'}\n")
        f.write("=" * 120 + "\n")
        for m in manifest:
            e = m['expected']
            f.write(f"{m['name']:<35} {e.stage_count:>6} {e.pattern:<10} {e.companion_count:>10} {e.notes}\n")

    print(f"\n{len(manifest)} slides generated in {OUT_DIR}")
    print(f"Manifest: {manifest_path}")
    return manifest


if __name__ == '__main__':
    main()
