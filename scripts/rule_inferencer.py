#!/usr/bin/env python3
"""
Rule Inferencer - Determine Scaling Rules from Geometry Analysis

Based on pattern type and geometry analysis, determines:
- Which scaling method to use (path_vertex_transform vs clone_and_position)
- How to calculate new dimensions
- How to handle edge alignment
- How to position elements
"""

import sys
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass, field
from enum import Enum

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from pattern_detector import ShapeGroup, ShapeInfo
from geometry_analyzer import GeometryAnalysis, Progression, EdgeInfo, OuterContour


class ScalingMethod(Enum):
    """Available scaling methods."""
    PATH_VERTEX_TRANSFORM = "path_vertex_transform"  # Modify path coordinates
    CLONE_AND_SCALE = "clone_and_scale"  # Clone shape, scale uniformly
    CLONE_AND_POSITION = "clone_and_position"  # Clone shape, reposition only
    EQUAL_DISTRIBUTION = "equal_distribution"  # Distribute evenly across space


class TaperMode(Enum):
    """How to handle tapering."""
    CONTINUOUS = "continuous"  # Smooth taper, edges align
    STEPPED = "stepped"  # Discrete steps with gaps
    NONE = "none"  # No taper, equal sizes


@dataclass
class ScalingRules:
    """Rules for scaling a pattern to N elements."""

    # Pattern identification
    pattern_type: str = 'unknown'
    source_count: int = 0
    axis: str = 'vertical'

    # Scaling method
    method: ScalingMethod = ScalingMethod.CLONE_AND_POSITION
    taper_mode: TaperMode = TaperMode.NONE

    # Geometry rules
    preserve_first_width: bool = True  # Keep first element's width
    preserve_last_width: bool = True   # Keep last element's width
    preserve_height: bool = True       # Keep element heights
    center_horizontally: bool = True   # Center elements on slide

    # Taper rules (for funnels/pyramids)
    taper_ratio: float = 1.0           # Width ratio between consecutive elements
    edge_alignment: bool = False       # Ensure edge alignment between elements

    # Spacing rules
    gap: float = 0                     # Gap between elements (EMU)
    overlap: float = 0                 # Overlap between elements (EMU)
    fit_to_slide: bool = True          # Auto-scale to fit slide

    # Path transformation rules
    transform_x_coordinates: bool = False   # Scale X path coordinates
    transform_y_coordinates: bool = False   # Scale Y path coordinates
    preserve_bezier_curves: bool = True     # Keep curve smoothness
    preserve_path_geometry: bool = True     # Don't modify path vertices, let PPT scale

    # Position rules
    first_y: int = 0                   # Y position of first element
    first_x: int = 0                   # X position of first element

    # EMU conversion
    path_to_emu_multiplier: float = 2720

    # Source shapes for cloning
    source_shapes: List[ShapeInfo] = field(default_factory=list)

    # Edge info for precise alignment
    edge_infos: Dict[int, EdgeInfo] = field(default_factory=dict)

    # Envelope constraints (from parent group)
    has_envelope: bool = False
    envelope_first_width: int = 0
    envelope_last_width: int = 0
    envelope_height: int = 0
    envelope_x: int = 0
    envelope_y: int = 0
    stage_overlaps: List[int] = field(default_factory=list)

    # TRUE outer contour from bounding boxes
    outer_contour: Optional[OuterContour] = None
    uses_bounding_box_contour: bool = False

    # Geometry preservation mode (don't modify path vertices)
    transform_bounds_only: bool = True  # Only update position/size, let PPT scale paths


