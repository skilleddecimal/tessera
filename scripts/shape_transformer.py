#!/usr/bin/env python3
"""
Shape Transformer - Apply Scaling Transformations

Transforms shapes according to inferred scaling rules:
- Clones XML blobs preserving all styling (gradients, effects, shadows)
- Transforms path vertices for tapered shapes
- Updates positions and dimensions
- Maintains edge alignment for continuous patterns
"""

import sys
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from copy import deepcopy

from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from pattern_detector import ShapeInfo
from geometry_analyzer import EdgeInfo
from rule_inferencer import ScalingRules, ScalingMethod, TaperMode

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}

# Register namespaces for output
for prefix, uri in NS.items():
    etree.register_namespace(prefix, uri)


class ShapeTransformer:
    """Transforms shapes according to scaling rules."""

    def __init__(self, slide_width: int = 12192000, slide_height: int = 6858000):
        self.slide_width = slide_width
        self.slide_height = slide_height

    def transform(
        self,
        rules: ScalingRules,
        dimensions: List[Dict],
        stage_names: List[str] = None
    ) -> List[str]:
        """
        Transform shapes to create scaled versions.

        Args:
            rules: Scaling rules from rule inferencer
            dimensions: Target dimensions for each element
            stage_names: Optional names for each stage

        Returns:
            List of XML strings for each transformed shape
        """

        if not rules.source_shapes or not dimensions:
            return []

        method = rules.method

        if method == ScalingMethod.PATH_VERTEX_TRANSFORM:
            return self._transform_with_path_vertices(rules, dimensions, stage_names)
        elif method == ScalingMethod.CLONE_AND_SCALE:
            return self._transform_with_scaling(rules, dimensions, stage_names)
        elif method == ScalingMethod.CLONE_AND_POSITION:
            return self._transform_with_position(rules, dimensions, stage_names)
        elif method == ScalingMethod.EQUAL_DISTRIBUTION:
            return self._transform_with_distribution(rules, dimensions, stage_names)
        else:
            return self._transform_with_position(rules, dimensions, stage_names)

    def _transform_with_path_vertices(
        self,
        rules: ScalingRules,
        dimensions: List[Dict],
        stage_names: List[str] = None
    ) -> List[str]:
        """
        Transform shapes with edge-aware path vertex scaling.

        For funnel/pyramid shapes, we need:
        - Bottom edge of Stage N to align with top edge of Stage N+1
        - Smooth taper from first to last stage

        When preserve_path_geometry=True (new bounding-box mode):
        - ONLY update position and size transforms (a:off, a:ext)
        - DO NOT modify path vertices
        - Let PowerPoint's rendering engine scale the paths automatically

        When preserve_path_geometry=False (legacy mode):
        - Transform path vertices using Y-position interpolated X scaling
        """

        output_xmls = []
        target_count = len(dimensions)

        # Calculate target widths for each stage
        edge_widths = self._calculate_edge_widths(rules, dimensions)

        for i, dim in enumerate(dimensions):
            # Get source shape
            source_idx = dim.get('source_index', 0)
            source_shape = rules.source_shapes[source_idx]

            # Clone the XML
            shape_xml = self._clone_xml(source_shape.xml_element)

            # Get target width for this stage
            target_width = edge_widths[i]['top']
            target_height = dim['height']

            # Check if we should preserve path geometry (new bounding-box approach)
            if rules.preserve_path_geometry and getattr(rules, 'transform_bounds_only', True):
                # BOUNDING BOX MODE: Only update transforms, don't touch paths
                self._update_group_transform_preserve_geometry(
                    shape_xml,
                    dim['x'],
                    dim['y'],
                    target_width,
                    target_height,
                    source_shape.width,
                    source_shape.height
                )
            else:
                # LEGACY MODE: Transform path vertices
                target_top_width = edge_widths[i]['top']
                target_bottom_width = edge_widths[i]['bottom']

                # Transform paths with edge-aware scaling
                # This also updates chExt/chOff to match the new child coordinate space
                self._transform_paths_edge_aware(
                    shape_xml,
                    source_shape.width,
                    target_top_width,
                    target_bottom_width
                )

                # Update group transform (position + outer extent)
                self._update_group_transform(
                    shape_xml,
                    dim['x'],
                    dim['y'],
                    target_top_width,  # Group width = top width
                    dim['height']
                )

                # FIX: Force chExt = ext and chOff = off (1:1 mapping).
                # _transform_paths_edge_aware already positioned children in the
                # target coordinate space, and _update_group_transform double-scaled
                # chExt by applying target/source ratio to the already-updated value.
                # Setting chExt=ext prevents PowerPoint from applying any additional
                # scaling to the children.
                self._fix_group_coordinate_space(shape_xml)

            # Update shape name
            name = stage_names[i] if stage_names and i < len(stage_names) else f'Stage {i + 1}'
            self._update_name(shape_xml, name)

            output_xmls.append(etree.tostring(shape_xml, encoding='unicode'))

        return output_xmls

    def _calculate_edge_widths(
        self,
        rules: ScalingRules,
        dimensions: List[Dict]
    ) -> List[Dict]:
        """
        Calculate target widths for each stage.

        For a funnel with N stages:
        - Stage 1 width = first_width (top of funnel)
        - Stage N width = last_width (bottom of funnel)
        - Geometric progression between: ratio = (last/first)^(1/(N-1))

        Uses the TRUE outer contour from bounding boxes when available.
        """
        target_count = len(dimensions)

        # Use outer contour if available (most accurate)
        outer_contour = getattr(rules, 'outer_contour', None)
        if outer_contour:
            first_width = outer_contour.top_width
            last_width = outer_contour.bottom_width
        elif rules.has_envelope:
            first_width = rules.envelope_first_width
            last_width = rules.envelope_last_width
        else:
            first_width = dimensions[0]['width']
            last_width = dimensions[-1]['width']

        # Calculate stage widths using geometric progression
        # For N stages: Stage 1 = first_width, Stage N = last_width
        # ratio^(N-1) = last/first  =>  ratio = (last/first)^(1/(N-1))

        if target_count > 1 and first_width > 0:
            ratio = (last_width / first_width) ** (1 / (target_count - 1))
        else:
            ratio = 1

        # Calculate width for each stage
        stage_widths = []
        for i in range(target_count):
            width = int(first_width * (ratio ** i))
            stage_widths.append(width)

        # Build edge widths for each stage
        # Each stage has a top and bottom edge for edge-aware scaling
        edge_widths = []
        for i in range(target_count):
            if i < target_count - 1:
                # Top = this stage's width, Bottom = next stage's width
                edge_widths.append({
                    'top': stage_widths[i],
                    'bottom': stage_widths[i + 1]
                })
            else:
                # Last stage: Top = this stage's width, Bottom = last_width
                edge_widths.append({
                    'top': stage_widths[i],
                    'bottom': last_width
                })

        return edge_widths

    def _transform_paths_edge_aware(
        self,
        shape_xml: etree._Element,
        source_width: int,
        target_top_width: int,
        target_bottom_width: int
    ):
        """
        Transform all paths in a shape/group with edge-aware scaling.

        Points are scaled based on their Y position:
        - Y = 0 (top): scale X to achieve target_top_width
        - Y = h (bottom): scale X to achieve target_bottom_width
        - 0 < Y < h: linear interpolation of scale factor
        """

        # Check if this is a group
        is_group = shape_xml.tag.endswith('grpSp')

        if is_group:
            # Get group's child coordinate space
            grp_sp_pr = shape_xml.find('p:grpSpPr', NS)
            if grp_sp_pr is not None:
                xfrm = grp_sp_pr.find('a:xfrm', NS)
                if xfrm is not None:
                    ch_ext = xfrm.find('a:chExt', NS)
                    if ch_ext is not None:
                        source_ch_width = int(ch_ext.get('cx', '0'))

                        # Calculate scale factors for top and bottom
                        top_scale = target_top_width / source_width if source_width else 1
                        bottom_scale = target_bottom_width / source_width if source_width else 1

                        # Update child extent to target top width
                        ch_ext.set('cx', str(target_top_width))

                        # Scale child offset
                        ch_off = xfrm.find('a:chOff', NS)
                        if ch_off is not None:
                            old_ch_off_x = int(ch_off.get('x', '0'))
                            # Center the new coordinate space
                            source_center = old_ch_off_x + source_ch_width // 2
                            new_ch_off_x = source_center - target_top_width // 2
                            ch_off.set('x', str(int(new_ch_off_x)))

            # Get group child height for Y-aware child positioning (Bug Fix #3)
            ch_height = 0
            ch_off_y = 0
            if grp_sp_pr is not None:
                xfrm_grp = grp_sp_pr.find('a:xfrm', NS)
                if xfrm_grp is not None:
                    ch_ext_grp = xfrm_grp.find('a:chExt', NS)
                    ch_off_grp = xfrm_grp.find('a:chOff', NS)
                    if ch_ext_grp is not None:
                        ch_height = int(ch_ext_grp.get('cy', '0'))
                    ch_off_y = 0
                    if ch_off_grp is not None:
                        ch_off_y = int(ch_off_grp.get('y', '0'))

            # Process each child shape
            for child_sp in shape_xml.findall('p:sp', NS):
                self._transform_child_edge_aware(
                    child_sp,
                    source_width,
                    target_top_width,
                    target_bottom_width,
                    ch_height,
                    ch_off_y if ch_height else 0
                )
        else:
            # Single shape
            self._transform_single_shape_edge_aware(
                shape_xml,
                source_width,
                target_top_width,
                target_bottom_width
            )

    def _transform_child_edge_aware(
        self,
        child_sp: etree._Element,
        source_width: int,
        target_top_width: int,
        target_bottom_width: int,
        group_height: int = 0,
        group_off_y: int = 0
    ):
        """
        Transform a child shape within a group with edge-aware scaling.

        Bug Fix #3: Uses the child's Y center position to interpolate between
        top_scale and bottom_scale, instead of uniformly using top_scale.
        This ensures children at the bottom of a tapered group get narrower
        positioning and width, matching the taper.
        """

        sp_pr = child_sp.find('p:spPr', NS)
        if sp_pr is None:
            return

        # Get shape transform
        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is None:
            return

        # Get shape position and size
        off = xfrm.find('a:off', NS)
        ext = xfrm.find('a:ext', NS)

        if off is None or ext is None:
            return

        old_x = int(off.get('x', '0'))
        old_y = int(off.get('y', '0'))
        old_cx = int(ext.get('cx', '0'))
        old_cy = int(ext.get('cy', '0'))

        top_scale = target_top_width / source_width if source_width else 1
        bottom_scale = target_bottom_width / source_width if source_width else 1

        # Bug Fix #3: Compute Y-interpolated scale for this child's position
        # t = 0 at group top, t = 1 at group bottom
        if group_height > 0:
            child_center_y = old_y + old_cy // 2 - group_off_y
            t = child_center_y / group_height
            t = max(0, min(1, t))
        else:
            t = 0  # Fallback: use top scale

        # Interpolated scale for this child's vertical center
        child_scale = top_scale + t * (bottom_scale - top_scale)

        # Scale position (center-based) using interpolated scale
        source_center = source_width // 2
        # Target center at this Y level also interpolates
        target_width_at_y = target_top_width + t * (target_bottom_width - target_top_width)
        target_center = int(target_width_at_y) // 2
        # But position within the group coord space that has chExt.cx = target_top_width
        # So we need to offset relative to the top-width center
        group_center = target_top_width // 2

        shape_center_offset = old_x + old_cx // 2 - source_center
        new_shape_center = group_center + int(shape_center_offset * child_scale)
        new_cx = int(old_cx * child_scale)
        new_x = new_shape_center - new_cx // 2

        off.set('x', str(new_x))
        ext.set('cx', str(new_cx))

        # Transform paths within this child
        for path in sp_pr.findall('.//a:path', NS):
            self._transform_path_edge_aware(
                path,
                old_cx,
                new_cx,
                target_top_width,
                target_bottom_width,
                source_width
            )

    def _transform_single_shape_edge_aware(
        self,
        shape_xml: etree._Element,
        source_width: int,
        target_top_width: int,
        target_bottom_width: int
    ):
        """Transform a single shape with edge-aware scaling."""

        sp_pr = shape_xml.find('p:spPr', NS)
        if sp_pr is None:
            return

        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is None:
            return

        ext = xfrm.find('a:ext', NS)
        if ext is None:
            return

        old_cx = int(ext.get('cx', '0'))
        top_scale = target_top_width / source_width if source_width else 1
        new_cx = int(old_cx * top_scale)
        ext.set('cx', str(new_cx))

        for path in sp_pr.findall('.//a:path', NS):
            self._transform_path_edge_aware(
                path,
                old_cx,
                new_cx,
                target_top_width,
                target_bottom_width,
                source_width
            )

    def _extract_anchor_points(self, path: etree._Element) -> list:
        """
        Extract only anchor points from a path, excluding Bezier control points.

        In OOXML freeform paths:
        - moveTo/pt: anchor point (1 pt)
        - lnTo/pt: anchor point (1 pt)
        - cubicBezTo: 3 pts — first 2 are control points, last is anchor
        - quadBezTo: 2 pts — first is control point, last is anchor
        - close: no points

        Returns list of (x, y) tuples for anchor points only.
        """
        anchors = []
        for cmd in path:
            tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
            pts = cmd.findall('a:pt', NS)
            if not pts:
                continue

            if tag in ('moveTo', 'lnTo'):
                # All points are anchors
                for pt in pts:
                    anchors.append((int(pt.get('x', '0')), int(pt.get('y', '0'))))
            elif tag == 'cubicBezTo':
                # Only the last (3rd) point is the anchor; first 2 are control points
                if len(pts) >= 3:
                    pt = pts[2]
                    anchors.append((int(pt.get('x', '0')), int(pt.get('y', '0'))))
            elif tag == 'quadBezTo':
                # Only the last (2nd) point is the anchor; first is control point
                if len(pts) >= 2:
                    pt = pts[1]
                    anchors.append((int(pt.get('x', '0')), int(pt.get('y', '0'))))

        return anchors

    def _transform_path_edge_aware(
        self,
        path: etree._Element,
        source_shape_width: int,
        target_shape_width: int,
        target_top_width: int,
        target_bottom_width: int,
        source_group_width: int
    ):
        """
        Transform path vertices with Y-position based X scaling.

        The key insight: we need to know the SOURCE path's top/bottom widths
        to properly scale to the TARGET top/bottom widths.

        Points at top edge scale: target_top_width / source_top_width
        Points at bottom edge scale: target_bottom_width / source_bottom_width
        Points in between use linear interpolation.

        Bug fixes applied:
        - Only anchor points (not Bezier control points) are used for edge detection
        - Bezier control points are NOT clamped to path bounds (they can overshoot)
        """

        path_w = int(path.get('w', '1000'))
        path_h = int(path.get('h', '1000'))

        if path_h == 0 or path_w == 0:
            return

        # Extract ONLY anchor points for edge detection (Bug Fix #1)
        # Control points don't lie on the curve, so they must not be used
        # to determine the actual top/bottom edge widths.
        anchors = self._extract_anchor_points(path)

        # Fallback: if no structured commands found, use all pts
        all_pts = path.findall('.//a:pt', NS)
        if not anchors:
            anchors = [(int(pt.get('x', '0')), int(pt.get('y', '0'))) for pt in all_pts]
        if not anchors:
            return

        min_y = min(p[1] for p in anchors)
        max_y = max(p[1] for p in anchors)

        top_points = [p for p in anchors if p[1] == min_y]
        bottom_points = [p for p in anchors if p[1] == max_y]

        if not top_points or not bottom_points:
            return

        # Source path edge widths (in path coordinates) — from anchors only
        source_top_width_path = max(p[0] for p in top_points) - min(p[0] for p in top_points)
        source_bottom_width_path = max(p[0] for p in bottom_points) - min(p[0] for p in bottom_points)

        # Source path edge centers
        source_top_center = (max(p[0] for p in top_points) + min(p[0] for p in top_points)) / 2
        source_bottom_center = (max(p[0] for p in bottom_points) + min(p[0] for p in bottom_points)) / 2

        if source_top_width_path == 0:
            source_top_width_path = path_w
        if source_bottom_width_path == 0:
            source_bottom_width_path = path_w

        # Convert target widths from EMU to path coordinate scale
        # The path_w corresponds to source_group_width in EMU
        emu_to_path = path_w / source_group_width if source_group_width else 1

        target_top_width_path = target_top_width * emu_to_path
        target_bottom_width_path = target_bottom_width * emu_to_path

        # Calculate scale factors for top and bottom
        top_scale = target_top_width_path / source_top_width_path if source_top_width_path else 1
        bottom_scale = target_bottom_width_path / source_bottom_width_path if source_bottom_width_path else 1

        # New path width based on target top width
        new_path_w = int(target_top_width_path)
        new_path_center = new_path_w / 2

        # Update path width attribute
        path.set('w', str(new_path_w))

        # Build a set of control point elements for Bug Fix #2 (no clamping)
        control_pt_set = set()
        for cmd in path:
            tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
            pts = cmd.findall('a:pt', NS)
            if tag == 'cubicBezTo' and len(pts) >= 3:
                control_pt_set.add(id(pts[0]))
                control_pt_set.add(id(pts[1]))
            elif tag == 'quadBezTo' and len(pts) >= 2:
                control_pt_set.add(id(pts[0]))

        # Transform all vertices
        for pt in all_pts:
            old_x = int(pt.get('x', '0'))
            old_y = int(pt.get('y', '0'))

            # Calculate interpolation factor based on Y position
            # t = 0 at top, t = 1 at bottom
            if max_y != min_y:
                t = (old_y - min_y) / (max_y - min_y)
            else:
                t = 0
            t = max(0, min(1, t))  # Clamp t to [0, 1]

            # Interpolate the scale factor
            scale = top_scale + t * (bottom_scale - top_scale)

            # Interpolate the source center
            source_center = source_top_center + t * (source_bottom_center - source_top_center)

            # Scale X around the interpolated center, then recenter to new path
            # First, find position relative to source center at this Y level
            rel_x = old_x - source_center

            # Scale it
            scaled_rel_x = rel_x * scale

            # Position relative to new center
            new_x = int(new_path_center + scaled_rel_x)

            # Bug Fix #2: Only clamp anchor points, NOT Bezier control points.
            # Control points can legitimately exceed path bounds to create
            # outward-bowing curves. Clamping them flattens/distorts the curves.
            is_control_point = id(pt) in control_pt_set
            if not is_control_point:
                new_x = max(0, min(new_path_w, new_x))

            pt.set('x', str(new_x))

    def _fix_group_coordinate_space(self, shape_xml: etree._Element):
        """
        Force chExt = ext and chOff = off for 1:1 coordinate mapping.

        After _transform_paths_edge_aware positions children in the target space
        and _update_group_transform sets the outer ext, chExt may have been
        double-scaled. This method ensures PowerPoint renders children at
        exactly their specified coordinates with no additional scaling.
        """
        grp_sp_pr = shape_xml.find('p:grpSpPr', NS)
        if grp_sp_pr is None:
            return

        xfrm = grp_sp_pr.find('a:xfrm', NS)
        if xfrm is None:
            return

        off = xfrm.find('a:off', NS)
        ext = xfrm.find('a:ext', NS)
        ch_off = xfrm.find('a:chOff', NS)
        ch_ext = xfrm.find('a:chExt', NS)

        if ext is not None and ch_ext is not None:
            ch_ext.set('cx', ext.get('cx'))
            ch_ext.set('cy', ext.get('cy'))

        if off is not None and ch_off is not None:
            ch_off.set('x', off.get('x'))
            ch_off.set('y', off.get('y'))

    def _update_group_transform(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int,
        width: int,
        height: int
    ):
        """
        Update the group's position and size, adjusting child coordinate space.
        """

        # Check if this is a group
        grp_sp_pr = shape_xml.find('p:grpSpPr', NS)

        if grp_sp_pr is not None:
            xfrm = grp_sp_pr.find('a:xfrm', NS)
            if xfrm is not None:
                # Get original values
                off = xfrm.find('a:off', NS)
                ext = xfrm.find('a:ext', NS)
                ch_off = xfrm.find('a:chOff', NS)
                ch_ext = xfrm.find('a:chExt', NS)

                orig_width = int(ext.get('cx', '0')) if ext is not None else width
                orig_height = int(ext.get('cy', '0')) if ext is not None else height

                # Calculate scale
                scale_x = width / orig_width if orig_width else 1
                scale_y = height / orig_height if orig_height else 1

                # Update group position
                if off is not None:
                    off.set('x', str(x))
                    off.set('y', str(y))

                # Update group extent
                if ext is not None:
                    ext.set('cx', str(width))
                    ext.set('cy', str(height))

                # Update child coordinate space
                if ch_ext is not None:
                    orig_ch_cx = int(ch_ext.get('cx', '0'))
                    orig_ch_cy = int(ch_ext.get('cy', '0'))
                    ch_ext.set('cx', str(int(orig_ch_cx * scale_x)))
                    ch_ext.set('cy', str(int(orig_ch_cy * scale_y)))

                if ch_off is not None:
                    # Keep child offset centered
                    orig_ch_off_x = int(ch_off.get('x', '0'))
                    orig_ch_off_y = int(ch_off.get('y', '0'))
                    ch_off.set('x', str(int(orig_ch_off_x * scale_x)))
                    ch_off.set('y', str(int(orig_ch_off_y * scale_y)))

        else:
            # Single shape - just update transform
            self._update_transform(shape_xml, x, y, width, height)

    def _update_group_transform_preserve_geometry(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int,
        width: int,
        height: int,
        source_width: int,
        source_height: int
    ):
        """
        Update group transform while PRESERVING path geometry.

        This method ONLY updates:
        - a:off (group position on slide)
        - a:ext (group bounding box size)
        - a:chOff (child coordinate offset) - scaled proportionally
        - a:chExt (child coordinate extent) - scaled proportionally

        It does NOT modify:
        - Path vertices (a:pt x/y)
        - Path dimensions (a:path w/h)
        - Bezier control points
        - Guide definitions (a:gdLst)

        PowerPoint's rendering engine will scale the normalized path coordinates
        to fit the new shape dimensions automatically.
        """

        # Check if this is a group
        grp_sp_pr = shape_xml.find('p:grpSpPr', NS)

        if grp_sp_pr is not None:
            xfrm = grp_sp_pr.find('a:xfrm', NS)
            if xfrm is not None:
                # Get original values
                off = xfrm.find('a:off', NS)
                ext = xfrm.find('a:ext', NS)
                ch_off = xfrm.find('a:chOff', NS)
                ch_ext = xfrm.find('a:chExt', NS)

                orig_width = int(ext.get('cx', '0')) if ext is not None else source_width
                orig_height = int(ext.get('cy', '0')) if ext is not None else source_height

                # Calculate scale factors
                scale_x = width / orig_width if orig_width else 1
                scale_y = height / orig_height if orig_height else 1

                # Update group position (where it sits on the slide)
                if off is not None:
                    off.set('x', str(x))
                    off.set('y', str(y))

                # Update group extent (bounding box size)
                if ext is not None:
                    ext.set('cx', str(width))
                    ext.set('cy', str(height))

                # Update child coordinate space PROPORTIONALLY
                # This is critical: chOff and chExt define the coordinate system
                # that children are positioned within. We scale them to match
                # the new group size, preserving the relative positions.
                if ch_ext is not None:
                    orig_ch_cx = int(ch_ext.get('cx', '0'))
                    orig_ch_cy = int(ch_ext.get('cy', '0'))
                    ch_ext.set('cx', str(int(orig_ch_cx * scale_x)))
                    ch_ext.set('cy', str(int(orig_ch_cy * scale_y)))

                if ch_off is not None:
                    orig_ch_off_x = int(ch_off.get('x', '0'))
                    orig_ch_off_y = int(ch_off.get('y', '0'))
                    # Scale child offset proportionally to maintain relative positioning
                    ch_off.set('x', str(int(orig_ch_off_x * scale_x)))
                    ch_off.set('y', str(int(orig_ch_off_y * scale_y)))

                # Also scale the child shape transforms within the group
                # to maintain their relative positions in the new coordinate space
                for child_sp in shape_xml.findall('p:sp', NS):
                    self._scale_child_transform_only(child_sp, scale_x, scale_y)

        else:
            # Single shape - update transform only, NOT path data
            self._update_single_shape_transform_preserve_geometry(
                shape_xml, x, y, width, height
            )

    def _scale_child_transform_only(
        self,
        child_sp: etree._Element,
        scale_x: float,
        scale_y: float
    ):
        """
        Scale only the transform of a child shape, NOT its path data.

        Updates position and size within the group coordinate space,
        but leaves path vertices untouched for PowerPoint to scale.
        """
        sp_pr = child_sp.find('p:spPr', NS)
        if sp_pr is None:
            return

        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is not None:
            # Scale position within group
            off = xfrm.find('a:off', NS)
            if off is not None:
                old_x = int(off.get('x', '0'))
                old_y = int(off.get('y', '0'))
                off.set('x', str(int(old_x * scale_x)))
                off.set('y', str(int(old_y * scale_y)))

            # Scale size
            ext = xfrm.find('a:ext', NS)
            if ext is not None:
                old_cx = int(ext.get('cx', '0'))
                old_cy = int(ext.get('cy', '0'))
                ext.set('cx', str(int(old_cx * scale_x)))
                ext.set('cy', str(int(old_cy * scale_y)))

        # DO NOT touch:
        # - a:path w/h attributes
        # - a:pt vertices
        # - Bezier control points
        # The path is in normalized coordinates - PowerPoint scales it to fit

    def _update_single_shape_transform_preserve_geometry(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int,
        width: int,
        height: int
    ):
        """
        Update a single shape's transform without modifying path data.
        """
        sp_pr = shape_xml.find('p:spPr', NS)
        if sp_pr is None:
            return

        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is not None:
            # Update position
            off = xfrm.find('a:off', NS)
            if off is not None:
                off.set('x', str(x))
                off.set('y', str(y))
            else:
                off = etree.SubElement(xfrm, '{%s}off' % NS['a'])
                off.set('x', str(x))
                off.set('y', str(y))

            # Update size
            ext = xfrm.find('a:ext', NS)
            if ext is not None:
                ext.set('cx', str(width))
                ext.set('cy', str(height))
            else:
                ext = etree.SubElement(xfrm, '{%s}ext' % NS['a'])
                ext.set('cx', str(width))
                ext.set('cy', str(height))

        # DO NOT modify path data - let PowerPoint scale it

    def _update_group_position(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int
    ):
        """
        Update only the position of a group, keeping size and internal structure.
        """

        # Update group transform
        grp_sp_pr = shape_xml.find('p:grpSpPr', NS)

        if grp_sp_pr is not None:
            xfrm = grp_sp_pr.find('a:xfrm', NS)
            if xfrm is not None:
                # Get current values
                off = xfrm.find('a:off', NS)
                ch_off = xfrm.find('a:chOff', NS)

                if off is not None:
                    old_x = int(off.get('x', '0'))
                    old_y = int(off.get('y', '0'))

                    # Calculate delta
                    dx = x - old_x
                    dy = y - old_y

                    # Update group position
                    off.set('x', str(x))
                    off.set('y', str(y))

                    # Update child coordinate offset by same delta
                    if ch_off is not None:
                        ch_old_x = int(ch_off.get('x', '0'))
                        ch_old_y = int(ch_off.get('y', '0'))
                        ch_off.set('x', str(ch_old_x + dx))
                        ch_off.set('y', str(ch_old_y + dy))

        else:
            # Single shape - just update position
            self._update_position(shape_xml, x, y)

    def _scale_group_proportionally(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int,
        width: int,
        height: int,
        scale: float
    ):
        """
        Scale a group shape proportionally by updating all transforms.
        This preserves the internal structure while changing size.
        """

        # Check if this is a group
        grp_sp_pr = shape_xml.find('p:grpSpPr', NS)

        if grp_sp_pr is not None:
            xfrm = grp_sp_pr.find('a:xfrm', NS)
            if xfrm is not None:
                # Get original child coordinate space
                ch_off = xfrm.find('a:chOff', NS)
                ch_ext = xfrm.find('a:chExt', NS)

                orig_ch_off_x = int(ch_off.get('x', '0')) if ch_off is not None else 0
                orig_ch_off_y = int(ch_off.get('y', '0')) if ch_off is not None else 0
                orig_ch_ext_cx = int(ch_ext.get('cx', '0')) if ch_ext is not None else width
                orig_ch_ext_cy = int(ch_ext.get('cy', '0')) if ch_ext is not None else height

                # Update group position and size
                off = xfrm.find('a:off', NS)
                ext = xfrm.find('a:ext', NS)

                if off is not None:
                    off.set('x', str(x))
                    off.set('y', str(y))

                if ext is not None:
                    ext.set('cx', str(width))
                    ext.set('cy', str(height))

                # Scale child coordinate space proportionally
                if ch_ext is not None:
                    ch_ext.set('cx', str(int(orig_ch_ext_cx * scale)))
                    ch_ext.set('cy', str(int(orig_ch_ext_cy * scale)))

                # Scale child offset to keep centered
                if ch_off is not None:
                    # Calculate new offset to keep children centered
                    center_x = orig_ch_off_x + orig_ch_ext_cx / 2
                    new_ch_ext_cx = int(orig_ch_ext_cx * scale)
                    new_ch_off_x = int(center_x - new_ch_ext_cx / 2)

                    ch_off.set('x', str(new_ch_off_x))
                    ch_off.set('cy', str(int(orig_ch_ext_cy * scale)))

            # Scale each child shape
            for child_sp in shape_xml.findall('p:sp', NS):
                self._scale_child_proportionally(child_sp, scale)

        else:
            # Single shape - just update transform
            self._update_transform(shape_xml, x, y, width, height)

    def _scale_child_proportionally(self, child_sp: etree._Element, scale: float):
        """Scale a child shape within a group proportionally."""

        sp_pr = child_sp.find('p:spPr', NS)
        if sp_pr is None:
            return

        xfrm = sp_pr.find('a:xfrm', NS)
        if xfrm is not None:
            off = xfrm.find('a:off', NS)
            ext = xfrm.find('a:ext', NS)

            if off is not None:
                old_x = int(off.get('x', '0'))
                old_y = int(off.get('y', '0'))
                off.set('x', str(int(old_x * scale)))
                off.set('y', str(int(old_y * scale)))

            if ext is not None:
                old_cx = int(ext.get('cx', '0'))
                old_cy = int(ext.get('cy', '0'))
                ext.set('cx', str(int(old_cx * scale)))
                ext.set('cy', str(int(old_cy * scale)))

        # Scale path dimensions
        for path in sp_pr.findall('.//a:path', NS):
            old_w = int(path.get('w', '1000'))
            old_h = int(path.get('h', '1000'))
            path.set('w', str(int(old_w * scale)))
            path.set('h', str(int(old_h * scale)))

            # Scale all path vertices
            for pt in path.findall('.//a:pt', NS):
                old_x = int(pt.get('x', '0'))
                old_y = int(pt.get('y', '0'))
                pt.set('x', str(int(old_x * scale)))
                pt.set('y', str(int(old_y * scale)))

    def _transform_with_scaling(
        self,
        rules: ScalingRules,
        dimensions: List[Dict],
        stage_names: List[str] = None
    ) -> List[str]:
        """
        Transform shapes by uniformly scaling.
        Used for chevrons, rectangles, etc.
        """

        output_xmls = []

        for i, dim in enumerate(dimensions):
            # Get source shape
            source_idx = dim.get('source_index', 0)
            source_shape = rules.source_shapes[source_idx]

            # Clone the XML
            shape_xml = self._clone_xml(source_shape.xml_element)

            # Calculate scale factors
            width_scale = dim['width'] / source_shape.width if source_shape.width else 1
            height_scale = dim['height'] / source_shape.height if source_shape.height else 1

            # Scale all paths uniformly
            self._scale_all_paths(shape_xml, width_scale, height_scale)

            # Update position and size
            self._update_transform(
                shape_xml,
                dim['x'],
                dim['y'],
                dim['width'],
                dim['height']
            )

            # Update shape name
            name = stage_names[i] if stage_names and i < len(stage_names) else f'Element {i + 1}'
            self._update_name(shape_xml, name)

            output_xmls.append(etree.tostring(shape_xml, encoding='unicode'))

        return output_xmls

    def _transform_with_position(
        self,
        rules: ScalingRules,
        dimensions: List[Dict],
        stage_names: List[str] = None
    ) -> List[str]:
        """
        Transform shapes by repositioning only.
        Preserves original shape size.
        """

        output_xmls = []

        for i, dim in enumerate(dimensions):
            # Get source shape
            source_idx = dim.get('source_index', 0)
            source_shape = rules.source_shapes[source_idx]

            # Clone the XML
            shape_xml = self._clone_xml(source_shape.xml_element)

            # Update position only (keep original size)
            self._update_position(shape_xml, dim['x'], dim['y'])

            # Update shape name
            name = stage_names[i] if stage_names and i < len(stage_names) else f'Element {i + 1}'
            self._update_name(shape_xml, name)

            output_xmls.append(etree.tostring(shape_xml, encoding='unicode'))

        return output_xmls

    def _transform_with_distribution(
        self,
        rules: ScalingRules,
        dimensions: List[Dict],
        stage_names: List[str] = None
    ) -> List[str]:
        """
        Transform shapes with equal distribution.
        Used for timelines, marker patterns.
        """

        # Same as position-only but recalculated for even spacing
        return self._transform_with_position(rules, dimensions, stage_names)

    def _clone_xml(self, element) -> etree._Element:
        """Create a deep copy of an XML element."""
        return deepcopy(element)

    def _transform_all_paths(
        self,
        shape_xml: etree._Element,
        source_width: int,
        target_width: int,
        rules: ScalingRules
    ):
        """
        Transform all path vertices in a shape/group.
        Scales X coordinates around center while preserving Y.
        For groups, also updates child shape positions and sizes.
        """

        scale = target_width / source_width if source_width else 1
        source_center = source_width / 2
        target_center = target_width / 2

        # Check if this is a group (p:grpSp)
        is_group = shape_xml.tag.endswith('grpSp')

        if is_group:
            # For groups, we need to:
            # 1. Update the group's child coordinate space (chExt)
            # 2. Scale each child shape's position and size
            # 3. Transform paths within each child

            # Update group child extents
            grp_sp_pr = shape_xml.find('p:grpSpPr', NS)
            if grp_sp_pr is not None:
                xfrm = grp_sp_pr.find('a:xfrm', NS)
                if xfrm is not None:
                    # Update chOff (child offset) - scale X around center
                    ch_off = xfrm.find('a:chOff', NS)
                    if ch_off is not None:
                        old_x = int(ch_off.get('x', '0'))
                        new_x = int((old_x - source_center) * scale + target_center)
                        ch_off.set('x', str(new_x))

                    # Update chExt (child extent)
                    ch_ext = xfrm.find('a:chExt', NS)
                    if ch_ext is not None:
                        ch_ext.set('cx', str(target_width))

            # Process each child shape in the group
            for child_sp in shape_xml.findall('p:sp', NS):
                self._transform_child_shape(child_sp, source_width, target_width, scale, source_center, target_center, rules)

        else:
            # Single shape - just transform paths
            paths = shape_xml.findall('.//a:path', NS)

            for path in paths:
                path_width = int(path.get('w', '1000'))
                new_path_width = int(path_width * scale)

                path.set('w', str(new_path_width))
                self._transform_path_vertices(path, path_width, new_path_width, rules)

    def _transform_child_shape(
        self,
        child_sp: etree._Element,
        source_width: int,
        target_width: int,
        scale: float,
        source_center: float,
        target_center: float,
        rules: ScalingRules
    ):
        """Transform a child shape within a group."""

        # Update the child's position and size
        sp_pr = child_sp.find('p:spPr', NS)
        if sp_pr is not None:
            xfrm = sp_pr.find('a:xfrm', NS)
            if xfrm is not None:
                # Scale offset (position within group)
                off = xfrm.find('a:off', NS)
                if off is not None:
                    old_x = int(off.get('x', '0'))
                    # Scale X position around center
                    new_x = int((old_x - source_center) * scale + target_center)
                    off.set('x', str(new_x))

                # Scale extent (size)
                ext = xfrm.find('a:ext', NS)
                if ext is not None:
                    old_cx = int(ext.get('cx', '0'))
                    new_cx = int(old_cx * scale)
                    ext.set('cx', str(new_cx))

            # Transform paths within this child shape
            for path in sp_pr.findall('.//a:path', NS):
                path_width = int(path.get('w', '1000'))
                new_path_width = int(path_width * scale)

                path.set('w', str(new_path_width))
                self._transform_path_vertices(path, path_width, new_path_width, rules)

    def _transform_path_vertices(
        self,
        path: etree._Element,
        source_width: int,
        target_width: int,
        rules: ScalingRules
    ):
        """
        Transform all vertices in a path element.
        Scales X coordinates around center.
        """

        source_center = source_width / 2
        target_center = target_width / 2
        scale = target_width / source_width if source_width else 1

        # Transform all point elements (a:pt)
        for pt in path.findall('.//a:pt', NS):
            old_x = int(pt.get('x', '0'))

            # Scale around center: (x - center) * scale + new_center
            new_x = int((old_x - source_center) * scale + target_center)
            pt.set('x', str(new_x))

            # Y coordinates unchanged for horizontal scaling
            if rules.transform_y_coordinates:
                # If needed, scale Y too (for uniform scaling)
                old_y = int(pt.get('y', '0'))
                new_y = int(old_y * scale)
                pt.set('y', str(new_y))

    def _scale_all_paths(
        self,
        shape_xml: etree._Element,
        width_scale: float,
        height_scale: float
    ):
        """
        Scale all paths uniformly.
        Used for clone-and-scale method.
        """

        paths = shape_xml.findall('.//a:path', NS)

        for path in paths:
            path_width = int(path.get('w', '1000'))
            path_height = int(path.get('h', '1000'))

            # Update path dimensions
            new_path_width = int(path_width * width_scale)
            new_path_height = int(path_height * height_scale)
            path.set('w', str(new_path_width))
            path.set('h', str(new_path_height))

            # Scale all points
            for pt in path.findall('.//a:pt', NS):
                old_x = int(pt.get('x', '0'))
                old_y = int(pt.get('y', '0'))
                pt.set('x', str(int(old_x * width_scale)))
                pt.set('y', str(int(old_y * height_scale)))

    def _update_transform(
        self,
        shape_xml: etree._Element,
        x: int,
        y: int,
        width: int,
        height: int
    ):
        """
        Update the shape's transform (position and size).
        Handles both single shapes and groups.
        """

        # Find xfrm element (could be at different levels for groups)
        xfrms = shape_xml.findall('.//a:xfrm', NS)

        if not xfrms:
            # Try p:xfrm for groups
            xfrms = shape_xml.findall('.//p:xfrm', NS)

        if not xfrms:
            return

        # Update the first (top-level) transform
        xfrm = xfrms[0]

        # Update offset
        off = xfrm.find('a:off', NS)
        if off is None:
            off = etree.SubElement(xfrm, '{%s}off' % NS['a'])
        off.set('x', str(x))
        off.set('y', str(y))

        # Update extent
        ext = xfrm.find('a:ext', NS)
        if ext is None:
            ext = etree.SubElement(xfrm, '{%s}ext' % NS['a'])
        ext.set('cx', str(width))
        ext.set('cy', str(height))

        # For groups, also update grpSpPr transform
        grp_xfrm = shape_xml.find('p:grpSpPr/a:xfrm', NS)
        if grp_xfrm is not None:
            grp_off = grp_xfrm.find('a:off', NS)
            if grp_off is not None:
                grp_off.set('x', str(x))
                grp_off.set('y', str(y))

            grp_ext = grp_xfrm.find('a:ext', NS)
            if grp_ext is not None:
                grp_ext.set('cx', str(width))
                grp_ext.set('cy', str(height))

    def _update_position(self, shape_xml: etree._Element, x: int, y: int):
        """Update only the position, keeping size."""

        xfrms = shape_xml.findall('.//a:xfrm', NS)
        if not xfrms:
            xfrms = shape_xml.findall('.//p:xfrm', NS)

        if not xfrms:
            return

        xfrm = xfrms[0]
        off = xfrm.find('a:off', NS)
        if off is not None:
            off.set('x', str(x))
            off.set('y', str(y))

    def _update_name(self, shape_xml: etree._Element, name: str):
        """Update the shape's name in nvSpPr/nvGrpSpPr."""

        # Try single shape
        nv_sp_pr = shape_xml.find('p:nvSpPr', NS)
        if nv_sp_pr is not None:
            c_nv_pr = nv_sp_pr.find('p:cNvPr', NS)
            if c_nv_pr is not None:
                c_nv_pr.set('name', name)
            return

        # Try group
        nv_grp_sp_pr = shape_xml.find('p:nvGrpSpPr', NS)
        if nv_grp_sp_pr is not None:
            c_nv_pr = nv_grp_sp_pr.find('p:cNvPr', NS)
            if c_nv_pr is not None:
                c_nv_pr.set('name', name)

    def update_text_content(
        self,
        shape_xml: etree._Element,
        text: str,
        paragraph_index: int = 0
    ):
        """
        Update text content in a shape.
        Preserves formatting while changing text.
        """

        # Find text body
        tx_body = shape_xml.find('.//p:txBody', NS)
        if tx_body is None:
            return

        # Find paragraphs
        paragraphs = tx_body.findall('a:p', NS)
        if not paragraphs or paragraph_index >= len(paragraphs):
            return

        p = paragraphs[paragraph_index]

        # Find text runs
        runs = p.findall('a:r', NS)
        if runs:
            # Update first run's text
            t = runs[0].find('a:t', NS)
            if t is not None:
                t.text = text
        else:
            # No runs, create one
            r = etree.SubElement(p, '{%s}r' % NS['a'])
            t = etree.SubElement(r, '{%s}t' % NS['a'])
            t.text = text

    def update_colors(
        self,
        shape_xml: etree._Element,
        colors: List[str],
        update_gradient: bool = True,
        update_solid: bool = True
    ):
        """
        Update colors in a shape while preserving effect structure.

        Args:
            shape_xml: The shape XML element
            colors: List of hex color codes (without #)
            update_gradient: Update gradient fill colors
            update_solid: Update solid fill colors
        """

        if not colors:
            return

        color_idx = 0

        if update_solid:
            # Update solid fills
            for solid in shape_xml.findall('.//a:solidFill/a:srgbClr', NS):
                if color_idx < len(colors):
                    solid.set('val', colors[color_idx])
                    color_idx += 1

        if update_gradient:
            # Update gradient stops
            for gs in shape_xml.findall('.//a:gsLst/a:gs', NS):
                srgb = gs.find('a:srgbClr', NS)
                if srgb is not None and color_idx < len(colors):
                    srgb.set('val', colors[color_idx])
                    color_idx += 1


