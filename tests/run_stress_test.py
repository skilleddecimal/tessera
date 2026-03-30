"""Run the detection pipeline on all synthetic stress slides and compare
against expected results.

Reports pass/fail per slide and a summary of which detection gaps are exposed.
"""

from __future__ import annotations

import sys
import os
import zipfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Tuple

from lxml import etree

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from detect import detect_slide
from detect.types import DetectionResult

# Namespaces
P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'

STRESS_DIR = PROJECT_ROOT / 'tests' / 'stress_slides'


# ---------------------------------------------------------------------------
#  Expected results (mirrors generate_stress_slides.py)
# ---------------------------------------------------------------------------

@dataclass
class Expected:
    stage_count: int
    pattern: str        # linear, radial, grid, freeform, none
    companion_count: int = 0
    connector_count: int = 0
    fixed_count: int = 0
    notes: str = ""


EXPECTED = {
    '01_horizontal_equal':           Expected(3, 'linear'),
    '02_horizontal_5_arrows':        Expected(5, 'linear', connector_count=4, fixed_count=1,
                                              notes='4 arrows between 5 stages; title is fixed'),
    '03_vertical_tapering':          Expected(4, 'linear'),
    '04_vertical_side_descriptions': Expected(3, 'linear', companion_count=3, fixed_count=1,
                                              notes='Title is fixed (above stage group, singleton)'),
    '05_radial_6':                   Expected(6, 'radial'),
    '06_radial_4_labels':            Expected(4, 'radial', companion_count=4),
    '07_grid_2x3':                   Expected(6, 'grid'),
    '08_grid_3x3_icons':             Expected(9, 'grid', companion_count=9),
    '09_ornament_paradox':           Expected(3, 'linear', fixed_count=3,
                                              notes='Ornament trap: dots ARE more uniform per Rule 2; large shapes become fixed'),
    '10_overlapping_3d':             Expected(4, 'linear',
                                              notes='Composite: 2 shapes per stage'),
    '11_minimal_2':                  Expected(2, 'linear'),
    '12_single_element':             Expected(0, 'none'),
    '13_crowded_12':                 Expected(12, 'linear'),
    '14_diagonal':                   Expected(5, 'linear'),
    '15_scattered_no_pattern':       Expected(4, 'grid', fixed_count=1,
                                              notes='Random shapes loosely fit 2x2 grid; confidence ~50%'),
    '16_nested_groups':              Expected(3, 'linear', companion_count=6),
    '17_alternating_sizes':          Expected(6, 'linear'),
    '18_reverse_numbered':           Expected(4, 'linear',
                                              notes='Text says 4-3-2-1; order should follow text'),
    '19_donut_indicators':           Expected(3, 'linear', companion_count=6,
                                              notes='F2-like: donuts are companions, not stages'),
    '20_ambiguous_grid':             Expected(8, 'grid',
                                              notes='8 small squares preferred; 9 acceptable (ambiguous)'),
    '21_concentric':                 Expected(3, 'freeform',
                                              notes='Nested circles; should not merge'),
    '22_l_shaped':                   Expected(5, 'freeform',
                                              notes='L-shape: not strictly linear'),
}


# ---------------------------------------------------------------------------
#  PPTX parsing
# ---------------------------------------------------------------------------

def _extract_slide(pptx_path: Path) -> Tuple[Any, int, int]:
    """Return (spTree, slide_w, slide_h) for first slide in PPTX."""
    with zipfile.ZipFile(pptx_path, 'r') as zf:
        slide_w, slide_h = 12192000, 6858000
        if 'ppt/presentation.xml' in zf.namelist():
            pres_xml = etree.fromstring(zf.read('ppt/presentation.xml'))
            sz = pres_xml.find(f'{{{P_NS}}}sldSz')
            if sz is not None:
                slide_w = int(sz.get('cx', slide_w))
                slide_h = int(sz.get('cy', slide_h))

        slide_names = sorted(
            n for n in zf.namelist()
            if n.startswith('ppt/slides/slide') and n.endswith('.xml')
        )
        if not slide_names:
            raise ValueError(f"No slides found in {pptx_path}")

        slide_xml = etree.fromstring(zf.read(slide_names[0]))
        sp_tree = slide_xml.find(f'.//{{{P_NS}}}spTree')
        if sp_tree is None:
            raise ValueError(f"No spTree in {slide_names[0]}")

        return sp_tree, slide_w, slide_h


# ---------------------------------------------------------------------------
#  Comparison
# ---------------------------------------------------------------------------

@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


