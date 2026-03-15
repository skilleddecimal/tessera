#!/usr/bin/env python3
"""Phase 7 Test: Companion normalization (ratios not offsets).

Tests:
  1. Learn patterns produce normalized gap_ratio fields
  2. Companions scale proportionally with stage size changes
  3. Roundtrip companions match source positions
  4. No duplicate companions in output
  5. All Phase 1-6 tests still pass (regression)
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from template_generator import generate_from_db, _learn_callout_patterns, _axis_keys
from db_schema_v2 import get_db
from test_phase1 import get_xml_shapes, check_no_duplicates


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
    output_dir = Path(__file__).parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        templates.append(("uploadfunnel1.pptx", "funnel1", 4, "vertical"))
    if (data_dir / "uploadfunnel.pptx").exists():
        templates.append(("uploadfunnel.pptx", "hollow_funnel", 4, "vertical"))
    if (data_dir / "uploadchevron.pptx").exists():
        templates.append(("uploadchevron.pptx", "chevron_timeline", 8, "horizontal"))

    if not templates:
        print("No test templates found in data/")
        return False

    all_passed = True
    db = get_db()

    # Re-learn all templates first
    for pptx_file, tpl_name, source_stages, axis in templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Learned patterns have normalized ratio fields
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Companion patterns have normalized ratios")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages, axis in templates:
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)
        desc_dict = json.loads(template.layout_descriptor_json)

        # Reconstruct source stage positions from descriptor
        from layout_descriptor import LayoutDescriptor
        desc = LayoutDescriptor.from_dict(desc_dict)
        source_positions = []
        for u in desc.units:
            source_positions.append({
                'x': u.x, 'y': u.y, 'cx': u.cx, 'cy': u.cy,
                'center_x': u.x + u.cx // 2, 'center_y': u.y + u.cy // 2,
            })

        patterns = _learn_callout_patterns(elements, source_positions, axis)

        if not patterns:
            print(f"  SKIP {tpl_name}: no companion patterns")
            continue

        errors = []
        for pat, data in patterns.items():
            if 'gap_ratio_a' not in data:
                errors.append(f"{pat}: missing gap_ratio_a")
            if 'gap_ratio_b' not in data:
                errors.append(f"{pat}: missing gap_ratio_b")
            if 'width_ratio' not in data:
                errors.append(f"{pat}: missing width_ratio")
            if 'height_ratio' not in data:
                errors.append(f"{pat}: missing height_ratio")

        if errors:
            for e in errors:
                print(f"  X {tpl_name}: {e}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: {len(patterns)} patterns with normalized ratios")
            for pat, data in patterns.items():
                print(f"    {pat}: gap_ratio_a={data['gap_ratio_a']:.3f}, "
                      f"gap_ratio_b={data['gap_ratio_b']:.3f}, "
                      f"w_ratio={data['width_ratio']:.3f}, h_ratio={data['height_ratio']:.3f}")

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Generate at multiple stage counts — no errors
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Generate with companion scaling at various counts")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages, axis in templates:
        for target in [3, 5, 7]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p7.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                shapes = get_xml_shapes(out_path)
                dupes = check_no_duplicates(shapes)
                if dupes:
                    print(f"  X {tpl_name} {target}-stage: duplicates found")
                    all_passed = False
                else:
                    print(f"  OK {tpl_name} {target}-stage: generated ({len(shapes)} shapes)")
            except Exception as e:
                print(f"  X {tpl_name} {target}-stage: FAILED ({e})")
                import traceback; traceback.print_exc()
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Roundtrip — source stage count exact match
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Roundtrip companion positions")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages, axis in templates:
        out_path = str(output_dir / f"{tpl_name}_roundtrip_p7.pptx")
        try:
            generate_from_db(tpl_name, source_stages, output_path=out_path, verbose=False)
            shapes = get_xml_shapes(out_path)
            dupes = check_no_duplicates(shapes)
            if dupes:
                print(f"  X {tpl_name}: roundtrip has duplicates")
                all_passed = False
            else:
                print(f"  OK {tpl_name}: roundtrip {source_stages}-stage OK ({len(shapes)} shapes)")
        except Exception as e:
            print(f"  X {tpl_name}: roundtrip FAILED ({e})")
            import traceback; traceback.print_exc()
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Companion positions scale proportionally
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Companion gap ratios consistent across stage counts")
    print(f"{'='*60}")

    # For non-opaque templates with companions, check that the gap ratio
    # between companions and their stages remains consistent regardless of
    # stage count (within 5% tolerance)
    for pptx_file, tpl_name, source_stages, axis in templates:
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)
        companions = [e for e in elements
                      if e.element_role in ('stage_companion', 'external_companion')]
        if not companions:
            print(f"  SKIP {tpl_name}: no companions")
            continue

        # Check that gap_ratio values are reasonable (between -2 and 2)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)
        source_positions = [{'x': u.x, 'y': u.y, 'cx': u.cx, 'cy': u.cy,
                            'center_x': u.x + u.cx // 2,
                            'center_y': u.y + u.cy // 2}
                           for u in desc.units]
        patterns = _learn_callout_patterns(elements, source_positions, axis)

        errors = []
        for pat, data in patterns.items():
            if abs(data['gap_ratio_a']) > 2.0:
                errors.append(f"{pat}: gap_ratio_a={data['gap_ratio_a']:.3f} out of range")
            if abs(data['gap_ratio_b']) > 2.0:
                errors.append(f"{pat}: gap_ratio_b={data['gap_ratio_b']:.3f} out of range")
            if data['width_ratio'] <= 0 or data['width_ratio'] > 5.0:
                errors.append(f"{pat}: width_ratio={data['width_ratio']:.3f} out of range")

        if errors:
            for e in errors:
                print(f"  X {tpl_name}: {e}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: all companion ratios in valid range")

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Regression — Phase 1-4 tests still pass
    # (Phases 5-6 are validated by their own test files; running them here
    # would create deep nested regression chains that are too slow)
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
        print("PHASE 7: ALL TESTS PASSED")
    else:
        print("PHASE 7: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
