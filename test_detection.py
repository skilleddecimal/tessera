"""Universal detection test harness.

Validates the detection pipeline against real PPTX files. Tests are
type-agnostic — no assertions about "pyramid", "funnel", etc. Instead,
validates structural invariants that must hold for ANY correctly-detected
infographic:

1. COMPLETENESS: Every element is classified exactly once
2. COHERENCE: Stage elements form a spatial pattern (scored by pattern models)
3. COVERAGE: No element indices are lost or duplicated
4. SPATIAL CONSISTENCY: Companions are near their anchor stage
5. CONFIDENCE: The system's self-reported confidence correlates with pattern quality
6. ROUNDTRIP: Parsing → detection is deterministic (same input → same output)

Usage:
    python test_detection.py                          # all PPTX files in test dirs
    python test_detection.py path/to/file.pptx        # specific file
    python test_detection.py --svg                     # also write SVG overlays
"""

from __future__ import annotations

import math
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from lxml import etree

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from detect import detect_slide
from detect.flatten import flatten_elements, NS
from detect.report import render_svg, text_report
from detect.types import DetectionResult, ElementRecord

# PPTX is a ZIP; python-pptx or zipfile can extract slide XML
import zipfile

# Namespaces
P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


# ---------------------------------------------------------------------------
#  PPTX parsing (minimal, no python-pptx dependency)
# ---------------------------------------------------------------------------

def _parse_slide_from_pptx(pptx_path: str
                           ) -> List[Tuple[str, Any, int, int]]:
    """Extract all slides from a PPTX as (slide_name, spTree, width, height).

    Parses the raw XML — no python-pptx required. Returns one entry per
    slide that has a spTree.
    """
    slides = []
    with zipfile.ZipFile(pptx_path, 'r') as zf:
        # Get slide dimensions from presentation.xml
        slide_w, slide_h = 12192000, 6858000  # default 10x7.5 inches
        if 'ppt/presentation.xml' in zf.namelist():
            pres_xml = etree.fromstring(zf.read('ppt/presentation.xml'))
            sz = pres_xml.find(f'{{{P_NS}}}sldSz')
            if sz is not None:
                slide_w = int(sz.get('cx', slide_w))
                slide_h = int(sz.get('cy', slide_h))

        # Find all slide XML files
        slide_names = sorted(
            n for n in zf.namelist()
            if n.startswith('ppt/slides/slide') and n.endswith('.xml')
        )

        for slide_name in slide_names:
            slide_xml = etree.fromstring(zf.read(slide_name))
            sp_tree = slide_xml.find(f'.//{{{P_NS}}}spTree')
            if sp_tree is not None:
                short_name = slide_name.split('/')[-1]
                slides.append((short_name, sp_tree, slide_w, slide_h))

    return slides


# ---------------------------------------------------------------------------
#  Structural invariant checks (type-agnostic)
# ---------------------------------------------------------------------------

class TestResult:
    """Accumulates pass/fail checks for one slide."""

    def __init__(self, pptx_name: str, slide_name: str):
        self.pptx_name = pptx_name
        self.slide_name = slide_name
        self.checks: List[Tuple[str, bool, str]] = []  # (name, passed, detail)

    def check(self, name: str, passed: bool, detail: str = ''):
        self.checks.append((name, passed, detail))

    @property
    def passed(self) -> int:
        return sum(1 for _, p, _ in self.checks if p)

    @property
    def failed(self) -> int:
        return sum(1 for _, p, _ in self.checks if not p)

    @property
    def all_passed(self) -> bool:
        return self.failed == 0


