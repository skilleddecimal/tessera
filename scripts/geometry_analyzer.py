#!/usr/bin/env python3
"""
Geometry Analyzer - Extract Geometric Relationships

Analyzes detected pattern groups to understand:
- Axis of repetition (vertical/horizontal)
- Spacing and gaps between elements
- Width/height progressions (taper)
- Edge alignment between consecutive shapes
- Path vertex positions for precise edge detection
"""

import sys
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field
import math

from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from pattern_detector import ShapeGroup, ShapeInfo, PatternDetector, InfographicEnvelope, OuterContour, ShapeBounds

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}

# EMU constants
EMU_PER_INCH = 914400
EMU_PER_POINT = 12700


@dataclass
class EdgeInfo:
    """Information about shape edges extracted from path vertices or bounding boxes."""
    top_left_x: int = 0
    top_right_x: int = 0
    bottom_left_x: int = 0
    bottom_right_x: int = 0
    top_y: int = 0
    bottom_y: int = 0
    top_width: int = 0
    bottom_width: int = 0
    taper_ratio: float = 1.0  # bottom_width / top_width
    path_width: int = 0
    path_height: int = 0
    # Source of this edge info
    source: str = 'path_vertices'  # 'path_vertices' or 'bounding_box'
    # Bounding box data (when source='bounding_box')
    bbox_x: int = 0
    bbox_y: int = 0
    bbox_width: int = 0
    bbox_height: int = 0

    @property
    def top_left_percent(self) -> float:
        return self.top_left_x / self.path_width if self.path_width else 0

    @property
    def top_right_percent(self) -> float:
        return self.top_right_x / self.path_width if self.path_width else 0

    @property
    def bottom_left_percent(self) -> float:
        return self.bottom_left_x / self.path_width if self.path_width else 0

    @property
    def bottom_right_percent(self) -> float:
        return self.bottom_right_x / self.path_width if self.path_width else 0


@dataclass
class Progression:
    """Describes how geometry changes across a repeating pattern."""
    axis: str = 'vertical'  # vertical or horizontal
    x_delta: float = 0  # Average X offset per element (EMU)
    y_delta: float = 0  # Average Y offset per element (EMU)
    width_scale: float = 1.0  # Width multiplier per element
    height_scale: float = 1.0  # Height multiplier per element
    gap: float = 0  # Gap between elements (EMU)
    overlap: float = 0  # Overlap between elements (EMU), negative gap
    is_tapered: bool = False
    taper_direction: str = 'none'  # 'narrowing', 'widening', 'none'
    is_linear_spacing: bool = True  # Equal spacing between all elements
    spacing_variance: float = 0  # How much spacing varies


@dataclass
class EdgeRelationship:
    """Relationship between edges of consecutive shapes."""
    shape1_idx: int
    shape2_idx: int
    continuity_type: str  # 'continuous', 'stepped', 'gapped'
    edge_alignment_error: float  # Difference between bottom1 and top2 (EMU)
    gap: float  # Vertical/horizontal gap (EMU)
    width_ratio: float  # shape2.width / shape1.width


@dataclass
class GeometryAnalysis:
    """Complete geometry analysis of a pattern group."""
    group: ShapeGroup
    progression: Progression
    edge_relationships: List[EdgeRelationship] = field(default_factory=list)
    edge_infos: Dict[int, EdgeInfo] = field(default_factory=dict)  # shape_id -> EdgeInfo
    is_continuous: bool = False  # All edges align
    average_gap: float = 0
    average_taper_ratio: float = 1.0
    coordinate_multiplier: float = 2720  # Path units to EMU
    # Envelope constraints (from parent group if available)
    envelope: Optional[InfographicEnvelope] = None
    envelope_first_width: int = 0  # First stage width (widest)
    envelope_last_width: int = 0   # Last stage width (narrowest)
    envelope_taper_ratio: float = 1.0  # last/first width
    envelope_height: int = 0  # Total envelope height
    stage_overlaps: List[int] = field(default_factory=list)  # Overlap between stages
    # TRUE outer contour from main shell bounding boxes
    outer_contour: Optional[OuterContour] = None
    main_shells: List[ShapeBounds] = field(default_factory=list)
    # Flag indicating if we're using bounding box data
    uses_bounding_box_contour: bool = False


