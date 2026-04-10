"""Audit capture gaps — verify P0 findings against real test files.

For each test file, runs ingest + flatten + genome, then measures:
  1. P0.1  Transform rounding drift   — compare recomputed float bbox vs stored int bbox
  2. P0.2  SmartArt flattening        — confirm SmartArt children are in element list
  3. P0.3  Zero-extent fallback       — count shapes that hit the no-xfrm fallback
  4. P0.4  AlternateContent flags     — count elements inside mc:AlternateContent
  5. P0.5  Layer origin preservation  — confirm source field distinguishes layers
  6. P1.6  Raw-dict fields (blip mods, gdLst fmlas, etc.) — count where they appear
  7. P1.11 Multi-modifier colors      — count colors with >1 modifier
  8. P1.12 Text with txXfrm rotation  — count txBody rotations not applied

Prints a per-file table and a summary.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

# Allow running from repo root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree

from detect import ingest_slide, flatten_slide, extract_genome
from detect.types import FlatElement, GenomeElement


NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'


TEST_FILES = [
    "D:/Infotrain/Upload/f1.pptx",
    "D:/Infotrain/Upload/f2.pptx",
    "D:/Infotrain/Upload/f3.pptx",
    "D:/Infotrain/Upload/t1.pptx",
    "D:/Infotrain/Upload/t3.pptx",
    "D:/Infotrain/Upload/t4.pptx",
    "D:/Infotrain/Upload/circular_test.pptx",
    "D:/Infotrain/Upload/Pyramid1.pptx",
    "D:/Infotrain/Upload/Pyramid2.pptx",
]


def count_zero_extent_fallbacks(elements: List[FlatElement]) -> int:
    """P0.3: shapes with bbox=(0,0,0,0) AND local_bbox=(0,0,0,0)."""
    n = 0
    for fe in elements:
        b = fe.bbox
        lb = fe.local_bbox
        if b.x == 0 and b.y == 0 and b.cx == 0 and b.cy == 0:
            if lb is not None and lb.cx == 0 and lb.cy == 0:
                # Sanity: the element's own xml must have no spPr/xfrm
                xfrm = fe.xml_element.find(f'.//{{{NS_A}}}xfrm')
                if xfrm is None:
                    n += 1
    return n


def count_smartart_elements(elements: List[FlatElement]) -> int:
    return sum(1 for fe in elements if fe.source == "smartart")


def count_alternate_content(elements: List[FlatElement]) -> int:
    return sum(1 for fe in elements if fe.was_alternate_content)


def count_by_source(elements: List[FlatElement]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for fe in elements:
        out[fe.source] = out.get(fe.source, 0) + 1
    return out


def measure_rounding_drift(elements: List[FlatElement]) -> Dict[str, float]:
    """P0.1: for each element, re-compose its local xfrm through group_chain as
    pure floats, compare to the stored integer bbox. Report max/mean |delta|.
    """
    from detect.flatten import (
        _build_group_local_matrix, _Transform, _compose_transforms,
    )

    max_delta = 0.0
    sum_delta = 0.0
    n = 0

    for fe in elements:
        if fe.nesting_depth == 0 or fe.local_bbox is None:
            continue

        # Recompose parent transform from group_chain_snapshot (floats)
        # and map the local bbox through it at full precision.
        M = None
        parent_t: Any = None

        for snap in fe.group_chain_snapshot:
            gx, gy = snap.get("off_x", 0), snap.get("off_y", 0)
            gcx, gcy = snap.get("ext_cx", 1) or 1, snap.get("ext_cy", 1) or 1
            ch_off_x = snap.get("ch_off_x", 0)
            ch_off_y = snap.get("ch_off_y", 0)
            ch_ext_cx = snap.get("ch_ext_cx", gcx) or gcx
            ch_ext_cy = snap.get("ch_ext_cy", gcy) or gcy
            rot = snap.get("rotation", 0.0)
            flip_h = snap.get("flip_h", False)
            flip_v = snap.get("flip_v", False)

            local_M = _build_group_local_matrix(
                gx, gy, gcx, gcy,
                ch_off_x, ch_off_y, ch_ext_cx, ch_ext_cy,
                rot, flip_h, flip_v,
            )
            if parent_t is None:
                parent_t = _Transform(M=local_M, total_rotation=rot,
                                       total_flip_h=flip_h, total_flip_v=flip_v)
            else:
                # Chain: new_M = parent.M @ local_M
                new_M = _Transform._matmul(parent_t.M, local_M)
                parent_t = _Transform(
                    M=new_M,
                    total_rotation=(parent_t.total_rotation + rot) % 360.0,
                    total_flip_h=parent_t.total_flip_h ^ flip_h,
                    total_flip_v=parent_t.total_flip_v ^ flip_v,
                )

        if parent_t is None:
            continue

        lb = fe.local_bbox
        # Float-precision center
        cx_c = lb.x + lb.cx / 2.0
        cy_c = lb.y + lb.cy / 2.0
        sx_c, sy_c = parent_t.apply_point(cx_c, cy_c)
        scale_x, scale_y = parent_t.scales()
        new_cx = lb.cx * scale_x
        new_cy = lb.cy * scale_y
        new_x = sx_c - new_cx / 2.0
        new_y = sy_c - new_cy / 2.0

        dx = abs(new_x - fe.bbox.x)
        dy = abs(new_y - fe.bbox.y)
        dcx = abs(new_cx - fe.bbox.cx)
        dcy = abs(new_cy - fe.bbox.cy)
        delta = max(dx, dy, dcx, dcy)

        max_delta = max(max_delta, delta)
        sum_delta += delta
        n += 1

    return {
        "max_emu": max_delta,
        "mean_emu": sum_delta / n if n else 0.0,
        "n_nested": n,
    }


def count_raw_dict_fields(ges: List[GenomeElement]) -> Dict[str, int]:
    """P1: count how many elements carry raw-dict fields that would need
    evaluation for generation.
    """
    out = {
        "custgeom_with_gdLst": 0,
        "preset_with_avLst": 0,
        "blip_with_mods": 0,   # duotone/clrChange/lum/sat/alphaModFix
        "text_with_txXfrm": 0,
        "custDash_outlines": 0,
        "colors_multi_modifier": 0,
        "colors_total": 0,
    }

    for ge in ges:
        # custom geometry guides
        geom = getattr(ge, "path", None) or getattr(ge, "visual_path", None)
        # genome stores the OOXML guides on ge.geometry_guides or similar;
        # we detect by scanning the xml_element for gdLst
        xe = getattr(ge, "xml_element", None)
        if xe is not None:
            if xe.find(f'.//{{{NS_A}}}custGeom/{{{NS_A}}}gdLst/{{{NS_A}}}gd') is not None:
                out["custgeom_with_gdLst"] += 1
            if xe.find(f'.//{{{NS_A}}}prstGeom/{{{NS_A}}}avLst/{{{NS_A}}}gd') is not None:
                out["preset_with_avLst"] += 1
            # Blip image filters
            blip = xe.find(f'.//{{{NS_A}}}blipFill/{{{NS_A}}}blip')
            if blip is not None:
                mods = [t for t in blip if t.tag.endswith(('}duotone', '}clrChange',
                                                             '}lum', '}alphaModFix',
                                                             '}clrRepl'))]
                if mods:
                    out["blip_with_mods"] += 1
            # Text body rotation (txXfrm or bodyPr/@rot)
            bodyPr = xe.find(f'.//{{{NS_A}}}bodyPr')
            if bodyPr is not None and bodyPr.get('rot'):
                out["text_with_txXfrm"] += 1
            # Custom dash
            if xe.find(f'.//{{{NS_A}}}ln/{{{NS_A}}}custDash') is not None:
                out["custDash_outlines"] += 1

        # Multi-modifier colors: walk fill + outline + text + effects
        def _scan_colors(obj):
            if obj is None:
                return
            if hasattr(obj, "modifiers"):
                out["colors_total"] += 1
                if len(obj.modifiers) > 1:
                    out["colors_multi_modifier"] += 1
                return
            if hasattr(obj, "__dict__"):
                for v in obj.__dict__.values():
                    if isinstance(v, list):
                        for i in v:
                            _scan_colors(i)
                    elif hasattr(v, "__dict__"):
                        _scan_colors(v)

        for attr in ("fill", "outline", "text", "effects"):
            _scan_colors(getattr(ge, attr, None))

    return out


def run_one(path: str) -> Dict[str, Any]:
    pptx_bytes = Path(path).read_bytes()
    slide_data = ingest_slide(pptx_bytes, 0)
    elements = flatten_slide(slide_data)
    ges = extract_genome(elements, slide_data)

    return {
        "path": Path(path).name,
        "total_elements": len(elements),
        "by_source": count_by_source(elements),
        "smartart": count_smartart_elements(elements),
        "zero_extent_fallback": count_zero_extent_fallbacks(elements),
        "alternate_content": count_alternate_content(elements),
        "rounding": measure_rounding_drift(elements),
        "raw_dict": count_raw_dict_fields(ges),
    }


def main() -> None:
    print("=" * 100)
    print(" Capture Gap Audit — Verification Pass ".center(100, "="))
    print("=" * 100)

    results: List[Dict[str, Any]] = []
    for path in TEST_FILES:
        try:
            r = run_one(path)
            results.append(r)
        except Exception as e:
            print(f"\n[ERROR] {Path(path).name}: {type(e).__name__}: {e}")
            continue

        print(f"\n--- {r['path']} ---")
        print(f"  elements: {r['total_elements']}  by_source: {r['by_source']}")
        print(f"  P0.2 smartart children:    {r['smartart']}")
        print(f"  P0.3 zero-extent fallback: {r['zero_extent_fallback']}")
        print(f"  P0.4 alternate_content:    {r['alternate_content']}")
        rd = r['rounding']
        print(f"  P0.1 rounding: nested={rd['n_nested']}  "
              f"max={rd['max_emu']:.3f} EMU  mean={rd['mean_emu']:.4f} EMU")
        raw = r['raw_dict']
        print(f"  P1   custGeom+gdLst:   {raw['custgeom_with_gdLst']}")
        print(f"  P1   preset+avLst:     {raw['preset_with_avLst']}")
        print(f"  P1   blip with mods:   {raw['blip_with_mods']}")
        print(f"  P1   text bodyPr rot:  {raw['text_with_txXfrm']}")
        print(f"  P1   custDash lines:   {raw['custDash_outlines']}")
        print(f"  P1   colors total/multi-mod: "
              f"{raw['colors_total']}/{raw['colors_multi_modifier']}")

    # --- Summary ---
    print("\n" + "=" * 100)
    print(" Summary Across All Files ".center(100, "="))
    print("=" * 100)

    total = {
        "elements": 0, "smartart": 0, "zero_extent": 0,
        "alt_content": 0, "nested": 0,
        "max_drift": 0.0, "sum_drift": 0.0,
        "custgeom": 0, "preset_av": 0, "blip_mods": 0,
        "txrot": 0, "custDash": 0,
        "colors_total": 0, "colors_multi": 0,
    }
    for r in results:
        total["elements"] += r["total_elements"]
        total["smartart"] += r["smartart"]
        total["zero_extent"] += r["zero_extent_fallback"]
        total["alt_content"] += r["alternate_content"]
        total["nested"] += r["rounding"]["n_nested"]
        total["max_drift"] = max(total["max_drift"], r["rounding"]["max_emu"])
        total["sum_drift"] += r["rounding"]["mean_emu"] * r["rounding"]["n_nested"]
        raw = r["raw_dict"]
        total["custgeom"] += raw["custgeom_with_gdLst"]
        total["preset_av"] += raw["preset_with_avLst"]
        total["blip_mods"] += raw["blip_with_mods"]
        total["txrot"] += raw["text_with_txXfrm"]
        total["custDash"] += raw["custDash_outlines"]
        total["colors_total"] += raw["colors_total"]
        total["colors_multi"] += raw["colors_multi_modifier"]

    mean_drift = total["sum_drift"] / total["nested"] if total["nested"] else 0.0
    print(f"  total elements across {len(results)} files: {total['elements']}")
    print(f"  P0.1 rounding: max drift={total['max_drift']:.3f} EMU, "
          f"mean={mean_drift:.4f} EMU across {total['nested']} nested elements")
    print(f"  P0.2 smartart elements flattened:     {total['smartart']}")
    print(f"  P0.3 zero-extent fallback triggers:   {total['zero_extent']}")
    print(f"  P0.4 alternate_content elements:      {total['alt_content']}")
    print(f"  P1   custGeom with gdLst formulas:    {total['custgeom']}")
    print(f"  P1   preset with avLst adjustments:   {total['preset_av']}")
    print(f"  P1   pics with blip mods (duotone):   {total['blip_mods']}")
    print(f"  P1   text with bodyPr @rot:           {total['txrot']}")
    print(f"  P1   outlines with custDash:          {total['custDash']}")
    print(f"  P1   colors total / multi-modifier:   "
          f"{total['colors_total']}/{total['colors_multi']}  "
          f"({100 * total['colors_multi'] / max(total['colors_total'], 1):.1f}%)")

    print("\nNotes:")
    print("  - EMU drift < 1.0 per element is sub-pixel and has NO visible effect.")
    print("  - Generation can write local_bbox values directly (ints from XML),")
    print("    so rounding in slide-space map_rect does NOT affect roundtrip.")
    print("  - P0.3 counts are triggers of the zero-extent fallback path in")
    print("    flatten.py:498-533; each one represents silent loss for detection.")


if __name__ == "__main__":
    main()
