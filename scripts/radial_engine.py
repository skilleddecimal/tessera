#!/usr/bin/env python3
"""
Radial Layout Engine - Detect and scale circular/radial infographic layouts.

Handles templates where shapes are arranged around a center point (pie charts,
donut diagrams, circular step diagrams). These cannot be handled by the linear
or grid layout engines.

Architecture:
  1. Detect radial layout: shapes distributed around a centroid
  2. Group shapes into angular sectors (one per "stage")
  3. Scale by cloning a template sector and rotating around the center
"""

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple

from lxml import etree

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class RadialShape:
    """A shape in a radial layout with its angular position."""
    element: object  # lxml element
    name: str
    x: int
    y: int
    cx: int
    cy: int
    mid_x: int
    mid_y: int
    angle_deg: float  # angle from centroid in degrees (-180 to 180)
    distance: float   # distance from centroid
    sector: int = -1  # assigned sector index


@dataclass
class RadialLayout:
    """Detected radial layout parameters."""
    center_x: int
    center_y: int
    shapes: List[RadialShape]
    n_sectors: int
    sectors: List[List[RadialShape]]  # shapes grouped by sector
    # Coordinate space info (for shapes inside a group)
    is_group: bool = False
    group_element: object = None
    # Source fill colors per sector (scheme colors or hex)
    sector_colors: List[str] = field(default_factory=list)
    # Pattern A: step sub-groups (each grpSp = 1 sector unit with arc + icon + text)
    pattern: str = 'B'  # 'A' = step groups, 'B' = flat freeforms
    step_groups: List = field(default_factory=list)  # list of grpSp elements


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def _get_xfrm(el) -> Optional[Tuple[int, int, int, int, int]]:
    """Extract (x, y, cx, cy, rot) from an element's transform."""
    A = NS['a']
    P = NS['p']
    for prefix in ('{%s}spPr' % P, '{%s}spPr' % A, '{%s}grpSpPr' % P):
        xfrm = el.find('%s/{%s}xfrm' % (prefix, A))
        if xfrm is not None:
            off = xfrm.find('{%s}off' % A)
            ext = xfrm.find('{%s}ext' % A)
            if off is not None and ext is not None:
                rot = int(xfrm.get('rot', 0))
                return (int(off.get('x', 0)), int(off.get('y', 0)),
                        int(ext.get('cx', 0)), int(ext.get('cy', 0)), rot)
    return None


def _has_custom_geometry(el) -> bool:
    """Check if element has custom freeform geometry."""
    A = NS['a']
    return el.find('.//{%s}custGeom' % A) is not None


def _get_fill_color(el) -> str:
    """Extract primary fill color from a shape element."""
    A = NS['a']
    sp_pr = el.find('{%s}spPr' % A)
    if sp_pr is None:
        sp_pr = el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        return ''

    solid = sp_pr.find('{%s}solidFill' % A)
    if solid is not None:
        srgb = solid.find('{%s}srgbClr' % A)
        schm = solid.find('{%s}schemeClr' % A)
        if srgb is not None:
            return '#' + srgb.get('val', '')
        if schm is not None:
            return 'scheme:' + schm.get('val', '')

    grad = sp_pr.find('{%s}gradFill' % A)
    if grad is not None:
        # Use first gradient stop color
        gs = grad.find('.//{%s}gs' % A)
        if gs is not None:
            srgb = gs.find('{%s}srgbClr' % A)
            schm = gs.find('{%s}schemeClr' % A)
            if srgb is not None:
                return '#' + srgb.get('val', '')
            if schm is not None:
                return 'scheme:' + schm.get('val', '')
    return ''


def detect_radial_layout(elements: List, verbose: bool = False) -> Optional[RadialLayout]:
    """Detect if a set of elements forms a radial layout.

    Args:
        elements: List of lxml shape elements (sp, grpSp, etc.)
        verbose: Print debug info

    Returns:
        RadialLayout if detected, None otherwise.
    """
    # Build shape info
    shapes = []
    for el in elements:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag not in ('sp',):
            continue

        xf = _get_xfrm(el)
        if xf is None:
            continue

        x, y, cx, cy, rot = xf
        if cx < 10000 or cy < 10000:  # skip tiny shapes
            continue

        name = ''
        for sub in el.iter():
            if sub.tag.split('}')[-1] == 'cNvPr':
                name = sub.get('name', '')
                break

        # Only consider shapes with custom geometry (freeform arcs)
        if not _has_custom_geometry(el):
            continue

        shapes.append(RadialShape(
            element=el, name=name,
            x=x, y=y, cx=cx, cy=cy,
            mid_x=x + cx // 2, mid_y=y + cy // 2,
            angle_deg=0, distance=0,
        ))

    if len(shapes) < 3:
        return None

    # Compute centroid
    cent_x = sum(s.mid_x for s in shapes) // len(shapes)
    cent_y = sum(s.mid_y for s in shapes) // len(shapes)

    # Compute angles and distances
    for s in shapes:
        dx = s.mid_x - cent_x
        dy = s.mid_y - cent_y
        s.angle_deg = math.degrees(math.atan2(dy, dx))
        s.distance = math.sqrt(dx * dx + dy * dy)

    # Check if shapes are distributed radially (spread > 180°)
    angles = sorted(s.angle_deg for s in shapes)
    # Compute angular range considering wraparound
    if len(angles) >= 2:
        max_gap = 0
        for i in range(len(angles)):
            gap = angles[(i + 1) % len(angles)] - angles[i]
            if i == len(angles) - 1:
                gap = (angles[0] + 360) - angles[-1]
            max_gap = max(max_gap, gap)
        angular_coverage = 360 - max_gap
    else:
        angular_coverage = 0

    if angular_coverage < 180:
        if verbose:
            print(f"  Not radial: angular coverage {angular_coverage:.0f}° < 180°")
        return None

    # Determine number of sectors using multiple signals
    n_sectors = _detect_sector_count(shapes, verbose)

    # Cross-validate with fill color count (strong signal for equal-shapes-per-color designs)
    color_counts = {}
    for s in shapes:
        c = _get_fill_color(s.element)
        if c:
            color_counts[c] = color_counts.get(c, 0) + 1
    n_distinct_colors = len(color_counts)

    if n_distinct_colors >= 2:
        # Check if all colors have the same count (strong indicator)
        counts = list(color_counts.values())
        if len(set(counts)) == 1 and n_distinct_colors != n_sectors:
            if verbose:
                print(f"  Color override: {n_distinct_colors} colors "
                      f"(each x{counts[0]}) overrides geometric {n_sectors}")
            n_sectors = n_distinct_colors
        elif n_distinct_colors != n_sectors:
            # Colors are a tiebreaker if geometric detection is uncertain
            if verbose:
                print(f"  Color hint: {n_distinct_colors} distinct colors "
                      f"vs geometric {n_sectors}")
            # Prefer color count if it produces more balanced sectors
            if 2 <= n_distinct_colors <= 8:
                n_sectors = n_distinct_colors

    if n_sectors < 2:
        return None

    # Assign shapes to sectors (use color-aware assignment if colors are balanced)
    if n_distinct_colors == n_sectors and len(set(color_counts.values())) == 1:
        sectors = _assign_sectors_by_color(shapes, n_sectors)
    else:
        sectors = _assign_sectors(shapes, n_sectors, cent_x, cent_y)

    # Extract fill colors per sector (from the largest shape in each sector)
    sector_colors = []
    for sector_shapes in sectors:
        if sector_shapes:
            biggest = max(sector_shapes, key=lambda s: s.cx * s.cy)
            sector_colors.append(_get_fill_color(biggest.element))
        else:
            sector_colors.append('')

    if verbose:
        print(f"  Radial layout detected: {n_sectors} sectors, "
              f"{len(shapes)} shapes, center=({cent_x:,}, {cent_y:,})")
        for i, sec in enumerate(sectors):
            names = [s.name for s in sec]
            print(f"    Sector {i}: {len(sec)} shapes {names} color={sector_colors[i]}")

    return RadialLayout(
        center_x=cent_x, center_y=cent_y,
        shapes=shapes, n_sectors=n_sectors, sectors=sectors,
        sector_colors=sector_colors,
    )


