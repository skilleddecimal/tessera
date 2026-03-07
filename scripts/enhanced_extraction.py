"""
Enhanced extraction module for Shape Recognition & Auto-Learning System.

Extends pptx_to_template.py with:
- SVG path extraction for freeform shapes
- Polygon point extraction for custom shapes
- Geometry hashing for deduplication
- Database integration for storing learned shapes

Usage:
    from enhanced_extraction import extract_with_learning

    shapes = extract_with_learning("design.pptx")
"""

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from xml.etree import ElementTree as ET

from pptx import Presentation
from pptx.util import Inches, Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE

# Import from db_interface
from db_interface import ShapeDB, ShapeFingerprint, ShapeRecord, get_db


# ═══════════════════════════════════════════════════════════════════════════════
# Enhanced Color & Theme Data Models
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class GradientInfo:
    """Detailed gradient information."""
    type: str = "none"                    # 'linear', 'radial', 'path', 'none'
    angle: float = 0.0                    # Rotation angle in degrees (for linear)
    direction: str = ""                   # 'top-to-bottom', 'left-to-right', 'diagonal-tl-br', etc.
    stops: List[Dict[str, Any]] = field(default_factory=list)  # [{color, position, alpha}]
    center_x: float = 0.5                 # For radial gradients (0-1)
    center_y: float = 0.5                 # For radial gradients (0-1)
    focus_scale_x: float = 1.0            # For radial gradients
    focus_scale_y: float = 1.0            # For radial gradients

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GradientInfo':
        valid_fields = {k for k in cls.__dataclass_fields__.keys()}
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered_data)


@dataclass
class TypographyInfo:
    """Detailed typography information."""
    font_family: str = ""                 # e.g., 'Arial', 'Calibri', 'Roboto'
    font_size: float = 0.0                # In points
    font_weight: str = "normal"           # 'normal', 'bold', 'light', '100'-'900'
    font_style: str = "normal"            # 'normal', 'italic', 'oblique'
    text_decoration: str = "none"         # 'none', 'underline', 'strikethrough', 'both'
    text_transform: str = "none"          # 'none', 'uppercase', 'lowercase', 'capitalize'
    letter_spacing: float = 0.0           # In points
    line_spacing: float = 1.0             # Line height multiplier
    paragraph_spacing: float = 0.0        # Space between paragraphs in points
    text_align: str = "left"              # 'left', 'center', 'right', 'justify'
    vertical_align: str = "top"           # 'top', 'middle', 'bottom'
    text_anchor: str = "top-left"         # Text anchor point
    margins: Dict[str, float] = field(default_factory=dict)  # {top, right, bottom, left}
    word_wrap: bool = True                # Whether text wraps

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TypographyInfo':
        valid_fields = {k for k in cls.__dataclass_fields__.keys()}
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered_data)


@dataclass
class ShadowEffect:
    """Shadow effect properties."""
    enabled: bool = False
    type: str = "outer"                   # 'outer', 'inner', 'perspective'
    color: str = "#000000"
    alpha: float = 0.5                    # Transparency (0-1)
    blur_radius: float = 4.0              # In points
    distance: float = 3.0                 # Offset distance in points
    angle: float = 45.0                   # Direction angle in degrees
    scale_x: float = 1.0                  # Horizontal scale
    scale_y: float = 1.0                  # Vertical scale

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GlowEffect:
    """Glow effect properties."""
    enabled: bool = False
    color: str = "#FFFF00"
    alpha: float = 0.6
    radius: float = 4.0                   # Glow radius in points

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Effect3D:
    """3D effect properties."""
    enabled: bool = False
    bevel_type: str = "none"              # 'none', 'circle', 'relaxedInset', 'cross', etc.
    bevel_width: float = 0.0
    bevel_height: float = 0.0
    depth: float = 0.0                    # Extrusion depth
    contour_width: float = 0.0
    material: str = "standard"            # 'standard', 'matte', 'plastic', 'metal'
    lighting: str = "balanced"            # 'balanced', 'bright', 'harsh', 'soft'
    lighting_angle: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ReflectionEffect:
    """Reflection effect properties."""
    enabled: bool = False
    blur_radius: float = 0.0
    start_alpha: float = 0.5
    end_alpha: float = 0.0
    distance: float = 0.0
    direction: str = "bottom"             # 'bottom', 'top', 'left', 'right'
    size: float = 0.5                     # Reflection size as fraction

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ShapeEffects:
    """All visual effects for a shape."""
    shadow: Optional[ShadowEffect] = None
    glow: Optional[GlowEffect] = None
    effect_3d: Optional[Effect3D] = None
    reflection: Optional[ReflectionEffect] = None
    soft_edges: float = 0.0               # Soft edge radius in points

    def to_dict(self) -> Dict[str, Any]:
        d = {}
        if self.shadow:
            d['shadow'] = self.shadow.to_dict()
        if self.glow:
            d['glow'] = self.glow.to_dict()
        if self.effect_3d:
            d['effect_3d'] = self.effect_3d.to_dict()
        if self.reflection:
            d['reflection'] = self.reflection.to_dict()
        d['soft_edges'] = self.soft_edges
        return d


@dataclass
class BorderStyle:
    """Border/line style properties."""
    color: str = ""                       # Hex color
    width: float = 0.0                    # In points
    style: str = "solid"                  # 'solid', 'dashed', 'dotted', 'dash-dot', 'none'
    dash_pattern: List[float] = field(default_factory=list)  # Custom dash pattern
    cap_type: str = "flat"                # 'flat', 'round', 'square'
    join_type: str = "round"              # 'round', 'bevel', 'miter'
    compound_type: str = "single"         # 'single', 'double', 'thick-thin', 'thin-thick'
    corner_radius: float = 0.0            # For rounded rectangles, in points
    opacity: float = 1.0                  # Line transparency (0.0 = fully transparent, 1.0 = opaque)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ColorThemeInfo:
    """Slide/template-level color theme information."""
    theme_name: str = ""                  # e.g., 'Office Theme', 'Custom Theme'
    color_scheme: str = ""                # e.g., 'Office', 'Blue Warm', 'custom'

    # Core theme colors (from PPTX theme)
    accent_colors: List[str] = field(default_factory=list)  # Accent1-6
    background_colors: List[str] = field(default_factory=list)  # dk1, lt1, dk2, lt2
    hyperlink_color: str = ""
    followed_hyperlink_color: str = ""

    # Extracted palette analysis
    dominant_colors: List[str] = field(default_factory=list)  # Top 5 most used
    color_palette: List[str] = field(default_factory=list)     # All unique colors
    color_harmony: str = ""               # 'complementary', 'analogous', 'triadic', 'monochromatic'
    color_temperature: str = ""           # 'warm', 'cool', 'neutral', 'mixed'
    contrast_ratio: float = 0.0           # Average contrast between text and background

    # Color frequency
    color_usage: Dict[str, int] = field(default_factory=dict)  # {color: count}

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ═══════════════════════════════════════════════════════════════════════════════
# Text Zone Data Model
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class TextZone:
    """
    Represents an area on a slide where text can be safely placed.

    Text zones are extracted from uploaded templates and used to intelligently
    place additional textual content without overlapping infographic shapes.
    """
    zone_id: str                              # Unique identifier
    zone_type: str = "freeform"               # 'title', 'subtitle', 'label', 'description', 'freeform'

    # Absolute bounds (in inches)
    x: float = 0.0
    y: float = 0.0
    width: float = 1.0
    height: float = 0.5

    # Relative bounds (0-1 normalized to slide dimensions)
    rel_x: float = 0.0
    rel_y: float = 0.0
    rel_width: float = 0.1
    rel_height: float = 0.05

    # Association with infographic elements
    stage_index: Optional[int] = None         # Which stage this zone belongs to (0-indexed), None for global
    shape_id: Optional[str] = None            # Associated shape ID (for labels near shapes)

    # Content constraints
    max_chars: int = 100                      # Maximum characters that fit
    min_font_size: int = 10                   # Minimum font size (points)
    max_font_size: int = 24                   # Maximum font size (points)
    alignment: str = "left"                   # 'left', 'center', 'right'

    # Styling (learned from template)
    font_family: Optional[str] = None         # e.g., 'Arial', 'Calibri'
    font_color: Optional[str] = None          # Hex color (#RRGGBB)
    font_weight: Optional[str] = None         # 'normal', 'bold'

    # Original text content (for reference)
    original_text: str = ""                   # Text that was in this zone in the template

    # Metadata
    priority: int = 5                         # Higher = more important to fill (1-10)
    source: str = "learned"                   # 'learned' (from textbox) or 'detected' (from empty space)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database storage."""
        return {
            'zone_id': self.zone_id,
            'zone_type': self.zone_type,
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
            'rel_x': self.rel_x,
            'rel_y': self.rel_y,
            'rel_width': self.rel_width,
            'rel_height': self.rel_height,
            'stage_index': self.stage_index,
            'shape_id': self.shape_id,
            'max_chars': self.max_chars,
            'min_font_size': self.min_font_size,
            'max_font_size': self.max_font_size,
            'alignment': self.alignment,
            'font_family': self.font_family,
            'font_color': self.font_color,
            'font_weight': self.font_weight,
            'original_text': self.original_text,
            'priority': self.priority,
            'source': self.source,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TextZone':
        """Create TextZone from dictionary."""
        valid_fields = {k for k in cls.__dataclass_fields__.keys()}
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered_data)

    def get_bounds(self) -> Dict[str, float]:
        """Get absolute bounds as dictionary."""
        return {'x': self.x, 'y': self.y, 'width': self.width, 'height': self.height}

    def get_relative_bounds(self) -> Dict[str, float]:
        """Get relative bounds as dictionary."""
        return {'x': self.rel_x, 'y': self.rel_y, 'width': self.rel_width, 'height': self.rel_height}


# ═══════════════════════════════════════════════════════════════════════════════
# Shape Data Types System
# ═══════════════════════════════════════════════════════════════════════════════

from enum import Enum

class ShapeDataType(str, Enum):
    """Data types that a shape can accept."""
    FREE_TEXT = "free_text"           # Any text (default)
    DATE = "date"                     # MM/DD/YYYY, YYYY-MM-DD, etc.
    YEAR = "year"                     # YYYY
    NUMBER = "number"                 # Integer values (1,000, 500K, 2M)
    PERCENTAGE = "percentage"         # 0-100%, up to 100.0%
    CURRENCY = "currency"             # $1,234.56, $1.2M
    SHORT_LABEL = "short_label"       # 1-3 words max
    TITLE = "title"                   # Heading text
    DESCRIPTION = "description"       # Longer explanatory text


# Implicit constraints for each data type
DATA_TYPE_CONSTRAINTS = {
    ShapeDataType.FREE_TEXT: {
        "max_chars": 200,
        "max_words": None,
        "pattern": None,
        "description": "Any text content"
    },
    ShapeDataType.DATE: {
        "max_chars": 10,
        "max_words": 1,
        "pattern": r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}",
        "description": "Date format (e.g., 03/15/2024)"
    },
    ShapeDataType.YEAR: {
        "max_chars": 4,
        "max_words": 1,
        "pattern": r"\d{4}",
        "description": "4-digit year (e.g., 2024)"
    },
    ShapeDataType.NUMBER: {
        "max_chars": 15,
        "max_words": 1,
        "pattern": r"[\d,KMB.]+",
        "description": "Formatted number (e.g., 1,500 or 2M)"
    },
    ShapeDataType.PERCENTAGE: {
        "max_chars": 6,
        "max_words": 1,
        "pattern": r"\d{1,3}(\.\d)?%",
        "description": "Percentage (e.g., 85%, 12.5%)"
    },
    ShapeDataType.CURRENCY: {
        "max_chars": 15,
        "max_words": 1,
        "pattern": r"\$[\d,KMB.]+",
        "description": "Currency (e.g., $1,234, $2.5M)"
    },
    ShapeDataType.SHORT_LABEL: {
        "max_chars": 25,
        "max_words": 3,
        "pattern": None,
        "description": "1-3 concise words"
    },
    ShapeDataType.TITLE: {
        "max_chars": 50,
        "max_words": 8,
        "pattern": None,
        "description": "Heading text (5-8 words)"
    },
    ShapeDataType.DESCRIPTION: {
        "max_chars": 150,
        "max_words": 30,
        "pattern": None,
        "description": "Longer explanatory text"
    },
}


def detect_data_type(text: str) -> Tuple[str, float]:
    """
    Auto-detect data type from text content.

    Args:
        text: The text content to analyze

    Returns:
        Tuple of (data_type, confidence) where confidence is 0.0-1.0
    """
    text = text.strip()

    if not text:
        return ("free_text", 0.0)

    # Year pattern: exactly 4 digits, typically 1900-2100
    if re.match(r'^(19|20|21)\d{2}$', text):
        return ("year", 0.95)

    # Date patterns
    date_patterns = [
        r'^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$',  # MM/DD/YYYY or M/D/YY
        r'^\d{4}[/-]\d{1,2}[/-]\d{1,2}$',     # YYYY-MM-DD
        r'^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}$',
    ]
    for pattern in date_patterns:
        if re.match(pattern, text, re.IGNORECASE):
            return ("date", 0.90)

    # Percentage: ends with %
    if re.match(r'^[\d,.]+%$', text):
        return ("percentage", 0.95)

    # Currency: starts with $ or ends with currency indicator
    if re.match(r'^\$[\d,KMB.]+$', text, re.IGNORECASE) or re.match(r'^[\d,.]+ ?(USD|EUR|GBP)$', text):
        return ("currency", 0.90)

    # Number: purely numeric with optional formatting
    if re.match(r'^[\d,]+(\.\d+)?[KMB]?$', text, re.IGNORECASE):
        return ("number", 0.85)

    # Short label: 1-3 words, typically title case or ALL CAPS
    words = text.split()
    if len(words) <= 3 and len(text) <= 25:
        if text.isupper() or text.istitle() or all(w[0].isupper() for w in words if w):
            return ("short_label", 0.75)

    # Title: medium length, typically at top of shape hierarchy
    if len(words) <= 8 and len(text) <= 50:
        return ("title", 0.60)

    # Description: longer text
    if len(words) > 8 or len(text) > 50:
        return ("description", 0.70)

    return ("free_text", 0.50)