class RuleInferencer:
    """Infers scaling rules from geometry analysis."""

    def __init__(self, slide_width: int = 12192000, slide_height: int = 6858000):
        self.slide_width = slide_width
        self.slide_height = slide_height

    def infer_rules(self, analysis: GeometryAnalysis) -> ScalingRules:
        """Infer scaling rules from geometry analysis."""

        rules = ScalingRules()
        group = analysis.group
        prog = analysis.progression

        # Basic info
        rules.pattern_type = group.pattern_type
        rules.source_count = len(group.shapes)
        rules.axis = prog.axis
        rules.source_shapes = group.shapes
        rules.edge_infos = analysis.edge_infos

        # Position info
        if group.shapes:
            rules.first_y = group.shapes[0].top
            rules.first_x = group.shapes[0].left

        # Spacing info
        rules.gap = prog.gap
        rules.overlap = prog.overlap
        rules.path_to_emu_multiplier = analysis.coordinate_multiplier

        # Apply envelope constraints if available
        if analysis.envelope:
            rules.has_envelope = True
            rules.envelope_first_width = analysis.envelope_first_width
            rules.envelope_last_width = analysis.envelope_last_width
            rules.envelope_height = analysis.envelope_height
            rules.envelope_x = analysis.envelope.x
            rules.envelope_y = analysis.envelope.y
            rules.stage_overlaps = analysis.stage_overlaps.copy() if analysis.stage_overlaps else []

            # Use outer contour from bounding boxes if available
            if analysis.outer_contour:
                rules.outer_contour = analysis.outer_contour
                rules.uses_bounding_box_contour = True
                # Use the true widths from outer contour
                rules.envelope_first_width = analysis.outer_contour.top_width
                rules.envelope_last_width = analysis.outer_contour.bottom_width

        # Determine method based on pattern type
        if group.pattern_type == 'trapezoid':
            rules = self._infer_trapezoid_rules(analysis, rules)
        elif group.pattern_type == 'chevron':
            rules = self._infer_chevron_rules(analysis, rules)
        elif group.pattern_type == 'circle':
            rules = self._infer_circle_rules(analysis, rules)
        elif group.pattern_type == 'rectangle':
            rules = self._infer_rectangle_rules(analysis, rules)
        else:
            rules = self._infer_default_rules(analysis, rules)

        return rules

    def _infer_trapezoid_rules(
        self,
        analysis: GeometryAnalysis,
        rules: ScalingRules
    ) -> ScalingRules:
        """Infer rules for trapezoid patterns (funnels, pyramids)."""

        prog = analysis.progression

        # Use PATH_VERTEX_TRANSFORM method with edge-aware scaling
        # This transforms shell paths to have proper internal taper:
        # - Shell top width = stage width
        # - Shell bottom width = next stage width
        # This creates a smooth continuous funnel contour
        rules.method = ScalingMethod.PATH_VERTEX_TRANSFORM
        rules.preserve_path_geometry = False  # Transform path vertices for proper taper
        rules.transform_x_coordinates = True   # Scale X coordinates for width taper
        rules.transform_y_coordinates = False  # Keep Y coordinates unchanged
        rules.preserve_bezier_curves = True    # Maintain curve smoothness
        rules.transform_bounds_only = False    # Transform paths, not just bounds

        # Determine taper mode
        if analysis.is_continuous:
            rules.taper_mode = TaperMode.CONTINUOUS
            rules.edge_alignment = True
        else:
            rules.taper_mode = TaperMode.STEPPED

        # Calculate taper ratio from outer contour if available
        if analysis.outer_contour:
            contour = analysis.outer_contour
            if contour.top_width > 0:
                rules.taper_ratio = contour.bottom_width / contour.top_width
        elif prog.is_tapered:
            rules.taper_ratio = prog.width_scale

        # Keep first and last widths for smooth interpolation
        rules.preserve_first_width = True
        rules.preserve_last_width = True
        rules.preserve_height = True

        # Center on slide
        rules.center_horizontally = True

        return rules

    def _infer_chevron_rules(
        self,
        analysis: GeometryAnalysis,
        rules: ScalingRules
    ) -> ScalingRules:
        """Infer rules for chevron/arrow patterns."""

        # Chevrons are cloned and scaled uniformly
        rules.method = ScalingMethod.CLONE_AND_SCALE
        rules.taper_mode = TaperMode.NONE

        # They typically overlap
        if analysis.progression.overlap > 0:
            rules.overlap = analysis.progression.overlap
            rules.gap = 0

        # Equal distribution across available width
        rules.fit_to_slide = True

        return rules

    def _infer_circle_rules(
        self,
        analysis: GeometryAnalysis,
        rules: ScalingRules
    ) -> ScalingRules:
        """Infer rules for circle/marker patterns (timelines)."""

        # Circles are positioned, not scaled
        rules.method = ScalingMethod.EQUAL_DISTRIBUTION
        rules.taper_mode = TaperMode.NONE

        # Preserve circle sizes
        rules.preserve_first_width = True
        rules.preserve_height = True

        return rules

    def _infer_rectangle_rules(
        self,
        analysis: GeometryAnalysis,
        rules: ScalingRules
    ) -> ScalingRules:
        """Infer rules for rectangle patterns (columns, cards)."""

        # Rectangles are scaled to fit available space
        rules.method = ScalingMethod.CLONE_AND_SCALE
        rules.taper_mode = TaperMode.NONE

        # Equal width distribution
        rules.fit_to_slide = True

        return rules

    def _infer_default_rules(
        self,
        analysis: GeometryAnalysis,
        rules: ScalingRules
    ) -> ScalingRules:
        """Default rules for unclassified patterns."""

        # Safe default: clone and position
        rules.method = ScalingMethod.CLONE_AND_POSITION

        if analysis.progression.is_tapered:
            rules.method = ScalingMethod.PATH_VERTEX_TRANSFORM
            rules.transform_x_coordinates = True
            rules.taper_mode = TaperMode.STEPPED

        return rules

    def calculate_target_dimensions(
        self,
        rules: ScalingRules,
        target_count: int
    ) -> List[Dict]:
        """Calculate dimensions for each target element."""

        if not rules.source_shapes:
            return []

        shapes = rules.source_shapes
        source_count = len(shapes)

        # Sort source shapes by position
        sorted_shapes = sorted(shapes, key=lambda s: s.top if rules.axis == 'vertical' else s.left)

        # Calculate gaps/overlaps from original (fallback if no envelope)
        gaps = []
        for j in range(1, len(sorted_shapes)):
            prev = sorted_shapes[j-1]
            curr = sorted_shapes[j]
            if rules.axis == 'vertical':
                gap = curr.top - (prev.top + prev.height)
            else:
                gap = curr.left - (prev.left + prev.width)
            gaps.append(gap)

        # Use outer contour widths if available (most accurate)
        # Otherwise use envelope constraints, then fall back to shape-based calculations
        if rules.outer_contour:
            first_width = rules.outer_contour.top_width
            last_width = rules.outer_contour.bottom_width
        elif rules.has_envelope:
            first_width = rules.envelope_first_width
            last_width = rules.envelope_last_width
        else:
            first_width = sorted_shapes[0].width
            last_width = sorted_shapes[-1].width

        # Calculate target widths for smooth taper
        target_widths = self._calculate_smooth_widths(first_width, last_width, target_count)

        # Calculate uniform height for all stages to fit within envelope
        # Each stage should have equal height with appropriate overlap
        if rules.has_envelope and rules.envelope_height > 0:
            # Use the height of the TALLEST source stage (stages 2-4 are taller than stage 1)
            # This ensures all stages have proper visual structure
            tallest_source_height = max(s.height for s in sorted_shapes)

            # Calculate overlap ratio from original source
            # Original: ~23-25% overlap between stages
            if len(rules.stage_overlaps) > 0:
                avg_original_overlap = sum(rules.stage_overlaps) / len(rules.stage_overlaps)
                overlap_ratio = avg_original_overlap / tallest_source_height
                overlap_ratio = max(0.20, min(0.30, overlap_ratio))  # Clamp to 20-30%
            else:
                overlap_ratio = 0.23  # Default 23% overlap

            # For N stages with overlap:
            # envelope_height = N*height - (N-1)*overlap
            # envelope_height = N*height - (N-1)*overlap_ratio*height
            # envelope_height = height * (N - (N-1)*overlap_ratio)
            # height = envelope_height / (N - (N-1)*overlap_ratio)
            if target_count > 1:
                uniform_height = int(rules.envelope_height / (target_count - overlap_ratio * (target_count - 1)))
            else:
                uniform_height = rules.envelope_height
        else:
            # Use average height from source shapes
            uniform_height = int(sum(s.height for s in sorted_shapes) / len(sorted_shapes))

        dimensions = []

        # First pass: calculate widths and select source shapes
        for i in range(target_count):
            target_width = target_widths[i]

            # CRITICAL: First target stage MUST use first source stage
            # because Stage 1 has the TOP LID (funnel opening) that other stages lack
            if i == 0:
                source_idx = 0  # Always use Stage 1 Shape for first target
            else:
                source_idx = self._select_source_by_width(target_width, sorted_shapes)
            source_shape = sorted_shapes[source_idx]
            width_scale = target_width / source_shape.width if source_shape.width else 1.0

            dim = {
                'index': i,
                'width': target_width,
                'height': uniform_height,  # Use uniform height for all stages
                'x': 0,
                'y': 0,
                'source_index': source_idx,
                'width_scale': width_scale,
                'source_width': source_shape.width,
                'source_height': source_shape.height  # Keep track of original
            }

            # Center horizontally
            if rules.has_envelope:
                envelope_center = rules.envelope_x + rules.envelope_first_width // 2
                dim['x'] = envelope_center - target_width // 2
            else:
                dim['x'] = (self.slide_width - target_width) // 2

            dimensions.append(dim)

        # Second pass: calculate Y positions
        if rules.axis == 'vertical':
            if rules.has_envelope and rules.envelope_height > 0:
                # CONSTRAIN TO ENVELOPE: Calculate positions to fit within envelope height
                self._calculate_envelope_constrained_positions(
                    dimensions, rules, sorted_shapes
                )
            else:
                # Fallback: use average gap from source
                avg_gap = sum(gaps) / len(gaps) if gaps else 0
                for i, dim in enumerate(dimensions):
                    if i == 0:
                        dim['y'] = sorted_shapes[0].top
                    else:
                        prev_dim = dimensions[i-1]
                        prev_bottom = prev_dim['y'] + prev_dim['height']
                        dim['y'] = prev_bottom + int(avg_gap)

        # Auto-scale if needed (only when no envelope)
        if rules.fit_to_slide and rules.axis == 'vertical' and not rules.has_envelope:
            dimensions = self._auto_scale_vertical_positions(dimensions, sorted_shapes[0].top)

        return dimensions

    def _calculate_envelope_constrained_positions(
        self,
        dimensions: List[Dict],
        rules: ScalingRules,
        sorted_shapes: List[ShapeInfo]
    ):
        """
        Calculate Y positions so all stages fit within the envelope height.

        The key constraint: first stage top = envelope top,
        last stage bottom = envelope bottom.
        """
        target_count = len(dimensions)
        if target_count == 0:
            return

        envelope_top = rules.envelope_y
        envelope_bottom = rules.envelope_y + rules.envelope_height

        # Calculate total height of all stages (sum of individual heights)
        total_stage_heights = sum(dim['height'] for dim in dimensions)

        # The available space minus stage heights gives us total overlap space
        # available_space = envelope_height
        # total_stage_heights - total_overlaps = visible_span
        # But stages overlap, so: first_top to last_bottom = envelope_height
        # envelope_height = total_stage_heights - (target_count - 1) * overlap
        # overlap = (total_stage_heights - envelope_height) / (target_count - 1)

        if target_count > 1:
            # Calculate required overlap to fit all stages
            required_overlap = (total_stage_heights - rules.envelope_height) / (target_count - 1)
        else:
            required_overlap = 0

        # Position each stage
        for i, dim in enumerate(dimensions):
            if i == 0:
                # First stage starts at envelope top
                dim['y'] = envelope_top
            else:
                # Each subsequent stage overlaps with previous
                prev_dim = dimensions[i-1]
                prev_bottom = prev_dim['y'] + prev_dim['height']
                dim['y'] = int(prev_bottom - required_overlap)

        # Verify: check if last stage bottom matches envelope bottom
        last_dim = dimensions[-1]
        actual_bottom = last_dim['y'] + last_dim['height']

        # If there's a small error due to rounding, adjust the last stage
        error = actual_bottom - envelope_bottom
        if abs(error) > 0 and abs(error) < 10000:  # Small adjustment OK
            last_dim['y'] -= error

    def _calculate_smooth_widths(
        self,
        first_width: int,
        last_width: int,
        count: int
    ) -> List[int]:
        """Calculate widths for smooth geometric taper from first to last."""

        if count == 1:
            return [first_width]

        if count == 2:
            return [first_width, last_width]

        # Geometric progression: each stage is ratio * previous
        # last = first * ratio^(count-1)
        # ratio = (last/first)^(1/(count-1))
        ratio = (last_width / first_width) ** (1 / (count - 1))

        widths = []
        for i in range(count):
            width = int(first_width * (ratio ** i))
            widths.append(width)

        return widths

    def _select_source_by_width(
        self,
        target_width: int,
        sorted_shapes: List,
        prefer_taller: bool = True
    ) -> int:
        """
        Select the source shape with closest width to target.

        When prefer_taller=True, prefers taller stages (which have more
        complete visual structure with 4 freeforms) over shorter ones
        (like Stage 1 which only has 3 freeforms).
        """
        best_idx = 0
        best_score = float('inf')

        # Find the tallest shape height for reference
        max_height = max(s.height for s in sorted_shapes)

        for i, shape in enumerate(sorted_shapes):
            width_diff = abs(shape.width - target_width)

            if prefer_taller:
                # Penalize shorter shapes (likely Stage 1 with incomplete structure)
                # Prefer shapes with height close to max_height
                height_penalty = (max_height - shape.height) * 0.5  # Weight height difference
                score = width_diff + height_penalty
            else:
                score = width_diff

            if score < best_score:
                best_score = score
                best_idx = i

        return best_idx

    def _auto_scale_vertical_positions(
        self,
        dimensions: List[Dict],
        first_y: int
    ) -> List[Dict]:
        """Scale Y positions to fit within slide while maintaining proportions."""

        if not dimensions:
            return dimensions

        last_dim = dimensions[-1]
        bottom = last_dim['y'] + last_dim['height']
        available = self.slide_height - 400000  # Leave margin at bottom

        if bottom > available:
            # Calculate scale factor
            total_height = bottom - first_y
            available_height = available - first_y
            scale = available_height / total_height

            # Scale all Y positions relative to first
            for dim in dimensions:
                rel_y = dim['y'] - first_y
                dim['y'] = first_y + int(rel_y * scale)
                dim['height'] = int(dim['height'] * scale)

        return dimensions

    def _select_source_index(
        self,
        target_width: int,
        source_shapes: List[ShapeInfo]
    ) -> int:
        """Select the source shape with closest width match."""

        if not source_shapes:
            return 0

        best_idx = 0
        best_diff = abs(source_shapes[0].width - target_width)

        for i, shape in enumerate(source_shapes):
            diff = abs(shape.width - target_width)
            if diff < best_diff:
                best_diff = diff
                best_idx = i

        return best_idx

    def _auto_scale_to_fit(
        self,
        dimensions: List[Dict],
        rules: ScalingRules
    ) -> List[Dict]:
        """Scale dimensions to fit within slide bounds."""

        if not dimensions:
            return dimensions

        # Check if fits in slide
        if rules.axis == 'vertical':
            last_dim = dimensions[-1]
            bottom = last_dim['y'] + last_dim['height']
            available = self.slide_height - 500000  # Leave margin

            if bottom > available:
                scale = available / bottom

                for dim in dimensions:
                    dim['y'] = int(dim['y'] * scale)
                    dim['height'] = int(dim['height'] * scale)
                    # Recenter
                    if rules.center_horizontally:
                        dim['x'] = (self.slide_width - dim['width']) // 2

        else:
            last_dim = dimensions[-1]
            right = last_dim['x'] + last_dim['width']
            available = self.slide_width - 500000

            if right > available:
                scale = available / right

                for dim in dimensions:
                    dim['x'] = int(dim['x'] * scale)
                    dim['width'] = int(dim['width'] * scale)

        return dimensions

    def get_summary(self, rules: ScalingRules) -> Dict:
        """Get a summary of the scaling rules."""

        return {
            'pattern_type': rules.pattern_type,
            'source_count': rules.source_count,
            'axis': rules.axis,
            'method': rules.method.value,
            'taper_mode': rules.taper_mode.value,
            'taper_ratio': rules.taper_ratio,
            'edge_alignment': rules.edge_alignment,
            'gap': rules.gap,
            'overlap': rules.overlap,
            'transform_x': rules.transform_x_coordinates,
            'transform_y': rules.transform_y_coordinates,
            'center_horizontally': rules.center_horizontally,
            'fit_to_slide': rules.fit_to_slide
        }


