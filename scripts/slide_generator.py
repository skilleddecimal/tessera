"""
Slide Generator Module for InfographAI

Generates PowerPoint slides from natural language prompts.
Supports multiple template types and customization.
Uses Claude AI for intelligent content generation when available.
"""

import re
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

# Try to import Claude integration
try:
    from claude_integration import get_claude_generator, ClaudeSlideGenerator, DeckContent
    CLAUDE_AVAILABLE = True
except ImportError:
    CLAUDE_AVAILABLE = False
    DeckContent = None
    print("[SlideGenerator] Claude integration not available, using rule-based generation")

# Try to import template registry for learned templates
try:
    from template_registry import TemplateRegistry
    REGISTRY_AVAILABLE = True
except ImportError:
    REGISTRY_AVAILABLE = False
    print("[SlideGenerator] Template registry not available, using hardcoded layouts")

# Try to import TemplateGenerator for learned template generation
try:
    from auto_learn_pipeline import (
        TemplateGenerator,
        calculate_text_constraints,
        ShapeConstraint,
        TemplateConstraints
    )
    TEMPLATE_GENERATOR_AVAILABLE = True
except ImportError:
    TEMPLATE_GENERATOR_AVAILABLE = False
    calculate_text_constraints = None
    ShapeConstraint = None
    TemplateConstraints = None

# Try to import quality validator
try:
    from slide_quality_validator import SlideQualityValidator, ValidationResult
    VALIDATOR_AVAILABLE = True
except ImportError:
    VALIDATOR_AVAILABLE = False
    print("[SlideGenerator] Quality validator not available")

# Try to import pre-validator for layout feasibility checks
try:
    from pre_validator import PreValidator, validate_slide_content, SlideContent
    PRE_VALIDATOR_AVAILABLE = True
except ImportError:
    PRE_VALIDATOR_AVAILABLE = False
    PreValidator = None
    print("[SlideGenerator] Pre-validator not available")

# Try to import selection engine
try:
    from selection_engine import SelectionEngine, SelectionResult, get_selection_engine
    from content_analyzer import ContentProfile
    SELECTION_ENGINE_AVAILABLE = True
except ImportError:
    SELECTION_ENGINE_AVAILABLE = False
    SelectionEngine = None
    SelectionResult = None
    ContentProfile = None
    print("[SlideGenerator] Selection engine not available, using basic template detection")


@dataclass
class SlideContent:
    """Parsed content for a slide."""
    title: str
    items: List[str]
    template_type: str
    subtitle: Optional[str] = None
    item_descriptions: Optional[List[str]] = None
    colors: Optional[List[Tuple[int, int, int]]] = None
    ai_generated: bool = False
    funnel_style: Optional[str] = None  # horizontal, trapezoid, numbered, paired, split


# Template detection patterns
TEMPLATE_PATTERNS = {
    "funnel": [
        r"funnel", r"sales\s*funnel", r"conversion", r"stages?\s*(of|in)",
        r"pipeline", r"narrowing"
    ],
    "pyramid": [
        r"pyramid", r"hierarchy", r"levels?\s*of", r"maslow",
        r"structure", r"layers"
    ],
    "process_flow_horizontal": [
        r"process", r"steps?\s*(to|for|in)", r"workflow", r"procedure",
        r"phases?\s*(of|in)", r"how\s*to", r"stages"
    ],
    "timeline": [
        r"timeline", r"history", r"evolution", r"milestones?",
        r"roadmap", r"schedule"
    ],
    "comparison": [
        r"compare", r"vs\.?", r"versus", r"difference",
        r"pros?\s*(and|&)\s*cons?", r"advantages?"
    ],
    "cycle_diagram": [
        r"cycle", r"circular", r"loop", r"continuous",
        r"repeating", r"pdca"
    ],
    "bullet_list": [
        r"list", r"points?", r"items?", r"tips?",
        r"features?", r"benefits?"
    ],
    "stats": [
        r"statistics?", r"numbers?", r"metrics?", r"kpi",
        r"data", r"results?"
    ],
    "swot": [
        r"swot", r"strengths?\s*(and|&)", r"weaknesses?"
    ],
    "org_chart": [
        r"org\s*chart", r"organization", r"team\s*structure",
        r"reporting"
    ]
}

# Funnel style definitions (matching funnel.ts)
FUNNEL_STYLES = {
    "horizontal": {
        "keywords": ["sales", "pipeline", "revenue", "leads", "prospects", "deals", "opportunities", "crm"],
        "ideal_stages": (4, 8),
        "prefers_percentages": False,
        "description": "Horizontal bars with values - best for sales pipelines"
    },
    "trapezoid": {
        "keywords": ["conversion", "funnel", "journey", "drop-off", "customer", "user", "visitor", "retention"],
        "ideal_stages": (4, 8),
        "prefers_percentages": False,
        "description": "Classic V-shaped funnel - best for conversion funnels"
    },
    "numbered": {
        "keywords": ["step", "process", "stage", "workflow", "phase", "procedure", "sequence", "order"],
        "ideal_stages": (3, 6),
        "prefers_percentages": True,
        "description": "Numbered steps with bars - best for processes"
    },
    "paired": {
        "keywords": ["comparison", "rate", "percentage", "metric", "kpi", "performance", "benchmark"],
        "ideal_stages": (3, 6),
        "prefers_percentages": True,
        "description": "Paired bars with percentages - best for comparisons"
    },
    "split": {
        "keywords": ["total", "count", "number", "amount", "quantity", "volume", "growth", "change"],
        "ideal_stages": (3, 6),
        "prefers_percentages": False,
        "description": "Split value/label bars - best for totals and counts"
    }
}

# Default shape dimensions (in inches) for built-in templates
# These are the ACTUAL dimensions used in _generate_* methods
DEFAULT_SHAPE_DIMENSIONS = {
    "title": {
        "title": {"width": 12.333, "height": 0.8, "font_size": 32},
        "subtitle": {"width": 12.333, "height": 0.6, "font_size": 18},
    },
    "bullet_list": {
        "title": {"width": 12.333, "height": 0.8, "font_size": 28},
        "item": {"width": 11.333, "height": 0.7, "font_size": 14},
        "max_items": 8,
    },
    "comparison": {
        "title": {"width": 12.333, "height": 0.8, "font_size": 28},
        "header": {"width": 6.0, "height": 0.6, "font_size": 16},
        "item": {"width": 5.6, "height": 0.5, "font_size": 12},
        "max_items": 8,  # 4 per side
    },
    "timeline": {
        "title": {"width": 12.333, "height": 0.8, "font_size": 28},
        "label": {"width": 1.6, "height": 0.6, "font_size": 11},
        "description": {"width": 2.0, "height": 0.7, "font_size": 9},
        "max_items": 6,
    },
    "funnel": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        # Funnel stages vary in width - calculate based on stage index
        "stage_widths": [5.0, 4.47, 3.93, 3.4, 2.87, 2.33, 1.8],  # 6 stages linear from 5.0 to 1.8
        "stage_height": 0.75,
        "label_font_size": 14,
        "value_width": 2.0,
        "value_height": 0.45,
        "value_font_size": 12,
        "max_items": 6,
    },
    "pyramid": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        # Pyramid stages vary - widest at bottom
        "stage_widths": [6.0, 5.2, 4.4, 3.6, 2.8],  # 5 stages
        "stage_height": 0.8,
        "label_font_size": 14,
        "max_items": 5,
    },
    "process_flow_horizontal": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        "stage": {"width": 1.8, "height": 1.2, "font_size": 12},
        "max_items": 6,
    },
    "cycle_diagram": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        "node": {"width": 1.2, "height": 1.2, "font_size": 11},  # Circular, so width=height
        "max_items": 6,
    },
    "stats": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        "stat_value": {"width": 2.5, "height": 0.8, "font_size": 28},
        "stat_label": {"width": 2.5, "height": 0.5, "font_size": 12},
        "max_items": 4,
    },
    "hierarchy": {
        "title": {"width": 12.333, "height": 0.6, "font_size": 24},
        "node": {"width": 2.0, "height": 0.6, "font_size": 12},
        "max_items": 7,
    },
}