# ═══════════════════════════════════════════════════════════════════════════════
# Shape Applicability System
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ShapeApplicability:
    """
    Defines which templates a shape works well with.

    Tiers:
        1 = Universal: Works well on any infographic (rectangles, circles, etc.)
        2 = Template-Specific: Works on certain template categories (chevrons → process)
        3 = Unique: Learned from one specific design, only works there
    """
    tier: int = 1                                     # 1=universal, 2=template-specific, 3=unique
    allowed_templates: List[str] = field(default_factory=list)    # Empty = all; ['funnel', 'pyramid'] = specific
    disallowed_templates: List[str] = field(default_factory=list) # Explicit exclusions
    preferred_templates: List[str] = field(default_factory=list)  # Where it looks best
    orientation: str = "any"                          # 'horizontal', 'vertical', 'any'
    min_count: int = 1                                # Minimum items to look good
    max_count: int = 10                               # Maximum before it looks crowded
    source_template: str = ""                         # Original template (for tier 3)
    user_classified: bool = False                     # True if user manually classified
    auto_confidence: float = 0.0                      # Confidence of auto-detection (0-1)

    # Data type constraints (NEW)
    data_types: List[str] = field(default_factory=lambda: ["free_text"])  # Allowed data types
    suggested_data_type: str = ""                     # Auto-detected suggestion
    data_type_confidence: float = 0.0                 # Confidence of data type detection (0-1)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ShapeApplicability':
        valid_fields = {k for k in cls.__dataclass_fields__.keys()}
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered_data)

    def is_compatible_with(self, template_type: str) -> bool:
        """Check if this shape is compatible with a given template type."""
        # If disallowed, return False
        if template_type in self.disallowed_templates:
            return False
        # If allowed list is empty, it's universal (compatible with all)
        if not self.allowed_templates:
            return True
        # Check if template is in allowed list
        return template_type in self.allowed_templates

    def get_compatibility_score(self, template_type: str) -> float:
        """
        Get a compatibility score for a template (0-1).
        1.0 = preferred, 0.8 = allowed, 0.0 = disallowed
        """
        if template_type in self.disallowed_templates:
            return 0.0
        if template_type in self.preferred_templates:
            return 1.0
        if not self.allowed_templates or template_type in self.allowed_templates:
            return 0.8
        return 0.3  # Not explicitly allowed but not disallowed


# Universal shapes that work on any template
UNIVERSAL_SHAPES = [
    'RECTANGLE', 'ROUNDED_RECTANGLE', 'OVAL', 'CIRCLE',
    'SQUARE', 'ROUNDED_SQUARE', 'FRAME', 'BLOCK_ARC',
    'TEXT_BOX', 'PICTURE', 'PLACEHOLDER',
]

# Template-specific shape mappings
# Format: shape_type → (preferred_templates, disallowed_templates, orientation)
TEMPLATE_SHAPE_MAPPING = {
    'CHEVRON': (['process_horizontal', 'chevron_process', 'timeline'], ['funnel', 'pyramid'], 'horizontal'),
    'NOTCHED_RIGHT_ARROW': (['process_horizontal', 'chevron_process'], ['funnel', 'pyramid'], 'horizontal'),
    'RIGHT_ARROW': (['process_horizontal', 'timeline', 'roadmap'], [], 'horizontal'),
    'LEFT_ARROW': (['process_horizontal'], [], 'horizontal'),
    'DOWN_ARROW': (['process_vertical', 'funnel', 'pyramid'], ['process_horizontal'], 'vertical'),
    'UP_ARROW': (['pyramid', 'staircase'], ['funnel'], 'vertical'),
    'TRAPEZOID': (['funnel', 'pyramid'], ['process_horizontal', 'chevron_process'], 'vertical'),
    'DIAMOND': (['flowchart', 'hierarchy', 'org_chart'], [], 'any'),
    'HEXAGON': (['cycle_diagram', 'hub_and_spoke'], [], 'any'),
    'PENTAGON': (['cycle_diagram', 'porter_five_forces'], [], 'any'),
    'STAR_5_POINT': (['stats', 'cards', 'kpi_dashboard'], [], 'any'),
    'STAR_6_POINT': (['stats', 'cards'], [], 'any'),
    'FLOWCHART_PROCESS': (['flowchart', 'process_horizontal', 'process_vertical'], [], 'any'),
    'FLOWCHART_DECISION': (['flowchart'], [], 'any'),
    'FLOWCHART_TERMINATOR': (['flowchart', 'timeline'], [], 'any'),
    'PARALLELOGRAM': (['process_horizontal', 'comparison'], [], 'horizontal'),
    'BENT_ARROW': (['customer_journey', 'roadmap'], [], 'any'),
    'U_TURN_ARROW': (['cycle_diagram', 'customer_journey'], [], 'any'),
    'CIRCULAR_ARROW': (['cycle_diagram'], [], 'any'),
    'DONUT': (['donut_chart', 'cycle_diagram', 'target_rings'], [], 'any'),
    'PIE': (['pie_chart'], [], 'any'),
    'BLOCK_ARC': (['gauge_chart', 'cycle_diagram'], [], 'any'),
}


def detect_shape_applicability(
    shape_type: str,
    auto_shape_type: str = "",
    source_template: str = "",
    is_custom: bool = False
) -> ShapeApplicability:
    """
    Auto-detect shape applicability based on shape type.

    Args:
        shape_type: The shape type (e.g., 'auto_shape', 'freeform')
        auto_shape_type: The MSO auto shape type (e.g., 'CHEVRON', 'TRAPEZOID')
        source_template: The template this shape was extracted from
        is_custom: Whether this is a custom/freeform shape

    Returns:
        ShapeApplicability with auto-detected settings
    """
    applicability = ShapeApplicability()

    # Normalize the auto_shape_type for lookup
    ast_upper = auto_shape_type.upper().replace("MSO_AUTO_SHAPE_TYPE.", "").replace("MSO_SHAPE.", "")

    # Check if it's a universal shape
    if ast_upper in UNIVERSAL_SHAPES or shape_type in ['text_box', 'picture', 'placeholder']:
        applicability.tier = 1
        applicability.auto_confidence = 0.95
        return applicability

    # Check template-specific mapping
    if ast_upper in TEMPLATE_SHAPE_MAPPING:
        preferred, disallowed, orientation = TEMPLATE_SHAPE_MAPPING[ast_upper]
        applicability.tier = 2
        applicability.preferred_templates = preferred.copy()
        applicability.allowed_templates = preferred.copy()  # Start with preferred as allowed
        applicability.disallowed_templates = disallowed.copy()
        applicability.orientation = orientation
        applicability.auto_confidence = 0.85
        return applicability

    # Check for arrow-like shapes (catch-all for arrows)
    if 'ARROW' in ast_upper:
        applicability.tier = 2
        applicability.preferred_templates = ['process_horizontal', 'process_vertical', 'timeline']
        applicability.allowed_templates = ['process_horizontal', 'process_vertical', 'timeline', 'flowchart']
        if 'RIGHT' in ast_upper or 'LEFT' in ast_upper:
            applicability.orientation = 'horizontal'
        elif 'UP' in ast_upper or 'DOWN' in ast_upper:
            applicability.orientation = 'vertical'
        applicability.auto_confidence = 0.75
        return applicability

    # Custom/freeform shapes are unique (tier 3)
    if is_custom or shape_type == 'freeform':
        applicability.tier = 3
        applicability.source_template = source_template
        if source_template:
            applicability.allowed_templates = [source_template]
            applicability.preferred_templates = [source_template]
        applicability.auto_confidence = 0.60
        return applicability

    # Unknown shapes default to universal with lower confidence
    applicability.tier = 1
    applicability.auto_confidence = 0.50
    return applicability


def get_compatible_shapes_for_template(
    shapes: List[Dict[str, Any]],
    template_type: str,
    min_compatibility: float = 0.5
) -> List[Dict[str, Any]]:
    """
    Filter shapes to only those compatible with a template type.

    Args:
        shapes: List of shape dictionaries with 'applicability' field
        template_type: The template type to filter for
        min_compatibility: Minimum compatibility score (0-1)

    Returns:
        List of compatible shapes, sorted by compatibility score
    """
    compatible = []

    for shape in shapes:
        # Get or create applicability
        app_data = shape.get('applicability')
        if app_data:
            if isinstance(app_data, dict):
                applicability = ShapeApplicability.from_dict(app_data)
            else:
                applicability = app_data
        else:
            # Auto-detect if not present
            applicability = detect_shape_applicability(
                shape_type=shape.get('shape_type', ''),
                auto_shape_type=shape.get('auto_shape_type', ''),
                source_template=shape.get('source_template', ''),
                is_custom=shape.get('is_custom', False)
            )

        score = applicability.get_compatibility_score(template_type)
        if score >= min_compatibility:
            shape_with_score = shape.copy()
            shape_with_score['_compatibility_score'] = score
            compatible.append(shape_with_score)

    # Sort by compatibility score (highest first)
    compatible.sort(key=lambda x: x.get('_compatibility_score', 0), reverse=True)

    return compatible


# ═══════════════════════════════════════════════════════════════════════════════
# Extended Data Model
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ShapeMetaTags:
    """Meta tags for detailed shape information."""
    # Role & Purpose
    role: str = ""                        # e.g., 'stage_shape', 'connector', 'label'
    purpose: str = ""                     # e.g., 'visualization', 'navigation', 'decoration'

    # Template Context
    template_type: str = ""               # e.g., 'funnel', 'process', 'timeline'
    template_category: str = ""           # e.g., 'diagram', 'chart', 'layout'
    stage_index: int = -1                 # Position within sequence (-1 if N/A)

    # Visual Characteristics
    visual_style: str = ""                # e.g., 'filled', 'outlined', 'gradient'
    color_scheme: str = ""                # e.g., 'monochrome', 'gradient', 'multi-color'
    shape_pattern: str = ""               # e.g., 'trapezoid', 'rectangle', 'chevron', 'circle'

    # Positioning
    position_role: str = ""               # e.g., 'header', 'body', 'footer', 'left', 'center', 'right'
    alignment: str = ""                   # e.g., 'top-left', 'center', 'bottom-right'
    relative_size: str = ""               # e.g., 'large', 'medium', 'small', 'icon'

    # Relationships
    parent_shape: str = ""                # ID of parent shape if nested
    connected_to: List[str] = field(default_factory=list)  # IDs of connected shapes
    group_id: str = ""                    # Group identifier if part of a visual group

    # Content
    content_type: str = ""                # e.g., 'text', 'number', 'icon', 'image', 'empty'
    text_role: str = ""                   # e.g., 'title', 'label', 'description', 'value'

    # Semantic Keywords
    keywords: List[str] = field(default_factory=list)  # Descriptive keywords for search

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ShapeMetaTags':
        # Handle missing fields gracefully
        valid_fields = {k for k in cls.__dataclass_fields__.keys()}
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered_data)


@dataclass
class ExtractedShapeExtended:
    """Extended shape extraction with SVG path and polygon data."""
    # Core properties (from original)
    shape_type: str
    x: float
    y: float
    w: float
    h: float
    text: str = ""
    font_size: Optional[float] = None
    font_bold: bool = False
    font_color: str = ""
    fill_color: str = ""
    fill_gradient: list = field(default_factory=list)
    line_color: str = ""
    line_width: float = 0.0
    rotation: float = 0.0
    flip_h: bool = False                  # Horizontal flip
    flip_v: bool = False                  # Vertical flip
    auto_shape_type: str = ""
    opacity: float = 1.0
    children: list = field(default_factory=list)

    # Extended properties for shape learning
    svg_path: str = ""                    # SVG path data (d="M0,0 L10,10...")
    path_points: List[List[float]] = field(default_factory=list)  # Raw polygon points
    is_custom: bool = False               # Flag for non-standard shapes
    geometry_hash: str = ""               # For deduplication
    pptx_shape_name: str = ""             # Original PPTX shape name
    has_adjustments: bool = False         # Shape has custom adjustment handles
    # Curve-aware path data (normalized 0-1 with viewbox)
    path_data: Optional[Dict[str, Any]] = None  # Full curve-aware path with Bezier control points

    # Semantic naming and meta tags
    semantic_name: str = ""               # Human-readable semantic name
    meta_tags: Optional[ShapeMetaTags] = None  # Detailed metadata for AI use

    # NEW: Enhanced color and theme properties
    gradient_info: Optional[GradientInfo] = None      # Detailed gradient data
    typography: Optional[TypographyInfo] = None       # Detailed typography data
    effects: Optional[ShapeEffects] = None            # Shadow, glow, 3D, reflection
    border: Optional[BorderStyle] = None              # Enhanced border/line styling

    # Shape applicability for template compatibility
    applicability: Optional[ShapeApplicability] = None  # Template compatibility info

    # Z-order (layer position from PPTX - higher = on top)
    z_order: int = 0

    def to_fingerprint(self) -> ShapeFingerprint:
        """Convert to fingerprint for matching."""
        aspect_ratio = self.w / max(self.h, 0.01)
        point_count = len(self.path_points) if self.path_points else None

        # Determine category
        category = self._detect_category()

        return ShapeFingerprint(
            aspect_ratio=round(aspect_ratio, 2),
            point_count=point_count,
            has_gradient=len(self.fill_gradient) > 0,
            has_text=len(self.text.strip()) > 0,
            child_count=len(self.children),
            category=category
        )

    def _detect_category(self) -> str:
        """Detect shape category based on properties."""
        ast = self.auto_shape_type.upper()

        if "ARROW" in ast or "CHEVRON" in ast or "NOTCHED" in ast:
            return "arrow"
        if "STAR" in ast:
            return "star"
        if any(k in ast for k in ["FLOWCHART", "PROCESS", "DECISION", "DOCUMENT"]):
            return "flowchart"
        if "CONNECTOR" in ast or "LINE" in ast:
            return "connector"
        if self.is_custom or self.shape_type == "freeform":
            return "custom"
        return "geometric"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        d = asdict(self)
        # Ensure path_points is serializable
        if self.path_points:
            d['path_points'] = [[float(p[0]), float(p[1])] for p in self.path_points]
        # Convert meta_tags to dict
        if self.meta_tags:
            d['meta_tags'] = self.meta_tags.to_dict()
        # Convert gradient_info to dict
        if self.gradient_info:
            d['gradient_info'] = self.gradient_info.to_dict()
        # Convert typography to dict
        if self.typography:
            d['typography'] = self.typography.to_dict()
        # Convert effects to dict
        if self.effects:
            d['effects'] = self.effects.to_dict()
        # Convert border to dict
        if self.border:
            d['border'] = self.border.to_dict()
        # Convert applicability to dict
        if self.applicability:
            d['applicability'] = self.applicability.to_dict()
        # Include path_data as-is (already dict or None)
        # path_data contains viewbox and normalized segments with full Bezier curves
        return d


# ═══════════════════════════════════════════════════════════════════════════════
# Semantic Name Generator
# ═══════════════════════════════════════════════════════════════════════════════

