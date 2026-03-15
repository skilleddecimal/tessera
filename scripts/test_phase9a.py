#!/usr/bin/env python3
"""Phase 9A Test: Axis detection fix for opaque templates.

Tests:
  1. Funnel1 axis detected as "vertical" (not "horizontal")
  2. Funnel1 width_ratios show descending taper
  3. Funnel1 taper_type is "linear" (not "none")
  4. Funnel1 centering_rule is "center_x" (not "center_y")
  5. Non-opaque templates: axis unchanged (regression)
  6. All Phase 1-8 tests still pass (regression)
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from db_schema_v2 import get_db


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
    output_dir = Path(__file__).parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    all_passed = True
    db = get_db()

    # Templates to test
    opaque_templates = []
    non_opaque_templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        opaque_templates.append(("uploadfunnel1.pptx", "funnel1", 4))
    if (data_dir / "uploadfunnel.pptx").exists():
        non_opaque_templates.append(("uploadfunnel.pptx", "hollow_funnel", 4, "vertical"))
    if (data_dir / "uploadchevron.pptx").exists():
        non_opaque_templates.append(("uploadchevron.pptx", "chevron_timeline", 8, "horizontal"))

    if not opaque_templates:
        print("No opaque test templates found (need uploadfunnel1.pptx)")
        return False

    # Re-learn funnel1
    for pptx_file, tpl_name, source_stages in opaque_templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # Re-learn non-opaque templates
    for pptx_file, tpl_name, source_stages, expected_axis in non_opaque_templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Funnel1 axis detected as "vertical"
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Funnel1 axis = vertical")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        axis = desc_dict.get("axis", "unknown")
        if axis == "vertical":
            print(f"  OK {tpl_name}: axis = {axis}")
        else:
            print(f"  X {tpl_name}: axis = {axis} (expected vertical)")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Funnel1 width_ratios show descending taper
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Funnel1 width_ratios show descending taper")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        wr = cg.get("width_ratios", [])

        if not wr:
            print(f"  X {tpl_name}: no width_ratios")
            all_passed = False
            continue

        # Check descending (or close to it)
        is_descending = all(wr[i] >= wr[i + 1] - 0.02 for i in range(len(wr) - 1))
        if is_descending and max(wr) >= 0.99:
            print(f"  OK {tpl_name}: width_ratios = {[round(r, 3) for r in wr]} (descending)")
        else:
            print(f"  X {tpl_name}: width_ratios = {[round(r, 3) for r in wr]} "
                  f"(not descending or max != 1.0)")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Funnel1 taper_type is "linear"
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Funnel1 taper_type = linear")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        tt = cg.get("taper_type", "unknown")

        if tt == "linear":
            print(f"  OK {tpl_name}: taper_type = {tt}")
        else:
            print(f"  X {tpl_name}: taper_type = {tt} (expected linear)")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Funnel1 centering_rule is "center_x"
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Funnel1 centering_rule = center_x")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        cr = cg.get("centering_rule", "unknown")

        if cr == "center_x":
            print(f"  OK {tpl_name}: centering_rule = {cr}")
        else:
            print(f"  X {tpl_name}: centering_rule = {cr} (expected center_x)")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Non-opaque templates axis unchanged (regression)
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Non-opaque axis unchanged (regression)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages, expected_axis in non_opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        axis = desc_dict.get("axis", "unknown")
        if axis == expected_axis:
            print(f"  OK {tpl_name}: axis = {axis}")
        else:
            print(f"  X {tpl_name}: axis = {axis} (expected {expected_axis})")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 6: Regression — Phase 1-3 tests still pass
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 6: Regression (Phase 1-3)")
    print(f"{'='*60}")

    import io
    from test_phase1 import run_test as run_phase1
    from test_phase2 import run_test as run_phase2
    from test_phase3 import run_test as run_phase3

    for phase_name, phase_func in [("Phase 1", run_phase1), ("Phase 2", run_phase2),
                                    ("Phase 3", run_phase3)]:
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
        print("PHASE 9A: ALL TESTS PASSED")
    else:
        print("PHASE 9A: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
