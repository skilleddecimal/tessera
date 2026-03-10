#!/usr/bin/env python3
"""
Freeform Path Generator for OOXML

Generates OOXML freeform shapes (<p:sp> with <a:custGeom>) from calculated geometry.
This allows creating shapes with any number of stages while maintaining perfect alignment.

Key Functions:
- generate_trapezoid_path: Creates funnel/pyramid stage paths
- generate_chevron_path: Creates arrow/chevron paths
- generate_freeform_shape_xml: Complete shape XML with styling
- generate_gradient_fill: Gradient fill XML
"""

from typing import List, Optional, Tuple
from lxml import etree

# Import from geometry_models
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from geometry_models import StageBounds, EMU_PER_INCH

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}

# Register namespaces
for prefix, uri in NS.items():
    etree.register_namespace(prefix, uri)


# =============================================================================
# Path Generation
# =============================================================================

def generate_trapezoid_path(bounds: StageBounds) -> str:
    """
    Generate OOXML path for a trapezoid shape.

    The path coordinates are relative to the shape's bounding box.
    The shape's position on the slide is determined by spPr/xfrm.

    Path goes: top-left → top-right → bottom-right → bottom-left → close

    Args:
        bounds: Stage bounds with corner coordinates

    Returns:
        a:path XML string
    """
    # Path dimensions are the bounding box size
    width = bounds.top_right_x - bounds.top_left_x
    height = bounds.height

    # Calculate the insets for the narrower bottom edge
    top_width = bounds.top_right_x - bounds.top_left_x
    bottom_width = bounds.bottom_right_x - bounds.bottom_left_x

    # How much each side needs to indent
    left_inset = (top_width - bottom_width) // 2
    right_inset = top_width - bottom_width - left_inset

    path = f'''<a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
    <a:moveTo>
        <a:pt x="0" y="0"/>
    </a:moveTo>
    <a:lnTo>
        <a:pt x="{width}" y="0"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width - right_inset}" y="{height}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{left_inset}" y="{height}"/>
    </a:lnTo>
    <a:close/>
</a:path>'''

    return path


def generate_rectangle_path(bounds: StageBounds) -> str:
    """
    Generate OOXML path for a rectangle shape.

    Args:
        bounds: Stage bounds

    Returns:
        a:path XML string
    """
    width = bounds.width
    height = bounds.height

    path = f'''<a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
    <a:moveTo>
        <a:pt x="0" y="0"/>
    </a:moveTo>
    <a:lnTo>
        <a:pt x="{width}" y="0"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width}" y="{height}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="0" y="{height}"/>
    </a:lnTo>
    <a:close/>
</a:path>'''

    return path


def generate_chevron_path(
    bounds: StageBounds,
    point_depth: int,
    is_first: bool = False
) -> str:
    """
    Generate OOXML path for a chevron/arrow shape.

    First chevron has flat left edge, others have notched left edge.
    All chevrons have pointed right edge.

    Args:
        bounds: Stage bounds
        point_depth: Depth of the arrow point in EMU
        is_first: If True, left edge is flat (first in sequence)

    Returns:
        a:path XML string
    """
    width = bounds.width
    height = bounds.height
    mid_y = height // 2

    if is_first:
        # First chevron: flat left edge, pointed right
        path = f'''<a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
    <a:moveTo>
        <a:pt x="0" y="0"/>
    </a:moveTo>
    <a:lnTo>
        <a:pt x="{width - point_depth}" y="0"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width}" y="{mid_y}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width - point_depth}" y="{height}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="0" y="{height}"/>
    </a:lnTo>
    <a:close/>
</a:path>'''
    else:
        # Subsequent chevrons: notched left edge, pointed right
        path = f'''<a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
    <a:moveTo>
        <a:pt x="0" y="0"/>
    </a:moveTo>
    <a:lnTo>
        <a:pt x="{width - point_depth}" y="0"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width}" y="{mid_y}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{width - point_depth}" y="{height}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="0" y="{height}"/>
    </a:lnTo>
    <a:lnTo>
        <a:pt x="{point_depth}" y="{mid_y}"/>
    </a:lnTo>
    <a:close/>
</a:path>'''

    return path


