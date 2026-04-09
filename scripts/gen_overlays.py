"""Generate semantic overlay PNGs for PPTX files.

Renders each slide via LibreOffice, then draws color-coded bounding boxes
using the canonical overlay_colors taxonomy. Outputs one PNG per slide.

Usage:
    python scripts/gen_overlays.py file1.pptx file2.pptx ...
"""

import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont
from detect.ingest import ingest_slide
from detect.flatten import flatten_slide
from detect.overlay_colors import (
    SEMANTIC_COLORS, get_color, format_label, classify_element, OverlayColor,
)

_SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.exe"
_OUT_DIR = r"D:\Infotrain\Upload\verify_output"

# Legend layout
_LEGEND_PADDING = 10
_LEGEND_ROW_H = 16
_LEGEND_SWATCH_W = 14


def count_slides(pptx_bytes: bytes) -> int:
    """Count slides in a PPTX file."""
    import zipfile
    from lxml import etree
    NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
    with zipfile.ZipFile(io.BytesIO(pptx_bytes), "r") as zf:
        pres_xml = etree.parse(zf.open("ppt/presentation.xml"))
        sld_id_lst = pres_xml.find(f".//{{{NS_P}}}sldIdLst")
        if sld_id_lst is None:
            return 0
        return len(list(sld_id_lst))


