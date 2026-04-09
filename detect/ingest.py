"""Phase 1: Ingest — extract raw data from a PPTX slide.

Reads the PPTX zip structure to extract:
  - spTree (shape tree XML)
  - Slide dimensions
  - Theme color map (scheme colors -> hex)
  - Media map (relationship IDs -> binary data)
  - Animation timing tree
  - Slide transition
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Dict, Optional, Tuple

from lxml import etree

from .types import SlideData

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
}


def ingest_slide(pptx_bytes: bytes, slide_index: int = 0) -> SlideData:
    """Extract all raw data from a PPTX slide.

    Args:
        pptx_bytes: The PPTX file as bytes.
        slide_index: 0-based slide index.

    Returns:
        SlideData with spTree, dimensions, theme map, media, animations.

    Raises:
        ValueError: If the slide index is out of range or PPTX is invalid.
    """
    with zipfile.ZipFile(io.BytesIO(pptx_bytes), 'r') as zf:
        # 1. Find slide path from presentation relationships
        slide_path = _resolve_slide_path(zf, slide_index)

        # 2. Parse slide XML -> extract spTree, animation, transition
        slide_xml = etree.parse(zf.open(slide_path))
        sp_tree = _extract_sp_tree(slide_xml)
        animation_tree = _extract_animation_tree(slide_xml)
        transition = _extract_transition(slide_xml)

        # 3. Slide dimensions from presentation.xml
        slide_w, slide_h = _extract_slide_dimensions(zf)

        # 4. Theme color map
        theme_map = _extract_theme_map(zf)

        # 5. Media map from slide relationships
        slide_rels_path = _rels_path_for(slide_path)
        media_map = _extract_media_map(zf, slide_rels_path)

    return SlideData(
        sp_tree=sp_tree,
        slide_w=slide_w,
        slide_h=slide_h,
        theme_map=theme_map,
        media_map=media_map,
        animation_tree=animation_tree,
        transition=transition,
        pptx_bytes=pptx_bytes,
        slide_index=slide_index,
    )


# ---------------------------------------------------------------------------
#  Internal helpers
# ---------------------------------------------------------------------------

def _resolve_slide_path(zf: zipfile.ZipFile, slide_index: int) -> str:
    """Find the zip path for the given slide index via presentation.xml.rels."""
    # Parse presentation.xml to get slide order
    pres_xml = etree.parse(zf.open('ppt/presentation.xml'))
    sld_id_lst = pres_xml.find('.//p:sldIdLst', NS)
    if sld_id_lst is None:
        raise ValueError("No slides found in presentation")

    sld_ids = list(sld_id_lst)
    if slide_index >= len(sld_ids):
        raise ValueError(
            f"Slide index {slide_index} out of range "
            f"(presentation has {len(sld_ids)} slides)")

    # Get the relationship ID for this slide
    r_id = sld_ids[slide_index].get(f'{{{NS["r"]}}}id')
    if not r_id:
        raise ValueError(f"Slide {slide_index} has no relationship ID")

    # Resolve rId to a file path via presentation.xml.rels
    pres_rels_path = 'ppt/_rels/presentation.xml.rels'
    pres_rels = etree.parse(zf.open(pres_rels_path))

    for rel in pres_rels.findall('.//rel:Relationship', NS):
        if rel.get('Id') == r_id:
            target = rel.get('Target')
            # Target is relative to ppt/ directory
            if target.startswith('/'):
                return target.lstrip('/')
            return f'ppt/{target}'

    raise ValueError(f"Could not resolve slide path for rId={r_id}")


def _extract_sp_tree(slide_xml: etree._ElementTree) -> etree._Element:
    """Extract the spTree element from slide XML."""
    sp_tree = slide_xml.find('.//p:cSld/p:spTree', NS)
    if sp_tree is None:
        raise ValueError("No spTree found in slide XML")
    return sp_tree


def _extract_animation_tree(
    slide_xml: etree._ElementTree,
) -> Optional[etree._Element]:
    """Extract the p:timing element (animation data) if present."""
    return slide_xml.find('.//p:timing', NS)


def _extract_transition(
    slide_xml: etree._ElementTree,
) -> Optional[etree._Element]:
    """Extract the p:transition element if present."""
    return slide_xml.find('.//p:transition', NS)


def _extract_slide_dimensions(zf: zipfile.ZipFile) -> Tuple[int, int]:
    """Read slide width and height from presentation.xml."""
    pres_xml = etree.parse(zf.open('ppt/presentation.xml'))
    sld_sz = pres_xml.find('.//p:sldSz', NS)
    if sld_sz is None:
        # Default 10x7.5 inches in EMU
        return 12192000, 6858000

    cx = int(sld_sz.get('cx', '12192000'))
    cy = int(sld_sz.get('cy', '6858000'))
    return cx, cy


def _extract_theme_map(zf: zipfile.ZipFile) -> Dict[str, str]:
    """Extract scheme color mappings from the first theme file.

    Returns dict like {"dk1": "#000000", "lt1": "#FFFFFF", "accent1": "#4472C4", ...}
    """
    theme_map = {}

    # Find theme file
    theme_path = None
    for name in zf.namelist():
        if re.match(r'ppt/theme/theme\d+\.xml', name):
            theme_path = name
            break

    if theme_path is None:
        return theme_map

    theme_xml = etree.parse(zf.open(theme_path))

    # Parse a:clrScheme
    clr_scheme = theme_xml.find('.//a:themeElements/a:clrScheme', NS)
    if clr_scheme is None:
        return theme_map

    for child in clr_scheme:
        color_name = etree.QName(child).localname
        # Each child has a sub-element like <a:srgbClr val="RRGGBB"/>
        # or <a:sysClr val="windowText" lastClr="RRGGBB"/>
        srgb = child.find('a:srgbClr', NS)
        if srgb is not None:
            theme_map[color_name] = f"#{srgb.get('val', '000000')}"
            continue
        sys_clr = child.find('a:sysClr', NS)
        if sys_clr is not None:
            last_clr = sys_clr.get('lastClr')
            if last_clr:
                theme_map[color_name] = f"#{last_clr}"

    return theme_map


def _extract_media_map(
    zf: zipfile.ZipFile,
    rels_path: str,
) -> Dict[str, bytes]:
    """Extract all media binaries referenced by a slide's relationships.

    Returns dict mapping relationship ID to binary data.
    Only includes image/audio/video relationships.
    """
    media_map = {}

    if rels_path not in zf.namelist():
        return media_map

    rels_xml = etree.parse(zf.open(rels_path))
    media_types = {
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/image',
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/audio',
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/video',
    }

    rels_dir = rels_path.rsplit('/', 1)[0].replace('/_rels', '')

    for rel in rels_xml.findall('.//rel:Relationship', NS):
        rel_type = rel.get('Type', '')
        if rel_type not in media_types:
            continue

        r_id = rel.get('Id')
        target = rel.get('Target', '')

        # Resolve relative path
        if target.startswith('/'):
            media_path = target.lstrip('/')
        elif target.startswith('..'):
            # Relative to slide directory, go up one level
            parts = rels_dir.split('/')
            target_parts = target.split('/')
            # Count leading '..'
            up_count = 0
            for p in target_parts:
                if p == '..':
                    up_count += 1
                else:
                    break
            base = '/'.join(parts[:max(0, len(parts) - up_count)])
            rest = '/'.join(target_parts[up_count:])
            media_path = f"{base}/{rest}" if base else rest
        else:
            media_path = f"{rels_dir}/{target}"

        if media_path in zf.namelist():
            media_map[r_id] = zf.read(media_path)

    return media_map


def _rels_path_for(file_path: str) -> str:
    """Get the .rels path for a given file path in the PPTX zip."""
    # ppt/slides/slide1.xml -> ppt/slides/_rels/slide1.xml.rels
    directory = file_path.rsplit('/', 1)[0]
    filename = file_path.rsplit('/', 1)[1]
    return f"{directory}/_rels/{filename}.rels"