def main():
    """CLI for testing shape transformation."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Transform shapes for scaling")
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=0, help='Slide index')
    parser.add_argument('--target', type=int, default=5, help='Target count')
    parser.add_argument('--output', help='Output file for transformed XML')

    args = parser.parse_args()

    from pattern_detector import PatternDetector
    from geometry_analyzer import GeometryAnalyzer
    from rule_inferencer import RuleInferencer

    # Pipeline
    detector = PatternDetector(args.pptx)
    groups = detector.detect_patterns(args.slide)

    if not groups:
        print("No pattern groups found")
        return

    geo_analyzer = GeometryAnalyzer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    inferencer = RuleInferencer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    transformer = ShapeTransformer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    # Process first group
    group = groups[0]
    analysis = geo_analyzer.analyze_group(group)
    rules = inferencer.infer_rules(analysis)
    dimensions = inferencer.calculate_target_dimensions(rules, args.target)

    # Transform
    xml_outputs = transformer.transform(rules, dimensions)

    print(f"Generated {len(xml_outputs)} transformed shapes")

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            for i, xml in enumerate(xml_outputs):
                f.write(f"<!-- Shape {i + 1} -->\n")
                f.write(xml)
                f.write("\n\n")
        print(f"Written to {args.output}")
    else:
        # Print summary
        for i, xml in enumerate(xml_outputs):
            print(f"Shape {i + 1}: {len(xml)} characters")


if __name__ == "__main__":
    main()