def validate_detection(pptx_path: str, slide_name: str,
                       sp_tree: Any, slide_w: int, slide_h: int,
                       write_svg: bool = False) -> TestResult:
    """Run all structural invariant checks on one slide.

    Every check is type-agnostic. We don't know or care what kind of
    infographic this is. We only verify that the detection output is
    internally consistent and structurally sound.
    """
    pptx_name = Path(pptx_path).stem
    tr = TestResult(pptx_name, slide_name)

    # --- Step 1: Parse the slide independently to get ground truth ---
    all_elements = flatten_elements(sp_tree, slide_w, slide_h)
    total_count = len(all_elements)
    all_indices = set(el.index for el in all_elements)

    tr.check('flatten_nonempty',
             total_count >= 1,
             f'{total_count} elements flattened')

    if total_count < 2:
        tr.check('skip_trivial', True, 'Slide has <2 elements, skipping')
        return tr

    # --- Step 2: Run detection ---
    result = detect_slide(sp_tree, slide_w, slide_h)

    # --- CHECK 1: COMPLETENESS — every element classified exactly once ---
    classified_indices: Set[int] = set()

    # Stage elements
    for stage_els in result.stages:
        for el in stage_els:
            classified_indices.add(el.index)

    # Companions
    for comp in result.companions:
        classified_indices.add(comp.element.index)

    # Connectors
    for conn in result.connectors:
        classified_indices.add(conn.element.index)

    # Fixed
    for el in result.fixed:
        classified_indices.add(el.index)

    missing = all_indices - classified_indices
    extra = classified_indices - all_indices
    tr.check('completeness_no_missing',
             len(missing) == 0,
             f'Missing: {missing}' if missing else 'All elements classified')
    tr.check('completeness_no_extra',
             len(extra) == 0,
             f'Extra: {extra}' if extra else 'No phantom elements')

    # --- CHECK 2: NO DUPLICATES — no element in two categories ---
    stage_indices = set()
    for stage_els in result.stages:
        for el in stage_els:
            stage_indices.add(el.index)
    companion_indices = {comp.element.index for comp in result.companions}
    connector_indices = {conn.element.index for conn in result.connectors}
    fixed_indices = {el.index for el in result.fixed}

    stage_comp_overlap = stage_indices & companion_indices
    stage_conn_overlap = stage_indices & connector_indices
    stage_fixed_overlap = stage_indices & fixed_indices
    comp_conn_overlap = companion_indices & connector_indices
    comp_fixed_overlap = companion_indices & fixed_indices
    conn_fixed_overlap = connector_indices & fixed_indices

    all_overlaps = (stage_comp_overlap | stage_conn_overlap | stage_fixed_overlap |
                    comp_conn_overlap | comp_fixed_overlap | conn_fixed_overlap)
    tr.check('no_duplicate_classification',
             len(all_overlaps) == 0,
             f'Overlapping: {all_overlaps}' if all_overlaps else 'No duplicates')

    # --- CHECK 3: STAGE PATTERN QUALITY (if stages found) ---
    n_stages = len(result.stages)
    if n_stages >= 2:
        tr.check('stages_found',
                 True,
                 f'{n_stages} stages, pattern={result.pattern_type}')

        # Stages should have a non-trivial pattern score
        best_alt = result.alternatives[0] if result.alternatives else None
        if best_alt:
            tr.check('pattern_scored',
                     best_alt.pattern_score > 0,
                     f'pattern_score={best_alt.pattern_score:.3f}')

        # Stage centers should be distinct (not all on the same point)
        centers = []
        for stage_els in result.stages:
            if stage_els:
                cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
                cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
                centers.append((cx, cy))

        if len(centers) >= 2:
            min_dist = float('inf')
            max_dist = 0.0
            for i in range(len(centers)):
                for j in range(i + 1, len(centers)):
                    d = math.sqrt((centers[i][0] - centers[j][0]) ** 2 +
                                  (centers[i][1] - centers[j][1]) ** 2)
                    min_dist = min(min_dist, d)
                    max_dist = max(max_dist, d)

            # Stages shouldn't all be at the exact same position
            tr.check('stages_spatially_distinct',
                     max_dist > 0,
                     f'min_dist={min_dist:.0f} max_dist={max_dist:.0f} EMU')

            # Stage spread should be meaningful relative to slide
            slide_diag = math.sqrt(slide_w ** 2 + slide_h ** 2)
            spread_ratio = max_dist / slide_diag if slide_diag > 0 else 0
            tr.check('stages_meaningful_spread',
                     spread_ratio > 0.05,
                     f'spread={spread_ratio:.1%} of slide diagonal')

    elif n_stages == 0 and result.pattern_type == 'none':
        # No stages found — acceptable if confidence is 0
        tr.check('empty_detection_honest',
                 result.confidence == 0.0,
                 f'confidence={result.confidence:.3f}')
    else:
        tr.check('stages_found', False,
                 f'Only {n_stages} stage(s) found')

    # --- CHECK 4: COMPANION SPATIAL CONSISTENCY ---
    if result.companions and n_stages >= 2:
        # Each companion should be closer to its anchor stage than to most others
        stage_centers = []
        for stage_els in result.stages:
            if stage_els:
                cx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
                cy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
                stage_centers.append((cx, cy))

        anchor_correct = 0
        for comp in result.companions:
            ex, ey = comp.element.bbox.center_x, comp.element.bbox.center_y
            if comp.anchor_stage < len(stage_centers):
                ax, ay = stage_centers[comp.anchor_stage]
                anchor_dist = math.sqrt((ex - ax) ** 2 + (ey - ay) ** 2)

                # Count how many stages are closer
                closer = sum(
                    1 for sx, sy in stage_centers
                    if math.sqrt((ex - sx) ** 2 + (ey - sy) ** 2) < anchor_dist
                )
                if closer == 0:
                    anchor_correct += 1

        if result.companions:
            ratio = anchor_correct / len(result.companions)
            tr.check('companion_anchor_nearest',
                     ratio >= 0.5,
                     f'{anchor_correct}/{len(result.companions)} anchored to nearest stage')

    # --- CHECK 5: CONNECTOR VALIDITY ---
    for i, conn in enumerate(result.connectors):
        valid = (0 <= conn.from_stage < n_stages and
                 0 <= conn.to_stage < n_stages and
                 conn.from_stage != conn.to_stage)
        tr.check(f'connector_{i}_valid',
                 valid,
                 f'stage {conn.from_stage} -> {conn.to_stage}')

    # --- CHECK 6: CONFIDENCE HONESTY ---
    tr.check('confidence_in_range',
             0.0 <= result.confidence <= 1.0,
             f'confidence={result.confidence:.3f}')

    # If multiple alternatives with close scores, confidence should be lower
    if len(result.alternatives) >= 2:
        top = result.alternatives[0].combined_score
        second = result.alternatives[1].combined_score
        if top > 0:
            gap_ratio = (top - second) / top
            # If gap is tiny, confidence shouldn't be very high
            if gap_ratio < 0.1:
                tr.check('confidence_reflects_ambiguity',
                         result.confidence < 0.8,
                         f'gap_ratio={gap_ratio:.3f}, confidence={result.confidence:.3f}')
            else:
                tr.check('confidence_reflects_ambiguity',
                         True,
                         f'gap_ratio={gap_ratio:.3f}, clear winner')

    # --- CHECK 7: DETERMINISM — run twice, same result ---
    result2 = detect_slide(sp_tree, slide_w, slide_h)
    same_stages = (len(result.stages) == len(result2.stages))
    if same_stages and result.stages:
        for s1, s2 in zip(result.stages, result2.stages):
            s1_idx = sorted(el.index for el in s1)
            s2_idx = sorted(el.index for el in s2)
            if s1_idx != s2_idx:
                same_stages = False
                break
    tr.check('deterministic',
             same_stages and result.pattern_type == result2.pattern_type,
             'Same result on re-run')

    # --- CHECK 8: ELEMENT COUNT ACCOUNTING ---
    total_classified = (sum(len(s) for s in result.stages) +
                       len(result.companions) +
                       len(result.connectors) +
                       len(result.fixed))
    tr.check('element_count_matches',
             total_classified == total_count,
             f'classified={total_classified}, total={total_count}')

    # --- CHECK 9: BOUNDING BOX VALIDITY ---
    for el in all_elements:
        valid_bbox = el.bbox.cx >= 0 and el.bbox.cy >= 0
        if not valid_bbox:
            tr.check('bbox_valid',
                     False,
                     f'Element {el.index}: negative size cx={el.bbox.cx} cy={el.bbox.cy}')
            break
    else:
        tr.check('bbox_valid', True, 'All bboxes have non-negative dimensions')

    # --- CHECK 10: STAGE ELEMENT CONSISTENCY ---
    # Within a multi-element stage, elements should be spatially proximate
    if n_stages >= 2:
        for i, stage_els in enumerate(result.stages):
            if len(stage_els) > 1:
                # Compute bounding box of the stage
                min_x = min(el.bbox.x for el in stage_els)
                max_x = max(el.bbox.right for el in stage_els)
                min_y = min(el.bbox.y for el in stage_els)
                max_y = max(el.bbox.bottom for el in stage_els)
                stage_span = math.sqrt((max_x - min_x) ** 2 +
                                       (max_y - min_y) ** 2)
                slide_diag = math.sqrt(slide_w ** 2 + slide_h ** 2)
                # A stage shouldn't span more than half the slide
                if slide_diag > 0:
                    span_ratio = stage_span / slide_diag
                    tr.check(f'stage_{i}_compact',
                             span_ratio < 0.6,
                             f'span={span_ratio:.1%} of slide diagonal')

    # --- Write SVG if requested ---
    if write_svg and n_stages >= 1:
        svg = render_svg(result, slide_w, slide_h)
        svg_dir = Path(pptx_path).parent / 'detection_output'
        svg_dir.mkdir(exist_ok=True)
        svg_path = svg_dir / f'{pptx_name}_{slide_name.replace(".xml", "")}.svg'
        svg_path.write_text(svg, encoding='utf-8')
        tr.check('svg_written', True, str(svg_path))

    return tr