def main():
    """CLI for testing rule inference."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Infer scaling rules from patterns")
    parser.add_argument('pptx', help='Path to PPTX file')
    parser.add_argument('--slide', type=int, default=0, help='Slide index')
    parser.add_argument('--target', type=int, default=5, help='Target element count')
    parser.add_argument('--json', action='store_true', help='Output as JSON')

    args = parser.parse_args()

    from pattern_detector import PatternDetector
    from geometry_analyzer import GeometryAnalyzer

    # Detect patterns
    detector = PatternDetector(args.pptx)
    groups = detector.detect_patterns(args.slide)

    # Analyze geometry
    geo_analyzer = GeometryAnalyzer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    # Infer rules
    inferencer = RuleInferencer(
        slide_width=detector.slide_width,
        slide_height=detector.slide_height
    )

    results = []
    for i, group in enumerate(groups):
        analysis = geo_analyzer.analyze_group(group)
        rules = inferencer.infer_rules(analysis)
        dimensions = inferencer.calculate_target_dimensions(rules, args.target)

        result = {
            'group_index': i,
            'rules': inferencer.get_summary(rules),
            'target_count': args.target,
            'dimensions': dimensions
        }
        results.append(result)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for result in results:
            print(f"\nGroup {result['group_index']}:")
            print(f"  Method: {result['rules']['method']}")
            print(f"  Taper: {result['rules']['taper_mode']}")
            print(f"  Edge alignment: {result['rules']['edge_alignment']}")
            print(f"\n  Target dimensions ({result['target_count']} elements):")
            for dim in result['dimensions']:
                print(f"    [{dim['index']}] {dim['width']}x{dim['height']} @ ({dim['x']}, {dim['y']}) from source {dim['source_index']}")


if __name__ == "__main__":
    main()
