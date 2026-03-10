#!/usr/bin/env python3
"""
Generate From DB - No Source File Needed

Generates PPTX entirely from stored XML blobs in the database.
"""

import argparse
import sys
import re
from copy import deepcopy
from pathlib import Path
from typing import List, Dict, Optional, Tuple

from pptx import Presentation
from pptx.util import Emu
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import get_db, Template, ShapeElement

# Programmatic generation imports
from geometry_models import (
    StageBounds, FunnelGeometry, PyramidGeometry, ChevronGeometry,
    create_geometry_model, EMU_PER_INCH
)
from freeform_generator import (
    generate_trapezoid_path, generate_chevron_path, generate_rectangle_path,
    generate_freeform_shape_xml, generate_gradient_fill, generate_solid_fill,
    generate_connector_line_xml, generate_text_box_xml, generate_group_xml,
    generate_funnel_stage_group, lighten_color, darken_color
)


# =============================================================================
# Constants
# =============================================================================

EMU_PER_INCH = 914400

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}


# =============================================================================
# Scaling Functions
# =============================================================================

def map_stage_index(target_idx: int, target_count: int, source_count: int) -> int:
    """Map target stage index to source stage index."""
    if target_count == source_count:
        return target_idx

    # First target uses first source
    if target_idx == 0:
        return 0

    # Last target uses last source
    if target_idx == target_count - 1:
        return source_count - 1

    # Interpolate middle stages
    t = target_idx / (target_count - 1)
    return int(round(t * (source_count - 1)))


def group_elements_by_variant(elements: List[ShapeElement]) -> Dict[str, List[ShapeElement]]:
    """
    Group elements by pattern AND geometric variant.

    Elements with same pattern but very different sizes are treated as different variants.
    This handles cases like two different "Decorative Connector" types per stage.
    """
    # First group by pattern
    by_pattern = {}
    for elem in elements:
        pattern = elem.semantic_pattern
        if pattern not in by_pattern:
            by_pattern[pattern] = []
        by_pattern[pattern].append(elem)

    # Now split patterns with multiple elements per stage into variants
    result = {}
    for pattern, elems in by_pattern.items():
        # Count elements per stage
        stage_counts = {}
        for e in elems:
            stage = e.stage_index or 0
            stage_counts[stage] = stage_counts.get(stage, 0) + 1

        max_per_stage = max(stage_counts.values()) if stage_counts else 1

        if max_per_stage == 1:
            # Simple case: one element per stage
            result[pattern] = elems
        else:
            # Multiple elements per stage - split by size
            # Group by similar width (within 50% tolerance)
            variants = []
            for e in elems:
                placed = False
                for variant in variants:
                    ref_width = variant[0].width
                    if abs(e.width - ref_width) < ref_width * 0.5:
                        variant.append(e)
                        placed = True
                        break
                if not placed:
                    variants.append([e])

            # Create separate pattern keys for each variant
            for i, variant in enumerate(variants):
                variant_key = f"{pattern}__variant_{i}" if len(variants) > 1 else pattern
                result[variant_key] = variant

    return result


def detect_alternating_pattern(elems: List[ShapeElement], slide_width: int) -> bool:
    """Detect if elements alternate left/right based on stage number."""
    if len(elems) < 2:
        return False

    center = slide_width // 2

    # Check if odd stages are on one side, even on other
    odd_right = 0
    even_left = 0

    for e in elems:
        stage = e.stage_index or 0
        elem_center = e.x + e.width // 2

        if stage % 2 == 1 and elem_center > center:
            odd_right += 1
        elif stage % 2 == 0 and elem_center < center:
            even_left += 1

    # Consider alternating if majority follows pattern
    total = len(elems)
    return (odd_right + even_left) >= total * 0.7


