#!/usr/bin/env python3
"""
Geometry Models for Programmatic Shape Generation

Calculates precise stage bounds for different template types:
- Funnel: Trapezoid stages that narrow from top to bottom
- Pyramid: Triangular segments that widen from top to bottom
- Chevron: Horizontal arrow shapes pointing right
- Timeline: Horizontal or vertical event markers

These models ensure perfect geometry alignment for any stage count.
"""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional
from abc import ABC, abstractmethod

EMU_PER_INCH = 914400


@dataclass
class StageBounds:
    """Bounds for a single stage shape."""
    stage_index: int
    top: int          # EMU - Y position
    left: int         # EMU - X position
    width: int        # EMU
    height: int       # EMU

    # Corner points for trapezoid/polygon shapes (EMU)
    top_left_x: int = 0
    top_right_x: int = 0
    bottom_left_x: int = 0
    bottom_right_x: int = 0

    # Center points (calculated)
    center_x: int = 0
    center_y: int = 0

    def __post_init__(self):
        """Calculate derived values."""
        if self.top_left_x == 0 and self.width > 0:
            self.top_left_x = self.left
            self.top_right_x = self.left + self.width
            self.bottom_left_x = self.left
            self.bottom_right_x = self.left + self.width

        self.center_x = (self.top_left_x + self.top_right_x) // 2
        self.center_y = self.top + self.height // 2


@dataclass
class CalloutPosition:
    """Position for a callout element."""
    stage_index: int
    x: int
    y: int
    side: str  # 'left' or 'right'


@dataclass
class ConnectorPosition:
    """Position for a connector line."""
    stage_index: int
    start_x: int
    start_y: int
    end_x: int
    end_y: int
    side: str


class GeometryModel(ABC):
    """Base class for template geometry calculators."""

    def __init__(self, slide_width: int, slide_height: int):
        self.slide_width = slide_width
        self.slide_height = slide_height
        self.slide_center_x = slide_width // 2
        self.slide_center_y = slide_height // 2

    @abstractmethod
    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        """Calculate bounds for all stages."""
        pass

    @abstractmethod
    def get_template_type(self) -> str:
        """Return template type identifier."""
        pass

    def calculate_callout_positions(
        self,
        stage_bounds: List[StageBounds],
        callout_width: int,
        callout_height: int,
        gap: int = 457200,  # 0.5 inch default gap
    ) -> List[CalloutPosition]:
        """
        Calculate callout positions using odd=right, even=left rule.
        """
        positions = []

        for bounds in stage_bounds:
            # Odd stages on right, even on left
            if bounds.stage_index % 2 == 1:
                x = bounds.top_right_x + gap
                side = 'right'
            else:
                x = bounds.top_left_x - callout_width - gap
                side = 'left'

            # Vertically center on stage
            y = bounds.center_y - callout_height // 2

            positions.append(CalloutPosition(
                stage_index=bounds.stage_index,
                x=x,
                y=y,
                side=side
            ))

        return positions

    def calculate_connector_positions(
        self,
        stage_bounds: List[StageBounds],
        callout_positions: List[CalloutPosition],
    ) -> List[ConnectorPosition]:
        """
        Calculate connector line positions from stage edge to callout.
        """
        positions = []

        for bounds, callout in zip(stage_bounds, callout_positions):
            if callout.side == 'right':
                start_x = bounds.top_right_x
                end_x = callout.x
            else:
                start_x = bounds.top_left_x
                end_x = callout.x

            y = bounds.center_y

            positions.append(ConnectorPosition(
                stage_index=bounds.stage_index,
                start_x=start_x,
                start_y=y,
                end_x=end_x,
                end_y=y,
                side=callout.side
            ))

        return positions


