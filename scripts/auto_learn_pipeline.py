#!/usr/bin/env python3
"""
Automated Learning Pipeline for Shape Recognition System.

When a new PPTX is uploaded, this pipeline:
1. Extracts all shapes and their properties
2. Auto-detects template type (funnel, process, timeline, etc.)
3. Identifies components (stages, labels, icons, title)
4. Extracts layout rules (spacing, scaling, colors)
5. Stores everything in database
6. Generates a reusable template generator

Usage:
    from auto_learn_pipeline import AutoLearnPipeline

    pipeline = AutoLearnPipeline()
    result = pipeline.learn_from_pptx("new_template.pptx")

    # Now generate variations:
    pipeline.generate("funnel", stages=["A", "B", "C", "D", "E"])
"""

import json
import re
import hashlib
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime

# Load environment variables from .env file (for ANTHROPIC_API_KEY)
try:
    from dotenv import load_dotenv
    env_path = Path(__file__).parent.parent.parent / ".env"  # D:\Infotrain\.env
    if env_path.exists():
        load_dotenv(env_path)
    else:
        # Try scripts directory
        env_path = Path(__file__).parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)
except ImportError:
    pass  # dotenv not installed, rely on system environment variables

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE, MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor

from db_interface import ShapeDB, ShapeFingerprint, get_db
from enhanced_extraction import (
    extract_pptx_extended,
    extract_polygon_points,
    store_learned_shapes,
    apply_semantic_naming,
    extract_text_zones,
    ExtractedShapeExtended,
    TextZone,
    ShapeApplicability,
    detect_shape_applicability,
    get_compatible_shapes_for_template,
    TEMPLATE_SHAPE_MAPPING,
)
from layout_manager import (
    LayoutManager,
    LayoutZone,
    LayoutResult,
    ZoneType,
    create_layout_manager_for_template,
    get_template_capacity,
)
from design_language_extractor import DesignLanguageExtractor, DesignLanguage
from color_language import ColorLanguage, ColorPalette, PREDEFINED_THEMES


# ═══════════════════════════════════════════════════════════════════════════════
# Data Models
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class DetectedComponent:
    """A detected component in the template."""
    role: str  # 'stage_shape', 'stage_label', 'title', 'subtitle', 'icon', 'connector'
    shape_type: str
    position: Tuple[float, float]  # x, y in inches
    size: Tuple[float, float]  # w, h in inches
    text: str = ""
    fill_color: str = ""
    fill_gradient: List[str] = field(default_factory=list)  # Gradient colors if any
    stage_index: int = -1  # Which stage this belongs to (-1 if not a stage component)
    position_type: str = "middle"  # "first", "last", "middle" - for position-specific geometry
    geometry_hash: str = ""
    svg_path: str = ""
    points: List[List[float]] = field(default_factory=list)
    path_data: Optional[Dict[str, Any]] = None  # Curve-aware path data (normalized 0-1)

    # Text constraints learned from template shape dimensions
    max_chars_per_line: int = -1     # Max characters before wrap/overflow
    max_lines: int = -1              # Max lines in this shape
    font_size_pt: float = 12.0       # Font size in points
    font_family: str = "Arial"       # Font family

    # Visual effects config (gradients, shadows, etc.)
    builder_config: Dict[str, Any] = field(default_factory=dict)

    # Full gradient info for TypeScript (matches LearnedComponent interface)
    # gradientStops: Array<{ position: number; color: string; alpha?: number }>
    gradientStops: List[Dict[str, Any]] = field(default_factory=list)

    # Full gradient metadata (type, angle, direction, stops with alpha)
    gradient: Optional[Dict[str, Any]] = None

    # Line/stroke opacity (0.0 = transparent, 1.0 = opaque)
    strokeOpacity: float = 1.0

    # Auto shape type (for built-in shapes like TRAPEZOID, CHEVRON, etc.)
    auto_shape_type: str = ""

    # Composite shapes - for stages that consist of multiple overlapping shapes
    # Each sub_shape is a dict with: path_data, fill_color, position_offset, size, opacity
    sub_shapes: List[Dict[str, Any]] = field(default_factory=list)

    # Geometry constraints between sub-shapes (serialized GeometryConstraint objects)
    geometry_constraints: List[Dict[str, Any]] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════════════════
# Geometry Constraint System
# ═══════════════════════════════════════════════════════════════════════════════

class ConstraintType:
    """Types of geometric constraints between shapes."""
    EDGE_TOUCH = "edge_touch"           # Shapes must stay touching
    EDGE_ALIGN = "edge_align"           # Shapes share same edge position
    FIXED_GAP = "fixed_gap"             # Fixed distance between shapes (not scaled)
    PROPORTIONAL_GAP = "proportional_gap"  # Gap scales with parent
    CENTER_WITHIN = "center_within"     # Shape centered in parent
    SAME_WIDTH = "same_width"           # Shapes share same width
    SAME_HEIGHT = "same_height"         # Shapes share same height


class ConstraintEdge:
    """Edge identifiers for constraints."""
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"
    CENTER_X = "center_x"
    CENTER_Y = "center_y"


@dataclass
class GeometryConstraint:
    """A geometric constraint between two sub-shapes in a stage."""
    source_idx: int                     # Index of source sub_shape
    target_idx: int                     # Index of target sub_shape
    constraint_type: str                # ConstraintType value
    source_edge: str                    # ConstraintEdge value
    target_edge: str                    # ConstraintEdge value
    value: float = 0.0                  # For gaps: the gap distance
    priority: int = 1                   # Higher = more important

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for storage."""
        return {
            'source_idx': self.source_idx,
            'target_idx': self.target_idx,
            'constraint_type': self.constraint_type,
            'source_edge': self.source_edge,
            'target_edge': self.target_edge,
            'value': self.value,
            'priority': self.priority,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> 'GeometryConstraint':
        """Deserialize from dictionary."""
        return cls(
            source_idx=d['source_idx'],
            target_idx=d['target_idx'],
            constraint_type=d['constraint_type'],
            source_edge=d['source_edge'],
            target_edge=d['target_edge'],
            value=d.get('value', 0.0),
            priority=d.get('priority', 1),
        )


@dataclass
class LayoutRules:
    """Extracted layout rules for the template."""
    stage_count: int
    orientation: str  # 'vertical', 'horizontal'

    # Spacing
    stage_spacing_x: float = 0.0  # Horizontal spacing between stages
    stage_spacing_y: float = 0.0  # Vertical spacing between stages

    # Scaling (for funnels, pyramids)
    width_progression: float = 1.0  # Multiplier per stage (< 1 = narrowing)
    height_progression: float = 1.0

    # Positioning
    start_x: float = 0.0
    start_y: float = 0.0
    alignment: str = "center"  # 'left', 'center', 'right'

    # Colors
    color_palette: List[str] = field(default_factory=list)
    color_progression: str = "fixed"  # 'fixed', 'gradient', 'alternating'

    # Labels
    label_position: str = "right"  # 'left', 'right', 'inside', 'below'
    label_offset_x: float = 0.0
    label_offset_y: float = 0.0

    # Text constraints (aggregated from components) - LEGACY, use shape_constraints when available
    label_max_chars: int = 25        # Max characters for stage labels
    label_max_lines: int = 2         # Max lines for stage labels
    label_font_size: float = 14.0    # Standard font size for labels
    title_max_chars: int = 40        # Max characters for title
    description_max_chars: int = 15  # Max characters for descriptions/values

    # NEW: Shape-specific constraints (computed from component geometry)
    # When available, these take precedence over the aggregated fields above
    shape_constraints: Optional['TemplateConstraints'] = None

    # Geometry preservation for layer additions/deletions
    # Aspect ratios per stage (width/height ratio)
    stage_aspect_ratios: List[float] = field(default_factory=list)
    preserve_aspect_ratios: bool = True

    # Bounds constraints
    min_stage_width: float = 1.5   # Never narrow below this
    max_stage_width: float = 7.0   # Never widen beyond this
    min_stage_height: float = 0.4
    max_stage_height: float = 1.5
    min_spacing: float = 0.15
    max_spacing: float = 0.6

    # Spacing mode: how to adapt spacing when stage count changes
    spacing_mode: str = "fixed"  # "fixed" | "adaptive" | "proportional"

    # Per-gap spacing (variable spacing between stages)
    # e.g., [0.56, 1.22, 1.21] for a 4-stage funnel with tight first gap
    stage_gaps: List[float] = field(default_factory=list)

    # Container margins (space from slide edges)
    container_margin_top: float = 0.5
    container_margin_bottom: float = 0.5
    container_margin_left: float = 0.5
    container_margin_right: float = 0.5

    # Learned first stage position (to avoid blind recentering)
    # If set, this X position should be used for the first stage
    learned_first_stage_x: Optional[float] = None

    # Learned first stage dimensions (to avoid hardcoded base_width/base_height)
    learned_first_stage_width: Optional[float] = None   # Actual first stage width from template
    learned_first_stage_height: Optional[float] = None  # Actual first stage height from template

    # Learned funnel center X (consistent center for all stages - ensures proper alignment)
    learned_center_x: Optional[float] = None

    # Inner/outer ratios for hollow/nested shapes (e.g., hollow funnels)
    # Each ratio = inner_width / outer_width for that stage
    # Used to calculate geometric chaining: stage[i+1].outer = stage[i].inner
    inner_outer_ratios: List[float] = field(default_factory=list)

    # Actual inner widths per stage (for reference/debugging)
    stage_inner_widths: List[float] = field(default_factory=list)

    # Actual outer widths per stage (for reference/debugging)
    stage_outer_widths: List[float] = field(default_factory=list)


@dataclass
class LearnedTemplate:
    """A fully learned template ready for generation."""
    id: str
    name: str
    template_type: str  # 'funnel', 'process', 'timeline', 'pyramid', etc.
    confidence: float

    components: List[DetectedComponent] = field(default_factory=list)
    layout_rules: Optional[LayoutRules] = None

    # Source info
    source_pptx: str = ""
    source_slide: int = 1
    learned_at: str = ""

    # Design language (extracted via Claude AI)
    design_language: Optional[Any] = None  # DesignLanguage from design_language_extractor

    # Color language (mathematical color patterns for theme transformations)
    color_language: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        dl_dict = None
        if self.design_language:
            dl_dict = self.design_language.to_dict() if hasattr(self.design_language, 'to_dict') else asdict(self.design_language)

        return {
            'id': self.id,
            'name': self.name,
            'template_type': self.template_type,
            'confidence': self.confidence,
            'components': [asdict(c) for c in self.components],
            'layout_rules': asdict(self.layout_rules) if self.layout_rules else None,
            'source_pptx': self.source_pptx,
            'source_slide': self.source_slide,
            'learned_at': self.learned_at,
            'design_language': dl_dict,
            'color_language': self.color_language,
        }


@dataclass
class ShapeConstraint:
    """Constraint for a single shape in the template, derived from shape geometry."""
    shape_id: str              # e.g., "stage_1_label", "title"
    shape_role: str            # e.g., "stage_label", "title", "stage_shape"
    max_chars_per_line: int
    max_lines: int
    total_max_chars: int
    font_size_pt: float = 12.0
    stage_index: int = -1      # Which stage (-1 for non-stage shapes)

    def to_prompt_string(self) -> str:
        """Format for Claude prompt."""
        if self.max_lines == 1:
            return f"{self.shape_id}: max {self.total_max_chars} chars (1 line)"
        else:
            return f"{self.shape_id}: max {self.total_max_chars} chars ({self.max_lines} lines x {self.max_chars_per_line} chars/line)"


@dataclass
class TemplateConstraints:
    """All constraints for a template, organized by shape."""
    template_id: str
    template_type: str
    shape_constraints: Dict[str, 'ShapeConstraint'] = field(default_factory=dict)
    title_constraint: Optional['ShapeConstraint'] = None
    label_constraints: List['ShapeConstraint'] = field(default_factory=list)
    description_constraints: List['ShapeConstraint'] = field(default_factory=list)

    def to_claude_format(self) -> str:
        """Generate constraint text for Claude prompt."""
        lines = []
        if self.title_constraint:
            lines.append(f"- {self.title_constraint.to_prompt_string()}")
        for lc in self.label_constraints:
            lines.append(f"- {lc.to_prompt_string()}")
        for dc in self.description_constraints:
            lines.append(f"- {dc.to_prompt_string()}")
        return "\n".join(lines)

    def get_constraint_for_item(self, item_index: int, role: str = "label") -> Optional['ShapeConstraint']:
        """Get constraint for a specific item by index and role."""
        shape_id = f"stage_{item_index + 1}_{role}"
        return self.shape_constraints.get(shape_id)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for storage."""
        return {
            'template_id': self.template_id,
            'template_type': self.template_type,
            'shape_constraints': {k: asdict(v) for k, v in self.shape_constraints.items()},
            'title_constraint': asdict(self.title_constraint) if self.title_constraint else None,
            'label_constraints': [asdict(c) for c in self.label_constraints],
            'description_constraints': [asdict(c) for c in self.description_constraints],
        }


# ═══════════════════════════════════════════════════════════════════════════════
# Text Constraint Calculation
# ═══════════════════════════════════════════════════════════════════════════════

def calculate_text_constraints(
    shape_width: float,
    shape_height: float,
    font_size: float = 12.0,
    font_family: str = "Arial",
    line_spacing: float = 1.15,
    margin_ratio: float = 0.1
) -> Dict[str, int]:
    """
    Calculate text constraints based on actual shape dimensions.

    Args:
        shape_width: Width in inches
        shape_height: Height in inches
        font_size: Font size in points
        font_family: Font family name
        line_spacing: Line spacing multiplier
        margin_ratio: Margin as ratio of shape dimension (default 10%)

    Returns:
        Dict with 'max_chars_per_line' and 'max_lines'
    """
    # Character width ratios by font (empirical - ratio of char width to font size)
    char_ratios = {
        'Arial': 0.52,
        'Calibri': 0.50,
        'Helvetica': 0.50,
        'Times New Roman': 0.48,
        'Roboto': 0.52,
        'Segoe UI': 0.50,
        'Open Sans': 0.52,
    }
    ratio = char_ratios.get(font_family, 0.52)

    # Available space after margins
    available_width = shape_width * (1 - margin_ratio * 2)
    available_height = shape_height * (1 - margin_ratio * 2)

    # Ensure minimum values
    available_width = max(0.1, available_width)
    available_height = max(0.1, available_height)

    # Points per inch
    PPI = 72

    # Max chars per line: width_in_points / char_width_in_points
    width_points = available_width * PPI
    char_width_points = font_size * ratio
    max_chars = int(width_points / char_width_points) if char_width_points > 0 else 10

    # Max lines: available_height / line_height
    height_points = available_height * PPI
    line_height_points = font_size * line_spacing
    max_lines = max(1, int(height_points / line_height_points)) if line_height_points > 0 else 1

    return {
        'max_chars_per_line': max(5, max_chars),  # Minimum 5 chars
        'max_lines': max(1, max_lines)             # Minimum 1 line
    }


def build_template_constraints(
    components: List[DetectedComponent],
    template_id: str,
    template_type: str
) -> TemplateConstraints:
    """
    Build TemplateConstraints from detected components.

    This function analyzes all components in a template and creates
    shape-specific constraints based on their geometry.

    Args:
        components: List of DetectedComponent from template learning
        template_id: Unique identifier for the template
        template_type: Type of template (funnel, pyramid, etc.)

    Returns:
        TemplateConstraints with per-shape text limits
    """
    tc = TemplateConstraints(
        template_id=template_id,
        template_type=template_type,
        shape_constraints={}
    )

    for comp in components:
        # Skip components without valid dimensions
        if comp.size[0] <= 0 or comp.size[1] <= 0:
            continue

        # Calculate constraints if not already done
        if comp.max_chars_per_line <= 0:
            constraints = calculate_text_constraints(
                comp.size[0], comp.size[1], comp.font_size_pt, comp.font_family
            )
            comp.max_chars_per_line = constraints['max_chars_per_line']
            comp.max_lines = constraints['max_lines']

        # Generate shape ID based on role and stage
        if comp.stage_index >= 0:
            role_suffix = comp.role.replace('stage_', '') if comp.role.startswith('stage_') else comp.role
            shape_id = f"stage_{comp.stage_index + 1}_{role_suffix}"
        else:
            shape_id = comp.role

        # Create ShapeConstraint
        sc = ShapeConstraint(
            shape_id=shape_id,
            shape_role=comp.role,
            max_chars_per_line=comp.max_chars_per_line,
            max_lines=comp.max_lines,
            total_max_chars=comp.max_chars_per_line * comp.max_lines,
            font_size_pt=comp.font_size_pt,
            stage_index=comp.stage_index
        )
        tc.shape_constraints[shape_id] = sc

        # Categorize by role
        if 'label' in comp.role:
            tc.label_constraints.append(sc)
        elif 'description' in comp.role or 'value' in comp.role:
            tc.description_constraints.append(sc)
        elif comp.role == 'title':
            tc.title_constraint = sc

    # Sort label and description constraints by stage index
    tc.label_constraints.sort(key=lambda x: x.stage_index)
    tc.description_constraints.sort(key=lambda x: x.stage_index)

    return tc


# ═══════════════════════════════════════════════════════════════════════════════
# Template Type Detection
# ═══════════════════════════════════════════════════════════════════════════════

