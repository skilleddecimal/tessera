"""Genome Objective 13: Color resolution.

Resolves every color reference in an element to its final hex value
by walking the theme map and applying the full modifier chain.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .types import ColorRef


# ---------------------------------------------------------------------------
#  Namespace-agnostic helpers
# ---------------------------------------------------------------------------

def _local_name(el: etree._Element) -> str:
    tag = el.tag
    return tag.split('}', 1)[1] if '}' in tag else tag


def _find_by_local(parent: etree._Element, local: str):
    for child in parent:
        if _local_name(child) == local:
            return child
    return None


# ---------------------------------------------------------------------------
#  Color modifier chain
# ---------------------------------------------------------------------------

_MODIFIER_TAGS = {
    'tint', 'shade', 'lumMod', 'lumOff', 'satMod', 'satOff',
    'alpha', 'alphaMod', 'alphaOff', 'hueMod', 'hueOff',
    'comp', 'inv', 'gray',
}


def _read_modifiers(color_el: etree._Element) -> List[Dict[str, Any]]:
    """Read modifier chain from a color element's children."""
    mods = []
    for child in color_el:
        tag = _local_name(child)
        if tag in _MODIFIER_TAGS:
            val = child.get('val')
            entry = {"type": tag}
            if val is not None:
                try:
                    entry["val"] = int(val)
                except ValueError:
                    entry["val"] = val
            mods.append(entry)
    return mods


# ---------------------------------------------------------------------------
#  Parse a single color element
# ---------------------------------------------------------------------------

def parse_color_element(
    color_el: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
    context: Optional[str] = None,
) -> Optional[ColorRef]:
    """Parse any color element (srgbClr, schemeClr, hslClr, etc.) into a ColorRef.

    Args:
        color_el: The color XML element.
        theme_map: scheme color name -> hex (e.g., {"accent1": "#4472C4"}).
        color_map: master clrMap semantic -> theme slot (e.g., {"tx1": "dk1"}).
        context: Where this color is used (fill, outline, text, etc.).
    """
    tag = _local_name(color_el)
    modifiers = _read_modifiers(color_el)

    if tag == 'srgbClr':
        raw_val = color_el.get('val', '000000')
        hex_val = f"#{raw_val}"
        resolved = _apply_modifiers(hex_val, modifiers)
        return ColorRef(
            raw_type="srgbClr", raw_value=raw_val,
            modifiers=modifiers, resolved_hex=resolved,
            context=context,
        )

    if tag == 'schemeClr':
        scheme_name = color_el.get('val', '')
        # Map through clrMap if available (e.g., tx1 -> dk1)
        mapped_name = scheme_name
        if color_map and scheme_name in color_map:
            mapped_name = color_map[scheme_name]
        # Resolve from theme
        base_hex = theme_map.get(mapped_name)
        if base_hex is None:
            # Try original name
            base_hex = theme_map.get(scheme_name, '#000000')
        resolved = _apply_modifiers(base_hex, modifiers)
        return ColorRef(
            raw_type="schemeClr", raw_value=scheme_name,
            modifiers=modifiers, resolved_hex=resolved,
            theme_source=mapped_name, context=context,
        )

    if tag == 'sysClr':
        last_clr = color_el.get('lastClr', '000000')
        hex_val = f"#{last_clr}"
        resolved = _apply_modifiers(hex_val, modifiers)
        return ColorRef(
            raw_type="sysClr", raw_value=color_el.get('val', ''),
            modifiers=modifiers, resolved_hex=resolved,
            context=context,
        )

    if tag == 'prstClr':
        preset_name = color_el.get('val', 'black')
        hex_val = _PRESET_COLORS.get(preset_name, '#000000')
        resolved = _apply_modifiers(hex_val, modifiers)
        return ColorRef(
            raw_type="prstClr", raw_value=preset_name,
            modifiers=modifiers, resolved_hex=resolved,
            context=context,
        )

    if tag == 'hslClr':
        h = int(color_el.get('hue', '0'))
        s = int(color_el.get('sat', '0'))
        l = int(color_el.get('lum', '0'))
        hex_val = _hsl_to_hex(h / 60000.0, s / 1000.0, l / 1000.0)
        resolved = _apply_modifiers(hex_val, modifiers)
        return ColorRef(
            raw_type="hslClr", raw_value=f"h{h}_s{s}_l{l}",
            modifiers=modifiers, resolved_hex=resolved,
            context=context,
        )

    if tag == 'scrgbClr':
        r = int(color_el.get('r', '0'))
        g = int(color_el.get('g', '0'))
        b = int(color_el.get('b', '0'))
        hex_val = _scrgb_to_hex(r, g, b)
        resolved = _apply_modifiers(hex_val, modifiers)
        return ColorRef(
            raw_type="scrgbClr", raw_value=f"r{r}_g{g}_b{b}",
            modifiers=modifiers, resolved_hex=resolved,
            context=context,
        )

    return None


