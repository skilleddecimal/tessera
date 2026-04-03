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


@dataclass
class ConnectorSpec:
    """Learned specification for an inter-stage connector."""
    xml_blob: str
    from_site: Optional[int] = None
    to_site: Optional[int] = None
    purpose: str = ""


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

    # --- Spatial pattern ---
    pattern_type: str = ""  # linear_horizontal, linear_vertical, radial, grid
    position_x: Progression = field(default_factory=lambda: Progression("position_x", "constant"))
    position_y: Progression = field(default_factory=lambda: Progression("position_y", "constant"))
    size_cx: Progression = field(default_factory=lambda: Progression("size_cx", "constant"))
    size_cy: Progression = field(default_factory=lambda: Progression("size_cy", "constant"))
    rotation: Progression = field(default_factory=lambda: Progression("rotation", "constant"))

    # --- Property progressions (Rule 5) ---
    progressions: Dict[str, Progression] = field(default_factory=dict)
    # Keys: fill_color, gradient_angle, font_size, opacity, shadow_dist, etc.

    # --- Relationships (Rule 6) ---
    companions: List[CompanionSpec] = field(default_factory=list)
    connectors: List[ConnectorSpec] = field(default_factory=list)
    fixed: List[FixedSpec] = field(default_factory=list)

    # --- Variable properties ---
    variables: List[VariableProperty] = field(default_factory=list)

    # --- Source metadata ---
    source_stage_count: int = 0
    slide_width: int = 0
    slide_height: int = 0
    detection_confidence: float = 0.0
    vision_purposes: Dict[int, str] = field(default_factory=dict)

    # --- Nested patterns ---
    nested_patterns: List[Dict[str, Any]] = field(default_factory=list)

    # Nested templates: parent_stage_index → TemplateSpec for the nested
    # infographic contained within that stage. Populated by recursive
    # learn_template calls.
    nested_templates: Dict[int, 'TemplateSpec'] = field(default_factory=dict)
