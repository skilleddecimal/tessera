#!/usr/bin/env python3
"""
pptx_to_template.py — Extract a .pptx deck and generate a reusable TypeScript template.

Usage:
    python pptx_to_template.py <input.pptx> [--out <template_name>] [--slides 2,4,5]

What it does:
  1. Unpacks every slide → extracts shapes, positions, colors, text, groupings
  2. Converts slides to images for visual reference
  3. Clusters shapes into logical "rows" per slide
  4. Detects dominant color palettes
  5. Emits a fully typed .ts template file with one async function per slide

The generated .ts follows the same conventions as funnel_templates.ts:
  - pptxgenjs + sharp + react-icons
  - Gradient bars via SVG→PNG
  - Configurable stages[], colors[], title, etc.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import textwrap
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.dml.color import RGBColor


# ═══════════════════════════════════════════════════════════════════════════════
# Data models
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ExtractedShape:
    """One shape on a slide."""
    shape_type: str           # "rectangle", "oval", "freeform", "text_box", "image", "group", "auto_shape"
    x: float                  # inches from left
    y: float                  # inches from top
    w: float                  # width in inches
    h: float                  # height in inches
    text: str = ""
    font_size: Optional[float] = None
    font_bold: bool = False
    font_color: str = ""      # hex e.g. "F5A623"
    fill_color: str = ""      # hex
    fill_gradient: list = field(default_factory=list)  # list of hex stops
    line_color: str = ""
    line_width: float = 0.0
    rotation: float = 0.0
    auto_shape_type: str = ""  # e.g. "ROUNDED_RECTANGLE", "RIGHT_TRIANGLE"
    opacity: float = 1.0
    children: list = field(default_factory=list)  # for groups

@dataclass
class ExtractedSlide:
    """All shapes + metadata for one slide."""
    index: int
    width: float              # slide width inches
    height: float             # slide height inches
    bg_color: str = ""
    shapes: list = field(default_factory=list)  # list[ExtractedShape]
    image_path: str = ""      # path to rendered jpg


@dataclass
class RowCluster:
    """A horizontal band of shapes that form one 'stage' in a funnel."""
    y_center: float
    shapes: list = field(default_factory=list)
    dominant_color: str = ""
    has_bar: bool = False
    bar_width: float = 0.0
    bar_height: float = 0.0
    bar_x: float = 0.0
    text_items: list = field(default_factory=list)  # [{text, font_size, bold, x, y, w}]
    has_icon: bool = False


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 1: Extract raw data from PPTX
# ═══════════════════════════════════════════════════════════════════════════════

def emu_to_inches(emu_val) -> float:
    """Convert EMU to inches, handling None."""
    if emu_val is None:
        return 0.0
    return round(emu_val / 914400, 4)


def extract_color(color_obj) -> str:
    """Safely extract hex color string from a pptx color object."""
    try:
        if color_obj and color_obj.type is not None:
            rgb = color_obj.rgb
            if rgb:
                return str(rgb).upper()
    except (AttributeError, TypeError, ValueError):
        pass
    return ""


def extract_fill(shape) -> tuple:
    """Return (solid_color_hex, gradient_stops_list)."""
    solid = ""
    gradient = []
    try:
        fill = shape.fill
        if fill.type is not None:
            ft = str(fill.type)
            if "SOLID" in ft:
                solid = extract_color(fill.fore_color)
            elif "GRADIENT" in ft:
                for stop in fill.gradient_stops:
                    c = extract_color(stop.color)
                    if c:
                        gradient.append(c)
    except Exception:
        pass

    # Aggressive XML fallback: scan all srgbClr values in the shape
    if not solid and not gradient:
        try:
            xml = shape._element.xml
            # solidFill
            m = re.search(r'<a:solidFill>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
            if m:
                solid = m.group(1).upper()
            # gradient stops
            stops = re.findall(r'<a:gs[^>]*>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
            if stops:
                gradient = [s.upper() for s in stops]
            # Also look for scheme-mapped or theme colors with srgbClr
            if not solid and not gradient:
                all_colors = re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', xml)
                if all_colors:
                    # Use the most common non-white/black color
                    skip = {"FFFFFF", "000000", "F0F0F0", "E8E8E8", "E6E6E6"}
                    filtered = [c.upper() for c in all_colors if c.upper() not in skip]
                    if filtered:
                        solid = Counter(filtered).most_common(1)[0][0]
        except Exception:
            pass
    return solid, gradient


def extract_shape(shape) -> ExtractedShape:
    """Recursively extract a single shape."""
    es = ExtractedShape(
        shape_type="unknown",
        x=emu_to_inches(shape.left),
        y=emu_to_inches(shape.top),
        w=emu_to_inches(shape.width),
        h=emu_to_inches(shape.height),
        rotation=shape.rotation or 0.0,
    )

    # Shape type
    st = shape.shape_type
    if st == MSO_SHAPE_TYPE.AUTO_SHAPE:
        es.shape_type = "auto_shape"
        try:
            es.auto_shape_type = str(shape.auto_shape_type).split("(")[0].strip().replace("MSO_AUTO_SHAPE_TYPE.", "")
        except Exception:
            pass
    elif st == MSO_SHAPE_TYPE.TEXT_BOX:
        es.shape_type = "text_box"
    elif st == MSO_SHAPE_TYPE.PICTURE:
        es.shape_type = "image"
    elif st == MSO_SHAPE_TYPE.GROUP:
        es.shape_type = "group"
        try:
            for child in shape.shapes:
                es.children.append(extract_shape(child))
        except Exception:
            pass
    elif st == MSO_SHAPE_TYPE.FREEFORM:
        es.shape_type = "freeform"
    elif st == MSO_SHAPE_TYPE.PLACEHOLDER:
        es.shape_type = "placeholder"
    else:
        es.shape_type = str(st).split(".")[-1].lower() if st else "unknown"

    # Text
    if shape.has_text_frame:
        parts = []
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                parts.append(run.text)
                if run.font:
                    if run.font.size:
                        es.font_size = run.font.size.pt
                    es.font_bold = bool(run.font.bold)
                    fc = extract_color(run.font.color)
                    if fc:
                        es.font_color = fc
        es.text = " ".join(parts).strip()

    # Fill
    solid, grad = extract_fill(shape)
    es.fill_color = solid
    es.fill_gradient = grad

    # Line
    try:
        ln = shape.line
        if ln and ln.fill and ln.fill.type is not None:
            es.line_color = extract_color(ln.color)
            if ln.width:
                es.line_width = round(ln.width.pt, 2)
    except Exception:
        pass

    return es


def extract_slide_bg(slide) -> str:
    """Try to get slide background color."""
    try:
        bg = slide.background
        fill = bg.fill
        if fill.type is not None and "SOLID" in str(fill.type):
            return extract_color(fill.fore_color)
    except Exception:
        pass
    # XML fallback
    try:
        xml = slide._element.xml
        # Look for bg solidFill
        m = re.search(r'<p:bg>.*?<a:solidFill>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml, re.DOTALL)
        if m:
            return m.group(1).upper()
    except Exception:
        pass
    return "E8E8E8"  # default gray


def extract_pptx(pptx_path: str, slide_indices: list = None) -> list:
    """Extract all slides (or selected ones) from a PPTX. Returns list[ExtractedSlide]."""
    prs = Presentation(pptx_path)
    sw = emu_to_inches(prs.slide_width)
    sh = emu_to_inches(prs.slide_height)

    slides = []
    for idx, slide in enumerate(prs.slides, start=1):
        if slide_indices and idx not in slide_indices:
            continue

        es = ExtractedSlide(index=idx, width=sw, height=sh)
        es.bg_color = extract_slide_bg(slide)

        for shape in slide.shapes:
            extracted = extract_shape(shape)
            es.shapes.append(extracted)
            # Flatten group children into top-level for analysis
            if extracted.shape_type == "group":
                for child in extracted.children:
                    # Adjust child coords relative to group
                    child.x += extracted.x
                    child.y += extracted.y
                    es.shapes.append(child)

        slides.append(es)

    return slides


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 1b: Convert slides to images
# ═══════════════════════════════════════════════════════════════════════════════

def render_slide_images(pptx_path: str, work_dir: str) -> dict:
    """Convert PPTX to per-slide JPGs. Returns {slide_num: path}."""
    pdf_path = os.path.join(work_dir, "deck.pdf")
    prefix = os.path.join(work_dir, "slide")

    soffice_script = "/mnt/skills/public/pptx/scripts/office/soffice.py"
    if os.path.exists(soffice_script):
        subprocess.run(
            ["python", soffice_script, "--headless", "--convert-to", "pdf",
             "--outdir", work_dir, pptx_path],
            capture_output=True, timeout=120
        )
        # soffice puts the pdf next to input or in outdir
        base = os.path.splitext(os.path.basename(pptx_path))[0]
        candidate = os.path.join(work_dir, base + ".pdf")
        if os.path.exists(candidate):
            pdf_path = candidate
    else:
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "pdf",
             "--outdir", work_dir, pptx_path],
            capture_output=True, timeout=120
        )
        base = os.path.splitext(os.path.basename(pptx_path))[0]
        pdf_path = os.path.join(work_dir, base + ".pdf")

    if not os.path.exists(pdf_path):
        print(f"  ⚠ Could not convert to PDF. Skipping image rendering.")
        return {}

    subprocess.run(
        ["pdftoppm", "-jpeg", "-r", "150", pdf_path, prefix],
        capture_output=True, timeout=120
    )

    result = {}
    for f in sorted(os.listdir(work_dir)):
        if f.startswith("slide-") and f.endswith(".jpg"):
            m = re.search(r"slide-(\d+)\.jpg", f)
            if m:
                result[int(m.group(1))] = os.path.join(work_dir, f)
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 2: Analyze patterns
# ═══════════════════════════════════════════════════════════════════════════════

def cluster_into_rows(shapes: list, tolerance: float = 0.5) -> list:
    """
    Group shapes into horizontal rows based on y-position proximity.
    Returns list[RowCluster] sorted top-to-bottom.
    """
    if not shapes:
        return []

    # Sort by vertical center
    sorted_shapes = sorted(shapes, key=lambda s: s.y + s.h / 2)

    rows = []
    current_row = RowCluster(y_center=sorted_shapes[0].y + sorted_shapes[0].h / 2)
    current_row.shapes.append(sorted_shapes[0])

    for s in sorted_shapes[1:]:
        cy = s.y + s.h / 2
        if abs(cy - current_row.y_center) <= tolerance:
            current_row.shapes.append(s)
            # Update center as running average
            n = len(current_row.shapes)
            current_row.y_center = sum(sh.y + sh.h / 2 for sh in current_row.shapes) / n
        else:
            rows.append(current_row)
            current_row = RowCluster(y_center=cy)
            current_row.shapes.append(s)
    rows.append(current_row)

    # Analyze each row
    for row in rows:
        colors = []
        for s in row.shapes:
            # Detect bars (wide rectangles, freeforms, images acting as bars)
            is_bar = (
                s.w > 1.0 and s.h < 1.5 and s.h > 0.1
                and s.shape_type in ("auto_shape", "freeform", "image", "unknown", "placeholder")
                and s.w / max(s.h, 0.01) > 1.5  # aspect ratio check
            )
            if is_bar and s.w > row.bar_width:
                row.has_bar = True
                row.bar_width = s.w
                row.bar_height = s.h
                row.bar_x = s.x

            # Collect colors
            if s.fill_color and s.fill_color not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
                colors.append(s.fill_color)
            for gc in s.fill_gradient:
                if gc not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
                    colors.append(gc)
            if s.font_color and s.font_color not in ("FFFFFF", "000000", "222222", "333333", "666666", "888888", "CCCCCC"):
                colors.append(s.font_color)

            # Collect text
            if s.text.strip():
                row.text_items.append({
                    "text": s.text.strip(),
                    "font_size": s.font_size,
                    "bold": s.font_bold,
                    "x": s.x,
                    "y": s.y,
                    "w": s.w,
                })

            # Detect icons (small images or small ovals)
            if (s.shape_type == "image" and s.w < 0.8 and s.h < 0.8) or \
               (s.shape_type == "auto_shape" and "OVAL" in s.auto_shape_type and s.w < 0.8):
                row.has_icon = True

        if colors:
            row.dominant_color = Counter(colors).most_common(1)[0][0]

    return rows


def detect_palette(slides: list) -> list:
    """Extract the dominant color palette across all slides, including from embedded images."""
    color_counts = Counter()
    skip = {"FFFFFF", "F0F0F0", "E8E8E8", "E6E6E6", "000000", "222222", "333333",
            "666666", "888888", "CCCCCC", "AAAAAA", "F5F5F5", "FAFAFA"}

    for slide in slides:
        for s in slide.shapes:
            if s.fill_color and s.fill_color not in skip:
                color_counts[s.fill_color] += 2
            for gc in s.fill_gradient:
                if gc not in skip:
                    color_counts[gc] += 2
            if s.font_color and s.font_color not in skip:
                color_counts[s.font_color] += 1

    # If we found very few colors, try extracting from embedded images in the PPTX
    if len(color_counts) < 3:
        try:
            from PIL import Image
            import io
            from pptx import Presentation as _Prs

            # Re-open to get image blobs
            for slide in slides:
                for s in slide.shapes:
                    if s.shape_type == "image" and s.w > 1.0:
                        # Try to sample colors from the shape's XML-referenced image
                        pass

            # Alternative: sample from rendered slide images
            for slide in slides:
                if slide.image_path and os.path.exists(slide.image_path):
                    img = Image.open(slide.image_path).convert("RGB")
                    w, h = img.size
                    # Sample pixels from the middle band (where funnel bars typically are)
                    y_start = int(h * 0.2)
                    y_end = int(h * 0.85)
                    step = max(1, (y_end - y_start) // 40)
                    for y in range(y_start, y_end, step):
                        for x in range(0, w, max(1, w // 30)):
                            r, g, b = img.getpixel((x, y))
                            hex_c = f"{r:02X}{g:02X}{b:02X}"
                            # Skip near-white, near-black, and grays
                            if hex_c in skip:
                                continue
                            saturation = max(r, g, b) - min(r, g, b)
                            if saturation < 30:
                                continue  # skip grays
                            # Quantize to reduce noise (round to nearest 16)
                            qr = (r // 16) * 16
                            qg = (g // 16) * 16
                            qb = (b // 16) * 16
                            hex_q = f"{qr:02X}{qg:02X}{qb:02X}"
                            color_counts[hex_q] += 1
        except ImportError:
            pass

    # Return top 8 colors, deduplicating near-matches
    raw = [c for c, _ in color_counts.most_common(20)]
    palette = []
    for c in raw:
        if len(palette) >= 8:
            break
        # Skip if too close to an existing palette color
        too_close = False
        cr, cg, cb = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        for existing in palette:
            er, eg, eb = int(existing[0:2], 16), int(existing[2:4], 16), int(existing[4:6], 16)
            if abs(cr - er) + abs(cg - eg) + abs(cb - eb) < 48:
                too_close = True
                break
        if not too_close:
            palette.append(c)

    return palette if palette else ["F5A623", "D4A017", "6E7B4D", "4E8B6E", "3A7D8C"]


def detect_layout_type(rows: list, slide: ExtractedSlide) -> str:
    """
    Heuristic to classify a slide's layout pattern.
    Returns one of: "horizontal_bars", "paired_bars", "trapezoid_funnel",
                     "numbered_bars", "split_bars", "generic"
    """
    if not rows:
        return "generic"

    # Also consider rows with wide shapes (freeforms acting as bars)
    bar_rows = []
    for r in rows:
        if r.has_bar:
            bar_rows.append(r)
        else:
            # Check for wide freeforms/shapes that could be bars
            wide_shapes = [s for s in r.shapes if s.w > 1.5 and s.h > 0.1 and s.h < 2.0]
            if wide_shapes:
                best = max(wide_shapes, key=lambda s: s.w)
                r.has_bar = True
                r.bar_width = best.w
                r.bar_height = best.h
                r.bar_x = best.x
                bar_rows.append(r)

    if len(bar_rows) < 2:
        return "generic"

    # Check if bars narrow progressively (with tolerance)
    widths = [r.bar_width for r in bar_rows]
    narrowing = all(widths[i] >= widths[i + 1] - 0.5 for i in range(len(widths) - 1))

    # Also check if the widest is significantly wider than the narrowest
    if not narrowing and max(widths) / max(min(widths), 0.1) < 1.3:
        return "generic"

    if not narrowing:
        # Try sorting by width and see if there's a clear taper
        sorted_w = sorted(widths, reverse=True)
        narrowing = sorted_w[0] > sorted_w[-1] * 1.3

    if not narrowing:
        return "generic"

    # Check for paired bars (two wide shapes per row with a gap)
    bars_per_row = []
    for row in bar_rows:
        wide_count = sum(1 for s in row.shapes if s.w > 1.0 and s.h < 1.5 and s.h > 0.1)
        bars_per_row.append(wide_count)

    if all(b >= 2 for b in bars_per_row):
        has_white_bar = any(
            any(s.fill_color in ("FFFFFF", "") and s.w > 1.0 for s in row.shapes)
            for row in bar_rows
        )
        if has_white_bar:
            return "split_bars"
        return "paired_bars"

    # Check for trapezoid shapes
    freeform_count = sum(
        1 for row in bar_rows
        for s in row.shapes if s.shape_type == "freeform" and s.w > 1.5
    )
    if freeform_count >= len(bar_rows) * 0.5:
        return "trapezoid_funnel"

    # Width taper ratio check for trapezoid
    if len(widths) >= 3 and max(widths) / max(min(widths), 0.1) > 2.5:
        return "trapezoid_funnel"

    # Check for step numbers
    has_numbers = any(
        any(re.match(r"^0?\d\.$", ti["text"]) for ti in row.text_items)
        for row in bar_rows
    )

    # Check bar alignment
    bar_xs = [r.bar_x for r in bar_rows]
    left_aligned = all(abs(x - bar_xs[0]) < 0.5 for x in bar_xs)
    right_aligned_edges = [r.bar_x + r.bar_width for r in bar_rows]
    right_aligned = all(abs(x - right_aligned_edges[0]) < 0.5 for x in right_aligned_edges)

    if has_numbers and right_aligned:
        return "numbered_bars"
    if has_numbers:
        return "numbered_bars"
    if left_aligned:
        return "horizontal_bars"
    if right_aligned:
        return "numbered_bars"

    return "horizontal_bars"


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 3: Generate TypeScript template
# ═══════════════════════════════════════════════════════════════════════════════

HEADER_TS = '''\
import pptxgen from "pptxgenjs";
import React from "react";
import ReactDOMServer from "react-dom/server";
import sharp from "sharp";
import { FaTag, FaPause, FaTrash, FaFilm, FaStar, FaRocket, FaBullseye, FaUsers } from "react-icons/fa";
import type { IconType } from "react-icons";

// ─── Type Definitions ────────────────────────────────────────────────────────

interface FunnelStage {
  label?: string;
  value?: string;
  secondValue?: string;
  description?: string;
  icon?: boolean;
}

type PaletteName = keyof typeof PALETTES;

interface BaseConfig {
  title?: string;
  subtitle?: string;
  stages?: FunnelStage[];
  colors?: string[];
  bgColor?: string;
  footerTitle?: string;
  pageNum?: number;
  showArrow?: boolean;
}

// ─── Icon Helpers ────────────────────────────────────────────────────────────

function renderIconSvg(IconComponent: IconType, color: string = "#FFFFFF", size: number = 256): string {
  return ReactDOMServer.renderToStaticMarkup(
    React.createElement(IconComponent, { color, size: String(size) })
  );
}

async function iconToBase64Png(IconComponent: IconType, color: string, size: number = 256): Promise<string> {
  const svg: string = renderIconSvg(IconComponent, color, size);
  const pngBuffer: Buffer = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + pngBuffer.toString("base64");
}

const DEFAULT_ICONS: IconType[] = [FaTag, FaPause, FaTrash, FaFilm, FaStar, FaRocket, FaBullseye, FaUsers];

// ─── Color Palette Presets ───────────────────────────────────────────────────

'''

UTILS_TS = '''\

// ─── Gradient image generation helpers ───────────────────────────────────────

async function makeGradientBar(colorLeft: string, colorRight: string, w: number, h: number): Promise<string> {
  const pw: number = Math.round(w * 96);
  const ph: number = Math.round(h * 96);
  const svg: string = `<svg xmlns="http://www.w3.org/2000/svg" width="${pw}" height="${ph}">
    <defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" style="stop-color:#${colorLeft}"/>
      <stop offset="100%" style="stop-color:#${colorRight}"/>
    </linearGradient></defs>
    <rect width="${pw}" height="${ph}" rx="${Math.round(ph / 2)}" fill="url(#g)"/>
  </svg>`;
  const buf: Buffer = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

async function makeGradientTrapezoid(
  colorLeft: string, colorRight: string, topW: number, bottomW: number, h: number
): Promise<string> {
  const pw: number = Math.round(topW * 96);
  const ph: number = Math.round(h * 96);
  const bpw: number = Math.round(bottomW * 96);
  const offsetLeft: number = Math.round((pw - bpw) / 2);
  const offsetRight: number = pw - offsetLeft;
  const svg: string = `<svg xmlns="http://www.w3.org/2000/svg" width="${pw}" height="${ph}">
    <defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" style="stop-color:#${colorLeft}"/>
      <stop offset="100%" style="stop-color:#${colorRight}"/>
    </linearGradient></defs>
    <polygon points="0,0 ${pw},0 ${offsetRight},${ph} ${offsetLeft},${ph}" fill="url(#g)"/>
  </svg>`;
  const buf: Buffer = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

function lightenColor(hex: string, amount: number = 40): string {
  let r: number = parseInt(hex.substring(0, 2), 16);
  let g: number = parseInt(hex.substring(2, 4), 16);
  let b: number = parseInt(hex.substring(4, 6), 16);
  r = Math.min(255, r + amount);
  g = Math.min(255, g + amount);
  b = Math.min(255, b + amount);
  return [r, g, b].map((c) => c.toString(16).padStart(2, "0")).join("");
}

// ─── Footer bar helper ──────────────────────────────────────────────────────

function addFooter(
  slide: pptxgen.Slide, pres: pptxgen,
  title: string, pageNum: number, accentColor: string
): void {
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 5.2, w: 10, h: 0.425,
    fill: { color: "F0F0F0" },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 8.95, y: 5.2, w: 1.05, h: 0.425,
    fill: { color: accentColor },
  });
  slide.addText(title.toUpperCase(), {
    x: 0.5, y: 5.2, w: 5, h: 0.425,
    fontSize: 8, fontFace: "Arial", bold: true,
    color: "888888", charSpacing: 2, valign: "middle", margin: 0,
  });
  slide.addText(`PAGE  |  ${pageNum}`, {
    x: 8.95, y: 5.2, w: 1.05, h: 0.425,
    fontSize: 8, fontFace: "Arial", color: "FFFFFF",
    align: "center", valign: "middle", margin: 0,
  });
}

'''


def generate_horizontal_bars_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate a horizontal bar funnel function."""
    bar_rows = [r for r in rows if r.has_bar]
    if not bar_rows:
        return ""

    max_bar_w = max(r.bar_width for r in bar_rows)
    min_bar_w = min(r.bar_width for r in bar_rows)
    bar_h = bar_rows[0].bar_height
    start_y = bar_rows[0].y_center - bar_h / 2
    row_h = (bar_rows[-1].y_center - bar_rows[0].y_center) / max(len(bar_rows) - 1, 1)
    bar_x = bar_rows[0].bar_x

    # Detect if there's text to the right of bars
    text_x = 0
    for row in bar_rows:
        for ti in row.text_items:
            if ti["x"] > bar_x + max_bar_w * 0.5:
                text_x = max(text_x, ti["x"])
    if text_x == 0:
        text_x = round(max_bar_w + bar_x + 0.4, 1)

    # Detect arrow
    has_arrow = any(
        s.shape_type in ("auto_shape", "freeform") and s.w < 0.2 and s.h > 1.5
        for s in slide.shapes
    )

    return f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Horizontal Bar Funnel (extracted from slide {slide.index})
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Funnel Infographic",
    subtitle = "",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "FUNNEL INFOGRAPHIC",
    pageNum = {slide.index},
    showArrow = {str(has_arrow).lower()},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  slide.addText(title, {{
    x: {text_x}, y: 0.3, w: {round(slide.width - text_x - 0.3, 1)}, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true, color: "222222", margin: 0,
  }});

  if (subtitle) {{
    slide.addText(subtitle, {{
      x: {text_x}, y: 1.1, w: {round(slide.width - text_x - 0.3, 1)}, h: 0.5,
      fontSize: 11, fontFace: "Arial", color: "666666", margin: 0,
    }});
  }}

  const n: number = stages.length;
  const startY: number = subtitle ? {round(start_y, 1)} : {round(start_y - 0.2, 1)};
  const totalH: number = {round(row_h * len(bar_rows), 1)};
  const rowH: number = totalH / n;
  const maxBarW: number = {round(max_bar_w, 1)};
  const minBarW: number = {round(min_bar_w, 1)};

  if (showArrow) {{
    const arrowX: number = {round(bar_x + 0.35, 2)};
    slide.addShape(pres.shapes.RECTANGLE, {{
      x: arrowX - 0.03, y: startY, w: 0.06, h: totalH - 0.1,
      fill: {{ color: "FFFFFF" }},
    }});
    slide.addText("▼", {{
      x: arrowX - 0.15, y: startY + totalH - 0.35, w: 0.3, h: 0.35,
      fontSize: 18, color: "FFFFFF", align: "center", valign: "middle", margin: 0,
    }});
  }}

  for (let i = 0; i < n; i++) {{
    const stage: FunnelStage = stages[i];
    const y: number = startY + i * rowH;
    const barW: number = maxBarW - ((maxBarW - minBarW) * i) / (n - 1 || 1);
    const barH: number = rowH * {round(bar_h / row_h, 2)};
    const barX: number = {round(bar_x, 1)};
    const color: string = colors[i % colors.length];
    const lightColor: string = lightenColor(color, 50);

    const gradData: string = await makeGradientBar(lightColor, color, barW, barH);
    slide.addImage({{ data: gradData, x: barX, y: y + (rowH - barH) / 2, w: barW, h: barH }});

    if (stage.icon !== false) {{
      const iconComp: IconType = DEFAULT_ICONS[i % DEFAULT_ICONS.length];
      const iconData: string = await iconToBase64Png(iconComp, "#FFFFFF", 256);
      slide.addImage({{
        data: iconData,
        x: barX + barW * 0.45, y: y + (rowH - 0.3) / 2, w: 0.3, h: 0.3,
      }});
    }}

    const textX: number = {round(text_x, 1)};
    if (stage.value) {{
      slide.addText(stage.value, {{
        x: textX, y: y + (rowH - barH) / 2, w: 2, h: barH * 0.6,
        fontSize: 22, fontFace: "Arial", bold: true, color: color, margin: 0,
      }});
    }}
    if (stage.secondValue) {{
      slide.addText(stage.secondValue, {{
        x: textX + 2.1, y: y + (rowH - barH) / 2, w: 2, h: barH * 0.6,
        fontSize: 22, fontFace: "Arial", bold: true, color: color, margin: 0,
      }});
    }}
    if (stage.label) {{
      slide.addText(stage.label, {{
        x: textX, y: y + (rowH - barH) / 2 + barH * 0.5, w: 4.0, h: barH * 0.5,
        fontSize: 10, fontFace: "Arial", color: "666666", margin: 0,
      }});
    }}
  }}

  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

