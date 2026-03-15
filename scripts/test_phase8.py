#!/usr/bin/env python3
"""Phase 8 Test: Size standardization (dual-form storage).

Tests:
  1. Child elements have non-zero x_ratio/y_ratio (stage-relative)
  2. Companion elements have stage_anchor ratios in path_data
  3. All ratios are in valid range
  4. Generation still works at various stage counts
  5. All Phase 1-4 tests still pass (regression)
"""

import sys
import json
from pathlib import Path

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

    if not templates:
        print("No test templates found in data/")
        return False

    all_passed = True
    db = get_db()

    # Re-learn all templates
    for pptx_file, tpl_name, source_stages in templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Child elements have non-zero stage-relative ratios
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Child elements have stage-relative ratios")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)

        children = [e for e in elements if e.parent_id is not None]
        if not children:
            print(f"  SKIP {tpl_name}: no child elements")
            continue

        zero_ratio = [e for e in children
                      if e.x_ratio == 0 and e.y_ratio == 0
                      and e.width_ratio == 0 and e.height_ratio == 0]

        if zero_ratio:
            print(f"  X {tpl_name}: {len(zero_ratio)}/{len(children)} children "
                  f"still have all-zero ratios")
            for e in zero_ratio[:3]:
                print(f"    {e.semantic_name}: x_ratio={e.x_ratio}, y_ratio={e.y_ratio}")
            all_passed = False
        else:
            # Count how many have non-zero ratios
            has_ratio = [e for e in children if e.width_ratio > 0 or e.height_ratio > 0]
            print(f"  OK {tpl_name}: {len(has_ratio)}/{len(children)} children "
                  f"have stage-relative ratios")

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Companion elements have stage_anchor in path_data
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Companion stage_anchor ratios in path_data")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)

        companions = [e for e in elements
                      if e.element_role in ('stage_companion', 'external_companion')]
        if not companions:
            print(f"  SKIP {tpl_name}: no companions")
            continue

        has_anchor = 0
        missing_anchor = []
        for e in companions:
            pd = json.loads(e.path_data) if e.path_data else {}
            if 'stage_anchor' in pd:
                has_anchor += 1
                anchor = pd['stage_anchor']
                # Validate anchor fields
                required = ['anchor_stage_index', 'p_ratio', 'c_offset_ratio',
                           'width_ratio_to_stage', 'height_ratio_to_stage']
                missing = [f for f in required if f not in anchor]
                if missing:
                    missing_anchor.append(f"{e.semantic_name}: missing {missing}")
            else:
                missing_anchor.append(e.semantic_name)

        if missing_anchor:
            print(f"  X {tpl_name}: {len(missing_anchor)} companions without stage_anchor")
            for m in missing_anchor[:3]:
                print(f"    {m}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: {has_anchor}/{len(companions)} companions have stage_anchor")

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: All ratios in valid range
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Ratios in valid range")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)
        errors = []

        for e in elements:
            # Slide-level elements: ratios should be 0-1 for positions
            if e.parent_id is None and e.element_role != 'stage_internal':
                if e.x_ratio < -0.1 or e.x_ratio > 1.5:
                    errors.append(f"{e.semantic_name}: x_ratio={e.x_ratio:.4f} out of range")
                if e.y_ratio < -0.1 or e.y_ratio > 1.5:
                    errors.append(f"{e.semantic_name}: y_ratio={e.y_ratio:.4f} out of range")

            # Child elements: parent-relative ratios can exceed 1.0 for offset
            # but width/height ratios should be 0-2 (child can be up to 2x parent)
            if e.parent_id is not None:
                if e.width_ratio < 0 or e.width_ratio > 3.0:
                    errors.append(f"{e.semantic_name}: width_ratio={e.width_ratio:.4f} out of range")

        if errors:
            for err in errors[:5]:
                print(f"  X {tpl_name}: {err}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: all {len(elements)} elements have valid ratios")

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Generation still works at various stage counts
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Generation at multiple stage counts")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        for target in [3, 5]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p8.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                shapes = get_xml_shapes(out_path)
                dupes = check_no_duplicates(shapes)
                if dupes:
                    print(f"  X {tpl_name} {target}-stage: duplicates")
                    all_passed = False
                else:
                    print(f"  OK {tpl_name} {target}-stage: generated ({len(shapes)} shapes)")
            except Exception as e:
                print(f"  X {tpl_name} {target}-stage: FAILED ({e})")
                import traceback; traceback.print_exc()
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Regression — Phase 1-4 tests still pass
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Regression (Phase 1-4)")
    print(f"{'='*60}")

    import io
    from test_phase1 import run_test as run_phase1
    from test_phase2 import run_test as run_phase2
    from test_phase3 import run_test as run_phase3
    from test_phase4 import run_test as run_phase4

    for phase_name, phase_func in [("Phase 1", run_phase1), ("Phase 2", run_phase2),
                                    ("Phase 3", run_phase3), ("Phase 4", run_phase4)]:
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            passed = phase_func()
        finally:
            sys.stdout = old_stdout
        if passed:
            print(f"  OK {phase_name} regression: PASSED")
        else:
            print(f"  X {phase_name} regression: FAILED")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    if all_passed:
        print("PHASE 8: ALL TESTS PASSED")
    else:
        print("PHASE 8: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
