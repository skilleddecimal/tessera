"""Anomaly detection and revalidation loop for vision results.

Replaces the old _validate_and_repair_roles approach (silent geometric
overrides) with a detect-and-revalidate architecture:

1. detect_anomalies() — flags statistical outliers using IQR
2. build_revalidation_prompt() — constructs targeted questions for vision
3. apply_revalidation() — merges Pass 2 corrections into the result

No overrides. No hardcoded thresholds. All decisions from IQR fences
(Tukey's 1.5×IQR — a mathematical convention, not a tuned constant).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .types import (
    CompanionRecord, ConnectorRecord, ElementRecord,
)


# ---------------------------------------------------------------------------
#  Anomaly detection (IQR-based, no overrides)
# ---------------------------------------------------------------------------

def detect_anomalies(
    stages: List[List[ElementRecord]],
    companions: List[CompanionRecord],
    connectors: List[ConnectorRecord],
    fixed: List[ElementRecord],
) -> List[Dict[str, Any]]:
    """Detect statistical anomalies in vision's role assignments.

    Uses Tukey's IQR fence (Q1 - 1.5*IQR, Q3 + 1.5*IQR) — a standard
    outlier test where the 1.5 multiplier is a mathematical convention.

    Returns a list of anomaly dicts describing what was flagged and why.
    These are QUESTIONS for vision, not corrections.

    Anomaly types:
    - stage_area_outlier: a stage whose total area is an IQR outlier
    - companion_distance_outlier: companion far from anchor (IQR outlier)
    - companion_clustering: too many companions on one stage
    - companion_deficit: too few companions on one stage
    - all_companions_single_stage: every companion on one stage
    """
    anomalies: List[Dict[str, Any]] = []

    if len(stages) < 2:
        return anomalies

    # --- 1. Stage area outliers ---
    stage_areas = [sum(el.bbox.area for el in s) for s in stages]
    if len(stage_areas) >= 3:
        sorted_a = sorted(stage_areas)
        n = len(sorted_a)
        q1 = sorted_a[n // 4]
        q3 = sorted_a[(3 * n) // 4]
        iqr = q3 - q1
        if iqr > 0:
            lo = q1 - 1.5 * iqr
            hi = q3 + 1.5 * iqr
            for i, area in enumerate(stage_areas):
                if area < lo or area > hi:
                    anomalies.append({
                        'type': 'stage_area_outlier',
                        'stage_index': i,
                        'area': area,
                        'median': sorted_a[n // 2],
                        'fence': (lo, hi),
                        'question': (
                            f"Stage {i+1} has total area {area:.0f} which is "
                            f"outside the expected range "
                            f"[{lo:.0f}, {hi:.0f}] based on other stages. "
                            f"Is this really a stage, or is it a "
                            f"background/container element?"),
                    })

    # --- 2. Companion distance outliers ---
    if companions and len(stages) >= 2:
        stage_centroids = []
        for s in stages:
            cx = sum(el.bbox.center_x for el in s) / len(s)
            cy = sum(el.bbox.center_y for el in s) / len(s)
            stage_centroids.append((cx, cy))

        comp_dists: List[Tuple[CompanionRecord, float]] = []
        for c in companions:
            if 0 <= c.anchor_stage < len(stage_centroids):
                scx, scy = stage_centroids[c.anchor_stage]
                d = math.sqrt(
                    (c.element.bbox.center_x - scx) ** 2 +
                    (c.element.bbox.center_y - scy) ** 2)
                comp_dists.append((c, d))

        if len(comp_dists) >= 3:
            dists = sorted(d for _, d in comp_dists)
            nd = len(dists)
            q1 = dists[nd // 4]
            q3 = dists[(3 * nd) // 4]
            iqr = q3 - q1
            if iqr > 0:
                hi_fence = q3 + 1.5 * iqr
                for c, d in comp_dists:
                    if d > hi_fence:
                        name = c.element.metadata.get(
                            'name', c.element.metadata.get('preset_geom', '?'))
                        text = (c.element.metadata.get(
                            'text_content', '') or '')[:30]
                        anomalies.append({
                            'type': 'companion_distance_outlier',
                            'element_index': c.element.index,
                            'anchor_stage': c.anchor_stage,
                            'distance': d,
                            'fence': hi_fence,
                            'question': (
                                f"Element #{c.element.index} "
                                f"({name}, \"{text}\") is assigned to "
                                f"Stage {c.anchor_stage+1} but is "
                                f"{d:.0f} EMU away (outlier threshold: "
                                f"{hi_fence:.0f}). Should it be anchored "
                                f"to a different stage, or is it a "
                                f"fixed/global element?"),
                        })

    # --- 3. Companion distribution per stage ---
    if companions and len(stages) >= 3:
        counts_per_stage = [0] * len(stages)
        for c in companions:
            if 0 <= c.anchor_stage < len(stages):
                counts_per_stage[c.anchor_stage] += 1

        sorted_counts = sorted(counts_per_stage)
        nc = len(sorted_counts)
        q1 = sorted_counts[nc // 4]
        q3 = sorted_counts[(3 * nc) // 4]
        iqr = q3 - q1

        if iqr > 0:
            hi_fence = q3 + 1.5 * iqr
            lo_fence = q1 - 1.5 * iqr
            for i, count in enumerate(counts_per_stage):
                if count > hi_fence:
                    anomalies.append({
                        'type': 'companion_clustering',
                        'stage_index': i,
                        'count': count,
                        'expected_range': (lo_fence, hi_fence),
                        'question': (
                            f"Stage {i+1} has {count} companions, but "
                            f"the expected range is "
                            f"[{lo_fence:.0f}, {hi_fence:.0f}]. "
                            f"Are some companions incorrectly anchored "
                            f"to this stage?"),
                    })
                elif count < lo_fence:
                    anomalies.append({
                        'type': 'companion_deficit',
                        'stage_index': i,
                        'count': count,
                        'expected_range': (lo_fence, hi_fence),
                        'question': (
                            f"Stage {i+1} has only {count} companions, "
                            f"but the expected range is "
                            f"[{lo_fence:.0f}, {hi_fence:.0f}]. "
                            f"Are some companions missing?"),
                    })

        # Edge case: all companions on one stage
        max_count = max(counts_per_stage)
        if max_count == len(companions) and len(companions) >= len(stages):
            anomalies.append({
                'type': 'all_companions_single_stage',
                'stage_index': counts_per_stage.index(max_count),
                'count': max_count,
                'question': (
                    f"ALL {max_count} companions are anchored to "
                    f"Stage {counts_per_stage.index(max_count)+1}. "
                    f"This is very unlikely for a {len(stages)}-stage "
                    f"infographic. Please re-examine companion-to-stage "
                    f"assignments."),
            })

    return anomalies


# ---------------------------------------------------------------------------
#  Revalidation prompt builder
# ---------------------------------------------------------------------------

def build_revalidation_prompt(
    anomalies: List[Dict[str, Any]],
    original_vision_result: Dict,
    genome_text: str,
) -> Optional[str]:
    """Build a targeted revalidation prompt from detected anomalies.

    Returns None if no anomalies (no revalidation needed).
    Otherwise returns a prompt string for vision Pass 2.
    """
    if not anomalies:
        return None

    lines = [
        "REVALIDATION REQUEST",
        "",
        "Your previous analysis identified the structure below. "
        "Geometric validation has flagged some statistical anomalies. "
        "Please re-examine ONLY the flagged items.",
        "",
        "For each flagged item, either:",
        "  (a) CONFIRM your original assignment with brief justification",
        "  (b) CORRECT the assignment (provide the corrected element_roles)",
        "",
        "IMPORTANT: Only respond about the flagged items. Do not change "
        "anything that was not flagged.",
        "",
        "--- ORIGINAL RESULT SUMMARY ---",
    ]

    # Summarize original vision result
    patterns = original_vision_result.get('patterns', [])
    for pat in patterns:
        if pat.get('nested_inside', 'top-level') == 'top-level':
            lines.append(f"Pattern: {pat.get('name', '?')}")
            lines.append(f"Type: {pat.get('type', '?')}")
            n_stages = len(pat.get('stages', []))
            lines.append(f"Stages: {n_stages}")
            for stage in pat.get('stages', []):
                sn = stage.get('stage_n', '?')
                indices = stage.get('element_indices', [])
                lines.append(f"  Stage {sn}: elements {indices}")

    elem_roles = original_vision_result.get('element_roles', {})
    comp_count = sum(
        1 for v in elem_roles.values() if v.get('role') == 'companion')
    fixed_count = sum(
        1 for v in elem_roles.values() if v.get('role') == 'fixed')
    lines.append(f"Companions: {comp_count}")
    lines.append(f"Fixed: {fixed_count}")

    lines.append("")
    lines.append("--- FLAGGED ANOMALIES ---")
    lines.append("")

    for i, anom in enumerate(anomalies, 1):
        lines.append(f"ANOMALY {i}: {anom['type']}")
        lines.append(f"  {anom['question']}")
        lines.append("")

    lines.append("--- ELEMENT INVENTORY (for reference) ---")
    # Include first 60 lines of genome text for context
    genome_lines = genome_text.split('\n')[:60]
    lines.extend(genome_lines)

    lines.append("")
    lines.append("Respond in JSON with this structure:")
    lines.append("{")
    lines.append('  "corrections": [')
    lines.append("    {")
    lines.append('      "anomaly_index": 1,')
    lines.append('      "action": "confirm" or "correct",')
    lines.append('      "justification": "...",')
    lines.append('      "corrected_role": {...}  // only if action=correct')
    lines.append("    }")
    lines.append("  ]")
    lines.append("}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
#  Apply revalidation corrections
# ---------------------------------------------------------------------------

def apply_revalidation(
    stages: List[List[ElementRecord]],
    companions: List[CompanionRecord],
    connectors: List[ConnectorRecord],
    fixed: List[ElementRecord],
    anomalies: List[Dict[str, Any]],
    corrections: List[Dict[str, Any]],
    elements: List[ElementRecord],
) -> Tuple[
    List[List[ElementRecord]],
    List[CompanionRecord],
    List[ConnectorRecord],
    List[ElementRecord],
]:
    """Apply vision Pass 2 corrections to the detection result.

    Only modifies elements that were flagged as anomalies AND where
    vision confirmed a correction is needed. Elements vision confirmed
    as correct are left unchanged.

    Args:
        stages, companions, connectors, fixed: Current detection.
        anomalies: The anomalies that were flagged.
        corrections: Vision's Pass 2 response (parsed JSON).
        elements: Full element list for lookups.

    Returns:
        Updated (stages, companions, connectors, fixed).
    """
    if not corrections:
        return stages, companions, connectors, fixed

    el_map = {el.index: el for el in elements}

    for correction in corrections:
        action = correction.get('action', 'confirm')
        if action != 'correct':
            continue  # Vision confirmed — no change needed

        anom_idx = correction.get('anomaly_index', 0) - 1  # 1-based
        if anom_idx < 0 or anom_idx >= len(anomalies):
            continue

        anom = anomalies[anom_idx]
        corrected = correction.get('corrected_role', {})

        if anom['type'] == 'stage_area_outlier':
            # Vision says this stage should be demoted
            stage_i = anom['stage_index']
            if 0 <= stage_i < len(stages):
                demoted = stages[stage_i]
                fixed.extend(demoted)
                stages = [s for i, s in enumerate(stages) if i != stage_i]
                # Re-anchor companions that pointed to this stage
                for ci, comp in enumerate(companions):
                    if comp.anchor_stage == stage_i:
                        # Move to nearest remaining stage
                        companions[ci] = _reanchor_to_nearest(
                            comp, stages)
                    elif comp.anchor_stage > stage_i:
                        companions[ci] = CompanionRecord(
                            element=comp.element,
                            anchor_stage=comp.anchor_stage - 1,
                            offset_x=comp.offset_x,
                            offset_y=comp.offset_y,
                        )

        elif anom['type'] in (
                'companion_distance_outlier', 'companion_clustering',
                'companion_deficit', 'all_companions_single_stage'):
            # Vision provides corrected anchor for specific elements
            new_role = corrected.get('role', 'companion')
            el_idx = corrected.get('element_index',
                                   anom.get('element_index', -1))
            new_anchor = corrected.get('stage_n', -1)

            if new_role == 'fixed' and el_idx >= 0:
                # Demote from companion to fixed
                companions = [c for c in companions
                              if c.element.index != el_idx]
                if el_idx in el_map:
                    fixed.append(el_map[el_idx])

            elif new_role == 'companion' and new_anchor >= 1:
                # Re-anchor to a different stage
                new_anchor_0 = new_anchor - 1
                if new_anchor_0 < len(stages):
                    for ci, comp in enumerate(companions):
                        if comp.element.index == el_idx:
                            stage_els = stages[new_anchor_0]
                            if stage_els:
                                scx = sum(e.bbox.center_x
                                          for e in stage_els) / len(stage_els)
                                scy = sum(e.bbox.center_y
                                          for e in stage_els) / len(stage_els)
                                sw = sum(e.bbox.cx
                                         for e in stage_els) / len(stage_els)
                                sh = sum(e.bbox.cy
                                         for e in stage_els) / len(stage_els)
                                ox = ((comp.element.bbox.center_x - scx) / sw
                                      if sw > 0 else 0.0)
                                oy = ((comp.element.bbox.center_y - scy) / sh
                                      if sh > 0 else 0.0)
                                companions[ci] = CompanionRecord(
                                    element=comp.element,
                                    anchor_stage=new_anchor_0,
                                    offset_x=ox,
                                    offset_y=oy,
                                )
                            break

    return stages, companions, connectors, fixed


def _reanchor_to_nearest(
    comp: CompanionRecord,
    stages: List[List[ElementRecord]],
) -> CompanionRecord:
    """Re-anchor a companion to the nearest stage by distance."""
    best_idx = 0
    best_dist = float('inf')
    best_ox, best_oy = 0.0, 0.0

    for i, stage_els in enumerate(stages):
        if not stage_els:
            continue
        scx = sum(el.bbox.center_x for el in stage_els) / len(stage_els)
        scy = sum(el.bbox.center_y for el in stage_els) / len(stage_els)
        d = math.sqrt(
            (comp.element.bbox.center_x - scx) ** 2 +
            (comp.element.bbox.center_y - scy) ** 2)
        if d < best_dist:
            best_dist = d
            best_idx = i
            sw = sum(el.bbox.cx for el in stage_els) / len(stage_els)
            sh = sum(el.bbox.cy for el in stage_els) / len(stage_els)
            best_ox = ((comp.element.bbox.center_x - scx) / sw
                       if sw > 0 else 0.0)
            best_oy = ((comp.element.bbox.center_y - scy) / sh
                       if sh > 0 else 0.0)

    return CompanionRecord(
        element=comp.element,
        anchor_stage=best_idx,
        offset_x=best_ox,
        offset_y=best_oy,
    )