'''


def generate_paired_bars_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate a paired bars function."""
    bar_rows = [r for r in rows if r.has_bar]
    if not bar_rows:
        return ""

    max_w = max(r.bar_width for r in bar_rows)
    min_w = min(r.bar_width for r in bar_rows)
    bar_h = bar_rows[0].bar_height

    return f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Paired Bars (extracted from slide {slide.index})
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Funnel Infographic",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "FUNNEL INFOGRAPHIC",
    pageNum = {slide.index},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  slide.addText(title, {{
    x: 0.5, y: 0.3, w: 9, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true, color: "222222", align: "center", margin: 0,
  }});

  const n: number = stages.length;
  const startY: number = 1.4;
  const totalH: number = 3.4;
  const rowH: number = totalH / n;
  const maxLabelW: number = {round(max_w * 0.55, 1)};
  const minLabelW: number = {round(min_w * 0.55, 1)};

  for (let i = 0; i < n; i++) {{
    const stage: FunnelStage = stages[i];
    const y: number = startY + i * rowH;
    const labelW: number = maxLabelW - ((maxLabelW - minLabelW) * i) / (n - 1 || 1);
    const barH: number = rowH * 0.6;
    const color: string = colors[i % colors.length];
    const lightColor: string = lightenColor(color, 50);

    const centerGap: number = 5.0;
    const labelX: number = centerGap - labelW - 0.35;
    const labelGradData: string = await makeGradientBar(lightColor, color, labelW, barH);
    slide.addImage({{ data: labelGradData, x: labelX, y: y, w: labelW, h: barH }});

    slide.addText(stage.label || "Description", {{
      x: labelX + 0.2, y: y, w: labelW - 0.4, h: barH,
      fontSize: 12, fontFace: "Arial", bold: true, color: "FFFFFF",
      align: "center", valign: "middle", margin: 0,
    }});

    const iconComp: IconType = DEFAULT_ICONS[i % DEFAULT_ICONS.length];
    const iconData: string = await iconToBase64Png(iconComp, "#FFFFFF", 256);
    slide.addShape(pres.shapes.OVAL, {{
      x: centerGap - 0.2, y: y + (barH - 0.4) / 2, w: 0.4, h: 0.4,
      fill: {{ color: color }},
    }});
    slide.addImage({{
      data: iconData,
      x: centerGap - 0.12, y: y + (barH - 0.24) / 2, w: 0.24, h: 0.24,
    }});

    const valueW: number = labelW * 0.9;
    const valueX: number = centerGap + 0.3;
    const valueGradData: string = await makeGradientBar(lightColor, color, valueW, barH);
    slide.addImage({{ data: valueGradData, x: valueX, y: y, w: valueW, h: barH }});

    slide.addText(stage.value || "25%", {{
      x: valueX, y: y, w: valueW, h: barH,
      fontSize: 16, fontFace: "Arial", bold: true, color: "FFFFFF",
      align: "center", valign: "middle", margin: 0,
    }});
  }}

  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

'''


