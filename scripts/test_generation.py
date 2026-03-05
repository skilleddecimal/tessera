"""
Test PPTX Generation Script

Generates a complex multi-slide PPTX to test the generation system:
- Slide 1: Funnel (5 stages)
- Slide 2: Process Flow (4 steps)
- Slide 3: Timeline (6 milestones)
- Slide 4: Comparison (2 columns)
- Slide 5: Stats/KPIs (4 metrics)

Run: python test_generation.py
Output: test_output.pptx
"""

import os
import sys
from datetime import datetime
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR


def hex_to_rgb(hex_color: str) -> RGBColor:
    """Convert hex color to RGBColor."""
    hex_color = hex_color.lstrip('#')
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return RGBColor(r, g, b)


def add_title(slide, text: str, x=0.5, y=0.3, w=12.33, h=0.8, font_size=32, bold=True, color="#2C3E50"):
    """Add a title text box to the slide."""
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(font_size)
    p.font.bold = bold
    p.font.color.rgb = hex_to_rgb(color)
    p.alignment = PP_ALIGN.CENTER
    return shape


def interpolate_colors(color1: str, color2: str, count: int) -> list:
    """Interpolate colors between two hex colors."""
    c1 = tuple(int(color1.lstrip('#')[i:i+2], 16) for i in (0, 2, 4))
    c2 = tuple(int(color2.lstrip('#')[i:i+2], 16) for i in (0, 2, 4))

    colors = []
    for i in range(count):
        t = i / max(count - 1, 1)
        r = int(c1[0] + (c2[0] - c1[0]) * t)
        g = int(c1[1] + (c2[1] - c1[1]) * t)
        b = int(c1[2] + (c2[2] - c1[2]) * t)
        colors.append(f"#{r:02X}{g:02X}{b:02X}")
    return colors


# ═══════════════════════════════════════════════════════════════════════════════
# Slide 1: Funnel Diagram
# ═══════════════════════════════════════════════════════════════════════════════

def create_funnel_slide(prs):
    """Create a 5-stage funnel diagram."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank layout

    add_title(slide, "Sales Funnel - Q1 2026")

    stages = [
        ("Awareness", "10,000 visitors"),
        ("Interest", "5,000 leads"),
        ("Consideration", "2,000 qualified"),
        ("Intent", "800 opportunities"),
        ("Purchase", "320 customers"),
    ]

    # Color progression from blue to green
    colors = interpolate_colors("#3498DB", "#27AE60", len(stages))

    # Funnel parameters
    start_y = 1.3
    stage_height = 1.0
    spacing = 0.15
    center_x = 6.667  # Center of slide

    # Width progression (widening from top to bottom for trapezoid effect)
    widths = [8.0, 6.5, 5.0, 3.5, 2.0]

    for i, (label, value) in enumerate(stages):
        y = start_y + i * (stage_height + spacing)
        width = widths[i]
        x = center_x - width / 2

        # Create trapezoid shape (using chevron as approximation)
        shape = slide.shapes.add_shape(
            MSO_SHAPE.CHEVRON,
            Inches(x), Inches(y),
            Inches(width), Inches(stage_height)
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = hex_to_rgb(colors[i])
        shape.line.fill.background()

        # Add text
        tf = shape.text_frame
        tf.word_wrap = True
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER

        # Stage label
        p = tf.paragraphs[0]
        p.text = label
        p.font.size = Pt(16)
        p.font.bold = True
        p.font.color.rgb = RGBColor(255, 255, 255)

        # Value on second line
        p2 = tf.add_paragraph()
        p2.text = value
        p2.font.size = Pt(12)
        p2.font.color.rgb = RGBColor(255, 255, 255)
        p2.alignment = PP_ALIGN.CENTER

    print("  Slide 1: Funnel diagram created")
    return slide


# ═══════════════════════════════════════════════════════════════════════════════
# Slide 2: Process Flow
# ═══════════════════════════════════════════════════════════════════════════════

def create_process_slide(prs):
    """Create a 4-step horizontal process flow."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    add_title(slide, "Customer Onboarding Process")

    steps = [
        ("Sign Up", "Create account and verify email"),
        ("Profile Setup", "Complete profile information"),
        ("Training", "Interactive product tour"),
        ("Go Live", "Start using the platform"),
    ]

    colors = ["#E74C3C", "#F39C12", "#3498DB", "#27AE60"]

    # Process parameters
    start_x = 1.0
    y = 3.0
    step_width = 2.5
    step_height = 2.0
    spacing = 0.5
    arrow_width = 0.4

    for i, (label, desc) in enumerate(steps):
        x = start_x + i * (step_width + spacing + arrow_width)

        # Step rectangle with rounded corners
        shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(x), Inches(y),
            Inches(step_width), Inches(step_height)
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = hex_to_rgb(colors[i])
        shape.line.fill.background()

        # Add step number
        tf = shape.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = f"Step {i+1}"
        p.font.size = Pt(11)
        p.font.color.rgb = RGBColor(255, 255, 255)
        p.alignment = PP_ALIGN.CENTER

        # Add label
        p2 = tf.add_paragraph()
        p2.text = label
        p2.font.size = Pt(14)
        p2.font.bold = True
        p2.font.color.rgb = RGBColor(255, 255, 255)
        p2.alignment = PP_ALIGN.CENTER

        # Add description
        p3 = tf.add_paragraph()
        p3.text = desc
        p3.font.size = Pt(10)
        p3.font.color.rgb = RGBColor(255, 255, 255)
        p3.alignment = PP_ALIGN.CENTER

        # Add arrow connector (except after last step)
        if i < len(steps) - 1:
            arrow_x = x + step_width + 0.05
            arrow = slide.shapes.add_shape(
                MSO_SHAPE.RIGHT_ARROW,
                Inches(arrow_x), Inches(y + step_height/2 - 0.2),
                Inches(arrow_width), Inches(0.4)
            )
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = hex_to_rgb("#7F8C8D")
            arrow.line.fill.background()

    print("  Slide 2: Process flow created")
    return slide


