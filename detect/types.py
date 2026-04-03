"""Shared data types for the detection system."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class BBox:
    """Axis-aligned bounding box in slide-space EMU coordinates."""
    x: int
    y: int
    cx: int
    cy: int

    @property
    def center_x(self) -> float:
        return self.x + self.cx / 2.0

    @property
    def center_y(self) -> float:
        return self.y + self.cy / 2.0

    @property
    def area(self) -> float:
        return float(self.cx) * float(self.cy)

    @property
    def aspect_ratio(self) -> float:
        return self.cx / self.cy if self.cy > 0 else 0.0

    @property
    def right(self) -> int:
        return self.x + self.cx

    @property
    def bottom(self) -> int:
        return self.y + self.cy

    def overlap_area(self, other: BBox) -> float:
        """Compute overlap area with another bbox."""
        ox = max(0, min(self.right, other.right) - max(self.x, other.x))
        oy = max(0, min(self.bottom, other.bottom) - max(self.y, other.y))
        return float(ox) * float(oy)

    def iou(self, other: BBox) -> float:
        """Intersection over union."""
        overlap = self.overlap_area(other)
        union = self.area + other.area - overlap
        return overlap / union if union > 0 else 0.0

    def contains(self, other: BBox) -> bool:
        """True if self fully contains other."""
        return (self.x <= other.x and self.y <= other.y
                and self.right >= other.right
                and self.bottom >= other.bottom)


@dataclass
class ElementRecord:
    """A single element resolved to slide-space.

    Every element on the slide — regardless of nesting depth — gets one
    of these with its true slide-space bounding box.
    """
    index: int                          # position in flat list
    bbox: BBox                          # slide-space bounding box
    rotation: float                     # composed rotation in degrees
    flip_h: bool                        # horizontal flip
    flip_v: bool                        # vertical flip
    xml_element: Any                    # lxml element reference
    tag: str                            # local tag: sp, grpSp, cxnSp, pic, graphicFrame
    group_chain: List[Any] = field(default_factory=list)  # parent group refs root→leaf
    metadata: Dict[str, Any] = field(default_factory=dict)
    # metadata keys:
    #   child_count: int — number of direct children (for groups)
    #   preset_geom: str — prstGeom val (e.g., "rect", "chevron")
    #   has_text: bool — has non-empty text content
    #   has_custgeom: bool — has custom geometry paths
    #   path_signature: str — hash of custGeom path commands
    #   name: str — cNvPr name (stored but NEVER used for decisions per Rule 8/11)


@dataclass
class CandidateGrouping:
    """A proposed grouping of elements into stages."""
    stage_indices: List[List[int]]      # each inner list = element indices forming one stage
    similarity_type: str                # what measure produced this
    similarity_score: float             # internal consistency [0-1]
    pattern_type: str = ""              # filled by scoring: "linear", "radial", "grid", "freeform"
    pattern_score: float = 0.0          # spatial regularity [0-1]
    pattern_params: Dict[str, Any] = field(default_factory=dict)
    combined_score: float = 0.0         # similarity × pattern


@dataclass
class CompanionRecord:
    """A non-stage element anchored to a specific stage."""
    element: ElementRecord
    anchor_stage: int                   # stage index
    offset_x: float                     # offset from stage center, normalized by stage width
    offset_y: float                     # offset from stage center, normalized by stage height


@dataclass
class ConnectorRecord:
    """An inter-stage element connecting two stages."""
    element: ElementRecord
    from_stage: int                     # stage index
    to_stage: int                       # stage index
    # For cxnSp: connection site indices
    from_site: Optional[int] = None
    to_site: Optional[int] = None


@dataclass
class DetectionResult:
    """Complete detection output."""
    stages: List[List[ElementRecord]]   # ordered stages, each may have multiple elements
    companions: List[CompanionRecord]
    connectors: List[ConnectorRecord]
    fixed: List[ElementRecord]          # background, title, unrelated elements
    pattern_type: str                   # "linear", "radial", "grid", "freeform"
    pattern_params: Dict[str, Any]      # fitted parameters
    confidence: float                   # 0.0-1.0
    alternatives: List[CandidateGrouping]  # top candidates for user review
    all_elements: List[ElementRecord] = field(default_factory=list)

    # Nested patterns (populated by genome-enriched detection)
    nested_patterns: List[Dict[str, Any]] = field(default_factory=list)

    # Nested detections: parent_stage_index → DetectionResult for the
    # nested pattern contained within that stage. Populated by
    # genome_convert when vision reports nested patterns.
    nested_detections: Dict[int, 'DetectionResult'] = field(default_factory=dict)

    # Stage progression model (populated post-detection)
    progression: Dict[str, Any] = field(default_factory=dict)
    # {stage_order, flow_direction, progression_confidence, signal_details}

    # Slide theme model (populated post-detection)
    theme: Dict[str, Any] = field(default_factory=dict)
    # {palette, stage_colors, color_progression, background_color, ...}

    @classmethod
    def empty(cls, elements: List[ElementRecord]) -> DetectionResult:
        """No stages detected — everything is fixed."""
        return cls(
            stages=[],
            companions=[],
            connectors=[],
            fixed=elements,
            pattern_type="none",
            pattern_params={},
            confidence=0.0,
            alternatives=[],
            all_elements=elements,
        )


@dataclass
class VisionHints:
    """Generation-critical hints from vision AI.

    Stored in the learned model (Rule 7) and consumed during generation.
    Vision is called at detect/learn time, never at generate time.
    """
    # Capacity
    min_stages: int = 0
    max_stages: int = 0

    # Layout structure
    envelope: Dict[str, float] = field(default_factory=dict)
    # {left_pct, top_pct, width_pct, height_pct}
    whitespace_zones: List[Dict[str, str]] = field(default_factory=list)
    # [{position, purpose}]
    design_zones: List[Dict[str, Any]] = field(default_factory=list)
    # [{zone, content_type, bounds_pct: {x,y,w,h}}]

    # Stage design
    visual_hierarchy: str = ""  # equal, tapering, growing, emphasized_first, emphasized_last
    stage_composition: List[Dict[str, Any]] = field(default_factory=list)
    # [{stage_n, components: [{role, shape_description, relative_position}]}]
    stage_visual_weight: Dict[str, str] = field(default_factory=dict)
    # {distribution, emphasis_position}

    # Spacing & alignment
    spacing_intent: str = ""  # tight, balanced, generous
    alignment_rules: List[Dict[str, str]] = field(default_factory=list)
    # [{elements, axis, type}]
    symmetry: Dict[str, str] = field(default_factory=dict)
    # {type, axis}

    # Content & color
    sequential_content: Dict[str, Any] = field(default_factory=dict)
    # {type, start_value, pattern}
    color_progression: Dict[str, str] = field(default_factory=dict)
    # {type, description}
    reading_path_cues: List[Dict[str, str]] = field(default_factory=list)
    # [{cue_type, description}]

    # Element behavior
    decorative_behavior: List[Dict[str, str]] = field(default_factory=list)
    # [{description, behavior}]
    overlap_intent: str = ""  # none, slight_cascade, layered, nested

    # Visual characteristics
    visual_characteristics: Dict[str, Any] = field(default_factory=dict)
    # {has_3d_effects, has_gradients, has_shadows, ...}

    # Construction technique
    construction_technique: str = ""  # flat_2d, layered_3d, shadow_3d, etc.
    shapes_per_stage: int = 1  # how many shapes form one visual stage

    # Stage text content
    stage_text_content: List[Dict[str, Any]] = field(default_factory=list)
    # [{stage_n, visible_text, stage_indicator}]
    stage_start_cue: str = ""  # what marks where stage 1 begins

    # Section F: Element-to-stage spatial mapping
    stage_regions: List[Dict[str, Any]] = field(default_factory=list)
    # [{stage_n, bbox_pct: {x, y, w, h}}]

    # Section G: Companion relationship map
    companion_map: List[Dict[str, Any]] = field(default_factory=list)
    # [{description, role, anchor_stage_n, spatial_relation, between_stages?}]

    # Section H: Scale behavior
    scale_rules: List[Dict[str, Any]] = field(default_factory=list)
    # [{element_type, behavior, example}]

    # Section I: Anchor & growth direction
    anchor_point: Dict[str, str] = field(default_factory=dict)
    # {position, description}
    growth_direction: str = ""  # append_right, append_clockwise, etc.
    scale_down_strategy: str = ""  # remove_last, remove_first, etc.

    # Section K: Slide context & semantic ordering
    slide_context: Dict[str, Any] = field(default_factory=dict)
    # {topic, domain, content_type, has_real_content, creator_intent}
    semantic_stage_order: Dict[str, Any] = field(default_factory=dict)
    # {ordered_stage_numbers, reasoning, confidence, ordering_source}

    # Layer 1: Validation signals (impact scoring + confidence)
    semantic_min_stages: int = 0  # minimum meaningful stage count
    semantic_max_stages: int = 0  # maximum coherent stage count
    axis_validation: str = ""     # vision's independent axis assessment
    grouping_quality: int = 0     # 1-10: visual stage distinctness
    companion_consistency: int = 0  # 1-10: companion pattern consistency

    # Section J: Visual asset catalog
    icon_catalog: List[Dict[str, Any]] = field(default_factory=list)
    # [{stage_n, description, style, position_relative_to_stage, approximate_size, color_description}]
    picture_catalog: List[Dict[str, Any]] = field(default_factory=list)
    # [{stage_n, description, content_type, position_relative_to_stage, approximate_size}]
    style_variables: Dict[str, Any] = field(default_factory=dict)
    # {primary_colors, icon_style_consistent, icon_size_pattern, shape_style, text_style, corner_radius}


@dataclass
class EnrichedDetectionResult:
    """Detection result enriched by vision AI validation.

    Option C integration: rules produce the base result, vision provides
    confidence-weighted evidence that adjusts confidence, corrects ordering,
    and stores generation hints. Vision never silently overrides rules.
    """
    # Base detection (from rules engine)
    detection: DetectionResult

    # Vision-corrected ordering
    stage_order: List[int] = field(default_factory=list)
    # Maps position → original stage index. S1 = stages[stage_order[0]]

    # Confidence
    adjusted_confidence: float = 0.0
    agreements: List[str] = field(default_factory=list)
    disagreements: List[str] = field(default_factory=list)

    # Generation hints (stored in learned model per Rule 7)
    vision_hints: VisionHints = field(default_factory=VisionHints)

    # Audit trail
    vision_raw: Dict[str, Any] = field(default_factory=dict)

    # Role corrections applied (for transparency)
    role_changes: List[Dict[str, str]] = field(default_factory=list)
    # [{element_desc, from_role, to_role, reason}]

    @classmethod
    def without_vision(cls, result: DetectionResult) -> EnrichedDetectionResult:
        """Wrap a rules-only result with no vision enrichment."""
        return cls(
            detection=result,
            stage_order=list(range(len(result.stages))),
            adjusted_confidence=result.confidence,
        )
