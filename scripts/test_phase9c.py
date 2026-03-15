#!/usr/bin/env python3
"""Phase 9C Test: Canonical targets work for opaque templates.

Tests:
  1. Funnel1 generates at 3/4/5/7 stages without errors
  2. Canonical targets include clone_source indices
  3. Clone source picks closest width-ratio match
  4. Generated widths monotonically decrease (top→bottom)
  5. Cross-axis centers within 5% of visual_center
  6. Non-opaque templates still generate correctly (regression)
  7. Phase 1-3 regression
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
    # Test 1: Funnel1 generates at multiple stage counts
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Funnel1 generates at 3/4/5/7 stages")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        for target in [3, 4, 5, 7]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p9c.pptx")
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
    # Test 2: Canonical targets include clone_source
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Canonical targets have clone_source indices")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)

        targets = compute_target_geometry(desc, 5)
        has_clone = all('clone_source' in t for t in targets)
        if has_clone:
            clone_srcs = [t['clone_source'] for t in targets]
            print(f"  OK {tpl_name} 5-stage: clone_sources = {clone_srcs}")
        else:
            print(f"  X {tpl_name}: targets missing clone_source")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Clone sources monotonically non-decreasing
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Clone sources monotonically non-decreasing")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)

        targets = compute_target_geometry(desc, 5)
        clone_srcs = [t.get("clone_source") for t in targets]

        errors = []
        # Clone indices must be monotonically non-decreasing to prevent
        # visual scale inversions in opaque templates (different sources
        # have different internal ring-to-group proportions).
        for i in range(1, len(clone_srcs)):
            if clone_srcs[i] is not None and clone_srcs[i-1] is not None:
                if clone_srcs[i] < clone_srcs[i-1]:
                    errors.append(f"target[{i}]: clone_source={clone_srcs[i]} < "
                                  f"target[{i-1}]={clone_srcs[i-1]} (not monotonic)")
        # Endpoints should be anchored to extremes
        if clone_srcs[0] != 0:
            errors.append(f"target[0]: clone_source={clone_srcs[0]} (expected 0)")
        if clone_srcs[-1] != source_stages - 1:
            errors.append(f"target[{len(clone_srcs)-1}]: clone_source={clone_srcs[-1]} "
                          f"(expected {source_stages - 1})")

        if errors:
            for e in errors:
                print(f"  X {tpl_name}: {e}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: clone sources monotonic: {clone_srcs}")

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Generated widths monotonically decrease
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Widths monotonically decrease (top→bottom)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        for target_count in [3, 5, 7]:
            template = db.get_template_by_name(tpl_name)
            desc_dict = json.loads(template.layout_descriptor_json)
            desc = LayoutDescriptor.from_dict(desc_dict)

            targets = compute_target_geometry(desc, target_count)
            widths = [t['cx'] for t in targets]
            is_descending = all(widths[i] >= widths[i + 1] - 1
                               for i in range(len(widths) - 1))
            if is_descending:
                print(f"  OK {tpl_name} {target_count}-stage: widths = "
                      f"{[round(w/1000) for w in widths]}K (descending)")
            else:
                print(f"  X {tpl_name} {target_count}-stage: widths = "
                      f"{[round(w/1000) for w in widths]}K (NOT descending)")
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Cross-axis centers within 5% of visual_center
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Centering check (cross-axis)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        desc = LayoutDescriptor.from_dict(desc_dict)
        cg = desc.canonical_geometry

        for target_count in [3, 5]:
            targets = compute_target_geometry(desc, target_count)

            # For vertical funnel, cross axis is X
            vc_x = cg['visual_center']['x']
            ot = cg.get('opaque_transforms', {})
            core_ratios = ot.get('structural_core_ratios')

            if core_ratios:
                # Phase 9E: Check structural core centering
                ring_centers = []
                for t in targets:
                    src = t.get('clone_source', 0)
                    alpha = core_ratios[src] if src < len(core_ratios) else 0.5
                    ring_centers.append(t['x'] + alpha * t['cx'])
                dev = max(abs(rc - vc_x) for rc in ring_centers)
                label = "ring"
            else:
                centers = [t['x'] + t['cx'] // 2 for t in targets]
                mean_center = sum(centers) / len(centers)
                dev = abs(mean_center - vc_x)
                label = "mean"

            dev_pct = dev / 12192000 * 100

            if dev_pct < 5.0:
                print(f"  OK {tpl_name} {target_count}-stage: {label} center "
                      f"deviation = {dev_pct:.2f}%")
            else:
                print(f"  X {tpl_name} {target_count}-stage: {label} center "
                      f"deviation = {dev_pct:.2f}% (> 5%)")
                all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 6: Non-opaque templates generate correctly (regression)
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 6: Non-opaque regression")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in non_opaque_templates:
        for target in [3, 5]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage_p9c.pptx")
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
    print(f"\n{'='*60}")
    if all_passed:
        print("PHASE 9C: ALL TESTS PASSED")
    else:
        print("PHASE 9C: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
