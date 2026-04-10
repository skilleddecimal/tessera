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
from typing import Dict, List, Optional, Tuple

from lxml import etree

from .types import SlideData, ThemeData

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
    'dgm': 'http://schemas.openxmlformats.org/drawingml/2006/diagram',
    'dsp': 'http://schemas.microsoft.com/office/drawing/2008/diagram',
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

        # 4. Slide rels path (used for media, placeholders, theme chain)
        slide_rels_path = _rels_path_for(slide_path)

        # 5. Media map from slide relationships
        media_map = _extract_media_map(zf, slide_rels_path)

        # 6. SmartArt diagram drawings
        smartart_trees = _extract_smartart_trees(zf, sp_tree, slide_rels_path)

        # 7. Placeholder xfrms from layout/master chain
        placeholder_xfrms = _extract_placeholder_xfrms(zf, slide_rels_path)

        # 8. Theme layer — master/layout shapes, fonts, background, colors.
        #    Returns resolved theme.xml path for this slide's master chain.
        theme_data, theme_path = _extract_theme_data(
            zf, slide_xml, slide_rels_path)

        # 9. Theme color map — prefer themeOverride on slide rels, then the
        #    resolved master→theme, then the legacy first-theme fallback.
        theme_map = _resolve_theme_map(zf, slide_rels_path, theme_path)

        # 10. Slide-level background override (Gap 22)
        slide_background = _extract_slide_background(slide_xml)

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
        smartart_trees=smartart_trees,
        placeholder_xfrms=placeholder_xfrms,
        theme_data=theme_data,
        slide_background=slide_background,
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


def _extract_slide_background(
    slide_xml: etree._ElementTree,
) -> Optional[etree._Element]:
    """Extract the slide-level background (p:bg under p:cSld) if present."""
    return slide_xml.find('.//p:cSld/p:bg', NS)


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


def _extract_theme_map(
    zf: zipfile.ZipFile,
    theme_path: Optional[str] = None,
) -> Dict[str, str]:
    """Extract scheme color mappings from a specific theme file.

    Returns dict like {"dk1": "#000000", "lt1": "#FFFFFF", "accent1": "#4472C4", ...}

    If ``theme_path`` is None, falls back to the first theme file in the zip.
    """
    theme_map: Dict[str, str] = {}

    if theme_path is None:
        for name in zf.namelist():
            if re.match(r'ppt/theme/theme\d+\.xml', name):
                theme_path = name
                break

    if theme_path is None or theme_path not in zf.namelist():
        return theme_map

    theme_xml = etree.parse(zf.open(theme_path))
    return _parse_clr_scheme_from_tree(theme_xml)


def _parse_clr_scheme_from_tree(theme_xml: etree._ElementTree) -> Dict[str, str]:
    """Parse a:clrScheme from a theme or themeOverride tree into a flat map."""
    theme_map: Dict[str, str] = {}
    clr_scheme = theme_xml.find('.//a:themeElements/a:clrScheme', NS)
    if clr_scheme is None:
        # themeOverride places clrScheme directly under the root
        clr_scheme = theme_xml.find('.//a:clrScheme', NS)
    if clr_scheme is None:
        return theme_map

    for child in clr_scheme:
        color_name = etree.QName(child).localname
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


# ---------------------------------------------------------------------------
#  SmartArt extraction
# ---------------------------------------------------------------------------

