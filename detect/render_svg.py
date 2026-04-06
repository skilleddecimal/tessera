"""Rich SVG renderer for detection results.

Renders actual shape geometry (preset shapes and custom freeform paths),
original fill colors (solid + gradients), outlines, shadows, text with
real fonts/colors/sizes, and detection role overlays. Produces a single
SVG file viewable in any browser.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from .types import BBox, DetectionResult, ElementRecord

# OOXML namespaces
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

# ---------------------------------------------------------------------------
#  Role color scheme
# ---------------------------------------------------------------------------

_STAGE_COLORS = [
    '#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4',
    '#FFEAA7', '#DDA0DD', '#98D8C8', '#F7DC6F',
    '#BB8FCE', '#85C1E9', '#F8C471', '#82E0AA',
]

_ROLE_STYLES = {
    'stage':     {'stroke_dash': '', 'fill_opacity': 0.20, 'stroke_width_mult': 2.5},
    'companion': {'stroke_dash': '6,3', 'fill_opacity': 0.0, 'stroke_width_mult': 1.5},
    'connector': {'stroke_dash': '3,3', 'fill_opacity': 0.0, 'stroke_width_mult': 1.5},
    'fixed':     {'stroke_dash': '2,4', 'fill_opacity': 0.0, 'stroke_width_mult': 1.0},
}


# ---------------------------------------------------------------------------
#  Color extraction from OOXML XML
# ---------------------------------------------------------------------------

def _extract_fill_color(xml_el: Any, theme_map: Optional[Dict[str, str]] = None
                        ) -> Optional[str]:
    """Extract the primary fill color as #RRGGBB from an OOXML shape element."""
    if xml_el is None:
        return None

    # Find spPr (shape properties) — works for sp, cxnSp, pic
    sp_pr = xml_el.find(f'{{{P}}}spPr')
    if sp_pr is None:
        sp_pr = xml_el.find(f'{{{A}}}spPr')
    if sp_pr is None:
        # Try inside grpSpPr
        sp_pr = xml_el.find(f'{{{P}}}grpSpPr')
    if sp_pr is None:
        return None

    # Solid fill
    solid = sp_pr.find(f'{{{A}}}solidFill')
    if solid is not None:
        return _color_from_fill_element(solid, theme_map)

    # Gradient fill — use first stop color
    grad = sp_pr.find(f'{{{A}}}gradFill')
    if grad is not None:
        gs_lst = grad.find(f'{{{A}}}gsLst')
        if gs_lst is not None:
            first_gs = gs_lst.find(f'{{{A}}}gs')
            if first_gs is not None:
                return _color_from_fill_element(first_gs, theme_map)

    return None


def _color_from_fill_element(el: Any,
                             theme_map: Optional[Dict[str, str]] = None,
                             ) -> Optional[str]:
    """Extract color from a fill container (solidFill, gs stop, etc.)."""
    # srgbClr — direct RGB
    srgb = el.find(f'{{{A}}}srgbClr')
    if srgb is not None:
        val = srgb.get('val', '')
        if len(val) == 6:
            return f'#{val}'

    # schemeClr — theme color (resolve from actual theme, fall back to defaults)
    scheme = el.find(f'{{{A}}}schemeClr')
    if scheme is not None:
        val = scheme.get('val', '')
        if theme_map and val in theme_map:
            hex_val = theme_map[val]
        else:
            hex_val = _SCHEME_COLOR_DEFAULTS_RAW.get(val, '888888')
        # Apply color modifiers (tint, shade)
        hex_val = _apply_svg_color_modifiers(hex_val, scheme)
        return f'#{hex_val}'

    # sysClr
    sys_clr = el.find(f'{{{A}}}sysClr')
    if sys_clr is not None:
        last = sys_clr.get('lastClr', '')
        if len(last) == 6:
            return f'#{last}'

    return None


def _apply_svg_color_modifiers(hex_color: str, scheme_el: Any) -> str:
    """Apply OOXML tint/shade modifiers for SVG rendering."""
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)

    tint_el = scheme_el.find(f'{{{A}}}tint')
    if tint_el is not None:
        t = int(tint_el.get('val', '100000')) / 100000.0
        r = int(r * t + 255 * (1 - t))
        g = int(g * t + 255 * (1 - t))
        b = int(b * t + 255 * (1 - t))

    shade_el = scheme_el.find(f'{{{A}}}shade')
    if shade_el is not None:
        s = int(shade_el.get('val', '100000')) / 100000.0
        r = int(r * s)
        g = int(g * s)
        b = int(b * s)

    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    return f'{r:02X}{g:02X}{b:02X}'


def _extract_outline(xml_el: Any) -> Tuple[Optional[str], float]:
    """Extract outline color and width from shape.

    Returns (color_hex_or_None, width_in_emu).
    """
    sp_pr = xml_el.find(f'{{{P}}}spPr')
    if sp_pr is None:
        sp_pr = xml_el.find(f'{{{A}}}spPr')
    if sp_pr is None:
        return None, 0

    ln = sp_pr.find(f'{{{A}}}ln')
    if ln is None:
        return None, 0

    w = float(ln.get('w', 0))  # EMU

    # Check for noFill on the line
    if ln.find(f'{{{A}}}noFill') is not None:
        return None, w

    solid = ln.find(f'{{{A}}}solidFill')
    if solid is not None:
        color = _color_from_fill_element(solid)
        return color, w

    return None, w


# Common scheme color fallbacks (PowerPoint default theme approximations)
_SCHEME_COLOR_DEFAULTS_RAW = {
    'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
    'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
    'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
    'hlink': '0563C1', 'folHlink': '954F72',
    'tx1': '000000', 'tx2': '44546A', 'bg1': 'FFFFFF', 'bg2': 'E7E6E6',
}


# ---------------------------------------------------------------------------
#  Geometry → SVG path conversion
# ---------------------------------------------------------------------------

def _custgeom_to_svg_path(xml_el: Any, bbox: BBox, scale: float,
                          rotation: float = 0.0) -> Optional[str]:
    """Convert OOXML custom geometry (a:custGeom) to SVG path d="" string."""
    sp_pr = xml_el.find(f'{{{P}}}spPr')
    if sp_pr is None:
        sp_pr = xml_el.find(f'{{{A}}}spPr')
    if sp_pr is None:
        return None

    cust_geom = sp_pr.find(f'{{{A}}}custGeom')
    if cust_geom is None:
        return None

    path_lst = cust_geom.find(f'{{{A}}}pathLst')
    if path_lst is None:
        return None

    svg_parts = []

    for path_el in path_lst.findall(f'{{{A}}}path'):
        # Path coordinate space
        path_w = int(path_el.get('w', bbox.cx)) or bbox.cx
        path_h = int(path_el.get('h', bbox.cy)) or bbox.cy

        if path_w == 0 or path_h == 0:
            continue

        # Scale from path space → slide EMU → SVG pixels
        sx = (bbox.cx / path_w) * scale
        sy = (bbox.cy / path_h) * scale
        ox = bbox.x * scale
        oy = bbox.y * scale

        for cmd in path_el:
            tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag

            if tag == 'moveTo':
                pt = cmd.find(f'{{{A}}}pt')
                if pt is not None:
                    x = float(pt.get('x', 0)) * sx + ox
                    y = float(pt.get('y', 0)) * sy + oy
                    svg_parts.append(f'M{x:.1f},{y:.1f}')

            elif tag == 'lnTo':
                pt = cmd.find(f'{{{A}}}pt')
                if pt is not None:
                    x = float(pt.get('x', 0)) * sx + ox
                    y = float(pt.get('y', 0)) * sy + oy
                    svg_parts.append(f'L{x:.1f},{y:.1f}')

            elif tag == 'cubicBezTo':
                pts = cmd.findall(f'{{{A}}}pt')
                if len(pts) >= 3:
                    coords = []
                    for pt in pts[:3]:
                        x = float(pt.get('x', 0)) * sx + ox
                        y = float(pt.get('y', 0)) * sy + oy
                        coords.append(f'{x:.1f},{y:.1f}')
                    svg_parts.append(f'C{" ".join(coords)}')

            elif tag == 'quadBezTo':
                pts = cmd.findall(f'{{{A}}}pt')
                if len(pts) >= 2:
                    coords = []
                    for pt in pts[:2]:
                        x = float(pt.get('x', 0)) * sx + ox
                        y = float(pt.get('y', 0)) * sy + oy
                        coords.append(f'{x:.1f},{y:.1f}')
                    svg_parts.append(f'Q{" ".join(coords)}')

            elif tag == 'arcTo':
                # OOXML arcTo uses wR, hR, stAng, swAng
                # Convert to SVG arc approximation
                wr = float(cmd.get('wR', 0)) * sx
                hr = float(cmd.get('hR', 0)) * sy
                st_ang = float(cmd.get('stAng', 0)) / 60000.0  # 60000ths of a degree
                sw_ang = float(cmd.get('swAng', 0)) / 60000.0
                if wr > 0 and hr > 0:
                    # Approximate: compute endpoint
                    end_ang_rad = math.radians(st_ang + sw_ang)
                    # Use large-arc and sweep flags
                    large_arc = 1 if abs(sw_ang) > 180 else 0
                    sweep = 1 if sw_ang > 0 else 0
                    # We need the endpoint — approximate from last point
                    # This is a simplification; full arc conversion is complex
                    svg_parts.append(f'A{wr:.1f},{hr:.1f} 0 {large_arc},{sweep} ')

            elif tag == 'close':
                svg_parts.append('Z')

    return ' '.join(svg_parts) if svg_parts else None


