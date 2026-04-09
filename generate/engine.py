"""Generation engine — the core loop that produces slide elements.

Takes a TemplateSpec (learned model) + GenerationContract (what to build)
and produces the complete set of XML elements for the output slide.

This is the heart of Rule 8 (Clone and Transform) and Rule 9
(Preserve Everything Except Position and Size).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from learn.types import TemplateSpec
from learn.property_fitter import evaluate_progression

from .contract import GenerationContract, StageContent
from .spatial import (
    evaluate_stage_position,
    evaluate_property,
    compute_group_bbox,
)
from .xml_ops import (
    clone_elements,
    scale_xfrm_relative,
    apply_xfrm,
    apply_fill_color,
    apply_fill_color_theme_aware,
    build_hex_to_scheme_map,
    apply_text_content,
    apply_font_size,
    apply_font_color,
    apply_font_family,
    apply_font_bold,
    apply_font_italic,
    apply_outline_width,
    apply_outline_color,
    apply_outline_dash,
    apply_opacity,
    apply_gradient_stops,
    apply_gradient_angle,
    apply_shadow_blur,
    apply_effect_shadow,
    apply_effect_glow,
    apply_effect_reflection,
    apply_effect_soft_edge,
    apply_adjustment_params,
    scale_custom_geometry,
    scale_3d_properties,
)
from .relationships import (
    generate_companions,
    generate_connectors,
    generate_fixed,
    build_content_map,
)


def generate_elements(
    spec: TemplateSpec,
    contract: GenerationContract,
    theme_map: Optional[Dict[str, str]] = None,
) -> Tuple[
    List[List[etree._Element]],  # stage element groups
    List[etree._Element],         # companion elements
    List[etree._Element],         # connector elements
    List[etree._Element],         # fixed elements
    List[str],                     # companion group ids
]:
    """Generate all slide elements from template + contract.

    This is the core generation loop:
    1. For each target stage: clone template, apply spatial transform,
       apply property progressions, apply contract content.
    2. For each companion: clone and position relative to anchor stage.
    3. For each connector: clone and position between adjacent stages.
    4. For each fixed element: clone and position relative to group bbox.

    Returns four lists of lxml elements ready for spTree assembly.
    """
    target_n = contract.stage_count

    # Build hex→scheme mapping from source data for theme-aware fills
    fill_prog = spec.progressions.get("fill_color")
    hex_to_scheme = build_hex_to_scheme_map(
        spec.stage_xml_blobs,
        fill_prog.source_values if fill_prog else [],
        spec.template_source_index,
        spec.source_stage_count,
    ) if fill_prog else {}

    # --- 1. Generate stage elements ---
    stage_groups = []
    stage_positions = []  # (center_x, center_y, width, height) per stage

    # Per-element progressions: each blob gets its own spatial progression
    # evaluated directly, rather than scaling from a reference stage.
    has_element_progs = (
        spec.element_progressions
        and len(spec.element_progressions) == len(spec.stage_xml_blobs)
    )

    # Fallback: reference stage geometry for scale_xfrm_relative
    if not has_element_progs:
        tsi = spec.template_source_index
        ref_cx = evaluate_progression(spec.position_x, tsi, spec.source_stage_count)
        ref_cy = evaluate_progression(spec.position_y, tsi, spec.source_stage_count)
        ref_w = evaluate_progression(spec.size_cx, tsi, spec.source_stage_count)
        ref_h = evaluate_progression(spec.size_cy, tsi, spec.source_stage_count)

    for i in range(target_n):
        # Select blobs: use the closest source stage's actual geometry
        # when per-source-stage blobs are available (Rule 9: preserve
        # actual geometry, not a scaled approximation of one template).
        blobs = _select_stage_blobs(spec, i, target_n)

        # Clone selected elements
        elements = clone_elements(blobs)
        if not elements:
            stage_groups.append([])
            stage_positions.append((0, 0, 0, 0))
            continue

        # Evaluate stage-level position (for companions, connectors, fixed)
        cx, cy, w, h, rot = evaluate_stage_position(spec, i, target_n)
        stage_positions.append((cx, cy, w, h))

        if has_element_progs:
            # Per-element positioning: each element gets its own learned
            # position and size, evaluated from its own progression.
            # Always apply — source blobs may have group-relative coords
            # that need converting to absolute slide-space. control_points
            # at source indices return exact absolute values.
            source_idx = _map_to_source_index(i, target_n, spec.source_stage_count)
            _apply_element_progressions(
                elements, spec.element_progressions, i, target_n,
                source_stage_index=source_idx)
        else:
            # Fallback: uniform scale from reference stage
            for el in elements:
                scale_xfrm_relative(
                    el,
                    ref_cx, ref_cy, ref_w, ref_h,
                    cx, cy, w, h,
                )

        # Apply property progressions
        _apply_stage_properties(elements, spec, contract, i, target_n, theme_map, hex_to_scheme)

        # Apply contract content overrides
        if i < len(contract.stages):
            _apply_stage_content(elements, contract.stages[i], spec, i, target_n, theme_map, hex_to_scheme)

        stage_groups.append(elements)

    # --- R17: Generate nested pattern elements ---
    # When a stage contains a nested infographic (e.g., a matrix inside
    # a timeline stage), generate the nested elements and append them
    # to the parent stage's element group.
    if spec.nested_templates:
        for parent_idx, nested_spec in spec.nested_templates.items():
            if parent_idx < len(stage_groups) and nested_spec.source_stage_count >= 2:
                # Build a minimal contract for the nested pattern
                nested_contract = GenerationContract(
                    stage_count=nested_spec.source_stage_count,
                    stages=[StageContent(index=j)
                            for j in range(nested_spec.source_stage_count)],
                )
                nested_groups, nested_comp, nested_conn, nested_fixed, _ = generate_elements(
                    nested_spec, nested_contract, theme_map=theme_map)
                # Flatten nested elements into the parent stage group
                for ng in nested_groups:
                    stage_groups[parent_idx].extend(ng)
                stage_groups[parent_idx].extend(nested_comp)
                stage_groups[parent_idx].extend(nested_conn)
                stage_groups[parent_idx].extend(nested_fixed)

    # --- 2. Generate companion elements (via relationships module) ---
    companion_elements, companion_group_ids = generate_companions(
        spec, contract, stage_positions, theme_map=theme_map,
        hex_to_scheme=hex_to_scheme)

    # --- 3. Generate connector elements (via relationships module) ---
    connector_elements = generate_connectors(
        spec, contract, stage_positions)

    # --- 4. Generate fixed elements (via relationships module) ---
    group_bbox = compute_group_bbox(stage_positions)
    fixed_elements = generate_fixed(
        spec, contract, group_bbox)

    return stage_groups, companion_elements, connector_elements, fixed_elements, companion_group_ids


# ---------------------------------------------------------------------------
#  Source stage blob selection
# ---------------------------------------------------------------------------

def _map_to_source_index(target_index: int, target_n: int, source_n: int) -> int:
    """Map a target stage index to the closest source stage index.

    Uses the same continuous mapping as control_points interpolation:
    t = target_index * (source_n - 1) / (target_n - 1), then round.
    For roundtrip (target_n == source_n), returns target_index exactly.
    """
    if target_n <= 1 or source_n <= 1:
        return 0
    t = target_index * (source_n - 1) / (target_n - 1)
    return max(0, min(source_n - 1, round(t)))


def _select_stage_blobs(
    spec: TemplateSpec,
    target_index: int,
    target_n: int,
) -> List[str]:
    """Select the XML blobs to clone for a given target stage.

    When per-source-stage blobs are available, picks the closest source
    stage's blobs — this preserves actual custom geometry (Rule 9).
    Falls back to the single template blobs for backward compatibility.
    """
    if spec.source_stage_blobs:
        src_idx = _map_to_source_index(
            target_index, target_n, len(spec.source_stage_blobs))
        blobs = spec.source_stage_blobs[src_idx]
        if blobs:
            return blobs
    return spec.stage_xml_blobs


# ---------------------------------------------------------------------------
#  Per-element spatial progression application
# ---------------------------------------------------------------------------

def _apply_element_progressions(
    elements: List[etree._Element],
    element_progressions: List[Dict],
    stage_index: int,
    total_stages: int,
    source_stage_index: Optional[int] = None,
) -> None:
    """Position each element using its own learned spatial progression.

    Each element has independent progressions for (x, y, cx, cy) fitted
    from its actual values across all source stages. This replaces
    scale_xfrm_relative with direct evaluation — no reference stage,
    no derived scaling, no information loss.

    When source_stage_blobs provides blobs from the correct source stage,
    the custom geometry is already correct — scaling is only needed for
    the position/size delta between the source stage and the target.
    """
    from .xml_ops import get_xfrm_values

    for j, el in enumerate(elements):
        if j >= len(element_progressions):
            break

        progs = element_progressions[j]
        if not progs:
            continue

        # Evaluate this element's own position and size
        new_x = evaluate_progression(progs['position_x'], stage_index, total_stages)
        new_y = evaluate_progression(progs['position_y'], stage_index, total_stages)
        new_cx = evaluate_progression(progs['size_cx'], stage_index, total_stages)
        new_cy = evaluate_progression(progs['size_cy'], stage_index, total_stages)

        if any(v is None for v in (new_x, new_y, new_cx, new_cy)):
            continue

        new_x = int(new_x)
        new_y = int(new_y)
        new_cx = max(1, int(new_cx))
        new_cy = max(1, int(new_cy))

        # Evaluate rotation from progression if available (absolute rotation
        # from detection, composed through any group transforms). Falls back
        # to the blob's own rotation if no rotation progression exists.
        # Values are in degrees (same as apply_xfrm expects).
        rot_prog = progs.get('rotation')
        if rot_prog is not None:
            new_rot_raw = evaluate_progression(rot_prog, stage_index, total_stages)
            new_rot = float(new_rot_raw) if new_rot_raw is not None else None
        else:
            new_rot = None

        # Read original values from the cloned blob for custom geometry scaling
        orig = get_xfrm_values(el)
        if orig is not None:
            orig_x, orig_y, orig_cx, orig_cy, orig_rot = orig
            # Use absolute rotation from progression, or blob rotation as fallback
            rot_to_apply = new_rot if new_rot is not None else orig_rot
            # Scale custom geometry proportionally (Rule 8) only if the
            # blob's bounding box differs from the target. When using
            # source_stage_blobs, the blob is from the closest source
            # stage so scaling is minimal or zero for roundtrip.
            if orig_cx > 0 and orig_cy > 0:
                sx = new_cx / orig_cx
                sy = new_cy / orig_cy
                if abs(sx - 1.0) > 0.001 or abs(sy - 1.0) > 0.001:
                    scale_custom_geometry(el, sx, sy)
                    # R15: Scale 3D properties proportionally
                    scale_3d_properties(el, sx, sy)
            apply_xfrm(el, new_x, new_y, new_cx, new_cy, rot_to_apply)
        else:
            rot_to_apply = new_rot if new_rot is not None else None
            apply_xfrm(el, new_x, new_y, new_cx, new_cy, rot_to_apply)


# ---------------------------------------------------------------------------
#  Stage property and content application
# ---------------------------------------------------------------------------

def _apply_stage_properties(
    elements: List[etree._Element],
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_index: int,
    total_stages: int,
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> None:
    """Apply property progressions and contract overrides to stage elements."""
    # Property overrides from contract take precedence
    overrides = contract.property_overrides

    # R8: Skip element_rotation when per-element rotation progressions exist.
    # Per-element progressions (in _apply_element_progressions) already handle
    # rotation individually. Applying element_rotation here too would double-
    # rotate the elements.
    has_per_el_rotation = (
        spec.element_progressions and
        any(ep.get('rotation') for ep in spec.element_progressions)
    )

    # Fill color — use accent sequence when available to avoid interpolation
    # artifacts (duplicate colors when expanding past source stage count)
    color = _resolve_accent_color(hex_to_scheme, stage_index, theme_map)
    if color is None:
        color = _resolve_property(
            "fill_color", spec, contract, stage_index, total_stages)
    if color is not None:
        for el in elements:
            if theme_map:
                apply_fill_color_theme_aware(
                    el, str(color), theme_map, hex_to_scheme)
            else:
                apply_fill_color(el, str(color))

    # Font size
    font_size = _resolve_property(
        "font_size_pt", spec, contract, stage_index, total_stages)
    if font_size is not None:
        for el in elements:
            apply_font_size(el, float(font_size))

    # Font color
    font_color = _resolve_property(
        "font_color", spec, contract, stage_index, total_stages)
    if font_color is not None:
        for el in elements:
            apply_font_color(el, str(font_color))

    # R8: Element rotation — only apply stage-level rotation when
    # per-element rotation progressions don't exist
    if not has_per_el_rotation:
        elem_rot = _resolve_property(
            "element_rotation", spec, contract, stage_index, total_stages)
        if elem_rot is not None:
            for el in elements:
                xfrm = el.find('.//' + '{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm')
                if xfrm is not None:
                    xfrm.set('rot', str(int(float(elem_rot) * 60000)))

    # --- Orphaned progressions: only apply when scaling (Rule 9 safety) ---
    if total_stages != spec.source_stage_count:
        # Font family
        font_family = _resolve_property("font_family", spec, contract, stage_index, total_stages)
        if font_family is not None:
            for el in elements:
                apply_font_family(el, str(font_family))

        # Font bold
        font_bold = _resolve_property("font_bold", spec, contract, stage_index, total_stages)
        if font_bold is not None:
            for el in elements:
                apply_font_bold(el, bool(font_bold))

        # Font italic
        font_italic = _resolve_property("font_italic", spec, contract, stage_index, total_stages)
        if font_italic is not None:
            for el in elements:
                apply_font_italic(el, bool(font_italic))

        # Outline properties
        for prop, fn in [("outline_width", apply_outline_width),
                         ("outline_color", apply_outline_color),
                         ("outline_dash", apply_outline_dash)]:
            val = _resolve_property(prop, spec, contract, stage_index, total_stages)
            if val is not None:
                for el in elements:
                    fn(el, val)

        # Opacity
        opacity = _resolve_property("opacity", spec, contract, stage_index, total_stages)
        if opacity is not None:
            for el in elements:
                apply_opacity(el, float(opacity))

        # Gradient stops
        grad_stops = _resolve_property("gradient_stops", spec, contract, stage_index, total_stages)
        if grad_stops is not None:
            for el in elements:
                apply_gradient_stops(el, grad_stops)

        # Gradient angle
        grad_angle = _resolve_property("gradient_angle", spec, contract, stage_index, total_stages)
        if grad_angle is not None:
            for el in elements:
                apply_gradient_angle(el, float(grad_angle))

        # Shadow blur (standalone blurRad progression)
        shadow_blur = _resolve_property("shadow_blur", spec, contract, stage_index, total_stages)
        if shadow_blur is not None:
            for el in elements:
                apply_shadow_blur(el, int(shadow_blur))

        # Effects
        for prop, fn in [("effect_shadow", apply_effect_shadow),
                         ("effect_glow", apply_effect_glow),
                         ("effect_reflection", apply_effect_reflection),
                         ("effect_softEdge", apply_effect_soft_edge)]:
            val = _resolve_property(prop, spec, contract, stage_index, total_stages)
            if val is not None:
                for el in elements:
                    fn(el, val)

        # Adjustment params
        adj = _resolve_property("adjustment_params", spec, contract, stage_index, total_stages)
        if adj is not None:
            for el in elements:
                apply_adjustment_params(el, adj)


def _element_has_text(element: etree._Element) -> bool:
    """Check if an element has non-empty text content."""
    from .xml_ops import _find_text_body
    txBody = _find_text_body(element)
    if txBody is None:
        return False
    ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    for t in txBody.iter('{' + ns_a + '}t'):
        if t.text and t.text.strip():
            return True
    return False


def _apply_stage_content(
    elements: List[etree._Element],
    content: StageContent,
    spec: TemplateSpec,
    stage_index: int,
    total_stages: int,
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> None:
    """Apply content from the generation contract to stage elements.

    Finds the element most likely to contain the label text and updates it.
    """
    if content.label is not None:
        for el in elements:
            # Rule 9: Only apply text to elements that already have text.
            # Elements with no text body or empty text runs are body shapes
            # (not label carriers). Labels route through companion system.
            if _element_has_text(el):
                apply_text_content(el, content.label)
                break

    # Color override from contract
    if content.color_override is not None:
        for el in elements:
            if theme_map:
                apply_fill_color_theme_aware(
                    el, content.color_override, theme_map, hex_to_scheme)
            else:
                apply_fill_color(el, content.color_override)


def _resolve_accent_color(
    hex_to_scheme: Optional[Dict[str, str]],
    stage_index: int,
    theme_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Compute the correct hex color for a stage from the accent sequence.

    When source fills follow an accent1→accent2→... pattern, this function
    derives the accent number for any stage index and returns the hex value
    that will be recognized by hex_to_scheme (or theme_map for stages
    beyond the source count).

    Returns None if hex_to_scheme doesn't contain a clear accent sequence.
    """
    if not hex_to_scheme:
        return None

    # Build reverse map: accent_name → hex
    scheme_to_hex: Dict[str, str] = {}
    accent_nums: List[int] = []
    for hex_val, scheme_name in hex_to_scheme.items():
        scheme_to_hex[scheme_name] = hex_val
        digits = ''.join(c for c in scheme_name if c.isdigit())
        if digits and 'accent' in scheme_name:
            accent_nums.append(int(digits))

    if not accent_nums:
        return None

    # Derive the base: the lowest accent number maps to stage 0
    base_num = min(accent_nums)
    target_accent = f"accent{base_num + stage_index}"

    # If this accent exists in the source data, return its hex
    if target_accent in scheme_to_hex:
        return scheme_to_hex[target_accent]

    # For stages beyond source count, use theme_map to get the hex
    # for the target accent. This hex won't be in hex_to_scheme, but
    # apply_fill_color_theme_aware will fall back to the theme reverse
    # lookup to find the scheme ref.
    if theme_map and target_accent in theme_map:
        return theme_map[target_accent]

    return None


def _resolve_property(
    prop_name: str,
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_index: int,
    total_stages: int,
) -> Any:
    """Resolve a property value: contract override > progression > None."""
    # Check contract overrides first
    override = contract.property_overrides.get(prop_name)
    if override is not None:
        if isinstance(override, list):
            # Per-stage override list
            if stage_index < len(override):
                return override[stage_index]
        else:
            # Uniform override
            return override

    # Fall back to learned progression
    return evaluate_property(spec, prop_name, stage_index, total_stages)


    # Note: Companion, connector, and fixed generation moved to
    # relationships.py for richer content mapping and multi-instance
    # companion support (Sprint 2).
