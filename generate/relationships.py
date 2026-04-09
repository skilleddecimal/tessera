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
    apply_font_family,
    apply_font_bold,
    apply_font_italic,
    apply_outline_width,
    apply_outline_color,
    apply_outline_dash,
    apply_adjustment_params,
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


def _apply_scheme_color(el: etree._Element, scheme_name: str) -> None:
    """Replace all schemeClr val attributes in element with the target scheme name.

    This handles elements whose fill is defined by a scheme color reference
    (e.g., accent1, accent2) rather than a literal hex color.  When scaling
    to N+/N-, the scheme name must be updated to the correct accent index.
    """
    nsmap = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
    for scheme_el in el.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}schemeClr'):
        old_val = scheme_el.get('val', '')
        # Only replace accent colors — don't touch bg1, tx1, dk1, lt1, etc.
        if old_val.startswith('accent'):
            scheme_el.set('val', scheme_name)


# ---------------------------------------------------------------------------
#  Companion generation
# ---------------------------------------------------------------------------

def generate_companions(
    spec: TemplateSpec,
    contract: GenerationContract,
    stage_positions: List[Tuple[float, float, float, float]],
    theme_map: Optional[Dict[str, str]] = None,
    hex_to_scheme: Optional[Dict[str, str]] = None,
) -> Tuple[List[etree._Element], List[str]]:
    """Generate all companion elements for all stages.

    Handles two companion types:
    - per_stage=True: one companion per stage, positioned by offset or
      absolute progression
    - per_stage=False: single-instance companion at a fixed anchor

    For per_stage companions with abs_position progressions (from
    multi-instance learning), evaluates those progressions directly
    instead of using offset-based positioning.

    Returns:
        (elements, group_ids) where group_ids is a parallel list of
        container group identifiers. Non-empty group_id means the
        companion should be wrapped into a grpSp with others sharing
        the same id.
    """
    target_n = contract.stage_count
    elements = []
    group_ids: List[str] = []

    for comp_spec in spec.companions:
        gid = comp_spec.group_id or ""
        if comp_spec.per_stage:
            for i in range(target_n):
                # R6: Presence rule filtering
                if not _should_generate_companion(comp_spec, i, target_n):
                    continue
                el = _generate_one_companion(
                    comp_spec, spec, contract, i, target_n, stage_positions,
                    theme_map=theme_map, hex_to_scheme=hex_to_scheme)
                if el is not None:
                    elements.append(el)
                    group_ids.append(gid)
        else:
            anchor = min(comp_spec.anchor_stage, target_n - 1)
            el = _generate_one_companion(
                comp_spec, spec, contract, anchor, target_n, stage_positions,
                theme_map=theme_map, hex_to_scheme=hex_to_scheme)
            if el is not None:
                elements.append(el)
                group_ids.append(gid)

    return elements, group_ids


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
    # Select per-instance blob when available, falling back to representative.
    # Maps target stage index to source instance via modular indexing:
    # stages within source range use the matching blob directly; beyond
    # source range, wrap around to reuse source instances cyclically.
    blob = comp_spec.xml_blob
    if comp_spec.per_instance_blobs:
        n_src = len(comp_spec.per_instance_blobs)
        src_idx = stage_index % n_src
        blob = comp_spec.per_instance_blobs[src_idx]

    el = clone_single(blob)
    if el is None:
        return None

    if stage_index >= len(stage_positions):
        return None

    s_cx, s_cy, s_w, s_h = stage_positions[stage_index]

    # --- Determine position ---
    off_x_prog = comp_spec.progressions.get("offset_from_stage_x")
    off_y_prog = comp_spec.progressions.get("offset_from_stage_y")
    abs_x_prog = comp_spec.progressions.get("abs_position_x")
    abs_y_prog = comp_spec.progressions.get("abs_position_y")

    # Strategy A: Source-relative positioning for per-instance companions.
    # When we have per_instance_blobs, each target stage maps to a source
    # instance (cyclic). We take that source instance's offset-from-stage
    # and apply it to the target stage center. This preserves each
    # instance's unique spatial relationship (e.g., icon L/R alternation)
    # without interpolation artifacts.
    n_src_blobs = len(comp_spec.per_instance_blobs)
    use_source_relative = (
        n_src_blobs >= 2
        and off_x_prog and off_y_prog
        and off_x_prog.source_values
        and off_y_prog.source_values
        and total_stages != n_src_blobs
    )

    if use_source_relative:
        src_idx = stage_index % n_src_blobs
        # Pick this source instance's offset directly from source_values
        off_src_x = off_x_prog.source_values[src_idx % len(off_x_prog.source_values)]
        off_src_y = off_y_prog.source_values[src_idx % len(off_y_prog.source_values)]
        comp_cx = s_cx + float(off_src_x)
        comp_cy = s_cy + float(off_src_y)

        comp_w = int(comp_spec.width) if comp_spec.width > 0 else 500000
        comp_h = int(comp_spec.height) if comp_spec.height > 0 else 500000

        x = int(comp_cx - comp_w / 2)
        y = int(comp_cy - comp_h / 2)

    # Strategy B: Per-axis resolution for individual companions.
    # - If abs_position is constant (same screen X/Y for all stages),
    #   the companion sits at a fixed screen position — use it directly.
    # - Otherwise for scaling, prefer offset-from-stage (Rule 6: relative
    #   offsets survive scaling) over abs_position (which extrapolates poorly).
    else:
        # Detect constant absolute position (companion at fixed screen coord)
        abs_x_const = (abs_x_prog and abs_x_prog.fit_type == "constant")
        abs_y_const = (abs_y_prog and abs_y_prog.fit_type == "constant")

        is_scaling = (off_x_prog and off_y_prog
                      and total_stages != len(off_x_prog.source_values))

        if is_scaling and not (abs_x_const and abs_y_const):
            # Scaling: use offset-from-stage for axes that aren't constant-abs
            if abs_x_const:
                comp_cx = evaluate_progression(abs_x_prog, stage_index, total_stages)
            else:
                off_x = evaluate_progression(off_x_prog, stage_index, total_stages)
                comp_cx = s_cx + float(off_x) if off_x is not None else s_cx

            if abs_y_const:
                comp_cy = evaluate_progression(abs_y_prog, stage_index, total_stages)
            else:
                off_y = evaluate_progression(off_y_prog, stage_index, total_stages)
                comp_cy = s_cy + float(off_y) if off_y is not None else s_cy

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
        elif abs_x_prog and abs_y_prog:
            # Roundtrip or no offsets: use absolute position progressions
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

    # R3: Size policy enforcement — clamp to min/max
    comp_w, comp_h = _enforce_size_policy(comp_spec, comp_w, comp_h)

    apply_xfrm(el, x, y, comp_w, comp_h, comp_spec.rotation if comp_spec.rotation else None)

    # --- Apply property progressions ---
    _apply_companion_progressions(el, comp_spec, stage_index, total_stages, theme_map, hex_to_scheme)

    # R7: Generate text content for new stages based on text_type
    _apply_text_sequence(el, comp_spec, stage_index, total_stages)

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
        elif prop_name == "scheme_color":
            # Replace schemeClr val attributes in the companion XML
            scheme_name = str(val)
            if scheme_name:
                _apply_scheme_color(el, scheme_name)
        elif prop_name == "font_size_pt":
            try:
                apply_font_size(el, float(val))
            except (ValueError, TypeError):
                pass
        elif prop_name == "font_color":
            apply_font_color(el, str(val))
        elif prop_name == "text_content":
            apply_text_content(el, str(val))
        elif prop_name == "font_family":
            apply_font_family(el, str(val))
        elif prop_name == "font_bold":
            apply_font_bold(el, bool(val))
        elif prop_name == "font_italic":
            apply_font_italic(el, bool(val))
        elif prop_name == "outline_width":
            apply_outline_width(el, int(val))
        elif prop_name == "outline_color":
            apply_outline_color(el, str(val))
        elif prop_name == "outline_dash":
            apply_outline_dash(el, str(val))
        elif prop_name == "adjustment_params":
            apply_adjustment_params(el, val)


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
#  R3: Size policy enforcement
# ---------------------------------------------------------------------------

