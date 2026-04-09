"""Canonical color taxonomy for overlay visualization.

Every element on any slide is classified across multiple dimensions.
Each dimension has a distinct color palette. The overlay renderer picks
the active dimension to visualize (default: semantic subtype).

This module is the single source of truth for overlay colors. Import it
from verify scripts, test harnesses, and any future programmatic
validation tools.

Dimensions:
    1. SOURCE        — where the element physically comes from
    2. ELEMENT_TAG   — the raw OOXML element type
    3. SEMANTIC_TYPE — what the element actually IS (the most useful view)
    4. ROLE          — detection-assigned role (Phase 5+)
    5. FLAGS         — behavioral modifiers (animation, hidden, media, etc.)

Each color entry is (R, G, B, A_fill, A_border).
Fill alpha is low (translucent), border alpha is high (opaque).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from lxml import etree


# ---------------------------------------------------------------------------
#  Color type
# ---------------------------------------------------------------------------

@dataclass
class OverlayColor:
    """A fill + border color pair for overlay rendering."""
    r: int
    g: int
    b: int
    fill_alpha: int = 60       # translucent fill
    border_alpha: int = 200    # near-opaque border
    border_width: int = 2
    dash: bool = False         # dashed border

    @property
    def fill_rgba(self) -> Tuple[int, int, int, int]:
        return (self.r, self.g, self.b, self.fill_alpha)

    @property
    def border_rgba(self) -> Tuple[int, int, int, int]:
        return (self.r, self.g, self.b, self.border_alpha)

    @property
    def hex(self) -> str:
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}"


# ---------------------------------------------------------------------------
#  Dimension 1: SOURCE — where the element comes from
# ---------------------------------------------------------------------------

SOURCE_COLORS: Dict[str, OverlayColor] = {
    "slide":    OverlayColor(0, 120, 255),               # blue
    "master":   OverlayColor(150, 150, 150, fill_alpha=40),  # gray
    "layout":   OverlayColor(140, 100, 180, fill_alpha=40),  # muted purple
    "smartart": OverlayColor(0, 180, 180),                # teal
}


# ---------------------------------------------------------------------------
#  Dimension 2: ELEMENT TAG — raw OOXML element type
# ---------------------------------------------------------------------------

TAG_COLORS: Dict[str, OverlayColor] = {
    "sp":           OverlayColor(0, 120, 255),     # blue
    "grpSp":        OverlayColor(255, 165, 0, fill_alpha=40),  # orange
    "cxnSp":        OverlayColor(0, 200, 80),      # green
    "pic":          OverlayColor(200, 0, 200),      # magenta
    "graphicFrame": OverlayColor(200, 200, 0),      # yellow
    "contentPart":  OverlayColor(128, 0, 0),        # dark red
}


# ---------------------------------------------------------------------------
#  Dimension 3: SEMANTIC TYPE — what the element actually IS
#  This is the most useful dimension for visual debugging.
# ---------------------------------------------------------------------------

# --- Shapes (sp subtypes) ---
SEMANTIC_COLORS: Dict[str, OverlayColor] = {
    # Placeholders — structural slide elements
    "ph_title":       OverlayColor(220, 60, 60),       # red — primary title
    "ph_ctrTitle":    OverlayColor(220, 60, 60),       # red — center title
    "ph_subTitle":    OverlayColor(255, 100, 100),      # light red — subtitle
    "ph_body":        OverlayColor(180, 80, 80),        # muted red — body text
    "ph_dt":          OverlayColor(160, 160, 160),      # gray — date
    "ph_ftr":         OverlayColor(160, 160, 160),      # gray — footer
    "ph_sldNum":      OverlayColor(160, 160, 160),      # gray — slide number
    "ph_hdr":         OverlayColor(160, 160, 160),      # gray — header
    "ph_chart":       OverlayColor(80, 180, 80),        # green — chart placeholder
    "ph_tbl":         OverlayColor(80, 140, 200),       # blue — table placeholder
    "ph_dgm":         OverlayColor(0, 180, 180),        # teal — diagram placeholder
    "ph_media":       OverlayColor(180, 80, 180),       # purple — media placeholder
    "ph_obj":         OverlayColor(200, 140, 0),        # amber — object placeholder
    "ph_clipArt":     OverlayColor(200, 140, 0),        # amber — clipart placeholder
    "ph_pic":         OverlayColor(200, 0, 200),        # magenta — picture placeholder
    "ph_other":       OverlayColor(128, 128, 0),        # olive — unknown placeholder

    # Auto-shapes — geometric shapes with presets
    "shape_rect":     OverlayColor(0, 120, 255),        # blue — rectangles
    "shape_roundRect": OverlayColor(30, 140, 255),      # lighter blue — rounded rect
    "shape_ellipse":  OverlayColor(0, 100, 220),        # deeper blue — circles/ovals
    "shape_triangle": OverlayColor(0, 80, 200),         # navy — triangles
    "shape_arrow":    OverlayColor(60, 160, 60),        # green — arrow shapes
    "shape_chevron":  OverlayColor(80, 180, 80),        # light green — chevrons
    "shape_callout":  OverlayColor(255, 180, 0),        # gold — callout shapes
    "shape_star":     OverlayColor(255, 200, 0),        # bright gold — stars
    "shape_ribbon":   OverlayColor(200, 160, 0),        # dark gold — ribbons/banners
    "shape_flowchart": OverlayColor(100, 100, 200),     # periwinkle — flowchart shapes
    "shape_action":   OverlayColor(255, 80, 0),         # orange-red — action buttons
    "shape_line":     OverlayColor(0, 200, 80),         # green — lines
    "shape_other":    OverlayColor(0, 120, 255),        # blue — other presets

    # Text boxes — no preset geometry, just text
    "textbox":        OverlayColor(0, 160, 220),        # sky blue — text boxes

    # Freeform / custom geometry
    "freeform":       OverlayColor(180, 100, 255),      # violet — custom paths

    # --- Connectors (cxnSp subtypes) ---
    "connector_straight": OverlayColor(0, 200, 80),     # green
    "connector_elbow":    OverlayColor(0, 180, 120),     # teal-green
    "connector_curved":   OverlayColor(0, 160, 160),     # cyan-green
    "connector_other":    OverlayColor(0, 200, 80),      # green fallback

    # --- Pictures (pic subtypes) ---
    "pic_raster":     OverlayColor(200, 0, 200),        # magenta — JPG/PNG/BMP/TIFF
    "pic_vector":     OverlayColor(160, 0, 220),        # purple — SVG/EMF/WMF
    "pic_video":      OverlayColor(255, 0, 100),        # hot pink — video poster
    "pic_audio":      OverlayColor(255, 60, 150),       # pink — audio icon
    "pic_other":      OverlayColor(200, 0, 200),        # magenta fallback

    # --- Graphic frames (graphicFrame subtypes) ---
    "table":          OverlayColor(0, 140, 200),        # steel blue — tables
    "chart":          OverlayColor(80, 180, 80),        # green — charts
    "smartart_frame": OverlayColor(0, 180, 180),        # teal — SmartArt container
    "ole_object":     OverlayColor(200, 140, 0),        # amber — OLE embedded
    "equation":       OverlayColor(140, 100, 200),      # purple — math equations
    "gf_other":       OverlayColor(200, 200, 0),        # yellow fallback

    # --- SmartArt children ---
    "smartart_shape":  OverlayColor(0, 180, 180, dash=True),  # teal dashed
    "smartart_connector": OverlayColor(0, 160, 160, dash=True),  # darker teal dashed
    "smartart_pic":    OverlayColor(160, 0, 180, dash=True),     # purple dashed

    # --- Groups ---
    "group":          OverlayColor(255, 165, 0, fill_alpha=30),  # orange, very light

    # --- Content parts (rare) ---
    "content_part":   OverlayColor(128, 0, 0),          # dark red

    # --- Master/layout inherited ---
    "master_element": OverlayColor(150, 150, 150, fill_alpha=40),  # gray
    "layout_element": OverlayColor(140, 100, 180, fill_alpha=40),  # muted purple
}


# ---------------------------------------------------------------------------
#  Dimension 4: ROLE — detection-assigned role (Phase 5+, empty until then)
# ---------------------------------------------------------------------------

ROLE_COLORS: Dict[str, OverlayColor] = {
    "repeat_unit":  OverlayColor(0, 150, 255),          # bright blue
    "anchor":       OverlayColor(255, 140, 0),           # orange
    "link":         OverlayColor(0, 200, 80),            # green
    "dependent":    OverlayColor(200, 80, 200),          # purple
    "independent":  OverlayColor(160, 160, 160),         # gray
    "unassigned":   OverlayColor(80, 80, 80, fill_alpha=30),  # dark gray
}


# ---------------------------------------------------------------------------
#  Dimension 5: FLAGS — behavioral overlays (drawn as small indicators)
# ---------------------------------------------------------------------------

FLAG_INDICATORS: Dict[str, OverlayColor] = {
    "animated":     OverlayColor(255, 255, 0),           # yellow dot
    "hidden":       OverlayColor(255, 0, 0),             # red X
    "hyperlink":    OverlayColor(0, 100, 255),           # blue underline
    "has_text":     OverlayColor(255, 255, 255),         # white T
    "has_media":    OverlayColor(255, 0, 150),           # pink play icon
    "rotated":      OverlayColor(255, 165, 0),           # orange arc
    "flipped":      OverlayColor(255, 165, 0),           # orange arrows
    "no_fill":      OverlayColor(200, 200, 200, fill_alpha=20),  # ghost
}


# ---------------------------------------------------------------------------
#  Preset classification helpers
# ---------------------------------------------------------------------------

# Map preset families to semantic type keys
_RECT_PRESETS = {
    'rect', 'snip1Rect', 'snip2DiagRect', 'snip2SameRect',
    'snipRoundRect', 'round1Rect', 'round2DiagRect', 'round2SameRect',
}
_ROUND_RECT_PRESETS = {'roundRect'}
_ELLIPSE_PRESETS = {'ellipse'}
_TRIANGLE_PRESETS = {
    'triangle', 'rtTriangle', 'isoTriangle',
}
_ARROW_PRESETS = {
    'rightArrow', 'leftArrow', 'upArrow', 'downArrow',
    'leftRightArrow', 'upDownArrow', 'quadArrow', 'bentArrow',
    'uturnArrow', 'curvedRightArrow', 'curvedLeftArrow',
    'curvedUpArrow', 'curvedDownArrow', 'stripedRightArrow',
    'notchedRightArrow', 'circularArrow', 'swooshArrow',
    'leftUpArrow', 'bentUpArrow', 'leftRightUpArrow',
}
_CHEVRON_PRESETS = {
    'chevron', 'homePlate', 'pentagon', 'hexagon', 'octagon',
}
_CALLOUT_PRESETS = {
    'wedgeRoundRectCallout', 'wedgeRectCallout', 'wedgeEllipseCallout',
    'cloudCallout', 'borderCallout1', 'borderCallout2',
    'borderCallout3', 'accentCallout1', 'accentCallout2',
    'accentCallout3', 'callout1', 'callout2', 'callout3',
    'accentBorderCallout1', 'accentBorderCallout2', 'accentBorderCallout3',
}
_STAR_PRESETS = {
    'star4', 'star5', 'star6', 'star7', 'star8', 'star10',
    'star12', 'star16', 'star24', 'star32', 'irregularSeal1',
    'irregularSeal2', 'explosion1', 'explosion2',
}
_RIBBON_PRESETS = {
    'ribbon', 'ribbon2', 'ellipseRibbon', 'ellipseRibbon2',
    'wave', 'doubleWave', 'horizontalScroll', 'verticalScroll',
}
_FLOWCHART_PRESETS = {
    'flowChartProcess', 'flowChartDecision', 'flowChartInputOutput',
    'flowChartPredefinedProcess', 'flowChartInternalStorage',
    'flowChartDocument', 'flowChartMultidocument', 'flowChartTerminator',
    'flowChartPreparation', 'flowChartManualInput', 'flowChartManualOperation',
    'flowChartConnector', 'flowChartOffpageConnector', 'flowChartPunchedCard',
    'flowChartPunchedTape', 'flowChartSummingJunction', 'flowChartOr',
    'flowChartCollate', 'flowChartSort', 'flowChartExtract',
    'flowChartMerge', 'flowChartOnlineStorage', 'flowChartMagneticTape',
    'flowChartMagneticDisk', 'flowChartMagneticDrum', 'flowChartDisplay',
    'flowChartDelay', 'flowChartAlternateProcess',
    'flowChartOfflineStorage',
}
_ACTION_PRESETS = {
    'actionButtonBlank', 'actionButtonHome', 'actionButtonHelp',
    'actionButtonInformation', 'actionButtonBackPrevious',
    'actionButtonForwardNext', 'actionButtonBeginning',
    'actionButtonEnd', 'actionButtonReturn', 'actionButtonDocument',
    'actionButtonSound', 'actionButtonMovie',
}
_LINE_PRESETS = {
    'line', 'straightConnector1', 'bentConnector2', 'bentConnector3',
    'bentConnector4', 'bentConnector5', 'curvedConnector2',
    'curvedConnector3', 'curvedConnector4', 'curvedConnector5',
}

# Connector preset families
_STRAIGHT_CONNECTOR_PRESETS = {'straightConnector1', 'line'}
_ELBOW_CONNECTOR_PRESETS = {
    'bentConnector2', 'bentConnector3', 'bentConnector4', 'bentConnector5',
}
_CURVED_CONNECTOR_PRESETS = {
    'curvedConnector2', 'curvedConnector3', 'curvedConnector4',
    'curvedConnector5',
}

# GraphicFrame URI identifiers
_TABLE_URI = 'http://schemas.openxmlformats.org/drawingml/2006/table'
_CHART_URI = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
_DIAGRAM_URI = 'http://schemas.openxmlformats.org/drawingml/2006/diagram'
_EQUATION_URIS = {
    'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'http://schemas.microsoft.com/office/drawing/2010/main',
}


# ---------------------------------------------------------------------------
#  Namespace-agnostic helpers
# ---------------------------------------------------------------------------

def _local_name(el: etree._Element) -> str:
    tag = el.tag
    return tag.split('}', 1)[1] if '}' in tag else tag


def _find_by_local(parent: etree._Element, local: str):
    """Find first child with given local tag name (any namespace)."""
    for child in parent:
        if _local_name(child) == local:
            return child
    return None


# ---------------------------------------------------------------------------
#  Classification functions
# ---------------------------------------------------------------------------

def classify_element(
    el: etree._Element,
    tag: str,
    source: str,
) -> str:
    """Classify an element into its semantic type key.

    Returns a key into SEMANTIC_COLORS.
    """
    # Master/layout elements get their own category
    if source == "master":
        return "master_element"
    if source == "layout":
        return "layout_element"

    # Groups
    if tag == "grpSp":
        return "group"

    # Content parts
    if tag == "contentPart":
        return "content_part"

    # Connectors
    if tag == "cxnSp":
        return _classify_connector(el)

    # Pictures
    if tag == "pic":
        return _classify_picture(el, source)

    # Graphic frames (table, chart, SmartArt container, OLE)
    if tag == "graphicFrame":
        return _classify_graphic_frame(el, source)

    # Shapes (sp) — the big one
    if tag == "sp":
        return _classify_shape(el, source)

    return "shape_other"


def _classify_shape(el: etree._Element, source: str) -> str:
    """Classify an sp element by placeholder type, preset, or geometry."""
    # SmartArt child shapes
    if source == "smartart":
        return "smartart_shape"

    # Check for placeholder
    nv_sp_pr = _find_by_local(el, 'nvSpPr')
    if nv_sp_pr is not None:
        nv_pr = _find_by_local(nv_sp_pr, 'nvPr')
        if nv_pr is not None:
            ph = _find_by_local(nv_pr, 'ph')
            if ph is not None:
                ph_type = ph.get('type', 'body')
                key = f"ph_{ph_type}"
                if key in SEMANTIC_COLORS:
                    return key
                return "ph_other"

    # Check for preset geometry
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is not None:
        prst_geom = _find_by_local(sp_pr, 'prstGeom')
        if prst_geom is not None:
            prst = prst_geom.get('prst', '')
            return _classify_preset(prst)

        # Custom geometry
        cust_geom = _find_by_local(sp_pr, 'custGeom')
        if cust_geom is not None:
            return "freeform"

    # Check if it's a textbox (has txBody but no preset or custom geom)
    tx_body = _find_by_local(el, 'txBody')
    if tx_body is not None:
        return "textbox"

    return "shape_other"


def _classify_preset(prst: str) -> str:
    """Map a preset geometry name to a semantic type key."""
    if prst in _RECT_PRESETS:
        return "shape_rect"
    if prst in _ROUND_RECT_PRESETS:
        return "shape_roundRect"
    if prst in _ELLIPSE_PRESETS:
        return "shape_ellipse"
    if prst in _TRIANGLE_PRESETS:
        return "shape_triangle"
    if prst in _ARROW_PRESETS:
        return "shape_arrow"
    if prst in _CHEVRON_PRESETS:
        return "shape_chevron"
    if prst in _CALLOUT_PRESETS:
        return "shape_callout"
    if prst in _STAR_PRESETS:
        return "shape_star"
    if prst in _RIBBON_PRESETS:
        return "shape_ribbon"
    if prst in _FLOWCHART_PRESETS:
        return "shape_flowchart"
    if prst in _ACTION_PRESETS:
        return "shape_action"
    if prst in _LINE_PRESETS:
        return "shape_line"
    return "shape_other"


def _classify_connector(el: etree._Element) -> str:
    """Classify a cxnSp by its connector preset."""
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is not None:
        prst_geom = _find_by_local(sp_pr, 'prstGeom')
        if prst_geom is not None:
            prst = prst_geom.get('prst', '')
            if prst in _STRAIGHT_CONNECTOR_PRESETS:
                return "connector_straight"
            if prst in _ELBOW_CONNECTOR_PRESETS:
                return "connector_elbow"
            if prst in _CURVED_CONNECTOR_PRESETS:
                return "connector_curved"
    return "connector_other"


def _classify_picture(el: etree._Element, source: str) -> str:
    """Classify a pic element by its media type."""
    if source == "smartart":
        return "smartart_pic"

    # Check blipFill for image type hints
    blip_fill = _find_by_local(el, 'blipFill')
    if blip_fill is not None:
        blip = _find_by_local(blip_fill, 'blip')
        if blip is not None:
            # Check for SVG extension
            ext_lst = _find_by_local(blip, 'extLst')
            if ext_lst is not None:
                for ext in ext_lst:
                    if _local_name(ext) == 'ext':
                        for child in ext:
                            local = _local_name(child)
                            if local in ('svgBlip', 'SVGBlip'):
                                return "pic_vector"

    # Check nvPicPr for video/audio markers
    nv_pic_pr = _find_by_local(el, 'nvPicPr')
    if nv_pic_pr is not None:
        nv_pr = _find_by_local(nv_pic_pr, 'nvPr')
        if nv_pr is not None:
            # Video/audio are indicated by media relationship elements
            for child in nv_pr:
                local = _local_name(child)
                if local in ('videoFile', 'video'):
                    return "pic_video"
                if local in ('audioFile', 'audio'):
                    return "pic_audio"

    return "pic_raster"


def _classify_graphic_frame(el: etree._Element, source: str) -> str:
    """Classify a graphicFrame by its content URI."""
    if source == "smartart":
        return "smartart_frame"

    # Find graphic/graphicData
    graphic = _find_by_local(el, 'graphic')
    if graphic is not None:
        graphic_data = _find_by_local(graphic, 'graphicData')
        if graphic_data is not None:
            uri = graphic_data.get('uri', '')
            if uri == _TABLE_URI:
                return "table"
            if uri == _CHART_URI:
                return "chart"
            if 'diagram' in uri:
                return "smartart_frame"
            if uri in _EQUATION_URIS:
                return "equation"
            # OLE objects have various URIs
            for child in graphic_data:
                local = _local_name(child)
                if 'oleObj' in local or 'AlternateContent' in local:
                    return "ole_object"

    return "gf_other"


def classify_flags(
    el: etree._Element,
    rotation: float,
    flip_h: bool,
    flip_v: bool,
    animation_tree: Optional[etree._Element] = None,
) -> List[str]:
    """Detect behavioral flags on an element.

    Returns list of flag keys into FLAG_INDICATORS.
    """
    flags = []

    # Hidden
    nv_pr = None
    for nv_tag in ['nvSpPr', 'nvPicPr', 'nvCxnSpPr',
                    'nvGraphicFramePr', 'nvGrpSpPr']:
        nv = _find_by_local(el, nv_tag)
        if nv is not None:
            cnv_pr = _find_by_local(nv, 'cNvPr')
            if cnv_pr is not None and cnv_pr.get('hidden', '0') == '1':
                flags.append("hidden")
            nv_pr = _find_by_local(nv, 'nvPr')
            break

    # Hyperlink
    if nv_pr is None:
        for nv_tag in ['nvSpPr', 'nvPicPr', 'nvCxnSpPr',
                        'nvGraphicFramePr', 'nvGrpSpPr']:
            nv = _find_by_local(el, nv_tag)
            if nv is not None:
                cnv_pr = _find_by_local(nv, 'cNvPr')
                if cnv_pr is not None:
                    hlinkClick = _find_by_local(cnv_pr, 'hlinkClick')
                    if hlinkClick is not None:
                        flags.append("hyperlink")
                break

    # Has text
    tx_body = _find_by_local(el, 'txBody')
    if tx_body is not None:
        for p in tx_body:
            if _local_name(p) == 'p':
                for r in p:
                    if _local_name(r) == 'r':
                        t = _find_by_local(r, 't')
                        if t is not None and t.text and t.text.strip():
                            flags.append("has_text")
                            break
                if "has_text" in flags:
                    break

    # Rotation
    if rotation != 0.0:
        flags.append("rotated")

    # Flip
    if flip_h or flip_v:
        flags.append("flipped")

    # No fill
    sp_pr = _find_by_local(el, 'spPr')
    if sp_pr is not None:
        no_fill = _find_by_local(sp_pr, 'noFill')
        if no_fill is not None:
            flags.append("no_fill")

    return flags


# ---------------------------------------------------------------------------
#  Label formatting
# ---------------------------------------------------------------------------

_SOURCE_INITIALS = {
    "slide": "",
    "master": "M",
    "layout": "L",
    "smartart": "SA",
}


def format_label(
    index: int,
    tag: str,
    source: str,
    semantic_type: str,
    nesting_depth: int = 0,
    rotation: float = 0.0,
) -> str:
    """Format the overlay label for an element.

    Examples:
        "0 rect"
        "5 title [M]"
        "12 chevron [SA] d2"
        "7 group"
        "3 table"
    """
    # Abbreviate semantic type for display
    display = semantic_type
    for prefix in ("ph_", "shape_", "connector_", "pic_", "smartart_"):
        if display.startswith(prefix):
            display = display[len(prefix):]
            break
    if display == "master_element":
        display = tag
    if display == "layout_element":
        display = tag

    parts = [str(index), display]

    src = _SOURCE_INITIALS.get(source, "")
    if src:
        parts.append(f"[{src}]")

    if nesting_depth > 0:
        parts.append(f"d{nesting_depth}")

    if rotation != 0.0:
        parts.append(f"{rotation:.0f}°")

    return " ".join(parts)


# ---------------------------------------------------------------------------
#  Convenience: get color for an element
# ---------------------------------------------------------------------------

def get_color(
    semantic_type: str,
    dimension: str = "semantic",
    source: str = "slide",
    tag: str = "sp",
    role: Optional[str] = None,
) -> OverlayColor:
    """Get the overlay color for an element given the active dimension.

    Args:
        semantic_type: Result of classify_element()
        dimension: Which color dimension to use:
            "semantic" (default), "source", "tag", "role"
        source: Element source
        tag: Element tag
        role: Detection role (Phase 5+)

    Returns:
        OverlayColor for rendering
    """
    if dimension == "source":
        return SOURCE_COLORS.get(source, SOURCE_COLORS["slide"])
    if dimension == "tag":
        return TAG_COLORS.get(tag, TAG_COLORS["sp"])
    if dimension == "role":
        return ROLE_COLORS.get(role or "unassigned", ROLE_COLORS["unassigned"])
    # Default: semantic
    return SEMANTIC_COLORS.get(semantic_type, SEMANTIC_COLORS["shape_other"])