def generate_numbered_bars_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate numbered step bars function."""
    bar_rows = [r for r in rows if r.has_bar]
    if not bar_rows:
        return ""

    max_w = max(r.bar_width for r in bar_rows)
    min_w = min(r.bar_width for r in bar_rows)

    return f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Numbered Step Bars (extracted from slide {slide.index})
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Funnel Infographic",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "FUNNEL INFOGRAPHIC",
    pageNum = {slide.index},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  slide.addText(title, {{
    x: 0.5, y: 0.3, w: 9, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true, color: "222222", align: "center", margin: 0,
  }});

  const n: number = stages.length;
  const startY: number = 1.3;
  const totalH: number = 3.6;
  const rowH: number = totalH / n;
  const maxBarW: number = {round(max_w, 1)};
  const minBarW: number = {round(min_w, 1)};

  for (let i = 0; i < n; i++) {{
    const stage: FunnelStage = stages[i];
    const y: number = startY + i * rowH;
    const barW: number = maxBarW - ((maxBarW - minBarW) * i) / (n - 1 || 1);
    const barH: number = rowH * 0.6;
    const color: string = colors[i % colors.length];
    const lightColor: string = lightenColor(color, 50);

    const barX: number = 9.5 - barW;
    const gradData: string = await makeGradientBar(lightColor, color, barW, barH);
    slide.addImage({{ data: gradData, x: barX, y: y, w: barW, h: barH }});

    const iconComp: IconType = DEFAULT_ICONS[i % DEFAULT_ICONS.length];
    const iconData: string = await iconToBase64Png(iconComp, "#FFFFFF", 256);
    slide.addShape(pres.shapes.OVAL, {{
      x: barX + 0.15, y: y + (barH - 0.38) / 2, w: 0.38, h: 0.38,
      fill: {{ color: color }},
    }});
    slide.addImage({{
      data: iconData,
      x: barX + 0.22, y: y + (barH - 0.24) / 2, w: 0.24, h: 0.24,
    }});

    slide.addText(stage.value || "25%", {{
      x: barX + 0.6, y: y, w: barW - 0.8, h: barH,
      fontSize: 16, fontFace: "Arial", bold: true, color: "FFFFFF",
      align: "right", valign: "middle", margin: 0,
    }});

    const numX: number = 0.5;
    slide.addText(`0${{i + 1}}.`, {{
      x: numX, y: y - 0.05, w: 0.7, h: barH + 0.1,
      fontSize: 28, fontFace: "Arial", bold: true, color: "CCCCCC", valign: "middle", margin: 0,
    }});

    slide.addText(stage.label || "Your text description", {{
      x: numX + 0.75, y: y, w: 3.0, h: barH * 0.5,
      fontSize: 12, fontFace: "Arial", bold: true, color: color, margin: 0,
    }});

    if (stage.description) {{
      slide.addText(stage.description, {{
        x: numX + 0.75, y: y + barH * 0.4, w: 3.0, h: barH * 0.6,
        fontSize: 9, fontFace: "Arial", color: "888888", margin: 0,
      }});
    }}
  }}

  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

'''


def generate_trapezoid_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate trapezoid V-funnel function."""
    return f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Trapezoid V-Funnel (extracted from slide {slide.index})
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Funnel Infographic",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "FUNNEL INFOGRAPHIC",
    pageNum = {slide.index},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  slide.addText(title, {{
    x: 0.5, y: 0.3, w: 9, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true, color: "222222", align: "center", margin: 0,
  }});

  const n: number = stages.length;
  const startY: number = 1.3;
  const totalH: number = 3.6;
  const bandH: number = totalH / n;
  const maxW: number = 8.5;
  const minW: number = 2.5;
  const funnelCenterX: number = 5.0;

  for (let i = 0; i < n; i++) {{
    const stage: FunnelStage = stages[i];
    const y: number = startY + i * bandH;
    const topW: number = maxW - ((maxW - minW) * i) / (n - 1 || 1);
    const bottomW: number = (i < n - 1) ? maxW - ((maxW - minW) * (i + 1)) / (n - 1 || 1) : minW * 0.7;
    const color: string = colors[i % colors.length];
    const lightColor: string = lightenColor(color, 40);

    const trapData: string = await makeGradientTrapezoid(lightColor, color, topW, bottomW, bandH * 0.92);
    const imgX: number = funnelCenterX - topW / 2;
    slide.addImage({{ data: trapData, x: imgX, y: y, w: topW, h: bandH * 0.92 }});

    const iconComp: IconType = DEFAULT_ICONS[i % DEFAULT_ICONS.length];
    const iconData: string = await iconToBase64Png(iconComp, "#FFFFFF", 256);
    slide.addImage({{
      data: iconData,
      x: imgX + topW * 0.12, y: y + (bandH * 0.92 - 0.3) / 2, w: 0.3, h: 0.3,
    }});

    const textRightEdge: number = funnelCenterX + topW * 0.3;
    slide.addText(stage.label || "Description", {{
      x: textRightEdge - topW * 0.35, y: y + 0.05, w: topW * 0.35, h: bandH * 0.45,
      fontSize: 12, fontFace: "Arial", bold: true, color: "FFFFFF", align: "right", margin: 0,
    }});

    if (stage.description) {{
      slide.addText(stage.description, {{
        x: textRightEdge - topW * 0.35, y: y + bandH * 0.42, w: topW * 0.35, h: bandH * 0.4,
        fontSize: 9, fontFace: "Arial", color: "FFFFFF", align: "right", margin: 0,
        transparency: 20,
      }});
    }}

    const rightEdge: number = funnelCenterX + topW / 2;
    slide.addText(`0${{i + 1}}.`, {{
      x: rightEdge - 1.0, y: y + (bandH * 0.92 - 0.6) / 2, w: 0.8, h: 0.6,
      fontSize: 28, fontFace: "Arial", bold: true, italic: true,
      color: "FFFFFF", valign: "middle", align: "right", margin: 0,
    }});
  }}

  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

