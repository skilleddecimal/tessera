"""Learned template specification types.

A TemplateSpec is a self-sufficient, serializable recipe for generating
an infographic at any stage count (Rule 7). It captures:
- A clone-ready stage template (XML blob)
- Spatial pattern as evaluatable functions
- Per-property progressions across stages (Rule 5)
- Relationships as relative offsets (Rule 6)
- Prompt-addressable variable properties
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Progression:
    """A fitted progression for a single property across stages.

    The fit_type determines how to evaluate at arbitrary indices:
    - constant: value is params["value"] for all indices
    - linear: value = params["intercept"] + params["slope"] * i
    - geometric: value = params["start"] * params["ratio"] ** i
    - sequence: value = params["values"][i % len(params["values"])]
    - control_points: value = interpolate(params["points"], i)
    """
    property_name: str
    fit_type: str  # constant, linear, geometric, sequence, control_points
    params: Dict[str, Any] = field(default_factory=dict)
    r_squared: float = 1.0  # fit quality (1.0 = perfect)
    source_values: List[Any] = field(default_factory=list)  # original per-stage values

    # R1: Variation taxonomy — classifies what kind of variation this is
    # continuous (smoothly varying numeric), discrete (categorical jumps like
    # 180° flip), categorical (unordered labels/colors)
    variation_type: str = ""  # continuous, discrete, categorical, ""=auto

    # R9: Interpolation mode — how to evaluate between control points
    # interpolate (default linear interpolation), nearest (snap to closest
    # source value — critical for discrete flips like 0°→180°)
    interpolation_mode: str = ""  # interpolate, nearest, ""=auto


@dataclass
class CompanionSpec:
    """Learned specification for a stage-anchored companion."""
    xml_blob: str  # serialized XML
    offset_x: float  # normalized offset from stage center
    offset_y: float  # normalized offset from stage center
    purpose: str = ""  # from vision_purpose
    progressions: Dict[str, Progression] = field(default_factory=dict)
    # Properties that vary per-stage (e.g., label text, color)
    width: int = 0   # element width in EMU
    height: int = 0  # element height in EMU
    text: str = ""   # representative text content
    per_stage: bool = True   # True = one per stage; False = single-instance
    anchor_stage: int = 0    # if single-instance, which stage index
    z_order: int = 0         # source document order for z-ordering
    per_stage_z_orders: List[int] = field(default_factory=list)
    # Per-instance z-orders for per_stage companions: one entry per source
    # stage, in stage order. Used by assembler to interleave each instance
    # at its correct depth rather than computing z_offset from a single rep.

    # R2: Invariant map — flags for properties that should NOT scale
    aspect_locked: bool = False   # True = maintain width/height ratio
    size_invariant: bool = False  # True = never scale this companion's size

    # R3: Size policy — how this companion's size relates to its stage
    size_policy: str = "scale"  # scale, fixed, clamp
    min_width: int = 0    # minimum width in EMU (0 = no min)
    min_height: int = 0   # minimum height in EMU (0 = no min)
    max_width: int = 0    # maximum width in EMU (0 = no max)
    max_height: int = 0   # maximum height in EMU (0 = no max)

    # R4: Anchor mode — how position is determined
    anchor_mode: str = "offset"  # offset, absolute, hybrid

    # R5: Companion group — companions that move/scale as a unit
    group_id: str = ""  # empty = ungrouped

    # R6: Presence rule — when this companion appears
    presence_rule: str = "always"  # always, first_only, last_only, range

    # R7: Text sequence type — how text content is generated for new stages
    text_type: str = ""  # numeric, alphabetic, ordinal, descriptive, ""=unknown

    # Rotation in degrees (absolute, composed through groups)
    rotation: float = 0.0

    # Per-instance XML blobs — one per source instance, in stage order.
    # When non-empty, generation picks the closest source blob for each
    # target stage (modular mapping) instead of always cloning xml_blob.
    # This preserves instance-specific details (icons, accent colors in XML).
    per_instance_blobs: List[str] = field(default_factory=list)


@dataclass
class ConnectorSpec:
    """Learned specification for an inter-stage connector."""
    xml_blob: str
    from_site: Optional[int] = None
    to_site: Optional[int] = None
    purpose: str = ""
    z_order: int = 0  # source document order for z-ordering
    source_instance_count: int = 0
    # How many instances of this connector exist in the source.
    # 0 = unknown (backward compat), N-1 = pair connectors, N = per-stage.
    per_instance_z_orders: List[int] = field(default_factory=list)
    # Per-instance z-orders: one entry per source instance, in stage order.
    per_instance_blobs: List[str] = field(default_factory=list)
    # Per-instance XML blobs: one per source instance, in stage order.
    # Each instance has its own position/size (e.g., pyramid connectors
    # get narrower at higher layers). On roundtrip, use blob[i] directly.
    # On scaling, use closest source instance's blob.

    # R18: Connector path properties — learned from source XML
    path_type: str = "straight"  # straight, bent, curved
    line_width: Optional[int] = None   # line width in EMU
    line_dash: Optional[str] = None    # preset dash style
    line_color: Optional[str] = None   # hex color


@dataclass
class FixedSpec:
    """Learned specification for a fixed/global element."""
    xml_blob: str
    # Position relative to stage group bounding box
    rel_x: float = 0.0  # 0=left edge, 1=right edge of group bbox
    rel_y: float = 0.0  # 0=top edge, 1=bottom edge of group bbox
    abs_offset_x: int = 0  # residual offset in EMU
    abs_offset_y: int = 0
    width: int = 0
    height: int = 0
    purpose: str = ""  # title, subtitle, background, decorative, etc.
    text: str = ""    # representative text content
    z_order: int = 0  # source document order for z-ordering

    # R16: Hub element — a central/anchor element that other stages
    # orbit around or connect through (e.g., center of a radial diagram)
    is_hub: bool = False


@dataclass
class VariableProperty:
    """A prompt-addressable property that generation can modify."""
    element_role: str  # title, subtitle, stage_label, stage_description, icon
    element_index: int  # original element index
    property_path: str  # e.g., "text_content", "fill_color", "font_size"
    current_value: Any = None
    stage_index: Optional[int] = None  # None for fixed elements


@dataclass
class TemplateSpec:
    """Complete learned template — everything needed to generate at any N.

    This is Rule 7: the output of learning is a complete, serializable
    specification. No re-reading the source slide. No re-running detection.
    """
    # --- Stage template ---
    stage_xml_blobs: List[str] = field(default_factory=list)
    # One XML blob per element within a stage (most stages have 1-3 elements).
    # Generation clones these and applies progressions.
    stage_element_count: int = 0
    structural_hash: str = ""

    # --- Per-source-stage blobs (Rule 9: preserve actual geometry) ---
    # One blob list per source stage. Each source stage has its own custom
    # geometry, fills, and effects. For roundtrip, generation uses the exact
    # blobs. For extrapolation, the closest source stage's blobs are used.
    # Falls back to stage_xml_blobs when empty (backward compatibility).
    source_stage_blobs: List[List[str]] = field(default_factory=list)

    # --- Spatial pattern (stage-level, used for companions/fixed positioning) ---
    pattern_type: str = ""  # linear_horizontal, linear_vertical, radial, grid
    position_x: Progression = field(default_factory=lambda: Progression("position_x", "constant"))
    position_y: Progression = field(default_factory=lambda: Progression("position_y", "constant"))
    size_cx: Progression = field(default_factory=lambda: Progression("size_cx", "constant"))
    size_cy: Progression = field(default_factory=lambda: Progression("size_cy", "constant"))
    rotation: Progression = field(default_factory=lambda: Progression("rotation", "constant"))

    # --- Per-element spatial progressions (Rule 5: learn every varying property) ---
    # One entry per blob in stage_xml_blobs. Each entry maps property name
    # (position_x, position_y, size_cx, size_cy) to a fitted Progression
    # derived from that element's actual values across all source stages.
    element_progressions: List[Dict[str, Progression]] = field(default_factory=list)

    # --- Property progressions (Rule 5) ---
    progressions: Dict[str, Progression] = field(default_factory=dict)
    # Keys: fill_color, gradient_angle, font_size, opacity, shadow_dist, etc.

    # --- Relationships (Rule 6) ---
    companions: List[CompanionSpec] = field(default_factory=list)
    connectors: List[ConnectorSpec] = field(default_factory=list)
    fixed: List[FixedSpec] = field(default_factory=list)

    # --- Variable properties ---
    variables: List[VariableProperty] = field(default_factory=list)

    # --- Z-order (document order for faithful reconstruction) ---
    # Min z-order index per source stage — used by assembler to interleave
    # generated stage elements with companions/connectors/fixed at the
    # correct depth.
    stage_z_orders: List[int] = field(default_factory=list)

    # Per-stage, per-element z-orders: stage_element_z_orders[i][j] is the
    # source document-order index for element j of stage i. This preserves
    # the exact interleaving pattern (e.g., 3D overlap in pyramids where
    # a single stage's elements span multiple z-levels).
    stage_element_z_orders: List[List[int]] = field(default_factory=list)

    # --- Source metadata ---
    template_source_index: int = 0  # which stage the XML blobs were extracted from
    source_stage_count: int = 0
    slide_width: int = 0
    slide_height: int = 0
    detection_confidence: float = 0.0
    vision_purposes: Dict[int, str] = field(default_factory=dict)

    # R11: Growth/removal strategy — from VisionHints
    growth_direction: str = ""    # append_right, append_bottom, append_clockwise, etc.
    scale_down_strategy: str = ""  # remove_last, remove_first, etc.

    # R13: Gap/spacing progression — inter-stage gaps as a progression
    primary_axis: str = ""  # horizontal, vertical, diagonal, radial
    gap_pattern: Optional[Progression] = None

    # R14: Overlap ratios — per-adjacent-pair overlap as fraction of stage size
    # Positive = overlap, negative = gap. Length = source_stage_count - 1.
    overlap_ratios: List[float] = field(default_factory=list)

    # --- Stage container group (outer grpSp wrapping all stages) ---
    # When all stages share a common ancestor group (e.g., a rotated
    # container), its rotation is stored here so generation can reconstruct
    # the wrapper for N+/N- output.  0.0 = no container (or no rotation).
    stage_container_rotation: float = 0.0

    # --- Group structure (for N+/N- grpSp reconstruction) ---
    # Per-stage list of group membership info. Each entry describes how
    # elements within a stage are grouped into grpSp containers.
    # Format: list of (group_key, [blob_indices], xfrm_data) tuples per stage.
    # group_key is a hashable identifier shared across stages for the same
    # group role. blob_indices are the element indices within that stage.
    # xfrm_data holds {"rotation": float_deg, "flip_h": bool, "flip_v": bool}
    # for the inner group's own transform (independent of the outer container).
    # When empty, N+/N- outputs flat sp elements (backward compatible).
    stage_group_structure: List[List[Tuple[str, List[int], Dict[str, Any]]]] = field(default_factory=list)

    # --- Nested patterns ---
    nested_patterns: List[Dict[str, Any]] = field(default_factory=list)

    # Nested templates: parent_stage_index → TemplateSpec for the nested
    # infographic contained within that stage. Populated by recursive
    # learn_template calls.
    nested_templates: Dict[int, 'TemplateSpec'] = field(default_factory=dict)
