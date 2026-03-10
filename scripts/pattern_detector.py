#!/usr/bin/env python3
"""
Pattern Detector - Automatic Repeating Element Detection

Finds groups of similar shapes in a PPTX slide without relying on naming conventions.
Uses structural similarity, aspect ratio matching, and path analysis.
"""

import sys
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Set, Any
from dataclasses import dataclass, field
from collections import defaultdict

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}


@dataclass
class ShapeBounds:
    """Bounding box of a shape in EMU coordinates."""
    x: int  # Left position
    y: int  # Top position
    width: int
    height: int
    name: str = ""
    shape_id: int = 0

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def center_x(self) -> int:
        return self.x + self.width // 2


@dataclass
class OuterContour:
    """True outer contour of the funnel, extracted from main shell bounding boxes."""
    # Left edge points: list of (x, y) tuples, sorted by y
    left_edge: List[Tuple[int, int]] = field(default_factory=list)
    # Right edge points: list of (x, y) tuples, sorted by y
    right_edge: List[Tuple[int, int]] = field(default_factory=list)
    # Width at each Y level
    width_at_y: Dict[int, int] = field(default_factory=dict)
    # Key measurements
    top_width: int = 0
    bottom_width: int = 0
    top_y: int = 0
    bottom_y: int = 0

    def interpolate_width(self, y: int) -> int:
        """Get interpolated width at a given Y position."""
        if not self.left_edge or not self.right_edge:
            return self.top_width

        if y <= self.top_y:
            return self.top_width
        if y >= self.bottom_y:
            return self.bottom_width

        # Linear interpolation
        t = (y - self.top_y) / (self.bottom_y - self.top_y)
        return int(self.top_width + t * (self.bottom_width - self.top_width))

    def get_left_x(self, y: int, center_x: int) -> int:
        """Get left edge X at a given Y position."""
        width = self.interpolate_width(y)
        return center_x - width // 2

    def get_right_x(self, y: int, center_x: int) -> int:
        """Get right edge X at a given Y position."""
        width = self.interpolate_width(y)
        return center_x + width // 2


@dataclass
class InfographicEnvelope:
    """Envelope constraints from a parent group containing the infographic."""
    parent_group: object  # python-pptx group shape
    name: str
    # Absolute position on slide
    x: int
    y: int
    width: int
    height: int
    # Child coordinate space
    child_offset_x: int
    child_offset_y: int
    child_extent_cx: int
    child_extent_cy: int
    # Derived constraints
    first_stage_width: int = 0
    last_stage_width: int = 0
    taper_ratio: float = 1.0
    stage_overlaps: List[int] = field(default_factory=list)
    # True outer contour (from main shell bounding boxes)
    outer_contour: Optional[OuterContour] = None
    # Main shell shapes for each stage (widest freeform in each stage group)
    main_shells: List[ShapeBounds] = field(default_factory=list)


@dataclass
class ShapeInfo:
    """Information about a single shape."""
    shape: object  # python-pptx shape object
    shape_id: int
    name: str
    shape_type: str
    left: int
    top: int
    width: int
    height: int
    aspect_ratio: float
    child_count: int  # For groups
    path_vertex_count: int  # For freeforms
    path_structure: str  # Simplified path structure for comparison
    xml_element: object
    # Relative position within parent group (if applicable)
    rel_x: int = 0
    rel_y: int = 0

    def __hash__(self):
        return self.shape_id


