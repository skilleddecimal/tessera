#!/usr/bin/env python3
"""Quick script to check if callout colors match stage colors in funnel outputs."""

import sys
sys.path.insert(0, 'scripts')
from pptx import Presentation
from lxml import etree

def check_callout_colors(pptx_path):
    """Check that callout elements use stage-appropriate colors."""
    print(f"\n{'='*60}")
    print(f"Checking callout colors in: {pptx_path}")
    print('='*60)

    prs = Presentation(pptx_path)
    slide = prs.slides[0]

    ns = {
        'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
        'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
    }

    # Collect shape colors (stage fills) and callout colors
    stage_colors = set()
    callout_groups = []

    for shape in slide.shapes:
        name = getattr(shape, 'name', '')
        y = shape.top / 914400  # Y position in inches

        # Check if it's a funnel stage group (main shapes)
        if hasattr(shape, 'shapes'):  # It's a group
            w = shape.width / 914400
            if w >= 2.5:  # Main funnel stage
                # Extract all fill colors from this group
                xml = shape._element
                solid_fills = xml.findall('.//a:solidFill/a:srgbClr', ns)
                for srgb in solid_fills:
                    color = srgb.get('val', '').upper()
                    if color and color not in ('000000', 'FFFFFF'):
                        stage_colors.add(color)
                print(f"Stage at y={y:.2f}: {name}, colors={[s.get('val') for s in solid_fills][:3]}")
                continue

            # Small groups are likely callouts
            if w < 2.0:
                xml = shape._element
                group_colors = {'shape': [], 'text': []}

                # Check shape fills (circles)
                for solid_fill in xml.findall('.//p:spPr/a:solidFill/a:srgbClr', ns):
                    color = solid_fill.get('val', '').upper()
                    if color and color not in ('000000', 'FFFFFF'):
                        group_colors['shape'].append(color)

                # Check text colors
                for rPr in xml.findall('.//a:rPr/a:solidFill/a:srgbClr', ns):
                    color = rPr.get('val', '').upper()
                    if color and color not in ('000000', 'FFFFFF'):
                        group_colors['text'].append(color)

                if group_colors['shape'] or group_colors['text']:
                    callout_groups.append((y, name, group_colors))

    print(f"\nAll stage colors detected: {sorted(stage_colors)}")

    # Sort callouts by Y position (top to bottom, matching stage order)
    callout_groups.sort(key=lambda x: x[0])

    print(f"\nCallout groups by position ({len(callout_groups)}):")
    for y, name, colors in callout_groups:
        shape_ok = all(c in stage_colors for c in colors['shape'])
        text_ok = all(c in stage_colors for c in colors['text'])
        status = "OK" if (shape_ok and text_ok) else "MISMATCH"
        print(f"  y={y:.2f} '{name}': shapes={colors['shape']}, text={colors['text']} [{status}]")

    # Summary
    all_callout_colors = []
    for _, _, colors in callout_groups:
        all_callout_colors.extend(colors['shape'])
        all_callout_colors.extend(colors['text'])

    matched = sum(1 for c in all_callout_colors if c in stage_colors)
    total = len(all_callout_colors)
    print(f"\nSummary: {matched}/{total} callout colors match stage colors")

    return matched == total if total > 0 else True

if __name__ == '__main__':
    paths = sys.argv[1:] if len(sys.argv) > 1 else ['output/themed_callout_test.pptx']
    for path in paths:
        try:
            check_callout_colors(path)
        except Exception as e:
            print(f"Error checking {path}: {e}")
