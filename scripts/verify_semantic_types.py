"""Verify semantic classification across all test files.

Shows every element with its semantic type, flags, and source.
"""

import sys
from pathlib import Path
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect.ingest import ingest_slide
from detect.flatten import flatten_slide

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


def main():
    files = sys.argv[1:] if len(sys.argv) > 1 else TEST_FILES

    for path in files:
        stem = Path(path).stem
        print(f"\n{'=' * 70}")
        print(f"  {stem}")
        print(f"{'=' * 70}")

        with open(path, "rb") as f:
            pptx_bytes = f.read()

        data = ingest_slide(pptx_bytes, 0)
        elements = flatten_slide(data)

        # Per-element detail
        for el in elements:
            flags_str = ", ".join(el.flags) if el.flags else "-"
            depth_str = f" d{el.nesting_depth}" if el.nesting_depth > 0 else ""
            rot_str = f" {el.rotation:.0f} deg" if el.rotation != 0 else ""
            print(
                f"  [{el.index:2d}] {el.semantic_type:24s} "
                f"tag={el.tag:15s} src={el.source:8s}"
                f"{depth_str}{rot_str}  flags=[{flags_str}]"
            )

        # Summary
        type_counts = Counter(el.semantic_type for el in elements)
        source_counts = Counter(el.source for el in elements)
        flag_counts = Counter()
        for el in elements:
            for f in el.flags:
                flag_counts[f] += 1

        print(f"\n  Total: {len(elements)}")
        print(f"  Types:   {dict(type_counts)}")
        print(f"  Sources: {dict(source_counts)}")
        if flag_counts:
            print(f"  Flags:   {dict(flag_counts)}")


if __name__ == "__main__":
    main()
