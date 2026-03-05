#!/usr/bin/env python3
"""Inspect shapes in a PPTX file."""

import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pptx import Presentation
from pptx.util import Inches

def inspect_pptx(pptx_path):
    prs = Presentation(pptx_path)
    print(f'File: {pptx_path}')
    print(f'Slides: {len(prs.slides)}')

    for i, slide in enumerate(prs.slides):
        print(f'\nSlide {i+1}: {len(slide.shapes)} shapes')
        for j, shape in enumerate(slide.shapes):
            x = shape.left / 914400 if shape.left else 0
            y = shape.top / 914400 if shape.top else 0
            w = shape.width / 914400 if shape.width else 0
            h = shape.height / 914400 if shape.height else 0

            shape_type = shape.shape_type.name if hasattr(shape.shape_type, 'name') else str(shape.shape_type)

            text = ''
            if shape.has_text_frame:
                text = shape.text_frame.text[:30].replace('\n', ' ')

            print(f'  {j}: {shape_type} at ({x:.2f}, {y:.2f}), size=({w:.2f} x {h:.2f})')
            if text:
                print(f'      text: "{text}"')

if __name__ == '__main__':
    pptx_path = sys.argv[1] if len(sys.argv) > 1 else '../learning/outputs/generated_6stage_v2.pptx'
    inspect_pptx(pptx_path)
