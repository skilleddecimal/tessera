#!/usr/bin/env python3
"""
Recreate a PPTX from extracted data using learned shapes.

This script uses the shape database to recreate freeform shapes
with their original geometry (SVG paths/polygon points).
"""

import sys
import re
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE, MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor
from lxml import etree

# Import database interface for learned shapes
try:
    from db_interface import get_db
    from enhanced_extraction import extract_polygon_points, compute_geometry_hash
    HAS_DB = True
except ImportError:
    HAS_DB = False
    print("Warning: db_interface not available, freeform shapes may not recreate properly")


def emu_to_inches(emu_val) -> float:
    if emu_val is None:
        return 0.0
    return emu_val / 914400


def sanitize_color(color: str) -> str:
    """
    Sanitize a color value for RGBColor.from_string().
    Removes # prefix and ensures valid 6-char hex.
    Returns None if invalid.
    """
    if not color:
        return None
    color = color.lstrip('#').upper()
    # Must be exactly 6 hex characters
    if len(color) == 6 and all(c in '0123456789ABCDEF' for c in color):
        return color
    return None


def get_color_from_xml(shape) -> str:
    """Extract any color from shape XML."""
    try:
        xml = shape._element.xml

        # Map common scheme colors to RGB
        scheme_map = {
            'accent1': '4472C4',  # Blue
            'accent2': 'ED7D31',  # Orange
            'accent3': 'A5A5A5',  # Gray
            'accent4': 'FFC000',  # Yellow
            'accent5': '5B9BD5',  # Light blue
            'accent6': '70AD47',  # Green
            'dk1': '000000',
            'dk2': '44546A',
            'lt1': 'FFFFFF',
            'lt2': 'E7E6E6',
        }

        # First check for gradient with scheme colors
        if '<a:gradFill' in xml:
            scheme_match = re.search(r'<a:gradFill.*?<a:schemeClr val="(\w+)"', xml, re.DOTALL)
            if scheme_match:
                return scheme_map.get(scheme_match.group(1), '4472C4')

        # Look for srgbClr (explicit RGB)
        matches = re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', xml)
        if matches:
            # Skip white/black if there are other colors
            for c in matches:
                if c.upper() not in ('FFFFFF', '000000'):
                    return c.upper()
            return matches[0].upper()

        # Look for schemeClr (theme color)
        scheme_match = re.search(r'schemeClr val="(\w+)"', xml)
        if scheme_match:
            return scheme_map.get(scheme_match.group(1), '4472C4')
    except:
        pass
    return ""


def get_gradient_colors(shape) -> list:
    """Extract gradient colors from shape."""
    colors = []
    try:
        xml = shape._element.xml
        # Find gradient stops
        stops = re.findall(r'<a:gs[^>]*>.*?<a:srgbClr val="([0-9A-Fa-f]{6})".*?</a:gs>', xml, re.DOTALL)
        colors = [s.upper() for s in stops]
    except:
        pass
    return colors


# =============================================================================
# Effect Application Functions (XML-based)
# =============================================================================
# These functions apply visual effects that python-pptx doesn't support natively.
# They manipulate the underlying OOXML structure directly.
# =============================================================================

# XML namespaces for DrawingML and PresentationML
DRAWINGML_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
PRESENTATIONML_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NSMAP = {'a': DRAWINGML_NS, 'p': PRESENTATIONML_NS}


def _get_or_create_spPr(shape):
    """Get or create the spPr (shape properties) element."""
    # In PPTX, shape properties are p:spPr (PresentationML namespace)
    spPr = shape._element.find('p:spPr', namespaces=NSMAP)
    if spPr is None:
        # Fallback to DrawingML namespace
        spPr = shape._element.find('a:spPr', namespaces=NSMAP)
    if spPr is None:
        # Try without namespace prefix (direct child)
        for child in shape._element:
            if child.tag.endswith('}spPr'):
                spPr = child
                break
    if spPr is None:
        # Last resort: create new spPr
        spPr = etree.SubElement(shape._element, '{%s}spPr' % PRESENTATIONML_NS)
    return spPr


def _get_or_create_effectLst(spPr):
    """Get or create the effectLst element within spPr."""
    effectLst = spPr.find('a:effectLst', namespaces=NSMAP)
    if effectLst is None:
        effectLst = etree.SubElement(spPr, '{%s}effectLst' % DRAWINGML_NS)
    return effectLst


def _points_to_emu(points: float) -> int:
    """Convert points to EMU (English Metric Units)."""
    return int(points * 12700)


def _degrees_to_ooxml(degrees: float) -> int:
    """Convert degrees to OOXML angle (60000ths of a degree)."""
    return int(degrees * 60000)


def _alpha_to_ooxml(alpha: float) -> int:
    """Convert alpha (0-1) to OOXML format (0-100000)."""
    return int(alpha * 100000)


def _position_to_ooxml(position: float) -> int:
    """Convert position (0-1) to OOXML format (0-100000)."""
    return int(position * 100000)