class SemanticNameGenerator:
    """Generates semantic names and meta tags for shapes based on context."""

    # Shape pattern detection
    SHAPE_PATTERNS = {
        'trapezoid': ['TRAPEZOID', 'funnel', 'chevron'],
        'rectangle': ['RECTANGLE', 'ROUNDED_RECTANGLE', 'SQUARE'],
        'circle': ['OVAL', 'ELLIPSE', 'CIRCLE'],
        'arrow': ['ARROW', 'CHEVRON', 'NOTCHED', 'BENT_ARROW'],
        'triangle': ['TRIANGLE', 'ISOSCELES', 'RIGHT_TRIANGLE'],
        'hexagon': ['HEXAGON'],
        'diamond': ['DIAMOND'],
        'star': ['STAR'],
        'line': ['LINE', 'CONNECTOR'],
    }

    # Role-based naming templates - include color for visual distinction
    ROLE_NAME_TEMPLATES = {
        'stage_shape': '{color}_{pattern}_{template}_stage_{index}',
        'step_shape': '{color}_{pattern}_{template}_step_{index}',
        'connector': '{color}_{template}_connector_{index}',
        'stage_label': '{template}_stage_label_{index}',
        'step_label': '{template}_step_label_{index}',
        'title': '{color}_{pattern}_{template}_title',
        'subtitle': '{color}_{template}_subtitle',
        'label': '{color}_{pattern}_label_{index}',
        'text': '{color}_text_{content}',
        'icon': '{color}_{template}_icon_{index}',
        'node': '{color}_{pattern}_{template}_node_{index}',
        'cell': '{template}_cell_{index}',
        'axis': '{template}_axis',
        'milestone': '{color}_{template}_milestone_{index}',
        'bullet_icon': '{color}_bullet_{index}',
        'card': '{color}_{pattern}_{template}_card_{index}',
        'container': '{color}_{pattern}_{template}_container_{index}',
        'chart_element': '{color}_{template}_chart_bar_{index}',
        'stat_number': '{color}_{template}_stat_value_{index}',
        'stat_label': '{template}_stat_label_{index}',
        'circle_shape': '{color}_venn_circle_{index}',
        'cycle_node': '{color}_cycle_node_{index}',
        'divider': '{color}_{template}_divider',
        'header': '{color}_{pattern}_{template}_header',
        'decoration': '{color}_{pattern}_decoration_{index}',
        'custom_shape': '{color}_{pattern}_custom_{index}',
        'unknown': '{color}_{pattern}_{content}',  # Descriptive fallback
    }

    # Color name mapping for semantic names
    COLOR_NAMES = {
        # Blues
        '1E293B': 'slate', '3B82F6': 'blue', '2563EB': 'royal_blue',
        '1D4ED8': 'navy', '60A5FA': 'sky_blue', '93C5FD': 'light_blue',
        '4472C4': 'office_blue', '5B9BD5': 'accent_blue', '0070C0': 'standard_blue',
        # Greens
        '22C55E': 'green', '16A34A': 'forest', '4ADE80': 'light_green',
        '86EFAC': 'mint', '10B981': 'emerald', '059669': 'teal',
        '70AD47': 'olive_green', '00B050': 'bright_green',
        # Reds/Oranges
        'EF4444': 'red', 'DC2626': 'crimson', 'F97316': 'orange',
        'FB923C': 'peach', 'FCA5A5': 'salmon', 'F87171': 'coral',
        'FF0000': 'pure_red', 'C00000': 'dark_red',
        # Purples
        'A855F7': 'purple', '9333EA': 'violet', 'C084FC': 'lavender',
        '8B5CF6': 'indigo', '7030A0': 'deep_purple',
        # Yellows
        'EAB308': 'yellow', 'FACC15': 'gold', 'FDE047': 'light_yellow',
        'FFC000': 'amber', 'FFFF00': 'bright_yellow',
        # Neutrals
        'FFFFFF': 'white', '000000': 'black', '6B7280': 'gray',
        '9CA3AF': 'silver', '374151': 'charcoal', 'F3F4F6': 'off_white',
        '1F2937': 'dark_gray', '111827': 'near_black', 'D9D9D9': 'light_gray',
    }

    def __init__(self):
        self._counter = {}

    def generate_semantic_name(
        self,
        shape: 'ExtractedShapeExtended',
        role: str = 'unknown',
        template_type: str = 'generic',
        stage_index: int = -1
    ) -> str:
        """
        Generate a semantic name for a shape.

        Args:
            shape: The extracted shape
            role: The role of the shape (e.g., 'stage_shape', 'connector')
            template_type: The template type (e.g., 'funnel', 'process')
            stage_index: Position in sequence (if applicable)

        Returns:
            Semantic name string like "blue_trapezoid_funnel_stage_1" or "gradient_chevron_process_step"
        """
        # Detect shape pattern
        pattern = self._detect_pattern(shape)

        # Get color name
        color_name = self._get_color_name(shape)

        # Get content descriptor (from text or type)
        content = self._get_content_descriptor(shape, template_type)

        # Get template for this role
        template_str = self.ROLE_NAME_TEMPLATES.get(role, self.ROLE_NAME_TEMPLATES['unknown'])

        # Build name
        index = stage_index if stage_index >= 0 else self._get_counter(role)

        # Build name with all available fields
        try:
            name = template_str.format(
                color=color_name,
                pattern=pattern,
                content=content,
                template=template_type,
                index=index,
                hash=shape.geometry_hash[:6] if shape.geometry_hash else 'unknown'
            )
        except KeyError:
            # Fallback if template has missing keys
            name = f"{color_name}_{pattern}_{template_type}_{index}"

        return name

    def _get_color_name(self, shape: 'ExtractedShapeExtended') -> str:
        """Get a human-readable color name from the shape's fill."""
        if shape.fill_gradient and len(shape.fill_gradient) > 1:
            return 'gradient'

        if shape.fill_color:
            color_upper = shape.fill_color.upper().replace('#', '')
            # Direct match
            if color_upper in self.COLOR_NAMES:
                return self.COLOR_NAMES[color_upper]
            # Try to find closest match by first 3 chars (color family)
            for hex_code, name in self.COLOR_NAMES.items():
                if hex_code[:2] == color_upper[:2]:
                    return name
            # Analyze color components for generic name
            try:
                r = int(color_upper[0:2], 16)
                g = int(color_upper[2:4], 16)
                b = int(color_upper[4:6], 16)
                if r > 200 and g > 200 and b > 200:
                    return 'light'
                elif r < 50 and g < 50 and b < 50:
                    return 'dark'
                elif r > g and r > b:
                    return 'warm'
                elif b > r and b > g:
                    return 'cool'
                elif g > r and g > b:
                    return 'green'
                else:
                    return 'neutral'
            except:
                return 'colored'

        return 'transparent'

    def _get_content_descriptor(self, shape: 'ExtractedShapeExtended', template_type: str) -> str:
        """Get a content descriptor based on text or context."""
        # If shape has meaningful text, use first word(s)
        if shape.text and len(shape.text.strip()) > 0:
            text = shape.text.strip()
            # Clean and take first word or two
            words = [w for w in text.split() if len(w) > 2 and w.isalpha()]
            if words:
                # Return first 1-2 meaningful words, lowercase
                return '_'.join(words[:2]).lower()

        # Use template type context
        if template_type != 'generic':
            return f'{template_type}_element'

        # Use shape type
        if shape.auto_shape_type:
            return shape.auto_shape_type.lower().replace('mso_shape.', '').replace('mso_auto_shape_type.', '')

        return 'shape'

    def generate_meta_tags(
        self,
        shape: 'ExtractedShapeExtended',
        role: str = 'unknown',
        template_type: str = 'generic',
        template_category: str = 'diagram',
        stage_index: int = -1,
        slide_width: float = 13.333,
        slide_height: float = 7.5
    ) -> ShapeMetaTags:
        """
        Generate comprehensive meta tags for a shape.

        Args:
            shape: The extracted shape
            role: The role of the shape
            template_type: The template type
            template_category: The template category
            stage_index: Position in sequence
            slide_width: Slide width for position calculations
            slide_height: Slide height for position calculations

        Returns:
            ShapeMetaTags object
        """
        tags = ShapeMetaTags()

        # Role & Purpose
        tags.role = role
        tags.purpose = self._determine_purpose(role)

        # Template Context
        tags.template_type = template_type
        tags.template_category = template_category
        tags.stage_index = stage_index

        # Visual Characteristics
        tags.visual_style = self._detect_visual_style(shape)
        tags.color_scheme = self._detect_color_scheme(shape)
        tags.shape_pattern = self._detect_pattern(shape)

        # Positioning
        tags.position_role = self._detect_position_role(shape, slide_width, slide_height)
        tags.alignment = self._detect_alignment(shape, slide_width, slide_height)
        tags.relative_size = self._detect_relative_size(shape, slide_width, slide_height)

        # Content
        tags.content_type = self._detect_content_type(shape)
        tags.text_role = self._detect_text_role(shape, role)

        # Keywords
        tags.keywords = self._generate_keywords(shape, role, template_type)

        return tags

    def _detect_pattern(self, shape: 'ExtractedShapeExtended') -> str:
        """Detect the shape pattern from auto_shape_type or geometry."""
        ast = shape.auto_shape_type.upper()

        for pattern, keywords in self.SHAPE_PATTERNS.items():
            for kw in keywords:
                if kw in ast:
                    return pattern

        # Detect from path points
        if shape.path_points:
            point_count = len(shape.path_points)
            if point_count == 4:
                # Check if trapezoid (widths differ)
                xs = [p[0] for p in shape.path_points]
                if max(xs) - min(xs) > 0.1:
                    return 'trapezoid'
                return 'rectangle'
            elif point_count == 3:
                return 'triangle'
            elif point_count >= 6:
                return 'polygon'

        if shape.shape_type == 'freeform':
            return 'freeform'

        return 'custom'

    def _determine_purpose(self, role: str) -> str:
        """Determine the purpose based on role."""
        purpose_map = {
            'stage_shape': 'visualization',
            'step_shape': 'visualization',
            'connector': 'navigation',
            'stage_label': 'labeling',
            'step_label': 'labeling',
            'title': 'heading',
            'subtitle': 'heading',
            'icon': 'decoration',
            'node': 'visualization',
            'cell': 'data_display',
            'axis': 'reference',
            'milestone': 'visualization',
            'bullet_icon': 'decoration',
            'card': 'container',
            'chart_element': 'data_display',
            'stat_number': 'data_display',
            'stat_label': 'labeling',
            'divider': 'layout',
            'header': 'heading',
            'decoration': 'decoration',
            'main_image': 'media',
            'callout': 'annotation',
            'caption': 'labeling',
        }
        return purpose_map.get(role, 'unknown')

    def _detect_visual_style(self, shape: 'ExtractedShapeExtended') -> str:
        """Detect visual style from fill and line properties."""
        if shape.fill_gradient:
            return 'gradient'
        elif shape.fill_color:
            if shape.line_width > 0:
                return 'filled_outlined'
            return 'filled'
        elif shape.line_width > 0:
            return 'outlined'
        return 'transparent'

    def _detect_color_scheme(self, shape: 'ExtractedShapeExtended') -> str:
        """Detect color scheme."""
        if shape.fill_gradient:
            if len(set(shape.fill_gradient)) == 1:
                return 'monochrome_gradient'
            return 'multi_gradient'
        elif shape.fill_color:
            return 'solid'
        return 'none'

    def _detect_position_role(self, shape: 'ExtractedShapeExtended', sw: float, sh: float) -> str:
        """Detect position role on slide."""
        center_x = shape.x + shape.w / 2
        center_y = shape.y + shape.h / 2

        # Vertical position
        if center_y < sh * 0.25:
            v_pos = 'header'
        elif center_y > sh * 0.75:
            v_pos = 'footer'
        else:
            v_pos = 'body'

        # Horizontal position
        if center_x < sw * 0.33:
            h_pos = 'left'
        elif center_x > sw * 0.66:
            h_pos = 'right'
        else:
            h_pos = 'center'

        return f'{v_pos}_{h_pos}'

    def _detect_alignment(self, shape: 'ExtractedShapeExtended', sw: float, sh: float) -> str:
        """Detect shape alignment."""
        x_pos = shape.x / sw
        y_pos = shape.y / sh

        h_align = 'left' if x_pos < 0.33 else ('right' if x_pos > 0.66 else 'center')
        v_align = 'top' if y_pos < 0.33 else ('bottom' if y_pos > 0.66 else 'middle')

        return f'{v_align}_{h_align}'

    def _detect_relative_size(self, shape: 'ExtractedShapeExtended', sw: float, sh: float) -> str:
        """Detect relative size of shape."""
        area_ratio = (shape.w * shape.h) / (sw * sh)

        if area_ratio > 0.25:
            return 'large'
        elif area_ratio > 0.05:
            return 'medium'
        elif area_ratio > 0.01:
            return 'small'
        else:
            return 'icon'

    def _detect_content_type(self, shape: 'ExtractedShapeExtended') -> str:
        """Detect content type."""
        if shape.shape_type == 'picture' or shape.shape_type == 'image':
            return 'image'
        elif shape.text:
            # Check if mostly numbers
            import re
            if re.match(r'^[\d,.$%+\-KMB\s]+$', shape.text.strip()):
                return 'number'
            return 'text'
        elif shape.children:
            return 'group'
        return 'empty'

    def _detect_text_role(self, shape: 'ExtractedShapeExtended', role: str) -> str:
        """Detect text role based on font and position."""
        if not shape.text:
            return 'none'

        if 'title' in role or 'header' in role:
            return 'title'
        elif 'label' in role:
            return 'label'
        elif shape.font_size and shape.font_size > 20:
            return 'heading'
        elif shape.font_size and shape.font_size > 14:
            return 'subheading'
        elif 'stat' in role or 'number' in role:
            return 'value'
        else:
            return 'body'

    def _generate_keywords(
        self,
        shape: 'ExtractedShapeExtended',
        role: str,
        template_type: str
    ) -> List[str]:
        """Generate searchable keywords for the shape."""
        keywords = []

        # Add role-based keywords
        keywords.append(role.replace('_', ' '))

        # Add template type
        keywords.append(template_type)

        # Add shape type
        if shape.auto_shape_type:
            keywords.append(shape.auto_shape_type.lower().replace('_', ' '))

        # Add pattern
        pattern = self._detect_pattern(shape)
        if pattern != 'custom':
            keywords.append(pattern)

        # Add color keywords
        if shape.fill_color:
            keywords.append(f'color:{shape.fill_color}')
        if shape.fill_gradient:
            keywords.append('gradient')

        # Add text content (first few words)
        if shape.text:
            words = shape.text.split()[:3]
            keywords.extend([w.lower() for w in words if len(w) > 2])

        # Add visual style
        if shape.fill_gradient:
            keywords.append('gradient')
        elif shape.fill_color:
            keywords.append('filled')

        return list(set(keywords))

    def _get_counter(self, role: str) -> int:
        """Get and increment counter for a role."""
        if role not in self._counter:
            self._counter[role] = 0
        self._counter[role] += 1
        return self._counter[role]

    def reset_counters(self):
        """Reset all counters."""
        self._counter = {}


# Global instance
_semantic_generator = None

def get_semantic_generator() -> SemanticNameGenerator:
    """Get or create the global semantic name generator."""
    global _semantic_generator
    if _semantic_generator is None:
        _semantic_generator = SemanticNameGenerator()
    return _semantic_generator


# ═══════════════════════════════════════════════════════════════════════════════
# XML Namespaces for PPTX parsing
# ═══════════════════════════════════════════════════════════════════════════════

NAMESPACES = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}


# ═══════════════════════════════════════════════════════════════════════════════
# Enhanced Extraction Functions
# ═══════════════════════════════════════════════════════════════════════════════

def emu_to_inches(emu_val) -> float:
    """Convert EMU to inches, handling None."""
    if emu_val is None:
        return 0.0
    return round(emu_val / 914400, 4)


