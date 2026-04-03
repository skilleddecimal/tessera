"""Stress test: trace PPTX files through the full pipeline.

Compares OLD approach (geometric overrides) vs NEW approach (anomaly
detection + revalidation loop). Reports on each phase.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect.genome import build_genome_for_slide
from detect.genome_convert import (
    vision_to_roles,
    _validate_and_repair_roles,
)
from detect.revalidate import detect_anomalies, build_revalidation_prompt
from detect.types import CompanionRecord, ElementRecord


def _stage_summary(stages, companions, connectors, fixed) -> str:
    comp_by_stage = {}
    for c in companions:
        comp_by_stage.setdefault(c.anchor_stage, []).append(c)
    parts = [f"{len(stages)} stages"]
    for i, s in enumerate(stages):
        n_comp = len(comp_by_stage.get(i, []))
        parts.append(f"  S{i+1}: {len(s)} els, {n_comp} companions")
    parts.append(f"{len(connectors)} connectors, {len(fixed)} fixed")
    return "\n".join(parts)


def _comp_distribution(comps, n_stages):
    counts = [0] * n_stages
    for c in comps:
        if 0 <= c.anchor_stage < n_stages:
            counts[c.anchor_stage] += 1
    return counts


def run_stress_test(pptx_path: str):
    from pptx import Presentation
    from detect.vision import pptx_slide_to_image, analyze_slide_with_genome

    print("=" * 70)
    print(f"STRESS TEST: {Path(pptx_path).name}")
    print("=" * 70)

    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    slide_w = prs.slide_width
    slide_h = prs.slide_height

    # Build genome
    elements, genome_text, smartart_extra = build_genome_for_slide(
        sp_tree, slide_w, slide_h, slide)
    all_elements = list(elements) + list(smartart_extra)
    print(f"Elements: {len(all_elements)}")

    # Vision Pass 1
    image_bytes = pptx_slide_to_image(pptx_path, 0)
    if image_bytes is None:
        print("ERROR: Could not render slide image")
        return

    print("Calling vision...")
    vision_result, vision_provider = analyze_slide_with_genome(
        image_bytes, genome_text)
    if vision_result is None:
        print("ERROR: Vision returned None")
        return

    print(f"Provider: {vision_provider}")

    # Find primary pattern
    patterns = vision_result.get('patterns', [])
    primary_pattern = None
    for pat in patterns:
        if pat.get('nested_inside', 'top-level') == 'top-level':
            if primary_pattern is None:
                primary_pattern = pat
            print(f"  Pattern: {pat.get('name','?')} ({pat.get('type','?')}) "
                  f"- {len(pat.get('stages',[]))} stages")
    if primary_pattern is None:
        print("ERROR: No primary pattern")
        return

    primary_name = primary_pattern.get('name', '')
    pattern_type = primary_pattern.get('type', '')

    # Show vision companion assignments
    elem_roles = vision_result.get('element_roles', {})
    comp_count = sum(1 for v in elem_roles.values() if v.get('role') == 'companion')
    fixed_count = sum(1 for v in elem_roles.values() if v.get('role') == 'fixed')
    print(f"Vision: {comp_count} companions, {fixed_count} fixed")

    # ===== NEW approach =====
    print("\n--- NEW APPROACH (trust vision + anomaly detect) ---")
    stages_new, comps_new, conns_new, fixed_new = vision_to_roles(
        vision_result, all_elements, primary_name, pattern_type)
    print(_stage_summary(stages_new, comps_new, conns_new, fixed_new))
    new_dist = _comp_distribution(comps_new, len(stages_new))
    print(f"Companion distribution: {new_dist}")

    # Anomaly detection
    anomalies = detect_anomalies(stages_new, comps_new, conns_new, fixed_new)
    if anomalies:
        print(f"\n{len(anomalies)} ANOMALIES DETECTED:")
        for i, a in enumerate(anomalies, 1):
            print(f"  {i}. {a['type']}: {a['question'][:100]}")
    else:
        print("No anomalies -- vision output is clean")

    # ===== OLD approach =====
    print("\n--- OLD APPROACH (geometric overrides) ---")
    stages_old, comps_old, conns_old, fixed_old = vision_to_roles(
        vision_result, all_elements, primary_name, pattern_type)
    stages_old, comps_old, conns_old, fixed_old = _validate_and_repair_roles(
        stages_old, comps_old, conns_old, fixed_old, all_elements)
    print(_stage_summary(stages_old, comps_old, conns_old, fixed_old))
    old_dist = _comp_distribution(comps_old, len(stages_old))
    print(f"Companion distribution: {old_dist}")

    # Old approach anomalies
    anomalies_old = detect_anomalies(stages_old, comps_old, conns_old, fixed_old)
    if anomalies_old:
        print(f"{len(anomalies_old)} anomalies after old validation:")
        for i, a in enumerate(anomalies_old, 1):
            print(f"  {i}. {a['type']}: {a['question'][:100]}")

    # ===== Verdict =====
    print("\n--- VERDICT ---")
    stage_delta = len(stages_new) - len(stages_old)
    if stage_delta > 0:
        print(f"  Old approach LOST {stage_delta} stages")
    elif stage_delta < 0:
        print(f"  New approach has {-stage_delta} fewer stages")
    else:
        print(f"  Both have {len(stages_new)} stages")

    # Check companion evenness
    if new_dist:
        new_cv = (max(new_dist) - min(new_dist)) / max(max(new_dist), 1)
    else:
        new_cv = 0
    if old_dist:
        old_cv = (max(old_dist) - min(old_dist)) / max(max(old_dist), 1)
    else:
        old_cv = 0

    if new_cv < old_cv:
        print(f"  NEW has more even companion distribution")
    elif old_cv < new_cv:
        print(f"  OLD has more even companion distribution")
    else:
        print(f"  Companion distribution is equal")

    winner = "NEW" if len(anomalies) <= len(anomalies_old) else "OLD"
    print(f"  Anomalies: NEW={len(anomalies)}, OLD={len(anomalies_old)} -> {winner} wins")
    print()


if __name__ == '__main__':
    if len(sys.argv) > 1:
        files = sys.argv[1:]
    else:
        files = [
            'D:/Infotrain/Upload/circular_test.pptx',
            'D:/Infotrain/Upload/t1.pptx',
            'D:/Infotrain/Upload/t2.pptx',
            'D:/Infotrain/Upload/t3.pptx',
            'D:/Infotrain/Upload/t4.pptx',
            'D:/Infotrain/Upload/f1.pptx',
            'D:/Infotrain/Upload/f2.pptx',
            'D:/Infotrain/Upload/f3.pptx',
            'D:/Infotrain/Upload/Pyramid1.pptx',
            'D:/Infotrain/Upload/Pyramid2.pptx',
        ]
    for f in files:
        if Path(f).exists():
            try:
                run_stress_test(f)
            except Exception as e:
                print(f"ERROR on {f}: {e}")
                import traceback
                traceback.print_exc()
                print()