def apply_gradient_fill(shape, gradient_info: dict):
    """
    Apply multi-stop gradient fill from builder_config.

    Args:
        shape: The python-pptx shape object
        gradient_info: Dict with 'type', 'angle', 'stops' keys
    """
    if not gradient_info:
        return

    grad_type = gradient_info.get('type', 'none')
    if grad_type == 'none':
        return

    stops = gradient_info.get('stops', [])
    if not stops:
        return

    try:
        spPr = _get_or_create_spPr(shape)

        # Remove existing fill elements
        for fill_elem in spPr.findall('a:solidFill', namespaces=NSMAP):
            spPr.remove(fill_elem)
        for fill_elem in spPr.findall('a:gradFill', namespaces=NSMAP):
            spPr.remove(fill_elem)
        for fill_elem in spPr.findall('a:noFill', namespaces=NSMAP):
            spPr.remove(fill_elem)

        # Neutralize style fillRef to prevent theme override
        # Set fillRef idx="0" to indicate no fill from theme
        style = shape._element.find('p:style', namespaces=NSMAP)
        if style is not None:
            fillRef = style.find('a:fillRef', namespaces=NSMAP)
            if fillRef is not None:
                fillRef.set('idx', '0')
                # Remove any schemeClr child
                for child in list(fillRef):
                    fillRef.remove(child)

        # Create gradFill element - must be inserted BEFORE <a:ln> per OOXML spec
        gradFill = etree.Element('{%s}gradFill' % DRAWINGML_NS)
        gradFill.set('rotWithShape', '1')

        # Find the correct position to insert (before ln element)
        ln_elem = spPr.find('a:ln', namespaces=NSMAP)
        if ln_elem is not None:
            ln_index = list(spPr).index(ln_elem)
            spPr.insert(ln_index, gradFill)
        else:
            # No ln element, just append
            spPr.append(gradFill)

        # Create gradient stop list
        gsLst = etree.SubElement(gradFill, '{%s}gsLst' % DRAWINGML_NS)

        for stop in stops:
            gs = etree.SubElement(gsLst, '{%s}gs' % DRAWINGML_NS)
            position = stop.get('position', 0)
            gs.set('pos', str(_position_to_ooxml(position)))

            # Color
            color_str = stop.get('color', '000000').lstrip('#')
            srgbClr = etree.SubElement(gs, '{%s}srgbClr' % DRAWINGML_NS)
            srgbClr.set('val', color_str.upper())

            # Alpha (transparency)
            alpha = stop.get('alpha', 1.0)
            if alpha < 1.0:
                alphaElem = etree.SubElement(srgbClr, '{%s}alpha' % DRAWINGML_NS)
                alphaElem.set('val', str(_alpha_to_ooxml(alpha)))

        # Add gradient direction (linear, radial, or path)
        if grad_type == 'linear':
            angle = gradient_info.get('angle', 0)
            lin = etree.SubElement(gradFill, '{%s}lin' % DRAWINGML_NS)
            lin.set('ang', str(_degrees_to_ooxml(angle)))
            lin.set('scaled', '1')
        elif grad_type in ('radial', 'path'):
            # Both radial and path gradients use <a:path> element
            path_elem = etree.SubElement(gradFill, '{%s}path' % DRAWINGML_NS)
            path_elem.set('path', 'circle')
            fillToRect = etree.SubElement(path_elem, '{%s}fillToRect' % DRAWINGML_NS)
            # Use center coordinates from gradient_info if available
            center_x = int(gradient_info.get('center_x', 0.5) * 100000)
            center_y = int(gradient_info.get('center_y', 0.5) * 100000)
            fillToRect.set('l', str(center_x))
            fillToRect.set('t', str(center_y))
            fillToRect.set('r', str(center_x))
            fillToRect.set('b', str(center_y))
        else:
            # Default to linear gradient at 90 degrees (top to bottom)
            lin = etree.SubElement(gradFill, '{%s}lin' % DRAWINGML_NS)
            lin.set('ang', str(_degrees_to_ooxml(90)))
            lin.set('scaled', '1')
            fillToRect.set('r', '50000')
            fillToRect.set('b', '50000')

    except Exception as e:
        print(f"    Warning: Failed to apply gradient: {e}")


def apply_shadow(shape, shadow_info: dict):
    """
    Apply shadow effect via <a:outerShdw> or <a:innerShdw>.

    Args:
        shape: The python-pptx shape object
        shadow_info: Dict with shadow properties
    """
    if not shadow_info or not shadow_info.get('enabled'):
        return

    try:
        spPr = _get_or_create_spPr(shape)
        effectLst = _get_or_create_effectLst(spPr)

        shadow_type = shadow_info.get('type', 'outer')
        tag_name = 'outerShdw' if shadow_type == 'outer' else 'innerShdw'

        # Remove existing shadow
        for shdw in effectLst.findall('a:outerShdw', namespaces=NSMAP):
            effectLst.remove(shdw)
        for shdw in effectLst.findall('a:innerShdw', namespaces=NSMAP):
            effectLst.remove(shdw)

        # Create shadow element
        shdw = etree.SubElement(effectLst, '{%s}%s' % (DRAWINGML_NS, tag_name))

        # Blur radius (points to EMU)
        blur_radius = shadow_info.get('blur_radius', 4)
        shdw.set('blurRad', str(_points_to_emu(blur_radius)))

        # Distance (points to EMU)
        distance = shadow_info.get('distance', 3)
        shdw.set('dist', str(_points_to_emu(distance)))

        # Direction (degrees to OOXML angle)
        angle = shadow_info.get('angle', 45)
        shdw.set('dir', str(_degrees_to_ooxml(angle)))

        # Alignment
        shdw.set('algn', 'tl')

        # Shadow color with alpha
        color_str = shadow_info.get('color', '000000').lstrip('#')
        srgbClr = etree.SubElement(shdw, '{%s}srgbClr' % DRAWINGML_NS)
        srgbClr.set('val', color_str.upper())

        alpha = shadow_info.get('alpha', 0.5)
        alphaElem = etree.SubElement(srgbClr, '{%s}alpha' % DRAWINGML_NS)
        alphaElem.set('val', str(_alpha_to_ooxml(alpha)))

    except Exception as e:
        print(f"    Warning: Failed to apply shadow: {e}")