def _preset_to_svg(preset: str, bbox: BBox, scale: float,
                   adj_params: dict = None) -> str:
    """Convert a preset geometry name to SVG element string.

    Returns raw SVG element (rect, ellipse, polygon, or path).
    Uses bounding box for positioning. Returns '' if unknown preset.
    adj_params: Optional OOXML adjustment parameters for arc angles etc.
        Accepts either dict {name: value} or list [{name, fmla, value}, ...].
    """
    # Normalize adj_params: flatten.py stores as list of dicts,
    # genome.py stores as dict keyed by name. Convert to dict.
    if isinstance(adj_params, list):
        adj_params = {
            p['name']: p.get('value', 0) for p in adj_params
            if isinstance(p, dict) and 'name' in p and p.get('value') is not None
        }

    x = bbox.x * scale
    y = bbox.y * scale
    w = bbox.cx * scale
    h = bbox.cy * scale

    if w < 1 or h < 1:
        return ''

    if preset in ('rect', '', None):
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" {{style}}/>'

    if preset == 'roundRect':
        rx = min(w, h) * 0.1
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'rx="{rx:.1f}" {{style}}/>')

    if preset == 'ellipse':
        cx = x + w / 2
        cy = y + h / 2
        return f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{w/2:.1f}" ry="{h/2:.1f}" {{style}}/>'

    if preset == 'donut':
        cx_c = x + w / 2
        cy_c = y + h / 2
        rx_o, ry_o = w / 2, h / 2
        rx_i, ry_i = w * 0.3, h * 0.3  # inner ~60% of outer
        # SVG path: outer circle CW, inner circle CCW (fill-rule evenodd)
        d = (f'M{cx_c - rx_o:.1f},{cy_c:.1f} '
             f'A{rx_o:.1f},{ry_o:.1f} 0 1,1 {cx_c + rx_o:.1f},{cy_c:.1f} '
             f'A{rx_o:.1f},{ry_o:.1f} 0 1,1 {cx_c - rx_o:.1f},{cy_c:.1f} Z '
             f'M{cx_c - rx_i:.1f},{cy_c:.1f} '
             f'A{rx_i:.1f},{ry_i:.1f} 0 1,0 {cx_c + rx_i:.1f},{cy_c:.1f} '
             f'A{rx_i:.1f},{ry_i:.1f} 0 1,0 {cx_c - rx_i:.1f},{cy_c:.1f} Z')
        return f'<path d="{d}" fill-rule="evenodd" {{style}}/>'

    if preset == 'triangle':
        pts = f'{x + w/2:.1f},{y:.1f} {x + w:.1f},{y + h:.1f} {x:.1f},{y + h:.1f}'
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'diamond':
        pts = (f'{x + w/2:.1f},{y:.1f} {x + w:.1f},{y + h/2:.1f} '
               f'{x + w/2:.1f},{y + h:.1f} {x:.1f},{y + h/2:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'hexagon':
        dx = w * 0.25
        pts = (f'{x + dx:.1f},{y:.1f} {x + w - dx:.1f},{y:.1f} '
               f'{x + w:.1f},{y + h/2:.1f} {x + w - dx:.1f},{y + h:.1f} '
               f'{x + dx:.1f},{y + h:.1f} {x:.1f},{y + h/2:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'chevron':
        notch = w * 0.2
        pts = (f'{x:.1f},{y:.1f} {x + w - notch:.1f},{y:.1f} '
               f'{x + w:.1f},{y + h/2:.1f} {x + w - notch:.1f},{y + h:.1f} '
               f'{x:.1f},{y + h:.1f} {x + notch:.1f},{y + h/2:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'trapezoid':
        inset = w * 0.15
        pts = (f'{x + inset:.1f},{y:.1f} {x + w - inset:.1f},{y:.1f} '
               f'{x + w:.1f},{y + h:.1f} {x:.1f},{y + h:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset in ('rightArrow', 'notchedRightArrow'):
        shaft_h = h * 0.4
        shaft_top = y + (h - shaft_h) / 2
        head_x = x + w * 0.65
        pts = (f'{x:.1f},{shaft_top:.1f} {head_x:.1f},{shaft_top:.1f} '
               f'{head_x:.1f},{y:.1f} {x + w:.1f},{y + h/2:.1f} '
               f'{head_x:.1f},{y + h:.1f} {head_x:.1f},{shaft_top + shaft_h:.1f} '
               f'{x:.1f},{shaft_top + shaft_h:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'leftArrow':
        shaft_h = h * 0.4
        shaft_top = y + (h - shaft_h) / 2
        head_x = x + w * 0.35
        pts = (f'{x + w:.1f},{shaft_top:.1f} {head_x:.1f},{shaft_top:.1f} '
               f'{head_x:.1f},{y:.1f} {x:.1f},{y + h/2:.1f} '
               f'{head_x:.1f},{y + h:.1f} {head_x:.1f},{shaft_top + shaft_h:.1f} '
               f'{x + w:.1f},{shaft_top + shaft_h:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'pentagon':
        pts = (f'{x + w/2:.1f},{y:.1f} {x + w:.1f},{y + h*0.38:.1f} '
               f'{x + w*0.81:.1f},{y + h:.1f} {x + w*0.19:.1f},{y + h:.1f} '
               f'{x:.1f},{y + h*0.38:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'octagon':
        d = min(w, h) * 0.29
        pts = (f'{x + d:.1f},{y:.1f} {x + w - d:.1f},{y:.1f} '
               f'{x + w:.1f},{y + d:.1f} {x + w:.1f},{y + h - d:.1f} '
               f'{x + w - d:.1f},{y + h:.1f} {x + d:.1f},{y + h:.1f} '
               f'{x:.1f},{y + h - d:.1f} {x:.1f},{y + d:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset in ('star5', 'star4', 'star6'):
        n = int(preset[4:])
        return _star_polygon(x, y, w, h, n)

    if preset == 'parallelogram':
        skew = w * 0.2
        pts = (f'{x + skew:.1f},{y:.1f} {x + w:.1f},{y:.1f} '
               f'{x + w - skew:.1f},{y + h:.1f} {x:.1f},{y + h:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset in ('circularArrow', 'blockArc'):
        # Thick arc shape — draw as annular sector
        cx_c = x + w / 2
        cy_c = y + h / 2
        rx_o, ry_o = w / 2, h / 2
        # Inner radius from adj params or default 70% of outer.
        # For circularArrow, adj2 controls arrowhead angle (not inner radius),
        # so use adj1 for inner radius when available, else default to 0.7.
        inner_frac = 0.7
        if adj_params and 'adj1' in adj_params and preset == 'blockArc':
            inner_frac = min(adj_params['adj1'] / 100000.0, 0.95)
            inner_frac = max(inner_frac, 0.3)
        elif adj_params and 'adj5' in adj_params:
            # Some blockArc variants use adj5 for inner radius
            inner_frac = min(adj_params['adj5'] / 100000.0, 0.95)
            inner_frac = max(inner_frac, 0.3)
        rx_i, ry_i = rx_o * inner_frac, ry_o * inner_frac
        # Arc angles from adj params.
        # OOXML: 60000ths of a degree, 0=east, positive=clockwise.
        # For circularArrow: adj3=START angle, adj4=END angle (NOT sweep).
        # For blockArc: adj3=start, adj4=end as well.
        if adj_params and 'adj3' in adj_params and 'adj4' in adj_params:
            start_deg = adj_params['adj3'] / 60000.0
            end_deg = adj_params['adj4'] / 60000.0
            # Compute shortest arc between start and end
            sweep_deg = (end_deg - start_deg) % 360
            if sweep_deg > 180:
                sweep_deg = sweep_deg - 360
            start_rad = math.radians(start_deg)
            end_rad = math.radians(start_deg + sweep_deg)
        else:
            # Default arc: top half
            start_rad = -math.pi / 2
            end_rad = math.pi / 2
        sweep = end_rad - start_rad
        large_arc = 1 if abs(sweep) > math.pi else 0
        sweep_dir = 1 if sweep > 0 else 0
        # Outer arc
        ox1 = cx_c + rx_o * math.cos(start_rad)
        oy1 = cy_c + ry_o * math.sin(start_rad)
        ox2 = cx_c + rx_o * math.cos(end_rad)
        oy2 = cy_c + ry_o * math.sin(end_rad)
        # Inner arc (reverse direction)
        ix1 = cx_c + rx_i * math.cos(end_rad)
        iy1 = cy_c + ry_i * math.sin(end_rad)
        ix2 = cx_c + rx_i * math.cos(start_rad)
        iy2 = cy_c + ry_i * math.sin(start_rad)
        d = (f'M{ox1:.1f},{oy1:.1f} '
             f'A{rx_o:.1f},{ry_o:.1f} 0 {large_arc},{sweep_dir} {ox2:.1f},{oy2:.1f} '
             f'L{ix1:.1f},{iy1:.1f} '
             f'A{rx_i:.1f},{ry_i:.1f} 0 {large_arc},{1 - sweep_dir} {ix2:.1f},{iy2:.1f} Z')
        svg = f'<path d="{d}" {{style}}/>'
        if preset == 'circularArrow':
            # Add arrowhead at the end of the outer arc
            arr_size = min(w, h) * 0.06
            # Arrowhead direction: perpendicular to arc tangent at endpoint
            tangent_angle = end_rad + math.pi / 2 * (1 if sweep > 0 else -1)
            ax = ox2 + arr_size * math.cos(tangent_angle)
            ay = oy2 + arr_size * math.sin(tangent_angle)
            p1x = ox2 + arr_size * math.cos(end_rad + math.pi * 0.3)
            p1y = oy2 + arr_size * math.sin(end_rad + math.pi * 0.3)
            p2x = ox2 + arr_size * math.cos(end_rad - math.pi * 0.3)
            p2y = oy2 + arr_size * math.sin(end_rad - math.pi * 0.3)
            arrow = (f'<polygon points="{p1x:.1f},{p1y:.1f} '
                     f'{ax:.1f},{ay:.1f} '
                     f'{p2x:.1f},{p2y:.1f}" {{style}}/>')
            svg = f'<g>{svg}{arrow}</g>'
        return svg

    if preset in ('pie', 'chord'):
        # Pie/chord — filled sector of an ellipse
        cx_c = x + w / 2
        cy_c = y + h / 2
        rx_r, ry_r = w / 2, h / 2
        start_rad = -math.pi / 3
        end_rad = math.pi / 3
        sx = cx_c + rx_r * math.cos(start_rad)
        sy = cy_c + ry_r * math.sin(start_rad)
        ex = cx_c + rx_r * math.cos(end_rad)
        ey = cy_c + ry_r * math.sin(end_rad)
        if preset == 'pie':
            d = (f'M{cx_c:.1f},{cy_c:.1f} L{sx:.1f},{sy:.1f} '
                 f'A{rx_r:.1f},{ry_r:.1f} 0 0,1 {ex:.1f},{ey:.1f} Z')
        else:  # chord
            d = (f'M{sx:.1f},{sy:.1f} '
                 f'A{rx_r:.1f},{ry_r:.1f} 0 0,1 {ex:.1f},{ey:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'arc':
        # Simple arc stroke (no fill)
        cx_c = x + w / 2
        cy_c = y + h / 2
        rx_r, ry_r = w / 2, h / 2
        sx = cx_c + rx_r * math.cos(-math.pi / 2)
        sy = cy_c + ry_r * math.sin(-math.pi / 2)
        ex = cx_c + rx_r * math.cos(math.pi / 2)
        ey = cy_c + ry_r * math.sin(math.pi / 2)
        d = (f'M{sx:.1f},{sy:.1f} '
             f'A{rx_r:.1f},{ry_r:.1f} 0 1,1 {ex:.1f},{ey:.1f}')
        return f'<path d="{d}" fill="none" {{style}}/>'

    if preset in ('straightConnector1', 'line'):
        return (f'<line x1="{x:.1f}" y1="{y:.1f}" '
                f'x2="{x + w:.1f}" y2="{y + h:.1f}" {{style}}/>')

    if preset == 'flowChartProcess':
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" {{style}}/>'

    if preset == 'flowChartDecision':
        return _preset_to_svg('diamond', bbox, scale)

    if preset == 'flowChartTerminator':
        rx = min(w / 2, h / 2)
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'rx="{rx:.1f}" {{style}}/>')

    if preset == 'plaque':
        # Rounded rectangle with concave (inward) corners
        r = min(w, h) * 0.17
        d = (f'M{x + r:.1f},{y:.1f} '
             f'L{x + w - r:.1f},{y:.1f} '
             f'A{r:.1f},{r:.1f} 0 0,0 {x + w:.1f},{y + r:.1f} '
             f'L{x + w:.1f},{y + h - r:.1f} '
             f'A{r:.1f},{r:.1f} 0 0,0 {x + w - r:.1f},{y + h:.1f} '
             f'L{x + r:.1f},{y + h:.1f} '
             f'A{r:.1f},{r:.1f} 0 0,0 {x:.1f},{y + h - r:.1f} '
             f'L{x:.1f},{y + r:.1f} '
             f'A{r:.1f},{r:.1f} 0 0,0 {x + r:.1f},{y:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'curvedDownArrow':
        # OOXML curvedDownArrow: wide convex arch at top, narrowing to
        # a shaft, with arrowhead at the bottom.
        # adj1: head height, adj2: head width, adj3: shaft width
        # All are ratios of ss = min(w/2, h/2)
        a1_raw = 25000
        a2_raw = 50000
        a3_raw = 25000
        if adj_params:
            a1_raw = adj_params.get('adj1', 25000)
            a2_raw = adj_params.get('adj2', 50000)
            a3_raw = adj_params.get('adj3', 25000)
        ss = min(w / 2, h / 2)
        th = ss * a1_raw / 100000   # arrow head height
        aw = ss * a2_raw / 100000   # arrow head width
        ah = ss * a3_raw / 100000   # shaft half-width
        cx_c = x + w / 2
        # Curve radius (from OOXML guide: hR = hd2 - (aw+th)/4)
        hR = h / 2 - (aw + th) / 4
        hR = max(hR, h * 0.2)
        # The arch top: convex curve spanning full width
        # Arc from (x, y+h/2) to (x+w, y+h/2), curving UPWARD
        arch_y = y + h / 2
        # Shaft dimensions
        shaft_w = ah * 2
        shaft_left = cx_c - shaft_w / 2
        shaft_right = cx_c + shaft_w / 2
        # Arrowhead
        head_w = max(shaft_w * 1.5, aw)
        head_top = y + h - th
        head_tip = y + h
        d = (f'M{x:.1f},{arch_y:.1f} '
             # Convex arch upward (counter-clockwise sweep = curves up)
             f'A{w / 2:.1f},{hR:.1f} 0 0,0 {x + w:.1f},{arch_y:.1f} '
             # Right side down to shaft
             f'L{shaft_right:.1f},{arch_y:.1f} '
             f'L{shaft_right:.1f},{head_top:.1f} '
             # Arrowhead
             f'L{cx_c + head_w / 2:.1f},{head_top:.1f} '
             f'L{cx_c:.1f},{head_tip:.1f} '
             f'L{cx_c - head_w / 2:.1f},{head_top:.1f} '
             # Left side back up
             f'L{shaft_left:.1f},{head_top:.1f} '
             f'L{shaft_left:.1f},{arch_y:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'curvedUpArrow':
        # Mirror of curvedDownArrow — arch at bottom, arrowhead at top
        a1_raw = 25000
        a2_raw = 50000
        a3_raw = 25000
        if adj_params:
            a1_raw = adj_params.get('adj1', 25000)
            a2_raw = adj_params.get('adj2', 50000)
            a3_raw = adj_params.get('adj3', 25000)
        ss = min(w / 2, h / 2)
        th = ss * a1_raw / 100000
        aw = ss * a2_raw / 100000
        ah = ss * a3_raw / 100000
        cx_c = x + w / 2
        hR = max(h / 2 - (aw + th) / 4, h * 0.2)
        arch_y = y + h / 2
        shaft_w = ah * 2
        shaft_left = cx_c - shaft_w / 2
        shaft_right = cx_c + shaft_w / 2
        head_w = max(shaft_w * 1.5, aw)
        head_bottom = y + th
        d = (f'M{x:.1f},{arch_y:.1f} '
             f'A{w / 2:.1f},{hR:.1f} 0 0,1 {x + w:.1f},{arch_y:.1f} '
             f'L{shaft_right:.1f},{arch_y:.1f} '
             f'L{shaft_right:.1f},{head_bottom:.1f} '
             f'L{cx_c + head_w / 2:.1f},{head_bottom:.1f} '
             f'L{cx_c:.1f},{y:.1f} '
             f'L{cx_c - head_w / 2:.1f},{head_bottom:.1f} '
             f'L{shaft_left:.1f},{head_bottom:.1f} '
             f'L{shaft_left:.1f},{arch_y:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'curvedRightArrow':
        # Arch on left, arrowhead pointing right
        a1_raw = 25000
        a2_raw = 50000
        a3_raw = 25000
        if adj_params:
            a1_raw = adj_params.get('adj1', 25000)
            a2_raw = adj_params.get('adj2', 50000)
            a3_raw = adj_params.get('adj3', 25000)
        ss = min(w / 2, h / 2)
        th = ss * a1_raw / 100000
        aw = ss * a2_raw / 100000
        ah = ss * a3_raw / 100000
        cy_c = y + h / 2
        wR = max(w / 2 - (aw + th) / 4, w * 0.2)
        arch_x = x + w / 2
        shaft_h = ah * 2
        shaft_top = cy_c - shaft_h / 2
        shaft_bot = cy_c + shaft_h / 2
        head_h = max(shaft_h * 1.5, aw)
        head_left = x + w - th
        d = (f'M{arch_x:.1f},{y:.1f} '
             f'A{wR:.1f},{h / 2:.1f} 0 0,0 {arch_x:.1f},{y + h:.1f} '
             f'L{arch_x:.1f},{shaft_bot:.1f} '
             f'L{head_left:.1f},{shaft_bot:.1f} '
             f'L{head_left:.1f},{cy_c + head_h / 2:.1f} '
             f'L{x + w:.1f},{cy_c:.1f} '
             f'L{head_left:.1f},{cy_c - head_h / 2:.1f} '
             f'L{head_left:.1f},{shaft_top:.1f} '
             f'L{arch_x:.1f},{shaft_top:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'curvedLeftArrow':
        # Arch on right, arrowhead pointing left
        a1_raw = 25000
        a2_raw = 50000
        a3_raw = 25000
        if adj_params:
            a1_raw = adj_params.get('adj1', 25000)
            a2_raw = adj_params.get('adj2', 50000)
            a3_raw = adj_params.get('adj3', 25000)
        ss = min(w / 2, h / 2)
        th = ss * a1_raw / 100000
        aw = ss * a2_raw / 100000
        ah = ss * a3_raw / 100000
        cy_c = y + h / 2
        wR = max(w / 2 - (aw + th) / 4, w * 0.2)
        arch_x = x + w / 2
        shaft_h = ah * 2
        shaft_top = cy_c - shaft_h / 2
        shaft_bot = cy_c + shaft_h / 2
        head_h = max(shaft_h * 1.5, aw)
        head_right = x + th
        d = (f'M{arch_x:.1f},{y:.1f} '
             f'A{wR:.1f},{h / 2:.1f} 0 0,1 {arch_x:.1f},{y + h:.1f} '
             f'L{arch_x:.1f},{shaft_bot:.1f} '
             f'L{head_right:.1f},{shaft_bot:.1f} '
             f'L{head_right:.1f},{cy_c + head_h / 2:.1f} '
             f'L{x:.1f},{cy_c:.1f} '
             f'L{head_right:.1f},{cy_c - head_h / 2:.1f} '
             f'L{head_right:.1f},{shaft_top:.1f} '
             f'L{arch_x:.1f},{shaft_top:.1f} Z')
        return f'<path d="{d}" {{style}}/>'

    if preset == 'downArrow':
        shaft_w = w * 0.4
        shaft_left = x + (w - shaft_w) / 2
        shaft_right = shaft_left + shaft_w
        head_y = y + h * 0.6
        pts = (f'{shaft_left:.1f},{y:.1f} {shaft_right:.1f},{y:.1f} '
               f'{shaft_right:.1f},{head_y:.1f} {x + w:.1f},{head_y:.1f} '
               f'{x + w / 2:.1f},{y + h:.1f} {x:.1f},{head_y:.1f} '
               f'{shaft_left:.1f},{head_y:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'upArrow':
        shaft_w = w * 0.4
        shaft_left = x + (w - shaft_w) / 2
        shaft_right = shaft_left + shaft_w
        head_y = y + h * 0.4
        pts = (f'{x + w / 2:.1f},{y:.1f} {x + w:.1f},{head_y:.1f} '
               f'{shaft_right:.1f},{head_y:.1f} {shaft_right:.1f},{y + h:.1f} '
               f'{shaft_left:.1f},{y + h:.1f} {shaft_left:.1f},{head_y:.1f} '
               f'{x:.1f},{head_y:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    if preset == 'homePlate':
        # Pentagon arrow (like chevron but flat on left)
        notch = w * 0.2
        pts = (f'{x:.1f},{y:.1f} {x + w - notch:.1f},{y:.1f} '
               f'{x + w:.1f},{y + h / 2:.1f} {x + w - notch:.1f},{y + h:.1f} '
               f'{x:.1f},{y + h:.1f}')
        return f'<polygon points="{pts}" {{style}}/>'

    # Unknown preset — fall back to rect with dashed outline
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" {{style}}/>'


def _star_polygon(x: float, y: float, w: float, h: float, points: int) -> str:
    """Generate SVG polygon for a star shape."""
    cx, cy = x + w / 2, y + h / 2
    rx, ry = w / 2, h / 2
    inner_ratio = 0.4
    coords = []
    for i in range(points * 2):
        angle = math.pi * i / points - math.pi / 2
        r = 1.0 if i % 2 == 0 else inner_ratio
        px = cx + rx * r * math.cos(angle)
        py = cy + ry * r * math.sin(angle)
        coords.append(f'{px:.1f},{py:.1f}')
    return f'<polygon points="{" ".join(coords)}" {{style}}/>'


# ---------------------------------------------------------------------------
#  Text extraction for labels
# ---------------------------------------------------------------------------

def _extract_text(xml_el: Any, max_len: int = 30) -> str:
    """Extract visible text from an OOXML shape, truncated."""
    if xml_el is None:
        return ''
    texts = []
    for t_el in xml_el.iter(f'{{{A}}}t'):
        if t_el.text:
            texts.append(t_el.text.strip())
    text = ' '.join(texts).strip()
    if len(text) > max_len:
        text = text[:max_len - 1] + '\u2026'
    return text


# ---------------------------------------------------------------------------
#  Pattern axis visualization
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
#  SVG defs builders (gradients, filters)
# ---------------------------------------------------------------------------

def _build_gradient_def(grad_meta: Dict[str, Any], def_id: str) -> str:
    """Build an SVG <linearGradient> or <radialGradient> from metadata."""
    stops = grad_meta.get('stops', [])
    if not stops:
        return ''

    grad_type = grad_meta.get('type', 'linear')
    angle = grad_meta.get('angle', 0)

    if grad_type in ('circle', 'shape', 'rect'):
        # Radial gradient
        parts = [f'<radialGradient id="{def_id}" cx="50%" cy="50%" r="70%">']
        for s in stops:
            color = f'#{s.get("color", "888888")}'
            pos = s.get('position', 0)
            alpha = s.get('alpha', 100) / 100.0
            parts.append(
                f'  <stop offset="{pos:.1f}%" '
                f'stop-color="{color}" stop-opacity="{alpha:.2f}"/>')
        parts.append('</radialGradient>')
    else:
        # Linear gradient — convert OOXML angle to SVG x1/y1/x2/y2
        rad = math.radians(angle)
        x1 = 50 - 50 * math.sin(rad)
        y1 = 50 - 50 * math.cos(rad)
        x2 = 50 + 50 * math.sin(rad)
        y2 = 50 + 50 * math.cos(rad)
        parts = [
            f'<linearGradient id="{def_id}" '
            f'x1="{x1:.1f}%" y1="{y1:.1f}%" '
            f'x2="{x2:.1f}%" y2="{y2:.1f}%">']
        for s in stops:
            color = f'#{s.get("color", "888888")}'
            pos = s.get('position', 0)
            alpha = s.get('alpha', 100) / 100.0
            parts.append(
                f'  <stop offset="{pos:.1f}%" '
                f'stop-color="{color}" stop-opacity="{alpha:.2f}"/>')
        parts.append('</linearGradient>')

    return '\n'.join(parts)


def _build_shadow_filter(shadow: Dict[str, Any], filter_id: str,
                         scale: float) -> str:
    """Build an SVG <filter> for drop shadow from effect metadata."""
    blur = shadow.get('blurRad', 0) / 914400.0 * 72 * scale  # EMU → px
    blur = max(1, min(blur, 20))  # clamp for SVG sanity
    dist = shadow.get('dist', 0) / 914400.0 * 72 * scale
    dist = max(0, min(dist, 30))
    direction = shadow.get('dir', 5400000) / 60000.0  # 60000ths of degree
    rad = math.radians(direction)
    dx = dist * math.sin(rad)
    dy = dist * math.cos(rad)
    color = f'#{shadow.get("color", "000000")}'
    alpha = shadow.get('alpha', 40) / 100.0

    return (
        f'<filter id="{filter_id}" x="-20%" y="-20%" '
        f'width="140%" height="140%">\n'
        f'  <feDropShadow dx="{dx:.1f}" dy="{dy:.1f}" '
        f'stdDeviation="{blur:.1f}" '
        f'flood-color="{color}" flood-opacity="{alpha:.2f}"/>\n'
        f'</filter>')


def _build_defs_for_elements(elements: List[ElementRecord],
                             scale: float) -> Tuple[str, Dict[int, str],
                                                     Dict[int, str]]:
    """Build all SVG <defs> for gradients and shadow filters.

    Returns (defs_block, grad_id_map, filter_id_map) where maps are
    element_index → def_id.
    """
    defs_parts = []
    grad_map: Dict[int, str] = {}
    filter_map: Dict[int, str] = {}

    for el in elements:
        meta = el.metadata

        # Gradient
        grad = meta.get('gradient')
        if grad and grad.get('stops'):
            gid = f'grad_{el.index}'
            gdef = _build_gradient_def(grad, gid)
            if gdef:
                defs_parts.append(gdef)
                grad_map[el.index] = gid

        # Shadow
        effects = meta.get('effects', {})
        shadow = effects.get('shadow')
        if shadow:
            fid = f'shadow_{el.index}'
            fdef = _build_shadow_filter(shadow, fid, scale)
            defs_parts.append(fdef)
            filter_map[el.index] = fid

    if not defs_parts:
        return '', grad_map, filter_map

    return '<defs>\n' + '\n'.join(defs_parts) + '\n</defs>', grad_map, filter_map


def _build_shape_fill_style(el: ElementRecord,
                            grad_map: Dict[int, str],
                            filter_map: Dict[int, str],
                            opacity: float = 1.0) -> str:
    """Build the SVG fill style string for a shape using metadata.

    Uses gradient URL if available, else solid fill color.
    Adds filter reference for shadow.
    """
    meta = el.metadata
    parts = []

    # Fill
    if el.index in grad_map:
        parts.append(f'fill:url(#{grad_map[el.index]})')
    else:
        fill_color = meta.get('fill_color')
        if fill_color:
            parts.append(f'fill:#{fill_color}')
        elif meta.get('fill_type') == 'none':
            parts.append('fill:none')
        else:
            parts.append('fill:#D0D0D0')

    parts.append(f'fill-opacity:{opacity}')

    # Outline
    outline = meta.get('outline')
    if outline and outline.get('visible'):
        ln_color = outline.get('color', '000000')
        ln_width = outline.get('width_pt', 0.75)
        parts.append(f'stroke:#{ln_color}')
        parts.append(f'stroke-width:{max(0.5, ln_width):.1f}')
        dash = outline.get('dash')
        if dash and dash != 'solid':
            dash_map = {
                'dash': '6,3', 'dot': '2,2', 'dashDot': '6,3,2,3',
                'lgDash': '10,4', 'sysDash': '4,2', 'sysDot': '1,2',
            }
            svg_dash = dash_map.get(dash, '')
            if svg_dash:
                parts.append(f'stroke-dasharray:{svg_dash}')
    else:
        parts.append('stroke:none')

    return ';'.join(parts)


def _render_text_block(el: ElementRecord, scale: float) -> List[str]:
    """Render text runs with real fonts, sizes, colors, bold/italic.

    Returns SVG elements (text, tspans) positioned within the shape bbox.
    """
    meta = el.metadata
    runs = meta.get('text_runs', [])
    if not runs:
        return []

    body = meta.get('text_body_props', {})
    paras = meta.get('paragraph_props', [])

    # Text anchor within the shape
    anchor = body.get('anchor', 't')  # t=top, ctr=center, b=bottom
    alignment = 'start'
    if paras:
        algn = paras[0].get('alignment', 'l')
        alignment = {'l': 'start', 'ctr': 'middle', 'r': 'end',
                     'just': 'start'}.get(algn, 'start')

    # Insets (values are in EMU, convert to SVG px)
    inset_l = body.get('inset_left', 91440) * scale
    inset_t = body.get('inset_top', 45720) * scale
    inset_r = body.get('inset_right', 91440) * scale

    bx = el.bbox.x * scale
    by = el.bbox.y * scale
    bw = el.bbox.cx * scale
    bh = el.bbox.cy * scale

    # Position text
    if alignment == 'middle':
        tx = bx + bw / 2
    elif alignment == 'end':
        tx = bx + bw - inset_r
    else:
        tx = bx + inset_l

    # Dominant font size for y positioning
    sizes = [r.get('font_size_pt', 10) for r in runs]
    dom_size = max(sizes) if sizes else 10
    line_h = dom_size * 12700 * scale  # pt * EMU_per_pt * scale

    # Vertical positioning based on anchor
    if anchor == 'ctr':
        # Estimate total text height
        n_lines = max(1, sum(1 for r in runs if '\n' in r.get('text', ''))) + 1
        total_h = line_h * n_lines
        ty = by + (bh - total_h) / 2 + line_h
    elif anchor == 'b':
        ty = by + bh - inset_t
    else:
        ty = by + inset_t + line_h

    # Clamp: don't render text outside bbox
    if bw < 15 or bh < 10:
        return []

    parts = []
    # Build text element with tspans for each run
    text_parts = [
        f'<text x="{tx:.1f}" y="{ty:.1f}" '
        f'text-anchor="{alignment}" '
        f'dominant-baseline="auto">']

    need_newline = False
    for run in runs:
        text = run.get('text', '')
        if not text:
            continue

        # Handle paragraph break markers
        if text == '\n':
            need_newline = True
            continue

        font = run.get('font_family', 'Segoe UI')
        size_pt = run.get('font_size_pt', 10)
        svg_size = size_pt * 12700 * scale  # pt * EMU_per_pt * scale
        svg_size = max(6, min(svg_size, 80))

        color = run.get('color', '333333')
        if not color or color == 'inherit':
            color = '333333'

        style_parts = [
            f'font-family:\'{xml_escape(font)}\',sans-serif',
            f'font-size:{svg_size:.1f}px',
            f'fill:#{color}',
        ]
        if run.get('bold'):
            style_parts.append('font-weight:bold')
        if run.get('italic'):
            style_parts.append('font-style:italic')
        if run.get('underline'):
            style_parts.append('text-decoration:underline')

        style = ';'.join(style_parts)
        # For new paragraph, add dy offset and reset x position
        if need_newline:
            text_parts.append(
                f'<tspan x="{tx:.1f}" dy="{line_h:.1f}" '
                f'style="{style}">{xml_escape(text)}</tspan>')
            need_newline = False
        else:
            text_parts.append(
                f'<tspan style="{style}">{xml_escape(text)}</tspan>')

    text_parts.append('</text>')

    if len(text_parts) > 2:  # has actual content
        parts.append(''.join(text_parts))

    return parts


_AXIS_COLOR = '#E63946'  # Bright red for high contrast against shape colors
_AXIS_OPACITY = 0.7


def _stage_centroids(result: DetectionResult) -> List[Tuple[float, float]]:
    """Compute centroids for each stage from its element bboxes."""
    centroids = []
    for stage_els in result.stages:
        if not stage_els:
            continue
        xs = [el.bbox.center_x for el in stage_els]
        ys = [el.bbox.center_y for el in stage_els]
        centroids.append((sum(xs) / len(xs), sum(ys) / len(ys)))
    return centroids


def _draw_pattern_axis(parts: List[str], result: DetectionResult,
                       scale: float, sw: int, sh: int,
                       font_sm: int) -> None:
    """Draw the detected pattern axis onto the SVG.

    Linear: regression line through centroids + order numbering + stage ticks.
    Radial: center crosshair + radius circle + angular positions.
    Grid: row and column guide lines.
    """
    params = result.pattern_params
    centroids = _stage_centroids(result)

    if not centroids or len(centroids) < 2:
        return

    pat = result.pattern_type

    if pat == 'linear':
        _draw_linear_axis(parts, centroids, params, scale, sw, sh, font_sm, result)
    elif pat == 'radial':
        _draw_radial_axis(parts, centroids, params, scale, sw, sh, font_sm, result)
    elif pat == 'grid':
        _draw_grid_axis(parts, centroids, params, scale, sw, sh, font_sm, result)
    # freeform: no axis to draw


def _draw_linear_axis(parts: List[str], centroids: List[Tuple[float, float]],
                      params: dict, scale: float,
                      sw: int, sh: int, font_sm: int,
                      result: Optional[DetectionResult] = None) -> None:
    """Draw linear axis with stage envelopes showing extent and tapering.

    Draws:
    - Regression line through stage centroids with direction arrow
    - Stage bounding box envelopes (shows width/height of each stage)
    - Cross-axis extent brackets (shows tapering/growth)
    - Centroid markers with order numbers
    - Dimension annotations (width × height in relative units)
    """
    if len(centroids) < 2:
        return

    xs = [c[0] for c in centroids]
    ys = [c[1] for c in centroids]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)

    x_range = max(xs) - min(xs)
    y_range = max(ys) - min(ys)
    is_horizontal = x_range >= y_range

    # --- Regression line ---
    if is_horizontal:
        num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
        den = sum((x - mean_x) ** 2 for x in xs)
        m = num / den if den > 0 else 0
        b = mean_y - m * mean_x
        pad = x_range * 0.15
        lx1 = (min(xs) - pad) * scale
        ly1 = (m * (min(xs) - pad) + b) * scale
        lx2 = (max(xs) + pad) * scale
        ly2 = (m * (max(xs) + pad) + b) * scale
    else:
        num = sum((y - mean_y) * (x - mean_x) for x, y in zip(xs, ys))
        den = sum((y - mean_y) ** 2 for y in ys)
        m = num / den if den > 0 else 0
        b = mean_x - m * mean_y
        pad = y_range * 0.15
        lx1 = (m * (min(ys) - pad) + b) * scale
        ly1 = (min(ys) - pad) * scale
        lx2 = (m * (max(ys) + pad) + b) * scale
        ly2 = (max(ys) + pad) * scale

    lx1 = max(0, min(lx1, sw))
    ly1 = max(0, min(ly1, sh))
    lx2 = max(0, min(lx2, sw))
    ly2 = max(0, min(ly2, sh))

    dx = lx2 - lx1
    dy = ly2 - ly1
    length = math.sqrt(dx * dx + dy * dy)
    ux = dx / length if length > 0 else 0
    uy = dy / length if length > 0 else 0

    # Main axis line
    parts.append(
        f'<line x1="{lx1:.1f}" y1="{ly1:.1f}" x2="{lx2:.1f}" y2="{ly2:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="2" '
        f'stroke-dasharray="8,4" opacity="{_AXIS_OPACITY}"/>')

    # Direction arrow
    if length > 0:
        arrow_size = 10
        ax = lx2 - ux * arrow_size
        ay = ly2 - uy * arrow_size
        px, py = -uy * arrow_size * 0.5, ux * arrow_size * 0.5
        parts.append(
            f'<polygon points="{lx2:.1f},{ly2:.1f} '
            f'{ax + px:.1f},{ay + py:.1f} {ax - px:.1f},{ay - py:.1f}" '
            f'fill="{_AXIS_COLOR}" opacity="{_AXIS_OPACITY}"/>')

    # --- Stage envelopes: show actual bounding box extent ---
    if result is not None:
        # Get the largest stage width for relative sizing annotation
        stage_widths = []
        stage_heights = []
        for stage_els in result.stages:
            if not stage_els:
                continue
            min_x = min(el.bbox.x for el in stage_els)
            min_y = min(el.bbox.y for el in stage_els)
            max_x = max(el.bbox.right for el in stage_els)
            max_y = max(el.bbox.bottom for el in stage_els)
            stage_widths.append(max_x - min_x)
            stage_heights.append(max_y - min_y)

        max_w = max(stage_widths) if stage_widths else 1
        max_h = max(stage_heights) if stage_heights else 1

        for i, stage_els in enumerate(result.stages):
            if not stage_els:
                continue
            # Stage bounding box
            s_min_x = min(el.bbox.x for el in stage_els)
            s_min_y = min(el.bbox.y for el in stage_els)
            s_max_x = max(el.bbox.right for el in stage_els)
            s_max_y = max(el.bbox.bottom for el in stage_els)
            s_w = s_max_x - s_min_x
            s_h = s_max_y - s_min_y

            sx = s_min_x * scale
            sy = s_min_y * scale
            sw_s = s_w * scale
            sh_s = s_h * scale

            # Envelope rectangle
            parts.append(
                f'<rect x="{sx:.1f}" y="{sy:.1f}" '
                f'width="{sw_s:.1f}" height="{sh_s:.1f}" '
                f'fill="none" stroke="{_AXIS_COLOR}" stroke-width="1" '
                f'stroke-dasharray="3,2" opacity="{_AXIS_OPACITY * 0.4}"/>')

            # Cross-axis extent bracket (shows tapering)
            # For vertical axis: horizontal bracket showing width
            # For horizontal axis: vertical bracket showing height
            bracket_offset = 6
            if not is_horizontal:
                # Draw width bracket above or below the envelope
                bx1 = sx
                bx2 = sx + sw_s
                by = sy - bracket_offset
                # Bracket: horizontal line with vertical ticks at ends
                parts.append(
                    f'<line x1="{bx1:.1f}" y1="{by:.1f}" '
                    f'x2="{bx2:.1f}" y2="{by:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                parts.append(
                    f'<line x1="{bx1:.1f}" y1="{by - 3:.1f}" '
                    f'x2="{bx1:.1f}" y2="{by + 3:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                parts.append(
                    f'<line x1="{bx2:.1f}" y1="{by - 3:.1f}" '
                    f'x2="{bx2:.1f}" y2="{by + 3:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                # Width annotation as ratio
                w_pct = s_w / max_w * 100
                mid_x = (bx1 + bx2) / 2
                parts.append(
                    f'<text x="{mid_x:.1f}" y="{by - 5:.1f}" '
                    f'font-size="{font_sm - 1}" fill="{_AXIS_COLOR}" '
                    f'text-anchor="middle" opacity="{_AXIS_OPACITY}">'
                    f'{w_pct:.0f}%w</text>')
            else:
                # Draw height bracket to the left of the envelope
                bx = sx - bracket_offset
                by1 = sy
                by2 = sy + sh_s
                parts.append(
                    f'<line x1="{bx:.1f}" y1="{by1:.1f}" '
                    f'x2="{bx:.1f}" y2="{by2:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                parts.append(
                    f'<line x1="{bx - 3:.1f}" y1="{by1:.1f}" '
                    f'x2="{bx + 3:.1f}" y2="{by1:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                parts.append(
                    f'<line x1="{bx - 3:.1f}" y1="{by2:.1f}" '
                    f'x2="{bx + 3:.1f}" y2="{by2:.1f}" '
                    f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                    f'opacity="{_AXIS_OPACITY * 0.6}"/>')
                h_pct = s_h / max_h * 100
                mid_y = (by1 + by2) / 2
                parts.append(
                    f'<text x="{bx - 5:.1f}" y="{mid_y + font_sm * 0.35:.1f}" '
                    f'font-size="{font_sm - 1}" fill="{_AXIS_COLOR}" '
                    f'text-anchor="end" opacity="{_AXIS_OPACITY}">'
                    f'{h_pct:.0f}%h</text>')

    # --- Stage centroid markers with order numbers ---
    for i, (cx, cy) in enumerate(centroids):
        px = cx * scale
        py = cy * scale

        # Order number circle
        parts.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{px:.1f}" y="{py + font_sm * 0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{i + 1}</text>')

        # Tick mark perpendicular to axis
        if length > 0:
            tick_len = 8
            parts.append(
                f'<line x1="{px - uy * tick_len:.1f}" y1="{py + ux * tick_len:.1f}" '
                f'x2="{px + uy * tick_len:.1f}" y2="{py - ux * tick_len:.1f}" '
                f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
                f'opacity="{_AXIS_OPACITY * 0.6}"/>')


def _draw_radial_axis(parts: List[str], centroids: List[Tuple[float, float]],
                      params: dict, scale: float,
                      sw: int, sh: int, font_sm: int,
                      result: Optional[DetectionResult] = None) -> None:
    """Draw radial axis: center crosshair + radius circle + angular spokes."""
    center = params.get('center')
    radius = params.get('radius', 0)
    if not center or radius <= 0:
        return

    cx = center[0] * scale
    cy = center[1] * scale
    r = radius * scale
    cross = 12

    # Center crosshair
    parts.append(
        f'<line x1="{cx - cross:.1f}" y1="{cy:.1f}" '
        f'x2="{cx + cross:.1f}" y2="{cy:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="2" opacity="{_AXIS_OPACITY}"/>')
    parts.append(
        f'<line x1="{cx:.1f}" y1="{cy - cross:.1f}" '
        f'x2="{cx:.1f}" y2="{cy + cross:.1f}" '
        f'stroke="{_AXIS_COLOR}" stroke-width="2" opacity="{_AXIS_OPACITY}"/>')

    # Radius circle
    parts.append(
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" '
        f'fill="none" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
        f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY * 0.5}"/>')

    # Spokes to each stage centroid + order number
    for i, (sx, sy) in enumerate(centroids):
        px = sx * scale
        py = sy * scale

        # Spoke line from center to centroid
        parts.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" '
            f'x2="{px:.1f}" y2="{py:.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1" '
            f'stroke-dasharray="4,3" opacity="{_AXIS_OPACITY * 0.4}"/>')

        # Order number at centroid
        parts.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{px:.1f}" y="{py + font_sm * 0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{i + 1}</text>')

    # Center label
    parts.append(
        f'<text x="{cx:.1f}" y="{cy - cross - 4:.1f}" '
        f'font-size="{font_sm - 1}" fill="{_AXIS_COLOR}" '
        f'text-anchor="middle" opacity="{_AXIS_OPACITY}">center</text>')


def _draw_grid_axis(parts: List[str], centroids: List[Tuple[float, float]],
                    params: dict, scale: float,
                    sw: int, sh: int, font_sm: int,
                    result: Optional[DetectionResult] = None) -> None:
    """Draw grid axis: column and row guide lines."""
    cols = params.get('col_positions', [])
    rows = params.get('row_positions', [])

    if not cols or not rows:
        return

    # Compute extent from stage centroids for line length
    xs = [c[0] for c in centroids]
    ys = [c[1] for c in centroids]
    x_min = min(xs) * scale
    x_max = max(xs) * scale
    y_min = min(ys) * scale
    y_max = max(ys) * scale
    pad_x = (x_max - x_min) * 0.15
    pad_y = (y_max - y_min) * 0.15

    # Column lines (vertical)
    for i, col_pos in enumerate(cols):
        x = col_pos * scale
        parts.append(
            f'<line x1="{x:.1f}" y1="{max(0, y_min - pad_y):.1f}" '
            f'x2="{x:.1f}" y2="{min(sh, y_max + pad_y):.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY * 0.5}"/>')
        # Column label at top
        parts.append(
            f'<text x="{x:.1f}" y="{max(12, y_min - pad_y - 4):.1f}" '
            f'font-size="{font_sm - 1}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" opacity="{_AXIS_OPACITY}">C{i + 1}</text>')

    # Row lines (horizontal)
    for i, row_pos in enumerate(rows):
        y = row_pos * scale
        parts.append(
            f'<line x1="{max(0, x_min - pad_x):.1f}" y1="{y:.1f}" '
            f'x2="{min(sw, x_max + pad_x):.1f}" y2="{y:.1f}" '
            f'stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'stroke-dasharray="6,4" opacity="{_AXIS_OPACITY * 0.5}"/>')
        # Row label at left
        parts.append(
            f'<text x="{max(4, x_min - pad_x - 4):.1f}" y="{y + font_sm * 0.35:.1f}" '
            f'font-size="{font_sm - 1}" fill="{_AXIS_COLOR}" '
            f'text-anchor="end" opacity="{_AXIS_OPACITY}">R{i + 1}</text>')

    # Stage order numbers at centroids
    for i, (cx, cy) in enumerate(centroids):
        px = cx * scale
        py = cy * scale
        parts.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="10" '
            f'fill="white" stroke="{_AXIS_COLOR}" stroke-width="1.5" '
            f'opacity="{_AXIS_OPACITY}"/>')
        parts.append(
            f'<text x="{px:.1f}" y="{py + font_sm * 0.35:.1f}" '
            f'font-size="{font_sm}" fill="{_AXIS_COLOR}" '
            f'text-anchor="middle" font-weight="bold" '
            f'opacity="{_AXIS_OPACITY}">{i + 1}</text>')


# ---------------------------------------------------------------------------
#  Main renderer
# ---------------------------------------------------------------------------

def render_rich_svg(result: DetectionResult, slide_w: int, slide_h: int,
                    scale: float = 0.0, show_labels: bool = True,
                    show_anchor_lines: bool = True,
                    slide_image_bytes: Optional[bytes] = None) -> str:
    """Render detection result as rich SVG with actual shape geometry.

    Each shape is drawn with its real outline (preset geometry or custom path),
    tinted with its original fill color, then overlaid with a colored stroke
    indicating its detection role (stage, companion, connector, fixed).

    Args:
        result: DetectionResult from detect_slide().
        slide_w, slide_h: Slide dimensions in EMU.
        scale: EMU-to-pixel scale. 0 = auto-fit to 1400px wide.
        show_labels: Draw role labels (S1, C, X, F) and text content.
        show_anchor_lines: Draw companion-to-stage anchor lines.

    Returns:
        SVG string.
    """
    if scale <= 0:
        scale = 1400.0 / slide_w if slide_w > 0 else 0.0001
    sw = int(slide_w * scale)
    sh = int(slide_h * scale)

    # Sizing
    font_sm = max(8, int(sh * 0.013))
    font_xs = max(7, int(sh * 0.010))
    font_lg = max(11, int(sh * 0.018))
    stroke_role = max(2, round(sw * 0.002))

    # Build element→role map
    role_map: Dict[int, Tuple[str, str, str]] = {}  # idx → (role, color, label)
    for i, stage_els in enumerate(result.stages):
        color = _STAGE_COLORS[i % len(_STAGE_COLORS)]
        for el in stage_els:
            role_map[el.index] = ('stage', color, f'S{i+1}')
    for comp in result.companions:
        color = _STAGE_COLORS[comp.anchor_stage % len(_STAGE_COLORS)]
        role_map[comp.element.index] = ('companion', color, 'C')
    for conn in result.connectors:
        role_map[conn.element.index] = ('connector', '#FF8C00', 'X')
    for el in result.fixed:
        purpose = el.metadata.get('vision_purpose', '').lower()
        if 'title' in purpose and 'sub' not in purpose:
            role_map[el.index] = ('fixed', '#6A0DAD', 'T')
        elif 'subtitle' in purpose or 'category label' in purpose:
            role_map[el.index] = ('fixed', '#9B59B6', 'ST')
        elif 'description' in purpose:
            role_map[el.index] = ('fixed', '#7F8C8D', 'D')
        elif 'decorat' in purpose or 'background' in purpose:
            role_map[el.index] = ('fixed', '#95A5A6', 'BG')
        else:
            role_map[el.index] = ('fixed', '#888888', 'F')

    # --- Build SVG defs (gradients, shadow filters) ---
    defs_block, grad_map, filter_map = _build_defs_for_elements(
        result.all_elements, scale)

    # SVG header
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{sw}" height="{sh + 80}" viewBox="0 0 {sw} {sh + 80}" '
        f'font-family="Segoe UI, Arial, sans-serif">',
    ]

    # Defs block (gradients, filters)
    if defs_block:
        parts.append(defs_block)

    # Slide background
    parts.append(
        f'<rect width="{sw}" height="{sh}" fill="#F8F9FA" stroke="#DEE2E6" stroke-width="1"/>')

    # --- Layer 0: Slide image background (if provided) ---
    has_slide_image = slide_image_bytes is not None
    if has_slide_image:
        import base64 as _b64
        b64_img = _b64.standard_b64encode(slide_image_bytes).decode('utf-8')
        parts.append('<!-- Layer 0: Slide image background -->')
        parts.append(
            f'<image x="0" y="0" width="{sw}" height="{sh}" '
            f'href="data:image/png;base64,{b64_img}" '
            f'preserveAspectRatio="xMidYMid meet"/>')

    # Reduce fill opacity when slide image is present to not obscure it
    shape_fill_opacity = 0.15 if has_slide_image else 0.85
    role_fill_opacity_mult = 0.5 if has_slide_image else 1.0

    # --- Layer 1: Original shapes with real fills, outlines, shadows ---
    # Sort by element index (XML document order) for correct z-layering
    parts.append('<!-- Layer 1: Original shape fills (gradients, outlines, shadows) -->')
    for el in sorted(result.all_elements, key=lambda e: e.index):
        svg_shape = _get_shape_svg(el, scale)
        if svg_shape:
            fill_style = _build_shape_fill_style(
                el, grad_map, filter_map, opacity=shape_fill_opacity)

            # Add shadow filter if present
            filter_attr = ''
            if el.index in filter_map:
                filter_attr = f' filter="url(#{filter_map[el.index]})"'

            styled = svg_shape.replace(
                '{style}',
                f'style="{fill_style}"{filter_attr}')
            parts.append(styled)

    # --- Layer 2: Role overlay strokes ---
    parts.append('<!-- Layer 2: Detection role overlays -->')
    for el in result.all_elements:
        if el.index not in role_map:
            continue

        role, color, label = role_map[el.index]
        style_def = _ROLE_STYLES[role]
        sw_el = stroke_role * style_def['stroke_width_mult']
        fill_op = style_def['fill_opacity'] * role_fill_opacity_mult
        dash = style_def['stroke_dash']

        svg_shape = _get_shape_svg(el, scale)
        if svg_shape:
            style_str = (f'fill:{color};fill-opacity:{fill_op};'
                         f'stroke:{color};stroke-width:{sw_el:.1f}')
            if dash:
                style_str += f';stroke-dasharray:{dash}'
            parts.append(svg_shape.replace('{style}', f'style="{style_str}"'))

    # --- Layer 3: Rich text rendering + role labels ---
    parts.append('<!-- Layer 3: Rich text + role labels -->')

    # 3a: Render actual text with real fonts/colors/sizes
    for el in result.all_elements:
        text_svgs = _render_text_block(el, scale)
        parts.extend(text_svgs)

    # 3b: Role badges (small overlays showing S1, C, X, F)
    if show_labels:
        for el in result.all_elements:
            if el.index not in role_map:
                continue

            role, color, label = role_map[el.index]
            lx = el.bbox.x * scale + 3
            ly = el.bbox.y * scale + font_sm + 1

            badge_w = len(label) * font_sm * 0.65 + 6
            parts.append(
                f'<rect x="{lx - 2:.1f}" y="{ly - font_sm:.1f}" '
                f'width="{badge_w:.1f}" height="{font_sm + 3}" '
                f'fill="{color}" rx="2" opacity="0.85"/>')
            parts.append(
                f'<text x="{lx:.1f}" y="{ly:.1f}" '
                f'font-size="{font_sm}" fill="white" font-weight="bold">'
                f'{xml_escape(label)}</text>')

    # --- Layer 4: Anchor lines (companions → stages) ---
    if show_anchor_lines:
        parts.append('<!-- Layer 4: Anchor lines -->')
        for comp in result.companions:
            el = comp.element
            if comp.anchor_stage < len(result.stages) and result.stages[comp.anchor_stage]:
                anchor_el = result.stages[comp.anchor_stage][0]
                color = _STAGE_COLORS[comp.anchor_stage % len(_STAGE_COLORS)]
                x1 = el.bbox.center_x * scale
                y1 = el.bbox.center_y * scale
                x2 = anchor_el.bbox.center_x * scale
                y2 = anchor_el.bbox.center_y * scale
                parts.append(
                    f'<line x1="{x1:.1f}" y1="{y1:.1f}" '
                    f'x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="{color}" stroke-width="1" '
                    f'stroke-dasharray="3,3" opacity="0.4"/>')

    # --- Layer 5: Pattern axis overlay ---
    parts.append('<!-- Layer 5: Pattern axis -->')
    _draw_pattern_axis(parts, result, scale, sw, sh, font_sm)

    # --- Layer 6: Multi-pattern boundaries (if nested_patterns present) ---
    nested = getattr(result, 'nested_patterns', [])
    if nested and result.stages:
        _PATTERN_BOUNDARY_COLORS = [
            '#E63946', '#457B9D', '#2A9D8F', '#E9C46A', '#F4A261',
        ]
        parts.append('<!-- Layer 6: Pattern boundaries -->')
        # Draw boundary for primary pattern
        all_stage_els = [el for stage in result.stages for el in stage]
        if all_stage_els:
            px_min = min(el.bbox.x for el in all_stage_els) * scale - 4
            py_min = min(el.bbox.y for el in all_stage_els) * scale - 4
            px_max = max(el.bbox.right for el in all_stage_els) * scale + 4
            py_max = max(el.bbox.bottom for el in all_stage_els) * scale + 4
            pw = px_max - px_min
            ph = py_max - py_min
            pat_name = result.pattern_params.get(
                'vision_pattern_name', 'Primary')
            parts.append(
                f'<rect x="{px_min:.1f}" y="{py_min:.1f}" '
                f'width="{pw:.1f}" height="{ph:.1f}" '
                f'fill="none" stroke="{_PATTERN_BOUNDARY_COLORS[0]}" '
                f'stroke-width="2" stroke-dasharray="8,4" opacity="0.6" '
                f'rx="6"/>')
            parts.append(
                f'<text x="{px_min + 4:.1f}" y="{py_min - 4:.1f}" '
                f'font-size="{font_xs + 1}" fill="{_PATTERN_BOUNDARY_COLORS[0]}" '
                f'opacity="0.8">{xml_escape(pat_name)} '
                f'({result.pattern_type})</text>')

        # Draw boundaries for nested patterns
        for ni, npat in enumerate(nested):
            color = _PATTERN_BOUNDARY_COLORS[
                (ni + 1) % len(_PATTERN_BOUNDARY_COLORS)]
            np_name = npat.get('name', f'Nested {ni + 1}')
            np_type = npat.get('type', '')
            # Gather element bboxes for this nested pattern
            np_indices = set()
            for stage in npat.get('stages', []):
                for idx in stage.get('element_indices', []):
                    np_indices.add(idx)
            np_els = [el for el in result.all_elements if el.index in np_indices]
            if np_els:
                nx_min = min(el.bbox.x for el in np_els) * scale - 3
                ny_min = min(el.bbox.y for el in np_els) * scale - 3
                nx_max = max(el.bbox.right for el in np_els) * scale + 3
                ny_max = max(el.bbox.bottom for el in np_els) * scale + 3
                nw = nx_max - nx_min
                nh = ny_max - ny_min
                parts.append(
                    f'<rect x="{nx_min:.1f}" y="{ny_min:.1f}" '
                    f'width="{nw:.1f}" height="{nh:.1f}" '
                    f'fill="none" stroke="{color}" '
                    f'stroke-width="1.5" stroke-dasharray="6,3" '
                    f'opacity="0.5" rx="4"/>')
                parts.append(
                    f'<text x="{nx_min + 3:.1f}" y="{ny_min - 3:.1f}" '
                    f'font-size="{font_xs}" fill="{color}" '
                    f'opacity="0.7">{xml_escape(np_name)} '
                    f'({np_type})</text>')

    # --- Info panel ---
    parts.append('<!-- Info panel -->')
    panel_y = sh + 5
    # Background
    parts.append(
        f'<rect x="0" y="{sh}" width="{sw}" height="80" fill="white"/>')

    # Stats line
    parts.append(
        f'<text x="10" y="{panel_y + 16}" font-size="{font_lg}" fill="#333">'
        f'Stages: {len(result.stages)} | '
        f'Companions: {len(result.companions)} | '
        f'Connectors: {len(result.connectors)} | '
        f'Fixed: {len(result.fixed)} | '
        f'Pattern: {result.pattern_type} | '
        f'Confidence: {result.confidence:.0%}'
        f'</text>')

    # Legend
    legend_y = panel_y + 38
    legend_items = [
        ('Stage', '#FF6B6B', ''),
        ('Companion', '#4ECDC4', '6,3'),
        ('Connector', '#FF8C00', '3,3'),
        ('Fixed', '#888888', '2,4'),
        ('Axis', _AXIS_COLOR, '8,4'),
    ]
    lx = 10
    for name, color, dash in legend_items:
        # Color swatch
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
        parts.append(
            f'<rect x="{lx}" y="{legend_y}" width="14" height="14" '
            f'fill="{color}" fill-opacity="0.3" stroke="{color}" '
            f'stroke-width="2"{dash_attr}/>')
        parts.append(
            f'<text x="{lx + 18}" y="{legend_y + 11}" '
            f'font-size="{font_xs + 1}" fill="#555">{name}</text>')
        lx += len(name) * (font_xs + 1) * 0.6 + 30

    # Element count
    parts.append(
        f'<text x="{sw - 10}" y="{panel_y + 16}" font-size="{font_xs}" '
        f'fill="#999" text-anchor="end">'
        f'{len(result.all_elements)} elements total</text>')

    parts.append('</svg>')
    return '\n'.join(parts)


def _get_shape_svg(el: ElementRecord, scale: float) -> Optional[str]:
    """Get SVG element string for a shape, using best available geometry.

    Applies rotation around the shape's center when el.rotation != 0.
    """
    inner = _get_shape_svg_inner(el, scale)
    if inner is None:
        return None

    # Apply rotation and/or flip if present
    rot = getattr(el, 'rotation', 0.0) % 360.0  # normalize to 0-360
    flip_h = getattr(el, 'flip_h', False)
    flip_v = getattr(el, 'flip_v', False)
    has_transform = abs(rot) > 0.01 or flip_h or flip_v

    if has_transform:
        # Use container_bbox for rotation center of SmartArt arc shapes
        container = el.metadata.get('container_bbox') if el.metadata.get('smartart') else None
        if container:
            cx = (container[0] + container[2] / 2) * scale
            cy = (container[1] + container[3] / 2) * scale
        else:
            cx = (el.bbox.x + el.bbox.cx / 2) * scale
            cy = (el.bbox.y + el.bbox.cy / 2) * scale
        transforms = []
        if flip_h or flip_v:
            sx = -1 if flip_h else 1
            sy = -1 if flip_v else 1
            transforms.append(
                f'translate({cx:.1f},{cy:.1f}) '
                f'scale({sx},{sy}) '
                f'translate({-cx:.1f},{-cy:.1f})')
        if abs(rot) > 0.01:
            transforms.append(f'rotate({rot:.2f},{cx:.1f},{cy:.1f})')
        xform = ' '.join(transforms)
        return f'<g transform="{xform}">{inner}</g>'

    return inner


def _get_shape_svg_inner(el: ElementRecord, scale: float) -> Optional[str]:
    """Get raw SVG element string without rotation applied."""
    # Try custom geometry first (freeform paths)
    if el.metadata.get('has_custgeom'):
        path_d = _custgeom_to_svg_path(el.xml_element, el.bbox, scale)
        if path_d:
            return f'<path d="{path_d}" {{style}}/>'

    # Try preset geometry — use container_bbox for arc-based SmartArt shapes
    # whose detection bbox is a small representative point (5% of container)
    preset = el.metadata.get('preset_geom', '')
    if preset:
        render_bbox = el.bbox
        container = el.metadata.get('container_bbox')
        if container and el.metadata.get('smartart'):
            # container_bbox is (x, y, w, h) in EMU — use for rendering
            from detect.types import BBox
            render_bbox = BBox(x=container[0], y=container[1],
                               cx=container[2], cy=container[3])
        svg = _preset_to_svg(preset, render_bbox, scale,
                             adj_params=el.metadata.get('adjustment_params'))
        if svg:
            return svg

    # Connector lines
    if el.tag == 'cxnSp':
        x1 = el.bbox.x * scale
        y1 = el.bbox.y * scale
        x2 = (el.bbox.x + el.bbox.cx) * scale
        y2 = (el.bbox.y + el.bbox.cy) * scale
        return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" '
                f'x2="{x2:.1f}" y2="{y2:.1f}" {{style}}/>')

    # Fallback: bounding box rectangle
    x = el.bbox.x * scale
    y = el.bbox.y * scale
    w = max(1, el.bbox.cx * scale)
    h = max(1, el.bbox.cy * scale)
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" {{style}}/>'