def extract_color(color_obj) -> str:
    """Safely extract hex color string from a pptx color object."""
    try:
        if color_obj and color_obj.type is not None:
            # Try direct RGB first
            try:
                rgb = color_obj.rgb
                if rgb:
                    return str(rgb).upper()
            except (AttributeError, TypeError, ValueError):
                pass

            # Try theme color - use actual theme colors if available, else fallback
            try:
                from pptx.enum.dml import MSO_THEME_COLOR
                theme = color_obj.theme_color
                if theme is not None:
                    # Map MSO_THEME_COLOR enum to theme key names
                    theme_key_map = {
                        MSO_THEME_COLOR.ACCENT_1: "accent1",
                        MSO_THEME_COLOR.ACCENT_2: "accent2",
                        MSO_THEME_COLOR.ACCENT_3: "accent3",
                        MSO_THEME_COLOR.ACCENT_4: "accent4",
                        MSO_THEME_COLOR.ACCENT_5: "accent5",
                        MSO_THEME_COLOR.ACCENT_6: "accent6",
                        MSO_THEME_COLOR.DARK_1: "dk1",
                        MSO_THEME_COLOR.DARK_2: "dk2",
                        MSO_THEME_COLOR.LIGHT_1: "lt1",
                        MSO_THEME_COLOR.LIGHT_2: "lt2",
                        MSO_THEME_COLOR.BACKGROUND_1: "bg1",
                        MSO_THEME_COLOR.BACKGROUND_2: "bg2",
                        MSO_THEME_COLOR.TEXT_1: "tx1",
                        MSO_THEME_COLOR.TEXT_2: "tx2",
                    }

                    theme_key = theme_key_map.get(theme, "")
                    if theme_key:
                        # Try to get actual theme color
                        actual_color = get_theme_color(theme_key)
                        if actual_color:
                            return actual_color

                    # Fallback to defaults if theme not loaded
                    theme_defaults = {
                        MSO_THEME_COLOR.ACCENT_1: "4472C4",
                        MSO_THEME_COLOR.ACCENT_2: "ED7D31",
                        MSO_THEME_COLOR.ACCENT_3: "A5A5A5",
                        MSO_THEME_COLOR.ACCENT_4: "FFC000",
                        MSO_THEME_COLOR.ACCENT_5: "5B9BD5",
                        MSO_THEME_COLOR.ACCENT_6: "70AD47",
                        MSO_THEME_COLOR.DARK_1: "000000",
                        MSO_THEME_COLOR.DARK_2: "44546A",
                        MSO_THEME_COLOR.LIGHT_1: "FFFFFF",
                        MSO_THEME_COLOR.LIGHT_2: "E7E6E6",
                        MSO_THEME_COLOR.BACKGROUND_1: "FFFFFF",
                        MSO_THEME_COLOR.BACKGROUND_2: "E7E6E6",
                        MSO_THEME_COLOR.TEXT_1: "000000",
                        MSO_THEME_COLOR.TEXT_2: "44546A",
                    }
                    return theme_defaults.get(theme, "808080")
            except (AttributeError, ImportError):
                pass
    except (AttributeError, TypeError, ValueError):
        pass
    return ""


def extract_fill(shape) -> Tuple[str, List[str]]:
    """Return (solid_color_hex, gradient_stops_list)."""
    solid = ""
    gradient = []
    try:
        fill = shape.fill
        if fill.type is not None:
            ft = str(fill.type)
            if "SOLID" in ft:
                solid = extract_color(fill.fore_color)
            elif "GRADIENT" in ft:
                for stop in fill.gradient_stops:
                    c = extract_color(stop.color)
                    if c:
                        gradient.append(c)
    except Exception:
        pass

    # XML fallback
    if not solid and not gradient:
        try:
            xml = shape._element.xml
            m = re.search(r'<a:solidFill>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
            if m:
                solid = m.group(1).upper()
            stops = re.findall(r'<a:gs[^>]*>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
            if stops:
                gradient = [s.upper() for s in stops]
        except Exception:
            pass

    return solid, gradient


def _extract_gradient_stop_alphas(xml: str) -> Dict[int, float]:
    """
    Extract alpha values specifically from gradient stops (a:gs elements).

    This avoids capturing alpha values from effects (shadows, glows, etc.)
    by parsing the gradient stop structure directly.

    Args:
        xml: Shape element XML string

    Returns:
        Dictionary mapping stop index to alpha value (0.0-1.0)
    """
    alphas = {}

    # Find the gradient fill and its stops list
    # Pattern: <a:gradFill>...<a:gsLst>...<a:gs pos="X">...<a:alpha val="Y"/>...</a:gs>...</a:gsLst>...</a:gradFill>
    grad_fill_match = re.search(r'<a:gradFill[^>]*>(.*?)</a:gradFill>', xml, re.DOTALL)
    if not grad_fill_match:
        return alphas

    grad_fill_xml = grad_fill_match.group(1)

    # Find the gradient stops list
    gs_lst_match = re.search(r'<a:gsLst>(.*?)</a:gsLst>', grad_fill_xml, re.DOTALL)
    if not gs_lst_match:
        return alphas

    gs_lst_xml = gs_lst_match.group(1)

    # Find each gradient stop and extract its alpha
    # Each stop is: <a:gs pos="...">...<a:srgbClr/schemeClr>...<a:alpha val="..."/>...</a:gs>
    stop_pattern = r'<a:gs[^>]*>(.*?)</a:gs>'
    stops = re.findall(stop_pattern, gs_lst_xml, re.DOTALL)

    for idx, stop_xml in enumerate(stops):
        # Look for alpha within this specific stop's color element
        # Alpha can be inside <a:srgbClr>, <a:schemeClr>, or <a:sysClr>
        alpha_match = re.search(r'<a:alpha val="(\d+)"', stop_xml)
        if alpha_match:
            # PPTX alpha is in 1/100000 scale (100000 = 100%)
            alphas[idx] = int(alpha_match.group(1)) / 100000.0
        else:
            alphas[idx] = 1.0  # Default to fully opaque

    return alphas


def extract_gradient_info(shape) -> Optional[GradientInfo]:
    """Extract detailed gradient information from a shape."""
    try:
        fill = shape.fill
        if fill.type is None or "GRADIENT" not in str(fill.type):
            return None

        grad_info = GradientInfo()

        # Determine gradient type
        try:
            xml = shape._element.xml
            if '<a:path' in xml or 'path=' in xml.lower():
                grad_info.type = "path"
            elif 'lin' in xml.lower() or '<a:lin' in xml:
                grad_info.type = "linear"
            else:
                grad_info.type = "radial"
        except:
            grad_info.type = "linear"

        # Extract angle from XML for linear gradients
        try:
            xml = shape._element.xml
            # Look for angle specification
            angle_match = re.search(r'<a:lin[^>]*ang="(\d+)"', xml)
            if angle_match:
                # PPTX angle is in 1/60000 of a degree
                raw_angle = int(angle_match.group(1))
                grad_info.angle = raw_angle / 60000.0
                # Determine direction from angle
                angle_norm = grad_info.angle % 360
                if 45 <= angle_norm < 135:
                    grad_info.direction = "left-to-right"
                elif 135 <= angle_norm < 225:
                    grad_info.direction = "bottom-to-top"
                elif 225 <= angle_norm < 315:
                    grad_info.direction = "right-to-left"
                else:
                    grad_info.direction = "top-to-bottom"

            # Check for scaled attribute
            if 'scaled="1"' in xml or 'scaled="true"' in xml.lower():
                grad_info.direction += "-scaled"
        except:
            pass

        # Extract gradient stops with positions
        stops = []
        try:
            # Parse gradient stops from XML for accurate alpha extraction
            xml = shape._element.xml
            gradient_stop_alphas = _extract_gradient_stop_alphas(xml)

            for idx, stop in enumerate(fill.gradient_stops):
                stop_data = {
                    'color': extract_color(stop.color),
                    'position': stop.position if hasattr(stop, 'position') and stop.position else idx / max(len(fill.gradient_stops) - 1, 1),
                    'alpha': gradient_stop_alphas.get(idx, 1.0)  # Use extracted alpha or default to 1.0
                }
                stops.append(stop_data)
        except:
            pass

        grad_info.stops = stops

        # Extract radial center if applicable
        if grad_info.type == "radial":
            try:
                xml = shape._element.xml
                # Look for path gradient center
                path_match = re.search(r'<a:path[^>]*>', xml)
                if path_match:
                    path_str = path_match.group(0)
                    rect_match = re.search(r'<a:fillToRect[^>]*/>', xml)
                    if rect_match:
                        rect_str = rect_match.group(0)
                        l_match = re.search(r'l="(\d+)"', rect_str)
                        t_match = re.search(r't="(\d+)"', rect_str)
                        r_match = re.search(r'r="(\d+)"', rect_str)
                        b_match = re.search(r'b="(\d+)"', rect_str)
                        if l_match and r_match:
                            grad_info.center_x = (int(l_match.group(1)) + int(r_match.group(1))) / 200000.0
                        if t_match and b_match:
                            grad_info.center_y = (int(t_match.group(1)) + int(b_match.group(1))) / 200000.0
            except:
                pass

        return grad_info

    except Exception:
        return None


def extract_typography(shape) -> Optional[TypographyInfo]:
    """Extract detailed typography information from a shape."""
    if not shape.has_text_frame:
        return None

    typo = TypographyInfo()

    try:
        tf = shape.text_frame

        # Text frame margins
        try:
            typo.margins = {
                'top': emu_to_inches(tf.margin_top) if tf.margin_top else 0.05,
                'right': emu_to_inches(tf.margin_right) if tf.margin_right else 0.1,
                'bottom': emu_to_inches(tf.margin_bottom) if tf.margin_bottom else 0.05,
                'left': emu_to_inches(tf.margin_left) if tf.margin_left else 0.1,
            }
        except:
            pass

        # Word wrap
        try:
            typo.word_wrap = tf.word_wrap if tf.word_wrap is not None else True
        except:
            pass

        # Vertical alignment
        try:
            anchor = tf.anchor if hasattr(tf, 'anchor') else None
            if anchor:
                anchor_str = str(anchor)
                if 'TOP' in anchor_str:
                    typo.vertical_align = 'top'
                elif 'MIDDLE' in anchor_str or 'CENTER' in anchor_str:
                    typo.vertical_align = 'middle'
                elif 'BOTTOM' in anchor_str:
                    typo.vertical_align = 'bottom'
        except:
            pass

        # Extract from paragraphs and runs
        for para in tf.paragraphs:
            # Paragraph alignment
            try:
                if para.alignment is not None:
                    align_str = str(para.alignment)
                    if 'LEFT' in align_str:
                        typo.text_align = 'left'
                    elif 'CENTER' in align_str:
                        typo.text_align = 'center'
                    elif 'RIGHT' in align_str:
                        typo.text_align = 'right'
                    elif 'JUSTIFY' in align_str:
                        typo.text_align = 'justify'
            except:
                pass

            # Line spacing
            try:
                if para.line_spacing is not None:
                    typo.line_spacing = para.line_spacing
            except:
                pass

            # Space before/after paragraphs
            try:
                if para.space_before:
                    typo.paragraph_spacing = para.space_before.pt if hasattr(para.space_before, 'pt') else 0
            except:
                pass

            # Get font info from first run with text
            for run in para.runs:
                if run.text.strip():
                    font = run.font

                    # Font family
                    try:
                        if font.name:
                            typo.font_family = font.name
                    except:
                        pass

                    # Font size
                    try:
                        if font.size:
                            typo.font_size = font.size.pt
                    except:
                        pass

                    # Font weight
                    try:
                        if font.bold:
                            typo.font_weight = 'bold'
                    except:
                        pass

                    # Font style (italic)
                    try:
                        if font.italic:
                            typo.font_style = 'italic'
                    except:
                        pass

                    # Text decoration
                    decorations = []
                    try:
                        if font.underline:
                            decorations.append('underline')
                    except:
                        pass
                    try:
                        # Check XML for strikethrough
                        xml = shape._element.xml
                        if '<a:strike val="sngStrike"' in xml or '<a:strike val="dblStrike"' in xml:
                            decorations.append('strikethrough')
                    except:
                        pass
                    if decorations:
                        typo.text_decoration = '+'.join(decorations)

                    # Text transform (all caps, small caps)
                    try:
                        xml = shape._element.xml
                        if '<a:latin typeface="' in xml:
                            # Check for caps attribute
                            if 'cap="all"' in xml:
                                typo.text_transform = 'uppercase'
                            elif 'cap="small"' in xml:
                                typo.text_transform = 'small-caps'
                    except:
                        pass

                    # Letter spacing (character spacing)
                    try:
                        xml = shape._element.xml
                        spc_match = re.search(r'<a:cs[^>]*spc="(-?\d+)"', xml)
                        if spc_match:
                            # PPTX spacing is in 1/100 of a point
                            typo.letter_spacing = int(spc_match.group(1)) / 100.0
                    except:
                        pass

                    break  # Use first run's properties
            break  # Use first paragraph's properties

        # Determine text anchor
        h_align = typo.text_align
        v_align = typo.vertical_align
        typo.text_anchor = f"{v_align}-{h_align}"

    except Exception:
        pass

    return typo


def extract_effects(shape) -> Optional[ShapeEffects]:
    """Extract visual effects (shadow, glow, 3D, reflection) from a shape."""
    effects = ShapeEffects()
    has_effects = False

    try:
        xml = shape._element.xml

        # Shadow extraction
        if '<a:outerShdw' in xml or '<a:innerShdw' in xml:
            shadow = ShadowEffect()
            shadow.enabled = True
            has_effects = True

            if '<a:innerShdw' in xml:
                shadow.type = 'inner'
                shadow_match = re.search(r'<a:innerShdw([^>]*)>', xml)
            else:
                shadow.type = 'outer'
                shadow_match = re.search(r'<a:outerShdw([^>]*)>', xml)

            if shadow_match:
                attrs = shadow_match.group(1)

                # Blur radius
                blur_match = re.search(r'blurRad="(\d+)"', attrs)
                if blur_match:
                    shadow.blur_radius = int(blur_match.group(1)) / 12700.0  # EMU to points

                # Distance
                dist_match = re.search(r'dist="(\d+)"', attrs)
                if dist_match:
                    shadow.distance = int(dist_match.group(1)) / 12700.0

                # Direction angle
                dir_match = re.search(r'dir="(\d+)"', attrs)
                if dir_match:
                    shadow.angle = int(dir_match.group(1)) / 60000.0

                # Scale
                sx_match = re.search(r'sx="(\d+)"', attrs)
                if sx_match:
                    shadow.scale_x = int(sx_match.group(1)) / 100000.0
                sy_match = re.search(r'sy="(\d+)"', attrs)
                if sy_match:
                    shadow.scale_y = int(sy_match.group(1)) / 100000.0

            # Shadow color
            shadow_color_match = re.search(r'<a:outerShdw[^>]*>.*?<a:srgbClr val="([0-9A-Fa-f]{6})"', xml, re.DOTALL)
            if shadow_color_match:
                shadow.color = f"#{shadow_color_match.group(1).upper()}"

            # Shadow alpha
            alpha_match = re.search(r'<a:outerShdw[^>]*>.*?<a:alpha val="(\d+)"', xml, re.DOTALL)
            if alpha_match:
                shadow.alpha = int(alpha_match.group(1)) / 100000.0

            effects.shadow = shadow

        # Glow extraction
        if '<a:glow' in xml:
            glow = GlowEffect()
            glow.enabled = True
            has_effects = True

            glow_match = re.search(r'<a:glow\s+rad="(\d+)"', xml)
            if glow_match:
                glow.radius = int(glow_match.group(1)) / 12700.0

            glow_color_match = re.search(r'<a:glow[^>]*>.*?<a:srgbClr val="([0-9A-Fa-f]{6})"', xml, re.DOTALL)
            if glow_color_match:
                glow.color = f"#{glow_color_match.group(1).upper()}"

            glow_alpha_match = re.search(r'<a:glow[^>]*>.*?<a:alpha val="(\d+)"', xml, re.DOTALL)
            if glow_alpha_match:
                glow.alpha = int(glow_alpha_match.group(1)) / 100000.0

            effects.glow = glow

        # 3D effects extraction
        if '<a:sp3d' in xml or '<a:scene3d' in xml:
            effect_3d = Effect3D()
            effect_3d.enabled = True
            has_effects = True

            # Bevel
            bevel_match = re.search(r'<a:bevel([^>]*)>', xml)
            if bevel_match:
                bevel_attrs = bevel_match.group(1)

                prst_match = re.search(r'prst="(\w+)"', bevel_attrs)
                if prst_match:
                    effect_3d.bevel_type = prst_match.group(1)

                w_match = re.search(r'w="(\d+)"', bevel_attrs)
                if w_match:
                    effect_3d.bevel_width = int(w_match.group(1)) / 12700.0

                h_match = re.search(r'h="(\d+)"', bevel_attrs)
                if h_match:
                    effect_3d.bevel_height = int(h_match.group(1)) / 12700.0

            # Extrusion depth
            depth_match = re.search(r'<a:sp3d[^>]*extrusionH="(\d+)"', xml)
            if depth_match:
                effect_3d.depth = int(depth_match.group(1)) / 12700.0

            # Material
            mat_match = re.search(r'<a:sp3d[^>]*prstMaterial="(\w+)"', xml)
            if mat_match:
                effect_3d.material = mat_match.group(1)

            # Lighting
            light_match = re.search(r'<a:lightRig[^>]*rig="(\w+)"', xml)
            if light_match:
                effect_3d.lighting = light_match.group(1)

            light_dir_match = re.search(r'<a:lightRig[^>]*dir="(\w+)"', xml)
            if light_dir_match:
                dir_to_angle = {'t': 0, 'tl': 315, 'tr': 45, 'l': 270, 'r': 90, 'b': 180, 'bl': 225, 'br': 135}
                effect_3d.lighting_angle = dir_to_angle.get(light_dir_match.group(1), 0)

            effects.effect_3d = effect_3d

        # Reflection extraction
        if '<a:reflection' in xml:
            reflection = ReflectionEffect()
            reflection.enabled = True
            has_effects = True

            refl_match = re.search(r'<a:reflection([^>]*)/?>', xml)
            if refl_match:
                attrs = refl_match.group(1)

                blur_match = re.search(r'blurRad="(\d+)"', attrs)
                if blur_match:
                    reflection.blur_radius = int(blur_match.group(1)) / 12700.0

                dist_match = re.search(r'dist="(\d+)"', attrs)
                if dist_match:
                    reflection.distance = int(dist_match.group(1)) / 12700.0

                size_match = re.search(r'endPos="(\d+)"', attrs)
                if size_match:
                    reflection.size = int(size_match.group(1)) / 100000.0

                sta_match = re.search(r'stA="(\d+)"', attrs)
                if sta_match:
                    reflection.start_alpha = int(sta_match.group(1)) / 100000.0

                enda_match = re.search(r'endA="(\d+)"', attrs)
                if enda_match:
                    reflection.end_alpha = int(enda_match.group(1)) / 100000.0

            effects.reflection = reflection

        # Soft edges
        if '<a:softEdge' in xml:
            has_effects = True
            soft_match = re.search(r'<a:softEdge\s+rad="(\d+)"', xml)
            if soft_match:
                effects.soft_edges = int(soft_match.group(1)) / 12700.0

    except Exception:
        pass

    return effects if has_effects else None


def extract_border_style(shape) -> Optional[BorderStyle]:
    """Extract enhanced border/line style from a shape."""
    border = BorderStyle()
    has_border = False

    try:
        ln = shape.line
        if ln and ln.fill and ln.fill.type is not None:
            has_border = True
            border.color = extract_color(ln.color)
            if ln.width:
                border.width = round(ln.width.pt, 2)

            # Dash style
            try:
                if ln.dash_style is not None:
                    dash_str = str(ln.dash_style)
                    if 'SOLID' in dash_str:
                        border.style = 'solid'
                    elif 'DASH' in dash_str:
                        if 'DOT' in dash_str:
                            border.style = 'dash-dot'
                        else:
                            border.style = 'dashed'
                    elif 'DOT' in dash_str:
                        border.style = 'dotted'
                    elif 'ROUND' in dash_str:
                        border.style = 'dashed'
            except:
                pass

    except Exception:
        pass

    # Enhanced extraction from XML
    try:
        xml = shape._element.xml

        # Line cap type
        cap_match = re.search(r'<a:ln[^>]*cap="(\w+)"', xml)
        if cap_match:
            has_border = True
            cap_type = cap_match.group(1).lower()
            if 'rnd' in cap_type:
                border.cap_type = 'round'
            elif 'sq' in cap_type:
                border.cap_type = 'square'
            else:
                border.cap_type = 'flat'

        # Line join type
        if '<a:round/>' in xml:
            border.join_type = 'round'
        elif '<a:bevel/>' in xml:
            border.join_type = 'bevel'
        elif '<a:miter' in xml:
            border.join_type = 'miter'

        # Compound line type
        cmpd_match = re.search(r'<a:ln[^>]*cmpd="(\w+)"', xml)
        if cmpd_match:
            has_border = True
            cmpd_type = cmpd_match.group(1).lower()
            if 'dbl' in cmpd_type:
                border.compound_type = 'double'
            elif 'thickThin' in cmpd_type:
                border.compound_type = 'thick-thin'
            elif 'thinThick' in cmpd_type:
                border.compound_type = 'thin-thick'
            else:
                border.compound_type = 'single'

        # Custom dash pattern
        dash_match = re.search(r'<a:custDash>(.*?)</a:custDash>', xml, re.DOTALL)
        if dash_match:
            has_border = True
            border.style = 'custom'
            # Extract dash/space values
            pattern = []
            for ds in re.finditer(r'<a:ds d="(\d+)" sp="(\d+)"', dash_match.group(1)):
                dash_len = int(ds.group(1)) / 100000.0
                space_len = int(ds.group(2)) / 100000.0
                pattern.extend([dash_len, space_len])
            border.dash_pattern = pattern

        # Corner radius (for rounded rectangles)
        # Check prstGeom for rounded rectangle
        if 'roundRect' in xml:
            has_border = True
            adj_match = re.search(r'<a:gd name="adj" fmla="val (\d+)"', xml)
            if adj_match:
                # Convert adjustment value to approximate corner radius
                adj_val = int(adj_match.group(1))
                # Adjustment is typically 0-50000, representing percentage of height
                border.corner_radius = (adj_val / 50000.0) * min(
                    emu_to_inches(shape.width) if shape.width else 1,
                    emu_to_inches(shape.height) if shape.height else 1
                ) * 72  # Convert to points

        # Line opacity/transparency
        # Structure: <a:ln ...><a:solidFill><a:srgbClr val="..."><a:alpha val="..."/></a:srgbClr></a:solidFill></a:ln>
        ln_match = re.search(r'<a:ln[^>]*>(.*?)</a:ln>', xml, re.DOTALL)
        if ln_match:
            ln_xml = ln_match.group(1)
            # Look for solidFill within the line element
            solid_fill_match = re.search(r'<a:solidFill>(.*?)</a:solidFill>', ln_xml, re.DOTALL)
            if solid_fill_match:
                solid_fill_xml = solid_fill_match.group(1)
                alpha_match = re.search(r'<a:alpha\s+val="(\d+)"', solid_fill_xml)
                if alpha_match:
                    has_border = True
                    border.opacity = int(alpha_match.group(1)) / 100000.0

    except Exception:
        pass

    return border if has_border else None


def extract_svg_path(shape) -> str:
    """
    Extract SVG path data from a freeform shape.
    Returns SVG path string (e.g., "M0,0 L100,0 L100,100 Z").
    """
    if shape.shape_type != MSO_SHAPE_TYPE.FREEFORM:
        return ""

    try:
        xml = shape._element.xml
        root = ET.fromstring(xml)

        # Look for custGeom or path elements
        # a:path contains moveTo, lnTo, cubicBezTo, etc.
        path_parts = []

        for path_elem in root.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}path'):
            current_x, current_y = 0, 0

            for child in path_elem:
                tag = child.tag.split('}')[-1]  # Remove namespace

                if tag == 'moveTo':
                    pt = child.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}pt')
                    if pt is not None:
                        x = int(pt.get('x', 0)) / 914400  # EMU to inches
                        y = int(pt.get('y', 0)) / 914400
                        path_parts.append(f"M{x:.3f},{y:.3f}")
                        current_x, current_y = x, y

                elif tag == 'lnTo':
                    pt = child.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}pt')
                    if pt is not None:
                        x = int(pt.get('x', 0)) / 914400
                        y = int(pt.get('y', 0)) / 914400
                        path_parts.append(f"L{x:.3f},{y:.3f}")
                        current_x, current_y = x, y

                elif tag == 'cubicBezTo':
                    pts = child.findall('.//{http://schemas.openxmlformats.org/drawingml/2006/main}pt')
                    if len(pts) >= 3:
                        coords = []
                        for pt in pts[:3]:
                            x = int(pt.get('x', 0)) / 914400
                            y = int(pt.get('y', 0)) / 914400
                            coords.append(f"{x:.3f},{y:.3f}")
                        path_parts.append(f"C{' '.join(coords)}")
                        last_pt = pts[-1]
                        current_x = int(last_pt.get('x', 0)) / 914400
                        current_y = int(last_pt.get('y', 0)) / 914400

                elif tag == 'close':
                    path_parts.append("Z")

        if path_parts:
            return " ".join(path_parts)

    except Exception as e:
        pass

    return ""