class TemplateTypeDetector:
    """Detects the type of infographic template from a slide."""

    # 17 detection categories that map to 65 specific templates
    TEMPLATE_TYPES = [
        # Funnel/Pyramid
        'funnel',           # → funnel
        'pyramid',          # → pyramid
        # Process
        'process_horizontal',  # → process_flow_horizontal, chevron_process, staircase, customer_journey
        'process_vertical',    # → process_flow_vertical
        # Timeline
        'timeline',         # → timeline, roadmap, gantt_chart
        # Circular
        'cycle',            # → cycle_diagram, hub_and_spoke, target_rings, onion_diagram
        'venn',             # → venn_2circle, venn_3circle
        # Hierarchical
        'hierarchy',        # → org_chart, hierarchy_vertical, hierarchy_horizontal
        # Matrix/Grid
        'matrix_2x2',       # → swot_analysis, quadrant_matrix, bcg/ansoff/risk/priority_matrix
        'matrix_grid',      # → data_table, pricing_table, feature_comparison
        # Comparison
        'comparison',       # → comparison_split, pros_cons, before_after
        # Lists/Cards
        'list',             # → bullet_list, numbered_list, checklist, agenda_list, card_stack
        'cards',            # → card_row, icon_grid_2x2, icon_grid_2x3, team_grid
        # Stats/Charts
        'stats',            # → stat_callout_single/triple/quad, kpi_dashboard, progress_bars
        'chart',            # → bar_chart, pie_chart, line_chart, donut_chart, gauge_chart
        # Content/Media
        'content',          # → title_slide, closing_slide, quote_slide, testimonial, section_divider
        'media',            # → image_fullbleed, screenshot_annotated, mockup_device, diagram_full
        # Fallback
        'generic'
    ]

    def detect(self, shapes: List[ExtractedShapeExtended]) -> Tuple[str, float]:
        """
        Detect template type from extracted shapes.
        Returns (type, confidence).
        """
        scores = {}

        # Analyze shape characteristics
        freeform_count = sum(1 for s in shapes if s.shape_type == 'freeform')
        text_count = sum(1 for s in shapes if s.shape_type == 'text_box')
        auto_shape_count = sum(1 for s in shapes if s.shape_type == 'auto_shape')

        # Get shape positions for layout analysis
        shape_positions = [(s.x, s.y, s.w, s.h) for s in shapes if s.shape_type in ('freeform', 'auto_shape')]

        # Funnel/Pyramid
        scores['funnel'] = self._score_funnel(shapes, shape_positions)
        scores['pyramid'] = self._score_pyramid(shapes, shape_positions)

        # Process (separate horizontal and vertical)
        scores['process_horizontal'] = self._score_process_horizontal(shapes, shape_positions)
        scores['process_vertical'] = self._score_process_vertical(shapes, shape_positions)

        # Timeline
        scores['timeline'] = self._score_timeline(shapes, shape_positions)

        # Circular
        scores['cycle'] = self._score_cycle(shapes, shape_positions)
        scores['venn'] = self._score_venn(shapes, shape_positions)

        # Hierarchical
        scores['hierarchy'] = self._score_hierarchy(shapes, shape_positions)

        # Matrix/Grid
        scores['matrix_2x2'] = self._score_matrix_2x2(shapes, shape_positions)
        scores['matrix_grid'] = self._score_matrix_grid(shapes, shape_positions)

        # Comparison
        scores['comparison'] = self._score_comparison(shapes, shape_positions)

        # Lists/Cards
        scores['list'] = self._score_list(shapes, shape_positions)
        scores['cards'] = self._score_cards(shapes, shape_positions)

        # Stats/Charts
        scores['stats'] = self._score_stats(shapes, shape_positions)
        scores['chart'] = self._score_chart(shapes, shape_positions)

        # Content/Media
        scores['content'] = self._score_content(shapes, shape_positions)
        scores['media'] = self._score_media(shapes, shape_positions)

        # Default fallback
        scores['generic'] = 0.2

        # Get highest scoring type
        best_type = max(scores, key=scores.get)
        confidence = scores[best_type]

        return best_type, confidence

    def _score_funnel(self, shapes, positions) -> float:
        """Score likelihood of funnel template."""
        if len(positions) < 3:
            return 0.0

        # Sort by y position (top to bottom)
        sorted_pos = sorted(positions, key=lambda p: p[1])

        # Check if widths decrease going down
        widths = [p[2] for p in sorted_pos]
        decreasing = all(widths[i] >= widths[i+1] for i in range(len(widths)-1))

        # Check for trapezoid/freeform shapes
        freeform_count = sum(1 for s in shapes if s.shape_type == 'freeform')

        score = 0.0
        if decreasing and len(widths) >= 3:
            score += 0.5
        if freeform_count >= 3:
            score += 0.3

        # Check for "funnel" in any text
        for s in shapes:
            if 'funnel' in s.text.lower():
                score += 0.2
                break

        return min(score, 1.0)

    def _score_pyramid(self, shapes, positions) -> float:
        """Score likelihood of pyramid template."""
        if len(positions) < 3:
            return 0.0

        sorted_pos = sorted(positions, key=lambda p: p[1])
        widths = [p[2] for p in sorted_pos]

        # Check if widths increase going down (inverted funnel)
        increasing = all(widths[i] <= widths[i+1] for i in range(len(widths)-1))

        score = 0.0
        if increasing and len(widths) >= 3:
            score += 0.5

        for s in shapes:
            if 'pyramid' in s.text.lower():
                score += 0.3
                break

        return min(score, 1.0)

    def _score_process_horizontal(self, shapes, positions) -> float:
        """Score likelihood of horizontal process/flow template."""
        if len(positions) < 3:
            return 0.0

        # Check for horizontal arrangement
        y_positions = [p[1] for p in positions]
        y_variance = max(y_positions) - min(y_positions) if y_positions else 0

        x_positions = [p[0] for p in positions]
        x_range = max(x_positions) - min(x_positions) if x_positions else 0

        score = 0.0
        # Horizontal layout (small y variance, large x range)
        if y_variance < 2.0 and x_range > 4.0:
            score += 0.5

        # Check for arrow shapes or connectors
        for s in shapes:
            if 'arrow' in s.auto_shape_type.lower():
                score += 0.2
                break

        for s in shapes:
            if any(word in s.text.lower() for word in ['step', 'process', 'flow', 'stage']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_process_vertical(self, shapes, positions) -> float:
        """Score likelihood of vertical process/flow template."""
        if len(positions) < 3:
            return 0.0

        # Check for vertical arrangement with connectors
        x_positions = [p[0] for p in positions]
        x_variance = max(x_positions) - min(x_positions) if x_positions else 0

        y_positions = [p[1] for p in positions]
        y_range = max(y_positions) - min(y_positions) if y_positions else 0

        score = 0.0
        # Vertical layout (small x variance, large y range)
        if x_variance < 2.0 and y_range > 3.0:
            score += 0.4

        # Check for arrow shapes or connectors
        arrow_count = sum(1 for s in shapes if 'arrow' in s.auto_shape_type.lower())
        if arrow_count >= 2:
            score += 0.3

        for s in shapes:
            if any(word in s.text.lower() for word in ['step', 'process', 'flow']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_timeline(self, shapes, positions) -> float:
        """Score likelihood of timeline template."""
        score = 0.0

        # Check for year/date patterns in text
        year_pattern = re.compile(r'\b(19|20)\d{2}\b')
        date_count = sum(1 for s in shapes if year_pattern.search(s.text))

        if date_count >= 3:
            score += 0.5

        for s in shapes:
            if any(word in s.text.lower() for word in ['timeline', 'history', 'milestone']):
                score += 0.3
                break

        return min(score, 1.0)

    def _score_list(self, shapes, positions) -> float:
        """Score likelihood of list/bullet template."""
        if len(positions) < 3:
            return 0.0

        # Check for vertical stack with similar widths
        sorted_pos = sorted(positions, key=lambda p: p[1])
        widths = [p[2] for p in sorted_pos]

        # Similar widths
        width_variance = max(widths) - min(widths) if widths else 0

        score = 0.0
        if width_variance < 0.5:  # Widths are similar
            score += 0.4

        # Evenly spaced vertically
        y_positions = [p[1] for p in sorted_pos]
        if len(y_positions) >= 3:
            spacings = [y_positions[i+1] - y_positions[i] for i in range(len(y_positions)-1)]
            spacing_variance = max(spacings) - min(spacings) if spacings else 0
            if spacing_variance < 0.3:
                score += 0.3

        return min(score, 1.0)

    def _score_cycle(self, shapes, positions) -> float:
        """Score likelihood of cycle/circular arrangement template."""
        if len(positions) < 3:
            return 0.0

        import math
        score = 0.0

        # Calculate centroid of all shapes
        if not positions:
            return 0.0

        center_x = sum(p[0] + p[2]/2 for p in positions) / len(positions)
        center_y = sum(p[1] + p[3]/2 for p in positions) / len(positions)

        # Check if shapes are roughly equidistant from center
        distances = []
        for p in positions:
            shape_center_x = p[0] + p[2]/2
            shape_center_y = p[1] + p[3]/2
            dist = math.sqrt((shape_center_x - center_x)**2 + (shape_center_y - center_y)**2)
            distances.append(dist)

        if distances:
            avg_dist = sum(distances) / len(distances)
            variance = sum((d - avg_dist)**2 for d in distances) / len(distances)

            # Low variance means circular arrangement
            if variance < 1.0 and avg_dist > 1.0:
                score += 0.5

        # Check for arrow connectors suggesting circular flow
        arrow_count = sum(1 for s in shapes if 'arrow' in s.auto_shape_type.lower())
        if arrow_count >= 2:
            score += 0.2

        # Check for cycle-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['cycle', 'circular', 'loop', 'continuous', 'repeat']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_venn(self, shapes, positions) -> float:
        """Score likelihood of Venn diagram template."""
        score = 0.0

        # Count oval/circle shapes
        oval_count = sum(1 for s in shapes if 'oval' in s.auto_shape_type.lower() or 'ellipse' in s.auto_shape_type.lower())

        if oval_count >= 2:
            score += 0.4

        # Check for overlapping circular shapes
        for i, p1 in enumerate(positions):
            for j, p2 in enumerate(positions):
                if i >= j:
                    continue
                # Check if shapes overlap
                if (p1[0] < p2[0] + p2[2] and p1[0] + p1[2] > p2[0] and
                    p1[1] < p2[1] + p2[3] and p1[1] + p1[3] > p2[1]):
                    score += 0.3
                    break

        # Check for venn-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['venn', 'overlap', 'intersection', 'union']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_hierarchy(self, shapes, positions) -> float:
        """Score likelihood of hierarchy/tree/org chart template."""
        if len(positions) < 3:
            return 0.0

        score = 0.0

        # Sort by y position to identify levels
        sorted_by_y = sorted(positions, key=lambda p: p[1])

        # Group into levels (shapes at similar y positions)
        levels = []
        current_level = [sorted_by_y[0]]

        for p in sorted_by_y[1:]:
            if abs(p[1] - current_level[0][1]) < 0.8:
                current_level.append(p)
            else:
                levels.append(current_level)
                current_level = [p]
        levels.append(current_level)

        # Hierarchy typically has 1 at top, more at each level
        if len(levels) >= 2:
            expanding = all(len(levels[i]) <= len(levels[i+1]) for i in range(len(levels)-1))
            if expanding and len(levels[0]) <= 2:
                score += 0.4

        # Check for connector lines
        connector_count = sum(1 for s in shapes if 'connector' in s.auto_shape_type.lower() or 'line' in s.shape_type.lower())
        if connector_count >= 2:
            score += 0.2

        # Check for hierarchy-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['hierarchy', 'org', 'organization', 'structure', 'tree', 'level']):
                score += 0.3
                break

        return min(score, 1.0)

    def _score_matrix_2x2(self, shapes, positions) -> float:
        """Score likelihood of 2x2 matrix template (SWOT, quadrant, etc.)."""
        if len(positions) < 4:
            return 0.0

        score = 0.0

        # Group shapes by x positions (columns)
        x_groups = {}
        for p in positions:
            found_group = False
            for key in x_groups:
                if abs(p[0] - key) < 1.0:
                    x_groups[key].append(p)
                    found_group = True
                    break
            if not found_group:
                x_groups[p[0]] = [p]

        # Group shapes by y positions (rows)
        y_groups = {}
        for p in positions:
            found_group = False
            for key in y_groups:
                if abs(p[1] - key) < 1.0:
                    y_groups[key].append(p)
                    found_group = True
                    break
            if not found_group:
                y_groups[p[1]] = [p]

        cols = len(x_groups)
        rows = len(y_groups)

        # 2x2 matrix
        if cols == 2 and rows == 2:
            score += 0.5

        # Check for matrix-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['swot', 'strength', 'weakness', 'opportunity', 'threat',
                                                        'quadrant', 'bcg', 'ansoff', 'priority', 'risk']):
                score += 0.3
                break

        return min(score, 1.0)

    def _score_matrix_grid(self, shapes, positions) -> float:
        """Score likelihood of general grid/table template (NxM where N,M > 2)."""
        if len(positions) < 6:
            return 0.0

        score = 0.0

        # Group by rows and columns
        x_groups = {}
        for p in positions:
            found_group = False
            for key in x_groups:
                if abs(p[0] - key) < 0.8:
                    x_groups[key].append(p)
                    found_group = True
                    break
            if not found_group:
                x_groups[p[0]] = [p]

        y_groups = {}
        for p in positions:
            found_group = False
            for key in y_groups:
                if abs(p[1] - key) < 0.8:
                    y_groups[key].append(p)
                    found_group = True
                    break
            if not found_group:
                y_groups[p[1]] = [p]

        cols = len(x_groups)
        rows = len(y_groups)

        if rows >= 2 and cols >= 2 and (rows > 2 or cols > 2):
            # Check if grid is regular (equal items per row/col)
            col_sizes = [len(v) for v in x_groups.values()]
            row_sizes = [len(v) for v in y_groups.values()]

            col_variance = max(col_sizes) - min(col_sizes)
            row_variance = max(row_sizes) - min(row_sizes)

            if col_variance <= 1 and row_variance <= 1:
                score += 0.5
            elif col_variance <= 2 and row_variance <= 2:
                score += 0.3

        # Check for table/grid text
        for s in shapes:
            if any(word in s.text.lower() for word in ['table', 'grid', 'matrix', 'pricing', 'feature', 'comparison']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_comparison(self, shapes, positions) -> float:
        """Score likelihood of comparison/side-by-side template."""
        if len(positions) < 4:
            return 0.0

        score = 0.0

        # Calculate midpoint
        x_positions = sorted([p[0] for p in positions])
        if not x_positions:
            return 0.0

        midpoint = (max(x_positions) + min(x_positions)) / 2

        # Check for two distinct column groups
        left_group = [p for p in positions if p[0] + p[2]/2 < midpoint - 0.5]
        right_group = [p for p in positions if p[0] + p[2]/2 > midpoint + 0.5]

        # Should have roughly equal shapes on each side
        if len(left_group) >= 2 and len(right_group) >= 2:
            balance = min(len(left_group), len(right_group)) / max(len(left_group), len(right_group))
            score += 0.4 * balance

        # Check for vs, compare, or comparison text
        for s in shapes:
            if any(word in s.text.lower() for word in ['vs', 'versus', 'compare', 'comparison', 'against', 'pro', 'con', 'before', 'after']):
                score += 0.3
                break

        # Check for vertical divider (narrow tall shape in center)
        for p in positions:
            x, y, w, h = p
            if midpoint - 1 < x + w/2 < midpoint + 1 and h > 3 and w < 0.5:
                score += 0.2
                break

        return min(score, 1.0)

    def _score_cards(self, shapes, positions) -> float:
        """Score likelihood of card/grid layout template."""
        if len(positions) < 3:
            return 0.0

        score = 0.0

        # Check for horizontal arrangement of similar-sized shapes
        y_positions = [p[1] for p in positions]
        y_variance = max(y_positions) - min(y_positions) if y_positions else 0

        # Similar y positions (horizontal row)
        if y_variance < 1.5:
            score += 0.3

        # Similar sizes
        widths = [p[2] for p in positions]
        heights = [p[3] for p in positions]

        width_variance = (max(widths) - min(widths)) / max(widths) if max(widths) > 0 else 0
        height_variance = (max(heights) - min(heights)) / max(heights) if max(heights) > 0 else 0

        if width_variance < 0.2 and height_variance < 0.2:
            score += 0.4

        # Check for icon shapes
        icon_count = sum(1 for s in shapes if s.shape_type == 'auto_shape' and s.w < 1.0 and s.h < 1.0)
        if icon_count >= 3:
            score += 0.2

        return min(score, 1.0)

    def _score_stats(self, shapes, positions) -> float:
        """Score likelihood of stats/KPI template."""
        score = 0.0

        # Check for large numbers in text
        number_pattern = re.compile(r'\b\d{1,3}(?:,\d{3})*(?:\.\d+)?[%$KMB]?\b|\b\d+\s*%\b')
        number_count = sum(1 for s in shapes if number_pattern.search(s.text))

        if number_count >= 2:
            score += 0.4

        # Check for large font text boxes (stats usually have big numbers)
        large_text_count = sum(1 for s in shapes if s.shape_type == 'text_box' and s.font_size and s.font_size > 24)
        if large_text_count >= 2:
            score += 0.3

        # Check for stats-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['kpi', 'metric', 'stat', 'increase', 'decrease', 'growth', 'revenue', 'users']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_chart(self, shapes, positions) -> float:
        """Score likelihood of chart template."""
        score = 0.0

        # Charts often have many shapes in specific patterns
        if len(positions) >= 5:
            score += 0.2

        # Check for chart-related shapes
        chart_shapes = sum(1 for s in shapes if any(word in s.auto_shape_type.lower()
                                                     for word in ['bar', 'pie', 'chart', 'graph', 'wedge', 'arc']))
        if chart_shapes >= 2:
            score += 0.4

        # Check for axis-like shapes (long thin rectangles)
        axis_count = sum(1 for p in positions if (p[2] > 4 and p[3] < 0.2) or (p[3] > 4 and p[2] < 0.2))
        if axis_count >= 1:
            score += 0.2

        # Check for chart-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['chart', 'graph', 'data', 'axis', 'legend', '%']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_content(self, shapes, positions) -> float:
        """Score likelihood of content/text-heavy template."""
        score = 0.0

        # High ratio of text boxes to other shapes
        text_count = sum(1 for s in shapes if s.shape_type == 'text_box')
        other_count = sum(1 for s in shapes if s.shape_type != 'text_box')

        if text_count > 0 and other_count == 0:
            score += 0.5
        elif text_count > other_count * 2:
            score += 0.3

        # Check for title/heading patterns (large text at top)
        for s in shapes:
            if s.shape_type == 'text_box' and s.y < 2.0 and s.font_size and s.font_size > 20:
                score += 0.2
                break

        # Check for content-related keywords
        for s in shapes:
            if any(word in s.text.lower() for word in ['title', 'thank', 'contact', 'quote', 'section', 'agenda']):
                score += 0.2
                break

        return min(score, 1.0)

    def _score_media(self, shapes, positions) -> float:
        """Score likelihood of media/image-focused template."""
        score = 0.0

        # Check for picture/image shapes
        image_count = sum(1 for s in shapes if s.shape_type == 'picture')
        if image_count >= 1:
            score += 0.4

        # Check for large shapes that could be image placeholders
        large_shapes = sum(1 for p in positions if p[2] > 5 and p[3] > 3)
        if large_shapes >= 1:
            score += 0.2

        # Check for annotation-like shapes (small shapes near large ones)
        if len(positions) >= 2:
            sizes = [p[2] * p[3] for p in positions]
            max_size = max(sizes)
            small_shapes = sum(1 for s in sizes if s < max_size * 0.1)
            if small_shapes >= 2:
                score += 0.2

        # Check for media-related text
        for s in shapes:
            if any(word in s.text.lower() for word in ['image', 'photo', 'screenshot', 'mockup', 'device', 'diagram']):
                score += 0.2
                break

        return min(score, 1.0)


# ═══════════════════════════════════════════════════════════════════════════════
# Group Shape Flattening
# ═══════════════════════════════════════════════════════════════════════════════

def flatten_group_shapes(shapes: List[ExtractedShapeExtended], depth: int = 0) -> List[ExtractedShapeExtended]:
    """
    Recursively flatten group shapes to extract all nested children.

    Groups in PowerPoint can contain freeforms, auto shapes, text boxes, and other groups.
    This function unpacks all nested shapes so they can be processed by component identification.

    Note: Child shapes extracted by enhanced_extraction already have absolute coordinates
    (group position has been added during extraction), so we don't need to adjust positions.

    Args:
        shapes: List of ExtractedShapeExtended objects (may include groups)
        depth: Current recursion depth (for logging)

    Returns:
        Flattened list with all shapes including those extracted from groups
    """
    flattened = []
    groups_found = 0
    children_extracted = 0

    for shape in shapes:
        if shape.shape_type == 'group' and hasattr(shape, 'children') and shape.children:
            groups_found += 1
            # Recursively flatten children of this group
            # Children already have absolute coordinates from extraction
            group_children = flatten_group_shapes(shape.children, depth + 1)
            children_extracted += len(group_children)

            # Mark children with group_id AND parent group's bounds
            # The parent bounds are critical for correct positioning
            group_bounds = {
                'x': shape.x,
                'y': shape.y,
                'w': shape.w,
                'h': shape.h,
            }
            for child in group_children:
                if not hasattr(child, 'group_id') or not child.group_id:
                    child.group_id = f"group_{id(shape)}"
                # Store parent group's bounds for position correction
                child.parent_group_bounds = group_bounds

            flattened.extend(group_children)

            # Also keep the group itself (might contain useful text)
            if shape.text or (hasattr(shape, 'has_text_frame') and shape.has_text_frame):
                flattened.append(shape)
        else:
            flattened.append(shape)

    if depth == 0 and groups_found > 0:
        print(f"        [GroupFlattener] Unpacked {groups_found} groups, extracted {children_extracted} child shapes")

    return flattened


# ═══════════════════════════════════════════════════════════════════════════════
# Component Identifier
# ═══════════════════════════════════════════════════════════════════════════════

class ComponentIdentifier:
    """Identifies the role of each shape in the template."""

    def identify(
        self,
        shapes: List[ExtractedShapeExtended],
        template_type: str
    ) -> List[DetectedComponent]:
        """Identify components and their roles."""
        components = []

        # Flatten group shapes to extract nested children
        flattened_shapes = flatten_group_shapes(shapes)

        # Separate shapes by type (from flattened list)
        # Include groups with custom geometry (path_data) as freeforms since they behave like freeforms
        freeforms = [s for s in flattened_shapes
                     if s.shape_type == 'freeform' or
                        (s.shape_type == 'group' and hasattr(s, 'path_data') and s.path_data)]
        text_boxes = [s for s in flattened_shapes if s.shape_type == 'text_box']
        auto_shapes = [s for s in flattened_shapes if s.shape_type == 'auto_shape']
        pictures = [s for s in flattened_shapes if s.shape_type == 'picture']

        # Route to appropriate identifier based on template type
        if template_type in ('funnel', 'pyramid'):
            components = self._identify_funnel_components(shapes, freeforms, text_boxes, auto_shapes)

        elif template_type in ('process_horizontal', 'process_vertical'):
            components = self._identify_process_components(shapes, text_boxes, auto_shapes,
                                                           'horizontal' if 'horizontal' in template_type else 'vertical')

        elif template_type == 'timeline':
            components = self._identify_timeline_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'cycle':
            components = self._identify_cycle_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'venn':
            components = self._identify_venn_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'hierarchy':
            components = self._identify_hierarchy_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'matrix_2x2':
            components = self._identify_matrix_2x2_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'matrix_grid':
            components = self._identify_matrix_grid_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'comparison':
            components = self._identify_comparison_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'list':
            components = self._identify_list_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'cards':
            components = self._identify_cards_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'stats':
            components = self._identify_stats_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'chart':
            components = self._identify_chart_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'content':
            components = self._identify_content_components(shapes, text_boxes, auto_shapes)

        elif template_type == 'media':
            components = self._identify_media_components(shapes, text_boxes, auto_shapes, pictures)

        else:
            # Generic identification
            for s in shapes:
                comp = DetectedComponent(
                    role='unknown',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    text=s.text,
                    fill_color=s.fill_color,
                    geometry_hash=s.geometry_hash,
                    points=s.path_points,
                )
                components.append(comp)

        return components

    def _identify_funnel_components(self, shapes, freeforms, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify funnel/pyramid components."""
        components = []

        # Look for funnel stages in both freeforms AND auto_shapes
        # (hollow funnels often use auto_shapes like TRAPEZOID)
        stage_shapes = self._identify_funnel_stages(freeforms, auto_shapes)
        components.extend(stage_shapes)

        stage_labels = self._match_labels_to_stages(text_boxes, stage_shapes)
        components.extend(stage_labels)

        title = self._identify_title(text_boxes, stage_labels)
        if title:
            components.append(title)

        # Only pass auto_shapes that weren't identified as stages to icon detection
        stage_positions = {(c.position, c.size) for c in stage_shapes}
        remaining_auto_shapes = [s for s in auto_shapes
                                  if ((s.x, s.y), (s.w, s.h)) not in stage_positions]
        icons = self._identify_icons(remaining_auto_shapes, stage_shapes)
        components.extend(icons)

        # Identify connector groups with transparency (decorative lines on sides)
        connectors = self._identify_connector_groups(shapes, stage_shapes)
        components.extend(connectors)

        return components

    def _identify_process_components(self, shapes, text_boxes, auto_shapes, orientation='horizontal') -> List[DetectedComponent]:
        """Identify process flow components (steps, connectors, labels)."""
        components = []

        # Find step shapes (rectangles, rounded rectangles, chevrons)
        step_shapes = []
        connectors = []

        for s in auto_shapes:
            auto_type = s.auto_shape_type.lower()
            if any(word in auto_type for word in ['arrow', 'chevron', 'connector', 'line']):
                connectors.append(s)
            elif s.w > 0.5 and s.h > 0.3:  # Reasonable size for a step
                step_shapes.append(s)

        # Sort by position based on orientation
        if orientation == 'horizontal':
            step_shapes.sort(key=lambda s: s.x)
        else:
            step_shapes.sort(key=lambda s: s.y)

        # Create step components
        for i, s in enumerate(step_shapes):
            comp = DetectedComponent(
                role='step_shape',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
                geometry_hash=s.geometry_hash,
            )
            components.append(comp)

        # Create connector components
        for s in connectors:
            comp = DetectedComponent(
                role='connector',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                geometry_hash=s.geometry_hash,
            )
            components.append(comp)

        # Match labels to steps
        step_components = [c for c in components if c.role == 'step_shape']
        labels = self._match_labels_to_stages(text_boxes, step_components)
        for label in labels:
            label.role = 'step_label'
        components.extend(labels)

        # Identify title
        title = self._identify_title(text_boxes, labels)
        if title:
            components.append(title)

        return components

    def _identify_timeline_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify timeline components (axis, milestones, date markers, labels)."""
        import re
        components = []

        # Find the main axis (long horizontal or vertical shape)
        axis = None
        for s in auto_shapes:
            if (s.w > 5 and s.h < 0.5) or (s.h > 5 and s.w < 0.5):
                axis = DetectedComponent(
                    role='axis',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    fill_color=s.fill_color,
                )
                components.append(axis)
                break

        # Find milestone markers (shapes along the axis)
        milestones = []
        for s in auto_shapes:
            if s == axis:
                continue
            if s.w < 2 and s.h < 2:  # Small shapes are likely milestones
                milestones.append(s)

        # Sort by x position (horizontal timeline)
        milestones.sort(key=lambda s: s.x)

        for i, s in enumerate(milestones):
            comp = DetectedComponent(
                role='milestone',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Find date markers (text with year patterns)
        year_pattern = re.compile(r'\b(19|20)\d{2}\b')
        for s in text_boxes:
            if year_pattern.search(s.text):
                comp = DetectedComponent(
                    role='date_marker',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    text=s.text,
                )
                components.append(comp)
            else:
                comp = DetectedComponent(
                    role='event_label',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    text=s.text,
                )
                components.append(comp)

        return components

    def _identify_cycle_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify cycle diagram components (center, nodes, arrows, labels)."""
        import math
        components = []

        if not auto_shapes:
            return components

        # Calculate centroid
        center_x = sum(s.x + s.w/2 for s in auto_shapes) / len(auto_shapes)
        center_y = sum(s.y + s.h/2 for s in auto_shapes) / len(auto_shapes)

        # Find center point (shape closest to centroid)
        center_shape = None
        min_dist = float('inf')

        for s in auto_shapes:
            dist = math.sqrt((s.x + s.w/2 - center_x)**2 + (s.y + s.h/2 - center_y)**2)
            if dist < min_dist and dist < 1.0:  # Must be close to center
                min_dist = dist
                center_shape = s

        if center_shape:
            comp = DetectedComponent(
                role='center_point',
                shape_type=center_shape.shape_type,
                position=(center_shape.x, center_shape.y),
                size=(center_shape.w, center_shape.h),
                fill_color=center_shape.fill_color,
            )
            components.append(comp)

        # Find cycle nodes (shapes arranged around center)
        cycle_nodes = []
        arrows = []

        for s in auto_shapes:
            if s == center_shape:
                continue
            if 'arrow' in s.auto_shape_type.lower():
                arrows.append(s)
            else:
                cycle_nodes.append(s)

        # Sort nodes by angle from center
        def get_angle(s):
            dx = s.x + s.w/2 - center_x
            dy = s.y + s.h/2 - center_y
            return math.atan2(dy, dx)

        cycle_nodes.sort(key=get_angle)

        for i, s in enumerate(cycle_nodes):
            comp = DetectedComponent(
                role='cycle_node',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        for s in arrows:
            comp = DetectedComponent(
                role='cycle_arrow',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
            )
            components.append(comp)

        # Match labels to nodes
        node_components = [c for c in components if c.role == 'cycle_node']
        labels = self._match_labels_to_stages(text_boxes, node_components)
        for label in labels:
            label.role = 'node_label'
        components.extend(labels)

        return components

    def _identify_venn_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify Venn diagram components (circles, overlap region, labels)."""
        components = []

        # Find circle/oval shapes
        circles = []
        for s in auto_shapes:
            auto_type = s.auto_shape_type.lower()
            if 'oval' in auto_type or 'ellipse' in auto_type or 'circle' in auto_type:
                circles.append(s)

        # Sort by x position (left to right)
        circles.sort(key=lambda s: s.x)

        for i, s in enumerate(circles):
            comp = DetectedComponent(
                role='circle_shape',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Check for overlap region
        if len(circles) >= 2:
            # Calculate overlap center
            c1, c2 = circles[0], circles[1]
            overlap_x = (c1.x + c1.w + c2.x) / 2
            overlap_y = (c1.y + c2.y) / 2

            comp = DetectedComponent(
                role='overlap_region',
                shape_type='calculated',
                position=(overlap_x, overlap_y),
                size=(0.5, 0.5),  # Placeholder size
            )
            components.append(comp)

        # Match labels to circles
        circle_components = [c for c in components if c.role == 'circle_shape']
        labels = self._match_labels_to_stages(text_boxes, circle_components)
        for label in labels:
            label.role = 'circle_label'
        components.extend(labels)

        return components

    def _identify_hierarchy_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify hierarchy/org chart components (nodes, connectors, labels)."""
        components = []

        # Find node shapes (rectangles)
        nodes = []
        connectors = []

        for s in auto_shapes:
            auto_type = s.auto_shape_type.lower()
            if 'line' in auto_type or 'connector' in auto_type:
                connectors.append(s)
            else:
                nodes.append(s)

        # Group nodes by y position (levels)
        nodes.sort(key=lambda s: s.y)
        levels = []
        current_level = []
        prev_y = None

        for s in nodes:
            if prev_y is None or abs(s.y - prev_y) < 0.8:
                current_level.append(s)
            else:
                if current_level:
                    levels.append(current_level)
                current_level = [s]
            prev_y = s.y

        if current_level:
            levels.append(current_level)

        # Create node components with level info
        node_idx = 0
        for level_idx, level in enumerate(levels):
            level.sort(key=lambda s: s.x)  # Sort by x within level
            for s in level:
                comp = DetectedComponent(
                    role='node',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    fill_color=s.fill_color,
                    stage_index=node_idx,
                )
                components.append(comp)
                node_idx += 1

        # Add connectors
        for s in connectors:
            comp = DetectedComponent(
                role='connector',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
            )
            components.append(comp)

        # Match labels to nodes
        node_components = [c for c in components if c.role == 'node']
        labels = self._match_labels_to_stages(text_boxes, node_components)
        for label in labels:
            label.role = 'node_label'
        components.extend(labels)

        return components

    def _identify_matrix_2x2_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify 2x2 matrix components (quadrants, axis labels)."""
        components = []

        # Find the 4 quadrant cells
        cells = []
        for s in auto_shapes:
            if s.w > 1.5 and s.h > 1.5:  # Large enough to be a cell
                cells.append(s)

        if len(cells) >= 4:
            # Sort into quadrants
            cells.sort(key=lambda s: (s.y, s.x))

            roles = ['cell_tl', 'cell_tr', 'cell_bl', 'cell_br']
            for i, s in enumerate(cells[:4]):
                comp = DetectedComponent(
                    role=roles[i],
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    fill_color=s.fill_color,
                    stage_index=i,
                )
                components.append(comp)

        # Find axis labels (text near edges)
        for tb in text_boxes:
            role = 'axis_label'
            if any(word in tb.text.lower() for word in ['strength', 'weakness', 'opportunity', 'threat']):
                role = 'swot_label'
            comp = DetectedComponent(
                role=role,
                shape_type=tb.shape_type,
                position=(tb.x, tb.y),
                size=(tb.w, tb.h),
                text=tb.text,
            )
            components.append(comp)

        return components

    def _identify_matrix_grid_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify grid/table components (cells, headers)."""
        components = []

        # Find cells (regular rectangular shapes)
        cells = []
        for s in auto_shapes:
            if s.w > 0.5 and s.h > 0.3:
                cells.append(s)

        # Group by rows
        cells.sort(key=lambda s: (round(s.y, 1), s.x))

        for i, s in enumerate(cells):
            comp = DetectedComponent(
                role='cell',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Find headers (text at top or left)
        for tb in text_boxes:
            role = 'cell_text'
            if tb.y < 2.0 or tb.x < 1.0:
                role = 'header'
            comp = DetectedComponent(
                role=role,
                shape_type=tb.shape_type,
                position=(tb.x, tb.y),
                size=(tb.w, tb.h),
                text=tb.text,
            )
            components.append(comp)

        return components

    def _identify_comparison_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify comparison components (left column, right column, divider, headers)."""
        components = []

        # Find midpoint
        if not auto_shapes:
            return components

        x_positions = [s.x for s in auto_shapes]
        midpoint = (max(x_positions) + min(x_positions)) / 2

        left_shapes = []
        right_shapes = []
        divider = None

        for s in auto_shapes:
            center_x = s.x + s.w/2
            # Check for vertical divider
            if s.h > 3 and s.w < 0.5 and abs(center_x - midpoint) < 1:
                divider = s
            elif center_x < midpoint:
                left_shapes.append(s)
            else:
                right_shapes.append(s)

        # Add left column items
        left_shapes.sort(key=lambda s: s.y)
        for i, s in enumerate(left_shapes):
            comp = DetectedComponent(
                role='left_column',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Add right column items
        right_shapes.sort(key=lambda s: s.y)
        for i, s in enumerate(right_shapes):
            comp = DetectedComponent(
                role='right_column',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Add divider
        if divider:
            comp = DetectedComponent(
                role='divider',
                shape_type=divider.shape_type,
                position=(divider.x, divider.y),
                size=(divider.w, divider.h),
            )
            components.append(comp)

        # Add headers from text
        for tb in text_boxes:
            role = 'item_label'
            center_x = tb.x + tb.w/2
            if tb.y < 2.0:
                role = 'header'
            elif center_x < midpoint:
                role = 'left_label'
            else:
                role = 'right_label'

            comp = DetectedComponent(
                role=role,
                shape_type=tb.shape_type,
                position=(tb.x, tb.y),
                size=(tb.w, tb.h),
                text=tb.text,
            )
            components.append(comp)

        return components

    def _identify_list_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify list components (list items, bullets, numbers)."""
        components = []

        # Find bullet/icon shapes (small shapes to the left)
        bullets = []
        for s in auto_shapes:
            if s.w < 0.5 and s.h < 0.5:
                bullets.append(s)

        bullets.sort(key=lambda s: s.y)
        for i, s in enumerate(bullets):
            comp = DetectedComponent(
                role='bullet_icon',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Sort text boxes by y position
        sorted_texts = sorted(text_boxes, key=lambda s: s.y)

        for i, s in enumerate(sorted_texts):
            comp = DetectedComponent(
                role='list_item',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
                stage_index=i,
            )
            components.append(comp)

        return components

    def _identify_cards_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify card/grid components (cards, icons, labels)."""
        components = []

        # Find card shapes (larger rectangles)
        cards = []
        icons = []

        for s in auto_shapes:
            if s.w > 1.5 and s.h > 1.0:
                cards.append(s)
            elif s.w < 1.0 and s.h < 1.0:
                icons.append(s)

        # Sort cards by x position (horizontal row)
        cards.sort(key=lambda s: (s.y, s.x))

        for i, s in enumerate(cards):
            comp = DetectedComponent(
                role='card',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Add icons
        for i, s in enumerate(icons):
            comp = DetectedComponent(
                role='card_icon',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
            )
            components.append(comp)

        # Match labels to cards
        card_components = [c for c in components if c.role == 'card']
        labels = self._match_labels_to_stages(text_boxes, card_components)
        for label in labels:
            label.role = 'card_label'
        components.extend(labels)

        return components

    def _identify_stats_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify stats/KPI components (numbers, labels, icons, trends)."""
        import re
        components = []

        number_pattern = re.compile(r'\b\d{1,3}(?:,\d{3})*(?:\.\d+)?[%$KMB]?\b|\b\d+\s*%\b')

        stat_numbers = []
        stat_labels = []

        for s in text_boxes:
            if number_pattern.search(s.text) and s.font_size and s.font_size > 18:
                stat_numbers.append(s)
            else:
                stat_labels.append(s)

        # Sort by x position
        stat_numbers.sort(key=lambda s: s.x)

        for i, s in enumerate(stat_numbers):
            comp = DetectedComponent(
                role='stat_number',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
                stage_index=i,
            )
            components.append(comp)

        # Match labels to stat numbers
        for s in stat_labels:
            comp = DetectedComponent(
                role='stat_label',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
            )
            components.append(comp)

        # Add icons (trend indicators)
        for s in auto_shapes:
            auto_type = s.auto_shape_type.lower()
            role = 'stat_icon'
            if 'arrow' in auto_type:
                role = 'trend_indicator'

            comp = DetectedComponent(
                role=role,
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
            )
            components.append(comp)

        return components

    def _identify_chart_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify chart components (chart elements, axes, legend, labels)."""
        components = []

        chart_elements = []
        axes = []

        for s in auto_shapes:
            # Long thin shapes are likely axes
            if (s.w > 4 and s.h < 0.2) or (s.h > 4 and s.w < 0.2):
                axes.append(s)
            else:
                chart_elements.append(s)

        # Add chart elements (bars, pie slices, etc.)
        for i, s in enumerate(chart_elements):
            comp = DetectedComponent(
                role='chart_element',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
                stage_index=i,
            )
            components.append(comp)

        # Add axes
        for s in axes:
            comp = DetectedComponent(
                role='axis',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
            )
            components.append(comp)

        # Labels
        for s in text_boxes:
            role = 'data_label'
            if s.x > 10 or s.y > 6:  # Likely legend
                role = 'legend'
            comp = DetectedComponent(
                role=role,
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
            )
            components.append(comp)

        return components

    def _identify_content_components(self, shapes, text_boxes, auto_shapes) -> List[DetectedComponent]:
        """Identify content slide components (title, subtitle, body text, CTA)."""
        components = []

        # Sort by y position and font size
        sorted_texts = sorted(text_boxes, key=lambda s: (s.y, -(s.font_size or 0)))

        for s in sorted_texts:
            role = 'body_text'

            # Title is usually at top with large font
            if s.y < 2.5 and s.font_size and s.font_size > 20:
                role = 'title'
            elif s.y < 3.5 and s.font_size and s.font_size > 14:
                role = 'subtitle'
            elif any(word in s.text.lower() for word in ['click', 'learn', 'contact', 'visit', 'start']):
                role = 'cta_button'

            comp = DetectedComponent(
                role=role,
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
            )
            components.append(comp)

        # Add decorative shapes
        for s in auto_shapes:
            comp = DetectedComponent(
                role='decoration',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                fill_color=s.fill_color,
            )
            components.append(comp)

        return components

    def _identify_media_components(self, shapes, text_boxes, auto_shapes, pictures) -> List[DetectedComponent]:
        """Identify media-focused components (images, captions, callouts)."""
        components = []

        # Add pictures as main images
        for i, s in enumerate(pictures):
            comp = DetectedComponent(
                role='main_image',
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                stage_index=i,
            )
            components.append(comp)

        # Large shapes might be image placeholders
        for s in auto_shapes:
            if s.w > 5 and s.h > 3:
                comp = DetectedComponent(
                    role='main_image',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    fill_color=s.fill_color,
                )
                components.append(comp)
            else:
                # Small shapes near large ones are callouts
                comp = DetectedComponent(
                    role='callout',
                    shape_type=s.shape_type,
                    position=(s.x, s.y),
                    size=(s.w, s.h),
                    fill_color=s.fill_color,
                )
                components.append(comp)

        # Text is captions or annotations
        for s in text_boxes:
            role = 'caption'
            if s.w < 2 and s.h < 1:
                role = 'annotation'

            comp = DetectedComponent(
                role=role,
                shape_type=s.shape_type,
                position=(s.x, s.y),
                size=(s.w, s.h),
                text=s.text,
            )
            components.append(comp)

        return components

    def _detect_shape_constraints(self, sub_shapes: List[Dict[str, Any]]) -> List[GeometryConstraint]:
        """
        Detect geometric constraints between sub-shapes in a stage.

        Analyzes position relationships to identify:
        - EDGE_TOUCH: shapes that must stay touching
        - EDGE_ALIGN: shapes that share the same edge position
        - FIXED_GAP: small intentional gaps that should not scale
        - SAME_WIDTH/SAME_HEIGHT: shapes with matching dimensions
        - CENTER_ALIGN: shapes centered on same axis

        This is critical for preserving geometry when scaling infographics.
        """
        constraints = []
        TOLERANCE = 0.05  # 0.05" tolerance for edge detection

        for i, shape_a in enumerate(sub_shapes):
            a_left = shape_a.get('offset_x', 0)
            a_right = a_left + shape_a.get('width', 0)
            a_top = shape_a.get('offset_y', 0)
            a_bottom = a_top + shape_a.get('height', 0)
            a_center_x = a_left + shape_a.get('width', 0) / 2
            a_center_y = a_top + shape_a.get('height', 0) / 2
            a_width = shape_a.get('width', 0)
            a_height = shape_a.get('height', 0)

            for j, shape_b in enumerate(sub_shapes):
                if i >= j:  # Avoid duplicates
                    continue

                b_left = shape_b.get('offset_x', 0)
                b_right = b_left + shape_b.get('width', 0)
                b_top = shape_b.get('offset_y', 0)
                b_bottom = b_top + shape_b.get('height', 0)
                b_center_x = b_left + shape_b.get('width', 0) / 2
                b_center_y = b_top + shape_b.get('height', 0) / 2
                b_width = shape_b.get('width', 0)
                b_height = shape_b.get('height', 0)

                # Check for LEFT EDGE ALIGN (same left edge)
                if abs(a_left - b_left) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.LEFT,
                        target_edge=ConstraintEdge.LEFT
                    ))

                # Check for RIGHT EDGE ALIGN (same right edge)
                if abs(a_right - b_right) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.RIGHT,
                        target_edge=ConstraintEdge.RIGHT
                    ))

                # Check for TOP EDGE ALIGN (same top edge)
                if abs(a_top - b_top) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.TOP,
                        target_edge=ConstraintEdge.TOP
                    ))

                # Check for BOTTOM EDGE ALIGN (same bottom edge)
                if abs(a_bottom - b_bottom) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.BOTTOM,
                        target_edge=ConstraintEdge.BOTTOM
                    ))

                # Check for EDGE_TOUCH (right of A touches left of B) - horizontal
                h_gap = b_left - a_right
                if abs(h_gap) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_TOUCH,
                        source_edge=ConstraintEdge.RIGHT,
                        target_edge=ConstraintEdge.LEFT
                    ))
                elif 0 < h_gap < 0.3:  # Small intentional gap (not touching but close)
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.FIXED_GAP,
                        source_edge=ConstraintEdge.RIGHT,
                        target_edge=ConstraintEdge.LEFT,
                        value=h_gap
                    ))

                # Check for EDGE_TOUCH (bottom of A touches top of B) - vertical
                v_gap = b_top - a_bottom
                if abs(v_gap) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_TOUCH,
                        source_edge=ConstraintEdge.BOTTOM,
                        target_edge=ConstraintEdge.TOP
                    ))
                elif 0 < v_gap < 0.3:  # Small intentional gap
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.FIXED_GAP,
                        source_edge=ConstraintEdge.BOTTOM,
                        target_edge=ConstraintEdge.TOP,
                        value=v_gap
                    ))

                # Check for CENTER_X ALIGN (same center X)
                if abs(a_center_x - b_center_x) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.CENTER_X,
                        target_edge=ConstraintEdge.CENTER_X
                    ))

                # Check for CENTER_Y ALIGN (same center Y)
                if abs(a_center_y - b_center_y) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.EDGE_ALIGN,
                        source_edge=ConstraintEdge.CENTER_Y,
                        target_edge=ConstraintEdge.CENTER_Y
                    ))

                # Check for SAME_WIDTH
                if abs(a_width - b_width) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.SAME_WIDTH,
                        source_edge=ConstraintEdge.LEFT,
                        target_edge=ConstraintEdge.LEFT
                    ))

                # Check for SAME_HEIGHT
                if abs(a_height - b_height) < TOLERANCE:
                    constraints.append(GeometryConstraint(
                        source_idx=i, target_idx=j,
                        constraint_type=ConstraintType.SAME_HEIGHT,
                        source_edge=ConstraintEdge.TOP,
                        target_edge=ConstraintEdge.TOP
                    ))

        if constraints:
            print(f"        [Constraints] Detected {len(constraints)} constraints: "
                  f"{sum(1 for c in constraints if c.constraint_type == ConstraintType.EDGE_ALIGN)} EDGE_ALIGN, "
                  f"{sum(1 for c in constraints if c.constraint_type == ConstraintType.EDGE_TOUCH)} EDGE_TOUCH, "
                  f"{sum(1 for c in constraints if c.constraint_type == ConstraintType.FIXED_GAP)} FIXED_GAP")

        return constraints

    def _identify_funnel_stages(self, freeforms: List[ExtractedShapeExtended],
                                 auto_shapes: List[ExtractedShapeExtended] = None) -> List[DetectedComponent]:
        """Identify stage shapes in a funnel.

        Looks for funnel bars in both freeforms (custom shapes) and auto_shapes
        (built-in shapes like TRAPEZOID, PARALLELOGRAM, CHEVRON, etc.)
        """
        # Funnel-compatible auto shape types
        FUNNEL_AUTO_SHAPES = {
            'TRAPEZOID', 'PARALLELOGRAM', 'CHEVRON', 'PENTAGON',
            'NOTCHED_RIGHT_ARROW', 'RIGHT_ARROW', 'RECTANGLE',
            'ROUNDED_RECTANGLE', 'FLOWCHART_PROCESS',
        }

        funnel_shapes = []

        # Check freeforms (custom shapes)
        for s in freeforms:
            # Skip tiny shapes (likely icons)
            if s.w < 0.5 or s.h < 0.1:
                continue

            # Funnel bars are typically wider than tall
            if s.w < s.h * 1.5:
                continue

            # Note: We don't check for "degenerate points" here because freeforms
            # from groups often have path_points in normalized (0-1) coordinates.
            # The shape's actual size (w, h) is what matters for funnel detection.

            funnel_shapes.append(s)

        # Check auto_shapes for funnel-like shapes
        if auto_shapes:
            for s in auto_shapes:
                # Skip tiny shapes
                if s.w < 0.5 or s.h < 0.1:
                    continue

                # Auto shapes must be wider than tall for funnel bars
                if s.w < s.h * 1.2:
                    continue

                # Skip full-width decorative bars (span > 90% of slide width, very flat)
                # These are typically bottom decorations, not funnel stages
                if s.w > 12.0 and s.h < 0.3:
                    continue

                # Check if it's a funnel-compatible shape type
                auto_type = getattr(s, 'auto_shape_type', '') or ''
                auto_type_upper = auto_type.upper().replace('MSO_AUTO_SHAPE_TYPE.', '')

                is_funnel_shape = any(ftype in auto_type_upper for ftype in FUNNEL_AUTO_SHAPES)

                # Also accept shapes with no/unknown type if they look like bars
                if is_funnel_shape or (s.w > 2.0 and s.w > s.h * 2):
                    funnel_shapes.append(s)

        # Sort by y position (top to bottom for vertical funnel)
        sorted_shapes = sorted(funnel_shapes, key=lambda s: s.y)

        # Deduplicate overlapping shapes - keep only one per "layer"
        # Complex templates like hollow funnels have multiple overlapping freeforms per layer
        # Strategy: Group by TOP-Y position (shapes starting at similar Y are in same layer)
        # Use width as secondary grouping since funnel layers have distinct widths

        # Cluster shapes by their (top_y, width) with tolerances
        # IMPORTANT: Preserve PPTX group membership - shapes from same group stay together
        clusters = []  # List of (representative_shape, member_shapes)
        group_to_cluster = {}  # Map group_id -> cluster index

        def shape_priority(s):
            """Score a shape for being the 'best' representative.
            Higher score = better representative.
            Prioritizes: colored > black, more segments > fewer, larger area.
            """
            score = 0
            # Prefer non-black shapes (colored fills)
            color = getattr(s, 'fill_color', '') or ''
            if color and color.upper() not in ('000000', ''):
                score += 1000  # Strong preference for colored shapes
            # Prefer shapes with more path segments (more complex/decorative)
            if hasattr(s, 'path_data') and s.path_data:
                segs = len(s.path_data.get('segments', []))
                score += segs * 10  # 10 points per segment
            # Tie-breaker: larger area
            score += s.w * s.h
            return score

        for s in sorted_shapes:
            found_cluster = False
            s_group_id = getattr(s, 'group_id', None)

            # Priority 1: Check if this shape's group_id matches an existing cluster
            # This preserves PPTX group membership across different Y positions
            if s_group_id and s_group_id in group_to_cluster:
                i = group_to_cluster[s_group_id]
                rep, members = clusters[i]
                members.append(s)
                # Update representative if this shape is better
                if s.w > rep.w or (s.w == rep.w and shape_priority(s) > shape_priority(rep)):
                    clusters[i] = (s, members)
                found_cluster = True
            elif s_group_id:
                # This shape has a group_id but it's not yet mapped - create a new cluster
                # IMPORTANT: Don't Y-cluster shapes with group_id into other groups' clusters
                # Each PPTX group should become its own cluster (stage)
                new_idx = len(clusters)
                clusters.append((s, [s]))
                group_to_cluster[s_group_id] = new_idx
                found_cluster = True
            else:
                # Priority 2: Cluster by Y position ONLY for shapes without any group_id
                # These are loose shapes not from PPTX groups
                for i, (rep, members) in enumerate(clusters):
                    # Only Y-cluster with other non-grouped shapes
                    # Skip clusters that belong to a PPTX group
                    cluster_has_group = any(getattr(m, 'group_id', None) for m in members)
                    if cluster_has_group:
                        continue

                    # Calculate the average starting Y of the cluster
                    avg_cluster_y = sum(m.y for m in members) / len(members)

                    # Check if this shape starts at a similar Y position
                    y_diff = abs(s.y - avg_cluster_y)

                    # Shapes in same layer start within 0.6 inches of each other
                    if y_diff < 0.6:
                        members.append(s)
                        # Update representative: prefer the shape with the WIDEST width
                        if s.w > rep.w or (s.w == rep.w and shape_priority(s) > shape_priority(rep)):
                            clusters[i] = (s, members)
                        found_cluster = True
                        break

            if not found_cluster:
                new_idx = len(clusters)
                clusters.append((s, [s]))

        # Sort clusters by representative y position
        clusters.sort(key=lambda c: c[0].y)

        components = []
        total_stages = len(clusters)
        for i, (rep, members) in enumerate(clusters):
            # Determine position type for position-dependent geometry
            if i == 0:
                position_type = "first"
            elif i == total_stages - 1:
                position_type = "last"
            else:
                position_type = "middle"

            # Build builder_config from representative shape's visual effects
            builder_config = {}

            # Fill colors and gradients
            if hasattr(rep, 'fill_color') and rep.fill_color:
                builder_config['fill_color'] = rep.fill_color
            if hasattr(rep, 'fill_gradient') and rep.fill_gradient:
                builder_config['fill_gradient'] = rep.fill_gradient

            # Gradient info (detailed)
            if hasattr(rep, 'gradient_info') and rep.gradient_info:
                builder_config['gradient'] = rep.gradient_info.to_dict()

            # Shape effects (shadow, glow, etc.)
            if hasattr(rep, 'effects') and rep.effects:
                builder_config['effects'] = rep.effects.to_dict()

            # Opacity/transparency
            if hasattr(rep, 'opacity') and rep.opacity is not None and rep.opacity < 1.0:
                builder_config['opacity'] = rep.opacity

            # Border/line style
            if hasattr(rep, 'border') and rep.border:
                builder_config['border'] = rep.border.to_dict()

            # Flip transforms
            if hasattr(rep, 'flip_h') and rep.flip_h:
                builder_config['flip_h'] = True
            if hasattr(rep, 'flip_v') and rep.flip_v:
                builder_config['flip_v'] = True

            # NOTE: orig_position will be set later to full_position (bounding box of all sub-shapes)
            # This is critical for delta-based positioning to work correctly

            # Build sub_shapes list from ALL members in the cluster
            # This captures all overlapping shapes that make up the stage
            sub_shapes = []
            rep_fill = (rep.fill_color or '').upper()

            for member in members:
                # Calculate position offset relative to representative
                offset_x = member.x - rep.x
                offset_y = member.y - rep.y

                # Calculate RELATIVE scaling factors for proportional sub-shape positioning
                # When main shape scales, sub-shapes will scale proportionally
                rel_offset_x = offset_x / rep.w if rep.w > 0 else 0  # As % of rep width
                rel_offset_y = offset_y / rep.h if rep.h > 0 else 0  # As % of rep height
                rel_width = member.w / rep.w if rep.w > 0 else 1     # Width ratio
                rel_height = member.h / rep.h if rep.h > 0 else 1    # Height ratio

                # Determine if this is the main shape or a decorative shape
                member_color = getattr(member, 'fill_color', '') or ''
                is_main_shape = False
                color_offset = None

                if member_color and rep_fill:
                    if member_color.upper() == rep_fill:
                        is_main_shape = True
                    elif member_color.upper() not in ('000000', 'FFFFFF', ''):
                        # Compute relative color offset for decorative shapes
                        from enhanced_extraction import compute_color_offset
                        try:
                            color_offset = compute_color_offset(rep_fill, member_color)
                        except Exception:
                            pass

                # Get gradient info as dict for JSON serialization
                gradient_info_raw = getattr(member, 'gradient_info', None)
                gradient_info_dict = None
                if gradient_info_raw and hasattr(gradient_info_raw, 'to_dict'):
                    try:
                        gradient_info_dict = gradient_info_raw.to_dict()
                    except Exception:
                        pass

                sub_shape = {
                    'path_data': getattr(member, 'path_data', None),
                    'points': getattr(member, 'path_points', []),
                    'fill_color': member_color,
                    'opacity': getattr(member, 'opacity', 1.0),
                    # Absolute slide positions (for delta-based generation)
                    'abs_x': member.x,
                    'abs_y': member.y,
                    # Relative offsets from representative shape (legacy)
                    'offset_x': offset_x,
                    'offset_y': offset_y,
                    'width': member.w,
                    'height': member.h,
                    # RELATIVE scaling factors for proportional positioning
                    # These allow sub-shapes to scale with main shape dimensions
                    'rel_offset_x': rel_offset_x,
                    'rel_offset_y': rel_offset_y,
                    'rel_width': rel_width,
                    'rel_height': rel_height,
                    # Color relationship data for relative color transformation
                    'is_main_shape': is_main_shape,
                    'color_offset': color_offset,
                    # Gradient data
                    'gradient_info': gradient_info_dict,
                    'fill_gradient': getattr(member, 'fill_gradient', []),
                    # Z-order from PPTX (lower = behind, higher = on top)
                    'z_order': getattr(member, 'z_order', 0),
                }
                sub_shapes.append(sub_shape)

            # Sort sub_shapes by z-order (from PPTX shape order)
            # Lower z_order = rendered first (behind), higher = on top
            # Fall back to heuristic (larger/black shapes first) if z_order not available
            def sub_shape_z_order(ss):
                # Use actual z_order from PPTX if available
                z = ss.get('z_order', None)
                if z is not None and z > 0:
                    return (z,)  # Use actual z-order
                # Fallback heuristic: black shapes and larger shapes go behind
                color = ss.get('fill_color', '')
                is_black = color.upper() in ('000000', '')
                area = ss.get('width', 0) * ss.get('height', 0)
                return (0 if is_black else 1, -area)
            sub_shapes.sort(key=sub_shape_z_order)

            # Detect geometric constraints between sub-shapes
            # This captures edge relationships (touch, align, gap) for constraint-aware rendering
            geometry_constraints = self._detect_shape_constraints(sub_shapes)

            # Calculate FULL bounds including all sub-shapes (not just representative)
            # This is critical for correct gap calculation - stages visually overlap via sub-shapes
            #
            # IMPORTANT: If shapes come from a PPTX group, use the GROUP's bounding box
            # for position. The group's bounds (from parent_group_bounds) define the
            # visual extent of the stage, even if children are positioned inside.
            if sub_shapes:
                # First check if we have parent group bounds from any member
                parent_bounds = None
                for member in members:
                    pb = getattr(member, 'parent_group_bounds', None)
                    if pb:
                        parent_bounds = pb
                        break

                if parent_bounds:
                    # Use parent group's bounds as the component position/size
                    # This ensures the stage position matches the original PPTX group
                    full_min_x = parent_bounds['x']
                    full_min_y = parent_bounds['y']
                    full_max_x = parent_bounds['x'] + parent_bounds['w']
                    full_max_y = parent_bounds['y'] + parent_bounds['h']
                else:
                    # Fallback: calculate from sub-shapes
                    full_min_x = min(rep.x + ss.get('offset_x', 0) for ss in sub_shapes)
                    full_max_x = max(rep.x + ss.get('offset_x', 0) + ss.get('width', 0) for ss in sub_shapes)
                    full_min_y = min(rep.y + ss.get('offset_y', 0) for ss in sub_shapes)
                    full_max_y = max(rep.y + ss.get('offset_y', 0) + ss.get('height', 0) for ss in sub_shapes)

                full_position = (full_min_x, full_min_y)
                full_size = (full_max_x - full_min_x, full_max_y - full_min_y)

                # CRITICAL: Recompute sub_shape offsets relative to full_position, not rep position
                # Original offsets were calculated as: member.x - rep.x (relative to representative)
                # But component.position is now full_position, so offsets must be relative to full_min
                # This ensures sub_shapes are correctly positioned when rendering
                for ss in sub_shapes:
                    old_offset_x = ss.get('offset_x', 0)
                    old_offset_y = ss.get('offset_y', 0)
                    # New offset = original absolute position - full_min
                    # Original absolute position = rep.x + old_offset_x
                    new_offset_x = (rep.x + old_offset_x) - full_min_x
                    new_offset_y = (rep.y + old_offset_y) - full_min_y

                    ss['offset_x'] = new_offset_x
                    ss['offset_y'] = new_offset_y

                    # Also update relative offsets based on full_size (not rep.w/h)
                    # This is used for proportional scaling during generation
                    ss['rel_offset_x'] = new_offset_x / full_size[0] if full_size[0] > 0 else 0
                    ss['rel_offset_y'] = new_offset_y / full_size[1] if full_size[1] > 0 else 0
                    ss['rel_width'] = ss.get('width', 0) / full_size[0] if full_size[0] > 0 else 1
                    ss['rel_height'] = ss.get('height', 0) / full_size[1] if full_size[1] > 0 else 1
            else:
                full_position = (rep.x, rep.y)
                full_size = (rep.w, rep.h)

            # Store the component's full bounding box position for delta-based generation
            # This must match the component.position for correct sub-shape positioning
            builder_config['orig_position'] = full_position

            # Determine position-qualified role for position-specific geometry
            # This allows first/middle/last stages to use different shapes
            if position_type == "first":
                shape_role = "stage_shape_first"
            elif position_type == "last":
                shape_role = "stage_shape_last"
            else:
                shape_role = "stage_shape"  # middle or default

            # Extract gradient info for TypeScript compatibility
            gradient_info_obj = getattr(rep, 'gradient_info', None)
            gradient_dict = None
            gradient_stops = []

            if gradient_info_obj:
                gradient_dict = gradient_info_obj.to_dict()
                # Convert to TypeScript-compatible gradientStops format
                if gradient_info_obj.stops:
                    gradient_stops = [
                        {
                            'position': s.get('position', 0),
                            'color': s.get('color', ''),
                            'alpha': s.get('alpha', 1.0),
                        }
                        for s in gradient_info_obj.stops
                    ]

            # Extract stroke/line opacity
            stroke_opacity = 1.0
            border_obj = getattr(rep, 'border', None)
            if border_obj and hasattr(border_obj, 'opacity'):
                stroke_opacity = border_obj.opacity

            comp = DetectedComponent(
                role=shape_role,
                shape_type=rep.shape_type,  # Preserve actual type (freeform or auto_shape)
                position=full_position,  # Use full bounds for correct gap calculation
                size=full_size,  # Use full bounds for correct gap calculation
                fill_color=rep.fill_color,
                fill_gradient=rep.fill_gradient if hasattr(rep, 'fill_gradient') else [],
                stage_index=i,
                position_type=position_type,  # first, middle, or last - for position-specific geometry
                geometry_hash=getattr(rep, 'geometry_hash', ''),
                svg_path=getattr(rep, 'svg_path', ''),
                points=getattr(rep, 'path_points', []),
                path_data=getattr(rep, 'path_data', None),  # Curve-aware path data
                builder_config=builder_config,
                auto_shape_type=getattr(rep, 'auto_shape_type', ''),  # Store auto shape type
                sub_shapes=sub_shapes,  # All overlapping shapes in this stage
                geometry_constraints=[c.to_dict() for c in geometry_constraints],  # Serialized constraints
                gradientStops=gradient_stops,  # TypeScript-compatible gradient stops
                gradient=gradient_dict,  # Full gradient metadata
                strokeOpacity=stroke_opacity,  # Line/stroke opacity
            )
            components.append(comp)

        return components

    def _match_labels_to_stages(
        self,
        text_boxes: List[ExtractedShapeExtended],
        stage_shapes: List[DetectedComponent]
    ) -> List[DetectedComponent]:
        """Match text labels to their corresponding stages."""
        labels = []
        used_texts = set()

        for stage in stage_shapes:
            stage_center_y = stage.position[1] + stage.size[1] / 2

            # Find closest text box by y position
            best_match = None
            best_distance = float('inf')

            for tb in text_boxes:
                if id(tb) in used_texts:
                    continue

                tb_center_y = tb.y + tb.h / 2
                distance = abs(tb_center_y - stage_center_y)

                # Must be reasonably close vertically
                if distance < 1.0 and distance < best_distance:
                    best_distance = distance
                    best_match = tb

            if best_match:
                used_texts.add(id(best_match))

                # Extract font info for constraint calculation
                font_size = best_match.font_size or 12.0
                font_family = "Arial"
                if hasattr(best_match, 'typography') and best_match.typography:
                    font_family = getattr(best_match.typography, 'font_family', None) or "Arial"

                # Calculate text constraints from actual shape dimensions
                constraints = calculate_text_constraints(
                    shape_width=best_match.w,
                    shape_height=best_match.h,
                    font_size=font_size,
                    font_family=font_family
                )

                label = DetectedComponent(
                    role='stage_label',
                    shape_type='text_box',
                    position=(best_match.x, best_match.y),
                    size=(best_match.w, best_match.h),
                    text=best_match.text,
                    stage_index=stage.stage_index,
                    # Store learned constraints
                    max_chars_per_line=constraints['max_chars_per_line'],
                    max_lines=constraints['max_lines'],
                    font_size_pt=font_size,
                    font_family=font_family,
                )
                labels.append(label)

        return labels

    def _identify_title(
        self,
        text_boxes: List[ExtractedShapeExtended],
        used_labels: List[DetectedComponent]
    ) -> Optional[DetectedComponent]:
        """Identify the title text box."""
        used_positions = {(l.position[0], l.position[1]) for l in used_labels}

        # Title is usually at the top with larger font
        candidates = []
        for tb in text_boxes:
            if (tb.x, tb.y) in used_positions:
                continue
            if tb.y < 2.0 and tb.font_size and tb.font_size > 14:
                candidates.append(tb)

        if candidates:
            # Pick the one with largest font or most prominent position
            best = max(candidates, key=lambda t: t.font_size or 0)

            # Extract font info for constraint calculation
            font_size = best.font_size or 24.0  # Titles are typically larger
            font_family = "Arial"
            if hasattr(best, 'typography') and best.typography:
                font_family = getattr(best.typography, 'font_family', None) or "Arial"

            # Calculate text constraints from actual shape dimensions
            constraints = calculate_text_constraints(
                shape_width=best.w,
                shape_height=best.h,
                font_size=font_size,
                font_family=font_family
            )

            return DetectedComponent(
                role='title',
                shape_type='text_box',
                position=(best.x, best.y),
                size=(best.w, best.h),
                text=best.text,
                max_chars_per_line=constraints['max_chars_per_line'],
                max_lines=constraints['max_lines'],
                font_size_pt=font_size,
                font_family=font_family,
            )

        return None

    def _identify_icons(
        self,
        auto_shapes: List[ExtractedShapeExtended],
        stage_shapes: List[DetectedComponent]
    ) -> List[DetectedComponent]:
        """Identify icon shapes associated with stages."""
        icons = []

        for stage in stage_shapes:
            stage_center_y = stage.position[1] + stage.size[1] / 2

            # Find auto shapes near this stage
            for shape in auto_shapes:
                shape_center_y = shape.y + shape.h / 2

                # Check if vertically aligned and to the left of stage
                if abs(shape_center_y - stage_center_y) < 0.5:
                    if shape.x < stage.position[0]:
                        icon = DetectedComponent(
                            role='icon',
                            shape_type='auto_shape',
                            position=(shape.x, shape.y),
                            size=(shape.w, shape.h),
                            fill_color=shape.fill_color,
                            stage_index=stage.stage_index,
                        )
                        icons.append(icon)

        return icons

    def _identify_connector_groups(
        self,
        shapes: List[ExtractedShapeExtended],
        stage_shapes: List[DetectedComponent]
    ) -> List[DetectedComponent]:
        """Identify connector line groups with transparency.

        These are decorative connector lines on the sides of the funnel,
        typically with 50% opacity.
        """
        connectors = []

        for shape in shapes:
            # Only process groups with line children and transparency
            if shape.shape_type != 'group':
                continue

            opacity = getattr(shape, 'opacity', 1.0)
            children = getattr(shape, 'children', [])

            # Check if this is a connector group:
            # 1. Has transparency (opacity < 1.0)
            # 2. Contains line shapes
            # 3. Positioned on left or right side of slide
            if opacity >= 1.0:
                continue

            has_lines = any(
                getattr(c, 'shape_type', '') == 'line' or 'line' in str(getattr(c, 'shape_type', '')).lower()
                for c in children
            )
            if not has_lines:
                continue

            # Check if positioned on sides (left < 3" or right > 8" from center)
            is_on_side = shape.x < 3.0 or shape.x > 8.0

            if not is_on_side:
                continue

            # Determine which side (left or right)
            side = 'left' if shape.x < 6.0 else 'right'

            # Find associated stage by vertical position
            stage_index = None
            shape_center_y = shape.y + shape.h / 2
            for stage in stage_shapes:
                stage_top = stage.position[1]
                stage_bottom = stage.position[1] + stage.size[1]
                if stage_top <= shape_center_y <= stage_bottom:
                    stage_index = stage.stage_index
                    break

            # Extract child line data for recreation
            # Store as relative offsets from group position
            line_data = []
            for child in children:
                child_opacity = getattr(child, 'opacity', opacity)
                # Calculate relative position within the group
                rel_x = child.x - shape.x
                rel_y = child.y - shape.y
                line_info = {
                    'offset_x': rel_x,
                    'offset_y': rel_y,
                    'w': child.w,
                    'h': child.h,
                    'opacity': child_opacity,
                    'shape_type': getattr(child, 'shape_type', 'line'),
                    'line_color': getattr(child, 'line_color', ''),
                    'line_width': getattr(child, 'line_width', 1.0),
                }
                line_data.append(line_info)

            connector = DetectedComponent(
                role=f'connector_{side}',
                shape_type='connector_group',
                position=(shape.x, shape.y),
                size=(shape.w, shape.h),
                fill_color='',
                stage_index=stage_index,
                builder_config={
                    'opacity': opacity,
                    'side': side,
                    'lines': line_data,
                },
            )
            connectors.append(connector)

        if connectors:
            print(f"        [Connectors] Found {len(connectors)} connector groups with transparency")

        return connectors


