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

from dataclasses import replace
from typing import Any, Dict, List, Optional

from detect.types import (
    CompanionRecord, DetectionResult, ElementRecord, EnrichedDetectionResult,
)

from .types import TemplateSpec, Progression
from .property_fitter import fit_property, fit_spatial
from .template_extractor import extract_stage_template, extract_all_stage_blobs, extract_group_structure
from .relationship_mapper import map_companions, map_connectors, map_fixed, extract_fixed_group_companions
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
    n = len(detection.stages)

    # --- Spatial reordering (RC-A) ---
    # Detection returns stages in similarity-grouping order (Rule 2).
    # For generation, stages must be in spatial order so progressions
    # are fitted along the actual visual flow (top→bottom, left→right).
    stage_order = _get_spatial_order(detection, enriched, n)
    if stage_order and stage_order != list(range(n)):
        stages = [detection.stages[stage_order[i]] for i in range(n)]
        # Reverse map: detection_index → spatial_position
        det_to_spatial = {stage_order[i]: i for i in range(n)}
    else:
        stages = detection.stages
        det_to_spatial = None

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

    # Group structure: capture grpSp membership for N+/N- reconstruction
    spec.stage_group_structure = extract_group_structure(stages)

    # Stage container group: detect if all stages share a common ancestor
    # group (e.g., a rotated container wrapping all funnel tiers).
    spec.stage_container_rotation = _detect_stage_container_rotation(stages)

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

    # R1/R9: Tag progressions with variation_type and interpolation_mode
    _tag_progression_metadata(spec)

    # --- 4. Relationships ---
    # Remap companion anchor_stage indices from detection order to spatial
    # order so companions attach to the correct (reordered) stages.
    companions = detection.companions
    if det_to_spatial and companions:
        companions = [
            replace(c, anchor_stage=det_to_spatial.get(c.anchor_stage, c.anchor_stage))
            for c in companions
        ]
    # Extract companions that form fixed visual units (e.g., legend groups)
    # before the main companion pipeline. These become FixedSpecs.
    fixed_from_companions, companions = extract_fixed_group_companions(
        companions, stages, slide_w, slide_h)

    spec.companions = map_companions(companions, stages)
    spec.connectors = map_connectors(detection.connectors)
    spec.fixed = map_fixed(detection.fixed, stages, slide_w, slide_h)
    spec.fixed.extend(fixed_from_companions)

    # --- 5. Variable properties ---
    spec.variables = collect_variables(detection)

    # --- 6. Source metadata ---
    spec.source_stage_count = n
    spec.slide_width = slide_w
    spec.slide_height = slide_h

    # R11: Growth/removal strategy from VisionHints
    if enriched and hasattr(enriched, 'vision_hints') and enriched.vision_hints:
        hints = enriched.vision_hints
        spec.growth_direction = getattr(hints, 'growth_direction', '') or ''
        spec.scale_down_strategy = getattr(hints, 'scale_down_strategy', '') or ''

    # R13: Primary axis and gap pattern
    spec.primary_axis = _detect_primary_axis(stages)
    spec.gap_pattern = _compute_gap_pattern(stages, spec.primary_axis, n)

    # R14: Overlap ratios
    spec.overlap_ratios = _compute_overlap_ratios(stages, spec.primary_axis)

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
#  Spatial ordering (RC-A)
# ---------------------------------------------------------------------------

def _get_spatial_order(
    detection: DetectionResult,
    enriched: Optional[EnrichedDetectionResult],
    n: int,
) -> Optional[List[int]]:
    """Get the spatial stage ordering from available sources.

    Prefers enriched.stage_order (vision-corrected), falls back to
    detection.progression['stage_order'] (data-derived). Returns None
    if no reordering is available or needed.

    The returned list maps position → detection_index:
    stage_order[0] = detection index of the first spatial stage.
    """
    identity = list(range(n))

    # Source 1: enriched.stage_order (from vision reconciliation)
    if enriched and enriched.stage_order and enriched.stage_order != identity:
        if len(enriched.stage_order) == n:
            return enriched.stage_order

    # Source 2: detection.progression['stage_order'] (from data signals)
    prog = getattr(detection, 'progression', None)
    if isinstance(prog, dict):
        order = prog.get('stage_order')
        if order and order != identity and len(order) == n:
            return order

    return None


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