def extract_curve_aware_path(shape) -> Optional[Dict[str, Any]]:
    """
    Extract full path data with Bezier curves, normalized to 0-1 using viewbox.

    This function properly handles:
    - Viewbox dimensions from <a:path w="..." h="..."> attributes
    - Normalization to 0-1 range (not EMU conversion)
    - Full Bezier curve data including all control points

    Returns:
        Dict with 'viewbox' and 'segments' keys, or None if not a freeform shape

    Example output:
        {
            'viewbox': {'w': 1591, 'h': 183},
            'segments': [
                {'type': 'M', 'x': 0.0, 'y': 0.5},
                {'type': 'C', 'x1': 0.1, 'y1': 0.0, 'x2': 0.2, 'y2': 0.0, 'x': 0.3, 'y': 0.5},
                {'type': 'L', 'x': 1.0, 'y': 0.5},
                {'type': 'Z'}
            ]
        }
    """
    try:
        xml = shape._element.xml
        root = ET.fromstring(xml)

        ns = '{http://schemas.openxmlformats.org/drawingml/2006/main}'

        result = None

        for path_elem in root.iter(f'{ns}path'):
            # Get viewbox dimensions from path element attributes
            vb_w = int(path_elem.get('w', '1'))
            vb_h = int(path_elem.get('h', '1'))

            # Avoid division by zero
            if vb_w == 0:
                vb_w = 1
            if vb_h == 0:
                vb_h = 1

            segments = []

            for child in path_elem:
                tag = child.tag.split('}')[-1]  # Remove namespace

                if tag == 'moveTo':
                    pt = child.find(f'{ns}pt')
                    if pt is not None:
                        x = int(pt.get('x', 0)) / vb_w
                        y = int(pt.get('y', 0)) / vb_h
                        segments.append({
                            'type': 'M',
                            'x': round(x, 6),
                            'y': round(y, 6)
                        })

                elif tag == 'lnTo':
                    pt = child.find(f'{ns}pt')
                    if pt is not None:
                        x = int(pt.get('x', 0)) / vb_w
                        y = int(pt.get('y', 0)) / vb_h
                        segments.append({
                            'type': 'L',
                            'x': round(x, 6),
                            'y': round(y, 6)
                        })

                elif tag == 'cubicBezTo':
                    pts = child.findall(f'{ns}pt')
                    if len(pts) >= 3:
                        # Control point 1
                        x1 = int(pts[0].get('x', 0)) / vb_w
                        y1 = int(pts[0].get('y', 0)) / vb_h
                        # Control point 2
                        x2 = int(pts[1].get('x', 0)) / vb_w
                        y2 = int(pts[1].get('y', 0)) / vb_h
                        # End point
                        x = int(pts[2].get('x', 0)) / vb_w
                        y = int(pts[2].get('y', 0)) / vb_h
                        segments.append({
                            'type': 'C',
                            'x1': round(x1, 6),
                            'y1': round(y1, 6),
                            'x2': round(x2, 6),
                            'y2': round(y2, 6),
                            'x': round(x, 6),
                            'y': round(y, 6)
                        })

                elif tag == 'quadBezTo':
                    pts = child.findall(f'{ns}pt')
                    if len(pts) >= 2:
                        # Control point
                        x1 = int(pts[0].get('x', 0)) / vb_w
                        y1 = int(pts[0].get('y', 0)) / vb_h
                        # End point
                        x = int(pts[1].get('x', 0)) / vb_w
                        y = int(pts[1].get('y', 0)) / vb_h
                        segments.append({
                            'type': 'Q',
                            'x1': round(x1, 6),
                            'y1': round(y1, 6),
                            'x': round(x, 6),
                            'y': round(y, 6)
                        })

                elif tag == 'arcTo':
                    # Arc segments - extract arc parameters
                    wr = int(child.get('wR', 0)) / vb_w if vb_w else 0
                    hr = int(child.get('hR', 0)) / vb_h if vb_h else 0
                    stAng = int(child.get('stAng', 0)) / 60000  # Convert from 1/60000 degrees
                    swAng = int(child.get('swAng', 0)) / 60000
                    segments.append({
                        'type': 'A',
                        'wR': round(wr, 6),
                        'hR': round(hr, 6),
                        'stAng': round(stAng, 2),
                        'swAng': round(swAng, 2)
                    })

                elif tag == 'close':
                    segments.append({'type': 'Z'})

            if segments:
                result = {
                    'viewbox': {'w': vb_w, 'h': vb_h},
                    'segments': segments
                }
                break  # Use first path with segments

        return result

    except Exception as e:
        # Log but don't fail
        pass

    return None


def extract_polygon_points(shape) -> List[List[float]]:
    """
    Extract polygon vertices from a shape.
    Returns list of [x, y] points in inches relative to shape origin.
    """
    points = []

    try:
        xml = shape._element.xml
        root = ET.fromstring(xml)

        # Extract from path elements
        for path_elem in root.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}path'):
            for child in path_elem:
                pt = child.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}pt')
                if pt is not None:
                    x = int(pt.get('x', 0)) / 914400  # EMU to inches
                    y = int(pt.get('y', 0)) / 914400
                    # Avoid duplicate consecutive points
                    if not points or (points[-1][0] != x or points[-1][1] != y):
                        points.append([round(x, 4), round(y, 4)])

        # If no path points, try to extract from preset geometry adjustments
        if not points:
            for avLst in root.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}avLst'):
                # Has adjustment values - indicates custom geometry
                pass

    except Exception:
        pass

    return points