def apply_glow(shape, glow_info: dict):
    """
    Apply glow effect via <a:glow>.

    Args:
        shape: The python-pptx shape object
        glow_info: Dict with glow properties
    """
    if not glow_info or not glow_info.get('enabled'):
        return

    try:
        spPr = _get_or_create_spPr(shape)
        effectLst = _get_or_create_effectLst(spPr)

        # Remove existing glow
        for glow in effectLst.findall('a:glow', namespaces=NSMAP):
            effectLst.remove(glow)

        # Create glow element
        glow = etree.SubElement(effectLst, '{%s}glow' % DRAWINGML_NS)

        # Radius (points to EMU)
        radius = glow_info.get('radius', 5)
        glow.set('rad', str(_points_to_emu(radius)))

        # Glow color with alpha
        color_str = glow_info.get('color', 'FFFF00').lstrip('#')
        srgbClr = etree.SubElement(glow, '{%s}srgbClr' % DRAWINGML_NS)
        srgbClr.set('val', color_str.upper())

        alpha = glow_info.get('alpha', 0.6)
        alphaElem = etree.SubElement(srgbClr, '{%s}alpha' % DRAWINGML_NS)
        alphaElem.set('val', str(_alpha_to_ooxml(alpha)))

    except Exception as e:
        print(f"    Warning: Failed to apply glow: {e}")


def apply_soft_edges(shape, radius: float):
    """
    Apply soft edge effect via <a:softEdge>.

    Args:
        shape: The python-pptx shape object
        radius: Soft edge radius in points
    """
    if not radius or radius <= 0:
        return

    try:
        spPr = _get_or_create_spPr(shape)
        effectLst = _get_or_create_effectLst(spPr)

        # Remove existing soft edge
        for se in effectLst.findall('a:softEdge', namespaces=NSMAP):
            effectLst.remove(se)

        # Create soft edge element
        softEdge = etree.SubElement(effectLst, '{%s}softEdge' % DRAWINGML_NS)
        softEdge.set('rad', str(_points_to_emu(radius)))

    except Exception as e:
        print(f"    Warning: Failed to apply soft edges: {e}")


def apply_reflection(shape, reflection_info: dict):
    """
    Apply reflection effect via <a:reflection>.

    Args:
        shape: The python-pptx shape object
        reflection_info: Dict with reflection properties
    """
    if not reflection_info or not reflection_info.get('enabled'):
        return

    try:
        spPr = _get_or_create_spPr(shape)
        effectLst = _get_or_create_effectLst(spPr)

        # Remove existing reflection
        for ref in effectLst.findall('a:reflection', namespaces=NSMAP):
            effectLst.remove(ref)

        # Create reflection element
        reflection = etree.SubElement(effectLst, '{%s}reflection' % DRAWINGML_NS)

        # Blur radius
        blur_radius = reflection_info.get('blur_radius', 0)
        if blur_radius > 0:
            reflection.set('blurRad', str(_points_to_emu(blur_radius)))

        # Start and end alpha
        start_alpha = reflection_info.get('start_alpha', 0.5)
        end_alpha = reflection_info.get('end_alpha', 0.0)
        reflection.set('stA', str(_alpha_to_ooxml(start_alpha)))
        reflection.set('endA', str(_alpha_to_ooxml(end_alpha)))

        # Distance
        distance = reflection_info.get('distance', 0)
        reflection.set('dist', str(_points_to_emu(distance)))

        # Size (scaling factor)
        size = reflection_info.get('size', 0.5)
        reflection.set('sy', str(int(size * 100000)))

        # Direction and alignment
        reflection.set('dir', '5400000')  # 90 degrees down
        reflection.set('algn', 'bl')

    except Exception as e:
        print(f"    Warning: Failed to apply reflection: {e}")


def apply_fill_transparency(shape, alpha: float):
    """
    Apply transparency to the fill via <a:alpha>.

    Args:
        shape: The python-pptx shape object
        alpha: Opacity value 0.0 (transparent) to 1.0 (opaque)
    """
    if alpha >= 1.0:
        return

    try:
        spPr = _get_or_create_spPr(shape)

        # Find fill element (solidFill or gradFill)
        solidFill = spPr.find('a:solidFill', namespaces=NSMAP)
        if solidFill is not None:
            # Find color element
            srgbClr = solidFill.find('a:srgbClr', namespaces=NSMAP)
            if srgbClr is not None:
                # Remove existing alpha
                for a in srgbClr.findall('a:alpha', namespaces=NSMAP):
                    srgbClr.remove(a)
                # Add new alpha
                alphaElem = etree.SubElement(srgbClr, '{%s}alpha' % DRAWINGML_NS)
                alphaElem.set('val', str(_alpha_to_ooxml(alpha)))

    except Exception as e:
        print(f"    Warning: Failed to apply fill transparency: {e}")


def apply_flip(shape, flip_h: bool, flip_v: bool):
    """
    Apply flip transform via xfrm flipH/flipV attributes.

    Args:
        shape: The python-pptx shape object
        flip_h: Whether to flip horizontally
        flip_v: Whether to flip vertically
    """
    if not flip_h and not flip_v:
        return

    try:
        # Find xfrm element
        xfrm = shape._element.find('.//a:xfrm', namespaces=NSMAP)
        if xfrm is not None:
            if flip_h:
                xfrm.set('flipH', '1')
            if flip_v:
                xfrm.set('flipV', '1')

    except Exception as e:
        print(f"    Warning: Failed to apply flip: {e}")