def _detect_stage_container_rotation(
    stages: List[List[ElementRecord]],
) -> float:
    """Detect if all stages share a common ancestor group with rotation.

    Checks whether every stage element's outermost group_chain entry is the
    same lxml element.  If so, reads its xfrm rotation.  Returns 0.0 when
    no shared container exists or it has no rotation.
    """
    if not stages or not stages[0]:
        return 0.0

    # Collect outermost ancestor of each stage element
    container_id = None
    container_el = None
    for stage in stages:
        for el in stage:
            if not el.group_chain:
                return 0.0  # at least one element not in any group
            outermost = el.group_chain[0]
            oid = id(outermost)
            if container_id is None:
                container_id = oid
                container_el = outermost
            elif oid != container_id:
                return 0.0  # different containers → no shared container

    if container_el is None:
        return 0.0

    # Read rotation from the container's xfrm
    ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'
    grpSpPr = container_el.find(f'{{{ns_p}}}grpSpPr')
    if grpSpPr is None:
        return 0.0
    xfrm = grpSpPr.find(f'{{{ns_a}}}xfrm')
    if xfrm is None:
        return 0.0
    rot_str = xfrm.get('rot', '0')
    try:
        rot_emu = int(rot_str)
    except (ValueError, TypeError):
        return 0.0
    return rot_emu / 60000.0  # convert to degrees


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


# ---------------------------------------------------------------------------
#  R1/R9: Progression metadata tagging
# ---------------------------------------------------------------------------

def _tag_progression_metadata(spec: 'TemplateSpec') -> None:
    """Tag all progressions with variation_type and interpolation_mode.

    R1 (Variation Taxonomy): classify each progression as continuous,
    discrete, or categorical based on the property and its values.

    R9 (Discrete Property Handling): set interpolation_mode to 'nearest'
    for discrete properties (rotation flips, boolean flags, categorical
    values) so they snap to the closest source value rather than
    interpolating nonsensical intermediate values.
    """
    # Discrete properties: values jump between a small set of states.
    # Interpolation between them is meaningless (e.g., 0° and 180° should
    # NOT interpolate to 90°).
    _DISCRETE_PROPS = {
        'fill_type', 'preset_geom', 'font_family', 'font_bold',
        'font_italic', 'outline_dash', 'text_content',
    }
    # Categorical color properties — nearest-neighbor for colors when
    # they represent discrete theme accents rather than a gradient
    _CATEGORICAL_PROPS = {
        'fill_color', 'font_color', 'outline_color',
    }
    # Properties where large jumps indicate discrete states, not continuous
    # variation (e.g., rotation [18.8, 18.8, 18.8, 198.8] has a 180° flip)
    _FLIP_DETECT_PROPS = {
        'element_rotation',
    }

    all_progs = list(spec.progressions.values())
    # Also tag element progressions
    for ep in spec.element_progressions:
        all_progs.extend(ep.values())

    for prog in all_progs:
        name = prog.property_name
        # Strip element prefix (e.g., el0_rotation → rotation)
        base_name = name.split('_', 1)[-1] if name.startswith('el') and '_' in name else name

        if base_name in _DISCRETE_PROPS:
            prog.variation_type = "discrete"
            prog.interpolation_mode = "nearest"
        elif base_name in _CATEGORICAL_PROPS:
            prog.variation_type = "categorical"
            prog.interpolation_mode = "nearest"
        elif base_name in _FLIP_DETECT_PROPS or base_name == 'rotation':
            # Check for discrete flips: if values have large jumps (>90°)
            # between consecutive values, treat as discrete
            if _has_discrete_jumps(prog.source_values, threshold=90.0):
                prog.variation_type = "discrete"
                prog.interpolation_mode = "nearest"
            else:
                prog.variation_type = "continuous"
                prog.interpolation_mode = "interpolate"
        else:
            prog.variation_type = "continuous"
            prog.interpolation_mode = "interpolate"