def _enforce_size_policy(
    comp_spec: CompanionSpec,
    w: int,
    h: int,
) -> tuple:
    """Enforce size constraints from the companion's size policy.

    R3: Clamps width/height to min/max bounds when set. If aspect_locked
    (R2), adjusts both dimensions to maintain the ratio.
    """
    if comp_spec.min_width > 0:
        w = max(w, comp_spec.min_width)
    if comp_spec.max_width > 0:
        w = min(w, comp_spec.max_width)
    if comp_spec.min_height > 0:
        h = max(h, comp_spec.min_height)
    if comp_spec.max_height > 0:
        h = min(h, comp_spec.max_height)

    # R2: Maintain aspect ratio if locked
    if comp_spec.aspect_locked and comp_spec.width > 0 and comp_spec.height > 0:
        source_ratio = comp_spec.width / comp_spec.height
        current_ratio = w / max(h, 1)
        if abs(current_ratio - source_ratio) > source_ratio * 0.02:
            # Adjust height to match source ratio
            h = max(1, int(w / source_ratio))

    return (w, h)


# ---------------------------------------------------------------------------
#  R6: Presence rule filtering
# ---------------------------------------------------------------------------

def _should_generate_companion(
    comp_spec: CompanionSpec,
    stage_index: int,
    total_stages: int,
) -> bool:
    """Check if this companion should be generated for the given stage.

    R6: Companions with presence_rule restrict when they appear:
    - always: every stage (default)
    - first_only: stage 0 only
    - last_only: last stage only
    - range: only at stages that had companions in the source
    """
    rule = comp_spec.presence_rule
    if rule == "always":
        return True
    if rule == "first_only":
        return stage_index == 0
    if rule == "last_only":
        return stage_index == total_stages - 1
    if rule == "range":
        # For range, generate at all stages — the learn phase already
        # determined this was a per-stage companion, so extend to all
        return True
    return True


