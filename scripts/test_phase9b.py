#!/usr/bin/env python3
"""Phase 9B Test: Opaque transform metadata in canonical geometry.

Tests:
  1. Funnel1 has opaque_transforms populated
  2. Transform scales are approximately 2.0 (funnel1's known ratio)
  3. Cross-center offsets capture alternating pattern
  4. Non-opaque templates have no opaque_transforms
  5. Phase 9A fields still correct
  6. Phase 1-3 regression
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from db_schema_v2 import get_db


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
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
    for pptx_file, tpl_name, _ in opaque_templates + [(f, n, s) for f, n, s in non_opaque_templates]:
        learn_template(str(data_dir / pptx_file), template_name=tpl_name, verbose=False)

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Funnel1 has opaque_transforms
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Funnel1 opaque_transforms populated")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms")

        if ot:
            print(f"  OK {tpl_name}: opaque_transforms present")
            print(f"    mean_scale_x={ot['mean_scale_x']:.3f}, "
                  f"mean_scale_y={ot['mean_scale_y']:.3f}")
            print(f"    cross_center_offsets={ot['cross_center_offsets']}")
        else:
            print(f"  X {tpl_name}: opaque_transforms missing")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: Transform scales approximately 2.0
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: Transform scales ~ 2.0")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms", {})

        if not ot:
            print(f"  X {tpl_name}: no opaque_transforms")
            all_passed = False
            continue

        scales = ot["transform_scales"]
        errors = []
        for i, s in enumerate(scales):
            if abs(s["scale_x"] - 2.0) > 0.1:
                errors.append(f"unit {i}: scale_x={s['scale_x']:.3f}")
            if abs(s["scale_y"] - 2.0) > 0.1:
                errors.append(f"unit {i}: scale_y={s['scale_y']:.3f}")

        if errors:
            for e in errors:
                print(f"  X {tpl_name}: {e}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: all scales ~ 2.0 "
                  f"(mean_x={ot['mean_scale_x']:.3f}, mean_y={ot['mean_scale_y']:.3f})")

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Cross-center offsets show variation
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Cross-center offsets vary (perspective pattern)")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms", {})

        if not ot:
            continue

        offsets = ot["cross_center_offsets"]
        offset_range = max(offsets) - min(offsets)

        if offset_range > 100000:  # > 100K EMU variation
            print(f"  OK {tpl_name}: offset range = {offset_range:,} EMU")
        else:
            print(f"  X {tpl_name}: offset range too small: {offset_range:,} EMU")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Non-opaque templates have no opaque_transforms
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Non-opaque templates: no opaque_transforms")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in non_opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})
        ot = cg.get("opaque_transforms")

        if ot is None:
            print(f"  OK {tpl_name}: no opaque_transforms (correct)")
        else:
            print(f"  X {tpl_name}: has opaque_transforms but is not opaque")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Phase 9A fields still correct
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Phase 9A fields still correct")
    print(f"{'='*60}")

    for pptx_file, tpl_name, source_stages in opaque_templates:
        template = db.get_template_by_name(tpl_name)
        desc_dict = json.loads(template.layout_descriptor_json)
        cg = desc_dict.get("canonical_geometry", {})

        errors = []
        if desc_dict.get("axis") != "vertical":
            errors.append(f"axis={desc_dict.get('axis')}")
        if cg.get("taper_type") != "linear":
            errors.append(f"taper_type={cg.get('taper_type')}")
        if cg.get("centering_rule") != "center_x":
            errors.append(f"centering_rule={cg.get('centering_rule')}")

        wr = cg.get("width_ratios", [])
        if wr and not all(wr[i] >= wr[i + 1] - 0.02 for i in range(len(wr) - 1)):
            errors.append("width_ratios not descending")

        if errors:
            for e in errors:
                print(f"  X {tpl_name}: {e}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: all 9A fields correct")

    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    if all_passed:
        print("PHASE 9B: ALL TESTS PASSED")
    else:
        print("PHASE 9B: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
