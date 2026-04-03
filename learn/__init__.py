"""Learn phase — convert detection results into a generatable template.

The learn phase bridges detection and generation. It takes the classified
elements from detection and produces a TemplateSpec (Rule 7): a complete,
serializable specification containing everything needed to generate the
infographic at any stage count.

Learn is purely computational — no vision API calls, no ML. The
"intelligence" comes from semantic context already captured in detection
(vision_purpose, color_progression type, visual_hierarchy) which guides
fitting strategy selection.

Public API:
    learn_template(result, elements, slide_w, slide_h) -> TemplateSpec
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from detect.types import DetectionResult, ElementRecord, EnrichedDetectionResult

from .types import TemplateSpec, Progression
from .property_fitter import fit_property, fit_spatial
from .template_extractor import extract_stage_template
from .relationship_mapper import map_companions, map_connectors, map_fixed
from .variable_collector import collect_variables


def learn_template(
    detection: DetectionResult,
    elements: List[ElementRecord],
    slide_w: int,
    slide_h: int,
    enriched: Optional[EnrichedDetectionResult] = None,
) -> TemplateSpec:
    """Learn a generatable template from detection results.

    This is the main entry point for the learn phase. It:
    1. Extracts the stage template (clone-ready XML)
    2. Fits spatial progressions (position, size)
    3. Fits property progressions (color, font, rotation, etc.)
    4. Maps relationships (companions, connectors, fixed)
    5. Collects variable properties (titles, labels, colors)

    Args:
        detection: DetectionResult with stages, companions, etc.
        elements: Full flat element list with live XML + metadata.
        slide_w, slide_h: Slide dimensions in EMU.
        enriched: Optional EnrichedDetectionResult for vision hints.

    Returns:
        TemplateSpec — self-sufficient template for generation.
    """
    spec = TemplateSpec()
    stages = detection.stages
    n = len(stages)

    if n < 2:
        spec.source_stage_count = n
        spec.slide_width = slide_w
        spec.slide_height = slide_h
        spec.detection_confidence = detection.confidence
        return spec

    # --- 1. Stage template extraction ---
    xml_blobs, structural_hash = extract_stage_template(stages)
    spec.stage_xml_blobs = xml_blobs
    spec.stage_element_count = len(xml_blobs)
    spec.structural_hash = structural_hash

    # --- 2. Spatial progressions ---
    spec.pattern_type = detection.pattern_type
    spec.position_x = _fit_stage_spatial("position_x", stages, _cx, n)
    spec.position_y = _fit_stage_spatial("position_y", stages, _cy, n)
    spec.size_cx = _fit_stage_spatial("size_cx", stages, _avg_cx, n)
    spec.size_cy = _fit_stage_spatial("size_cy", stages, _avg_cy, n)

    # Rotation progression
    rot_values = [_avg_rotation(s) for s in stages]
    spec.rotation = fit_property("rotation", rot_values)

    # --- 3. Property progressions ---
    # Get semantic hints from detection theme/progression
    color_hint = ""
    if detection.theme:
        cp = detection.theme.get("color_progression", {})
        color_hint = cp.get("type", "")

    spec.progressions = _fit_all_progressions(stages, color_hint)

    # --- 4. Relationships ---
    spec.companions = map_companions(detection.companions, stages)
    spec.connectors = map_connectors(detection.connectors)
    spec.fixed = map_fixed(detection.fixed, stages, slide_w, slide_h)

    # --- 5. Variable properties ---
    spec.variables = collect_variables(detection)

    # --- 6. Source metadata ---
    spec.source_stage_count = n
    spec.slide_width = slide_w
    spec.slide_height = slide_h
    spec.detection_confidence = detection.confidence
    spec.nested_patterns = getattr(detection, "nested_patterns", [])

    # --- 7. Nested pattern learning ---
    # Each nested detection gets the same learn_template treatment,
    # producing a self-sufficient TemplateSpec for that nested pattern.
    nested_dets = getattr(detection, "nested_detections", {})
    for parent_stage_idx, nested_det in nested_dets.items():
        if len(nested_det.stages) >= 2:
            nested_spec = learn_template(
                nested_det, elements, slide_w, slide_h, enriched)
            spec.nested_templates[parent_stage_idx] = nested_spec

    # Vision purposes map
    for el in elements:
        purpose = el.metadata.get("vision_purpose", "")
        if purpose:
            spec.vision_purposes[el.index] = purpose

    return spec


# ---------------------------------------------------------------------------
#  Spatial extraction helpers
# ---------------------------------------------------------------------------

def _cx(stage: List[ElementRecord]) -> float:
    """Average center_x of all elements in a stage."""
    return sum(el.bbox.center_x for el in stage) / len(stage)


def _cy(stage: List[ElementRecord]) -> float:
    """Average center_y of all elements in a stage."""
    return sum(el.bbox.center_y for el in stage) / len(stage)


def _avg_cx(stage: List[ElementRecord]) -> float:
    """Average width of elements in a stage."""
    return sum(el.bbox.cx for el in stage) / len(stage)


def _avg_cy(stage: List[ElementRecord]) -> float:
    """Average height of elements in a stage."""
    return sum(el.bbox.cy for el in stage) / len(stage)


def _avg_rotation(stage: List[ElementRecord]) -> float:
    """Average rotation of elements in a stage."""
    return sum(el.rotation for el in stage) / len(stage)


def _fit_stage_spatial(
    name: str,
    stages: List[List[ElementRecord]],
    extractor,
    n_stages: int,
) -> Progression:
    """Extract a per-stage spatial value and fit it."""
    values = [extractor(s) for s in stages]
    return fit_spatial(name, values, n_stages)


# ---------------------------------------------------------------------------
#  Property progression fitting
# ---------------------------------------------------------------------------

def _fit_all_progressions(
    stages: List[List[ElementRecord]],
    color_hint: str = "",
) -> Dict[str, Progression]:
    """Fit progressions for all varying properties across stages.

    Extracts per-stage values for each measurable property and fits
    a progression. Only stores progressions where the property actually
    varies (constant properties are skipped to keep the spec compact).
    """
    progs: Dict[str, Progression] = {}

    # Fill color
    stage_colors = _extract_per_stage("fill_color", stages)
    if stage_colors and not _all_same(stage_colors):
        progs["fill_color"] = fit_property(
            "fill_color", stage_colors, color_hint)

    # Fill type
    stage_fill_types = _extract_per_stage("fill_type", stages)
    if stage_fill_types and not _all_same(stage_fill_types):
        progs["fill_type"] = fit_property("fill_type", stage_fill_types)

    # Preset geometry
    stage_presets = _extract_per_stage("preset_geom", stages)
    if stage_presets and not _all_same(stage_presets):
        progs["preset_geom"] = fit_property("preset_geom", stage_presets)

    # Text content
    stage_texts = _extract_per_stage("text_content", stages)
    if stage_texts and not _all_same(stage_texts):
        progs["text_content"] = fit_property("text_content", stage_texts)

    # Font size (from first text run)
    stage_font_sizes = _extract_per_stage_font("font_size_pt", stages)
    if stage_font_sizes and not _all_same(stage_font_sizes):
        progs["font_size_pt"] = fit_property(
            "font_size_pt", stage_font_sizes)

    # Outline width
    stage_outline_w = _extract_per_stage_nested(
        "outline", "width_pt", stages)
    if stage_outline_w and not _all_same(stage_outline_w):
        progs["outline_width"] = fit_property(
            "outline_width", stage_outline_w)

    # Shadow blur
    stage_shadow = _extract_per_stage_nested(
        "effects", "shadow", stages, sub_key="blurRad")
    if stage_shadow and not _all_same(stage_shadow):
        progs["shadow_blur"] = fit_property("shadow_blur", stage_shadow)

    # Gradient angle
    stage_grad_angle = _extract_per_stage_nested(
        "gradient", "angle", stages)
    if stage_grad_angle and not _all_same(stage_grad_angle):
        progs["gradient_angle"] = fit_property(
            "gradient_angle", stage_grad_angle)

    # --- Additional properties (closing flow gaps) ---

    # Outline color
    stage_outline_color = _extract_per_stage_nested(
        "outline", "color", stages)
    if stage_outline_color and not _all_same(stage_outline_color):
        progs["outline_color"] = fit_property(
            "outline_color", stage_outline_color, color_hint)

    # Outline dash style
    stage_outline_dash = _extract_per_stage_nested(
        "outline", "dash_style", stages)
    if stage_outline_dash and not _all_same(stage_outline_dash):
        progs["outline_dash"] = fit_property(
            "outline_dash", stage_outline_dash)

    # Adjustment parameters (chevron width, rounded rect radius, etc.)
    stage_adj = _extract_per_stage("adjustment_params", stages)
    if stage_adj and not _all_same(stage_adj):
        progs["adjustment_params"] = fit_property(
            "adjustment_params", stage_adj)

    # Font family (from first text run)
    stage_font_family = _extract_per_stage_font("font_family", stages)
    if stage_font_family and not _all_same(stage_font_family):
        progs["font_family"] = fit_property(
            "font_family", stage_font_family)

    # Font color (from first text run)
    stage_font_color = _extract_per_stage_font("color", stages)
    if stage_font_color and not _all_same(stage_font_color):
        progs["font_color"] = fit_property(
            "font_color", stage_font_color, color_hint)

    # Font bold (from first text run)
    stage_font_bold = _extract_per_stage_font("bold", stages)
    if stage_font_bold and not _all_same(stage_font_bold):
        progs["font_bold"] = fit_property("font_bold", stage_font_bold)

    # Font italic (from first text run)
    stage_font_italic = _extract_per_stage_font("italic", stages)
    if stage_font_italic and not _all_same(stage_font_italic):
        progs["font_italic"] = fit_property(
            "font_italic", stage_font_italic)

    # Effects — shadow offset, glow radius, 3D properties
    for effect_key in ("shadow", "glow", "reflection", "softEdge"):
        stage_effect = _extract_per_stage_nested(
            "effects", effect_key, stages)
        if stage_effect and not _all_same(stage_effect):
            progs[f"effect_{effect_key}"] = fit_property(
                f"effect_{effect_key}", stage_effect)

    # Gradient stop colors (as serialized list)
    stage_grad_stops = _extract_per_stage_nested(
        "gradient", "stops", stages)
    if stage_grad_stops and not _all_same(stage_grad_stops):
        progs["gradient_stops"] = fit_property(
            "gradient_stops", stage_grad_stops)

    # Rotation per stage (element-level, not stage-group avg)
    stage_rotations = _extract_per_stage_numeric("rotation", stages)
    if stage_rotations and not _all_same(stage_rotations):
        progs["element_rotation"] = fit_property(
            "element_rotation", stage_rotations)

    # Opacity
    stage_opacity = _extract_per_stage_numeric("opacity", stages)
    if stage_opacity and not _all_same(stage_opacity):
        progs["opacity"] = fit_property("opacity", stage_opacity)

    return progs


def _extract_per_stage(
    key: str,
    stages: List[List[ElementRecord]],
) -> List:
    """Extract a metadata value per stage (from the largest element)."""
    values = []
    for stage_els in stages:
        sorted_els = sorted(stage_els, key=lambda e: e.bbox.area,
                            reverse=True)
        val = None
        for el in sorted_els:
            v = el.metadata.get(key)
            if v is not None and v != "":
                val = v
                break
        values.append(val)
    return values


def _extract_per_stage_font(
    key: str,
    stages: List[List[ElementRecord]],
) -> List:
    """Extract a font property per stage from text_runs."""
    values = []
    for stage_els in stages:
        val = None
        for el in sorted(stage_els, key=lambda e: e.bbox.area,
                         reverse=True):
            runs = el.metadata.get("text_runs", [])
            if runs:
                val = runs[0].get(key)
                if val is not None:
                    break
        values.append(val)
    return values


def _extract_per_stage_nested(
    outer_key: str,
    inner_key: str,
    stages: List[List[ElementRecord]],
    sub_key: str = "",
) -> List:
    """Extract a nested metadata value per stage."""
    values = []
    for stage_els in stages:
        val = None
        for el in sorted(stage_els, key=lambda e: e.bbox.area,
                         reverse=True):
            outer = el.metadata.get(outer_key)
            if isinstance(outer, dict):
                if sub_key:
                    inner = outer.get(inner_key)
                    if isinstance(inner, dict):
                        val = inner.get(sub_key)
                    else:
                        val = inner
                else:
                    val = outer.get(inner_key)
                if val is not None:
                    break
        values.append(val)
    return values


def _extract_per_stage_numeric(
    attr: str,
    stages: List[List[ElementRecord]],
) -> List:
    """Extract a numeric attribute directly from ElementRecord (not metadata)."""
    values = []
    for stage_els in stages:
        sorted_els = sorted(stage_els, key=lambda e: e.bbox.area,
                            reverse=True)
        val = None
        for el in sorted_els:
            # Try direct attribute first, then metadata
            v = getattr(el, attr, None)
            if v is None:
                v = el.metadata.get(attr)
            if v is not None:
                val = v
                break
        values.append(val)
    return values


def _all_same(values: List) -> bool:
    """Check if all non-None values are identical."""
    non_none = [v for v in values if v is not None]
    if len(non_none) <= 1:
        return True
    return all(v == non_none[0] for v in non_none[1:])
