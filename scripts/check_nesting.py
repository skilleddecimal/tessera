#!/usr/bin/env python3
"""Quick script to check nesting alignment in funnel outputs."""

import sys
sys.path.insert(0, 'scripts')
from pptx import Presentation

def check_nesting(pptx_path):
    prs = Presentation(pptx_path)
    slide = prs.slides[0]

    # Collect groups with significant width (funnel stages, not callouts)
    groups = []
    for shape in slide.shapes:
        if hasattr(shape, 'shapes'):  # It's a group
            w = shape.width / 914400
            h = shape.height / 914400
            # Filter: main funnel stages are > 2.5 inches wide
            if w >= 2.5:
                x = shape.left / 914400
                y = shape.top / 914400
                groups.append({'x': x, 'y': y, 'w': w, 'h': h, 'name': shape.name})

    # Sort by Y position (top to bottom)
    groups.sort(key=lambda g: g['y'])

    filename = pptx_path.split('/')[-1].split('\\')[-1]
    print(f'Found {len(groups)} main funnel stages in {filename}')
    for i, g in enumerate(groups):
        print(f'  Stage {i+1}: outer_w={g["w"]:.2f}" (y={g["y"]:.2f})')

    print('')
    print('Nesting check (widths should decrease smoothly):')
    all_good = True
    for i in range(len(groups) - 1):
        w1 = groups[i]['w']
        w2 = groups[i+1]['w']
        diff = w1 - w2
        if diff < 0.2:  # Must decrease by at least 0.2"
            status = 'MISMATCH'
            all_good = False
        else:
            status = 'OK'
        print(f'  Stage {i+1} ({w1:.2f}) -> Stage {i+2} ({w2:.2f}) | decrease={diff:.2f}" {status}')

    return all_good

if __name__ == '__main__':
    results = []
    for path in ['output/hollow_funnel_3stage_v13.pptx', 'output/hollow_funnel_4stage_v13.pptx', 'output/hollow_funnel_5stage_v13.pptx']:
        print('')
        print('='*60)
        results.append(check_nesting(path))

    print('')
    print('='*60)
    print('SUMMARY:')
    labels = ['3-stage', '4-stage', '5-stage']
    for i, (label, result) in enumerate(zip(labels, results)):
        status = 'PASS' if result else 'FAIL'
        print(f'  {label}: {status}')