def _extract_smartart_trees(
    zf: zipfile.ZipFile,
    sp_tree: etree._Element,
    slide_rels_path: str,
) -> Dict[str, etree._Element]:
    """Extract SmartArt diagram spTrees for graphicFrames that reference them.

    Returns a dict mapping graphicFrame shape name (from cNvPr) to the
    drawing's spTree. The drawing shapes use EMU coordinates relative to the
    graphicFrame's origin (1:1 mapping, offset only — no scaling).
    """
    smartart_trees: Dict[str, etree._Element] = {}

    if slide_rels_path not in zf.namelist():
        return smartart_trees

    # Parse slide rels to find diagramDrawing relationships
    rels_xml = etree.parse(zf.open(slide_rels_path))
    diagram_drawing_map: Dict[str, str] = {}  # rId -> target path
    diagram_data_map: Dict[str, str] = {}     # rId -> target path

    rels_dir = slide_rels_path.rsplit('/', 1)[0].replace('/_rels', '')

    for rel in rels_xml.findall('.//rel:Relationship', NS):
        rel_type = rel.get('Type', '')
        r_id = rel.get('Id', '')
        target = rel.get('Target', '')

        resolved = _resolve_rel_target(rels_dir, target)

        if 'diagramDrawing' in rel_type:
            diagram_drawing_map[r_id] = resolved
        elif 'diagramData' in rel_type:
            diagram_data_map[r_id] = resolved

    if not diagram_drawing_map:
        return smartart_trees

    # Build data-path-number -> drawing-path mapping
    # Convention: dataN.xml corresponds to drawingN.xml
    number_to_drawing: Dict[str, str] = {}
    for path in diagram_drawing_map.values():
        m = re.search(r'drawing(\d+)\.xml', path)
        if m:
            number_to_drawing[m.group(1)] = path

    # Walk spTree recursively to find graphicFrame elements with SmartArt
    # (they can be nested inside groups or mc:AlternateContent)
    for gf in sp_tree.iter():
        tag = _local_tag(gf)
        if tag != 'graphicFrame':
            continue

        # Check for dgm:relIds in graphic data
        graphic_data = gf.find(
            f'.//{{{NS["a"]}}}graphicData'
        )
        if graphic_data is None:
            continue

        # SmartArt URI check
        uri = graphic_data.get('uri', '')
        if 'diagram' not in uri:
            continue

        # Find the data rId from dgm:relIds
        rel_ids_el = graphic_data.find(f'{{{NS["dgm"]}}}relIds')
        if rel_ids_el is None:
            continue

        dm_rid = rel_ids_el.get(f'{{{NS["r"]}}}dm', '')
        if dm_rid and dm_rid in diagram_data_map:
            data_path = diagram_data_map[dm_rid]
            m = re.search(r'data(\d+)\.xml', data_path)
            if m and m.group(1) in number_to_drawing:
                drawing_path = number_to_drawing[m.group(1)]
                drawing_sp_tree = _parse_drawing_sp_tree(zf, drawing_path)
                if drawing_sp_tree is not None:
                    key = _get_shape_name(gf)
                    smartart_trees[key] = drawing_sp_tree

    return smartart_trees


def _parse_drawing_sp_tree(
    zf: zipfile.ZipFile,
    drawing_path: str,
) -> Optional[etree._Element]:
    """Parse a diagram drawing XML and return its spTree."""
    if drawing_path not in zf.namelist():
        return None

    drawing_xml = etree.parse(zf.open(drawing_path))
    root = drawing_xml.getroot()

    # The drawing root may use dsp: namespace
    # Look for spTree under any namespace
    for el in root.iter():
        if _local_tag(el) == 'spTree':
            return el

    return None


def _resolve_rel_target(rels_dir: str, target: str) -> str:
    """Resolve a relationship target path relative to the rels directory."""
    if target.startswith('/'):
        return target.lstrip('/')
    if target.startswith('..'):
        parts = rels_dir.split('/')
        target_parts = target.split('/')
        up_count = sum(1 for p in target_parts if p == '..')
        base = '/'.join(parts[:max(0, len(parts) - up_count)])
        rest = '/'.join(target_parts[up_count:])
        return f"{base}/{rest}" if base else rest
    return f"{rels_dir}/{target}"


def _local_tag(el: etree._Element) -> str:
    """Get local tag name without namespace."""
    tag = el.tag
    return tag.split('}', 1)[1] if '}' in tag else tag


def _get_shape_name(el: etree._Element) -> str:
    """Get a stable identifier for a shape element from its cNvPr.

    Uses the cNvPr 'name' attribute, falling back to 'id' attribute,
    falling back to a hash of the element's XML content.
    """
    NS_P = NS['p']
    # Try nvGraphicFramePr/cNvPr, nvSpPr/cNvPr, etc.
    for nv_tag in ['nvGraphicFramePr', 'nvSpPr', 'nvGrpSpPr',
                    'nvCxnSpPr', 'nvPicPr']:
        nv = el.find(f'{{{NS_P}}}{nv_tag}')
        if nv is not None:
            cnv_pr = nv.find(f'{{{NS_P}}}cNvPr')
            if cnv_pr is not None:
                name = cnv_pr.get('name', '')
                sid = cnv_pr.get('id', '')
                if name:
                    return f"{name}_{sid}"
                if sid:
                    return f"shape_{sid}"
    # Fallback: use data rId if SmartArt
    return f"unknown_{hash(etree.tostring(el))}"


