"""Test vision vs geometry detection accuracy across multiple PPTX files.

Runs each slide through two detection paths:
  1. Vision-only (genome-enriched) — what vision says
  2. Geometry-only (rules engine, no vision) — what the 9 strategies say

Pre-renders all slides per file to avoid repeated LibreOffice calls.

Usage:
    python scripts/test_vision_accuracy.py "D:/path/to/file1.pptx" "D:/path/to/file2.pptx"
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import glob
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pptx import Presentation
from detect.flatten import flatten_elements, extract_theme_color_map
from detect.candidates import generate_candidates
from detect.scoring import score_and_select
from detect.roles import classify_roles
from detect.report import build_report

_SOFFICE = r'C:\Program Files\LibreOffice\program\soffice.exe'


def render_all_slides(pptx_path: str, n_slides: int) -> Dict[int, bytes]:
    """Render all slides from a PPTX to individual PNG images.

    Creates a temporary single-slide PPTX for each slide, then renders
    it with LibreOffice. This guarantees each slide gets its own correct
    image without needing poppler/pdf2image.

    Returns dict mapping 0-based slide index to PNG bytes.
    """
    images = {}
    pptx_abs = str(Path(pptx_path).resolve())

    for slide_idx in range(n_slides):
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                # Create a single-slide PPTX for this slide
                single_pptx = _extract_single_slide(pptx_abs, slide_idx, tmp_dir)
                if single_pptx is None:
                    continue

                # Kill any stale soffice before rendering
                subprocess.run(['taskkill', '/F', '/IM', 'soffice.bin'],
                               capture_output=True, timeout=5)

                # Render with LibreOffice
                subprocess.run([
                    _SOFFICE, '--headless',
                    '--convert-to', 'png',
                    '--outdir', tmp_dir,
                    single_pptx,
                ], check=True, capture_output=True, timeout=60)

                png_path = os.path.join(
                    tmp_dir, Path(single_pptx).stem + '.png')
                if os.path.exists(png_path):
                    with open(png_path, 'rb') as f:
                        images[slide_idx] = f.read()

        except Exception as e:
            print(f"    Slide {slide_idx + 1} render failed: {e}")

    return images


def _extract_single_slide(pptx_path: str, slide_idx: int,
                          tmp_dir: str) -> Optional[str]:
    """Create a temporary PPTX containing only one slide."""
    try:
        from pptx import Presentation as Prs
        prs = Prs(pptx_path)
        slides = list(prs.slides)
        if slide_idx >= len(slides):
            return None

        # Delete all slides except the target one.
        # python-pptx doesn't have a delete_slide API, so we manipulate
        # the underlying XML relationship list.
        slide_id_list = prs.slides._sldIdLst
        rIds_to_remove = []
        for i, sldId in enumerate(slide_id_list):
            if i != slide_idx:
                rIds_to_remove.append(sldId.get(
                    '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'))

        for sldId in list(slide_id_list):
            rId = sldId.get(
                '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
            if rId in rIds_to_remove:
                slide_id_list.remove(sldId)

        out_path = os.path.join(tmp_dir, f'slide_{slide_idx}.pptx')
        prs.save(out_path)
        return out_path
    except Exception as e:
        print(f"    Extract slide {slide_idx + 1} failed: {e}")
        return None


def run_geometry_only(sp_tree, slide_w, slide_h, pptx_path=None):
    """Run detection using ONLY the 9 geometric strategies (no vision)."""
    theme_map = None
    if pptx_path:
        theme_map = extract_theme_color_map(str(pptx_path))
    elements = flatten_elements(sp_tree, slide_w, slide_h, theme_map)

    if len(elements) < 2:
        return {
            'stage_count': 0, 'pattern_type': 'none', 'confidence': 0.0,
            'winning_strategy': 'none', 'n_candidates': 0,
            'n_elements': len(elements), 'stages': [],
            'companions': 0, 'connectors': 0, 'fixed': 0,
        }

    candidates = generate_candidates(elements)
    if not candidates:
        return {
            'stage_count': 0, 'pattern_type': 'none', 'confidence': 0.0,
            'winning_strategy': 'none', 'n_candidates': 0,
            'n_elements': len(elements), 'stages': [],
            'companions': 0, 'connectors': 0, 'fixed': 0,
        }

    best, alternatives = score_and_select(candidates, elements, slide_w, slide_h)
    if best is None:
        return {
            'stage_count': 0, 'pattern_type': 'none', 'confidence': 0.0,
            'winning_strategy': 'none', 'n_candidates': len(candidates),
            'n_elements': len(elements), 'stages': [],
            'companions': 0, 'connectors': 0, 'fixed': 0,
        }

    stages, companions, connectors, fixed = classify_roles(
        elements, best, slide_w, slide_h)
    result = build_report(
        stages, companions, connectors, fixed,
        best, alternatives, elements, slide_w, slide_h)

    return {
        'stage_count': len(result.stages),
        'pattern_type': result.pattern_type,
        'confidence': result.confidence,
        'winning_strategy': best.similarity_type,
        'n_candidates': len(candidates),
        'n_elements': len(elements),
        'stages': [[el.index for el in stage] for stage in result.stages],
        'companions': len(result.companions),
        'connectors': len(result.connectors),
        'fixed': len(result.fixed),
    }


def run_vision_only(sp_tree, slide_w, slide_h, slide, image_bytes, pptx_path=None):
    """Run genome-enriched vision analysis with pre-rendered image."""
    from detect.genome import build_genome_for_slide
    from detect.vision import analyze_slide_with_genome

    theme_map = extract_theme_color_map(str(pptx_path)) if pptx_path else None
    elements, genome_text, smartart_extra = build_genome_for_slide(
        sp_tree, slide_w, slide_h, slide, theme_map)

    if image_bytes is None:
        return {
            'stage_count': 0, 'pattern_type': 'render_failed',
            'confidence': 0, 'patterns': [],
            'n_elements': len(elements) + len(smartart_extra),
            'element_roles': {}, 'error': 'No slide image available',
        }

    try:
        vision_result, provider = analyze_slide_with_genome(
            image_bytes, genome_text)
    except Exception as exc:
        return {
            'stage_count': 0, 'pattern_type': 'vision_failed',
            'confidence': 0, 'patterns': [],
            'n_elements': len(elements) + len(smartart_extra),
            'element_roles': {}, 'error': str(exc),
        }

    patterns = vision_result.get('patterns', [])
    total_stages = 0
    pattern_details = []
    for pat in patterns:
        sc = pat.get('stage_count', 0)
        total_stages += sc
        stages_info = []
        for s in pat.get('stages', []):
            stages_info.append({
                'stage_n': s.get('stage_n'),
                'element_indices': s.get('element_indices', []),
                'label': s.get('label', ''),
            })
        pattern_details.append({
            'name': pat.get('name', '?'),
            'type': pat.get('type', '?'),
            'stage_count': sc,
            'nested_inside': pat.get('nested_inside', 'top-level'),
            'stages': stages_info,
        })

    element_roles = vision_result.get('element_roles', {})
    role_counts = {'stage': 0, 'companion': 0, 'connector': 0, 'fixed': 0}
    for idx_str, role_info in element_roles.items():
        role = role_info.get('role', 'unknown')
        if role in role_counts:
            role_counts[role] += 1

    return {
        'stage_count': total_stages,
        'pattern_type': patterns[0].get('type', '?') if patterns else 'none',
        'confidence': vision_result.get('confidence', 0),
        'patterns': pattern_details,
        'n_elements': len(elements) + len(smartart_extra),
        'element_roles': role_counts,
        'creator_intent': vision_result.get('creator_intent', ''),
        'slide_message': vision_result.get('slide_message', ''),
        'provider': provider,
    }


def print_comparison_table(results: List[dict]):
    """Print a summary comparison table across all slides."""
    print(f"\n{'=' * 110}")
    print(f"  COMPARISON TABLE")
    print(f"{'=' * 110}")

    header = (f"{'File':<30s} {'Slide':>5s} │ {'Elems':>5s} │ "
              f"{'Geo':>3s} {'Geo Strategy':<18s} │ "
              f"{'Vis':>3s} {'Vis Pattern':<20s} {'VConf':>5s} │ "
              f"{'Match':>5s}")
    print(header)
    print(f"{'─' * 110}")

    agree = 0
    disagree = 0
    vision_errors = 0

    for r in results:
        geo_stages = r['geo']['stage_count']
        vis_stages = r['vis']['stage_count']
        vis_error = 'error' in r['vis']
        vis_conf = r['vis'].get('confidence', 0)

        if vis_error:
            match_str = 'ERR'
            vision_errors += 1
        elif geo_stages == vis_stages:
            match_str = 'YES'
            agree += 1
        else:
            match_str = 'NO'
            disagree += 1

        line = (
            f"{r['file']:<30s} {r['slide']:>5d} │ "
            f"{r['geo'].get('n_elements', '?'):>5} │ "
            f"{geo_stages:>3d} {r['geo'].get('winning_strategy', '?'):<18s} │ "
            f"{vis_stages:>3d} {r['vis'].get('pattern_type', '?'):<20s} {vis_conf:>5} │ "
            f"{match_str:>5s}"
        )
        print(line)

    total = agree + disagree + vision_errors
    print(f"{'─' * 110}")
    print(f"\n  Total slides: {total}")
    if total > 0:
        print(f"  Stage count agreement: {agree}/{total} ({agree/total*100:.0f}%)")
        print(f"  Stage count disagreement: {disagree}/{total} ({disagree/total*100:.0f}%)")
        print(f"  Vision errors: {vision_errors}/{total}")

    # Detail section for disagreements
    disagreements = [r for r in results if 'error' not in r['vis']
                     and r['geo']['stage_count'] != r['vis']['stage_count']]
    if disagreements:
        print(f"\n{'=' * 110}")
        print(f"  DISAGREEMENT DETAILS (you judge which is correct)")
        print(f"{'=' * 110}")
        for r in disagreements:
            print(f"\n  {r['file']} — Slide {r['slide']}")
            vis = r['vis']
            geo = r['geo']
            print(f"    Vision says: {vis['stage_count']} stages, "
                  f"pattern={vis.get('pattern_type', '?')}, "
                  f"conf={vis.get('confidence', '?')}")
            if vis.get('creator_intent'):
                print(f"    Vision intent: {vis['creator_intent'][:120]}")
            if vis.get('patterns'):
                for p in vis['patterns']:
                    print(f"      Pattern: {p['name']} ({p['type']}) — "
                          f"{p['stage_count']} stages, "
                          f"nested={p['nested_inside']}")
                    for s in p.get('stages', []):
                        print(f"        Stage {s['stage_n']}: "
                              f"elements={s['element_indices']} "
                              f"label={s['label']!r}")
            print(f"    Geometry says: {geo['stage_count']} stages, "
                  f"strategy={geo['winning_strategy']}, "
                  f"pattern={geo['pattern_type']}")


def main():
    pptx_paths = []
    for arg in sys.argv[1:]:
        expanded = glob.glob(arg)
        if expanded:
            pptx_paths.extend(expanded)
        elif os.path.isfile(arg):
            pptx_paths.append(arg)
        else:
            print(f"WARNING: Not found: {arg}")

    if not pptx_paths:
        print("Usage: python scripts/test_vision_accuracy.py <pptx_files...>")
        sys.exit(1)

    print(f"Testing {len(pptx_paths)} files...")
    all_results = []

    for pptx_path in pptx_paths:
        stem = Path(pptx_path).stem
        print(f"\n{'=' * 70}")
        print(f"  FILE: {stem}")
        print(f"{'=' * 70}")

        try:
            prs = Presentation(pptx_path)
        except Exception as exc:
            print(f"  FAILED to open: {exc}")
            continue

        slide_w, slide_h = prs.slide_width, prs.slide_height
        n_slides = len(prs.slides)
        print(f"  {n_slides} slides, size={slide_w}x{slide_h}")

        # Pre-render all slides once
        print(f"  Rendering slides...", end='', flush=True)
        slide_images = render_all_slides(pptx_path, n_slides)
        print(f" got {len(slide_images)} images")

        # Kill any leftover LibreOffice processes
        try:
            subprocess.run(['taskkill', '/F', '/IM', 'soffice.bin'],
                           capture_output=True, timeout=5)
        except Exception:
            pass

        for slide_idx, slide in enumerate(prs.slides):
            slide_num = slide_idx + 1
            sp_tree = slide.shapes._spTree
            image_bytes = slide_images.get(slide_idx)

            print(f"\n  Slide {slide_num}:")
            print(f"  {'─' * 60}")

            # 1. Geometry only (instant)
            print(f"    Geometry...", end='', flush=True)
            try:
                geo = run_geometry_only(sp_tree, slide_w, slide_h, pptx_path)
                print(f" {geo['stage_count']} stages ({geo['winning_strategy']})")
            except Exception as exc:
                print(f" ERROR: {exc}")
                geo = {'stage_count': 0, 'winning_strategy': 'error',
                       'n_elements': 0, 'pattern_type': 'error'}

            # 2. Vision (API call, using pre-rendered image)
            print(f"    Vision...", end='', flush=True)
            try:
                vis = run_vision_only(
                    sp_tree, slide_w, slide_h, slide, image_bytes, pptx_path)
                if 'error' in vis:
                    print(f" ERROR: {vis['error']}")
                else:
                    print(f" {vis['stage_count']} stages "
                          f"({vis['pattern_type']}, conf={vis.get('confidence', '?')})")
            except Exception as exc:
                print(f" ERROR: {exc}")
                vis = {'stage_count': 0, 'pattern_type': 'error',
                       'confidence': 0, 'error': str(exc)}

            all_results.append({
                'file': stem,
                'slide': slide_num,
                'geo': geo,
                'vis': vis,
            })

    if all_results:
        print_comparison_table(all_results)


if __name__ == '__main__':
    main()