def _detect_sector_count(shapes: List[RadialShape], verbose: bool = False) -> int:
    """Determine how many angular sectors the shapes form.

    Strategy: Use the TOP shapes by area as sector indicators. Each main
    sector typically has one dominant large shape. Count those, then verify
    they're evenly distributed around the circle.
    """
    n_total = len(shapes)
    if n_total < 3:
        return n_total

    # Sort by area descending
    by_area = sorted(shapes, key=lambda s: -(s.cx * s.cy))

    # Find natural break in area distribution (large gap between sizes)
    areas = [s.cx * s.cy for s in by_area]
    max_area = areas[0]

    # Try counts from 2 to min(8, n_total)
    best_count = 0
    best_score = float('inf')

    for try_n in range(2, min(9, n_total + 1)):
        # Take the top try_n shapes by area as sector indicators
        indicators = by_area[:try_n]

        # Check area coherence: indicators should have similar areas
        # (they're all "main sector shapes")
        ind_areas = [s.cx * s.cy for s in indicators]
        if ind_areas[-1] < ind_areas[0] * 0.15:
            # Area drop too large — we've included decorative shapes
            continue

        # Check angular distribution: indicators should be roughly evenly spaced
        ind_angles = sorted([(s.angle_deg % 360) for s in indicators])
        expected_gap = 360.0 / try_n

        # Compute angular gaps between consecutive indicators
        gaps = []
        for i in range(len(ind_angles)):
            next_a = ind_angles[(i + 1) % len(ind_angles)]
            curr_a = ind_angles[i]
            gap = (next_a - curr_a) % 360
            if gap == 0 and i < len(ind_angles) - 1:
                gap = 360  # shouldn't happen
            gaps.append(gap)

        # Score: variance of gaps from expected (lower = more even)
        if not gaps:
            continue
        gap_errors = [(g - expected_gap) ** 2 for g in gaps]
        score = math.sqrt(sum(gap_errors) / len(gap_errors))

        # Also verify all remaining shapes can be assigned to these sectors
        # (no shape should be too far from any indicator)
        max_dist = 0
        for s in shapes:
            sa = s.angle_deg % 360
            min_d = min(min(abs(sa - ia), 360 - abs(sa - ia))
                        for ia in ind_angles)
            max_dist = max(max_dist, min_d)

        # Penalty if some shapes are far from any sector center
        if max_dist > expected_gap * 0.6:
            score += max_dist

        if verbose:
            print(f"    try_n={try_n}: score={score:.1f}° gaps={[f'{g:.0f}' for g in gaps]}")

        if score < best_score:
            best_score = score
            best_count = try_n

    if verbose:
        print(f"  Detected {best_count} sectors (score={best_score:.1f}°)")

    return best_count


def _assign_sectors(shapes: List[RadialShape], n_sectors: int,
                    cent_x: int, cent_y: int) -> List[List[RadialShape]]:
    """Assign each shape to its angular sector."""
    sector_width = 360.0 / n_sectors

    # Find the best starting angle by trying to minimize total assignment error
    # Use the angle of the first large shape as reference
    large = sorted(shapes, key=lambda s: -(s.cx * s.cy))
    ref_angle = large[0].angle_deg if large else 0

    # Align sector boundaries so that the reference shape is centered in sector 0
    start_angle = ref_angle - sector_width / 2

    sectors = [[] for _ in range(n_sectors)]
    for s in shapes:
        # Normalize angle relative to start
        rel = (s.angle_deg - start_angle) % 360
        sector_idx = int(rel / sector_width)
        sector_idx = min(sector_idx, n_sectors - 1)
        s.sector = sector_idx
        sectors[sector_idx].append(s)

    return sectors


def _assign_sectors_by_color(shapes: List[RadialShape],
                             n_sectors: int) -> List[List[RadialShape]]:
    """Assign shapes to sectors based on fill color grouping.

    Groups shapes by their fill color, then sorts groups by average angle
    to produce spatially ordered sectors.
    """
    # Group by color
    color_groups = {}
    for s in shapes:
        c = _get_fill_color(s.element)
        if c not in color_groups:
            color_groups[c] = []
        color_groups[c].append(s)

    # Sort groups by average angle (produces spatial ordering)
    groups_with_angle = []
    for color, group_shapes in color_groups.items():
        avg_angle = sum(s.angle_deg for s in group_shapes) / len(group_shapes)
        groups_with_angle.append((avg_angle, group_shapes))
    groups_with_angle.sort(key=lambda x: x[0])

    # Build sectors (assign sector indices)
    sectors = []
    for i, (_, group_shapes) in enumerate(groups_with_angle):
        for s in group_shapes:
            s.sector = i
        sectors.append(group_shapes)

    # Pad with empty lists if we have fewer color groups than expected sectors
    while len(sectors) < n_sectors:
        sectors.append([])

    return sectors[:n_sectors]


# ---------------------------------------------------------------------------
# Curve densification — convert Bezier/arc to polylines for polar transform
# ---------------------------------------------------------------------------

def _cubic_bezier_points(p0, p1, p2, p3, n=16):
    """Evaluate cubic Bezier at n+1 evenly spaced t values."""
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        mt2 = mt * mt
        mt3 = mt2 * mt
        t2 = t * t
        t3 = t2 * t
        x = round(mt3 * p0[0] + 3 * mt2 * t * p1[0] + 3 * mt * t2 * p2[0] + t3 * p3[0])
        y = round(mt3 * p0[1] + 3 * mt2 * t * p1[1] + 3 * mt * t2 * p2[1] + t3 * p3[1])
        pts.append((x, y))
    return pts


def _quad_bezier_points(p0, p1, p2, n=16):
    """Evaluate quadratic Bezier at n+1 evenly spaced t values."""
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = round(mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0])
        y = round(mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1])
        pts.append((x, y))
    return pts


def _arc_to_points(curr_x, curr_y, wR, hR, stAng_60k, swAng_60k, n=16):
    """Convert OOXML arcTo to polyline points.

    OOXML arcTo angles are in 60000ths of a degree.
    The current point sits at stAng on the ellipse.
    """
    stAng_rad = stAng_60k * math.pi / (180.0 * 60000.0)
    swAng_rad = swAng_60k * math.pi / (180.0 * 60000.0)

    # Ellipse center derived from current point at stAng
    cx = curr_x - wR * math.cos(stAng_rad)
    cy = curr_y - hR * math.sin(stAng_rad)

    pts = []
    for i in range(n + 1):
        t = i / n
        angle = stAng_rad + t * swAng_rad
        x = round(cx + wR * math.cos(angle))
        y = round(cy + hR * math.sin(angle))
        pts.append((x, y))
    return pts