# ═══════════════════════════════════════════════════════════════════════════════
# Layout Rule Extractor
# ═══════════════════════════════════════════════════════════════════════════════

class LayoutRuleExtractor:
    """Extracts layout rules from identified components."""

    def extract(
        self,
        components: List[DetectedComponent],
        template_type: str
    ) -> LayoutRules:
        """Extract layout rules from components."""

        # Get stage shapes
        stages = [c for c in components if c.role.startswith('stage_shape')]
        stages.sort(key=lambda c: c.stage_index)

        stage_count = len(stages)

        if stage_count < 2:
            return LayoutRules(stage_count=stage_count, orientation='vertical')

        # Determine orientation
        y_range = max(s.position[1] for s in stages) - min(s.position[1] for s in stages)
        x_range = max(s.position[0] for s in stages) - min(s.position[0] for s in stages)
        orientation = 'vertical' if y_range > x_range else 'horizontal'

        # Calculate spacing (position-to-position for compatibility)
        if orientation == 'vertical':
            positions = sorted([s.position[1] for s in stages])
            spacings = [positions[i+1] - positions[i] for i in range(len(positions)-1)]
            avg_spacing_y = sum(spacings) / len(spacings) if spacings else 0
            avg_spacing_x = 0
        else:
            positions = sorted([s.position[0] for s in stages])
            spacings = [positions[i+1] - positions[i] for i in range(len(positions)-1)]
            avg_spacing_x = sum(spacings) / len(spacings) if spacings else 0
            avg_spacing_y = 0

        # Calculate per-gap spacing (actual gaps: bottom of stage N to top of stage N+1)
        # This captures variable spacing patterns like tight first gap, larger subsequent gaps
        stage_gaps = []
        sorted_stages = sorted(stages, key=lambda s: s.position[1] if orientation == 'vertical' else s.position[0])
        for i in range(len(sorted_stages) - 1):
            if orientation == 'vertical':
                current_bottom = sorted_stages[i].position[1] + sorted_stages[i].size[1]
                next_top = sorted_stages[i + 1].position[1]
                gap = next_top - current_bottom
            else:
                current_right = sorted_stages[i].position[0] + sorted_stages[i].size[0]
                next_left = sorted_stages[i + 1].position[0]
                gap = next_left - current_right
            stage_gaps.append(gap)

        if stage_gaps:
            print(f"        [LayoutExtractor] Per-gap spacing: {[f'{g:.2f}' for g in stage_gaps]}")

        # Calculate width progression (for funnels)
        widths = [s.size[0] for s in stages]
        heights = [s.size[1] for s in stages]

        if len(widths) >= 2 and widths[0] > 0:
            # Calculate average width change ratio, excluding extreme outliers
            # (e.g., decorative bars that span full slide width)
            ratios = []
            for i in range(len(widths)-1):
                if widths[i] > 0:
                    ratio = widths[i+1] / widths[i]
                    # Exclude extreme ratios (> 2 or < 0.3) as they indicate decorative elements
                    if 0.3 < ratio < 2.0:
                        ratios.append(ratio)
            width_progression = sum(ratios) / len(ratios) if ratios else 1.0
        else:
            width_progression = 1.0

        # Calculate height progression
        if len(heights) >= 2 and heights[0] > 0:
            height_ratios = []
            for i in range(len(heights)-1):
                if heights[i] > 0:
                    ratio = heights[i+1] / heights[i]
                    if 0.3 < ratio < 2.0:
                        height_ratios.append(ratio)
            height_progression = sum(height_ratios) / len(height_ratios) if height_ratios else 1.0
        else:
            height_progression = 1.0

        # Extract aspect ratios per stage (for geometry preservation)
        aspect_ratios = []
        for s in stages:
            if s.size[1] > 0:
                aspect_ratios.append(s.size[0] / s.size[1])
            else:
                aspect_ratios.append(5.0)  # Default reasonable aspect ratio

        # Calculate bounds constraints from actual shapes (with tolerance margins)
        min_stage_width = min(widths) * 0.8 if widths else 1.5
        max_stage_width = max(widths) * 1.2 if widths else 7.0
        min_stage_height = min(heights) * 0.7 if heights else 0.4
        max_stage_height = max(heights) * 1.3 if heights else 1.5

        # Detect spacing mode based on spacing variance
        spacing_variance = max(spacings) - min(spacings) if spacings else 0
        spacing_mode = "adaptive" if spacing_variance > 0.1 else "fixed"

        # Calculate min/max spacing from observed spacings
        min_spacing = min(spacings) * 0.8 if spacings else 0.15
        max_spacing = max(spacings) * 1.2 if spacings else 0.6

        # Extract colors (solid fills or first gradient stop)
        colors = []
        for s in stages:
            if s.fill_color:
                colors.append(s.fill_color)
            elif hasattr(s, 'fill_gradient') and s.fill_gradient:
                colors.append(s.fill_gradient[0])  # Use first gradient color

        # Determine color progression
        if len(set(colors)) == 1:
            color_progression = 'fixed'
        elif len(set(colors)) == len(colors):
            color_progression = 'gradient'
        else:
            color_progression = 'alternating'

        # Get label position
        labels = [c for c in components if c.role == 'stage_label']
        if labels and stages:
            first_label = labels[0]
            first_stage = stages[0]

            if first_label.position[0] > first_stage.position[0] + first_stage.size[0]:
                label_position = 'right'
            elif first_label.position[0] < first_stage.position[0]:
                label_position = 'left'
            else:
                label_position = 'inside'

            label_offset_x = first_label.position[0] - (first_stage.position[0] + first_stage.size[0])
            label_offset_y = first_label.position[1] - first_stage.position[1]
        else:
            label_position = 'right'
            label_offset_x = 0.5
            label_offset_y = 0

        # Aggregate text constraints from label components
        label_max_chars = 25  # Default
        label_max_lines = 2   # Default
        label_font_size = 14.0  # Default

        if labels:
            # Use minimum constraints across all labels (most restrictive)
            valid_chars = [c.max_chars_per_line for c in labels if c.max_chars_per_line > 0]
            valid_lines = [c.max_lines for c in labels if c.max_lines > 0]
            valid_fonts = [c.font_size_pt for c in labels if c.font_size_pt > 0]

            if valid_chars:
                label_max_chars = min(valid_chars)
            if valid_lines:
                label_max_lines = min(valid_lines)
            if valid_fonts:
                label_font_size = sum(valid_fonts) / len(valid_fonts)  # Average font size

        # Extract title constraints
        title_max_chars = 40  # Default
        title_components = [c for c in components if c.role == 'title']
        if title_components:
            title_comp = title_components[0]
            if title_comp.max_chars_per_line > 0:
                title_max_chars = title_comp.max_chars_per_line

        # Description constraints (from stage shapes with text inside, or smaller labels)
        description_max_chars = 15  # Default for values/descriptions

        # Extract first stage position and dimensions for geometry preservation
        # This prevents Stage 1 overhang and ensures correct base dimensions
        first_stage = sorted_stages[0] if sorted_stages else None
        learned_first_stage_x = first_stage.position[0] if first_stage else None
        learned_first_stage_width = first_stage.size[0] if first_stage else None
        learned_first_stage_height = first_stage.size[1] if first_stage else None

        # Calculate learned center X (average center X across all stages for consistent alignment)
        # This ensures all stages are centered around the same point
        learned_center_x = None
        if sorted_stages:
            center_xs = [s.position[0] + s.size[0] / 2 for s in sorted_stages]
            learned_center_x = sum(center_xs) / len(center_xs)

        if learned_first_stage_width is not None:
            print(f"        [LayoutExtractor] First stage: X={learned_first_stage_x:.2f}\", "
                  f"dimensions={learned_first_stage_width:.2f}\" x {learned_first_stage_height:.2f}\"")
        if learned_center_x is not None:
            print(f"        [LayoutExtractor] Funnel center X: {learned_center_x:.2f}\"")

        return LayoutRules(
            stage_count=stage_count,
            orientation=orientation,
            stage_spacing_x=avg_spacing_x,
            stage_spacing_y=avg_spacing_y,
            width_progression=width_progression,
            height_progression=height_progression,
            start_x=stages[0].position[0] if stages else 0,
            start_y=stages[0].position[1] if stages else 0,
            color_palette=colors,
            color_progression=color_progression,
            label_position=label_position,
            label_offset_x=label_offset_x,
            label_offset_y=label_offset_y,
            # Aggregated text constraints
            label_max_chars=label_max_chars,
            label_max_lines=label_max_lines,
            label_font_size=label_font_size,
            title_max_chars=title_max_chars,
            description_max_chars=description_max_chars,
            # Geometry preservation fields
            stage_aspect_ratios=aspect_ratios,
            preserve_aspect_ratios=True,
            min_stage_width=min_stage_width,
            max_stage_width=max_stage_width,
            min_stage_height=min_stage_height,
            max_stage_height=max_stage_height,
            min_spacing=min_spacing,
            max_spacing=max_spacing,
            spacing_mode=spacing_mode,
            stage_gaps=stage_gaps,
            # Learned first stage position and dimensions
            learned_first_stage_x=learned_first_stage_x,
            learned_first_stage_width=learned_first_stage_width,
            learned_first_stage_height=learned_first_stage_height,
            # Learned funnel center for proper stage alignment
            learned_center_x=learned_center_x,
        )