def render_slide(pptx_path: str) -> list:
    """Render all slides to PNGs via LibreOffice. Returns list of PNG bytes."""
    pptx_abs = str(Path(pptx_path).resolve())

    # Kill stale soffice
    subprocess.run(
        ["taskkill", "/F", "/IM", "soffice.bin"],
        capture_output=True, timeout=5,
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        subprocess.run(
            [_SOFFICE, "--headless", "--convert-to", "png",
             "--outdir", tmp_dir, pptx_abs],
            check=True, capture_output=True, timeout=120,
        )

        # LibreOffice outputs one PNG for single-slide, or multiple for multi-slide
        stem = Path(pptx_path).stem
        pngs = []

        # Check for single-slide output
        single = os.path.join(tmp_dir, f"{stem}.png")
        if os.path.exists(single):
            with open(single, "rb") as f:
                pngs.append(f.read())
            return pngs

        # Multi-slide: stem-1.png, stem-2.png, ...
        # Or just find all PNGs sorted
        png_files = sorted(
            [f for f in os.listdir(tmp_dir) if f.lower().endswith(".png")]
        )
        for pf in png_files:
            with open(os.path.join(tmp_dir, pf), "rb") as f:
                pngs.append(f.read())

        return pngs


def draw_overlay(
    img: Image.Image,
    elements: list,
    slide_w: int,
    slide_h: int,
) -> Image.Image:
    """Draw semantic bounding box overlay on a slide image."""
    img = img.convert("RGBA")
    img_w, img_h = img.size
    scale_x = img_w / slide_w
    scale_y = img_h / slide_h

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")

    # Collect which semantic types actually appear (for legend)
    seen_types = set()

    for el in elements:
        b = el.bbox
        x1 = int(b.x * scale_x)
        y1 = int(b.y * scale_y)
        x2 = int((b.x + b.cx) * scale_x)
        y2 = int((b.y + b.cy) * scale_y)

        color = get_color(el.semantic_type, "semantic", el.source, el.tag)
        seen_types.add(el.semantic_type)

        # Draw fill rect
        draw.rectangle([x1, y1, x2, y2],
                       fill=color.fill_rgba,
                       outline=color.border_rgba,
                       width=color.border_width)

        # Draw dashed border for SmartArt children
        if color.dash and (x2 - x1) > 4 and (y2 - y1) > 4:
            _draw_dashed_rect(draw, x1, y1, x2, y2, color.border_rgba)

        # Label
        label = format_label(
            el.index, el.tag, el.source, el.semantic_type,
            el.nesting_depth, el.rotation,
        )
        try:
            tw = draw.textlength(label)
        except Exception:
            tw = len(label) * 7
        th = 13

        # Label background
        lx, ly = x1, y1
        draw.rectangle([lx, ly, lx + tw + 6, ly + th + 2],
                       fill=(0, 0, 0, 200))
        draw.text((lx + 3, ly + 1), label, fill=(255, 255, 255, 255))

        # Flag indicators
        flag_x = x2 - 8
        flag_y = y1 + 2
        if "rotated" in el.flags:
            draw.ellipse([flag_x - 4, flag_y, flag_x + 4, flag_y + 8],
                         fill=(255, 165, 0, 200))
            flag_x -= 10
        if "hidden" in el.flags:
            draw.text((flag_x - 6, flag_y), "X", fill=(255, 0, 0, 255))
            flag_x -= 10
        if "has_text" in el.flags:
            draw.text((x1 + 3, y2 - 14), "T", fill=(255, 255, 255, 180))

    # Composite overlay onto image
    result = Image.alpha_composite(img, overlay)

    # Draw legend
    result = _draw_legend(result, seen_types)

    return result.convert("RGB")


def _draw_dashed_rect(draw, x1, y1, x2, y2, color, dash_len=6, gap_len=4):
    """Draw a dashed rectangle border."""
    for start, end in [(x1, x2)]:
        x = start
        while x < end:
            seg_end = min(x + dash_len, end)
            draw.line([(x, y1), (seg_end, y1)], fill=color, width=2)
            draw.line([(x, y2), (seg_end, y2)], fill=color, width=2)
            x += dash_len + gap_len
    for start, end in [(y1, y2)]:
        y = start
        while y < end:
            seg_end = min(y + dash_len, end)
            draw.line([(x1, y), (x1, seg_end)], fill=color, width=2)
            draw.line([(x2, y), (x2, seg_end)], fill=color, width=2)
            y += dash_len + gap_len


def _draw_legend(img: Image.Image, seen_types: set) -> Image.Image:
    """Draw a legend box in the bottom-right corner."""
    if not seen_types:
        return img

    draw = ImageDraw.Draw(img, "RGBA")
    items = sorted(seen_types)

    # Measure legend size
    row_h = _LEGEND_ROW_H
    pad = _LEGEND_PADDING
    sw = _LEGEND_SWATCH_W

    max_text_w = 0
    for item in items:
        try:
            tw = draw.textlength(item)
        except Exception:
            tw = len(item) * 7
        max_text_w = max(max_text_w, tw)

    legend_w = int(pad * 2 + sw + 6 + max_text_w + 10)
    legend_h = int(pad * 2 + row_h * len(items) + 20)

    # Position: bottom-right
    lx = img.width - legend_w - 10
    ly = img.height - legend_h - 10

    # Background
    draw.rectangle([lx, ly, lx + legend_w, ly + legend_h],
                   fill=(0, 0, 0, 210), outline=(255, 255, 255, 180))

    # Title
    draw.text((lx + pad, ly + pad - 2), "LEGEND", fill=(255, 255, 255, 255))

    # Items
    for i, item in enumerate(items):
        color = SEMANTIC_COLORS.get(item, OverlayColor(128, 128, 128))
        iy = ly + pad + 18 + i * row_h

        # Swatch
        draw.rectangle(
            [lx + pad, iy, lx + pad + sw, iy + row_h - 3],
            fill=color.fill_rgba,
            outline=color.border_rgba,
        )

        # Label
        draw.text((lx + pad + sw + 6, iy - 1), item,
                  fill=(255, 255, 255, 230))

    return img


def process_file(pptx_path: str):
    """Process a PPTX file: render + overlay for each slide."""
    stem = Path(pptx_path).stem
    print(f"\n{'─' * 60}")
    print(f"  {stem}")
    print(f"{'─' * 60}")

    with open(pptx_path, "rb") as f:
        pptx_bytes = f.read()

    n_slides = count_slides(pptx_bytes)
    print(f"  Slides: {n_slides}")

    # Render all slides
    try:
        png_list = render_slide(pptx_path)
    except Exception as e:
        print(f"  RENDER FAILED: {e}")
        return

    if not png_list:
        print("  No PNGs rendered")
        return

    for slide_idx in range(n_slides):
        try:
            data = ingest_slide(pptx_bytes, slide_idx)
            elements = flatten_slide(data)
        except Exception as e:
            print(f"  Slide {slide_idx}: INGEST/FLATTEN FAILED: {e}")
            continue

        # Match PNG to slide (if multi-slide, use index; if single, use [0])
        png_idx = min(slide_idx, len(png_list) - 1)
        img = Image.open(io.BytesIO(png_list[png_idx]))

        result = draw_overlay(img, elements, data.slide_w, data.slide_h)

        # Save
        suffix = f"_s{slide_idx + 1}" if n_slides > 1 else ""
        out_name = f"{stem}{suffix}_overlay.png"
        out_path = os.path.join(_OUT_DIR, out_name)
        result.save(out_path)

        # Summary
        from collections import Counter
        type_counts = Counter(el.semantic_type for el in elements)
        source_counts = Counter(el.source for el in elements)
        print(f"  Slide {slide_idx + 1}: {len(elements)} elements -> {out_name}")
        print(f"    Types:   {dict(type_counts)}")
        print(f"    Sources: {dict(source_counts)}")


def main():
    os.makedirs(_OUT_DIR, exist_ok=True)

    files = sys.argv[1:] if len(sys.argv) > 1 else []
    if not files:
        print("Usage: python scripts/gen_overlays.py file1.pptx file2.pptx ...")
        return

    print("=" * 60)
    print("  SEMANTIC OVERLAY GENERATION")
    print("=" * 60)

    for path in files:
        if not os.path.exists(path):
            print(f"\n  SKIP (not found): {path}")
            continue
        process_file(path)

    print(f"\n{'=' * 60}")
    print(f"  Overlays saved to: {_OUT_DIR}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