def apply_3d_effects(shape, effect_3d_info: dict):
    """
    Apply 3D effects via <a:sp3d> and <a:scene3d>.

    Args:
        shape: The python-pptx shape object
        effect_3d_info: Dict with 3D effect properties
    """
    if not effect_3d_info or not effect_3d_info.get('enabled'):
        return

    try:
        spPr = _get_or_create_spPr(shape)

        # Remove existing 3D elements
        for sp3d in spPr.findall('a:sp3d', namespaces=NSMAP):
            spPr.remove(sp3d)
        for scene3d in spPr.findall('a:scene3d', namespaces=NSMAP):
            spPr.remove(scene3d)

        # Create scene3d for lighting
        scene3d = etree.SubElement(spPr, '{%s}scene3d' % DRAWINGML_NS)

        # Camera
        camera = etree.SubElement(scene3d, '{%s}camera' % DRAWINGML_NS)
        camera.set('prst', 'orthographicFront')

        # Light rig
        lightRig = etree.SubElement(scene3d, '{%s}lightRig' % DRAWINGML_NS)
        lighting = effect_3d_info.get('lighting', 'balanced')
        lighting_map = {
            'balanced': 'balanced',
            'bright': 'bright',
            'harsh': 'harsh',
            'soft': 'soft',
            'flat': 'flat',
        }
        lightRig.set('rig', lighting_map.get(lighting, 'balanced'))
        lightRig.set('dir', 'tl')

        # Create sp3d for shape 3D
        sp3d = etree.SubElement(spPr, '{%s}sp3d' % DRAWINGML_NS)

        # Extrusion depth
        depth = effect_3d_info.get('depth', 0)
        if depth > 0:
            extrusionClr = etree.SubElement(sp3d, '{%s}extrusionClr' % DRAWINGML_NS)
            srgbClr = etree.SubElement(extrusionClr, '{%s}srgbClr' % DRAWINGML_NS)
            srgbClr.set('val', '000000')
            sp3d.set('extrusionH', str(_points_to_emu(depth)))

        # Bevel
        bevel_type = effect_3d_info.get('bevel_type', 'none')
        if bevel_type and bevel_type != 'none':
            bevelT = etree.SubElement(sp3d, '{%s}bevelT' % DRAWINGML_NS)
            bevel_map = {
                'circle': 'circle',
                'relaxedInset': 'relaxedInset',
                'cross': 'cross',
                'angle': 'angle',
                'softRound': 'softRound',
                'convex': 'convex',
                'coolSlant': 'coolSlant',
            }
            bevelT.set('prst', bevel_map.get(bevel_type, 'circle'))

            bevel_width = effect_3d_info.get('bevel_width', 6)
            bevel_height = effect_3d_info.get('bevel_height', 6)
            bevelT.set('w', str(_points_to_emu(bevel_width)))
            bevelT.set('h', str(_points_to_emu(bevel_height)))

        # Material
        material = effect_3d_info.get('material', 'standard')
        material_map = {
            'standard': 'matte',
            'matte': 'matte',
            'plastic': 'plastic',
            'metal': 'metal',
            'clear': 'clear',
            'translucent': 'translucentPowder',
        }
        sp3d.set('prstMaterial', material_map.get(material, 'matte'))

    except Exception as e:
        print(f"    Warning: Failed to apply 3D effects: {e}")


def apply_all_effects(shape, builder_config: dict):
    """
    Apply all visual effects from learned shape builder_config.

    Args:
        shape: The python-pptx shape object
        builder_config: Dict containing gradient, effects, opacity, flip settings
    """
    if not builder_config:
        return

    # Apply gradient fill
    gradient = builder_config.get('gradient')
    if gradient and gradient.get('type') not in (None, 'none'):
        apply_gradient_fill(shape, gradient)

    # Apply shape effects
    effects = builder_config.get('effects', {})
    if effects:
        # Shadow
        shadow = effects.get('shadow')
        if shadow and shadow.get('enabled'):
            apply_shadow(shape, shadow)

        # Glow
        glow = effects.get('glow')
        if glow and glow.get('enabled'):
            apply_glow(shape, glow)

        # Soft edges
        soft_edges = effects.get('soft_edges', 0)
        if soft_edges and soft_edges > 0:
            apply_soft_edges(shape, soft_edges)

        # Reflection
        reflection = effects.get('reflection')
        if reflection and reflection.get('enabled'):
            apply_reflection(shape, reflection)

        # 3D effects
        effect_3d = effects.get('effect_3d')
        if effect_3d and effect_3d.get('enabled'):
            apply_3d_effects(shape, effect_3d)

    # Apply shape-level opacity (fill transparency)
    opacity = builder_config.get('opacity')
    if opacity is not None and opacity < 1.0:
        apply_fill_transparency(shape, opacity)

    # Apply transforms
    flip_h = builder_config.get('flip_h', False)
    flip_v = builder_config.get('flip_v', False)
    if flip_h or flip_v:
        apply_flip(shape, flip_h, flip_v)


