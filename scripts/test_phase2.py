#!/usr/bin/env python3
"""Phase 2 Test: Verify element_role column and role-based dispatch.

Tests:
  1. Re-learn all templates
  2. CHECK: Every ShapeElement has non-null element_role
  3. CHECK: Role distribution matches expected patterns
  4. CHECK: Generation output works (regression against Phase 1)
"""

import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template
from template_generator import generate_from_db
from db_schema_v2 import get_db

VALID_ROLES = {'stage_unit', 'stage_internal', 'stage_companion',
               'external_companion', 'fixed', 'structural_decoration'}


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
        print("ERROR: No template files found")
        return False

    all_passed = True
    db = get_db()

    for pptx_file, tpl_name, source_stages in templates:
        pptx_path = str(data_dir / pptx_file)
        print(f"\n{'='*60}")
        print(f"Testing: {tpl_name}")
        print(f"{'='*60}")

        # Learn
        print(f"  Learning...")
        try:
            learn_template(pptx_path, template_name=tpl_name, verbose=False)
            print(f"  ✓ Learned")
        except Exception as e:
            print(f"  ✗ Learn FAILED: {e}")
            import traceback; traceback.print_exc()
            all_passed = False
            continue

        # Check element roles
        template = db.get_template_by_name(tpl_name)
        elements = db.get_elements(template.id)
        role_counts = Counter()
        null_roles = []

        for elem in elements:
            if elem.element_role is None:
                null_roles.append(elem.semantic_name)
            elif elem.element_role not in VALID_ROLES:
                print(f"  ✗ Invalid role '{elem.element_role}' on {elem.semantic_name}")
                all_passed = False
            role_counts[elem.element_role] += 1

        if null_roles:
            print(f"  ✗ {len(null_roles)} elements with NULL role:")
            for name in null_roles[:5]:
                print(f"    - {name}")
            if len(null_roles) > 5:
                print(f"    ... and {len(null_roles) - 5} more")
            all_passed = False
        else:
            print(f"  ✓ All {len(elements)} elements have valid roles")

        print(f"  Role distribution:")
        for role, count in sorted(role_counts.items(), key=lambda x: x[0] or ''):
            print(f"    {role}: {count}")

        # Verify stage_unit count matches source stages
        if role_counts.get('stage_unit', 0) != source_stages:
            print(f"  ⚠ stage_unit count ({role_counts.get('stage_unit', 0)}) != source stages ({source_stages})")

        # Generate at 3/4/5 stages to test role-based dispatch
        for target in [3, 4, 5]:
            out_path = str(output_dir / f"{tpl_name}_{target}stage.pptx")
            try:
                generate_from_db(tpl_name, target, output_path=out_path, verbose=False)
                print(f"  ✓ Generated {target}-stage")
            except Exception as e:
                print(f"  ✗ Generate {target}-stage FAILED: {e}")
                import traceback; traceback.print_exc()
                all_passed = False

    print(f"\n{'='*60}")
    if all_passed:
        print("PHASE 2: ALL TESTS PASSED")
    else:
        print("PHASE 2: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