# ---------------------------------------------------------------------------
#  Element-level detail report (for visual verification)
# ---------------------------------------------------------------------------

def element_detail_report(pptx_path: str, slide_name: str,
                          sp_tree: Any, slide_w: int, slide_h: int) -> str:
    """Produce a detailed element-by-element report for manual verification.

    Lists every element with its source XML properties alongside the
    detection classification. This lets you verify that the detection
    output matches what you see when opening the PPTX in PowerPoint.
    """
    result = detect_slide(sp_tree, slide_w, slide_h)
    all_elements = flatten_elements(sp_tree, slide_w, slide_h)

    # Build index → classification map
    classifications: Dict[int, str] = {}
    for i, stage_els in enumerate(result.stages):
        for el in stage_els:
            classifications[el.index] = f'STAGE {i+1}'
    for comp in result.companions:
        classifications[comp.element.index] = f'COMPANION -> Stage {comp.anchor_stage+1}'
    for conn in result.connectors:
        classifications[conn.element.index] = f'CONNECTOR {conn.from_stage+1}->{conn.to_stage+1}'
    for el in result.fixed:
        classifications[el.index] = 'FIXED'

    lines = [
        f'ELEMENT DETAIL: {Path(pptx_path).name} / {slide_name}',
        f'Slide: {slide_w}x{slide_h} EMU ({slide_w/914400:.1f}x{slide_h/914400:.1f} inches)',
        f'Detection: {len(result.stages)} stages, pattern={result.pattern_type}, '
        f'confidence={result.confidence:.1%}',
        '',
        f'{"Idx":>3} {"Classification":<26} {"Tag":<12} {"Preset":<16} '
        f'{"X":>8} {"Y":>8} {"W":>8} {"H":>8}  {"Name"}',
        '-' * 120,
    ]

    for el in all_elements:
        cls = classifications.get(el.index, '???')
        name = el.metadata.get('name', '')
        preset = el.metadata.get('preset_geom', '') or ('custGeom' if el.metadata.get('has_custgeom') else '')
        has_text = '*' if el.metadata.get('has_text') else ' '
        lines.append(
            f'{el.index:>3} {cls:<26} {el.tag:<12} {preset:<16} '
            f'{el.bbox.x:>8} {el.bbox.y:>8} {el.bbox.cx:>8} {el.bbox.cy:>8} '
            f'{has_text} {name}'
        )

    # Alternatives summary
    if result.alternatives:
        lines.append('')
        lines.append('ALTERNATIVES:')
        for i, alt in enumerate(result.alternatives[:5]):
            marker = ' <-- SELECTED' if i == 0 else ''
            lines.append(
                f'  #{i+1}: {len(alt.stage_indices)} stages via {alt.similarity_type}, '
                f'pattern={alt.pattern_type}({alt.pattern_score:.3f}), '
                f'combined={alt.combined_score:.4f}{marker}')

    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def main():
    write_svg = '--svg' in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith('--')]

    # Require explicit file paths — never auto-discover
    pptx_files = args

    if not pptx_files:
        print('Usage: python test_detection.py [--svg] file1.pptx [file2.pptx ...]')
        print('Pass explicit PPTX file paths. No auto-discovery.')
        sys.exit(1)

    # Verify all files exist
    for f in pptx_files:
        if not Path(f).exists():
            print(f'File not found: {f}')
            sys.exit(1)

    print(f'Testing {len(pptx_files)} PPTX file(s)')
    print('=' * 80)

    all_results: List[TestResult] = []
    errors: List[Tuple[str, str]] = []

    for pptx_path in sorted(pptx_files):
        pptx_name = Path(pptx_path).name
        print(f'\n{pptx_name}')
        print('-' * 60)

        try:
            slides = _parse_slide_from_pptx(pptx_path)
        except Exception as e:
            errors.append((pptx_name, f'Parse error: {e}'))
            print(f'  ERROR: Could not parse: {e}')
            continue

        for slide_name, sp_tree, sw, sh in slides:
            try:
                # Run invariant checks
                tr = validate_detection(pptx_path, slide_name, sp_tree, sw, sh,
                                       write_svg=write_svg)
                all_results.append(tr)

                # Print check results
                status = 'PASS' if tr.all_passed else 'FAIL'
                print(f'  {slide_name}: {status} ({tr.passed}/{tr.passed + tr.failed} checks)')
                for name, passed, detail in tr.checks:
                    if not passed:
                        print(f'    FAIL {name}: {detail}')

                # Print element detail for any slide with stages
                detail = element_detail_report(pptx_path, slide_name, sp_tree, sw, sh)
                print()
                print(detail)

            except Exception as e:
                errors.append((f'{pptx_name}/{slide_name}', str(e)))
                print(f'  {slide_name}: ERROR')
                traceback.print_exc()

    # Summary
    print('\n' + '=' * 80)
    print('SUMMARY')
    print('=' * 80)

    total_pass = sum(tr.passed for tr in all_results)
    total_fail = sum(tr.failed for tr in all_results)
    total_slides = len(all_results)
    slides_all_pass = sum(1 for tr in all_results if tr.all_passed)

    print(f'Slides tested:  {total_slides}')
    print(f'Slides passing: {slides_all_pass}/{total_slides}')
    print(f'Checks:         {total_pass} passed, {total_fail} failed')

    if errors:
        print(f'\nErrors ({len(errors)}):')
        for name, err in errors:
            print(f'  {name}: {err}')

    if total_fail > 0:
        print('\nFailed checks:')
        for tr in all_results:
            if not tr.all_passed:
                print(f'  {tr.pptx_name}/{tr.slide_name}:')
                for name, passed, detail in tr.checks:
                    if not passed:
                        print(f'    {name}: {detail}')

    sys.exit(0 if total_fail == 0 and not errors else 1)


if __name__ == '__main__':
    main()
