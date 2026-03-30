"""Quick CLI: detect a PPTX slide and render rich SVG.

Usage:
    python detect_and_render.py path/to/file.pptx [--slide N] [--out path.svg]
    python detect_and_render.py path/to/file.pptx --vision  # with vision validation
    python detect_and_render.py path/to/file.pptx --fused   # fused rules+vision detection
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from lxml import etree

# Ensure project root importable
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'


def _print_enrichment_summary(enriched, result):
    """Print agreements, disagreements, role changes, and confidence."""
    if enriched.agreements:
        print('\nAGREEMENTS:')
        for a in enriched.agreements:
            print(f'  + {a}')
    if enriched.disagreements:
        print('\nDISAGREEMENTS:')
        for d in enriched.disagreements:
            print(f'  - {d}')
    if enriched.role_changes:
        print('\nROLE CHANGES:')
        for rc in enriched.role_changes:
            print(f'  {rc["element_desc"]}: {rc["from_role"]} -> {rc["to_role"]}')
            print(f'    Reason: {rc["reason"]}')
    print(f'\nConfidence: {result.confidence:.2f} -> {enriched.adjusted_confidence:.2f}')


def main():
    parser = argparse.ArgumentParser(description='Detect and render PPTX slide')
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=1, help='Slide number (default: 1)')
    parser.add_argument('--out', help='Output SVG path (default: <pptx_stem>_detection.svg)')
    parser.add_argument('--no-labels', action='store_true', help='Hide role labels')
    parser.add_argument('--no-anchors', action='store_true', help='Hide anchor lines')
    parser.add_argument('--vision', action='store_true',
                        help='Run vision AI validation after rules detection')
    parser.add_argument('--fused', action='store_true',
                        help='Fused detection: vision candidate competes with rules candidates')
    args = parser.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print(f'ERROR: {pptx_path} not found')
        return 1

    # Parse PPTX
    with zipfile.ZipFile(pptx_path, 'r') as zf:
        # Slide dimensions
        slide_w, slide_h = 12192000, 6858000
        if 'ppt/presentation.xml' in zf.namelist():
            pres_xml = etree.fromstring(zf.read('ppt/presentation.xml'))
            sz = pres_xml.find(f'{{{P_NS}}}sldSz')
            if sz is not None:
                slide_w = int(sz.get('cx', slide_w))
                slide_h = int(sz.get('cy', slide_h))

        # Find slide
        slide_names = sorted(
            n for n in zf.namelist()
            if n.startswith('ppt/slides/slide') and n.endswith('.xml')
        )
        if args.slide < 1 or args.slide > len(slide_names):
            print(f'ERROR: Slide {args.slide} not found (have {len(slide_names)} slides)')
            return 1

        slide_xml = etree.fromstring(zf.read(slide_names[args.slide - 1]))
        sp_tree = slide_xml.find(f'.//{{{P_NS}}}spTree')
        if sp_tree is None:
            print('ERROR: No spTree in slide')
            return 1

    # Detect
    from detect.render_svg import render_rich_svg
    from detect.report import text_report

    if args.fused:
        from detect import detect_slide_fused
        enriched = detect_slide_fused(
            sp_tree, slide_w, slide_h,
            pptx_path=pptx_path, slide_num=args.slide)
        result = enriched.detection

        # Print detection report
        print(text_report(result, slide_w, slide_h))

        # Print vision report
        from detect.vision import vision_report
        print()
        print(vision_report(enriched))

        # Summary
        _print_enrichment_summary(enriched, result)

    elif args.vision:
        from detect import detect_slide_enriched
        enriched = detect_slide_enriched(
            sp_tree, slide_w, slide_h,
            pptx_path=pptx_path, slide_num=args.slide)
        result = enriched.detection

        # Print rules report
        print(text_report(result, slide_w, slide_h))

        # Print vision report
        from detect.vision import vision_report
        print()
        print(vision_report(enriched))

        # Summary
        _print_enrichment_summary(enriched, result)

    else:
        from detect import detect_slide
        result = detect_slide(sp_tree, slide_w, slide_h)
        print(text_report(result, slide_w, slide_h))

    # Render SVG
    svg = render_rich_svg(
        result, slide_w, slide_h,
        show_labels=not args.no_labels,
        show_anchor_lines=not args.no_anchors,
    )

    out_path = Path(args.out) if args.out else pptx_path.with_suffix('.svg')
    out_path.write_text(svg, encoding='utf-8')
    print(f'\nSVG written to {out_path} ({len(svg):,} bytes)')

    return 0


if __name__ == '__main__':
    sys.exit(main())
