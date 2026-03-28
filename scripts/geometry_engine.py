#!/usr/bin/env python3
"""
Geometry Engine — 6-Layer pipeline for infographic template generation.

Solve a constrained geometric system in canonical space, then render it.

  Layer 1: GroupTransform — bidirectional child↔slide coordinate transforms
  Layer 2: CanonicalUnit — parametric representation per source unit
  Layer 3: Solvers — family-specific placement computation (field-driven)
  Layer 4: Constraints — hard bounds + topology ordering
  Layer 5: Assembly — clone, place, vertex transforms, z-order, parent bounds
  Layer 6: Validation — positive area, bounds checks, metrics

Key invariants:
  - The Ratio Contract: ext:chExt ratio is NEVER destroyed
  - Field-Driven Dispatch: zero type-name checks
  - Single Code Path: opaque/identity handled internally by _apply_placement
  - Solve Then Render: Layers 1-4 pure data, Layer 5 XML, Layer 6 validation
"""

import logging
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

log = logging.getLogger(__name__)


# ===========================================================================
# Layer 1: GroupTransform — Coordinate Normalization
# ===========================================================================

@dataclass
class GroupTransform:
    """Bidirectional child↔slide coordinate transform for a group element."""
    off_x: int
    off_y: int
    ext_cx: int
    ext_cy: int
    ch_off_x: int
    ch_off_y: int
    ch_ext_cx: int
    ch_ext_cy: int

    @property
    def scale_x(self) -> float:
        return self.ext_cx / self.ch_ext_cx if self.ch_ext_cx else 1.0

    @property
    def scale_y(self) -> float:
        return self.ext_cy / self.ch_ext_cy if self.ch_ext_cy else 1.0

    @property
    def is_identity(self) -> bool:
        return (self.ext_cx == self.ch_ext_cx and self.ext_cy == self.ch_ext_cy)


def read_group_transform(el, tag_prefix: str) -> Optional[GroupTransform]:
    """Read off/ext/chOff/chExt from grpSpPr/xfrm or spPr/xfrm."""
    A, P = NS['a'], NS['p']
    if tag_prefix == "grpSp":
        xfrm_path = '{%s}grpSpPr/{%s}xfrm' % (P, A)
    else:
        xfrm_path = '{%s}spPr/{%s}xfrm' % (P, A)

    xfrm = el.find(xfrm_path)
    if xfrm is None:
        return None

    off = xfrm.find('{%s}off' % A)
    ext = xfrm.find('{%s}ext' % A)
    if off is None or ext is None:
        return None

    ox = int(off.get('x', 0))
    oy = int(off.get('y', 0))
    ecx = int(ext.get('cx', 0))
    ecy = int(ext.get('cy', 0))

    ch_off = xfrm.find('{%s}chOff' % A)
    ch_ext = xfrm.find('{%s}chExt' % A)
    if ch_off is not None and ch_ext is not None:
        cox = int(ch_off.get('x', 0))
        coy = int(ch_off.get('y', 0))
        ccx = int(ch_ext.get('cx', 0))
        ccy = int(ch_ext.get('cy', 0))
    else:
        cox, coy, ccx, ccy = ox, oy, ecx, ecy

    return GroupTransform(ox, oy, ecx, ecy, cox, coy, ccx, ccy)


def child_to_slide(x, y, xfrm: GroupTransform) -> Tuple[int, int]:
    """Convert child-space coordinates to slide-space."""
    sx = xfrm.off_x + (x - xfrm.ch_off_x) * xfrm.scale_x
    sy = xfrm.off_y + (y - xfrm.ch_off_y) * xfrm.scale_y
    return (round(sx), round(sy))


def slide_to_child(x, y, xfrm: GroupTransform) -> Tuple[int, int]:
    """Convert slide-space coordinates to child-space."""
    cx = xfrm.ch_off_x + (x - xfrm.off_x) / xfrm.scale_x if xfrm.scale_x else xfrm.ch_off_x
    cy = xfrm.ch_off_y + (y - xfrm.off_y) / xfrm.scale_y if xfrm.scale_y else xfrm.ch_off_y
    return (round(cx), round(cy))


def compose_transforms(outer: GroupTransform, inner: GroupTransform) -> GroupTransform:
    """Compose two transforms for nested group support.

    The composed transform maps inner-child-space directly to slide-space.
    """
    # inner child-space → inner slide-space → outer child-space → slide-space
    # The inner's off/ext are in outer's child-space, so we compose:
    #   slide_x = outer.off_x + (inner_off_x - outer.ch_off_x) * outer.scale_x
    #             + (x - inner.ch_off_x) * inner.scale_x * outer.scale_x
    new_off_x = round(outer.off_x + (inner.off_x - outer.ch_off_x) * outer.scale_x)
    new_off_y = round(outer.off_y + (inner.off_y - outer.ch_off_y) * outer.scale_y)
    new_ext_cx = round(inner.ext_cx * outer.scale_x)
    new_ext_cy = round(inner.ext_cy * outer.scale_y)
    return GroupTransform(
        new_off_x, new_off_y, new_ext_cx, new_ext_cy,
        inner.ch_off_x, inner.ch_off_y, inner.ch_ext_cx, inner.ch_ext_cy,
    )


# ===========================================================================
# Layer 2: CanonicalUnit — Source Unit Representation
# ===========================================================================

@dataclass
class CanonicalUnit:
    """Parametric representation of a single source unit.

    Enriched with genplan fields: local basis vectors, spine position,
    cross offset, and topology-specific parameters.
    """
    index: int
    anchor_x: int           # bbox center X (slide-space)
    anchor_y: int           # bbox center Y (slide-space)
    width: int              # ext_cx
    height: int             # ext_cy
    transform: GroupTransform
    has_custom_geom: bool
    profile_type: str       # "preset"/"custom"/"group"
    # Local basis vectors (unit direction along progression/cross axes)
    u_x: float = 1.0       # progression-axis unit vector X component
    u_y: float = 0.0       # progression-axis unit vector Y component
    v_x: float = 0.0       # cross-axis unit vector X component
    v_y: float = 1.0       # cross-axis unit vector Y component
    # Spine position: normalized [0.0, 1.0] along progression axis
    spine_t: float = 0.0
    # Cross offset: signed distance from visual center (EMU)
    cross_offset: int = 0
    # Topology-specific (populated based on desc fields)
    angle_deg: Optional[float] = None
    sweep_deg: Optional[float] = None
    grid_row: Optional[int] = None
    grid_col: Optional[int] = None
    # Text region within unit (relative to unit bbox: 0.0-1.0)
    text_region: Optional[Dict[str, float]] = None  # {x, y, cx, cy} normalized
    # Connector ports: named anchor points for cxnSp routing
    connector_ports: Optional[Dict[str, Tuple[float, float]]] = None  # name -> (norm_x, norm_y)
    # Normalized prototype path: custGeom vertices in 0-1 local space
    # List of segments: [{"cmd": "moveTo"/"lnTo"/"cubicBezTo"/"close", "pts": [(nx,ny), ...]}]
    normalized_path: Optional[List[Dict]] = None


def _extract_text_region(unit_el, unit_w: int, unit_h: int) -> Optional[Dict[str, float]]:
    """Extract text region bounding box from a unit, normalized to unit bbox."""
    A = NS['a']
    P = NS['p']

    if unit_w <= 0 or unit_h <= 0:
        return None

    # Find shape elements with text bodies
    text_shapes = []
    for child in unit_el.iter():
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag != 'sp':
            continue
        has_text = False
        for t_el in child.iter():
            t_tag = t_el.tag.split('}')[-1] if '}' in t_el.tag else t_el.tag
            if t_tag == 't' and t_el.text and t_el.text.strip():
                has_text = True
                break
        if not has_text:
            continue

        for prefix in ('{%s}spPr' % P, '{%s}spPr' % A):
            xfrm = child.find('%s/{%s}xfrm' % (prefix, A))
            if xfrm is not None:
                break
        else:
            continue

        off = xfrm.find('{%s}off' % A)
        ext = xfrm.find('{%s}ext' % A)
        if off is not None and ext is not None:
            text_shapes.append((
                int(off.get('x', 0)), int(off.get('y', 0)),
                int(ext.get('cx', 0)), int(ext.get('cy', 0))
            ))

    if not text_shapes:
        return None

    min_x = min(s[0] for s in text_shapes)
    min_y = min(s[1] for s in text_shapes)
    max_x = max(s[0] + s[2] for s in text_shapes)
    max_y = max(s[1] + s[3] for s in text_shapes)

    # Read unit's own offset for normalization
    unit_off_x, unit_off_y = 0, 0
    for prefix in ('{%s}grpSpPr' % P, '{%s}spPr' % P, '{%s}spPr' % A):
        xfrm = unit_el.find('%s/{%s}xfrm' % (prefix, A))
        if xfrm is not None:
            off = xfrm.find('{%s}off' % A)
            if off is not None:
                unit_off_x = int(off.get('x', 0))
                unit_off_y = int(off.get('y', 0))
            break

    return {
        'x': max(0.0, (min_x - unit_off_x) / unit_w),
        'y': max(0.0, (min_y - unit_off_y) / unit_h),
        'cx': min(1.0, (max_x - min_x) / unit_w),
        'cy': min(1.0, (max_y - min_y) / unit_h),
    }


def _extract_normalized_path(unit_el) -> Optional[List[Dict]]:
    """Extract custGeom path vertices normalized to 0-1 local space.

    Solution2 §1: "For each prototype shape, define points in normalized local
    space" — this enables rotation via basis-vector multiplication.

    Returns list of path segments:
      [{"cmd": "moveTo", "pts": [(nx, ny)]},
       {"cmd": "lnTo", "pts": [(nx, ny)]},
       {"cmd": "cubicBezTo", "pts": [(nx1,ny1), (nx2,ny2), (nx3,ny3)]},
       {"cmd": "close", "pts": []}]
    """
    A = NS['a']
    # Find first custGeom in any child sp
    for sp_el in unit_el.iter():
        tag = sp_el.tag.split('}')[-1] if '}' in sp_el.tag else sp_el.tag
        if tag != 'sp':
            continue
        for ns_prefix in (NS['p'], NS['a']):
            sp_pr = sp_el.find('{%s}spPr' % ns_prefix)
            if sp_pr is not None:
                break
        else:
            continue
        cust_geom = sp_pr.find('{%s}custGeom' % A)
        if cust_geom is None:
            continue

        for path_el in cust_geom.findall('.//{%s}path' % A):
            pw = int(path_el.get('w', 0))
            ph = int(path_el.get('h', 0))
            if pw <= 0 or ph <= 0:
                continue

            segments = []
            for cmd in path_el:
                ctag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
                pts = []
                for pt in cmd.findall('{%s}pt' % A):
                    px = int(pt.get('x', 0))
                    py = int(pt.get('y', 0))
                    pts.append((px / pw, py / ph))
                segments.append({"cmd": ctag, "pts": pts})
            if segments:
                return segments
    return None


