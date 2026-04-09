"""Core data types for the detection pipeline.

Each phase enriches elements with more data. The inheritance chain:
  FlatElement -> GenomeElement -> EnrichedElement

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
    rotation: float                       # degrees, 0-360
    flip_h: bool
    flip_v: bool
    group_chain: List[etree._Element]     # outermost to immediate parent
    nesting_depth: int
    z_order: int


# ---------------------------------------------------------------------------
#  Phase 3: Genome
# ---------------------------------------------------------------------------

@dataclass
class FillInfo:
    """Parsed fill properties."""
    fill_type: str                        # "solid", "gradient", "pattern", "picture", "none"
    color: Optional[str] = None           # hex #RRGGBB for solid
    gradient_stops: Optional[List[Tuple[float, str]]] = None  # (position, hex)
    gradient_angle: Optional[float] = None
    gradient_type: Optional[str] = None   # "linear", "radial", "path"
    image_rId: Optional[str] = None       # for picture fills


@dataclass
class OutlineInfo:
    """Parsed outline/border properties."""
    color: Optional[str] = None
    width: Optional[int] = None           # EMU
    dash: Optional[str] = None
    has_outline: bool = False


@dataclass
class TextRun:
    """A single text run within a paragraph."""
    text: str
    font: Optional[str] = None
    size: Optional[int] = None            # hundredths of a point
    bold: Optional[bool] = None
    italic: Optional[bool] = None
    color: Optional[str] = None           # hex
    underline: Optional[str] = None


@dataclass
class TextParagraph:
    """A paragraph within a text body."""
    runs: List[TextRun] = field(default_factory=list)
    alignment: Optional[str] = None
    spacing_before: Optional[int] = None
    spacing_after: Optional[int] = None
    line_spacing: Optional[int] = None
    indent: Optional[int] = None
    bullet: Optional[str] = None          # bullet character or "numbered"


@dataclass
class TextInfo:
    """Parsed text body properties."""
    paragraphs: List[TextParagraph] = field(default_factory=list)
    anchor: Optional[str] = None          # "t", "ctr", "b"
    vertical: Optional[str] = None
    wrap: Optional[str] = None
    autofit: Optional[str] = None
    insets: Optional[Tuple[int, int, int, int]] = None  # L, T, R, B in EMU

    @property
    def plain_text(self) -> str:
        parts = []
        for p in self.paragraphs:
            parts.append(''.join(r.text for r in p.runs))
        return '\n'.join(parts)


@dataclass
class EffectsInfo:
    """Parsed visual effects."""
    shadow: Optional[Dict[str, Any]] = None
    glow: Optional[Dict[str, Any]] = None
    reflection: Optional[Dict[str, Any]] = None
    soft_edge: Optional[Dict[str, Any]] = None
    three_d_camera: Optional[Dict[str, Any]] = None
    three_d_shape: Optional[Dict[str, Any]] = None


@dataclass
class AnimationEffect:
    """A single animation effect bound to this element."""
    effect_type: str                      # "entrance", "emphasis", "exit", "motion"
    effect_name: str                      # "fly", "fade", "wipe", "appear", etc.
    direction: Optional[str] = None
    duration_ms: Optional[int] = None
    delay_ms: Optional[int] = None
    trigger: Optional[str] = None         # "onClick", "withPrev", "afterPrev"
    sequence_index: Optional[int] = None  # order in build sequence


@dataclass
class GenomeElement(FlatElement):
    """FlatElement enriched with full OOXML property catalog."""
    preset: Optional[str] = None
    adj_values: Dict[int, int] = field(default_factory=dict)
    custom_geometry: bool = False
    path_signature: Optional[str] = None
    fill: FillInfo = field(default_factory=lambda: FillInfo(fill_type="none"))
    outline: OutlineInfo = field(default_factory=OutlineInfo)
    effects: EffectsInfo = field(default_factory=EffectsInfo)
    text: TextInfo = field(default_factory=TextInfo)
    media_rId: Optional[str] = None
    animation_effects: List[AnimationEffect] = field(default_factory=list)
    size_class: str = "medium"            # "tiny", "small", "medium", "large"

    # Phase 4: Similarity (added by similarity analysis)
    similarity_group: Optional[str] = None


# ---------------------------------------------------------------------------
#  Phase 5-7: Vision + Validation + Enrichment
# ---------------------------------------------------------------------------

@dataclass
class Relationship:
    """A spatial relationship between two elements."""
    rel_type: str                         # "similar_to", "anchored_to", "links",
                                          # "contains", "contained_by", "scales_with"
    target: int                           # element index
    parameters: Dict[str, Any] = field(default_factory=dict)
    # For anchored_to: {"offset": (dx, dy), "normalized": True}
    # For links: {"from": idx, "to": idx, "fraction": 0.5}
    # For contains: {"tracking": "bbox"}
    # For scales_with: {"tracks": "height"}


@dataclass
class EnrichedElement(GenomeElement):
    """Fully enriched element — the final output of detection."""
    role: Optional[str] = None            # "repeat_unit", "anchor", "link",
                                          # "dependent", "independent"
    purpose: Optional[str] = None         # semantic description
    pattern_id: Optional[int] = None      # which pattern this belongs to
    unit_index: Optional[int] = None      # position within pattern
    relationships: List[Relationship] = field(default_factory=list)


# ---------------------------------------------------------------------------
#  Vision result (before merging into elements)
# ---------------------------------------------------------------------------

@dataclass
class VisionResult:
    """Raw vision output before validation."""
    selected_candidate: Optional[int]     # which candidate was chosen
    element_roles: Dict[int, Dict[str, Any]]  # idx -> {role, purpose, unit_n, ...}
    creator_intent: str
    confidence: int                       # 1-100
    reasoning: str
    provider: str                         # which AI model responded
    raw_response: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
#  Candidate groupings
# ---------------------------------------------------------------------------

@dataclass
class CandidateGrouping:
    """A candidate grouping of elements into repeat units."""
    group_id: str                         # e.g., "structural_A"
    units: List[List[int]]                # element indices per unit
    similarity_score: float
    similarity_type: str                  # which similarity measure produced this
    pattern_score: Optional[float] = None
    pattern_type: Optional[str] = None    # "linear", "radial", "grid", "freeform"
    spatial_fit: Optional[Dict[str, Any]] = None


@dataclass
class SimilarityGroup:
    """A group of elements with high structural similarity."""
    group_label: str                      # "A", "B", "C", ...
    member_indices: List[int]
    similarity_score: float
    similarity_type: str                  # what measure found them similar


# ---------------------------------------------------------------------------
#  Detection output
# ---------------------------------------------------------------------------

@dataclass
class DetectionResult:
    """Complete output of the detection pipeline."""
    elements: List[EnrichedElement]
    has_pattern: bool
    repeat_count: int                     # 0 if no pattern
    pattern_type: Optional[str]           # "linear", "radial", "grid", etc.
    confidence: int                       # 1-100
    creator_intent: str
    ambiguous: bool                       # True if multiple valid interpretations
    alternatives: List[CandidateGrouping] = field(default_factory=list)
    slide_data: Optional[SlideData] = None
