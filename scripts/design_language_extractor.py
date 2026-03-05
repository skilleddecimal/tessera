"""
Design Language Extractor - Extract semantic design patterns from PPTX slides.

Uses Claude API to analyze slide structure and extract design language including:
- Visual hierarchy (what draws attention first)
- Information flow (reading order)
- Emphasis patterns (how attention is directed)
- Tone indicators (professional, playful, etc.)
- Content capacity (how much text fits)

This extraction happens once per PPTX during learning, so Claude's semantic
understanding provides value that justifies the API cost.

Usage:
    from design_language_extractor import DesignLanguageExtractor

    extractor = DesignLanguageExtractor()
    design_language = extractor.extract(shapes, components, layout_rules, text_zones)
"""

import os
import json
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False


@dataclass
class DesignLanguage:
    """Semantic design patterns extracted from a slide."""

    # Visual Hierarchy
    hierarchy: List[str]  # Elements in order of visual importance
    primary_element: str  # Which element draws attention first
    emphasis_pattern: str  # "first_largest", "all_equal", "last_emphasized", "center_focused"

    # Information Flow
    flow_direction: str  # "top_to_bottom", "left_to_right", "circular", "radial", "freeform"
    reading_order: List[int]  # Stage indices in intended reading order

    # Visual Metrics
    density: str  # "minimal", "moderate", "dense"
    whitespace_ratio: float  # 0.0-1.0 (higher = more whitespace)
    balance: str  # "centered", "left_heavy", "right_heavy", "top_heavy", "balanced"

    # Tone & Mood
    tone: str  # "professional", "playful", "urgent", "calm", "technical", "creative"
    color_mood: str  # "warm", "cool", "neutral", "vibrant", "muted"
    formality: str  # "formal", "casual", "mixed"

    # Content Capacity
    capacity: Dict[str, int]  # {"labels": max_chars, "descriptions": max_chars, "title": max_chars}
    optimal_item_count: int  # Best number of items for this design
    max_item_count: int  # Maximum before visual crowding

    # Semantic Understanding
    text_zone_purposes: Dict[str, str]  # Map of zone positions to purposes
    stage_meanings: List[str]  # Inferred purpose of each stage based on labels/position
    communication_intent: str  # What the slide is trying to achieve
    audience_type: str  # "executive", "technical", "general", "sales"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON storage."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DesignLanguage':
        """Create from dictionary."""
        return cls(
            hierarchy=data.get('hierarchy', []),
            primary_element=data.get('primary_element', 'title'),
            emphasis_pattern=data.get('emphasis_pattern', 'first_largest'),
            flow_direction=data.get('flow_direction', 'top_to_bottom'),
            reading_order=data.get('reading_order', []),
            density=data.get('density', 'moderate'),
            whitespace_ratio=data.get('whitespace_ratio', 0.5),
            balance=data.get('balance', 'centered'),
            tone=data.get('tone', 'professional'),
            color_mood=data.get('color_mood', 'neutral'),
            formality=data.get('formality', 'formal'),
            capacity=data.get('capacity', {'labels': 25, 'descriptions': 100, 'title': 60}),
            optimal_item_count=data.get('optimal_item_count', 4),
            max_item_count=data.get('max_item_count', 6),
            text_zone_purposes=data.get('text_zone_purposes', {}),
            stage_meanings=data.get('stage_meanings', []),
            communication_intent=data.get('communication_intent', ''),
            audience_type=data.get('audience_type', 'general')
        )

    @classmethod
    def default(cls) -> 'DesignLanguage':
        """Create a default design language for fallback."""
        return cls(
            hierarchy=['title', 'stages', 'labels'],
            primary_element='title',
            emphasis_pattern='first_largest',
            flow_direction='top_to_bottom',
            reading_order=[0, 1, 2, 3],
            density='moderate',
            whitespace_ratio=0.4,
            balance='centered',
            tone='professional',
            color_mood='neutral',
            formality='formal',
            capacity={'labels': 25, 'descriptions': 100, 'title': 60},
            optimal_item_count=4,
            max_item_count=6,
            text_zone_purposes={'top': 'headline', 'body': 'stages'},
            stage_meanings=[],
            communication_intent='Present information visually',
            audience_type='general'
        )