def compare(name: str, result: DetectionResult, expected: Expected) -> List[CheckResult]:
    """Compare detection result against expected values. Returns check results."""
    checks = []

    # Stage count — exact match required.
    # ±1 is noted but still fails (indicates the right ballpark).
    actual_stages = len(result.stages)
    stage_exact = actual_stages == expected.stage_count
    stage_close = abs(actual_stages - expected.stage_count) <= 1
    checks.append(CheckResult(
        'stage_count',
        stage_exact,
        f"expected={expected.stage_count} actual={actual_stages}"
        + (" (close)" if stage_close and not stage_exact else "")
    ))

    # Pattern type
    actual_pattern = result.pattern_type
    # For "none" expected, accept any with 0 stages
    if expected.pattern == 'none':
        pattern_ok = actual_stages == 0
    elif expected.pattern == 'freeform':
        # Freeform is flexible — accept any pattern if stages are right
        pattern_ok = True
    else:
        pattern_ok = actual_pattern == expected.pattern
    checks.append(CheckResult(
        'pattern',
        pattern_ok,
        f"expected={expected.pattern} actual={actual_pattern}"
    ))

    # Companion count
    actual_companions = len(result.companions)
    companion_exact = actual_companions == expected.companion_count
    checks.append(CheckResult(
        'companion_count',
        companion_exact,
        f"expected={expected.companion_count} actual={actual_companions}"
    ))

    # Connector count (only check if expected > 0)
    if expected.connector_count > 0:
        actual_connectors = len(result.connectors)
        checks.append(CheckResult(
            'connector_count',
            actual_connectors == expected.connector_count,
            f"expected={expected.connector_count} actual={actual_connectors}"
        ))

    # Confidence > 0 when stages expected
    if expected.stage_count > 0:
        checks.append(CheckResult(
            'has_confidence',
            result.confidence > 0,
            f"confidence={result.confidence:.2f}"
        ))

    # All elements accounted for
    total_classified = (
        sum(len(s) for s in result.stages)
        + len(result.companions)
        + len(result.connectors)
        + len(result.fixed)
    )
    total_elements = len(result.all_elements) if result.all_elements else total_classified
    checks.append(CheckResult(
        'no_dropped_elements',
        total_classified >= total_elements,
        f"classified={total_classified} total={total_elements}"
    ))

    return checks


# ---------------------------------------------------------------------------
#  Main runner
# ---------------------------------------------------------------------------

def main():
    if not STRESS_DIR.exists():
        print(f"ERROR: {STRESS_DIR} not found. Run generate_stress_slides.py first.")
        return 1

    results = []
    total_pass = 0
    total_fail = 0
    total_error = 0

    print("=" * 100)
    print("STRESS TEST REPORT")
    print("=" * 100)
    print()

    for name in sorted(EXPECTED.keys()):
        pptx_path = STRESS_DIR / f"{name}.pptx"
        if not pptx_path.exists():
            print(f"  SKIP  {name} — file not found")
            continue

        expected = EXPECTED[name]

        try:
            sp_tree, slide_w, slide_h = _extract_slide(pptx_path)
            t0 = time.time()
            result = detect_slide(sp_tree, slide_w, slide_h)
            elapsed = time.time() - t0
        except Exception as e:
            print(f"  ERROR {name} — {type(e).__name__}: {e}")
            total_error += 1
            results.append((name, None, expected, str(e)))
            continue

        checks = compare(name, result, expected)
        all_passed = all(c.passed for c in checks)
        slide_pass = sum(1 for c in checks if c.passed)
        slide_fail = sum(1 for c in checks if not c.passed)

        if all_passed:
            total_pass += 1
            status = "PASS"
        else:
            total_fail += 1
            status = "FAIL"

        # Print result line
        check_summary = " | ".join(
            f"{'OK' if c.passed else 'XX'} {c.name}={c.detail.split('actual=')[-1].split(')')[0] if 'actual=' in c.detail else c.detail}"
            for c in checks
        )
        print(f"  {status:5s} {name:<40s} [{elapsed:.3f}s] {check_summary}")
        if not all_passed and expected.notes:
            print(f"        NOTE: {expected.notes}")

        results.append((name, result, expected, checks))

    # Summary
    print()
    print("=" * 100)
    print(f"SUMMARY: {total_pass} PASS | {total_fail} FAIL | {total_error} ERROR | {total_pass + total_fail + total_error} TOTAL")
    print("=" * 100)

    # Detailed failures
    if total_fail > 0:
        print()
        print("FAILURES:")
        for name, result, expected, checks in results:
            if isinstance(checks, str):  # error case
                continue
            failed = [c for c in checks if not c.passed]
            if failed:
                print(f"\n  {name}:")
                for c in failed:
                    print(f"    - {c.name}: {c.detail}")

    # Gap analysis
    print()
    print("GAP ANALYSIS:")
    gap_visual_mass = []
    gap_companion = []
    gap_confidence = []
    gap_ordering = []
    gap_composite = []
    gap_pattern = []

    for name, result, expected, checks in results:
        if isinstance(checks, str):
            continue
        failed_names = {c.name for c in checks if not c.passed}

        if 'stage_count' in failed_names and expected.stage_count > 0:
            actual = len(result.stages) if result else 0
            if actual > expected.stage_count:
                gap_visual_mass.append(name)
            elif 'overlapping' in name or '3d' in name:
                gap_composite.append(name)

        if 'companion_count' in failed_names:
            gap_companion.append(name)

        if 'has_confidence' in failed_names:
            gap_confidence.append(name)

        if 'pattern' in failed_names:
            gap_pattern.append(name)

    if gap_visual_mass:
        print(f"  Visual Mass gap (too many stages detected): {', '.join(gap_visual_mass)}")
    if gap_companion:
        print(f"  Offset Coherence gap (companion detection): {', '.join(gap_companion)}")
    if gap_confidence:
        print(f"  Convergent Confidence gap (zero confidence): {', '.join(gap_confidence)}")
    if gap_composite:
        print(f"  Composite Clustering gap (overlapping shapes): {', '.join(gap_composite)}")
    if gap_pattern:
        print(f"  Pattern Detection gap (wrong pattern type): {', '.join(gap_pattern)}")
    if not any([gap_visual_mass, gap_companion, gap_confidence, gap_composite, gap_pattern]):
        print("  No systematic gaps detected!")

    return 1 if total_fail > 0 or total_error > 0 else 0


if __name__ == '__main__':
    sys.exit(main())