def generate_circle_path(bounds: StageBounds) -> str:
    """
    Generate OOXML path for a circle (using bezier curves).

    Args:
        bounds: Stage bounds (width and height should be equal for true circle)

    Returns:
        a:path XML string
    """
    # For a circle, we use cubic bezier curves
    # Control point distance for circular approximation
    radius = bounds.width // 2
    # Magic number for circular bezier approximation: 0.5522847498
    cp = int(radius * 0.5523)

    cx = bounds.width // 2
    cy = bounds.height // 2

    path = f'''<a:path w="{bounds.width}" h="{bounds.height}" xmlns:a="{NS['a']}">
    <a:moveTo>
        <a:pt x="{cx}" y="0"/>
    </a:moveTo>
    <a:cubicBezTo>
        <a:pt x="{cx + cp}" y="0"/>
        <a:pt x="{bounds.width}" y="{cy - cp}"/>
        <a:pt x="{bounds.width}" y="{cy}"/>
    </a:cubicBezTo>
    <a:cubicBezTo>
        <a:pt x="{bounds.width}" y="{cy + cp}"/>
        <a:pt x="{cx + cp}" y="{bounds.height}"/>
        <a:pt x="{cx}" y="{bounds.height}"/>
    </a:cubicBezTo>
    <a:cubicBezTo>
        <a:pt x="{cx - cp}" y="{bounds.height}"/>
        <a:pt x="0" y="{cy + cp}"/>
        <a:pt x="0" y="{cy}"/>
    </a:cubicBezTo>
    <a:cubicBezTo>
        <a:pt x="0" y="{cy - cp}"/>
        <a:pt x="{cx - cp}" y="0"/>
        <a:pt x="{cx}" y="0"/>
    </a:cubicBezTo>
    <a:close/>
</a:path>'''

    return path


# =============================================================================
# Fill Generation
# =============================================================================

def generate_gradient_fill(
    colors: List[str],
    angle: float = 90,
    positions: Optional[List[float]] = None
) -> str:
    """
    Generate gradient fill XML.

    Args:
        colors: List of hex color codes (e.g., ['93C5FC', 'FE5260'])
        angle: Gradient angle in degrees (90 = top-to-bottom)
        positions: Optional list of stop positions (0.0 to 1.0)

    Returns:
        a:gradFill XML string
    """
    angle_emu = int(angle * 60000)  # Convert degrees to 1/60000 of a degree

    # Distribute colors evenly if positions not specified
    if positions is None:
        if len(colors) > 1:
            positions = [i / (len(colors) - 1) for i in range(len(colors))]
        else:
            positions = [0.5]

    stops_xml = ''
    for color, pos in zip(colors, positions):
        position = int(pos * 100000)  # Convert to percentage * 1000
        stops_xml += f'''
        <a:gs pos="{position}">
            <a:srgbClr val="{color}"/>
        </a:gs>'''

    return f'''<a:gradFill xmlns:a="{NS['a']}">
    <a:gsLst>{stops_xml}
    </a:gsLst>
    <a:lin ang="{angle_emu}" scaled="1"/>
</a:gradFill>'''


def generate_solid_fill(color: str, alpha: Optional[int] = None) -> str:
    """
    Generate solid fill XML.

    Args:
        color: Hex color code (e.g., '93C5FC')
        alpha: Optional alpha value (0-100000 where 100000 = fully opaque)

    Returns:
        a:solidFill XML string
    """
    if alpha is not None:
        return f'''<a:solidFill xmlns:a="{NS['a']}">
    <a:srgbClr val="{color}">
        <a:alpha val="{alpha}"/>
    </a:srgbClr>
</a:solidFill>'''
    else:
        return f'''<a:solidFill xmlns:a="{NS['a']}">
    <a:srgbClr val="{color}"/>
</a:solidFill>'''