# ---------------------------------------------------------------------------
#  Placeholder position resolution
# ---------------------------------------------------------------------------

def _extract_placeholder_xfrms(
    zf: zipfile.ZipFile,
    slide_rels_path: str,
) -> Dict[Tuple[str, Optional[str]], Tuple[int, int, int, int, float, bool, bool]]:
    """Extract placeholder xfrms from the slide layout and master.

    Builds a map of (ph_type, ph_idx) -> (x, y, cx, cy) by checking the
    layout first, then falling back to the master for any missing placeholders.
    """
    result: Dict[Tuple[str, Optional[str]], Tuple[int, int, int, int, float, bool, bool]] = {}

    if slide_rels_path not in zf.namelist():
        return result

    rels_xml = etree.parse(zf.open(slide_rels_path))
    rels_dir = slide_rels_path.rsplit('/', 1)[0].replace('/_rels', '')

    # Find slide layout relationship
    layout_path = None
    for rel in rels_xml.findall('.//rel:Relationship', NS):
        if 'slideLayout' in rel.get('Type', ''):
            layout_path = _resolve_rel_target(rels_dir, rel.get('Target', ''))
            break

    if not layout_path or layout_path not in zf.namelist():
        return result

    # Extract placeholder xfrms from layout
    layout_xml = etree.parse(zf.open(layout_path))
    _collect_placeholder_xfrms(layout_xml, result)

    # Find slide master from layout rels
    layout_rels_path = _rels_path_for(layout_path)
    if layout_rels_path in zf.namelist():
        layout_rels = etree.parse(zf.open(layout_rels_path))
        layout_rels_dir = layout_rels_path.rsplit('/', 1)[0].replace('/_rels', '')

        master_path = None
        for rel in layout_rels.findall('.//rel:Relationship', NS):
            if 'slideMaster' in rel.get('Type', ''):
                master_path = _resolve_rel_target(
                    layout_rels_dir, rel.get('Target', ''))
                break

        if master_path and master_path in zf.namelist():
            master_xml = etree.parse(zf.open(master_path))
            master_xfrms: Dict[Tuple[str, Optional[str]], Tuple[int, int, int, int, float, bool, bool]] = {}
            _collect_placeholder_xfrms(master_xml, master_xfrms)
            for key, val in master_xfrms.items():
                if key not in result:
                    result[key] = val

    return result


def _collect_placeholder_xfrms(
    xml_tree: etree._ElementTree,
    out: Dict[Tuple[str, Optional[str]], Tuple[int, int, int, int, float, bool, bool]],
) -> None:
    """Walk a layout/master XML and collect xfrms for placeholder shapes."""
    NS_A = NS['a']
    NS_P = NS['p']

    sp_tree = xml_tree.find(f'.//{{{NS_P}}}spTree')
    if sp_tree is None:
        return

    for sp in sp_tree:
        if _local_tag(sp) != 'sp':
            continue

        # Find placeholder element
        nv_sp_pr = sp.find(f'{{{NS_P}}}nvSpPr')
        if nv_sp_pr is None:
            continue
        nv_pr = nv_sp_pr.find(f'{{{NS_P}}}nvPr')
        if nv_pr is None:
            continue
        ph = nv_pr.find(f'{{{NS_P}}}ph')
        if ph is None:
            continue

        ph_type = ph.get('type', 'body')
        ph_idx = ph.get('idx')

        # Get xfrm
        sp_pr = sp.find(f'{{{NS_P}}}spPr')
        if sp_pr is None:
            continue
        xfrm = sp_pr.find(f'{{{NS_A}}}xfrm')
        if xfrm is None:
            continue

        off = xfrm.find(f'{{{NS_A}}}off')
        ext = xfrm.find(f'{{{NS_A}}}ext')
        if off is None or ext is None:
            continue

        x = int(off.get('x', '0'))
        y = int(off.get('y', '0'))
        cx = int(ext.get('cx', '0'))
        cy = int(ext.get('cy', '0'))

        # Gap 17: Include rotation and flip from placeholder xfrm
        rot_str = xfrm.get('rot', '0')
        try:
            rot_deg = int(rot_str) / 60000.0
        except (ValueError, TypeError):
            rot_deg = 0.0
        flip_h = xfrm.get('flipH', '0') == '1'
        flip_v = xfrm.get('flipV', '0') == '1'

        out[(ph_type, ph_idx)] = (x, y, cx, cy, rot_deg, flip_h, flip_v)


