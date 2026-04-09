"""Verify Phase 4 similarity analysis — console readout per step per file.

Usage:
    python scripts/verify_similarity.py [file1.pptx ...]
    python scripts/verify_similarity.py          # runs all test files
"""

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect.ingest import ingest_slide
from detect.flatten import flatten_slide
from detect.genome import extract_genome
from detect.similarity import (
    compute_fingerprints,
    compute_similarity_matrix,
    cluster_groups,
    fingerprint_description,
)
from detect.spatial import discover_spatial_patterns
from detect.compound import discover_compound_units
from detect.roles import measure_relationships
from detect.candidates import package_candidates

_DEFAULT_FILES = [
    r"D:\Infotrain\Upload\f1.pptx",
    r"D:\Infotrain\Upload\f2.pptx",
    r"D:\Infotrain\Upload\f3.pptx",
    r"D:\Infotrain\Upload\t1.pptx",
    r"D:\Infotrain\Upload\t3.pptx",
    r"D:\Infotrain\Upload\t4.pptx",
    r"D:\Infotrain\Upload\circular_test.pptx",
    r"D:\Infotrain\Upload\Pyramid1.pptx",
    r"D:\Infotrain\Upload\Pyramid2.pptx",
]


def process_file(pptx_path: str):
    stem = Path(pptx_path).stem

    with open(pptx_path, "rb") as f:
        pptx_bytes = f.read()

    data = ingest_slide(pptx_bytes, 0)
    flat = flatten_slide(data)
    genome = extract_genome(flat, data)

    # Filter to slide-content elements (same filter as fingerprinting)
    slide_elements = [
        ge for ge in genome
        if ge.source not in ("master", "layout") and not ge.hidden
    ]

    print(f"\n{'=' * 70}")
    print(f"  {stem} — Phase 4 Similarity Analysis")
    print(f"  ({len(slide_elements)} slide elements, "
          f"{len(genome) - len(slide_elements)} master/layout/hidden skipped)")
    print(f"{'=' * 70}")

    # --- Step 1: Fingerprints ---
    fingerprints = compute_fingerprints(genome)
    print(f"\n--- Step 1: Structural Fingerprints ---")
    idx_map = {ge.index: ge for ge in genome}
    for fp_hash, indices in sorted(fingerprints.items(),
                                     key=lambda x: -len(x[1])):
        ge0 = idx_map.get(indices[0])
        desc = fingerprint_description(ge0) if ge0 else "?"
        print(f"  FP \"{fp_hash}\" ({len(indices)} elements): "
              f"{indices} — {desc}")

    # --- Step 2: Similarity Matrix ---
    sim_matrix, pair_details = compute_similarity_matrix(genome, fingerprints)
    print(f"\n--- Step 2: Similarity Scoring ---")

    # Show weight derivation
    if pair_details:
        weights = pair_details[0].weights
        w_str = ", ".join(f"{k}={v:.2f}" for k, v in
                          sorted(weights.items(), key=lambda x: -x[1])
                          if v > 0)
        print(f"  Weights (from variance): {w_str}")

    # Top pairs
    top_pairs = sorted(pair_details, key=lambda p: -p.total)[:10]
    for ps in top_pairs:
        comp_str = ", ".join(
            f"{k}={v:.2f}" if v is not None else f"{k}=n/a"
            for k, v in sorted(ps.components.items())
        )
        print(f"  [{ps.idx_a}, {ps.idx_b}]: score={ps.total:.3f} "
              f"({comp_str})")

    if not pair_details:
        print("  (no pairs — all fingerprint groups have size 1)")

    # --- Step 3: Candidate Groups ---
    groups = cluster_groups(genome, fingerprints, sim_matrix)
    print(f"\n--- Step 3: Candidate Similarity Groups ({len(groups)} total) ---")
    for g in groups[:15]:  # show top 15
        ge0 = idx_map.get(g.member_indices[0])
        desc = fingerprint_description(ge0) if ge0 else "?"
        print(f"  Group \"{g.group_label}\" ({len(g.member_indices)} members): "
              f"{g.member_indices} — {desc}")
        print(f"    score={g.similarity_score:.3f}, type={g.similarity_type}")

    if len(groups) > 15:
        print(f"  ... and {len(groups) - 15} more groups")

    # --- Step 4: Spatial Patterns ---
    spatial_patterns = discover_spatial_patterns(
        genome, groups, data.slide_w, data.slide_h
    )
    print(f"\n--- Step 4: Spatial Patterns ({len(spatial_patterns)} total) ---")
    for sp in spatial_patterns[:12]:
        print(f"  Pattern \"{sp.pattern_id}\" ({len(sp.member_indices)} members): "
              f"{sp.member_indices} — {sp.model}"
              f"{':' + sp.axis if sp.axis else ''}, score={sp.fit_score:.3f}")
        # Key parameters
        p = sp.parameters
        if sp.model == "linear":
            print(f"    spacing={p.get('mean_spacing', 0):.0f} EMU, "
                  f"CV={p.get('spacing_cv', 0):.3f}, "
                  f"explained={p.get('explained_variance', 0):.2f}")
        elif sp.model == "radial":
            print(f"    center=({p.get('center', (0, 0))[0]:.0f}, "
                  f"{p.get('center', (0, 0))[1]:.0f}), "
                  f"radius={p.get('mean_radius', 0):.0f}, "
                  f"angular_step={p.get('angular_step_deg', 0):.1f}°")
        elif sp.model == "grid":
            print(f"    {p.get('rows', 0)}×{p.get('cols', 0)}, "
                  f"completeness={p.get('completeness', 0):.2f}")

        if "size_progression" in p:
            print(f"    size: {p['size_progression']}")
        if p.get("z_order_correlation", 0) > 0.5:
            print(f"    z-order correlation: {p['z_order_correlation']:.2f}")

        if sp.residuals and max(sp.residuals) > 0:
            print(f"    residuals: max={max(sp.residuals):.0f}, "
                  f"mean={sum(sp.residuals)/len(sp.residuals):.0f}")

    if len(spatial_patterns) > 12:
        print(f"  ... and {len(spatial_patterns) - 12} more patterns")

    # --- Step 5: Compound Units ---
    compound_units = discover_compound_units(
        genome, fingerprints, groups, spatial_patterns
    )
    print(f"\n--- Step 5: Compound Units ({len(compound_units)} total) ---")
    for cu in compound_units[:10]:
        print(f"  Unit \"{cu.unit_id}\" ({len(cu.constituent_indices)} constituents, "
              f"{len(cu.instances)} instances): method={cu.discovery_method}, "
              f"confidence={cu.confidence:.2f}")
        for i, inst in enumerate(cu.instances[:4]):
            descs = []
            for idx in inst:
                ge = idx_map.get(idx)
                if ge:
                    descs.append(f"{ge.preset or ge.tag}")
            print(f"    Instance {i}: {inst} — {', '.join(descs)}")
        if len(cu.instances) > 4:
            print(f"    ... and {len(cu.instances) - 4} more instances")

    if not compound_units:
        print("  (no compound units discovered)")

    if len(compound_units) > 10:
        print(f"  ... and {len(compound_units) - 10} more units")

    # --- Step 6: Role Assignments ---
    role_map = measure_relationships(
        genome, groups, spatial_patterns, compound_units,
        data.slide_w, data.slide_h,
    )
    # Show for top 3 groups
    print(f"\n--- Step 6: Role Assignments ---")
    shown_groups = 0
    for g in groups[:3]:
        assignments = role_map.get(g.group_label, [])
        if not assignments:
            continue
        shown_groups += 1
        role_counts = {}
        for ra in assignments:
            role_counts[ra.role] = role_counts.get(ra.role, 0) + 1
        print(f"  For group \"{g.group_label}\" ({len(g.member_indices)} members):")
        print(f"    Role counts: {role_counts}")
        # Show a few non-repeat assignments
        non_repeat = [ra for ra in assignments if ra.role != "repeat_unit"]
        for ra in non_repeat[:5]:
            ge = idx_map.get(ra.element_index)
            name = ge.preset or ge.tag if ge else "?"
            print(f"    [{ra.element_index}] {name} -> {ra.role} "
                  f"(score={ra.score:.2f})")
        if len(non_repeat) > 5:
            print(f"    ... and {len(non_repeat) - 5} more")

    # --- Step 7: Ranked Candidates ---
    candidates = package_candidates(
        genome, groups, spatial_patterns, compound_units,
        role_map, data.slide_w, data.slide_h,
    )
    print(f"\n--- Step 7: Ranked Candidates ({len(candidates)} total) ---")
    for i, c in enumerate(candidates[:5]):
        n_units = len(c.units)
        unit_sizes = [len(u) for u in c.units] if c.units else []
        role_counts = {}
        for ra in c.role_assignments:
            role_counts[ra.role] = role_counts.get(ra.role, 0) + 1

        print(f"  #{i + 1} [{c.group_id}]:")
        print(f"    similarity={c.similarity_score:.3f}, "
              f"spatial={c.pattern_score or 0:.3f} ({c.pattern_type or 'none'}), "
              f"completeness={c.completeness_score:.2f}")
        print(f"    {n_units} units (sizes: {unit_sizes})")
        print(f"    Roles: {role_counts}")
        if c.compound_units:
            print(f"    Compound units: {len(c.compound_units)}")

    if len(candidates) > 5:
        print(f"  ... and {len(candidates) - 5} more candidates")


def main():
    files = sys.argv[1:] if len(sys.argv) > 1 else _DEFAULT_FILES

    for path in files:
        if not os.path.exists(path):
            print(f"\nSKIP (not found): {path}")
            continue
        try:
            process_file(path)
        except Exception as e:
            print(f"\nERROR processing {path}: {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