class GeometryAnalyzer:
    """Analyzes geometric relationships in pattern groups."""

    def __init__(self, slide_width: int = 12192000, slide_height: int = 6858000,
                 envelope: Optional[InfographicEnvelope] = None):
        self.slide_width = slide_width
        self.slide_height = slide_height
        self.envelope = envelope

    def analyze_group(self, group: ShapeGroup, envelope: Optional[InfographicEnvelope] = None) -> GeometryAnalysis:
        """Perform complete geometry analysis on a shape group."""

        # Use provided envelope or fall back to instance envelope
        env = envelope or self.envelope

        analysis = GeometryAnalysis(group=group, progression=Progression())

        # Extract edge info for each shape
        for shape in group.shapes:
            edge_info = self._extract_edge_info(shape)
            if edge_info:
                analysis.edge_infos[shape.shape_id] = edge_info

        # Analyze progression
        analysis.progression = self._analyze_progression(group)

        # Analyze edge relationships
        analysis.edge_relationships = self._analyze_edge_relationships(group, analysis.edge_infos)

        # Determine if continuous
        if analysis.edge_relationships:
            analysis.is_continuous = all(
                r.continuity_type == 'continuous'
                for r in analysis.edge_relationships
            )
            analysis.average_gap = sum(r.gap for r in analysis.edge_relationships) / len(analysis.edge_relationships)

        # Calculate average taper ratio
        if analysis.edge_infos:
            taper_ratios = [e.taper_ratio for e in analysis.edge_infos.values() if e.taper_ratio != 1.0]
            if taper_ratios:
                analysis.average_taper_ratio = sum(taper_ratios) / len(taper_ratios)

        # Detect coordinate multiplier from shapes
        analysis.coordinate_multiplier = self._detect_coordinate_multiplier(group, analysis.edge_infos)

        # Apply envelope constraints if available
        if env:
            analysis.envelope = env
            analysis.envelope_first_width = env.first_stage_width
            analysis.envelope_last_width = env.last_stage_width
            analysis.envelope_taper_ratio = env.taper_ratio
            analysis.envelope_height = env.child_extent_cy
            analysis.stage_overlaps = env.stage_overlaps.copy() if env.stage_overlaps else []

            # Use outer contour from bounding boxes if available
            if env.outer_contour:
                analysis.outer_contour = env.outer_contour
                analysis.main_shells = env.main_shells.copy() if env.main_shells else []
                analysis.uses_bounding_box_contour = True

                # Override edge infos with bounding box data
                self._extract_edge_infos_from_bounding_boxes(
                    analysis, group.shapes, env.main_shells
                )

        return analysis

    def _extract_edge_info(self, shape: ShapeInfo) -> Optional[EdgeInfo]:
        """Extract edge information from shape's path vertices."""

        element = shape.xml_element

        # Find first path element (or analyze all paths in a group)
        paths = element.findall('.//a:path', NS)

        if not paths:
            # For non-freeform shapes, use bounding box
            return EdgeInfo(
                top_left_x=0,
                top_right_x=shape.width,
                bottom_left_x=0,
                bottom_right_x=shape.width,
                top_y=0,
                bottom_y=shape.height,
                top_width=shape.width,
                bottom_width=shape.width,
                taper_ratio=1.0,
                path_width=shape.width,
                path_height=shape.height
            )

        # Analyze the primary path (usually the first/largest)
        path = paths[0]
        path_width = int(path.get('w', '1000'))
        path_height = int(path.get('h', '1000'))

        # Collect all points
        points = []
        for pt in path.findall('.//a:pt', NS):
            x = int(pt.get('x', '0'))
            y = int(pt.get('y', '0'))
            points.append((x, y))

        if not points:
            return None

        # Find top edge points (minimum y)
        min_y = min(p[1] for p in points)
        top_points = [p for p in points if abs(p[1] - min_y) < path_height * 0.1]

        # Find bottom edge points (maximum y)
        max_y = max(p[1] for p in points)
        bottom_points = [p for p in points if abs(p[1] - max_y) < path_height * 0.1]

        if not top_points or not bottom_points:
            return None

        top_left_x = min(p[0] for p in top_points)
        top_right_x = max(p[0] for p in top_points)
        bottom_left_x = min(p[0] for p in bottom_points)
        bottom_right_x = max(p[0] for p in bottom_points)

        top_width = top_right_x - top_left_x
        bottom_width = bottom_right_x - bottom_left_x

        taper_ratio = bottom_width / top_width if top_width > 0 else 1.0

        return EdgeInfo(
            top_left_x=top_left_x,
            top_right_x=top_right_x,
            bottom_left_x=bottom_left_x,
            bottom_right_x=bottom_right_x,
            top_y=min_y,
            bottom_y=max_y,
            top_width=top_width,
            bottom_width=bottom_width,
            taper_ratio=taper_ratio,
            path_width=path_width,
            path_height=path_height
        )

    def _analyze_progression(self, group: ShapeGroup) -> Progression:
        """Analyze how geometry progresses across the group."""

        progression = Progression(axis=group.axis)

        if len(group.shapes) < 2:
            return progression

        shapes = group.shapes  # Already sorted by position

        # Calculate deltas
        x_deltas = []
        y_deltas = []
        width_ratios = []
        height_ratios = []
        gaps = []

        for i in range(1, len(shapes)):
            prev = shapes[i-1]
            curr = shapes[i]

            x_deltas.append(curr.left - prev.left)
            y_deltas.append(curr.top - prev.top)

            if prev.width > 0:
                width_ratios.append(curr.width / prev.width)
            if prev.height > 0:
                height_ratios.append(curr.height / prev.height)

            # Calculate gap (space between shapes)
            if group.axis == 'vertical':
                gap = curr.top - (prev.top + prev.height)
            else:
                gap = curr.left - (prev.left + prev.width)
            gaps.append(gap)

        # Average values
        progression.x_delta = sum(x_deltas) / len(x_deltas) if x_deltas else 0
        progression.y_delta = sum(y_deltas) / len(y_deltas) if y_deltas else 0
        progression.width_scale = sum(width_ratios) / len(width_ratios) if width_ratios else 1.0
        progression.height_scale = sum(height_ratios) / len(height_ratios) if height_ratios else 1.0

        avg_gap = sum(gaps) / len(gaps) if gaps else 0
        if avg_gap >= 0:
            progression.gap = avg_gap
            progression.overlap = 0
        else:
            progression.gap = 0
            progression.overlap = abs(avg_gap)

        # Detect taper
        progression.is_tapered = abs(progression.width_scale - 1.0) > 0.02

        if progression.is_tapered:
            if progression.width_scale < 1.0:
                progression.taper_direction = 'narrowing'
            else:
                progression.taper_direction = 'widening'
        else:
            progression.taper_direction = 'none'

        # Check spacing linearity
        if gaps:
            gap_variance = self._variance(gaps)
            mean_gap = sum(gaps) / len(gaps)
            progression.spacing_variance = gap_variance
            progression.is_linear_spacing = gap_variance < (abs(mean_gap) * 0.1) ** 2 if mean_gap else True

        return progression

    def _analyze_edge_relationships(
        self,
        group: ShapeGroup,
        edge_infos: Dict[int, EdgeInfo]
    ) -> List[EdgeRelationship]:
        """Analyze how edges relate between consecutive shapes."""

        relationships = []

        if len(group.shapes) < 2:
            return relationships

        shapes = group.shapes

        for i in range(1, len(shapes)):
            prev = shapes[i-1]
            curr = shapes[i]

            prev_edge = edge_infos.get(prev.shape_id)
            curr_edge = edge_infos.get(curr.shape_id)

            # Calculate edge alignment error
            if prev_edge and curr_edge and group.axis == 'vertical':
                # For vertical axis, check if bottom of prev matches top of curr
                # Scale to EMU for comparison
                scale = prev.width / prev_edge.path_width if prev_edge.path_width else 1

                prev_bottom_width_emu = prev_edge.bottom_width * scale
                curr_top_width_emu = curr_edge.top_width * (curr.width / curr_edge.path_width if curr_edge.path_width else 1)

                edge_alignment_error = abs(prev_bottom_width_emu - curr_top_width_emu)
            else:
                edge_alignment_error = 0

            # Calculate gap
            if group.axis == 'vertical':
                gap = curr.top - (prev.top + prev.height)
            else:
                gap = curr.left - (prev.left + prev.width)

            # Width ratio
            width_ratio = curr.width / prev.width if prev.width else 1.0

            # Determine continuity type
            if edge_alignment_error < 5000:  # Less than ~0.05" error
                continuity_type = 'continuous'
            elif gap > 10000:  # Significant gap
                continuity_type = 'gapped'
            else:
                continuity_type = 'stepped'

            relationships.append(EdgeRelationship(
                shape1_idx=i-1,
                shape2_idx=i,
                continuity_type=continuity_type,
                edge_alignment_error=edge_alignment_error,
                gap=gap,
                width_ratio=width_ratio
            ))

        return relationships

    def _extract_edge_infos_from_bounding_boxes(
        self,
        analysis: GeometryAnalysis,
        shapes: List[ShapeInfo],
        main_shells: List[ShapeBounds]
    ):
        """
        Extract edge information from main shell bounding boxes.

        This replaces path vertex analysis with bounding box analysis,
        which gives the TRUE outer contour of the funnel.
        """
        if not main_shells:
            return

        # Sort shapes and shells by Y position
        sorted_shapes = sorted(shapes, key=lambda s: s.top)
        sorted_shells = sorted(main_shells, key=lambda s: s.y)

        # Map each shape to its corresponding shell
        for i, shape in enumerate(sorted_shapes):
            if i >= len(sorted_shells):
                break

            shell = sorted_shells[i]

            # Create EdgeInfo from bounding box
            edge_info = EdgeInfo(
                top_left_x=shell.x,
                top_right_x=shell.right,
                bottom_left_x=shell.x,
                bottom_right_x=shell.right,
                top_y=shell.y,
                bottom_y=shell.bottom,
                top_width=shell.width,
                bottom_width=shell.width,
                taper_ratio=1.0,  # Each shell has constant width
                path_width=shell.width,
                path_height=shell.height,
                source='bounding_box',
                bbox_x=shell.x,
                bbox_y=shell.y,
                bbox_width=shell.width,
                bbox_height=shell.height
            )

            analysis.edge_infos[shape.shape_id] = edge_info

        # Update average taper ratio from contour
        if analysis.outer_contour:
            contour = analysis.outer_contour
            if contour.top_width > 0:
                analysis.average_taper_ratio = contour.bottom_width / contour.top_width

    def _detect_coordinate_multiplier(
        self,
        group: ShapeGroup,
        edge_infos: Dict[int, EdgeInfo]
    ) -> float:
        """Detect the path units to EMU multiplier."""

        # Standard OOXML multiplier
        default_multiplier = 2720

        if not group.shapes or not edge_infos:
            return default_multiplier

        # Check if path width * multiplier ≈ shape width
        for shape in group.shapes:
            edge_info = edge_infos.get(shape.shape_id)
            if edge_info and edge_info.path_width > 0:
                calculated_multiplier = shape.width / edge_info.path_width
                # Should be close to 2720
                if 2500 < calculated_multiplier < 3000:
                    return calculated_multiplier

        return default_multiplier

    def _variance(self, values: List[float]) -> float:
        """Calculate variance of a list of values."""
        if not values:
            return 0
        mean = sum(values) / len(values)
        return sum((v - mean) ** 2 for v in values) / len(values)

    def calculate_target_widths(
        self,
        analysis: GeometryAnalysis,
        target_count: int
    ) -> List[int]:
        """Calculate widths for N shapes based on progression analysis."""

        if not analysis.group.shapes:
            return []

        # Use outer contour if available (bounding box based)
        if analysis.outer_contour:
            first_width = analysis.outer_contour.top_width
            last_width = analysis.outer_contour.bottom_width
        elif analysis.envelope:
            first_width = analysis.envelope_first_width
            last_width = analysis.envelope_last_width
        else:
            shapes = analysis.group.shapes
            first_width = shapes[0].width
            last_width = shapes[-1].width

        if target_count == 1:
            return [first_width]

        # Calculate width for each target position
        widths = []

        if analysis.progression.is_tapered or (first_width != last_width):
            # Geometric progression for tapered shapes
            ratio = (last_width / first_width) ** (1 / (target_count - 1))

            for i in range(target_count):
                width = int(first_width * (ratio ** i))
                widths.append(width)
        else:
            # All same width
            widths = [first_width] * target_count

        return widths

    def calculate_target_positions(
        self,
        analysis: GeometryAnalysis,
        target_count: int,
        target_widths: List[int] = None
    ) -> List[Tuple[int, int]]:
        """Calculate positions for N shapes based on progression analysis."""

        if not analysis.group.shapes:
            return []

        shapes = analysis.group.shapes
        first_shape = shapes[0]

        positions = []

        # Get spacing info
        prog = analysis.progression

        if prog.axis == 'vertical':
            # Vertical layout
            first_y = first_shape.top
            first_x = first_shape.left

            # Calculate total span needed
            if len(shapes) > 1:
                last_shape = shapes[-1]
                total_original_span = (last_shape.top + last_shape.height) - first_y
                avg_height = sum(s.height for s in shapes) / len(shapes)
            else:
                avg_height = first_shape.height
                total_original_span = avg_height

            # Distribute evenly
            element_height = avg_height
            total_span = element_height * target_count + prog.gap * (target_count - 1)

            # Check if fits in slide
            available_height = self.slide_height - first_y - 500000  # Leave margin

            if total_span > available_height:
                # Scale down
                scale = available_height / total_span
                element_height = int(element_height * scale)
                scaled_gap = int(prog.gap * scale)
            else:
                scaled_gap = int(prog.gap)

            for i in range(target_count):
                y = first_y + i * (element_height + scaled_gap)

                # Center horizontally based on width
                if target_widths and i < len(target_widths):
                    x = (self.slide_width - target_widths[i]) // 2
                else:
                    x = first_x

                positions.append((x, y))

        else:
            # Horizontal layout
            first_x = first_shape.left
            first_y = first_shape.top

            for i in range(target_count):
                x = int(first_x + i * (prog.x_delta if prog.x_delta else first_shape.width + prog.gap))
                y = first_y
                positions.append((x, y))

        return positions

    def get_summary(self, analysis: GeometryAnalysis) -> Dict:
        """Get a summary of the geometry analysis."""

        prog = analysis.progression

        return {
            'axis': prog.axis,
            'shape_count': len(analysis.group.shapes),
            'progression': {
                'x_delta': prog.x_delta,
                'y_delta': prog.y_delta,
                'width_scale': prog.width_scale,
                'height_scale': prog.height_scale,
                'gap': prog.gap,
                'overlap': prog.overlap,
                'is_tapered': prog.is_tapered,
                'taper_direction': prog.taper_direction,
                'is_linear_spacing': prog.is_linear_spacing
            },
            'edge_relationships': [
                {
                    'from': r.shape1_idx,
                    'to': r.shape2_idx,
                    'type': r.continuity_type,
                    'alignment_error': r.edge_alignment_error,
                    'gap': r.gap,
                    'width_ratio': r.width_ratio
                }
                for r in analysis.edge_relationships
            ],
            'is_continuous': analysis.is_continuous,
            'average_gap': analysis.average_gap,
            'average_taper_ratio': analysis.average_taper_ratio,
            'coordinate_multiplier': analysis.coordinate_multiplier
        }


