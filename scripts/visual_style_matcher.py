"""
Visual Style Matcher for InfographAI

Matches visual styles (colors, density, weight) to content tone
and user preferences.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple
import re


@dataclass
class VisualStyle:
    """Visual style configuration for a slide."""
    color_scheme: str = "professional"     # 'corporate', 'creative', 'technical', 'warm', 'cool', 'professional'
    color_palette: List[str] = field(default_factory=list)  # Hex colors
    density: str = "medium"                # 'sparse', 'medium', 'dense'
    weight_distribution: str = "balanced"  # 'balanced', 'top-heavy', 'bottom-heavy', 'centered'
    font_style: str = "modern"             # 'modern', 'classic', 'playful'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "color_scheme": self.color_scheme,
            "color_palette": self.color_palette,
            "density": self.density,
            "weight_distribution": self.weight_distribution,
            "font_style": self.font_style
        }


# Color palettes by scheme
COLOR_PALETTES = {
    "corporate": ["#2C3E50", "#3498DB", "#1ABC9C", "#E74C3C", "#9B59B6"],
    "professional": ["#34495E", "#2980B9", "#27AE60", "#E67E22", "#8E44AD"],
    "cool": ["#2980B9", "#3498DB", "#1ABC9C", "#16A085", "#2C3E50"],
    "warm": ["#E74C3C", "#E67E22", "#F1C40F", "#D35400", "#C0392B"],
    "technical": ["#2C3E50", "#34495E", "#7F8C8D", "#95A5A6", "#3498DB"],
    "creative": ["#9B59B6", "#E74C3C", "#F1C40F", "#1ABC9C", "#3498DB"],
    "rainbow": ["#E74C3C", "#E67E22", "#F1C40F", "#2ECC71", "#3498DB", "#9B59B6"],
    "blue_gradient": ["#1A5276", "#2980B9", "#3498DB", "#5DADE2", "#85C1E9"],
    "green_gradient": ["#145A32", "#1E8449", "#27AE60", "#2ECC71", "#58D68D"],
}

# Tone to style mappings
TONE_STYLES = {
    "corporate": {
        "color_schemes": ["corporate", "professional", "cool"],
        "densities": ["medium", "dense"],
        "font_styles": ["modern", "classic"],
        "weight_distributions": ["balanced", "top-heavy"]
    },
    "creative": {
        "color_schemes": ["creative", "warm", "rainbow"],
        "densities": ["sparse", "medium"],
        "font_styles": ["modern", "playful"],
        "weight_distributions": ["balanced", "centered"]
    },
    "technical": {
        "color_schemes": ["technical", "cool", "blue_gradient"],
        "densities": ["dense", "medium"],
        "font_styles": ["modern"],
        "weight_distributions": ["balanced"]
    },
    "educational": {
        "color_schemes": ["professional", "warm", "green_gradient"],
        "densities": ["medium"],
        "font_styles": ["modern", "classic"],
        "weight_distributions": ["balanced", "top-heavy"]
    },
    "general": {
        "color_schemes": ["professional", "corporate"],
        "densities": ["medium"],
        "font_styles": ["modern"],
        "weight_distributions": ["balanced"]
    }
}

# Domain keywords for tone detection
TONE_KEYWORDS = {
    "corporate": [
        "enterprise", "business", "revenue", "profit", "strategy", "market",
        "investor", "stakeholder", "quarterly", "fiscal", "executive", "board"
    ],
    "creative": [
        "design", "brand", "creative", "innovative", "artistic", "visual",
        "inspiration", "concept", "story", "narrative", "aesthetic"
    ],
    "technical": [
        "api", "architecture", "infrastructure", "deployment", "scalability",
        "performance", "security", "protocol", "algorithm", "integration"
    ],
    "educational": [
        "learn", "training", "course", "student", "skill", "knowledge",
        "understand", "concept", "example", "practice", "workshop"
    ]
}


class VisualStyleMatcher:
    """Matches visual styles to content and preferences."""

    def detect_content_tone(
        self,
        title: str,
        items: List[str],
        detected_domain: str = None
    ) -> Tuple[str, float]:
        """
        Detect the tone of content.

        Args:
            title: Slide title
            items: Item labels
            detected_domain: Optional pre-detected domain from ContentProfile

        Returns:
            (tone, confidence) tuple
        """
        # If domain was pre-detected, use it
        if detected_domain and detected_domain in TONE_STYLES:
            return detected_domain, 0.8

        # Analyze text for tone keywords
        all_text = f"{title} {' '.join(items)}".lower()

        scores = {tone: 0 for tone in TONE_KEYWORDS}

        for tone, keywords in TONE_KEYWORDS.items():
            for keyword in keywords:
                if re.search(rf'\b{keyword}\b', all_text, re.I):
                    scores[tone] += 1

        total = sum(scores.values())
        if total == 0:
            return "general", 0.5

        best_tone = max(scores, key=scores.get)
        confidence = scores[best_tone] / total

        return best_tone, min(confidence, 1.0)

    def match_style_to_content(
        self,
        content_profile: Any,  # ContentProfile
        user_style_preferences: Dict[str, Any] = None
    ) -> VisualStyle:
        """
        Select visual style based on content and preferences.

        Args:
            content_profile: ContentProfile from content analyzer
            user_style_preferences: Optional user style preferences

        Returns:
            VisualStyle configuration
        """
        # Get content characteristics
        domain = getattr(content_profile, 'detected_domain', 'general')
        density = getattr(content_profile, 'information_density', 'medium')
        emphasis = getattr(content_profile, 'emphasis_pattern', 'uniform')
        item_count = getattr(content_profile, 'item_count', 3)

        # Get style options for this tone
        tone_options = TONE_STYLES.get(domain, TONE_STYLES["general"])

        # Select color scheme
        if user_style_preferences and "color_scheme" in user_style_preferences:
            color_scheme = user_style_preferences["color_scheme"]
        else:
            color_scheme = tone_options["color_schemes"][0]

        # Get color palette
        color_palette = COLOR_PALETTES.get(color_scheme, COLOR_PALETTES["professional"])

        # Determine density
        if user_style_preferences and "density_preference" in user_style_preferences:
            style_density = user_style_preferences["density_preference"]
        else:
            style_density = density  # Use content density

        # Determine weight distribution
        weight_distribution = self._determine_weight_distribution(
            emphasis, item_count, content_profile
        )

        # Determine font style
        font_style = tone_options["font_styles"][0]

        return VisualStyle(
            color_scheme=color_scheme,
            color_palette=color_palette,
            density=style_density,
            weight_distribution=weight_distribution,
            font_style=font_style
        )

    def _determine_weight_distribution(
        self,
        emphasis_pattern: str,
        item_count: int,
        content_profile: Any
    ) -> str:
        """Determine visual weight distribution."""
        structure = getattr(content_profile, 'structure_type', 'list')

        # For funnels, top-heavy (emphasis on top)
        if structure == "sequential" and item_count <= 6:
            return "top-heavy"

        # For pyramids, bottom-heavy
        if structure == "hierarchical":
            return "bottom-heavy"

        # Match emphasis pattern
        if emphasis_pattern == "decreasing":
            return "top-heavy"
        elif emphasis_pattern == "increasing":
            return "bottom-heavy"
        elif emphasis_pattern == "centered":
            return "centered"

        return "balanced"

    def calculate_layout_density(
        self,
        item_count: int,
        content_lengths: List[int]
    ) -> str:
        """
        Determine appropriate layout density.

        Args:
            item_count: Number of items
            content_lengths: Length of each item's text

        Returns:
            'sparse', 'medium', or 'dense'
        """
        if not content_lengths:
            return "sparse"

        avg_length = sum(content_lengths) / len(content_lengths)

        # Sparse: few items, short text
        if item_count <= 2 and avg_length < 30:
            return "sparse"

        # Dense: many items or long text
        if item_count >= 6 or avg_length > 80:
            return "dense"

        return "medium"

    def score_style_match(
        self,
        template_style: Dict[str, Any],
        target_style: VisualStyle
    ) -> float:
        """
        Score how well a template's visual style matches the target.

        Args:
            template_style: Visual style stored in template
            target_style: Target VisualStyle to match

        Returns:
            Match score 0-1
        """
        if not template_style:
            return 0.5  # Neutral score

        score = 0.0
        max_score = 0.0

        # Color scheme match (30 points)
        max_score += 30
        if template_style.get("color_scheme") == target_style.color_scheme:
            score += 30
        elif self._are_compatible_schemes(
            template_style.get("color_scheme"),
            target_style.color_scheme
        ):
            score += 15

        # Density match (25 points)
        max_score += 25
        if template_style.get("density") == target_style.density:
            score += 25
        elif self._are_adjacent_densities(
            template_style.get("density"),
            target_style.density
        ):
            score += 12

        # Weight distribution match (20 points)
        max_score += 20
        if template_style.get("weight_distribution") == target_style.weight_distribution:
            score += 20
        elif template_style.get("weight_distribution") == "balanced":
            score += 10  # Balanced is compatible with anything

        # Color temperature match (25 points)
        max_score += 25
        template_temp = self._get_color_temperature(template_style.get("color_scheme"))
        target_temp = self._get_color_temperature(target_style.color_scheme)
        if template_temp == target_temp:
            score += 25
        elif template_temp == "neutral" or target_temp == "neutral":
            score += 12

        return score / max_score if max_score > 0 else 0.5

    def _are_compatible_schemes(self, scheme1: str, scheme2: str) -> bool:
        """Check if two color schemes are compatible."""
        compatible_groups = [
            {"corporate", "professional", "cool", "blue_gradient"},
            {"warm", "creative", "rainbow"},
            {"technical", "cool", "blue_gradient"},
            {"professional", "green_gradient", "warm"}
        ]

        for group in compatible_groups:
            if scheme1 in group and scheme2 in group:
                return True
        return False

    def _are_adjacent_densities(self, density1: str, density2: str) -> bool:
        """Check if two densities are adjacent."""
        order = ["sparse", "medium", "dense"]
        try:
            idx1 = order.index(density1)
            idx2 = order.index(density2)
            return abs(idx1 - idx2) == 1
        except (ValueError, TypeError):
            return False

    def _get_color_temperature(self, scheme: str) -> str:
        """Get color temperature for a scheme."""
        warm_schemes = {"warm", "creative", "rainbow"}
        cool_schemes = {"cool", "technical", "blue_gradient"}

        if scheme in warm_schemes:
            return "warm"
        elif scheme in cool_schemes:
            return "cool"
        return "neutral"

    def suggest_color_palette(
        self,
        tone: str,
        item_count: int,
        user_preferences: Dict[str, Any] = None
    ) -> List[str]:
        """
        Suggest a color palette for the content.

        Args:
            tone: Content tone
            item_count: Number of items to color
            user_preferences: Optional user color preferences

        Returns:
            List of hex colors
        """
        # Use user preference if available
        if user_preferences and "color_palette" in user_preferences:
            palette = user_preferences["color_palette"]
            if isinstance(palette, list) and len(palette) >= item_count:
                return palette[:item_count]

        # Get palette for tone
        tone_options = TONE_STYLES.get(tone, TONE_STYLES["general"])
        scheme = tone_options["color_schemes"][0]
        palette = COLOR_PALETTES.get(scheme, COLOR_PALETTES["professional"])

        # Extend palette if needed
        while len(palette) < item_count:
            palette = palette + palette

        return palette[:item_count]


# Singleton instance
_style_matcher: Optional[VisualStyleMatcher] = None


def get_style_matcher() -> VisualStyleMatcher:
    """Get global style matcher instance."""
    global _style_matcher
    if _style_matcher is None:
        _style_matcher = VisualStyleMatcher()
    return _style_matcher