# ---------------------------------------------------------------------------
#  Theme / master / layout extraction
# ---------------------------------------------------------------------------

def resolve_media_bytes(
    slide_data: SlideData,
    source: str,
    r_id: Optional[str],
) -> Optional[bytes]:
    """Resolve a relationship ID to binary media bytes, choosing the right
    media map based on the element's source layer.

    Master shapes reference master rels; layout shapes reference layout rels;
    slide/smartart shapes reference the slide rels (slide_data.media_map).
    """
    if not r_id:
        return None
    td = slide_data.theme_data
    if source == 'master' and td is not None:
        return td.master_media_map.get(r_id)
    if source == 'layout' and td is not None:
        return td.layout_media_map.get(r_id)
    # slide / smartart / fallback
    return slide_data.media_map.get(r_id)


def _extract_theme_data(
    zf: zipfile.ZipFile,
    slide_xml: etree._ElementTree,
    slide_rels_path: str,
) -> Tuple[ThemeData, Optional[str]]:
    """Extract the full theme layer: master/layout shapes, fonts, background.

    The theme layer is the organizational design system — everything that
    comes from the master template rather than the slide's own content.

    Returns (ThemeData, theme_path) where theme_path is the resolved master
    theme XML path (or None if the chain could not be walked).
    """
    theme = ThemeData()
    NS_A = NS['a']
    NS_P = NS['p']
    theme_path: Optional[str] = None

    if slide_rels_path not in zf.namelist():
        return theme, theme_path

    # Resolve slide -> layout -> master chain
    rels_xml = etree.parse(zf.open(slide_rels_path))
    rels_dir = slide_rels_path.rsplit('/', 1)[0].replace('/_rels', '')

    layout_path = None
    for rel in rels_xml.findall('.//rel:Relationship', NS):
        if 'slideLayout' in rel.get('Type', ''):
            layout_path = _resolve_rel_target(rels_dir, rel.get('Target', ''))
            break

    if not layout_path or layout_path not in zf.namelist():
        return theme, theme_path

    layout_xml = etree.parse(zf.open(layout_path))
    layout_root = layout_xml.getroot()

    # Layout spTree
    theme.layout_sp_tree = layout_xml.find(f'.//{{{NS_P}}}spTree')

    # Layout-level background (override of master bg, if present)
    theme.layout_background = layout_root.find(f'.//{{{NS_P}}}cSld/{{{NS_P}}}bg')

    # Layout showMasterSp flag
    layout_show_master = layout_root.get('showMasterSp', '1') != '0'

    # Slide showMasterSp flag
    slide_root = slide_xml.getroot()
    slide_show_master = slide_root.get('showMasterSp', '1') != '0'

    theme.show_master_shapes = layout_show_master and slide_show_master

    # Resolve master from layout rels
    layout_rels_path = _rels_path_for(layout_path)
    master_path = None
    if layout_rels_path in zf.namelist():
        layout_rels = etree.parse(zf.open(layout_rels_path))
        layout_rels_dir = layout_rels_path.rsplit('/', 1)[0].replace('/_rels', '')
        for rel in layout_rels.findall('.//rel:Relationship', NS):
            if 'slideMaster' in rel.get('Type', ''):
                master_path = _resolve_rel_target(
                    layout_rels_dir, rel.get('Target', ''))
                break

    if not master_path or master_path not in zf.namelist():
        return theme, theme_path

    master_xml = etree.parse(zf.open(master_path))
    master_root = master_xml.getroot()

    # Master spTree
    theme.master_sp_tree = master_xml.find(f'.//{{{NS_P}}}spTree')

    # Master background
    theme.master_background = master_root.find(f'.//{{{NS_P}}}bg')

    # Master color map (defaults)
    clr_map = master_root.find(f'.//{{{NS_P}}}clrMap')
    master_map: Dict[str, str] = dict(clr_map.attrib) if clr_map is not None else {}
    theme.master_color_map = dict(master_map)

    # Layout-level clrMapOvr: <p:clrMapOvr><a:overrideClrMapping .../></p:clrMapOvr>
    # masterClrMapping is a no-op marker (use master's map); overrideClrMapping replaces it.
    layout_map = dict(master_map)
    layout_ovr = layout_root.find(
        f'./{{{NS_P}}}clrMapOvr/{{{NS_A}}}overrideClrMapping'
    )
    if layout_ovr is not None and layout_ovr.attrib:
        layout_map = dict(layout_ovr.attrib)
    theme.layout_color_map = dict(layout_map)

    # Slide-level clrMapOvr — highest priority
    slide_map = dict(layout_map)
    slide_ovr = slide_root.find(
        f'./{{{NS_P}}}clrMapOvr/{{{NS_A}}}overrideClrMapping'
    )
    if slide_ovr is not None and slide_ovr.attrib:
        slide_map = dict(slide_ovr.attrib)
    theme.slide_color_map = dict(slide_map)

    # Backward-compatible merged map (highest-priority = slide)
    theme.color_map = dict(slide_map)

    # Master text styles
    theme.text_styles = master_root.find(f'.//{{{NS_P}}}txStyles')
    if theme.text_styles is not None:
        theme.master_title_style = _parse_master_style(
            theme.text_styles, 'titleStyle')
        theme.master_body_style = _parse_master_style(
            theme.text_styles, 'bodyStyle')
        theme.master_other_style = _parse_master_style(
            theme.text_styles, 'otherStyle')

    # Master media (logo images, etc.)
    master_rels_path = _rels_path_for(master_path)
    if master_rels_path in zf.namelist():
        theme.master_media_map = _extract_media_map(zf, master_rels_path)

    # Layout media (per-layout images referenced by layout shapes)
    if layout_rels_path in zf.namelist():
        theme.layout_media_map = _extract_media_map(zf, layout_rels_path)

    # Resolve theme via master rels → theme.xml
    if master_rels_path in zf.namelist():
        master_rels = etree.parse(zf.open(master_rels_path))
        master_rels_dir = master_rels_path.rsplit('/', 1)[0].replace('/_rels', '')
        for rel in master_rels.findall('.//rel:Relationship', NS):
            if rel.get('Type', '').endswith('/theme'):
                theme_path = _resolve_rel_target(
                    master_rels_dir, rel.get('Target', ''))
                break

    # Theme fonts + fmtScheme (style lists referenced by fillRef/lnRef/effectRef)
    if theme_path and theme_path in zf.namelist():
        _extract_theme_from_file(zf, theme, theme_path)
    else:
        # Fallback: scan for any theme file (legacy behavior for malformed packages)
        _extract_theme_fonts(zf, theme)

    return theme, theme_path


