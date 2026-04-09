"""Test Phase 1: Ingest — verify all test files load correctly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detect import ingest_slide

SINGLE_SLIDE_FILES = [
    r'D:\Infotrain\Upload\f1.pptx',
    r'D:\Infotrain\Upload\f2.pptx',
    r'D:\Infotrain\Upload\f3.pptx',
    r'D:\Infotrain\Upload\t1.pptx',
    r'D:\Infotrain\Upload\t3.pptx',
    r'D:\Infotrain\Upload\t4.pptx',
    r'D:\Infotrain\Upload\circular_test.pptx',
    r'D:\Infotrain\Upload\Pyramid1.pptx',
    r'D:\Infotrain\Upload\Pyramid2.pptx',
]

MULTI_SLIDE_FILES = [
    (r'D:\Infotrain\Upload\Fortest\Corporate Strategies Infographic.pptx', 20),
    (r'D:\Infotrain\Upload\Fortest\SWOT Analysis -AN- Powerpoint.pptx', 20),
]


def count_sp_tree_children(sp_tree):
    """Count non-metadata children of spTree."""
    skip = {'nvGrpSpPr', 'grpSpPr'}
    count = 0
    for child in sp_tree:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag not in skip:
            count += 1
    return count


def test_single_slide_files():
    print("=" * 70)
    print("  SINGLE-SLIDE FILES")
    print("=" * 70)

    for path in SINGLE_SLIDE_FILES:
        stem = Path(path).stem
        try:
            with open(path, 'rb') as f:
                pptx_bytes = f.read()

            data = ingest_slide(pptx_bytes, 0)

            top_children = count_sp_tree_children(data.sp_tree)
            theme_colors = len(data.theme_map)
            media_count = len(data.media_map)
            has_anim = data.animation_tree is not None
            has_trans = data.transition is not None

            print(f"\n  {stem}:")
            print(f"    Dimensions: {data.slide_w} x {data.slide_h}")
            print(f"    spTree top-level children: {top_children}")
            print(f"    Theme colors: {theme_colors} {list(data.theme_map.keys())}")
            print(f"    Media items: {media_count}"
                  f"{' — ' + ', '.join(f'{k}: {len(v):,}B' for k, v in data.media_map.items()) if media_count else ''}")
            print(f"    Animations: {has_anim}")
            print(f"    Transition: {has_trans}")
            print(f"    OK")

        except Exception as e:
            print(f"\n  {stem}: FAILED — {e}")


def test_multi_slide_files():
    print("\n" + "=" * 70)
    print("  MULTI-SLIDE FILES")
    print("=" * 70)

    for path, expected_slides in MULTI_SLIDE_FILES:
        stem = Path(path).stem
        try:
            with open(path, 'rb') as f:
                pptx_bytes = f.read()

            # Test first, middle, last slide
            test_indices = [0, expected_slides // 2, expected_slides - 1]
            print(f"\n  {stem} ({expected_slides} slides):")

            for idx in test_indices:
                data = ingest_slide(pptx_bytes, idx)
                top_children = count_sp_tree_children(data.sp_tree)
                media_count = len(data.media_map)
                print(f"    Slide {idx + 1}: {top_children} top-level elements, "
                      f"{media_count} media, "
                      f"anim={'Y' if data.animation_tree else 'N'}")

            print(f"    OK")

        except Exception as e:
            print(f"\n  {stem}: FAILED — {e}")


def test_out_of_range():
    print("\n" + "=" * 70)
    print("  EDGE CASES")
    print("=" * 70)

    path = SINGLE_SLIDE_FILES[0]
    with open(path, 'rb') as f:
        pptx_bytes = f.read()

    # Out of range slide index
    try:
        ingest_slide(pptx_bytes, 99)
        print("\n  Out-of-range: FAILED — should have raised ValueError")
    except ValueError as e:
        print(f"\n  Out-of-range: OK — {e}")
    except Exception as e:
        print(f"\n  Out-of-range: UNEXPECTED — {type(e).__name__}: {e}")


if __name__ == '__main__':
    test_single_slide_files()
    test_multi_slide_files()
    test_out_of_range()
    print("\n" + "=" * 70)
    print("  DONE")
    print("=" * 70)