def main():
    """CLI for testing geometry analysis."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Analyze geometry of pattern groups")
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=0, help='Slide index')
    parser.add_argument('--json', action='store_true', help='Output as JSON')

    args = parser.parse_args()

    # First detect patterns
    detector = PatternDetector(args.pptx)
    groups = detector.detect_patterns(args.slide)

    # Analyze each group
    analyzer = GeometryAnalyzer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    results = []
    for i, group in enumerate(groups):
        analysis = analyzer.analyze_group(group)
        summary = analyzer.get_summary(analysis)
        summary['group_index'] = i
        summary['pattern_type'] = group.pattern_type
        results.append(summary)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for result in results:
            print(f"\nGroup {result['group_index']} ({result['pattern_type']}):")
            print(f"  Axis: {result['axis']}")
            print(f"  Shapes: {result['shape_count']}")
            print(f"  Tapered: {result['progression']['is_tapered']} ({result['progression']['taper_direction']})")
            print(f"  Width scale: {result['progression']['width_scale']:.3f}")
            print(f"  Gap: {result['progression']['gap']:.0f} EMU")
            print(f"  Continuous: {result['is_continuous']}")
            print(f"  Avg taper ratio: {result['average_taper_ratio']:.3f}")


if __name__ == "__main__":
    main()
