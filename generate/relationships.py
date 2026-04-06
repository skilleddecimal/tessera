"""Relationship handling — smarter companion, connector, and fixed generation.

Sprint 2: Richer content mapping and multi-instance companion support.
Uses VariableProperty metadata from the learn phase to route content
from the GenerationContract to the correct elements.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from learn.types import (
    CompanionSpec, ConnectorSpec, FixedSpec, TemplateSpec, VariableProperty,
)
from learn.property_fitter import evaluate_progression

from .contract import GenerationContract, StageContent
from .xml_ops import (
    clone_single,
    apply_xfrm,
    apply_xfrm_centered,
    apply_fill_color,
    apply_fill_color_theme_aware,
    apply_text_content,
    apply_font_size,
    apply_font_color,
    _find_text_body,
    _ns,
)
from .spatial import (
    compute_companion_position,
    compute_connector_endpoints,
    compute_fixed_position,
)


# ---------------------------------------------------------------------------
#  Accent color helper
# ---------------------------------------------------------------------------

def _resolve_accent_color(
    hex_to_scheme: Optional[Dict[str, str]],
    stage_index: int,
    theme_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Compute the correct hex for a stage from the accent sequence.

    See engine._resolve_accent_color for full docstring. This is a
    local copy to avoid circular imports.
    """
    if not hex_to_scheme:
        return None

    scheme_to_hex: Dict[str, str] = {}
    accent_nums: List[int] = []
    for hex_val, scheme_name in hex_to_scheme.items():
        scheme_to_hex[scheme_name] = hex_val
        digits = ''.join(c for c in scheme_name if c.isdigit())
        if digits and 'accent' in scheme_name:
            accent_nums.append(int(digits))

    if not accent_nums:
        return None

    base_num = min(accent_nums)
    target_accent = f"accent{base_num + stage_index}"

    if target_accent in scheme_to_hex:
        return scheme_to_hex[target_accent]

    if theme_map and target_accent in theme_map:
        return theme_map[target_accent]

    return None


# ---------------------------------------------------------------------------
#  Companion generation
# ---------------------------------------------------------------------------

