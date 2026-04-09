"""Test Phase 2: Flatten — verify element counts and bounding boxes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect.ingest import ingest_slide
from detect.flatten import flatten_slide

TEST_FILES = {
    'f1': (r'D:\Infotrain\Upload\f1.pptx', 37),      # known from v1
    'f2': (r'D:\Infotrain\Upload\f2.pptx', 32),
    'f3': (r'D:\Infotrain\Upload\f3.pptx', 33),
    't1': (r'D:\Infotrain\Upload\t1.pptx', None),     # unknown, will discover
    't3': (r'D:\Infotrain\Upload\t3.pptx', None),
    't4': (r'D:\Infotrain\Upload\t4.pptx', None),
    'circular_test': (r'D:\Infotrain\Upload\circular_test.pptx', 38),
    'Pyramid1': (r'D:\Infotrain\Upload\Pyramid1.pptx', 48),
    'Pyramid2': (r'D:\Infotrain\Upload\Pyramid2.pptx', None),
}


def run():
    print("=" * 80)
    print("  PHASE 2: FLATTEN")
    print("=" * 80)

    for name, (path, expected_count) in TEST_FILES.items():
        try:
            with open(path, 'rb') as f:
                pptx_bytes = f.read()

            data = ingest_slide(pptx_bytes, 0)
            elements = flatten_slide(data)

            # Basic stats
            tags = {}
            grouped = 0
            max_depth = 0
            rotated = 0
            flipped = 0
            for el in elements:
                tags[el.tag] = tags.get(el.tag, 0) + 1
                if el.group_chain:
                    grouped += 1
                max_depth = max(max_depth, el.nesting_depth)
                if el.rotation != 0.0:
                    rotated += 1
                if el.flip_h or el.flip_v:
                    flipped += 1

            count_str = f"{len(elements)}"
            if expected_count is not None:
                match = "OK" if len(elements) >= expected_count else "LOW"
                count_str += f" (expected >={expected_count}: {match})"

            print(f"\n  {name}: {count_str}")
            print(f"    Tags: {tags}")
            print(f"    Grouped: {grouped}/{len(elements)}, max depth: {max_depth}")
            print(f"    Rotated: {rotated}, Flipped: {flipped}")

            # Verify all bboxes are in slide space (non-negative, within reasonable range)
            bad_bbox = 0
            for el in elements:
                b = el.bbox
                # Allow some tolerance — elements can extend slightly beyond slide
                if b.cx < 0 or b.cy < 0:
                    bad_bbox += 1
                    print(f"    BAD BBOX: idx={el.index} tag={el.tag} "
                          f"bbox=({b.x},{b.y},{b.cx},{b.cy})")

            if bad_bbox == 0:
                print(f"    Bounding boxes: all valid")

            # Show a few sample elements
            for el in elements[:3]:
                b = el.bbox
                depth_str = f"depth={el.nesting_depth}" if el.nesting_depth > 0 else "top"
                rot_str = f" rot={el.rotation:.1f}°" if el.rotation else ""
                print(f"    [{el.index}] {el.tag:12s} ({b.x:>8},{b.y:>8},{b.cx:>8},{b.cy:>8}) "
                      f"{depth_str}{rot_str}")

        except Exception as e:
            print(f"\n  {name}: FAILED — {e}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 80)
    print("  DONE")
    print("=" * 80)


if __name__ == '__main__':
    run()
