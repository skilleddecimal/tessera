"""Visualize Phase 4 candidate groupings as annotated PNGs.

Usage:
    python scripts/visualize_candidates.py [file.pptx]
    python scripts/visualize_candidates.py                # runs all test files

Outputs PNG files to scripts/viz/ with bounding boxes color-coded by role.
"""

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont
from detect.ingest import ingest_slide
from detect.flatten import flatten_slide
from detect.genome import extract_genome
from detect.candidates import analyze_similarity

# Role → color mapping
ROLE_COLORS = {
    "repeat_unit": (0, 150, 255),      # blue
    "anchor":      (50, 200, 50),      # green
    "link":        (255, 165, 0),      # orange
    "dependent":   (180, 0, 255),      # purple
    "independent": (160, 160, 160),    # gray
}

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

# Output scale: EMU to pixels
SCALE = 1 / 12700  # ~1px per point (12700 EMU = 1pt)
IMG_PAD = 20


def _emu_to_px(val):
    return int(val * SCALE)


def visualize_file(pptx_path: str, out_dir: str):
    stem = Path(pptx_path).stem

    with open(pptx_path, "rb") as f:
        pptx_bytes = f.read()

    data = ingest_slide(pptx_bytes, 0)
    flat = flatten_slide(data)
    genome = extract_genome(flat, data)

    elements, candidates = analyze_similarity(genome, data.slide_w, data.slide_h)

    # Use top non-null candidate
    top = None
    for c in candidates:
        if c.group_id != "null":
            top = c
            break

    if not top:
        print(f"  {stem}: no candidate found, skipping")
        return

    # Build role lookup from top candidate
    role_map = {}
    for ra in top.role_assignments:
        role_map[ra.element_index] = (ra.role, ra.score)

    # Image dimensions
    w = _emu_to_px(data.slide_w) + IMG_PAD * 2
    h = _emu_to_px(data.slide_h) + IMG_PAD * 2

    img = Image.new("RGB", (w, h), (30, 30, 30))
    draw = ImageDraw.Draw(img)

    # Draw slide boundary
    draw.rectangle(
        [IMG_PAD, IMG_PAD,
         IMG_PAD + _emu_to_px(data.slide_w),
         IMG_PAD + _emu_to_px(data.slide_h)],
        outline=(80, 80, 80), width=1,
    )

    # Try to load a small font
    try:
        font = ImageFont.truetype("arial.ttf", 11)
        font_sm = ImageFont.truetype("arial.ttf", 9)
    except (OSError, IOError):
        font = ImageFont.load_default()
        font_sm = font

    idx_map = {ge.index: ge for ge in elements}

    # Draw elements — independents first (background), then others on top
    sorted_elements = sorted(
        [ge for ge in elements
         if ge.source not in ("master", "layout") and not ge.hidden],
        key=lambda ge: 0 if role_map.get(ge.index, ("independent",))[0] == "independent" else 1,
    )

    for ge in sorted_elements:
        role, score = role_map.get(ge.index, ("independent", 0.0))
        color = ROLE_COLORS.get(role, (128, 128, 128))

        x1 = IMG_PAD + _emu_to_px(ge.bbox.x)
        y1 = IMG_PAD + _emu_to_px(ge.bbox.y)
        x2 = IMG_PAD + _emu_to_px(ge.bbox.right)
        y2 = IMG_PAD + _emu_to_px(ge.bbox.bottom)

        # Fill with translucent color
        fill = color + (40,)
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rectangle([x1, y1, x2, y2], fill=fill)
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(img)

        # Border
        border_w = 2 if role == "repeat_unit" else 1
        draw.rectangle([x1, y1, x2, y2], outline=color, width=border_w)

        # Label
        label = f"{ge.index}"
        preset = ge.preset or ge.tag
        if preset:
            label += f" {preset[:8]}"

        draw.text((x1 + 2, y1 + 1), label, fill=color, font=font_sm)

    # Legend
    lx, ly = w - 160, 10
    draw.rectangle([lx - 5, ly - 5, w - 5, ly + len(ROLE_COLORS) * 18 + 10],
                    fill=(20, 20, 20), outline=(80, 80, 80))
    for i, (role, color) in enumerate(ROLE_COLORS.items()):
        yy = ly + i * 18
        draw.rectangle([lx, yy, lx + 12, yy + 12], fill=color)
        count = sum(1 for r, _ in role_map.values() if r == role)
        draw.text((lx + 16, yy - 1), f"{role} ({count})", fill=(220, 220, 220), font=font_sm)

    # Title
    draw.text((IMG_PAD, 3),
              f"{stem} — Top: {top.group_id} | sim={top.similarity_score:.2f} "
              f"spatial={top.pattern_score or 0:.2f} comp={top.completeness_score:.2f}",
              fill=(255, 255, 255), font=font)

    out_path = os.path.join(out_dir, f"{stem}_phase4.png")
    img.save(out_path)
    print(f"  {stem} → {out_path}")


def main():
    files = sys.argv[1:] if len(sys.argv) > 1 else _DEFAULT_FILES
    out_dir = os.path.join(os.path.dirname(__file__), "viz")
    os.makedirs(out_dir, exist_ok=True)

    for path in files:
        if not os.path.exists(path):
            print(f"  SKIP (not found): {path}")
            continue
        try:
            visualize_file(path, out_dir)
        except Exception as e:
            print(f"  ERROR {path}: {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