def generate_no_fill() -> str:
    """Generate no-fill XML."""
    return f'<a:noFill xmlns:a="{NS["a"]}"/>'


# =============================================================================
# Line/Stroke Generation
# =============================================================================

def generate_line_properties(
    color: Optional[str] = None,
    width: int = 9525,  # 0.75pt default
) -> str:
    """
    Generate line properties XML.

    Args:
        color: Hex color code, None for no line
        width: Line width in EMU

    Returns:
        a:ln XML string
    """
    if color is None:
        return f'''<a:ln w="{width}" xmlns:a="{NS['a']}">
    <a:noFill/>
</a:ln>'''
    else:
        return f'''<a:ln w="{width}" xmlns:a="{NS['a']}">
    <a:solidFill>
        <a:srgbClr val="{color}"/>
    </a:solidFill>
</a:ln>'''


# =============================================================================
# Complete Shape Generation
# =============================================================================

def generate_freeform_shape_xml(
    bounds: StageBounds,
    path_xml: str,
    fill_colors: List[str],
    fill_type: str = 'gradient',
    fill_angle: float = 90,
    stroke_color: Optional[str] = None,
    stroke_width: int = 9525,
    shape_name: str = '',
    shape_id: int = 0,
) -> str:
    """
    Generate complete p:sp element for a freeform shape.

    Args:
        bounds: Stage bounds
        path_xml: Pre-generated path XML (from generate_*_path functions)
        fill_colors: List of colors for fill
        fill_type: 'gradient', 'solid', or 'none'
        fill_angle: Gradient angle (if gradient fill)
        stroke_color: Line color (None for no stroke)
        stroke_width: Line width in EMU
        shape_name: Shape name for cNvPr
        shape_id: Shape ID for cNvPr

    Returns:
        Complete p:sp XML string
    """
    # Generate fill XML
    if fill_type == 'gradient' and len(fill_colors) >= 2:
        fill_xml = generate_gradient_fill(fill_colors, fill_angle)
    elif fill_type == 'solid' and fill_colors:
        fill_xml = generate_solid_fill(fill_colors[0])
    else:
        fill_xml = generate_no_fill()

    # Generate line XML
    line_xml = generate_line_properties(stroke_color, stroke_width)

    # Parse path to extract dimensions
    path_elem = etree.fromstring(path_xml)
    path_w = path_elem.get('w', str(bounds.width))
    path_h = path_elem.get('h', str(bounds.height))

    # Remove namespace from path for embedding
    path_inner = etree.tostring(path_elem, encoding='unicode')
    # Strip the outer <a:path> wrapper since we'll create pathLst
    path_inner = path_inner.replace(f' xmlns:a="{NS["a"]}"', '')

    shape_xml = f'''<p:sp xmlns:p="{NS['p']}" xmlns:a="{NS['a']}" xmlns:r="{NS['r']}">
    <p:nvSpPr>
        <p:cNvPr id="{shape_id}" name="{shape_name}"/>
        <p:cNvSpPr/>
        <p:nvPr/>
    </p:nvSpPr>
    <p:spPr>
        <a:xfrm>
            <a:off x="{bounds.left}" y="{bounds.top}"/>
            <a:ext cx="{bounds.width}" cy="{bounds.height}"/>
        </a:xfrm>
        <a:custGeom>
            <a:avLst/>
            <a:gdLst/>
            <a:ahLst/>
            <a:cxnLst/>
            <a:rect l="0" t="0" r="0" b="0"/>
            <a:pathLst>
                {path_inner}
            </a:pathLst>
        </a:custGeom>
        {fill_xml}
        {line_xml}
    </p:spPr>
</p:sp>'''

    return shape_xml


