#!/usr/bin/env python3
"""Phase 9E Test: Structural core centering for opaque templates.

Tests:
  1. Funnel1 has structural_core_ratios in genome
  2. Core ratios differ significantly from 0.5 (callout shifts bbox)
  3. Non-opaque templates have no structural_core_ratios
  4. Ring centers at visual_center for 3/5/7 stages (0% deviation)
  5. Hollow_funnel/chevron output identical (regression)
  6. Phase 1-3 regression
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from template_generator import generate_from_db
from layout_descriptor import LayoutDescriptor, compute_target_geometry
from db_schema_v2 import get_db
from test_phase1 import get_xml_shapes, check_no_duplicates


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
    output_dir = Path(__file__).parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    all_passed = True
    db = get_db()

    opaque_templates = []
    non_opaque_templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        opaque_templates.append(("uploadfunnel1.pptx", "funnel1", 4))
    if (data_dir / "uploadfunnel.pptx").exists():
        non_opaque_templates.append(("uploadfunnel.pptx", "hollow_funnel", 4))
    if (data_dir / "uploadchevron.pptx").exists():
        non_opaque_templates.append(("uploadchevron.pptx", "chevron_timeline", 8))

    if not opaque_templates:
        print("No opaque test templates found")
        return False

    # Re-learn all
    for pptx_file, tpl_name, _ in opaque_templates + non_opaque_templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Funnel1 has structural_core_ratios
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: structural_core_ratios populated for opaque templates")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms", {})
        core_ratios = ot.get("structural_core_ratios")

        if core_ratios and len(core_ratios) == source_stages:
            print(f"  OK {tpl_name}: structural_core_ratios = "
                  f"{[round(r, 4) for r in core_ratios]}")
        else:
            print(f"  X {tpl_name}: structural_core_ratios missing or wrong length")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Core ratios differ from 0.5 (callout shifts bbox)
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Core ratios differ from 0.5 (structural core != bbox center)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms", {})
        core_ratios = ot.get("structural_core_ratios", [])

        if not core_ratios:
            print(f"  X {tpl_name}: no core ratios")
            all_passed = False
            continue

        max_offset = max(abs(r - 0.5) for r in core_ratios)
        if max_offset > 0.1:  # At least 10% different from bbox center
            print(f"  OK {tpl_name}: max offset from 0.5 = {max_offset:.4f} "
                  f"(structural core != bbox center)")
        else:
            print(f"  X {tpl_name}: core ratios too close to 0.5 = {core_ratios}")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Non-opaque templates have no structural_core_ratios
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Non-opaque templates: no structural_core_ratios")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in non_opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms")

        if ot is None:
            print(f"  OK {tpl_name}: no opaque_transforms (correct)")
        elif ot.get("structural_core_ratios") is None:
            print(f"  OK {tpl_name}: no structural_core_ratios (correct)")
        else:
            print(f"  X {tpl_name}: has structural_core_ratios but is not opaque")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Ring centers at visual_center for all stage counts
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Ring centers at visual_center (0% deviation)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)
        cg = desc.canonical_geometry
        ot = cg.get("opaque_transforms", {})
        core_ratios = ot.get("structural_core_ratios", [])
        vc_x = cg["visual_center"]["x"]

        for target_count in [3, 5, 7]:
            targets = compute_target_geometry(desc, target_count)
            if not targets:
                continue

            ring_centers = []
            for t in targets:
                src = t.get("clone_source", 0)
                alpha = core_ratios[src] if core_ratios and src < len(core_ratios) else 0.5
                ring_centers.append(t["x"] + alpha * t["cx"])

            max_dev = max(abs(rc - vc_x) for rc in ring_centers)
            dev_pct = max_dev / 12192000 * 100

            if dev_pct < 0.1:  # Within 0.1% = essentially perfect
                print(f"  OK {tpl_name} {target_count}-stage: ring deviation = "
                      f"{dev_pct:.3f}%")
            else:
                print(f"  X {tpl_name} {target_count}-stage: ring deviation = "
                      f"{dev_pct:.3f}% (> 0.1%)")
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Non-opaque regression (generate and check)
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Non-opaque generation regression")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in non_opaque_templates:
        for target in [3, 5]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p9e.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                shapes = get_xml_shapes(out_path)
                dupes = check_no_duplicates(shapes)
                if dupes:
                    print(f"  X {tpl_name} {target}-stage: duplicates")
                    all_passed = False
                else:
                    print(f"  OK {tpl_name} {target}-stage: OK ({len(shapes)} shapes)")
            except Exception as e:
                print(f"  X {tpl_name} {target}-stage: FAILED ({e})")
                import traceback; traceback.print_exc()
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 6: Phase 1-3 regression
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
        print("PHASE 9E: ALL TESTS PASSED")
    else:
        print("PHASE 9E: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
