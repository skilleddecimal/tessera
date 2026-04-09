"""Verify Phase 3 Genome extraction across all test files.

Runs extract_genome on every test file and reports per-objective
coverage statistics — which objectives produced data for each element.
"""

import sys
from pathlib import Path
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect.ingest import ingest_slide
from detect.flatten import flatten_slide
from detect.genome import extract_genome

TEST_FILES = [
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

OBJECTIVES = [
    ("Obj 1: Identity",      lambda g: g.shape_id is not None),
    ("Obj 2: Placeholder",   lambda g: g.placeholder is not None),
    ("Obj 3: Geometry",      lambda g: g.preset is not None or g.custom_geometry is not None),
    ("Obj 4: Fill",          lambda g: g.fill.fill_type != 'none'),
    ("Obj 5: Outline",       lambda g: g.outline.has_outline),
    ("Obj 6: Effects",       lambda g: any([
        g.effects.outer_shadow, g.effects.inner_shadow, g.effects.glow,
        g.effects.soft_edge, g.effects.reflection, g.effects.camera,
        g.effects.light_rig, g.effects.shape_3d,
    ])),
    ("Obj 7: Style Refs",    lambda g: g.style_refs is not None),
    ("Obj 8: Text",          lambda g: len(g.text.paragraphs) > 0),
    ("Obj 9: Connector",     lambda g: g.connector is not None),
    ("Obj 10: Picture",      lambda g: g.picture is not None),
    ("Obj 11: Animation",    lambda g: len(g.animation_effects) > 0),
    ("Obj 12: Size Class",   lambda g: g.size_class is not None),
    ("Obj 13: Colors",       lambda g: len(g.resolved_colors) > 0),
    ("Obj 14: Visual Path",  lambda g: g.visual_path is not None),
]


def main():
    files = sys.argv[1:] if len(sys.argv) > 1 else TEST_FILES

    # Grand totals
    grand_counts = Counter()
    grand_total = 0

    for path in files:
        stem = Path(path).stem
        print(f"\n{'=' * 70}")
        print(f"  {stem}")
        print(f"{'=' * 70}")

        with open(path, "rb") as f:
            pptx_bytes = f.read()

        data = ingest_slide(pptx_bytes, 0)
        flat = flatten_slide(data)
        genome = extract_genome(flat, data)

        print(f"  Elements: {len(genome)}")
        print()

        # Per-objective stats
        obj_counts = Counter()
        for ge in genome:
            for obj_name, obj_check in OBJECTIVES:
                try:
                    if obj_check(ge):
                        obj_counts[obj_name] += 1
                        grand_counts[obj_name] += 1
                except Exception:
                    pass

        for obj_name, _ in OBJECTIVES:
            count = obj_counts.get(obj_name, 0)
            pct = count / len(genome) * 100 if genome else 0
            bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
            print(f"  {obj_name:25s} {count:3d}/{len(genome):3d} ({pct:5.1f}%) {bar}")

        # Sample element detail (first non-group leaf)
        for ge in genome:
            if ge.tag != 'grpSp':
                print(f"\n  Sample: [{ge.index}] {ge.semantic_type} ({ge.tag})")
                print(f"    Name:     {ge.shape_name}")
                print(f"    Preset:   {ge.preset}")
                print(f"    Fill:     {ge.fill.fill_type}")
                if ge.fill.color:
                    print(f"    Fill clr: {ge.fill.color.resolved_hex}")
                print(f"    Outline:  {ge.outline.has_outline} (w={ge.outline.width})")
                if ge.outline.color:
                    print(f"    Out clr:  {ge.outline.color.resolved_hex}")
                print(f"    Text:     {ge.text.plain_text[:60]!r}")
                print(f"    Size:     {ge.size_class} (area={ge.area_pct:.2f}%)")
                print(f"    Colors:   {len(ge.resolved_colors)} refs")
                if ge.visual_path:
                    print(f"    Path:     {ge.visual_path.evaluated_from} "
                          f"({ge.visual_path.path_type}, "
                          f"{sum(len(sp) for sp in ge.visual_path.sub_paths)} segs)")
                if ge.style_refs:
                    print(f"    Styles:   {list(ge.style_refs.keys())}")
                if ge.connector:
                    print(f"    Connector: {ge.connector}")
                if ge.picture:
                    print(f"    Picture:  {ge.picture}")
                if ge.animation_effects:
                    print(f"    Anims:    {len(ge.animation_effects)} effects")
                break

        grand_total += len(genome)

    # Grand summary
    print(f"\n{'=' * 70}")
    print(f"  GRAND SUMMARY — {grand_total} elements across {len(files)} files")
    print(f"{'=' * 70}")
    for obj_name, _ in OBJECTIVES:
        count = grand_counts.get(obj_name, 0)
        pct = count / grand_total * 100 if grand_total else 0
        bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
        print(f"  {obj_name:25s} {count:3d}/{grand_total:3d} ({pct:5.1f}%) {bar}")


if __name__ == "__main__":
    main()