# ═══════════════════════════════════════════════════════════════════════════════
# Template Generator
# ═══════════════════════════════════════════════════════════════════════════════

class TemplateGenerator:
    """Generates PPTX from learned templates with variable stage counts."""

    def __init__(self, db: ShapeDB = None):
        self.db = db or get_db()

    def generate(
        self,
        template: LearnedTemplate,
        stage_labels: List[str],
        output_path: str,
        colors: List[str] = None,
        title: str = None,
        subtitle: str = None,
        text_content: Dict[str, str] = None,
        color_theme: str = None,
    ) -> str:
        """
        Generate a PPTX using the learned template.

        Args:
            template: The learned template to use
            stage_labels: List of labels for each stage
            output_path: Where to save the generated PPTX
            colors: Optional custom colors for stages (overrides color_theme)
            title: Optional custom title
            subtitle: Optional subtitle text
            text_content: Optional dict of zone_type -> content for text zones
            color_theme: Optional theme name to transform colors
                        ('corporate', 'sunset', 'forest', 'ocean', 'berry',
                         'grayscale', 'pastel', 'neon', or 'original')

        Returns:
            Path to generated PPTX
        """
        # Apply color theme if specified and no custom colors provided
        if color_theme and not colors and template.color_language:
            from color_language import generate_themed_colors, get_available_themes
            available = get_available_themes()
            if color_theme == 'original':
                colors = template.color_language.get('original_colors', [])
                print(f"[ColorTheme] Using original colors: {colors}")
            elif color_theme in available:
                colors = generate_themed_colors(
                    template.color_language,
                    theme_name=color_theme,
                    num_colors=len(stage_labels)
                )
                print(f"[ColorTheme] Applied '{color_theme}' theme: {colors}")
            else:
                print(f"[ColorTheme] Unknown theme '{color_theme}'. Available: {list(available.keys())}")
        # Retrieve text zones for this template
        text_zones = []
        if self.db:
            try:
                text_zones = self.db.get_text_zones(template.id)
                if text_zones:
                    print(f"[TemplateGenerator] Loaded {len(text_zones)} text zones for template")
            except Exception as e:
                print(f"[TemplateGenerator] Could not load text zones: {e}")

        # Build content map for text zones
        content_map = text_content or {}
        if title and 'title' not in content_map:
            content_map['title'] = title
        if subtitle and 'subtitle' not in content_map:
            content_map['subtitle'] = subtitle

        # Route to appropriate generator based on template type
        generators = {
            'funnel': self._generate_funnel,
            'pyramid': self._generate_pyramid,
            'process_horizontal': self._generate_process_horizontal,
            'process_vertical': self._generate_process_vertical,
            'timeline': self._generate_timeline,
            'cycle': self._generate_cycle,
            'venn': self._generate_venn,
            'hierarchy': self._generate_hierarchy,
            'matrix_2x2': self._generate_matrix_2x2,
            'matrix_grid': self._generate_matrix_grid,
            'comparison': self._generate_comparison,
            'list': self._generate_list,
            'cards': self._generate_cards,
            'stats': self._generate_stats,
            'chart': self._generate_chart,
            'content': self._generate_content,
            'media': self._generate_media,
        }

        generator_func = generators.get(template.template_type, self._generate_generic)
        return generator_func(template, stage_labels, output_path, colors, title, text_zones, content_map)

    def _create_presentation(self) -> Tuple[Presentation, Any]:
        """Create a new presentation with blank slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        return prs, slide

    def _add_title(self, slide, title: str, x: float = 0.75, y: float = 0.5):
        """Add title to slide."""
        if title:
            textbox = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(6.0), Inches(0.8))
            tf = textbox.text_frame
            p = tf.paragraphs[0]
            p.text = title
            p.font.size = Pt(24)
            p.font.bold = True

    def _create_connector_lines(
        self,
        slide,
        connector_comps: List[DetectedComponent],
        stage_positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
        target_stages: int,
        original_stages: int
    ) -> int:
        """Create connector lines with transparency.

        These are decorative lines on the sides of the funnel that visually
        connect stages with a semi-transparent appearance.

        Args:
            slide: The slide to add connectors to
            connector_comps: List of connector components from template
            stage_positions: List of (position, size) tuples for each stage
            target_stages: Number of stages being generated
            original_stages: Original number of stages in template

        Returns:
            Number of connector groups created
        """
        from pptx.dml.color import RGBColor
        from pptx.oxml.ns import nsmap
        from lxml import etree

        created = 0

        # Group connectors by side
        left_connectors = [c for c in connector_comps if 'left' in c.role]
        right_connectors = [c for c in connector_comps if 'right' in c.role]

        # Scale connector count to match stage count if different
        # Generally, connectors appear between stages, so (stages - 1) connectors per side
        target_connector_count = max(1, target_stages - 1)

        for side, connectors in [('left', left_connectors), ('right', right_connectors)]:
            if not connectors:
                continue

            # Get first connector as reference for style
            ref_conn = connectors[0]
            bc = ref_conn.builder_config or {}
            opacity = bc.get('opacity', 0.5)

            # Get line color from learned data (default to dark gray if not found)
            line_color_hex = '2D3847'  # Default dark gray
            lines_data = bc.get('lines', [])
            if lines_data and 'line_color' in lines_data[0]:
                line_color_hex = lines_data[0]['line_color']

            # Parse hex color to RGB
            try:
                r = int(line_color_hex[0:2], 16)
                g = int(line_color_hex[2:4], 16)
                b = int(line_color_hex[4:6], 16)
                line_rgb = RGBColor(r, g, b)
            except (ValueError, IndexError):
                line_rgb = RGBColor(45, 56, 71)  # Fallback to #2D3847

            # Calculate connector positions based on stage positions
            for i in range(min(target_connector_count, len(stage_positions) - 1)):
                if i >= len(stage_positions) - 1:
                    break

                # Position connector between stage i and stage i+1
                item1 = stage_positions[i]
                item2 = stage_positions[i + 1]
                stage1_pos, stage1_size = item1[0], item1[1]
                stage2_pos, stage2_size = item2[0], item2[1]

                # Calculate connector bounds
                stage1_bottom = stage1_pos[1] + stage1_size[1]
                stage2_top = stage2_pos[1]

                # Connector spans vertically between the stages
                conn_top = stage1_bottom - 0.2  # Slight overlap
                conn_height = stage2_top - stage1_bottom + 0.4
                conn_width = ref_conn.size[0] if ref_conn.size[0] > 0 else 2.0

                # Calculate X position based on side
                if side == 'left':
                    # Left side - position to the left of the funnel
                    funnel_left = min(stage1_pos[0], stage2_pos[0])
                    conn_x = funnel_left - conn_width - 0.3
                else:
                    # Right side - position to the right of the funnel
                    funnel_right = max(stage1_pos[0] + stage1_size[0], stage2_pos[0] + stage2_size[0])
                    conn_x = funnel_right + 0.3

                # Create two diagonal lines (cross pattern) as in original
                try:
                    # Line 1: top-left to bottom-right
                    line1 = slide.shapes.add_connector(
                        1,  # Straight connector
                        Inches(conn_x), Inches(conn_top),
                        Inches(conn_x + conn_width), Inches(conn_top + conn_height)
                    )
                    line1.line.color.rgb = line_rgb  # Use learned color
                    line1.line.width = Pt(1)

                    # Apply transparency using XML manipulation
                    self._apply_line_transparency(line1, opacity)

                    # Line 2: top-right to bottom-left
                    line2 = slide.shapes.add_connector(
                        1,  # Straight connector
                        Inches(conn_x + conn_width), Inches(conn_top),
                        Inches(conn_x), Inches(conn_top + conn_height)
                    )
                    line2.line.color.rgb = line_rgb  # Use learned color
                    line2.line.width = Pt(1)

                    self._apply_line_transparency(line2, opacity)

                    created += 1

                except Exception as e:
                    print(f"    Warning: Failed to create connector: {e}")

        return created

    def _apply_line_transparency(self, shape, opacity: float):
        """Apply transparency to a line shape."""
        from lxml import etree

        try:
            # Access the shape's XML
            sp = shape._element
            ns = '{http://schemas.openxmlformats.org/drawingml/2006/main}'

            # Find line element
            ln = sp.find(f'.//{ns}ln')
            if ln is None:
                return

            # Find solidFill within line
            solidFill = ln.find(f'.//{ns}solidFill')
            if solidFill is not None:
                srgbClr = solidFill.find(f'.//{ns}srgbClr')
                if srgbClr is not None:
                    # Add alpha element for transparency
                    alpha_val = int(opacity * 100000)
                    alpha_elem = etree.SubElement(
                        srgbClr,
                        f'{ns}alpha',
                        val=str(alpha_val)
                    )
        except Exception as e:
            print(f"    Warning: Could not apply transparency: {e}")

    def _create_data_callouts(
        self,
        slide,
        template,
        stage_positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
        target_stages: int,
        labels: List[str],
        stage_colors: List[str] = None
    ) -> int:
        """Create data callout boxes on sides of funnel by copying from source PPTX.

        These are the decorative boxes showing stage-related data (e.g., "Data 1", "$500/mo").
        They alternate between left and right sides of the funnel.

        The original template has complex callout structures with:
        - Line frame groups (2 horizontal connector lines forming top/bottom borders)
        - Text box groups for labels
        - Icon groups

        This function copies these shapes from the source PPTX to maintain visual fidelity.
        Callout colors (circles, text) are updated to match the corresponding stage color.

        Args:
            slide: The slide to add callouts to
            template: The learned template
            stage_positions: List of (position, size) tuples for each stage
            target_stages: Number of stages being generated
            labels: Stage labels provided by user
            stage_colors: List of hex colors for each stage (e.g., ["FF0000", "00FF00", ...])

        Returns:
            Number of callout groups created
        """
        from pptx import Presentation as PptxPresentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        from pptx.util import Emu
        from copy import deepcopy
        import os

        created = 0

        # Get connector components (data callout boxes)
        connector_comps = [c for c in template.components if 'connector' in c.role]
        if not connector_comps:
            return 0

        # Get source PPTX path from template
        source_pptx = getattr(template, 'source_pptx', None)
        if not source_pptx or not os.path.exists(source_pptx):
            # Try data folder
            template_name = getattr(template, 'name', 'template')
            alt_path = f"data/{template_name.replace('_template', '')}.pptx"
            if os.path.exists(alt_path):
                source_pptx = alt_path
            else:
                # Fallback: try uploadfunnel.pptx
                alt_path = "data/uploadfunnel.pptx"
                if os.path.exists(alt_path):
                    source_pptx = alt_path
                else:
                    print(f"    [Callouts] Source PPTX not found, skipping callout creation")
                    return 0

        # Load source PPTX
        try:
            source_prs = PptxPresentation(source_pptx)
            source_slide = source_prs.slides[0]
        except Exception as e:
            print(f"    [Callouts] Failed to load source PPTX: {e}")
            return 0

        # Find all callout-related groups in source by position/size
        # Main callout frames: ~2.44" wide groups on sides
        # Text groups: ~1.14" wide groups
        # Icon groups: ~0.42" wide groups
        source_callouts = {
            'right_frames': [],
            'left_frames': [],
            'right_text': [],
            'left_text': [],
            'right_icons': [],
            'left_icons': []
        }

        # First, find the original funnel stages in source PPTX
        source_funnels = []
        for shape in source_slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.GROUP:
                continue

            x = shape.left / 914400
            y = shape.top / 914400
            w = shape.width / 914400
            h = shape.height / 914400

            # Funnel stages are wide groups in center
            if w > 3.0 and 4.0 < x < 5.5:
                source_funnels.append({'x': x, 'y': y, 'w': w, 'h': h, 'right': x + w})

        source_funnels.sort(key=lambda f: f['y'])

        # Now categorize callout shapes and associate with their nearest funnel stage
        for shape in source_slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.GROUP:
                continue

            x = shape.left / 914400
            y = shape.top / 914400
            w = shape.width / 914400
            h = shape.height / 914400

            # Categorize by size and position
            is_left = x < 4.0
            is_right = x > 7.0

            if not (is_left or is_right):
                continue

            # Find associated funnel stage by Y position
            assoc_funnel_idx = 0
            min_y_dist = float('inf')
            for idx, funnel in enumerate(source_funnels):
                funnel_center_y = funnel['y'] + funnel['h'] / 2
                shape_center_y = y + h / 2
                y_dist = abs(shape_center_y - funnel_center_y)
                if y_dist < min_y_dist:
                    min_y_dist = y_dist
                    assoc_funnel_idx = idx

            assoc_funnel = source_funnels[assoc_funnel_idx] if source_funnels else None

            # Calculate relative offset from associated funnel
            if assoc_funnel:
                if is_right:
                    # Offset from funnel's right edge
                    rel_x = x - assoc_funnel['right']
                else:
                    # Offset from funnel's left edge (negative = left of funnel)
                    rel_x = x + w - assoc_funnel['x']  # right edge of callout to left edge of funnel
                rel_y = y - assoc_funnel['y']
            else:
                rel_x = 0
                rel_y = 0

            side = 'right' if is_right else 'left'

            if 2.0 < w < 3.0:  # Frame groups (~2.44")
                source_callouts[f'{side}_frames'].append((shape, x, y, w, h, assoc_funnel_idx, rel_x, rel_y))
            elif 1.0 < w < 1.5:  # Text groups (~1.14")
                source_callouts[f'{side}_text'].append((shape, x, y, w, h, assoc_funnel_idx, rel_x, rel_y))
            elif 0.3 < w < 0.6:  # Icon groups (~0.42")
                source_callouts[f'{side}_icons'].append((shape, x, y, w, h, assoc_funnel_idx, rel_x, rel_y))

        # Sort by associated funnel index, then Y position
        for key in source_callouts:
            source_callouts[key].sort(key=lambda x: (x[5], x[2]))

        # Determine alternating pattern from connector components
        all_callouts_sorted = sorted(connector_comps, key=lambda c: c.position[1])
        starts_right = 'right' in all_callouts_sorted[0].role if all_callouts_sorted else True

        # Clone callouts for each stage, preserving relative positions
        for i in range(target_stages):
            if i >= len(stage_positions):
                break

            item = stage_positions[i]
            stage_pos, stage_size = item[0], item[1]
            stage_right = stage_pos[0] + stage_size[0]
            stage_left = stage_pos[0]

            # Determine side based on alternating pattern
            if starts_right:
                side = 'right' if i % 2 == 0 else 'left'
            else:
                side = 'left' if i % 2 == 0 else 'right'

            # Find source shapes to clone (select from same side)
            frame_key = f'{side}_frames'
            text_key = f'{side}_text'
            icon_key = f'{side}_icons'

            source_frames = source_callouts.get(frame_key, [])
            source_texts = source_callouts.get(text_key, [])
            source_icons = source_callouts.get(icon_key, [])

            shapes_cloned = 0

            # Get stage color for this stage (if available)
            current_stage_color = None
            if stage_colors and i < len(stage_colors):
                current_stage_color = stage_colors[i]

            # Clone frame group with preserved relative positioning
            if source_frames:
                src_idx = i % len(source_frames)
                src_shape, src_x, src_y, src_w, src_h, _, rel_x, rel_y = source_frames[src_idx]

                # Calculate new position using relative offset
                if side == 'right':
                    new_x = stage_right + rel_x
                else:
                    new_x = stage_left + rel_x - src_w  # rel_x is to right edge, need left edge

                new_y = stage_pos[1] + rel_y

                offset_x = new_x - src_x
                offset_y = new_y - src_y

                try:
                    cloned = self._clone_group_shape(slide, src_shape, offset_x, offset_y)
                    if cloned is not None:
                        # Apply theme color to frame elements
                        if current_stage_color:
                            self._apply_theme_color_to_callout(cloned, current_stage_color)
                        shapes_cloned += 1
                except Exception as e:
                    print(f"    Warning: Failed to clone frame group: {e}")

            # Clone text group with preserved relative positioning
            if source_texts:
                src_idx = i % len(source_texts)
                src_shape, src_x, src_y, src_w, src_h, _, rel_x, rel_y = source_texts[src_idx]

                if side == 'right':
                    new_x = stage_right + rel_x
                else:
                    new_x = stage_left + rel_x - src_w

                new_y = stage_pos[1] + rel_y

                offset_x = new_x - src_x
                offset_y = new_y - src_y

                try:
                    cloned = self._clone_group_shape(slide, src_shape, offset_x, offset_y)
                    if cloned is not None:
                        # Apply theme color to text elements (labels)
                        if current_stage_color:
                            self._apply_theme_color_to_callout(cloned, current_stage_color)
                        shapes_cloned += 1
                except Exception as e:
                    print(f"    Warning: Failed to clone text group: {e}")

            # Clone icon group with preserved relative positioning
            if source_icons:
                src_idx = i % len(source_icons)
                src_shape, src_x, src_y, src_w, src_h, _, rel_x, rel_y = source_icons[src_idx]

                if side == 'right':
                    new_x = stage_right + rel_x
                else:
                    new_x = stage_left + rel_x - src_w

                new_y = stage_pos[1] + rel_y

                offset_x = new_x - src_x
                offset_y = new_y - src_y

                try:
                    cloned = self._clone_group_shape(slide, src_shape, offset_x, offset_y)
                    if cloned is not None:
                        # Apply theme color to icon elements (circles, bullets)
                        if current_stage_color:
                            self._apply_theme_color_to_callout(cloned, current_stage_color)
                        shapes_cloned += 1
                except Exception as e:
                    print(f"    Warning: Failed to clone icon group: {e}")

            if shapes_cloned > 0:
                created += 1

        if created > 0:
            print(f"[TemplateGenerator] Cloned callout structures for {created} stages from source PPTX")

        return created

    def _clone_group_shape(self, target_slide, source_shape, offset_x_inches: float, offset_y_inches: float,
                           target_width: float = None, target_height: float = None):
        """Clone a group shape from source to target slide with position offset AND optional resize.

        Args:
            target_slide: Target slide to add the cloned shape
            source_shape: Source group shape to clone
            offset_x_inches: X offset in inches
            offset_y_inches: Y offset in inches
            target_width: Optional target width in inches (enables scaling)
            target_height: Optional target height in inches (enables scaling)

        Returns:
            The cloned element or None if failed

        Note:
            When target_width/height are provided, the shape is scaled proportionally.
            This is critical for hollow shapes where internal geometry (cutouts) must
            scale with the outer dimensions to maintain proper nesting alignment.
        """
        from copy import deepcopy
        from pptx.util import Emu
        from lxml import etree

        try:
            # Get the source shape's XML element
            src_element = source_shape._element

            # Deep copy the element
            cloned_element = deepcopy(src_element)

            # Calculate original dimensions in inches
            orig_width = source_shape.width / 914400
            orig_height = source_shape.height / 914400

            # Calculate scale factors (if target size provided)
            if target_width is not None and target_height is not None:
                scale_w = target_width / orig_width if orig_width > 0 else 1.0
                scale_h = target_height / orig_height if orig_height > 0 else 1.0
            else:
                scale_w = 1.0
                scale_h = 1.0

            # Calculate offset in EMUs
            offset_x_emu = int(offset_x_inches * 914400)
            offset_y_emu = int(offset_y_inches * 914400)

            # XML namespaces
            ns = {
                'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
                'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
            }

            # Find the group's transform element
            grp_xfrm = cloned_element.find('.//p:grpSpPr/a:xfrm', ns)
            if grp_xfrm is not None:
                # 1. Update group position (a:off) - global position on slide
                off = grp_xfrm.find('a:off', ns)
                if off is not None:
                    current_x = int(off.get('x', 0))
                    current_y = int(off.get('y', 0))
                    off.set('x', str(current_x + offset_x_emu))
                    off.set('y', str(current_y + offset_y_emu))

                # 2. Update group size (a:ext) - visual size on slide
                ext = grp_xfrm.find('a:ext', ns)
                if ext is not None and target_width is not None:
                    ext.set('cx', str(int(target_width * 914400)))
                    ext.set('cy', str(int(target_height * 914400)))

                # NOTE: Do NOT modify chOff or chExt!
                # OOXML transform: slide_pos = off + (child_pos - chOff) * (ext / chExt)
                # By changing ext without changing chExt, PowerPoint auto-scales children.
                # The chOff is a LOCAL coordinate origin, not a global offset.

            # NOTE: Do NOT modify child shape positions or sizes!
            # OOXML auto-scales children via the ext/chExt ratio.
            # Child positions are in the LOCAL coordinate system.
            # By only changing the group's ext (visual size), PowerPoint
            # automatically scales all children proportionally.

            # NOTE: Nested groups also auto-scale via parent's ext/chExt ratio.
            # No manual modification needed for nested elements.

            # Add the cloned element to the target slide's shape tree
            spTree = target_slide.shapes._spTree
            spTree.append(cloned_element)

            return cloned_element  # Return the element for further manipulation

        except Exception as e:
            print(f"    Warning: Clone failed: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _find_stage_groups(self, slide) -> list:
        """Find funnel stage GROUP shapes in source slide, sorted by Y position.

        Stage groups are identified as:
        - Group shapes (have .shapes attribute with children)
        - Wide enough to be funnel stages (>3 inches)
        - In the main content area (y > 1.0, x > 3)

        Returns:
            List of group shapes sorted by top Y position
        """
        groups = []
        for shape in slide.shapes:
            # Check if it's a group shape
            if not hasattr(shape, 'shapes'):
                continue

            x = shape.left / 914400
            y = shape.top / 914400
            w = shape.width / 914400

            # Stage groups are wide shapes in the funnel area
            # Filter: width > 3", y > 1" (below header), x > 3" (in main area, not left sidebar)
            if w > 3 and y > 1.0 and x > 3:
                groups.append(shape)

        # Sort by Y position (top to bottom)
        return sorted(groups, key=lambda s: s.top)

    def _extract_stage_geometry(self, source_groups: list) -> list:
        """Extract inner/outer geometry from source stage groups.

        For hollow/nested shapes, each stage has:
        - outer_width: The group's overall width
        - inner_width: The narrowest child shape width (the inner opening)
        - ratio: inner_width / outer_width

        This information is used for geometric chaining: ensuring each stage's
        outer edge aligns with the previous stage's inner opening.

        Args:
            source_groups: List of source group shapes (from _find_stage_groups)

        Returns:
            List of dicts with geometry info for each stage:
            [{'outer': float, 'inner': float, 'ratio': float, 'y': float, 'height': float}, ...]
        """
        from lxml import etree

        ns = {
            'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
            'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
        }

        geometry = []

        for group in source_groups:
            outer_w = group.width / 914400
            y = group.top / 914400
            h = group.height / 914400
            el = group._element

            # Find all child shapes and their widths
            child_widths = []
            for child_sp in el.findall('.//p:sp', ns):
                sp_xfrm = child_sp.find('.//p:spPr/a:xfrm', ns)
                if sp_xfrm is not None:
                    sp_ext = sp_xfrm.find('a:ext', ns)
                    if sp_ext is not None:
                        ch_w = int(sp_ext.get('cx', 0)) / 914400
                        if ch_w > 0:
                            child_widths.append(ch_w)

            # Inner width is the narrowest child (the hollow opening)
            inner_w = min(child_widths) if child_widths else outer_w
            ratio = inner_w / outer_w if outer_w > 0 else 1.0

            geometry.append({
                'outer': outer_w,
                'inner': inner_w,
                'ratio': ratio,
                'y': y,
                'height': h
            })

        return geometry

    def _calculate_nested_positions(
        self,
        source_geometry: list,
        target_stages: int,
        start_y: float,
        center_x: float,
        stage_gaps: list = None
    ) -> list:
        """Calculate positions for nested/hollow shapes using geometric chaining.

        For proper nesting:
        - Each stage's outer width = previous stage's inner width
        - This creates smooth, gap-free transitions between stages

        Args:
            source_geometry: List from _extract_stage_geometry
            target_stages: Number of output stages
            start_y: Starting Y position
            center_x: Center X for all stages
            stage_gaps: Optional list of Y gaps between stages

        Returns:
            List of (position, size, source_idx) tuples for each output stage
        """
        if not source_geometry:
            return []

        positions = []
        source_count = len(source_geometry)

        # For each output stage, determine which source to use and calculate position
        current_y = start_y
        prev_inner = None  # Inner width of previous stage (determines this stage's outer)

        for i in range(target_stages):
            # Select source stage
            source_idx = self._select_source_stage(i, target_stages, source_count)
            src = source_geometry[source_idx]

            # Determine this stage's outer width
            if prev_inner is None:
                # First stage: use source's outer width
                outer_w = src['outer']
            else:
                # Chain: this outer = previous inner
                outer_w = prev_inner

            # Calculate inner width using source's ratio
            inner_w = outer_w * src['ratio']

            # Scale factor for height (proportional to width change)
            scale = outer_w / src['outer'] if src['outer'] > 0 else 1.0
            height = src['height'] * scale

            # Position (centered)
            x = center_x - outer_w / 2

            positions.append({
                'pos': (x, current_y),
                'size': (outer_w, height),
                'source_idx': source_idx,
                'outer': outer_w,
                'inner': inner_w,
                'scale': scale
            })

            # Update for next iteration
            prev_inner = inner_w

            # Calculate Y gap
            if stage_gaps and i < len(stage_gaps):
                gap = stage_gaps[i]
            else:
                # Default gap based on source
                if source_idx < source_count - 1:
                    src_next = source_geometry[min(source_idx + 1, source_count - 1)]
                    gap = src_next['y'] - (src['y'] + src['height'])
                else:
                    gap = 0.3  # Default

            current_y += height + gap

        return positions

    def _select_source_stage(self, output_idx: int, output_count: int, source_count: int) -> int:
        """Select which source stage to clone for each output stage.

        Strategy for maintaining visual nesting in hollow funnels:
        - For hollow funnels, source stage 0 is often a "top cap" with no inner cutout
        - Source stage 1 is typically the first hollow ring (has inner cutout)
        - We should use hollow stages (1+) when reducing stage count to maintain nesting

        Key insight: Each stage's inner opening must match the next stage's outer width.
        When we have fewer output stages than source stages:
        - Skip the top cap (source 0) and use hollow rings instead
        - Last output stage → Last source stage (always)
        - First output stage → First HOLLOW source stage (source 1 if available)

        Args:
            output_idx: Index of the output stage (0-based)
            output_count: Total number of output stages
            source_count: Total number of source stages

        Returns:
            Index of source stage to clone (0-based)
        """
        if source_count == 0:
            return 0

        # If output count matches source count, do 1:1 mapping (direct clone)
        if output_count == source_count:
            return output_idx

        # Last output stage always uses last source stage
        if output_idx == output_count - 1:
            return source_count - 1

        # For fewer output stages than source stages:
        # Use HOLLOW stages (skip the top cap at index 0)
        # This ensures inner cutouts align with next stage's outer edge

        if output_count < source_count:
            # Map output stages to source stages, preferring later hollow stages
            # E.g., 3 outputs from 4 sources: use sources [1, 2, 3] not [0, 2, 3]
            # E.g., 2 outputs from 4 sources: use sources [2, 3] not [0, 3]

            # Number of source stages to skip from the beginning
            skip_count = source_count - output_count
            source_idx = output_idx + skip_count

            # Ensure we don't exceed bounds
            return min(source_idx, source_count - 1)

        # For more output stages than source stages:
        # Interpolate/repeat source stages
        # First stage uses first source, then distribute the rest
        if output_idx == 0:
            return 0

        # Map remaining output stages across remaining source stages
        remaining_output = output_count - 1  # Excluding first
        remaining_source = source_count - 1  # Excluding first

        # Linear interpolation
        t = (output_idx - 1) / max(remaining_output - 1, 1)
        source_idx = 1 + round(t * (remaining_source - 1))

        return min(source_idx, source_count - 1)

    def _apply_color_to_cloned_group(self, slide, cloned_element, new_color: str):
        """Apply a new fill color to shapes in a cloned group element.

        This recolors the main shapes while preserving shadows and decorative elements.

        Args:
            slide: Target slide (for accessing shape objects if needed)
            cloned_element: The cloned XML element
            new_color: New color as hex string (e.g., "FF0000")
        """
        from lxml import etree

        ns = {
            'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
            'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
        }

        # Find all solidFill elements in the cloned group
        for solid_fill in cloned_element.findall('.//a:solidFill', ns):
            # Get the srgbClr child if it exists
            srgb = solid_fill.find('a:srgbClr', ns)
            if srgb is not None:
                current_val = srgb.get('val', '').upper()
                # Skip black, white, and very light colors (likely shadows/highlights)
                if current_val not in ('000000', 'FFFFFF', '') and not current_val.startswith('D'):
                    # This is likely a main fill color - replace it
                    srgb.set('val', new_color.upper().lstrip('#'))

        # Also handle gradient fills - recolor the gradient stops
        for gs_lst in cloned_element.findall('.//a:gsLst', ns):
            for gs in gs_lst.findall('a:gs', ns):
                srgb = gs.find('a:srgbClr', ns)
                if srgb is not None:
                    current_val = srgb.get('val', '').upper()
                    # Skip very light/dark colors
                    if current_val not in ('000000', 'FFFFFF', '') and not current_val.startswith('D'):
                        srgb.set('val', new_color.upper().lstrip('#'))

    def _apply_theme_color_to_callout(self, cloned_element, stage_color: str):
        """Apply theme color to callout elements (circles, text, icons).

        This updates both shape fills and text colors to match the stage color.
        Works generically across all template styles.

        Args:
            cloned_element: The cloned XML element (callout group)
            stage_color: The stage color as hex string (e.g., "FF0000")
        """
        from lxml import etree

        ns = {
            'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
            'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
        }

        new_color = stage_color.upper().lstrip('#')

        # 1. Update shape fills (circles, bullets, icons)
        for solid_fill in cloned_element.findall('.//p:spPr/a:solidFill', ns):
            srgb = solid_fill.find('a:srgbClr', ns)
            if srgb is not None:
                current_val = srgb.get('val', '').upper()
                # Skip black, white - these are likely intentional
                if current_val not in ('000000', 'FFFFFF', ''):
                    srgb.set('val', new_color)

        # 2. Update text colors (labels, titles in callouts)
        # Find all run properties with solidFill (text coloring)
        for rPr in cloned_element.findall('.//a:rPr', ns):
            solid_fill = rPr.find('a:solidFill', ns)
            if solid_fill is not None:
                srgb = solid_fill.find('a:srgbClr', ns)
                if srgb is not None:
                    current_val = srgb.get('val', '').upper()
                    # Update colored text (not black/white)
                    # Black text (000000) is typically body text - leave it
                    # Colored text is typically the label - update it
                    if current_val not in ('000000', 'FFFFFF', ''):
                        srgb.set('val', new_color)

        # 3. Also check for schemeClr and convert to srgbClr with our color
        for solid_fill in cloned_element.findall('.//a:solidFill', ns):
            scheme_clr = solid_fill.find('a:schemeClr', ns)
            if scheme_clr is not None:
                # Remove scheme color and replace with our RGB color
                solid_fill.remove(scheme_clr)
                srgb_elem = etree.SubElement(solid_fill, '{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr')
                srgb_elem.set('val', new_color)

    def _create_icons(
        self,
        slide,
        template,
        stage_positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
        target_stages: int
    ) -> int:
        """Create icon shapes associated with stages.

        Args:
            slide: The slide to add icons to
            template: The learned template
            stage_positions: List of (position, size) tuples for each stage
            target_stages: Number of stages being generated

        Returns:
            Number of icons created
        """
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.dml.color import RGBColor

        # Get icon components
        icon_comps = [c for c in template.components if c.role == 'icon']
        if not icon_comps:
            return 0

        created = 0

        # Get reference icon dimensions
        ref_icon = icon_comps[0]
        icon_size = min(ref_icon.size[0], ref_icon.size[1]) if ref_icon.size[0] > 0 else 0.3

        # Calculate relative position from stage (based on learned positions)
        # Find which stage the icon was associated with
        if template.layout_rules and hasattr(template.layout_rules, 'start_y'):
            learned_start_y = template.layout_rules.start_y
        else:
            learned_start_y = 2.0

        # Create icons for each stage (or scale appropriately)
        icons_per_stage = len(icon_comps) // max(1, len([c for c in template.components if 'stage_shape' in c.role]))

        for i in range(target_stages):
            if i >= len(stage_positions):
                break

            item = stage_positions[i]
            stage_pos, stage_size = item[0], item[1]

            # Position icon to the left of the funnel, centered on stage
            icon_x = stage_pos[0] - icon_size - 0.3
            icon_y = stage_pos[1] + stage_size[1] / 2 - icon_size / 2

            try:
                # Create a simple circle icon
                icon_shape = slide.shapes.add_shape(
                    MSO_SHAPE.OVAL,
                    Inches(icon_x),
                    Inches(icon_y),
                    Inches(icon_size),
                    Inches(icon_size)
                )

                # Style the icon
                icon_shape.fill.solid()
                icon_shape.fill.fore_color.rgb = RGBColor(100, 100, 100)  # Gray
                icon_shape.line.fill.background()  # No border

                created += 1

            except Exception as e:
                print(f"    Warning: Failed to create icon: {e}")

        if created > 0:
            print(f"[TemplateGenerator] Created {created} icons")

        return created

    def _recolor_gradient(self, gradient_info: Dict[str, Any], new_color: str) -> Dict[str, Any]:
        """
        Recolor a gradient to use a new base color while preserving structure.

        This takes the gradient's structure (angle, direction, alpha values, stop positions)
        and replaces the colors with variations of the new_color.

        Args:
            gradient_info: Original gradient dict with type, angle, stops, etc.
            new_color: New hex color (without #) to use as the base

        Returns:
            New gradient dict with updated colors
        """
        if not gradient_info or not new_color:
            return gradient_info

        import copy
        from color_language import Color

        # Deep copy to avoid modifying original
        new_gradient = copy.deepcopy(gradient_info)

        # Parse the new color
        try:
            base = Color(new_color)
        except:
            return gradient_info

        # Update stops with color variations based on the new color
        stops = new_gradient.get('stops', [])
        if not stops:
            return new_gradient

        for i, stop in enumerate(stops):
            # Calculate lightness variation based on stop position
            # First stop: base color, later stops: darker
            position = stop.get('position', i / max(len(stops) - 1, 1))

            # Darken towards end of gradient (typical gradient pattern)
            lightness_adjust = -15 * position  # Up to 15% darker at end

            new_stop_color = base.transform(
                lightness_add=lightness_adjust
            )
            stop['color'] = new_stop_color.hex_value
            # Preserve alpha if present

        return new_gradient

    def _get_colors(self, colors: List[str], palette: List[str], count: int) -> List[str]:
        """Get colors for stages."""
        if colors:
            return self._interpolate_colors(colors, count)
        elif palette:
            return self._interpolate_colors(palette, count)
        else:
            return ['4472C4'] * count

    def _get_compatible_shapes(self, template_type: str, role: str = None, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Get shapes from the database that are compatible with the given template type.

        Args:
            template_type: The template type (e.g., 'funnel', 'process_horizontal')
            role: Optional role filter (e.g., 'stage_shape', 'connector')
            limit: Maximum number of shapes to return

        Returns:
            List of compatible shape dictionaries sorted by compatibility score
        """
        conn = self.db._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shapes ORDER BY created_at DESC LIMIT ?", (limit * 3,))

            shapes = []
            for row in cursor.fetchall():
                import json
                builder_config = json.loads(row['builder_config']) if row['builder_config'] else {}

                # Get applicability from builder_config or auto-detect
                if 'applicability' in builder_config:
                    applicability = ShapeApplicability.from_dict(builder_config['applicability'])
                else:
                    applicability = detect_shape_applicability(
                        shape_type=row['type'] or '',
                        auto_shape_type=builder_config.get('auto_shape_type', ''),
                        source_template=builder_config.get('source_template', ''),
                        is_custom=builder_config.get('is_custom', False)
                    )

                # Check compatibility
                score = applicability.get_compatibility_score(template_type)
                if score > 0.3:  # Minimum compatibility threshold
                    shape_data = {
                        'id': row['id'],
                        'name': row['name'],
                        'type': row['type'],
                        'category': row['category'],
                        'svg_path': row['svg_path'],
                        'points': json.loads(row['points']) if row['points'] else None,
                        'builder_config': builder_config,
                        'applicability': applicability,
                        'compatibility_score': score,
                    }

                    # Filter by role if specified
                    if role:
                        shape_role = builder_config.get('meta_tags', {}).get('role', '')
                        if shape_role and role not in shape_role:
                            continue

                    shapes.append(shape_data)

            # Sort by compatibility score (highest first)
            shapes.sort(key=lambda x: x['compatibility_score'], reverse=True)

            # Log shape selection
            if shapes:
                print(f"[ShapeSelection] Found {len(shapes)} compatible shapes for {template_type}")
                for s in shapes[:3]:
                    print(f"  - {s['name']} (score: {s['compatibility_score']:.2f})")

            return shapes[:limit]
        finally:
            conn.close()

    def _log_shape_selection(self, template_type: str, selected_shapes: List[str], reason: str = ""):
        """Log which shapes were selected for a generation."""
        import logging
        logging.info(f"[Generation] Template: {template_type}")
        logging.info(f"[Generation] Selected shapes: {selected_shapes}")
        if reason:
            logging.info(f"[Generation] Reason: {reason}")

    def _apply_constraints(
        self,
        sub_shapes: List[Dict[str, Any]],
        constraints: List[Dict[str, Any]],
        adjusted_size: Tuple[float, float],
        orig_size: Tuple[float, float],
        adjusted_pos: Tuple[float, float] = None,
        orig_pos: Tuple[float, float] = None
    ) -> List[Dict[str, Any]]:
        """
        Position sub-shapes respecting geometric constraints using delta-based positioning.

        Uses absolute positions when available for accurate sub-shape placement:
        1. Calculate position delta (how much the component moved)
        2. Apply delta to each sub-shape's absolute position
        3. Scale sizes proportionally
        4. Apply constraints to override positions where needed

        Args:
            sub_shapes: List of sub-shape dictionaries
            constraints: List of GeometryConstraint dictionaries
            adjusted_size: Target (width, height) for the stage
            orig_size: Original (width, height) of the stage
            adjusted_pos: Target (x, y) position for the stage
            orig_pos: Original (x, y) position of the component

        Returns:
            List of sub-shapes with computed 'left', 'top', 'width', 'height' fields
        """
        if not sub_shapes:
            return []

        # Calculate scale factors for SIZE
        scale_w = adjusted_size[0] / orig_size[0] if orig_size[0] > 0 else 1.0
        scale_h = adjusted_size[1] / orig_size[1] if orig_size[1] > 0 else 1.0

        # Calculate position delta (how much the component moved)
        # If positions not provided, fall back to scaled offsets
        use_delta = adjusted_pos is not None and orig_pos is not None
        if use_delta:
            delta_x = adjusted_pos[0] - orig_pos[0]
            delta_y = adjusted_pos[1] - orig_pos[1]

        # For legacy offsets (no abs_x/abs_y), normalize so minimum offset is 0
        # This ensures the visual bounds align with adjusted_pos
        # (Legacy offsets may be negative if relative to rep position, not bounding box)
        has_abs_positions = all('abs_x' in ss and 'abs_y' in ss for ss in sub_shapes)
        if not has_abs_positions and sub_shapes:
            min_offset_x = min(ss.get('offset_x', 0) for ss in sub_shapes)
            min_offset_y = min(ss.get('offset_y', 0) for ss in sub_shapes)
        else:
            min_offset_x = 0
            min_offset_y = 0

        # First pass: Apply delta-based or proportional positioning
        positioned = []
        for ss in sub_shapes:
            orig_width = ss.get('width', 0)
            orig_height = ss.get('height', 0)

            if use_delta and 'abs_x' in ss and 'abs_y' in ss:
                # Calculate relative offset from component's original position
                # This is the sub-shape's offset within the component's bounding box
                rel_offset_x = ss['abs_x'] - orig_pos[0]
                rel_offset_y = ss['abs_y'] - orig_pos[1]

                # Scale the relative offset by the component's scale factors
                # This ensures sub-shapes maintain proper proportional positions
                # when the component is scaled (e.g., from 1.9" to 1.57" height)
                left = rel_offset_x * scale_w
                top = rel_offset_y * scale_h
            else:
                # Fallback: scaled offset positioning (legacy behavior)
                # Normalize offsets so minimum is 0 (aligns visual top with adjusted_pos)
                orig_offset_x = ss.get('offset_x', 0) - min_offset_x
                orig_offset_y = ss.get('offset_y', 0) - min_offset_y
                left = orig_offset_x * scale_w
                top = orig_offset_y * scale_h

            pos = {
                'left': left,
                'top': top,
                'width': orig_width * scale_w,
                'height': orig_height * scale_h,
            }

            # Merge with original sub_shape data
            positioned.append({**ss, **pos})

        if not constraints:
            return positioned

        # Second pass: Apply constraints (overrides scaling where needed)
        # Higher priority constraints are processed last (to take precedence)
        sorted_constraints = sorted(constraints, key=lambda c: c.get('priority', 1))

        for c in sorted_constraints:
            src_idx = c.get('source_idx', -1)
            tgt_idx = c.get('target_idx', -1)

            # Validate indices
            if src_idx < 0 or src_idx >= len(positioned):
                continue
            if tgt_idx < 0 or tgt_idx >= len(positioned):
                continue

            src = positioned[src_idx]
            tgt = positioned[tgt_idx]
            ctype = c.get('constraint_type', '')
            src_edge = c.get('source_edge', '')
            tgt_edge = c.get('target_edge', '')
            gap_value = c.get('value', 0.0)

            if ctype == ConstraintType.EDGE_ALIGN:
                # Make edges match exactly
                if src_edge == ConstraintEdge.LEFT and tgt_edge == ConstraintEdge.LEFT:
                    tgt['left'] = src['left']
                elif src_edge == ConstraintEdge.RIGHT and tgt_edge == ConstraintEdge.RIGHT:
                    # Align right edges
                    src_right = src['left'] + src['width']
                    tgt['left'] = src_right - tgt['width']
                elif src_edge == ConstraintEdge.TOP and tgt_edge == ConstraintEdge.TOP:
                    tgt['top'] = src['top']
                elif src_edge == ConstraintEdge.BOTTOM and tgt_edge == ConstraintEdge.BOTTOM:
                    src_bottom = src['top'] + src['height']
                    tgt['top'] = src_bottom - tgt['height']
                elif src_edge == ConstraintEdge.CENTER_X and tgt_edge == ConstraintEdge.CENTER_X:
                    src_center_x = src['left'] + src['width'] / 2
                    tgt['left'] = src_center_x - tgt['width'] / 2
                elif src_edge == ConstraintEdge.CENTER_Y and tgt_edge == ConstraintEdge.CENTER_Y:
                    src_center_y = src['top'] + src['height'] / 2
                    tgt['top'] = src_center_y - tgt['height'] / 2

            elif ctype == ConstraintType.EDGE_TOUCH:
                # Make shapes touch (no gap between edges)
                if src_edge == ConstraintEdge.RIGHT and tgt_edge == ConstraintEdge.LEFT:
                    tgt['left'] = src['left'] + src['width']
                elif src_edge == ConstraintEdge.LEFT and tgt_edge == ConstraintEdge.RIGHT:
                    tgt['left'] = src['left'] - tgt['width']
                elif src_edge == ConstraintEdge.BOTTOM and tgt_edge == ConstraintEdge.TOP:
                    tgt['top'] = src['top'] + src['height']
                elif src_edge == ConstraintEdge.TOP and tgt_edge == ConstraintEdge.BOTTOM:
                    tgt['top'] = src['top'] - tgt['height']

            elif ctype == ConstraintType.FIXED_GAP:
                # Maintain fixed gap (NOT scaled - this is the key difference)
                if src_edge == ConstraintEdge.RIGHT and tgt_edge == ConstraintEdge.LEFT:
                    tgt['left'] = src['left'] + src['width'] + gap_value
                elif src_edge == ConstraintEdge.LEFT and tgt_edge == ConstraintEdge.RIGHT:
                    tgt['left'] = src['left'] - tgt['width'] - gap_value
                elif src_edge == ConstraintEdge.BOTTOM and tgt_edge == ConstraintEdge.TOP:
                    tgt['top'] = src['top'] + src['height'] + gap_value
                elif src_edge == ConstraintEdge.TOP and tgt_edge == ConstraintEdge.BOTTOM:
                    tgt['top'] = src['top'] - tgt['height'] - gap_value

            elif ctype == ConstraintType.SAME_WIDTH:
                tgt['width'] = src['width']

            elif ctype == ConstraintType.SAME_HEIGHT:
                tgt['height'] = src['height']

            elif ctype == ConstraintType.CENTER_WITHIN:
                # Center target within source bounds
                src_center_x = src['left'] + src['width'] / 2
                src_center_y = src['top'] + src['height'] / 2
                tgt['left'] = src_center_x - tgt['width'] / 2
                tgt['top'] = src_center_y - tgt['height'] / 2

        # Log constraint application for debugging
        if constraints:
            print(f"    [Constraints] Applied {len(constraints)} constraints to {len(positioned)} shapes")

        return positioned

    def _generate_funnel(self, template, labels, output_path, colors, title,
                         text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate funnel diagram."""
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches, Pt
        from recreate_pptx import (
            create_freeform_from_points, create_freeform_with_curves,
            apply_all_effects, scale_text_zones, create_all_text_zones
        )
        from pptx import Presentation as PptxPresentation

        prs, slide = self._create_presentation()
        rules = template.layout_rules
        target_stages = len(labels)

        # === CLONE-BASED APPROACH: Load source PPTX for shape cloning ===
        # This preserves exact XML geometry instead of recreating from stored coordinates
        source_stage_groups = []
        source_pptx_path = getattr(template, 'source_pptx', None)
        source_slide_num = getattr(template, 'source_slide', 1)

        # Try multiple locations for source PPTX (handle relative paths)
        resolved_source_path = None
        if source_pptx_path:
            candidates = [
                Path(source_pptx_path),  # As-is
                Path(__file__).parent.parent / source_pptx_path,  # Relative to project root
                Path(source_pptx_path).resolve(),  # Absolute
            ]
            for candidate in candidates:
                if candidate.exists():
                    resolved_source_path = candidate
                    break

        # Track source geometry for nested position calculation
        source_geometry = []

        if resolved_source_path:
            try:
                source_prs = PptxPresentation(str(resolved_source_path))
                if source_slide_num <= len(source_prs.slides):
                    source_slide_obj = source_prs.slides[source_slide_num - 1]
                    source_stage_groups = self._find_stage_groups(source_slide_obj)
                    print(f"[ShapeCloning] Found {len(source_stage_groups)} stage groups in source PPTX")

                    # Extract inner/outer geometry for geometric chaining
                    if source_stage_groups:
                        source_geometry = self._extract_stage_geometry(source_stage_groups)
                        print(f"[GeometryChaining] Extracted geometry from {len(source_geometry)} source stages")
                        for idx, geo in enumerate(source_geometry):
                            print(f"    Source {idx+1}: outer={geo['outer']:.2f}\", inner={geo['inner']:.2f}\", ratio={geo['ratio']:.3f}")
                else:
                    print(f"[ShapeCloning] Source slide {source_slide_num} not found")
            except Exception as e:
                print(f"[ShapeCloning] Failed to load source PPTX: {e}")
        else:
            print(f"[ShapeCloning] Source PPTX not available, falling back to shape recreation")

        # Check scaling rules from design language (if available)
        if hasattr(template, 'design_language') and template.design_language:
            dl = template.design_language
            scaling_rules = getattr(dl, 'scaling_rules', None)
            if scaling_rules:
                min_stages = scaling_rules.get('min_stages', 2)
                max_stages = scaling_rules.get('max_stages', 8)
                if target_stages < min_stages:
                    print(f"[ScalingWarning] Template works best with {min_stages}+ stages, you requested {target_stages}")
                if target_stages > max_stages:
                    print(f"[ScalingWarning] Template may look crowded with {target_stages} stages (max recommended: {max_stages})")

        # Collect stage shapes organized by position type
        # This enables position-specific geometry (e.g., last stage has converging bottom)
        all_stage_shapes = [c for c in template.components if c.role.startswith('stage_shape')]
        position_shapes = {
            'first': [],
            'middle': [],
            'last': [],
        }
        for c in all_stage_shapes:
            pos_type = getattr(c, 'position_type', 'middle')
            if c.role == 'stage_shape_first':
                position_shapes['first'].append(c)
            elif c.role == 'stage_shape_last':
                position_shapes['last'].append(c)
            else:
                position_shapes['middle'].append(c)

        # Log position-specific shapes found
        print(f"[PositionShapes] Found: first={len(position_shapes['first'])}, "
              f"middle={len(position_shapes['middle'])}, last={len(position_shapes['last'])}")

        # Fallback: if no middle shapes, use all shapes as middle
        if not position_shapes['middle']:
            position_shapes['middle'] = all_stage_shapes

        stage_shapes = all_stage_shapes  # Keep for compatibility checks

        # Filter stage shapes by applicability for funnel template
        compatible_shapes = []
        for shape in stage_shapes:
            # Check if shape has applicability info
            auto_shape = getattr(shape, 'auto_shape_type', '') or ''
            applicability = detect_shape_applicability(
                shape_type=getattr(shape, 'shape_type', 'freeform'),
                auto_shape_type=auto_shape,
                source_template=template.template_type,
                is_custom=getattr(shape, 'is_custom', True)
            )
            if applicability.is_compatible_with('funnel'):
                compatible_shapes.append(shape)
            else:
                print(f"[ShapeFilter] Excluded {auto_shape} from funnel (incompatible)")

        # Use compatible shapes if available, otherwise fall back to original
        if compatible_shapes:
            stage_shapes = compatible_shapes
            print(f"[ShapeFilter] Using {len(stage_shapes)} compatible shapes for funnel")
        elif stage_shapes:
            print(f"[ShapeFilter] Warning: No compatible shapes found, using {len(stage_shapes)} original shapes")

        if not stage_shapes:
            raise ValueError("No stage shapes found in template")

        base_shape = stage_shapes[0]

        # Use geometric chaining for hollow/nested shapes when source geometry is available
        # This ensures proper nesting: each stage's outer = previous stage's inner
        use_nested_positions = (
            source_geometry and
            len(source_geometry) >= 2 and
            target_stages != len(source_geometry)  # Only chain when stage count differs
        )

        if use_nested_positions:
            # Get learned positioning parameters
            center_x = getattr(rules, 'learned_center_x', None) or 6.66
            stage_gaps = getattr(rules, 'stage_gaps', [])

            # Determine start_y for nested positions
            # If source has a cap (first stage with ratio ≈ 1.0) and we're generating fewer stages,
            # the hollow stages should start at the SECOND source stage's Y position (inside/below cap)
            has_cap = (len(source_geometry) > 1 and source_geometry[0].get('ratio', 0) > 0.95)
            if has_cap and target_stages < len(source_geometry):
                # Use second source stage's Y (first hollow stage position)
                start_y = source_geometry[1]['y']
            else:
                start_y = getattr(rules, 'start_y', None) or source_geometry[0]['y']

            print(f"[GeometryChaining] Using nested positions for {target_stages} stages")
            nested_positions = self._calculate_nested_positions(
                source_geometry, target_stages, start_y, center_x, stage_gaps
            )

            # Convert nested positions to standard format: [(pos, size, source_info), ...]
            new_positions = []
            for np in nested_positions:
                source_info = {
                    'source_type': 'nested',
                    'source_idx': np['source_idx'],
                    'source_size': (np['outer'], np['size'][1]),
                    'nested_outer': np['outer'],
                    'nested_inner': np['inner'],
                    'nested_scale': np['scale']
                }
                new_positions.append((np['pos'], np['size'], source_info))

            # Log the nested geometry
            for i, np in enumerate(nested_positions):
                print(f"    Stage {i+1}: outer={np['outer']:.2f}\", inner={np['inner']:.2f}\" (from source {np['source_idx']+1})")
        else:
            # Standard position calculation (for matching stage counts or non-hollow shapes)
            new_positions = self._calculate_positions(
                rules, target_stages,
                text_zones=text_zones,
                position_shapes=position_shapes
            )

        # Validate geometry and print warnings
        geometry_warnings = self.validate_geometry(new_positions, rules)
        if geometry_warnings:
            print(f"[TemplateGenerator] Geometry validation warnings:")
            for warning in geometry_warnings:
                print(f"    [!] {warning}")

        stage_colors = self._get_colors(colors, rules.color_palette, target_stages)

        # Calculate vertical offset and scaling if text zones are present
        # to prevent funnel from overlapping with title/subtitle and going off-slide
        y_offset = 0.0
        y_scale = 1.0
        slide_height = 7.5
        slide_width = 13.333

        if text_zones:
            header_bottom = 0.0
            sidebar_left = slide_width  # Start with full width

            for zone in text_zones:
                if zone.get('zone_type') in ('title', 'subtitle'):
                    zone_bottom = zone.get('y', 0) + zone.get('height', 0)
                    header_bottom = max(header_bottom, zone_bottom)
                if zone.get('zone_type') == 'freeform' and zone.get('x', 0) > 8:  # Sidebar on right
                    sidebar_left = min(sidebar_left, zone.get('x', slide_width))

            # Calculate available vertical space
            if new_positions and header_bottom > 0:
                first_stage_y = new_positions[0][0][1]
                last_stage = new_positions[-1]
                last_stage_bottom = last_stage[0][1] + last_stage[1][1]
                original_funnel_height = last_stage_bottom - first_stage_y

                # Required space starts after header with gap
                required_start = header_bottom + 0.3
                required_end = slide_height - 0.3  # Leave margin at bottom
                available_height = required_end - required_start

                # Calculate offset
                if first_stage_y < required_start:
                    y_offset = required_start - first_stage_y

                # Check if funnel fits after offset
                new_bottom = last_stage_bottom + y_offset
                if new_bottom > required_end:
                    # Need to scale down the funnel vertically
                    y_scale = available_height / original_funnel_height
                    y_offset = required_start - first_stage_y  # Recalculate with scaling
                    print(f"[TemplateGenerator] Scaling funnel to {y_scale:.2f}x to fit available space")

                if y_offset > 0:
                    print(f"[TemplateGenerator] Offsetting funnel by {y_offset:.2f}\" to avoid text zone overlap")

        # Calculate the reference y for scaling (first stage y position)
        first_stage_y = new_positions[0][0][1] if new_positions else 0

        # === CLONE THE CAP (decorative top disc) when generating fewer stages ===
        # The cap is the first source stage with inner/outer ratio ≈ 1.0 (solid disc, not hollow)
        # It should be cloned as a visual element but NOT counted as a labeled stage
        cap_cloned = False
        if (source_stage_groups and source_geometry and
            target_stages < len(source_stage_groups) and
            len(source_geometry) > 0 and source_geometry[0].get('ratio', 0) > 0.95):

            cap_group = source_stage_groups[0]
            cap_geo = source_geometry[0]

            # Cap position: at its original Y, adjusted by y_offset
            cap_orig_y = cap_geo['y']
            cap_adjusted_y = cap_orig_y + y_offset

            # Calculate offset from original position
            cap_orig_x = cap_group.left / 914400
            cap_x = new_positions[0][0][0]  # Use same X as first hollow stage (centered)

            # The cap's width should match the first hollow stage's outer width
            first_hollow_outer = new_positions[0][1][0] if new_positions else cap_geo['outer']
            cap_scale_w = first_hollow_outer / cap_geo['outer']
            cap_scale_h = y_scale

            offset_x = cap_x - cap_orig_x
            offset_y = cap_adjusted_y - cap_orig_y

            # Clone the cap
            cloned_cap = self._clone_group_shape(
                slide, cap_group, offset_x, offset_y,
                target_width=first_hollow_outer,
                target_height=cap_geo['height'] * cap_scale_h
            )

            if cloned_cap is not None:
                # Apply the first stage's color to the cap
                cap_color = stage_colors[0] if stage_colors else None
                if cap_color:
                    self._apply_color_to_cloned_group(slide, cloned_cap, cap_color)
                cap_cloned = True
                print(f"    [Cap] Cloned decorative top disc (scale: {cap_scale_w:.2f}x{cap_scale_h:.2f})")

        for i, item in enumerate(new_positions):
            # Unpack position data (pos, size, source_info)
            pos, size = item[0], item[1]
            source_info = item[2] if len(item) > 2 else None

            # Apply vertical offset and scaling to avoid text zone overlap
            # Scale relative to first stage position
            relative_y = pos[1] - first_stage_y
            scaled_relative_y = relative_y * y_scale
            adjusted_y = first_stage_y + y_offset + scaled_relative_y
            adjusted_size_h = size[1] * y_scale

            adjusted_pos = (pos[0], adjusted_y)
            adjusted_size = (size[0], adjusted_size_h)

            # Select source shape using source_info from _calculate_positions
            # This ensures consistent shape selection between position calculation and generation
            if source_info and source_info.get('source_type'):
                src_type = source_info['source_type']
                src_idx = source_info.get('source_idx', 0)
                if src_type == 'first' and position_shapes.get('first'):
                    source_shape = position_shapes['first'][src_idx]
                elif src_type == 'last' and position_shapes.get('last'):
                    source_shape = position_shapes['last'][src_idx]
                elif src_type == 'middle' and position_shapes.get('middle'):
                    middle_shapes = position_shapes['middle']
                    if src_idx < len(middle_shapes):
                        source_shape = middle_shapes[src_idx]
                    else:
                        source_shape = middle_shapes[-1] if middle_shapes else stage_shapes[0]
                else:
                    source_shape = stage_shapes[i % len(stage_shapes)]
            else:
                # Fallback: legacy selection for backward compatibility
                if i == 0 and position_shapes.get('first'):
                    source_shape = position_shapes['first'][0]
                elif i == target_stages - 1 and position_shapes.get('last'):
                    source_shape = position_shapes['last'][0]
                elif position_shapes.get('middle'):
                    middle_shapes = position_shapes['middle']
                    num_middle = len(middle_shapes)
                    if num_middle == 1:
                        source_shape = middle_shapes[0]
                    else:
                        orig_idx_float = i * (num_middle - 1) / max(target_stages - 1, 1)
                        middle_idx = round(orig_idx_float)
                        middle_idx = max(0, min(middle_idx, num_middle - 1))
                        source_shape = middle_shapes[middle_idx]
                else:
                    source_shape = stage_shapes[i % len(stage_shapes)]

            color = stage_colors[i] if i < len(stage_colors) else stage_colors[-1]
            shapes_created = 0

            # === CLONE-BASED APPROACH: Try to clone from source PPTX first ===
            # This preserves exact XML geometry (hollow shapes, gradients, effects)
            cloned_successfully = False
            if source_stage_groups:
                # Select which source stage to clone based on output index
                source_idx = self._select_source_stage(i, target_stages, len(source_stage_groups))
                if source_idx < len(source_stage_groups):
                    source_group = source_stage_groups[source_idx]

                    # Calculate offset from original source position to target position
                    orig_x = source_group.left / 914400  # EMU to inches
                    orig_y = source_group.top / 914400
                    orig_w = source_group.width / 914400
                    orig_h = source_group.height / 914400
                    offset_x = adjusted_pos[0] - orig_x
                    offset_y = adjusted_pos[1] - orig_y

                    # Calculate scale factors for logging
                    scale_w = adjusted_size[0] / orig_w if orig_w > 0 else 1.0
                    scale_h = adjusted_size[1] / orig_h if orig_h > 0 else 1.0

                    # Clone the group shape with position offset AND target size (for scaling)
                    cloned_element = self._clone_group_shape(
                        slide, source_group, offset_x, offset_y,
                        target_width=adjusted_size[0],
                        target_height=adjusted_size[1]
                    )

                    if cloned_element is not None:
                        # Apply color theme to the cloned shape
                        self._apply_color_to_cloned_group(slide, cloned_element, color)
                        cloned_successfully = True
                        print(f"    [Stage {i+1}] Cloned from source stage {source_idx+1} "
                              f"(scale: {scale_w:.2f}x{scale_h:.2f}, offset: {offset_x:.2f}, {offset_y:.2f})")

            # === FALLBACK: Recreation logic (only if cloning failed or not available) ===
            if not cloned_successfully:
                # Check if source_shape has composite sub_shapes (multiple overlapping shapes per stage)
                sub_shapes = getattr(source_shape, 'sub_shapes', []) or []

                if sub_shapes:
                    # Create ALL sub_shapes to recreate the full visual composite
                    # Get original size for scaling reference
                    # Use source_info['source_size'] when available for consistent scale factors
                    if source_info and source_info.get('source_size'):
                        orig_size = source_info['source_size']
                    else:
                        orig_size = (
                            source_shape.size[0] if source_shape.size[0] > 0 else 1,
                            source_shape.size[1] if source_shape.size[1] > 0 else 1
                        )

                    # Get original position for delta-based positioning
                    # This allows accurate sub-shape placement when generating at different stage counts
                    builder_config = getattr(source_shape, 'builder_config', {}) or {}
                    orig_pos = builder_config.get('orig_position', source_shape.position)

                    # Get geometry constraints for this stage
                    geometry_constraints = getattr(source_shape, 'geometry_constraints', []) or []

                    # Apply constraint-aware positioning with delta-based placement
                    # This ensures sub-shapes maintain their exact relative layout when component moves
                    positioned_shapes = self._apply_constraints(
                        sub_shapes,
                        geometry_constraints,
                        adjusted_size,
                        orig_size,
                        adjusted_pos,  # New: target position for delta calculation
                        orig_pos       # New: original position for delta calculation
                    )

                    # Get the representative's original fill color - this identifies the "main" sub_shape
                    rep_color = (getattr(source_shape, 'fill_color', '') or '').upper()

                    # Collect shapes to group them together (matching original PPTX structure)
                    stage_shapes_created = []

                    for ss in positioned_shapes:
                        ss_path_data = ss.get('path_data')
                        ss_points = ss.get('points', [])
                        ss_color = ss.get('fill_color', '')
                        ss_opacity = ss.get('opacity', 1.0)

                        # Get constraint-computed positions (relative to stage origin)
                        ss_left = adjusted_pos[0] + ss.get('left', 0)
                        ss_top = adjusted_pos[1] + ss.get('top', 0)
                        ss_width = ss.get('width', adjusted_size[0])
                        ss_height = ss.get('height', adjusted_size[1])

                        # Determine fill color using relative color transformation:
                        # - Main shape: apply new stage color
                        # - Decorative with color_offset: transform relative to new color
                        # - Black/white/empty: keep as-is (shadows, highlights)
                        # - Other: fallback to original color
                        if ss.get('is_main_shape', False):
                            # Main shape - apply the new stage color
                            fill = color
                        elif ss.get('color_offset'):
                            # Decorative shape with color relationship - transform relative to new color
                            from enhanced_extraction import apply_color_offset
                            try:
                                fill = apply_color_offset(color, ss['color_offset'])
                            except Exception:
                                fill = ss_color  # Fallback to original
                        elif ss_color.upper() in ('000000', 'FFFFFF', ''):
                            # Black/white/empty - keep as-is (shadows, highlights)
                            fill = ss_color
                        else:
                            # Fallback to original color
                            fill = ss_color

                        new_shape = None
                        if ss_path_data:
                            new_shape = create_freeform_with_curves(
                                slide,
                                ss_path_data,
                                Inches(ss_left),
                                Inches(ss_top),
                                Inches(ss_width),
                                Inches(ss_height),
                                fill_color=fill,
                                opacity=ss_opacity
                            )
                        elif ss_points:
                            new_shape = create_freeform_from_points(
                                slide, ss_points,
                                Inches(ss_left), Inches(ss_top),
                                Inches(ss_width), Inches(ss_height),
                                fill
                            )
                        else:
                            # No path data - check if parent is an auto_shape
                            auto_type = ss.get('auto_shape_type') or getattr(source_shape, 'auto_shape_type', None)
                            if auto_type:
                                # Create auto-shape
                                from pptx.enum.shapes import MSO_SHAPE
                                shape_enum = getattr(MSO_SHAPE, auto_type, None)
                                if shape_enum:
                                    new_shape = slide.shapes.add_shape(
                                        shape_enum,
                                        Inches(ss_left), Inches(ss_top),
                                        Inches(ss_width), Inches(ss_height)
                                    )
                                    # Apply fill
                                    new_shape.fill.solid()
                                    try:
                                        from pptx.dml.color import RGBColor
                                        new_shape.fill.fore_color.rgb = RGBColor.from_string(fill.lstrip('#'))
                                    except Exception:
                                        pass
                                    # Remove outline
                                    new_shape.line.fill.background()

                        if new_shape:
                            # Apply gradient if this sub-shape has gradient info
                            ss_gradient = ss.get('gradient_info')
                            if ss_gradient:
                                from recreate_pptx import apply_gradient_fill
                                # Recolor gradient with themed stage color
                                themed_gradient = self._recolor_gradient(ss_gradient, color)
                                apply_gradient_fill(new_shape, themed_gradient)

                            stage_shapes_created.append(new_shape)
                            shapes_created += 1

                    # Group sub-shapes together to match original PPTX structure
                    if len(stage_shapes_created) > 1:
                        try:
                            # IMPORTANT: Original PPTX groups may have bounds larger than their child shapes
                            # (e.g., group at y=1.99 but first shape at y=2.19, creating 0.20" padding)
                            # add_group_shape() computes bounds from shapes, losing this padding.
                            # To preserve original bounds, add invisible anchor shapes at corners.

                            # Calculate actual shape bounds
                            shape_min_x = min(s.left for s in stage_shapes_created) / 914400
                            shape_min_y = min(s.top for s in stage_shapes_created) / 914400
                            shape_max_x = max((s.left + s.width) for s in stage_shapes_created) / 914400
                            shape_max_y = max((s.top + s.height) for s in stage_shapes_created) / 914400

                            # Intended group bounds from adjusted_pos/size
                            group_min_x = adjusted_pos[0]
                            group_min_y = adjusted_pos[1]
                            group_max_x = adjusted_pos[0] + adjusted_size[0]
                            group_max_y = adjusted_pos[1] + adjusted_size[1]

                            # Check if we need top-left anchor (padding at top/left)
                            needs_tl_anchor = (shape_min_x - group_min_x > 0.01 or
                                              shape_min_y - group_min_y > 0.01)

                            # Check if we need bottom-right anchor (padding at bottom/right)
                            needs_br_anchor = (group_max_x - shape_max_x > 0.01 or
                                              group_max_y - shape_max_y > 0.01)

                            if needs_tl_anchor:
                                # Add invisible anchor at top-left of intended group bounds
                                from pptx.enum.shapes import MSO_SHAPE
                                anchor_tl = slide.shapes.add_shape(
                                    MSO_SHAPE.RECTANGLE,
                                    Inches(group_min_x), Inches(group_min_y),
                                    Inches(0.01), Inches(0.01)
                                )
                                anchor_tl.fill.background()  # No fill
                                anchor_tl.line.fill.background()  # No line
                                stage_shapes_created.insert(0, anchor_tl)

                            if needs_br_anchor:
                                # Add invisible anchor at bottom-right of intended group bounds
                                from pptx.enum.shapes import MSO_SHAPE
                                anchor_br = slide.shapes.add_shape(
                                    MSO_SHAPE.RECTANGLE,
                                    Inches(group_max_x - 0.01), Inches(group_max_y - 0.01),
                                    Inches(0.01), Inches(0.01)
                                )
                                anchor_br.fill.background()  # No fill
                                anchor_br.line.fill.background()  # No line
                                stage_shapes_created.append(anchor_br)

                            slide.shapes.add_group_shape(stage_shapes_created)
                        except Exception as e:
                            # If grouping fails, shapes remain ungrouped (still valid)
                            pass

                    if shapes_created > 0:
                        print(f"    [Stage {i+1}] Created composite with {shapes_created} shapes (constraints: {len(geometry_constraints)})")

                else:
                    # Fallback: single shape per stage (old behavior)
                    new_shape = None

                    # Priority 1: Use curve-aware path_data if available (preserves Bezier curves)
                    if hasattr(base_shape, 'path_data') and base_shape.path_data:
                        # path_data has normalized 0-1 coordinates with full curve info
                        new_shape = create_freeform_with_curves(
                            slide,
                            base_shape.path_data,
                            Inches(adjusted_pos[0]),
                            Inches(adjusted_pos[1]),
                            Inches(adjusted_size[0]),
                            Inches(adjusted_size[1]),
                            fill_color=color
                        )
                        if new_shape:
                            print(f"    [Stage {i+1}] Created with curve-aware path ({len(base_shape.path_data.get('segments', []))} segments)")

                    # Priority 2: Fall back to polygon points (no curve support)
                    if new_shape is None and base_shape.points:
                        # Points may be in local coordinate system (especially for group children)
                        # Need to find the point bounding box and scale to fill the target size
                        points = base_shape.points

                        if points:
                            min_px = min(p[0] for p in points)
                            min_py = min(p[1] for p in points)
                            max_px = max(p[0] for p in points)
                            max_py = max(p[1] for p in points)

                            point_width = max_px - min_px
                            point_height = max_py - min_py

                            # If points are in a tiny coordinate system (< 0.1 inches span),
                            # scale them to fill the target shape size
                            if point_width > 0 and point_height > 0:
                                if point_width < 0.1 or point_height < 0.1:
                                    # Points are normalized/tiny - scale to fill target size
                                    scale_x = adjusted_size[0] / point_width
                                    scale_y_pts = adjusted_size[1] / point_height
                                else:
                                    # Points are in actual inches - scale proportionally
                                    scale_x = adjusted_size[0] / base_shape.size[0] if base_shape.size[0] > 0 else 1
                                    scale_y_pts = adjusted_size[1] / base_shape.size[1] if base_shape.size[1] > 0 else 1

                                # Normalize to origin first, then scale
                                scaled_points = [[(p[0] - min_px) * scale_x, (p[1] - min_py) * scale_y_pts] for p in points]
                            else:
                                scaled_points = points

                            new_shape = create_freeform_from_points(slide, scaled_points,
                                Inches(adjusted_pos[0]), Inches(adjusted_pos[1]), Inches(adjusted_size[0]), Inches(adjusted_size[1]), color)

                # Apply visual effects from the corresponding stage's builder_config
                # Note: new_shape contains the shape created above (either composite or single)
                if new_shape and hasattr(source_shape, 'builder_config') and source_shape.builder_config:
                    # Update builder_config gradient with themed color before applying effects
                    import copy
                    themed_config = copy.deepcopy(source_shape.builder_config)
                    if themed_config.get('gradient'):
                        themed_config['gradient'] = self._recolor_gradient(themed_config['gradient'], color)
                    apply_all_effects(new_shape, themed_config)

        # Add labels using learned layout zones
        # Check label_position to determine label placement strategy
        label_position_setting = getattr(rules, 'label_position', 'right')

        # Get funnel boundaries for overlap prevention
        funnel_left_x = new_positions[0][0][0] if new_positions else 4.0
        funnel_right_x = funnel_left_x + (new_positions[0][1][0] if new_positions else 5.0)

        # Get layout zone positions from rules (or calculate to avoid overlap)
        # Default positions that may cause overlap
        default_label_x = 1.88
        default_label_width = 3.41

        # Ensure labels don't overlap with funnel
        if label_position_setting == 'left':
            # Labels on left - ensure right edge doesn't reach funnel
            max_label_right = funnel_left_x - 0.15  # 0.15" gap
            label_width = min(default_label_width, max_label_right - default_label_x)
            label_width = max(1.5, label_width)  # Minimum 1.5" width
            label_x = max_label_right - label_width
        elif label_position_setting == 'right':
            # Labels on right - start after funnel
            label_x = funnel_right_x + 0.15
            label_width = min(default_label_width, 13.0 - label_x)  # Don't exceed slide width
        elif label_position_setting == 'inside':
            # Labels inside funnel shapes - skip external label creation
            # The labels will be rendered via text in the shapes themselves
            label_x = None  # Signal to skip label creation
            label_width = 0
        else:
            # Default: position to the left with overlap prevention
            max_label_right = funnel_left_x - 0.15
            label_width = min(default_label_width, max_label_right - default_label_x)
            label_width = max(1.5, label_width)
            label_x = max_label_right - label_width

        icon_x = getattr(rules, 'icon_zone_x', 0.76)
        desc_x = label_x if label_x else default_label_x
        desc_width = label_width if label_x else default_label_width
        data_x = getattr(rules, 'data_zone_x', 8.90)
        data_width = getattr(rules, 'data_zone_width', 1.37)

        # Text styling
        label_font_size = getattr(rules, 'label_font_size', 16)
        desc_font_size = getattr(rules, 'desc_font_size', 11)
        data_font_size = getattr(rules, 'data_font_size', 14)
        text_color = RGBColor(45, 56, 71)  # Dark text for readability
        desc_color = RGBColor(120, 120, 120)  # Gray for descriptions

        # Skip external label creation if labels are 'inside'
        if label_position_setting == 'inside':
            # Labels will be rendered inside the funnel shapes
            # Skip icon, label, and description creation
            pass
        else:
            for i, label_text in enumerate(labels):
                if i < len(new_positions):
                    item = new_positions[i]
                    pos, size = item[0], item[1]
                    relative_y = pos[1] - first_stage_y
                    scaled_relative_y = relative_y * y_scale
                    adjusted_y = first_stage_y + y_offset + scaled_relative_y
                    adjusted_size_h = size[1] * y_scale

                    # Get stage color for icon
                    stage_color = stage_colors[i] if i < len(stage_colors) else stage_colors[-1]

                    # === ICON (left side) ===
                    if label_position_setting == 'left':
                        icon_size = 0.79
                        icon_y = adjusted_y + (adjusted_size_h - icon_size) / 2
                        # Position icon to the left of the label
                        icon_actual_x = label_x - icon_size - 0.2 if label_x else icon_x
                        icon_shape = slide.shapes.add_shape(
                            MSO_SHAPE.OVAL, Inches(icon_actual_x), Inches(icon_y),
                            Inches(icon_size), Inches(icon_size))
                        icon_shape.fill.solid()
                        try:
                            icon_shape.fill.fore_color.rgb = RGBColor.from_string(stage_color.lstrip('#'))
                        except:
                            icon_shape.fill.fore_color.rgb = RGBColor(100, 100, 100)
                        icon_shape.line.fill.background()

                    # === MAIN LABEL ===
                    label_height = 0.37
                    label_y = adjusted_y + 0.05
                    textbox = slide.shapes.add_textbox(
                        Inches(label_x), Inches(label_y), Inches(label_width), Inches(label_height))
                    textbox.fill.background()
                    p = textbox.text_frame.paragraphs[0]
                    p.text = label_text
                    p.font.size = Pt(label_font_size)
                    p.font.bold = True
                    p.font.color.rgb = text_color
                    p.alignment = PP_ALIGN.LEFT if label_position_setting == 'left' else PP_ALIGN.RIGHT

                    # === DESCRIPTION (below label) ===
                    desc_height = 0.33
                    desc_y = adjusted_y + 0.45
                    desc_box = slide.shapes.add_textbox(
                        Inches(desc_x), Inches(desc_y), Inches(desc_width), Inches(desc_height))
                    desc_box.fill.background()
                    p_desc = desc_box.text_frame.paragraphs[0]
                    # Use content_map if available, otherwise placeholder
                    desc_key = f'desc_{i+1}'
                    desc_text = content_map.get(desc_key, '') if content_map else ''
                    if not desc_text:
                        desc_text = f'Stage {i+1} description text'
                    p_desc.text = desc_text
                    p_desc.font.size = Pt(desc_font_size)
                    p_desc.font.color.rgb = desc_color
                    p_desc.alignment = PP_ALIGN.LEFT if label_position_setting == 'left' else PP_ALIGN.RIGHT

                    # === DATA LABEL (right side) - only for 'left' position ===
                    if label_position_setting == 'left':
                        data_height = 0.40
                        data_y = adjusted_y + 0.35
                        data_box = slide.shapes.add_textbox(
                            Inches(data_x), Inches(data_y), Inches(data_width), Inches(data_height))
                        data_box.fill.background()
                        p_data = data_box.text_frame.paragraphs[0]
                        # Use content_map if available, otherwise placeholder
                        data_key = f'data_{i+1}'
                        data_text = content_map.get(data_key, '') if content_map else ''
                        if not data_text:
                            data_text = f'{2024 - i}'  # Default year labels
                        p_data.text = data_text
                        p_data.font.size = Pt(data_font_size)
                        p_data.font.bold = True
                        p_data.font.color.rgb = text_color
                        p_data.alignment = PP_ALIGN.RIGHT

        # Build adjusted positions with y_offset and y_scale applied
        # These positions match where shapes are actually rendered
        adjusted_positions = []
        for item in new_positions:
            pos, size = item[0], item[1]
            relative_y = pos[1] - first_stage_y
            scaled_relative_y = relative_y * y_scale
            adj_y = first_stage_y + y_offset + scaled_relative_y
            adj_h = size[1] * y_scale
            adjusted_positions.append(((pos[0], adj_y), (size[0], adj_h)))

        # Apply text zones if available
        if text_zones:
            # Get learned stage count for scaling
            learned_stage_count = len([c for c in template.components if c.role.startswith('stage_shape')])

            # Scale text zones for new stage count
            scaled_zones = scale_text_zones(
                zones=text_zones,
                original_stage_count=learned_stage_count,
                new_stage_count=target_stages,
                new_stage_positions=adjusted_positions,
                slide_width=13.333,
                slide_height=7.5
            )

            # Create text zones on slide
            zones_created = create_all_text_zones(slide, scaled_zones, content_map)
            print(f"[TemplateGenerator] Created {zones_created} text zones")
        else:
            # Fallback: add simple title if no text zones
            self._add_title(slide, title)

        # Note: Connector lines (_create_connector_lines) are disabled because the original
        # template's "connectors" are actually callout box groups, not standalone lines.
        # The callout boxes are created by _create_data_callouts below.

        # Generate data callout boxes (the informational boxes on sides)
        # Use adjusted_positions so callouts align with actual rendered shapes
        callouts_created = self._create_data_callouts(
            slide, template, adjusted_positions, target_stages, labels, stage_colors
        )

        # Icons are now created inline with labels in the correct layout positions
        # (see label generation loop above)
        icons_created = target_stages  # Icons created inline

        prs.save(output_path)
        return output_path

    def _generate_pyramid(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate pyramid diagram (inverted funnel)."""
        # Pyramid uses same logic as funnel but with inverted width progression
        return self._generate_funnel(template, labels, output_path, colors, title, text_zones, content_map)

    def _generate_process_horizontal(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate horizontal process flow with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area (below title/subtitle, left of sidebar)
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate step dimensions based on available space
        spacing = 0.5
        total_spacing = spacing * (target_count - 1)
        arrow_width = 0.4  # Width of arrows between steps
        total_arrows = arrow_width * (target_count - 1)

        available_for_steps = avail_w - total_spacing - total_arrows
        step_width = min(1.8, available_for_steps / target_count)
        step_height = min(1.2, avail_h * 0.4)

        # Center vertically in available space
        start_y = avail_y + (avail_h - step_height) / 2

        # Calculate total width and center horizontally
        total_width = target_count * step_width + (target_count - 1) * (spacing + arrow_width)
        start_x = avail_x + (avail_w - total_width) / 2

        # Build positions list for validation
        base_positions = []
        for i in range(target_count):
            x = start_x + i * (step_width + spacing + arrow_width)
            base_positions.append((x, start_y, step_width, step_height))

        # Validate and adjust positions
        result = layout.calculate_safe_positions(target_count, base_positions)

        if result.adjustments_made:
            print(f"[LayoutManager] Process horizontal adjustments: {', '.join(result.adjustments_made)}")

        # Create shapes at calculated positions
        for i, label in enumerate(labels):
            pos = result.positions[i]
            x, y, w, h = pos

            # Add step shape (rounded rectangle)
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                Inches(w), Inches(h))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Add arrow connector (except for last)
            if i < target_count - 1:
                arrow_x = x + w + spacing * 0.2
                arrow_size = spacing * 0.6
                arrow = slide.shapes.add_shape(
                    MSO_SHAPE.RIGHT_ARROW, Inches(arrow_x), Inches(y + h/3),
                    Inches(arrow_size), Inches(h/3))
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = RGBColor(100, 100, 100)

            # Add label inside step
            textbox = slide.shapes.add_textbox(
                Inches(x + 0.1), Inches(y + h/3),
                Inches(w - 0.2), Inches(h/3))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, min(12, int(12 * result.scale_factor))))
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_process_vertical(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate vertical process flow with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate step dimensions
        arrow_height = 0.3
        spacing = 0.3
        total_arrows = arrow_height * (target_count - 1)
        total_spacing = spacing * (target_count - 1)

        available_for_steps = avail_h - total_arrows - total_spacing
        step_height = min(0.9, available_for_steps / target_count)
        step_width = min(2.5, avail_w * 0.5)

        # Center horizontally
        start_x = avail_x + (avail_w - step_width) / 2
        start_y = avail_y

        # Build positions and validate
        base_positions = []
        for i in range(target_count):
            y = start_y + i * (step_height + spacing + arrow_height)
            base_positions.append((start_x, y, step_width, step_height))

        result = layout.calculate_safe_positions(target_count, base_positions)

        if result.adjustments_made:
            print(f"[LayoutManager] Process vertical adjustments: {', '.join(result.adjustments_made)}")

        for i, label in enumerate(labels):
            pos = result.positions[i]
            x, y, w, h = pos

            # Check bounds
            if y + h > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: Step {i+1} truncated")
                break

            # Add step shape
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                Inches(w), Inches(h))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Add arrow (except last)
            if i < target_count - 1:
                arrow_y = y + h + spacing * 0.3
                arrow = slide.shapes.add_shape(
                    MSO_SHAPE.DOWN_ARROW, Inches(x + w/2 - 0.15), Inches(arrow_y),
                    Inches(0.3), Inches(spacing * 0.6))
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = RGBColor(100, 100, 100)

            # Add label
            textbox = slide.shapes.add_textbox(
                Inches(x + 0.1), Inches(y + h/4),
                Inches(w - 0.2), Inches(h/2))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(12 * result.scale_factor)))
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_timeline(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate timeline diagram with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Check capacity
        capacity = get_template_capacity('timeline')
        if target_count > capacity['max_items']:
            print(f"[LayoutManager] Warning: {target_count} milestones exceeds max {capacity['max_items']}")

        # Calculate axis position (center of available area)
        axis_y = avail_y + avail_h / 2
        axis_start = avail_x + 0.5
        axis_end = avail_x + avail_w - 0.5

        # Reserve space for labels above/below axis
        label_space = 1.2  # Space needed for labels
        if avail_h < label_space * 2 + 0.5:
            # Not enough space, scale down labels
            label_space = (avail_h - 0.5) / 2
            print(f"[LayoutManager] Timeline labels scaled to fit")

        # Draw axis
        axis = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(axis_start), Inches(axis_y),
            Inches(axis_end - axis_start), Inches(0.05))
        axis.fill.solid()
        axis.fill.fore_color.rgb = RGBColor(100, 100, 100)

        # Add milestones
        spacing = (axis_end - axis_start) / (target_count - 1) if target_count > 1 else 0
        marker_size = min(0.35, spacing * 0.3) if spacing > 0 else 0.35

        for i, label in enumerate(labels):
            x = axis_start + i * spacing

            # Milestone marker
            marker = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Inches(x - marker_size/2), Inches(axis_y - marker_size/2),
                Inches(marker_size), Inches(marker_size))
            marker.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            marker.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Label (alternate above/below)
            label_y = axis_y - label_space if i % 2 == 0 else axis_y + 0.3
            label_width = min(1.6, spacing * 0.9) if spacing > 0 else 1.6

            textbox = slide.shapes.add_textbox(
                Inches(x - label_width/2), Inches(label_y), Inches(label_width), Inches(0.8))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(8, min(10, int(10 * (label_width / 1.6)))))
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_cycle(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate cycle/circular diagram with layout-aware positioning."""
        import math
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Check capacity
        capacity = get_template_capacity('cycle')
        if target_count > capacity['max_items']:
            print(f"[LayoutManager] Warning: {target_count} nodes exceeds max {capacity['max_items']}")

        # Calculate center and radius based on available space
        center_x = avail_x + avail_w / 2
        center_y = avail_y + avail_h / 2

        # Account for sidebar by adjusting center if needed
        sidebar_left = layout.get_sidebar_left()
        if sidebar_left < layout.slide_width:
            center_x = avail_x + (sidebar_left - avail_x - 0.5) / 2

        # Calculate radius (fit within available space with margin for labels)
        max_radius = min(avail_w / 2, avail_h / 2) - 0.8  # Leave room for labels
        radius = min(2.5, max_radius)

        # Calculate node size based on count and radius
        arc_length = 2 * math.pi * radius / target_count
        node_size = min(1.0, arc_length * 0.6, radius * 0.4)

        for i, label in enumerate(labels):
            angle = (2 * math.pi * i / target_count) - math.pi / 2  # Start from top
            x = center_x + radius * math.cos(angle) - node_size / 2
            y = center_y + radius * math.sin(angle) - node_size / 2

            # Node
            shape = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Inches(x), Inches(y),
                Inches(node_size), Inches(node_size))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Label (position depends on node position relative to center)
            label_width = min(node_size + 0.4, avail_w / target_count)
            if math.cos(angle) > 0.3:  # Right side
                label_x = x + node_size + 0.1
            elif math.cos(angle) < -0.3:  # Left side
                label_x = x - label_width - 0.1
            else:  # Top or bottom
                label_x = x - 0.2

            if math.sin(angle) > 0:  # Bottom half
                label_y = y + node_size + 0.1
            else:  # Top half
                label_y = y - 0.5

            textbox = slide.shapes.add_textbox(
                Inches(label_x), Inches(label_y),
                Inches(label_width), Inches(0.4))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(8, min(10, int(10 * (node_size / 1.0)))))
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_venn(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate Venn diagram with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = min(len(labels), 3)  # Max 3 circles
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate center based on available space
        center_x = avail_x + avail_w / 2
        center_y = avail_y + avail_h / 2

        # Scale circle size to fit available space
        max_size = min(avail_w * 0.4, avail_h * 0.6)
        circle_size = min(3.5, max_size)

        # Adjust positions based on center and available space
        overlap_factor = 0.6  # How much circles overlap
        offset = circle_size * (1 - overlap_factor / 2)

        if target_count == 2:
            positions = [
                (center_x - offset/2, center_y),
                (center_x + offset/2, center_y)
            ]
        else:  # 3 circles
            positions = [
                (center_x - offset/2, center_y - offset/3),
                (center_x + offset/2, center_y - offset/3),
                (center_x, center_y + offset/2)
            ]

        for i in range(target_count):
            x, y = positions[i]

            shape = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Inches(x - circle_size/2), Inches(y - circle_size/2),
                Inches(circle_size), Inches(circle_size))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)
            shape.fill.fore_color.brightness = 0.4  # Make semi-transparent look

            # Label
            label = labels[i] if i < len(labels) else ''
            label_width = min(1.6, circle_size * 0.8)
            textbox = slide.shapes.add_textbox(
                Inches(x - label_width/2), Inches(y - 0.2), Inches(label_width), Inches(0.4))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(12 * (circle_size / 3.5))))
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_hierarchy(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate hierarchy/org chart with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Simple 1-2-4 or 1-N layout
        levels = [[labels[0]]] if labels else [[]]
        remaining = labels[1:]

        if len(remaining) <= 2:
            levels.append(remaining)
        else:
            mid = len(remaining) // 2
            levels.append(remaining[:mid])
            if remaining[mid:]:
                levels.append(remaining[mid:])

        # Calculate node dimensions based on available space
        num_levels = len(levels)
        max_nodes_in_level = max(len(level) for level in levels) if levels else 1

        # Calculate spacing
        level_spacing = 0.8
        node_spacing = 0.5

        # Calculate node dimensions
        available_height_for_nodes = avail_h - (level_spacing * (num_levels - 1))
        node_height = min(0.7, available_height_for_nodes / num_levels)

        available_width_for_nodes = avail_w - (node_spacing * (max_nodes_in_level - 1))
        node_width = min(1.8, available_width_for_nodes / max_nodes_in_level)

        y = avail_y
        color_idx = 0
        scale_factor = min(node_width / 1.8, node_height / 0.7)

        for level_idx, level in enumerate(levels):
            if not level:
                continue

            level_width = len(level) * node_width + (len(level) - 1) * node_spacing
            start_x = avail_x + (avail_w - level_width) / 2

            for i, label in enumerate(level):
                x = start_x + i * (node_width + node_spacing)

                # Check bounds
                if y + node_height > layout.slide_height - 0.3:
                    print(f"[LayoutManager] Warning: Hierarchy level {level_idx+1} truncated")
                    break

                shape = slide.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                    Inches(node_width), Inches(node_height))
                shape.fill.solid()
                color_hex = stage_colors[color_idx % len(stage_colors)]
                shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)
                color_idx += 1

                textbox = slide.shapes.add_textbox(
                    Inches(x + 0.1), Inches(y + node_height/4),
                    Inches(node_width - 0.2), Inches(node_height/2))
                p = textbox.text_frame.paragraphs[0]
                p.text = label
                p.font.size = Pt(max(8, int(10 * scale_factor)))
                p.alignment = PP_ALIGN.CENTER

            y += node_height + level_spacing

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_matrix_2x2(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate 2x2 matrix (SWOT, quadrant, etc.) with layout-aware positioning."""
        prs, slide = self._create_presentation()
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], 4)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate cell dimensions to fit available space
        gap = 0.1
        cell_width = (avail_w - gap) / 2
        cell_height = (avail_h - gap) / 2

        # Limit max size for aesthetics
        cell_width = min(cell_width, 4.5)
        cell_height = min(cell_height, 2.5)

        # Center the matrix in available space
        total_width = cell_width * 2 + gap
        total_height = cell_height * 2 + gap
        start_x = avail_x + (avail_w - total_width) / 2
        start_y = avail_y + (avail_h - total_height) / 2

        positions = [(0, 0), (1, 0), (0, 1), (1, 1)]
        scale_factor = min(cell_width / 4.5, cell_height / 2.5)

        for i, (col, row) in enumerate(positions):
            x = start_x + col * (cell_width + gap)
            y = start_y + row * (cell_height + gap)

            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                Inches(cell_width - gap), Inches(cell_height - gap))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            label = labels[i] if i < len(labels) else ''
            textbox = slide.shapes.add_textbox(
                Inches(x + 0.2), Inches(y + 0.2),
                Inches(cell_width - 0.4), Inches(cell_height - 0.4))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(14 * scale_factor)))
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_matrix_grid(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate NxM grid/table with layout-aware positioning."""
        import math
        prs, slide = self._create_presentation()
        target_count = len(labels)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate grid dimensions
        cols = min(4, math.ceil(math.sqrt(target_count)))
        rows = math.ceil(target_count / cols)

        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Calculate cell dimensions based on available space
        gap = 0.1
        cell_width = min(2.5, (avail_w - gap * (cols - 1)) / cols)
        cell_height = min(1.0, (avail_h - gap * (rows - 1)) / rows)

        # Center the grid
        total_width = cols * cell_width + (cols - 1) * gap
        total_height = rows * cell_height + (rows - 1) * gap
        start_x = avail_x + (avail_w - total_width) / 2
        start_y = avail_y + (avail_h - total_height) / 2

        scale_factor = min(cell_width / 2.5, cell_height / 1.0)

        for i, label in enumerate(labels):
            row = i // cols
            col = i % cols
            x = start_x + col * (cell_width + gap)
            y = start_y + row * (cell_height + gap)

            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                Inches(cell_width - gap), Inches(cell_height - gap))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            textbox = slide.shapes.add_textbox(
                Inches(x + 0.1), Inches(y + cell_height/4),
                Inches(cell_width - 0.2), Inches(cell_height/2))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(9, int(11 * scale_factor)))
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_comparison(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate comparison/side-by-side layout with layout-aware positioning."""
        prs, slide = self._create_presentation()

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Split labels into left/right
        mid = len(labels) // 2
        left_labels = labels[:mid]
        right_labels = labels[mid:]

        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], 2)

        # Calculate column dimensions
        divider_width = 0.1
        column_gap = 0.3
        column_width = (avail_w - divider_width - column_gap * 2) / 2

        left_x = avail_x
        right_x = avail_x + column_width + column_gap + divider_width + column_gap

        # Calculate item dimensions
        max_items = max(len(left_labels), len(right_labels))
        item_spacing = 0.3
        available_height = avail_h - item_spacing * (max_items - 1) if max_items > 0 else avail_h
        item_height = min(0.8, available_height / max_items) if max_items > 0 else 0.8

        scale_factor = item_height / 0.8

        # Left column
        for i, label in enumerate(left_labels):
            y = avail_y + i * (item_height + item_spacing)

            if y + item_height > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: Left comparison item {i+1} truncated")
                break

            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left_x), Inches(y),
                Inches(column_width), Inches(item_height))
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(stage_colors[0])

            textbox = slide.shapes.add_textbox(
                Inches(left_x + 0.2), Inches(y + item_height/4),
                Inches(column_width - 0.4), Inches(item_height/2))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(12 * scale_factor)))

        # Right column
        for i, label in enumerate(right_labels):
            y = avail_y + i * (item_height + item_spacing)

            if y + item_height > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: Right comparison item {i+1} truncated")
                break

            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(right_x), Inches(y),
                Inches(column_width), Inches(item_height))
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(stage_colors[1] if len(stage_colors) > 1 else stage_colors[0])

            textbox = slide.shapes.add_textbox(
                Inches(right_x + 0.2), Inches(y + item_height/4),
                Inches(column_width - 0.4), Inches(item_height/2))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(12 * scale_factor)))

        # Divider (centered between columns)
        divider_x = avail_x + column_width + column_gap
        divider = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(divider_x), Inches(avail_y),
            Inches(divider_width), Inches(avail_h))
        divider.fill.solid()
        divider.fill.fore_color.rgb = RGBColor(150, 150, 150)

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_list(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate bullet list with layout-aware positioning."""
        prs, slide = self._create_presentation()
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], len(labels))

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate item dimensions based on available space and item count
        item_spacing = 0.2
        bullet_size = 0.3
        bullet_margin = 0.5  # Space between bullet and text

        # Check capacity and adjust if needed
        capacity = get_template_capacity('list')
        if len(labels) > capacity['max_items']:
            print(f"[LayoutManager] Warning: {len(labels)} items exceeds max {capacity['max_items']} for list")

        # Calculate item height to fit all items
        total_spacing = item_spacing * (len(labels) - 1)
        available_height = avail_h - total_spacing
        item_height = min(0.7, available_height / len(labels))

        # Scale down if items are too cramped
        min_item_height = 0.4
        scale_factor = 1.0
        if item_height < min_item_height:
            scale_factor = item_height / min_item_height
            item_height = min_item_height
            print(f"[LayoutManager] List items scaled to {scale_factor:.0%}")

        start_x = avail_x + 0.5  # Small left margin
        start_y = avail_y

        # Available width for text (minus bullet area)
        text_width = min(8.0, avail_w - bullet_margin - bullet_size - 0.5)

        for i, label in enumerate(labels):
            y = start_y + i * (item_height + item_spacing)

            # Check if this item would go off-slide
            if y + item_height > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: List item {i+1} truncated (would exceed slide bounds)")
                break

            # Bullet
            bullet = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Inches(start_x), Inches(y + (item_height - bullet_size) / 2),
                Inches(bullet_size), Inches(bullet_size))
            bullet.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            bullet.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Text
            textbox = slide.shapes.add_textbox(
                Inches(start_x + bullet_size + bullet_margin), Inches(y),
                Inches(text_width), Inches(item_height))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(14 * scale_factor)))

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_cards(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate card grid layout with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Check capacity
        capacity = get_template_capacity('cards')
        if target_count > capacity['max_items']:
            print(f"[LayoutManager] Warning: {target_count} cards exceeds max {capacity['max_items']}")

        # Calculate grid layout (max 4 per row)
        import math
        cols = min(4, target_count)
        rows = math.ceil(target_count / cols)

        # Calculate card dimensions to fit available space
        spacing = 0.4
        total_h_spacing = spacing * (cols - 1)
        total_v_spacing = spacing * (rows - 1)

        card_width = min(2.8, (avail_w - total_h_spacing) / cols)
        card_height = min(2.0, (avail_h - total_v_spacing) / rows)

        # Center the grid in available space
        total_width = cols * card_width + total_h_spacing
        total_height = rows * card_height + total_v_spacing
        start_x = avail_x + (avail_w - total_width) / 2
        start_y = avail_y + (avail_h - total_height) / 2

        # Build positions for validation
        base_positions = []
        for i in range(target_count):
            row = i // cols
            col = i % cols
            x = start_x + col * (card_width + spacing)
            y = start_y + row * (card_height + spacing)
            base_positions.append((x, y, card_width, card_height))

        result = layout.calculate_safe_positions(target_count, base_positions)

        if result.adjustments_made:
            print(f"[LayoutManager] Cards adjustments: {', '.join(result.adjustments_made)}")

        for i, label in enumerate(labels):
            pos = result.positions[i]
            x, y, w, h = pos

            # Card
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                Inches(w), Inches(h))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Label (centered in card)
            textbox = slide.shapes.add_textbox(
                Inches(x + 0.2), Inches(y + h/2 - 0.2),
                Inches(w - 0.4), Inches(0.5))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(12 * result.scale_factor)))
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_stats(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate stats/KPI layout with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = min(len(labels), 4)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Check capacity
        capacity = get_template_capacity('stats')
        if len(labels) > capacity['max_items']:
            print(f"[LayoutManager] Warning: {len(labels)} stats exceeds max {capacity['max_items']}")

        # Calculate stat box dimensions
        spacing = 0.5
        total_spacing = spacing * (target_count - 1)
        stat_width = min(2.8, (avail_w - total_spacing) / target_count)
        stat_height = min(1.8, avail_h * 0.5)

        # Center horizontally and vertically
        total_width = target_count * stat_width + total_spacing
        start_x = avail_x + (avail_w - total_width) / 2
        start_y = avail_y + (avail_h - stat_height) / 2

        # Build positions for validation
        base_positions = []
        for i in range(target_count):
            x = start_x + i * (stat_width + spacing)
            base_positions.append((x, start_y, stat_width, stat_height))

        result = layout.calculate_safe_positions(target_count, base_positions)

        if result.adjustments_made:
            print(f"[LayoutManager] Stats adjustments: {', '.join(result.adjustments_made)}")

        for i in range(target_count):
            label = labels[i] if i < len(labels) else ''
            pos = result.positions[i]
            x, y, w, h = pos

            # Stat box
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                Inches(w), Inches(h))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Stat value (large number)
            value_font_size = max(20, int(32 * result.scale_factor))
            textbox = slide.shapes.add_textbox(
                Inches(x + 0.1), Inches(y + h * 0.15),
                Inches(w - 0.2), Inches(h * 0.45))
            p = textbox.text_frame.paragraphs[0]
            p.text = label.split()[0] if label else str((i + 1) * 25) + '%'
            p.font.size = Pt(value_font_size)
            p.font.bold = True
            p.alignment = PP_ALIGN.CENTER

            # Label below
            label_text = ' '.join(label.split()[1:]) if label else 'Metric'
            label_font_size = max(9, int(11 * result.scale_factor))
            textbox2 = slide.shapes.add_textbox(
                Inches(x + 0.1), Inches(y + h * 0.6),
                Inches(w - 0.2), Inches(h * 0.35))
            p2 = textbox2.text_frame.paragraphs[0]
            p2.text = label_text
            p2.font.size = Pt(label_font_size)
            p2.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_chart(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate simple bar chart visualization with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Reserve space for labels below chart
        label_height = 0.6
        chart_height = avail_h - label_height

        # Calculate bar dimensions
        spacing = 0.4
        total_spacing = spacing * (target_count - 1)
        bar_width = min(0.8, (avail_w - total_spacing) / target_count)

        max_height = chart_height * 0.8

        # Center horizontally
        total_width = target_count * bar_width + total_spacing
        start_x = avail_x + (avail_w - total_width) / 2
        base_y = avail_y + chart_height

        scale_factor = bar_width / 0.8

        for i, label in enumerate(labels):
            x = start_x + i * (bar_width + spacing)
            height = max_height * (0.4 + 0.6 * ((i + 1) / target_count))  # Increasing heights

            # Bar
            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(x), Inches(base_y - height),
                Inches(bar_width), Inches(height))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            # Label below
            label_width = bar_width + 0.4
            textbox = slide.shapes.add_textbox(
                Inches(x - 0.2), Inches(base_y + 0.2),
                Inches(label_width), Inches(0.4))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(8, int(10 * scale_factor)))
            p.alignment = PP_ALIGN.CENTER

        # Axis
        axis = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(start_x - 0.3), Inches(base_y),
            Inches(total_width + 0.6), Inches(0.03))
        axis.fill.solid()
        axis.fill.fore_color.rgb = RGBColor(100, 100, 100)

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_content(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate content/text slide with layout-aware positioning."""
        prs, slide = self._create_presentation()

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Title
        self._add_title(slide, title or (labels[0] if labels else 'Title'))

        # Body text
        body_labels = labels[1:] if len(labels) > 1 else labels
        y = avail_y

        # Calculate line height based on available space
        line_spacing = 0.2
        line_height = min(0.6, (avail_h - line_spacing * (len(body_labels) - 1)) / len(body_labels)) if body_labels else 0.6
        scale_factor = line_height / 0.6

        for label in body_labels:
            if y + line_height > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: Content text truncated")
                break

            textbox = slide.shapes.add_textbox(
                Inches(avail_x), Inches(y), Inches(avail_w), Inches(line_height))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(12, int(16 * scale_factor)))
            y += line_height + line_spacing

        prs.save(output_path)
        return output_path

    def _generate_media(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate media/image placeholder slide with layout-aware positioning."""
        prs, slide = self._create_presentation()

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Reserve space for captions
        caption_height = 0.6
        image_height = avail_h - caption_height - 0.2

        # Image placeholder
        placeholder = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(avail_x), Inches(avail_y),
            Inches(avail_w), Inches(image_height))
        placeholder.fill.solid()
        placeholder.fill.fore_color.rgb = RGBColor(220, 220, 220)

        # Placeholder text (centered in image area)
        textbox = slide.shapes.add_textbox(
            Inches(avail_x + avail_w/2 - 2.0), Inches(avail_y + image_height/2 - 0.25),
            Inches(4.0), Inches(0.5))
        p = textbox.text_frame.paragraphs[0]
        p.text = '[Image Placeholder]'
        p.font.size = Pt(18)
        p.alignment = PP_ALIGN.CENTER

        # Captions from labels
        caption_y = avail_y + image_height + 0.2
        num_captions = min(len(labels), 3)
        if num_captions > 0:
            caption_width = (avail_w - 0.4 * (num_captions - 1)) / num_captions
            for i, label in enumerate(labels[:num_captions]):
                caption_x = avail_x + i * (caption_width + 0.4)
                textbox = slide.shapes.add_textbox(
                    Inches(caption_x), Inches(caption_y),
                    Inches(caption_width), Inches(0.4))
                p = textbox.text_frame.paragraphs[0]
                p.text = label
                p.font.size = Pt(10)
                p.alignment = PP_ALIGN.CENTER

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _generate_generic(self, template, labels, output_path, colors, title,
                          text_zones: List[Dict] = None, content_map: Dict[str, str] = None) -> str:
        """Generate generic layout with layout-aware positioning."""
        prs, slide = self._create_presentation()
        target_count = len(labels)
        stage_colors = self._get_colors(colors, template.layout_rules.color_palette if template.layout_rules else [], target_count)

        # Initialize layout manager with text zones
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Calculate item dimensions
        item_spacing = 0.3
        total_spacing = item_spacing * (target_count - 1)
        available_height = avail_h - total_spacing
        item_height = min(0.8, available_height / target_count) if target_count > 0 else 0.8

        scale_factor = item_height / 0.8

        # Center horizontally with padding
        item_width = min(9.0, avail_w - 0.4)
        start_x = avail_x + (avail_w - item_width) / 2

        for i, label in enumerate(labels):
            y = avail_y + i * (item_height + item_spacing)

            if y + item_height > layout.slide_height - 0.3:
                print(f"[LayoutManager] Warning: Generic item {i+1} truncated")
                break

            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(start_x), Inches(y),
                Inches(item_width), Inches(item_height))
            shape.fill.solid()
            color_hex = stage_colors[i] if i < len(stage_colors) else '4472C4'
            shape.fill.fore_color.rgb = RGBColor.from_string(color_hex)

            textbox = slide.shapes.add_textbox(
                Inches(start_x + 0.2), Inches(y + item_height/4),
                Inches(item_width - 0.4), Inches(item_height/2))
            p = textbox.text_frame.paragraphs[0]
            p.text = label
            p.font.size = Pt(max(10, int(14 * scale_factor)))

        self._add_title(slide, title)
        prs.save(output_path)
        return output_path

    def _calculate_positions(
        self,
        rules: LayoutRules,
        target_stages: int,
        slide_width: float = 13.333,
        slide_height: float = 7.5,
        text_zones: List[Dict] = None,
        position_shapes: Dict[str, List] = None
    ) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
        """Calculate positions and sizes for target stage count, using stored shape dimensions."""
        positions = []

        # Use learned first stage dimensions if available, otherwise fallback to defaults
        base_width = getattr(rules, 'learned_first_stage_width', None)
        if base_width is None or base_width <= 0:
            base_width = 5.5  # Fallback default

        base_height = getattr(rules, 'learned_first_stage_height', None)
        if base_height is None or base_height <= 0:
            base_height = 0.8  # Fallback default

        print(f"[TemplateGenerator] Using base dimensions: {base_width:.2f}\" x {base_height:.2f}\"")

        # Use spacing from rules or calculate default
        base_spacing = rules.stage_spacing_y if rules.stage_spacing_y > 0 else 0.3
        original_stage_count = rules.stage_count if rules.stage_count > 0 else target_stages

        # Calculate adaptive spacing based on spacing_mode
        if rules.spacing_mode == "adaptive" and original_stage_count != target_stages:
            # Scale spacing inversely with stage count increase
            scale = original_stage_count / target_stages
            spacing = base_spacing * scale
        elif rules.spacing_mode == "proportional":
            # Will be calculated after total height is known
            spacing = base_spacing
        else:
            # "fixed" - keep original spacing
            spacing = base_spacing

        # Apply spacing bounds
        min_spacing = getattr(rules, 'min_spacing', 0.15)
        max_spacing = getattr(rules, 'max_spacing', 0.6)
        spacing = max(min_spacing, min(max_spacing, spacing))

        # Get per-gap spacing (overlaps are negative values)
        stage_gaps = getattr(rules, 'stage_gaps', [])

        # Calculate total height needed using actual gaps if available
        if stage_gaps:
            # Use learned gaps (which may be negative for overlaps)
            total_gap = sum(stage_gaps[:target_stages - 1]) if target_stages > 1 else 0
            # If we need more gaps than we have, extrapolate using last known gap
            if target_stages > len(stage_gaps) + 1:
                extra_gaps = target_stages - len(stage_gaps) - 1
                last_gap = stage_gaps[-1] if stage_gaps else spacing
                total_gap += extra_gaps * last_gap
            total_height = target_stages * base_height + total_gap
        else:
            # Fallback to uniform spacing
            total_height = target_stages * base_height + (target_stages - 1) * spacing

        # Use LayoutManager to get available content area
        layout = create_layout_manager_for_template(text_zones)
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # For proportional spacing mode, recalculate spacing to fit available height
        if rules.spacing_mode == "proportional":
            total_stage_height = target_stages * base_height
            available_for_spacing = avail_h - total_stage_height
            if target_stages > 1 and available_for_spacing > 0:
                spacing = available_for_spacing / (target_stages - 1)
                spacing = max(min_spacing, min(max_spacing, spacing))
            total_height = target_stages * base_height + (target_stages - 1) * spacing

        # Determine horizontal center:
        # Priority 1: Use learned_center_x if available (exact center from original template)
        # Priority 2: Calculate from learned_first_stage_x
        # Priority 3: Center within available content area
        center_x = avail_x + avail_w / 2

        # Use learned center X for proper stage alignment (from original template)
        learned_center = getattr(rules, 'learned_center_x', None)
        if learned_center is not None and learned_center > 0:
            # Validate the learned center is within reasonable bounds
            if avail_x + 0.5 < learned_center < avail_x + avail_w - 0.5:
                center_x = learned_center
                print(f"[TemplateGenerator] Using learned center X: {center_x:.2f}\"")

        # Determine vertical positioning:
        # Priority 1: Use learned start_y if available (from original template)
        # Priority 2: Center within available content area
        learned_start_y = getattr(rules, 'start_y', None)
        if learned_start_y is not None and learned_start_y > 0:
            # Use the exact starting position from the original template
            start_y = learned_start_y
            print(f"[TemplateGenerator] Using learned start Y: {start_y:.2f}\"")
        else:
            # Fallback to centering
            start_y = avail_y + (avail_h - total_height) / 2

        # Ensure content stays within bounds (but preserve learned position when possible)
        if learned_start_y is not None and learned_start_y > 0:
            # When using learned position, only scale if necessary, don't reset start_y
            funnel_bottom = start_y + total_height
            if funnel_bottom > avail_y + avail_h:
                # Scale down to fit but keep original start position
                available_from_start = (avail_y + avail_h) - start_y
                if available_from_start > 0:
                    scale = available_from_start / total_height
                    base_height *= scale
                    total_height = target_stages * base_height + sum(stage_gaps[:target_stages-1]) if stage_gaps else target_stages * base_height
                    print(f"[TemplateGenerator] Scaling to {scale:.2f}x to fit from learned position")
        else:
            # Fallback behavior for calculated positions
            if start_y < avail_y:
                start_y = avail_y
            if start_y + total_height > avail_y + avail_h:
                scale = avail_h / total_height
                base_height *= scale
                spacing *= scale
                total_height = target_stages * base_height + (target_stages - 1) * spacing
                start_y = avail_y

        # Get bounds constraints
        min_width = getattr(rules, 'min_stage_width', 1.5)
        max_width = getattr(rules, 'max_stage_width', 7.0)
        min_height = getattr(rules, 'min_stage_height', 0.4)
        max_height = getattr(rules, 'max_stage_height', 1.5)
        aspect_ratios = getattr(rules, 'stage_aspect_ratios', [])
        preserve_aspect = getattr(rules, 'preserve_aspect_ratios', False)

        # Track y position incrementally (using stage_gaps from earlier)
        y = start_y

        # Special case: If generating SAME number of stages as template, use ORIGINAL positions
        # This ensures exact fidelity when stage count matches
        original_stage_count = rules.stage_count if rules.stage_count > 0 else 0
        use_original_positions = (target_stages == original_stage_count and original_stage_count > 0)

        if use_original_positions and position_shapes:
            print(f"[TemplateGenerator] Using original positions (stage count matches: {target_stages})")

        for i in range(target_stages):
            # NEW: Use stored dimensions from position-specific shapes with proper interpolation
            # This replaces the broken progression formula
            width = None
            height = None
            # Track source shape info for consistent selection in generation
            source_info = {'source_type': None, 'source_idx': 0, 'source_size': None}
            # Flag to skip aspect ratio override when using exact source shape dimensions
            use_exact_source_dims = False

            if position_shapes:
                # Check for first/last position shapes
                has_first = bool(position_shapes.get('first'))
                has_last = bool(position_shapes.get('last'))
                middle_shapes = position_shapes.get('middle', [])
                num_middle = len(middle_shapes)

                # SPECIAL CASE: Use original positions when stage count matches
                if use_original_positions:
                    # Build ordered list of all shapes
                    all_shapes = []
                    if has_first:
                        all_shapes.extend(position_shapes['first'])
                    all_shapes.extend(middle_shapes)
                    if has_last:
                        all_shapes.extend(position_shapes['last'])

                    if i < len(all_shapes):
                        source_shape = all_shapes[i]
                        if hasattr(source_shape, 'size') and source_shape.size:
                            width = source_shape.size[0]
                            height = source_shape.size[1]
                            use_exact_source_dims = True  # Using exact source dimensions
                        if hasattr(source_shape, 'position') and source_shape.position:
                            # Use original Y position
                            y = source_shape.position[1]
                        # Determine source type
                        if i == 0 and has_first:
                            source_info = {'source_type': 'first', 'source_idx': 0, 'source_size': (width, height)}
                        elif i == target_stages - 1 and has_last:
                            source_info = {'source_type': 'last', 'source_idx': 0, 'source_size': (width, height)}
                        else:
                            # Middle shape - find which one
                            middle_idx = i - (1 if has_first else 0)
                            source_info = {'source_type': 'middle', 'source_idx': middle_idx, 'source_size': (width, height)}

                elif i == 0 and has_first:
                    # Use explicit first shape
                    source_shape = position_shapes['first'][0]
                    if hasattr(source_shape, 'size') and source_shape.size:
                        width = source_shape.size[0]
                        height = source_shape.size[1]
                        use_exact_source_dims = True  # Using exact source dimensions
                        source_info = {'source_type': 'first', 'source_idx': 0, 'source_size': (width, height)}
                elif i == target_stages - 1 and has_last:
                    # Use explicit last shape
                    source_shape = position_shapes['last'][0]
                    if hasattr(source_shape, 'size') and source_shape.size:
                        width = source_shape.size[0]
                        height = source_shape.size[1]
                        use_exact_source_dims = True  # Using exact source dimensions
                        source_info = {'source_type': 'last', 'source_idx': 0, 'source_size': (width, height)}
                elif middle_shapes:
                    # Use middle shapes - need to handle case where all shapes are "middle"
                    # (i.e., no explicit first/last shapes)

                    if not has_first and not has_last and num_middle >= target_stages:
                        # All shapes are middle - use them directly by position
                        middle_idx = i if i < num_middle else num_middle - 1
                        source_shape = middle_shapes[middle_idx]
                        if hasattr(source_shape, 'size') and source_shape.size:
                            width = source_shape.size[0]
                            height = source_shape.size[1]
                            use_exact_source_dims = True  # Using exact source dimensions
                            source_info = {'source_type': 'middle', 'source_idx': middle_idx, 'source_size': (width, height)}
                    elif not has_first and i == 0 and num_middle > 0:
                        # No explicit first shape - use first middle shape for stage 0
                        source_shape = middle_shapes[0]
                        if hasattr(source_shape, 'size') and source_shape.size:
                            width = source_shape.size[0]
                            height = source_shape.size[1]
                            use_exact_source_dims = True  # Using exact source dimensions
                            source_info = {'source_type': 'middle', 'source_idx': 0, 'source_size': (width, height)}
                    elif not has_last and i == target_stages - 1 and num_middle > 0:
                        # No explicit last shape - use last middle shape for last stage
                        middle_idx = num_middle - 1
                        source_shape = middle_shapes[middle_idx]
                        if hasattr(source_shape, 'size') and source_shape.size:
                            width = source_shape.size[0]
                            height = source_shape.size[1]
                            use_exact_source_dims = True  # Using exact source dimensions
                            source_info = {'source_type': 'middle', 'source_idx': middle_idx, 'source_size': (width, height)}
                    else:
                        # For middle stages: select the best matching source shape and use its EXACT dimensions
                        # IMPORTANT: Do NOT interpolate dimensions - this distorts composite shape structures
                        # Only the POSITION (x, y) should be interpolated; shape structure stays intact

                        # Select the best matching source shape for this stage position
                        if num_middle > 0:
                            # CRITICAL: For hollow/nested shapes (funnels, pyramids), each stage's inner
                            # width must match the next stage's outer width for proper visual nesting.
                            # When generating FEWER stages than template, we must maintain this chain.
                            #
                            # Strategy: Map output middle positions to source middle shapes such that
                            # the LAST middle stage uses the LAST middle shape (for proper nesting with last)

                            # Calculate number of middle stages in output
                            num_output_middle = target_stages - (1 if has_first else 0) - (1 if has_last else 0)
                            # Position within output middle stages (0-indexed)
                            output_middle_idx = i - (1 if has_first else 0)

                            if num_output_middle <= 0:
                                # No middle stages in output - shouldn't reach here, but handle gracefully
                                selected_idx = num_middle - 1
                            elif num_output_middle >= num_middle:
                                # More output middle stages than source - INTERPOLATE dimensions
                                # This is critical for proper nesting alignment in hollow shapes
                                middle_t = output_middle_idx / max(num_output_middle - 1, 1)
                                middle_idx_float = middle_t * (num_middle - 1)
                                selected_idx = round(middle_idx_float)

                                # === INTERPOLATION FIX FOR MORE STAGES THAN SOURCE ===
                                # Calculate interpolated dimensions instead of using source shape exact dims
                                # Get first and last stage dimensions for interpolation endpoints
                                first_shape = position_shapes['first'][0] if has_first else (
                                    middle_shapes[0] if middle_shapes else None
                                )
                                last_shape = position_shapes['last'][0] if has_last else (
                                    middle_shapes[-1] if middle_shapes else None
                                )

                                first_width = first_shape.size[0] if first_shape and hasattr(first_shape, 'size') and first_shape.size else base_width
                                first_height = first_shape.size[1] if first_shape and hasattr(first_shape, 'size') and first_shape.size else base_height
                                last_width = last_shape.size[0] if last_shape and hasattr(last_shape, 'size') and last_shape.size else base_width * 0.5
                                last_height = last_shape.size[1] if last_shape and hasattr(last_shape, 'size') and last_shape.size else base_height

                                # Calculate interpolation factor for this stage (0 = first, 1 = last)
                                # i is the overall stage index, target_stages is total count
                                overall_t = i / max(target_stages - 1, 1)

                                # Linear interpolation of dimensions
                                width = first_width + (last_width - first_width) * overall_t
                                height = first_height + (last_height - first_height) * overall_t

                                # DON'T set use_exact_source_dims - we want the interpolated dimensions
                                use_exact_source_dims = False
                                source_info = {'source_type': 'middle', 'source_idx': selected_idx, 'source_size': (width, height)}
                                # === END INTERPOLATION FIX ===
                            else:
                                # FEWER output middle stages than source - select to maintain nesting
                                # Map so that last output middle uses last source middle
                                # Example: 1 output middle from 2 source middles -> use source middle 1 (last)
                                # Example: 2 output middles from 3 source middles -> use source middles 1, 2
                                offset = num_middle - num_output_middle
                                selected_idx = output_middle_idx + offset

                            # Only extract dimensions from source shape if not already set by interpolation
                            # The interpolation case (num_output_middle >= num_middle) sets width/height directly
                            if width is None or height is None:
                                selected_idx = max(0, min(selected_idx, num_middle - 1))
                                selected_shape = middle_shapes[selected_idx]

                                # Use the SOURCE SHAPE's exact dimensions - no interpolation
                                # This preserves the correct sub-shape proportions and structure
                                if hasattr(selected_shape, 'size') and selected_shape.size:
                                    width = selected_shape.size[0]
                                    height = selected_shape.size[1]
                                    use_exact_source_dims = True  # Using exact source dimensions
                                else:
                                    width = base_width
                                    height = base_height

                                source_info = {'source_type': 'middle', 'source_idx': selected_idx, 'source_size': (width, height)}
                        else:
                            # No middle shapes - use first shape dimensions
                            first_shape = position_shapes['first'][0] if has_first else None
                            if first_shape and hasattr(first_shape, 'size') and first_shape.size:
                                width = first_shape.size[0]
                                height = first_shape.size[1]
                                use_exact_source_dims = True  # Using exact source dimensions
                            else:
                                width = base_width
                                height = base_height
                            source_info = {'source_type': 'first', 'source_idx': 0, 'source_size': (width, height)}

            # Fallback to progression formula if no dimensions calculated
            if width is None or height is None:
                width = base_width * (rules.width_progression ** i)
                if rules.height_progression != 1.0:
                    height = base_height * (rules.height_progression ** i)
                else:
                    height = base_height

            # Apply bounds constraints
            width = max(min_width, min(max_width, width))
            height = max(min_height, min(max_height, height))

            # Preserve aspect ratio if enabled and available
            # SKIP this when using exact source dimensions - we want the source shape's exact proportions
            if preserve_aspect and aspect_ratios and i < len(aspect_ratios) and not use_exact_source_dims:
                target_ratio = aspect_ratios[i]
                if target_ratio > 0:
                    # Adjust height to match aspect ratio while respecting bounds
                    ideal_height = width / target_ratio
                    height = max(min_height, min(max_height, ideal_height))

            # Calculate stage_x position:
            # - When using original positions: use original X from source shape
            # - For Stage 1: use learned_first_stage_x if available and valid
            # - Otherwise: center each stage around center_x
            stage_x = None

            # Check if we have original X position from source shape
            if use_original_positions and position_shapes:
                all_shapes = []
                if has_first:
                    all_shapes.extend(position_shapes['first'])
                all_shapes.extend(middle_shapes)
                if has_last:
                    all_shapes.extend(position_shapes['last'])

                if i < len(all_shapes):
                    source_shape = all_shapes[i]
                    if hasattr(source_shape, 'position') and source_shape.position:
                        stage_x = source_shape.position[0]

            if stage_x is None:
                learned_first_x = getattr(rules, 'learned_first_stage_x', None)
                if i == 0 and learned_first_x is not None and learned_first_x > 0:
                    # Use learned position for first stage
                    stage_x = learned_first_x
                    # But validate it's within slide bounds
                    if stage_x < 0.1:
                        stage_x = 0.1  # Minimum left margin
                    if stage_x + width > slide_width - 0.1:
                        stage_x = slide_width - width - 0.1  # Prevent right overhang
                else:
                    # Center this stage
                    stage_x = center_x - width / 2

            # Final bounds validation for ALL stages (prevent overhang)
            if stage_x < 0:
                stage_x = 0.1
            if stage_x + width > slide_width:
                stage_x = slide_width - width - 0.1

            # Ensure source_info has valid source_size (fallback to calculated dimensions)
            if source_info['source_size'] is None:
                source_info['source_size'] = (width, height)

            positions.append(((stage_x, y), (width, height), source_info))

            # Calculate next y using per-gap spacing if available
            # Skip this when using original positions (y is set directly per shape)
            if not use_original_positions and i < target_stages - 1:
                if stage_gaps and i < len(stage_gaps):
                    # Use learned gap for this specific position
                    gap = stage_gaps[i]
                elif stage_gaps:
                    # Beyond learned gaps, use last known gap pattern
                    gap = stage_gaps[-1]
                else:
                    # Fallback to uniform spacing
                    gap = spacing

                y += height + gap

        return positions

    def validate_geometry(
        self,
        positions: List[Tuple[Tuple[float, float], Tuple[float, float]]],
        rules: LayoutRules,
        slide_width: float = 13.333,
        slide_height: float = 7.5
    ) -> List[str]:
        """
        Validate generated geometry against learned constraints.
        Returns a list of warning messages for any violations.
        """
        warnings = []

        # Get bounds constraints from rules
        min_width = getattr(rules, 'min_stage_width', 1.5)
        max_width = getattr(rules, 'max_stage_width', 7.0)
        min_height = getattr(rules, 'min_stage_height', 0.4)
        max_height = getattr(rules, 'max_stage_height', 1.5)
        aspect_ratios = getattr(rules, 'stage_aspect_ratios', [])

        for i, item in enumerate(positions):
            # Handle both old format (pos, size) and new format (pos, size, source_info)
            pos, size = item[0], item[1]
            stage_num = i + 1
            x, y = pos
            w, h = size

            # Check width bounds
            if w < min_width:
                warnings.append(f"Stage {stage_num}: width {w:.2f}\" below minimum {min_width:.2f}\"")
            if w > max_width:
                warnings.append(f"Stage {stage_num}: width {w:.2f}\" exceeds maximum {max_width:.2f}\"")

            # Check height bounds
            if h < min_height:
                warnings.append(f"Stage {stage_num}: height {h:.2f}\" below minimum {min_height:.2f}\"")
            if h > max_height:
                warnings.append(f"Stage {stage_num}: height {h:.2f}\" exceeds maximum {max_height:.2f}\"")

            # Check aspect ratio drift (if we have reference ratios)
            if aspect_ratios and i < len(aspect_ratios):
                expected_ratio = aspect_ratios[i]
                actual_ratio = w / h if h > 0 else 0
                if expected_ratio > 0 and actual_ratio > 0:
                    drift_pct = abs(actual_ratio - expected_ratio) / expected_ratio * 100
                    if drift_pct > 15:
                        warnings.append(
                            f"Stage {stage_num}: aspect ratio {actual_ratio:.2f} drifted {drift_pct:.0f}% "
                            f"from expected {expected_ratio:.2f}"
                        )

            # Check slide bounds (horizontal)
            if x < 0:
                warnings.append(f"Stage {stage_num}: extends {abs(x):.2f}\" beyond left edge")
            if x + w > slide_width:
                overflow = (x + w) - slide_width
                warnings.append(f"Stage {stage_num}: extends {overflow:.2f}\" beyond right edge")

            # Check slide bounds (vertical)
            if y < 0:
                warnings.append(f"Stage {stage_num}: extends {abs(y):.2f}\" beyond top edge")
            if y + h > slide_height:
                overflow = (y + h) - slide_height
                warnings.append(f"Stage {stage_num}: extends {overflow:.2f}\" beyond bottom edge")

        # Check spacing consistency
        if len(positions) > 1:
            spacings = []
            for i in range(len(positions) - 1):
                y1 = positions[i][0][1]
                h1 = positions[i][1][1]
                y2 = positions[i + 1][0][1]
                spacing = y2 - (y1 + h1)
                spacings.append(spacing)

            if spacings:
                avg_spacing = sum(spacings) / len(spacings)
                for i, sp in enumerate(spacings):
                    if avg_spacing > 0:
                        variance_pct = abs(sp - avg_spacing) / avg_spacing * 100
                        if variance_pct > 25:
                            warnings.append(
                                f"Spacing between stages {i+1}-{i+2}: {sp:.2f}\" deviates "
                                f"{variance_pct:.0f}% from average {avg_spacing:.2f}\""
                            )

        return warnings

    def _interpolate_colors(self, colors: List[str], target_count: int) -> List[str]:
        """Interpolate colors to match target stage count."""
        if len(colors) >= target_count:
            return colors[:target_count]

        # Simple repetition for now
        result = []
        for i in range(target_count):
            result.append(colors[i % len(colors)])
        return result


# ═══════════════════════════════════════════════════════════════════════════════
# Main Pipeline
# ═══════════════════════════════════════════════════════════════════════════════

class AutoLearnPipeline:
    """
    Fully automated pipeline for learning templates from PPTX files.
    """

    def __init__(self, db: ShapeDB = None, load_from_db: bool = True):
        self.db = db or get_db()
        self.type_detector = TemplateTypeDetector()
        self.component_identifier = ComponentIdentifier()
        self.layout_extractor = LayoutRuleExtractor()
        self.generator = TemplateGenerator(self.db)

        # Storage for learned templates
        self.templates: Dict[str, LearnedTemplate] = {}

        # Load existing templates from database
        if load_from_db:
            self._load_templates_from_db()

    def _load_templates_from_db(self):
        """Load all learned templates from the database."""
        if not self.db:
            return

        conn = self.db._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id as template_id, template_type, config_json, source_pptx,
                       source_slide, confidence_score, stage_count, orientation
                FROM template_styles
                WHERE is_builtin = 0
                ORDER BY confidence_score DESC
            """)

            for row in cursor.fetchall():
                try:
                    config = json.loads(row['config_json'])
                    template = self._reconstruct_template(config)
                    if template:
                        self.templates[template.name] = template
                except Exception as e:
                    print(f"[AutoLearnPipeline] Failed to load template {row['template_id']}: {e}")

            if self.templates:
                print(f"[AutoLearnPipeline] Loaded {len(self.templates)} templates from database")

        except Exception as e:
            print(f"[AutoLearnPipeline] Database query failed: {e}")
        finally:
            conn.close()

    def _reconstruct_template(self, config: Dict[str, Any]) -> Optional[LearnedTemplate]:
        """Reconstruct a LearnedTemplate from JSON config."""
        try:
            # Reconstruct components
            components = []
            for c in config.get('components', []):
                components.append(DetectedComponent(
                    role=c.get('role', ''),
                    shape_type=c.get('shape_type', ''),
                    position=tuple(c.get('position', (0, 0))),
                    size=tuple(c.get('size', (1, 1))),
                    text=c.get('text', ''),
                    fill_color=c.get('fill_color', ''),
                    fill_gradient=c.get('fill_gradient', []),
                    stage_index=c.get('stage_index', -1),
                    position_type=c.get('position_type', 'middle'),  # first/middle/last
                    geometry_hash=c.get('geometry_hash', ''),
                    svg_path=c.get('svg_path', ''),
                    points=c.get('points', []),
                    path_data=c.get('path_data'),  # Curve-aware path data
                    max_chars_per_line=c.get('max_chars_per_line', -1),
                    max_lines=c.get('max_lines', -1),
                    font_size_pt=c.get('font_size_pt', 12.0),
                    font_family=c.get('font_family', 'Arial'),
                    builder_config=c.get('builder_config', {}),
                    sub_shapes=c.get('sub_shapes', []),  # Composite sub-shapes
                    geometry_constraints=c.get('geometry_constraints', []),  # Constraint relationships
                    # Gradient/transparency fields for TypeScript compatibility
                    gradientStops=c.get('gradientStops', []),
                    gradient=c.get('gradient'),
                    strokeOpacity=c.get('strokeOpacity', 1.0),
                    # Auto-shape type for built-in shapes (TRAPEZOID, CHEVRON, etc.)
                    auto_shape_type=c.get('auto_shape_type', ''),
                ))

            # Reconstruct layout rules
            layout_rules = None
            lr = config.get('layout_rules')
            if lr:
                layout_rules = LayoutRules(
                    stage_count=lr.get('stage_count', 0),
                    orientation=lr.get('orientation', 'vertical'),
                    stage_spacing_x=lr.get('stage_spacing_x', 0.0),
                    stage_spacing_y=lr.get('stage_spacing_y', 0.0),
                    width_progression=lr.get('width_progression', 1.0),
                    height_progression=lr.get('height_progression', 1.0),
                    start_x=lr.get('start_x', 0.0),
                    start_y=lr.get('start_y', 0.0),
                    alignment=lr.get('alignment', 'center'),
                    color_palette=lr.get('color_palette', []),
                    color_progression=lr.get('color_progression', 'fixed'),
                    label_position=lr.get('label_position', 'right'),
                    label_offset_x=lr.get('label_offset_x', 0.0),
                    label_offset_y=lr.get('label_offset_y', 0.0),
                    # Per-gap spacing (critical for funnels with variable gaps/overlaps)
                    stage_gaps=lr.get('stage_gaps', []),
                    # Geometry preservation
                    stage_aspect_ratios=lr.get('stage_aspect_ratios', []),
                    preserve_aspect_ratios=lr.get('preserve_aspect_ratios', True),
                    # Bounds constraints
                    min_stage_width=lr.get('min_stage_width', 1.5),
                    max_stage_width=lr.get('max_stage_width', 7.0),
                    min_stage_height=lr.get('min_stage_height', 0.4),
                    max_stage_height=lr.get('max_stage_height', 1.5),
                    min_spacing=lr.get('min_spacing', 0.15),
                    max_spacing=lr.get('max_spacing', 0.6),
                    spacing_mode=lr.get('spacing_mode', 'fixed'),
                    # Container margins
                    container_margin_top=lr.get('container_margin_top', 0.5),
                    container_margin_bottom=lr.get('container_margin_bottom', 0.5),
                    container_margin_left=lr.get('container_margin_left', 0.5),
                    container_margin_right=lr.get('container_margin_right', 0.5),
                    # Learned positions and dimensions
                    learned_first_stage_x=lr.get('learned_first_stage_x'),
                    learned_first_stage_width=lr.get('learned_first_stage_width'),
                    learned_first_stage_height=lr.get('learned_first_stage_height'),
                    learned_center_x=lr.get('learned_center_x'),
                )

            # Reconstruct design_language if present
            design_language = None
            dl_config = config.get('design_language')
            if dl_config:
                try:
                    design_language = DesignLanguage.from_dict(dl_config)
                except Exception as e:
                    print(f"[AutoLearnPipeline] Could not restore design_language: {e}")

            template = LearnedTemplate(
                id=config.get('id', ''),
                name=config.get('name', ''),
                template_type=config.get('template_type', ''),
                confidence=config.get('confidence', 0.0),
                components=components,
                layout_rules=layout_rules,
                source_pptx=config.get('source_pptx', ''),
                source_slide=config.get('source_slide', 1),
                learned_at=config.get('learned_at', ''),
                design_language=design_language,
                color_language=config.get('color_language'),
            )

            # Generate shape-specific constraints from component geometry
            if components and layout_rules:
                try:
                    layout_rules.shape_constraints = build_template_constraints(
                        components,
                        template.id,
                        template.template_type
                    )
                except Exception as e:
                    print(f"[AutoLearnPipeline] Could not build shape constraints: {e}")

            return template
        except Exception as e:
            print(f"[AutoLearnPipeline] Reconstruction error: {e}")
            return None

    def learn_from_pptx(
        self,
        pptx_path: str,
        template_name: str = None,
        slide_index: int = 1,
        template_type_override: str = None,
        delete_source: bool = False
    ) -> LearnedTemplate:
        """
        Learn a template from a PPTX file.

        Args:
            pptx_path: Path to the PPTX file
            template_name: Optional name for the template
            slide_index: Which slide to learn from (1-indexed)
            template_type_override: If provided, use this type instead of auto-detection
            delete_source: If True, delete the source file after successful learning

        Returns:
            LearnedTemplate object
        """
        print(f"Learning from: {pptx_path}")

        # Step 1: Extract shapes
        print("  [1/8] Extracting shapes...")
        slides = extract_pptx_extended(pptx_path, [slide_index])
        if not slides:
            raise ValueError(f"No slide found at index {slide_index}")

        slide_data = slides[0]
        shapes = slide_data.shapes
        print(f"        Found {len(shapes)} shapes")

        # Step 2: Detect template type (or use override)
        print("  [2/8] Detecting template type...")
        if template_type_override:
            template_type = template_type_override
            confidence = 1.0  # Manual selection = full confidence
            print(f"        Using override: {template_type} (manual selection)")
        else:
            template_type, confidence = self.type_detector.detect(shapes)
            print(f"        Detected: {template_type} ({confidence:.0%} confidence)")

        # Step 3: Identify components
        print("  [3/8] Identifying components...")
        components = self.component_identifier.identify(shapes, template_type)

        stage_count = len([c for c in components if c.role.startswith('stage_shape')])
        label_count = len([c for c in components if c.role == 'stage_label'])
        print(f"        Found {stage_count} stages, {label_count} labels")

        # Step 3.5: Apply semantic naming to shapes based on identified components
        print("  [3.5/8] Applying semantic names and meta tags...")
        # Map template type to category
        category_map = {
            'funnel': 'diagram', 'pyramid': 'diagram',
            'process_horizontal': 'process', 'process_vertical': 'process',
            'timeline': 'diagram', 'cycle': 'diagram', 'venn': 'diagram',
            'hierarchy': 'diagram', 'matrix_2x2': 'chart', 'matrix_grid': 'chart',
            'comparison': 'comparison', 'list': 'layout', 'cards': 'layout',
            'stats': 'chart', 'chart': 'chart', 'content': 'layout', 'media': 'media',
        }
        template_category = category_map.get(template_type, 'infographic')

        slides = apply_semantic_naming(
            slides=slides,
            template_type=template_type,
            template_category=template_category,
            components=components
        )

        named_count = sum(1 for s in slide_data.shapes if s.semantic_name)
        tagged_count = sum(1 for s in slide_data.shapes if s.meta_tags)
        print(f"        Named {named_count} shapes, tagged {tagged_count} shapes")

        # Step 4: Extract layout rules
        print("  [4/8] Extracting layout rules...")
        layout_rules = self.layout_extractor.extract(components, template_type)
        print(f"        Orientation: {layout_rules.orientation}")
        print(f"        Width progression: {layout_rules.width_progression:.2f}")
        print(f"        Colors: {len(layout_rules.color_palette)}")

        # Step 4.5: Extract color language (mathematical color patterns)
        print("  [4.5/8] Extracting color language...")
        color_language_data = None
        if layout_rules.color_palette and len(layout_rules.color_palette) >= 2:
            try:
                palette = ColorPalette.from_hex_list(layout_rules.color_palette)
                color_lang = ColorLanguage(palette)
                color_language_data = {
                    'original_colors': layout_rules.color_palette,
                    'harmony_type': color_lang.analysis.get('harmony_type', 'unknown'),
                    'base_hue': color_lang.base_hue,
                    'hue_intervals': color_lang.hue_intervals,
                    'hue_span': color_lang.analysis.get('hue_span', 0),
                    'saturation_profile': color_lang.saturation_profile,
                    'lightness_profile': color_lang.lightness_profile,
                    'avg_saturation': color_lang.avg_saturation,
                    'avg_lightness': color_lang.avg_lightness,
                    'color_count': len(layout_rules.color_palette),
                }
                print(f"        Harmony type: {color_language_data['harmony_type']}")
                print(f"        Base hue: {color_language_data['base_hue']:.0f}°")
                print(f"        Hue intervals: {[f'{i:+.0f}°' for i in color_language_data['hue_intervals']]}")
            except Exception as e:
                print(f"        Warning: Color language extraction failed: {e}")
        else:
            print(f"        Skipped (need at least 2 colors, found {len(layout_rules.color_palette) if layout_rules.color_palette else 0})")

        # Step 5: Extract text zones
        print("  [5/8] Extracting text zones...")
        # Build stage shape bounds for zone association
        stage_shapes = []
        for i, comp in enumerate([c for c in components if c.role.startswith('stage_shape')]):
            stage_shapes.append({
                'index': i,
                'x': comp.position[0],
                'y': comp.position[1],
                'w': comp.size[0],
                'h': comp.size[1],
            })

        # Need the original slide for text zone extraction
        prs = Presentation(pptx_path)
        slide = prs.slides[slide_index - 1]  # slide_index is 1-based

        text_zones = extract_text_zones(
            slide=slide,
            shapes=shapes,
            slide_width=slide_data.width,
            slide_height=slide_data.height,
            stage_shapes=stage_shapes if stage_shapes else None
        )

        zone_counts = {}
        for z in text_zones:
            zone_counts[z.zone_type] = zone_counts.get(z.zone_type, 0) + 1
        print(f"        Found {len(text_zones)} text zones: {zone_counts}")

        # Step 5.5: Extract design language using Claude
        print("  [5.5/8] Extracting design language...")
        design_language = None
        try:
            extractor = DesignLanguageExtractor()
            design_language = extractor.extract(
                shapes=shapes,
                components=components,
                layout_rules=layout_rules,
                text_zones=text_zones
            )
        except Exception as e:
            print(f"        Warning: Design language extraction failed: {e}")
            # Use fallback - will still work, just without semantic analysis
            design_language = DesignLanguage.default()

        # Create template ID early for zone storage and rules
        template_id = hashlib.md5(f"{pptx_path}:{slide_index}".encode()).hexdigest()[:12]

        # Step 5.75: Extract design rules (relationships, not just properties)
        print("  [5.75/8] Extracting design rules...")
        design_rules = None
        try:
            from design_rules import DesignRulesExtractor
            rules_extractor = DesignRulesExtractor()
            design_rules = rules_extractor.extract(
                template_id=template_id,
                template_type=template_type,
                components=components,
                shapes=shapes,
                text_zones=text_zones
            )
            print(f"        Position rules: {len(design_rules.position_rules)}")
            print(f"        Color relationships: {len(design_rules.color_relationships)}")
            print(f"        Overlap rules: {len(design_rules.overlap_rules)}")
            print(f"        Alignment rules: {len(design_rules.alignment_rules)}")
        except Exception as e:
            print(f"        Warning: Design rules extraction failed: {e}")
            import traceback
            traceback.print_exc()

        # Step 6: Store in database with semantic names
        print("  [6/8] Storing learned data...")
        store_stats = store_learned_shapes(slides, pptx_path, self.db, template_type)
        print(f"        Stored {store_stats['new_shapes']} new shapes")

        # Store text zones in database
        if text_zones:
            zone_dicts = [z.to_dict() for z in text_zones]
            zones_stored = self.db.store_text_zones(template_id, zone_dicts)
            print(f"        Stored {zones_stored} text zones")

        # Create template record
        name = template_name or f"{template_type}_{stage_count}stage"

        template = LearnedTemplate(
            id=template_id,
            name=name,
            template_type=template_type,
            confidence=confidence,
            components=components,
            layout_rules=layout_rules,
            source_pptx=pptx_path,
            source_slide=slide_index,
            learned_at=datetime.now().isoformat(),
            design_language=design_language,  # Claude AI design analysis
            color_language=color_language_data,  # Mathematical color patterns
        )

        # Store in memory
        self.templates[name] = template

        # Store in database
        # Map template type to allowed category
        category_map = {
            'funnel': 'diagram',
            'pyramid': 'diagram',
            'process': 'process',
            'process_flow_horizontal': 'process',
            'process_flow_vertical': 'process',
            'timeline': 'diagram',
            'comparison': 'comparison',
            'list': 'layout',
            'cycle': 'diagram',
            'cycle_diagram': 'diagram',
            'hierarchy': 'diagram',
            'matrix': 'chart',
            'venn': 'diagram',
            'hub_and_spoke': 'diagram',
            'generic': 'infographic',
        }
        db_category = category_map.get(template_type, 'infographic')

        self.db.insert_template(
            template_id=template_id,
            name=name,
            description=f"Auto-learned {template_type} template with {stage_count} stages",
            category=db_category,
            is_builtin=False
        )

        # Persist full template config for generation via TemplateRegistry
        # Include design language for intent-based selection
        design_language_dict = design_language.to_dict() if design_language else None
        self.db.save_learned_template(template, design_language=design_language_dict)
        print(f"        Saved template config with design language to database")

        # Save design rules (relationships, not just properties)
        if design_rules:
            self.db.save_design_rules(template_id, design_rules)

        print(f"\n[OK] Template '{name}' learned successfully!")
        print(f"   Ready to generate {template_type} infographics with any number of stages.")

        # Clean up source file after successful learning (if requested)
        if delete_source:
            try:
                source_path = Path(pptx_path)
                if source_path.exists():
                    source_path.unlink()
                    print(f"   Cleaned up source file: {source_path.name}")
            except Exception as e:
                print(f"   Warning: Could not delete source file: {e}")

        return template

    def generate(
        self,
        template_name: str,
        stages: List[str],
        output_path: str,
        **kwargs
    ) -> str:
        """
        Generate a PPTX using a learned template.

        Args:
            template_name: Name of the learned template
            stages: List of stage labels
            output_path: Where to save the generated PPTX
            **kwargs: Additional options (colors, title, etc.)

        Returns:
            Path to generated PPTX
        """
        if template_name not in self.templates:
            raise ValueError(f"Template '{template_name}' not found. Learn it first!")

        template = self.templates[template_name]
        return self.generator.generate(template, stages, output_path, **kwargs)

    def list_templates(self) -> List[str]:
        """List all learned templates."""
        return list(self.templates.keys())


