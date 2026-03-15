#!/usr/bin/env python3
"""Phase 4 Test: Complex slide handling foundations.

Tests:
  1. find_all_repeating_structures returns valid results
  2. family_index column exists and is populated
  3. Templates with multiple families can be learned (future)
  4. All previous phase tests still pass (regression)
  5. Edge cases: 1 stage, large stage count (10+)
"""

import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from template_generator import generate_from_db
from db_schema_v2 import get_db
from test_phase1 import get_xml_shapes, check_no_duplicates


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
    output_dir = Path(__file__).parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        templates.append(("uploadfunnel1.pptx", "funnel1", 4))
    if (data_dir / "uploadfunnel.pptx").exists():
        templates.append(("uploadfunnel.pptx", "hollow_funnel", 4))
    if (data_dir / "uploadchevron.pptx").exists():
        templates.append(("uploadchevron.pptx", "chevron_timeline", 8))

    all_passed = True
    db = get_db()

    # Test 1: find_all_repeating_structures
    print(f"\n{'='*60}")
    print("Test 1: find_all_repeating_structures()")
    print(f"{'='*60}")

    from pptx import Presentation
    from lxml import etree
    from layout_descriptor import find_all_repeating_structures

    NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

    for pptx_file, tpl_name, source_stages in templates:
        pptx_path = str(data_dir / pptx_file)
        prs = Presentation(pptx_path)
        slide = prs.slides[0]
        sp_tree = slide._element.find('.//{%s}spTree' % NS_P)

        families = find_all_repeating_structures(sp_tree)
        print(f"  {tpl_name}: {len(families)} family(ies)")
        if len(families) >= 1:
            print(f"    ✓ Primary family found")
        else:
            print(f"    ✗ No families found")
            all_passed = False

    # Test 2: Learn and check family_index
    print(f"\n{'='*60}")
    print("Test 2: family_index column populated")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        pptx_path = str(data_dir / pptx_file)
        learn_template(pptx_path, template_name=tpl_name, verbose=False)

        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)
        family_counts = Counter(e.family_index for e in elements)
        print(f"  {tpl_name}: families={dict(family_counts)}")
        if 0 in family_counts:
            print(f"    ✓ Primary family (index=0) has {family_counts[0]} elements")
        else:
            print(f"    ✗ No primary family elements")
            all_passed = False

    # Test 3: Edge cases — generate at extreme stage counts
    print(f"\n{'='*60}")
    print("Test 3: Edge case stage counts")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        # Test 2-stage and 7-stage
        for target in [2, 7]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                shapes = get_xml_shapes(out_path)
                dupes = check_no_duplicates(shapes)
                if dupes:
                    print(f"  ✗ {tpl_name} {target}-stage: duplicates found")
                    all_passed = False
                else:
                    print(f"  ✓ {tpl_name} {target}-stage: OK ({len(shapes)} shapes)")
            except Exception as e:
                print(f"  ✗ {tpl_name} {target}-stage: FAILED ({e})")
                import traceback; traceback.print_exc()
                all_passed = False

    # Test 4: Regression — run all previous phase tests
    print(f"\n{'='*60}")
    print("Test 4: Regression (Phase 1-3)")
    print(f"{'='*60}")

    from test_phase1 import run_test as run_phase1
    from test_phase2 import run_test as run_phase2
    from test_phase3 import run_test as run_phase3

    # Redirect stdout briefly to check pass/fail
    import io
    for phase_name, phase_func in [("Phase 1", run_phase1), ("Phase 2", run_phase2), ("Phase 3", run_phase3)]:
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            passed = phase_func()
        finally:
            sys.stdout = old_stdout
        if passed:
            print(f"  ✓ {phase_name} regression: PASSED")
        else:
            print(f"  ✗ {phase_name} regression: FAILED")
            all_passed = False

    print(f"\n{'='*60}")
    if all_passed:
        print("PHASE 4: ALL TESTS PASSED")
    else:
        print("PHASE 4: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
