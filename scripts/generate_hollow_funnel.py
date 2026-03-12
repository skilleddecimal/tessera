#!/usr/bin/env python3
"""
Generate a hollow funnel PPTX by copying shapes from the source template.

This is a simplified generator that:
1. Opens the source template (data/uploadfunnel.pptx)
2. Copies all shapes to a new presentation
3. Optionally updates labels/values
"""

import sys
from pathlib import Path
from copy import deepcopy
from pptx import Presentation
from pptx.util import Inches, Pt
from lxml import etree


def copy_slide(source_prs, target_prs, slide_index=0):
    """Copy a slide from source to target presentation."""
    source_slide = source_prs.slides[slide_index]

    # Add a blank slide
    blank_layout = target_prs.slide_layouts[6]  # Blank layout
    target_slide = target_prs.slides.add_slide(blank_layout)

    # Copy each shape
    for shape in source_slide.shapes:
        # Deep copy the shape's XML element
        el = shape._element
        new_el = deepcopy(el)
        target_slide.shapes._spTree.insert_element_before(new_el, 'p:extLst')

    return target_slide


def generate_hollow_funnel(
    source_path: str = "data/uploadfunnel.pptx",
    output_path: str = "output/hollow_funnel_generated.pptx",
    stages: list = None
):
    """Generate a hollow funnel from the source template."""

    source_path = Path(source_path)
    output_path = Path(output_path)

    if not source_path.exists():
        print(f"Error: Source template not found: {source_path}")
        return False

    # Create output directory if needed
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Load source presentation
    source_prs = Presentation(str(source_path))

    # Create new presentation with same slide size
    target_prs = Presentation()
    target_prs.slide_width = source_prs.slide_width
    target_prs.slide_height = source_prs.slide_height

    # Copy the first slide
    copy_slide(source_prs, target_prs, 0)

    # Save
    target_prs.save(str(output_path))
    print(f"Generated: {output_path}")

    return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Generate hollow funnel PPTX")
    parser.add_argument("--source", default="data/uploadfunnel.pptx", help="Source template")
    parser.add_argument("--output", default="output/hollow_funnel_generated.pptx", help="Output path")
    args = parser.parse_args()

    success = generate_hollow_funnel(args.source, args.output)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