def _has_discrete_jumps(values: list, threshold: float) -> bool:
    """Detect if a numeric sequence has discrete jumps above threshold.

    Used for rotation detection: [18.8, 18.8, 18.8, 198.8] has a
    180° jump which indicates a discrete flip, not continuous rotation.
    """
    numeric = [v for v in values if isinstance(v, (int, float))]
    if len(numeric) < 2:
        return False
    for i in range(1, len(numeric)):
        if abs(numeric[i] - numeric[i - 1]) > threshold:
            return True
    return False


# ---------------------------------------------------------------------------
#  R13: Primary axis detection and gap pattern
# ---------------------------------------------------------------------------

def _detect_primary_axis(stages: list) -> str:
    """Determine the primary layout axis from stage center spread.

    Compares the range of center_x values vs center_y values.
    The axis with greater spread is the primary axis. Purely derived
    from the slide's own data (Rule 12).
    """
    if len(stages) < 2:
        return "horizontal"

    cxs = [_bbox_cx(s) for s in stages]
    cys = [_bbox_cy(s) for s in stages]

    range_x = max(cxs) - min(cxs)
    range_y = max(cys) - min(cys)

    if range_x < 1 and range_y < 1:
        return "horizontal"

    ratio = range_x / max(range_y, 1)
    if ratio > 2.0:
        return "horizontal"
    elif ratio < 0.5:
        return "vertical"
    else:
        return "diagonal"


def _compute_gap_pattern(stages: list, primary_axis: str, n_stages: int):
    """Compute inter-stage gaps as a Progression.

    Measures the gap between each adjacent pair of stages along
    the primary axis. Fits as a Progression so it can be evaluated
    at any target stage count.
    """
    if len(stages) < 2:
        return None

    gaps = []
    for i in range(len(stages) - 1):
        if primary_axis == "vertical":
            # Gap = top of next stage - bottom of current stage
            cur_bot = max(el.bbox.y + el.bbox.cy for el in stages[i])
            next_top = min(el.bbox.y for el in stages[i + 1])
            gaps.append(float(next_top - cur_bot))
        else:
            # Gap = left of next stage - right of current stage
            cur_right = max(el.bbox.x + el.bbox.cx for el in stages[i])
            next_left = min(el.bbox.x for el in stages[i + 1])
            gaps.append(float(next_left - cur_right))

    if not gaps:
        return None

    from .property_fitter import fit_property
    prog = fit_property("gap_pattern", gaps)
    prog.variation_type = "continuous"
    prog.interpolation_mode = "interpolate"
    return prog


# ---------------------------------------------------------------------------
#  R14: Overlap ratio computation
# ---------------------------------------------------------------------------

def _compute_overlap_ratios(stages: list, primary_axis: str) -> list:
    """Compute overlap ratios between adjacent stage pairs.

    Returns a list of floats (one per adjacent pair):
    - Positive = stages overlap by this fraction of the smaller stage's
      extent along the primary axis
    - Negative = stages have a gap (no overlap)
    - Zero = stages are exactly edge-to-edge
    """
    if len(stages) < 2:
        return []

    ratios = []
    for i in range(len(stages) - 1):
        if primary_axis == "vertical":
            cur_bot = max(el.bbox.y + el.bbox.cy for el in stages[i])
            next_top = min(el.bbox.y for el in stages[i + 1])
            cur_h = _bbox_h(stages[i])
            next_h = _bbox_h(stages[i + 1])
            extent = min(cur_h, next_h) if min(cur_h, next_h) > 0 else 1
            overlap = cur_bot - next_top  # positive = overlap
            ratios.append(overlap / extent)
        else:
            cur_right = max(el.bbox.x + el.bbox.cx for el in stages[i])
            next_left = min(el.bbox.x for el in stages[i + 1])
            cur_w = _bbox_w(stages[i])
            next_w = _bbox_w(stages[i + 1])
            extent = min(cur_w, next_w) if min(cur_w, next_w) > 0 else 1
            overlap = cur_right - next_left  # positive = overlap
            ratios.append(overlap / extent)

    return ratios