def _densify_curves(path_el, segments=16):
    """Replace all Bezier and arc commands in a path with lnTo sequences.

    This is a pre-processing step for the polar vertex transform.  Polar
    remapping moves individual points through (r, theta) space — this is
    correct for line endpoints but distorts Bezier/arc control points because
    the curve shape depends on the *relationship* between points, not just
    their positions.  Densifying to polylines eliminates curve distortion
    entirely and works for ALL custGeom shapes (arrows, petals, donuts, rings,
    wedges) without any shape-specific logic.
    """
    A = NS['a']

    # Quick check — skip if no curves present
    has_curves = False
    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('cubicBezTo', 'quadBezTo', 'arcTo'):
            has_curves = True
            break
    if not has_curves:
        return

    # ── Pass 1: read all commands, densifying curves ──
    new_commands = []  # list of (tag_name, [(x,y), ...])
    last_x, last_y = 0, 0

    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag

        if tag == 'moveTo':
            pt = child.find('{%s}pt' % A)
            x, y = int(pt.get('x', '0')), int(pt.get('y', '0'))
            new_commands.append(('moveTo', [(x, y)]))
            last_x, last_y = x, y

        elif tag == 'lnTo':
            pt = child.find('{%s}pt' % A)
            x, y = int(pt.get('x', '0')), int(pt.get('y', '0'))
            new_commands.append(('lnTo', [(x, y)]))
            last_x, last_y = x, y

        elif tag == 'cubicBezTo':
            pts = [(int(p.get('x', '0')), int(p.get('y', '0')))
                   for p in child.findall('{%s}pt' % A)]
            if len(pts) == 3:
                line_pts = _cubic_bezier_points(
                    (last_x, last_y), pts[0], pts[1], pts[2], segments)
                for lp in line_pts[1:]:  # skip p0 (= current point)
                    new_commands.append(('lnTo', [lp]))
                last_x, last_y = pts[2]
            else:
                # Malformed — keep as-is (fallback)
                new_commands.append(('cubicBezTo', pts))
                if pts:
                    last_x, last_y = pts[-1]

        elif tag == 'quadBezTo':
            pts = [(int(p.get('x', '0')), int(p.get('y', '0')))
                   for p in child.findall('{%s}pt' % A)]
            if len(pts) == 2:
                line_pts = _quad_bezier_points(
                    (last_x, last_y), pts[0], pts[1], segments)
                for lp in line_pts[1:]:
                    new_commands.append(('lnTo', [lp]))
                last_x, last_y = pts[1]
            else:
                new_commands.append(('quadBezTo', pts))
                if pts:
                    last_x, last_y = pts[-1]

        elif tag == 'arcTo':
            wR = int(child.get('wR', '0'))
            hR = int(child.get('hR', '0'))
            stAng = int(child.get('stAng', '0'))
            swAng = int(child.get('swAng', '0'))
            line_pts = _arc_to_points(
                last_x, last_y, wR, hR, stAng, swAng, segments)
            for lp in line_pts[1:]:
                new_commands.append(('lnTo', [lp]))
            if line_pts:
                last_x, last_y = line_pts[-1]

        elif tag == 'close':
            new_commands.append(('close', []))
        # else: ignore non-path children (e.g. avLst)

    # ── Pass 2: rebuild XML children ──
    # Remove existing path drawing commands
    to_remove = []
    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('moveTo', 'lnTo', 'cubicBezTo', 'quadBezTo', 'arcTo', 'close'):
            to_remove.append(child)
    for child in to_remove:
        path_el.remove(child)

    # Write densified commands
    for cmd, pts in new_commands:
        if cmd == 'moveTo':
            el = etree.SubElement(path_el, '{%s}moveTo' % A)
            pt_el = etree.SubElement(el, '{%s}pt' % A)
            pt_el.set('x', str(pts[0][0]))
            pt_el.set('y', str(pts[0][1]))
        elif cmd == 'lnTo':
            el = etree.SubElement(path_el, '{%s}lnTo' % A)
            pt_el = etree.SubElement(el, '{%s}pt' % A)
            pt_el.set('x', str(pts[0][0]))
            pt_el.set('y', str(pts[0][1]))
        elif cmd == 'close':
            etree.SubElement(path_el, '{%s}close' % A)


# ---------------------------------------------------------------------------
# Scaling: generate N sectors from source layout
# ---------------------------------------------------------------------------

def _extract_path_points(path_el) -> List[Tuple[str, List[Tuple[int, int]]]]:
    """Extract all point sequences from a custGeom path element.

    Returns list of (command, [(x,y), ...]) tuples where command is one of
    'moveTo', 'lnTo', 'cubicBezTo', 'quadBezTo', 'close'.
    """
    A = NS['a']
    commands = []
    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'close':
            commands.append(('close', []))
        elif tag in ('moveTo', 'lnTo', 'cubicBezTo', 'quadBezTo'):
            pts = []
            for pt_el in child.findall('{%s}pt' % A):
                px = int(pt_el.get('x', '0'))
                py = int(pt_el.get('y', '0'))
                pts.append((px, py))
            commands.append((tag, pts))
    return commands


def _write_path_points(path_el, commands: List[Tuple[str, List[Tuple[int, int]]]]):
    """Rewrite a custGeom path element with new point coordinates.

    Preserves the command structure, only updates x/y values.
    """
    A = NS['a']
    cmd_idx = 0
    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'close':
            cmd_idx += 1
            continue
        if tag in ('moveTo', 'lnTo', 'cubicBezTo', 'quadBezTo'):
            if cmd_idx < len(commands):
                _, new_pts = commands[cmd_idx]
                pt_els = child.findall('{%s}pt' % A)
                for j, pt_el in enumerate(pt_els):
                    if j < len(new_pts):
                        pt_el.set('x', str(new_pts[j][0]))
                        pt_el.set('y', str(new_pts[j][1]))
            cmd_idx += 1


def _transform_path_radial(
    el,
    center_x: int, center_y: int,
    src_sector_center_rad: float,
    angular_scale: float,
    rotation_rad: float,
):
    """Transform all custGeom path vertices of *el* through polar remapping.

    For every vertex:
      1. Map local path coords -> slide coords using the shape's xfrm.
      2. Convert to polar (r, theta) relative to *center*.
      3. Angular scale: theta_new = (theta - src_sector_center) * angular_scale
                                    + src_sector_center
      4. Rotate: theta_new += rotation_rad
      5. Back to Cartesian.
    After all vertices are transformed, recompute the bounding box, update
    xfrm off/ext, and convert vertices back to new local coords with updated
    path w/h.

    Returns (new_x, new_y, new_cx, new_cy) of the recomputed bounding box,
    or None if the element has no custGeom paths.
    """
    A = NS['a']

    # --- Get current xfrm ---------------------------------------------------
    xf = _get_xfrm(el)
    if xf is None:
        return None
    xfrm_x, xfrm_y, xfrm_cx, xfrm_cy, _rot = xf

    # --- Locate custGeom paths -----------------------------------------------
    cust_geom = el.find('.//{%s}custGeom' % A)
    if cust_geom is None:
        return None

    path_lst = cust_geom.find('{%s}pathLst' % A)
    if path_lst is None:
        return None

    paths = path_lst.findall('{%s}path' % A)
    if not paths:
        return None

    # Collect ALL slide-space transformed points (across all paths) so we can
    # compute the global bounding box once.
    all_slide_pts: List[Tuple[float, float]] = []
    # Per-path data: [(path_el, commands_with_slide_pts)]
    per_path = []

    for path_el in paths:
        # Densify curves BEFORE extracting points.  This converts Bezier
        # and arc commands to polylines so the polar transform operates on
        # individual line segments — eliminating curve distortion for ALL
        # radial shapes (arrows, petals, donuts, rings, wedges).
        _densify_curves(path_el)

        path_w = int(path_el.get('w', str(xfrm_cx))) or xfrm_cx
        path_h = int(path_el.get('h', str(xfrm_cy))) or xfrm_cy

        commands = _extract_path_points(path_el)
        slide_commands = []

        for cmd, pts in commands:
            slide_pts = []
            for px, py in pts:
                # Local path coords -> slide coords
                # Path coords can exceed path w/h or be negative, so use
                # proportional mapping (not clamped).
                sx = xfrm_x + (px / path_w) * xfrm_cx if path_w else float(xfrm_x)
                sy = xfrm_y + (py / path_h) * xfrm_cy if path_h else float(xfrm_y)

                # Slide coords -> polar relative to center
                dx = sx - center_x
                dy = sy - center_y
                r = math.hypot(dx, dy)
                theta = math.atan2(dy, dx)  # radians

                # Angular scale around source sector center
                # Normalize angle difference to [-π, π] to handle ±180° boundary
                d_theta = math.atan2(math.sin(theta - src_sector_center_rad),
                                     math.cos(theta - src_sector_center_rad))
                theta_new = d_theta * angular_scale + src_sector_center_rad

                # Rotate to target sector position
                theta_new += rotation_rad

                # Back to Cartesian (slide space)
                sx_new = center_x + r * math.cos(theta_new)
                sy_new = center_y + r * math.sin(theta_new)

                slide_pts.append((sx_new, sy_new))
                all_slide_pts.append((sx_new, sy_new))

            slide_commands.append((cmd, slide_pts))

        per_path.append((path_el, slide_commands, path_w, path_h))

    if not all_slide_pts:
        return None

    # --- Compute new bounding box from all transformed slide points ----------
    xs = [p[0] for p in all_slide_pts]
    ys = [p[1] for p in all_slide_pts]
    bbox_x = min(xs)
    bbox_y = min(ys)
    bbox_x2 = max(xs)
    bbox_y2 = max(ys)

    new_x = round(bbox_x)
    new_y = round(bbox_y)
    new_cx = max(1, round(bbox_x2 - bbox_x))
    new_cy = max(1, round(bbox_y2 - bbox_y))

    # --- Convert slide points back to local path coords and write back -------
    for path_el, slide_commands, _old_pw, _old_ph in per_path:
        # Preserve the original ratio between path dimensions and shape extent.
        # OOXML maps path coords (w/h space) → display (cx/cy space).  If the
        # original path used w=92% of cx, the new path must keep that ratio.
        ratio_w = _old_pw / xfrm_cx if xfrm_cx else 1.0
        ratio_h = _old_ph / xfrm_cy if xfrm_cy else 1.0
        new_path_w = max(1, round(new_cx * ratio_w))
        new_path_h = max(1, round(new_cy * ratio_h))

        local_commands = []
        for cmd, slide_pts in slide_commands:
            local_pts = []
            for sx_new, sy_new in slide_pts:
                # Slide coords -> new local path coords (in path w/h space)
                lx = round(((sx_new - bbox_x) / new_cx) * new_path_w) if new_cx else 0
                ly = round(((sy_new - bbox_y) / new_cy) * new_path_h) if new_cy else 0
                local_pts.append((lx, ly))
            local_commands.append((cmd, local_pts))

        # Update path w/h attributes (preserving original ratio)
        path_el.set('w', str(new_path_w))
        path_el.set('h', str(new_path_h))

        # Write new coordinates
        _write_path_points(path_el, local_commands)

    # --- Update xfrm ---------------------------------------------------------
    _set_xfrm_no_rot(el, new_x, new_y, new_cx, new_cy)

    return new_x, new_y, new_cx, new_cy