# ═══════════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  Learn:    python auto_learn_pipeline.py learn <pptx_file> [template_name]")
        print("  Generate: python auto_learn_pipeline.py generate <template_name> <output.pptx> stage1 stage2 ...")
        sys.exit(1)

    command = sys.argv[1]
    pipeline = AutoLearnPipeline()

    if command == "learn":
        if len(sys.argv) < 3:
            print("Error: Please provide a PPTX file")
            sys.exit(1)

        pptx_path = sys.argv[2]
        template_name = sys.argv[3] if len(sys.argv) > 3 else None

        template = pipeline.learn_from_pptx(pptx_path, template_name)

        # Save template config
        config_path = Path(pptx_path).stem + "_template.json"
        with open(config_path, 'w') as f:
            json.dump(template.to_dict(), f, indent=2)
        print(f"\nTemplate config saved to: {config_path}")

    elif command == "generate":
        if len(sys.argv) < 5:
            print("Error: Please provide template_name, output_path, and stages")
            print("Usage: python auto_learn_pipeline.py generate <template_name> <output.pptx> [--title 'Title'] stage1 stage2 ...")
            sys.exit(1)

        template_name = sys.argv[2]
        output_path = sys.argv[3]
        remaining_args = sys.argv[4:]

        # Parse optional --title argument
        title = None
        stages = []
        i = 0
        while i < len(remaining_args):
            if remaining_args[i] == "--title" and i + 1 < len(remaining_args):
                title = remaining_args[i + 1]
                i += 2
            else:
                stages.append(remaining_args[i])
                i += 1

        if not stages:
            print("Error: Please provide at least one stage label")
            sys.exit(1)

        # Handle comma-separated stages (e.g., "Stage1,Stage2,Stage3")
        # This allows both "Stage1" "Stage2" "Stage3" and "Stage1,Stage2,Stage3" formats
        parsed_stages = []
        for s in stages:
            if ',' in s:
                parsed_stages.extend([part.strip() for part in s.split(',')])
            else:
                parsed_stages.append(s.strip())
        stages = [s for s in parsed_stages if s]  # Remove empty strings

        # Load template from config file
        config_path = f"{template_name}_template.json"
        if Path(config_path).exists():
            with open(config_path) as f:
                config = json.load(f)

            # Reconstruct template
            template = LearnedTemplate(
                id=config['id'],
                name=config['name'],
                template_type=config['template_type'],
                confidence=config['confidence'],
                components=[DetectedComponent(**c) for c in config['components']],
                layout_rules=LayoutRules(**config['layout_rules']) if config['layout_rules'] else None,
                source_pptx=config['source_pptx'],
                source_slide=config['source_slide'],
                color_language=config.get('color_language'),
            )
            pipeline.templates[template_name] = template

        result = pipeline.generate(template_name, stages, output_path, title=title)
        print(f"\nGenerated: {result}")

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)