def extract_canonical_units(source_units, desc) -> List[CanonicalUnit]:
    """Extract CanonicalUnit for each source unit with parametric enrichment."""
    A = NS['a']
    units = []

    cg = desc.canonical_geometry or {}
    ts = cg.get("type_specific", {})
    source_angles = ts.get("cycle_stage_angles", [])
    sweeps = ts.get("cycle_per_segment_sweep", [])
    vc = cg.get("visual_center", {})

    is_vertical = (desc.axis == "vertical")

    # Compute progression span for spine_t normalization
    if desc.units:
        if is_vertical:
            prog_vals = [u.y + u.cy // 2 for u in desc.units]
        elif desc.axis == "horizontal":
            prog_vals = [u.x + u.cx // 2 for u in desc.units]
        else:
            prog_vals = [0] * len(desc.units)
        prog_min = min(prog_vals) if prog_vals else 0
        prog_max = max(prog_vals) if prog_vals else 1
        prog_span = max(1, prog_max - prog_min)
    else:
        prog_min, prog_span = 0, 1

    # Visual center for cross_offset
    center_cross = vc.get("x", 0) if is_vertical else vc.get("y", 0)
    if center_cross == 0 and cg.get("envelope"):
        env = cg["envelope"]
        center_cross = (env["x"] + env["cx"] // 2) if is_vertical else (env["y"] + env["cy"] // 2)

    for i, unit in enumerate(source_units):
        xfrm = read_group_transform(unit, desc.unit_tag)
        if xfrm is None:
            ui = desc.units[i] if i < len(desc.units) else None
            if ui:
                xfrm = GroupTransform(ui.x, ui.y, ui.cx, ui.cy,
                                      ui.ch_x, ui.ch_y, ui.ch_cx, ui.ch_cy)
            else:
                xfrm = GroupTransform(0, 0, 1, 1, 0, 0, 1, 1)

        anchor_x = xfrm.off_x + xfrm.ext_cx // 2
        anchor_y = xfrm.off_y + xfrm.ext_cy // 2
        has_cust = unit.find('.//{%s}custGeom' % A) is not None

        geom_src = ts.get("geometry_source", cg.get("geometry_source", ""))
        if has_cust or "custom" in str(geom_src).lower():
            profile = "custom"
        elif desc.unit_tag == "grpSp":
            profile = "group"
        else:
            profile = "preset"

        # Local basis vectors
        if is_vertical:
            u_x, u_y = 0.0, 1.0   # progression along Y
            v_x, v_y = 1.0, 0.0   # cross along X
        elif desc.axis == "horizontal":
            u_x, u_y = 1.0, 0.0   # progression along X
            v_x, v_y = 0.0, 1.0   # cross along Y
        elif desc.axis == "radial" and i < len(source_angles):
            # Radial: basis is tangent/normal to circle at this angle
            angle_rad = math.radians(source_angles[i])
            u_x, u_y = -math.sin(angle_rad), math.cos(angle_rad)  # tangent
            v_x, v_y = math.cos(angle_rad), math.sin(angle_rad)    # radial
        else:
            u_x, u_y = 1.0, 0.0
            v_x, v_y = 0.0, 1.0

        # Spine position (normalized 0..1 along progression)
        if desc.axis in ("vertical", "horizontal"):
            prog_center = anchor_y if is_vertical else anchor_x
            spine_t = (prog_center - prog_min) / prog_span if prog_span > 0 else 0.0
            spine_t = max(0.0, min(1.0, spine_t))
        elif desc.axis == "radial" and i < len(source_angles):
            # For radial, spine_t maps to angular position [0,1] over full circle
            spine_t = i / max(1, len(desc.units) - 1) if len(desc.units) > 1 else 0.0
        else:
            spine_t = i / max(1, len(desc.units) - 1) if len(desc.units) > 1 else 0.0

        # Cross offset from visual center
        if is_vertical:
            cross_offset = anchor_x - center_cross
        elif desc.axis == "horizontal":
            cross_offset = anchor_y - center_cross
        else:
            cross_offset = 0

        cu = CanonicalUnit(
            index=i,
            anchor_x=anchor_x, anchor_y=anchor_y,
            width=xfrm.ext_cx, height=xfrm.ext_cy,
            transform=xfrm,
            has_custom_geom=has_cust,
            profile_type=profile,
            u_x=u_x, u_y=u_y, v_x=v_x, v_y=v_y,
            spine_t=spine_t,
            cross_offset=cross_offset,
        )

        # L2: Compute text_region from txBody within unit
        cu.text_region = _extract_text_region(unit, xfrm.ext_cx, xfrm.ext_cy)

        # Solution2 §1: Extract normalized prototype path (0-1 local space)
        cu.normalized_path = _extract_normalized_path(unit)

        # L2: Connector ports (cardinal directions + center, normalized)
        cu.connector_ports = {
            'top': (0.5, 0.0),
            'bottom': (0.5, 1.0),
            'left': (0.0, 0.5),
            'right': (1.0, 0.5),
            'center': (0.5, 0.5),
        }

        # Radial angle + sweep
        if i < len(source_angles):
            cu.angle_deg = source_angles[i]
        if i < len(sweeps):
            cu.sweep_deg = sweeps[i]

        # Grid position
        if desc.axis == "grid" and desc.grid_cols > 0:
            cu.grid_col = i // desc.grid_rows if desc.grid_rows else 0
            cu.grid_row = i % desc.grid_rows if desc.grid_rows else 0

        units.append(cu)

    return units


# ===========================================================================
# Layer 3: Solvers — Family-Specific Placement Computation
# ===========================================================================

@dataclass
class PlacedFrame:
    """Full local coordinate frame for a placed element instance.

    Universal transform: P_world = anchor + sx*(p.x * basis_x) + sy*(p.y * basis_y)

    This is the core abstraction from solution2.docx: every placed element gets
    a frame, not just a position. The frame encodes translation, rotation,
    anisotropic scaling, and text readability policy.

    Orientation modes (5 per solution2):
      radial_outward   — element faces away from center
      radial_inward    — element faces toward center
      tangential_cw    — element aligned tangentially clockwise
      tangential_ccw   — element aligned tangentially counterclockwise
      upright          — no orbital rotation (default for linear/grid)
    """
    anchor_x: float         # world-space anchor X (EMU)
    anchor_y: float         # world-space anchor Y (EMU)
    basis_x: Tuple[float, float] = (1.0, 0.0)   # local X-axis in world coords
    basis_y: Tuple[float, float] = (0.0, 1.0)    # local Y-axis in world coords
    scale_x: float = 1.0   # width in EMU
    scale_y: float = 1.0   # height in EMU
    rotation_deg: float = 0.0                     # explicit rotation angle
    orientation_mode: str = "upright"
    text_mode: str = "always_upright"             # follow_body, upright_flip, always_upright
    # Separate text basis vectors for readability (solution2 §text)
    text_basis_x: Optional[Tuple[float, float]] = None  # if None, uses basis_x
    text_basis_y: Optional[Tuple[float, float]] = None  # if None, uses basis_y

    def transform_point(self, local_x: float, local_y: float) -> Tuple[float, float]:
        """Map a normalized local point (0-1) to world coordinates.

        P_world = anchor + sx*(local_x * basis_x) + sy*(local_y * basis_y)
        """
        wx = (self.anchor_x
              + self.scale_x * local_x * self.basis_x[0]
              + self.scale_y * local_y * self.basis_y[0])
        wy = (self.anchor_y
              + self.scale_x * local_x * self.basis_x[1]
              + self.scale_y * local_y * self.basis_y[1])
        return (wx, wy)

    def transform_port(self, port_nx: float, port_ny: float) -> Tuple[float, float]:
        """Transform a normalized port position (0-1) to world coordinates.

        Ports are defined in local unit space: (0.5, 0.0) = top center,
        (0.5, 1.0) = bottom center, etc.  Offset from anchor center:
        local_x = port_nx - 0.5, local_y = port_ny - 0.5.
        """
        lx = port_nx - 0.5
        ly = port_ny - 0.5
        return self.transform_point(lx, ly)

    def transform_text_point(self, local_x: float, local_y: float) -> Tuple[float, float]:
        """Map a local point using text basis vectors (readability-corrected)."""
        tbx = self.text_basis_x or self.basis_x
        tby = self.text_basis_y or self.basis_y
        wx = (self.anchor_x
              + self.scale_x * local_x * tbx[0]
              + self.scale_y * local_y * tby[0])
        wy = (self.anchor_y
              + self.scale_x * local_x * tbx[1]
              + self.scale_y * local_y * tby[1])
        return (wx, wy)

    @property
    def text_rotation_deg(self) -> float:
        """Compute text rotation based on text_mode policy."""
        if self.text_mode == "always_upright":
            return 0.0
        elif self.text_mode == "upright_flip":
            r = self.rotation_deg % 360
            if 90 < r < 270:
                return self.rotation_deg + 180
            return self.rotation_deg
        else:  # follow_body
            return self.rotation_deg

    def compose_with(self, parent: 'PlacedFrame') -> 'PlacedFrame':
        """Compose this frame with a parent group frame (nested groups).

        Result maps local-space → unit-space → parent-space → world-space.
        """
        # Transform anchor through parent
        new_ax, new_ay = parent.transform_point(
            (self.anchor_x - parent.anchor_x) / parent.scale_x if parent.scale_x else 0,
            (self.anchor_y - parent.anchor_y) / parent.scale_y if parent.scale_y else 0,
        )
        # Compose basis vectors: rotate child basis by parent basis
        def _compose_basis(child_b, parent_bx, parent_by):
            return (child_b[0] * parent_bx[0] + child_b[1] * parent_by[0],
                    child_b[0] * parent_bx[1] + child_b[1] * parent_by[1])

        new_bx = _compose_basis(self.basis_x, parent.basis_x, parent.basis_y)
        new_by = _compose_basis(self.basis_y, parent.basis_x, parent.basis_y)
        return PlacedFrame(
            anchor_x=new_ax, anchor_y=new_ay,
            basis_x=new_bx, basis_y=new_by,
            scale_x=self.scale_x * parent.scale_x,
            scale_y=self.scale_y * parent.scale_y,
            rotation_deg=self.rotation_deg + parent.rotation_deg,
            orientation_mode=self.orientation_mode,
            text_mode=self.text_mode,
            text_basis_x=self.text_basis_x,
            text_basis_y=self.text_basis_y,
        )


@dataclass
class PlacementTarget:
    """Target position/size for a generated unit."""
    index: int
    x: int
    y: int
    cx: int
    cy: int
    angle_deg: Optional[float] = None
    clone_source: Optional[int] = None
    frame: Optional[PlacedFrame] = None  # solution2: full local frame


# ── Interpolation utilities ──

def _interpolate_ratios(ratios: List[float], target_count: int) -> List[float]:
    """Piecewise linear interpolation of ratios from source count to target count."""
    N = len(ratios)
    if N == 0:
        return [1.0] * target_count
    if target_count == 1:
        return [ratios[N // 2]]
    if N == 1:
        return [ratios[0]] * target_count

    result = []
    for i in range(target_count):
        t = i / (target_count - 1)
        src_t = t * (N - 1)
        lo = min(int(src_t), N - 2)
        hi = lo + 1
        frac = src_t - lo
        result.append(ratios[lo] + (ratios[hi] - ratios[lo]) * frac)
    return result


def _interpolate_values_raw(values: List, target_count: int) -> List:
    """Piecewise linear interpolation for arbitrary numeric values."""
    N = len(values)
    if N == 0:
        return [0] * target_count
    if target_count == 1:
        return [values[N // 2]]
    if N == 1:
        return [values[0]] * target_count

    result = []
    for i in range(target_count):
        t = i / (target_count - 1)
        src_t = t * (N - 1)
        lo = min(int(src_t), N - 2)
        hi = lo + 1
        frac = src_t - lo
        result.append(values[lo] + (values[hi] - values[lo]) * frac)
    return result


# ── Solver entry point ──

def solve_placements(desc, target_count: int) -> List[PlacementTarget]:
    """Compute target placements from layout equations. Field-driven dispatch."""

    # Identity pass-through: unknown layout, return source positions unchanged
    if desc.axis == "identity":
        if target_count != desc.source_unit_count:
            log.warning(
                f"Cannot scale identity layout from {desc.source_unit_count} "
                f"to {target_count} — returning original {desc.source_unit_count} elements")
        return [PlacementTarget(index=i, x=u.x, y=u.y, cx=u.cx, cy=u.cy)
                for i, u in enumerate(desc.units)]

    # Exact roundtrip: use exact source values
    if target_count == desc.source_unit_count and desc.units:
        return [PlacementTarget(index=i, x=u.x, y=u.y, cx=u.cx, cy=u.cy)
                for i, u in enumerate(desc.units)]

    # Grid layout
    if desc.axis == "grid":
        return _solve_grid(desc, target_count)

    # Phase 10C: Topology switch — if target exceeds capacity, switch to grid
    cg = desc.canonical_geometry or {}
    dl = cg.get("design_language", {})
    capacity = dl.get("capacity", {})
    max_linear = capacity.get("max_linear_stages", float('inf'))

    if target_count > max_linear and desc.axis in ("horizontal", "vertical", "radial"):
        result = _solve_grid_from_linear(desc, target_count, capacity)
        if result is not None:
            log.info(f"Phase 10: Restructured {desc.axis} → grid for {target_count} stages "
                     f"(capacity={max_linear})")
            return result

    # Radial layout with cycle fields
    ts = cg.get("type_specific", {})
    has_cycle = bool(ts.get("cycle_outer_radius") or ts.get("cycle_stage_angles"))
    if desc.axis == "radial" and has_cycle:
        result = _solve_radial(desc, target_count, cg)
        if result is not None:
            return result

    # Canonical path (Phase 9): genome-driven for all templates
    if cg and cg.get("width_ratios"):
        result = _solve_canonical(desc, target_count, cg)
        if result is not None:
            return result

    # Legacy fallback: ProgressionFunction-based
    return _solve_legacy(desc, target_count)


# ── Canonical solver (linear + funnel unified) ──

def _solve_canonical(desc, target_count: int, cg: Dict) -> Optional[List[PlacementTarget]]:
    """Solve placements using the genplan parametric math stack.

    For funnels with wall_angle: uses taper law w(t) = w_top - tan(θ) × t
    For all others: interpolates canonical ratios to target count.

    Algorithm:
        1. Compute cross-axis sizes (taper law or ratio interpolation)
        2. Compute progress-axis sizes (ratio interpolation + region stretch)
        3. Position along progression axis with overlap
        4. Center on cross axis using centering_rule + visual_center
    """
    from layout_descriptor import _detect_repeating_pattern, _detect_pattern_period

    raw = cg.get("raw_positions", [])
    if not raw:
        return None

    is_vertical = (desc.axis == "vertical")
    ts = cg.get("type_specific", {})

    # Phase 5B: DLM scale contract consumption
    dl = cg.get("design_language", {})
    scale_contract = dl.get("scale_contract", {})
    invariants = scale_contract.get("invariants", {})
    _lock_cross_axis = invariants.get("cross_axis_size") == "fixed"
    _preserve_proportions = invariants.get("shape_proportions") == "preserve"

    # Reference dimensions from source
    if is_vertical:
        max_cross = max(r["cx"] for r in raw)
        max_progress = max(r["cy"] for r in raw)
    else:
        max_cross = max(r["cy"] for r in raw)
        max_progress = max(r["cx"] for r in raw)

    # ── Cross-axis sizes: ratio interpolation (universal) ──
    # width_ratios and height_ratios are learned from the actual source geometry.
    # They exactly reproduce source sizes at source_count and interpolate smoothly
    # to any target_count, always preserving the envelope endpoints (first ratio
    # and last ratio = 1.0).  This replaces the previous funnel taper law which
    # computed widths from cumulative height fractions but never reached the
    # bottom width, causing pyramids/funnels to appear shrunken.
    target_w_ratios = _interpolate_ratios(cg["width_ratios"], target_count)
    target_h_ratios = _interpolate_ratios(cg["height_ratios"], target_count)
    cross_sizes = [max(1, round(r * max_cross)) for r in target_w_ratios]
    progress_sizes = [max(1, round(r * max_progress)) for r in target_h_ratios]

    # Progression-axis positioning
    envelope = cg["envelope"]
    overlap_ratio = cg.get("overlap_ratio", 0.0)
    source_overlap_ratios = cg.get("overlap_ratios", [])

    if is_vertical:
        region_start = envelope["y"]
        region_span = envelope["cy"]
    else:
        region_start = envelope["x"]
        region_span = envelope["cx"]

    def _compute_per_pair_overlaps(sizes, count):
        """Compute overlap for each stage pair using learned per-pair ratios.

        When per-pair ratios are available, interpolates them to the target
        count.  Falls back to flat overlap_ratio when per-pair data is missing.
        """
        if not source_overlap_ratios or count < 2:
            # Flat overlap (backward compat)
            body = sizes[1:] if desc.has_lid and len(sizes) > 1 else sizes
            avg = sum(body) / len(body) if body else sizes[0]
            return [round(avg * overlap_ratio)] * max(0, count - 1)

        src_n = len(source_overlap_ratios)  # source pair count
        tgt_n = count - 1                    # target pair count
        per_pair = []
        for ti in range(tgt_n):
            if desc.has_lid and ti == 0:
                # Lid→body pair: always use source lid→body overlap
                r = source_overlap_ratios[0]
            else:
                # Body→body pairs: interpolate from source body→body ratios
                if desc.has_lid:
                    # Map target body pair index to source body pair range
                    src_body_ratios = source_overlap_ratios[1:]
                    if not src_body_ratios:
                        r = overlap_ratio
                    elif tgt_n <= 2:
                        r = src_body_ratios[0]
                    else:
                        frac = (ti - 1) / max(1, tgt_n - 2)
                        src_pos = frac * max(0, len(src_body_ratios) - 1)
                        lo = int(src_pos)
                        hi = min(lo + 1, len(src_body_ratios) - 1)
                        t = src_pos - lo
                        r = src_body_ratios[lo] * (1 - t) + src_body_ratios[hi] * t
                else:
                    if src_n == 1:
                        r = source_overlap_ratios[0]
                    else:
                        frac = ti / max(1, tgt_n - 1)
                        src_pos = frac * (src_n - 1)
                        lo = int(src_pos)
                        hi = min(lo + 1, src_n - 1)
                        t = src_pos - lo
                        r = source_overlap_ratios[lo] * (1 - t) + source_overlap_ratios[hi] * t
            per_pair.append(round(sizes[ti] * r))
        return per_pair

    def _layout_with_overlaps(sizes, count, start):
        """Position stages along axis using per-pair overlaps."""
        overlaps = _compute_per_pair_overlaps(sizes, count)
        positions = []
        for i in range(count):
            if i == 0:
                positions.append(start)
            else:
                positions.append(positions[i - 1] + sizes[i - 1] - overlaps[i - 1])
        return positions

    progress_positions = _layout_with_overlaps(progress_sizes, target_count, region_start)

    # Region stretch: fill the learned region
    if target_count >= 2:
        last_end = progress_positions[-1] + progress_sizes[-1]
        actual_span = last_end - region_start
        if region_span > 0 and actual_span > 0 and abs(actual_span - region_span) / region_span > 0.02:
            stretch = region_span / actual_span
            progress_sizes = [max(1, round(s * stretch)) for s in progress_sizes]
            progress_positions = _layout_with_overlaps(progress_sizes, target_count, region_start)

    # Clone source selection for opaque templates
    # Proportional mapping: target fraction → nearest source fraction.
    # This ensures narrow target stages clone from narrow source stages,
    # not wide ones, preserving internal geometry proportions.
    clone_indices = None
    if desc.is_opaque:
        source_w_ratios = cg["width_ratios"]
        source_count = len(source_w_ratios)
        clone_indices = []
        for i in range(target_count):
            target_frac = i / (target_count - 1) if target_count > 1 else 0
            source_idx = round(target_frac * (source_count - 1))
            clone_indices.append(min(source_idx, source_count - 1))

    # Cross-axis positioning
    vc = cg.get("visual_center", {})
    centering = cg.get("centering_rule", "none")

    if is_vertical:
        center_cross = vc.get("x", envelope["x"] + envelope["cx"] // 2)
    else:
        center_cross = vc.get("y", envelope["y"] + envelope["cy"] // 2)

    cross_positions = []

    # Use DLM cross_axis_rule if available (learned generative function)
    dl = cg.get("design_language", {})
    ca_rule = dl.get("cross_axis_rule", {})
    ca_type = ca_rule.get("type", "")

    if ca_type == "centered":
        # DLM says all stages share one structural center.
        # Use the learned structural center (from primary geometry shapes,
        # not bbox which may include callouts).
        struct_center = ca_rule.get("center", center_cross)
        struct_child_centers = ca_rule.get("structural_child_centers")

        # Fallback: if DLM didn't provide structural_child_centers, try
        # opaque_transforms.structural_core_ratios from canonical geometry
        if not struct_child_centers and desc.is_opaque:
            scr = cg.get("opaque_transforms", {}).get("structural_core_ratios")
            if scr and clone_indices:
                struct_child_centers = []
                for u in desc.units:
                    # Convert ratio back to child-space center
                    if is_vertical:
                        struct_child_centers.append(
                            round(u.ch_x + u.ch_cx * scr[len(struct_child_centers) % len(scr)]))
                    else:
                        struct_child_centers.append(
                            round(u.ch_y + u.ch_cy * scr[len(struct_child_centers) % len(scr)]))

        if struct_child_centers and clone_indices and desc.is_opaque:
            # Opaque groups: position group so the STRUCTURAL SHAPE (not bbox)
            # ends up at the desired slide-space center.
            # Formula: off_x = center - (child_center - chOff) * (ext / chExt)
            for i in range(target_count):
                src_idx = clone_indices[i]
                u = desc.units[src_idx]
                scc = struct_child_centers[src_idx] if src_idx < len(struct_child_centers) else None
                if scc is not None:
                    if is_vertical:
                        ch_off = u.ch_x
                        ch_ext = max(1, u.ch_cx)
                    else:
                        ch_off = u.ch_y
                        ch_ext = max(1, u.ch_cy)
                    off = struct_center - round(
                        (scc - ch_off) * cross_sizes[i] / ch_ext)
                    cross_positions.append(off)
                else:
                    cross_positions.append(struct_center - cross_sizes[i] // 2)
        else:
            # Non-opaque or no structural data: simple bbox centering
            for cs in cross_sizes:
                cross_positions.append(struct_center - cs // 2)
    elif ca_type == "alternating_offset":
        # Learned rule: alternate around a spine with constant offset.
        # Works for 3D perspective funnels, zigzag layouts, staggered grids.
        spine = ca_rule["spine"]
        offset = ca_rule["offset"]
        sign_pattern = ca_rule["sign_pattern"]
        for i in range(target_count):
            sign = sign_pattern[i % len(sign_pattern)]
            stage_center = spine + sign * offset
            cross_positions.append(stage_center - cross_sizes[i] // 2)
    elif ca_type == "monotonic_offset":
        start_center = ca_rule["start"]
        end_center = ca_rule["end"]
        for i in range(target_count):
            t = i / (target_count - 1) if target_count > 1 else 0
            stage_center = round(start_center + (end_center - start_center) * t)
            cross_positions.append(stage_center - cross_sizes[i] // 2)
    elif ca_type == "fixed_positions":
        # Tile/interpolate stored positions to target count
        positions = ca_rule.get("positions", [])
        if positions:
            for i in range(target_count):
                t = i / (target_count - 1) if target_count > 1 else 0
                src_idx = t * (len(positions) - 1)
                lo = int(src_idx)
                hi = min(lo + 1, len(positions) - 1)
                frac = src_idx - lo
                interp = round(positions[lo] + (positions[hi] - positions[lo]) * frac)
                cross_positions.append(interp - cross_sizes[i] // 2)
        else:
            for cs in cross_sizes:
                cross_positions.append(center_cross - cs // 2)
    elif centering in ("center_x", "center_y", "center_both"):
        # Fallback: check for alternating cross-position pattern (pre-DLM path)
        src_cross_key = "x" if is_vertical else "y"
        src_cross_size_key = "cx" if is_vertical else "cy"
        src_cross_pos = [r[src_cross_key] for r in raw]
        src_cross_sizes = [r[src_cross_size_key] for r in raw]
        src_cross_centers = [src_cross_pos[j] + src_cross_sizes[j] // 2
                            for j in range(len(raw))]
        has_alternating_cross = _detect_repeating_pattern(src_cross_centers)

        if has_alternating_cross:
            # Interpolate rather than tile: use proportional position mapping
            for i in range(target_count):
                t = i / (target_count - 1) if target_count > 1 else 0
                src_frac_idx = t * (len(src_cross_centers) - 1)
                lo = int(src_frac_idx)
                hi = min(lo + 1, len(src_cross_centers) - 1)
                frac = src_frac_idx - lo
                interp_center = round(src_cross_centers[lo] + (src_cross_centers[hi] - src_cross_centers[lo]) * frac)
                cross_positions.append(interp_center - cross_sizes[i] // 2)
        else:
            for cs in cross_sizes:
                cross_positions.append(center_cross - cs // 2)
    else:
        for i, cs in enumerate(cross_sizes):
            pos = desc.x_fn.evaluate(i, target_count, context={"width_at_i": cs})
            cross_positions.append(pos)

    # Assemble targets with PlacedFrame (solution2: linear frame solver)
    placements = []
    for i in range(target_count):
        if is_vertical:
            px, py = cross_positions[i], progress_positions[i]
            pcx, pcy = cross_sizes[i], progress_sizes[i]
            # Vertical linear: progression is Y, cross is X
            basis_x = (0.0, 1.0)   # progression along Y
            basis_y = (1.0, 0.0)   # cross along X
        else:
            px, py = progress_positions[i], cross_positions[i]
            pcx, pcy = progress_sizes[i], cross_sizes[i]
            # Horizontal linear: progression is X, cross is Y
            basis_x = (1.0, 0.0)   # progression along X
            basis_y = (0.0, 1.0)   # cross along Y

        frame = PlacedFrame(
            anchor_x=float(px + pcx / 2),
            anchor_y=float(py + pcy / 2),
            basis_x=basis_x,
            basis_y=basis_y,
            scale_x=float(pcx),
            scale_y=float(pcy),
            rotation_deg=0.0,
            orientation_mode="upright",
            text_mode="follow_body",
        )

        p = PlacementTarget(index=i, x=px, y=py, cx=pcx, cy=pcy, frame=frame)
        if clone_indices:
            p.clone_source = clone_indices[i]
        placements.append(p)

    return placements


# ── Radial solver ──

def _solve_radial(desc, target_count: int, cg: Dict) -> Optional[List[PlacementTarget]]:
    """Polar parametric solver per genplan spec.

    Uses normalized polar coordinates:
      θ_i = θ_0 + i * target_sweep   (equal angular distribution)
      x = Cx + R·cos(θ_i) - w/2
      y = Cy + R·sin(θ_i) - h/2

    Angular remapping: source_sweep → target_sweep computed from gap angle
    and target count. Per-segment sweep and angular_scale feed downstream
    vertex transforms.
    """
    from layout_descriptor import _circle_fit_center

    ts = cg.get("type_specific", {})
    if not ts:
        return None

    # Core parameters from genome
    vc = cg.get("visual_center", {})
    center_x = vc.get("x", 0)
    center_y = vc.get("y", 0)
    if center_x == 0 and center_y == 0 and desc.units:
        fitted = _circle_fit_center(desc.units)
        if fitted:
            center_x, center_y = fitted[0], fitted[1]
        else:
            return None

    outer_r = ts.get("cycle_outer_radius", 0)
    inner_r = ts.get("cycle_inner_radius", 0)
    gap_angle = ts.get("cycle_gap_angle", 0)
    flow_dir = ts.get("cycle_flow_direction", "clockwise")
    source_angles = ts.get("cycle_stage_angles", [])

    arc_mid = ts.get("arc_mid_radius", 0)
    if arc_mid > 0:
        avg_radius = arc_mid
    elif inner_r > 0:
        avg_radius = (outer_r + inner_r) / 2
    else:
        avg_radius = outer_r

    if avg_radius <= 0:
        return None

    N = target_count
    source_count = len(source_angles) if source_angles else len(desc.units)

    # ── Angular remapping: compute source_sweep and target_sweep ──
    # Source sweep per segment
    total_gap_src = gap_angle * source_count
    if total_gap_src >= 360:
        total_gap_src = 0
    source_sweep = (360.0 - total_gap_src) / source_count if source_count > 0 else 90.0

    # Target sweep per segment
    total_gap_tgt = gap_angle * N
    if total_gap_tgt >= 360:
        total_gap_tgt = 0
        gap_angle = 0
    target_sweep = (360.0 - total_gap_tgt) / N if N > 0 else 360.0

    # Angular scale factor (used by vertex transform downstream)
    angular_scale = target_sweep / source_sweep if abs(source_sweep) > 1e-10 else 1.0

    start_angle = ts.get("arc_start_angle",
                         source_angles[0] if source_angles else 0.0)

    # Source bboxes for dimensions
    raw = cg.get("raw_positions", [])
    bboxes = cg.get("object_bbox", raw)
    if bboxes:
        fallback_cx = round(sum(b["cx"] for b in bboxes) / len(bboxes))
        fallback_cy = round(sum(b["cy"] for b in bboxes) / len(bboxes))
    else:
        fallback_cx = fallback_cy = round(avg_radius / 2)

    # ── Dominant size class detection ──
    # When source shapes have genuinely mixed TYPES (e.g. large petals + small
    # circles), identify the dominant class and restrict clone selection.
    # When all shapes are the same type but vary in size (angular progression),
    # preserve the per-shape dimensions for finesse.
    dominant_indices = list(range(len(bboxes))) if bboxes else []
    mixed_types = False  # True = genuinely different shape types

    if bboxes and len(bboxes) >= 2:
        areas = [b["cx"] * b["cy"] for b in bboxes]
        # Cluster by area: shapes within 40% of each other are same class
        clusters = []  # list of lists of indices
        for idx, area in enumerate(areas):
            placed = False
            for cluster in clusters:
                ref_area = areas[cluster[0]]
                if ref_area > 0 and abs(area - ref_area) / ref_area < 0.4:
                    cluster.append(idx)
                    placed = True
                    break
            if not placed:
                clusters.append([idx])

        if len(clusters) >= 2:
            # Genuinely different shape types — restrict to dominant class
            clusters.sort(key=lambda c: len(c), reverse=True)
            dominant_indices = clusters[0]
            mixed_types = True
            log.debug("Radial mixed types: %d clusters, dominant=%d shapes (area=%d)",
                      len(clusters), len(dominant_indices), areas[dominant_indices[0]])

    def _circ_dist(a, b):
        d = abs(a - b) % 360
        return min(d, 360 - d)

    # ── Solve: distribute N stages equally in polar space ──
    placements = []
    for i in range(N):
        if flow_dir == "counterclockwise":
            angle_deg = start_angle - i * (target_sweep + gap_angle)
        else:
            angle_deg = start_angle + i * (target_sweep + gap_angle)
        angle_rad = math.radians(angle_deg)

        # Clone source: closest source stage by angular distance,
        # restricted to dominant size class when shapes are mixed types
        if source_angles:
            clone_idx = min(dominant_indices,
                            key=lambda j: _circ_dist(angle_deg, source_angles[j]))
        else:
            clone_idx = dominant_indices[i % len(dominant_indices)]

        # Dimensions: when mixed types → uniform from dominant class;
        # when same type → use clone source's actual dims (preserves finesse)
        if mixed_types:
            dom_cxs = [bboxes[j]["cx"] for j in dominant_indices]
            dom_cys = [bboxes[j]["cy"] for j in dominant_indices]
            s_cx = round(sum(dom_cxs) / len(dom_cxs))
            s_cy = round(sum(dom_cys) / len(dom_cys))
        elif bboxes and clone_idx < len(bboxes):
            s_cx = bboxes[clone_idx]["cx"]
            s_cy = bboxes[clone_idx]["cy"]
        else:
            s_cx, s_cy = fallback_cx, fallback_cy

        # Polar → Cartesian: x = Cx + R·cos(θ) - w/2
        cx_pos = round(center_x + avg_radius * math.cos(angle_rad) - s_cx / 2)
        cy_pos = round(center_y + avg_radius * math.sin(angle_rad) - s_cy / 2)

        # Solution2: Build PlacedFrame with radial basis vectors
        # All 5 orientation modes per solution2.docx §4A
        radial_x = math.cos(angle_rad)
        radial_y = math.sin(angle_rad)
        tangent_x = -math.sin(angle_rad)  # perpendicular (90° CCW)
        tangent_y = math.cos(angle_rad)

        orientation = ts.get("orientation_mode", "radial_outward")
        if orientation == "tangential" or orientation == "tangential_cw":
            bx = (tangent_x, tangent_y)
            by = (radial_x, radial_y)
        elif orientation == "tangential_ccw":
            bx = (-tangent_x, -tangent_y)
            by = (-radial_x, -radial_y)
        elif orientation == "radial_inward":
            bx = (-radial_x, -radial_y)
            by = (-tangent_x, -tangent_y)
        elif orientation == "upright":
            bx = (1.0, 0.0)
            by = (0.0, 1.0)
        else:  # radial_outward (default)
            bx = (radial_x, radial_y)
            by = (tangent_x, tangent_y)

        # Text basis: always upright means text basis is screen-aligned
        text_mode = ts.get("text_mode", "always_upright")
        if text_mode == "always_upright":
            tbx, tby = (1.0, 0.0), (0.0, 1.0)
        elif text_mode == "upright_flip":
            r = angle_deg % 360
            if 90 < r < 270:
                tbx, tby = (-1.0, 0.0), (0.0, -1.0)
            else:
                tbx, tby = (1.0, 0.0), (0.0, 1.0)
        else:
            tbx, tby = None, None  # follow body basis

        frame = PlacedFrame(
            anchor_x=center_x + avg_radius * radial_x,
            anchor_y=center_y + avg_radius * radial_y,
            basis_x=bx,
            basis_y=by,
            scale_x=float(s_cx),
            scale_y=float(s_cy),
            rotation_deg=angle_deg,
            orientation_mode=orientation,
            text_mode=text_mode,
            text_basis_x=tbx,
            text_basis_y=tby,
        )

        placements.append(PlacementTarget(
            index=i, x=cx_pos, y=cy_pos, cx=s_cx, cy=s_cy,
            angle_deg=angle_deg, clone_source=clone_idx,
            frame=frame,
        ))

    return placements


# ── Grid solver ──

def _solve_grid(desc, target_count: int) -> List[PlacementTarget]:
    """Row×col placement, filling column-major order."""
    src_cols = desc.grid_cols
    src_rows = desc.grid_rows
    col_pos = list(desc.grid_col_positions)
    row_pos = list(desc.grid_row_positions)
    cx = desc.grid_cell_cx
    cy = desc.grid_cell_cy

    # Determine target grid dimensions
    if target_count <= src_cols * src_rows:
        t_cols = src_cols
        t_rows = src_rows
    else:
        ratio = src_cols / src_rows if src_rows > 0 else 1.0
        t_rows = max(src_rows, math.ceil(math.sqrt(target_count / ratio)))
        t_cols = math.ceil(target_count / t_rows)

    # Extend column/row positions if needed
    while len(col_pos) < t_cols:
        step = (col_pos[-1] - col_pos[-2]) if len(col_pos) >= 2 else (cx + 100000)
        col_pos.append(col_pos[-1] + step)
    while len(row_pos) < t_rows:
        step = (row_pos[-1] - row_pos[-2]) if len(row_pos) >= 2 else (cy + 100000)
        row_pos.append(row_pos[-1] + step)

    # Fill grid positions column-major with PlacedFrame (solution2 §4C)
    placements = []
    filled = 0
    for col_idx in range(t_cols):
        for row_idx in range(t_rows):
            if filled >= target_count:
                break
            px = col_pos[col_idx]
            py = row_pos[row_idx]
            frame = PlacedFrame(
                anchor_x=float(px + cx / 2),
                anchor_y=float(py + cy / 2),
                basis_x=(1.0, 0.0),
                basis_y=(0.0, 1.0),
                scale_x=float(cx),
                scale_y=float(cy),
                rotation_deg=0.0,
                orientation_mode="upright",
                text_mode="follow_body",
            )
            placements.append(PlacementTarget(
                index=filled, x=px, y=py, cx=cx, cy=cy,
                frame=frame,
            ))
            filled += 1
        if filled >= target_count:
            break

    return placements


# ── Phase 10C: Grid restructuring from linear/radial overflow ──

def _solve_grid_from_linear(desc, target_count: int,
                            capacity: Dict) -> Optional[List[PlacementTarget]]:
    """Convert a linear or radial layout into a grid when stage count exceeds capacity.

    Computes grid dimensions that maintain source stage aspect ratio and
    places stages in reading order (left-to-right, top-to-bottom).
    """
    SLIDE_W = 12192000
    SLIDE_H = 6858000
    MARGIN = int(SLIDE_W * 0.03)  # 3% margin

    preferred_ar = capacity.get("preferred_aspect_ratio", 1.5)

    # Compute grid dimensions
    n_rows = max(2, math.ceil(math.sqrt(target_count / max(preferred_ar, 0.1))))
    n_cols = math.ceil(target_count / n_rows)

    # Ensure we don't have too many empty cells
    while n_rows * n_cols - target_count >= n_cols and n_rows > 2:
        n_rows -= 1
        n_cols = math.ceil(target_count / n_rows)

    # Compute cell dimensions from available space
    usable_w = SLIDE_W - 2 * MARGIN
    usable_h = SLIDE_H - 2 * MARGIN
    gap_x = int(usable_w * 0.02)  # 2% gap
    gap_y = int(usable_h * 0.02)

    cell_cx = (usable_w - gap_x * (n_cols - 1)) // n_cols
    cell_cy = (usable_h - gap_y * (n_rows - 1)) // n_rows

    # Maintain source stage aspect ratio within cells
    if desc.units:
        avg_cx = sum(u.cx for u in desc.units) / len(desc.units)
        avg_cy = sum(u.cy for u in desc.units) / len(desc.units)
        if avg_cx > 0 and avg_cy > 0:
            src_ar = avg_cx / avg_cy
            cell_ar = cell_cx / cell_cy if cell_cy > 0 else src_ar
            if cell_ar > src_ar:
                # Cell is wider than source — shrink width
                cell_cx = int(cell_cy * src_ar)
            else:
                # Cell is taller than source — shrink height
                cell_cy = int(cell_cx / src_ar)

    # Place in reading order
    placements = []
    filled = 0
    for row in range(n_rows):
        for col in range(n_cols):
            if filled >= target_count:
                break
            px = MARGIN + col * (cell_cx + gap_x)
            py = MARGIN + row * (cell_cy + gap_y)

            frame = PlacedFrame(
                anchor_x=float(px + cell_cx / 2),
                anchor_y=float(py + cell_cy / 2),
                basis_x=(1.0, 0.0),
                basis_y=(0.0, 1.0),
                scale_x=float(cell_cx),
                scale_y=float(cell_cy),
                rotation_deg=0.0,
                orientation_mode="upright",
                text_mode="follow_body",
            )
            placements.append(PlacementTarget(
                index=filled, x=px, y=py, cx=cell_cx, cy=cell_cy,
                frame=frame,
            ))
            filled += 1
        if filled >= target_count:
            break

    return placements if placements else None


# ── Legacy solver (ProgressionFunction fallback) ──

def _solve_legacy(desc, target_count: int) -> List[PlacementTarget]:
    """Axis-neutral geometry using ProgressionFunction. No canonical geometry needed."""
    from layout_descriptor import (
        _detect_repeating_pattern, _envelope_width_at_y,
    )

    is_vertical = (desc.axis == "vertical")

    # Progression axis sizes
    progress_context = {
        "region_top": desc.region_top,
        "region_bottom": desc.region_bottom,
        "overlap_ratio": desc.overlap_ratio,
    }
    progress_sizes = [desc.height_fn.evaluate(i, target_count, context=progress_context)
                      for i in range(target_count)]

    # Overlap
    body_sizes = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
    body_s = body_sizes[0] if body_sizes else progress_sizes[0]
    overlap = round(body_s * desc.overlap_ratio)

    # Progression positions
    progress_positions = []
    for i in range(target_count):
        if i == 0:
            progress_positions.append(desc.region_top)
        elif desc.has_lid and i == 1:
            progress_positions.append(progress_positions[0] + progress_sizes[0] - overlap)
        else:
            progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # Cross axis
    cross_pattern = desc.cross_axis_heights
    cross_pos_pattern = desc.cross_axis_positions
    has_cross_pattern = bool(cross_pattern) and _detect_repeating_pattern(cross_pattern)
    has_cross_pos_pattern = bool(cross_pos_pattern) and _detect_repeating_pattern(cross_pos_pattern)

    # Cross sizes
    if has_cross_pattern:
        cross_sizes = [cross_pattern[i % len(cross_pattern)] for i in range(target_count)]
    else:
        total_span = desc.region_bottom - desc.region_top
        first_cross = cross_pattern[0] if cross_pattern else (
            desc.units[0].cx if is_vertical else desc.units[0].cy) if desc.units else 0
        use_envelope = bool(desc.envelope_curve) and total_span > 0 and first_cross > 0

        cross_sizes = []
        for i in range(target_count):
            if use_envelope:
                frac = (progress_positions[i] - desc.region_top) / total_span
                cross_sizes.append(max(1, _envelope_width_at_y(desc.envelope_curve, frac, first_cross)))
            else:
                cross_sizes.append(max(1, desc.width_fn.evaluate(i, target_count)))

    # Cross positions — interpolate rather than tile for scaling fidelity
    if has_cross_pos_pattern:
        src_n = len(cross_pos_pattern)
        cross_positions = []
        for i in range(target_count):
            t = i / (target_count - 1) if target_count > 1 else 0
            src_frac = t * (src_n - 1)
            lo = int(src_frac)
            hi = min(lo + 1, src_n - 1)
            frac = src_frac - lo
            cross_positions.append(round(cross_pos_pattern[lo] +
                                         (cross_pos_pattern[hi] - cross_pos_pattern[lo]) * frac))
    else:
        cross_positions = []
        for i in range(target_count):
            pos = desc.x_fn.evaluate(i, target_count, context={"width_at_i": cross_sizes[i]})
            cross_positions.append(pos)

    # Region stretch
    if target_count >= 1:
        region_span = desc.region_bottom - desc.region_top
        last_end = progress_positions[-1] + progress_sizes[-1]
        actual_span = last_end - desc.region_top
        if region_span > 0 and actual_span > 0 and abs(actual_span - region_span) / region_span > 0.02:
            stretch = region_span / actual_span
            progress_sizes = [max(1, round(s * stretch)) for s in progress_sizes]
            body_sizes = progress_sizes[1:] if desc.has_lid and len(progress_sizes) > 1 else progress_sizes
            body_s = body_sizes[0] if body_sizes else progress_sizes[0]
            overlap = round(body_s * desc.overlap_ratio)
            progress_positions = []
            for i in range(target_count):
                if i == 0:
                    progress_positions.append(desc.region_top)
                elif desc.has_lid and i == 1:
                    progress_positions.append(progress_positions[0] + progress_sizes[0] - overlap)
                else:
                    progress_positions.append(progress_positions[i - 1] + progress_sizes[i - 1] - overlap)

    # Assemble with PlacedFrame (legacy linear frame)
    placements = []
    for i in range(target_count):
        if is_vertical:
            px, py = cross_positions[i], progress_positions[i]
            pcx, pcy = cross_sizes[i], progress_sizes[i]
        else:
            px, py = progress_positions[i], cross_positions[i]
            pcx, pcy = progress_sizes[i], cross_sizes[i]
        frame = PlacedFrame(
            anchor_x=float(px + pcx / 2),
            anchor_y=float(py + pcy / 2),
            basis_x=(0.0, 1.0) if is_vertical else (1.0, 0.0),
            basis_y=(1.0, 0.0) if is_vertical else (0.0, 1.0),
            scale_x=float(pcx), scale_y=float(pcy),
            rotation_deg=0.0, orientation_mode="upright",
            text_mode="follow_body",
        )
        placements.append(PlacementTarget(
            index=i, x=px, y=py, cx=pcx, cy=pcy, frame=frame))

    return placements


# ===========================================================================
# Layer 4: Constraint Enforcement
# ===========================================================================

# ===========================================================================
# FrameSolver — pluggable policy layer per solution2.docx
# ===========================================================================

class FrameSolver:
    """Base frame solver. Subclasses implement family-specific frame computation.

    All solvers output the same 8 fields per solution2.docx:
      anchor, basis_x, basis_y, scale_x, scale_y,
      text_basis_x, text_basis_y, ports
    """

    def compute_frame(self, placement: PlacementTarget,
                      desc, cg: Dict) -> PlacedFrame:
        """Compute frame for a single placement. Override in subclasses."""
        return PlacedFrame(
            anchor_x=float(placement.x + placement.cx / 2),
            anchor_y=float(placement.y + placement.cy / 2),
            scale_x=float(placement.cx),
            scale_y=float(placement.cy),
        )

    def compute_ports(self, frame: PlacedFrame) -> Dict[str, Tuple[float, float]]:
        """Compute world-space ports from frame."""
        return {
            'top': frame.transform_port(0.5, 0.0),
            'bottom': frame.transform_port(0.5, 1.0),
            'left': frame.transform_port(0.0, 0.5),
            'right': frame.transform_port(1.0, 0.5),
            'center': frame.transform_port(0.5, 0.5),
        }


class RadialFrameSolver(FrameSolver):
    """Radial/circular/spoke/petal orientation: basis from center angle."""

    def compute_frame(self, placement, desc, cg):
        if placement.frame:
            return placement.frame  # Already computed in _solve_radial
        return super().compute_frame(placement, desc, cg)


class LinearFrameSolver(FrameSolver):
    """Linear/timeline/funnel/chevron: axis-aligned orientation."""

    def compute_frame(self, placement, desc, cg):
        if placement.frame:
            return placement.frame
        is_vertical = (desc.axis == "vertical")
        return PlacedFrame(
            anchor_x=float(placement.x + placement.cx / 2),
            anchor_y=float(placement.y + placement.cy / 2),
            basis_x=(0.0, 1.0) if is_vertical else (1.0, 0.0),
            basis_y=(1.0, 0.0) if is_vertical else (0.0, 1.0),
            scale_x=float(placement.cx),
            scale_y=float(placement.cy),
            orientation_mode="upright",
            text_mode="follow_body",
        )


class GridFrameSolver(FrameSolver):
    """Grid/matrix: axis-aligned with optional skew angle."""

    def compute_frame(self, placement, desc, cg):
        if placement.frame:
            return placement.frame
        ts = cg.get("type_specific", {})
        skew_angle = ts.get("grid_skew_angle", 0)
        if abs(skew_angle) > 0.1:
            rad = math.radians(skew_angle)
            bx = (math.cos(rad), math.sin(rad))
            by = (-math.sin(rad), math.cos(rad))
        else:
            bx, by = (1.0, 0.0), (0.0, 1.0)
        return PlacedFrame(
            anchor_x=float(placement.x + placement.cx / 2),
            anchor_y=float(placement.y + placement.cy / 2),
            basis_x=bx, basis_y=by,
            scale_x=float(placement.cx),
            scale_y=float(placement.cy),
            rotation_deg=skew_angle,
            orientation_mode="upright",
            text_mode="follow_body",
        )


class HierarchyFrameSolver(FrameSolver):
    """Hierarchy/pyramid/tree: level-aligned with optional branch-facing."""

    def compute_frame(self, placement, desc, cg):
        if placement.frame:
            return placement.frame
        ts = cg.get("type_specific", {})
        branch_angle = ts.get("branch_angle", 0)
        if abs(branch_angle) > 0.1:
            rad = math.radians(branch_angle)
            bx = (math.cos(rad), math.sin(rad))
            by = (-math.sin(rad), math.cos(rad))
        else:
            bx, by = (1.0, 0.0), (0.0, 1.0)
        return PlacedFrame(
            anchor_x=float(placement.x + placement.cx / 2),
            anchor_y=float(placement.y + placement.cy / 2),
            basis_x=bx, basis_y=by,
            scale_x=float(placement.cx),
            scale_y=float(placement.cy),
            rotation_deg=branch_angle,
            orientation_mode="upright",
            text_mode="follow_body",
        )


class NetworkFrameSolver(FrameSolver):
    """Freeform/network: orientation from graph geometry (neighbor-facing)."""

    def compute_frame(self, placement, desc, cg):
        if placement.frame:
            return placement.frame
        # Network nodes default to upright; rotation only when
        # connected nodes define a preferred facing direction
        return PlacedFrame(
            anchor_x=float(placement.x + placement.cx / 2),
            anchor_y=float(placement.y + placement.cy / 2),
            scale_x=float(placement.cx),
            scale_y=float(placement.cy),
            orientation_mode="upright",
            text_mode="follow_body",
        )


# Map layout families to frame solvers
_FRAME_SOLVERS = {
    "radial": RadialFrameSolver(),
    "linear": LinearFrameSolver(),
    "taper": LinearFrameSolver(),
    "grid": GridFrameSolver(),
    "hierarchy": HierarchyFrameSolver(),
    "network": NetworkFrameSolver(),
}


def resolve_frames(placements: List[PlacementTarget], desc) -> List[PlacementTarget]:
    """Ensure every placement has a PlacedFrame. Uses pluggable FrameSolver."""
    cg = desc.canonical_geometry or {}
    family = cg.get("layout_family", desc.axis or "linear")
    solver = _FRAME_SOLVERS.get(family, LinearFrameSolver())

    for p in placements:
        if p.frame is None:
            p.frame = solver.compute_frame(p, desc, cg)

    return placements


# ===========================================================================
# Layer 4: Constraint Enforcement
# ===========================================================================

def _radial_envelope_shrink(placements, cg, env_x, env_y, env_cx, env_cy):
    """Shrink the radial radius uniformly until all stages fit the envelope.

    Instead of clamping individual positions (which destroys the circle),
    compute the scale factor needed so the worst-case overflow just touches
    the envelope boundary, then reposition every stage on the smaller circle.
    """
    vc = cg.get("visual_center", {})
    center_x = vc.get("x", 0)
    center_y = vc.get("y", 0)
    if center_x == 0 or center_y == 0:
        return  # no center → can't shrink

    # Compute the maximum allowed radius per stage, then take the minimum.
    # For each stage at angle θ with bounding box (cx, cy):
    #   stage_left  = center_x + R·cos(θ) - cx/2  ≥ env_x
    #   stage_right = center_x + R·cos(θ) + cx/2  ≤ env_x + env_cx
    #   (same for Y)
    # Solve for the max R that satisfies all four inequalities.

    max_scale = 1.0  # start at full radius

    for p in placements:
        if p.angle_deg is None:
            continue
        angle_rad = math.radians(p.angle_deg)
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)

        # Current radius from center to bbox center
        bbox_cx = p.x + p.cx / 2
        bbox_cy = p.y + p.cy / 2
        dx = bbox_cx - center_x
        dy = bbox_cy - center_y
        current_r = math.hypot(dx, dy)
        if current_r < 1:
            continue

        # Envelope limits for this stage's bbox center
        # center_x + R·cos(θ) - cx/2 ≥ env_x → R·cos(θ) ≥ env_x - center_x + cx/2
        # center_x + R·cos(θ) + cx/2 ≤ env_x + env_cx → R·cos(θ) ≤ env_x + env_cx - center_x - cx/2
        half_cx = p.cx / 2
        half_cy = p.cy / 2

        # For each boundary, compute max allowed R
        for cos_comp, half_size, env_lo, env_span in [
            (cos_a, half_cx, env_x, env_cx),
            (sin_a, half_cy, env_y, env_cy),
        ]:
            # bbox center along this axis: center + R * cos_comp
            # min allowed: env_lo + half_size
            # max allowed: env_lo + env_span - half_size
            min_allowed = env_lo + half_size - (center_x if cos_comp == cos_a else center_y)
            max_allowed = env_lo + env_span - half_size - (center_x if cos_comp == cos_a else center_y)
            origin = center_x if cos_comp == cos_a else center_y

            # Actual bbox center offset: R * cos_comp
            # We need:  min_allowed ≤ R * cos_comp ≤ max_allowed
            # Solve for max R (as fraction of current_r)
            actual_offset = (bbox_cx if cos_comp == cos_a else bbox_cy) - origin

            lo_limit = env_lo + half_size - origin
            hi_limit = env_lo + env_span - half_size - origin

            if actual_offset < lo_limit:
                # Overflows low boundary
                if abs(actual_offset) > 1:
                    scale = lo_limit / actual_offset
                    if scale < max_scale:
                        max_scale = scale
            elif actual_offset > hi_limit:
                # Overflows high boundary
                if abs(actual_offset) > 1:
                    scale = hi_limit / actual_offset
                    if scale < max_scale:
                        max_scale = scale

    if max_scale >= 1.0:
        return  # everything fits

    # Clamp to avoid over-shrinking (don't go below 50% radius)
    max_scale = max(max_scale, 0.5)

    # Reposition all stages on the smaller circle
    for p in placements:
        if p.angle_deg is None:
            continue
        bbox_cx = p.x + p.cx / 2
        bbox_cy = p.y + p.cy / 2
        dx = bbox_cx - center_x
        dy = bbox_cy - center_y

        new_cx = center_x + dx * max_scale
        new_cy = center_y + dy * max_scale
        p.x = round(new_cx - p.cx / 2)
        p.y = round(new_cy - p.cy / 2)


def enforce_constraints(placements: List[PlacementTarget], desc) -> List[PlacementTarget]:
    """4-layer constraint enforcement per genplan.docx.

    Layer 1: Topology ordering — progress-axis monotonicity
    Layer 2: Distribution — spacing uniformity correction
    Layer 3: Refinement — centering / symmetry alignment
    Layer 4: Envelope — containment within parent bounds
    """
    if not placements:
        return placements

    # --- Layer 1: Topology ordering (hard constraint) ---
    # Positive area
    for p in placements:
        p.cx = max(1, p.cx)
        p.cy = max(1, p.cy)

    # Progress-axis monotonic ordering
    if len(placements) >= 2 and desc.axis in ("vertical", "horizontal"):
        key = 'y' if desc.axis == "vertical" else 'x'
        for i in range(1, len(placements)):
            prev_val = getattr(placements[i - 1], key)
            curr_val = getattr(placements[i], key)
            if curr_val < prev_val:
                setattr(placements[i], key, prev_val)

    # Radial angular ordering: no monotonicity enforcement.
    # Radial angles are circular — counterclockwise produces decreasing angles,
    # clockwise can wrap past 360°. The radial solver already computes correct
    # angular spacing; clipping here destroyed all angles to a single value.

    # --- Layer 2: Distribution — spacing uniformity correction ---
    # Skip when per-pair overlap ratios were learned: the solver already
    # produced intentionally non-uniform spacing (e.g., progressive overlap
    # in 3D pyramids, perspective funnels).  Forcing uniform gaps destroys
    # the learned spacing pattern.
    cg = desc.canonical_geometry or {}
    _has_learned_overlap = (hasattr(desc, 'overlap_ratios')
                            and desc.overlap_ratios
                            and len(set(desc.overlap_ratios)) > 1)
    if (len(placements) >= 3 and desc.axis in ("vertical", "horizontal")
            and not _has_learned_overlap):
        key = 'y' if desc.axis == "vertical" else 'x'
        size_key = 'cy' if desc.axis == "vertical" else 'cx'
        gaps = []
        for i in range(1, len(placements)):
            prev_end = getattr(placements[i - 1], key) + getattr(placements[i - 1], size_key)
            curr_start = getattr(placements[i], key)
            gaps.append(curr_start - prev_end)
        if gaps:
            avg_gap = sum(gaps) / len(gaps)
            max_dev = max(abs(g - avg_gap) for g in gaps)
            # Correct gaps that deviate >15% from mean (weighted toward uniformity)
            threshold = abs(avg_gap) * 0.15 if avg_gap != 0 else 50
            if max_dev > threshold and max_dev > 10:
                # Re-lay with uniform gaps, preserving first position and total span
                first_pos = getattr(placements[0], key)
                total_span = (getattr(placements[-1], key) + getattr(placements[-1], size_key)
                              - first_pos)
                total_size = sum(getattr(p, size_key) for p in placements)
                uniform_gap = (total_span - total_size) / max(1, len(placements) - 1)
                cumulative = first_pos
                for p in placements:
                    setattr(p, key, round(cumulative))
                    cumulative += getattr(p, size_key) + uniform_gap

    # --- Layer 3: Refinement — centering / symmetry alignment ---
    # Skip centering on an axis when the DLM learned a non-centered rule
    # (e.g., alternating_offset for 3D perspective funnels, zigzag layouts).
    # Centering would destroy the solver's intentional position pattern.
    dl = cg.get("design_language", {})
    ca_rule_type = dl.get("cross_axis_rule", {}).get("type", "")
    skip_center_x = ca_rule_type in ("alternating_offset", "monotonic_offset",
                                      "fixed_positions")
    skip_center_y = False  # extend if needed for horizontal alternating layouts

    centering = cg.get("centering_rule", "")
    vc = cg.get("visual_center", {})
    if centering in ("center_x", "center_both") and vc.get("x") and not skip_center_x:
        center_x = vc["x"]
        for p in placements:
            mid_x = p.x + p.cx // 2
            if abs(mid_x - center_x) > 2:
                p.x = center_x - p.cx // 2
    if centering in ("center_y", "center_both") and vc.get("y") and not skip_center_y:
        center_y = vc["y"]
        for p in placements:
            mid_y = p.y + p.cy // 2
            if abs(mid_y - center_y) > 2:
                p.y = center_y - p.cy // 2

    # --- Layer 4: Envelope containment ---
    # The stored envelope is the tight bbox of source stages.  When the
    # target count differs from source, stages may naturally extend beyond
    # this bbox (e.g. fewer wider stages in a chevron, or radial stages at
    # new angles).  Clamping to the tight source bbox distorts shapes.
    #
    # Strategy: use SLIDE bounds as the hard limit, not the source bbox.
    # The source envelope is informational (centering, spacing) but should
    # not truncate shapes that the solver legitimately placed.
    envelope = cg.get("envelope", {})
    env_cx = envelope.get("cx", 0)
    env_cy = envelope.get("cy", 0)
    if env_cx > 0 and env_cy > 0:
        if desc.axis == "radial" and len(placements) >= 2:
            _radial_envelope_shrink(placements, cg, 0, 0, 12192000, 6858000)
        else:
            # Non-radial: clamp to SLIDE bounds, not source bbox.
            # This prevents shape truncation when generating fewer/wider stages.
            slide_w = 12192000
            slide_h = 6858000
            for p in placements:
                if p.x < 0:
                    p.x = 0
                if p.y < 0:
                    p.y = 0
                if p.x + p.cx > slide_w:
                    overflow = (p.x + p.cx) - slide_w
                    p.cx = max(1, p.cx - overflow)
                if p.y + p.cy > slide_h:
                    overflow = (p.y + p.cy) - slide_h
                    p.cy = max(1, p.cy - overflow)

    return placements


def check_soft_constraints(placements: List[PlacementTarget], desc) -> List[str]:
    """Check soft constraints and return warnings (no corrections)."""
    warnings = []

    if len(placements) < 2:
        return warnings

    cg = desc.canonical_geometry or {}

    # Spacing uniformity
    if desc.axis in ("vertical", "horizontal"):
        key = 'y' if desc.axis == "vertical" else 'x'
        size_key = 'cy' if desc.axis == "vertical" else 'cx'
        gaps = []
        for i in range(1, len(placements)):
            prev_end = getattr(placements[i - 1], key) + getattr(placements[i - 1], size_key)
            curr_start = getattr(placements[i], key)
            gaps.append(curr_start - prev_end)
        if gaps:
            avg_gap = sum(gaps) / len(gaps)
            max_dev = max(abs(g - avg_gap) for g in gaps)
            if avg_gap != 0 and max_dev / abs(avg_gap) > 0.1:
                warnings.append(f"Spacing non-uniform: max deviation {max_dev} EMU from mean {avg_gap:.0f}")

    # Symmetry check for centered layouts
    centering = cg.get("centering_rule", "")
    if centering in ("center_x", "center_y", "center_both"):
        vc = cg.get("visual_center", {})
        center = vc.get("x" if desc.axis == "vertical" else "y", 0)
        if center > 0:
            max_offset = max(abs((p.x + p.cx // 2) - center) if desc.axis == "vertical"
                            else abs((p.y + p.cy // 2) - center)
                            for p in placements)
            if max_offset > 100:
                warnings.append(f"Symmetry deviation: {max_offset} EMU from center")

    # Proportion preservation check
    ts = cg.get("type_specific", {})
    if ts.get("width_ratios"):
        src_ratios = ts["width_ratios"]
        if len(src_ratios) >= 2:
            if desc.axis == "vertical":
                tgt_widths = [p.cx for p in placements]
            else:
                tgt_widths = [p.cy for p in placements]
            if tgt_widths and max(tgt_widths) > 0:
                tgt_ratios = [w / max(tgt_widths) for w in tgt_widths]
                src_norm = [r / max(src_ratios) for r in src_ratios] if max(src_ratios) > 0 else src_ratios
                # Compare interpolated source ratios to target ratios
                # _interpolate_ratios defined in this module
                interp_src = _interpolate_ratios(src_norm, len(tgt_ratios))
                max_ratio_dev = max(abs(a - b) for a, b in zip(interp_src, tgt_ratios))
                if max_ratio_dev > 0.15:
                    warnings.append(f"Proportion deviation: max {max_ratio_dev:.3f} from source ratios")

    # Overlap check (non-radial)
    if desc.axis in ("vertical", "horizontal") and desc.overlap_ratio <= 0:
        for i in range(len(placements) - 1):
            for j in range(i + 1, len(placements)):
                a, b = placements[i], placements[j]
                if (a.x < b.x + b.cx and a.x + a.cx > b.x and
                        a.y < b.y + b.cy and a.y + a.cy > b.y):
                    overlap_area = (min(a.x + a.cx, b.x + b.cx) - max(a.x, b.x)) * \
                                   (min(a.y + a.cy, b.y + b.cy) - max(a.y, b.y))
                    if overlap_area > 0:
                        warnings.append(f"Unexpected overlap between stages {i} and {j}: {overlap_area} sq EMU")
                        break
            else:
                continue
            break

    # Visual balance: center of mass vs envelope center
    if len(placements) >= 2:
        total_area = sum(p.cx * p.cy for p in placements)
        if total_area > 0:
            com_x = sum((p.x + p.cx / 2) * p.cx * p.cy for p in placements) / total_area
            com_y = sum((p.y + p.cy / 2) * p.cx * p.cy for p in placements) / total_area
            env = cg.get("envelope", {})
            env_cx_mid = env.get("x", 0) + env.get("cx", 12192000) / 2
            env_cy_mid = env.get("y", 0) + env.get("cy", 6858000) / 2
            balance_dev_x = abs(com_x - env_cx_mid)
            balance_dev_y = abs(com_y - env_cy_mid)
            if balance_dev_x > 1000000:
                warnings.append(f"Visual balance: X center-of-mass off by {balance_dev_x:.0f} EMU")
            if balance_dev_y > 1000000:
                warnings.append(f"Visual balance: Y center-of-mass off by {balance_dev_y:.0f} EMU")

    # Footprint efficiency: ratio of total shape area to envelope area
    env = cg.get("envelope", {})
    env_area = env.get("cx", 12192000) * env.get("cy", 6858000)
    if env_area > 0 and len(placements) >= 1:
        shape_area = sum(p.cx * p.cy for p in placements)
        footprint = shape_area / env_area
        if footprint < 0.15:
            warnings.append(f"Footprint too sparse: {footprint:.2%} of envelope used")
        elif footprint > 0.95:
            warnings.append(f"Footprint too dense: {footprint:.2%} of envelope used")

    # Text readability: warn if any shape dimension too small for readable text
    for i, p in enumerate(placements):
        if min(p.cx, p.cy) < 457200:  # ~0.5 inch minimum
            warnings.append(f"Stage {i}: dimension {min(p.cx, p.cy)} EMU may be too small for text")
            break

    # Solution2: Radial angular distribution uniformity check
    # Only check consecutive gaps (not wrap-around) to avoid false positives
    # for arc/partial-circle layouts
    radial_placements = [p for p in placements if p.angle_deg is not None]
    if len(radial_placements) >= 3:
        angles = [p.angle_deg for p in radial_placements]
        # Check consecutive angular gaps (not wrap-around)
        consecutive_gaps = []
        for i in range(len(angles) - 1):
            gap = abs(angles[i + 1] - angles[i])
            consecutive_gaps.append(gap)
        if len(consecutive_gaps) >= 2:
            avg_gap = sum(consecutive_gaps) / len(consecutive_gaps)
            if avg_gap > 1.0:  # Skip if gaps are negligible
                max_angular_dev = max(abs(g - avg_gap) for g in consecutive_gaps)
                if max_angular_dev > avg_gap * 0.15:
                    warnings.append(f"Radial angular non-uniformity: "
                                    f"max deviation {max_angular_dev:.1f}° from mean {avg_gap:.1f}°")

    # Solution2: Orientation consistency for frames
    frames_with_rotation = [p.frame for p in placements
                            if p.frame and abs(p.frame.rotation_deg) > 0.1]
    if frames_with_rotation and len(frames_with_rotation) >= 2:
        modes = set(f.orientation_mode for f in frames_with_rotation)
        if len(modes) > 1:
            warnings.append(f"Mixed orientation modes in output: {modes}")

    # Solution2 §validation-2: Port attachment consistency
    # Verify connector endpoints would stay near transformed ports.
    # For each pair of adjacent placements with frames, check that the
    # port positions are self-consistent (distance between facing ports
    # is reasonable for connector routing).
    # Skip for overlapping layouts (chevrons, etc.) where stages overlap by design.
    overlap_ratio = getattr(desc, 'overlap_ratio', 0)
    frames_with_ports = [(i, p) for i, p in enumerate(placements)
                         if p.frame is not None]
    if len(frames_with_ports) >= 2 and overlap_ratio <= 0:
        max_port_gap = 0.0
        for idx in range(len(frames_with_ports) - 1):
            i, p_a = frames_with_ports[idx]
            j, p_b = frames_with_ports[idx + 1]
            # Check distance between facing ports (a.right → b.left or a.bottom → b.top)
            if desc.axis in ("horizontal",):
                port_a = p_a.frame.transform_port(1.0, 0.5)  # right
                port_b = p_b.frame.transform_port(0.0, 0.5)  # left
            elif desc.axis in ("vertical",):
                port_a = p_a.frame.transform_port(0.5, 1.0)  # bottom
                port_b = p_b.frame.transform_port(0.5, 0.0)  # top
            else:
                continue
            gap = math.hypot(port_a[0] - port_b[0], port_a[1] - port_b[1])
            max_port_gap = max(max_port_gap, gap)
        # Threshold: port gap should not exceed half the average stage dimension
        if max_port_gap > 0:
            avg_dim = sum(max(p.cx, p.cy) for p in placements) / len(placements)
            if max_port_gap > avg_dim * 0.6:
                warnings.append(
                    f"Port attachment gap: {max_port_gap:.0f} EMU between "
                    f"adjacent stage ports (threshold: {avg_dim * 0.6:.0f})")

    # Solution2 §validation-5: Bounding containment for rotated geometry
    # Verify that rotated element corners still fit within envelope.
    env = cg.get("envelope", {})
    env_x = env.get("x", 0)
    env_y = env.get("y", 0)
    env_r = env_x + env.get("cx", 12192000)
    env_b = env_y + env.get("cy", 6858000)
    SLIDE_W, SLIDE_H = 12192000, 6858000

    for i, p in enumerate(placements):
        if p.frame is None or abs(p.frame.rotation_deg) < 0.1:
            continue
        # Compute rotated bounding box corners
        corners = [
            p.frame.transform_point(-0.5, -0.5),
            p.frame.transform_point(0.5, -0.5),
            p.frame.transform_point(0.5, 0.5),
            p.frame.transform_point(-0.5, 0.5),
        ]
        min_cx = min(c[0] for c in corners)
        max_cx = max(c[0] for c in corners)
        min_cy = min(c[1] for c in corners)
        max_cy = max(c[1] for c in corners)

        # Check if rotated bbox exceeds slide bounds
        overshoot = 0.0
        if min_cx < 0:
            overshoot = max(overshoot, -min_cx)
        if min_cy < 0:
            overshoot = max(overshoot, -min_cy)
        if max_cx > SLIDE_W:
            overshoot = max(overshoot, max_cx - SLIDE_W)
        if max_cy > SLIDE_H:
            overshoot = max(overshoot, max_cy - SLIDE_H)

        if overshoot > 100000:  # ~0.11 inch tolerance
            warnings.append(
                f"Stage {i}: rotated geometry overshoots slide bounds "
                f"by {overshoot:.0f} EMU ({overshoot / 914400:.2f} in)")
            break  # One warning is enough

    # Solution2 §validation-4: Text readability rotation-aware check
    # Ensure text_mode + body_rotation produce readable text
    for i, p in enumerate(placements):
        if p.frame is None:
            continue
        if abs(p.frame.rotation_deg) < 0.1:
            continue
        text_rot = p.frame.text_rotation_deg
        # Text is unreadable if it ends up at an oblique angle
        # (not near 0°, 90°, 180°, 270°)
        norm_rot = abs(text_rot % 360)
        # Distance to nearest cardinal angle
        cardinal_dist = min(norm_rot, abs(norm_rot - 90),
                           abs(norm_rot - 180), abs(norm_rot - 270),
                           abs(norm_rot - 360))
        if cardinal_dist > 15:  # more than 15° from any cardinal
            warnings.append(
                f"Stage {i}: text at {text_rot:.1f}° — may be hard to read "
                f"(mode={p.frame.text_mode})")
            break

    return warnings


# ===========================================================================
# Layer 5: Assembly
# ===========================================================================

# ── Clone source selection ──

def _select_clone_source(placement, canonical_units, desc, source_units,
                         target_count=None):
    """Select which source unit to clone. Field-driven."""
    # Genome-driven: use explicit clone source
    if placement.clone_source is not None:
        return placement.clone_source

    source_count = len(canonical_units)

    # Lid: always clone from unit 0
    if placement.index == 0 and desc.has_lid:
        return 0

    # Opaque path: proportional index mapping
    # Maps target index [0..target_count-1] → source [0..source_count-1]
    if not canonical_units[0].transform.is_identity or desc.is_opaque:
        if source_count <= 1:
            return 0
        tc = target_count if target_count else len(desc.units)
        src_t = placement.index * (source_count - 1) / max(1, tc - 1)
        return min(round(src_t), source_count - 1)

    # Identity path: match by closest cross-axis size
    body_start = 1 if desc.has_lid else 0
    candidates = list(range(body_start, source_count))
    if not candidates:
        candidates = list(range(source_count))

    target_cross = placement.cx if desc.axis == "vertical" else placement.cy
    return min(candidates,
               key=lambda j: abs(
                   (desc.units[j].cx if desc.axis == "vertical" else desc.units[j].cy)
                   - target_cross))


# ── Unified placement ──

def _find_xfrm(unit_el, unit_tag):
    """Find the xfrm element for a unit."""
    A, P = NS['a'], NS['p']
    if unit_tag == "grpSp":
        return unit_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    return unit_el.find('{%s}spPr/{%s}xfrm' % (P, A))


MIN_TEXT_DIM = 457200  # 0.5 inch in EMU — minimum readable text dimension


def _enforce_text_readability(unit_el, placement, text_region):
    """Ensure text-bearing shapes within a rescaled unit stay readable.

    Uses the normalized text_region {x, y, cx, cy} (0-1) from CanonicalUnit
    to identify and enforce minimum dimensions on text shapes.
    """
    A = NS['a']
    P = NS['p']

    # Compute expected text area in EMU from normalized region
    expected_text_cx = text_region['cx'] * placement.cx
    expected_text_cy = text_region['cy'] * placement.cy

    # If expected text area is already above minimum, nothing to do
    if expected_text_cx >= MIN_TEXT_DIM and expected_text_cy >= MIN_TEXT_DIM:
        return

    # Find text-bearing sp children and enforce minimum dimensions
    for child in unit_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag != 'sp':
            continue

        # Check if this sp has text
        has_text = (child.find('.//{%s}t' % A) is not None or
                    child.find('.//{%s}t' % NS.get('p', '')) is not None)
        if not has_text:
            continue

        sp_pr = child.find('{%s}spPr' % P)
        if sp_pr is None:
            continue
        xfrm = sp_pr.find('{%s}xfrm' % A)
        if xfrm is None:
            continue
        ext = xfrm.find('{%s}ext' % A)
        if ext is None:
            continue

        cx = int(ext.get('cx', 0))
        cy = int(ext.get('cy', 0))

        # Enforce minimum: scale up if below threshold
        if cx > 0 and cx < MIN_TEXT_DIM:
            ext.set('cx', str(MIN_TEXT_DIM))
        if cy > 0 and cy < MIN_TEXT_DIM:
            ext.set('cy', str(MIN_TEXT_DIM))


def _apply_placement(unit_el, placement, src_unit: CanonicalUnit, desc):
    """Position a cloned unit. The Ratio Contract: ext:chExt ratio is NEVER destroyed.

    - Identity: chOff=off, chExt=ext, children rescaled explicitly
    - Opaque: chOff/chExt untouched, PowerPoint auto-scales via ratio
    """
    A = NS['a']
    xfrm_el = _find_xfrm(unit_el, desc.unit_tag)
    if xfrm_el is None:
        return

    off = xfrm_el.find('{%s}off' % A)
    ext = xfrm_el.find('{%s}ext' % A)

    # Always set off/ext to target
    if off is not None:
        off.set('x', str(placement.x))
        off.set('y', str(placement.y))
    if ext is not None:
        ext.set('cx', str(placement.cx))
        ext.set('cy', str(placement.cy))

    # Radial with angle: skip rescale (polar transform handles later)
    if placement.angle_deg is not None and desc.axis == "radial":
        return

    # The ratio contract: is_identity is per-unit, not per-template
    if src_unit.transform.is_identity and desc.unit_tag == "grpSp":
        ch_off = xfrm_el.find('{%s}chOff' % A)
        ch_ext = xfrm_el.find('{%s}chExt' % A)
        if ch_off is not None:
            ch_off.set('x', str(placement.x))
            ch_off.set('y', str(placement.y))
        if ch_ext is not None:
            ch_ext.set('cx', str(placement.cx))
            ch_ext.set('cy', str(placement.cy))

        _rescale_children(
            unit_el,
            src_unit.transform.ch_off_x, src_unit.transform.ch_off_y,
            src_unit.transform.ch_ext_cx, src_unit.transform.ch_ext_cy,
            placement.x, placement.y, placement.cx, placement.cy,
        )

        # Phase 4: Text readability enforcement using text_region
        # Ensure text-bearing shapes within the unit don't shrink below
        # minimum readable dimensions (457200 EMU = 0.5 inch)
        if src_unit.text_region:
            _enforce_text_readability(unit_el, placement, src_unit.text_region)

        # Phase 3: Text scaling — scale font sizes proportionally to area change
        src_area = src_unit.transform.ext_cx * src_unit.transform.ext_cy
        tgt_area = placement.cx * placement.cy
        if src_area > 0 and tgt_area > 0 and tgt_area != src_area:
            import math as _m
            text_scale = _m.sqrt(tgt_area / src_area)
            if text_scale < 1.0:  # Only scale down, never up
                _scale_text_in_unit(unit_el, text_scale)
    # else: Opaque — chOff/chExt untouched, PowerPoint auto-scales via ratio


# ── Text scaling (Phase 3) ──

# Minimum font size in half-points: 600 = 3pt (legibility floor)
MIN_FONT_HALF_POINTS = 600
# Warning threshold: 800 = 4pt
WARN_FONT_HALF_POINTS = 800


# ===========================================================================
# Phase 9: Color & Gradient Progression
# ===========================================================================

def _hex_to_hsl(hex_color: str):
    """Convert 6-char hex to (h, s, l) with h in [0,360], s/l in [0,100]."""
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    mx = max(r, g, b)
    mn = min(r, g, b)
    l_val = (mx + mn) / 2.0
    if mx == mn:
        h = s = 0.0
    else:
        d = mx - mn
        s = d / (2.0 - mx - mn) if l_val > 0.5 else d / (mx + mn)
        if mx == r:
            h = (g - b) / d + (6.0 if g < b else 0.0)
        elif mx == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h /= 6.0
    return (h * 360, s * 100, l_val * 100)


def _hsl_to_hex(h: float, s: float, l_val: float) -> str:
    """Convert HSL (h=0-360, s=0-100, l=0-100) to 6-char hex."""
    h = h % 360
    s = s / 100.0
    l_val = l_val / 100.0
    if s == 0:
        v = int(l_val * 255)
        return f'{v:02X}{v:02X}{v:02X}'
    def _h2r(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1/6: return p + (q - p) * 6 * t
        if t < 1/2: return q
        if t < 2/3: return p + (q - p) * (2/3 - t) * 6
        return p
    q = l_val * (1 + s) if l_val < 0.5 else l_val + s - l_val * s
    p = 2 * l_val - q
    r = int(_h2r(p, q, h / 360 + 1/3) * 255)
    g = int(_h2r(p, q, h / 360) * 255)
    b = int(_h2r(p, q, h / 360 - 1/3) * 255)
    return f'{min(255,max(0,r)):02X}{min(255,max(0,g)):02X}{min(255,max(0,b)):02X}'


def _interpolate_color_hsl(c1_hex: str, c2_hex: str, t: float) -> str:
    """Interpolate between two hex colors in HSL space. t in [0,1]."""
    h1, s1, l1 = _hex_to_hsl(c1_hex)
    h2, s2, l2 = _hex_to_hsl(c2_hex)
    # Shortest hue path
    dh = h2 - h1
    if dh > 180: dh -= 360
    if dh < -180: dh += 360
    h = (h1 + dh * t) % 360
    s = s1 + (s2 - s1) * t
    l = l1 + (l2 - l1) * t
    return _hsl_to_hex(h, s, l)


def _compute_stage_color(stage_idx: int, target_count: int,
                         prog_type: str, params: dict,
                         color_sequence: list) -> Optional[str]:
    """Compute the fill color for a given stage index based on progression.

    Returns 6-char hex string or None if no color change needed.
    """
    if prog_type == "fixed" or target_count < 2:
        return None

    if prog_type == "darkening":
        start_l = params.get("start_l", 60.0)
        ratio = params.get("ratio", 0.1)
        # Darken each step: l = start_l * (1 - ratio)^i
        new_l = start_l * ((1 - ratio) ** stage_idx)
        new_l = max(5.0, new_l)  # don't go fully black
        # Use first color's hue/sat as base
        if color_sequence and color_sequence[0]:
            h, s, _ = _hex_to_hsl(color_sequence[0])
            return _hsl_to_hex(h, s, new_l)
        return None

    if prog_type == "lightening":
        start_l = params.get("start_l", 30.0)
        ratio = params.get("ratio", 0.1)
        t = stage_idx / max(1, target_count - 1)
        new_l = start_l + (100.0 - start_l) * ratio * (target_count - 1) * t / max(1, target_count - 1)
        new_l = min(95.0, new_l)
        if color_sequence and color_sequence[0]:
            h, s, _ = _hex_to_hsl(color_sequence[0])
            return _hsl_to_hex(h, s, new_l)
        return None

    if prog_type == "hue_rotation":
        hue_step = params.get("hue_step", 30.0)
        start_h = params.get("start_h", 0.0)
        start_s = params.get("start_s", 70.0)
        start_l = params.get("start_l", 50.0)
        new_h = (start_h + hue_step * stage_idx) % 360
        return _hsl_to_hex(new_h, start_s, start_l)

    if prog_type == "palette_cycle":
        cycle_colors = params.get("cycle_colors", [])
        cycle_length = params.get("cycle_length", 1)
        if cycle_colors and cycle_length > 0:
            return cycle_colors[stage_idx % cycle_length]
        return None

    if prog_type == "custom":
        # For same count, use raw colors; for different counts, interpolate
        source_colors = [c for c in (color_sequence or []) if c is not None]
        if not source_colors:
            return None
        source_count = len(source_colors)
        if target_count == source_count and stage_idx < source_count:
            return source_colors[stage_idx]
        # Interpolate in HSL space
        if source_count < 2:
            return source_colors[0]
        t = stage_idx / max(1, target_count - 1) * (source_count - 1)
        lo = int(t)
        hi = min(lo + 1, source_count - 1)
        frac = t - lo
        return _interpolate_color_hsl(source_colors[lo], source_colors[hi], frac)

    return None


def _apply_fill_color(el, hex_color: str):
    """Apply a 6-char hex color to solidFill and first gradient stop in an element.

    Walks spPr/grpSpPr in both p: and a: namespaces.
    Preserves gradient structure (type, angle, stops), only changes color values.
    """
    A = NS['a']
    P = NS['p']

    targets = []
    for pr_tag in ('spPr', 'grpSpPr'):
        for ns_uri in (P, A):
            pr = el.find('{%s}%s' % (ns_uri, pr_tag))
            if pr is not None:
                targets.append(pr)
    # Also check child shapes in groups
    for child in el:
        ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if ctag == 'sp':
            for ns_uri in (P, A):
                pr = child.find('{%s}spPr' % ns_uri)
                if pr is not None:
                    targets.append(pr)
            break  # Only first child shape

    for pr in targets:
        # Update solidFill
        solid = pr.find('{%s}solidFill' % A)
        if solid is not None:
            srgb = solid.find('{%s}srgbClr' % A)
            if srgb is not None:
                srgb.set('val', hex_color)
                continue
            # Replace schemeClr with srgbClr
            scheme = solid.find('{%s}schemeClr' % A)
            if scheme is not None:
                solid.remove(scheme)
                new_srgb = etree.SubElement(solid, '{%s}srgbClr' % A)
                new_srgb.set('val', hex_color)
                continue

        # Update first gradient stop
        grad = pr.find('{%s}gradFill' % A)
        if grad is not None:
            gs_lst = grad.find('{%s}gsLst' % A)
            if gs_lst is not None:
                stops = gs_lst.findall('{%s}gs' % A)
                if stops:
                    srgb = stops[0].find('{%s}srgbClr' % A)
                    if srgb is not None:
                        srgb.set('val', hex_color)
                    else:
                        scheme = stops[0].find('{%s}schemeClr' % A)
                        if scheme is not None:
                            stops[0].remove(scheme)
                            new_srgb = etree.SubElement(stops[0], '{%s}srgbClr' % A)
                            new_srgb.set('val', hex_color)


def apply_color_progression(built_units: list, desc, target_count: int):
    """Phase 9C: Apply learned color progression to generated stage units.

    Reads progression from desc.canonical_geometry["design_language"]["color_progression"]
    and applies interpolated colors to each unit.
    """
    dl = desc.canonical_geometry.get("design_language", {}) if desc.canonical_geometry else {}
    color_prog = dl.get("color_progression", {})
    prog_type = color_prog.get("type", "fixed")

    if prog_type == "fixed":
        return  # Nothing to do

    params = color_prog.get("params", {})
    color_seq = color_prog.get("color_sequence", [])

    for i, unit_el in enumerate(built_units):
        new_color = _compute_stage_color(i, target_count, prog_type, params, color_seq)
        if new_color and len(new_color) == 6:
            _apply_fill_color(unit_el, new_color)


def _scale_text_in_unit(unit_el, scale_factor, source_font_size=None, max_font_size=None):
    """Phase 3B: Scale text font sizes within a unit proportionally.

    Args:
        unit_el: The XML element containing text.
        scale_factor: sqrt(target_area / source_area).
        source_font_size: Original max font size (half-points). Used as ceiling.
        max_font_size: Absolute ceiling (defaults to source_font_size).

    Returns:
        List of warning strings (empty if all fonts are legible).
    """
    A = NS['a']
    warnings = []

    if max_font_size is None:
        max_font_size = source_font_size

    for rpr in unit_el.iter('{%s}rPr' % A):
        sz_str = rpr.get('sz')
        if not sz_str:
            continue
        try:
            old_sz = int(sz_str)
        except (ValueError, TypeError):
            continue

        new_sz = round(old_sz * scale_factor)

        # Clamp: never grow beyond source, never shrink below legibility floor
        if max_font_size and new_sz > max_font_size:
            new_sz = max_font_size
        if new_sz < MIN_FONT_HALF_POINTS:
            new_sz = MIN_FONT_HALF_POINTS

        rpr.set('sz', str(new_sz))

        if new_sz < WARN_FONT_HALF_POINTS:
            # Get shape name for warning
            name_el = unit_el.find('.//{%s}cNvPr' % NS.get('p', ''))
            shape_name = name_el.get('name', '?') if name_el is not None else '?'
            pt = new_sz / 100.0
            warnings.append(
                f"Font size dropped to {pt:.1f}pt in shape '{shape_name}' — may be illegible")

    return warnings


def _apply_autofit(unit_el, autofit_type, scale_pct):
    """Phase 3C: Apply OOXML autoFit settings after text scaling.

    Args:
        unit_el: The XML element.
        autofit_type: "spAutoFit", "normAutofit", or "none".
        scale_pct: Font scale percentage (10000-100000).
    """
    A = NS['a']

    if autofit_type == "spAutoFit":
        # Leave alone — PowerPoint auto-shrinks
        return

    if autofit_type == "none" or not autofit_type:
        # Font scaling already applied directly to sz attributes
        # Optionally add normAutofit if scale is significant
        if scale_pct < 90000:
            for body_pr in unit_el.iter('{%s}bodyPr' % A):
                # Don't override existing spAutoFit
                if body_pr.find('{%s}spAutoFit' % A) is not None:
                    continue
                # Remove existing normAutofit if present
                for existing in body_pr.findall('{%s}normAutofit' % A):
                    body_pr.remove(existing)
                # Add new normAutofit with scale
                norm = etree.SubElement(body_pr, '{%s}normAutofit' % A)
                norm.set('fontScale', str(max(10000, round(scale_pct))))
                break


# ── Table scaling (Phase 4) ──

def _scale_table(graphicframe_el, sx, sy):
    """Phase 4B: Scale table columns and rows proportionally.

    Args:
        graphicframe_el: A graphicFrame element containing a:tbl.
        sx: Horizontal scale factor.
        sy: Vertical scale factor.
    """
    A = NS['a']
    tbl = graphicframe_el.find('.//{%s}tbl' % A)
    if tbl is None:
        return

    # Scale column widths
    tbl_grid = tbl.find('{%s}tblGrid' % A)
    if tbl_grid is not None:
        for grid_col in tbl_grid.findall('{%s}gridCol' % A):
            w = int(grid_col.get('w', 0))
            grid_col.set('w', str(round(w * sx)))

    # Scale row heights and cell text
    for tr in tbl.findall('{%s}tr' % A):
        h = int(tr.get('h', 0))
        tr.set('h', str(round(h * sy)))

        # Scale text in each cell
        text_scale = min(sx, sy)
        if text_scale < 1.0:
            for tc in tr.findall('{%s}tc' % A):
                _scale_text_in_unit(tc, text_scale)


# ── Child rescaling ──

def _rescale_children(group_el, old_ch_x, old_ch_y, old_ch_cx, old_ch_cy,
                      new_ch_x, new_ch_y, new_ch_cx, new_ch_cy):
    """Rescale all child shape positions/sizes when changing the group's child coordinate space.

    Maps each child from (old_ch_x, old_ch_y, old_ch_cx, old_ch_cy) to
    (new_ch_x, new_ch_y, new_ch_cx, new_ch_cy) proportionally.
    Handles sp, cxnSp, pic, and grpSp children recursively.
    """
    if old_ch_cx == 0 or old_ch_cy == 0:
        return

    sx = new_ch_cx / old_ch_cx
    sy = new_ch_cy / old_ch_cy

    def _remap(old_x, old_y):
        return (round(new_ch_x + (old_x - old_ch_x) * sx),
                round(new_ch_y + (old_y - old_ch_y) * sy))

    def _rescale_sp(child):
        """Rescale a shape (sp, cxnSp, pic) child."""
        for pr_tag in ['spPr', 'cxnSpPr', 'picPr']:
            sp_pr = child.find('{%s}%s' % (NS['p'], pr_tag))
            if sp_pr is not None:
                break
        else:
            return
        child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if child_xfrm is None:
            return
        child_off = child_xfrm.find('{%s}off' % NS['a'])
        child_ext = child_xfrm.find('{%s}ext' % NS['a'])
        if child_off is not None:
            nx, ny = _remap(int(child_off.get('x', 0)), int(child_off.get('y', 0)))
            child_off.set('x', str(nx))
            child_off.set('y', str(ny))
        if child_ext is not None:
            old_cx = int(child_ext.get('cx', 0))
            old_cy = int(child_ext.get('cy', 0))
            new_cx = round(old_cx * sx)
            new_cy = round(old_cy * sy)
            child_ext.set('cx', str(new_cx))
            child_ext.set('cy', str(new_cy))

            # Phase 7B: Image aspect ratio preservation for pic elements
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag == 'pic' and old_cx > 0 and old_cy > 0:
                source_ar = old_cx / old_cy
                target_ar = new_cx / new_cy if new_cy > 0 else source_ar
                if abs(target_ar - source_ar) > 0.01:
                    if target_ar > source_ar:
                        # Target is wider: fit height, center horizontally
                        final_cx = round(new_cy * source_ar)
                        offset_x = (new_cx - final_cx) // 2
                        if child_off is not None:
                            child_off.set('x', str(int(child_off.get('x', 0)) + offset_x))
                        child_ext.set('cx', str(final_cx))
                    else:
                        # Target is taller: fit width, center vertically
                        final_cy = round(new_cx / source_ar)
                        offset_y = (new_cy - final_cy) // 2
                        if child_off is not None:
                            child_off.set('y', str(int(child_off.get('y', 0)) + offset_y))
                        child_ext.set('cy', str(final_cy))

            # Strategy C: Scale adj guides for preset geometry shapes.
            if old_cx > 0 and new_cx != old_cx:
                prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
                if prst_geom is not None:
                    av_lst = prst_geom.find('{%s}avLst' % NS['a'])
                    if av_lst is not None:
                        for gd in av_lst.findall('{%s}gd' % NS['a']):
                            fmla = gd.get('fmla', '')
                            if fmla.startswith('val '):
                                try:
                                    old_val = int(fmla.split()[1])
                                    new_val = round(old_val * (old_cx / new_cx))
                                    gd.set('fmla', f'val {new_val}')
                                except (ValueError, IndexError):
                                    pass

    def _rescale_grp(child):
        """Rescale a sub-group (grpSp) child adaptively.

        Large sub-groups (>40% of parent): structural, scale fully + recurse.
        Small sub-groups (<=40%): decorative, reposition only, preserve dimensions.
        """
        grp_xfrm = child.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        if grp_xfrm is None:
            return
        g_off = grp_xfrm.find('{%s}off' % NS['a'])
        g_ext = grp_xfrm.find('{%s}ext' % NS['a'])
        g_ch_off = grp_xfrm.find('{%s}chOff' % NS['a'])
        g_ch_ext = grp_xfrm.find('{%s}chExt' % NS['a'])

        if g_off is None or g_ext is None:
            return

        old_gx = int(g_off.get('x', 0))
        old_gy = int(g_off.get('y', 0))
        old_gcx = int(g_ext.get('cx', 0))
        old_gcy = int(g_ext.get('cy', 0))

        ratio_x = old_gcx / old_ch_cx if old_ch_cx > 0 else 0
        ratio_y = old_gcy / old_ch_cy if old_ch_cy > 0 else 0
        is_structural = (ratio_x > 0.4 or ratio_y > 0.4)

        if is_structural:
            new_gx, new_gy = _remap(old_gx, old_gy)
            new_gcx = round(old_gcx * sx)
            new_gcy = round(old_gcy * sy)

            g_off.set('x', str(new_gx))
            g_off.set('y', str(new_gy))
            g_ext.set('cx', str(new_gcx))
            g_ext.set('cy', str(new_gcy))

            if g_ch_off is not None and g_ch_ext is not None:
                old_sub_ch_x = int(g_ch_off.get('x', 0))
                old_sub_ch_y = int(g_ch_off.get('y', 0))
                old_sub_ch_cx = int(g_ch_ext.get('cx', 0))
                old_sub_ch_cy = int(g_ch_ext.get('cy', 0))

                new_sub_ch_x = new_gx
                new_sub_ch_y = new_gy
                new_sub_ch_cx = new_gcx
                new_sub_ch_cy = new_gcy
                g_ch_off.set('x', str(new_sub_ch_x))
                g_ch_off.set('y', str(new_sub_ch_y))
                g_ch_ext.set('cx', str(new_sub_ch_cx))
                g_ch_ext.set('cy', str(new_sub_ch_cy))

                _rescale_children(child,
                                  old_sub_ch_x, old_sub_ch_y, old_sub_ch_cx, old_sub_ch_cy,
                                  new_sub_ch_x, new_sub_ch_y, new_sub_ch_cx, new_sub_ch_cy)
        else:
            new_gx, new_gy = _remap(old_gx, old_gy)
            g_off.set('x', str(new_gx))
            g_off.set('y', str(new_gy))

    # Process all direct children
    for child in list(group_el):
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('sp', 'cxnSp', 'pic'):
            _rescale_sp(child)
        elif tag == 'grpSp':
            _rescale_grp(child)
        elif tag == 'graphicFrame':
            # Phase 4: Scale graphicFrame (table/SmartArt/chart) position + size
            _p_xfrm = child.find('{%s}xfrm' % NS['p'])
            if _p_xfrm is not None:
                _gf_off = _p_xfrm.find('{%s}off' % NS['a'])
                _gf_ext = _p_xfrm.find('{%s}ext' % NS['a'])
                if _gf_off is not None:
                    nx, ny = _remap(int(_gf_off.get('x', 0)), int(_gf_off.get('y', 0)))
                    _gf_off.set('x', str(nx))
                    _gf_off.set('y', str(ny))
                if _gf_ext is not None:
                    _old_gcx = int(_gf_ext.get('cx', 0))
                    _old_gcy = int(_gf_ext.get('cy', 0))
                    _gf_ext.set('cx', str(round(_old_gcx * sx)))
                    _gf_ext.set('cy', str(round(_old_gcy * sy)))
                # Scale table internals if present
                _scale_table(child, sx, sy)


# ── Vertex transform helpers ──

def _adjust_caps_to_next_stage(unit_el, next_group_cx, center_x,
                               cap_transition_ratio):
    """Adjust cap children within a stage to match the next stage's width.

    Uses two-signal classification to distinguish genuine caps (transition
    strips between stages) from structural co-equal shapes (e.g., 3D faces,
    layered panels):

    1. **Width gap**: The largest relative width drop between adjacent unique
       child widths must exceed 30%.  Without a clear gap all shapes are
       co-equal structural members and nothing is adjusted.

    2. **Height filter**: Among shapes below the width gap, only those that
       are *short* relative to the stage height (< 50%) are treated as caps.
       Tall narrow shapes (e.g., 3D side faces) are structural, not caps.

    Together these signals handle:
    - 3D composites (front face + tall side faces): similar or gapped widths
      but sides are tall → preserved
    - Body + transition strips: clear width gap AND short → adjusted
    - All-similar widths: no gap → nothing adjusted
    """
    cap_cx = round(next_group_cx * cap_transition_ratio)
    cap_x = round(center_x - cap_cx / 2.0)

    A = NS['a']
    shapes_info = []  # (cx, cy, off_el, ext_el)
    for child in unit_el.findall('{%s}sp' % NS['p']):
        sp_pr = child.find('{%s}spPr' % NS['p'])
        if sp_pr is None:
            continue
        child_xfrm = sp_pr.find('{%s}xfrm' % A)
        if child_xfrm is None:
            continue
        child_off = child_xfrm.find('{%s}off' % A)
        child_ext = child_xfrm.find('{%s}ext' % A)
        if child_off is None or child_ext is None:
            continue
        c_cx = int(child_ext.get('cx', 0))
        c_cy = int(child_ext.get('cy', 0))
        shapes_info.append((c_cx, c_cy, child_off, child_ext))

    if len(shapes_info) < 2:
        return

    # ── Signal 1: Width-gap clustering ──
    widths_sorted = sorted(set(s[0] for s in shapes_info), reverse=True)
    if len(widths_sorted) < 2:
        return  # all same width, nothing to adjust

    max_gap = 0.0
    cap_threshold = 0  # widths <= this are cap candidates
    for i in range(len(widths_sorted) - 1):
        if widths_sorted[i] > 0:
            gap = 1.0 - widths_sorted[i + 1] / widths_sorted[i]
            if gap > max_gap:
                max_gap = gap
                cap_threshold = widths_sorted[i + 1]

    if max_gap < 0.30:
        return  # no clear width break → all structural

    # ── Signal 2: Height filter ──
    # Determine stage height from the unit's own extent
    stage_cy = 0
    grp_xfrm = _find_xfrm(unit_el, 'grpSp')
    if grp_xfrm is not None:
        stage_ext = grp_xfrm.find('{%s}ext' % A)
        if stage_ext is not None:
            stage_cy = int(stage_ext.get('cy', 0))
    if stage_cy == 0:
        # Fallback: max child height
        stage_cy = max(s[1] for s in shapes_info) or 1

    for c_cx, c_cy, child_off, child_ext in shapes_info:
        if c_cx > cap_threshold:
            continue  # above the gap → structural body
        # Below the width gap — but is it a thin cap or a tall structural face?
        h_ratio = c_cy / stage_cy if stage_cy > 0 else 1.0
        if h_ratio > 0.50:
            continue  # tall shape → structural (3D face, side panel), not a cap
        # Short AND narrow → genuine transition cap
        child_off.set('x', str(cap_x))
        child_ext.set('cx', str(cap_cx))


def _adjust_sp_taper(sp_el, desired_bottom_cx):
    """Adjust freeform path vertices on an sp element for shell taper."""
    sp_pr = sp_el.find('{%s}spPr' % NS['p'])
    if sp_pr is None:
        return
    child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
    if child_xfrm is None:
        return
    child_ext = child_xfrm.find('{%s}ext' % NS['a'])
    if child_ext is None:
        return
    ext_cx = int(child_ext.get('cx', 0))
    if ext_cx <= 0:
        return

    cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
    if cust_geom is None:
        return

    for path_el in cust_geom.findall('.//{%s}path' % NS['a']):
        pw = int(path_el.get('w', 0))
        ph = int(path_el.get('h', 0))
        if pw == 0 or ph == 0:
            continue

        all_pts = []
        for cmd in path_el:
            for pt in cmd.findall('{%s}pt' % NS['a']):
                all_pts.append((int(pt.get('x', 0)), int(pt.get('y', 0)), pt))

        if not all_pts:
            continue

        bottom_pts = [(px, py) for px, py, _ in all_pts if py > ph * 0.85]
        top_pts = [(px, py) for px, py, _ in all_pts if py < ph * 0.15]

        if not bottom_pts or not top_pts:
            continue

        top_width = max(p[0] for p in top_pts) - min(p[0] for p in top_pts)
        baked_bottom_width = max(p[0] for p in bottom_pts) - min(p[0] for p in bottom_pts)

        if top_width == 0 or baked_bottom_width == 0:
            continue

        desired_bottom_path_width = round(pw * desired_bottom_cx / ext_cx)
        if desired_bottom_path_width == baked_bottom_width:
            continue

        path_center_x = pw / 2.0
        for px, py, pt_el in all_pts:
            y_frac = py / ph
            current_half_w = path_center_x * (1 - y_frac) + (baked_bottom_width / 2.0) * y_frac
            desired_half_w = path_center_x * (1 - y_frac) + (desired_bottom_path_width / 2.0) * y_frac
            if current_half_w == 0:
                continue
            dx = px - path_center_x
            new_dx = dx * (desired_half_w / current_half_w)
            new_px = round(path_center_x + new_dx)
            new_px = max(0, min(pw, new_px))
            pt_el.set('x', str(new_px))


def _adjust_shell_taper(unit_el, ext_cx, desired_bottom_cx, cap_width_threshold):
    """Adjust freeform path vertices in shell shapes so bottom matches next stage width."""
    if ext_cx <= 0:
        return

    for child in unit_el.findall('{%s}sp' % NS['p']):
        sp_pr = child.find('{%s}spPr' % NS['p'])
        if sp_pr is None:
            continue
        child_xfrm = sp_pr.find('{%s}xfrm' % NS['a'])
        if child_xfrm is None:
            continue
        child_ext = child_xfrm.find('{%s}ext' % NS['a'])
        if child_ext is None:
            continue

        c_cx = int(child_ext.get('cx', 0))
        if c_cx < ext_cx * cap_width_threshold:
            continue

        cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
        if cust_geom is None:
            continue

        for path_el in cust_geom.findall('.//{%s}path' % NS['a']):
            pw = int(path_el.get('w', 0))
            ph = int(path_el.get('h', 0))
            if pw == 0 or ph == 0:
                continue

            all_pts = []
            for cmd in path_el:
                for pt in cmd.findall('{%s}pt' % NS['a']):
                    all_pts.append((int(pt.get('x', 0)), int(pt.get('y', 0)), pt))

            if not all_pts:
                continue

            bottom_pts = [(px, py) for px, py, _ in all_pts if py > ph * 0.85]
            top_pts = [(px, py) for px, py, _ in all_pts if py < ph * 0.15]

            if not bottom_pts or not top_pts:
                continue

            top_width = max(p[0] for p in top_pts) - min(p[0] for p in top_pts)
            baked_bottom_width = max(p[0] for p in bottom_pts) - min(p[0] for p in bottom_pts)

            if top_width == 0 or baked_bottom_width == 0:
                continue

            desired_bottom_path_width = round(pw * desired_bottom_cx / ext_cx)
            if desired_bottom_path_width == baked_bottom_width:
                continue

            path_center_x = pw / 2.0
            for px, py, pt_el in all_pts:
                y_frac = py / ph
                current_half_w = path_center_x * (1 - y_frac) + (baked_bottom_width / 2.0) * y_frac
                desired_half_w = path_center_x * (1 - y_frac) + (desired_bottom_path_width / 2.0) * y_frac
                if current_half_w == 0:
                    continue
                dx = px - path_center_x
                new_dx = dx * (desired_half_w / current_half_w)
                new_px = round(path_center_x + new_dx)
                new_px = max(0, min(pw, new_px))
                pt_el.set('x', str(new_px))


def _apply_frame_path_transform(unit_el, frame: 'PlacedFrame',
                                src_frame: Optional['PlacedFrame'] = None):
    """Solution2 §shape-path: Transform custGeom vertices through frame basis vectors.

    Universal path regeneration: for any rotated/scaled element, remap all
    custGeom vertices from source local space to target local space using:
      P_new = R_relative * P_local  (in path-normalized coordinates)

    Where R_relative = inverse(src_basis) * tgt_basis.

    This handles non-radial rotated shapes (angled timelines, slanted funnels,
    rotated grid cards) where polar remapping is inappropriate.

    For radial templates, the existing polar vertex transform is preferred
    since it handles angular sweep redistribution. This function covers
    all other layout families.
    """
    A = NS['a']

    # If no rotation difference, nothing to transform
    if frame is None:
        return
    if src_frame is None:
        src_frame = PlacedFrame(anchor_x=0, anchor_y=0)

    # Compute relative rotation between source and target frames
    src_bx, src_by = src_frame.basis_x, src_frame.basis_y
    tgt_bx, tgt_by = frame.basis_x, frame.basis_y

    # If basis vectors are identical (or both upright), skip
    if (abs(src_bx[0] - tgt_bx[0]) < 1e-9 and abs(src_bx[1] - tgt_bx[1]) < 1e-9 and
            abs(src_by[0] - tgt_by[0]) < 1e-9 and abs(src_by[1] - tgt_by[1]) < 1e-9):
        return

    # Relative transform matrix: maps source-local to target-local
    # inv(src_basis) * tgt_basis, but since both are orthonormal rotations
    # in path-space we compute the rotation delta.
    # src_basis = [[bx0, by0], [bx1, by1]]
    # For orthonormal: inv = transpose
    # R_rel = src_T * tgt
    r00 = src_bx[0] * tgt_bx[0] + src_bx[1] * tgt_bx[1]
    r01 = src_bx[0] * tgt_by[0] + src_bx[1] * tgt_by[1]
    r10 = src_by[0] * tgt_bx[0] + src_by[1] * tgt_bx[1]
    r11 = src_by[0] * tgt_by[0] + src_by[1] * tgt_by[1]

    # If relative transform is identity, skip
    if (abs(r00 - 1.0) < 1e-9 and abs(r01) < 1e-9 and
            abs(r10) < 1e-9 and abs(r11 - 1.0) < 1e-9):
        return

    # Transform all custGeom path vertices in all sp children
    for sp_el in unit_el.iter():
        tag = sp_el.tag.split('}')[-1] if '}' in sp_el.tag else sp_el.tag
        if tag != 'sp':
            continue
        for ns_prefix in (NS['p'], NS['a']):
            sp_pr = sp_el.find('{%s}spPr' % ns_prefix)
            if sp_pr is not None:
                break
        else:
            continue
        cust_geom = sp_pr.find('{%s}custGeom' % A)
        if cust_geom is None:
            continue

        for path_el in cust_geom.findall('.//{%s}path' % A):
            pw = int(path_el.get('w', 0))
            ph = int(path_el.get('h', 0))
            if pw <= 0 or ph <= 0:
                continue

            # Center of path space for rotation pivot
            cx_p, cy_p = pw / 2.0, ph / 2.0

            for cmd in path_el:
                for pt in cmd.findall('{%s}pt' % A):
                    ox = int(pt.get('x', 0))
                    oy = int(pt.get('y', 0))
                    # Translate to centered coordinates
                    dx = ox - cx_p
                    dy = oy - cy_p
                    # Apply relative rotation
                    nx = r00 * dx + r01 * dy + cx_p
                    ny = r10 * dx + r11 * dy + cy_p
                    pt.set('x', str(round(max(0, min(pw, nx)))))
                    pt.set('y', str(round(max(0, min(ph, ny)))))


def _apply_text_rotation_policy(el, body_rotation_deg: float, text_mode: str):
    """Apply text readability correction per solution2.docx.

    Three modes:
      follow_body — text rotates with body (no correction)
      upright_flip — text follows body unless upside-down, then flip 180°
      always_upright — text stays screen-aligned regardless of body rotation

    Implementation uses OOXML bodyPr/@rot attribute (in 60000ths of a degree).
    Positive values rotate CCW in OOXML.
    """
    A = NS['a']
    if text_mode == "follow_body":
        return  # No correction needed

    r = body_rotation_deg % 360

    if text_mode == "always_upright":
        # Counter-rotate text by the body rotation to keep it upright
        text_rot = -body_rotation_deg
    elif text_mode == "upright_flip":
        # Only counter-rotate if text would be upside-down
        if 90 < r < 270:
            text_rot = -body_rotation_deg + 180
        else:
            return  # Text is roughly upright already
    else:
        return

    # Apply to all txBody elements within the element.
    # txBody may be in p: (presentationml) or a: (drawingml) namespace depending
    # on whether the shape is top-level or nested within a group.
    rot_val = str(round(text_rot * 60000))  # OOXML uses 60000ths of degree
    P = NS['p']
    for tx_body in list(el.iter('{%s}txBody' % A)) + list(el.iter('{%s}txBody' % P)):
        body_pr = tx_body.find('{%s}bodyPr' % A)
        if body_pr is not None:
            body_pr.set('rot', rot_val)


def _recompute_group_bounds_identity(grp_el):
    """Recompute group bounds as an identity wrapper (off == chOff, ext == chExt).

    After the polar transform, children are in the descriptor's coordinate space.
    The group must pass these positions through unchanged — any off/chOff mismatch
    adds an unwanted translation that shifts vertices away from the visual center.
    """
    from layout_descriptor import _scan_child_bounds
    A = NS['a']
    P = NS['p']

    xfrm = grp_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
    if xfrm is None:
        return

    off_el = xfrm.find('{%s}off' % A)
    ext_el = xfrm.find('{%s}ext' % A)
    chOff_el = xfrm.find('{%s}chOff' % A)
    chExt_el = xfrm.find('{%s}chExt' % A)
    if not all(e is not None for e in [off_el, ext_el, chOff_el, chExt_el]):
        return

    cb = _scan_child_bounds(grp_el)
    if cb is None:
        return
    cb_x, cb_y, cb_cx, cb_cy = cb

    # Identity wrapper: off == chOff, ext == chExt
    off_el.set('x', str(cb_x))
    off_el.set('y', str(cb_y))
    ext_el.set('cx', str(max(1, cb_cx)))
    ext_el.set('cy', str(max(1, cb_cy)))
    chOff_el.set('x', str(cb_x))
    chOff_el.set('y', str(cb_y))
    chExt_el.set('cx', str(max(1, cb_cx)))
    chExt_el.set('cy', str(max(1, cb_cy)))


def _apply_polar_vertex_transform(built_units, placements, desc, verbose=False):
    """Transform custGeom vertices using polar coordinate remapping.

    Shape-agnostic: works for ANY custGeom by remapping source vertices from
    source angle/sweep to target angle/sweep. Radii are preserved exactly.
    """
    from radial_engine import _transform_path_radial
    from layout_descriptor import _recompute_group_bounds, _scan_child_bounds

    A = NS['a']
    P = NS['p']

    cg = desc.canonical_geometry
    ts_fields = cg.get("type_specific", {})
    vc = cg.get("visual_center", {})
    center_x = vc.get("x", 0)
    center_y = vc.get("y", 0)

    source_angles = ts_fields.get("cycle_stage_angles", [])
    source_count = len(source_angles) if source_angles else len(desc.units)
    target_count = len(placements)
    gap_angle = ts_fields.get("cycle_gap_angle", 0)

    total_gap_src = gap_angle * source_count
    if total_gap_src >= 360:
        total_gap_src = 0
    source_sweep = (360.0 - total_gap_src) / source_count if source_count > 0 else 90.0

    total_gap_tgt = gap_angle * target_count
    if total_gap_tgt >= 360:
        # Too many stages for the gap angle — reduce gap proportionally
        gap_angle_tgt = max(0, (360.0 * 0.8) / target_count)  # keep 80% for shapes
        total_gap_tgt = gap_angle_tgt * target_count
        if verbose:
            print(f"  Warning: gap_angle×N={gap_angle}×{target_count}≥360°, "
                  f"reduced gap to {gap_angle_tgt:.1f}°")
    target_sweep = (360.0 - total_gap_tgt) / target_count if target_count > 0 else 90.0

    angular_scale = target_sweep / source_sweep if abs(source_sweep) > 1e-10 else 1.0

    # Upright shapes are discrete objects (petals, circles) — they should be
    # ROTATED to their new position but NOT stretched angularly.  Angular
    # scaling is only correct for arc-segment shapes (tangential orientation)
    # that fill their angular span.
    orientation = ts_fields.get("orientation_mode", "radial_outward")
    if orientation == "upright":
        # Validate: true upright = identical custGeom across units (orientation
        # via flipH/flipV).  If custGeom paths DIFFER, each encodes its own
        # radial direction → needs polar vertex transform, not xfrm rotation.
        _cust_sigs = set()
        for _uel in built_units:
            _cg_pl = _uel.find('.//{%s}custGeom/{%s}pathLst' % (A, A))
            if _cg_pl is not None:
                # Full path command signature: command types + point counts
                # + first/last point coords for collision resistance
                _sig_parts = []
                for _path_el in _cg_pl.findall('{%s}path' % A):
                    for _cmd in _path_el:
                        _cmd_tag = _cmd.tag.split('}')[-1] if '}' in _cmd.tag else _cmd.tag
                        _cmd_pts = _cmd.findall('{%s}pt' % A)
                        _n = len(_cmd_pts)
                        _coords = ''
                        if _cmd_pts:
                            _coords = _cmd_pts[0].get('x','') + ',' + _cmd_pts[0].get('y','')
                            if _n > 1:
                                _coords += ';' + _cmd_pts[-1].get('x','') + ',' + _cmd_pts[-1].get('y','')
                        _sig_parts.append(f'{_cmd_tag}:{_n}:{_coords}')
                _cust_sigs.add('|'.join(_sig_parts))
        if len(_cust_sigs) > 1:
            # Different custGeom per unit — vertices encode direction.
            # Use polar vertex transform (rotation only, no stretch) since
            # each shape's geometry already encodes its angular span.
            orientation = "radial_outward"
            angular_scale = 1.0
            if verbose:
                print(f"  Upright override → radial_outward "
                      f"({len(_cust_sigs)} distinct custGeom signatures)")
        else:
            angular_scale = 1.0

    if verbose:
        print(f"\n  POLAR VERTEX TRANSFORM: {target_count} stages, "
              f"source_sweep={source_sweep:.1f} deg, target_sweep={target_sweep:.1f} deg, "
              f"angular_scale={angular_scale:.3f}, orientation={orientation}, "
              f"center=({center_x}, {center_y})")

    new_built = []
    for i, unit_el in enumerate(built_units):
        p = placements[i]
        target_angle_deg = p.angle_deg if p.angle_deg is not None else 0
        clone_idx = p.clone_source if p.clone_source is not None else (i % source_count)

        # Source center angle
        if source_angles and clone_idx < len(source_angles):
            source_angle_deg = source_angles[clone_idx]
        else:
            source_angle_deg = target_angle_deg

        source_angle_rad = math.radians(source_angle_deg)
        target_angle_rad = math.radians(target_angle_deg)
        rotation_rad = target_angle_rad - source_angle_rad

        # Determine if this is a group (grpSp) or bare shape (sp)
        grp_xfrm = unit_el.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
        sp_xfrm = unit_el.find('{%s}spPr/{%s}xfrm' % (P, A)) if grp_xfrm is None else None
        is_bare_sp = grp_xfrm is None and sp_xfrm is not None

        if grp_xfrm is None and sp_xfrm is None:
            new_built.append(unit_el)
            continue

        # ── Bare sp element (e.g. freeform custGeom) ──
        # Transform the shape's custGeom vertices directly, no children to process.
        if is_bare_sp:
            sp_off = sp_xfrm.find('{%s}off' % A)
            sp_ext = sp_xfrm.find('{%s}ext' % A)
            if sp_off is None or sp_ext is None:
                new_built.append(unit_el)
                continue

            has_cust = unit_el.find('.//{%s}custGeom' % A) is not None
            if has_cust and orientation == "upright":
                # Upright petals use flip/rotation for orientation, not
                # vertex remapping.  Place at solver position and set xfrm
                # rotation to point the petal toward the visual center.
                sp_off.set('x', str(p.x))
                sp_off.set('y', str(p.y))
                sp_ext.set('cx', str(p.cx))
                sp_ext.set('cy', str(p.cy))

                # Compute rotation: direction-to-center minus the
                # "natural" direction of the no-flip source shape (unit 0).
                petal_cx = p.x + p.cx / 2.0
                petal_cy = p.y + p.cy / 2.0
                tgt_dir = math.atan2(center_y - petal_cy, center_x - petal_cx)
                # Natural direction = unit 0 center → visual center
                u0 = desc.units[0]
                u0_cx = u0.x + u0.cx / 2.0
                u0_cy = u0.y + u0.cy / 2.0
                natural_dir = math.atan2(center_y - u0_cy, center_x - u0_cx)
                rot_deg = math.degrees(tgt_dir - natural_dir)
                # Set rotation (in 60000ths of a degree) and clear flips
                rot_emu = round(rot_deg * 60000)
                sp_xfrm.set('rot', str(rot_emu))
                sp_xfrm.attrib.pop('flipH', None)
                sp_xfrm.attrib.pop('flipV', None)

                if verbose:
                    print(f"    Stage {i}: bare sp upright rotation={rot_deg:.1f} deg")

            elif has_cust:
                # Non-upright: transform custGeom vertices via polar remapping
                if clone_idx < len(desc.units):
                    src = desc.units[clone_idx]
                    sp_off.set('x', str(src.x))
                    sp_off.set('y', str(src.y))
                    sp_ext.set('cx', str(src.cx))
                    sp_ext.set('cy', str(src.cy))

                result = _transform_path_radial(
                    unit_el, center_x, center_y,
                    source_angle_rad, angular_scale, rotation_rad)
                if verbose:
                    rotation_deg = math.degrees(rotation_rad)
                    print(f"    Stage {i}: bare sp polar transform, "
                          f"rotation_deg={rotation_deg:.1f}, "
                          f"angular_scale={angular_scale:.3f}, "
                          f"result={'ok' if result else 'skip'}")
            else:
                # No custGeom — just rotate the position around center
                sx = int(sp_off.get('x', 0))
                sy = int(sp_off.get('y', 0))
                scx = int(sp_ext.get('cx', 1))
                scy = int(sp_ext.get('cy', 1))
                old_cx = sx + scx / 2.0
                old_cy = sy + scy / 2.0
                dx = old_cx - center_x
                dy = old_cy - center_y
                r_dist = math.hypot(dx, dy)
                theta = math.atan2(dy, dx) + rotation_rad
                new_cx = center_x + r_dist * math.cos(theta)
                new_cy = center_y + r_dist * math.sin(theta)
                sp_off.set('x', str(round(new_cx - scx / 2)))
                sp_off.set('y', str(round(new_cy - scy / 2)))

            new_built.append(unit_el)
            continue

        # ── Group (grpSp) element — process children ──
        grp_off = grp_xfrm.find('{%s}off' % A)
        grp_ext = grp_xfrm.find('{%s}ext' % A)
        grp_chOff = grp_xfrm.find('{%s}chOff' % A)
        grp_chExt = grp_xfrm.find('{%s}chExt' % A)
        if grp_off is None or grp_ext is None:
            new_built.append(unit_el)
            continue

        # Source slide position from the ORIGINAL source unit
        if clone_idx < len(desc.units):
            src = desc.units[clone_idx]
            src_off_x, src_off_y = src.x, src.y
            src_ext_cx, src_ext_cy = src.cx, src.cy
        else:
            src_off_x = int(grp_off.get('x', 0))
            src_off_y = int(grp_off.get('y', 0))
            src_ext_cx = int(grp_ext.get('cx', 1))
            src_ext_cy = int(grp_ext.get('cy', 1))

        cox = int(grp_chOff.get('x', 0)) if grp_chOff is not None else src_off_x
        coy = int(grp_chOff.get('y', 0)) if grp_chOff is not None else src_off_y
        ccx = int(grp_chExt.get('cx', 1)) if grp_chExt is not None else src_ext_cx
        ccy = int(grp_chExt.get('cy', 1)) if grp_chExt is not None else src_ext_cy

        scale_x = src_ext_cx / ccx if ccx else 1.0
        scale_y = src_ext_cy / ccy if ccy else 1.0

        # Two-pass child processing
        child_infos = []
        for child in list(unit_el):
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag not in ('sp', 'grpSp', 'pic', 'cxnSp'):
                continue

            ch_xfrm = None
            for xp in ('{%s}spPr/{%s}xfrm' % (P, A),
                       '{%s}grpSpPr/{%s}xfrm' % (P, A)):
                ch_xfrm = child.find(xp)
                if ch_xfrm is not None:
                    break
            if ch_xfrm is None:
                continue

            ch_off = ch_xfrm.find('{%s}off' % A)
            ch_ext = ch_xfrm.find('{%s}ext' % A)
            if ch_off is None or ch_ext is None:
                continue

            child_x = int(ch_off.get('x'))
            child_y = int(ch_off.get('y'))
            child_cx = int(ch_ext.get('cx'))
            child_cy = int(ch_ext.get('cy'))

            slide_x = round(src_off_x + (child_x - cox) * scale_x)
            slide_y = round(src_off_y + (child_y - coy) * scale_y)
            slide_cx = max(1, round(child_cx * scale_x))
            slide_cy = max(1, round(child_cy * scale_y))

            has_cust = child.find('.//{%s}custGeom' % A) is not None
            child_infos.append((child, ch_xfrm, ch_off, ch_ext,
                                slide_x, slide_y, slide_cx, slide_cy, has_cust))

        # Pass 1: Transform custGeom (anchor) shapes
        anchor_old_center = None
        anchor_new_center = None
        for (child, ch_xfrm, ch_off, ch_ext,
             slide_x, slide_y, slide_cx, slide_cy, has_cust) in child_infos:
            if not has_cust:
                continue

            anchor_old_center = (slide_x + slide_cx / 2.0,
                                 slide_y + slide_cy / 2.0)

            ch_off.set('x', str(slide_x))
            ch_off.set('y', str(slide_y))
            ch_ext.set('cx', str(slide_cx))
            ch_ext.set('cy', str(slide_cy))

            result = _transform_path_radial(
                child, center_x, center_y,
                source_angle_rad, angular_scale, rotation_rad)

            if result:
                new_x, new_y, new_cx, new_cy = result
                anchor_new_center = (new_x + new_cx / 2.0,
                                     new_y + new_cy / 2.0)
            else:
                anchor_new_center = anchor_old_center

        # Pass 2: Reposition non-custGeom children to follow the arc.
        rotation_deg = math.degrees(rotation_rad)
        cos_r = math.cos(rotation_rad)
        sin_r = math.sin(rotation_rad)

        if verbose:
            print(f"    Stage {i}: rotation_deg={rotation_deg:.1f}, "
                  f"child_count={len(child_infos)}, "
                  f"non_cust={sum(1 for c in child_infos if not c[8])}")

        for (child, ch_xfrm, ch_off, ch_ext,
             slide_x, slide_y, slide_cx, slide_cy, has_cust) in child_infos:
            if has_cust:
                continue

            # Compute new center position by rotating around anchor
            if anchor_old_center and anchor_new_center:
                dx = slide_x + slide_cx / 2.0 - anchor_old_center[0]
                dy = slide_y + slide_cy / 2.0 - anchor_old_center[1]
                new_dx = dx * cos_r - dy * sin_r
                new_dy = dx * sin_r + dy * cos_r
                new_cx_center = anchor_new_center[0] + new_dx
                new_cy_center = anchor_new_center[1] + new_dy
            else:
                child_cx_center = slide_x + slide_cx / 2.0
                child_cy_center = slide_y + slide_cy / 2.0
                dx = child_cx_center - center_x
                dy = child_cy_center - center_y
                r_dist = math.hypot(dx, dy)
                theta = math.atan2(dy, dx)
                theta_new = theta + rotation_rad
                new_cx_center = center_x + r_dist * math.cos(theta_new)
                new_cy_center = center_y + r_dist * math.sin(theta_new)

            # Update position only — preserve source rotation as-is
            ch_off.set('x', str(round(new_cx_center - slide_cx / 2)))
            ch_off.set('y', str(round(new_cy_center - slide_cy / 2)))
            ch_ext.set('cx', str(slide_cx))
            ch_ext.set('cy', str(slide_cy))

            ch_chOff = ch_xfrm.find('{%s}chOff' % A)
            if ch_chOff is not None:
                ch_chOff.set('x', ch_off.get('x'))
                ch_chOff.set('y', ch_off.get('y'))
            ch_chExt = ch_xfrm.find('{%s}chExt' % A)
            if ch_chExt is not None:
                ch_chExt.set('cx', str(slide_cx))
                ch_chExt.set('cy', str(slide_cy))

        _recompute_group_bounds_identity(unit_el)
        new_built.append(unit_el)

    if verbose:
        print(f"  Transformed {len(new_built)} stages via polar vertex remapping")
        # Debug: verify rot attributes survived
        for bi, bu in enumerate(new_built):
            for bc in bu:
                btag = bc.tag.split('}')[-1] if '}' in bc.tag else bc.tag
                if btag not in ('sp', 'grpSp', 'pic'):
                    continue
                for bxp in ('{%s}spPr/{%s}xfrm' % (P, A), '{%s}grpSpPr/{%s}xfrm' % (P, A)):
                    bxfrm = bc.find(bxp)
                    if bxfrm is not None:
                        break
                if bxfrm is not None:
                    brot = bxfrm.get('rot', '0')
                    if brot != '0':
                        bname = ''
                        for bnv in bc.iter():
                            if bnv.tag.endswith('}cNvPr'):
                                bname = bnv.get('name', '')
                                break
                        print(f"    [DEBUG] Stage {bi} child {bname}: rot={brot} ({round(int(brot)/60000,1)}°)")

    return new_built


# ── Vertex transform dispatch (field-driven) ──

def _apply_vertex_transforms(built_units, placements, desc, new_parent, verbose=False):
    """Apply vertex transforms based on descriptor fields. No type-name checks."""
    is_radial = (desc.axis == "radial"
                 and any(p.angle_deg is not None for p in placements))
    has_taper = bool(desc.envelope_curve) and desc.cap_transition_ratio != 1.0

    if is_radial:
        has_custom = _units_have_custgeom(built_units)
        if not has_custom:
            cg = desc.canonical_geometry or {}
            geom_src = cg.get("type_specific", {}).get(
                "geometry_source", cg.get("geometry_source", ""))
            has_custom = "custom" in str(geom_src).lower()
        if has_custom:
            built_units = _apply_polar_vertex_transform(
                built_units, placements, desc, verbose)

    if has_taper and not is_radial and len(placements) >= 2:
        _apply_taper(built_units, placements, desc, new_parent, verbose)

    # Solution2 §shape-path: Frame-based path transform for non-radial rotated shapes
    # Applies basis-vector rotation to custGeom vertices for any layout family
    # where the target frame has rotation (angled timelines, slanted funnels, etc.)
    if not is_radial:
        for i, unit_el in enumerate(built_units):
            if i >= len(placements):
                break
            p = placements[i]
            if p.frame and abs(p.frame.rotation_deg) > 0.1:
                # Build source frame from canonical unit if available
                src_frame = None
                if hasattr(desc, '_canonical_units') and i < len(desc._canonical_units):
                    cu = desc._canonical_units[i]
                    src_frame = PlacedFrame(
                        anchor_x=0, anchor_y=0,
                        basis_x=(cu.u_x, cu.u_y),
                        basis_y=(cu.v_x, cu.v_y),
                    )
                _apply_frame_path_transform(unit_el, p.frame, src_frame)
                if verbose:
                    print(f"  Frame path transform: stage {i}, "
                          f"rotation={p.frame.rotation_deg:.1f}°")

    return built_units


def _units_have_custgeom(built_units):
    """Check if any built unit contains custGeom elements.

    C11 Fix: Check ALL units, not just the first — mixed-geometry templates
    may have custGeom only in later units.
    """
    A = NS['a']
    for u in built_units:
        if u.find('.//{%s}custGeom' % A) is not None:
            return True
    return False


def _is_composite_band_unit(el):
    """Check if element is a synthetic _CompositeBand group.

    CompositeBand units contain multiple structural shapes forming one visual
    stage (e.g., 3D pyramid tier = front face + left side + right side).
    Their children are co-equal structural members, NOT body+cap pairs.
    """
    P = NS['p']
    cnv = el.find('{%s}nvGrpSpPr/{%s}cNvPr' % (P, P))
    return cnv is not None and cnv.get('name') == '_CompositeBand'


def _apply_taper(built_units, placements, desc, new_parent, verbose=False):
    """Apply shell taper and cap alignment to built units."""
    target_count = len(placements)
    # Derive center_x: prefer canonical visual_center, then x_fn, then first placement
    vc = desc.canonical_geometry.get("visual_center", {}) if desc.canonical_geometry else {}
    center_x = vc.get("x") or desc.x_fn.params.get("center_x",
        placements[0].x + placements[0].cx // 2)

    # Precompute next-stage targets
    next_targets = []
    for i in range(target_count):
        if i < target_count - 1:
            next_t = {"cx": placements[i + 1].cx, "x": placements[i + 1].x}
        else:
            last_cx = placements[i].cx
            if i >= 2:
                ratio = placements[i].cx / placements[i - 1].cx if placements[i - 1].cx > 0 else 1.0
                virtual_next_cx = round(last_cx * ratio)
            else:
                virtual_next_cx = desc.envelope_bottom_width if desc.envelope_bottom_width > 0 else last_cx
            next_t = {"cx": virtual_next_cx, "x": round(center_x - virtual_next_cx / 2.0)}
        next_targets.append(next_t)

    # Pass 1: Adjust shell tapers
    for i in range(target_count):
        if i == 0 and desc.has_lid:
            continue
        if i < len(built_units):
            if desc.unit_tag == "grpSp":
                _adjust_shell_taper(
                    built_units[i], placements[i].cx, next_targets[i]['cx'],
                    desc.cap_width_threshold,
                )
            else:
                _adjust_sp_taper(built_units[i], next_targets[i]['cx'])

    # Pass 2: Adjust cap widths (gap-based heuristic distinguishes real
    # caps from structural co-equal shapes automatically)
    if desc.unit_tag == "grpSp":
        for i in range(target_count):
            if i == 0 and desc.has_lid:
                continue
            if i < len(built_units):
                _adjust_caps_to_next_stage(
                    built_units[i], next_targets[i]['cx'], center_x,
                    desc.cap_transition_ratio,
                )

    if verbose:
        print(f"\n  Seam alignment (transition ratio={desc.cap_transition_ratio:.4f})")


# ── Sequential stage renaming ──

import re as _re

def _rename_stages_sequential(built_units):
    """Rename stage groups to sequential numbers (Stage 1, Stage 2, ...).

    When multiple target stages clone from the same source, they inherit
    the same cNvPr name (e.g., two "Step 3").  This pass assigns unique
    sequential names so every stage has a distinct identifier.
    """
    _STAGE_PAT = _re.compile(
        r'(Stage|Step|Phase|Level|Item|Event|Point|Card|Column|Row|Node)\s+\d+')

    for i, unit in enumerate(built_units):
        stage_num = i + 1
        for el in unit.iter():
            if el.tag.endswith('}cNvPr'):
                old_name = el.get('name', '')
                if _STAGE_PAT.search(old_name):
                    new_name = _STAGE_PAT.sub(
                        lambda m: f'{m.group(1)} {stage_num}', old_name)
                    el.set('name', new_name)
                break  # only rename the top-level cNvPr


# ── Z-order ──

def _determine_z_order(placements, desc):
    """Determine append order for z-ordering.

    If source had reverse spatial ordering (e.g. chevron), returns reversed.
    """
    n = len(placements)
    reverse_z = False
    if desc.unit_xml_order and len(desc.unit_xml_order) >= 2:
        reverse_z = desc.unit_xml_order[0] > desc.unit_xml_order[-1]

    if reverse_z:
        return list(range(n - 1, -1, -1))
    return list(range(n))


# ── Unit removal ──

def _remove_old_units(new_parent, source_units, desc):
    """Remove existing stage units from cloned parent (keep non-stage siblings).

    C3 Fix: When unit_tag is "grpSp", only remove grpSp elements that match
    source units by position — preserve non-stage sp siblings (spine lines,
    background bars, decorative elements).
    """
    # Build set of source unit positions for matching
    _src_positions = set()
    for su in source_units:
        xfrm = read_group_transform(su, desc.unit_tag)
        if xfrm:
            _src_positions.add((xfrm.off_x, xfrm.off_y, xfrm.ext_cx, xfrm.ext_cy))

    if desc.unit_tag == "grpSp":
        # Remove only grpSp elements that match source stage positions
        old_units = new_parent.findall('{%s}grpSp' % NS['p'])
        if len(old_units) == len(source_units):
            # Exact count match: remove all grpSp (they are all stages)
            for old in old_units:
                new_parent.remove(old)
        else:
            # Mixed grpSp content: match by position
            for old in old_units:
                xfrm = read_group_transform(old, "grpSp")
                if xfrm and (xfrm.off_x, xfrm.off_y, xfrm.ext_cx, xfrm.ext_cy) in _src_positions:
                    new_parent.remove(old)
        # Do NOT remove sp siblings — they may be spine lines, labels, decoratives
    else:
        all_sp = new_parent.findall('{%s}sp' % NS['p'])
        if len(all_sp) == len(source_units):
            for old in all_sp:
                new_parent.remove(old)
        else:
            for sp_el in all_sp:
                xfrm = read_group_transform(sp_el, "sp")
                if xfrm and (xfrm.off_x, xfrm.off_y, xfrm.ext_cx, xfrm.ext_cy) in _src_positions:
                    new_parent.remove(sp_el)


# ===========================================================================
# Layer 5a: Cross-Family Constraint Propagation (Phase 6)
# ===========================================================================

SLIDE_W = 12192000
SLIDE_H = 6858000


def compute_protected_regions(placements, padding_pct=0.02):
    """Phase 6A: Compute protected regions from primary family placements.

    Returns list of (x, y, cx, cy) bounding boxes with padding.
    """
    regions = []
    for p in placements:
        pad_x = round(p.cx * padding_pct)
        pad_y = round(p.cy * padding_pct)
        regions.append((
            p.x - pad_x,
            p.y - pad_y,
            p.cx + 2 * pad_x,
            p.cy + 2 * pad_y,
        ))
    return regions


def resolve_companion_conflicts(primary_bboxes, companion_placements, slide_w=SLIDE_W, slide_h=SLIDE_H):
    """Phase 6B: Resolve overlaps between companions and primary family.

    Iteratively pushes companions away from primary bboxes.
    Returns adjusted companion positions as list of (x, y, cx, cy).
    """

    def _overlaps(ax, ay, acx, acy, bx, by, bcx, bcy):
        return not (ax + acx <= bx or bx + bcx <= ax or
                    ay + acy <= by or by + bcy <= ay)

    def _overlap_area(ax, ay, acx, acy, bx, by, bcx, bcy):
        ox = max(0, min(ax + acx, bx + bcx) - max(ax, bx))
        oy = max(0, min(ay + acy, by + bcy) - max(ay, by))
        return ox * oy

    adjusted = list(companion_placements)  # [(x, y, cx, cy), ...]

    for _pass in range(3):
        changed = False
        for i, (cx, cy, ccx, ccy) in enumerate(adjusted):
            for px, py, pcx, pcy in primary_bboxes:
                if not _overlaps(cx, cy, ccx, ccy, px, py, pcx, pcy):
                    continue

                # Compute push direction: from primary center to companion center
                p_center_x = px + pcx // 2
                p_center_y = py + pcy // 2
                c_center_x = cx + ccx // 2
                c_center_y = cy + ccy // 2

                dx = c_center_x - p_center_x
                dy = c_center_y - p_center_y

                # Push along dominant axis
                if abs(dx) >= abs(dy):
                    if dx >= 0:
                        new_x = px + pcx
                    else:
                        new_x = px - ccx
                    new_y = cy
                else:
                    if dy >= 0:
                        new_y = py + pcy
                    else:
                        new_y = py - ccy
                    new_x = cx

                # Clamp to slide boundaries
                new_x = max(0, min(new_x, slide_w - ccx))
                new_y = max(0, min(new_y, slide_h - ccy))

                adjusted[i] = (new_x, new_y, ccx, ccy)
                changed = True

        if not changed:
            break

    # If still overlapping after 3 passes, scale down companions by 10% increments
    for i, (cx, cy, ccx, ccy) in enumerate(adjusted):
        for _ in range(5):  # max 5 shrink attempts (down to ~60%)
            has_overlap = any(
                _overlaps(cx, cy, ccx, ccy, px, py, pcx, pcy)
                for px, py, pcx, pcy in primary_bboxes
            )
            if not has_overlap:
                break
            ccx = round(ccx * 0.9)
            ccy = round(ccy * 0.9)
            adjusted[i] = (cx, cy, ccx, ccy)

    return adjusted


# ===========================================================================
# Layer 5b: Connector Remapping (Phase 2)
# ===========================================================================

# Standard OOXML connection sites for auto-shapes (8 sites)
# index → (nx, ny) normalized position on shape bounds
_STANDARD_CXN_SITES = {
    0: (0.5, 0.0),   # top center
    1: (1.0, 0.0),   # top right
    2: (1.0, 0.5),   # right center
    3: (1.0, 1.0),   # bottom right
    4: (0.5, 1.0),   # bottom center
    5: (0.0, 1.0),   # bottom left
    6: (0.0, 0.5),   # left center
    7: (0.0, 0.0),   # top left
}


def _build_shape_id_map(old_parent, new_parent, unit_tag="grpSp"):
    """Build mapping from old shape IDs to new shape IDs after cloning.

    C7 Fix: When old and new trees have different child counts (stage count
    changed), maps IDs for shared structure and ignores extras.
    Returns {old_id_str: new_id_str}.
    """
    shape_id_map = {}
    A, P = NS['a'], NS['p']

    def _get_id(el):
        """Extract shape ID from cNvPr."""
        for nv_tag in ['nvGrpSpPr', 'nvSpPr', 'nvCxnSpPr', 'nvPicPr']:
            nv = el.find('{%s}%s/{%s}cNvPr' % (P, nv_tag, P))
            if nv is not None:
                return nv.get('id', '')
        return ''

    def _get_name(el):
        """Extract shape name from cNvPr for matching."""
        for nv_tag in ['nvGrpSpPr', 'nvSpPr', 'nvCxnSpPr', 'nvPicPr']:
            nv = el.find('{%s}%s/{%s}cNvPr' % (P, nv_tag, P))
            if nv is not None:
                return nv.get('name', '')
        return ''

    def _walk(old_el, new_el):
        old_id = _get_id(old_el)
        new_id = _get_id(new_el)
        if old_id and new_id:
            shape_id_map[old_id] = new_id

        old_children = list(old_el)
        new_children = list(new_el)

        if len(old_children) == len(new_children):
            # Same count: parallel walk
            for oc, nc in zip(old_children, new_children):
                _walk(oc, nc)
        else:
            # Different counts: match by name, then by tag+position
            new_by_name = {}
            for nc in new_children:
                n = _get_name(nc)
                if n:
                    new_by_name.setdefault(n, []).append(nc)
            matched_new = set()
            for oc in old_children:
                oname = _get_name(oc)
                if oname and oname in new_by_name:
                    candidates = new_by_name[oname]
                    for nc in candidates:
                        if id(nc) not in matched_new:
                            _walk(oc, nc)
                            matched_new.add(id(nc))
                            break

    _walk(old_parent, new_parent)
    return shape_id_map


def _remap_connectors(output_tree, shape_id_map):
    """Phase 2B: Remap connector endpoints (stCxn/endCxn) after shape IDs change.

    For each cxnSp in the output tree:
    - Update stCxn/@id and endCxn/@id to new IDs via shape_id_map
    - Recompute connector position to span between connected shapes

    Args:
        output_tree: The output slide spTree or parent group element.
        shape_id_map: {old_shape_id → new_shape_id}
    """
    A = NS['a']
    P = NS['p']

    # Build position lookup: shape_id → (x, y, cx, cy) for new shapes
    shape_bounds = {}
    for el in output_tree.iter():
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if tag in ('sp', 'grpSp', 'pic'):
            for nv_tag in ['nvSpPr', 'nvGrpSpPr', 'nvPicPr']:
                nv = el.find('{%s}%s/{%s}cNvPr' % (P, nv_tag, P))
                if nv is not None:
                    sid = nv.get('id', '')
                    if sid:
                        # Read position
                        for pr_tag in ['spPr', 'grpSpPr', 'picPr']:
                            spr = el.find('{%s}%s' % (P, pr_tag))
                            if spr is not None:
                                xfrm = spr.find('{%s}xfrm' % A)
                                if xfrm is not None:
                                    off = xfrm.find('{%s}off' % A)
                                    ext = xfrm.find('{%s}ext' % A)
                                    if off is not None and ext is not None:
                                        shape_bounds[sid] = (
                                            int(off.get('x', 0)),
                                            int(off.get('y', 0)),
                                            int(ext.get('cx', 0)),
                                            int(ext.get('cy', 0)),
                                        )
                    break

    # Remap each connector
    orphaned = []
    for cxn in output_tree.iter('{%s}cxnSp' % P):
        nv = cxn.find('{%s}nvCxnSpPr/{%s}cNvCxnSpPr' % (P, P))
        if nv is None:
            continue

        st_cxn = nv.find('{%s}stCxn' % A)
        end_cxn = nv.find('{%s}endCxn' % A)

        st_ok = True
        end_ok = True

        # Remap start connection
        if st_cxn is not None:
            old_id = st_cxn.get('id', '')
            new_id = shape_id_map.get(old_id, old_id)
            if new_id not in shape_bounds and old_id not in shape_bounds:
                st_ok = False
            else:
                st_cxn.set('id', new_id)

        # Remap end connection
        if end_cxn is not None:
            old_id = end_cxn.get('id', '')
            new_id = shape_id_map.get(old_id, old_id)
            if new_id not in shape_bounds and old_id not in shape_bounds:
                end_ok = False
            else:
                end_cxn.set('id', new_id)

        # If either endpoint's shape was removed, mark connector as orphaned
        if not st_ok or not end_ok:
            orphaned.append(cxn)
            continue

        # Recompute connector position to span between connected shapes
        if st_cxn is not None and end_cxn is not None:
            st_id = st_cxn.get('id', '')
            end_id = end_cxn.get('id', '')
            st_site = int(st_cxn.get('idx', 0))
            end_site = int(end_cxn.get('idx', 0))

            st_bounds = shape_bounds.get(st_id)
            end_bounds = shape_bounds.get(end_id)

            if st_bounds and end_bounds:
                # Compute connection site positions
                st_nx, st_ny = _STANDARD_CXN_SITES.get(st_site, (0.5, 0.5))
                end_nx, end_ny = _STANDARD_CXN_SITES.get(end_site, (0.5, 0.5))

                st_px = st_bounds[0] + round(st_bounds[2] * st_nx)
                st_py = st_bounds[1] + round(st_bounds[3] * st_ny)
                end_px = end_bounds[0] + round(end_bounds[2] * end_nx)
                end_py = end_bounds[1] + round(end_bounds[3] * end_ny)

                # Update connector xfrm to span between the two points
                sp_pr = cxn.find('{%s}spPr' % P)
                if sp_pr is not None:
                    xfrm = sp_pr.find('{%s}xfrm' % A)
                    if xfrm is not None:
                        off = xfrm.find('{%s}off' % A)
                        ext = xfrm.find('{%s}ext' % A)
                        if off is not None and ext is not None:
                            min_x = min(st_px, end_px)
                            min_y = min(st_py, end_py)
                            new_cx = abs(end_px - st_px)
                            new_cy = abs(end_py - st_py)
                            off.set('x', str(min_x))
                            off.set('y', str(min_y))
                            ext.set('cx', str(max(new_cx, 1)))
                            ext.set('cy', str(max(new_cy, 1)))

                            # Set flipH/flipV if endpoints are reversed
                            if end_px < st_px:
                                xfrm.set('flipH', '1')
                            else:
                                xfrm.attrib.pop('flipH', None)
                            if end_py < st_py:
                                xfrm.set('flipV', '1')
                            else:
                                xfrm.attrib.pop('flipV', None)

    # Remove orphaned connectors (connected shape was removed during downscaling)
    for cxn in orphaned:
        parent = cxn.getparent()
        if parent is not None:
            parent.remove(cxn)
            log.info("Removed orphaned connector (connected shape removed)")


# ===========================================================================
# Layer 5: Dependency Graph (Phase 23)
# ===========================================================================

@dataclass
class DependencyNode:
    """A node in the generation dependency graph."""
    element_id: str
    role: str  # "unit", "companion", "connector", "structural", "decorator"
    stage_index: Optional[int] = None
    depends_on: List[str] = field(default_factory=list)


class DependencyGraph:
    """Formal DAG for element placement ordering.

    Units are roots, companions depend on their attached unit,
    connectors depend on both endpoints.  Topological sort produces
    a safe placement order.
    """

    def __init__(self):
        self.nodes: Dict[str, DependencyNode] = {}

    def build_from_db_elements(self, elements):
        """Build dependency graph from DB ShapeElement objects.

        Args:
            elements: list of ShapeElement with element_role, attachment_target_id,
                      stage_index populated.
        """
        # Index elements by id
        by_id = {e.id: e for e in elements}

        for e in elements:
            role = e.element_role or 'decorator'
            deps = []

            if role in ('stage_companion', 'external_companion'):
                # Companion depends on its attached stage unit
                if e.attachment_target_id and e.attachment_target_id in by_id:
                    deps.append(e.attachment_target_id)
            elif role == 'connector':
                # Connector depends on both endpoints (not yet tracked as separate fields,
                # so depend on all units at both connected stages)
                pass  # Will be populated when connector endpoint tracking is added

            self.nodes[e.id] = DependencyNode(
                element_id=e.id,
                role=role,
                stage_index=e.stage_index,
                depends_on=deps,
            )

    def topological_order(self) -> List[str]:
        """Return element_ids in dependency-safe order (Kahn's algorithm)."""
        # Compute in-degree
        in_degree = {nid: 0 for nid in self.nodes}
        dependents: Dict[str, List[str]] = {nid: [] for nid in self.nodes}
        for nid, node in self.nodes.items():
            for dep in node.depends_on:
                if dep in self.nodes:
                    in_degree[nid] += 1
                    dependents[dep].append(nid)

        # Start with zero in-degree nodes (units and unattached elements)
        queue = [nid for nid, deg in in_degree.items() if deg == 0]
        # Sort by role priority: units first, then companions, then rest
        _ROLE_PRIORITY = {'stage_unit': 0, 'stage_internal': 1,
                          'stage_companion': 2, 'external_companion': 3,
                          'structural_decoration': 4, 'fixed': 5}
        queue.sort(key=lambda nid: _ROLE_PRIORITY.get(
            self.nodes[nid].role, 9))

        result = []
        while queue:
            nid = queue.pop(0)
            result.append(nid)
            for dep_nid in dependents[nid]:
                in_degree[dep_nid] -= 1
                if in_degree[dep_nid] == 0:
                    queue.append(dep_nid)
                    queue.sort(key=lambda n: _ROLE_PRIORITY.get(
                        self.nodes[n].role, 9))

        # If there are cycles (shouldn't happen), append remaining
        for nid in self.nodes:
            if nid not in result:
                result.append(nid)

        return result


# ===========================================================================
# Layer 6: Validation
# ===========================================================================

@dataclass
class ValidationResult:
    """Post-assembly validation results."""
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def _circle_fit_validate(children, result, A, P):
    """Circle-fit validation for radial templates.

    Checks:
      1. All stage anchors lie on a common radius (low CV of distances from centroid)
      2. Angular spacing is roughly even (low CV of angular gaps)
      3. No duplicate sector occupancy (no two stages at the same angle)
    """
    # Extract center points of each stage unit
    centers = []
    for child in children:
        for xp in ('{%s}grpSpPr/{%s}xfrm' % (P, A),
                    '{%s}spPr/{%s}xfrm' % (P, A)):
            xfrm = child.find(xp)
            if xfrm is not None:
                off = xfrm.find('{%s}off' % A)
                ext = xfrm.find('{%s}ext' % A)
                if off is not None and ext is not None:
                    cx = int(off.get('x', 0)) + int(ext.get('cx', 0)) // 2
                    cy = int(off.get('y', 0)) + int(ext.get('cy', 0)) // 2
                    centers.append((cx, cy))
                break

    if len(centers) < 2:
        return

    # Compute centroid
    mean_x = sum(c[0] for c in centers) / len(centers)
    mean_y = sum(c[1] for c in centers) / len(centers)

    # Compute radii from centroid
    radii = [math.hypot(cx - mean_x, cy - mean_y) for cx, cy in centers]
    mean_r = sum(radii) / len(radii)

    # Radius consistency: coefficient of variation
    if mean_r > 0:
        r_variance = sum((r - mean_r) ** 2 for r in radii) / len(radii)
        r_cv = math.sqrt(r_variance) / mean_r
        result.metrics["circle_fit_radius_cv"] = r_cv
        if r_cv > 0.03:
            result.warnings.append(
                f"Circle-fit: radius CV={r_cv:.3f} > 0.03 — stages drifting off common circle")

    # Angular analysis
    angles = sorted(math.atan2(cy - mean_y, cx - mean_x) for cx, cy in centers)

    # Angular gaps
    gaps = []
    for i in range(len(angles)):
        gap = angles[(i + 1) % len(angles)] - angles[i]
        if gap <= 0:
            gap += 2 * math.pi
        gaps.append(gap)

    if gaps:
        mean_gap = sum(gaps) / len(gaps)
        if mean_gap > 0:
            gap_variance = sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)
            gap_cv = math.sqrt(gap_variance) / mean_gap
            result.metrics["circle_fit_gap_cv"] = gap_cv
            if gap_cv > 0.35:
                result.warnings.append(
                    f"Circle-fit: angular gap CV={gap_cv:.3f} > 0.35 — uneven sector spacing")

    # Duplicate sector check: two stages within 5° of each other
    MIN_ANGLE_SEP = math.radians(5.0)
    for i in range(len(angles)):
        for j in range(i + 1, len(angles)):
            diff = abs(angles[j] - angles[i])
            diff = min(diff, 2 * math.pi - diff)
            if diff < MIN_ANGLE_SEP:
                result.warnings.append(
                    f"Circle-fit: stages {i} and {j} occupy same sector "
                    f"(angular separation {math.degrees(diff):.1f}°)")
                break
        else:
            continue
        break  # Only report once


def validate_output(parent_el, placements, desc) -> ValidationResult:
    """Post-assembly validation with full error metrics per genplan.docx.

    Metrics computed:
      alignment_error — max positional deviation (EMU) between placement and actual XML
      scale_error — max relative size deviation |actual/target - 1|
      symmetry_error — max deviation from centering axis (EMU), if centered layout
      overlap_error — total unexpected overlap area (sq EMU)
    """
    A, P = NS['a'], NS['p']
    result = ValidationResult()

    # For radial templates with polar vertex transform, the placements represent
    # pre-transform positions while the actual XML has been polar-transformed.
    # Alignment/scale comparison is invalid — skip positional validation.
    is_radial_transformed = (getattr(desc, 'axis', '') == 'radial'
                             and any(getattr(p, 'angle_deg', None) is not None
                                     for p in placements))

    alignment_errors = []
    scale_errors = []
    actual_rects = []  # (x, y, cx, cy) for overlap detection

    shape_tags = ('sp', 'grpSp', 'pic', 'cxnSp')
    all_children = [c for c in parent_el
                    if (c.tag.split('}')[-1] if '}' in c.tag else c.tag) in shape_tags]
    # Only compare stage units against placements — filter to desc.unit_tag
    unit_tag = getattr(desc, 'unit_tag', 'grpSp')
    children = [c for c in all_children
                if (c.tag.split('}')[-1] if '}' in c.tag else c.tag) == unit_tag]

    # Reorder placements to match z-order BEFORE comparing against children.
    # Templates like chevron have reversed unit_xml_order [7,6,5,4,3,2,1,0],
    # so children[0] in XML is the last stage, but placements[0] is the first.
    z_order = _determine_z_order(placements, desc)
    if z_order and len(z_order) == len(placements):
        placements = [placements[z_order[i]] for i in range(len(z_order))]

    for i, child in enumerate(children):
        for xfrm_path in ('{%s}spPr/{%s}xfrm' % (P, A),
                          '{%s}grpSpPr/{%s}xfrm' % (P, A)):
            xfrm = child.find(xfrm_path)
            if xfrm is not None:
                break
        else:
            continue

        ext = xfrm.find('{%s}ext' % A)
        off = xfrm.find('{%s}off' % A)
        if ext is not None:
            ecx = int(ext.get('cx', 0))
            ecy = int(ext.get('cy', 0))
            if ecx <= 0 or ecy <= 0:
                ox = int(off.get('x', 0)) if off is not None else 0
                oy = int(off.get('y', 0)) if off is not None else 0
                result.errors.append(
                    f"Zero-area shape at ({ox}, {oy}): {ecx}x{ecy}")

        # Alignment + scale error vs placement targets
        # Skip for radial-transformed templates (placements are pre-transform)
        if off is not None and ext is not None and i < len(placements) and not is_radial_transformed:
            p = placements[i]
            actual_x = int(off.get('x', 0))
            actual_y = int(off.get('y', 0))
            actual_cx = int(ext.get('cx', 0))
            actual_cy = int(ext.get('cy', 0))

            alignment_errors.append(abs(actual_x - p.x) + abs(actual_y - p.y))
            actual_rects.append((actual_x, actual_y, actual_cx, actual_cy))

            # Scale error: relative deviation from target size
            if p.cx > 0:
                scale_errors.append(abs(actual_cx / p.cx - 1.0))
            if p.cy > 0:
                scale_errors.append(abs(actual_cy / p.cy - 1.0))

    # --- Compute metrics ---
    if alignment_errors:
        result.metrics["alignment_error"] = max(alignment_errors)
    if scale_errors:
        result.metrics["scale_error"] = max(scale_errors)

    # Symmetry error: deviation from centering axis
    cg = desc.canonical_geometry or {}
    centering = cg.get("centering_rule", "")
    vc = cg.get("visual_center", {})
    if centering in ("center_x", "center_both") and vc.get("x") and placements:
        center_x = vc["x"]
        sym_devs = [abs((p.x + p.cx // 2) - center_x) for p in placements]
        result.metrics["symmetry_error"] = max(sym_devs)
    elif centering in ("center_y", "center_both") and vc.get("y") and placements:
        center_y = vc["y"]
        sym_devs = [abs((p.y + p.cy // 2) - center_y) for p in placements]
        result.metrics["symmetry_error"] = max(sym_devs)

    # Overlap error: total unexpected overlap area (non-overlapping layouts only)
    if desc.overlap_ratio <= 0 and len(actual_rects) >= 2:
        total_overlap = 0
        for i in range(len(actual_rects)):
            ax, ay, acx, acy = actual_rects[i]
            for j in range(i + 1, len(actual_rects)):
                bx, by, bcx, bcy = actual_rects[j]
                ox = max(0, min(ax + acx, bx + bcx) - max(ax, bx))
                oy = max(0, min(ay + acy, by + bcy) - max(ay, by))
                total_overlap += ox * oy
        if total_overlap > 0:
            result.metrics["overlap_error"] = total_overlap

    # Soft constraint warnings
    result.warnings.extend(check_soft_constraints(placements, desc))

    # --- Circle-fit validation (radial templates only) ---
    if is_radial_transformed and len(children) >= 2:
        _circle_fit_validate(children, result, A, P)

    # Phase 24: Repair passes + rejection thresholds
    REJECT_THRESHOLDS = {
        "alignment_error": 500000,    # 500K EMU (~0.55 inch)
        "scale_error": 0.25,          # 25% size deviation
    }

    repaired = False

    # Repair pass 1: Overlap nudge
    if result.metrics.get("overlap_error", 0) > 0 and actual_rects:
        is_vert = (desc.axis == "vertical")
        for i in range(len(actual_rects)):
            ax, ay, acx, acy = actual_rects[i]
            for j in range(i + 1, len(actual_rects)):
                bx, by, bcx, bcy = actual_rects[j]
                ox = max(0, min(ax + acx, bx + bcx) - max(ax, bx))
                oy = max(0, min(ay + acy, by + bcy) - max(ay, by))
                if ox > 0 and oy > 0:
                    # Nudge the later element along progression axis
                    nudge = (oy + 10000) if is_vert else (ox + 10000)
                    if j < len(children):
                        for xp in ('{%s}spPr/{%s}xfrm/{%s}off' % (P, A, A),
                                   '{%s}grpSpPr/{%s}xfrm/{%s}off' % (P, A, A)):
                            off_el = children[j].find(xp)
                            if off_el is not None:
                                if is_vert:
                                    off_el.set('y', str(by + nudge))
                                else:
                                    off_el.set('x', str(bx + nudge))
                                repaired = True
                                break

    # Repair pass 2: Boundary clamp
    envelope = getattr(desc, 'envelope', None)
    if envelope and actual_rects:
        env_x = envelope.get('x', 0)
        env_y = envelope.get('y', 0)
        env_cx = envelope.get('cx', 12192000)
        env_cy = envelope.get('cy', 6858000)
        for i, (ax, ay, acx, acy) in enumerate(actual_rects):
            needs_fix = False
            new_x, new_y, new_cx, new_cy = ax, ay, acx, acy
            if ax < env_x:
                new_x = env_x
                needs_fix = True
            if ay < env_y:
                new_y = env_y
                needs_fix = True
            if ax + acx > env_x + env_cx:
                new_cx = env_x + env_cx - new_x
                needs_fix = True
            if ay + acy > env_y + env_cy:
                new_cy = env_y + env_cy - new_y
                needs_fix = True
            if needs_fix and i < len(children):
                for xp in ('{%s}spPr/{%s}xfrm' % (P, A),
                           '{%s}grpSpPr/{%s}xfrm' % (P, A)):
                    xfrm_el = children[i].find(xp)
                    if xfrm_el is not None:
                        off_el = xfrm_el.find('{%s}off' % A)
                        ext_el = xfrm_el.find('{%s}ext' % A)
                        if off_el is not None:
                            off_el.set('x', str(max(0, new_x)))
                            off_el.set('y', str(max(0, new_y)))
                        if ext_el is not None and new_cx > 0 and new_cy > 0:
                            ext_el.set('cx', str(new_cx))
                            ext_el.set('cy', str(new_cy))
                        repaired = True
                        break

    # Repair pass 3: Proportion repair — resize shapes with >15% scale error
    if placements and actual_rects:
        for i in range(min(len(actual_rects), len(placements))):
            ax, ay, acx, acy = actual_rects[i]
            p = placements[i]
            if p.cx > 0 and p.cy > 0:
                sx_err = abs(acx / p.cx - 1.0)
                sy_err = abs(acy / p.cy - 1.0)
                if sx_err > 0.15 or sy_err > 0.15:
                    if i < len(children):
                        for xp in ('{%s}spPr/{%s}xfrm' % (P, A),
                                   '{%s}grpSpPr/{%s}xfrm' % (P, A)):
                            xfrm_el = children[i].find(xp)
                            if xfrm_el is not None:
                                ext_el = xfrm_el.find('{%s}ext' % A)
                                if ext_el is not None:
                                    ext_el.set('cx', str(p.cx))
                                    ext_el.set('cy', str(p.cy))
                                repaired = True
                                break

    if repaired:
        result.warnings.append("Phase 24: Repair passes applied")

    # Rejection thresholds (post-repair)
    for metric, threshold in REJECT_THRESHOLDS.items():
        val = result.metrics.get(metric, 0)
        if val > threshold:
            result.errors.append(
                f"Phase 24 REJECT: {metric}={val:.4f} exceeds threshold {threshold}")

    return result


# ===========================================================================
# Public API
# ===========================================================================

def compute_target_geometry(desc, target_count: int) -> List[Dict]:
    """Backward-compatible wrapper for template_generator.py callout repositioning.

    Returns list of dicts with x, y, cx, cy, and optionally angle_deg, clone_source.
    """
    placements = solve_placements(desc, target_count)
    placements = resolve_frames(placements, desc)
    result = []
    for p in placements:
        d = {"x": p.x, "y": p.y, "cx": p.cx, "cy": p.cy}
        if p.angle_deg is not None:
            d["angle_deg"] = p.angle_deg
        if p.clone_source is not None:
            d["clone_source"] = p.clone_source
        if p.frame is not None:
            d["frame"] = p.frame
        result.append(d)
    return result


def generate(desc, target_count: int, source_units: list,
             parent_grp, verbose: bool = False):
    """Generate a scaled parent group using the 6-layer geometry engine.

    Pipeline: normalize → represent → solve → constrain → assemble → validate.
    """
    from layout_descriptor import _update_group_bounds, _recompute_group_bounds

    is_roundtrip = (target_count == desc.source_unit_count)

    # Keep original XML-ordered units for roundtrip z-order preservation
    source_units_xml_order = list(source_units)

    # Reorder source_units to match descriptor's spatial order
    if desc.unit_xml_order and len(desc.unit_xml_order) == len(source_units):
        source_units = [source_units[xml_idx] for xml_idx in desc.unit_xml_order]

    # L2: Extract canonical unit representations
    canonical_units = extract_canonical_units(source_units, desc)

    # L3: Solve placements
    placements = solve_placements(desc, target_count)

    if verbose:
        if is_roundtrip:
            print(f"\n  ROUNDTRIP MODE: target_count == source_count ({target_count}), using exact source geometry")
        body_heights = [p.cy for p in placements[1:]] if desc.has_lid else [p.cy for p in placements]
        body_h = body_heights[0] if body_heights else placements[0].cy
        overlap = round(body_h * desc.overlap_ratio)
        lid_h = placements[0].cy if desc.has_lid else body_h
        print(f"\n  Target stages (overlap={overlap:,}, lid_h={lid_h:,}, body_h={body_h:,}):")
        for i, p in enumerate(placements):
            print(f"    Stage {i + 1}: pos=({p.x:,}, {p.y:,}) size=({p.cx:,} x {p.cy:,})")

    # L4: Enforce constraints
    placements = enforce_constraints(placements, desc)

    # L4b: Resolve frames — ensure every placement has a PlacedFrame
    placements = resolve_frames(placements, desc)

    # Clone parent, remove old stage units
    new_parent = deepcopy(parent_grp)
    _remove_old_units(new_parent, source_units, desc)

    # === EXACT ROUNDTRIP: clone each source stage 1:1, no rescaling ===
    if is_roundtrip:
        for unit in source_units_xml_order:
            new_parent.append(deepcopy(unit))
        if placements:
            _is_vert = (desc.axis == "vertical")
            _axis = "y" if _is_vert else "x"
            _update_group_bounds(new_parent, expand_only=True, axis=_axis)
        return new_parent

    # === GRID PATH ===
    if desc.axis == "grid":
        source_count = len(source_units)
        grid_built = []
        for i, p in enumerate(placements):
            src_idx = i % source_count
            new_unit = deepcopy(source_units[src_idx])
            xfrm_el = _find_xfrm(new_unit, desc.unit_tag)
            if xfrm_el is not None:
                A = NS['a']
                off = xfrm_el.find('{%s}off' % A)
                ext = xfrm_el.find('{%s}ext' % A)
                if off is not None:
                    old_off_x = off.get('x', '0')
                    old_off_y = off.get('y', '0')
                    off.set('x', str(p.x))
                    off.set('y', str(p.y))
                else:
                    old_off_x = old_off_y = '0'
                old_cx = old_cy = 0
                if ext is not None:
                    old_cx = int(ext.get('cx', 0))
                    old_cy = int(ext.get('cy', 0))
                    ext.set('cx', str(p.cx))
                    ext.set('cy', str(p.cy))
                ch_off = xfrm_el.find('{%s}chOff' % A)
                ch_ext = xfrm_el.find('{%s}chExt' % A)
                if ch_off is not None and ch_ext is not None:
                    old_ch_x = int(ch_off.get('x', 0))
                    old_ch_y = int(ch_off.get('y', 0))
                    old_ch_cx = int(ch_ext.get('cx', 0))
                    old_ch_cy = int(ch_ext.get('cy', 0))
                    if ch_off.get('x') == old_off_x:
                        ch_off.set('x', str(p.x))
                        ch_off.set('y', str(p.y))
                        ch_ext.set('cx', str(p.cx))
                        ch_ext.set('cy', str(p.cy))
                        # Rescale children when cell size changed
                        if old_ch_cx > 0 and old_ch_cy > 0 and (p.cx != old_cx or p.cy != old_cy):
                            _rescale_children(new_unit,
                                              old_ch_x, old_ch_y, old_ch_cx, old_ch_cy,
                                              p.x, p.y, p.cx, p.cy)
                elif old_cx > 0 and old_cy > 0 and (p.cx != old_cx or p.cy != old_cy):
                    # grpSp without chOff/chExt but size changed — rescale directly
                    if desc.unit_tag == "grpSp":
                        _rescale_children(new_unit,
                                          int(old_off_x), int(old_off_y), old_cx, old_cy,
                                          p.x, p.y, p.cx, p.cy)
            grid_built.append(new_unit)

        # Phase 9: Apply color progression to grid units
        apply_color_progression(grid_built, desc, target_count)

        for new_unit in grid_built:
            new_parent.append(new_unit)

        if placements:
            all_right = max(p.x + p.cx for p in placements)
            all_bottom = max(p.y + p.cy for p in placements)
            _min_x = min(p.x for p in placements)
            _min_y = min(p.y for p in placements)
            _update_group_bounds(new_parent,
                                 child_bounds=(_min_x, _min_y,
                                               all_right - _min_x,
                                               all_bottom - _min_y))
        if verbose:
            print(f"\n  GRID MODE: {desc.grid_cols}x{desc.grid_rows} -> "
                  f"{target_count} items")
        return new_parent

    # === UNIFIED PATH: L5 Assembly (opaque + identity handled by _apply_placement) ===
    built_units = []
    for p in placements:
        src_idx = _select_clone_source(p, canonical_units, desc, source_units,
                                       target_count=target_count)
        new_unit = deepcopy(source_units[src_idx])
        _apply_placement(new_unit, p, canonical_units[src_idx], desc)
        built_units.append(new_unit)

    # L5: Vertex transforms (field-driven)
    built_units = _apply_vertex_transforms(
        built_units, placements, desc, new_parent, verbose)

    # L5b: Sequential stage renaming — ensures unique names when multiple
    # target stages clone from the same source (e.g., 5 stages from 4 sources
    # produces two "Step 3" unless renamed).
    _rename_stages_sequential(built_units)

    # Phase 9: Apply color progression to built units
    apply_color_progression(built_units, desc, target_count)

    # L5: Append in z-order
    z_order = _determine_z_order(placements, desc)
    for idx in z_order:
        new_parent.append(built_units[idx])

    # L5: Update parent bounds
    is_radial = (desc.axis == "radial"
                 and any(p.angle_deg is not None for p in placements))
    if is_radial:
        # Radial: use identity bounds (off=chOff, ext=chExt) so the solver's
        # absolute positions are preserved.  _recompute_group_bounds uses
        # keep_center which anchors to the OLD wrapper center — when this
        # differs from the visual center, it shifts shapes inward, shrinking
        # the effective radius.
        _recompute_group_bounds_identity(new_parent)
    else:
        _update_group_bounds(new_parent, expand_only=True)

    # L5c: Connector remapping — update stCxn/endCxn after shape IDs change
    shape_id_map = _build_shape_id_map(parent_grp, new_parent, desc.unit_tag)
    if shape_id_map:
        _remap_connectors(new_parent, shape_id_map)

    # L6: Validate
    result = validate_output(new_parent, placements, desc)
    if result.warnings:
        for w in result.warnings:
            log.warning(w)
    if result.errors:
        for e in result.errors:
            log.error(f"Validation error: {e}")
        if not result.ok:
            print("\n  *** GENERATION REJECTED (Phase 24 Validation) ***")
            print("  The output did not pass post-assembly quality checks:")
            for e in result.errors:
                print(f"    - {e}")
            print("  No PPTX was emitted. Fix the underlying geometry issue and retry.")
            return None

    if verbose:
        if is_radial:
            print(f"\n  RADIAL MODE: polar vertex transform applied")
        elif desc.is_opaque:
            print(f"\n  OPAQUE MODE: Preserved internal transforms, only changed off/ext")
        else:
            print(f"\n  IDENTITY MODE: Explicit child rescaling applied")

    return new_parent
