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
from .template_extractor import extract_stage_template, extract_all_stage_blobs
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
    xml_blobs, structural_hash, template_src_idx = extract_stage_template(stages)
    spec.stage_xml_blobs = xml_blobs
    spec.stage_element_count = len(xml_blobs)
    spec.structural_hash = structural_hash
    spec.template_source_index = template_src_idx

    # Per-source-stage blobs: preserve each stage's actual geometry (Rule 9)
    spec.source_stage_blobs = extract_all_stage_blobs(stages)

    # --- 2. Spatial progressions ---
    spec.pattern_type = detection.pattern_type

    # Stage-level progressions (bbox-based, for companion/fixed positioning)
    spec.position_x = _fit_stage_spatial("position_x", stages, _bbox_cx, n)
    spec.position_y = _fit_stage_spatial("position_y", stages, _bbox_cy, n)
    spec.size_cx = _fit_stage_spatial("size_cx", stages, _bbox_w, n)
    spec.size_cy = _fit_stage_spatial("size_cy", stages, _bbox_h, n)

    # Rotation progression
    rot_values = [_avg_rotation(s) for s in stages]
    spec.rotation = fit_property("rotation", rot_values)

    # Per-element spatial progressions (Rule 5: learn every varying property)
    # Each blob in stage_xml_blobs maps to element [j] across all stages.
    # Fit each element's own position/size progression from its actual data.
    spec.element_progressions = _fit_element_progressions(
        stages, template_src_idx, len(xml_blobs), n)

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

    # Per-stage z-order baseline (min element index per stage)
    spec.stage_z_orders = [
        min(el.index for el in stage) for stage in stages
    ]
    # Per-stage, per-element z-orders (exact source document order)
    spec.stage_element_z_orders = [
        [el.index for el in stage] for stage in stages
    ]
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


def _bbox_cx(stage: List[ElementRecord]) -> float:
    """Center X of the stage bounding box (union of all elements)."""
    left = min(el.bbox.x for el in stage)
    right = max(el.bbox.x + el.bbox.cx for el in stage)
    return (left + right) / 2


def _bbox_cy(stage: List[ElementRecord]) -> float:
    """Center Y of the stage bounding box (union of all elements)."""
    top = min(el.bbox.y for el in stage)
    bot = max(el.bbox.y + el.bbox.cy for el in stage)
    return (top + bot) / 2


def _bbox_w(stage: List[ElementRecord]) -> float:
    """Width of the stage bounding box (union of all elements)."""
    left = min(el.bbox.x for el in stage)
    right = max(el.bbox.x + el.bbox.cx for el in stage)
    return right - left


def _bbox_h(stage: List[ElementRecord]) -> float:
    """Height of the stage bounding box (union of all elements)."""
    top = min(el.bbox.y for el in stage)
    bot = max(el.bbox.y + el.bbox.cy for el in stage)
    return bot - top


def _avg_rotation(stage: List[ElementRecord]) -> float:
    """Average rotation of elements in a stage."""
    return sum(el.rotation for el in stage) / len(stage)


def _fill_missing_spatial(vals: List[Optional[float]]) -> List[float]:
    """Fill None gaps in spatial data by extrapolating from known values.

    When a stage has fewer elements than the template, the missing element's
    data is None. We extrapolate backward from the first known value using
    the pattern of the known values.

    For example, if band elements exist at stages 1-4 but not stage 0:
    [None, 129117, 260351, 387351, 512233] → extrapolated to:
    [-2766, 129117, 260351, 387351, 512233] (linear extrapolation)
    """
    known_indices = [i for i, v in enumerate(vals) if v is not None]
    if not known_indices:
        return [0.0] * len(vals)
    if len(known_indices) == len(vals):
        return [float(v) for v in vals]

    known_vals = [float(vals[i]) for i in known_indices]

    # Fit a line through known points for extrapolation
    if len(known_indices) >= 2:
        n = len(known_indices)
        x_mean = sum(known_indices) / n
        y_mean = sum(known_vals) / n
        ss_xy = sum((known_indices[k] - x_mean) * (known_vals[k] - y_mean)
                     for k in range(n))
        ss_xx = sum((known_indices[k] - x_mean) ** 2 for k in range(n))
        if ss_xx > 0:
            slope = ss_xy / ss_xx
            intercept = y_mean - slope * x_mean
            result = []
            for i, v in enumerate(vals):
                if v is not None:
                    result.append(float(v))
                else:
                    result.append(intercept + slope * i)
            return result

    # Single known value — use it for all
    fill = known_vals[0]
    return [float(v) if v is not None else fill for v in vals]


def _fit_element_progressions(
    stages: List[List[ElementRecord]],
    template_src_idx: int,
    n_blobs: int,
    n_stages: int,
) -> List[Dict[str, 'Progression']]:
    """Fit per-element spatial progressions across all source stages.

    For each blob index j (matching the template stage's element order),
    collects that element's (x, y, cx, cy) across all stages and fits
    independent progressions. This is Rule 5 applied at element level.

    Handles stages with different element counts by matching elements
    to their closest structural counterpart in the template stage.
    """
    template_stage = stages[template_src_idx]
    element_progs: List[Dict[str, 'Progression']] = []

    for j in range(n_blobs):
        if j >= len(template_stage):
            element_progs.append({})
            continue

        # Collect this element's spatial values across all stages
        x_vals: List[float] = []
        y_vals: List[float] = []
        cx_vals: List[float] = []
        cy_vals: List[float] = []
        rot_vals: List[float] = []

        for stage in stages:
            if j < len(stage):
                el = stage[j]
                x_vals.append(float(el.bbox.x))
                y_vals.append(float(el.bbox.y))
                cx_vals.append(float(el.bbox.cx))
                cy_vals.append(float(el.bbox.cy))
                # Absolute rotation from detection (composed through groups)
                rot_vals.append(float(el.rotation))
            else:
                x_vals.append(None)
                y_vals.append(None)
                cx_vals.append(None)
                cy_vals.append(None)
                rot_vals.append(None)

        # Fill None gaps by fitting only the known values and backfilling
        x_filled = _fill_missing_spatial(x_vals)
        y_filled = _fill_missing_spatial(y_vals)
        cx_filled = _fill_missing_spatial(cx_vals)
        cy_filled = _fill_missing_spatial(cy_vals)
        rot_filled = _fill_missing_spatial(rot_vals)

        progs: Dict[str, 'Progression'] = {
            'position_x': fit_spatial(f'el{j}_position_x', x_filled, n_stages),
            'position_y': fit_spatial(f'el{j}_position_y', y_filled, n_stages),
            'size_cx': fit_spatial(f'el{j}_size_cx', cx_filled, n_stages),
            'size_cy': fit_spatial(f'el{j}_size_cy', cy_filled, n_stages),
        }
        # Always store rotation progression — even when constant.
        # Source XML blobs have group-relative rotation which may differ
        # from the absolute rotation (computed by composing group transforms
        # during flatten). Without a stored progression, the engine falls
        # back to the blob's group-relative rotation, producing wrong results
        # for elements that were inside groups.
        if rot_filled:
            progs['rotation'] = fit_spatial(f'el{j}_rotation', rot_filled, n_stages)
        element_progs.append(progs)

    return element_progs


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
