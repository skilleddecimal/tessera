"""Core data types for the detection pipeline.

Each phase enriches elements with more data. The inheritance chain:
  FlatElement -> GenomeElement

All types are dataclasses. No methods with business logic — types are pure data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree


# ---------------------------------------------------------------------------
#  Phase 1: Ingest
# ---------------------------------------------------------------------------

@dataclass
class ThemeData:
    """Organizational theme extracted from master/layout/theme XML.

    This is the design system layer — fonts, colors, background, and
    inherited shapes (logo, footer, copyright, slide number). Separating
    it from slide content lets users swap organizational themes.
    """
    # Fonts
    major_font: Optional[str] = None      # heading typeface (e.g., "Arial")
    minor_font: Optional[str] = None      # body typeface (e.g., "Calibri")
    # Background
    master_background: Optional[etree._Element] = None  # p:bg element
    layout_background: Optional[etree._Element] = None  # p:bg element (layout override)
    # Color map overrides (master's clrMap: semantic -> theme slot).
    # Retained as the slide-level resolved map for backward compatibility.
    color_map: Dict[str, str] = None
    # Per-source color maps, each carrying the inheritance chain up to that layer:
    #   master  = master clrMap only
    #   layout  = master clrMap + layout clrMapOvr
    #   slide   = master clrMap + layout clrMapOvr + slide clrMapOvr
    master_color_map: Dict[str, str] = None
    layout_color_map: Dict[str, str] = None
    slide_color_map: Dict[str, str] = None
    # Text styles (title/body/other default sizes and fonts)
    text_styles: Optional[etree._Element] = None  # p:txStyles element
    # Per-type, per-level (0-based index 0..8) resolved defaults from the
    # master txStyles. Each entry is a dict with keys like:
    #   {'size': int (hundredths of point), 'bold': bool, 'italic': bool,
    #    'latin_font': str, 'color_hex': '#RRGGBB'}
    master_title_style: List[Dict[str, Any]] = None
    master_body_style: List[Dict[str, Any]] = None
    master_other_style: List[Dict[str, Any]] = None
    # Shape trees for inherited visual elements
    master_sp_tree: Optional[etree._Element] = None
    layout_sp_tree: Optional[etree._Element] = None
    # Visibility flags
    show_master_shapes: bool = True       # combined from layout + slide
    # Master/layout media maps. rIds in master shapes resolve through
    # master_media_map; rIds in layout shapes resolve through layout_media_map.
    master_media_map: Dict[str, bytes] = None
    layout_media_map: Dict[str, bytes] = None
    # Theme format scheme (fmtScheme) — style lists referenced by fillRef/lnRef/effectRef
    # Each entry is a raw lxml element (a:fillStyleLst/a:lnStyleLst/a:effectStyleLst/a:bgFillStyleLst)
    # Lookup by 1-based idx: idx 1-999 → normal list[idx-1]; idx 1000+ → bg list[idx-1001].
    fill_style_lst: List[etree._Element] = None       # a:fillStyleLst children
    line_style_lst: List[etree._Element] = None       # a:lnStyleLst children
    effect_style_lst: List[etree._Element] = None     # a:effectStyleLst children (a:effectStyle wrappers)
    bg_fill_style_lst: List[etree._Element] = None    # a:bgFillStyleLst children

    def __post_init__(self):
        if self.color_map is None:
            self.color_map = {}
        if self.master_color_map is None:
            self.master_color_map = {}
        if self.layout_color_map is None:
            self.layout_color_map = {}
        if self.slide_color_map is None:
            self.slide_color_map = {}
        if self.master_media_map is None:
            self.master_media_map = {}
        if self.layout_media_map is None:
            self.layout_media_map = {}
        if self.master_title_style is None:
            self.master_title_style = []
        if self.master_body_style is None:
            self.master_body_style = []
        if self.master_other_style is None:
            self.master_other_style = []
        if self.fill_style_lst is None:
            self.fill_style_lst = []
        if self.line_style_lst is None:
            self.line_style_lst = []
        if self.effect_style_lst is None:
            self.effect_style_lst = []
        if self.bg_fill_style_lst is None:
            self.bg_fill_style_lst = []


@dataclass
class SlideData:
    """Raw data extracted from a PPTX slide."""
    sp_tree: etree._Element
    slide_w: int                          # EMU
    slide_h: int                          # EMU
    theme_map: Dict[str, str]             # scheme color name -> hex (#RRGGBB)
    media_map: Dict[str, bytes]           # rId -> binary data
    animation_tree: Optional[etree._Element]  # p:timing element
    transition: Optional[etree._Element]      # p:transition element
    pptx_bytes: bytes                     # original file for downstream use
    slide_index: int
    # SmartArt: graphicFrame shape name (from cNvPr) -> drawing spTree
    smartart_trees: Dict[str, etree._Element] = None
    # Placeholder xfrms from layout/master: (ph_type, ph_idx) -> (x, y, cx, cy)
    placeholder_xfrms: Dict[Tuple[str, Optional[str]], Tuple[int, int, int, int]] = None
    # Theme layer — organizational design system
    theme_data: Optional[ThemeData] = None
    # Gap 22: Slide-level background override
    slide_background: Optional[etree._Element] = None  # p:bg from p:cSld
    # B-4: Resolved effective background fill (slide → layout → master
    # precedence). Populated by genome.extract_genome. Stored as a generic
    # dict rather than FillInfo to avoid a forward-ref cycle with later
    # class definitions in this file.
    effective_background: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        if self.smartart_trees is None:
            self.smartart_trees = {}
        if self.placeholder_xfrms is None:
            self.placeholder_xfrms = {}
        if self.theme_data is None:
            self.theme_data = ThemeData()


# ---------------------------------------------------------------------------
#  Phase 2: Flatten
# ---------------------------------------------------------------------------

@dataclass
class BBox:
    """Bounding box in slide-space EMU."""
    x: int
    y: int
    cx: int   # width
    cy: int   # height

    @property
    def center(self) -> Tuple[int, int]:
        return (self.x + self.cx // 2, self.y + self.cy // 2)

    @property
    def area(self) -> int:
        return self.cx * self.cy

    @property
    def right(self) -> int:
        return self.x + self.cx

    @property
    def bottom(self) -> int:
        return self.y + self.cy

    @property
    def aspect_ratio(self) -> float:
        if self.cy == 0:
            return 0.0
        return self.cx / self.cy


@dataclass
class FlatElement:
    """An element flattened to slide-space with composed transforms."""
    index: int
    xml_element: etree._Element
    tag: str                              # "sp", "cxnSp", "pic", "graphicFrame", "grpSp"
    bbox: BBox
    rotation: float                       # degrees, 0-360 (composed through group chain)
    flip_h: bool                          # composed flip (XOR through chain)
    flip_v: bool                          # composed flip (XOR through chain)
    group_chain: List[etree._Element]     # outermost to immediate parent
    nesting_depth: int
    z_order: int
    source: str = "slide"                 # "slide", "smartart", "layout", "master"
    semantic_type: str = "shape_other"    # key into overlay_colors.SEMANTIC_COLORS
    flags: List[str] = field(default_factory=list)  # keys into overlay_colors.FLAG_INDICATORS
    # Gap 1: Pre-composition coordinates (element's own off/ext)
    local_bbox: Optional[BBox] = None     # position in parent's coordinate space
    # Gap 2-3: Pre-composition rotation and flip
    local_rotation: float = 0.0           # element's own rotation before parent composition
    local_flip_h: bool = False            # element's own flipH
    local_flip_v: bool = False            # element's own flipV
    # Gap 5: Serializable group membership
    parent_group_id: Optional[int] = None # cNvPr id of immediate parent group
    # Gap 8: AlternateContent tracking
    was_alternate_content: bool = False    # element was inside mc:AlternateContent
    ac_requires: Optional[str] = None     # mc:Choice/@Requires namespace
    # Gap 13: Lossless rotation storage
    rotation_raw: int = 0                 # original OOXML value (60000ths of degree)
    # Gap 19: Source namespace
    source_namespace: Optional[str] = None  # namespace URI of the original element
    # C-6: Immutable snapshot of per-level group metadata (cNvPr id, name,
    # local rotation, flip, off/ext) taken at flatten time. Survives XML
    # mutation downstream because it's a plain list of dicts, not etree refs.
    group_chain_snapshot: List[Dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------------------
#  Phase 3: Genome — comprehensive OOXML property catalog
# ---------------------------------------------------------------------------

# -- Objective 13: Color reference with full resolution chain --

@dataclass
class ColorRef:
    """A color reference with full modifier chain and resolved value.

    Every color anywhere in the element (fill, outline, text, effects, bullets)
    is captured as a ColorRef so downstream phases never re-parse color XML.
    """
    raw_type: str                         # "srgbClr", "schemeClr", "hslClr",
                                          # "sysClr", "prstClr", "scrgbClr"
    raw_value: str                        # hex for srgb, name for scheme, etc.
    modifiers: List[Dict[str, Any]] = field(default_factory=list)
    # Ordered modifier chain: [{"type": "tint", "val": 50000}, ...]
    # Supported: tint, shade, lumMod, lumOff, satMod, satOff, alpha,
    #            hueMod, hueOff, comp, inv, gray, alphaOff, alphaMod
    resolved_hex: Optional[str] = None    # final #RRGGBB after theme + mods
    theme_source: Optional[str] = None    # which theme color (e.g., "accent1")
    context: Optional[str] = None         # where this color is used:
                                          # "fill", "outline", "text", "effect",
                                          # "bullet", "gradient_stop_N"


# -- Objective 4: Fill properties --

@dataclass
class FillInfo:
    """Comprehensive fill properties — every fill attribute from OOXML."""
    fill_type: str                        # "solid", "gradient", "pattern",
                                          # "picture", "group", "none"
    # Solid fill
    color: Optional[ColorRef] = None

    # Gradient fill
    gradient_stops: Optional[List[Dict[str, Any]]] = None
    # Each stop: {"position": int (0-100000), "color": ColorRef}
    gradient_angle: Optional[float] = None       # linear angle in degrees
    gradient_type: Optional[str] = None          # "linear", "path"
    gradient_path_type: Optional[str] = None     # "rect", "circle", "shape"
    gradient_tile_rect: Optional[Dict[str, int]] = None  # l, t, r, b
    gradient_rotate_with_shape: Optional[bool] = None
    gradient_flip: Optional[str] = None          # "none", "x", "y", "xy"

    # Pattern fill
    pattern_preset: Optional[str] = None         # e.g., "pct10", "horzBrick"
    pattern_fg_color: Optional[ColorRef] = None
    pattern_bg_color: Optional[ColorRef] = None

    # Picture/texture fill
    blip_rId: Optional[str] = None
    blip_compression: Optional[str] = None       # "print", "screen", "email", etc.
    blip_src_rect: Optional[Dict[str, float]] = None  # l, t, r, b (percentages)
    stretch_fill_rect: Optional[Dict[str, int]] = None  # l, t, r, b
    tile_mode: Optional[Dict[str, Any]] = None   # tx, ty, sx, sy, flip, algn

    # grpFill inheritance: true if this fill was resolved from an ancestor
    # group's grpSpPr (the element itself declared a:grpFill).
    inherited_from_group: bool = False
    # Explicit <a:noFill/> present (distinguished from "no fill element at all")
    explicit_no_fill: bool = False
    # Resolved from theme fmtScheme via fillRef (style reference, not explicit spPr fill)
    inherited_from_style_ref: bool = False


# -- Objective 5: Outline properties --

@dataclass
class OutlineInfo:
    """Comprehensive outline/border properties."""
    has_outline: bool = False
    no_fill: bool = False                 # explicit a:noFill on line
    color: Optional[ColorRef] = None
    width: Optional[int] = None           # EMU
    dash: Optional[str] = None            # preset: "solid", "dash", "dot", etc.
    custom_dash: Optional[List[Dict[str, int]]] = None  # [{d, sp}, ...]
    compound: Optional[str] = None        # "sng", "dbl", "thickThin", etc.
    cap: Optional[str] = None             # "flat", "rnd", "sq"
    join: Optional[str] = None            # "round", "bevel", "miter"
    miter_limit: Optional[int] = None
    head_end: Optional[Dict[str, str]] = None  # {type, w, len}
    tail_end: Optional[Dict[str, str]] = None  # {type, w, len}
    # Gap 18: Gradient/pattern fill on outlines
    gradient_fill: Optional[Dict[str, Any]] = None  # gradFill as dict
    pattern_fill: Optional[Dict[str, Any]] = None   # pattFill as dict
    # Resolved from theme fmtScheme via lnRef (style reference, not explicit spPr outline)
    inherited_from_style_ref: bool = False


# -- Objective 8: Text body (body / paragraph / run level) --

@dataclass
class TextRun:
    """A single text run with every rPr property."""
    text: str
    is_field: bool = False                # True if this is an a:fld
    field_type: Optional[str] = None      # "slidenum", "datetime", etc.
    # Font
    latin_font: Optional[str] = None      # typeface from a:latin
    ea_font: Optional[str] = None         # East Asian font
    cs_font: Optional[str] = None         # complex script font
    sym_font: Optional[str] = None        # symbol font
    size: Optional[int] = None            # hundredths of a point (a:rPr sz)
    # Effective rendered size after applying the body's normAutofit fontScale.
    # Equals `size` when no autofit scaling applies. None if `size` is None.
    effective_size: Optional[int] = None
    bold: Optional[bool] = None
    italic: Optional[bool] = None
    underline: Optional[str] = None       # "sng", "dbl", "heavy", "none", etc.
    strike: Optional[str] = None          # "sngStrike", "dblStrike", "noStrike"
    cap: Optional[str] = None             # "none", "small", "all"
    baseline: Optional[int] = None        # superscript/subscript percentage
    spacing: Optional[int] = None         # character spacing (spc)
    kern: Optional[int] = None            # kerning in hundredths of pt
    normalize_h: Optional[bool] = None
    no_proof: Optional[bool] = None
    lang: Optional[str] = None
    alt_lang: Optional[str] = None
    # Colors and effects on text
    color: Optional[ColorRef] = None      # solid fill on text
    gradient_fill: Optional[Dict[str, Any]] = None  # gradient on text
    text_outline: Optional[Dict[str, Any]] = None    # a:ln on text
    text_effect_list: Optional[Dict[str, Any]] = None  # a:effectLst on text
    # Links
    hyperlink: Optional[Dict[str, str]] = None       # {target, action, tooltip}
    hover_link: Optional[Dict[str, str]] = None      # hlinkMouseOver


@dataclass
class BulletInfo:
    """Bullet specification for a paragraph."""
    bullet_type: str                      # "none", "char", "autoNum", "blip"
    char: Optional[str] = None            # for buChar
    auto_num_type: Optional[str] = None   # for buAutoNum (arabicPeriod, etc.)
    start_at: Optional[int] = None        # for buAutoNum
    blip_rId: Optional[str] = None        # for buBlip
    font: Optional[str] = None            # buFont typeface
    size_pct: Optional[int] = None        # buSzPct (percentage of text size)
    size_pts: Optional[int] = None        # buSzPts (absolute points)
    color: Optional[ColorRef] = None      # buClr


@dataclass
class TextParagraph:
    """A paragraph with every pPr property."""
    runs: List[TextRun] = field(default_factory=list)
    alignment: Optional[str] = None       # l, ctr, r, just, justLow, dist, thaiDist
    line_spacing: Optional[Dict[str, Any]] = None  # {type: "pct"|"pts", val: int}
    space_before: Optional[Dict[str, Any]] = None   # {type: "pct"|"pts", val: int}
    space_after: Optional[Dict[str, Any]] = None    # {type: "pct"|"pts", val: int}
    level: Optional[int] = None           # indentation level (lvl)
    indent: Optional[int] = None          # hanging indent in EMU
    margin_left: Optional[int] = None     # marL in EMU
    margin_right: Optional[int] = None    # marR in EMU
    bullet: Optional[BulletInfo] = None
    tabs: Optional[List[Dict[str, Any]]] = None  # [{pos, algn}, ...]
    default_run_props: Optional[Dict[str, Any]] = None  # defRPr as dict
    end_para_run_props: Optional[Dict[str, Any]] = None  # endParaRPr as dict


@dataclass
class TextInfo:
    """Complete text body properties — body, paragraph, and run level."""
    paragraphs: List[TextParagraph] = field(default_factory=list)
    # Body-level properties (a:bodyPr)
    anchor: Optional[str] = None          # "t", "ctr", "b", "just", "dist"
    anchor_ctr: Optional[bool] = None
    vertical: Optional[str] = None        # "horz", "vert", "vert270", etc.
    wrap: Optional[str] = None            # "square", "none"
    insets: Optional[Tuple[int, int, int, int]] = None  # L, T, R, B in EMU
    num_col: Optional[int] = None
    spc_col: Optional[int] = None         # column spacing
    rot: Optional[float] = None           # text rotation
    spc_first_last_para: Optional[bool] = None
    vert_overflow: Optional[str] = None   # "overflow", "ellipsis", "clip"
    horz_overflow: Optional[str] = None
    upright: Optional[bool] = None
    compat_ln_spc: Optional[bool] = None
    force_aa: Optional[bool] = None
    from_word_art: Optional[bool] = None
    # Autofit
    autofit: Optional[str] = None         # "spAutoFit", "noAutofit", "normAutofit"
    autofit_font_scale: Optional[int] = None      # normAutofit fontScale
    autofit_ln_spc_reduction: Optional[int] = None  # normAutofit lnSpcReduction
    # Text warp
    preset_warp: Optional[str] = None     # "textArchUp", "textWave1", etc.
    warp_adj_values: Optional[List[Dict[str, Any]]] = None
    # 3D text
    scene_3d: Optional[Dict[str, Any]] = None
    flat_tx: Optional[Dict[str, Any]] = None
    # Gap 23: lstStyle — default text properties per indent level
    list_style: Optional[List[Dict[str, Any]]] = None  # per-level defaults (0-8)

    @property
    def plain_text(self) -> str:
        parts = []
        for p in self.paragraphs:
            parts.append(''.join(r.text for r in p.runs))
        return '\n'.join(parts)


# -- Objective 6: Visual effects --

@dataclass
class EffectsInfo:
    """Comprehensive visual effects from effectLst and effectDag."""
    # Shadow
    outer_shadow: Optional[Dict[str, Any]] = None   # blurRad, dist, dir, color, etc.
    inner_shadow: Optional[Dict[str, Any]] = None
    # Glow
    glow: Optional[Dict[str, Any]] = None           # rad, color
    # Soft edge
    soft_edge: Optional[Dict[str, Any]] = None      # rad
    # Reflection
    reflection: Optional[Dict[str, Any]] = None     # blurRad, stA, endA, etc.
    # 3D
    camera: Optional[Dict[str, Any]] = None         # preset, fov, rot
    light_rig: Optional[Dict[str, Any]] = None      # rig type, dir, rot
    shape_3d: Optional[Dict[str, Any]] = None       # extrusionH, bevel, material
    # Effect DAG (for complex effect chains)
    effect_dag: Optional[Dict[str, Any]] = None
    # Resolved from theme fmtScheme via effectRef (style reference, not explicit spPr effects)
    inherited_from_style_ref: bool = False


# -- Objective 11: Animation binding --

@dataclass
class AnimationEffect:
    """A single animation effect bound to this element."""
    effect_type: str                      # "entrance", "emphasis", "exit",
                                          # "motion", "mediacall"
    preset_class: Optional[str] = None    # "entr", "exit", "emph", "path"
    preset_id: Optional[int] = None
    preset_subtype: Optional[int] = None
    effect_name: Optional[str] = None     # "fly", "fade", "wipe", "appear"
    direction: Optional[str] = None
    duration_ms: Optional[int] = None
    delay_ms: Optional[int] = None
    trigger: Optional[str] = None         # "onClick", "withPrev", "afterPrev"
    sequence_index: Optional[int] = None  # order in main build sequence
    repeat_count: Optional[str] = None    # "indefinite" or count
    auto_reverse: Optional[bool] = None
    speed: Optional[float] = None
    accelerate: Optional[float] = None
    decelerate: Optional[float] = None
    # Text build
    build_type: Optional[str] = None      # "byParagraph", "allAtOnce", etc.
    # Motion path
    motion_path: Optional[str] = None     # path commands string
    # Color animation
    color_from: Optional[ColorRef] = None
    color_to: Optional[ColorRef] = None
    # Interactive sequence
    interactive_trigger_id: Optional[str] = None
    # Gap 20: Animated property name
    animated_property: Optional[str] = None  # attrNameLst value (e.g., "ppt_x", "style.color")

    # B-11: Non-shape animation targets (text paragraphs, chart elements, etc.)
    target_type: Optional[str] = None         # "sp", "txEl", "subSp", "oleChartEl", "graphicEl"
    target_paragraph_indices: Optional[List[int]] = None  # for txEl pRg targets
    target_bg: bool = False                   # bgSub (background) target
    target_oleChartEl_type: Optional[str] = None


# -- Objective 14: Visual boundary path --

@dataclass
class PathSegment:
    """A single segment in a visual boundary path."""
    seg_type: str                         # "moveTo", "lineTo", "cubicBezTo",
                                          # "arcTo", "quadBezTo", "close"
    points: List[Tuple[float, float]] = field(default_factory=list)
    # For cubicBezTo: 3 points (cp1, cp2, end)
    # For arcTo: points=[], arc_params below
    arc_params: Optional[Dict[str, float]] = None  # wR, hR, stAng, swAng


@dataclass
class VisualPath:
    """Evaluated visual boundary for an element (Objective 14).

    Contains the actual shape outline after evaluating preset formulas
    or custom geometry, transformed to slide-space coordinates.
    """
    path_type: str                        # "closed", "open", "compound"
    sub_paths: List[List[PathSegment]] = field(default_factory=list)
    # Each sub-path is a list of segments (compound shapes have multiple)
    bbox_local: Optional[Tuple[int, int, int, int]] = None  # local bbox
    bbox_slide: Optional[Tuple[int, int, int, int]] = None  # slide-space bbox
    evaluated_from: str = "none"          # "preset", "custom", "fallback"


# -- Genome element: the comprehensive element --

@dataclass
class GenomeElement(FlatElement):
    """FlatElement enriched with full OOXML property catalog.

    14 objectives, every property captured. Downstream phases never
    need to re-parse XML — everything is in structured fields.
    """
    # Objective 1: Shape Identity
    shape_id: Optional[str] = None        # cNvPr id
    shape_name: Optional[str] = None      # cNvPr name
    description: Optional[str] = None     # cNvPr descr (alt text)
    title: Optional[str] = None           # cNvPr title
    hidden: bool = False                  # cNvPr hidden
    is_textbox: bool = False              # spPr txBox flag
    hyperlinks: List[Dict[str, str]] = field(default_factory=list)
    # [{target, action, tooltip, type: "click"|"hover"}]
    lock_flags: Dict[str, bool] = field(default_factory=dict)
    # {noGrp, noRot, noMove, noResize, noSelect, noTextEdit, ...}

    # Objective 2: Placeholder Info
    placeholder: Optional[Dict[str, Any]] = None
    # {type, idx, orient, sz, has_custom_prompt}

    # Objective 3: Shape Geometry
    preset: Optional[str] = None          # preset geometry name
    adj_values: List[Dict[str, Any]] = field(default_factory=list)
    # [{name: "adj1", fmla: "val 50000", val: 50000}]
    custom_geometry: Optional[Dict[str, Any]] = None
    # {paths: [{fill, stroke, extrusionOk, commands: [...]}], guides: [...]}
    path_signature: Optional[str] = None  # hash of geometry for comparison
    tx_xfrm: Optional[Dict[str, Any]] = None  # text frame transform
    geometry_guides: Optional[List[Dict[str, Any]]] = None  # gdLst entries

    # Objective 4: Fill
    fill: FillInfo = field(default_factory=lambda: FillInfo(fill_type="none"))

    # Objective 5: Outline
    outline: OutlineInfo = field(default_factory=OutlineInfo)

    # Objective 6: Effects
    effects: EffectsInfo = field(default_factory=EffectsInfo)

    # Objective 7: Style References
    style_refs: Optional[Dict[str, Any]] = None
    # {lnRef: {idx, color}, fillRef: {idx, color},
    #  effectRef: {idx, color}, fontRef: {idx, color}}

    # Objective 8: Text Body
    text: TextInfo = field(default_factory=TextInfo)

    # Objective 9: Connector Endpoints
    connector: Optional[Dict[str, Any]] = None
    # {start_id, start_idx, end_id, end_idx, connector_type}

    # Objective 10: Picture Properties
    picture: Optional[Dict[str, Any]] = None
    # {blip_embed_rId, blip_link_rId, compression, src_rect,
    #  fill_mode, duotone, grayscale, bi_level, alpha_mod,
    #  color_change, svg_rId, artistic_effects}

    # Objective 11: Animation Binding
    animation_effects: List[AnimationEffect] = field(default_factory=list)

    # Objective 12: Size Classification
    size_class: Optional[str] = None      # derived from distribution
    aspect_ratio: float = 0.0
    area_pct: float = 0.0                 # area as % of slide area
    area_rank: int = 0                    # ordinal rank by area

    # Objective 13: Resolved Colors
    resolved_colors: List[ColorRef] = field(default_factory=list)
    # All colors found anywhere in this element, fully resolved

    # Objective 14: Visual Boundary Path
    visual_path: Optional[VisualPath] = None

    # Gap 4: Group coordinate system (grpSp elements only)
    group_xfrm: Optional[Dict[str, Any]] = None
    # {off_x, off_y, ext_cx, ext_cy, ch_off_x, ch_off_y,
    #  ch_ext_cx, ch_ext_cy, rotation, flip_h, flip_v}

    # Gap 14: nvPr media relationships
    has_video: bool = False
    has_audio: bool = False
    video_rId: Optional[str] = None
    audio_rId: Optional[str] = None

    # Gap 15: Unparsed extensions (catch-all)
    extensions: Optional[List[Dict[str, Any]]] = None
    # [{uri: str, content_xml: str}, ...]

    # B-5: graphicFrame content (chart, table, OLE, SmartArt)
    graphic_frame: Optional[Dict[str, Any]] = None
    # {
    #   'kind': 'chart' | 'table' | 'diagram' | 'ole' | 'other',
    #   'uri': str,                           # a:graphicData/@uri
    #   'rId': Optional[str],                 # embedded chart/diagram rel
    #   'table': Optional[Dict],              # parsed table structure
    #   'chart_type': Optional[str],
    #   'ole_prog_id': Optional[str],
    # }