'''


def generate_split_bars_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate split value + label bars function."""
    bar_rows = [r for r in rows if r.has_bar]
    max_w = max(r.bar_width for r in bar_rows) if bar_rows else 8.0
    min_w = min(r.bar_width for r in bar_rows) if bar_rows else 3.0

    return f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Split Value + Label Bars (extracted from slide {slide.index})
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Funnel Infographic",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "FUNNEL INFOGRAPHIC",
    pageNum = {slide.index},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  slide.addText(title, {{
    x: 0.5, y: 0.3, w: 9, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true, color: "222222", align: "center", margin: 0,
  }});

  const n: number = stages.length;
  const startY: number = 1.4;
  const totalH: number = 3.4;
  const rowH: number = totalH / n;
  const maxW: number = {round(max_w, 1)};
  const minW: number = {round(min_w, 1)};

  for (let i = 0; i < n; i++) {{
    const stage: FunnelStage = stages[i];
    const y: number = startY + i * rowH;
    const totalBarW: number = maxW - ((maxW - minW) * i) / (n - 1 || 1);
    const barH: number = rowH * 0.6;
    const barX: number = (10 - totalBarW) / 2;
    const color: string = colors[i % colors.length];
    const lightColor: string = lightenColor(color, 50);

    const whiteW: number = totalBarW * 0.45;
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {{
      x: barX, y: y, w: whiteW, h: barH,
      fill: {{ color: "FFFFFF", transparency: 30 }}, rectRadius: barH / 2 / 10,
    }});

    slide.addText(stage.value || "2565+", {{
      x: barX + 0.3, y: y, w: whiteW - 0.5, h: barH,
      fontSize: 16, fontFace: "Arial", bold: true, color: color,
      align: "center", valign: "middle", margin: 0,
    }});

    const colorW: number = totalBarW * 0.55;
    const colorX: number = barX + whiteW + 0.05;
    const gradData: string = await makeGradientBar(lightColor, color, colorW, barH);
    slide.addImage({{ data: gradData, x: colorX, y: y, w: colorW, h: barH }});

    slide.addText(stage.label || "Your text description here", {{
      x: colorX + 0.15, y: y, w: colorW - 0.3, h: barH,
      fontSize: 12, fontFace: "Arial", bold: true, color: "FFFFFF",
      align: "center", valign: "middle", margin: 0,
    }});
  }}

  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

'''