def scale_funnel_shapes(
    source_elems: List[ShapeElement],
    target_stages: int
) -> List[Tuple[ShapeElement, int, int, int, int]]:
    """
    Scale funnel shapes by cloning source stages and adjusting Y positions.

    Uses source stage geometry directly (x, width, height) to preserve
    the freeform edge alignments. Only Y position is adjusted for even spacing.

    Returns: List of (base_element, new_x, new_y, new_width, new_height)
    """
    if not source_elems:
        return []

    source_elems = sorted(source_elems, key=lambda e: e.stage_index or 0)
    source_count = len(source_elems)

    first = source_elems[0]
    last = source_elems[-1]

    # Calculate Y span for even distribution
    funnel_top_y = first.y
    funnel_y_span = last.y - first.y

    results = []

    for target_idx in range(target_stages):
        # Map target stage to source stage
        if target_stages > 1:
            t = target_idx / (target_stages - 1)
        else:
            t = 0

        # Find source element - use direct mapping for geometry preservation
        source_float_idx = t * (source_count - 1)
        source_idx = min(int(round(source_float_idx)), source_count - 1)
        source_elem = source_elems[source_idx]

        # Calculate Y position for even distribution
        new_y = int(funnel_top_y + t * funnel_y_span)

        # KEEP source geometry (x, width, height) to preserve freeform edges
        # Only translate Y position
        y_delta = new_y - source_elem.y
        new_x = source_elem.x
        new_width = source_elem.width
        new_height = source_elem.height

        results.append((source_elem, new_x, new_y, new_width, new_height))

    return results