def generate_connector_line_xml(
    start_x: int,
    start_y: int,
    end_x: int,
    end_y: int,
    color: str = '000000',
    width: int = 19050,  # 1.5pt
    shape_name: str = '',
    shape_id: int = 0,
) -> str:
    """
    Generate a connector line (p:cxnSp).

    Args:
        start_x, start_y: Start point coordinates
        end_x, end_y: End point coordinates
        color: Line color
        width: Line width in EMU
        shape_name: Shape name
        shape_id: Shape ID

    Returns:
        Complete p:cxnSp XML string
    """
    # Calculate line geometry
    x = min(start_x, end_x)
    y = min(start_y, end_y)
    cx = abs(end_x - start_x)
    cy = abs(end_y - start_y)

    # Determine flip based on direction
    flip_h = 1 if end_x < start_x else 0
    flip_v = 1 if end_y < start_y else 0

    flip_attr = ''
    if flip_h:
        flip_attr += ' flipH="1"'
    if flip_v:
        flip_attr += ' flipV="1"'

    connector_xml = f'''<p:cxnSp xmlns:p="{NS['p']}" xmlns:a="{NS['a']}" xmlns:r="{NS['r']}">
    <p:nvCxnSpPr>
        <p:cNvPr id="{shape_id}" name="{shape_name}"/>
        <p:cNvCxnSpPr/>
        <p:nvPr/>
    </p:nvCxnSpPr>
    <p:spPr>
        <a:xfrm{flip_attr}>
            <a:off x="{x}" y="{y}"/>
            <a:ext cx="{cx}" cy="{cy if cy > 0 else 1}"/>
        </a:xfrm>
        <a:prstGeom prst="line">
            <a:avLst/>
        </a:prstGeom>
        <a:ln w="{width}">
            <a:solidFill>
                <a:srgbClr val="{color}"/>
            </a:solidFill>
        </a:ln>
    </p:spPr>
</p:cxnSp>'''

    return connector_xml


def generate_text_box_xml(
    x: int,
    y: int,
    width: int,
    height: int,
    text: str,
    font_name: str = 'Arial',
    font_size: int = 1800,  # Points * 100
    font_color: str = '000000',
    bold: bool = False,
    align: str = 'ctr',  # 'l', 'ctr', 'r'
    valign: str = 'ctr',  # 't', 'ctr', 'b'
    shape_name: str = '',
    shape_id: int = 0,
) -> str:
    """
    Generate a text box (p:sp with txBody).

    Args:
        x, y: Position
        width, height: Size
        text: Text content
        font_name: Font family name
        font_size: Font size in hundredths of a point
        font_color: Text color
        bold: Bold text
        align: Horizontal alignment
        valign: Vertical alignment ('t', 'ctr', 'b')
        shape_name: Shape name
        shape_id: Shape ID

    Returns:
        Complete p:sp XML string with text
    """
    bold_attr = ' b="1"' if bold else ''
    anchor_map = {'t': 't', 'ctr': 'ctr', 'b': 'b', 'top': 't', 'middle': 'ctr', 'bottom': 'b'}
    anchor = anchor_map.get(valign, 'ctr')

    text_xml = f'''<p:sp xmlns:p="{NS['p']}" xmlns:a="{NS['a']}" xmlns:r="{NS['r']}">
    <p:nvSpPr>
        <p:cNvPr id="{shape_id}" name="{shape_name}"/>
        <p:cNvSpPr txBox="1"/>
        <p:nvPr/>
    </p:nvSpPr>
    <p:spPr>
        <a:xfrm>
            <a:off x="{x}" y="{y}"/>
            <a:ext cx="{width}" cy="{height}"/>
        </a:xfrm>
        <a:prstGeom prst="rect">
            <a:avLst/>
        </a:prstGeom>
        <a:noFill/>
    </p:spPr>
    <p:txBody>
        <a:bodyPr wrap="square" anchor="{anchor}"/>
        <a:lstStyle/>
        <a:p>
            <a:pPr algn="{align}"/>
            <a:r>
                <a:rPr lang="en-US" sz="{font_size}"{bold_attr}>
                    <a:solidFill>
                        <a:srgbClr val="{font_color}"/>
                    </a:solidFill>
                    <a:latin typeface="{font_name}"/>
                </a:rPr>
                <a:t>{text}</a:t>
            </a:r>
            <a:endParaRPr lang="en-US"/>
        </a:p>
    </p:txBody>
</p:sp>'''

    return text_xml


