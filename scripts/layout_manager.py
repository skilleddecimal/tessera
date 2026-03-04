"""
Layout Manager for InfographAI Slide Generation

This module provides shared layout infrastructure for all template generators,
ensuring consistent collision avoidance, text zone support, and proper
positioning across all 18 generator types.

Part of the Three-Layer Quality System:
- Layer 1 (Pre-Generation): Validate layout feasibility
- Layer 2 (Generation): This module - dynamic positioning with collision avoidance
- Layer 3 (Post-Generation): Validation with detailed feedback
"""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
from enum import Enum


class ZoneType(Enum):
    """Types of layout zones"""
    TITLE = "title"
    SUBTITLE = "subtitle"
    CONTENT = "content"
    SIDEBAR = "sidebar"
    LABEL = "label"
    FREEFORM = "freeform"
    FOOTER = "footer"


class Alignment(Enum):
    """Text alignment options"""
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


@dataclass
class TextConstraints:
    """Constraints for text content within a zone"""
    max_chars: int = 100
    max_lines: int = 3
    min_font_size: int = 10
    max_font_size: int = 36
    alignment: Alignment = Alignment.CENTER

    def estimate_text_height(self, text: str, font_size: int) -> float:
        """Estimate height needed for text given constraints"""
        # Approximate: 1 line ≈ font_size * 1.2 points, 72 points per inch
        line_height = (font_size * 1.2) / 72

        # Estimate number of lines needed
        chars_per_line = max(1, self.max_chars // self.max_lines) if self.max_lines > 0 else self.max_chars
        num_lines = min(self.max_lines, max(1, len(text) // chars_per_line + 1))

        return line_height * num_lines

    def fits_text(self, text: str) -> bool:
        """Check if text fits within constraints"""
        return len(text) <= self.max_chars


@dataclass
class LayoutZone:
    """A reserved area on the slide"""
    zone_id: str
    zone_type: ZoneType
    x: float  # inches from left
    y: float  # inches from top
    width: float  # inches
    height: float  # inches
    constraints: TextConstraints = field(default_factory=TextConstraints)
    content: Optional[str] = None  # Actual content if assigned

    @property
    def bounds(self) -> Tuple[float, float, float, float]:
        """Return (left, top, right, bottom) bounds"""
        return (self.x, self.y, self.x + self.width, self.y + self.height)

    @property
    def center(self) -> Tuple[float, float]:
        """Return center point (x, y)"""
        return (self.x + self.width / 2, self.y + self.height / 2)

    @property
    def area(self) -> float:
        """Return area in square inches"""
        return self.width * self.height

    def contains_point(self, x: float, y: float) -> bool:
        """Check if a point is within this zone"""
        return (self.x <= x <= self.x + self.width and
                self.y <= y <= self.y + self.height)

    def overlaps(self, other: 'LayoutZone') -> bool:
        """Check if this zone overlaps with another"""
        return not (self.x + self.width <= other.x or
                    other.x + other.width <= self.x or
                    self.y + self.height <= other.y or
                    other.y + other.height <= self.y)

    def overlap_area(self, other: 'LayoutZone') -> float:
        """Calculate overlap area with another zone"""
        if not self.overlaps(other):
            return 0.0

        x_overlap = max(0, min(self.x + self.width, other.x + other.width) -
                        max(self.x, other.x))
        y_overlap = max(0, min(self.y + self.height, other.y + other.height) -
                        max(self.y, other.y))

        return x_overlap * y_overlap

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            'zone_id': self.zone_id,
            'zone_type': self.zone_type.value if isinstance(self.zone_type, ZoneType) else self.zone_type,
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
            'content': self.content
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LayoutZone':
        """Create LayoutZone from dictionary"""
        zone_type = data.get('zone_type', 'content')
        if isinstance(zone_type, str):
            try:
                zone_type = ZoneType(zone_type)
            except ValueError:
                zone_type = ZoneType.CONTENT

        return cls(
            zone_id=data.get('zone_id', data.get('id', 'unknown')),
            zone_type=zone_type,
            x=float(data.get('x', 0)),
            y=float(data.get('y', 0)),
            width=float(data.get('width', 1)),
            height=float(data.get('height', 1)),
            content=data.get('content')
        )


@dataclass
class ContentItem:
    """A content item to be placed on the slide"""
    item_id: str
    label: str
    description: Optional[str] = None
    width: float = 0  # Will be calculated
    height: float = 0  # Will be calculated
    x: float = 0  # Will be assigned by layout manager
    y: float = 0  # Will be assigned by layout manager


@dataclass
class LayoutResult:
    """Result of layout calculation"""
    success: bool
    positions: List[Tuple[float, float, float, float]]  # List of (x, y, width, height)
    scale_factor: float = 1.0
    warnings: List[str] = field(default_factory=list)
    adjustments_made: List[str] = field(default_factory=list)


class LayoutManager:
    """
    Manages slide layout with collision avoidance.

    This class provides the core layout infrastructure used by all template
    generators to ensure consistent, overlap-free slide generation.
    """

    # Standard PowerPoint slide dimensions (16:9)
    DEFAULT_SLIDE_WIDTH = 13.333
    DEFAULT_SLIDE_HEIGHT = 7.5

    # Standard margins
    DEFAULT_MARGIN = 0.3

    def __init__(self,
                 slide_width: float = DEFAULT_SLIDE_WIDTH,
                 slide_height: float = DEFAULT_SLIDE_HEIGHT):
        self.slide_width = slide_width
        self.slide_height = slide_height
        self.occupied_zones: List[LayoutZone] = []
        self.text_zones: List[LayoutZone] = []
        self._margin = self.DEFAULT_MARGIN

    def reset(self):
        """Clear all zones and reset state"""
        self.occupied_zones = []
        self.text_zones = []

    def add_text_zone(self, zone: LayoutZone) -> None:
        """Add a text zone that content must avoid"""
        self.text_zones.append(zone)
        self.occupied_zones.append(zone)

    def add_text_zones_from_dicts(self, zones: List[Dict[str, Any]]) -> None:
        """Add text zones from list of dictionaries (database format)"""
        for zone_dict in zones:
            zone = LayoutZone.from_dict(zone_dict)
            self.add_text_zone(zone)

    def reserve_zone(self, zone: LayoutZone) -> bool:
        """
        Reserve a zone, checking for overlaps.

        Returns True if zone was reserved successfully (no critical overlaps).
        Returns False if zone would cause unacceptable overlap.
        """
        # Check for overlaps with existing zones
        overlapping = self.check_overlap(zone.bounds)

        if overlapping:
            # Calculate total overlap area
            total_overlap = sum(
                zone.overlap_area(self._get_zone_by_id(z_id))
                for z_id in overlapping
                if self._get_zone_by_id(z_id)
            )

            # Allow small overlaps (< 5% of zone area)
            if total_overlap > zone.area * 0.05:
                return False

        self.occupied_zones.append(zone)
        return True

    def _get_zone_by_id(self, zone_id: str) -> Optional[LayoutZone]:
        """Get a zone by its ID"""
        for zone in self.occupied_zones:
            if zone.zone_id == zone_id:
                return zone
        return None

    def get_available_content_area(self) -> Tuple[float, float, float, float]:
        """
        Returns (x, y, width, height) of available space for content.

        This considers:
        - Title and subtitle zones at the top
        - Sidebar zones on the right
        - Footer zones at the bottom
        - Standard margins
        """
        # Start with full slide minus margins
        content_left = self._margin
        content_top = self._margin
        content_right = self.slide_width - self._margin
        content_bottom = self.slide_height - self._margin

        # Adjust for text zones
        for zone in self.text_zones:
            if zone.zone_type in (ZoneType.TITLE, ZoneType.SUBTITLE):
                # Push content below title/subtitle
                zone_bottom = zone.y + zone.height
                content_top = max(content_top, zone_bottom + self._margin)

            elif zone.zone_type == ZoneType.SIDEBAR or (
                zone.zone_type == ZoneType.FREEFORM and zone.x > self.slide_width * 0.6
            ):
                # Push content left of sidebar
                content_right = min(content_right, zone.x - self._margin)

            elif zone.zone_type == ZoneType.FOOTER:
                # Push content above footer
                content_bottom = min(content_bottom, zone.y - self._margin)

        width = max(0, content_right - content_left)
        height = max(0, content_bottom - content_top)

        return (content_left, content_top, width, height)

    def get_header_bottom(self) -> float:
        """Get the bottom Y coordinate of all header zones (title, subtitle)"""
        header_bottom = self._margin

        for zone in self.text_zones:
            if zone.zone_type in (ZoneType.TITLE, ZoneType.SUBTITLE):
                zone_bottom = zone.y + zone.height
                header_bottom = max(header_bottom, zone_bottom)

        return header_bottom

    def get_sidebar_left(self) -> float:
        """Get the left X coordinate of sidebar zones"""
        sidebar_left = self.slide_width

        for zone in self.text_zones:
            if zone.zone_type == ZoneType.SIDEBAR or (
                zone.zone_type == ZoneType.FREEFORM and zone.x > self.slide_width * 0.6
            ):
                sidebar_left = min(sidebar_left, zone.x)

        return sidebar_left

    def fit_content(self,
                    item_count: int,
                    orientation: str = 'horizontal',
                    item_aspect_ratio: float = 1.5,
                    spacing: float = 0.2) -> LayoutResult:
        """
        Calculate positions for N items avoiding overlaps.

        Args:
            item_count: Number of items to place
            orientation: 'horizontal', 'vertical', 'grid', or 'radial'
            item_aspect_ratio: Width/height ratio for items
            spacing: Space between items in inches

        Returns:
            LayoutResult with positions and any warnings
        """
        if item_count <= 0:
            return LayoutResult(success=True, positions=[])

        # Get available content area
        x, y, width, height = self.get_available_content_area()

        if orientation == 'horizontal':
            return self._fit_horizontal(item_count, x, y, width, height,
                                        item_aspect_ratio, spacing)
        elif orientation == 'vertical':
            return self._fit_vertical(item_count, x, y, width, height,
                                      item_aspect_ratio, spacing)
        elif orientation == 'grid':
            return self._fit_grid(item_count, x, y, width, height,
                                  item_aspect_ratio, spacing)
        elif orientation == 'radial':
            return self._fit_radial(item_count, x, y, width, height, spacing)
        else:
            return self._fit_horizontal(item_count, x, y, width, height,
                                        item_aspect_ratio, spacing)

    def _fit_horizontal(self, count: int, x: float, y: float,
                        width: float, height: float,
                        aspect_ratio: float, spacing: float) -> LayoutResult:
        """Fit items horizontally"""
        warnings = []
        adjustments = []

        # Calculate item dimensions
        total_spacing = spacing * (count - 1)
        available_width = width - total_spacing
        item_width = available_width / count
        item_height = min(height, item_width / aspect_ratio)

        # Check if items are too small
        min_item_width = 0.8
        if item_width < min_item_width:
            warnings.append(f"Items may be too small ({item_width:.2f}\" wide)")
            # Scale down count recommendation
            max_items = int((width - spacing) / (min_item_width + spacing))
            warnings.append(f"Recommend max {max_items} items")

        # Center vertically in available space
        y_center = y + (height - item_height) / 2

        positions = []
        for i in range(count):
            item_x = x + i * (item_width + spacing)
            positions.append((item_x, y_center, item_width, item_height))

        return LayoutResult(
            success=True,
            positions=positions,
            warnings=warnings,
            adjustments_made=adjustments
        )

    def _fit_vertical(self, count: int, x: float, y: float,
                      width: float, height: float,
                      aspect_ratio: float, spacing: float) -> LayoutResult:
        """Fit items vertically"""
        warnings = []

        # Calculate item dimensions
        total_spacing = spacing * (count - 1)
        available_height = height - total_spacing
        item_height = available_height / count
        item_width = min(width, item_height * aspect_ratio)

        # Check if items are too small
        min_item_height = 0.5
        if item_height < min_item_height:
            warnings.append(f"Items may be too small ({item_height:.2f}\" tall)")
            max_items = int((height - spacing) / (min_item_height + spacing))
            warnings.append(f"Recommend max {max_items} items")

        # Center horizontally
        x_center = x + (width - item_width) / 2

        positions = []
        for i in range(count):
            item_y = y + i * (item_height + spacing)
            positions.append((x_center, item_y, item_width, item_height))

        return LayoutResult(success=True, positions=positions, warnings=warnings)

    def _fit_grid(self, count: int, x: float, y: float,
                  width: float, height: float,
                  aspect_ratio: float, spacing: float) -> LayoutResult:
        """Fit items in a grid"""
        import math

        # Calculate optimal grid dimensions
        cols = math.ceil(math.sqrt(count * aspect_ratio))
        rows = math.ceil(count / cols)

        # Calculate item dimensions
        item_width = (width - spacing * (cols - 1)) / cols
        item_height = (height - spacing * (rows - 1)) / rows

        # Maintain aspect ratio
        if item_width / item_height > aspect_ratio:
            item_width = item_height * aspect_ratio
        else:
            item_height = item_width / aspect_ratio

        positions = []
        for i in range(count):
            row = i // cols
            col = i % cols
            item_x = x + col * (item_width + spacing)
            item_y = y + row * (item_height + spacing)
            positions.append((item_x, item_y, item_width, item_height))

        return LayoutResult(success=True, positions=positions)

    def _fit_radial(self, count: int, x: float, y: float,
                    width: float, height: float, spacing: float) -> LayoutResult:
        """Fit items in a radial/circular arrangement"""
        import math

        # Calculate center and radius
        center_x = x + width / 2
        center_y = y + height / 2
        radius = min(width, height) / 2 - spacing

        # Calculate item size based on arc length
        arc_length = 2 * math.pi * radius / count
        item_size = min(arc_length * 0.8, radius * 0.4)

        positions = []
        for i in range(count):
            angle = 2 * math.pi * i / count - math.pi / 2  # Start from top
            item_x = center_x + radius * math.cos(angle) - item_size / 2
            item_y = center_y + radius * math.sin(angle) - item_size / 2
            positions.append((item_x, item_y, item_size, item_size))

        return LayoutResult(success=True, positions=positions)

    def check_overlap(self, bounds: Tuple[float, float, float, float]) -> List[str]:
        """
        Returns IDs of zones that overlap with the given bounds.

        Args:
            bounds: (left, top, right, bottom) tuple

        Returns:
            List of zone IDs that overlap
        """
        left, top, right, bottom = bounds
        width = right - left
        height = bottom - top

        test_zone = LayoutZone(
            zone_id='_test',
            zone_type=ZoneType.CONTENT,
            x=left,
            y=top,
            width=width,
            height=height
        )

        overlapping = []
        for zone in self.occupied_zones:
            if test_zone.overlaps(zone):
                overlapping.append(zone.zone_id)

        return overlapping

    def calculate_safe_positions(self,
                                 count: int,
                                 base_positions: List[Tuple[float, float, float, float]],
                                 allow_scaling: bool = True) -> LayoutResult:
        """
        Adjust positions to avoid text zones and stay on slide.

        Args:
            count: Number of items
            base_positions: Original positions [(x, y, width, height), ...]
            allow_scaling: Whether to scale items if needed

        Returns:
            LayoutResult with adjusted positions
        """
        if not base_positions:
            return LayoutResult(success=True, positions=[])

        warnings = []
        adjustments = []

        # Get available area
        avail_x, avail_y, avail_w, avail_h = self.get_available_content_area()

        # Calculate current bounds
        min_x = min(p[0] for p in base_positions)
        min_y = min(p[1] for p in base_positions)
        max_x = max(p[0] + p[2] for p in base_positions)
        max_y = max(p[1] + p[3] for p in base_positions)

        current_width = max_x - min_x
        current_height = max_y - min_y

        # Calculate required offset and scale
        x_offset = 0
        y_offset = 0
        scale = 1.0

        # Check if content needs to move down (below header)
        if min_y < avail_y:
            y_offset = avail_y - min_y
            adjustments.append(f"Moved content down by {y_offset:.2f}\"")

        # Check if content needs to move left (away from sidebar)
        if max_x > avail_x + avail_w:
            x_offset = (avail_x + avail_w) - max_x
            adjustments.append(f"Moved content left by {abs(x_offset):.2f}\"")

        # Check if content exceeds available height
        if current_height + y_offset > avail_h and allow_scaling:
            scale = avail_h / (current_height + y_offset)
            scale = max(0.5, scale)  # Don't scale below 50%
            adjustments.append(f"Scaled to {scale:.0%} to fit")

        # Check if content exceeds available width
        if current_width > avail_w and allow_scaling:
            width_scale = avail_w / current_width
            scale = min(scale, width_scale)
            scale = max(0.5, scale)
            if width_scale < scale:
                adjustments.append(f"Scaled to {scale:.0%} for width")

        # Apply transformations
        adjusted_positions = []
        for px, py, pw, ph in base_positions:
            # Apply offset
            new_x = px + x_offset
            new_y = py + y_offset

            # Apply scaling (scale from top-left of content area)
            if scale != 1.0:
                new_x = avail_x + (new_x - min_x) * scale
                new_y = avail_y + (new_y - min_y) * scale
                pw *= scale
                ph *= scale

            adjusted_positions.append((new_x, new_y, pw, ph))

        # Final bounds check
        for i, (px, py, pw, ph) in enumerate(adjusted_positions):
            if px < 0:
                warnings.append(f"Item {i+1} extends past left edge")
            if py < 0:
                warnings.append(f"Item {i+1} extends past top edge")
            if px + pw > self.slide_width:
                warnings.append(f"Item {i+1} extends past right edge")
            if py + ph > self.slide_height:
                warnings.append(f"Item {i+1} extends past bottom edge")

        return LayoutResult(
            success=len(warnings) == 0,
            positions=adjusted_positions,
            scale_factor=scale,
            warnings=warnings,
            adjustments_made=adjustments
        )

    def get_funnel_layout(self,
                          stage_count: int,
                          base_positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
                          ) -> LayoutResult:
        """
        Calculate safe positions for funnel/pyramid shapes.

        Args:
            stage_count: Number of funnel stages
            base_positions: Original positions as [(position, size), ...]
                           where position = (x, y) and size = (width, height)

        Returns:
            LayoutResult with adjusted positions
        """
        if not base_positions:
            return LayoutResult(success=True, positions=[])

        warnings = []
        adjustments = []

        # Convert to (x, y, width, height) format
        flat_positions = [
            (pos[0], pos[1], size[0], size[1])
            for (pos, size) in base_positions
        ]

        # Get available area
        avail_x, avail_y, avail_w, avail_h = self.get_available_content_area()
        header_bottom = self.get_header_bottom()
        sidebar_left = self.get_sidebar_left()

        # Calculate current funnel bounds
        first_y = flat_positions[0][1]
        last_pos = flat_positions[-1]
        last_bottom = last_pos[1] + last_pos[3]
        funnel_height = last_bottom - first_y

        max_width = max(p[2] for p in flat_positions)

        # Calculate required start position (below header)
        required_start = header_bottom + self._margin
        content_bottom = self.slide_height - self._margin
        available_height = content_bottom - required_start

        # Calculate offset and scale
        y_offset = 0
        y_scale = 1.0
        x_scale = 1.0

        if first_y < required_start:
            y_offset = required_start - first_y
            adjustments.append(f"Offset funnel down by {y_offset:.2f}\"")

        # Check if funnel exceeds available height
        new_bottom = last_bottom + y_offset
        if new_bottom > content_bottom:
            y_scale = available_height / funnel_height
            y_scale = max(0.5, y_scale)
            y_offset = required_start - first_y  # Recalculate with scaling
            adjustments.append(f"Scaled funnel height to {y_scale:.0%}")

        # Check if funnel exceeds available width (sidebar)
        available_width = sidebar_left - self._margin - avail_x
        if max_width > available_width:
            x_scale = available_width / max_width
            x_scale = max(0.6, x_scale)
            adjustments.append(f"Scaled funnel width to {x_scale:.0%}")

        # Apply transformations
        adjusted_positions = []
        for px, py, pw, ph in flat_positions:
            # Apply vertical offset and scale
            new_y = required_start + (py - first_y) * y_scale
            new_h = ph * y_scale

            # Apply horizontal scale (center the narrower funnel)
            new_w = pw * x_scale
            center_x = px + pw / 2
            new_x = center_x - new_w / 2

            adjusted_positions.append((new_x, new_y, new_w, new_h))

        # Convert back to ((x, y), (width, height)) format
        result_positions = [
            ((p[0], p[1]), (p[2], p[3])) for p in adjusted_positions
        ]

        return LayoutResult(
            success=True,
            positions=adjusted_positions,  # Keep flat format for compatibility
            scale_factor=min(x_scale, y_scale),
            warnings=warnings,
            adjustments_made=adjustments
        )


# Standard layout templates for common slide types
STANDARD_LAYOUTS = {
    'title_content': {
        'title': LayoutZone(
            zone_id='title',
            zone_type=ZoneType.TITLE,
            x=0.5, y=0.3, width=12.0, height=0.8,
            constraints=TextConstraints(max_chars=60, max_lines=2,
                                        min_font_size=28, max_font_size=36)
        ),
        'subtitle': LayoutZone(
            zone_id='subtitle',
            zone_type=ZoneType.SUBTITLE,
            x=0.5, y=1.1, width=12.0, height=0.5,
            constraints=TextConstraints(max_chars=80, max_lines=2,
                                        min_font_size=14, max_font_size=18)
        ),
        'content_top': 1.9,
        'content_bottom': 7.2,
        'safe_margins': {'left': 0.5, 'right': 0.5, 'bottom': 0.3}
    },

    'title_content_sidebar': {
        'title': LayoutZone(
            zone_id='title',
            zone_type=ZoneType.TITLE,
            x=0.5, y=0.3, width=9.5, height=0.8,
            constraints=TextConstraints(max_chars=50, max_lines=2,
                                        min_font_size=28, max_font_size=36)
        ),
        'subtitle': LayoutZone(
            zone_id='subtitle',
            zone_type=ZoneType.SUBTITLE,
            x=0.5, y=1.1, width=9.5, height=0.5,
            constraints=TextConstraints(max_chars=70, max_lines=2,
                                        min_font_size=14, max_font_size=18)
        ),
        'sidebar': LayoutZone(
            zone_id='sidebar',
            zone_type=ZoneType.SIDEBAR,
            x=10.5, y=2.0, width=2.5, height=5.0,
            constraints=TextConstraints(max_chars=200, max_lines=15,
                                        min_font_size=10, max_font_size=14)
        ),
        'content_right_edge': 10.0,
        'safe_margins': {'left': 0.5, 'right': 0.5, 'bottom': 0.3}
    },

    'title_only': {
        'title': LayoutZone(
            zone_id='title',
            zone_type=ZoneType.TITLE,
            x=0.5, y=0.3, width=12.333, height=1.0,
            constraints=TextConstraints(max_chars=60, max_lines=2,
                                        min_font_size=32, max_font_size=44)
        ),
        'content_top': 1.5,
        'content_bottom': 7.2,
        'safe_margins': {'left': 0.5, 'right': 0.5, 'bottom': 0.3}
    },

    'full_content': {
        'content_top': 0.3,
        'content_bottom': 7.2,
        'safe_margins': {'left': 0.3, 'right': 0.3, 'bottom': 0.3}
    },

    'two_column': {
        'title': LayoutZone(
            zone_id='title',
            zone_type=ZoneType.TITLE,
            x=0.5, y=0.3, width=12.333, height=0.8,
            constraints=TextConstraints(max_chars=60, max_lines=2,
                                        min_font_size=28, max_font_size=36)
        ),
        'left_column': LayoutZone(
            zone_id='left_column',
            zone_type=ZoneType.CONTENT,
            x=0.5, y=1.5, width=6.0, height=5.5,
            constraints=TextConstraints(max_chars=300, max_lines=15,
                                        min_font_size=12, max_font_size=18)
        ),
        'right_column': LayoutZone(
            zone_id='right_column',
            zone_type=ZoneType.CONTENT,
            x=6.833, y=1.5, width=6.0, height=5.5,
            constraints=TextConstraints(max_chars=300, max_lines=15,
                                        min_font_size=12, max_font_size=18)
        ),
        'safe_margins': {'left': 0.5, 'right': 0.5, 'bottom': 0.3}
    }
}


def create_layout_manager_for_template(text_zones: List[Dict[str, Any]] = None) -> LayoutManager:
    """
    Factory function to create a LayoutManager initialized with text zones.

    Args:
        text_zones: List of text zone dictionaries from database

    Returns:
        Configured LayoutManager instance
    """
    manager = LayoutManager()

    if text_zones:
        manager.add_text_zones_from_dicts(text_zones)

    return manager


def get_template_capacity(template_type: str) -> Dict[str, int]:
    """
    Get recommended capacity limits for a template type.

    Args:
        template_type: Type of template (funnel, process, list, etc.)

    Returns:
        Dictionary with max_items and other limits
    """
    capacities = {
        'funnel': {'max_items': 6, 'min_items': 2, 'optimal_items': 4},
        'pyramid': {'max_items': 5, 'min_items': 2, 'optimal_items': 3},
        'process_horizontal': {'max_items': 7, 'min_items': 2, 'optimal_items': 5},
        'process_vertical': {'max_items': 6, 'min_items': 2, 'optimal_items': 4},
        'list': {'max_items': 8, 'min_items': 1, 'optimal_items': 5},
        'cards': {'max_items': 6, 'min_items': 2, 'optimal_items': 4},
        'timeline': {'max_items': 6, 'min_items': 2, 'optimal_items': 4},
        'cycle': {'max_items': 8, 'min_items': 3, 'optimal_items': 5},
        'stats': {'max_items': 4, 'min_items': 1, 'optimal_items': 3},
        'comparison': {'max_items': 3, 'min_items': 2, 'optimal_items': 2},
        'hierarchy': {'max_items': 12, 'min_items': 2, 'optimal_items': 7},
        'venn': {'max_items': 3, 'min_items': 2, 'optimal_items': 2},
        'matrix_2x2': {'max_items': 4, 'min_items': 4, 'optimal_items': 4},
        'matrix_3x3': {'max_items': 9, 'min_items': 9, 'optimal_items': 9},
        'chart': {'max_items': 8, 'min_items': 2, 'optimal_items': 5},
        'content': {'max_items': 10, 'min_items': 1, 'optimal_items': 5},
        'media': {'max_items': 4, 'min_items': 1, 'optimal_items': 2},
        'generic': {'max_items': 6, 'min_items': 1, 'optimal_items': 4},
    }

    return capacities.get(template_type, {'max_items': 6, 'min_items': 1, 'optimal_items': 4})