def scale_alternating_elements(
    source_elems: List[ShapeElement],
    target_stages: int,
    slide_width: int
) -> List[Tuple[ShapeElement, int, int, int, int]]:
    """
    Scale elements that alternate left/right based on stage number.

    For odd target stages (1, 3, 5...), use right-side source elements.
    For even target stages (2, 4, 6...), use left-side source elements.

    Returns: List of (base_element, new_x, new_y, new_width, new_height)
    """
    if not source_elems:
        return []

    source_elems = sorted(source_elems, key=lambda e: e.stage_index or 0)
    source_count = len(source_elems)

    # Separate left and right elements
    center = slide_width // 2
    right_elems = sorted([e for e in source_elems if e.x + e.width // 2 > center],
                         key=lambda e: e.stage_index or 0)
    left_elems = sorted([e for e in source_elems if e.x + e.width // 2 <= center],
                        key=lambda e: e.stage_index or 0)

    # Calculate Y progression from ALL source elements
    first_y = source_elems[0].y
    last_y = source_elems[-1].y
    total_y_span = last_y - first_y

    results = []

    for target_idx in range(target_stages):
        target_stage = target_idx + 1

        # Odd stages use right template, even use left
        if target_stage % 2 == 1:
            template_elems = right_elems if right_elems else left_elems
            # Count how many odd stages before this one
            odd_position = (target_stage - 1) // 2  # 1->0, 3->1, 5->2
        else:
            template_elems = left_elems if left_elems else right_elems
            # Count how many even stages before this one
            odd_position = (target_stage - 2) // 2  # 2->0, 4->1, 6->2

        if not template_elems:
            continue

        # Pick source element from the same position within left/right group
        # E.g., target stage 3 (odd) should use right_elems[1] if available
        elem_idx = min(odd_position, len(template_elems) - 1)
        source_elem = template_elems[elem_idx]

        # Calculate Y position - interpolate across all target stages
        if target_stages > 1:
            t = target_idx / (target_stages - 1)
            new_y = int(first_y + t * total_y_span)
        else:
            new_y = first_y

        # Keep X position from template (maintains left/right side)
        new_x = source_elem.x
        new_width = source_elem.width
        new_height = source_elem.height

        results.append((source_elem, new_x, new_y, new_width, new_height))

    return results


def scale_linear_elements(
    source_elems: List[ShapeElement],
    target_stages: int
) -> List[Tuple[ShapeElement, int, int, int, int]]:
    """
    Scale elements with simple linear interpolation.

    Returns: List of (base_element, new_x, new_y, new_width, new_height)
    """
    if not source_elems:
        return []

    source_elems = sorted(source_elems, key=lambda e: e.stage_index or 0)
    source_count = len(source_elems)

    results = []

    for target_idx in range(target_stages):
        # Calculate interpolation factor
        if target_stages <= 1:
            t = 0.0
        else:
            t = target_idx / (target_stages - 1)

        # Map to source position
        source_pos = t * (source_count - 1)
        lower_idx = int(source_pos)
        upper_idx = min(lower_idx + 1, source_count - 1)
        frac = source_pos - lower_idx

        lower = source_elems[lower_idx]
        upper = source_elems[upper_idx]

        # Interpolate
        new_x = int(lower.x + (upper.x - lower.x) * frac)
        new_y = int(lower.y + (upper.y - lower.y) * frac)
        new_width = int(lower.width + (upper.width - lower.width) * frac)
        new_height = int(lower.height + (upper.height - lower.height) * frac)

        base_elem = lower if frac < 0.5 else upper

        results.append((base_elem, new_x, new_y, new_width, new_height))

    return results


def scale_elements(
    elements: List[ShapeElement],
    target_stages: int,
    source_stages: int,
    slide_width: int = 12192000
) -> List[ShapeElement]:
    """Scale elements to target stage count with smart pattern handling."""

    # Only process parent elements (children are embedded in parent XML)
    repeatable = [e for e in elements if e.is_repeatable and e.parent_id is None]
    fixed = [e for e in elements if not e.is_repeatable and e.parent_id is None]

    # Group by pattern AND variant (handles multiple connector types)
    pattern_groups = group_elements_by_variant(repeatable)

    output = []

    for pattern_key, source_elems in pattern_groups.items():
        # Get base pattern (remove variant suffix)
        base_pattern = pattern_key.split('__variant_')[0]

        # Determine scaling strategy based on element type
        if 'Shape' in base_pattern and 'Decorative' not in base_pattern:
            # Funnel shapes - maintain overlap
            scaled = scale_funnel_shapes(source_elems, target_stages)
        elif detect_alternating_pattern(source_elems, slide_width):
            # Alternating left/right elements
            scaled = scale_alternating_elements(source_elems, target_stages, slide_width)
        else:
            # Linear interpolation for everything else
            scaled = scale_linear_elements(source_elems, target_stages)

        # Create output elements
        for target_idx, (base_elem, new_x, new_y, new_width, new_height) in enumerate(scaled):
            cloned = clone_element(base_elem)

            cloned.x = new_x
            cloned.y = new_y
            cloned.width = new_width
            cloned.height = new_height

            # Update semantic name
            cloned.semantic_name = base_pattern.replace('{N}', str(target_idx + 1))
            cloned.stage_index = target_idx + 1

            output.append(cloned)

    # Add fixed elements (non-repeating)
    output.extend(fixed)

    return output


def clone_element(elem: ShapeElement) -> ShapeElement:
    """Create a deep copy of an element."""
    import uuid
    from dataclasses import asdict

    data = asdict(elem)
    data['id'] = str(uuid.uuid4())
    return ShapeElement(**data)


# =============================================================================
# XML Manipulation
# =============================================================================

def update_shape_position(xml_elem, x: int, y: int, width: int, height: int):
    """Update shape position in XML, properly handling groups and transforms."""

    # For group shapes
    grp_sp_pr = xml_elem.find('p:grpSpPr', NS)
    if grp_sp_pr is not None:
        xfrm = grp_sp_pr.find('a:xfrm', NS)
        if xfrm is not None:
            off = xfrm.find('a:off', NS)
            ext = xfrm.find('a:ext', NS)
            ch_off = xfrm.find('a:chOff', NS)
            ch_ext = xfrm.find('a:chExt', NS)

            # Get original values
            old_x = int(off.get('x', 0)) if off is not None else 0
            old_y = int(off.get('y', 0)) if off is not None else 0
            old_width = int(ext.get('cx', width)) if ext is not None else width
            old_height = int(ext.get('cy', height)) if ext is not None else height

            # Get original chOff values (child coordinate origin)
            old_ch_x = int(ch_off.get('x', 0)) if ch_off is not None else 0
            old_ch_y = int(ch_off.get('y', 0)) if ch_off is not None else 0

            # Calculate delta from old position to new position
            delta_x = x - old_x
            delta_y = y - old_y

            # Calculate scale factors (if size changed)
            scale_x = width / old_width if old_width > 0 else 1.0
            scale_y = height / old_height if old_height > 0 else 1.0

            # Update group position
            if off is not None:
                off.set('x', str(x))
                off.set('y', str(y))

            if ext is not None:
                ext.set('cx', str(width))
                ext.set('cy', str(height))

            # Update chOff/chExt - translate child origin by same delta
            if ch_off is not None:
                new_ch_x = old_ch_x + delta_x
                new_ch_y = old_ch_y + delta_y
                ch_off.set('x', str(new_ch_x))
                ch_off.set('y', str(new_ch_y))

            if ch_ext is not None:
                ch_ext.set('cx', str(width))
                ch_ext.set('cy', str(height))

            # Translate all child shapes (p:sp)
            for child_sp in xml_elem.findall('.//p:sp', NS):
                child_xfrm = child_sp.find('.//a:xfrm', NS)
                if child_xfrm is not None:
                    child_off = child_xfrm.find('a:off', NS)
                    child_ext = child_xfrm.find('a:ext', NS)
                    if child_off is not None:
                        child_old_x = int(child_off.get('x', 0))
                        child_old_y = int(child_off.get('y', 0))
                        child_off.set('x', str(child_old_x + delta_x))
                        child_off.set('y', str(child_old_y + delta_y))

            # Also translate nested groups (p:grpSp)
            for nested_grp in xml_elem.findall('.//p:grpSp', NS):
                nested_xfrm = nested_grp.find('p:grpSpPr/a:xfrm', NS)
                if nested_xfrm is not None:
                    nested_off = nested_xfrm.find('a:off', NS)
                    nested_ch_off = nested_xfrm.find('a:chOff', NS)
                    if nested_off is not None:
                        nested_old_x = int(nested_off.get('x', 0))
                        nested_old_y = int(nested_off.get('y', 0))
                        nested_off.set('x', str(nested_old_x + delta_x))
                        nested_off.set('y', str(nested_old_y + delta_y))
                    if nested_ch_off is not None:
                        nested_ch_old_x = int(nested_ch_off.get('x', 0))
                        nested_ch_old_y = int(nested_ch_off.get('y', 0))
                        nested_ch_off.set('x', str(nested_ch_old_x + delta_x))
                        nested_ch_off.set('y', str(nested_ch_old_y + delta_y))

            # Translate connector shapes (p:cxnSp) - used for decorative lines
            for cxn_sp in xml_elem.findall('.//p:cxnSp', NS):
                cxn_xfrm = cxn_sp.find('p:spPr/a:xfrm', NS)
                if cxn_xfrm is not None:
                    cxn_off = cxn_xfrm.find('a:off', NS)
                    if cxn_off is not None:
                        cxn_old_x = int(cxn_off.get('x', 0))
                        cxn_old_y = int(cxn_off.get('y', 0))
                        cxn_off.set('x', str(cxn_old_x + delta_x))
                        cxn_off.set('y', str(cxn_old_y + delta_y))

            # Translate picture shapes (p:pic)
            for pic in xml_elem.findall('.//p:pic', NS):
                pic_xfrm = pic.find('p:spPr/a:xfrm', NS)
                if pic_xfrm is not None:
                    pic_off = pic_xfrm.find('a:off', NS)
                    if pic_off is not None:
                        pic_old_x = int(pic_off.get('x', 0))
                        pic_old_y = int(pic_off.get('y', 0))
                        pic_off.set('x', str(pic_old_x + delta_x))
                        pic_off.set('y', str(pic_old_y + delta_y))

        return

    # For regular shapes
    sp_pr = xml_elem.find('p:spPr', NS)
    if sp_pr is not None:
        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is not None:
            off = xfrm.find('a:off', NS)
            ext = xfrm.find('a:ext', NS)

            if off is not None:
                off.set('x', str(x))
                off.set('y', str(y))

            if ext is not None:
                ext.set('cx', str(width))
                ext.set('cy', str(height))


def update_shape_name(xml_elem, name: str):
    """Update shape name in XML (cNvPr name attribute)."""
    # For group shapes
    nv_grp = xml_elem.find('p:nvGrpSpPr/p:cNvPr', NS)
    if nv_grp is not None:
        nv_grp.set('name', name)
        return

    # For regular shapes
    nv_sp = xml_elem.find('p:nvSpPr/p:cNvPr', NS)
    if nv_sp is not None:
        nv_sp.set('name', name)


def update_text_content(xml_elem, text: str):
    """Update text content in shape."""
    # Find all text runs
    for t_elem in xml_elem.findall('.//a:t', NS):
        t_elem.text = text
        break  # Just update first one


def apply_color(xml_elem, color: str):
    """Apply color to shape fills."""
    color = color.upper().lstrip('#')

    # Skip certain colors
    skip_colors = {'000000', 'FFFFFF', 'F0F0F0', 'E8E8E8'}

    # Update solid fills
    for solid_fill in xml_elem.findall('.//a:solidFill', NS):
        srgb = solid_fill.find('a:srgbClr', NS)
        if srgb is not None:
            current = srgb.get('val', '').upper()
            if current not in skip_colors:
                srgb.set('val', color)

    # Update gradient stops
    for gs in xml_elem.findall('.//a:gsLst/a:gs', NS):
        srgb = gs.find('a:srgbClr', NS)
        if srgb is not None:
            current = srgb.get('val', '').upper()
            if current not in skip_colors:
                srgb.set('val', color)


# =============================================================================
# Programmatic Shape Generation
# =============================================================================

def extract_geometry_params_from_elements(
    elements: List[ShapeElement],
    template_type: str
) -> dict:
    """
    Extract geometry parameters from learned elements.

    These parameters will be used to regenerate shapes for any stage count.
    """
    # Get stage shapes (main funnel/pyramid shapes)
    stage_shapes = [e for e in elements
                    if 'Shape' in e.semantic_name
                    and e.stage_index is not None
                    and 'Decorative' not in e.semantic_name
                    and e.parent_id is None]
    stage_shapes.sort(key=lambda e: e.stage_index)

    if not stage_shapes:
        return {}

    first_stage = stage_shapes[0]
    last_stage = stage_shapes[-1]

    if template_type == 'funnel':
        # Calculate overlap from consecutive stages
        overlap = 0
        if len(stage_shapes) >= 2:
            gap = stage_shapes[1].y - (stage_shapes[0].y + stage_shapes[0].height)
            overlap = -gap if gap < 0 else 0

        # Extract colors
        colors = []
        for e in stage_shapes:
            if e.fill_colors:
                colors.append(e.fill_colors[0])

        # Use the second stage height if available (first stage may be shorter cap)
        # Most funnel templates have consistent heights for stages 2+
        if len(stage_shapes) >= 2:
            typical_height = stage_shapes[1].height
        else:
            typical_height = first_stage.height

        return {
            'type': 'funnel',
            'top_width': first_stage.width,
            'bottom_width': last_stage.width,
            'stage_height': typical_height,
            'overlap': overlap,
            'top_margin': first_stage.y,
            'color_palette': colors,
        }

    elif template_type == 'pyramid':
        gap = 0
        if len(stage_shapes) >= 2:
            gap = stage_shapes[1].y - (stage_shapes[0].y + stage_shapes[0].height)

        colors = [e.fill_colors[0] for e in stage_shapes if e.fill_colors]

        return {
            'type': 'pyramid',
            'top_width': first_stage.width,
            'bottom_width': last_stage.width,
            'stage_height': first_stage.height,
            'gap': max(0, gap),
            'top_margin': first_stage.y,
            'color_palette': colors,
        }

    elif template_type == 'chevron':
        # Calculate point depth from shape analysis
        point_depth = int(0.4 * EMU_PER_INCH)  # Default
        overlap = 0
        if len(stage_shapes) >= 2:
            # Chevrons overlap at points
            gap = stage_shapes[1].left - (stage_shapes[0].left + stage_shapes[0].width)
            overlap = -gap if gap < 0 else 0

        colors = [e.fill_colors[0] for e in stage_shapes if e.fill_colors]

        return {
            'type': 'chevron',
            'chevron_width': first_stage.width,
            'chevron_height': first_stage.height,
            'point_depth': point_depth,
            'overlap': overlap,
            'left_margin': first_stage.x,
            'color_palette': colors,
        }

    return {'type': template_type, 'color_palette': []}


def get_callout_template(elements: List[ShapeElement]) -> Optional[ShapeElement]:
    """Get a callout element to use as template for styling."""
    callouts = [e for e in elements if 'Callout' in e.semantic_name and e.parent_id is None]
    return callouts[0] if callouts else None


def get_connector_template(elements: List[ShapeElement]) -> Optional[ShapeElement]:
    """Get a connector element to use as template for styling."""
    connectors = [e for e in elements if 'Connector' in e.semantic_name and e.parent_id is None]
    return connectors[0] if connectors else None


def get_icon_template(elements: List[ShapeElement]) -> Optional[ShapeElement]:
    """Get an icon element to use as template."""
    icons = [e for e in elements if 'Icon' in e.semantic_name and e.parent_id is None]
    return icons[0] if icons else None


def generate_programmatic(
    template_name: str,
    stages: int,
    labels: List[str] = None,
    colors: List[str] = None,
    output_path: str = 'output/generated_programmatic.pptx'
) -> str:
    """
    Generate PPTX using programmatic shape generation.

    Instead of cloning and transforming source XML, this generates
    fresh freeform shapes mathematically to ensure perfect geometry
    for any stage count.
    """
    db = get_db()

    # Find template
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    print(f"Generating PROGRAMMATICALLY from template: {template.name}")
    print(f"  Target stages: {stages}")

    # Get source elements for styling reference
    elements = db.get_elements(template.id)
    print(f"  Loaded {len(elements)} source elements for styling reference")

    # Extract geometry parameters from source elements
    geometry_params = extract_geometry_params_from_elements(elements, template.template_type)
    if not geometry_params:
        print("  Warning: Could not extract geometry params, falling back to defaults")
        geometry_params = {'type': template.template_type}

    print(f"  Template type: {geometry_params.get('type', 'unknown')}")

    # Create geometry model
    geometry = create_geometry_model(
        template_type=geometry_params.get('type', 'funnel'),
        slide_width=template.slide_width,
        slide_height=template.slide_height,
        params=geometry_params
    )

    # Calculate stage bounds
    stage_bounds = geometry.calculate_stage_bounds(stages)
    print(f"  Calculated bounds for {len(stage_bounds)} stages")

    # Create presentation
    prs = Presentation()
    prs.slide_width = template.slide_width
    prs.slide_height = template.slide_height

    # Add blank slide
    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)
    sp_tree = slide.shapes._spTree

    # Determine colors
    source_colors = geometry_params.get('color_palette', [])
    if colors:
        stage_colors = colors
    elif source_colors:
        stage_colors = source_colors
    else:
        # Default gradient colors
        stage_colors = ['4A90D9', '5BA0E0', '6CB0E7', '7DC0EE', '8ED0F5']

    # Extend colors if needed
    while len(stage_colors) < stages:
        stage_colors = stage_colors + stage_colors

    # Generate stage shapes programmatically
    shape_id = 100
    for bounds in stage_bounds:
        stage_idx = bounds.stage_index
        color = stage_colors[(stage_idx - 1) % len(stage_colors)]

        # Generate shape based on template type
        template_type = geometry_params.get('type', 'funnel')

        if template_type == 'funnel':
            # Use multi-layer funnel stage group for rich visual effect
            shape_xml = generate_funnel_stage_group(
                bounds=bounds,
                fill_color=color,
                shape_name=f'Stage {stage_idx} Shape',
                shape_id=shape_id,
            )
            shape_id += 4  # Group uses 4 IDs (group + 3 layers)
        elif template_type == 'pyramid':
            # Pyramid uses inverted funnel effect
            shape_xml = generate_funnel_stage_group(
                bounds=bounds,
                fill_color=color,
                shape_name=f'Stage {stage_idx} Shape',
                shape_id=shape_id,
            )
            shape_id += 4
        elif template_type == 'chevron':
            point_depth = geometry_params.get('point_depth', int(0.4 * EMU_PER_INCH))
            is_first = (stage_idx == 1)
            path_xml = generate_chevron_path(bounds, point_depth, is_first)
            shape_xml = generate_freeform_shape_xml(
                bounds=bounds,
                path_xml=path_xml,
                fill_colors=[color, darken_color(color, 0.15)],
                fill_type='gradient',
                fill_angle=180,
                shape_name=f'Stage {stage_idx} Shape',
                shape_id=shape_id,
            )
            shape_id += 1
        else:
            path_xml = generate_rectangle_path(bounds)
            shape_xml = generate_freeform_shape_xml(
                bounds=bounds,
                path_xml=path_xml,
                fill_colors=[color],
                fill_type='solid',
                shape_name=f'Stage {stage_idx} Shape',
                shape_id=shape_id,
            )
            shape_id += 1

        # Parse and add to slide
        shape_elem = etree.fromstring(shape_xml)
        sp_tree.append(shape_elem)

    # Get template elements for callouts, icons, connectors
    callout_template = get_callout_template(elements)
    connector_template = get_connector_template(elements)
    icon_template = get_icon_template(elements)

    # Generate callouts (if template has them)
    if callout_template:
        # Calculate callout positions
        callout_positions = geometry.calculate_callout_positions(
            stage_bounds,
            callout_width=callout_template.width,
            callout_height=callout_template.height,
            gap=int(0.3 * EMU_PER_INCH)
        )

        for pos in callout_positions:
            stage_idx = pos.stage_index

            # Clone callout template XML
            try:
                callout_xml = etree.fromstring(callout_template.xml_blob)

                # Update position
                update_shape_position(callout_xml, pos.x, pos.y,
                                     callout_template.width, callout_template.height)

                # Update name
                update_shape_name(callout_xml, f'Stage {stage_idx} Callout Text')

                # Update label if provided
                if labels and stage_idx <= len(labels):
                    # Find and update the title text
                    for t_elem in callout_xml.findall('.//a:t', NS):
                        if t_elem.text and len(t_elem.text.strip()) > 0:
                            t_elem.text = labels[stage_idx - 1]
                            break

                sp_tree.append(callout_xml)
                shape_id += 1
            except Exception as e:
                print(f"  Warning: Could not add callout for stage {stage_idx}: {e}")

    # Generate connectors (if template has them)
    if connector_template and callout_template:
        connector_positions = geometry.calculate_connector_positions(
            stage_bounds,
            geometry.calculate_callout_positions(
                stage_bounds,
                callout_width=callout_template.width,
                callout_height=callout_template.height,
                gap=int(0.3 * EMU_PER_INCH)
            )
        )

        for conn_pos in connector_positions:
            connector_xml = generate_connector_line_xml(
                start_x=conn_pos.start_x,
                start_y=conn_pos.start_y,
                end_x=conn_pos.end_x,
                end_y=conn_pos.end_y,
                color='999999',
                width=12700,  # 1pt
                shape_name=f'Stage {conn_pos.stage_index} Decorative Connector',
                shape_id=shape_id,
            )
            shape_id += 1

            connector_elem = etree.fromstring(connector_xml)
            sp_tree.append(connector_elem)

    # Generate icons (if template has them)
    if icon_template:
        for bounds in stage_bounds:
            stage_idx = bounds.stage_index

            try:
                icon_xml = etree.fromstring(icon_template.xml_blob)

                # Center icon on stage
                icon_x = bounds.center_x - icon_template.width // 2
                icon_y = bounds.center_y - icon_template.height // 2

                update_shape_position(icon_xml, icon_x, icon_y,
                                     icon_template.width, icon_template.height)
                update_shape_name(icon_xml, f'Stage {stage_idx} Label Icon')

                sp_tree.append(icon_xml)
                shape_id += 1
            except Exception as e:
                print(f"  Warning: Could not add icon for stage {stage_idx}: {e}")

    # Add title if template has one
    title_elems = [e for e in elements if e.semantic_name == 'Title' and e.parent_id is None]
    if title_elems:
        title_elem = title_elems[0]
        try:
            title_xml = etree.fromstring(title_elem.xml_blob)
            sp_tree.append(title_xml)
        except Exception as e:
            print(f"  Warning: Could not add title: {e}")

    # Save
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))

    print(f"\nGenerated (programmatic): {output_path}")
    return str(output_path)