def generate_companions(
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_positions: List[Tuple[float, float, float, float]],
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> List[etree._Element]:
    """Generate all companion elements for all stages.

    Handles two companion types:
    - per_stage=True: one companion per stage, positioned by offset or
      absolute progression
    - per_stage=False: single-instance companion at a fixed anchor

    For per_stage companions with abs_position progressions (from
    multi-instance learning), evaluates those progressions directly
    instead of using offset-based positioning.
    """
    target_n = contract.stage_count
    elements = []

    for comp_spec in spec.companions:
        if comp_spec.per_stage:
            for i in range(target_n):
                el = _generate_one_companion(
                    comp_spec, spec, contract, i, target_n, stage_positions,
                    theme_map=theme_map, hex_to_scheme=hex_to_scheme)
                if el is not None:
                    elements.append(el)
        else:
            anchor = min(comp_spec.anchor_stage, target_n - 1)
            el = _generate_one_companion(
                comp_spec, spec, contract, anchor, target_n, stage_positions,
                theme_map=theme_map, hex_to_scheme=hex_to_scheme)
            if el is not None:
                elements.append(el)

    return elements


def _generate_one_companion(
    comp_spec: CompanionSpec,
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_index: int,
    total_stages: int,
    stage_positions: List[Tuple[float, float, float, float]],
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> Optional[etree._Element]:
    """Generate a single companion element."""
    el = clone_single(comp_spec.xml_blob)
    if el is None:
        return None

    if stage_index >= len(stage_positions):
        return None

    s_cx, s_cy, s_w, s_h = stage_positions[stage_index]

    # --- Determine position ---
    # Prefer absolute position progressions if available (from multi-instance learn)
    abs_x_prog = comp_spec.progressions.get("abs_position_x")
    abs_y_prog = comp_spec.progressions.get("abs_position_y")

    if abs_x_prog and abs_y_prog:
        # Use learned absolute position progressions
        comp_cx = evaluate_progression(abs_x_prog, stage_index, total_stages)
        comp_cy = evaluate_progression(abs_y_prog, stage_index, total_stages)

        # Evaluate width/height progressions if available
        w_prog = comp_spec.progressions.get("abs_width")
        h_prog = comp_spec.progressions.get("abs_height")
        comp_w = (evaluate_progression(w_prog, stage_index, total_stages)
                  if w_prog else comp_spec.width)
        comp_h = (evaluate_progression(h_prog, stage_index, total_stages)
                  if h_prog else comp_spec.height)

        comp_w = int(comp_w) if comp_w else comp_spec.width or 500000
        comp_h = int(comp_h) if comp_h else comp_spec.height or 500000

        x = int(comp_cx - comp_w / 2) if comp_cx else 0
        y = int(comp_cy - comp_h / 2) if comp_cy else 0
    else:
        # Fall back to offset-based positioning
        comp_w = comp_spec.width if comp_spec.width > 0 else 500000
        comp_h = comp_spec.height if comp_spec.height > 0 else 500000

        x, y = compute_companion_position(
            s_cx, s_cy, s_w, s_h,
            comp_spec.offset_x, comp_spec.offset_y,
            comp_w, comp_h,
        )

    apply_xfrm(el, x, y, comp_w, comp_h)

    # --- Apply property progressions ---
    _apply_companion_progressions(el, comp_spec, stage_index, total_stages, theme_map, hex_to_scheme)

    # --- Apply content from contract ---
    _apply_companion_content(el, comp_spec, contract, stage_index, total_stages)

    return el


def _apply_companion_progressions(
    el: etree._Element,
    comp_spec: CompanionSpec,
    stage_index: int,
    total_stages: int,
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> None:
    """Apply all non-positional property progressions to a companion."""
    for prop_name, prog in comp_spec.progressions.items():
        # Skip positional progressions (handled above)
        if prop_name.startswith("abs_position") or prop_name.startswith("abs_width") or prop_name.startswith("abs_height"):
            continue

        val = evaluate_progression(prog, stage_index, total_stages)
        if val is None:
            continue

        if prop_name == "fill_color":
            # Use accent sequence when available to avoid interpolation
            # artifacts (duplicate colors when expanding past source count)
            accent_hex = _resolve_accent_color(hex_to_scheme, stage_index, theme_map)
            color = accent_hex if accent_hex is not None else str(val)
            if theme_map:
                apply_fill_color_theme_aware(el, color, theme_map, hex_to_scheme)
            else:
                apply_fill_color(el, color)
        elif prop_name == "font_size_pt":
            try:
                apply_font_size(el, float(val))
            except (ValueError, TypeError):
                pass
        elif prop_name == "font_color":
            apply_font_color(el, str(val))
        elif prop_name == "text_content":
            apply_text_content(el, str(val))


def _apply_companion_content(
    el: etree._Element,
    comp_spec: CompanionSpec,
    contract: GenerationContract,
    stage_index: int,
    total_stages: int,
) -> None:
    """Apply content overrides from the generation contract.

    Uses purpose-based matching to route contract content to the right
    companion. For example, a companion with purpose "description" gets
    the stage description from the contract.
    """
    purpose = comp_spec.purpose.lower()

    # Check companion_overrides by purpose
    if comp_spec.purpose in contract.companion_overrides:
        override = contract.companion_overrides[comp_spec.purpose]
        if override is not None:
            apply_text_content(el, override)
            return

    # Map stage-level content to companions by purpose
    if stage_index < len(contract.stages):
        stage_content = contract.stages[stage_index]

        if "description" in purpose and stage_content.description is not None:
            apply_text_content(el, stage_content.description)
        elif ("label" in purpose or "title" in purpose or
              "identifier" in purpose) and stage_content.label is not None:
            apply_text_content(el, stage_content.label)


# ---------------------------------------------------------------------------
#  Connector generation
# ---------------------------------------------------------------------------

def generate_connectors(
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_positions: List[Tuple[float, float, float, float]],
) -> List[etree._Element]:
    """Generate connector elements for each stage.

    Each learned connector is generated once per target stage. The
    connector blob's embedded position is its position for a specific
    source stage. For each target stage, the connector is cloned and
    its Y-position is shifted to match the target stage's center_y.

    Connector positions (especially x and cx) depend on complex geometry
    relationships (e.g., pyramid edge to companion column) that cannot
    be derived from stage bounding boxes alone. X-position is preserved
    from the source blob; only Y is adjusted per stage.
    """
    target_n = contract.stage_count
    elements = []

    if not spec.connectors:
        return elements

    src_n = spec.source_stage_count

    # Compute source stage center_y values to find each connector's
    # matching source stage
    from learn.property_fitter import evaluate_progression
    source_stage_cys = [
        evaluate_progression(spec.position_y, i, src_n)
        for i in range(src_n)
    ]

    for conn_spec in spec.connectors:
        # Find which source stage this connector belongs to by
        # matching its embedded y-position to source stage center_y
        from .xml_ops import get_xfrm_values
        probe = clone_single(conn_spec.xml_blob)
        if probe is None:
            continue
        blob_vals = get_xfrm_values(probe)
        if blob_vals is None:
            continue

        blob_x, blob_y, blob_cx, blob_cy, blob_rot = blob_vals
        blob_center_y = blob_y + blob_cy / 2

        # Find closest source stage by center_y
        best_src = 0
        best_dist = abs(blob_center_y - source_stage_cys[0])
        for si in range(1, src_n):
            dist = abs(blob_center_y - source_stage_cys[si])
            if dist < best_dist:
                best_dist = dist
                best_src = si

        src_cy = source_stage_cys[best_src]

        # Determine how many instances to generate.
        # source_instance_count tells us whether connectors are per-pair
        # (N-1 for N stages) or per-stage (N for N stages).
        if conn_spec.source_instance_count > 0:
            # Scale proportionally from source count
            src_count = conn_spec.source_instance_count
            if src_count == src_n - 1:
                # Pair connectors: scale to target_n - 1
                n_instances = max(0, target_n - 1)
            elif src_count == src_n:
                # Per-stage connectors: scale to target_n
                n_instances = target_n
            else:
                # Ambiguous: use source ratio
                ratio = src_count / max(src_n, 1)
                n_instances = max(1, round(target_n * ratio))
        else:
            # Legacy: default to per-stage
            n_instances = target_n

        for i in range(n_instances):
            if i >= len(stage_positions):
                break

            # Use per-instance blob when available (each instance has
            # its own exact position/size from the source).
            if conn_spec.per_instance_blobs:
                if target_n == src_n and i < len(conn_spec.per_instance_blobs):
                    # Roundtrip: use exact blob for this instance
                    el = clone_single(conn_spec.per_instance_blobs[i])
                    if el is not None:
                        elements.append(el)
                else:
                    # Scaling: use closest source instance's blob
                    from .engine import _map_to_source_index
                    src_idx = _map_to_source_index(
                        i, n_instances, len(conn_spec.per_instance_blobs))
                    el = clone_single(conn_spec.per_instance_blobs[src_idx])
                    if el is not None:
                        _, tgt_cy, _, _ = stage_positions[i]
                        # Get source blob's y for delta computation
                        from .xml_ops import get_xfrm_values
                        src_vals = get_xfrm_values(el)
                        if src_vals:
                            src_blob_cy = evaluate_progression(
                                spec.position_y, src_idx, src_n)
                            _yshift_connector_element(
                                el, src_vals[1], src_blob_cy, tgt_cy)
                        elements.append(el)
            elif target_n == src_n:
                # Legacy: single blob, roundtrip
                el = clone_single(conn_spec.xml_blob)
                if el is not None:
                    if i != best_src:
                        _, tgt_cy, _, _ = stage_positions[i]
                        _yshift_connector_element(
                            el, blob_y, src_cy, tgt_cy)
                    elements.append(el)
            else:
                # Legacy: single blob, scaling
                _, tgt_cy, _, _ = stage_positions[i]
                el = _generate_one_connector_yshift(
                    conn_spec, blob_y, src_cy, tgt_cy)
                if el is not None:
                    elements.append(el)

    return elements


def _yshift_connector_element(
    el: etree._Element,
    blob_y: int,
    src_stage_cy: float,
    tgt_stage_cy: float,
) -> None:
    """Shift a connector element's Y-position in-place."""
    from .xml_ops import get_xfrm_values, apply_xfrm

    vals = get_xfrm_values(el)
    if vals is None:
        return

    el_x, el_y, el_cx, el_cy, el_rot = vals
    delta_y = int(tgt_stage_cy - src_stage_cy)
    apply_xfrm(el, el_x, el_y + delta_y, el_cx, el_cy, el_rot)


def _generate_one_connector_yshift(
    conn_spec: ConnectorSpec,
    blob_y: int,
    src_stage_cy: float,
    tgt_stage_cy: float,
) -> Optional[etree._Element]:
    """Generate a single connector by shifting its Y-position.

    Preserves the connector's X-position and width from the source blob
    (which encodes complex geometry relationships like pyramid-edge to
    companion-column distance). Only adjusts Y to match the target
    stage's vertical position.
    """
    el = clone_single(conn_spec.xml_blob)
    if el is None:
        return None

    _yshift_connector_element(el, blob_y, src_stage_cy, tgt_stage_cy)
    return el


# ---------------------------------------------------------------------------
#  Fixed element generation
# ---------------------------------------------------------------------------

def generate_fixed(
    spec: TemplateSpec,
    contract: GenerationContract,
    group_bbox: Tuple[float, float, float, float],
) -> List[etree._Element]:
    """Generate all fixed elements positioned relative to stage group bbox.

    Fixed elements maintain their position relative to the stage group,
    so when the group expands/contracts (more/fewer stages), fixed
    elements adjust accordingly.
    """
    elements = []
    is_rt = (contract.stage_count == spec.source_stage_count)

    for fixed_spec in spec.fixed:
        el = _generate_one_fixed(fixed_spec, contract, group_bbox,
                                  spec.source_stage_count,
                                  is_roundtrip=is_rt)
        if el is not None:
            elements.append(el)

    return elements


def _generate_one_fixed(
    fixed_spec: FixedSpec,
    contract: GenerationContract,
    group_bbox: Tuple[float, float, float, float],
    source_stage_count: int = 0,
    is_roundtrip: bool = False,
) -> Optional[etree._Element]:
    """Generate a single fixed element."""
    el = clone_single(fixed_spec.xml_blob)
    if el is None:
        return None

    # Roundtrip: preserve source position exactly (Rule 9).
    # The XML blob already has correct xfrm from the source slide.
    if not is_roundtrip:
        w = fixed_spec.width if fixed_spec.width > 0 else 500000
        h = fixed_spec.height if fixed_spec.height > 0 else 500000

        x, y = compute_fixed_position(
            fixed_spec.rel_x, fixed_spec.rel_y,
            fixed_spec.abs_offset_x, fixed_spec.abs_offset_y,
            group_bbox, w, h,
        )

        apply_xfrm(el, x, y, w, h)

    # Apply content overrides
    applied = _apply_fixed_content(el, fixed_spec, contract)

    # Auto-update stage count in text when no explicit override was applied
    if not applied and source_stage_count > 0:
        _auto_update_count_in_text(el, source_stage_count, contract.stage_count)

    return el


def _apply_fixed_content(
    el: etree._Element,
    fixed_spec: FixedSpec,
    contract: GenerationContract,
) -> bool:
    """Apply content overrides to a fixed element.

    Maps fixed element purpose to contract companion_overrides:
    - "title" purpose -> companion_overrides["title"]
    - "subtitle" purpose -> companion_overrides["subtitle"]

    Returns True if an explicit override was applied.
    """
    purpose = fixed_spec.purpose.lower()

    # Direct purpose match in companion_overrides
    if fixed_spec.purpose in contract.companion_overrides:
        override = contract.companion_overrides[fixed_spec.purpose]
        if override is not None:
            apply_text_content(el, override)
            return True

    # Fuzzy match by purpose keywords
    for key, value in contract.companion_overrides.items():
        if value is None:
            continue
        key_lower = key.lower()
        if ("title" in key_lower and "title" in purpose and
                "sub" not in purpose and "sub" not in key_lower):
            apply_text_content(el, value)
            return True
        if ("subtitle" in key_lower and "subtitle" in purpose):
            apply_text_content(el, value)
            return True

    return False


# ---------------------------------------------------------------------------
#  Stage-count text auto-update
# ---------------------------------------------------------------------------

def _auto_update_count_in_text(
    el: etree._Element,
    source_count: int,
    target_count: int,
) -> None:
    """Replace the source stage count digit with target count in element text.

    Only replaces standalone number occurrences (e.g., "5 Levels" -> "6 Levels").
    Uses word-boundary matching to avoid corrupting other numbers.
    Derived from the slide's own data per Rule 12.
    """
    if source_count == target_count:
        return

    import re

    txBody = _find_text_body(el)
    if txBody is None:
        return

    ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    pattern = re.compile(r'\b' + str(source_count) + r'\b')

    for t in txBody.iter('{' + ns_a + '}t'):
        if t.text and pattern.search(t.text):
            t.text = pattern.sub(str(target_count), t.text)


# ---------------------------------------------------------------------------
#  Content routing — map contract content to the right elements
# ---------------------------------------------------------------------------

def build_content_map(
    spec: TemplateSpec,
    contract: GenerationContract,
) -> Dict[str, List[Dict[str, Any]]]:
    """Build a map of what content goes where.

    Uses VariableProperty metadata from the learn phase to understand
    which elements hold labels, descriptions, icons, etc. Returns a
    per-stage map that the engine uses to route content.

    Returns:
        {"stage_labels": [{stage_index, element_role, ...}],
         "stage_descriptions": [...], "title": [...], ...}
    """
    content_map: Dict[str, List[Dict[str, Any]]] = {
        "stage_labels": [],
        "stage_descriptions": [],
        "stage_colors": [],
        "icons": [],
        "titles": [],
        "subtitles": [],
    }

    for var in spec.variables:
        entry = {
            "element_index": var.element_index,
            "property_path": var.property_path,
            "current_value": var.current_value,
            "stage_index": var.stage_index,
        }

        if var.element_role == "stage_label":
            content_map["stage_labels"].append(entry)
        elif var.element_role == "stage_description":
            content_map["stage_descriptions"].append(entry)
        elif var.element_role == "stage_color":
            content_map["stage_colors"].append(entry)
        elif var.element_role == "icon":
            content_map["icons"].append(entry)
        elif var.element_role == "title":
            content_map["titles"].append(entry)
        elif var.element_role == "subtitle":
            content_map["subtitles"].append(entry)

    return content_map
