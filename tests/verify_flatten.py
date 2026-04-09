"""Verify Phase 1+2: completeness check + visual bounding box overlay.

Two verification methods:
  1. XML walk — independently count every element in spTree, compare to flatten output
  2. Visual overlay — render slide, draw bounding boxes on top, save for human inspection

Usage:
    python tests/verify_flatten.py                    # all test files
    python tests/verify_flatten.py D:/path/to/file.pptx  # specific file
"""

import sys
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree
from detect.ingest import ingest_slide
from detect.flatten import flatten_slide, _local_name

_SOFFICE = r'C:\Program Files\LibreOffice\program\soffice.exe'
_OUT_DIR = r'D:\Infotrain\Upload\verify_output'

ELEMENT_TAGS = {'sp', 'cxnSp', 'pic', 'graphicFrame', 'grpSp'}
SKIP_TAGS = {'nvGrpSpPr', 'grpSpPr', 'nvSpPr', 'spPr', 'txBody',
             'nvCxnSpPr', 'nvPicPr', 'nvGraphicFramePr', 'style',
             'graphic', 'xfrm', 'AlternateContent', 'contentPart'}

TEST_FILES = [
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


# ---------------------------------------------------------------------------
#  1. XML Completeness Check
# ---------------------------------------------------------------------------

def _walk_xml_count(el, depth=0) -> Dict[str, list]:
    """Walk spTree and collect every element with its path and xfrm status."""
    results = {'found': [], 'skipped_no_xfrm': [], 'groups': []}

    for child in el:
        tag = _local_name(child)
        if tag not in ELEMENT_TAGS:
            continue

        name = _get_name(child)
        has_xfrm = _has_xfrm(child, tag)

        if tag == 'grpSp':
            results['groups'].append({
                'name': name, 'depth': depth, 'has_xfrm': has_xfrm
            })
            if has_xfrm:
                results['found'].append({
                    'tag': tag, 'name': name, 'depth': depth
                })
            else:
                results['skipped_no_xfrm'].append({
                    'tag': tag, 'name': name, 'depth': depth
                })
            # Recurse into group
            sub = _walk_xml_count(child, depth + 1)
            results['found'].extend(sub['found'])
            results['skipped_no_xfrm'].extend(sub['skipped_no_xfrm'])
            results['groups'].extend(sub['groups'])
        else:
            if has_xfrm:
                results['found'].append({
                    'tag': tag, 'name': name, 'depth': depth
                })
            else:
                results['skipped_no_xfrm'].append({
                    'tag': tag, 'name': name, 'depth': depth
                })

    return results


def _has_xfrm(el, tag):
    """Check if element has an xfrm (position data)."""
    NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

    if tag == 'graphicFrame':
        if el.find(f'{{{NS_P}}}xfrm') is not None:
            return True

    if tag == 'grpSp':
        grpSpPr = el.find(f'{{{NS_P}}}grpSpPr')
        if grpSpPr is None:
            grpSpPr = el.find(f'{{{NS_A}}}grpSpPr')
        if grpSpPr is not None:
            return grpSpPr.find(f'{{{NS_A}}}xfrm') is not None
        return False

    # Standard: spPr/a:xfrm
    for child in el:
        if _local_name(child) == 'spPr':
            return child.find(f'{{{NS_A}}}xfrm') is not None
    return False


def _get_name(el):
    """Get element name from cNvPr."""
    NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
    NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    for prefix_tag in ['nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr', 'nvPicPr',
                       'nvGraphicFramePr']:
        for ns in [NS_P, NS_A]:
            nv = el.find(f'{{{ns}}}{prefix_tag}')
            if nv is not None:
                cnv = nv.find(f'{{{ns}}}cNvPr')
                if cnv is not None:
                    return cnv.get('name', '<unnamed>')
    return '<unknown>'


def xml_completeness_check(pptx_path: str) -> dict:
    """Compare XML element count against flatten output."""
    with open(pptx_path, 'rb') as f:
        pptx_bytes = f.read()

    data = ingest_slide(pptx_bytes, 0)
    elements = flatten_slide(data)

    xml_results = _walk_xml_count(data.sp_tree)

    xml_total = len(xml_results['found'])
    flatten_total = len(elements)

    return {
        'xml_found': xml_total,
        'xml_skipped': len(xml_results['skipped_no_xfrm']),
        'flatten_found': flatten_total,
        'match': xml_total == flatten_total,
        'skipped_details': xml_results['skipped_no_xfrm'],
        'groups': xml_results['groups'],
    }


# ---------------------------------------------------------------------------
#  2. Visual Bounding Box Overlay
# ---------------------------------------------------------------------------

def render_slide(pptx_path: str) -> bytes:
    """Render slide 1 to PNG via LibreOffice."""
    pptx_abs = str(Path(pptx_path).resolve())

    # Kill stale soffice
    subprocess.run(['taskkill', '/F', '/IM', 'soffice.bin'],
                   capture_output=True, timeout=5)

    with tempfile.TemporaryDirectory() as tmp_dir:
        subprocess.run([
            _SOFFICE, '--headless',
            '--convert-to', 'png',
            '--outdir', tmp_dir,
            pptx_abs,
        ], check=True, capture_output=True, timeout=60)

        png_name = Path(pptx_path).stem + '.png'
        png_path = os.path.join(tmp_dir, png_name)
        if os.path.exists(png_path):
            with open(png_path, 'rb') as f:
                return f.read()

    raise RuntimeError("LibreOffice render failed")


def create_overlay(pptx_path: str, out_path: str) -> dict:
    """Render slide and overlay bounding boxes for every flattened element."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return {'error': 'Pillow not installed (pip install Pillow)'}

    with open(pptx_path, 'rb') as f:
        pptx_bytes = f.read()

    data = ingest_slide(pptx_bytes, 0)
    elements = flatten_slide(data)

    # Render slide
    try:
        png_bytes = render_slide(pptx_path)
    except Exception as e:
        return {'error': f'Render failed: {e}'}

    import io
    img = Image.open(io.BytesIO(png_bytes))
    img_w, img_h = img.size

    # Scale factor from EMU to pixels
    scale_x = img_w / data.slide_w
    scale_y = img_h / data.slide_h

    draw = ImageDraw.Draw(img, 'RGBA')

    # Color by role/tag
    tag_colors = {
        'sp': (0, 120, 255, 80),        # blue
        'grpSp': (255, 165, 0, 60),      # orange
        'cxnSp': (0, 200, 0, 80),        # green
        'pic': (200, 0, 200, 80),        # purple
        'graphicFrame': (200, 200, 0, 80), # yellow
    }
    border_colors = {
        'sp': (0, 120, 255, 200),
        'grpSp': (255, 165, 0, 180),
        'cxnSp': (0, 200, 0, 200),
        'pic': (200, 0, 200, 200),
        'graphicFrame': (200, 200, 0, 200),
    }

    for el in elements:
        b = el.bbox
        x1 = int(b.x * scale_x)
        y1 = int(b.y * scale_y)
        x2 = int((b.x + b.cx) * scale_x)
        y2 = int((b.y + b.cy) * scale_y)

        fill = tag_colors.get(el.tag, (128, 128, 128, 60))
        border = border_colors.get(el.tag, (128, 128, 128, 180))

        # Draw semi-transparent fill
        draw.rectangle([x1, y1, x2, y2], fill=fill, outline=border, width=2)

        # Draw index label
        label = f"{el.index}"
        try:
            tw = draw.textlength(label)
        except Exception:
            tw = len(label) * 7
        draw.rectangle([x1, y1, x1 + tw + 4, y1 + 14],
                       fill=(0, 0, 0, 180))
        draw.text((x1 + 2, y1 + 1), label, fill=(255, 255, 255, 255))

    img.save(out_path)
    return {
        'elements': len(elements),
        'image_size': (img_w, img_h),
        'saved_to': out_path,
    }


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def main():
    files = sys.argv[1:] if len(sys.argv) > 1 else TEST_FILES
    os.makedirs(_OUT_DIR, exist_ok=True)

    print("=" * 80)
    print("  VERIFICATION: XML Completeness + Visual Overlay")
    print("=" * 80)

    for path in files:
        stem = Path(path).stem
        print(f"\n{'─' * 60}")
        print(f"  {stem}")
        print(f"{'─' * 60}")

        # 1. XML completeness
        try:
            result = xml_completeness_check(path)
            status = "MATCH" if result['match'] else "MISMATCH"
            print(f"  XML elements with xfrm:   {result['xml_found']}")
            print(f"  Flatten output:            {result['flatten_found']}")
            print(f"  XML elements without xfrm: {result['xml_skipped']}")
            print(f"  Status: {status}")

            if result['skipped_details']:
                print(f"  Skipped (no xfrm):")
                for s in result['skipped_details']:
                    print(f"    {s['tag']:15s} name={s['name']!r:30s} depth={s['depth']}")
        except Exception as e:
            print(f"  XML check FAILED: {e}")

        # 2. Visual overlay
        try:
            out_path = os.path.join(_OUT_DIR, f"{stem}_overlay.png")
            overlay = create_overlay(path, out_path)
            if 'error' in overlay:
                print(f"  Overlay: {overlay['error']}")
            else:
                print(f"  Overlay: {overlay['elements']} elements -> {overlay['saved_to']}")
        except Exception as e:
            print(f"  Overlay FAILED: {e}")

    print(f"\n{'=' * 80}")
    print(f"  Visual overlays saved to: {_OUT_DIR}")
    print(f"  Open them to verify every visible shape has a bounding box.")
    print(f"{'=' * 80}")


if __name__ == '__main__':
    main()