def compute_geometry_hash(shape_data: dict) -> str:
    """
    Compute a hash for shape geometry to enable deduplication.
    Uses normalized path points and aspect ratio.
    """
    hash_input = {
        'aspect_ratio': round(shape_data.get('w', 1) / max(shape_data.get('h', 1), 0.01), 2),
        'point_count': len(shape_data.get('path_points', [])),
        'shape_type': shape_data.get('shape_type', ''),
        'auto_shape_type': shape_data.get('auto_shape_type', ''),
    }

    # Include normalized points if available
    points = shape_data.get('path_points', [])
    if points:
        # Normalize points to 0-1 range
        w = shape_data.get('w', 1) or 1
        h = shape_data.get('h', 1) or 1
        normalized = [[round(p[0] / w, 3), round(p[1] / h, 3)] for p in points]
        hash_input['normalized_points'] = normalized

    # Create hash
    hash_str = json.dumps(hash_input, sort_keys=True)
    return hashlib.md5(hash_str.encode()).hexdigest()[:12]


def extract_flip(shape) -> tuple:
    """Extract horizontal and vertical flip from shape transform.

    Returns:
        (flip_h, flip_v) tuple of booleans
    """
    try:
        xml = shape._element.xml
        # Look for <a:xfrm flipH="1" flipV="1">
        flip_h = 'flipH="1"' in xml
        flip_v = 'flipV="1"' in xml
        return (flip_h, flip_v)
    except Exception:
        return (False, False)


def extract_opacity(shape) -> float:
    """Extract shape FILL opacity/transparency, ignoring effect alphas.

    PowerPoint stores opacity in multiple places:
    - Fill alpha (solidFill/gradFill alpha) - THIS IS WHAT WE WANT
    - Effect alpha (outerShdw, innerShdw, glow, reflection) - IGNORE THESE
    - Shape-level alpha in spPr

    Returns:
        Opacity value from 0.0 (fully transparent) to 1.0 (fully opaque)
    """
    opacity = 1.0

    try:
        xml = shape._element.xml
        import re

        # First, try to find alpha specifically within solidFill
        # The structure is: <a:solidFill><a:srgbClr val="..."><a:alpha val="..."/></a:srgbClr></a:solidFill>
        solid_fill_match = re.search(r'<a:solidFill>(.*?)</a:solidFill>', xml, re.DOTALL)
        if solid_fill_match:
            solid_fill_xml = solid_fill_match.group(1)
            alpha_match = re.search(r'<a:alpha\s+val="(\d+)"', solid_fill_xml)
            if alpha_match:
                alpha_val = int(alpha_match.group(1))
                return alpha_val / 100000.0  # PowerPoint uses 0-100000 scale

        # Check for alpha in gradFill (overall gradient transparency)
        grad_fill_match = re.search(r'<a:gradFill[^>]*>(.*?)</a:gradFill>', xml, re.DOTALL)
        if grad_fill_match:
            grad_fill_xml = grad_fill_match.group(1)
            # For gradFill, we look at the first stop's alpha as a representative
            # (per-stop alpha is handled in extract_gradient_info)
            gs_match = re.search(r'<a:gs[^>]*>(.*?)</a:gs>', grad_fill_xml, re.DOTALL)
            if gs_match:
                stop_xml = gs_match.group(1)
                alpha_match = re.search(r'<a:alpha\s+val="(\d+)"', stop_xml)
                if alpha_match:
                    alpha_val = int(alpha_match.group(1))
                    return alpha_val / 100000.0

        # Check for blipFill alpha (images)
        blip_fill_match = re.search(r'<a:blipFill>(.*?)</a:blipFill>', xml, re.DOTALL)
        if blip_fill_match:
            blip_fill_xml = blip_fill_match.group(1)
            # Look for alphaModFix or similar
            alpha_mod_match = re.search(r'<a:alphaModFix\s+amt="(\d+)"', blip_fill_xml)
            if alpha_mod_match:
                alpha_val = int(alpha_mod_match.group(1))
                return alpha_val / 100000.0

    except Exception:
        pass

    return opacity


def check_has_adjustments(shape) -> bool:
    """Check if shape has custom adjustment handles."""
    try:
        xml = shape._element.xml
        return '<a:avLst>' in xml and '<a:gd ' in xml
    except Exception:
        return False


def extract_shape_extended(shape, z_order: int = 0) -> ExtractedShapeExtended:
    """
    Extract a shape with extended properties for learning.

    Args:
        shape: PPTX shape object
        z_order: Position in slide.shapes order (0 = bottom, higher = top)
    """
    es = ExtractedShapeExtended(
        shape_type="unknown",
        x=emu_to_inches(shape.left),
        y=emu_to_inches(shape.top),
        w=emu_to_inches(shape.width),
        h=emu_to_inches(shape.height),
        rotation=shape.rotation or 0.0,
        z_order=z_order,
    )

    # Shape type classification
    st = shape.shape_type
    if st == MSO_SHAPE_TYPE.AUTO_SHAPE:
        es.shape_type = "auto_shape"
        try:
            es.auto_shape_type = str(shape.auto_shape_type).split("(")[0].strip().replace("MSO_AUTO_SHAPE_TYPE.", "")
        except Exception:
            pass
    elif st == MSO_SHAPE_TYPE.TEXT_BOX:
        es.shape_type = "text_box"
    elif st == MSO_SHAPE_TYPE.PICTURE:
        es.shape_type = "image"
    elif st == MSO_SHAPE_TYPE.GROUP:
        es.shape_type = "group"
        try:
            for child_idx, child in enumerate(shape.shapes):
                # Children have relative z-order within the group
                es.children.append(extract_shape_extended(child, z_order=child_idx))
        except Exception:
            pass
    elif st == MSO_SHAPE_TYPE.FREEFORM:
        es.shape_type = "freeform"
        es.is_custom = True
    elif st == MSO_SHAPE_TYPE.PLACEHOLDER:
        es.shape_type = "placeholder"
    else:
        es.shape_type = str(st).split(".")[-1].lower() if st else "unknown"

    # Try to get shape name
    try:
        es.pptx_shape_name = shape.name or ""
    except Exception:
        pass

    # Text extraction
    if shape.has_text_frame:
        parts = []
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                parts.append(run.text)
                if run.font:
                    if run.font.size:
                        es.font_size = run.font.size.pt
                    es.font_bold = bool(run.font.bold)
                    fc = extract_color(run.font.color)
                    if fc:
                        es.font_color = fc
        es.text = " ".join(parts).strip()

    # Fill extraction
    solid, grad = extract_fill(shape)
    es.fill_color = solid
    es.fill_gradient = grad

    # Line extraction
    try:
        ln = shape.line
        if ln and ln.fill and ln.fill.type is not None:
            es.line_color = extract_color(ln.color)
            if ln.width:
                es.line_width = round(ln.width.pt, 2)
    except Exception:
        pass

    # Extended extraction for custom shapes
    es.svg_path = extract_svg_path(shape)
    es.path_points = extract_polygon_points(shape)
    es.has_adjustments = check_has_adjustments(shape)

    # NEW: Extract curve-aware path data (normalized 0-1 with full Bezier curves)
    es.path_data = extract_curve_aware_path(shape)

    # Mark as custom if it has custom geometry
    if es.svg_path or es.path_points or es.has_adjustments or es.path_data:
        es.is_custom = True

    # NEW: Enhanced color and theme extraction
    es.gradient_info = extract_gradient_info(shape)
    es.typography = extract_typography(shape)
    es.effects = extract_effects(shape)
    es.border = extract_border_style(shape)

    # Extract opacity/transparency
    es.opacity = extract_opacity(shape)

    # Debug logging for visual properties (enable via environment variable)
    import os
    if os.environ.get('DEBUG_EXTRACTION'):
        debug_info = []
        if es.fill_gradient:
            debug_info.append(f"gradient_colors={len(es.fill_gradient)}")
        if es.gradient_info:
            debug_info.append(f"gradient_type={es.gradient_info.type}")
        if es.opacity < 1.0:
            debug_info.append(f"opacity={es.opacity:.2f}")
        if es.effects:
            fx = []
            if es.effects.shadow:
                fx.append("shadow")
            if es.effects.glow:
                fx.append("glow")
            if es.effects.effect_3d:
                fx.append("3d")
            if fx:
                debug_info.append(f"effects={','.join(fx)}")
        if debug_info:
            print(f"        [Extract] {es.pptx_shape_name or es.shape_type}: {' | '.join(debug_info)}")

    # Extract flip transforms
    es.flip_h, es.flip_v = extract_flip(shape)

    # Auto-detect shape applicability for template compatibility
    es.applicability = detect_shape_applicability(
        shape_type=es.shape_type,
        auto_shape_type=es.auto_shape_type,
        source_template="",  # Will be set during learning
        is_custom=es.is_custom
    )

    # Compute geometry hash
    es.geometry_hash = compute_geometry_hash(es.to_dict())

    return es


@dataclass
class ExtractedSlideExtended:
    """Extended slide extraction with shape learning data."""
    index: int
    width: float
    height: float
    bg_color: str = ""
    bg_gradient: Optional[GradientInfo] = None  # Background gradient
    shapes: List[ExtractedShapeExtended] = field(default_factory=list)
    image_path: str = ""

    # Learning metadata
    custom_shape_count: int = 0
    total_shape_count: int = 0
    unique_geometry_hashes: List[str] = field(default_factory=list)

    # NEW: Theme-level color information
    color_theme: Optional[ColorThemeInfo] = None


# ═══════════════════════════════════════════════════════════════════════════════
# Color Theme Analysis
# ═══════════════════════════════════════════════════════════════════════════════

def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert hex color to RGB tuple."""
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 6:
        return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
    return (128, 128, 128)  # Default gray


def rgb_to_hsl(r: int, g: int, b: int) -> Tuple[float, float, float]:
    """Convert RGB to HSL."""
    r, g, b = r / 255.0, g / 255.0, b / 255.0
    max_c = max(r, g, b)
    min_c = min(r, g, b)
    l = (max_c + min_c) / 2.0

    if max_c == min_c:
        h = s = 0.0
    else:
        d = max_c - min_c
        s = d / (2.0 - max_c - min_c) if l > 0.5 else d / (max_c + min_c)

        if max_c == r:
            h = (g - b) / d + (6.0 if g < b else 0.0)
        elif max_c == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h /= 6.0

    return (h * 360, s * 100, l * 100)


def hsl_to_rgb(h: float, s: float, l: float) -> Tuple[int, int, int]:
    """
    Convert HSL (h=0-360, s=0-100, l=0-100) to RGB (0-255).
    Inverse of rgb_to_hsl().
    """
    h = h % 360
    s = s / 100.0
    l = l / 100.0

    if s == 0:
        # Achromatic (gray)
        val = int(l * 255)
        return (val, val, val)

    def hue_to_rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1/6: return p + (q - p) * 6 * t
        if t < 1/2: return q
        if t < 2/3: return p + (q - p) * (2/3 - t) * 6
        return p

    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q

    r = hue_to_rgb(p, q, h / 360 + 1/3)
    g = hue_to_rgb(p, q, h / 360)
    b = hue_to_rgb(p, q, h / 360 - 1/3)

    return (int(r * 255), int(g * 255), int(b * 255))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB (0-255) to hex string (without #)."""
    return f"{r:02X}{g:02X}{b:02X}"


def compute_color_offset(main_hex: str, decorative_hex: str) -> Dict[str, float]:
    """
    Compute HSL offset between main and decorative colors.

    This captures the mathematical relationship between a main shape's color
    and a decorative shape's color, so it can be replicated with any new main color.

    Returns:
        Dict with 'hue_diff' (degrees), 'sat_ratio', and 'light_ratio'
    """
    main_rgb = hex_to_rgb(main_hex)
    dec_rgb = hex_to_rgb(decorative_hex)

    main_h, main_s, main_l = rgb_to_hsl(*main_rgb)
    dec_h, dec_s, dec_l = rgb_to_hsl(*dec_rgb)

    # Hue difference (wrap around 360)
    hue_diff = dec_h - main_h
    if hue_diff > 180:
        hue_diff -= 360
    elif hue_diff < -180:
        hue_diff += 360

    # Saturation and lightness as ratios (avoid division by zero)
    sat_ratio = dec_s / max(main_s, 1)
    light_ratio = dec_l / max(main_l, 1)

    return {
        'hue_diff': hue_diff,
        'sat_ratio': sat_ratio,
        'light_ratio': light_ratio
    }


def apply_color_offset(new_main_hex: str, offset: Dict[str, float]) -> str:
    """
    Apply a stored HSL offset to a new main color.

    This transforms a decorative shape's color relative to a new stage color,
    preserving the original color relationship.

    Args:
        new_main_hex: The new main/stage color in hex
        offset: Dict with 'hue_diff', 'sat_ratio', 'light_ratio' from compute_color_offset()

    Returns:
        Hex color string for the transformed decorative color
    """
    rgb = hex_to_rgb(new_main_hex)
    h, s, l = rgb_to_hsl(*rgb)

    # Apply offset
    new_h = (h + offset.get('hue_diff', 0)) % 360
    new_s = min(100, max(0, s * offset.get('sat_ratio', 1.0)))
    new_l = min(100, max(0, l * offset.get('light_ratio', 1.0)))

    new_rgb = hsl_to_rgb(new_h, new_s, new_l)
    return rgb_to_hex(*new_rgb)