# ═══════════════════════════════════════════════════════════════════════════════
# Slide 3: Timeline
# ═══════════════════════════════════════════════════════════════════════════════

def create_timeline_slide(prs):
    """Create a 6-milestone timeline."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    add_title(slide, "Product Roadmap 2026")

    milestones = [
        ("Q1", "Beta Launch", "#3498DB"),
        ("Q2", "Mobile App", "#9B59B6"),
        ("Q3", "Enterprise", "#E74C3C"),
        ("Q4", "AI Features", "#27AE60"),
        ("2027", "Global Scale", "#F39C12"),
        ("Future", "Platform 2.0", "#1ABC9C"),
    ]

    # Timeline axis
    axis_y = 4.0
    axis_start = 0.8
    axis_end = 12.5
    axis_width = axis_end - axis_start

    # Draw horizontal line
    line = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(axis_start), Inches(axis_y),
        Inches(axis_width), Inches(0.08)
    )
    line.fill.solid()
    line.fill.fore_color.rgb = hex_to_rgb("#2C3E50")
    line.line.fill.background()

    # Add milestones
    milestone_spacing = axis_width / (len(milestones) - 1)

    for i, (date, label, color) in enumerate(milestones):
        x = axis_start + i * milestone_spacing

        # Milestone marker (circle)
        marker = slide.shapes.add_shape(
            MSO_SHAPE.OVAL,
            Inches(x - 0.15), Inches(axis_y - 0.11),
            Inches(0.3), Inches(0.3)
        )
        marker.fill.solid()
        marker.fill.fore_color.rgb = hex_to_rgb(color)
        marker.line.fill.background()

        # Alternate above/below
        if i % 2 == 0:
            # Above the line
            label_y = axis_y - 1.8
            date_y = axis_y - 0.5
        else:
            # Below the line
            label_y = axis_y + 0.5
            date_y = axis_y + 1.2

        # Label card
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(x - 0.8), Inches(label_y),
            Inches(1.6), Inches(0.8)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = hex_to_rgb(color)
        card.line.fill.background()

        tf = card.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = label
        p.font.size = Pt(11)
        p.font.bold = True
        p.font.color.rgb = RGBColor(255, 255, 255)
        p.alignment = PP_ALIGN.CENTER

        # Date label
        date_box = slide.shapes.add_textbox(
            Inches(x - 0.5), Inches(date_y),
            Inches(1.0), Inches(0.4)
        )
        dtf = date_box.text_frame
        dp = dtf.paragraphs[0]
        dp.text = date
        dp.font.size = Pt(12)
        dp.font.bold = True
        dp.font.color.rgb = hex_to_rgb("#2C3E50")
        dp.alignment = PP_ALIGN.CENTER

    print("  Slide 3: Timeline created")
    return slide


# ═══════════════════════════════════════════════════════════════════════════════
# Slide 4: Comparison
# ═══════════════════════════════════════════════════════════════════════════════

def create_comparison_slide(prs):
    """Create a 2-column comparison."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    add_title(slide, "Basic vs Premium Plans")

    # Column parameters
    col_width = 5.5
    col_height = 4.5
    left_x = 0.8
    right_x = 7.0
    y = 1.5

    columns = [
        {
            "title": "Basic Plan",
            "color": "#3498DB",
            "items": [
                "5 Users Included",
                "10 GB Storage",
                "Email Support",
                "Basic Analytics",
            ],
            "price": "$29/mo"
        },
        {
            "title": "Premium Plan",
            "color": "#27AE60",
            "items": [
                "Unlimited Users",
                "500 GB Storage",
                "24/7 Priority Support",
                "Advanced Analytics + AI",
            ],
            "price": "$99/mo"
        }
    ]

    for i, col in enumerate(columns):
        x = left_x if i == 0 else right_x

        # Column card
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(x), Inches(y),
            Inches(col_width), Inches(col_height)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = hex_to_rgb(col["color"])
        card.line.fill.background()

        # Title
        title_box = slide.shapes.add_textbox(
            Inches(x + 0.2), Inches(y + 0.2),
            Inches(col_width - 0.4), Inches(0.6)
        )
        ttf = title_box.text_frame
        tp = ttf.paragraphs[0]
        tp.text = col["title"]
        tp.font.size = Pt(20)
        tp.font.bold = True
        tp.font.color.rgb = RGBColor(255, 255, 255)
        tp.alignment = PP_ALIGN.CENTER

        # Price
        price_box = slide.shapes.add_textbox(
            Inches(x + 0.2), Inches(y + 0.8),
            Inches(col_width - 0.4), Inches(0.5)
        )
        ptf = price_box.text_frame
        pp = ptf.paragraphs[0]
        pp.text = col["price"]
        pp.font.size = Pt(28)
        pp.font.bold = True
        pp.font.color.rgb = RGBColor(255, 255, 255)
        pp.alignment = PP_ALIGN.CENTER

        # Items
        item_y = y + 1.5
        for item in col["items"]:
            item_box = slide.shapes.add_textbox(
                Inches(x + 0.4), Inches(item_y),
                Inches(col_width - 0.8), Inches(0.5)
            )
            itf = item_box.text_frame
            ip = itf.paragraphs[0]
            ip.text = f"✓  {item}"
            ip.font.size = Pt(14)
            ip.font.color.rgb = RGBColor(255, 255, 255)
            item_y += 0.6

    # VS divider
    vs_box = slide.shapes.add_shape(
        MSO_SHAPE.OVAL,
        Inches(6.167), Inches(3.5),
        Inches(1.0), Inches(1.0)
    )
    vs_box.fill.solid()
    vs_box.fill.fore_color.rgb = hex_to_rgb("#E74C3C")
    vs_box.line.fill.background()

    vs_tf = vs_box.text_frame
    vs_tf.paragraphs[0].text = "VS"
    vs_tf.paragraphs[0].font.size = Pt(18)
    vs_tf.paragraphs[0].font.bold = True
    vs_tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
    vs_tf.paragraphs[0].alignment = PP_ALIGN.CENTER

    print("  Slide 4: Comparison created")
    return slide