def _resolve_theme_map(
    zf: zipfile.ZipFile,
    slide_rels_path: str,
    master_theme_path: Optional[str],
) -> Dict[str, str]:
    """Resolve the slide's effective theme color scheme.

    Priority order:
      1. themeOverride.xml referenced from the slide's rels (if present)
      2. The master-chain theme.xml (resolved via master rels)
      3. Legacy fallback: first theme file in the package
    """
    # 1. themeOverride on the slide's rels
    if slide_rels_path in zf.namelist():
        slide_rels_xml = etree.parse(zf.open(slide_rels_path))
        slide_rels_dir = (
            slide_rels_path.rsplit('/', 1)[0].replace('/_rels', ''))
        for rel in slide_rels_xml.findall('.//rel:Relationship', NS):
            if rel.get('Type', '').endswith('/themeOverride'):
                over_path = _resolve_rel_target(
                    slide_rels_dir, rel.get('Target', ''))
                if over_path in zf.namelist():
                    over_xml = etree.parse(zf.open(over_path))
                    override_map = _parse_clr_scheme_from_tree(over_xml)
                    if override_map:
                        return override_map

    # 2. Master-chain resolved theme
    if master_theme_path:
        return _extract_theme_map(zf, master_theme_path)

    # 3. Legacy fallback
    return _extract_theme_map(zf)