# =============================================================================
# Group Generation
# =============================================================================

def generate_group_xml(
    x: int,
    y: int,
    width: int,
    height: int,
    children_xml: List[str],
    shape_name: str = '',
    shape_id: int = 0,
) -> str:
    """
    Generate a group shape (p:grpSp) containing multiple children.

    Uses IDENTITY transform (off == chOff, ext == chExt).

    Args:
        x, y: Group position
        width, height: Group size
        children_xml: List of child shape XML strings
        shape_name: Group name
        shape_id: Shape ID

    Returns:
        Complete p:grpSp XML string
    """
    children_combined = '\n'.join(children_xml)

    # Remove redundant namespace declarations from children
    for ns_prefix, ns_uri in NS.items():
        children_combined = children_combined.replace(f' xmlns:{ns_prefix}="{ns_uri}"', '')

    group_xml = f'''<p:grpSp xmlns:p="{NS['p']}" xmlns:a="{NS['a']}" xmlns:r="{NS['r']}">
    <p:nvGrpSpPr>
        <p:cNvPr id="{shape_id}" name="{shape_name}"/>
        <p:cNvGrpSpPr/>
        <p:nvPr/>
    </p:nvGrpSpPr>
    <p:grpSpPr>
        <a:xfrm>
            <a:off x="{x}" y="{y}"/>
            <a:ext cx="{width}" cy="{height}"/>
            <a:chOff x="{x}" y="{y}"/>
            <a:chExt cx="{width}" cy="{height}"/>
        </a:xfrm>
    </p:grpSpPr>
    {children_combined}
</p:grpSp>'''

    return group_xml


# =============================================================================
# Complex Funnel Stage Generation (Multi-Layer)
# =============================================================================