def create_freeform_from_points(slide, points, left, top, width, height, fill_color=None):
    """
    Create a freeform shape from polygon points.

    The points are extracted from the PPTX XML and are in inches relative to
    the shape's own origin (0,0). The shape's actual position on the slide
    is given by left/top.

    Args:
        slide: The slide to add the shape to
        points: List of [x, y] points (in inches relative to shape origin 0,0)
        left, top, width, height: Position and size (Inches objects or EMU ints)
        fill_color: Hex color string (e.g., "4472C4")

    Returns:
        The created shape, or None if failed
    """
    if not points or len(points) < 3:
        return None

    try:
        # Filter out consecutive duplicate points
        valid_points = []
        for p in points:
            if valid_points and abs(p[0] - valid_points[-1][0]) < 0.001 and abs(p[1] - valid_points[-1][1]) < 0.001:
                continue
            valid_points.append(p)

        if len(valid_points) < 3:
            return None

        # Find bounding box of points
        min_x = min(p[0] for p in valid_points)
        min_y = min(p[1] for p in valid_points)
        max_x = max(p[0] for p in valid_points)
        max_y = max(p[1] for p in valid_points)

        # Check for degenerate shapes
        if max_x - min_x < 0.001 and max_y - min_y < 0.001:
            return None

        # Get shape position in inches
        pos_left = emu_to_inches(left) if isinstance(left, int) else left / Inches(1)
        pos_top = emu_to_inches(top) if isinstance(top, int) else top / Inches(1)

        # The FreeformBuilder uses a LOCAL coordinate system.
        # When we call convert_to_shape(origin_x, origin_y), it positions the shape at:
        #   origin_x + shape_offset_x, origin_y + shape_offset_y
        # where shape_offset_x/y are the minimum x/y from all drawing operations.
        #
        # To position the shape at (pos_left, pos_top) on the slide:
        # - We use points directly (they're already relative to shape origin)
        # - We set origin_x/y such that origin + min_point = desired slide position
        #
        # Key insight: vertices to add_line_segments are ABSOLUTE coordinates
        # in the local system, NOT offsets from the start position!

        # Start at first point (in local coordinates - inches converted to EMU)
        first_x = Inches(valid_points[0][0])
        first_y = Inches(valid_points[0][1])

        # Build the freeform starting at first point in local coords
        builder = slide.shapes.build_freeform(first_x, first_y, scale=1.0)

        # Add remaining points as ABSOLUTE coordinates in local system
        vertices = []
        for px, py in valid_points[1:]:
            vertices.append((Emu(Inches(px)), Emu(Inches(py))))

        if vertices:
            builder.add_line_segments(vertices, close=True)

        # Convert to shape with origin offset to position correctly on slide
        # The shape's top-left will be at: origin + min(all_points)
        # We want it at: (pos_left, pos_top)
        # So: origin = (pos_left, pos_top) - (min_x, min_y)
        # But actually, the builder calculates shape_offset from the min values
        # So we pass the slide position directly as origin
        freeform = builder.convert_to_shape(
            origin_x=Inches(pos_left),
            origin_y=Inches(pos_top)
        )

        # Apply fill
        if fill_color:
            color_hex = sanitize_color(fill_color)
            if color_hex:
                freeform.fill.solid()
                freeform.fill.fore_color.rgb = RGBColor.from_string(color_hex)

        # No outline
        freeform.line.fill.background()

        return freeform
    except Exception as e:
        print(f"    Warning: Failed to create freeform: {e}")
        return None


def get_shape_data_from_db(geometry_hash):
    """Look up a shape in the database by geometry hash."""
    if not HAS_DB:
        return None
    try:
        db = get_db()
        shape_id = f"learned_{geometry_hash}"
        return db.get_shape(shape_id)
    except:
        return None


def compute_shape_geometry_hash(shape):
    """Compute geometry hash for a shape to match against database."""
    if not HAS_DB:
        return None
    try:
        points = extract_polygon_points(shape)
        w = emu_to_inches(shape.width)
        h = emu_to_inches(shape.height)
        shape_type = str(shape.shape_type).split(".")[-1].lower()
        auto_type = ""
        try:
            auto_type = str(shape.auto_shape_type).split("(")[0].strip()
        except:
            pass

        data = {
            'w': w,
            'h': h,
            'path_points': points,
            'shape_type': shape_type,
            'auto_shape_type': auto_type,
        }
        return compute_geometry_hash(data)
    except:
        return None


def get_group_transform(group_shape):
    """Extract group coordinate transformation (chOff, chExt, scale)."""
    try:
        xml = group_shape._element.xml

        # Group position and size on slide
        gx = group_shape.left / 914400
        gy = group_shape.top / 914400
        gw = group_shape.width / 914400
        gh = group_shape.height / 914400

        # Extract child offset and extent from XML
        import re
        ch_off = re.search(r'<a:chOff x="(\d+)" y="(\d+)"', xml)
        ch_ext = re.search(r'<a:chExt cx="(\d+)" cy="(\d+)"', xml)

        if ch_off and ch_ext:
            choff_x = int(ch_off.group(1)) / 914400
            choff_y = int(ch_off.group(2)) / 914400
            chext_cx = int(ch_ext.group(1)) / 914400
            chext_cy = int(ch_ext.group(2)) / 914400

            scale_x = gw / chext_cx if chext_cx else 1
            scale_y = gh / chext_cy if chext_cy else 1

            return {
                'group_x': gx, 'group_y': gy,
                'choff_x': choff_x, 'choff_y': choff_y,
                'scale_x': scale_x, 'scale_y': scale_y
            }
    except:
        pass
    return None


