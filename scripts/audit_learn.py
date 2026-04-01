"""Audit learn accuracy — compare what flatten extracts vs what learn captures.

For each test file, this script:
1. Detects and learns the template
2. Inventories ALL metadata properties across stages and companions
3. Shows which properties are learned (fitted/stored) vs dropped
4. Checks that learned progressions actually reproduce source values
5. Validates companion property capture completeness
6. Produces a per-file accuracy scorecard

Usage:
    python scripts/audit_learn.py D:/Infotrain/Upload/f1.pptx
    python scripts/audit_learn.py D:/Infotrain/Upload/*.pptx
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pptx import Presentation

from detect import detect_slide_genome
from detect.types import DetectionResult
from learn import learn_template
from learn.property_fitter import evaluate_progression
from learn.types import TemplateSpec


# Properties that are structural identity (preserved in XML blob clone)
# — these SHOULD NOT be learned as progressions
STRUCTURAL_PROPS = {
    "name", "shape_id", "has_custgeom", "path_signature",
    "has_text", "frame_type", "image_fill",
    "child_sp_count", "child_grp_count", "child_total",
    "cxn_start_id", "cxn_start_site", "cxn_end_id", "cxn_end_site",
    # Formatting preserved in XML blob via clone (Rule 9):
    "paragraph_props", "text_body_props",
    # Structural shape identity — varying across companions is expected
    # (different shape types within a companion group), preserved in XML:
    "fill_type", "preset_geom",
}

# Properties stamped by vision (detection metadata, not slide data)
VISION_PROPS = {
    "vision_role", "vision_purpose", "vision_pattern", "vision_stage_n",
}

# Properties that are constant by nature across stages
# (if they vary, it's unusual but should still be captured)
TYPICALLY_CONSTANT = {
    "preset_geom", "fill_type",
}

# Mapping from metadata key to learn progression key(s)
META_TO_PROG = {
    "fill_color": ["fill_color"],
    "fill_type": ["fill_type"],
    "preset_geom": ["preset_geom"],
    "text_content": ["text_content"],
    "outline": ["outline_width", "outline_color", "outline_dash"],
    "effects": ["effect_shadow", "effect_glow", "effect_reflection",
                "effect_softEdge", "shadow_blur"],
    "gradient": ["gradient_angle", "gradient_stops"],
    "adjustment_params": ["adjustment_params"],
    # text_runs varies whenever text_content differs (already captured
    # separately). Font properties within text_runs are extracted
    # individually as font_size_pt, font_color, etc. The compound
    # text_runs structure itself need not be a separate progression.
    "text_runs": ["font_size_pt", "font_family", "font_color",
                  "font_bold", "font_italic", "text_content"],
    "text_body_props": [],  # preserved in XML blob
    "paragraph_props": [],  # preserved in XML blob
}


def audit_file(pptx_path: str) -> dict:
    """Run full learn accuracy audit on a single file."""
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
    }

    # --- 1. Stage property inventory ---
    # What metadata keys exist across stage elements, and do they vary?
    stage_props = _inventory_stage_properties(det.stages)
    report["stage_property_inventory"] = stage_props

    # --- 2. Which properties are learned? ---
    learned_prog_keys = set(spec.progressions.keys())
    # Add spatial progressions
    for sp_name in ("position_x", "position_y", "size_cx", "size_cy", "rotation"):
        prog = getattr(spec, sp_name)
        if prog.fit_type != "constant":
            learned_prog_keys.add(sp_name)

    report["learned_progressions"] = sorted(learned_prog_keys)

    # --- 3. Property coverage analysis ---
    coverage = _analyze_coverage(stage_props, learned_prog_keys)
    report["coverage"] = coverage

    # --- 4. Companion property audit ---
    comp_audit = _audit_companions(det.companions, spec.companions)
    report["companion_audit"] = comp_audit

    # --- 5. Variable completeness ---
    var_audit = _audit_variables(spec, det, n)
    report["variable_audit"] = var_audit

    # --- 6. Roundtrip accuracy for all learned progressions ---
    roundtrip = _check_all_roundtrips(spec, n)
    report["roundtrip"] = roundtrip

    # --- 7. Accuracy score ---
    report["score"] = _compute_score(report)

    return report


def _inventory_stage_properties(
    stages: List[List],
) -> Dict[str, dict]:
    """Inventory all metadata properties across stages."""
    inventory = {}
    n = len(stages)

    # Collect all metadata keys from all stage elements
    all_keys: Set[str] = set()
    for stage_els in stages:
        for el in stage_els:
            all_keys.update(el.metadata.keys())

    for key in sorted(all_keys):
        # Extract per-stage values (from largest element)
        per_stage = []
        for stage_els in stages:
            sorted_els = sorted(stage_els, key=lambda e: e.bbox.area,
                                reverse=True)
            val = None
            for el in sorted_els:
                v = el.metadata.get(key)
                if v is not None and v != "" and v != [] and v != {}:
                    val = v
                    break
            per_stage.append(val)

        # Classify
        non_none = [v for v in per_stage if v is not None]
        if not non_none:
            varies = False
        elif len(non_none) == 1:
            varies = False
        else:
            varies = not all(_values_equal(v, non_none[0]) for v in non_none[1:])

        # Determine category
        if key in STRUCTURAL_PROPS:
            category = "structural"
        elif key in VISION_PROPS:
            category = "vision_metadata"
        elif key in TYPICALLY_CONSTANT and not varies:
            category = "constant"
        elif varies:
            category = "varying"
        else:
            category = "constant"

        # Summarize values
        if isinstance(non_none[0] if non_none else None, (dict, list)):
            summary = f"{type(non_none[0]).__name__}[{len(non_none)}]"
        else:
            summary = str(per_stage)

        inventory[key] = {
            "varies": varies,
            "category": category,
            "present_count": len(non_none),
            "total_stages": n,
            "summary": summary[:120],
        }

    return inventory


def _values_equal(a: Any, b: Any) -> bool:
    """Compare values, handling dicts and lists."""
    if type(a) != type(b):
        return False
    if isinstance(a, dict):
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    if isinstance(a, list):
        return json.dumps(a) == json.dumps(b)
    return a == b


def _analyze_coverage(
    stage_props: Dict[str, dict],
    learned_keys: Set[str],
) -> dict:
    """Analyze which varying properties are captured vs dropped."""
    varying = {k: v for k, v in stage_props.items()
               if v["category"] == "varying"}
    structural = {k: v for k, v in stage_props.items()
                  if v["category"] == "structural"}
    constant = {k: v for k, v in stage_props.items()
                if v["category"] == "constant"}
    vision = {k: v for k, v in stage_props.items()
              if v["category"] == "vision_metadata"}

    # For each varying property, check if it maps to a learned progression
    captured = {}
    dropped = {}
    for key, info in varying.items():
        prog_keys = META_TO_PROG.get(key, [])
        if not prog_keys:
            # No mapping defined — check if key itself is in learned
            if key in learned_keys:
                captured[key] = info
            else:
                dropped[key] = info
        else:
            # Check if any mapped progression key was learned
            matched = [pk for pk in prog_keys if pk in learned_keys]
            if matched:
                captured[key] = {**info, "learned_as": matched}
            else:
                dropped[key] = {**info, "expected_as": prog_keys}

    n_varying = len(varying)
    n_captured = len(captured)

    return {
        "total_properties": len(stage_props),
        "structural": len(structural),
        "constant": len(constant),
        "vision_metadata": len(vision),
        "varying": n_varying,
        "captured": n_captured,
        "dropped": len(dropped),
        "capture_rate": f"{n_captured / n_varying * 100:.0f}%" if n_varying else "N/A",
        "captured_detail": captured,
        "dropped_detail": dropped,
    }


def _audit_companions(
    det_companions: list,
    spec_companions: list,
) -> dict:
    """Audit companion property capture."""
    if not det_companions:
        return {"count": 0, "note": "No companions detected"}

    # Inventory all metadata keys across companions
    all_comp_keys: Set[str] = set()
    for comp in det_companions:
        all_comp_keys.update(comp.element.metadata.keys())

    # Remove structural/vision keys
    prop_keys = all_comp_keys - STRUCTURAL_PROPS - VISION_PROPS

    # Check which varying properties are captured in CompanionSpec progressions
    spec_prog_keys: Set[str] = set()
    for cs in spec_companions:
        spec_prog_keys.update(cs.progressions.keys())

    # Find properties that vary across companions
    varying_keys = set()
    for key in prop_keys:
        vals = [comp.element.metadata.get(key) for comp in det_companions]
        non_none = [v for v in vals if v is not None and v != "" and v != {} and v != []]
        if len(non_none) >= 2 and not all(
                _values_equal(v, non_none[0]) for v in non_none[1:]):
            varying_keys.add(key)

    return {
        "total_companions": len(det_companions),
        "spec_companions": len(spec_companions),
        "all_metadata_keys": sorted(prop_keys),
        "varying_keys": sorted(varying_keys),
        "captured_prog_keys": sorted(spec_prog_keys),
        "missing": sorted(varying_keys - spec_prog_keys
                         - {"text_content", "fill_color"}  # basic ones always attempted
                         - STRUCTURAL_PROPS - VISION_PROPS),
    }


def _audit_variables(spec: TemplateSpec, det: DetectionResult, n: int) -> dict:
    """Audit variable property completeness."""
    roles = Counter(v.element_role for v in spec.variables)
    stages_with_labels = set(
        v.stage_index for v in spec.variables
        if v.element_role == "stage_label" and v.stage_index is not None)
    stages_with_colors = set(
        v.stage_index for v in spec.variables
        if v.element_role == "stage_color" and v.stage_index is not None)

    return {
        "total": len(spec.variables),
        "by_role": dict(roles),
        "has_title": roles.get("title", 0) > 0,
        "label_coverage": f"{len(stages_with_labels)}/{n}",
        "color_coverage": f"{len(stages_with_colors)}/{n}",
        "missing_label_stages": sorted(set(range(n)) - stages_with_labels),
        "missing_color_stages": sorted(set(range(n)) - stages_with_colors),
    }


def _check_all_roundtrips(spec: TemplateSpec, n: int) -> dict:
    """Check roundtrip accuracy for all learned progressions."""
    results = {}

    # Spatial
    for sp_name in ("position_x", "position_y", "size_cx", "size_cy"):
        prog = getattr(spec, sp_name)
        if prog.source_values:
            max_err = 0.0
            for i in range(n):
                predicted = evaluate_progression(prog, i, n)
                actual = prog.source_values[i]
                if actual != 0:
                    err = abs(predicted - actual) / abs(actual)
                else:
                    err = abs(predicted - actual)
                max_err = max(max_err, err)
            results[sp_name] = {
                "fit": prog.fit_type,
                "max_err_pct": f"{max_err:.6%}",
                "pass": max_err < 0.001,
            }

    # Property progressions
    for prop_name, prog in spec.progressions.items():
        if not prog.source_values:
            continue
        mismatches = 0
        for i in range(min(n, len(prog.source_values))):
            predicted = evaluate_progression(prog, i, n)
            actual = prog.source_values[i]
            if predicted != actual:
                mismatches += 1
        results[prop_name] = {
            "fit": prog.fit_type,
            "match": f"{n - mismatches}/{n}",
            "pass": mismatches == 0,
        }

    n_pass = sum(1 for r in results.values() if r["pass"])
    return {
        "total_checked": len(results),
        "all_pass": n_pass,
        "failures": {k: v for k, v in results.items() if not v["pass"]},
        "detail": results,
    }


def _compute_score(report: dict) -> dict:
    """Compute overall accuracy score."""
    scores = {}

    # 1. Spatial roundtrip (30 points)
    rt = report["roundtrip"]
    spatial_keys = {"position_x", "position_y", "size_cx", "size_cy"}
    spatial_checked = {k: v for k, v in rt["detail"].items() if k in spatial_keys}
    if spatial_checked:
        spatial_pass = sum(1 for v in spatial_checked.values() if v["pass"])
        scores["spatial_roundtrip"] = int(30 * spatial_pass / len(spatial_checked))
    else:
        scores["spatial_roundtrip"] = 30

    # 2. Property coverage (25 points)
    cov = report["coverage"]
    if cov["varying"] > 0:
        rate = cov["captured"] / cov["varying"]
        scores["property_coverage"] = int(25 * rate)
    else:
        scores["property_coverage"] = 25

    # 3. Property roundtrip (20 points)
    prop_checked = {k: v for k, v in rt["detail"].items() if k not in spatial_keys}
    if prop_checked:
        prop_pass = sum(1 for v in prop_checked.values() if v["pass"])
        scores["property_roundtrip"] = int(20 * prop_pass / len(prop_checked))
    else:
        scores["property_roundtrip"] = 20

    # 4. Variable completeness (15 points)
    va = report["variable_audit"]
    var_score = 0
    if va["has_title"]:
        var_score += 5
    n = report["stages"]
    label_count = n - len(va["missing_label_stages"])
    if n > 0:
        var_score += int(5 * label_count / n)
    color_count = n - len(va["missing_color_stages"])
    if n > 0:
        var_score += int(5 * color_count / n)
    scores["variable_completeness"] = var_score

    # 5. Companion completeness (10 points)
    ca = report["companion_audit"]
    if ca.get("total_companions", 0) > 0:
        missing = len(ca.get("missing", []))
        varying = len(ca.get("varying_keys", []))
        if varying > 0:
            scores["companion_completeness"] = int(10 * (1 - missing / varying))
        else:
            scores["companion_completeness"] = 10
    else:
        scores["companion_completeness"] = 10

    total = sum(scores.values())
    scores["TOTAL"] = total
    return scores


def print_audit(report: dict) -> None:
    """Print audit report."""
    name = report["name"]

    if report.get("skip"):
        print(f"\n{'='*70}")
        print(f"  {name}: SKIPPED ({report['reason']})")
        print(f"{'='*70}")
        return

    score = report["score"]
    total = score["TOTAL"]
    grade = ("A+" if total >= 95 else "A" if total >= 90
             else "B" if total >= 80 else "C" if total >= 70
             else "D" if total >= 60 else "F")

    print(f"\n{'='*70}")
    print(f"  {name}: {grade} ({total}/100)  "
          f"({report['stages']} stages, {report['pattern']})")
    print(f"{'='*70}")

    # Score breakdown
    print(f"\n  Score Breakdown:")
    for k, v in score.items():
        if k == "TOTAL":
            continue
        label = k.replace("_", " ").title()
        max_pts = {"spatial_roundtrip": 30, "property_coverage": 25,
                   "property_roundtrip": 20, "variable_completeness": 15,
                   "companion_completeness": 10}[k]
        bar = "#" * v + "." * (max_pts - v)
        print(f"    {label:28s} {v:2d}/{max_pts:2d}  [{bar}]")
    print(f"    {'':28s} {total:2d}/100")

    # Property coverage
    cov = report["coverage"]
    print(f"\n  Property Coverage: {cov['capture_rate']} "
          f"({cov['captured']}/{cov['varying']} varying properties captured)")

    if cov["dropped_detail"]:
        print(f"    Dropped varying properties:")
        for key, info in cov["dropped_detail"].items():
            expected = info.get("expected_as", ["(no mapping)"])
            print(f"      - {key}: expected as {expected}")

    # Companion audit
    ca = report["companion_audit"]
    if ca.get("total_companions", 0) > 0:
        print(f"\n  Companions: {ca['total_companions']} detected -> "
              f"{ca['spec_companions']} specs")
        if ca.get("varying_keys"):
            print(f"    Varying properties: {', '.join(ca['varying_keys'])}")
        if ca.get("captured_prog_keys"):
            print(f"    Captured as progressions: "
                  f"{', '.join(ca['captured_prog_keys'])}")
        if ca.get("missing"):
            print(f"    MISSING from learn: {', '.join(ca['missing'])}")

    # Variable audit
    va = report["variable_audit"]
    print(f"\n  Variables: {va['total']} total")
    for role, count in sorted(va["by_role"].items()):
        print(f"    {role}: {count}")
    if va["missing_label_stages"]:
        print(f"    Missing labels: stages {va['missing_label_stages']}")
    if va["missing_color_stages"]:
        print(f"    Missing colors: stages {va['missing_color_stages']}")

    # Roundtrip
    rt = report["roundtrip"]
    failures = rt.get("failures", {})
    if failures:
        print(f"\n  Roundtrip Failures:")
        for k, v in failures.items():
            print(f"    X {k}: fit={v['fit']} "
                  f"{v.get('max_err_pct', v.get('match', ''))}")
    else:
        print(f"\n  Roundtrip: ALL PASS ({rt['all_pass']}/{rt['total_checked']})")


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/audit_learn.py <pptx_path>...")
        sys.exit(1)

    paths = sys.argv[1:]
    reports = []

    for path in paths:
        if not Path(path).exists():
            print(f"File not found: {path}")
            continue
        report = audit_file(path)
        print_audit(report)
        reports.append(report)

    # Summary
    if len(reports) > 1:
        scores = [r["score"]["TOTAL"] for r in reports if not r.get("skip")]
        if scores:
            avg = sum(scores) / len(scores)
            print(f"\n{'='*70}")
            print(f"  SUMMARY: {len(scores)} files, "
                  f"avg score {avg:.0f}/100")
            score_strs = [f"{r['name']}={r['score']['TOTAL']}"
                         for r in reports if not r.get("skip")]
            print(f"  Scores: {', '.join(score_strs)}")
            print(f"{'='*70}")


if __name__ == "__main__":
    main()