class FunnelGeometry(GeometryModel):
    """
    Funnel geometry: trapezoid stages that narrow from top to bottom.

    Stages overlap slightly to create continuous funnel appearance.
    All stages are centered on the slide.

    Visual:
        ┌──────────────────────┐  Stage 1 (widest)
         └────────────────────┘
          └──────────────────┘   Stage 2
           └────────────────┘    Stage 3
            └──────────────┘     Stage 4 (narrowest)
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        top_width: int,           # Width of widest (top) stage
        bottom_width: int,        # Width of narrowest (bottom) stage
        stage_height: int,        # Height of each stage
        overlap: int,             # Vertical overlap between stages (positive = overlap)
        top_margin: int,          # Top margin from slide edge
    ):
        super().__init__(slide_width, slide_height)
        self.top_width = top_width
        self.bottom_width = bottom_width
        self.stage_height = stage_height
        self.overlap = overlap
        self.top_margin = top_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        """
        Calculate trapezoid bounds for funnel stages.

        Each stage is a trapezoid where:
        - Top edge = bottom edge width of previous stage
        - Bottom edge = narrower than top edge
        - All stages centered on slide

        Automatically scales to fit within slide bounds.
        """
        bounds = []

        if stage_count < 1:
            return bounds

        # Calculate width reduction per stage
        if stage_count > 1:
            width_step = (self.top_width - self.bottom_width) / (stage_count - 1)
        else:
            width_step = 0

        # Calculate effective height (accounting for overlap)
        effective_height = self.stage_height - self.overlap

        # Check if funnel would exceed slide bounds and scale if needed
        bottom_margin = int(0.3 * EMU_PER_INCH)  # 0.3" bottom margin
        available_height = self.slide_height - self.top_margin - bottom_margin

        # Total funnel height needed (not including top margin)
        funnel_height_needed = ((stage_count - 1) * effective_height) + self.stage_height

        if funnel_height_needed > available_height:
            # Scale down to fit
            scale_factor = available_height / funnel_height_needed
            effective_height = int(effective_height * scale_factor)
            scaled_stage_height = int(self.stage_height * scale_factor)
        else:
            scale_factor = 1.0
            scaled_stage_height = self.stage_height

        for i in range(stage_count):
            # Stage dimensions - current top width and bottom width
            stage_top_width = int(self.top_width - (width_step * i))

            if i == stage_count - 1:
                stage_bottom_width = self.bottom_width
            else:
                stage_bottom_width = int(self.top_width - (width_step * (i + 1)))

            # Position (centered, stacked vertically with overlap)
            top = self.top_margin + (i * effective_height)
            left = self.slide_center_x - (stage_top_width // 2)

            # Calculate corner points for trapezoid path
            top_left_x = self.slide_center_x - (stage_top_width // 2)
            top_right_x = self.slide_center_x + (stage_top_width // 2)
            bottom_left_x = self.slide_center_x - (stage_bottom_width // 2)
            bottom_right_x = self.slide_center_x + (stage_bottom_width // 2)

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=top,
                left=left,
                width=stage_top_width,
                height=scaled_stage_height,
                top_left_x=top_left_x,
                top_right_x=top_right_x,
                bottom_left_x=bottom_left_x,
                bottom_right_x=bottom_right_x,
            ))

        return bounds

    def get_template_type(self) -> str:
        return "funnel"

    @classmethod
    def from_learned_params(cls, params: dict, slide_width: int, slide_height: int) -> 'FunnelGeometry':
        """Create FunnelGeometry from learned parameters."""
        return cls(
            slide_width=slide_width,
            slide_height=slide_height,
            top_width=params.get('top_width', int(4.73 * EMU_PER_INCH)),
            bottom_width=params.get('bottom_width', int(2.36 * EMU_PER_INCH)),
            stage_height=params.get('stage_height', int(1.75 * EMU_PER_INCH)),
            overlap=params.get('overlap', int(0.55 * EMU_PER_INCH)),
            top_margin=params.get('top_margin', int(2.0 * EMU_PER_INCH)),
        )


class PyramidGeometry(GeometryModel):
    """
    Pyramid geometry: triangular segments that widen from top to bottom.

    Inverse of funnel - narrow at top, wide at bottom.

    Visual:
            ┌────┐           Stage 1 (narrowest)
           ┌┴────┴┐          Stage 2
          ┌┴──────┴┐         Stage 3
         ┌┴────────┴┐        Stage 4 (widest)
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        top_width: int,       # Width of narrowest (top) stage
        bottom_width: int,    # Width of widest (bottom) stage
        stage_height: int,
        gap: int,             # Vertical gap between stages
        top_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.top_width = top_width
        self.bottom_width = bottom_width
        self.stage_height = stage_height
        self.gap = gap
        self.top_margin = top_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []

        if stage_count < 1:
            return bounds

        if stage_count > 1:
            width_step = (self.bottom_width - self.top_width) / (stage_count - 1)
        else:
            width_step = 0

        for i in range(stage_count):
            stage_top_width = int(self.top_width + (width_step * i))

            if i == stage_count - 1:
                stage_bottom_width = self.bottom_width
            else:
                stage_bottom_width = int(self.top_width + (width_step * (i + 1)))

            top = self.top_margin + (i * (self.stage_height + self.gap))
            left = self.slide_center_x - (stage_top_width // 2)

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=top,
                left=left,
                width=stage_top_width,
                height=self.stage_height,
                top_left_x=self.slide_center_x - (stage_top_width // 2),
                top_right_x=self.slide_center_x + (stage_top_width // 2),
                bottom_left_x=self.slide_center_x - (stage_bottom_width // 2),
                bottom_right_x=self.slide_center_x + (stage_bottom_width // 2),
            ))

        return bounds

    def get_template_type(self) -> str:
        return "pyramid"


class ChevronGeometry(GeometryModel):
    """
    Chevron/arrow geometry: horizontal arrow shapes pointing right.

    Each chevron has a pointed right edge and notched left edge.
    Chevrons overlap at the points.

    Visual:
        ┌────────>  ────────>  ────────>  ────────>
        Stage 1     Stage 2    Stage 3    Stage 4
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        chevron_width: int,
        chevron_height: int,
        point_depth: int,      # How deep the arrow point extends
        overlap: int,          # Horizontal overlap at points
        left_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.chevron_width = chevron_width
        self.chevron_height = chevron_height
        self.point_depth = point_depth
        self.overlap = overlap
        self.left_margin = left_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []

        effective_width = self.chevron_width - self.overlap
        center_y = self.slide_center_y

        for i in range(stage_count):
            left = self.left_margin + (i * effective_width)
            top = center_y - (self.chevron_height // 2)

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=top,
                left=left,
                width=self.chevron_width,
                height=self.chevron_height,
            ))

        return bounds

    def get_template_type(self) -> str:
        return "chevron"

    def is_first_chevron(self, stage_index: int) -> bool:
        """First chevron has flat left edge."""
        return stage_index == 1


class TimelineGeometry(GeometryModel):
    """
    Timeline geometry: events along a horizontal or vertical axis.

    Visual (horizontal):
        ●───────●───────●───────●
        Event 1  Event 2  Event 3  Event 4
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        orientation: str,      # 'horizontal' or 'vertical'
        marker_size: int,
        line_thickness: int,
        start_margin: int,
        end_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.orientation = orientation
        self.marker_size = marker_size
        self.line_thickness = line_thickness
        self.start_margin = start_margin
        self.end_margin = end_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []

        if self.orientation == 'horizontal':
            usable_width = self.slide_width - self.start_margin - self.end_margin
            spacing = usable_width // (stage_count - 1) if stage_count > 1 else 0
            y = self.slide_center_y - (self.marker_size // 2)

            for i in range(stage_count):
                x = self.start_margin + (i * spacing) - (self.marker_size // 2)

                bounds.append(StageBounds(
                    stage_index=i + 1,
                    top=y,
                    left=x,
                    width=self.marker_size,
                    height=self.marker_size,
                ))
        else:
            # Vertical timeline
            usable_height = self.slide_height - self.start_margin - self.end_margin
            spacing = usable_height // (stage_count - 1) if stage_count > 1 else 0
            x = self.slide_center_x - (self.marker_size // 2)

            for i in range(stage_count):
                y = self.start_margin + (i * spacing) - (self.marker_size // 2)

                bounds.append(StageBounds(
                    stage_index=i + 1,
                    top=y,
                    left=x,
                    width=self.marker_size,
                    height=self.marker_size,
                ))

        return bounds

    def get_template_type(self) -> str:
        return "timeline"


class ComparisonGeometry(GeometryModel):
    """
    Comparison geometry: side-by-side columns for comparing items.

    Visual:
        ┌─────────┐  ┌─────────┐  ┌─────────┐
        │ Basic   │  │  Pro    │  │Enterprise│
        │         │  │         │  │         │
        └─────────┘  └─────────┘  └─────────┘
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        column_height: int,
        gap: int,              # Gap between columns
        side_margin: int,      # Left and right margins
        top_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.column_height = column_height
        self.gap = gap
        self.side_margin = side_margin
        self.top_margin = top_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []

        usable_width = self.slide_width - (2 * self.side_margin)
        total_gap = self.gap * (stage_count - 1)
        column_width = (usable_width - total_gap) // stage_count

        for i in range(stage_count):
            left = self.side_margin + (i * (column_width + self.gap))

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=self.top_margin,
                left=left,
                width=column_width,
                height=self.column_height,
            ))

        return bounds

    def get_template_type(self) -> str:
        return "comparison"


# =============================================================================
# Factory Function
# =============================================================================

def create_geometry_model(
    template_type: str,
    slide_width: int,
    slide_height: int,
    params: dict,
) -> GeometryModel:
    """
    Factory function to create appropriate geometry model.

    Args:
        template_type: Type of template (funnel, pyramid, chevron, etc.)
        slide_width: Slide width in EMU
        slide_height: Slide height in EMU
        params: Template-specific parameters

    Returns:
        Appropriate GeometryModel subclass instance
    """
    if template_type == 'funnel':
        return FunnelGeometry(
            slide_width=slide_width,
            slide_height=slide_height,
            top_width=params.get('top_width', int(4.73 * EMU_PER_INCH)),
            bottom_width=params.get('bottom_width', int(2.36 * EMU_PER_INCH)),
            stage_height=params.get('stage_height', int(1.75 * EMU_PER_INCH)),
            overlap=params.get('overlap', int(0.55 * EMU_PER_INCH)),
            top_margin=params.get('top_margin', int(2.0 * EMU_PER_INCH)),
        )

    elif template_type == 'pyramid':
        return PyramidGeometry(
            slide_width=slide_width,
            slide_height=slide_height,
            top_width=params.get('top_width', int(2.0 * EMU_PER_INCH)),
            bottom_width=params.get('bottom_width', int(6.0 * EMU_PER_INCH)),
            stage_height=params.get('stage_height', int(1.0 * EMU_PER_INCH)),
            gap=params.get('gap', int(0.2 * EMU_PER_INCH)),
            top_margin=params.get('top_margin', int(1.5 * EMU_PER_INCH)),
        )

    elif template_type == 'chevron':
        return ChevronGeometry(
            slide_width=slide_width,
            slide_height=slide_height,
            chevron_width=params.get('chevron_width', int(2.5 * EMU_PER_INCH)),
            chevron_height=params.get('chevron_height', int(1.5 * EMU_PER_INCH)),
            point_depth=params.get('point_depth', int(0.4 * EMU_PER_INCH)),
            overlap=params.get('overlap', int(0.3 * EMU_PER_INCH)),
            left_margin=params.get('left_margin', int(1.0 * EMU_PER_INCH)),
        )

    elif template_type == 'timeline':
        return TimelineGeometry(
            slide_width=slide_width,
            slide_height=slide_height,
            orientation=params.get('orientation', 'horizontal'),
            marker_size=params.get('marker_size', int(0.5 * EMU_PER_INCH)),
            line_thickness=params.get('line_thickness', int(0.05 * EMU_PER_INCH)),
            start_margin=params.get('start_margin', int(1.0 * EMU_PER_INCH)),
            end_margin=params.get('end_margin', int(1.0 * EMU_PER_INCH)),
        )

    elif template_type == 'comparison':
        return ComparisonGeometry(
            slide_width=slide_width,
            slide_height=slide_height,
            column_height=params.get('column_height', int(5.0 * EMU_PER_INCH)),
            gap=params.get('gap', int(0.3 * EMU_PER_INCH)),
            side_margin=params.get('side_margin', int(0.5 * EMU_PER_INCH)),
            top_margin=params.get('top_margin', int(1.5 * EMU_PER_INCH)),
        )

    else:
        raise ValueError(f"Unknown template type: {template_type}")


# =============================================================================
# Test
# =============================================================================

if __name__ == "__main__":
    # Test funnel geometry
    print("Testing FunnelGeometry...")

    funnel = FunnelGeometry(
        slide_width=12192000,
        slide_height=6858000,
        top_width=int(4.73 * EMU_PER_INCH),
        bottom_width=int(2.36 * EMU_PER_INCH),
        stage_height=int(1.75 * EMU_PER_INCH),
        overlap=int(0.55 * EMU_PER_INCH),
        top_margin=int(2.0 * EMU_PER_INCH),
    )

    for n in [3, 4, 5, 6, 7]:
        bounds = funnel.calculate_stage_bounds(n)
        print(f"\n{n} stages:")
        for b in bounds:
            width_in = b.width / EMU_PER_INCH
            print(f"  Stage {b.stage_index}: top={b.top/EMU_PER_INCH:.2f}\" width={width_in:.2f}\"")

        # Verify stages stack properly
        for i in range(1, len(bounds)):
            assert bounds[i].top > bounds[i-1].top, "Stages must stack top to bottom"

        # Verify widths narrow
        for i in range(1, len(bounds)):
            assert bounds[i].width <= bounds[i-1].width, "Funnel must narrow"

        # Verify center alignment
        for b in bounds:
            center = (b.top_left_x + b.top_right_x) // 2
            expected_center = funnel.slide_center_x
            assert abs(center - expected_center) < 100, f"Stage {b.stage_index} not centered"

    print("\nAll tests passed!")