# ---------------------------------------------------------------------------
#  R7: Text sequence generation
# ---------------------------------------------------------------------------

def _apply_text_sequence(
    el: 'etree._Element',
    comp_spec: CompanionSpec,
    stage_index: int,
    total_stages: int,
) -> None:
    """Generate sequential text for new stages beyond source count.

    R7: When text_type is known, generates appropriate content for
    stages that don't have explicit text from a progression or contract.
    Only applies when the companion has no text_content progression
    (which already handles the source stages).
    """
    text_type = comp_spec.text_type
    if not text_type or text_type == "descriptive":
        return  # Can't generate descriptive text automatically

    # For known sequence types (alphabetic, numeric, ordinal), always
    # regenerate from the pattern. The text_content progression uses
    # nearest-neighbor interpolation which produces duplicates (A,B,C,C,D)
    # or skips (A,C,D) at different N. The sequence pattern is exact.

    # Generate text for the stage index
    if text_type == "numeric":
        text = str(stage_index + 1)
    elif text_type == "alphabetic":
        text = chr(ord('A') + stage_index) if stage_index < 26 else str(stage_index + 1)
    elif text_type == "ordinal":
        suffixes = {1: "st", 2: "nd", 3: "rd"}
        n = stage_index + 1
        suffix = suffixes.get(n if n < 20 else n % 10, "th")
        text = f"{n}{suffix}"
    else:
        return

    apply_text_content(el, text)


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