def calculate_luminance(r: int, g: int, b: int) -> float:
    """Calculate relative luminance for contrast ratio."""
    def adjust(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * adjust(r) + 0.7152 * adjust(g) + 0.0722 * adjust(b)


def calculate_contrast_ratio(color1: str, color2: str) -> float:
    """Calculate contrast ratio between two colors (WCAG formula)."""
    r1, g1, b1 = hex_to_rgb(color1)
    r2, g2, b2 = hex_to_rgb(color2)

    l1 = calculate_luminance(r1, g1, b1)
    l2 = calculate_luminance(r2, g2, b2)

    lighter = max(l1, l2)
    darker = min(l1, l2)

    return (lighter + 0.05) / (darker + 0.05)


def analyze_color_harmony(colors: List[str]) -> str:
    """Analyze the color harmony type from a list of colors."""
    if len(colors) < 2:
        return "single"

    # Convert to HSL
    hsl_colors = []
    for c in colors:
        rgb = hex_to_rgb(c)
        hsl = rgb_to_hsl(*rgb)
        hsl_colors.append(hsl)

    # Get hues
    hues = [h[0] for h in hsl_colors if h[1] > 10]  # Only saturated colors

    if len(hues) < 2:
        return "monochromatic"

    # Calculate hue differences
    hue_diffs = []
    for i in range(len(hues)):
        for j in range(i + 1, len(hues)):
            diff = abs(hues[i] - hues[j])
            if diff > 180:
                diff = 360 - diff
            hue_diffs.append(diff)

    if not hue_diffs:
        return "monochromatic"

    avg_diff = sum(hue_diffs) / len(hue_diffs)
    max_diff = max(hue_diffs)

    # Classify harmony type
    if max_diff < 30:
        return "analogous"
    elif 150 <= max_diff <= 180:
        return "complementary"
    elif 110 <= avg_diff <= 130:
        return "triadic"
    elif 80 <= avg_diff <= 100:
        return "split-complementary"
    elif max_diff < 60:
        return "analogous"
    else:
        return "diverse"


def analyze_color_temperature(colors: List[str]) -> str:
    """Analyze overall color temperature."""
    warm_count = 0
    cool_count = 0

    for c in colors:
        rgb = hex_to_rgb(c)
        h, s, l = rgb_to_hsl(*rgb)

        if s < 10:  # Nearly grayscale
            continue

        # Warm colors: red, orange, yellow (roughly 0-60 and 300-360)
        # Cool colors: green, blue, purple (roughly 150-270)
        if 0 <= h < 60 or 300 <= h < 360:
            warm_count += 1
        elif 180 <= h < 270:
            cool_count += 1

    if warm_count == 0 and cool_count == 0:
        return "neutral"
    elif warm_count > cool_count * 1.5:
        return "warm"
    elif cool_count > warm_count * 1.5:
        return "cool"
    else:
        return "mixed"


def extract_theme_colors_from_pptx(pptx_path: str) -> Dict[str, str]:
    """Extract actual theme colors from PPTX theme file.

    Returns a mapping like:
    {
        'accent1': 'RRGGBB',
        'accent2': 'RRGGBB',
        ...
        'dk1': 'RRGGBB',  # dark 1 / text 1
        'lt1': 'RRGGBB',  # light 1 / background 1
        'tx2': 'RRGGBB',  # text 2 (alias for dk2)
    }
    """
    import zipfile
    from lxml import etree

    theme_map = {}

    try:
        with zipfile.ZipFile(pptx_path, 'r') as z:
            # Read theme file
            theme_xml = z.read('ppt/theme/theme1.xml')
            root = etree.fromstring(theme_xml)

            ns = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}

            # Find clrScheme
            clrScheme = root.find('.//a:clrScheme', ns)
            if clrScheme is not None:
                for child in clrScheme:
                    tag = child.tag.split('}')[-1]  # e.g., 'accent1', 'dk1', 'lt1'

                    # Get RGB value
                    srgb = child.find('.//a:srgbClr', ns)
                    sysClr = child.find('.//a:sysClr', ns)

                    if srgb is not None:
                        theme_map[tag] = srgb.get('val').upper()
                    elif sysClr is not None:
                        # System colors have lastClr attribute with actual color
                        lastClr = sysClr.get('lastClr')
                        if lastClr:
                            theme_map[tag] = lastClr.upper()

                # Add aliases for common references
                if 'dk1' in theme_map:
                    theme_map['tx1'] = theme_map['dk1']  # text 1 = dark 1
                if 'lt1' in theme_map:
                    theme_map['bg1'] = theme_map['lt1']  # background 1 = light 1
                if 'dk2' in theme_map:
                    theme_map['tx2'] = theme_map['dk2']  # text 2 = dark 2
                if 'lt2' in theme_map:
                    theme_map['bg2'] = theme_map['lt2']  # background 2 = light 2

    except Exception as e:
        # Return empty on error, fallback to defaults will be used
        pass

    return theme_map


# Global theme cache to avoid re-reading
_current_theme_colors: Dict[str, str] = {}


def set_current_theme(theme_colors: Dict[str, str]):
    """Set the current theme colors for color resolution."""
    global _current_theme_colors
    _current_theme_colors = theme_colors


def get_theme_color(scheme_name: str) -> str:
    """Get actual RGB value for a theme color scheme name."""
    global _current_theme_colors
    if _current_theme_colors and scheme_name in _current_theme_colors:
        return _current_theme_colors[scheme_name]
    return ""