def generate_generic_fn(name: str, slide: ExtractedSlide, rows: list, palette: list) -> str:
    """Generate a generic reconstruction function that places shapes verbatim."""
    lines = []
    lines.append(f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// {name}: Generic layout (extracted from slide {slide.index})
// Shapes placed at their original positions. Customize as needed.
// ═══════════════════════════════════════════════════════════════════════════════

async function {name}(pres: pptxgen, config: BaseConfig): Promise<pptxgen.Slide> {{
  const {{
    title = "Slide {slide.index}",
    stages = [],
    colors = PALETTES.default,
    bgColor = "{slide.bg_color}",
    footerTitle = "INFOGRAPHIC",
    pageNum = {slide.index},
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};
''')

    for s in slide.shapes:
        if s.shape_type == "group":
            continue  # children already flattened
        if s.text.strip():
            color = s.font_color or "222222"
            fs = int(s.font_size) if s.font_size else 12
            bold = "true" if s.font_bold else "false"
            text_escaped = s.text.replace('"', '\\"').replace('\n', '\\n')
            lines.append(f'''\
  slide.addText("{text_escaped}", {{
    x: {round(s.x, 2)}, y: {round(s.y, 2)}, w: {round(s.w, 2)}, h: {round(s.h, 2)},
    fontSize: {fs}, fontFace: "Arial", bold: {bold}, color: "{color}", margin: 0,
  }});
''')
        elif s.fill_color and s.w > 0.1 and s.h > 0.1:
            lines.append(f'''\
  slide.addShape(pres.shapes.RECTANGLE, {{
    x: {round(s.x, 2)}, y: {round(s.y, 2)}, w: {round(s.w, 2)}, h: {round(s.h, 2)},
    fill: {{ color: "{s.fill_color}" }},
  }});
''')

    lines.append(f'''\
  addFooter(slide, pres, footerTitle, pageNum, colors[0]);
  return slide;
}}

''')
    return "".join(lines)


LAYOUT_GENERATORS = {
    "horizontal_bars": generate_horizontal_bars_fn,
    "paired_bars": generate_paired_bars_fn,
    "numbered_bars": generate_numbered_bars_fn,
    "trapezoid_funnel": generate_trapezoid_fn,
    "split_bars": generate_split_bars_fn,
    "generic": generate_generic_fn,
}


def generate_template(
    template_name: str,
    slides: list,
    palette: list,
    work_dir: str,
    out_path: str,
):
    """Orchestrate the full .ts generation."""
    parts = [HEADER_TS]

    # Palette block
    palette_str = ", ".join(f'"{c}"' for c in palette)
    parts.append(f'const PALETTES = {{\n  default: [{palette_str}],\n}};\n')
    parts.append(UTILS_TS)

    # Per-slide functions
    fn_names = []
    analysis_log = []

    for slide in slides:
        # Filter out tiny/invisible shapes
        visible = [s for s in slide.shapes if s.w > 0.05 and s.h > 0.05]
        rows = cluster_into_rows(visible)
        layout = detect_layout_type(rows, slide)

        fn_name = f"slide{slide.index}_{layout}"
        fn_names.append(fn_name)

        analysis_log.append({
            "slide": slide.index,
            "layout": layout,
            "function": fn_name,
            "rows": len(rows),
            "bar_rows": len([r for r in rows if r.has_bar]),
            "colors_found": [r.dominant_color for r in rows if r.dominant_color],
        })

        gen = LAYOUT_GENERATORS.get(layout, generate_generic_fn)
        parts.append(gen(fn_name, slide, rows, palette))

    # Exports
    exports = ", ".join(fn_names)
    parts.append(f'''\
// ═══════════════════════════════════════════════════════════════════════════════
// Exports
// ═══════════════════════════════════════════════════════════════════════════════

export {{
  {exports},
  addFooter,
  makeGradientBar,
  makeGradientTrapezoid,
  lightenColor,
  iconToBase64Png,
  renderIconSvg,
  PALETTES,
  DEFAULT_ICONS,
}};

export type {{ FunnelStage, PaletteName, BaseConfig }};
''')

    # Demo main
    parts.append(f'''
// ═══════════════════════════════════════════════════════════════════════════════
// DEMO: Generate all extracted styles
// ═══════════════════════════════════════════════════════════════════════════════

async function main(): Promise<void> {{
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.author = "{template_name} Template Generator";
  pres.title = "{template_name} Templates";

  const sampleStages: FunnelStage[] = [
    {{ label: "Stage 1", value: "75%", secondValue: "240K", description: "First stage description" }},
    {{ label: "Stage 2", value: "55%", secondValue: "180K", description: "Second stage description" }},
    {{ label: "Stage 3", value: "35%", secondValue: "85K",  description: "Third stage description" }},
    {{ label: "Stage 4", value: "15%", secondValue: "42K",  description: "Fourth stage description" }},
  ];

''')

    for i, fn_name in enumerate(fn_names):
        parts.append(f'''\
  console.log("  → Generating {fn_name}...");
  await {fn_name}(pres, {{
    title: "{fn_name.replace("_", " ").title()}",
    stages: sampleStages,
    colors: PALETTES.default,
    pageNum: {i + 1},
  }});

''')

    parts.append(f'''\
  const outPath: string = "/home/claude/{template_name}_Templates.pptx";
  await pres.writeFile({{ fileName: outPath }});
  console.log(`\\n✅ Generated: ${{outPath}}`);
}}

main().catch(console.error);
''')

    # Write the .ts file
    with open(out_path, "w") as f:
        f.write("".join(parts))

    # Write analysis JSON alongside
    analysis_path = out_path.replace(".ts", "_analysis.json")
    with open(analysis_path, "w") as f:
        json.dump({
            "source_pptx": os.path.basename(pptx_path),
            "palette": palette,
            "slides": analysis_log,
        }, f, indent=2)

    return analysis_log


# ═══════════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Extract a .pptx deck and generate a reusable TypeScript template."
    )
    parser.add_argument("pptx", help="Path to the input .pptx file")
    parser.add_argument("--out", default=None, help="Template name (default: derived from filename)")
    parser.add_argument("--slides", default=None, help="Comma-separated slide numbers to extract (default: all)")
    parser.add_argument("--workdir", default="/home/claude/_pptx_extract", help="Working directory")
    args = parser.parse_args()

    pptx_path = args.pptx
    if not os.path.exists(pptx_path):
        print(f"❌ File not found: {pptx_path}")
        sys.exit(1)

    template_name = args.out or Path(pptx_path).stem.replace(" ", "_").replace("-", "_")
    slide_indices = None
    if args.slides:
        slide_indices = [int(x.strip()) for x in args.slides.split(",")]

    work_dir = args.workdir
    os.makedirs(work_dir, exist_ok=True)

    print(f"\n📂 Source: {pptx_path}")
    print(f"📝 Template name: {template_name}")
    if slide_indices:
        print(f"📑 Slides: {slide_indices}")
    print()

    # Phase 1: Extract
    print("Phase 1: Extracting shapes from PPTX...")
    slides = extract_pptx(pptx_path, slide_indices)
    print(f"  Found {len(slides)} slide(s), total {sum(len(s.shapes) for s in slides)} shapes")

    # Phase 1b: Render images
    print("\nPhase 1b: Rendering slide images...")
    images = render_slide_images(pptx_path, work_dir)
    for s in slides:
        if s.index in images:
            s.image_path = images[s.index]
    print(f"  Rendered {len(images)} image(s)")

    # Phase 2: Detect palette
    print("\nPhase 2: Analyzing color palette...")
    palette = detect_palette(slides)
    print(f"  Dominant palette: {palette}")

    # Phase 2b: Analyze layouts
    print("\nPhase 2b: Detecting layout patterns...")
    for s in slides:
        visible = [sh for sh in s.shapes if sh.w > 0.05 and sh.h > 0.05]
        rows = cluster_into_rows(visible)
        layout = detect_layout_type(rows, s)
        print(f"  Slide {s.index}: {layout} ({len(rows)} rows, {len([r for r in rows if r.has_bar])} bar rows)")

    # Phase 3: Generate
    out_path = os.path.join(work_dir, f"{template_name}_templates.ts")
    print(f"\nPhase 3: Generating TypeScript template → {out_path}")
    analysis = generate_template(template_name, slides, palette, work_dir, out_path)
    print(f"  Generated {len(analysis)} function(s)")

    # Copy to outputs
    final_path = f"/mnt/user-data/outputs/{template_name}_templates.ts"
    subprocess.run(["cp", out_path, final_path])
    analysis_src = out_path.replace(".ts", "_analysis.json")
    analysis_dst = f"/mnt/user-data/outputs/{template_name}_analysis.json"
    if os.path.exists(analysis_src):
        subprocess.run(["cp", analysis_src, analysis_dst])

    print(f"\n✅ Done!")
    print(f"   Template: {final_path}")
    print(f"   Analysis: {analysis_dst}")
    print(f"   Images:   {work_dir}/slide-*.jpg")