def find_color_child(
    parent: etree._Element,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
    context: Optional[str] = None,
) -> Optional[ColorRef]:
    """Find the first color child element and parse it."""
    _COLOR_TAGS = {
        'srgbClr', 'schemeClr', 'hslClr', 'sysClr', 'prstClr', 'scrgbClr',
    }
    for child in parent:
        if _local_name(child) in _COLOR_TAGS:
            return parse_color_element(child, theme_map, color_map, context)
    return None


# ---------------------------------------------------------------------------
#  Modifier application
# ---------------------------------------------------------------------------

def _hex_to_rgb(hex_val: str) -> Tuple[int, int, int]:
    h = hex_val.lstrip('#')
    if len(h) < 6:
        h = h.ljust(6, '0')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _rgb_to_hsl(r: int, g: int, b: int) -> Tuple[float, float, float]:
    r1, g1, b1 = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r1, g1, b1), min(r1, g1, b1)
    l = (mx + mn) / 2.0
    if mx == mn:
        h = s = 0.0
    else:
        d = mx - mn
        s = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
        if mx == r1:
            h = ((g1 - b1) / d + (6.0 if g1 < b1 else 0.0)) / 6.0
        elif mx == g1:
            h = ((b1 - r1) / d + 2.0) / 6.0
        else:
            h = ((r1 - g1) / d + 4.0) / 6.0
    return h * 360.0, s * 100.0, l * 100.0


def _hsl_to_rgb(h: float, s: float, l: float) -> Tuple[int, int, int]:
    h1 = (h % 360.0) / 360.0
    s1, l1 = s / 100.0, l / 100.0
    if s1 == 0:
        v = int(l1 * 255)
        return v, v, v

    def hue_to_rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1/6: return p + (q - p) * 6 * t
        if t < 1/2: return q
        if t < 2/3: return p + (q - p) * (2/3 - t) * 6
        return p

    q = l1 * (1 + s1) if l1 < 0.5 else l1 + s1 - l1 * s1
    p = 2 * l1 - q
    r = int(hue_to_rgb(p, q, h1 + 1/3) * 255)
    g = int(hue_to_rgb(p, q, h1) * 255)
    b = int(hue_to_rgb(p, q, h1 - 1/3) * 255)
    return r, g, b


def _apply_modifiers(hex_val: str, modifiers: List[Dict[str, Any]]) -> str:
    """Apply OOXML color modifier chain to a base hex color."""
    if not modifiers:
        return hex_val

    r, g, b = _hex_to_rgb(hex_val)
    h, s, l = _rgb_to_hsl(r, g, b)

    for mod in modifiers:
        mt = mod["type"]
        val = mod.get("val", 0)
        pct = val / 1000.0 if isinstance(val, int) else 0.0  # OOXML uses 1/1000th %

        if mt == "tint":
            # Tint: blend toward white
            factor = val / 100000.0
            r = int(r + (255 - r) * factor)
            g = int(g + (255 - g) * factor)
            b = int(b + (255 - b) * factor)
            h, s, l = _rgb_to_hsl(r, g, b)

        elif mt == "shade":
            # Shade: blend toward black
            factor = val / 100000.0
            r = int(r * factor)
            g = int(g * factor)
            b = int(b * factor)
            h, s, l = _rgb_to_hsl(r, g, b)

        elif mt == "lumMod":
            l = l * (val / 100000.0)
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "lumOff":
            l = l + pct
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "satMod":
            s = s * (val / 100000.0)
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "satOff":
            s = s + pct
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "hueMod":
            h = h * (val / 100000.0)
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "hueOff":
            h = h + (val / 60000.0)
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "comp":
            h = (h + 180.0) % 360.0
            r, g, b = _hsl_to_rgb(h, s, l)

        elif mt == "inv":
            r, g, b = 255 - r, 255 - g, 255 - b
            h, s, l = _rgb_to_hsl(r, g, b)

        elif mt == "gray":
            gray = int(0.299 * r + 0.587 * g + 0.114 * b)
            r = g = b = gray
            h, s, l = _rgb_to_hsl(r, g, b)

        # alpha/alphaMod/alphaOff are opacity modifiers — they don't
        # change the RGB, they're stored in the modifier chain for
        # downstream use.

    return _rgb_to_hex(r, g, b)


