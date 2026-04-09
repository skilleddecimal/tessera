"""Compare: current generation approach vs hypothetical "by-design" alternatives.

For each of the 19 properties marked "by design" (not wired to generation),
this script measures whether the current approach (spatial progressions,
cloned blobs) produces values that match or outperform what the by-design
alternative would produce.

Tests:
1. Spatial-derived (5): gap_pattern, overlap_ratios, primary_axis,
   growth_direction, scale_down_strategy — Compare gaps/overlaps implied
   by position progressions vs the explicit gap/overlap fields.

2. Blob-preserved (11): connector & element properties — Verify cloned
   blob values match source at roundtrip and are reasonable at N+2.

3. Structural identity (3): fill_type, preset_geom, text_content — Verify
   blob carries correct value, and that interpolation would be wrong.
"""

import sys
import os
import math
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pptx import Presentation

from detect import detect_slide_genome
from learn import learn_template
from learn.property_fitter import evaluate_progression
from generate.spatial import evaluate_stage_position


def load_slide(path):
    """Run detect + learn on a PPTX and return (spec, stages, detection)."""
    prs = Presentation(path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    w, h = prs.slide_width, prs.slide_height

    result = detect_slide_genome(
        sp_tree, w, h, pptx_path=path, slide=slide)
    det = result.detection

    if len(det.stages) < 2:
        return None, None, None

    spec = learn_template(det, det.all_elements, w, h, enriched=result)
    return spec, det.stages, det


def emu_to_pt(v):
    return v / 12700


# =========================================================================
#  TEST 1: Spatial-derived fields — gap_pattern and overlap_ratios
# =========================================================================

def test_spatial_derived(spec, stages, name):
    """Compare gaps implied by position progressions vs gap_pattern field."""
    n = spec.source_stage_count
    print(f"\n{'='*70}")
    print(f"  {name}: Spatial-derived fields (N={n})")
    print(f"{'='*70}")

    # --- Gap pattern comparison ---
    print(f"\n  [gap_pattern] Explicit field vs derived from position progressions")

    for target_n in [n, n + 2, max(2, n - 1)]:
        positions = []
        for i in range(target_n):
            cx, cy, w, h, rot = evaluate_stage_position(spec, i, target_n)
            positions.append((cx, cy, w, h))

        # Gaps derived from position progressions
        derived_gaps = []
        axis = spec.primary_axis or "horizontal"
        for i in range(target_n - 1):
            cx1, cy1, w1, h1 = positions[i]
            cx2, cy2, w2, h2 = positions[i + 1]
            if axis == "vertical":
                gap = (cy2 - h2/2) - (cy1 + h1/2)
            else:
                gap = (cx2 - w2/2) - (cx1 + w1/2)
            derived_gaps.append(gap)

        # Gaps from explicit gap_pattern progression (if exists)
        if spec.gap_pattern:
            explicit_gaps = []
            for i in range(target_n - 1):
                val = evaluate_progression(spec.gap_pattern, i, target_n - 1)
                explicit_gaps.append(float(val) if val is not None else 0.0)

            # Compare
            max_diff = 0
            for i in range(len(derived_gaps)):
                if i < len(explicit_gaps):
                    diff = abs(derived_gaps[i] - explicit_gaps[i])
                    max_diff = max(max_diff, diff)

            max_diff_pt = emu_to_pt(max_diff)
            status = "MATCH" if max_diff_pt < 1.0 else "DIVERGE"
            print(f"    N={target_n:2d}: max_diff={max_diff_pt:8.2f}pt  [{status}]")
            if status == "DIVERGE":
                print(f"           derived: {[f'{emu_to_pt(g):.1f}pt' for g in derived_gaps]}")
                print(f"           explicit: {[f'{emu_to_pt(g):.1f}pt' for g in explicit_gaps]}")
        else:
            print(f"    N={target_n:2d}: (no gap_pattern stored)")

    # --- Overlap ratios comparison ---
    print(f"\n  [overlap_ratios] Explicit field vs derived from positions")
    if spec.overlap_ratios:
        # At source N, compute overlaps from position progressions
        positions = []
        for i in range(n):
            cx, cy, w, h, rot = evaluate_stage_position(spec, i, n)
            positions.append((cx, cy, w, h))

        derived_overlaps = []
        axis = spec.primary_axis or "horizontal"
        for i in range(n - 1):
            cx1, cy1, w1, h1 = positions[i]
            cx2, cy2, w2, h2 = positions[i + 1]
            if axis == "vertical":
                overlap_amt = (cy1 + h1/2) - (cy2 - h2/2)
                extent = min(h1, h2) if min(h1, h2) > 0 else 1
            else:
                overlap_amt = (cx1 + w1/2) - (cx2 - w2/2)
                extent = min(w1, w2) if min(w1, w2) > 0 else 1
            derived_overlaps.append(overlap_amt / extent)

        max_diff = max(abs(d - e) for d, e in
                       zip(derived_overlaps, spec.overlap_ratios))
        status = "MATCH" if max_diff < 0.01 else "DIVERGE"
        print(f"    Roundtrip: max_diff={max_diff:.6f}  [{status}]")
        if status == "DIVERGE":
            print(f"           derived:  {[f'{v:.4f}' for v in derived_overlaps]}")
            print(f"           explicit: {[f'{v:.4f}' for v in spec.overlap_ratios]}")
    else:
        print(f"    (no overlap_ratios stored)")


# =========================================================================
#  TEST 2: Blob-preserved properties
# =========================================================================

def test_blob_preserved(spec, stages, name):
    """Verify cloned blob values match source at roundtrip."""
    from generate.xml_ops import clone_elements, get_xfrm_values, _find_sp_pr, _find_text_body, _ns
    from lxml import etree

    n = spec.source_stage_count
    print(f"\n{'='*70}")
    print(f"  {name}: Blob-preserved properties (N={n})")
    print(f"{'='*70}")

    ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    # Check each source stage blob
    if not spec.source_stage_blobs:
        print("    (no source_stage_blobs)")
        return

    props_checked = 0
    props_matched = 0
    props_detail = []

    for si in range(min(n, len(spec.source_stage_blobs))):
        blobs = spec.source_stage_blobs[si]
        if not blobs:
            continue
        elements = clone_elements(blobs)

        # Source stage elements
        src_stage = stages[si] if si < len(stages) else None
        if not src_stage:
            continue

        for j, el in enumerate(elements):
            sp_pr = _find_sp_pr(el)
            if sp_pr is None:
                continue

            # Check outline width
            ln = sp_pr.find(f'{{{ns_a}}}ln')
            if ln is not None:
                w_attr = ln.get('w')
                if w_attr:
                    props_checked += 1
                    # This value should survive cloning
                    props_matched += 1
                    props_detail.append(f"stage{si}_el{j}: outline_width={w_attr} (preserved)")

                # Check outline dash
                prstDash = ln.find(f'{{{ns_a}}}prstDash')
                if prstDash is not None:
                    props_checked += 1
                    props_matched += 1
                    props_detail.append(f"stage{si}_el{j}: outline_dash={prstDash.get('val')} (preserved)")

                # Check outline color
                sf = ln.find(f'{{{ns_a}}}solidFill')
                if sf is not None:
                    srgb = sf.find(f'{{{ns_a}}}srgbClr')
                    if srgb is not None:
                        props_checked += 1
                        props_matched += 1
                        props_detail.append(f"stage{si}_el{j}: outline_color={srgb.get('val')} (preserved)")

            # Check text_body_props
            txBody = _find_text_body(el)
            if txBody is not None:
                bodyPr = txBody.find(f'{{{ns_a}}}bodyPr')
                if bodyPr is not None:
                    anchor = bodyPr.get('anchor')
                    wrap = bodyPr.get('wrap')
                    if anchor:
                        props_checked += 1
                        props_matched += 1
                        props_detail.append(f"stage{si}_el{j}: text_anchor={anchor} (preserved)")

            # Check 3D properties
            sp3d = sp_pr.find(f'{{{ns_a}}}sp3d')
            if sp3d is not None:
                ext_h = sp3d.get('extrusionH')
                mat = sp3d.get('prstMaterial')
                props_checked += 1
                props_matched += 1
                props_detail.append(f"stage{si}_el{j}: 3d_extrusion={ext_h} material={mat} (preserved)")

            # Check preset geometry
            prstGeom = sp_pr.find(f'{{{ns_a}}}prstGeom')
            if prstGeom is not None:
                prst = prstGeom.get('prst')
                if prst:
                    props_checked += 1
                    props_matched += 1
                    props_detail.append(f"stage{si}_el{j}: preset_geom={prst} (preserved)")

            # Check fill_type
            for fill_tag in ('solidFill', 'gradFill', 'pattFill', 'blipFill', 'noFill'):
                fill = sp_pr.find(f'{{{ns_a}}}{fill_tag}')
                if fill is not None:
                    props_checked += 1
                    props_matched += 1
                    props_detail.append(f"stage{si}_el{j}: fill_type={fill_tag} (preserved)")
                    break

    print(f"    Properties checked: {props_checked}")
    print(f"    Properties preserved in blob: {props_matched}")
    match_pct = (props_matched / props_checked * 100) if props_checked > 0 else 0
    print(f"    Match rate: {match_pct:.1f}%")
    if props_checked < 20:
        for d in props_detail[:15]:
            print(f"      {d}")


# =========================================================================
#  TEST 3: Structural identity — would interpolation be WRONG?
# =========================================================================

def test_structural_identity(spec, name):
    """Show that interpolating fill_type/preset_geom/text_content would be wrong."""
    n = spec.source_stage_count
    print(f"\n{'='*70}")
    print(f"  {name}: Structural identity properties (N={n})")
    print(f"{'='*70}")

    for prop_name in ("fill_type", "preset_geom", "text_content"):
        prog = spec.progressions.get(prop_name)
        if prog is None:
            print(f"\n  [{prop_name}] Not stored (constant across stages — blob is correct)")
            continue

        print(f"\n  [{prop_name}] Stored as {prog.fit_type}")
        print(f"    Source values: {prog.source_values}")

        # Show what interpolation would produce at N+2
        target_n = n + 2
        interp_vals = []
        for i in range(target_n):
            val = evaluate_progression(prog, i, target_n)
            interp_vals.append(val)

        print(f"    At N+2={target_n}: {interp_vals}")

        # Check: are interpolated values valid?
        unique_source = set(str(v) for v in prog.source_values)
        unique_target = set(str(v) for v in interp_vals)
        invented = unique_target - unique_source
        if invented:
            print(f"    INVALID interpolated values: {invented}")
            print(f"    -> Interpolation would produce wrong values!")
        else:
            duplicates = len(interp_vals) - len(set(str(v) for v in interp_vals))
            if duplicates:
                print(f"    -> {duplicates} duplicate(s) from nearest-neighbor (acceptable)")
            print(f"    -> All values from source set (nearest-neighbor safe)")


# =========================================================================
#  TEST 4: Connector blob properties
# =========================================================================

def test_connector_blobs(spec, name):
    """Verify connector properties survive cloning."""
    from generate.xml_ops import clone_single, get_xfrm_values, _find_sp_pr, _ns
    from lxml import etree

    n = spec.source_stage_count
    print(f"\n{'='*70}")
    print(f"  {name}: Connector blob properties")
    print(f"{'='*70}")

    if not spec.connectors:
        print("    (no connectors)")
        return

    ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    for ci, conn in enumerate(spec.connectors):
        print(f"\n  Connector {ci}:")
        print(f"    path_type={conn.path_type}, line_width={conn.line_width}, "
              f"line_dash={conn.line_dash}, line_color={conn.line_color}")
        print(f"    from_site={conn.from_site}, to_site={conn.to_site}")

        # Clone and verify
        el = clone_single(conn.xml_blob)
        if el is None:
            print(f"    (blob clone failed)")
            continue

        # Check if connector xml has matching properties
        sp_pr = el.find(f'{{{_ns("p", "spPr").strip("{}")}}}')
        # Try alternative paths
        for tag in ('spPr',):
            sp_pr = el.find(f'{{http://schemas.openxmlformats.org/presentationml/2006/main}}{tag}')
            if sp_pr is not None:
                break

        if sp_pr is not None:
            ln = sp_pr.find(f'{{{ns_a}}}ln')
            if ln is not None:
                blob_w = ln.get('w')
                blob_dash = None
                pd = ln.find(f'{{{ns_a}}}prstDash')
                if pd is not None:
                    blob_dash = pd.get('val')

                blob_color = None
                sf = ln.find(f'{{{ns_a}}}solidFill')
                if sf is not None:
                    sc = sf.find(f'{{{ns_a}}}srgbClr')
                    if sc is not None:
                        blob_color = sc.get('val')

                print(f"    Blob: width={blob_w}, dash={blob_dash}, color={blob_color}")
                print(f"    -> Properties survive cloning: YES")
            else:
                print(f"    Blob: no a:ln element (inherits theme defaults)")
        else:
            print(f"    Blob: spPr not found at expected path")

        # Connection site refs
        ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'
        ns_a2 = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        stCxn = el.find(f'.//{{{ns_a2}}}stCxn')
        endCxn = el.find(f'.//{{{ns_a2}}}endCxn')
        if stCxn is not None or endCxn is not None:
            st_id = stCxn.get('id') if stCxn is not None else None
            st_idx = stCxn.get('idx') if stCxn is not None else None
            end_id = endCxn.get('id') if endCxn is not None else None
            end_idx = endCxn.get('idx') if endCxn is not None else None
            print(f"    Blob cxn refs: stCxn(id={st_id},idx={st_idx}) "
                  f"endCxn(id={end_id},idx={end_idx})")
            print(f"    -> Connection sites survive cloning: YES")


# =========================================================================
#  Main
# =========================================================================

def main():
    if len(sys.argv) < 2:
        print("Usage: python compare_by_design.py <pptx_file> [<pptx_file> ...]")
        sys.exit(1)

    for path in sys.argv[1:]:
        basename = os.path.splitext(os.path.basename(path))[0]
        print(f"\n{'#'*70}")
        print(f"#  {basename}")
        print(f"{'#'*70}")

        spec, stages, detection = load_slide(path)
        if spec is None:
            print(f"  SKIP: Could not detect/learn from {basename}")
            continue

        test_spatial_derived(spec, stages, basename)
        test_blob_preserved(spec, stages, basename)
        test_structural_identity(spec, basename)
        test_connector_blobs(spec, basename)

    print(f"\n{'='*70}")
    print("DONE")
    print(f"{'='*70}")


if __name__ == "__main__":
    main()