def extract_theme_colors(prs) -> Dict[str, List[str]]:
    """Extract theme colors from presentation (legacy interface)."""
    theme_colors = {
        'accent_colors': [],
        'background_colors': []
    }

    # Use cached theme if available
    global _current_theme_colors
    if _current_theme_colors:
        for i in range(1, 7):
            key = f'accent{i}'
            if key in _current_theme_colors:
                theme_colors['accent_colors'].append(_current_theme_colors[key])
        for key in ['dk1', 'lt1', 'dk2', 'lt2']:
            if key in _current_theme_colors:
                theme_colors['background_colors'].append(_current_theme_colors[key])
        return theme_colors

    # Fallback: try to extract from XML
    try:
        for slide in prs.slides:
            try:
                xml = slide._element.xml
                accent_matches = re.findall(r'<a:accent(\d)[^>]*>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
                for _, color in accent_matches:
                    if color.upper() not in theme_colors['accent_colors']:
                        theme_colors['accent_colors'].append(color.upper())

                bg_matches = re.findall(r'<a:(dk|lt)(\d)[^>]*>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
                for _, _, color in bg_matches:
                    if color.upper() not in theme_colors['background_colors']:
                        theme_colors['background_colors'].append(color.upper())
            except:
                pass
            break
    except Exception:
        pass

    return theme_colors


def extract_slide_color_theme(slide, shapes: List[ExtractedShapeExtended], bg_color: str) -> ColorThemeInfo:
    """Extract and analyze color theme from a slide."""
    theme = ColorThemeInfo()

    # Collect all colors from shapes
    all_colors = []
    color_usage = {}

    def add_color(c: str):
        if c and len(c) >= 6:
            c = c.upper().lstrip('#')
            if len(c) == 6:
                all_colors.append(c)
                color_usage[c] = color_usage.get(c, 0) + 1

    # Background color
    add_color(bg_color)

    # Shape colors
    for shape in shapes:
        add_color(shape.fill_color)
        add_color(shape.line_color)
        add_color(shape.font_color)

        # Gradient colors
        for gc in shape.fill_gradient:
            add_color(gc)

        # Border color
        if shape.border and shape.border.color:
            add_color(shape.border.color)

        # Effect colors
        if shape.effects:
            if shape.effects.shadow and shape.effects.shadow.color:
                add_color(shape.effects.shadow.color)
            if shape.effects.glow and shape.effects.glow.color:
                add_color(shape.effects.glow.color)

    # Deduplicate and sort by usage
    theme.color_palette = list(set(all_colors))
    theme.color_usage = color_usage

    # Find dominant colors (top 5 by usage)
    sorted_colors = sorted(color_usage.items(), key=lambda x: x[1], reverse=True)
    theme.dominant_colors = [c[0] for c in sorted_colors[:5]]

    # Analyze color harmony
    if theme.dominant_colors:
        theme.color_harmony = analyze_color_harmony(theme.dominant_colors)
        theme.color_temperature = analyze_color_temperature(theme.dominant_colors)

    # Calculate average contrast ratio between text and backgrounds
    text_colors = []
    bg_colors = [bg_color] if bg_color else []

    for shape in shapes:
        if shape.font_color:
            text_colors.append(shape.font_color)
        if shape.fill_color and not shape.text:
            bg_colors.append(shape.fill_color)

    if text_colors and bg_colors:
        contrast_ratios = []
        for tc in text_colors[:5]:  # Sample up to 5
            for bc in bg_colors[:5]:
                ratio = calculate_contrast_ratio(tc, bc)
                contrast_ratios.append(ratio)
        if contrast_ratios:
            theme.contrast_ratio = sum(contrast_ratios) / len(contrast_ratios)

    # Try to extract theme name from XML
    try:
        xml = slide._element.xml
        theme_match = re.search(r'<a:theme[^>]*name="([^"]+)"', xml)
        if theme_match:
            theme.theme_name = theme_match.group(1)
    except:
        pass

    return theme


def extract_pptx_extended(pptx_path: str, slide_indices: List[int] = None) -> List[ExtractedSlideExtended]:
    """
    Extract all slides with extended shape data for learning.
    """
    # Load theme colors from PPTX for accurate color extraction
    theme_colors = extract_theme_colors_from_pptx(pptx_path)
    if theme_colors:
        set_current_theme(theme_colors)

    prs = Presentation(pptx_path)
    sw = emu_to_inches(prs.slide_width)
    sh = emu_to_inches(prs.slide_height)

    slides = []
    for idx, slide in enumerate(prs.slides, start=1):
        if slide_indices and idx not in slide_indices:
            continue

        es = ExtractedSlideExtended(index=idx, width=sw, height=sh)

        # Background color
        try:
            bg = slide.background
            fill = bg.fill
            if fill.type is not None and "SOLID" in str(fill.type):
                es.bg_color = extract_color(fill.fore_color)
        except Exception:
            pass
        if not es.bg_color:
            es.bg_color = "E8E8E8"

        # Extract shapes with z-order (position in slide determines layer order)
        # Note: Group children are extracted recursively but NOT flattened here.
        # Flattening is handled by auto_learn_pipeline.flatten_group_shapes()
        # which properly adjusts coordinates for nested groups.
        geometry_hashes = set()
        for z_idx, shape in enumerate(slide.shapes):
            extracted = extract_shape_extended(shape, z_order=z_idx)
            es.shapes.append(extracted)

            if extracted.geometry_hash:
                geometry_hashes.add(extracted.geometry_hash)
            if extracted.is_custom:
                es.custom_shape_count += 1
            es.total_shape_count += 1

            # Count children for geometry tracking (but don't flatten here)
            if extracted.shape_type == "group" and extracted.children:
                for child in extracted.children:
                    if child.geometry_hash:
                        geometry_hashes.add(child.geometry_hash)
                    if child.is_custom:
                        es.custom_shape_count += 1
                    es.total_shape_count += 1

        es.unique_geometry_hashes = list(geometry_hashes)

        # NEW: Extract color theme from slide
        es.color_theme = extract_slide_color_theme(slide, es.shapes, es.bg_color)

        slides.append(es)

    # Extract theme colors from presentation
    theme_colors = extract_theme_colors(prs)
    for es in slides:
        if es.color_theme:
            es.color_theme.accent_colors = theme_colors.get('accent_colors', [])
            es.color_theme.background_colors = theme_colors.get('background_colors', [])

    return slides


# ═══════════════════════════════════════════════════════════════════════════════
# Semantic Naming Application
# ═══════════════════════════════════════════════════════════════════════════════

def apply_semantic_naming(
    slides: List[ExtractedSlideExtended],
    template_type: str = 'generic',
    template_category: str = 'diagram',
    components: List[Any] = None
) -> List[ExtractedSlideExtended]:
    """
    Apply semantic names and meta tags to extracted shapes.

    Args:
        slides: List of extracted slides
        template_type: Detected or specified template type
        template_category: Template category
        components: Optional list of identified components from ComponentIdentifier

    Returns:
        Updated slides with semantic names and meta tags
    """
    generator = get_semantic_generator()
    generator.reset_counters()

    # Build a map of shape positions to component roles
    component_map = {}
    if components:
        for comp in components:
            # Use position as key
            key = (round(comp.position[0], 2), round(comp.position[1], 2))
            component_map[key] = {
                'role': comp.role,
                'stage_index': comp.stage_index if hasattr(comp, 'stage_index') else -1
            }

    for slide in slides:
        slide_width = slide.width
        slide_height = slide.height

        for shape in slide.shapes:
            # Look up component info
            shape_key = (round(shape.x, 2), round(shape.y, 2))
            comp_info = component_map.get(shape_key, {'role': 'unknown', 'stage_index': -1})

            role = comp_info['role']
            stage_index = comp_info['stage_index']

            # If no component info, infer role from shape type
            if role == 'unknown':
                role = _infer_role_from_shape(shape)

            # Generate semantic name
            shape.semantic_name = generator.generate_semantic_name(
                shape=shape,
                role=role,
                template_type=template_type,
                stage_index=stage_index
            )

            # Generate meta tags
            shape.meta_tags = generator.generate_meta_tags(
                shape=shape,
                role=role,
                template_type=template_type,
                template_category=template_category,
                stage_index=stage_index,
                slide_width=slide_width,
                slide_height=slide_height
            )

    return slides


def _infer_role_from_shape(shape: ExtractedShapeExtended) -> str:
    """Infer role from shape properties when no component info is available."""
    # Text box with large font is likely a title
    if shape.shape_type == 'text_box':
        if shape.font_size and shape.font_size > 20:
            return 'title'
        elif shape.font_size and shape.font_size > 14:
            return 'label'
        return 'text'

    # Freeform shapes are often stage/step shapes
    if shape.shape_type == 'freeform':
        if shape.w > 1.0 and shape.h > 0.3:
            return 'stage_shape'
        return 'custom_shape'

    # Auto shapes
    if shape.shape_type == 'auto_shape':
        ast = shape.auto_shape_type.upper()

        # Chevrons are process step shapes
        if 'CHEVRON' in ast:
            return 'step_shape'

        # Arrows are connectors
        if 'ARROW' in ast:
            return 'connector'

        # Trapezoids are funnel stages
        if 'TRAPEZOID' in ast:
            return 'stage_shape'

        # Diamonds are decision shapes
        if 'DIAMOND' in ast:
            return 'node'

        # Hexagons/Pentagons are cycle nodes
        if 'HEXAGON' in ast or 'PENTAGON' in ast:
            return 'cycle_node'

        # Stars are decorative
        if 'STAR' in ast:
            return 'icon'

        # Rectangles
        if 'RECTANGLE' in ast or 'ROUNDED' in ast:
            if shape.w > 2.0 and shape.h > 1.0:
                return 'card'
            elif shape.w > 1.5:
                return 'stage_shape'
            return 'container'

        # Circles/Ovals
        if 'OVAL' in ast or 'ELLIPSE' in ast or 'CIRCLE' in ast:
            if shape.w < 0.5 and shape.h < 0.5:
                return 'bullet_icon'
            elif abs(shape.w - shape.h) < 0.1:  # Nearly square = circle
                return 'node'
            return 'shape'

        return 'decoration'

    if shape.shape_type == 'picture':
        return 'image'

    return 'unknown'


# ═══════════════════════════════════════════════════════════════════════════════
# Database Integration
# ═══════════════════════════════════════════════════════════════════════════════

def store_learned_shapes(
    slides: List[ExtractedSlideExtended],
    pptx_path: str,
    db: ShapeDB = None,
    template_type: str = 'generic'
) -> Dict[str, Any]:
    """
    Store extracted shapes in the database for future matching.
    Returns summary of stored shapes.
    """
    if db is None:
        db = get_db()

    stats = {
        'total_shapes': 0,
        'custom_shapes': 0,
        'new_shapes': 0,
        'duplicate_shapes': 0,
        'shapes_by_type': {},
    }

    for slide in slides:
        for shape in slide.shapes:
            stats['total_shapes'] += 1

            # Track by type
            stype = shape.shape_type
            stats['shapes_by_type'][stype] = stats['shapes_by_type'].get(stype, 0) + 1

            # Only store custom/freeform shapes
            if not shape.is_custom and shape.shape_type != "freeform":
                continue

            stats['custom_shapes'] += 1

            # Check if we already have this geometry
            existing = db.get_shape(shape.geometry_hash)
            if existing:
                stats['duplicate_shapes'] += 1
                continue

            # Use semantic name if available, otherwise generate one
            if shape.semantic_name:
                shape_name = shape.semantic_name
            else:
                shape_name = shape.pptx_shape_name or f"Custom {shape.shape_type}"

            # Store new shape
            shape_id = f"learned_{shape.geometry_hash}"
            fingerprint = shape.to_fingerprint()

            # Build builder config with meta tags and enhanced color/theme data
            builder_config = {
                'source_pptx': pptx_path,
                'source_slide': slide.index,
                'original_dimensions': {'w': shape.w, 'h': shape.h},
                'fill_color': shape.fill_color,
                'fill_gradient': shape.fill_gradient,
                'auto_shape_type': shape.auto_shape_type,
                'semantic_name': shape.semantic_name,
            }

            # Add meta tags to config
            if shape.meta_tags:
                builder_config['meta_tags'] = shape.meta_tags.to_dict()

            # Add enhanced gradient info
            if shape.gradient_info:
                builder_config['gradient'] = shape.gradient_info.to_dict()

            # Add typography info
            if shape.typography:
                builder_config['typography'] = shape.typography.to_dict()

            # Add effects info
            if shape.effects:
                builder_config['effects'] = shape.effects.to_dict()

            # Add border/line style info
            if shape.border:
                builder_config['border'] = shape.border.to_dict()

            # Add shape-level opacity
            if shape.opacity is not None and shape.opacity < 1.0:
                builder_config['opacity'] = shape.opacity

            # Add flip transforms
            if shape.flip_h:
                builder_config['flip_h'] = True
            if shape.flip_v:
                builder_config['flip_v'] = True

            # Add slide-level color theme
            if slide.color_theme:
                builder_config['slide_color_theme'] = {
                    'dominant_colors': slide.color_theme.dominant_colors,
                    'color_harmony': slide.color_theme.color_harmony,
                    'color_temperature': slide.color_theme.color_temperature,
                    'accent_colors': slide.color_theme.accent_colors,
                }

            # Extract viewbox dimensions from path_data if available
            viewbox_width = None
            viewbox_height = None
            if shape.path_data and 'viewbox' in shape.path_data:
                viewbox_width = shape.path_data['viewbox'].get('w')
                viewbox_height = shape.path_data['viewbox'].get('h')

            db.insert_shape(
                shape_id=shape_id,
                name=shape_name,
                shape_type="freeform" if shape.svg_path or shape.path_data else "composite",
                fingerprint=fingerprint,
                svg_path=shape.svg_path or None,
                points=shape.path_points or None,
                builder_config=builder_config,
                category=fingerprint.category,
                viewbox_width=viewbox_width,
                viewbox_height=viewbox_height,
                path_data=shape.path_data  # Full curve-aware path data
            )
            stats['new_shapes'] += 1

    return stats


def match_shapes_to_registry(
    slides: List[ExtractedSlideExtended],
    db: ShapeDB = None,
    threshold: float = 0.6
) -> List[Dict[str, Any]]:
    """
    Match extracted shapes against the registry.
    Returns list of match results with suggestions.
    """
    if db is None:
        db = get_db()

    results = []

    for slide in slides:
        for shape in slide.shapes:
            fingerprint = shape.to_fingerprint()

            # Find similar shapes in registry
            matches = db.find_similar_shapes(fingerprint, threshold=threshold, limit=3)

            result = {
                'slide_index': slide.index,
                'shape_type': shape.shape_type,
                'auto_shape_type': shape.auto_shape_type,
                'geometry_hash': shape.geometry_hash,
                'is_custom': shape.is_custom,
                'fingerprint': asdict(fingerprint),
                'matches': [],
            }

            for match in matches:
                result['matches'].append({
                    'shape_id': match.shape.id,
                    'shape_name': match.shape.name,
                    'similarity': round(match.similarity, 3),
                    'details': match.match_details,
                })

            if not matches:
                result['suggestion'] = 'learn_as_new'
            elif matches[0].similarity >= 0.85:
                result['suggestion'] = 'use_existing'
                result['best_match'] = matches[0].shape.id
            else:
                result['suggestion'] = 'review_matches'

            results.append(result)

    return results


# ═══════════════════════════════════════════════════════════════════════════════
# Text Zone Extraction
# ═══════════════════════════════════════════════════════════════════════════════

def _classify_zone_type(shape, shape_bounds: List[Dict], slide_width: float, slide_height: float) -> str:
    """
    Classify a textbox as a zone type based on its position and content.

    Args:
        shape: The PPTX shape object
        shape_bounds: List of bounding boxes for infographic shapes
        slide_width: Slide width in inches
        slide_height: Slide height in inches

    Returns:
        Zone type: 'title', 'subtitle', 'label', 'description', or 'freeform'
    """
    x = emu_to_inches(shape.left)
    y = emu_to_inches(shape.top)
    w = emu_to_inches(shape.width)
    h = emu_to_inches(shape.height)

    # Get text content
    text = ""
    font_size = 12
    if shape.has_text_frame:
        text = shape.text_frame.text.strip()
        for para in shape.text_frame.paragraphs:
            # Check paragraph-level font size first (more reliable)
            if para.font and para.font.size:
                font_size = para.font.size.pt
                break
            # Fall back to run-level font size
            for run in para.runs:
                if run.font and run.font.size:
                    font_size = run.font.size.pt
                    break
            if font_size != 12:  # Found a non-default size
                break

    # Relative position
    rel_y = y / slide_height
    rel_x = x / slide_width
    rel_w = w / slide_width

    # Title detection: top 15% of slide, large font, wide width
    if rel_y < 0.15 and font_size >= 20 and rel_w > 0.4:
        return 'title'

    # Subtitle detection: below title area, medium-large font
    if rel_y < 0.25 and font_size >= 14 and rel_w > 0.3:
        return 'subtitle'

    # Check if this text is near/inside a shape (label or description)
    center_x = x + w / 2
    center_y = y + h / 2

    for sb in shape_bounds:
        # Check if textbox center is within or very close to a shape
        sx, sy, sw, sh = sb['x'], sb['y'], sb['w'], sb['h']
        margin = 0.3  # 0.3 inches margin for "near"

        # Inside or overlapping
        if (sx - margin <= center_x <= sx + sw + margin and
            sy - margin <= center_y <= sy + sh + margin):
            # Short text = label, longer = description
            if len(text) <= 30 and len(text.split()) <= 4:
                return 'label'
            else:
                return 'description'

    # Default to freeform
    return 'freeform'


def _find_associated_stage(zone_x: float, zone_y: float, zone_w: float, zone_h: float,
                           stage_shapes: List[Dict]) -> Optional[int]:
    """
    Find which stage (if any) a text zone is associated with.

    Args:
        zone_x, zone_y, zone_w, zone_h: Zone bounds in inches
        stage_shapes: List of stage shape bounds with 'index' key

    Returns:
        Stage index (0-based) or None if not associated with a stage
    """
    zone_center_x = zone_x + zone_w / 2
    zone_center_y = zone_y + zone_h / 2

    best_stage = None
    best_distance = float('inf')

    for stage in stage_shapes:
        sx, sy, sw, sh = stage['x'], stage['y'], stage['w'], stage['h']
        stage_center_x = sx + sw / 2
        stage_center_y = sy + sh / 2

        # Calculate distance to stage center
        distance = ((zone_center_x - stage_center_x) ** 2 +
                    (zone_center_y - stage_center_y) ** 2) ** 0.5

        # Check if zone overlaps or is very close to stage
        overlap_x = max(0, min(zone_x + zone_w, sx + sw) - max(zone_x, sx))
        overlap_y = max(0, min(zone_y + zone_h, sy + sh) - max(zone_y, sy))

        if overlap_x > 0 and overlap_y > 0:
            # Zone overlaps with stage
            if distance < best_distance:
                best_distance = distance
                best_stage = stage['index']
        elif distance < 1.0:  # Within 1 inch
            if distance < best_distance:
                best_distance = distance
                best_stage = stage['index']

    return best_stage


def _estimate_max_chars(width: float, height: float, font_size: float) -> int:
    """
    Estimate maximum characters that fit in a text zone.

    Args:
        width: Zone width in inches
        height: Zone height in inches
        font_size: Font size in points

    Returns:
        Estimated max characters
    """
    if font_size <= 0:
        font_size = 12

    # Average character width is roughly 0.5-0.6 of font height
    # Font size in points / 72 = inches per character height
    # Character width ~ 0.5 * character height for typical fonts
    char_width_inches = (font_size / 72) * 0.5
    chars_per_line = int(width / char_width_inches) if char_width_inches > 0 else 20

    # Lines that fit
    line_height_inches = (font_size / 72) * 1.2  # 1.2 line spacing
    lines = int(height / line_height_inches) if line_height_inches > 0 else 1

    return max(10, chars_per_line * lines)


def extract_text_zones(
    slide,
    shapes: List[ExtractedShapeExtended],
    slide_width: float,
    slide_height: float,
    stage_shapes: List[Dict] = None
) -> List[TextZone]:
    """
    Extract text zones from a slide.

    Text zones are areas where text can be placed without overlapping
    infographic shapes. They are extracted from textboxes and text-containing
    shapes in the original template.

    Args:
        slide: The PPTX slide object
        shapes: List of extracted shapes (for calculating bounds)
        slide_width: Slide width in inches
        slide_height: Slide height in inches
        stage_shapes: Optional list of stage shape bounds for association

    Returns:
        List of TextZone objects
    """
    zones = []

    # Build shape bounds for classification (exclude textboxes)
    shape_bounds = []
    for s in shapes:
        if s.shape_type != 'text_box':
            shape_bounds.append({
                'x': s.x, 'y': s.y, 'w': s.w, 'h': s.h,
                'type': s.shape_type
            })

    # Process each shape on the slide
    zone_counter = 0
    for shape in slide.shapes:
        # Only process shapes with text frames and actual text
        if not shape.has_text_frame:
            continue

        text = shape.text_frame.text.strip()
        if not text:
            continue

        # Get shape bounds
        x = emu_to_inches(shape.left)
        y = emu_to_inches(shape.top)
        w = emu_to_inches(shape.width)
        h = emu_to_inches(shape.height)

        # Skip tiny shapes (likely artifacts)
        if w < 0.2 or h < 0.1:
            continue

        # Extract font properties
        font_family = None
        font_color = None
        font_weight = 'normal'
        font_size = 12
        alignment = 'left'

        try:
            for para in shape.text_frame.paragraphs:
                # Get alignment
                if para.alignment is not None:
                    align_val = str(para.alignment).lower()
                    if 'center' in align_val:
                        alignment = 'center'
                    elif 'right' in align_val:
                        alignment = 'right'

                # Check paragraph-level font properties first (more reliable)
                if para.font:
                    if para.font.size:
                        font_size = para.font.size.pt
                    if para.font.bold:
                        font_weight = 'bold'
                    if para.font.name:
                        font_family = para.font.name

                # Fall back to run-level font properties
                for run in para.runs:
                    if run.font:
                        if run.font.name and not font_family:
                            font_family = run.font.name
                        if run.font.size and font_size == 12:  # Only if not already set
                            font_size = run.font.size.pt
                        if run.font.bold and font_weight == 'normal':
                            font_weight = 'bold'
                        try:
                            fc = extract_color(run.font.color)
                            if fc:
                                font_color = fc
                        except Exception:
                            pass
                    break  # Use first run's properties
                break  # Use first paragraph's properties
        except Exception:
            pass

        # Classify zone type
        zone_type = _classify_zone_type(shape, shape_bounds, slide_width, slide_height)

        # Find associated stage
        stage_index = None
        if stage_shapes and zone_type in ('label', 'description'):
            stage_index = _find_associated_stage(x, y, w, h, stage_shapes)

        # Determine priority based on zone type
        priority_map = {
            'title': 10,
            'subtitle': 9,
            'label': 7,
            'description': 6,
            'freeform': 5
        }
        priority = priority_map.get(zone_type, 5)

        # Estimate max chars
        max_chars = _estimate_max_chars(w, h, font_size)

        # Create TextZone
        zone = TextZone(
            zone_id=f"zone_{zone_counter}",
            zone_type=zone_type,
            x=x,
            y=y,
            width=w,
            height=h,
            rel_x=x / slide_width if slide_width > 0 else 0,
            rel_y=y / slide_height if slide_height > 0 else 0,
            rel_width=w / slide_width if slide_width > 0 else 0,
            rel_height=h / slide_height if slide_height > 0 else 0,
            stage_index=stage_index,
            max_chars=max_chars,
            min_font_size=max(8, int(font_size * 0.7)),
            max_font_size=int(font_size),
            alignment=alignment,
            font_family=font_family,
            font_color=font_color,
            font_weight=font_weight,
            original_text=text,
            priority=priority,
            source='learned'
        )

        zones.append(zone)
        zone_counter += 1

    # Sort by priority (highest first)
    zones.sort(key=lambda z: -z.priority)

    return zones


# ═══════════════════════════════════════════════════════════════════════════════
# Main extraction function
# ═══════════════════════════════════════════════════════════════════════════════

def extract_with_learning(
    pptx_path: str,
    slide_indices: List[int] = None,
    store_shapes: bool = True,
    match_threshold: float = 0.6
) -> Dict[str, Any]:
    """
    Extract PPTX with shape learning capabilities.

    Args:
        pptx_path: Path to PPTX file
        slide_indices: Optional list of slide numbers to extract
        store_shapes: Whether to store custom shapes in database
        match_threshold: Minimum similarity for shape matching

    Returns:
        Dictionary with extraction results, match results, and storage stats
    """
    print(f"Extracting: {pptx_path}")

    # Extract slides
    slides = extract_pptx_extended(pptx_path, slide_indices)
    print(f"  Found {len(slides)} slide(s)")

    # Initialize database
    db = get_db()

    # Match shapes against registry
    print("  Matching shapes against registry...")
    match_results = match_shapes_to_registry(slides, db, match_threshold)

    # Count matches by suggestion type
    suggestions = {}
    for r in match_results:
        s = r.get('suggestion', 'unknown')
        suggestions[s] = suggestions.get(s, 0) + 1

    print(f"  Match results: {suggestions}")

    # Store shapes if requested
    store_stats = None
    if store_shapes:
        print("  Storing learned shapes...")
        store_stats = store_learned_shapes(slides, pptx_path, db)
        print(f"  Stored {store_stats['new_shapes']} new shapes")

    # Build result
    result = {
        'pptx_path': pptx_path,
        'slide_count': len(slides),
        'slides': [
            {
                'index': s.index,
                'total_shapes': s.total_shape_count,
                'custom_shapes': s.custom_shape_count,
                'unique_geometries': len(s.unique_geometry_hashes),
            }
            for s in slides
        ],
        'match_results': match_results,
        'match_summary': suggestions,
        'store_stats': store_stats,
    }

    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python enhanced_extraction.py <pptx_file>")
        sys.exit(1)

    pptx_path = sys.argv[1]
    if not Path(pptx_path).exists():
        print(f"File not found: {pptx_path}")
        sys.exit(1)

    result = extract_with_learning(pptx_path)

    # Print summary
    print("\n" + "=" * 50)
    print("EXTRACTION SUMMARY")
    print("=" * 50)
    print(f"Slides: {result['slide_count']}")
    for s in result['slides']:
        print(f"  Slide {s['index']}: {s['total_shapes']} shapes ({s['custom_shapes']} custom)")

    print(f"\nMatch Results:")
    for k, v in result['match_summary'].items():
        print(f"  {k}: {v}")

    if result['store_stats']:
        print(f"\nStorage Stats:")
        for k, v in result['store_stats'].items():
            if k != 'shapes_by_type':
                print(f"  {k}: {v}")

    # Save full results to JSON
    output_path = Path(pptx_path).stem + "_extraction.json"
    with open(output_path, 'w') as f:
        json.dump(result, f, indent=2, default=str)
    print(f"\nFull results saved to: {output_path}")