class DesignLanguageExtractor:
    """Extracts design language using Claude API for semantic analysis."""

    def __init__(self, api_key: str = None):
        """
        Initialize the extractor.

        Args:
            api_key: Anthropic API key (defaults to ANTHROPIC_API_KEY env var)
        """
        if not ANTHROPIC_AVAILABLE:
            print("[DesignLanguageExtractor] Warning: anthropic package not available")
            self.client = None
            return

        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            print("[DesignLanguageExtractor] Warning: No API key found, using fallback")
            self.client = None
            return

        self.client = anthropic.Anthropic(api_key=self.api_key)
        self.model = "claude-sonnet-4-20250514"

    def extract(
        self,
        shapes: List[Any],  # List[ExtractedShapeExtended]
        components: List[Any],  # List[DetectedComponent]
        layout_rules: Any,  # LayoutRules
        text_zones: List[Any] = None  # List[TextZone]
    ) -> DesignLanguage:
        """
        Use Claude to analyze slide structure and extract design language.
        Called once per PPTX during learning phase.

        Args:
            shapes: Extracted shapes from the slide
            components: Detected components (stages, labels, etc.)
            layout_rules: Layout rules extracted from the template
            text_zones: Text zones detected on the slide

        Returns:
            DesignLanguage object with semantic analysis
        """
        if not self.client:
            print("[DesignLanguageExtractor] No Claude client, using fallback")
            return self._fallback_extraction(shapes, components, layout_rules, text_zones)

        try:
            # Prepare structured data for Claude
            slide_summary = self._build_slide_summary(shapes, components, layout_rules, text_zones)

            # Single Claude API call for complete analysis
            design_language = self._analyze_with_claude(slide_summary)

            print(f"[DesignLanguageExtractor] Extracted design language:")
            print(f"        Flow: {design_language.flow_direction}")
            print(f"        Tone: {design_language.tone}")
            print(f"        Density: {design_language.density}")
            print(f"        Intent: {design_language.communication_intent}")
            print(f"        Audience: {design_language.audience_type}")

            return design_language

        except Exception as e:
            print(f"[DesignLanguageExtractor] Claude analysis failed: {e}")
            return self._fallback_extraction(shapes, components, layout_rules, text_zones)

    def _build_slide_summary(
        self,
        shapes: List[Any],
        components: List[Any],
        layout_rules: Any,
        text_zones: List[Any]
    ) -> Dict[str, Any]:
        """Build structured summary for Claude analysis."""

        # Extract stage labels from components
        stage_labels = []
        for c in components:
            if hasattr(c, 'role') and c.role in ('stage_label', 'label'):
                if hasattr(c, 'text') and c.text:
                    stage_labels.append(c.text)

        # Extract title from text zones
        title_text = ""
        if text_zones:
            for tz in text_zones:
                zone_type = tz.zone_type if hasattr(tz, 'zone_type') else tz.get('zone_type', '')
                if zone_type == 'title':
                    title_text = tz.text if hasattr(tz, 'text') else tz.get('text', '')
                    break

        # Calculate total shape area
        total_shape_area = 0
        for s in shapes:
            if hasattr(s, 'w') and hasattr(s, 'h'):
                total_shape_area += s.w * s.h

        # Extract colors from layout rules
        colors = []
        if layout_rules and hasattr(layout_rules, 'color_palette'):
            colors = layout_rules.color_palette or []

        # Check for icons and descriptions
        has_icons = any(
            hasattr(c, 'role') and c.role == 'icon'
            for c in components
        )
        has_descriptions = False
        if text_zones:
            has_descriptions = any(
                (tz.zone_type if hasattr(tz, 'zone_type') else tz.get('zone_type', '')) == 'description'
                for tz in text_zones
            )

        # Get spacing from layout rules
        spacing = {'x': 0.0, 'y': 0.0}
        if layout_rules:
            if hasattr(layout_rules, 'stage_spacing_x'):
                spacing['x'] = layout_rules.stage_spacing_x
            if hasattr(layout_rules, 'stage_spacing_y'):
                spacing['y'] = layout_rules.stage_spacing_y

        return {
            "template_type": layout_rules.orientation if layout_rules and hasattr(layout_rules, 'orientation') else "unknown",
            "stage_count": layout_rules.stage_count if layout_rules and hasattr(layout_rules, 'stage_count') else len(components),
            "stage_labels": stage_labels,
            "title_text": title_text,
            "colors": colors,
            "color_count": len(set(colors)) if colors else 0,
            "shape_count": len(shapes),
            "total_shape_area": round(total_shape_area, 2),
            "slide_area": 13.333 * 7.5,  # Standard slide dimensions in inches
            "orientation": layout_rules.orientation if layout_rules and hasattr(layout_rules, 'orientation') else "vertical",
            "width_progression": layout_rules.width_progression if layout_rules and hasattr(layout_rules, 'width_progression') else 1.0,
            "has_icons": has_icons,
            "has_descriptions": has_descriptions,
            "text_zone_count": len(text_zones) if text_zones else 0,
            "spacing": spacing
        }

    def _analyze_with_claude(self, slide_summary: Dict[str, Any]) -> DesignLanguage:
        """Call Claude API for design language analysis."""

        prompt = f"""Analyze this infographic slide design and extract its design language.

SLIDE DATA:
{json.dumps(slide_summary, indent=2)}

Analyze and return JSON with these fields:

1. VISUAL HIERARCHY
- hierarchy: List of elements in order of visual importance (e.g., ["title", "stage_1", "stage_2"])
- primary_element: Which element draws attention first
- emphasis_pattern: "first_largest" | "all_equal" | "last_emphasized" | "center_focused"

2. INFORMATION FLOW
- flow_direction: "top_to_bottom" | "left_to_right" | "circular" | "radial" | "freeform"
- reading_order: List of stage indices in intended reading order (e.g., [0, 1, 2, 3])

3. VISUAL METRICS
- density: "minimal" | "moderate" | "dense"
- whitespace_ratio: 0.0-1.0 (higher = more whitespace)
- balance: "centered" | "left_heavy" | "right_heavy" | "top_heavy" | "balanced"

4. TONE & MOOD
- tone: "professional" | "playful" | "urgent" | "calm" | "technical" | "creative"
- color_mood: "warm" | "cool" | "neutral" | "vibrant" | "muted"
- formality: "formal" | "casual" | "mixed"

5. CONTENT CAPACITY
- capacity: {{"labels": max_chars, "descriptions": max_chars, "title": max_chars}}
- optimal_item_count: Best number of items for this design
- max_item_count: Maximum before visual crowding

6. SEMANTIC UNDERSTANDING
- text_zone_purposes: Map of zone positions to purposes (e.g., {{"top": "headline", "body": "stages"}})
- stage_meanings: Inferred purpose of each stage based on labels/position
- communication_intent: What is this slide trying to achieve?
- audience_type: "executive" | "technical" | "general" | "sales"

Return ONLY valid JSON, no explanation."""

        response = self.client.messages.create(
            model=self.model,
            max_tokens=1500,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        response_text = response.content[0].text.strip()

        # Handle potential markdown code blocks
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0].strip()
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0].strip()

        data = json.loads(response_text)
        return DesignLanguage.from_dict(data)

    def _fallback_extraction(
        self,
        shapes: List[Any],
        components: List[Any],
        layout_rules: Any,
        text_zones: List[Any]
    ) -> DesignLanguage:
        """
        Extract design language using heuristics when Claude is not available.

        This provides a reasonable default based on measurable properties.
        """
        # Determine flow direction from layout
        flow_direction = "top_to_bottom"
        if layout_rules and hasattr(layout_rules, 'orientation'):
            if layout_rules.orientation == 'horizontal':
                flow_direction = "left_to_right"
            elif layout_rules.orientation == 'circular':
                flow_direction = "circular"

        # Determine stage count
        stage_count = 4
        if layout_rules and hasattr(layout_rules, 'stage_count'):
            stage_count = layout_rules.stage_count

        # Calculate density based on shape coverage
        total_shape_area = sum(
            s.w * s.h for s in shapes
            if hasattr(s, 'w') and hasattr(s, 'h')
        )
        slide_area = 13.333 * 7.5
        coverage = total_shape_area / slide_area if slide_area > 0 else 0

        if coverage < 0.3:
            density = "minimal"
            whitespace_ratio = 0.7
        elif coverage < 0.5:
            density = "moderate"
            whitespace_ratio = 0.5
        else:
            density = "dense"
            whitespace_ratio = 0.3

        # Determine emphasis pattern from width progression
        emphasis_pattern = "all_equal"
        if layout_rules and hasattr(layout_rules, 'width_progression'):
            if layout_rules.width_progression < 1.0:
                emphasis_pattern = "first_largest"  # Funnel-like
            elif layout_rules.width_progression > 1.0:
                emphasis_pattern = "last_emphasized"  # Pyramid-like

        # Extract stage labels for meaning inference
        stage_meanings = []
        for c in components:
            if hasattr(c, 'role') and c.role in ('stage_label', 'label'):
                if hasattr(c, 'text') and c.text:
                    stage_meanings.append(c.text)

        # Determine color mood from palette
        color_mood = "neutral"
        if layout_rules and hasattr(layout_rules, 'color_palette') and layout_rules.color_palette:
            colors = layout_rules.color_palette
            # Simple heuristic based on first color
            if colors:
                first_color = colors[0].lower() if isinstance(colors[0], str) else str(colors[0])
                if any(c in first_color for c in ['red', 'orange', 'yellow', 'ff', 'f0']):
                    color_mood = "warm"
                elif any(c in first_color for c in ['blue', 'green', 'cyan', '00', '0f']):
                    color_mood = "cool"
                elif len(set(colors)) > 3:
                    color_mood = "vibrant"

        return DesignLanguage(
            hierarchy=['title', 'stages', 'labels'],
            primary_element='title',
            emphasis_pattern=emphasis_pattern,
            flow_direction=flow_direction,
            reading_order=list(range(stage_count)),
            density=density,
            whitespace_ratio=whitespace_ratio,
            balance='centered',
            tone='professional',
            color_mood=color_mood,
            formality='formal',
            capacity={
                'labels': 25,
                'descriptions': 100,
                'title': 60
            },
            optimal_item_count=stage_count,
            max_item_count=min(stage_count + 2, 8),
            text_zone_purposes={'top': 'headline', 'body': 'stages'},
            stage_meanings=stage_meanings,
            communication_intent='Present information visually',
            audience_type='general'
        )


# Convenience function
def extract_design_language(
    shapes: List[Any],
    components: List[Any],
    layout_rules: Any,
    text_zones: List[Any] = None,
    api_key: str = None
) -> DesignLanguage:
    """
    Extract design language from slide components.

    Args:
        shapes: Extracted shapes
        components: Detected components
        layout_rules: Layout rules
        text_zones: Optional text zones
        api_key: Optional Anthropic API key

    Returns:
        DesignLanguage object
    """
    extractor = DesignLanguageExtractor(api_key)
    return extractor.extract(shapes, components, layout_rules, text_zones)