# ---------------------------------------------------------------------------
# Parametric Arc Generator — Ring Layer Detection
# ---------------------------------------------------------------------------

@dataclass
class RingLayer:
    """A concentric ring within a radial layout."""
    inner_r: float  # EMU
    outer_r: float  # EMU
    shapes: List[RadialShape]
    has_arrow: bool
    style_source: object  # lxml element for copying line/effect/text styles


def _get_shape_vertex_radii(el, cx: int, cy: int) -> List[float]:
    """Get all vertex radii of a shape relative to a center point."""
    A = NS['a']
    cg = el.find('.//{%s}custGeom' % A)
    if cg is None:
        return []
    pl = cg.find('{%s}pathLst' % A)
    if pl is None:
        return []
    xf = el.find('.//{%s}xfrm' % A)
    if xf is None:
        return []
    off = xf.find('{%s}off' % A)
    ext = xf.find('{%s}ext' % A)
    x0, y0 = int(off.get('x')), int(off.get('y'))
    w, h = int(ext.get('cx')), int(ext.get('cy'))
    radii = []
    for pe in pl.findall('{%s}path' % A):
        pw = int(pe.get('w', str(w))) or w
        ph = int(pe.get('h', str(h))) or h
        for cmd_el in pe:
            for pt in cmd_el.findall('{%s}pt' % A):
                px, py = int(pt.get('x', '0')), int(pt.get('y', '0'))
                sx = x0 + (px / pw) * w if pw else x0
                sy = y0 + (py / ph) * h if ph else y0
                radii.append(math.hypot(sx - cx, sy - cy))
    return radii


def _shape_has_lnTo(el) -> bool:
    """Check if a shape's custGeom path contains lnTo commands (arrow indicator)."""
    A = NS['a']
    cg = el.find('.//{%s}custGeom' % A)
    if cg is None:
        return False
    pl = cg.find('{%s}pathLst' % A)
    if pl is None:
        return False
    for pe in pl.findall('{%s}path' % A):
        for cmd_el in pe:
            if cmd_el.tag.split('}')[-1] == 'lnTo':
                return True
    return False


def detect_ring_layers(layout: RadialLayout,
                       verbose: bool = False) -> List[RingLayer]:
    """Detect concentric ring layers from the shapes in a radial layout.

    Groups shapes across ALL sectors by their mid-radius into ring layers.
    Each layer has its own inner_r and outer_r extracted from its shapes'
    actual vertex radii.
    """
    cx, cy = layout.center_x, layout.center_y
    src_n = layout.n_sectors

    # Compute mid-radius for each shape
    shape_mids = []  # (mid_r, RadialShape)
    for s in layout.shapes:
        radii = _get_shape_vertex_radii(s.element, cx, cy)
        if radii:
            mid_r = sum(radii) / len(radii)
            shape_mids.append((mid_r, s))
    if not shape_mids:
        return []

    shape_mids.sort(key=lambda x: x[0])

    # Expected number of layers = shapes_per_sector
    n_shapes = len(shape_mids)
    shapes_per_sector = n_shapes / src_n
    n_layers = max(1, round(shapes_per_sector))

    if n_layers == 1:
        # Single ring layer
        all_radii = []
        for _, s in shape_mids:
            all_radii.extend(_get_shape_vertex_radii(s.element, cx, cy))
        all_radii.sort()
        inner_r, outer_r = _extract_inner_outer_radii(all_radii)
        has_arrow = any(_shape_has_lnTo(s.element) for _, s in shape_mids)
        layer = RingLayer(
            inner_r=inner_r, outer_r=outer_r,
            shapes=[s for _, s in shape_mids],
            has_arrow=has_arrow,
            style_source=shape_mids[0][1].element,
        )
        if verbose:
            print(f"    Ring layer 0: inner={inner_r/914400:.2f}\" outer={outer_r/914400:.2f}\" "
                  f"({len(shape_mids)} shapes) arrow={has_arrow}")
        return [layer]

    # Multi-layer: find the (n_layers-1) largest gaps in mid_r to split
    gaps = []
    for i in range(len(shape_mids) - 1):
        gap = shape_mids[i + 1][0] - shape_mids[i][0]
        gaps.append((gap, i))
    gaps.sort(reverse=True)
    split_indices = sorted([g[1] for g in gaps[:n_layers - 1]])

    # Build layers from split points
    layers = []
    prev = 0
    boundaries = split_indices + [len(shape_mids) - 1]
    for si in boundaries:
        layer_shapes = shape_mids[prev:si + 1]
        prev = si + 1
        if not layer_shapes:
            continue
        all_radii = []
        for _, s in layer_shapes:
            all_radii.extend(_get_shape_vertex_radii(s.element, cx, cy))
        all_radii.sort()
        inner_r, outer_r = _extract_inner_outer_radii(all_radii)
        has_arrow = any(_shape_has_lnTo(s.element) for _, s in layer_shapes)
        layer = RingLayer(
            inner_r=inner_r, outer_r=outer_r,
            shapes=[s for _, s in layer_shapes],
            has_arrow=has_arrow,
            style_source=layer_shapes[0][1].element,
        )
        layers.append(layer)

    layers.sort(key=lambda l: l.inner_r)

    if verbose:
        for i, l in enumerate(layers):
            print(f"    Ring layer {i}: inner={l.inner_r/914400:.2f}\" outer={l.outer_r/914400:.2f}\" "
                  f"({len(l.shapes)} shapes) arrow={l.has_arrow}")

    return layers


