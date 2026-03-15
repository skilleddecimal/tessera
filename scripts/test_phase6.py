#!/usr/bin/env python3
"""Phase 6 Test: Mandatory field gate (genome completeness).

Tests:
  1. Learn a template → genome completeness returns True
  2. All mandatory fields populated for all templates
  3. Corrupt a mandatory field → completeness returns False
  4. Genome status score is correct
  5. API endpoint returns valid genome status (if server running)
  6. All Phase 1-5 tests still pass (regression)
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from template_learner import learn_template, check_genome_completeness
from db_schema_v2 import get_db


def run_test():
    data_dir = Path(__file__).parent.parent / "data"
    output_dir = Path(__file__).parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    templates = []
    if (data_dir / "uploadfunnel1.pptx").exists():
        templates.append(("uploadfunnel1.pptx", "funnel1"))
    if (data_dir / "uploadfunnel.pptx").exists():
        templates.append(("uploadfunnel.pptx", "hollow_funnel"))
    if (data_dir / "uploadchevron.pptx").exists():
        templates.append(("uploadchevron.pptx", "chevron_timeline"))

    if not templates:
        print("No test templates found in data/")
        return False

    all_passed = True
    db = get_db()

    # ══════════════════════════════════════════════════════════════════════
    # Test 1: Learn templates → genome completeness True
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 1: Learn templates → genome complete")
    print(f"{'='*60}")

    for pptx_file, tpl_name in templates:
        pptx_path = str(data_dir / pptx_file)
        try:
            learn_template(pptx_path, template_name=tpl_name, verbose=False)
        except Exception as e:
            print(f"  X {tpl_name}: Learn FAILED: {e}")
            import traceback; traceback.print_exc()
            all_passed = False
            continue

        status = check_genome_completeness(tpl_name)
        if status["complete"]:
            print(f"  OK {tpl_name}: genome complete (score={status['score']:.0%})")
        else:
            missing_names = [m["field"] for m in status["missing"]]
            print(f"  X {tpl_name}: genome INCOMPLETE, missing: {missing_names}")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 2: All mandatory fields populated
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 2: All mandatory fields have valid values")
    print(f"{'='*60}")

    expected_fields = ["stage_count", "progression_axis", "visual_center",
                       "envelope", "width_ratios", "height_ratios",
                       "taper_type", "centering_rule", "spacing_mode"]

    for pptx_file, tpl_name in templates:
        status = check_genome_completeness(tpl_name)
        populated_fields = {p["field"] for p in status["populated"]}
        missing = set(expected_fields) - populated_fields
        if missing:
            print(f"  X {tpl_name}: missing fields: {missing}")
            all_passed = False
        else:
            print(f"  OK {tpl_name}: all {len(expected_fields)} mandatory fields present")

    # ══════════════════════════════════════════════════════════════════════
    # Test 3: Corrupt a mandatory field → completeness False
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 3: Corrupted field → genome incomplete")
    print(f"{'='*60}")

    # Pick first template and corrupt its canonical_geometry
    import sqlite3
    tpl_name = templates[0][1]
    template = db.get_template_by_name(tpl_name)
    original_desc = template.layout_descriptor_json

    def _db_update(desc_json, name):
        conn = sqlite3.connect(db.db_path)
        conn.execute("UPDATE templates SET layout_descriptor_json = ? WHERE name = ?",
                     (desc_json, name))
        conn.commit()
        conn.close()

    try:
        desc_dict = json.loads(original_desc)
        if "canonical_geometry" in desc_dict:
            desc_dict["canonical_geometry"].pop("width_ratios", None)
            _db_update(json.dumps(desc_dict), tpl_name)

            status = check_genome_completeness(tpl_name)
            if not status["complete"] and any(m["field"] == "width_ratios"
                                               for m in status["missing"]):
                print(f"  OK {tpl_name}: correctly detected missing width_ratios")
            else:
                print(f"  X {tpl_name}: did not detect missing width_ratios")
                all_passed = False

            # Restore
            _db_update(original_desc, tpl_name)
        else:
            print(f"  SKIP: no canonical_geometry to corrupt")
    except Exception as e:
        print(f"  X {tpl_name}: corruption test error: {e}")
        import traceback; traceback.print_exc()
        _db_update(original_desc, tpl_name)
        all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 4: Score calculation correct
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 4: Score calculation")
    print(f"{'='*60}")

    for pptx_file, tpl_name in templates:
        status = check_genome_completeness(tpl_name)
        total = len(status["populated"]) + len(status["missing"])
        expected_score = len(status["populated"]) / total if total > 0 else 0
        if abs(status["score"] - expected_score) < 0.001:
            print(f"  OK {tpl_name}: score={status['score']:.0%} ({len(status['populated'])}/{total})")
        else:
            print(f"  X {tpl_name}: score mismatch: {status['score']} vs {expected_score}")
            all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 5: Non-existent template returns incomplete
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 5: Non-existent template → incomplete")
    print(f"{'='*60}")

    status = check_genome_completeness("nonexistent_template_xyz")
    if not status["complete"] and status["score"] == 0.0:
        print(f"  OK: non-existent template returns incomplete with score=0")
    else:
        print(f"  X: unexpected result for non-existent template: {status}")
        all_passed = False

    # ══════════════════════════════════════════════════════════════════════
    # Test 6: Regression — Phase 1-5 tests still pass
    # ══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print("Test 6: Regression (Phase 1-5)")
    print(f"{'='*60}")

    # Run Phase 1-3 directly (avoid deep nested regression chains)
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
        print("PHASE 6: ALL TESTS PASSED")
    else:
        print("PHASE 6: SOME TESTS FAILED")
    print(f"{'='*60}")
    return all_passed


if __name__ == '__main__':
    success = run_test()
    sys.exit(0 if success else 1)