# ═══════════════════════════════════════════════════════════════════════════════
# Slide 5: Stats/KPIs
# ═══════════════════════════════════════════════════════════════════════════════

def create_stats_slide(prs):
    """Create a 4-metric KPI dashboard."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    add_title(slide, "Key Performance Metrics")

    stats = [
        {"value": "98.5%", "label": "Uptime", "color": "#27AE60", "trend": "+2.1%"},
        {"value": "2.4M", "label": "Active Users", "color": "#3498DB", "trend": "+15.3%"},
        {"value": "$1.2M", "label": "Monthly Revenue", "color": "#9B59B6", "trend": "+8.7%"},
        {"value": "4.8", "label": "Customer Rating", "color": "#F39C12", "trend": "+0.3"},
    ]

    # Grid layout (2x2)
    card_width = 5.5
    card_height = 2.2
    start_x = 0.8
    start_y = 1.5
    spacing_x = 0.5
    spacing_y = 0.4

    for i, stat in enumerate(stats):
        col = i % 2
        row = i // 2

        x = start_x + col * (card_width + spacing_x)
        y = start_y + row * (card_height + spacing_y)

        # Stat card
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(x), Inches(y),
            Inches(card_width), Inches(card_height)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = hex_to_rgb(stat["color"])
        card.line.fill.background()

        # Large value
        value_box = slide.shapes.add_textbox(
            Inches(x + 0.3), Inches(y + 0.3),
            Inches(card_width - 0.6), Inches(1.0)
        )
        vtf = value_box.text_frame
        vp = vtf.paragraphs[0]
        vp.text = stat["value"]
        vp.font.size = Pt(44)
        vp.font.bold = True
        vp.font.color.rgb = RGBColor(255, 255, 255)
        vp.alignment = PP_ALIGN.CENTER

        # Label
        label_box = slide.shapes.add_textbox(
            Inches(x + 0.3), Inches(y + 1.3),
            Inches(card_width - 0.6), Inches(0.4)
        )
        ltf = label_box.text_frame
        lp = ltf.paragraphs[0]
        lp.text = stat["label"]
        lp.font.size = Pt(16)
        lp.font.color.rgb = RGBColor(255, 255, 255)
        lp.alignment = PP_ALIGN.CENTER

        # Trend indicator
        trend_box = slide.shapes.add_textbox(
            Inches(x + 0.3), Inches(y + 1.7),
            Inches(card_width - 0.6), Inches(0.3)
        )
        ttf = trend_box.text_frame
        tp = ttf.paragraphs[0]
        tp.text = f"↑ {stat['trend']}"
        tp.font.size = Pt(12)
        tp.font.color.rgb = RGBColor(200, 255, 200)
        tp.alignment = PP_ALIGN.CENTER

    print("  Slide 5: Stats dashboard created")
    return slide


# ═══════════════════════════════════════════════════════════════════════════════
# Main Generation Function
# ═══════════════════════════════════════════════════════════════════════════════

def generate_test_pptx(output_path: str = None):
    """Generate a comprehensive test PPTX with 5 slides."""

    if output_path is None:
        output_dir = Path(__file__).parent.parent / "learning" / "outputs"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"test_output_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pptx"

    print(f"\n{'='*60}")
    print("PPTX Generation Test")
    print(f"{'='*60}")
    print(f"Output: {output_path}")
    print(f"{'='*60}\n")

    # Create presentation (widescreen 16:9)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    print("Generating slides:")

    # Create all slides
    create_funnel_slide(prs)
    create_process_slide(prs)
    create_timeline_slide(prs)
    create_comparison_slide(prs)
    create_stats_slide(prs)

    # Save
    prs.save(str(output_path))

    print(f"\n{'='*60}")
    print(f"SUCCESS: Generated {output_path}")
    print(f"Slides: 5")
    print(f"{'='*60}\n")

    return str(output_path)


if __name__ == "__main__":
    # Allow custom output path via command line
    output_path = sys.argv[1] if len(sys.argv) > 1 else None
    generate_test_pptx(output_path)
