"""Validate the learn phase — roundtrip fidelity + coverage checks.

For each test file:
1. Detect → Learn → evaluate learned model at source N
2. Check spatial roundtrip: do position/size progressions reproduce originals?
3. Check property roundtrip: do color/font progressions reproduce originals?
4. Check coverage: stage + companion + fixed = all elements?
5. Check companion consistency: are offsets stable across stages?
6. Check variable completeness: every title/label/color has a variable?

Usage:
    python scripts/validate_learn.py D:/Infotrain/Upload/f1.pptx
    python scripts/validate_learn.py D:/Infotrain/Upload/*.pptx
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pptx import Presentation

from detect import detect_slide_genome
from detect.types import DetectionResult
from learn import learn_template
from learn.property_fitter import evaluate_progression
from learn.types import TemplateSpec


def validate_roundtrip(
    pptx_path: str,
) -> dict:
    """Run full roundtrip validation on a single file."""
    name = Path(pptx_path).stem
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    w, h = prs.slide_width, prs.slide_height

    # Detect
    result = detect_slide_genome(
        sp_tree, w, h, pptx_path=pptx_path, slide=slide)
    det = result.detection

    if len(det.stages) < 2:
        return {"name": name, "skip": True, "reason": "< 2 stages"}

    # Learn
    spec = learn_template(det, det.all_elements, w, h, enriched=result)
    n = spec.source_stage_count

    report = {
        "name": name,
        "stages": n,
        "pattern": spec.pattern_type,
        "errors": [],
        "warnings": [],
        "checks": {},
    }

    # --- Check 1: Spatial roundtrip ---
    spatial_errors = []
    for prog_name, prog in [
        ("position_x", spec.position_x),
        ("position_y", spec.position_y),
        ("size_cx", spec.size_cx),
        ("size_cy", spec.size_cy),
    ]:
        source_vals = prog.source_values
        if not source_vals:
            continue

        max_err = 0.0
        for i in range(n):
            predicted = evaluate_progression(prog, i, n)
            actual = source_vals[i]
            if actual != 0:
                err = abs(predicted - actual) / abs(actual)
            else:
                err = abs(predicted - actual)
            max_err = max(max_err, err)

        status = "PASS" if max_err < 0.001 else (
            "WARN" if max_err < 0.01 else "FAIL")
        spatial_errors.append((prog_name, prog.fit_type, max_err, status))

        if status == "FAIL":
            report["errors"].append(
                f"Spatial {prog_name}: max error {max_err:.4%} "
                f"(fit={prog.fit_type})")
        elif status == "WARN":
            report["warnings"].append(
                f"Spatial {prog_name}: max error {max_err:.4%}")

    report["checks"]["spatial_roundtrip"] = spatial_errors

    # --- Check 2: Property roundtrip ---
    prop_errors = []
    for prop_name, prog in spec.progressions.items():
        source_vals = prog.source_values
        if not source_vals:
            continue

        mismatches = 0
        for i in range(min(n, len(source_vals))):
            predicted = evaluate_progression(prog, i, n)
            actual = source_vals[i]
            if predicted != actual:
                # For colors, exact match is required
                mismatches += 1

        status = "PASS" if mismatches == 0 else (
            "WARN" if mismatches <= 1 else "FAIL")
        prop_errors.append((prop_name, prog.fit_type, mismatches, n, status))

        if status == "FAIL":
            report["errors"].append(
                f"Property {prop_name}: {mismatches}/{n} mismatches "
                f"(fit={prog.fit_type})")

    report["checks"]["property_roundtrip"] = prop_errors

    # --- Check 3: Element coverage ---
    stage_indices = set()
    for stage in det.stages:
        for el in stage:
            stage_indices.add(el.index)

    comp_indices = {c.element.index for c in det.companions}
    conn_indices = {c.element.index for c in det.connectors}
    fixed_indices = {el.index for el in det.fixed}

    classified = stage_indices | comp_indices | conn_indices | fixed_indices
    all_indices = {el.index for el in det.all_elements}
    unclassified = all_indices - classified
    double_counted = (
        (stage_indices & comp_indices)
        | (stage_indices & fixed_indices)
        | (comp_indices & fixed_indices)
    )

    coverage = len(classified) / len(all_indices) if all_indices else 1.0
    report["checks"]["coverage"] = {
        "total": len(all_indices),
        "classified": len(classified),
        "coverage_pct": coverage * 100,
        "unclassified": sorted(unclassified),
        "double_counted": sorted(double_counted),
    }

    if unclassified:
        report["warnings"].append(
            f"Coverage: {len(unclassified)} unclassified elements: "
            f"{sorted(unclassified)}")
    if double_counted:
        report["errors"].append(
            f"Coverage: {len(double_counted)} double-counted elements: "
            f"{sorted(double_counted)}")

    # --- Check 4: Companion offset consistency ---
    # Group companions by purpose and check offset variance
    from learn.relationship_mapper import _normalize_purpose
    purpose_groups = {}
    for comp in det.companions:
        purpose = comp.element.metadata.get("vision_purpose", "")
        key = _normalize_purpose(purpose) if purpose else str(comp.element.index)
        purpose_groups.setdefault(key, []).append(comp)

    inconsistent_groups = []
    for key, group in purpose_groups.items():
        if len(group) < 2:
            continue
        offsets_x = [c.offset_x for c in group]
        offsets_y = [c.offset_y for c in group]
        range_x = max(offsets_x) - min(offsets_x)
        range_y = max(offsets_y) - min(offsets_y)
        if range_x > 2.0 or range_y > 2.0:
            inconsistent_groups.append(
                (key, len(group), range_x, range_y))

    report["checks"]["companion_consistency"] = {
        "groups": len(purpose_groups),
        "inconsistent": inconsistent_groups,
    }
    for key, count, rx, ry in inconsistent_groups:
        report["warnings"].append(
            f"Companion '{key}' ({count}x): offset spread "
            f"x={rx:.1f} y={ry:.1f}")

    # --- Check 5: Variable completeness ---
    has_title = any(v.element_role == "title" for v in spec.variables)
    stage_labels = [v for v in spec.variables
                    if v.element_role == "stage_label"]
    stage_colors = [v for v in spec.variables
                    if v.element_role == "stage_color"]
    stages_with_labels = set(
        v.stage_index for v in stage_labels if v.stage_index is not None)
    stages_with_colors = set(
        v.stage_index for v in stage_colors if v.stage_index is not None)

    missing_labels = set(range(n)) - stages_with_labels
    missing_colors = set(range(n)) - stages_with_colors

    report["checks"]["variables"] = {
        "total": len(spec.variables),
        "has_title": has_title,
        "stage_labels": len(stage_labels),
        "stage_colors": len(stage_colors),
        "missing_label_stages": sorted(missing_labels),
        "missing_color_stages": sorted(missing_colors),
    }

    if not has_title:
        report["warnings"].append("No title variable identified")
    if missing_labels and len(missing_labels) < n:
        report["warnings"].append(
            f"Stage labels missing for stages: {sorted(missing_labels)}")

    # --- Check 6: XML blob validity ---
    empty_blobs = sum(1 for b in spec.stage_xml_blobs if not b)
    report["checks"]["xml_blobs"] = {
        "count": len(spec.stage_xml_blobs),
        "empty": empty_blobs,
    }
    if empty_blobs:
        report["errors"].append(
            f"XML blobs: {empty_blobs}/{len(spec.stage_xml_blobs)} empty")

    return report


def print_report(report: dict) -> None:
    """Print a validation report."""
    name = report["name"]

    if report.get("skip"):
        print(f"\n{'='*60}")
        print(f"  {name}: SKIPPED ({report['reason']})")
        print(f"{'='*60}")
        return

    n_errors = len(report["errors"])
    n_warnings = len(report["warnings"])
    status = ("PASS" if n_errors == 0 and n_warnings == 0
              else "WARN" if n_errors == 0 else "FAIL")

    print(f"\n{'='*60}")
    print(f"  {name}: {status}  "
          f"({report['stages']} stages, {report['pattern']})")
    print(f"{'='*60}")

    # Spatial roundtrip
    print("\n  Spatial Roundtrip:")
    for prop, fit, err, st in report["checks"]["spatial_roundtrip"]:
        icon = {
            "PASS": "+", "WARN": "~", "FAIL": "X"
        }[st]
        print(f"    [{icon}] {prop:12s} fit={fit:16s} "
              f"max_err={err:.6%}")

    # Property roundtrip
    if report["checks"]["property_roundtrip"]:
        print("\n  Property Roundtrip:")
        for prop, fit, mm, total, st in report["checks"]["property_roundtrip"]:
            icon = {"PASS": "+", "WARN": "~", "FAIL": "X"}[st]
            print(f"    [{icon}] {prop:16s} fit={fit:16s} "
                  f"match={total-mm}/{total}")

    # Coverage
    cov = report["checks"]["coverage"]
    print(f"\n  Coverage: {cov['coverage_pct']:.0f}% "
          f"({cov['classified']}/{cov['total']})")
    if cov["unclassified"]:
        print(f"    Unclassified: {cov['unclassified']}")
    if cov["double_counted"]:
        print(f"    Double-counted: {cov['double_counted']}")

    # Companion consistency
    cc = report["checks"]["companion_consistency"]
    n_incon = len(cc["inconsistent"])
    print(f"\n  Companion Groups: {cc['groups']} "
          f"({n_incon} inconsistent)")
    for key, count, rx, ry in cc["inconsistent"]:
        print(f"    [{count}x] {key}: spread x={rx:.1f} y={ry:.1f}")

    # Variables
    vr = report["checks"]["variables"]
    print(f"\n  Variables: {vr['total']} total"
          f"  title={'Y' if vr['has_title'] else 'N'}"
          f"  labels={vr['stage_labels']}"
          f"  colors={vr['stage_colors']}")
    if vr["missing_label_stages"]:
        print(f"    Missing labels: stages {vr['missing_label_stages']}")
    if vr["missing_color_stages"]:
        print(f"    Missing colors: stages {vr['missing_color_stages']}")

    # XML blobs
    xb = report["checks"]["xml_blobs"]
    empty = xb['empty']
    blob_status = 'OK' if empty == 0 else f'{empty} EMPTY'
    print(f"\n  XML Blobs: {xb['count']} ({blob_status})")

    # Summary
    if report["errors"]:
        print(f"\n  ERRORS:")
        for e in report["errors"]:
            print(f"    X {e}")
    if report["warnings"]:
        print(f"\n  WARNINGS:")
        for w in report["warnings"]:
            print(f"    ~ {w}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/validate_learn.py <pptx_path>...")
        sys.exit(1)

    paths = sys.argv[1:]
    total_pass = 0
    total_warn = 0
    total_fail = 0

    for path in paths:
        if not Path(path).exists():
            print(f"File not found: {path}")
            continue

        report = validate_roundtrip(path)
        print_report(report)

        if report.get("skip"):
            continue
        elif report["errors"]:
            total_fail += 1
        elif report["warnings"]:
            total_warn += 1
        else:
            total_pass += 1

    print(f"\n{'='*60}")
    print(f"  SUMMARY: {total_pass} PASS, {total_warn} WARN, "
          f"{total_fail} FAIL")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