def _hsl_to_hex(h: float, s: float, l: float) -> str:
    r, g, b = _hsl_to_rgb(h, s, l)
    return _rgb_to_hex(r, g, b)


def _scrgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert scRGB (0-100000 range per channel) to hex."""
    return _rgb_to_hex(
        int(r / 100000.0 * 255),
        int(g / 100000.0 * 255),
        int(b / 100000.0 * 255),
    )


# ---------------------------------------------------------------------------
#  Collect all colors from an element
# ---------------------------------------------------------------------------

def collect_all_colors(
    el: etree._Element,
    tag: str,
    theme_map: Dict[str, str],
    color_map: Optional[Dict[str, str]] = None,
) -> List[ColorRef]:
    """Walk the entire element XML and collect every color reference.

    Returns a deduplicated list of ColorRef with context labels.
    """
    colors: List[ColorRef] = []
    _COLOR_TAGS = {
        'srgbClr', 'schemeClr', 'hslClr', 'sysClr', 'prstClr', 'scrgbClr',
    }

    def _walk(node: etree._Element, ctx: str):
        for child in node:
            child_tag = _local_name(child)
            # Determine context from parent structure
            new_ctx = ctx
            if child_tag == 'solidFill':
                new_ctx = f"{ctx}.solidFill"
            elif child_tag == 'gradFill':
                new_ctx = f"{ctx}.gradFill"
            elif child_tag == 'ln':
                new_ctx = f"{ctx}.ln"
            elif child_tag == 'outerShdw':
                new_ctx = "effect.outerShdw"
            elif child_tag == 'innerShdw':
                new_ctx = "effect.innerShdw"
            elif child_tag == 'glow':
                new_ctx = "effect.glow"
            elif child_tag == 'gs':
                pos = child.get('pos', '?')
                new_ctx = f"{ctx}.stop_{pos}"
            elif child_tag in ('buClr',):
                new_ctx = "bullet"
            elif child_tag == 'rPr':
                new_ctx = "text"

            if child_tag in _COLOR_TAGS:
                ref = parse_color_element(
                    child, theme_map, color_map, context=new_ctx)
                if ref is not None:
                    colors.append(ref)
            else:
                _walk(child, new_ctx)

    # Determine root context
    root_ctx = "fill" if tag == 'sp' else tag
    _walk(el, root_ctx)
    return colors


# ---------------------------------------------------------------------------
#  Common preset colors (subset — most used)
# ---------------------------------------------------------------------------

_PRESET_COLORS = {
    'black': '#000000', 'white': '#FFFFFF', 'red': '#FF0000',
    'green': '#008000', 'blue': '#0000FF', 'yellow': '#FFFF00',
    'cyan': '#00FFFF', 'magenta': '#FF00FF', 'silver': '#C0C0C0',
    'gray': '#808080', 'maroon': '#800000', 'olive': '#808000',
    'purple': '#800080', 'teal': '#008080', 'navy': '#000080',
    'darkRed': '#8B0000', 'darkGreen': '#006400', 'darkBlue': '#00008B',
    'lightGray': '#D3D3D3', 'darkGray': '#A9A9A9',
    'orange': '#FFA500', 'pink': '#FFC0CB', 'brown': '#A52A2A',
    'gold': '#FFD700', 'indigo': '#4B0082', 'violet': '#EE82EE',
}