def transform_child_coords(child_x, child_y, child_w, child_h, transform):
    """Transform child coordinates to slide coordinates using group transform."""
    if not transform:
        return child_x, child_y, child_w, child_h

    # Transform: slide_pos = group_pos + (child_pos - chOff) * scale
    slide_x = transform['group_x'] + (child_x - transform['choff_x']) * transform['scale_x']
    slide_y = transform['group_y'] + (child_y - transform['choff_y']) * transform['scale_y']
    slide_w = child_w * transform['scale_x']
    slide_h = child_h * transform['scale_y']

    return slide_x, slide_y, slide_w, slide_h


def recreate_shape_on_slide(slide, prs, shape, offset_x=0, offset_y=0, group_transform=None):
    """Recreate a single shape on the slide."""
    st = shape.shape_type
    x = emu_to_inches(shape.left) + offset_x
    y = emu_to_inches(shape.top) + offset_y
    w = emu_to_inches(shape.width)
    h = emu_to_inches(shape.height)

    # Store original dimensions for point scaling
    orig_w, orig_h = w, h

    # Apply group transformation if provided
    if group_transform:
        x, y, w, h = transform_child_coords(x, y, w, h, group_transform)

    left = Inches(x)
    top = Inches(y)
    width = Inches(w)
    height = Inches(h)

    # Skip tiny shapes
    if w < 0.05 or h < 0.05:
        return

    # Get color
    fill_color = get_color_from_xml(shape)
    gradient = get_gradient_colors(shape)

    # Get text
    text = ""
    font_size = 12
    font_bold = False
    font_color = "000000"
    text_align = None
    if shape.has_text_frame:
        text = shape.text_frame.text
        for para in shape.text_frame.paragraphs:
            # Get paragraph alignment
            if para.alignment is not None:
                text_align = para.alignment
            for run in para.runs:
                if run.font.size:
                    font_size = run.font.size.pt
                font_bold = bool(run.font.bold)
                try:
                    if run.font.color.rgb:
                        font_color = str(run.font.color.rgb)
                except:
                    pass

    try:
        if st == MSO_SHAPE_TYPE.GROUP:
            # Get group coordinate transformation
            transform = get_group_transform(shape)
            # Recurse into group with transformation
            for child in shape.shapes:
                recreate_shape_on_slide(slide, prs, child, 0, 0, transform)

        elif st == MSO_SHAPE_TYPE.TEXT_BOX:
            txBox = slide.shapes.add_textbox(left, top, width, height)
            tf = txBox.text_frame
            tf.word_wrap = True
            if text:
                p = tf.paragraphs[0]
                p.text = text
                p.font.size = Pt(font_size)
                p.font.bold = font_bold
                # Apply text alignment
                if text_align is not None:
                    p.alignment = text_align
                if font_color:
                    try:
                        p.font.color.rgb = RGBColor.from_string(font_color)
                    except:
                        pass

        elif st == MSO_SHAPE_TYPE.AUTO_SHAPE:
            # Map shape type
            auto_type = str(getattr(shape, 'auto_shape_type', 'OVAL'))
            shape_map = {
                'OVAL': MSO_SHAPE.OVAL,
                'RECTANGLE': MSO_SHAPE.RECTANGLE,
                'ROUNDED_RECTANGLE': MSO_SHAPE.ROUNDED_RECTANGLE,
            }
            mso_shape = MSO_SHAPE.OVAL
            for key, val in shape_map.items():
                if key in auto_type:
                    mso_shape = val
                    break

            new_shape = slide.shapes.add_shape(mso_shape, left, top, width, height)

            # Apply gradient or solid fill
            if gradient and len(gradient) >= 2:
                # Use first gradient color as solid (python-pptx gradient support is limited)
                color_hex = sanitize_color(gradient[0])
                if color_hex:
                    new_shape.fill.solid()
                    new_shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)
            elif fill_color:
                color_hex = sanitize_color(fill_color)
                if color_hex:
                    new_shape.fill.solid()
                    new_shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # No line
            new_shape.line.fill.background()

        elif st == MSO_SHAPE_TYPE.FREEFORM:
            # Try to recreate from learned shape data
            created = False

            # Calculate scale factors for points if group transform applied
            scale_x = w / orig_w if orig_w > 0 else 1.0
            scale_y = h / orig_h if orig_h > 0 else 1.0

            if HAS_DB:
                # Compute geometry hash to look up in database
                geom_hash = compute_shape_geometry_hash(shape)
                if geom_hash:
                    learned_shape = get_shape_data_from_db(geom_hash)
                    if learned_shape and learned_shape.points:
                        # Scale points if transform applied
                        points = learned_shape.points
                        if scale_x != 1.0 or scale_y != 1.0:
                            points = [[p[0] * scale_x, p[1] * scale_y] for p in points]
                        # Use stored polygon points
                        new_shape = create_freeform_from_points(
                            slide,
                            points,
                            left, top, width, height,
                            fill_color or (learned_shape.builder_config or {}).get('fill_color')
                        )
                        if new_shape:
                            created = True
                            print(f"    Recreated freeform from DB: {learned_shape.name}")
                            # Apply visual effects from builder_config
                            if learned_shape.builder_config:
                                apply_all_effects(new_shape, learned_shape.builder_config)

            if not created:
                # Try to extract points directly from the shape
                try:
                    points = extract_polygon_points(shape) if HAS_DB else []
                    if points and len(points) >= 3:
                        # Scale points if transform applied
                        if scale_x != 1.0 or scale_y != 1.0:
                            points = [[p[0] * scale_x, p[1] * scale_y] for p in points]
                        new_shape = create_freeform_from_points(
                            slide, points, left, top, width, height, fill_color
                        )
                        if new_shape:
                            created = True
                            print(f"    Recreated freeform from direct extraction")
                except:
                    pass

            if not created:
                # Fallback: Create rectangle approximation
                new_shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
                color_hex = sanitize_color(fill_color) if fill_color else None
                if color_hex:
                    new_shape.fill.solid()
                    new_shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)
                else:
                    new_shape.fill.background()
                new_shape.line.fill.background()
                print(f"    Fallback: rectangle for freeform at ({x:.1f},{y:.1f})")

        elif st == MSO_SHAPE_TYPE.PICTURE:
            # Can't easily recreate images, skip or placeholder
            pass

    except Exception as e:
        print(f"    Warning: {st} error: {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# Text Zone Functions
# ═══════════════════════════════════════════════════════════════════════════════

def scale_text_zones(
    zones: List[Dict],
    original_stage_count: int,
    new_stage_count: int,
    new_stage_positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
    slide_width: float,
    slide_height: float
) -> List[Dict]:
    """
    Scale text zones proportionally when stage count changes.

    Args:
        zones: List of TextZone dictionaries
        original_stage_count: Original number of stages
        new_stage_count: New number of stages
        new_stage_positions: List of ((x, y), (w, h)) tuples for new stage positions
        slide_width: Slide width in inches
        slide_height: Slide height in inches

    Returns:
        List of scaled TextZone dictionaries
    """
    if not zones:
        return []

    scaled_zones = []

    for zone in zones:
        zone_copy = zone.copy()
        stage_index = zone.get('stage_index')

        if stage_index is None:
            # Global zone (title, subtitle, freeform) - keep absolute position
            # but recalculate relative bounds
            zone_copy['rel_x'] = zone['x'] / slide_width if slide_width > 0 else 0
            zone_copy['rel_y'] = zone['y'] / slide_height if slide_height > 0 else 0
            zone_copy['rel_width'] = zone['width'] / slide_width if slide_width > 0 else 0
            zone_copy['rel_height'] = zone['height'] / slide_height if slide_height > 0 else 0
            scaled_zones.append(zone_copy)

        elif stage_index < new_stage_count and stage_index < len(new_stage_positions):
            # Stage-associated zone - scale to new stage position
            new_pos, new_size = new_stage_positions[stage_index]
            stage_x, stage_y = new_pos
            stage_w, stage_h = new_size

            # Calculate zone position relative to its stage
            # Use relative offset from original stage position
            original_rel_x = zone.get('rel_x', 0)
            original_rel_y = zone.get('rel_y', 0)

            # Scale zone height proportionally to stage count change
            scale_factor = original_stage_count / new_stage_count if new_stage_count > 0 else 1

            # For vertical funnels: zone moves with its stage's Y position
            # Zone X stays centered or follows stage X
            zone_copy['x'] = stage_x + (zone['width'] * 0.1)  # Small offset from stage left
            zone_copy['y'] = stage_y + (stage_h * 0.1)  # Small offset from stage top
            zone_copy['height'] = min(zone['height'] * scale_factor, stage_h * 0.8)

            # Update relative bounds
            zone_copy['rel_x'] = zone_copy['x'] / slide_width if slide_width > 0 else 0
            zone_copy['rel_y'] = zone_copy['y'] / slide_height if slide_height > 0 else 0
            zone_copy['rel_width'] = zone_copy['width'] / slide_width if slide_width > 0 else 0
            zone_copy['rel_height'] = zone_copy['height'] / slide_height if slide_height > 0 else 0

            # Adjust max_chars based on new dimensions
            zone_copy['max_chars'] = int(zone.get('max_chars', 100) * scale_factor)

            scaled_zones.append(zone_copy)
        # Skip zones for stages that don't exist in new layout

    return scaled_zones


def create_text_zone_textbox(slide, zone: Dict, content: str = None):
    """
    Create a textbox on the slide for a text zone.

    Args:
        slide: The PPTX slide object
        zone: TextZone dictionary
        content: Optional text content (uses zone's original_text if not provided)

    Returns:
        The created textbox shape, or None if creation failed
    """
    try:
        # Get position and size
        x = Inches(zone.get('x', 0))
        y = Inches(zone.get('y', 0))
        width = Inches(zone.get('width', 1))
        height = Inches(zone.get('height', 0.5))

        # Create textbox
        txBox = slide.shapes.add_textbox(x, y, width, height)
        tf = txBox.text_frame
        tf.word_wrap = True

        # Get content
        text = content if content is not None else zone.get('original_text', '')

        # Set text
        p = tf.paragraphs[0]
        p.text = text

        # Apply font styling
        font_size = zone.get('max_font_size', 12)
        font_family = zone.get('font_family', 'Arial')
        font_color = zone.get('font_color')
        font_weight = zone.get('font_weight', 'normal')

        p.font.size = Pt(font_size)
        if font_family:
            p.font.name = font_family
        if font_weight == 'bold':
            p.font.bold = True
        if font_color:
            # Remove '#' if present
            color_hex = font_color.lstrip('#')
            try:
                p.font.color.rgb = RGBColor.from_string(color_hex)
            except Exception:
                pass

        # Apply alignment
        alignment = zone.get('alignment', 'left')
        if alignment == 'center':
            p.alignment = PP_ALIGN.CENTER
        elif alignment == 'right':
            p.alignment = PP_ALIGN.RIGHT
        else:
            p.alignment = PP_ALIGN.LEFT

        return txBox

    except Exception as e:
        print(f"    Warning: Failed to create text zone: {e}")
        return None


def create_all_text_zones(slide, zones: List[Dict], content_map: Dict[str, str] = None):
    """
    Create textboxes for all text zones on a slide.

    Args:
        slide: The PPTX slide object
        zones: List of TextZone dictionaries
        content_map: Optional dict mapping zone_id to content text

    Returns:
        Number of textboxes created
    """
    created = 0
    content_map = content_map or {}

    for zone in zones:
        zone_id = zone.get('zone_id', '')
        content = content_map.get(zone_id)
        textbox = create_text_zone_textbox(slide, zone, content)
        if textbox:
            created += 1

    return created


def recreate_pptx(source_path: str, output_path: str):
    """Recreate a PPTX from source."""
    print(f"Source: {source_path}")
    print(f"Output: {output_path}")

    src = Presentation(source_path)

    # Create new presentation with same dimensions
    prs = Presentation()
    prs.slide_width = src.slide_width
    prs.slide_height = src.slide_height

    blank_layout = prs.slide_layouts[6]

    for slide_idx, src_slide in enumerate(src.slides, 1):
        print(f"\nSlide {slide_idx}:")

        slide = prs.slides.add_slide(blank_layout)

        # Background
        try:
            bg_color = get_color_from_xml(src_slide.background)
            if bg_color and bg_color != 'FFFFFF':
                slide.background.fill.solid()
                slide.background.fill.fore_color.rgb = RGBColor.from_string(bg_color)
        except:
            pass

        # Recreate shapes
        shape_count = 0
        for shape in src_slide.shapes:
            recreate_shape_on_slide(slide, prs, shape)
            shape_count += 1

        print(f"  Processed {shape_count} top-level shapes")

    # Save
    prs.save(output_path)
    print(f"\nSaved: {output_path}")


def add_speaker_notes(slide, speaker_notes) -> None:
    """
    Add speaker notes to a PowerPoint slide.

    Args:
        slide: pptx Slide object
        speaker_notes: SpeakerNotes object or dict with:
            - talking_points: List[str]
            - transition_to_next: Optional[str]
            - key_insight: Optional[str]
            - anticipated_questions: Optional[List[Dict[str, str]]]
    """
    if not speaker_notes:
        return

    # Handle both dict and dataclass
    if hasattr(speaker_notes, 'talking_points'):
        talking_points = speaker_notes.talking_points or []
        transition = speaker_notes.transition_to_next
        key_insight = speaker_notes.key_insight
        questions = speaker_notes.anticipated_questions or []
    else:
        talking_points = speaker_notes.get('talking_points', [])
        transition = speaker_notes.get('transition_to_next')
        key_insight = speaker_notes.get('key_insight')
        questions = speaker_notes.get('anticipated_questions', [])

    notes_text = []

    # Key insight first (the main takeaway)
    if key_insight:
        notes_text.append(f"KEY INSIGHT: {key_insight}")
        notes_text.append("")

    # Talking points
    if talking_points:
        notes_text.append("TALKING POINTS:")
        for point in talking_points:
            notes_text.append(f"  \u2022 {point}")
        notes_text.append("")

    # Transition
    if transition:
        notes_text.append(f"TRANSITION: {transition}")
        notes_text.append("")

    # Q&A prep
    if questions:
        notes_text.append("ANTICIPATED QUESTIONS:")
        for qa in questions:
            if isinstance(qa, dict):
                q = qa.get('question', '')
                a = qa.get('answer', '')
                notes_text.append(f"  Q: {q}")
                notes_text.append(f"  A: {a}")
                notes_text.append("")

    # Add to slide's notes
    if notes_text:
        try:
            notes_slide = slide.notes_slide
            notes_frame = notes_slide.notes_text_frame
            notes_frame.text = "\n".join(notes_text)
        except Exception as e:
            print(f"[SpeakerNotes] Could not add notes: {e}")


def format_speaker_notes_text(speaker_notes) -> str:
    """
    Format speaker notes as plain text for display or storage.

    Args:
        speaker_notes: SpeakerNotes object or dict

    Returns:
        Formatted string of speaker notes
    """
    if not speaker_notes:
        return ""

    # Handle both dict and dataclass
    if hasattr(speaker_notes, 'talking_points'):
        talking_points = speaker_notes.talking_points or []
        transition = speaker_notes.transition_to_next
        key_insight = speaker_notes.key_insight
        questions = speaker_notes.anticipated_questions or []
    else:
        talking_points = speaker_notes.get('talking_points', [])
        transition = speaker_notes.get('transition_to_next')
        key_insight = speaker_notes.get('key_insight')
        questions = speaker_notes.get('anticipated_questions', [])

    lines = []

    if key_insight:
        lines.append(f"Key Insight: {key_insight}")

    if talking_points:
        lines.append("Talking Points:")
        for point in talking_points:
            lines.append(f"  - {point}")

    if transition:
        lines.append(f"Transition: {transition}")

    if questions:
        lines.append("Q&A Prep:")
        for qa in questions:
            if isinstance(qa, dict):
                lines.append(f"  Q: {qa.get('question', '')}")
                lines.append(f"  A: {qa.get('answer', '')}")

    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python recreate_pptx.py <source.pptx> [output.pptx]")
        sys.exit(1)

    source = sys.argv[1]
    output = sys.argv[2] if len(sys.argv) > 2 else source.replace(".pptx", "_recreated.pptx")

    recreate_pptx(source, output)
