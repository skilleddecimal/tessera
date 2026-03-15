#!/usr/bin/env python3
"""Phase 9D Test: Dead code removed, full regression.

Tests:
  1. _compute_opaque_geometry is not referenced anywhere
  2. Generate all templates at multiple stage counts
  3. Phase 5 centering test includes opaque templates (no SKIP)
  4. Full regression: Phase 1-3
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

    all_passed = True
    db = get_db()

    templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        templates.append(("uploadfunnel1.pptx", "funnel1", 4))
    if (data_dir / "uploadfunnel.pptx").exists():
        templates.append(("uploadfunnel.pptx", "hollow_funnel", 4))
    if (data_dir / "uploadchevron.pptx").exists():
        templates.append(("uploadchevron.pptx", "chevron_timeline", 8))

    if not templates:
        print("No test templates found")
        return False

    # Re-learn all
    for pptx_file, tpl_name, _ in templates:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: _compute_opaque_geometry not referenced
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: _compute_opaque_geometry removed")
    print(f"{'='*60}")

    layout_file = Path(__file__).parent / "layout_descriptor.py"
    content = layout_file.read_text(encoding='utf-8')
    refs = content.count('_compute_opaque_geometry')

    if refs == 0:
        print(f"  OK: _compute_opaque_geometry not found in layout_descriptor.py")
    else:
        print(f"  X: _compute_opaque_geometry still referenced {refs} time(s)")
        all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Generate all templates at multiple stage counts
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Generate all templates at multiple counts")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in templates:
        for target in [3, 5, 7]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p9d.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                shapes = get_xml_shapes(out_path)
                dupes = check_no_duplicates(shapes)
                if dupes:
                    print(f"  X {tpl_name} {target}-stage: duplicates")
                    all_passed = False
                else:
                    print(f"  OK {tpl_name} {target}-stage: ({len(shapes)} shapes)")
            except Exception as e:
                print(f"  X {tpl_name} {target}-stage: FAILED ({e})")
                import traceback; traceback.print_exc()
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Phase 5 centering includes opaque (no SKIP)
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Phase 5 centering — opaque included")
    print(f"{'='*60}")

    from layout_descriptor import LayoutDescriptor, compute_target_geometry

    for pptx_file, tpl_name, source_stages in templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)
        cg = desc_dict.get("canonical_geometry", {})

        if not desc.is_opaque:
            continue

        centering = cg.get("centering_rule", "none")
        if centering == "none":
            print(f"  SKIP {tpl_name}: centering_rule=none")
            continue

        for target in [3, 5]:
            targets = compute_target_geometry(desc, target)
            if not targets:
                continue

            # Cross-axis center consistency
            axis = desc_dict.get("axis", "vertical")
            ot = cg.get("opaque_transforms", {})
            core_ratios = ot.get("structural_core_ratios")

            if axis == "vertical":
                ref_size = 12192000
                vc = cg.get("visual_center", {}).get("x", ref_size // 2)
            else:
                ref_size = 6858000
                vc = cg.get("visual_center", {}).get("y", ref_size // 2)

            if core_ratios:
                # Phase 9E: Check structural core (ring) centering, not bbox
                ring_centers = []
                for t in targets:
                    src = t.get("clone_source", 0)
                    alpha = core_ratios[src] if src < len(core_ratios) else 0.5
                    if axis == "vertical":
                        ring_centers.append(t["x"] + alpha * t["cx"])
                    else:
                        ring_centers.append(t["y"] + alpha * t["cy"])
                max_dev_pct = max(abs(rc - vc) for rc in ring_centers) / ref_size * 100
                label = "ring"
            else:
                # Legacy: check mean bbox center
                if axis == "vertical":
                    centers = [t["x"] + t["cx"] // 2 for t in targets]
                else:
                    centers = [t["y"] + t["cy"] // 2 for t in targets]
                mean_center = sum(centers) / len(centers)
                max_dev_pct = abs(mean_center - vc) / ref_size * 100
                label = "mean"

            if max_dev_pct > 2.0:
                print(f"  X {tpl_name} {target}-stage: {label} center off by {max_dev_pct:.2f}%")
                all_passed = False
            else:
                print(f"  OK {tpl_name} {target}-stage: {label} center = vc "
                      f"(deviation {max_dev_pct:.2f}%)")

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Phase 1-3 regression
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Regression (Phase 1-3)")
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
        print("PHASE 9D: ALL TESTS PASSED")
    else:
        print("PHASE 9D: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