def build_default_template_constraints(
    template_type: str,
    num_items: int = None
) -> 'TemplateConstraints':
    """
    Build TemplateConstraints from default shape dimensions.

    This ensures even built-in templates have precise shape-specific
    constraints calculated from actual shape geometry.

    Args:
        template_type: Type of template (funnel, bullet_list, etc.)
        num_items: Number of items (for variable-width shapes like funnel)

    Returns:
        TemplateConstraints with per-shape text limits
    """
    if TemplateConstraints is None or ShapeConstraint is None:
        return None

    if calculate_text_constraints is None:
        return None

    dims = DEFAULT_SHAPE_DIMENSIONS.get(template_type)
    if not dims:
        return None

    tc = TemplateConstraints(
        template_id=f"default_{template_type}",
        template_type=template_type,
        shape_constraints={}
    )

    # Title constraint (common to all)
    if "title" in dims:
        t = dims["title"]
        calc = calculate_text_constraints(t["width"], t["height"], t.get("font_size", 24))
        tc.title_constraint = ShapeConstraint(
            shape_id="title",
            shape_role="title",
            max_chars_per_line=calc["max_chars_per_line"],
            max_lines=calc["max_lines"],
            total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
            font_size_pt=t.get("font_size", 24),
            stage_index=-1
        )
        tc.shape_constraints["title"] = tc.title_constraint

    # Handle different template types
    if template_type == "bullet_list":
        item_dims = dims["item"]
        calc = calculate_text_constraints(
            item_dims["width"], item_dims["height"], item_dims.get("font_size", 14)
        )
        max_items = dims.get("max_items", 8)
        for i in range(max_items):
            sc = ShapeConstraint(
                shape_id=f"item_{i+1}",
                shape_role="item",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=calc["max_lines"],
                total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
                font_size_pt=item_dims.get("font_size", 14),
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[f"item_{i+1}"] = sc

    elif template_type == "comparison":
        # Headers
        header_dims = dims["header"]
        calc = calculate_text_constraints(
            header_dims["width"], header_dims["height"], header_dims.get("font_size", 16)
        )
        for i, name in enumerate(["left_header", "right_header"]):
            sc = ShapeConstraint(
                shape_id=name,
                shape_role="header",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=1,
                total_max_chars=calc["max_chars_per_line"],
                font_size_pt=header_dims.get("font_size", 16),
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[name] = sc

        # Items (4 per side)
        item_dims = dims["item"]
        calc = calculate_text_constraints(
            item_dims["width"], item_dims["height"], item_dims.get("font_size", 12)
        )
        for i in range(dims.get("max_items", 8)):
            side = "left" if i < 4 else "right"
            sc = ShapeConstraint(
                shape_id=f"{side}_item_{(i % 4) + 1}",
                shape_role="item",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=calc["max_lines"],
                total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
                font_size_pt=item_dims.get("font_size", 12),
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[f"{side}_item_{(i % 4) + 1}"] = sc

    elif template_type == "timeline":
        label_dims = dims["label"]
        desc_dims = dims["description"]

        label_calc = calculate_text_constraints(
            label_dims["width"], label_dims["height"], label_dims.get("font_size", 11)
        )
        desc_calc = calculate_text_constraints(
            desc_dims["width"], desc_dims["height"], desc_dims.get("font_size", 9)
        )

        for i in range(dims.get("max_items", 6)):
            # Label
            sc_label = ShapeConstraint(
                shape_id=f"stage_{i+1}_label",
                shape_role="stage_label",
                max_chars_per_line=label_calc["max_chars_per_line"],
                max_lines=label_calc["max_lines"],
                total_max_chars=label_calc["max_chars_per_line"] * label_calc["max_lines"],
                font_size_pt=label_dims.get("font_size", 11),
                stage_index=i
            )
            tc.label_constraints.append(sc_label)
            tc.shape_constraints[f"stage_{i+1}_label"] = sc_label

            # Description
            sc_desc = ShapeConstraint(
                shape_id=f"stage_{i+1}_description",
                shape_role="description",
                max_chars_per_line=desc_calc["max_chars_per_line"],
                max_lines=desc_calc["max_lines"],
                total_max_chars=desc_calc["max_chars_per_line"] * desc_calc["max_lines"],
                font_size_pt=desc_dims.get("font_size", 9),
                stage_index=i
            )
            tc.description_constraints.append(sc_desc)
            tc.shape_constraints[f"stage_{i+1}_description"] = sc_desc

    elif template_type in ("funnel", "pyramid"):
        stage_widths = dims.get("stage_widths", [3.0] * 6)
        stage_height = dims.get("stage_height", 0.75)
        font_size = dims.get("label_font_size", 14)

        actual_items = num_items or len(stage_widths)

        for i in range(min(actual_items, len(stage_widths))):
            width = stage_widths[i] if i < len(stage_widths) else stage_widths[-1]
            calc = calculate_text_constraints(width, stage_height, font_size)

            sc = ShapeConstraint(
                shape_id=f"stage_{i+1}_label",
                shape_role="stage_label",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=calc["max_lines"],
                total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
                font_size_pt=font_size,
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[f"stage_{i+1}_label"] = sc

        # Value/description shapes for funnel
        if "value_width" in dims:
            val_calc = calculate_text_constraints(
                dims["value_width"], dims["value_height"], dims.get("value_font_size", 12)
            )
            for i in range(actual_items):
                sc_val = ShapeConstraint(
                    shape_id=f"stage_{i+1}_value",
                    shape_role="value",
                    max_chars_per_line=val_calc["max_chars_per_line"],
                    max_lines=1,
                    total_max_chars=val_calc["max_chars_per_line"],
                    font_size_pt=dims.get("value_font_size", 12),
                    stage_index=i
                )
                tc.description_constraints.append(sc_val)
                tc.shape_constraints[f"stage_{i+1}_value"] = sc_val

    elif template_type == "process_flow_horizontal":
        stage_dims = dims["stage"]
        calc = calculate_text_constraints(
            stage_dims["width"], stage_dims["height"], stage_dims.get("font_size", 12)
        )

        for i in range(dims.get("max_items", 6)):
            sc = ShapeConstraint(
                shape_id=f"stage_{i+1}_label",
                shape_role="stage_label",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=calc["max_lines"],
                total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
                font_size_pt=stage_dims.get("font_size", 12),
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[f"stage_{i+1}_label"] = sc

    elif template_type == "cycle_diagram":
        node_dims = dims["node"]
        calc = calculate_text_constraints(
            node_dims["width"], node_dims["height"], node_dims.get("font_size", 11)
        )

        for i in range(dims.get("max_items", 6)):
            sc = ShapeConstraint(
                shape_id=f"node_{i+1}_label",
                shape_role="node_label",
                max_chars_per_line=calc["max_chars_per_line"],
                max_lines=calc["max_lines"],
                total_max_chars=calc["max_chars_per_line"] * calc["max_lines"],
                font_size_pt=node_dims.get("font_size", 11),
                stage_index=i
            )
            tc.label_constraints.append(sc)
            tc.shape_constraints[f"node_{i+1}_label"] = sc

    elif template_type == "stats":
        val_dims = dims["stat_value"]
        label_dims = dims["stat_label"]

        val_calc = calculate_text_constraints(
            val_dims["width"], val_dims["height"], val_dims.get("font_size", 28)
        )
        label_calc = calculate_text_constraints(
            label_dims["width"], label_dims["height"], label_dims.get("font_size", 12)
        )

        for i in range(dims.get("max_items", 4)):
            sc_val = ShapeConstraint(
                shape_id=f"stat_{i+1}_value",
                shape_role="stat_value",
                max_chars_per_line=val_calc["max_chars_per_line"],
                max_lines=1,
                total_max_chars=val_calc["max_chars_per_line"],
                font_size_pt=val_dims.get("font_size", 28),
                stage_index=i
            )
            tc.label_constraints.append(sc_val)
            tc.shape_constraints[f"stat_{i+1}_value"] = sc_val

            sc_label = ShapeConstraint(
                shape_id=f"stat_{i+1}_label",
                shape_role="stat_label",
                max_chars_per_line=label_calc["max_chars_per_line"],
                max_lines=label_calc["max_lines"],
                total_max_chars=label_calc["max_chars_per_line"] * label_calc["max_lines"],
                font_size_pt=label_dims.get("font_size", 12),
                stage_index=i
            )
            tc.description_constraints.append(sc_label)
            tc.shape_constraints[f"stat_{i+1}_label"] = sc_label

    return tc


def _smart_truncate(text: str, max_chars: int) -> str:
    """
    Truncate to fit, ONLY at sentence boundaries to preserve complete thoughts.
    NO "…" or "..." artifacts - these trigger validator penalties.
    If no sentence boundary, fall back to word boundary (without adding periods).
    """
    if not text or len(text) <= max_chars:
        return text

    truncated = text[:max_chars]

    # First try: find last sentence boundary (period, !, or ?)
    # Must find punctuation followed by space or at end
    for punct in ['. ', '! ', '? ']:
        last_sentence = truncated.rfind(punct)
        if last_sentence > max_chars * 0.4:  # Keep at least 40% of content
            return truncated[:last_sentence + 1].strip()

    # Check for sentence ending at exact end of truncation
    if truncated and truncated[-1] in '.!?':
        return truncated.strip()

    # Fallback: word boundary without adding period (preserves natural ending)
    last_space = truncated.rfind(' ')
    if last_space > max_chars * 0.5:
        truncated = truncated[:last_space]

    # Remove trailing punctuation that looks incomplete
    return truncated.rstrip('.,;:-–—').strip()


def enforce_content_constraints(
    content: 'SlideContent',
    template_constraints: 'TemplateConstraints'
) -> 'SlideContent':
    """
    Enforce constraints deterministically - NO truncation artifacts.

    Instead of "Marketing Strategy..." use "Marketing Strategy"
    Cuts at word boundary, removes trailing punctuation.
    This ensures content fits on first attempt without triggering
    validator penalties for "…" artifacts.
    """
    from claude_integration import SlideContent as SC

    if not template_constraints:
        return content

    title = content.title or ""
    items = list(content.items) if content.items else []
    descriptions = list(content.item_descriptions) if content.item_descriptions else []

    # Enforce title
    if template_constraints.title_constraint:
        max_chars = template_constraints.title_constraint.total_max_chars
        title = _smart_truncate(title, max_chars)

    # Enforce items - each has its own constraint
    for i, item in enumerate(items):
        if i < len(template_constraints.label_constraints):
            max_chars = template_constraints.label_constraints[i].total_max_chars
            items[i] = _smart_truncate(item, max_chars)

    # Enforce descriptions
    for i, desc in enumerate(descriptions):
        if desc and i < len(template_constraints.description_constraints):
            max_chars = template_constraints.description_constraints[i].total_max_chars
            descriptions[i] = _smart_truncate(desc, max_chars)

    return SC(
        title=title,
        subtitle=content.subtitle,
        items=items,
        item_descriptions=descriptions,
        template_type=content.template_type,
        color_suggestion=content.color_suggestion,
        notes=getattr(content, 'notes', None),
        funnel_style=getattr(content, 'funnel_style', None)
    )


# Default text constraints for builtin templates
# Based on typical shape sizes in PowerPoint (13.33" x 7.5" widescreen slide)
# More generous limits to avoid excessive truncation
DEFAULT_TEMPLATE_CONSTRAINTS = {
    "funnel": {
        "label_max_chars": 25,       # Funnel bars are ~3" wide
        "label_max_lines": 2,
        "description_max_chars": 40,
        "max_items": 6,
        "title_max_chars": 50,
    },
    "pyramid": {
        "label_max_chars": 25,
        "label_max_lines": 2,
        "description_max_chars": 40,
        "max_items": 5,
        "title_max_chars": 50,
    },
    "process_flow_horizontal": {
        "label_max_chars": 20,       # Process boxes
        "label_max_lines": 2,
        "description_max_chars": 50,
        "max_items": 6,
        "title_max_chars": 50,
    },
    "timeline": {
        "label_max_chars": 20,
        "label_max_lines": 2,
        "description_max_chars": 60,
        "max_items": 6,
        "title_max_chars": 50,
    },
    "comparison": {
        "label_max_chars": 25,
        "label_max_lines": 2,
        "description_max_chars": 60,
        "min_items": 6,  # 3 per side (header + 2 items each)
        "max_items": 8,
        "title_max_chars": 50,
    },
    "cycle_diagram": {
        "label_max_chars": 15,       # Cycle nodes are circular, less space
        "label_max_lines": 2,
        "description_max_chars": 40,
        "max_items": 6,
        "title_max_chars": 50,
    },
    "bullet_list": {
        "label_max_chars": 50,       # Bullet points can be longer
        "label_max_lines": 2,
        "description_max_chars": 100,
        "max_items": 7,
        "title_max_chars": 60,
    },
    "stats": {
        "label_max_chars": 20,       # Stats labels (e.g., "$4.45M", "277 Days")
        "label_max_lines": 1,
        "description_max_chars": 55,  # Context for stats needs more space
        "max_items": 4,
        "title_max_chars": 50,
    },
    "hierarchy": {
        "label_max_chars": 20,
        "label_max_lines": 2,
        "description_max_chars": 50,
        "max_items": 7,
        "title_max_chars": 50,
    },
    "title": {
        "label_max_chars": 60,
        "label_max_lines": 1,
        "description_max_chars": 100,  # Subtitle can be longer
        "max_items": 3,
        "title_max_chars": 60,
    },
}

# Color palettes
COLOR_PALETTES = {
    "blue_gradient": [
        (59, 130, 246), (37, 99, 235), (29, 78, 216), (30, 64, 175), (30, 58, 138)
    ],
    "green_gradient": [
        (34, 197, 94), (22, 163, 74), (21, 128, 61), (22, 101, 52), (20, 83, 45)
    ],
    "rainbow": [
        (239, 68, 68), (249, 115, 22), (234, 179, 8), (34, 197, 94), (59, 130, 246), (139, 92, 246)
    ],
    "corporate": [
        (30, 41, 59), (51, 65, 85), (71, 85, 105), (100, 116, 139), (148, 163, 184)
    ],
    "warm": [
        (239, 68, 68), (249, 115, 22), (245, 158, 11), (234, 179, 8), (253, 224, 71)
    ],
    "cool": [
        (6, 182, 212), (14, 165, 233), (59, 130, 246), (99, 102, 241), (139, 92, 246)
    ],
    "professional": [
        (59, 130, 246), (16, 185, 129), (245, 158, 11), (239, 68, 68), (139, 92, 246)
    ]
}


class SlideGenerator:
    """Generates PowerPoint slides from prompts."""

    def __init__(self, output_dir: str = None, api_key: str = None):
        if output_dir is None:
            output_dir = str(Path(__file__).parent.parent / "output" / "generated")
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Initialize Claude if available
        self.claude = None
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if CLAUDE_AVAILABLE and self.api_key:
            try:
                self.claude = get_claude_generator(self.api_key)
                print("[SlideGenerator] Claude AI integration enabled")
            except Exception as e:
                print(f"[SlideGenerator] Claude init failed: {e}")
                self.claude = None

        # Initialize template registry for learned templates
        self.registry = None
        self.template_generator = None
        if REGISTRY_AVAILABLE:
            try:
                self.registry = TemplateRegistry()
                template_counts = self.registry.count_templates()
                # count_templates returns {'type': {'total': n, 'builtin': n, 'learned': n}}
                total = sum(c.get('total', 0) if isinstance(c, dict) else c for c in template_counts.values())
                print(f"[SlideGenerator] Template registry enabled ({total} learned templates)")
            except Exception as e:
                print(f"[SlideGenerator] Registry init failed: {e}")
                self.registry = None

        if TEMPLATE_GENERATOR_AVAILABLE and self.registry and self.registry.db:
            try:
                self.template_generator = TemplateGenerator(self.registry.db)
            except Exception as e:
                print(f"[SlideGenerator] TemplateGenerator init failed: {e}")

        # Initialize selection engine for intelligent template/style selection
        self.selection_engine = None
        if SELECTION_ENGINE_AVAILABLE:
            try:
                self.selection_engine = get_selection_engine(template_registry=self.registry)
                print("[SlideGenerator] Selection engine enabled")
            except Exception as e:
                print(f"[SlideGenerator] Selection engine init failed: {e}")
                self.selection_engine = None

        # Initialize pre-validator for layout feasibility checks
        self.pre_validator = None
        if PRE_VALIDATOR_AVAILABLE:
            try:
                self.pre_validator = PreValidator()
                print("[SlideGenerator] Pre-validator enabled")
            except Exception as e:
                print(f"[SlideGenerator] Pre-validator init failed: {e}")
                self.pre_validator = None

    def select_template_intelligent(
        self,
        prompt: str,
        title: str,
        items: List[str],
        descriptions: List[str] = None,
        user_id: int = None
    ) -> SelectionResult:
        """
        Use selection engine for intelligent template selection.

        Falls back to basic pattern matching if selection engine unavailable.
        """
        if self.selection_engine:
            return self.selection_engine.select(
                prompt=prompt,
                title=title,
                items=items,
                descriptions=descriptions,
                user_id=user_id
            )

        # Fallback: basic detection
        template_type = self.detect_template(prompt)
        return SelectionResult(
            template_type=template_type,
            confidence=0.5
        ) if SelectionResult else {"template_type": template_type, "confidence": 0.5}

    def detect_template(self, prompt: str) -> str:
        """Detect the best template type from prompt."""
        prompt_lower = prompt.lower()

        scores = {}
        for template, patterns in TEMPLATE_PATTERNS.items():
            score = 0
            for pattern in patterns:
                if re.search(pattern, prompt_lower):
                    score += 1
            if score > 0:
                scores[template] = score

        if scores:
            return max(scores, key=scores.get)
        return "process_flow_horizontal"  # Default

    def select_funnel_style(self, title: str, items: List[str], subtitle: str = None) -> str:
        """Select the best funnel style based on semantic context."""
        # Combine text for keyword matching
        text = " ".join([
            title.lower() if title else "",
            subtitle.lower() if subtitle else "",
            " ".join(item.lower() for item in items)
        ])

        # Score each style
        scores = []
        for style_name, config in FUNNEL_STYLES.items():
            score = 0

            # Keyword matching
            for keyword in config["keywords"]:
                if keyword in text:
                    # Exact word boundary match = 3 points
                    if re.search(rf"\b{keyword}\b", text):
                        score += 3
                    else:
                        score += 1

            # Stage count preference
            min_stages, max_stages = config["ideal_stages"]
            if min_stages <= len(items) <= max_stages:
                score += 2

            scores.append((style_name, score))

        # Sort by score descending
        scores.sort(key=lambda x: x[1], reverse=True)

        # Return best match, default to trapezoid if no clear winner
        if scores[0][1] > 0:
            return scores[0][0]
        return "trapezoid"

    def extract_content(self, prompt: str, constraints: Dict[str, Any] = None) -> SlideContent:
        """Extract structured content from natural language prompt.

        Args:
            prompt: Natural language description of desired slide
            constraints: Optional text constraints from learned template
        """

        # Try Claude AI first if available
        if self.claude:
            try:
                print(f"[SlideGenerator] Using Claude AI for: {prompt[:50]}...")
                # Use constraint-aware generation if constraints provided
                if constraints and hasattr(self.claude, 'generate_content_with_constraints'):
                    claude_content = self.claude.generate_content_with_constraints(prompt, constraints)
                else:
                    claude_content = self.claude.generate_content(prompt)
                return SlideContent(
                    title=claude_content.title,
                    items=claude_content.items,
                    template_type=claude_content.template_type,
                    subtitle=claude_content.subtitle,
                    item_descriptions=claude_content.item_descriptions,
                    ai_generated=True,
                    funnel_style=claude_content.funnel_style
                )
            except Exception as e:
                print(f"[SlideGenerator] Claude failed, falling back to rules: {e}")

        # Fallback to rule-based extraction
        print("[SlideGenerator] Using rule-based content extraction")

        # Try to find title in quotes
        title_match = re.search(r'"([^"]+)"', prompt)
        if title_match:
            title = title_match.group(1)
        else:
            # Generate title from prompt
            title = self._generate_title(prompt)

        # Extract items (numbered or bulleted)
        items = self._extract_items(prompt)

        # If no items found, try to generate from context
        if not items:
            items = self._generate_items(prompt)

        # Detect template
        template_type = self.detect_template(prompt)

        # Extract subtitle if present
        subtitle = self._extract_subtitle(prompt)

        return SlideContent(
            title=title,
            items=items,
            template_type=template_type,
            subtitle=subtitle,
            ai_generated=False
        )

    def _generate_title(self, prompt: str) -> str:
        """Generate a title from the prompt."""
        # Common patterns for extracting topic
        patterns = [
            r"(?:about|on|for|regarding)\s+(?:the\s+)?(.+?)(?:\.|,|$)",
            r"(?:talk|talks|talking)\s+about\s+(.+?)(?:\.|,|$)",
            r"(?:slide|presentation)\s+(?:about|on|for)\s+(.+?)(?:\.|,|$)",
            r"(?:phases?|stages?|steps?)\s+(?:of|in)\s+(?:a\s+)?(.+?)(?:\.|,|$)",
        ]

        for pattern in patterns:
            match = re.search(pattern, prompt, re.IGNORECASE)
            if match:
                topic = match.group(1).strip()
                # Capitalize properly
                return ' '.join(word.capitalize() for word in topic.split())

        # Fallback: use first meaningful words
        words = prompt.split()[:6]
        return ' '.join(word.capitalize() for word in words if len(word) > 2)

    def _extract_items(self, prompt: str) -> List[str]:
        """Extract list items from prompt."""
        items = []

        # Try numbered list (1. 2. 3. or 1) 2) 3))
        numbered = re.findall(r'(?:^|\s)(?:\d+[\.\)]\s*)([A-Za-z][^,\.\d]+)', prompt)
        if numbered:
            return [item.strip() for item in numbered]

        # Try comma-separated list with keywords
        list_patterns = [
            r"(?:include|including|such as|like|are)[:]*\s*([^\.]+)",
            r"(?:phases?|stages?|steps?)[:]*\s*([^\.]+)",
        ]

        for pattern in list_patterns:
            match = re.search(pattern, prompt, re.IGNORECASE)
            if match:
                content = match.group(1)
                # Split by comma, "and", or semicolon
                parts = re.split(r',\s*|\s+and\s+|\s*;\s*', content)
                items = [p.strip() for p in parts if p.strip() and len(p.strip()) > 1]
                if items:
                    return items

        return items

    def _generate_items(self, prompt: str) -> List[str]:
        """Generate items based on common patterns."""
        prompt_lower = prompt.lower()

        # Sales/funnel related
        if any(word in prompt_lower for word in ["sale", "funnel", "pipeline"]):
            return ["Prospecting", "Qualification", "Presentation", "Proposal", "Negotiation", "Closing"]

        # Process/steps related
        if any(word in prompt_lower for word in ["process", "step", "workflow"]):
            return ["Planning", "Execution", "Review", "Optimization"]

        # Phase related
        if "phase" in prompt_lower:
            return ["Phase 1", "Phase 2", "Phase 3", "Phase 4"]

        # Project related
        if "project" in prompt_lower:
            return ["Initiation", "Planning", "Execution", "Monitoring", "Closure"]

        # Marketing related
        if "marketing" in prompt_lower:
            return ["Awareness", "Interest", "Consideration", "Purchase", "Loyalty"]

        # Default items
        return ["Step 1", "Step 2", "Step 3", "Step 4"]

    def _extract_subtitle(self, prompt: str) -> Optional[str]:
        """Extract subtitle if present."""
        patterns = [
            r"subtitle[:\s]+[\"']([^\"']+)[\"']",
            r"with\s+(?:the\s+)?subtitle\s+[\"']([^\"']+)[\"']",
        ]

        for pattern in patterns:
            match = re.search(pattern, prompt, re.IGNORECASE)
            if match:
                return match.group(1)

        return None

    def generate(self, prompt: str, output_filename: str = None,
                 color_palette: str = "professional",
                 template_id: str = None,
                 selection_mode: str = "semantic",
                 user_id: int = None) -> Dict[str, Any]:
        """Generate PowerPoint slide(s) from prompt.

        Intelligently determines if user wants a single slide or full deck
        based on the prompt content.

        Args:
            prompt: Natural language description of desired slide/deck
            output_filename: Optional custom filename
            color_palette: Color scheme to use
            template_id: Specific learned template ID to use
            selection_mode: How to select templates - 'semantic', 'random', 'newest'
            user_id: Optional user ID for preference-based selection
        """
        # Get colors
        colors = COLOR_PALETTES.get(color_palette, COLOR_PALETTES["professional"])

        # Store selection result for later use
        selection_result = None

        # Detect template type - use intelligent selection if available
        if self.selection_engine and not template_id:
            # For initial detection, we don't have content yet
            # Selection engine will be used more fully after Claude generates content
            detected_type = self.detect_template(prompt)
            print(f"[SlideGenerator] Initial template detection: {detected_type}")
            if user_id:
                print(f"[SlideGenerator] User preferences will be applied for user {user_id}")
        else:
            detected_type = self.detect_template(prompt)
            print(f"[SlideGenerator] Detected template type: {detected_type}")

        # Try to get constraints from learned template first
        constraints = None
        detected_template = None
        template_constraints = None  # Shape-specific constraints
        if self.registry:
            try:
                # Look up learned template for this type to get constraints
                detected_template = self.registry.select_template(
                    template_type=detected_type,
                    title="",  # No title yet
                    items=[],  # No items yet
                    selection_mode=selection_mode,
                    template_id=template_id
                )

                if detected_template and hasattr(detected_template, 'layout_rules') and detected_template.layout_rules:
                    rules = detected_template.layout_rules

                    # Extract shape-specific constraints (preferred)
                    if hasattr(rules, 'shape_constraints') and rules.shape_constraints:
                        template_constraints = rules.shape_constraints
                        print(f"[SlideGenerator] Using shape-specific constraints from template")

                    # Also extract legacy aggregated constraints for fallback
                    # Note: stage_count is the LEARNED count, not a hard limit
                    # Layout scales to accommodate more stages using width_progression etc.
                    constraints = {
                        'label_max_chars': getattr(rules, 'label_max_chars', 25),
                        'label_max_lines': getattr(rules, 'label_max_lines', 2),
                        'max_items': 10,  # Allow up to 10 stages; layout will scale
                        'description_max_chars': getattr(rules, 'description_max_chars', 15),
                        'title_max_chars': getattr(rules, 'title_max_chars', 40),
                        'learned_stage_count': getattr(rules, 'stage_count', None),  # For reference
                    }

                    # Extract data types from template components
                    if hasattr(detected_template, 'components') and detected_template.components:
                        data_types = {}
                        for component in detected_template.components:
                            if hasattr(component, 'applicability') and component.applicability:
                                app = component.applicability
                                role = getattr(component, 'role', 'item')
                                types = getattr(app, 'data_types', None)
                                if types and types != ['free_text']:
                                    data_types[role] = types
                        if data_types:
                            constraints['data_types'] = data_types

                    print(f"[SlideGenerator] Using constraints from learned template: {detected_template.name}")
            except Exception as e:
                print(f"[SlideGenerator] Could not load learned template: {e}")

        # Fall back to default constraints for builtin templates
        if not constraints:
            constraints = DEFAULT_TEMPLATE_CONSTRAINTS.get(detected_type)
            if constraints:
                print(f"[SlideGenerator] Using default constraints for '{detected_type}'")
            else:
                # Generic fallback
                constraints = {
                    'label_max_chars': 20,
                    'label_max_lines': 2,
                    'max_items': 6,
                    'description_max_chars': 20,
                    'title_max_chars': 40,
                }
                print(f"[SlideGenerator] Using generic default constraints")

        # Generate shape-specific constraints from default dimensions if not from learned template
        if not template_constraints:
            template_constraints = build_default_template_constraints(detected_type)
            if template_constraints:
                print(f"[SlideGenerator] Built shape-specific constraints from default dimensions")

        print(f"[SlideGenerator] Constraints: label={constraints['label_max_chars']} chars, max_items={constraints['max_items']}")

        # Try Claude AI for intelligent single/deck detection
        deck_content = None
        if self.claude:
            try:
                print(f"[SlideGenerator] Using Claude AI for: {prompt[:50]}...")
                deck_content = self.claude.generate_deck_or_slide(
                    prompt, color_palette,
                    constraints=constraints,
                    template_constraints=template_constraints
                )

                if deck_content.is_deck:
                    print(f"[SlideGenerator] Detected DECK request: {len(deck_content.slides)} slides")
                else:
                    print(f"[SlideGenerator] Detected SINGLE SLIDE request")

            except Exception as e:
                print(f"[SlideGenerator] Claude failed, falling back to single slide: {e}")
                deck_content = None

        # If no deck content from Claude, fall back to single slide extraction
        if not deck_content:
            content = self.extract_content(prompt)
            # Wrap in a single-slide deck
            from claude_integration import DeckContent as DC
            deck_content = DC(
                deck_title=content.title,
                slides=[content],
                is_deck=False
            ) if DC else None

            # If DeckContent not available, generate single slide directly
            if not deck_content:
                return self._generate_single_slide(content, colors, output_filename, template_id, selection_mode)

        # Generate filename
        if output_filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_title = re.sub(r'[^\w\s-]', '', deck_content.deck_title[:30]).strip().replace(' ', '_')
            output_filename = f"{safe_title}_{timestamp}.pptx"

        output_path = self.output_dir / output_filename

        # Generate the presentation
        if deck_content.is_deck and len(deck_content.slides) > 1:
            # Multi-slide deck generation
            return self._generate_deck(
                deck_content, colors, output_path, output_filename,
                template_id, selection_mode, template_constraints
            )
        else:
            # Single slide generation
            content = deck_content.slides[0] if deck_content.slides else self.extract_content(prompt)
            return self._generate_single_slide(content, colors, output_filename, template_id, selection_mode)

    def _generate_single_slide(self, content: SlideContent, colors: List[Tuple],
                                output_filename: str, template_id: str = None,
                                selection_mode: str = "semantic") -> Dict[str, Any]:
        """Generate a single slide."""
        # Generate filename if not provided
        if output_filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_title = re.sub(r'[^\w\s-]', '', content.title[:30]).strip().replace(' ', '_')
            output_filename = f"{safe_title}_{timestamp}.pptx"

        output_path = self.output_dir / output_filename

        # Pre-validation: Check layout feasibility before generating
        pre_validation_result = None
        if self.pre_validator and PRE_VALIDATOR_AVAILABLE:
            try:
                # Get text zones from template if available
                text_zones = []
                if self.registry and self.registry.db:
                    learned_template = self.registry.select_template(
                        template_type=content.template_type,
                        title=content.title,
                        items=content.items,
                        selection_mode=selection_mode,
                        template_id=template_id
                    )
                    if learned_template:
                        text_zones = self.registry.db.get_text_zones(learned_template.id)

                # Create pre-validation content
                pre_content = SlideContent(
                    title=content.title,
                    subtitle=getattr(content, 'subtitle', ''),
                    items=content.items,
                    item_descriptions=getattr(content, 'item_descriptions', []),
                    template_type=content.template_type
                )

                pre_validation_result = self.pre_validator.validate(
                    content.template_type, pre_content, text_zones
                )

                if not pre_validation_result.valid:
                    print(f"[PreValidator] Issues detected:")
                    for issue in pre_validation_result.issues:
                        print(f"  - {issue}")
                    for suggestion in pre_validation_result.suggestions:
                        print(f"  Suggestion: {suggestion}")

                    # Apply adjustments if available
                    if pre_validation_result.adjusted_content:
                        adjusted = pre_validation_result.adjusted_content
                        content.items = adjusted.items
                        if hasattr(content, 'item_descriptions'):
                            content.item_descriptions = adjusted.item_descriptions
                        if adjusted.title != content.title:
                            content.title = adjusted.title
                        print(f"[PreValidator] Applied content adjustments")
                else:
                    print(f"[PreValidator] Content validated successfully")
            except Exception as e:
                print(f"[PreValidator] Validation error (continuing anyway): {e}")

        # Try learned templates first
        used_learned_template = False
        learned_template_name = None

        if self.registry and self.template_generator:
            try:
                learned_template = self.registry.select_template(
                    template_type=content.template_type,
                    title=content.title,
                    items=content.items,
                    selection_mode=selection_mode,
                    template_id=template_id
                )

                if learned_template:
                    print(f"[SlideGenerator] Using learned template: {learned_template.name}")
                    success = self._generate_from_learned(
                        learned_template, content, colors, output_path
                    )
                    if success:
                        used_learned_template = True
                        learned_template_name = learned_template.name
                    else:
                        print(f"[SlideGenerator] Learned template generation failed, using default")
            except Exception as e:
                print(f"[SlideGenerator] Registry error: {e}, using default generator")

        # Fallback to hardcoded generators
        if not used_learned_template:
            print(f"[SlideGenerator] Using default generator for '{content.template_type}'")
            self._generate_slide_by_type(content, colors, output_path)

        return {
            "success": True,
            "file_path": str(output_path),
            "filename": output_filename,
            "template_type": content.template_type,
            "funnel_style": content.funnel_style if content.template_type == "funnel" else None,
            "title": content.title,
            "items": content.items,
            "item_descriptions": content.item_descriptions,
            "slide_count": 1,
            "ai_generated": getattr(content, 'ai_generated', True),
            "used_learned_template": used_learned_template,
            "learned_template_name": learned_template_name
        }

    def _remove_last_slide(self, prs: Presentation) -> None:
        """Remove the last slide from a presentation."""
        try:
            if len(prs.slides) > 0:
                slide_id = prs.slides._sldIdLst[-1].rId
                prs.part.drop_rel(slide_id)
                del prs.slides._sldIdLst[-1]
        except Exception as e:
            print(f"[SlideGenerator] Warning: Could not remove slide: {e}")

    def _get_constraints_for_type(self, template_type: str) -> Dict[str, Any]:
        """Get constraints for a specific template type."""
        return DEFAULT_TEMPLATE_CONSTRAINTS.get(
            template_type,
            DEFAULT_TEMPLATE_CONSTRAINTS.get('bullet_list', {})
        )

    def _regenerate_slide_with_feedback(
        self,
        content: Any,
        validation: 'ValidationResult',
        attempt: int,
        best_score: float = 0.0,
        template_constraints: Any = None  # Shape-specific constraints
    ) -> Any:
        """Regenerate slide content addressing validation issues."""
        from claude_integration import SlideContent as SC

        issues_text = '\n'.join(f'- {issue}' for issue in validation.issues)
        suggestions_text = '\n'.join(f'- {s}' for s in validation.suggestions)

        # Detect specific issue types for targeted feedback
        issues_lower = ' '.join(validation.issues).lower()
        has_sparse_content = 'sparse' in issues_lower or 'density' in issues_lower
        has_few_items = 'too few' in issues_lower or 'few items' in issues_lower
        has_truncation = 'truncat' in issues_lower
        has_overflow = 'overflow' in issues_lower
        has_overlap = 'overlap' in issues_lower

        # Build targeted instructions based on issues
        targeted_instructions = []
        if has_sparse_content:
            targeted_instructions.append(
                "CRITICAL: The content is TOO SPARSE. Each item MUST have a detailed description "
                "(at least 8-12 words per description). Do NOT use single words or short phrases."
            )
            if content.template_type == 'comparison':
                targeted_instructions.append(
                    "For comparison template: Each side needs at least 3 items with full descriptive sentences. "
                    "Example: Instead of '- Prophecies' use '- Contains detailed prophecies about the coming Messiah and future events'"
                )
        if has_few_items:
            targeted_instructions.append(
                f"Add MORE items. The {content.template_type} template needs at least 4-5 substantive items."
            )
        if has_truncation:
            # Use actual shape constraints if available
            if template_constraints and hasattr(template_constraints, 'to_claude_format'):
                shape_limits = template_constraints.to_claude_format()
                targeted_instructions.append(
                    f"CRITICAL: Text is being truncated. Use SHORTER text that fits these EXACT limits:\n"
                    f"{shape_limits}\n"
                    f"Count characters carefully. Keep content meaningful but concise."
                )
            else:
                targeted_instructions.append(
                    "CRITICAL: Text is being truncated (cut off with ...). Use SHORTER text that fits:\n"
                    "- Item labels: max 20 characters (e.g., 'Suffering Servant' not 'The Suffering Servant of Isaiah 53')\n"
                    "- Descriptions: max 45 characters (e.g., 'Bearer of human sorrows' not 'One who bears our griefs and carries our sorrows')\n"
                    "Keep content meaningful but concise."
                )
        if has_overflow:
            targeted_instructions.append(
                "Text is overflowing shapes. Make descriptions more concise (6-8 words max)."
            )
        if has_overlap:
            targeted_instructions.append(
                "Elements are overlapping. Reduce the number of items OR use shorter labels/descriptions."
            )

        targeted_text = '\n'.join(targeted_instructions) if targeted_instructions else ''

        # Include best score context to help guide improvement
        score_context = ""
        if best_score > validation.overall_score:
            score_context = f"\nNote: A previous attempt scored {best_score:.0f}/100. Focus on improving beyond that."

        feedback_prompt = f"""
The previous slide had quality issues (score: {validation.overall_score:.0f}/100, target: 92+):{score_context}

ISSUES FOUND:
{issues_text}

SUGGESTIONS FOR IMPROVEMENT:
{suggestions_text}

{targeted_text}

ORIGINAL CONTENT:
- Title: {content.title}
- Template: {content.template_type}
- Items: {content.items}
- Descriptions: {content.item_descriptions}

Generate IMPROVED content that addresses ALL issues listed above.

IMPORTANT RULES:
- Keep the same number of items unless content is truncated (then use fewer, better items)
- If content is SPARSE: expand descriptions with more detail
- If content is TRUNCATED: use shorter, more concise text that fits within character limits
- Match the text length to the shape constraints provided

Ensure substantive, professional content with:
- No generic placeholders
- Professional tone with specific, meaningful content
- Each item should be substantive and clear
- Text length must fit within the template's shape constraints

Keep the same template type: {content.template_type}
"""

        if self.claude:
            try:
                constraints = self._get_constraints_for_type(content.template_type)
                improved = self.claude.generate_content_with_constraints(
                    feedback_prompt,
                    constraints=constraints,
                    template_constraints=template_constraints
                )
                # Preserve template type
                improved.template_type = content.template_type
                improved.funnel_style = getattr(content, 'funnel_style', None)
                return improved
            except Exception as e:
                print(f"[SlideGenerator] Regeneration failed: {e}")
                return content
        else:
            # No Claude available, return original
            return content

    def _generate_deck(self, deck_content: 'DeckContent', colors: List[Tuple],
                       output_path: Path, output_filename: str,
                       template_id: str = None, selection_mode: str = "semantic",
                       template_constraints: Any = None) -> Dict[str, Any]:
        """Generate a multi-slide deck with quality validation."""
        print(f"[SlideGenerator] Generating deck with {len(deck_content.slides)} slides")

        # Initialize validator if available
        validator = None
        if VALIDATOR_AVAILABLE:
            validator = SlideQualityValidator(claude_client=self.claude, quality_threshold=92.0)
            print("[SlideGenerator] Quality validation enabled (92% threshold)")

        # Settings - reduced attempts since enforcement handles length issues
        max_attempts = 2  # Enforcement handles most issues, only regenerate for quality
        quality_threshold = 92.0

        # Create presentation
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_info = []
        validation_results = []

        for i, slide_content in enumerate(deck_content.slides):
            print(f"[SlideGenerator] Generating slide {i+1}/{len(deck_content.slides)}: {slide_content.template_type}")

            best_score = 0.0
            best_content = slide_content
            final_validation = None

            # Build constraints for THIS slide's template type
            constraints = self._get_constraints_for_type(slide_content.template_type)
            slide_template_constraints = build_default_template_constraints(
                slide_content.template_type,
                num_items=len(slide_content.items) if slide_content.items else None
            )

            for attempt in range(max_attempts):
                # ENFORCE constraints deterministically before rendering
                if slide_template_constraints:
                    slide_content = enforce_content_constraints(
                        slide_content,
                        slide_template_constraints
                    )

                # Generate slide into the presentation
                self._add_slide_to_presentation(prs, slide_content, colors, i, constraints)

                # Validate if validator available
                if validator:
                    rendered_slide = prs.slides[-1] if len(prs.slides) > 0 else None
                    validation = validator.validate(
                        slide_content,
                        rendered_slide,
                        constraints,
                        template_constraints=slide_template_constraints
                    )
                    final_validation = validation

                    print(f"[Validation] Slide {i+1}, attempt {attempt+1}: {validation.overall_score:.1f}/100")

                    if validation.passed:
                        best_content = slide_content
                        best_score = validation.overall_score
                        print(f"[Validation] PASSED")
                        break

                    # Track best version
                    if validation.overall_score > best_score:
                        best_score = validation.overall_score
                        best_content = slide_content

                    # Check if issues are length-related (already fixed by enforcement)
                    length_keywords = ['truncat', 'overflow', 'exceeds', 'chars', 'limit']
                    quality_issues = [
                        issue for issue in validation.issues
                        if not any(kw in issue.lower() for kw in length_keywords)
                    ]

                    # Only regenerate if there are quality issues (not just length)
                    if quality_issues and attempt < max_attempts - 1:
                        print(f"[Validation] Regenerating for {len(quality_issues)} quality issues...")
                        self._remove_last_slide(prs)
                        base_content = best_content if best_score > 0 else slide_content
                        slide_content = self._regenerate_slide_with_feedback(
                            base_content, validation, attempt, best_score,
                            template_constraints=slide_template_constraints
                        )
                    elif not quality_issues:
                        # Only length issues - enforcement already fixed them, accept
                        print(f"[Validation] Accepting (length issues auto-fixed by enforcement)")
                        best_content = slide_content
                        best_score = validation.overall_score
                        break
                    else:
                        # Max attempts reached
                        print(f"[Validation] Max attempts reached, best score: {best_score:.1f}")
                        if slide_content != best_content:
                            self._remove_last_slide(prs)
                            self._add_slide_to_presentation(prs, best_content, colors, i, constraints)
                else:
                    # No validation, just use first attempt
                    best_score = 100.0
                    break

            # Record validation result
            validation_results.append({
                "slide_index": i + 1,
                "final_score": round(best_score, 1),
                "passed": best_score >= quality_threshold,
                "attempts": attempt + 1 if validator else 1,
                "issues": final_validation.issues if final_validation else []
            })

            slide_info.append({
                "index": i + 1,
                "title": best_content.title,
                "template_type": best_content.template_type,
                "items": best_content.items,
                "quality_score": round(best_score, 1)
            })

        # Save the presentation
        prs.save(str(output_path))
        print(f"[SlideGenerator] Saved deck to {output_path}")

        # Calculate overall quality
        avg_quality = sum(v["final_score"] for v in validation_results) / len(validation_results) if validation_results else 0
        all_passed = all(v["passed"] for v in validation_results) if validation_results else True

        print(f"[SlideGenerator] Overall quality: {avg_quality:.1f}/100, All passed: {all_passed}")

        # Collect all items from all slides
        all_items = []
        all_descriptions = []
        for slide in deck_content.slides:
            all_items.extend(slide.items)
            if slide.item_descriptions:
                all_descriptions.extend(slide.item_descriptions)

        return {
            "success": True,
            "file_path": str(output_path),
            "filename": output_filename,
            "template_type": "deck",
            "funnel_style": None,
            "title": deck_content.deck_title,
            "items": all_items[:10],  # Limit for response
            "item_descriptions": all_descriptions[:10] if all_descriptions else None,
            "slide_count": len(deck_content.slides),
            "ai_generated": True,
            "used_learned_template": False,
            "learned_template_name": None,
            "slides": slide_info,
            "validation_results": validation_results,
            "overall_quality": round(avg_quality, 1),
            "all_slides_passed": all_passed
        }

    def _validate_slide_content(self, content: SlideContent, constraints: Dict[str, Any] = None) -> SlideContent:
        """
        Validate and fix slide content before rendering.
        Ensures text fits within constraints and content is complete.
        """
        from claude_integration import SlideContent as SC

        # Get constraints or use defaults
        label_max = constraints.get('label_max_chars', 25) if constraints else 25
        desc_max = constraints.get('description_max_chars', 50) if constraints else 50
        title_max = constraints.get('title_max_chars', 50) if constraints else 50
        max_items = constraints.get('max_items', 7) if constraints else 7

        # Truncate title
        title = content.title
        if len(title) > title_max:
            title = title[:title_max-1] + "…"

        # Truncate and limit items
        items = content.items[:max_items] if content.items else []
        items = [
            item[:label_max-1] + "…" if len(item) > label_max else item
            for item in items
        ]

        # Truncate descriptions
        descriptions = content.item_descriptions
        if descriptions:
            descriptions = descriptions[:max_items]
            descriptions = [
                desc[:desc_max-1] + "…" if desc and len(desc) > desc_max else desc
                for desc in descriptions
            ]

        # Ensure descriptions exist if items exist (fill with empty strings if needed)
        if items and (not descriptions or len(descriptions) < len(items)):
            if not descriptions:
                descriptions = []
            while len(descriptions) < len(items):
                descriptions.append("")

        return SC(
            title=title,
            subtitle=content.subtitle,
            items=items,
            item_descriptions=descriptions,
            template_type=content.template_type,
            color_suggestion=content.color_suggestion,
            notes=content.notes,
            funnel_style=content.funnel_style
        )

    def _add_slide_to_presentation(self, prs: Presentation, content: SlideContent,
                                    colors: List[Tuple], slide_index: int,
                                    constraints: Dict[str, Any] = None):
        """Add a single slide to an existing presentation."""
        # Validate and truncate content before rendering
        content = self._validate_slide_content(content, constraints)
        template_type = content.template_type

        # Map template types to generator methods
        if template_type == "title":
            self._add_title_slide(prs, content, colors)
        elif template_type == "funnel":
            self._add_funnel_slide(prs, content, colors)
        elif template_type == "pyramid":
            self._add_pyramid_slide(prs, content, colors)
        elif template_type == "process_flow_horizontal":
            self._add_process_slide(prs, content, colors)
        elif template_type == "timeline":
            self._add_timeline_slide(prs, content, colors)
        elif template_type == "cycle_diagram":
            self._add_cycle_slide(prs, content, colors)
        elif template_type == "bullet_list":
            self._add_bullet_slide(prs, content, colors)
        elif template_type == "comparison":
            self._add_comparison_slide(prs, content, colors)
        elif template_type == "stats":
            self._add_stats_slide(prs, content, colors)
        elif template_type == "hierarchy":
            self._add_hierarchy_slide(prs, content, colors)
        else:
            # Default to bullet list for unknown types
            self._add_bullet_slide(prs, content, colors)

    def _generate_slide_by_type(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate a slide using the appropriate template type."""
        if content.template_type == "funnel":
            self._generate_funnel(content, colors, output_path)
        elif content.template_type == "pyramid":
            self._generate_pyramid(content, colors, output_path)
        elif content.template_type == "process_flow_horizontal":
            self._generate_process_horizontal(content, colors, output_path)
        elif content.template_type == "timeline":
            self._generate_timeline(content, colors, output_path)
        elif content.template_type == "cycle_diagram":
            self._generate_cycle(content, colors, output_path)
        elif content.template_type == "bullet_list":
            self._generate_bullet_list(content, colors, output_path)
        elif content.template_type == "comparison":
            self._generate_comparison(content, colors, output_path)
        else:
            # Default to chevron process
            self._generate_chevron_process(content, colors, output_path)

    # ═══════════════════════════════════════════════════════════════════════════════
    # Deck Slide Addition Methods - Add slides to existing presentation
    # ═══════════════════════════════════════════════════════════════════════════════

    def _add_title_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a title slide to the presentation."""
        slide_layout = prs.slide_layouts[6]  # Blank
        slide = prs.slides.add_slide(slide_layout)

        # Background color (first color, lighter)
        r, g, b = colors[0]
        bg_color = RGBColor(min(255, r + 40), min(255, g + 40), min(255, b + 40))

        # Main title - centered, large
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(2.5), Inches(12.333), Inches(1.5))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(54)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(*colors[0])
        title_para.alignment = PP_ALIGN.CENTER

        # Subtitle if present
        if content.subtitle:
            sub_box = slide.shapes.add_textbox(Inches(0.5), Inches(4.2), Inches(12.333), Inches(0.8))
            sub_frame = sub_box.text_frame
            sub_para = sub_frame.paragraphs[0]
            sub_para.text = content.subtitle
            sub_para.font.size = Pt(24)
            sub_para.font.color.rgb = RGBColor(100, 116, 139)
            sub_para.alignment = PP_ALIGN.CENTER

        # Decorative line
        line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4.5), Inches(4.0), Inches(4.333), Pt(4))
        line.fill.solid()
        line.fill.fore_color.rgb = RGBColor(*colors[0])
        line.line.fill.background()

    def _add_bullet_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a bullet list slide to the presentation."""
        slide_layout = prs.slide_layouts[6]  # Blank
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        # Bullet items - spacing 0.75 to prevent text box overlap
        start_y = 1.3
        for i, item in enumerate(content.items[:8]):
            color = colors[i % len(colors)]

            # Bullet point
            bullet = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.6), Inches(start_y + i * 0.75 + 0.15), Inches(0.2), Inches(0.2))
            bullet.fill.solid()
            bullet.fill.fore_color.rgb = RGBColor(*color)
            bullet.line.fill.background()

            # Item text - height reduced to 0.65 to prevent overlap (spacing is 0.7)
            item_box = slide.shapes.add_textbox(Inches(1.0), Inches(start_y + i * 0.75), Inches(11.333), Inches(0.7))
            item_frame = item_box.text_frame
            item_frame.word_wrap = True
            item_para = item_frame.paragraphs[0]
            item_para.text = item
            item_para.font.size = Pt(17)  # Slightly smaller for better fit
            item_para.font.color.rgb = RGBColor(30, 41, 59)

            # Description if available
            if content.item_descriptions and i < len(content.item_descriptions):
                desc = content.item_descriptions[i]
                if desc:
                    p = item_frame.add_paragraph()
                    p.text = desc
                    p.font.size = Pt(12)
                    p.font.color.rgb = RGBColor(100, 116, 139)

    def _add_process_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a process flow slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        # Process steps as chevrons
        items = content.items[:6]  # Max 6 steps
        step_width = 11.5 / len(items)
        start_x = 0.9

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            x = start_x + i * step_width

            # Chevron shape
            chevron = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x), Inches(3), Inches(step_width - 0.1), Inches(1.5))
            chevron.fill.solid()
            chevron.fill.fore_color.rgb = RGBColor(*color)
            chevron.line.fill.background()

            # Step number
            num_box = slide.shapes.add_textbox(Inches(x + 0.1), Inches(2.3), Inches(0.5), Inches(0.5))
            num_frame = num_box.text_frame
            num_para = num_frame.paragraphs[0]
            num_para.text = str(i + 1)
            num_para.font.size = Pt(16)
            num_para.font.bold = True
            num_para.font.color.rgb = RGBColor(*color)

            # Label below
            label_box = slide.shapes.add_textbox(Inches(x), Inches(4.7), Inches(step_width), Inches(1.0))
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(13)
            label_para.alignment = PP_ALIGN.CENTER
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(30, 41, 59)
            label_para.alignment = PP_ALIGN.CENTER

    def _add_timeline_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a timeline slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        # Timeline line
        line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.5), Inches(3.7), Inches(12.333), Pt(4))
        line.fill.solid()
        line.fill.fore_color.rgb = RGBColor(200, 200, 200)
        line.line.fill.background()

        # Timeline items
        items = content.items[:6]
        descriptions = content.item_descriptions[:6] if content.item_descriptions else []
        spacing = 12.333 / len(items)

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            x = 0.5 + i * spacing + spacing / 2

            # Define positions first for proper connector calculation
            is_above = i % 2 == 0
            label_width = min(spacing * 0.9, 1.8)  # 90% of spacing, max 1.8"

            # Text block dimensions
            label_box_height = 0.4
            desc_box_height = 0.5
            gap_between = 0.05
            text_block_height = label_box_height + gap_between + desc_box_height

            # Position text block (label + description as unit)
            if is_above:
                text_block_top = 1.5  # Start position for above items
                y_label = text_block_top  # Base y for calculations
            else:
                text_block_top = 4.4  # Start position for below items
                y_label = text_block_top

            # Marker positions - centered at x
            marker_width = 0.35
            marker_height = 0.35
            marker_x = x - marker_width / 2  # Center marker at x
            marker_y = 3.55
            marker_center_x = x  # Marker center x position

            # Circle marker
            marker = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(marker_x), Inches(marker_y), Inches(marker_width), Inches(marker_height))
            marker.fill.solid()
            marker.fill.fore_color.rgb = RGBColor(*color)
            marker.line.fill.background()

            # Connector line - connects marker to nearest edge of text block
            connector_width = 0.04  # Thin connector line
            connector_x = marker_center_x - connector_width / 2

            if is_above:
                # Connect from text block bottom to marker top
                text_block_bottom = text_block_top + text_block_height
                connector_y = text_block_bottom
                connector_height = marker_y - text_block_bottom
            else:
                # Connect from marker bottom to text block top
                marker_bottom = marker_y + marker_height
                connector_y = marker_bottom
                connector_height = text_block_top - marker_bottom

            # Only draw connector if height is positive
            if connector_height > 0.05:
                connector = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(connector_x), Inches(connector_y), Inches(connector_width), Inches(connector_height))
                connector.fill.solid()
                connector.fill.fore_color.rgb = RGBColor(*color)
                connector.line.fill.background()
            # Label and description as a unit - positioned together
            # For above: label then description going upward from marker
            # For below: label then description going downward from marker
            label_box_height = 0.4
            desc_box_height = 0.5
            gap_between = 0.05  # Small gap between label and description

            if is_above:
                # Description above label, both above marker
                # Description at top, label below it, closer to marker
                y_desc_actual = y_label
                y_label_actual = y_label + desc_box_height + gap_between
            else:
                # Label above description, both below marker
                y_label_actual = y_label
                y_desc_actual = y_label + label_box_height + gap_between

            label_box = slide.shapes.add_textbox(Inches(x - label_width/2), Inches(y_label_actual), Inches(label_width), Inches(label_box_height))
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(11)
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(*color)
            label_para.alignment = PP_ALIGN.CENTER

            # Description right next to label
            if i < len(descriptions) and descriptions[i]:
                desc_box = slide.shapes.add_textbox(Inches(x - label_width/2), Inches(y_desc_actual), Inches(label_width), Inches(desc_box_height))
                desc_frame = desc_box.text_frame
                desc_frame.word_wrap = True
                desc_para = desc_frame.paragraphs[0]
                desc_para.text = descriptions[i]
                desc_para.font.size = Pt(9)
                desc_para.font.color.rgb = RGBColor(71, 85, 105)  # Slate gray
                desc_para.alignment = PP_ALIGN.CENTER

    def _add_cycle_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a cycle diagram slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        import math

        items = content.items[:6]
        descriptions = content.item_descriptions[:6] if content.item_descriptions else []
        center_x, center_y = 6.67, 4.0
        radius = 2.4  # Slightly larger radius
        node_width, node_height = 1.5, 1.0  # Larger nodes to fit text better
        arrow_radius = radius - 0.4  # Slightly inside the node circle for arrows

        # Store node positions for arrow drawing
        node_positions = []

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            angle = (2 * math.pi * i / len(items)) - math.pi / 2

            x = center_x + radius * math.cos(angle) - node_width/2
            y = center_y + radius * math.sin(angle) - node_height/2

            node_positions.append((x + node_width/2, y + node_height/2, angle))

            # Circle node
            node = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(node_width), Inches(node_height))
            node.fill.solid()
            node.fill.fore_color.rgb = RGBColor(*color)
            node.line.fill.background()

            # Add text to node
            text_frame = node.text_frame
            text_frame.word_wrap = True
            p = text_frame.paragraphs[0]
            p.text = item
            p.font.size = Pt(12)  # Slightly larger with bigger nodes
            p.font.bold = True
            p.font.color.rgb = RGBColor(255, 255, 255)
            p.alignment = PP_ALIGN.CENTER
            text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        # Add curved arrows between nodes
        n = len(items)
        if n > 1:
            arrow_color = RGBColor(100, 116, 139)  # Slate gray for arrows
            for i in range(n):
                # Calculate arrow position between current and next node
                curr_angle = (2 * math.pi * i / n) - math.pi / 2
                next_angle = (2 * math.pi * ((i + 1) % n) / n) - math.pi / 2

                # Arrow starts after current node, ends before next node
                arc_start = curr_angle + 0.3  # Start a bit after current node
                arc_end = next_angle - 0.3    # End a bit before next node

                # Mid-point angle for arrow placement
                mid_angle = (arc_start + arc_end) / 2
                if arc_end < arc_start:  # Handle wrap-around
                    mid_angle = (arc_start + arc_end + 2 * math.pi) / 2
                    if mid_angle > 2 * math.pi:
                        mid_angle -= 2 * math.pi

                # Position small arrow on the arc
                arrow_x = center_x + arrow_radius * math.cos(mid_angle)
                arrow_y = center_y + arrow_radius * math.sin(mid_angle)

                # Determine arrow direction based on angle
                # Calculate rotation for the arrow (pointing in direction of travel)
                arrow_rotation = math.degrees(mid_angle + math.pi / 2)

                # Use notched arrow for better visibility
                arrow = slide.shapes.add_shape(
                    MSO_SHAPE.NOTCHED_RIGHT_ARROW,
                    Inches(arrow_x - 0.2),
                    Inches(arrow_y - 0.1),
                    Inches(0.4),
                    Inches(0.2)
                )
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = arrow_color
                arrow.line.fill.background()
                arrow.rotation = arrow_rotation

    def _add_comparison_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a comparison slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        # Split items into two columns
        items = content.items
        mid = len(items) // 2
        left_items = items[:mid] if mid > 0 else items[:1]
        right_items = items[mid:] if mid > 0 else items[1:]

        # Left column header
        left_header = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.5), Inches(1.3), Inches(5.9), Inches(0.6))
        left_header.fill.solid()
        left_header.fill.fore_color.rgb = RGBColor(*colors[0])
        left_header.line.fill.background()
        left_tf = left_header.text_frame
        left_tf.word_wrap = True
        left_tf.paragraphs[0].text = left_items[0] if left_items else "Option A"
        left_tf.paragraphs[0].font.size = Pt(18)
        left_tf.paragraphs[0].font.bold = True
        left_tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
        left_tf.paragraphs[0].alignment = PP_ALIGN.CENTER

        # Right column header
        right_header = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(6.9), Inches(1.3), Inches(5.9), Inches(0.6))
        right_header.fill.solid()
        right_header.fill.fore_color.rgb = RGBColor(*colors[1 % len(colors)])
        right_header.line.fill.background()
        right_tf = right_header.text_frame
        right_tf.word_wrap = True
        right_tf.paragraphs[0].text = right_items[0] if right_items else "Option B"
        right_tf.paragraphs[0].font.size = Pt(18)
        right_tf.paragraphs[0].font.bold = True
        right_tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
        right_tf.paragraphs[0].alignment = PP_ALIGN.CENTER

        # Left column items
        for i, item in enumerate(left_items[1:5]):
            item_box = slide.shapes.add_textbox(Inches(0.7), Inches(2.1 + i * 0.6), Inches(5.5), Inches(0.5))
            item_frame = item_box.text_frame
            item_frame.word_wrap = True
            p = item_frame.paragraphs[0]
            p.text = f"- {item}"  # Use dash instead of bullet for encoding safety
            p.font.size = Pt(16)
            p.font.color.rgb = RGBColor(30, 41, 59)

        # Right column items
        for i, item in enumerate(right_items[1:5]):
            item_box = slide.shapes.add_textbox(Inches(7.1), Inches(2.1 + i * 0.6), Inches(5.5), Inches(0.5))
            item_frame = item_box.text_frame
            item_frame.word_wrap = True
            p = item_frame.paragraphs[0]
            p.text = f"- {item}"  # Use dash instead of bullet for encoding safety
            p.font.size = Pt(16)
            p.font.color.rgb = RGBColor(30, 41, 59)

    def _add_stats_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a statistics/KPI slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        # Stats boxes - limit to 4 items max, with adequate spacing
        items = content.items[:4]
        descriptions = content.item_descriptions or [""] * len(items)

        # Calculate box width based on number of items (smaller boxes = more spacing)
        if len(items) <= 2:
            box_width = 3.5
        elif len(items) == 3:
            box_width = 2.8
        else:  # 4 items
            box_width = 2.4  # Reduced from 2.8 to prevent overlap

        total_boxes_width = len(items) * box_width
        total_spacing = 12.333 - total_boxes_width
        spacing = total_spacing / (len(items) + 1)

        # Ensure minimum spacing
        if spacing < 0.3:
            box_width = (12.333 - 0.3 * (len(items) + 1)) / len(items)
            spacing = 0.3

        box_height = 2.8  # Slightly shorter boxes
        box_y = 2.6  # Start position

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            x = spacing + i * (box_width + spacing)

            # Stat box
            box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(box_y), Inches(box_width), Inches(box_height))
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(*color)
            box.line.fill.background()

            # Text margins within box
            text_margin = 0.2
            text_width = box_width - (text_margin * 2)

            # Stat value (large) - positioned in upper portion of box
            desc = descriptions[i] if i < len(descriptions) else ""
            value_y = box_y + 0.4
            value_height = 1.0
            value_box = slide.shapes.add_textbox(Inches(x + text_margin), Inches(value_y), Inches(text_width), Inches(value_height))
            value_frame = value_box.text_frame
            value_frame.word_wrap = True
            value_para = value_frame.paragraphs[0]
            value_para.text = desc if desc else item
            value_para.font.size = Pt(24)  # Smaller to fit
            value_para.font.bold = True
            value_para.font.color.rgb = RGBColor(255, 255, 255)
            value_para.alignment = PP_ALIGN.CENTER

            # Label - positioned in lower portion of box with clear gap
            label_y = value_y + value_height + 0.4  # Clear gap
            label_height = 0.8
            label_box = slide.shapes.add_textbox(Inches(x + text_margin), Inches(label_y), Inches(text_width), Inches(label_height))
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item if desc else ""
            label_para.font.size = Pt(11)
            label_para.font.color.rgb = RGBColor(255, 255, 255)
            label_para.alignment = PP_ALIGN.CENTER

    def _add_hierarchy_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a hierarchy/org chart slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        items = content.items[:5]

        # Define positions for proper connector calculation
        top_box_y = 1.5
        top_box_height = 0.8
        second_level_y = 2.9  # Moved down slightly for better spacing
        second_level_height = 0.8
        connector_gap = 0.1  # Small gap between shapes and connector

        # Top box (first item)
        if items:
            top_box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(5.2), Inches(top_box_y), Inches(3), Inches(top_box_height))
            top_box.fill.solid()
            top_box.fill.fore_color.rgb = RGBColor(*colors[0])
            top_box.line.fill.background()
            top_tf = top_box.text_frame
            top_tf.word_wrap = True  # Prevent text overflow
            top_tf.paragraphs[0].text = items[0]
            top_tf.paragraphs[0].font.size = Pt(15)  # Slightly smaller for better fit
            top_tf.paragraphs[0].font.bold = True
            top_tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            top_tf.paragraphs[0].alignment = PP_ALIGN.CENTER

        # Second level (remaining items spread horizontally)
        remaining = items[1:]
        if remaining:
            box_width = 2.5
            total_width = len(remaining) * box_width + (len(remaining) - 1) * 0.3
            start_x = (13.333 - total_width) / 2

            # Calculate connector positions dynamically
            connector_start_y = top_box_y + top_box_height + connector_gap
            connector_height = second_level_y - connector_start_y - connector_gap

            for i, item in enumerate(remaining):
                color = colors[(i + 1) % len(colors)]
                x = start_x + i * (box_width + 0.3)

                # Connector line - dynamically positioned
                if connector_height > 0.05:
                    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x + box_width / 2 - 0.02), Inches(connector_start_y), Pt(2), Inches(connector_height))
                    line.fill.solid()
                    line.fill.fore_color.rgb = RGBColor(180, 180, 180)
                    line.line.fill.background()

                # Box
                box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(second_level_y), Inches(box_width), Inches(second_level_height))
                box.fill.solid()
                box.fill.fore_color.rgb = RGBColor(*color)
                box.line.fill.background()
                tf = box.text_frame
                tf.word_wrap = True  # Prevent text overflow
                tf.paragraphs[0].text = item
                tf.paragraphs[0].font.size = Pt(13)  # Slightly smaller for better fit
                tf.paragraphs[0].font.bold = True
                tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
                tf.paragraphs[0].alignment = PP_ALIGN.CENTER

    def _add_funnel_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a funnel slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        items = content.items[:6]
        bar_height = 0.7
        max_width = 10.0
        start_y = 1.5

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            # Progressively narrower bars
            width_ratio = 1 - (i * 0.12)
            bar_width = max_width * width_ratio
            x = (13.333 - bar_width) / 2

            # Bar
            bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(start_y + i * (bar_height + 0.15)), Inches(bar_width), Inches(bar_height))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor(*color)
            bar.line.fill.background()

            # Label on bar
            tf = bar.text_frame
            tf.word_wrap = True
            tf.paragraphs[0].text = item
            tf.paragraphs[0].font.size = Pt(16)
            tf.paragraphs[0].font.bold = True
            tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER

    def _add_pyramid_slide(self, prs: Presentation, content: SlideContent, colors: List[Tuple]):
        """Add a pyramid slide to the presentation."""
        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)

        items = content.items[:5]
        bar_height = 0.8
        min_width = 3.0
        start_y = 1.5

        for i, item in enumerate(items):
            color = colors[i % len(colors)]
            # Progressively wider bars (inverse of funnel)
            width_ratio = 0.4 + (i * 0.15)
            bar_width = min(12.0, min_width + (12.0 - min_width) * (i / max(1, len(items) - 1)))
            x = (13.333 - bar_width) / 2

            # Bar
            bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(start_y + i * (bar_height + 0.1)), Inches(bar_width), Inches(bar_height))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor(*color)
            bar.line.fill.background()

            # Label on bar
            tf = bar.text_frame
            tf.word_wrap = True
            tf.paragraphs[0].text = item
            tf.paragraphs[0].font.size = Pt(16)
            tf.paragraphs[0].font.bold = True
            tf.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER

    def _generate_from_learned(
        self,
        template: Any,  # LearnedTemplate
        content: 'SlideContent',
        colors: List[Tuple],
        output_path: Path
    ) -> bool:
        """Generate slide using a learned template.

        Args:
            template: LearnedTemplate object
            content: Extracted slide content
            colors: Color palette tuples
            output_path: Where to save the PPTX

        Returns:
            True if successful, False otherwise
        """
        if not self.template_generator:
            print("[SlideGenerator] No template generator available")
            return False

        try:
            # Convert colors to hex strings (without # prefix for RGBColor.from_string)
            hex_colors = [f"{r:02x}{g:02x}{b:02x}" for r, g, b in colors]

            # Generate using the learned template
            self.template_generator.generate(
                template=template,
                stage_labels=content.items,
                output_path=str(output_path),
                colors=hex_colors,
                title=content.title
            )

            print(f"[SlideGenerator] Generated slide using learned template: {template.name}")
            return True

        except Exception as e:
            print(f"[SlideGenerator] Learned template generation error: {e}")
            return False

    def _generate_chevron_process(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate chevron process slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]  # Blank
        slide = prs.slides.add_slide(slide_layout)

        # Add title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_frame = title_box.text_frame
        title_para = title_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        # Add subtitle if present
        if content.subtitle:
            sub_box = slide.shapes.add_textbox(Inches(0.5), Inches(1.0), Inches(12.333), Inches(0.5))
            sub_frame = sub_box.text_frame
            sub_para = sub_frame.paragraphs[0]
            sub_para.text = content.subtitle
            sub_para.font.size = Pt(18)
            sub_para.font.color.rgb = RGBColor(100, 116, 139)
            sub_para.alignment = PP_ALIGN.CENTER

        # Generate chevrons
        items = content.items
        item_count = len(items)

        chevron_width = Inches(1.8)
        chevron_height = Inches(1.2)
        total_width = item_count * (chevron_width.inches - 0.3) + 0.3
        start_x = (13.333 - total_width) / 2
        start_y = 3.2

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            x = start_x + i * (chevron_width.inches - 0.3)

            # Chevron shape
            chevron = slide.shapes.add_shape(
                MSO_SHAPE.CHEVRON,
                Inches(x), Inches(start_y),
                chevron_width, chevron_height
            )
            chevron.fill.solid()
            chevron.fill.fore_color.rgb = RGBColor(*color)
            chevron.line.fill.background()

            # Number badge
            badge_size = Inches(0.4)
            badge = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(x + 0.05), Inches(start_y - 0.25),
                badge_size, badge_size
            )
            badge.fill.solid()
            badge.fill.fore_color.rgb = RGBColor(255, 255, 255)
            badge.line.color.rgb = RGBColor(*color)
            badge.line.width = Pt(2)

            # Badge number
            badge_frame = badge.text_frame
            badge_frame.paragraphs[0].text = str(i + 1)
            badge_frame.paragraphs[0].font.size = Pt(12)
            badge_frame.paragraphs[0].font.bold = True
            badge_frame.paragraphs[0].font.color.rgb = RGBColor(*color)
            badge_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

            # Label below
            label_box = slide.shapes.add_textbox(
                Inches(x - 0.1), Inches(start_y + chevron_height.inches + 0.2),
                Inches(2.0), Inches(0.8)
            )
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(12)
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(51, 65, 85)
            label_para.alignment = PP_ALIGN.CENTER

        prs.save(str(output_path))

    def _generate_funnel(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate funnel diagram slide with automatic style selection."""
        # Select funnel style based on content
        style = content.funnel_style or self.select_funnel_style(
            content.title, content.items, content.subtitle
        )

        print(f"[SlideGenerator] Using funnel style: {style}")

        # Dispatch to appropriate style renderer
        style_methods = {
            "horizontal": self._generate_funnel_horizontal,
            "trapezoid": self._generate_funnel_trapezoid,
            "numbered": self._generate_funnel_numbered,
            "paired": self._generate_funnel_paired,
            "split": self._generate_funnel_split,
        }

        renderer = style_methods.get(style, self._generate_funnel_trapezoid)
        renderer(content, colors, output_path)

    def _create_funnel_slide(self, content: SlideContent) -> Tuple:
        """Create base presentation and slide with title."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.6))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(28)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        # Subtitle
        if content.subtitle:
            sub_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.9), Inches(12.333), Inches(0.4))
            sub_para = sub_box.text_frame.paragraphs[0]
            sub_para.text = content.subtitle
            sub_para.font.size = Pt(14)
            sub_para.font.color.rgb = RGBColor(100, 116, 139)
            sub_para.alignment = PP_ALIGN.CENTER

        return prs, slide

    def _generate_funnel_horizontal(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Style 1: Horizontal bars with values on right side."""
        prs, slide = self._create_funnel_slide(content)

        items = content.items
        item_count = len(items)

        max_bar_width = 5.0
        min_bar_width = 1.8
        bar_height = 0.75
        bar_gap = 0.15
        bar_left = 1.2
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            progress = i / max(1, item_count - 1)
            bar_width = max_bar_width - progress * (max_bar_width - min_bar_width)
            y = start_y + i * (bar_height + bar_gap)

            # Bar shape
            bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(bar_left), Inches(y),
                Inches(bar_width), Inches(bar_height)
            )
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor(*color)
            bar.line.fill.background()

            # Label on bar
            bar.text_frame.paragraphs[0].text = item
            bar.text_frame.paragraphs[0].font.size = Pt(12)
            bar.text_frame.paragraphs[0].font.bold = True
            bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            bar.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
            bar.text_frame.margin_left = Inches(0.15)

            # Value/percentage on right
            desc = content.item_descriptions[i] if content.item_descriptions and i < len(content.item_descriptions) else f"{100 - i * 15}%"
            value_box = slide.shapes.add_textbox(
                Inches(bar_left + bar_width + 0.3), Inches(y + 0.15),
                Inches(2), Inches(0.45)
            )
            value_para = value_box.text_frame.paragraphs[0]
            value_para.text = desc
            value_para.font.size = Pt(16)
            value_para.font.bold = True
            value_para.font.color.rgb = RGBColor(*color)

        prs.save(str(output_path))

    def _generate_funnel_trapezoid(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Style 2: Classic V-shaped centered funnel."""
        prs, slide = self._create_funnel_slide(content)

        items = content.items
        item_count = len(items)

        max_width = 6.0
        min_width = 2.0
        stage_height = 0.8
        stage_gap = 0.12
        center_x = 6.666
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            progress = i / max(1, item_count - 1)
            width = max_width - progress * (max_width - min_width)
            x = center_x - width / 2
            y = start_y + i * (stage_height + stage_gap)

            # Band shape
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(x), Inches(y),
                Inches(width), Inches(stage_height)
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(*color)
            shape.line.fill.background()

            # Label on left
            shape.text_frame.paragraphs[0].text = item
            shape.text_frame.paragraphs[0].font.size = Pt(12)
            shape.text_frame.paragraphs[0].font.bold = True
            shape.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            shape.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
            shape.text_frame.margin_left = Inches(0.2)

            # Value on right side of bar
            if content.item_descriptions and i < len(content.item_descriptions):
                value_box = slide.shapes.add_textbox(
                    Inches(x + width - 1.2), Inches(y + 0.15),
                    Inches(1.0), Inches(0.5)
                )
                value_para = value_box.text_frame.paragraphs[0]
                value_para.text = content.item_descriptions[i]
                value_para.font.size = Pt(14)
                value_para.font.bold = True
                value_para.font.color.rgb = RGBColor(255, 255, 255)
                value_para.alignment = PP_ALIGN.RIGHT

        prs.save(str(output_path))

    def _generate_funnel_numbered(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Style 3: Right-aligned bars with numbered steps on left."""
        prs, slide = self._create_funnel_slide(content)

        items = content.items
        item_count = len(items)

        max_bar_width = 4.5
        min_bar_width = 2.0
        bar_height = 0.75
        bar_gap = 0.15
        bar_right = 9.5
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            progress = i / max(1, item_count - 1)
            bar_width = max_bar_width - progress * (max_bar_width - min_bar_width)
            bar_x = bar_right - bar_width
            y = start_y + i * (bar_height + bar_gap)

            # Step number on left
            num_box = slide.shapes.add_textbox(
                Inches(1.0), Inches(y + 0.1),
                Inches(0.8), Inches(0.55)
            )
            num_para = num_box.text_frame.paragraphs[0]
            num_para.text = f"0{i + 1}"
            num_para.font.size = Pt(24)
            num_para.font.bold = True
            num_para.font.color.rgb = RGBColor(148, 163, 184)

            # Label next to number
            label_box = slide.shapes.add_textbox(
                Inches(1.9), Inches(y + 0.15),
                Inches(2.5), Inches(0.45)
            )
            label_para = label_box.text_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(13)
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(*color)

            # Bar shape
            bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(bar_x), Inches(y),
                Inches(bar_width), Inches(bar_height)
            )
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor(*color)
            bar.line.fill.background()

            # Value on bar
            desc = content.item_descriptions[i] if content.item_descriptions and i < len(content.item_descriptions) else ""
            if desc:
                bar.text_frame.paragraphs[0].text = desc
                bar.text_frame.paragraphs[0].font.size = Pt(14)
                bar.text_frame.paragraphs[0].font.bold = True
                bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
                bar.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
                bar.text_frame.margin_right = Inches(0.15)

        prs.save(str(output_path))

    def _generate_funnel_paired(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Style 4: Centered with label bar left, value bar right, circle in middle."""
        prs, slide = self._create_funnel_slide(content)

        items = content.items
        item_count = len(items)

        max_bar_width = 2.8
        min_bar_width = 1.5
        bar_height = 0.7
        bar_gap = 0.15
        center_x = 6.666
        circle_size = 0.45
        circle_gap = 0.2
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            progress = i / max(1, item_count - 1)
            bar_width = max_bar_width - progress * (max_bar_width - min_bar_width)
            y = start_y + i * (bar_height + bar_gap)

            # Left bar (label)
            left_x = center_x - circle_size / 2 - circle_gap - bar_width
            left_bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(left_x), Inches(y),
                Inches(bar_width), Inches(bar_height)
            )
            left_bar.fill.solid()
            left_bar.fill.fore_color.rgb = RGBColor(*color)
            left_bar.line.fill.background()

            left_bar.text_frame.paragraphs[0].text = item
            left_bar.text_frame.paragraphs[0].font.size = Pt(11)
            left_bar.text_frame.paragraphs[0].font.bold = True
            left_bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            left_bar.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

            # Center circle
            circle = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(center_x - circle_size / 2), Inches(y + (bar_height - circle_size) / 2),
                Inches(circle_size), Inches(circle_size)
            )
            circle.fill.solid()
            circle.fill.fore_color.rgb = RGBColor(*color)
            circle.line.fill.background()

            circle.text_frame.paragraphs[0].text = str(i + 1)
            circle.text_frame.paragraphs[0].font.size = Pt(12)
            circle.text_frame.paragraphs[0].font.bold = True
            circle.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            circle.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

            # Right bar (value)
            right_x = center_x + circle_size / 2 + circle_gap
            right_bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(right_x), Inches(y),
                Inches(bar_width), Inches(bar_height)
            )
            right_bar.fill.solid()
            right_bar.fill.fore_color.rgb = RGBColor(*color)
            right_bar.line.fill.background()

            desc = content.item_descriptions[i] if content.item_descriptions and i < len(content.item_descriptions) else f"{100 - i * 15}%"
            right_bar.text_frame.paragraphs[0].text = desc
            right_bar.text_frame.paragraphs[0].font.size = Pt(14)
            right_bar.text_frame.paragraphs[0].font.bold = True
            right_bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            right_bar.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        prs.save(str(output_path))

    def _generate_funnel_split(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Style 5: Split bars with value on white portion, label on colored portion."""
        prs, slide = self._create_funnel_slide(content)

        items = content.items
        item_count = len(items)

        max_total_width = 6.5
        min_total_width = 3.5
        bar_height = 0.7
        bar_gap = 0.15
        center_x = 6.666
        split_gap = 0.08
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            progress = i / max(1, item_count - 1)
            total_width = max_total_width - progress * (max_total_width - min_total_width)
            bar_x = center_x - total_width / 2
            y = start_y + i * (bar_height + bar_gap)

            # Left portion (white with value)
            left_width = total_width * 0.35
            left_bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(bar_x), Inches(y),
                Inches(left_width), Inches(bar_height)
            )
            left_bar.fill.solid()
            left_bar.fill.fore_color.rgb = RGBColor(255, 255, 255)
            left_bar.line.color.rgb = RGBColor(*color)
            left_bar.line.width = Pt(1.5)

            desc = content.item_descriptions[i] if content.item_descriptions and i < len(content.item_descriptions) else f"{100 - i * 12}%"
            left_bar.text_frame.paragraphs[0].text = desc
            left_bar.text_frame.paragraphs[0].font.size = Pt(14)
            left_bar.text_frame.paragraphs[0].font.bold = True
            left_bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(*color)
            left_bar.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

            # Right portion (colored with label)
            right_width = total_width * 0.65 - split_gap
            right_x = bar_x + left_width + split_gap
            right_bar = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(right_x), Inches(y),
                Inches(right_width), Inches(bar_height)
            )
            right_bar.fill.solid()
            right_bar.fill.fore_color.rgb = RGBColor(*color)
            right_bar.line.fill.background()

            right_bar.text_frame.paragraphs[0].text = item
            right_bar.text_frame.paragraphs[0].font.size = Pt(12)
            right_bar.text_frame.paragraphs[0].font.bold = True
            right_bar.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            right_bar.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        prs.save(str(output_path))

    def _generate_pyramid(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate pyramid diagram slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        item_count = len(items)

        # Pyramid (inverted funnel)
        min_width = 1.5
        max_width = 5.0
        stage_height = 0.9
        start_y = 1.5
        center_x = 6.666

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            # Width increases from top to bottom
            progress = i / max(1, item_count - 1)
            width = min_width + progress * (max_width - min_width)
            x = center_x - width / 2
            y = start_y + i * (stage_height + 0.1)

            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(x), Inches(y),
                Inches(width), Inches(stage_height)
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(*color)
            shape.line.fill.background()

            shape.text_frame.paragraphs[0].text = item
            shape.text_frame.paragraphs[0].font.size = Pt(14)
            shape.text_frame.paragraphs[0].font.bold = True
            shape.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            shape.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        prs.save(str(output_path))

    def _generate_process_horizontal(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate horizontal process flow slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        item_count = len(items)

        box_width = 2.0
        box_height = 1.5
        arrow_width = 0.5
        total_width = item_count * box_width + (item_count - 1) * arrow_width
        start_x = (13.333 - total_width) / 2
        center_y = 3.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            x = start_x + i * (box_width + arrow_width)

            # Box
            box = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(x), Inches(center_y - box_height / 2),
                Inches(box_width), Inches(box_height)
            )
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(*color)
            box.line.fill.background()

            # Step number
            box.text_frame.paragraphs[0].text = str(i + 1)
            box.text_frame.paragraphs[0].font.size = Pt(24)
            box.text_frame.paragraphs[0].font.bold = True
            box.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            box.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

            # Label below
            label_box = slide.shapes.add_textbox(
                Inches(x - 0.25), Inches(center_y + box_height / 2 + 0.3),
                Inches(box_width + 0.5), Inches(0.8)
            )
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(12)
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(51, 65, 85)
            label_para.alignment = PP_ALIGN.CENTER

            # Arrow (except after last item)
            if i < item_count - 1:
                arrow = slide.shapes.add_shape(
                    MSO_SHAPE.RIGHT_ARROW,
                    Inches(x + box_width + 0.1), Inches(center_y - 0.2),
                    Inches(arrow_width - 0.2), Inches(0.4)
                )
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = RGBColor(148, 163, 184)
                arrow.line.fill.background()

        prs.save(str(output_path))

    def _generate_timeline(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate timeline slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        item_count = len(items)

        # Timeline line
        line_y = 3.8
        line = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(1), Inches(line_y),
            Inches(11.333), Inches(0.05)
        )
        line.fill.solid()
        line.fill.fore_color.rgb = RGBColor(148, 163, 184)
        line.line.fill.background()

        # Milestones
        spacing = 11.333 / (item_count + 1)

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            x = 1 + spacing * (i + 1)

            # Circle marker
            marker = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(x - 0.2), Inches(line_y - 0.175),
                Inches(0.4), Inches(0.4)
            )
            marker.fill.solid()
            marker.fill.fore_color.rgb = RGBColor(*color)
            marker.line.fill.background()

            # Alternate above/below
            if i % 2 == 0:
                # Above
                label_y = line_y - 1.2
                line_start_y = line_y - 0.1
                line_end_y = label_y + 0.6
            else:
                # Below
                label_y = line_y + 0.5
                line_start_y = line_y + 0.3
                line_end_y = label_y

            # Connector line
            conn = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                Inches(x - 0.01), Inches(min(line_start_y, line_end_y)),
                Inches(0.02), Inches(abs(line_end_y - line_start_y))
            )
            conn.fill.solid()
            conn.fill.fore_color.rgb = RGBColor(*color)
            conn.line.fill.background()

            # Label
            label_box = slide.shapes.add_textbox(
                Inches(x - 0.8), Inches(label_y),
                Inches(1.6), Inches(0.6)
            )
            label_frame = label_box.text_frame
            label_frame.word_wrap = True
            label_para = label_frame.paragraphs[0]
            label_para.text = item
            label_para.font.size = Pt(11)
            label_para.font.bold = True
            label_para.font.color.rgb = RGBColor(51, 65, 85)
            label_para.alignment = PP_ALIGN.CENTER

        prs.save(str(output_path))

    def _generate_cycle(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate cycle diagram slide."""
        import math

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        item_count = len(items)

        center_x = 6.666
        center_y = 4.0
        radius = 2.2
        node_size = 1.3

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, item_count))):
            angle = 2 * math.pi * i / item_count - math.pi / 2  # Start from top
            x = center_x + radius * math.cos(angle) - node_size / 2
            y = center_y + radius * math.sin(angle) - node_size / 2

            # Node
            node = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(x), Inches(y),
                Inches(node_size), Inches(node_size)
            )
            node.fill.solid()
            node.fill.fore_color.rgb = RGBColor(*color)
            node.line.fill.background()

            # Label
            node.text_frame.paragraphs[0].text = item
            node.text_frame.paragraphs[0].font.size = Pt(11)
            node.text_frame.paragraphs[0].font.bold = True
            node.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
            node.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            node.text_frame.word_wrap = True

        # Center arrow indicators (simplified)
        center_node = slide.shapes.add_shape(
            MSO_SHAPE.OVAL,
            Inches(center_x - 0.6), Inches(center_y - 0.6),
            Inches(1.2), Inches(1.2)
        )
        center_node.fill.solid()
        center_node.fill.fore_color.rgb = RGBColor(241, 245, 249)
        center_node.line.color.rgb = RGBColor(148, 163, 184)
        center_node.line.width = Pt(2)

        prs.save(str(output_path))

    def _generate_bullet_list(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate bullet list slide."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        start_y = 1.5

        for i, (item, color) in enumerate(zip(items, self._cycle_colors(colors, len(items)))):
            y = start_y + i * 0.9

            # Bullet circle
            bullet = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(1), Inches(y + 0.15),
                Inches(0.3), Inches(0.3)
            )
            bullet.fill.solid()
            bullet.fill.fore_color.rgb = RGBColor(*color)
            bullet.line.fill.background()

            # Text
            text_box = slide.shapes.add_textbox(
                Inches(1.5), Inches(y),
                Inches(10), Inches(0.6)
            )
            text_para = text_box.text_frame.paragraphs[0]
            text_para.text = item
            text_para.font.size = Pt(18)
            text_para.font.color.rgb = RGBColor(51, 65, 85)
            text_para.alignment = PP_ALIGN.LEFT

        prs.save(str(output_path))

    def _generate_comparison(self, content: SlideContent, colors: List[Tuple], output_path: Path):
        """Generate comparison slide (pros/cons style)."""
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        slide_layout = prs.slide_layouts[6]
        slide = prs.slides.add_slide(slide_layout)

        # Title
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8))
        title_para = title_box.text_frame.paragraphs[0]
        title_para.text = content.title
        title_para.font.size = Pt(36)
        title_para.font.bold = True
        title_para.font.color.rgb = RGBColor(30, 41, 59)
        title_para.alignment = PP_ALIGN.CENTER

        items = content.items
        mid = len(items) // 2

        # Left column (first half)
        left_header = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(0.5), Inches(1.3),
            Inches(6), Inches(0.6)
        )
        left_header.fill.solid()
        left_header.fill.fore_color.rgb = RGBColor(34, 197, 94)  # Green
        left_header.line.fill.background()
        left_header.text_frame.paragraphs[0].text = "Pros"
        left_header.text_frame.paragraphs[0].font.size = Pt(18)
        left_header.text_frame.paragraphs[0].font.bold = True
        left_header.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
        left_header.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        for i, item in enumerate(items[:mid]):
            y = 2.1 + i * 0.7
            text_box = slide.shapes.add_textbox(Inches(0.7), Inches(y), Inches(5.6), Inches(0.5))
            text_para = text_box.text_frame.paragraphs[0]
            text_para.text = f"✓ {item}"
            text_para.font.size = Pt(14)
            text_para.font.color.rgb = RGBColor(51, 65, 85)

        # Right column (second half)
        right_header = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(6.833), Inches(1.3),
            Inches(6), Inches(0.6)
        )
        right_header.fill.solid()
        right_header.fill.fore_color.rgb = RGBColor(239, 68, 68)  # Red
        right_header.line.fill.background()
        right_header.text_frame.paragraphs[0].text = "Cons"
        right_header.text_frame.paragraphs[0].font.size = Pt(18)
        right_header.text_frame.paragraphs[0].font.bold = True
        right_header.text_frame.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
        right_header.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

        for i, item in enumerate(items[mid:]):
            y = 2.1 + i * 0.7
            text_box = slide.shapes.add_textbox(Inches(7.033), Inches(y), Inches(5.6), Inches(0.5))
            text_para = text_box.text_frame.paragraphs[0]
            text_para.text = f"✗ {item}"
            text_para.font.size = Pt(14)
            text_para.font.color.rgb = RGBColor(51, 65, 85)

        # Divider
        divider = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(6.616), Inches(1.3),
            Inches(0.05), Inches(5)
        )
        divider.fill.solid()
        divider.fill.fore_color.rgb = RGBColor(226, 232, 240)
        divider.line.fill.background()

        prs.save(str(output_path))

    def _cycle_colors(self, colors: List[Tuple], count: int) -> List[Tuple]:
        """Cycle through colors to match item count."""
        result = []
        for i in range(count):
            result.append(colors[i % len(colors)])
        return result


# Convenience function
def generate_slide(prompt: str, **kwargs) -> Dict[str, Any]:
    """Generate a slide from a prompt."""
    generator = SlideGenerator()
    return generator.generate(prompt, **kwargs)