def generate_funnel_stage_group(
    bounds: StageBounds,
    fill_color: str,
    highlight_color: str = None,
    shadow_color: str = None,
    shape_name: str = '',
    shape_id: int = 0,
) -> str:
    """
    Generate a complex funnel stage as a GROUP with multiple layers.

    Creates the 3D layered effect similar to professional funnel templates:
    - Main fill layer (trapezoid with gradient)
    - Highlight layer (lighter trapezoid on top portion)
    - Shadow/edge layer (darker trapezoid on bottom portion)

    Args:
        bounds: Stage bounds with corner coordinates
        fill_color: Main fill color (hex)
        highlight_color: Highlight color (defaults to lighter shade)
        shadow_color: Shadow color (defaults to darker shade)
        shape_name: Shape name
        shape_id: Shape ID

    Returns:
        Complete p:grpSp XML string
    """
    # Generate colors if not provided
    if not highlight_color:
        # Lighten the fill color
        highlight_color = lighten_color(fill_color, 0.3)
    if not shadow_color:
        # Darken the fill color
        shadow_color = darken_color(fill_color, 0.2)

    # Path dimensions
    width = bounds.top_right_x - bounds.top_left_x
    height = bounds.height

    # Calculate insets for trapezoid
    top_width = bounds.top_right_x - bounds.top_left_x
    bottom_width = bounds.bottom_right_x - bounds.bottom_left_x
    left_inset = (top_width - bottom_width) // 2
    right_inset = top_width - bottom_width - left_inset

    # Layer 1: Main fill (full trapezoid with gradient)
    main_path = f'''<a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
    <a:moveTo><a:pt x="0" y="0"/></a:moveTo>
    <a:lnTo><a:pt x="{width}" y="0"/></a:lnTo>
    <a:lnTo><a:pt x="{width - right_inset}" y="{height}"/></a:lnTo>
    <a:lnTo><a:pt x="{left_inset}" y="{height}"/></a:lnTo>
    <a:close/>
</a:path>'''

    main_shape = generate_freeform_shape_xml(
        bounds=StageBounds(
            stage_index=bounds.stage_index,
            top=bounds.top,
            left=bounds.left,
            width=width,
            height=height,
            top_left_x=bounds.top_left_x,
            top_right_x=bounds.top_right_x,
            bottom_left_x=bounds.bottom_left_x,
            bottom_right_x=bounds.bottom_right_x,
        ),
        path_xml=main_path,
        fill_colors=[fill_color, darken_color(fill_color, 0.15)],
        fill_type='gradient',
        fill_angle=180,  # Top to bottom gradient
        shape_name=f'{shape_name} Main',
        shape_id=shape_id + 1,
    )

    # Layer 2: Top highlight (upper portion trapezoid)
    highlight_height = height // 3
    highlight_bottom_left_inset = left_inset * highlight_height // height
    highlight_bottom_right_inset = right_inset * highlight_height // height

    highlight_path = f'''<a:path w="{width}" h="{highlight_height}" xmlns:a="{NS['a']}">
    <a:moveTo><a:pt x="0" y="0"/></a:moveTo>
    <a:lnTo><a:pt x="{width}" y="0"/></a:lnTo>
    <a:lnTo><a:pt x="{width - highlight_bottom_right_inset}" y="{highlight_height}"/></a:lnTo>
    <a:lnTo><a:pt x="{highlight_bottom_left_inset}" y="{highlight_height}"/></a:lnTo>
    <a:close/>
</a:path>'''

    highlight_shape = generate_freeform_shape_xml(
        bounds=StageBounds(
            stage_index=bounds.stage_index,
            top=bounds.top,
            left=bounds.left,
            width=width,
            height=highlight_height,
        ),
        path_xml=highlight_path,
        fill_colors=[highlight_color],
        fill_type='solid',
        shape_name=f'{shape_name} Highlight',
        shape_id=shape_id + 2,
    )

    # Layer 3: Bottom shadow edge
    shadow_height = height // 5
    shadow_top_y = height - shadow_height
    shadow_top_left_inset = left_inset * shadow_top_y // height
    shadow_top_right_inset = right_inset * shadow_top_y // height

    shadow_path = f'''<a:path w="{width}" h="{shadow_height}" xmlns:a="{NS['a']}">
    <a:moveTo><a:pt x="{shadow_top_left_inset}" y="0"/></a:moveTo>
    <a:lnTo><a:pt x="{width - shadow_top_right_inset}" y="0"/></a:lnTo>
    <a:lnTo><a:pt x="{width - right_inset}" y="{shadow_height}"/></a:lnTo>
    <a:lnTo><a:pt x="{left_inset}" y="{shadow_height}"/></a:lnTo>
    <a:close/>
</a:path>'''

    shadow_bounds = StageBounds(
        stage_index=bounds.stage_index,
        top=bounds.top + shadow_top_y,
        left=bounds.left + shadow_top_left_inset,
        width=width - shadow_top_left_inset - shadow_top_right_inset,
        height=shadow_height,
    )

    shadow_shape = generate_freeform_shape_xml(
        bounds=shadow_bounds,
        path_xml=shadow_path,
        fill_colors=[shadow_color],
        fill_type='solid',
        shape_name=f'{shape_name} Shadow',
        shape_id=shape_id + 3,
    )

    # Combine into group
    group_xml = generate_group_xml(
        x=bounds.left,
        y=bounds.top,
        width=width,
        height=height,
        children_xml=[main_shape, highlight_shape, shadow_shape],
        shape_name=shape_name,
        shape_id=shape_id,
    )

    return group_xml