# =============================================================================
# Main Generation (Clone-Based)
# =============================================================================

def generate_from_template(
    template_name: str,
    stages: int,
    labels: List[str] = None,
    colors: List[str] = None,
    output_path: str = 'output/generated.pptx'
) -> str:
    """Generate PPTX from template in database."""

    db = get_db()

    # Find template
    template = db.get_template_by_name(template_name)
    if not template:
        raise ValueError(f"Template not found: {template_name}")

    print(f"Generating from template: {template.name}")
    print(f"  Source stages: {template.stage_count}")
    print(f"  Target stages: {stages}")

    # Get elements
    elements = db.get_elements(template.id)
    print(f"  Loaded {len(elements)} elements from database")

    # Scale to target stages
    scaled_elements = scale_elements(elements, stages, template.stage_count, template.slide_width)
    print(f"  Scaled to {len(scaled_elements)} elements")

    # Create presentation
    prs = Presentation()
    prs.slide_width = template.slide_width
    prs.slide_height = template.slide_height

    # Add blank slide
    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)
    sp_tree = slide.shapes._spTree

    # Sort by z_order
    scaled_elements.sort(key=lambda e: e.z_order)

    # Determine colors
    if colors:
        stage_colors = colors + colors * (stages // len(colors) + 1)
    else:
        stage_colors = template.color_palette + template.color_palette * (stages // len(template.color_palette) + 1)

    # Track which parent elements we've added (skip children, they're in the group XML)
    added_parents = set()

    for elem in scaled_elements:
        # Skip children - they're already in parent's XML
        if elem.parent_id is not None:
            continue

        # Parse XML
        try:
            shape_xml = etree.fromstring(elem.xml_blob)
        except Exception as e:
            print(f"  Warning: Could not parse XML for {elem.semantic_name}: {e}")
            continue

        # Update shape name in XML
        update_shape_name(shape_xml, elem.semantic_name)

        # Update position
        update_shape_position(shape_xml, elem.x, elem.y, elem.width, elem.height)

        # Apply color if stage shape
        if elem.stage_index and 'Shape' in elem.semantic_name:
            color_idx = (elem.stage_index - 1) % len(stage_colors)
            apply_color(shape_xml, stage_colors[color_idx])

        # Update labels if provided
        if labels and elem.stage_index and elem.has_text:
            label_idx = elem.stage_index - 1
            if label_idx < len(labels):
                update_text_content(shape_xml, labels[label_idx])

        # Add to slide
        sp_tree.append(shape_xml)
        added_parents.add(elem.id)

    # Save
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))

    print(f"\nGenerated: {output_path}")
    return str(output_path)


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Generate PPTX from template in database (no source file needed)"
    )
    parser.add_argument('--template', required=True, help='Template name')
    parser.add_argument('--stages', type=int, required=True, help='Number of stages')
    parser.add_argument('--labels', help='Comma-separated stage labels')
    parser.add_argument('--colors', help='Comma-separated hex colors')
    parser.add_argument('--output', default='output/from_db.pptx', help='Output path')
    parser.add_argument('--mode', choices=['clone', 'programmatic'], default='programmatic',
                        help='Generation mode: clone (transform source XML) or programmatic (generate fresh shapes)')

    args = parser.parse_args()

    labels = args.labels.split(',') if args.labels else None
    colors = args.colors.split(',') if args.colors else None

    if args.mode == 'programmatic':
        generate_programmatic(
            template_name=args.template,
            stages=args.stages,
            labels=labels,
            colors=colors,
            output_path=args.output
        )
    else:
        generate_from_template(
            template_name=args.template,
            stages=args.stages,
            labels=labels,
            colors=colors,
            output_path=args.output
        )


if __name__ == "__main__":
    main()