def _extract_inner_outer_radii(sorted_radii: List[float]) -> Tuple[float, float]:
    """Extract inner and outer radius from a sorted list of vertex radii.

    Uses the largest gap in the radius distribution to split into inner and
    outer groups. Returns (inner_r, outer_r).
    """
    if not sorted_radii:
        return (0.0, 0.0)
    n = len(sorted_radii)
    if n < 4:
        return (sorted_radii[0], sorted_radii[-1])

    max_gap = 0
    max_gap_idx = n // 2
    for i in range(n - 1):
        gap = sorted_radii[i + 1] - sorted_radii[i]
        if gap > max_gap:
            max_gap = gap
            max_gap_idx = i

    total_range = sorted_radii[-1] - sorted_radii[0]
    if total_range > 0 and max_gap < total_range * 0.15:
        # No clear bimodal split — use min/max
        return (sorted_radii[0], sorted_radii[-1])

    inner_group = sorted_radii[:max_gap_idx + 1]
    outer_group = sorted_radii[max_gap_idx + 1:]
    inner_r = inner_group[len(inner_group) // 2]  # median
    outer_r = outer_group[len(outer_group) // 2]   # median
    return (inner_r, outer_r)



def _bezier_arc_points(cx, cy, r, start_rad, end_rad):
    """Generate cubic Bezier commands approximating a circular arc.

    Uses k = (4/3) * tan(theta/4) * r. Splits arcs > 90deg into segments.
    Returns list of path commands: first is moveTo, rest are cubicBezTo.
    """
    import math
    sweep = end_rad - start_rad
    if abs(sweep) < 1e-9:
        return []
    max_seg = math.pi / 2
    n_segs = max(1, math.ceil(abs(sweep) / max_seg))
    seg_angle = sweep / n_segs

    commands = []
    for seg_i in range(n_segs):
        a0 = start_rad + seg_i * seg_angle
        a1 = a0 + seg_angle
        theta = a1 - a0
        k = (4.0 / 3.0) * math.tan(theta / 4.0)
        p0x = cx + r * math.cos(a0)
        p0y = cy + r * math.sin(a0)
        p1x = cx + r * math.cos(a1)
        p1y = cy + r * math.sin(a1)
        cp0x = p0x - k * r * math.sin(a0)
        cp0y = p0y + k * r * math.cos(a0)
        cp1x = p1x + k * r * math.sin(a1)
        cp1y = p1y - k * r * math.cos(a1)
        if seg_i == 0:
            commands.append(('moveTo', [(round(p0x), round(p0y))]))
        commands.append(('cubicBezTo', [
            (round(cp0x), round(cp0y)),
            (round(cp1x), round(cp1y)),
            (round(p1x), round(p1y)),
        ]))
    return commands


def _build_arc_sector_path(inner_r, outer_r, start_deg, end_deg,
                           center_x, center_y, has_arrow=True,
                           arrow_depth=0.12):
    """Build arc sector path: outer arc -> arrow tip -> inner arc reversed -> close."""
    start_rad = math.radians(start_deg)
    end_rad = math.radians(end_deg)
    mid_r = (inner_r + outer_r) / 2

    if has_arrow:
        arrow_angle = (end_rad - start_rad) * arrow_depth
        arc_end_rad = end_rad - arrow_angle
    else:
        arc_end_rad = end_rad

    commands = []

    # Outer arc
    outer_cmds = _bezier_arc_points(center_x, center_y, outer_r, start_rad, arc_end_rad)
    commands.extend(outer_cmds)

    if has_arrow:
        tip_x = round(center_x + mid_r * math.cos(end_rad))
        tip_y = round(center_y + mid_r * math.sin(end_rad))
        commands.append(('lnTo', [(tip_x, tip_y)]))
        inner_end_x = round(center_x + inner_r * math.cos(arc_end_rad))
        inner_end_y = round(center_y + inner_r * math.sin(arc_end_rad))
        commands.append(('lnTo', [(inner_end_x, inner_end_y)]))
    else:
        inner_end_x = round(center_x + inner_r * math.cos(arc_end_rad))
        inner_end_y = round(center_y + inner_r * math.sin(arc_end_rad))
        commands.append(('lnTo', [(inner_end_x, inner_end_y)]))

    # Inner arc (reverse)
    inner_cmds = _bezier_arc_points(center_x, center_y, inner_r, arc_end_rad, start_rad)
    for cmd, pts in inner_cmds:
        if cmd == 'moveTo':
            continue
        commands.append((cmd, pts))

    commands.append(('close', []))
    return commands


def _path_bounding_box(commands):
    """Compute bounding box of path commands. Returns (min_x, min_y, width, height)."""
    all_x, all_y = [], []
    for _, pts in commands:
        for px, py in pts:
            all_x.append(px)
            all_y.append(py)
    if not all_x:
        return (0, 0, 0, 0)
    mn_x, mn_y = min(all_x), min(all_y)
    return (mn_x, mn_y, max(all_x) - mn_x, max(all_y) - mn_y)


_next_shape_id = 9000


def _build_custgeom_sp(commands, fill_color, style_source=None,
                       shape_name='Arc'):
    """Build a complete OOXML <p:sp> element with custGeom from path commands."""
    global _next_shape_id
    A = NS['a']
    P = NS['p']

    bbox_x, bbox_y, bbox_w, bbox_h = _path_bounding_box(commands)
    bbox_w = max(bbox_w, 1)
    bbox_h = max(bbox_h, 1)

    local_commands = []
    for cmd, pts in commands:
        local_pts = [(px - bbox_x, py - bbox_y) for px, py in pts]
        local_commands.append((cmd, local_pts))

    sp = etree.Element('{%s}sp' % P)
    _next_shape_id += 1
    nv = etree.SubElement(sp, '{%s}nvSpPr' % P)
    etree.SubElement(nv, '{%s}cNvPr' % P,
                     id=str(_next_shape_id), name=shape_name)
    etree.SubElement(nv, '{%s}cNvSpPr' % P)
    etree.SubElement(nv, '{%s}nvPr' % P)

    sp_pr = etree.SubElement(sp, '{%s}spPr' % P)
    xfrm = etree.SubElement(sp_pr, '{%s}xfrm' % A)
    etree.SubElement(xfrm, '{%s}off' % A, x=str(bbox_x), y=str(bbox_y))
    etree.SubElement(xfrm, '{%s}ext' % A, cx=str(bbox_w), cy=str(bbox_h))

    cust_geom = etree.SubElement(sp_pr, '{%s}custGeom' % A)
    etree.SubElement(cust_geom, '{%s}avLst' % A)
    etree.SubElement(cust_geom, '{%s}gdLst' % A)
    etree.SubElement(cust_geom, '{%s}ahLst' % A)
    etree.SubElement(cust_geom, '{%s}cxnLst' % A)
    etree.SubElement(cust_geom, '{%s}rect' % A, l='l', t='t', r='r', b='b')
    path_lst = etree.SubElement(cust_geom, '{%s}pathLst' % A)
    path_el = etree.SubElement(path_lst, '{%s}path' % A,
                                w=str(bbox_w), h=str(bbox_h))

    for cmd, pts in local_commands:
        if cmd == 'moveTo':
            move = etree.SubElement(path_el, '{%s}moveTo' % A)
            etree.SubElement(move, '{%s}pt' % A,
                             x=str(pts[0][0]), y=str(pts[0][1]))
        elif cmd == 'lnTo':
            for px, py in pts:
                ln = etree.SubElement(path_el, '{%s}lnTo' % A)
                etree.SubElement(ln, '{%s}pt' % A, x=str(px), y=str(py))
        elif cmd == 'cubicBezTo':
            bez = etree.SubElement(path_el, '{%s}cubicBezTo' % A)
            for px, py in pts:
                etree.SubElement(bez, '{%s}pt' % A, x=str(px), y=str(py))
        elif cmd == 'close':
            etree.SubElement(path_el, '{%s}close' % A)

    # solidFill right after custGeom
    solid = etree.SubElement(sp_pr, '{%s}solidFill' % A)
    if fill_color.startswith('scheme:'):
        etree.SubElement(solid, '{%s}schemeClr' % A, val=fill_color[7:])
    elif fill_color.startswith('#'):
        etree.SubElement(solid, '{%s}srgbClr' % A, val=fill_color[1:])
    elif fill_color:
        etree.SubElement(solid, '{%s}srgbClr' % A, val=fill_color)
    else:
        etree.SubElement(solid, '{%s}srgbClr' % A, val='808080')

    # Copy line/effect styles from source
    if style_source is not None:
        src_sp_pr = style_source.find('{%s}spPr' % P)
        if src_sp_pr is None:
            src_sp_pr = style_source.find('{%s}spPr' % A)
        if src_sp_pr is not None:
            ln = src_sp_pr.find('{%s}ln' % A)
            if ln is not None:
                sp_pr.append(deepcopy(ln))
            effect = src_sp_pr.find('{%s}effectLst' % A)
            if effect is not None:
                sp_pr.append(deepcopy(effect))

    # txBody (required by PowerPoint)
    if style_source is not None:
        tx_body = style_source.find('{%s}txBody' % P)
        if tx_body is not None:
            sp.append(deepcopy(tx_body))
        else:
            _add_minimal_txbody(sp)
    else:
        _add_minimal_txbody(sp)

    return sp


def _add_minimal_txbody(sp):
    """Add a minimal p:txBody to a p:sp element."""
    A = NS['a']
    P = NS['p']
    tx_body = etree.SubElement(sp, '{%s}txBody' % P)
    etree.SubElement(tx_body, '{%s}bodyPr' % A, wrap='square', rtlCol='0')
    etree.SubElement(tx_body, '{%s}lstStyle' % A)
    p = etree.SubElement(tx_body, '{%s}p' % A)
    etree.SubElement(p, '{%s}endParaRPr' % A, lang='en-US')


def generate_parametric_arcs(layout, target_count, verbose=False):
    """Generate target_count arc sectors parametrically using ring layer detection.

    1. Detect concentric ring layers from source shapes
    2. For each ring layer, extract inner_r and outer_r
    3. For each target sector x each ring layer, build a Bezier arc shape
    4. Colors cycle through source sector palette
    """
    cx = float(layout.center_x)
    cy = float(layout.center_y)
    colors = list(layout.sector_colors)

    if verbose:
        print(f"  Parametric arc generation ({target_count} sectors):")

    layers = detect_ring_layers(layout, verbose=verbose)
    if not layers:
        if verbose:
            print("    No ring layers detected")
        return []

    # Starting angle from source sector 0
    if layout.sectors and layout.sectors[0]:
        s0_angles = [math.degrees(math.atan2(s.mid_y - layout.center_y,
                                              s.mid_x - layout.center_x))
                     for s in layout.sectors[0]]
        start_offset_deg = sum(s0_angles) / len(s0_angles) - (360.0 / layout.n_sectors) / 2
    else:
        start_offset_deg = -90

    # Gap between sectors (3% of full circle)
    total_gap_fraction = 0.03
    gap_deg = (360.0 * total_gap_fraction) / target_count
    sector_sweep = (360.0 - gap_deg * target_count) / target_count

    if verbose:
        print(f"    {len(layers)} ring layer(s), gap={gap_deg:.1f}, sweep={sector_sweep:.1f}")

    results = []
    for i in range(target_count):
        sector_start = start_offset_deg + i * (sector_sweep + gap_deg)
        sector_end = sector_start + sector_sweep
        color = colors[i % len(colors)] if colors else ''

        for li, layer in enumerate(layers):
            commands = _build_arc_sector_path(
                layer.inner_r, layer.outer_r,
                sector_start, sector_end,
                cx, cy,
                has_arrow=layer.has_arrow,
            )
            sp = _build_custgeom_sp(
                commands, color,
                style_source=layer.style_source,
                shape_name=f'Arc {i + 1} L{li}',
            )
            results.append(sp)

    if verbose:
        print(f"    Generated {len(results)} arc shapes "
              f"({target_count} sectors x {len(layers)} layers)")

    return results



def _set_xfrm_no_rot(el, x: int, y: int, cx: int, cy: int):
    """Set element position and size, clearing any rotation.

    After polar remapping the rotation is baked into the vertices, so the
    xfrm rotation should be zero.
    """
    A = NS['a']
    P = NS['p']

    xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (A, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is not None:
        off.set('x', str(x))
        off.set('y', str(y))
    if ext is not None:
        ext.set('cx', str(cx))
        ext.set('cy', str(cy))

    # Remove rotation — it's now baked into path vertices
    if 'rot' in xfrm.attrib:
        del xfrm.attrib['rot']


def _generate_group_rotation(layout: RadialLayout, target_count: int,
                              verbose: bool = False) -> List:
    """Pattern A: rescale arc geometry + reposition children around radial center.

    Each step group (arc + icon + text) is treated as a single unit.
    For N target sectors, we deepcopy a template group N times. For each copy:
      1. The custGeom arc is angularly rescaled (sweep changes) and rotated
         using _transform_path_radial (vertex-level polar remapping).
      2. Non-arc children (icon, text) are orbitally repositioned: their center
         is rotated around the radial center by the same angular delta.
      3. The group bounds (off/ext, chOff/chExt) are recomputed to fit.

    No OOXML rot is applied — the geometry and positions are transformed directly.

    Returns list of grpSp elements (one per target sector).
    """
    if not layout.step_groups:
        return []

    cent_x = layout.center_x
    cent_y = layout.center_y
    src_n = layout.n_sectors

    # Use the first step group as template
    template_group = layout.step_groups[0]
    template_shape = layout.shapes[0]

    # Compute template arc's angular center (in radians)
    tmpl_angle_rad = math.radians(template_shape.angle_deg)

    # Angular scale: target_sweep / source_sweep
    angular_scale = float(src_n) / float(target_count)

    # Sector spacing
    tgt_sector_deg = 360.0 / target_count
    start_angle_deg = layout.shapes[0].angle_deg

    if verbose:
        print(f"  Pattern A group rotation: {src_n} -> {target_count} sectors, "
              f"angular_scale={angular_scale:.3f}, "
              f"template angle={template_shape.angle_deg:.1f}°")

    results = []
    for i in range(target_count):
        tgt_angle_deg = start_angle_deg + i * tgt_sector_deg
        delta_deg = tgt_angle_deg - template_shape.angle_deg
        delta_rad = math.radians(delta_deg)

        # Deepcopy the template step group
        new_grp = deepcopy(template_group)

        # Process each child element
        for child in new_grp:
            child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if child_tag in ('nvGrpSpPr', 'grpSpPr'):
                continue

            if child_tag == 'sp' and _has_custom_geometry(child):
                # Arc shape: angularly rescale + rotate vertices
                _transform_path_radial(
                    child, cent_x, cent_y,
                    src_sector_center_rad=tmpl_angle_rad,
                    angular_scale=angular_scale,
                    rotation_rad=delta_rad,
                )
            else:
                # Non-arc child (icon/pic, text): rotate position around center
                _rotate_child_position(child, cent_x, cent_y, delta_deg)

        # Recolor the arc
        color_idx = i % len(layout.sector_colors) if layout.sector_colors else 0
        color = layout.sector_colors[color_idx] if layout.sector_colors else ''
        if color:
            _recolor_step_group(new_grp, color)

        # Renumber IDs
        _renumber_group_ids(new_grp, i)

        # Recompute group bounds from children
        _recompute_step_group_bounds(new_grp)

        results.append(new_grp)

    if verbose:
        print(f"  Pattern A: generated {target_count} step groups "
              f"(angular scale {angular_scale:.2f}x, "
              f"sector spacing {tgt_sector_deg:.1f}°)")

    return results


def _rotate_child_position(el, cent_x: int, cent_y: int, delta_deg: float):
    """Rotate a child element's position around the radial center.

    Works for sp, pic, cxnSp — anything with spPr/xfrm containing off/ext.
    """
    A = NS['a']
    P = NS['p']

    xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (A, A))
    if xfrm is None:
        # Try blipFill-based pic elements
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is None or ext is None:
        return

    x = int(off.get('x', '0'))
    y = int(off.get('y', '0'))
    cx = int(ext.get('cx', '0'))
    cy = int(ext.get('cy', '0'))

    # Rotate the element's center around the radial center
    mid_x = x + cx // 2
    mid_y = y + cy // 2
    new_mid_x, new_mid_y = _rotate_position(mid_x, mid_y, cent_x, cent_y, delta_deg)

    # Update position (keep size unchanged)
    off.set('x', str(round(new_mid_x - cx // 2)))
    off.set('y', str(round(new_mid_y - cy // 2)))


def _recompute_step_group_bounds(grp):
    """Recompute a step group's off/ext and chOff/chExt from its children."""
    A = NS['a']
    P = NS['p']

    min_x, min_y = float('inf'), float('inf')
    max_x, max_y = float('-inf'), float('-inf')

    for child in grp:
        child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if child_tag in ('nvGrpSpPr', 'grpSpPr'):
            continue

        xf = _get_xfrm(child)
        if xf is None:
            continue
        x, y, cx, cy, _rot = xf
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x + cx)
        max_y = max(max_y, y + cy)

    if min_x == float('inf'):
        return

    new_x = round(min_x)
    new_y = round(min_y)
    new_cx = round(max_x - min_x)
    new_cy = round(max_y - min_y)

    grp_sp_pr = grp.find('{%s}grpSpPr' % P)
    if grp_sp_pr is None:
        return
    xfrm = grp_sp_pr.find('{%s}xfrm' % A)
    if xfrm is None:
        return

    # Remove any rotation (geometry is transformed directly)
    if 'rot' in xfrm.attrib:
        del xfrm.attrib['rot']

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    ch_off = xfrm.find('{%s}chOff' % A)
    ch_ext = xfrm.find('{%s}chExt' % A)

    if off is not None:
        off.set('x', str(new_x))
        off.set('y', str(new_y))
    if ext is not None:
        ext.set('cx', str(new_cx))
        ext.set('cy', str(new_cy))
    # Keep chOff/chExt = off/ext (1:1 mapping)
    if ch_off is not None:
        ch_off.set('x', str(new_x))
        ch_off.set('y', str(new_y))
    if ch_ext is not None:
        ch_ext.set('cx', str(new_cx))
        ch_ext.set('cy', str(new_cy))


def _recolor_step_group(grp, color: str):
    """Recolor the custGeom shape(s) inside a step group."""
    for child in grp:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'sp' and _has_custom_geometry(child):
            _set_fill_color(child, color)


_group_id_counter = 20000


def _renumber_group_ids(grp, sector_idx: int):
    """Assign unique cNvPr ids to all elements in a group."""
    global _group_id_counter
    for el in grp.iter():
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag == 'cNvPr':
            _group_id_counter += 1
            el.set('id', str(_group_id_counter))
            # Optionally update name to reflect sector index
            old_name = el.get('name', '')
            if old_name:
                # Replace "Step N" or "Group N" with sector index
                import re
                new_name = re.sub(r'(\d+)', str(sector_idx + 1), old_name, count=1)
                if new_name != old_name:
                    el.set('name', new_name)


def generate_radial(layout: RadialLayout, target_count: int,
                    verbose: bool = False) -> List:
    """Generate scaled radial layout with target_count sectors.

    Roundtrip case (target == source count):
      Deep-copies ALL original shapes unchanged — preserves exact geometry,
      per-sector uniqueness, and avoids any transform drift.

    Scaling case (target != source count):
      Uses the richest sector (most shapes) as template, then for each
      target sector:
        - Deep copies the template shapes
        - Transforms every custGeom path vertex through polar remapping
          (angular scale + rotation)
        - Recomputes bounding boxes from transformed vertices
        - Cycles fill colors through the source sector palette

    Args:
        layout: Detected RadialLayout
        target_count: Desired number of sectors/stages

    Returns:
        List of new lxml elements to replace the original shapes.
    """
    if not layout.sectors:
        return []

    src_n = layout.n_sectors

    # --- Roundtrip: preserve originals exactly ---
    if target_count == src_n:
        if layout.pattern == 'A' and layout.step_groups:
            # Pattern A roundtrip: deepcopy step groups
            results = [deepcopy(sg) for sg in layout.step_groups]
        else:
            results = [deepcopy(s.element) for s in layout.shapes]
        if verbose:
            print(f"  Radial: roundtrip {src_n} sectors (pattern {layout.pattern}) — "
                  f"preserved {len(results)} original elements unchanged")
        return results

    # --- Pattern A: group-level rotation ---
    if layout.pattern == 'A' and layout.step_groups:
        results = _generate_group_rotation(layout, target_count, verbose=verbose)
        if results:
            if verbose:
                print(f"  Radial: generated {target_count} sectors "
                      f"({len(results)} step groups) from {src_n}-sector Pattern A")
            return results
        if verbose:
            print("  Pattern A group rotation failed, falling back to parametric")

    # --- Pattern B: parametric arc generation ---
    results = generate_parametric_arcs(layout, target_count, verbose=verbose)

    if not results:
        if verbose:
            print("  Parametric generation failed, falling back to rigid rotation")
        results = _generate_rigid_rotation(layout, target_count, verbose)

    if verbose:
        print(f"  Radial: generated {target_count} sectors "
              f"({len(results)} shapes) from {src_n}-sector source")

    return results


def _generate_rigid_rotation(layout: RadialLayout, target_count: int,
                             verbose: bool = False) -> List:
    """Fallback: rigid-body rotation for non-arc radial shapes."""
    src_n = layout.n_sectors
    cent_x = layout.center_x
    cent_y = layout.center_y
    tgt_sector_width_deg = 360.0 / target_count

    template_idx = max(range(len(layout.sectors)),
                       key=lambda i: len(layout.sectors[i]))
    template_sector = layout.sectors[template_idx]

    if not template_sector:
        return []

    tmpl_angles = [
        math.degrees(math.atan2(s.mid_y - cent_y, s.mid_x - cent_x))
        for s in template_sector
    ]
    tmpl_center_deg = sum(tmpl_angles) / len(tmpl_angles)

    results = []
    for i in range(target_count):
        rotation_deg = i * tgt_sector_width_deg

        color_idx = i % len(layout.sector_colors) if layout.sector_colors else 0
        color = layout.sector_colors[color_idx] if layout.sector_colors else ''

        for s in template_sector:
            new_el = deepcopy(s.element)

            new_mid_x, new_mid_y = _rotate_position(
                s.mid_x, s.mid_y, cent_x, cent_y, rotation_deg,
            )
            new_x = round(new_mid_x - s.cx / 2)
            new_y = round(new_mid_y - s.cy / 2)

            _set_xfrm(new_el, new_x, new_y, s.cx, s.cy, rotation_deg)

            if color:
                _set_fill_color(new_el, color)

            results.append(new_el)

    return results


def _rotate_position(x: int, y: int, cx: int, cy: int,
                     angle_deg: float) -> Tuple[int, int]:
    """Rotate point (x,y) around center (cx,cy) by angle_deg degrees."""
    rad = math.radians(angle_deg)
    dx = x - cx
    dy = y - cy
    new_x = dx * math.cos(rad) - dy * math.sin(rad) + cx
    new_y = dx * math.sin(rad) + dy * math.cos(rad) + cy
    return round(new_x), round(new_y)


def _set_xfrm(el, x: int, y: int, cx: int, cy: int, rot_deg: float):
    """Set element position, size, and rotation."""
    A = NS['a']
    P = NS['p']

    xfrm = el.find('{%s}spPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        xfrm = el.find('{%s}spPr/{%s}xfrm' % (A, A))
    if xfrm is None:
        return

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)

    if off is not None:
        off.set('x', str(x))
        off.set('y', str(y))
    if ext is not None:
        ext.set('cx', str(cx))
        ext.set('cy', str(cy))

    # Add rotation (cumulative with existing)
    existing_rot = int(xfrm.get('rot', 0))
    new_rot = existing_rot + round(rot_deg * 60000)  # convert degrees to 60000ths
    if new_rot != 0:
        xfrm.set('rot', str(new_rot))
    elif 'rot' in xfrm.attrib:
        del xfrm.attrib['rot']


def _set_fill_color(el, color: str):
    """Set fill color on a shape element."""
    A = NS['a']
    P = NS['p']

    sp_pr = el.find('{%s}spPr' % A)
    if sp_pr is None:
        sp_pr = el.find('{%s}spPr' % P)
    if sp_pr is None:
        return

    # Remove existing fill
    for fill_tag in ('solidFill', 'gradFill', 'noFill', 'pattFill'):
        existing = sp_pr.find('{%s}%s' % (A, fill_tag))
        if existing is not None:
            sp_pr.remove(existing)

    # Add new solid fill
    solid = etree.SubElement(sp_pr, '{%s}solidFill' % A)
    if color.startswith('scheme:'):
        scheme_name = color[7:]
        etree.SubElement(solid, '{%s}schemeClr' % A, val=scheme_name)
    elif color.startswith('#'):
        hex_color = color[1:]
        etree.SubElement(solid, '{%s}srgbClr' % A, val=hex_color)
    else:
        # Try as hex
        etree.SubElement(solid, '{%s}srgbClr' % A, val=color)

    # Move solidFill to correct OOXML position: after geometry (custGeom/prstGeom),
    # before ln/effectLst.  Schema order: xfrm → geometry → fill → ln → effectLst.
    geom = sp_pr.find('{%s}custGeom' % A)
    if geom is None:
        geom = sp_pr.find('{%s}prstGeom' % A)
    if geom is not None:
        geom_idx = list(sp_pr).index(geom)
        sp_pr.remove(solid)
        sp_pr.insert(geom_idx + 1, solid)
    else:
        # No geometry element — place after xfrm as fallback
        xfrm = sp_pr.find('{%s}xfrm' % A)
        if xfrm is not None:
            xfrm_idx = list(sp_pr).index(xfrm)
            sp_pr.remove(solid)
            sp_pr.insert(xfrm_idx + 1, solid)


# ---------------------------------------------------------------------------
# High-level: analyze a slide for radial content
# ---------------------------------------------------------------------------

def find_radial_infographic(sp_tree, verbose: bool = False) -> Optional[Tuple[RadialLayout, object]]:
    """Find the main radial infographic on a slide.

    Checks both:
    1. Groups containing many freeform shapes (circular1, circular2 pattern)
    2. Top-level freeform shapes forming a circle (circular pattern)

    Returns:
        (RadialLayout, container_element) or None.
        container_element is the group containing the shapes, or sp_tree for top-level.
    """
    P = NS['p']
    A = NS['a']

    # Strategy 0: Pattern A — groups containing step sub-GROUPS
    # (e.g., upload_circular: each sub-group = arc + icon + text)
    for child in sp_tree:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag != 'grpSp':
            continue

        # Check for grpSp sub-children that each contain at least 1 custGeom sp
        sub_groups = [c for c in child
                      if (c.tag.split('}')[-1] if '}' in c.tag else c.tag) == 'grpSp']
        if len(sub_groups) < 2:
            continue

        # Validate: each sub-group must have at least 1 custGeom sp child
        valid_step_groups = []
        for sg in sub_groups:
            sg_sp = [c for c in sg
                     if (c.tag.split('}')[-1] if '}' in c.tag else c.tag) == 'sp']
            if any(_has_custom_geometry(s) for s in sg_sp):
                valid_step_groups.append(sg)

        if len(valid_step_groups) < 2:
            continue

        # Pattern A detected — build layout from step group positions
        step_shapes = []
        step_colors = []
        for sg in valid_step_groups:
            xf = _get_xfrm(sg)
            if xf is None:
                continue
            x, y, cx, cy, rot = xf
            mid_x = x + cx // 2
            mid_y = y + cy // 2
            name = ''
            for sub in sg.iter():
                if sub.tag.split('}')[-1] == 'cNvPr':
                    name = sub.get('name', '')
                    break
            step_shapes.append(RadialShape(
                element=sg, name=name,
                x=x, y=y, cx=cx, cy=cy,
                mid_x=mid_x, mid_y=mid_y,
                angle_deg=0, distance=0,
            ))
            # Extract color from the custGeom sp inside the step group
            for sp_child in sg:
                if (sp_child.tag.split('}')[-1] if '}' in sp_child.tag else sp_child.tag) == 'sp':
                    if _has_custom_geometry(sp_child):
                        step_colors.append(_get_fill_color(sp_child))
                        break
            else:
                step_colors.append('')

        if len(step_shapes) < 2:
            continue

        # Compute centroid from step group centers
        cent_x = sum(s.mid_x for s in step_shapes) // len(step_shapes)
        cent_y = sum(s.mid_y for s in step_shapes) // len(step_shapes)

        # Compute angles
        for s in step_shapes:
            dx = s.mid_x - cent_x
            dy = s.mid_y - cent_y
            s.angle_deg = math.degrees(math.atan2(dy, dx))
            s.distance = math.sqrt(dx * dx + dy * dy)

        # Check angular spread
        angles = sorted(s.angle_deg for s in step_shapes)
        if len(angles) >= 2:
            max_gap = 0
            for i in range(len(angles)):
                gap = angles[(i + 1) % len(angles)] - angles[i]
                if i == len(angles) - 1:
                    gap = (angles[0] + 360) - angles[-1]
                max_gap = max(max_gap, gap)
            angular_coverage = 360 - max_gap
        else:
            angular_coverage = 0

        if angular_coverage < 120:
            continue

        n_sectors = len(valid_step_groups)
        # Sort step groups by angle for consistent sector ordering
        sorted_pairs = sorted(zip(step_shapes, valid_step_groups, step_colors),
                              key=lambda t: t[0].angle_deg)
        step_shapes = [p[0] for p in sorted_pairs]
        valid_step_groups = [p[1] for p in sorted_pairs]
        step_colors = [p[2] for p in sorted_pairs]

        sectors = [[s] for s in step_shapes]

        if verbose:
            print(f"  Pattern A radial: {n_sectors} step groups in container, "
                  f"center=({cent_x:,}, {cent_y:,})")
            for i, s in enumerate(step_shapes):
                print(f"    Step {i}: '{s.name}' angle={s.angle_deg:.0f}° "
                      f"color={step_colors[i]}")

        layout = RadialLayout(
            center_x=cent_x, center_y=cent_y,
            shapes=step_shapes, n_sectors=n_sectors, sectors=sectors,
            is_group=True, group_element=child,
            sector_colors=step_colors,
            pattern='A', step_groups=valid_step_groups,
        )
        return layout, child

    # Strategy 1: Look for groups with many custom-geometry sp children
    for child in sp_tree:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag != 'grpSp':
            continue

        sp_children = [c for c in child
                       if (c.tag.split('}')[-1] if '}' in c.tag else c.tag) == 'sp']
        if len(sp_children) < 5:
            continue

        custom_count = sum(1 for c in sp_children if _has_custom_geometry(c))
        if custom_count >= 5:
            layout = detect_radial_layout(sp_children, verbose=verbose)
            if layout is not None:
                layout.is_group = True
                layout.group_element = child
                return layout, child

    # Strategy 2: Top-level freeform sp elements
    top_sp = [child for child in sp_tree
              if (child.tag.split('}')[-1] if '}' in child.tag else child.tag) == 'sp']
    custom_top = [s for s in top_sp if _has_custom_geometry(s)]
    if len(custom_top) >= 3:
        layout = detect_radial_layout(custom_top, verbose=verbose)
        if layout is not None:
            layout.is_group = False
            return layout, sp_tree

    return None


# ---------------------------------------------------------------------------
# Test / CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: radial_engine.py <pptx_path> [slide_index]")
        sys.exit(1)

    from pptx import Presentation

    path = sys.argv[1]
    slide_idx = int(sys.argv[2]) if len(sys.argv) > 2 else 0

    prs = Presentation(path)
    slide = prs.slides[slide_idx]
    sp_tree = slide._element.find(
        '{%s}cSld/{%s}spTree' % (NS['p'], NS['p'])
    )

    result = find_radial_infographic(sp_tree, verbose=True)
    if result is None:
        print("No radial layout detected.")
    else:
        layout, container = result
        print(f"\nRadial layout: {layout.n_sectors} sectors, "
              f"{len(layout.shapes)} shapes")
        print(f"Center: ({layout.center_x:,}, {layout.center_y:,})")
        print(f"In group: {layout.is_group}")
        print(f"Colors: {layout.sector_colors}")