def _parse_master_style(
    tx_styles: etree._Element,
    style_tag: str,
) -> List[Dict[str, object]]:
    """Parse a master txStyles child (titleStyle/bodyStyle/otherStyle) into
    a list of per-level default run/paragraph dicts (index 0 = level 1).

    Captures only the fields needed downstream for inheritance fallback:
    size, bold, italic, latin_font, color_hex (theme slot only — unresolved).
    """
    NS_P = NS['p']
    NS_A = NS['a']
    style = tx_styles.find(f'{{{NS_P}}}{style_tag}')
    if style is None:
        return []

    levels: List[Dict[str, object]] = []
    for lvl in range(1, 10):
        pPr = style.find(f'{{{NS_A}}}lvl{lvl}pPr')
        if pPr is None:
            if lvl == 1:
                # Some templates use defPPr instead of lvl1pPr
                pPr = style.find(f'{{{NS_A}}}defPPr')
        if pPr is None:
            levels.append({})
            continue

        entry: Dict[str, object] = {}
        def_rpr = pPr.find(f'{{{NS_A}}}defRPr')
        if def_rpr is not None:
            sz = def_rpr.get('sz')
            if sz and sz.isdigit():
                entry['size'] = int(sz)
            b = def_rpr.get('b')
            if b is not None:
                entry['bold'] = b == '1'
            i = def_rpr.get('i')
            if i is not None:
                entry['italic'] = i == '1'
            latin = def_rpr.find(f'{{{NS_A}}}latin')
            if latin is not None:
                tf = latin.get('typeface')
                if tf:
                    entry['latin_font'] = tf
            # Color (solidFill → schemeClr val or srgbClr val)
            sf = def_rpr.find(f'{{{NS_A}}}solidFill')
            if sf is not None:
                srgb = sf.find(f'{{{NS_A}}}srgbClr')
                if srgb is not None:
                    val = srgb.get('val')
                    if val:
                        entry['color_hex'] = f'#{val}'
                else:
                    scheme = sf.find(f'{{{NS_A}}}schemeClr')
                    if scheme is not None:
                        entry['scheme_color'] = scheme.get('val')
        levels.append(entry)

    return levels


def _extract_theme_from_file(
    zf: zipfile.ZipFile,
    theme: ThemeData,
    theme_path: str,
) -> None:
    """Parse a specific theme XML: fonts + fmtScheme style lists."""
    NS_A = NS['a']
    theme_xml = etree.parse(zf.open(theme_path))
    root = theme_xml.getroot()

    # Fonts (major/minor latin typeface)
    for el in root.iter():
        tag = _local_tag(el)
        if tag == 'majorFont':
            latin = el.find(f'{{{NS_A}}}latin')
            if latin is not None:
                theme.major_font = latin.get('typeface')
        elif tag == 'minorFont':
            latin = el.find(f'{{{NS_A}}}latin')
            if latin is not None:
                theme.minor_font = latin.get('typeface')

    # fmtScheme: fillStyleLst, lnStyleLst, effectStyleLst, bgFillStyleLst
    fmt_scheme = root.find(f'.//{{{NS_A}}}themeElements/{{{NS_A}}}fmtScheme')
    if fmt_scheme is None:
        return

    fill_lst = fmt_scheme.find(f'{{{NS_A}}}fillStyleLst')
    if fill_lst is not None:
        theme.fill_style_lst = list(fill_lst)

    ln_lst = fmt_scheme.find(f'{{{NS_A}}}lnStyleLst')
    if ln_lst is not None:
        theme.line_style_lst = list(ln_lst)

    effect_lst = fmt_scheme.find(f'{{{NS_A}}}effectStyleLst')
    if effect_lst is not None:
        theme.effect_style_lst = list(effect_lst)

    bg_lst = fmt_scheme.find(f'{{{NS_A}}}bgFillStyleLst')
    if bg_lst is not None:
        theme.bg_fill_style_lst = list(bg_lst)


def _extract_theme_fonts(zf: zipfile.ZipFile, theme: ThemeData) -> None:
    """Extract major/minor font typefaces from the theme XML."""
    NS_A = NS['a']
    for name in zf.namelist():
        if re.match(r'ppt/theme/theme\d+\.xml', name):
            theme_xml = etree.parse(zf.open(name))
            for el in theme_xml.iter():
                tag = _local_tag(el)
                if tag == 'majorFont':
                    latin = el.find(f'{{{NS_A}}}latin')
                    if latin is not None:
                        theme.major_font = latin.get('typeface')
                elif tag == 'minorFont':
                    latin = el.find(f'{{{NS_A}}}latin')
                    if latin is not None:
                        theme.minor_font = latin.get('typeface')
            break
