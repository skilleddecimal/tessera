"""Test genome-enriched detection vs fused detection.

Usage:
    python scripts/test_genome_detection.py <pptx_path> [output_dir]
    python scripts/test_genome_detection.py D:\\Infotrain\\Upload\\t1.pptx

Runs both detect_slide_genome() and detect_slide_fused() on the given file,
compares results, and generates comparison SVGs.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

# Bootstrap: add project root to path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from detect import detect_slide_genome, detect_slide_fused
from detect.render_svg import render_rich_svg
from detect.vision import pptx_slide_to_image


def _open_pptx(pptx_path: str, slide_num: int = 1):
    """Open PPTX and return (sp_tree, slide_w, slide_h, slide)."""
    from pptx import Presentation
    prs = Presentation(pptx_path)
    slide = prs.slides[slide_num - 1]
    sp_tree = slide._element.find(
        '{http://schemas.openxmlformats.org/presentationml/2006/main}cSld/'
        '{http://schemas.openxmlformats.org/presentationml/2006/main}spTree')
    return sp_tree, prs.slide_width, prs.slide_height, slide


def _summarize_result(enriched, label: str) -> Dict[str, Any]:
    """Summarize an EnrichedDetectionResult for comparison."""
    det = enriched.detection
    return {
        'label': label,
        'stage_count': len(det.stages),
        'companion_count': len(det.companions),
        'connector_count': len(det.connectors),
        'fixed_count': len(det.fixed),
        'pattern_type': det.pattern_type,
        'confidence': round(det.confidence, 3),
        'adjusted_confidence': round(enriched.adjusted_confidence, 3),
        'stage_order': enriched.stage_order,
        'nested_patterns': len(getattr(det, 'nested_patterns', []) or []),
        'element_coverage': (
            len(set(
                el.index for stage in det.stages for el in stage
            ) | set(
                c.element.index for c in det.companions
            ) | set(
                c.element.index for c in det.connectors
            ) | set(
                el.index for el in det.fixed
            )) / max(len(det.all_elements), 1)
        ),
        'total_elements': len(det.all_elements),
        'agreements': enriched.agreements,
        'disagreements': enriched.disagreements,
    }


def run_comparison(pptx_path: str, output_dir: Optional[str] = None):
    """Run genome vs fused detection and generate comparison."""
    pptx_path = str(Path(pptx_path).resolve())
    stem = Path(pptx_path).stem
    out_dir = Path(output_dir) if output_dir else Path('.')

    print(f'{"=" * 60}')
    print(f'Testing: {stem}')
    print(f'{"=" * 60}')

    # Open PPTX
    sp_tree, slide_w, slide_h, slide = _open_pptx(pptx_path)
    print(f'Slide: {slide_w}x{slide_h} EMU')

    # Get slide image for SVG rendering
    image_bytes = None
    try:
        image_bytes = pptx_slide_to_image(pptx_path, 0)
    except Exception as exc:
        print(f'Image render failed: {exc}')

    # --- Run genome detection ---
    print('\n--- Genome Detection ---')
    t0 = time.time()
    try:
        genome_result = detect_slide_genome(
            sp_tree, slide_w, slide_h,
            pptx_path=Path(pptx_path), slide_num=1, slide=slide)
        genome_time = time.time() - t0
        genome_summary = _summarize_result(genome_result, 'genome')
        print(f'  Time: {genome_time:.1f}s')
        print(f'  Stages: {genome_summary["stage_count"]}')
        print(f'  Pattern: {genome_summary["pattern_type"]}')
        print(f'  Confidence: {genome_summary["adjusted_confidence"]:.0%}')
        print(f'  Coverage: {genome_summary["element_coverage"]:.0%}')
        print(f'  Nested patterns: {genome_summary["nested_patterns"]}')
        if genome_summary['agreements']:
            print(f'  Agreements:')
            for a in genome_summary['agreements']:
                print(f'    + {a}')
        if genome_summary['disagreements']:
            print(f'  Disagreements:')
            for d in genome_summary['disagreements']:
                print(f'    - {d}')
    except Exception as exc:
        print(f'  FAILED: {exc}')
        import traceback
        traceback.print_exc()
        genome_result = None
        genome_summary = None
        genome_time = time.time() - t0

    # --- Run fused detection ---
    print('\n--- Fused Detection ---')
    t0 = time.time()
    try:
        fused_result = detect_slide_fused(
            sp_tree, slide_w, slide_h,
            pptx_path=Path(pptx_path), slide_num=1)
        fused_time = time.time() - t0
        fused_summary = _summarize_result(fused_result, 'fused')
        print(f'  Time: {fused_time:.1f}s')
        print(f'  Stages: {fused_summary["stage_count"]}')
        print(f'  Pattern: {fused_summary["pattern_type"]}')
        print(f'  Confidence: {fused_summary["adjusted_confidence"]:.0%}')
        print(f'  Coverage: {fused_summary["element_coverage"]:.0%}')
    except Exception as exc:
        print(f'  FAILED: {exc}')
        import traceback
        traceback.print_exc()
        fused_result = None
        fused_summary = None
        fused_time = time.time() - t0

    # --- Comparison ---
    print(f'\n--- Comparison ---')
    if genome_summary and fused_summary:
        print(f'  {"Metric":<25} {"Genome":>10} {"Fused":>10}')
        print(f'  {"-" * 45}')
        print(f'  {"Stages":<25} {genome_summary["stage_count"]:>10} '
              f'{fused_summary["stage_count"]:>10}')
        print(f'  {"Pattern":<25} {genome_summary["pattern_type"]:>10} '
              f'{fused_summary["pattern_type"]:>10}')
        print(f'  {"Confidence":<25} {genome_summary["adjusted_confidence"]:>10.0%} '
              f'{fused_summary["adjusted_confidence"]:>10.0%}')
        print(f'  {"Coverage":<25} {genome_summary["element_coverage"]:>10.0%} '
              f'{fused_summary["element_coverage"]:>10.0%}')
        print(f'  {"Nested patterns":<25} {genome_summary["nested_patterns"]:>10} '
              f'{"-":>10}')
        print(f'  {"Time (s)":<25} {genome_time:>10.1f} {fused_time:>10.1f}')

    # --- Generate SVGs ---
    if genome_result:
        svg = render_rich_svg(
            genome_result.detection, slide_w, slide_h,
            slide_image_bytes=image_bytes)
        svg_path = out_dir / f'{stem}_genome_detect.svg'
        svg_path.write_text(svg, encoding='utf-8')
        print(f'\n  Genome SVG: {svg_path}')

    if fused_result:
        svg = render_rich_svg(
            fused_result.detection, slide_w, slide_h,
            slide_image_bytes=image_bytes)
        svg_path = out_dir / f'{stem}_fused_detect.svg'
        svg_path.write_text(svg, encoding='utf-8')
        print(f'  Fused SVG:  {svg_path}')

    # --- Save results JSON ---
    results = {
        'file': stem,
        'genome': genome_summary,
        'fused': fused_summary,
        'genome_time': round(genome_time, 2),
        'fused_time': round(fused_time, 2) if fused_summary else None,
    }
    json_path = out_dir / f'{stem}_comparison.json'
    json_path.write_text(
        json.dumps(results, indent=2, default=str), encoding='utf-8')
    print(f'  Results:    {json_path}')

    print()
    return results


def main():
    if len(sys.argv) < 2:
        print('Usage: python scripts/test_genome_detection.py <pptx_path>... [--output-dir DIR]')
        sys.exit(1)

    args = sys.argv[1:]
    output_dir = None
    pptx_paths = []

    i = 0
    while i < len(args):
        if args[i] == '--output-dir' and i + 1 < len(args):
            output_dir = args[i + 1]
            i += 2
        else:
            pptx_paths.append(args[i])
            i += 1

    for pptx_path in pptx_paths:
        if not Path(pptx_path).exists():
            print(f'File not found: {pptx_path}')
            continue
        run_comparison(pptx_path, output_dir)


if __name__ == '__main__':
    main()