def lighten_color(hex_color: str, factor: float = 0.3) -> str:
    """Lighten a hex color by a factor (0-1)."""
    hex_color = hex_color.lstrip('#').upper()
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)

    r = min(255, int(r + (255 - r) * factor))
    g = min(255, int(g + (255 - g) * factor))
    b = min(255, int(b + (255 - b) * factor))

    return f'{r:02X}{g:02X}{b:02X}'


def darken_color(hex_color: str, factor: float = 0.2) -> str:
    """Darken a hex color by a factor (0-1)."""
    hex_color = hex_color.lstrip('#').upper()
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)

    r = max(0, int(r * (1 - factor)))
    g = max(0, int(g * (1 - factor)))
    b = max(0, int(b * (1 - factor)))

    return f'{r:02X}{g:02X}{b:02X}'


# =============================================================================
# Test
# =============================================================================

if __name__ == "__main__":
    print("Testing freeform_generator...")

    # Test trapezoid path
    bounds = StageBounds(
        stage_index=1,
        top=2000000,
        left=3937000,
        width=4318000,
        height=1600000,
        top_left_x=3937000,
        top_right_x=8255000,
        bottom_left_x=4397000,
        bottom_right_x=7795000,
    )

    path = generate_trapezoid_path(bounds)
    assert '<a:moveTo>' in path
    assert '<a:lnTo>' in path
    assert '<a:close/>' in path
    print("  Trapezoid path: OK")

    # Test gradient fill
    gradient = generate_gradient_fill(['93C5FC', 'FE5260'], 90)
    assert '<a:gradFill' in gradient
    assert '93C5FC' in gradient
    assert 'FE5260' in gradient
    print("  Gradient fill: OK")

    # Test solid fill
    solid = generate_solid_fill('AABBCC')
    assert '<a:solidFill' in solid
    assert 'AABBCC' in solid
    print("  Solid fill: OK")

    # Test complete shape
    shape = generate_freeform_shape_xml(
        bounds=bounds,
        path_xml=path,
        fill_colors=['93C5FC', 'FE5260'],
        fill_type='gradient',
        shape_name='Stage 1 Shape',
        shape_id=100,
    )
    assert '<p:sp' in shape
    assert 'Stage 1 Shape' in shape
    assert '<a:custGeom>' in shape
    assert '<a:gradFill' in shape
    print("  Complete shape: OK")

    # Test connector line
    connector = generate_connector_line_xml(
        start_x=1000000,
        start_y=2000000,
        end_x=3000000,
        end_y=2000000,
        color='333333',
        shape_name='Stage 1 Connector',
    )
    assert '<p:cxnSp' in connector
    assert '333333' in connector
    print("  Connector line: OK")

    # Test text box
    text_box = generate_text_box_xml(
        x=1000000,
        y=2000000,
        width=2000000,
        height=500000,
        text='Hello World',
        font_name='Arial',
        font_size=2400,
        shape_name='Label',
    )
    assert '<p:sp' in text_box
    assert 'Hello World' in text_box
    assert 'txBox="1"' in text_box
    print("  Text box: OK")

    # Test group
    child1 = generate_text_box_xml(1000, 1000, 500, 200, 'Child 1', shape_name='C1')
    child2 = generate_text_box_xml(1000, 1200, 500, 200, 'Child 2', shape_name='C2')
    group = generate_group_xml(
        x=1000,
        y=1000,
        width=1000,
        height=400,
        children_xml=[child1, child2],
        shape_name='Test Group',
    )
    assert '<p:grpSp' in group
    assert 'Child 1' in group
    assert 'Child 2' in group
    assert 'chOff' in group
    print("  Group: OK")

    print("\nAll tests passed!")