@dataclass
class ShapeGroup:
    """A group of similar shapes that repeat."""
    shapes: List[ShapeInfo] = field(default_factory=list)
    axis: str = 'vertical'  # vertical or horizontal
    pattern_type: str = 'unknown'  # trapezoid, chevron, rectangle, circle, etc.
    is_tapered: bool = False

    def add(self, shape: ShapeInfo):
        self.shapes.append(shape)
        self._update_axis()

    def _update_axis(self):
        """Determine if group is vertical or horizontal based on positions."""
        if len(self.shapes) < 2:
            return

        y_variance = self._variance([s.top for s in self.shapes])
        x_variance = self._variance([s.left for s in self.shapes])

        self.axis = 'vertical' if y_variance > x_variance else 'horizontal'

    def _variance(self, values: List[float]) -> float:
        if not values:
            return 0
        mean = sum(values) / len(values)
        return sum((v - mean) ** 2 for v in values) / len(values)

    def sort_by_position(self):
        """Sort shapes by position (top-to-bottom or left-to-right)."""
        if self.axis == 'vertical':
            self.shapes.sort(key=lambda s: s.top)
        else:
            self.shapes.sort(key=lambda s: s.left)


class PatternDetector:
    """Detects repeating patterns in PPTX slides."""

    # Similarity thresholds
    ASPECT_RATIO_TOLERANCE = 0.25  # 25% tolerance
    SIZE_TOLERANCE = 0.30  # 30% tolerance for width/height
    PATH_STRUCTURE_MATCH = True  # Require similar path structure

    def __init__(self, pptx_path: str = None, presentation: Presentation = None):
        """Initialize with either a path or existing presentation."""
        if presentation:
            self.prs = presentation
        elif pptx_path:
            self.prs = Presentation(pptx_path)
        else:
            raise ValueError("Must provide either pptx_path or presentation")

        self.slide_width = self.prs.slide_width
        self.slide_height = self.prs.slide_height
        self.envelope: Optional[InfographicEnvelope] = None

    def detect_infographic_envelope(self, slide_index: int = 0) -> Optional[InfographicEnvelope]:
        """
        Detect a parent group that contains the infographic stages.

        Looks for groups named "Full Infographic" or containing multiple "Stage N" children.
        Returns the envelope with all geometric constraints.
        """
        import re

        slide = self.prs.slides[slide_index]

        for shape in slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.GROUP:
                continue

            # Check if this is an infographic parent group
            is_infographic = (
                'Infographic' in shape.name or
                'Funnel' in shape.name or
                'Pyramid' in shape.name
            )

            # Or check if it contains multiple Stage shapes
            if not is_infographic:
                stage_children = [
                    s for s in shape.shapes
                    if re.match(r'^Stage\s+\d+\s+Shape', s.name, re.IGNORECASE)
                ]
                is_infographic = len(stage_children) >= 2

            if not is_infographic:
                continue

            # Extract envelope from this parent group
            elem = shape._element
            grp_sp_pr = elem.find('p:grpSpPr', NS)
            if grp_sp_pr is None:
                continue

            xfrm = grp_sp_pr.find('a:xfrm', NS)
            if xfrm is None:
                continue

            ch_off = xfrm.find('a:chOff', NS)
            ch_ext = xfrm.find('a:chExt', NS)

            if ch_off is None or ch_ext is None:
                continue

            # Create envelope
            envelope = InfographicEnvelope(
                parent_group=shape,
                name=shape.name,
                x=shape.left,
                y=shape.top,
                width=shape.width,
                height=shape.height,
                child_offset_x=int(ch_off.get('x')),
                child_offset_y=int(ch_off.get('y')),
                child_extent_cx=int(ch_ext.get('cx')),
                child_extent_cy=int(ch_ext.get('cy'))
            )

            # Extract stage geometry from children
            stage_shapes = []
            for child in shape.shapes:
                if re.match(r'^Stage\s+\d+\s+Shape', child.name, re.IGNORECASE):
                    stage_shapes.append({
                        'name': child.name,
                        'width': child.width,
                        'height': child.height,
                        'top': child.top,
                        'left': child.left,
                        'rel_y': child.top - envelope.child_offset_y,
                        'shape': child
                    })

            # Sort by position
            stage_shapes.sort(key=lambda s: s['rel_y'])

            if stage_shapes:
                envelope.first_stage_width = stage_shapes[0]['width']
                envelope.last_stage_width = stage_shapes[-1]['width']
                envelope.taper_ratio = envelope.last_stage_width / envelope.first_stage_width

                # Calculate overlaps between stages
                for i in range(len(stage_shapes) - 1):
                    curr = stage_shapes[i]
                    next_s = stage_shapes[i + 1]
                    curr_bottom = curr['rel_y'] + curr['height']
                    next_top = next_s['rel_y']
                    overlap = curr_bottom - next_top  # Positive = overlap
                    envelope.stage_overlaps.append(overlap)

                # Extract main shell shapes and build outer contour
                main_shells, outer_contour = self._extract_outer_contour(stage_shapes)
                envelope.main_shells = main_shells
                envelope.outer_contour = outer_contour

                # Update first/last width from true contour
                if outer_contour.top_width > 0:
                    envelope.first_stage_width = outer_contour.top_width
                if outer_contour.bottom_width > 0:
                    envelope.last_stage_width = outer_contour.bottom_width
                    envelope.taper_ratio = outer_contour.bottom_width / outer_contour.top_width

            self.envelope = envelope
            return envelope

        return None

    def _extract_outer_contour(
        self,
        stage_shapes: List[Dict]
    ) -> Tuple[List[ShapeBounds], OuterContour]:
        """
        Extract the true outer contour from main shell shape bounding boxes.

        Each stage group contains multiple freeform shapes:
        - Main shell (widest) - defines the outer funnel edge at TOP of stage
        - Interior ellipse bands - narrower, define the BOTTOM edge of funnel

        The outer contour is built from:
        - TOP width: widest freeform in FIRST stage (shell bounding box)
        - BOTTOM width: NARROWEST freeform in LAST stage (interior band)

        This correctly captures the funnel taper from 4,327,525 to 2,401,888 EMU.
        """
        main_shells = []
        contour = OuterContour()

        # Track the true bottom width (narrowest freeform in last stage)
        true_bottom_width = 0
        num_stages = len(stage_shapes)

        for idx, stage_data in enumerate(stage_shapes):
            stage_group = stage_data['shape']
            is_last_stage = (idx == num_stages - 1)

            if not hasattr(stage_group, 'shapes'):
                # Not a group, use the shape itself
                shell_bounds = ShapeBounds(
                    x=stage_data['left'],
                    y=stage_data['top'],
                    width=stage_data['width'],
                    height=stage_data['height'],
                    name=stage_data['name']
                )
                main_shells.append(shell_bounds)
                if is_last_stage:
                    true_bottom_width = stage_data['width']
                continue

            # Find the main shell shape (widest freeform in this stage group)
            widest_shape = None
            widest_width = 0
            narrowest_width = float('inf')

            for child in stage_group.shapes:
                # Look for freeform shapes
                if 'Freeform' in child.name or child.shape_type.name == 'FREEFORM':
                    child_width = child.width
                    if child_width > widest_width:
                        widest_width = child_width
                        widest_shape = child
                    # Track narrowest for last stage (interior band = true bottom)
                    if child_width > 0 and child_width < narrowest_width:
                        narrowest_width = child_width

            if widest_shape:
                # Use the widest freeform as the main shell
                shell_bounds = ShapeBounds(
                    x=widest_shape.left,
                    y=widest_shape.top,
                    width=widest_shape.width,
                    height=widest_shape.height,
                    name=widest_shape.name,
                    shape_id=widest_shape.shape_id
                )
                main_shells.append(shell_bounds)
            else:
                # Fallback: use the stage group itself
                shell_bounds = ShapeBounds(
                    x=stage_data['left'],
                    y=stage_data['top'],
                    width=stage_data['width'],
                    height=stage_data['height'],
                    name=stage_data['name']
                )
                main_shells.append(shell_bounds)

            # For last stage: true bottom width = narrowest freeform (interior band)
            if is_last_stage and narrowest_width < float('inf'):
                true_bottom_width = int(narrowest_width)

        # Sort main shells by Y position
        main_shells.sort(key=lambda s: s.y)

        if not main_shells:
            return main_shells, contour

        # Build outer contour from main shell bounding boxes
        # Each shell contributes corner points to the left/right edges
        left_edge = []
        right_edge = []

        for shell in main_shells:
            # Top corners of this shell
            left_edge.append((shell.x, shell.y))
            right_edge.append((shell.right, shell.y))

            # Bottom corners of this shell
            left_edge.append((shell.x, shell.bottom))
            right_edge.append((shell.right, shell.bottom))

            # Record width at this Y level
            contour.width_at_y[shell.y] = shell.width
            contour.width_at_y[shell.bottom] = shell.width

        # Sort edges by Y position
        left_edge.sort(key=lambda p: p[1])
        right_edge.sort(key=lambda p: p[1])

        contour.left_edge = left_edge
        contour.right_edge = right_edge

        # Set key measurements
        contour.top_y = main_shells[0].y
        contour.bottom_y = main_shells[-1].bottom
        contour.top_width = main_shells[0].width
        # Use TRUE bottom width from narrowest freeform in last stage
        contour.bottom_width = true_bottom_width if true_bottom_width > 0 else main_shells[-1].width

        return main_shells, contour

    def detect_patterns(self, slide_index: int = 0) -> List[ShapeGroup]:
        """Detect all repeating patterns in a slide."""

        slide = self.prs.slides[slide_index]

        # First, try to detect an infographic envelope (parent group)
        envelope = self.detect_infographic_envelope(slide_index)

        # Extract shape info - from envelope if found, otherwise from slide
        if envelope:
            shapes = self._extract_shapes_from_group(envelope.parent_group)
        else:
            shapes = self._extract_shapes(slide)

        # First try semantic name-based detection (most reliable)
        semantic_groups = self._find_semantic_groups(shapes)

        # Then find structurally similar groups
        structural_groups = self._find_similar_groups(shapes)

        # Merge results, preferring semantic groups
        groups = self._merge_groups(semantic_groups, structural_groups)

        # Classify each group's pattern type
        for group in groups:
            group.pattern_type = self._classify_pattern(group)
            group.is_tapered = self._detect_taper(group)

        return groups

    def _extract_shapes_from_group(self, parent_group) -> List[ShapeInfo]:
        """Extract ShapeInfo from children of a parent group."""
        shapes = []

        # Get child coordinate offset for relative positioning
        envelope = self.envelope
        ch_off_x = envelope.child_offset_x if envelope else 0
        ch_off_y = envelope.child_offset_y if envelope else 0

        for shape in parent_group.shapes:
            info = self._analyze_shape(shape)
            if info:
                # Calculate relative position within group
                info.rel_x = info.left - ch_off_x
                info.rel_y = info.top - ch_off_y
                shapes.append(info)

        return shapes

    def _find_semantic_groups(self, shapes: List[ShapeInfo]) -> List[ShapeGroup]:
        """Find groups based on semantic naming patterns like 'Stage N Shape'."""
        import re

        # Group shapes by naming pattern
        pattern_groups = defaultdict(list)

        for shape in shapes:
            name = shape.name

            # Check for "Stage N" pattern
            stage_match = re.match(r'^(Stage)\s+(\d+)\s+(.+)$', name, re.IGNORECASE)
            if stage_match:
                prefix = stage_match.group(1)
                suffix = stage_match.group(3)
                pattern_key = f"{prefix} N {suffix}"
                pattern_groups[pattern_key].append(shape)
                continue

            # Check for numbered suffix pattern "Name N"
            num_match = re.match(r'^(.+)\s+(\d+)$', name)
            if num_match:
                prefix = num_match.group(1)
                pattern_key = f"{prefix} N"
                pattern_groups[pattern_key].append(shape)

        # Convert to ShapeGroups
        groups = []
        for pattern_key, shapes_list in pattern_groups.items():
            if len(shapes_list) > 1:
                group = ShapeGroup()

                # Sort by stage number (extract from name)
                def get_stage_num(s):
                    match = re.search(r'Stage\s+(\d+)', s.name, re.IGNORECASE)
                    if match:
                        return int(match.group(1))
                    match = re.search(r'(\d+)$', s.name)
                    if match:
                        return int(match.group(1))
                    return 0

                shapes_list.sort(key=get_stage_num)

                for s in shapes_list:
                    group.add(s)

                group.sort_by_position()
                groups.append(group)

        return groups

    def _merge_groups(
        self,
        semantic_groups: List[ShapeGroup],
        structural_groups: List[ShapeGroup]
    ) -> List[ShapeGroup]:
        """Merge semantic and structural groups, avoiding duplicates."""

        # Track shapes already in semantic groups
        semantic_shape_ids = set()
        for group in semantic_groups:
            for shape in group.shapes:
                semantic_shape_ids.add(shape.shape_id)

        # Add structural groups that don't overlap
        merged = list(semantic_groups)

        for struct_group in structural_groups:
            # Check if any shape already in semantic group
            overlap = any(s.shape_id in semantic_shape_ids for s in struct_group.shapes)
            if not overlap:
                merged.append(struct_group)

        return merged

    def _extract_shapes(self, slide) -> List[ShapeInfo]:
        """Extract information about all shapes in a slide."""
        shapes = []

        for shape in slide.shapes:
            info = self._analyze_shape(shape)
            if info:
                shapes.append(info)

        return shapes

    def _analyze_shape(self, shape) -> Optional[ShapeInfo]:
        """Analyze a single shape and return ShapeInfo."""

        try:
            shape_type = self._get_shape_type_str(shape)

            # Get dimensions
            left = shape.left
            top = shape.top
            width = shape.width
            height = shape.height

            if width == 0 or height == 0:
                return None

            aspect_ratio = width / height

            # Count children for groups
            child_count = 0
            if hasattr(shape, 'shapes'):
                child_count = len(list(shape.shapes))

            # Analyze path for freeforms
            path_vertex_count = 0
            path_structure = ''

            if shape_type in ('freeform', 'group'):
                path_vertex_count, path_structure = self._analyze_paths(shape._element)

            return ShapeInfo(
                shape=shape,
                shape_id=shape.shape_id,
                name=shape.name,
                shape_type=shape_type,
                left=left,
                top=top,
                width=width,
                height=height,
                aspect_ratio=aspect_ratio,
                child_count=child_count,
                path_vertex_count=path_vertex_count,
                path_structure=path_structure,
                xml_element=shape._element
            )
        except Exception as e:
            print(f"Warning: Could not analyze shape {shape.name}: {e}")
            return None

    def _get_shape_type_str(self, shape) -> str:
        """Get shape type as string."""
        if hasattr(shape, 'shapes'):
            return 'group'

        shape_type = shape.shape_type
        if shape_type == MSO_SHAPE_TYPE.FREEFORM:
            return 'freeform'
        elif shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
            return 'auto_shape'
        elif shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
            return 'text_box'
        elif shape_type == MSO_SHAPE_TYPE.LINE:
            return 'line'
        elif shape_type == MSO_SHAPE_TYPE.PICTURE:
            return 'picture'
        else:
            return str(shape_type).replace('MSO_SHAPE_TYPE.', '').lower()

    def _analyze_paths(self, element) -> Tuple[int, str]:
        """Analyze freeform paths in an element."""

        total_vertices = 0
        structure_parts = []

        # Find all path elements
        paths = element.findall('.//a:path', NS)

        for path in paths:
            path_w = path.get('w', '0')
            path_h = path.get('h', '0')

            # Count different path commands
            move_count = len(path.findall('a:moveTo', NS))
            line_count = len(path.findall('a:lnTo', NS))
            curve_count = len(path.findall('a:cubicBezTo', NS))
            close_count = len(path.findall('a:close', NS))

            # Count total points
            pts = path.findall('.//a:pt', NS)
            total_vertices += len(pts)

            # Create structure signature
            structure_parts.append(f"M{move_count}L{line_count}C{curve_count}Z{close_count}")

        return total_vertices, '|'.join(structure_parts)

    def _find_similar_groups(self, shapes: List[ShapeInfo]) -> List[ShapeGroup]:
        """Find groups of similar shapes."""

        groups = []
        used: Set[int] = set()

        # Sort shapes by type first for efficiency
        shapes_by_type = defaultdict(list)
        for shape in shapes:
            shapes_by_type[shape.shape_type].append(shape)

        for shape_type, typed_shapes in shapes_by_type.items():
            for shape in typed_shapes:
                if shape.shape_id in used:
                    continue

                # Find all shapes similar to this one
                similar = [shape]

                for other in typed_shapes:
                    if other.shape_id in used or other.shape_id == shape.shape_id:
                        continue

                    if self._is_similar(shape, other):
                        similar.append(other)

                # Only create group if we found multiple similar shapes
                if len(similar) > 1:
                    group = ShapeGroup()
                    for s in similar:
                        group.add(s)
                        used.add(s.shape_id)
                    group.sort_by_position()
                    groups.append(group)

        return groups

    def _is_similar(self, shape1: ShapeInfo, shape2: ShapeInfo) -> bool:
        """Check if two shapes are similar enough to be part of a pattern."""

        # Must be same type
        if shape1.shape_type != shape2.shape_type:
            return False

        # For groups, allow small child count differences (e.g., 3 vs 4)
        if shape1.shape_type == 'group':
            child_diff = abs(shape1.child_count - shape2.child_count)
            if child_diff > 1:  # Allow difference of 1
                return False

        # Check size similarity
        # For tapered shapes (funnels/pyramids), height should be similar, width can vary
        height_ratio = min(shape1.height, shape2.height) / max(shape1.height, shape2.height)
        width_ratio = min(shape1.width, shape2.width) / max(shape1.width, shape2.width)

        # Height must be reasonably similar (within 50% for stage shapes)
        if height_ratio < 0.5:
            return False

        # Width can vary more for tapered patterns (within 70%)
        if width_ratio < 0.3:
            return False

        # Don't require exact path structure match - it varies between stages
        # Check vertex count similarity (within 40% for groups with multiple freeforms)
        if shape1.path_vertex_count > 0 and shape2.path_vertex_count > 0:
            v1, v2 = shape1.path_vertex_count, shape2.path_vertex_count
            if abs(v1 - v2) / max(v1, v2) > 0.4:
                return False

        return True

    def _classify_pattern(self, group: ShapeGroup) -> str:
        """Classify the pattern type of a group."""

        if not group.shapes:
            return 'unknown'

        first_shape = group.shapes[0]

        # Check if it's a trapezoid pattern (funnel/pyramid)
        if self._is_trapezoid_group(group):
            return 'trapezoid'

        # Check for chevron/arrow pattern
        if self._is_chevron_pattern(first_shape):
            return 'chevron'

        # Check for circle/marker pattern
        if self._is_circle_pattern(first_shape):
            return 'circle'

        # Check for rectangle pattern
        if self._is_rectangle_pattern(first_shape):
            return 'rectangle'

        # Default to freeform
        if first_shape.shape_type == 'freeform':
            return 'freeform'

        return first_shape.shape_type

    def _is_trapezoid_group(self, group: ShapeGroup) -> bool:
        """Check if group shapes form trapezoid patterns."""

        # Need at least 2 shapes to detect taper
        if len(group.shapes) < 2:
            return False

        # Check if widths vary systematically
        widths = [s.width for s in group.shapes]

        # Check for monotonic width change (increasing or decreasing)
        increasing = all(widths[i] <= widths[i+1] for i in range(len(widths)-1))
        decreasing = all(widths[i] >= widths[i+1] for i in range(len(widths)-1))

        if not (increasing or decreasing):
            return False

        # Check width variation is significant
        width_range = max(widths) - min(widths)
        width_avg = sum(widths) / len(widths)

        if width_range / width_avg < 0.1:  # Less than 10% variation
            return False

        # Analyze path vertices for trapezoid shape
        first_shape = group.shapes[0]
        if first_shape.path_structure:
            # Trapezoids typically have specific path patterns
            return True

        return True

    def _is_chevron_pattern(self, shape: ShapeInfo) -> bool:
        """Check if shape is a chevron/arrow."""

        # Chevrons typically have a point on one side
        # Look for asymmetric path structure

        if not shape.path_structure:
            return False

        # Chevrons have more line segments than curves typically
        if 'L' in shape.path_structure:
            line_count = int(shape.path_structure.split('L')[1].split('C')[0]) if 'L' in shape.path_structure else 0
            if line_count >= 4:  # Typical chevron has 5-6 lines
                return True

        return False

    def _is_circle_pattern(self, shape: ShapeInfo) -> bool:
        """Check if shape is circular (timeline markers, etc.)."""

        # Circles have aspect ratio close to 1 and many curve segments
        if 0.9 <= shape.aspect_ratio <= 1.1:
            if 'C' in shape.path_structure:
                return True

        return False

    def _is_rectangle_pattern(self, shape: ShapeInfo) -> bool:
        """Check if shape is rectangular."""

        # Rectangles have mostly line segments, 4 corners
        if shape.path_structure and 'L4' in shape.path_structure:
            return True

        # Auto shapes that are rectangular
        if shape.shape_type == 'auto_shape':
            return True

        return False

    def _detect_taper(self, group: ShapeGroup) -> bool:
        """Detect if a group has tapering (like funnels)."""

        if len(group.shapes) < 2:
            return False

        widths = [s.width for s in group.shapes]

        # Check for consistent width change
        width_ratios = []
        for i in range(1, len(widths)):
            if widths[i-1] > 0:
                width_ratios.append(widths[i] / widths[i-1])

        if not width_ratios:
            return False

        # Taper if all ratios are consistently < 1 or > 1
        avg_ratio = sum(width_ratios) / len(width_ratios)

        return abs(avg_ratio - 1.0) > 0.05  # More than 5% change per step

    def get_pattern_summary(self, groups: List[ShapeGroup]) -> Dict:
        """Get a summary of detected patterns."""

        summary = {
            'total_groups': len(groups),
            'patterns': []
        }

        for i, group in enumerate(groups):
            pattern = {
                'index': i,
                'shape_count': len(group.shapes),
                'pattern_type': group.pattern_type,
                'axis': group.axis,
                'is_tapered': group.is_tapered,
                'shape_names': [s.name for s in group.shapes],
                'positions': [(s.left, s.top) for s in group.shapes],
                'sizes': [(s.width, s.height) for s in group.shapes]
            }
            summary['patterns'].append(pattern)

        return summary


def main():
    """CLI for testing pattern detection."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Detect repeating patterns in PPTX")
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=0, help='Slide index (0-based)')
    parser.add_argument('--json', action='store_true', help='Output as JSON')

    args = parser.parse_args()

    detector = PatternDetector(args.pptx)
    groups = detector.detect_patterns(args.slide)
    summary = detector.get_pattern_summary(groups)

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"\nDetected {summary['total_groups']} pattern group(s):\n")

        for pattern in summary['patterns']:
            print(f"Group {pattern['index'] + 1}:")
            print(f"  Type: {pattern['pattern_type']}")
            print(f"  Axis: {pattern['axis']}")
            print(f"  Tapered: {pattern['is_tapered']}")
            print(f"  Shape count: {pattern['shape_count']}")
            print(f"  Names: {pattern['shape_names']}")
            print()


if __name__ == "__main__":
    main()
