"""
Selection Engine for InfographAI

Orchestrates content analysis, visual style matching, and user preferences
to intelligently select the best template and style for each slide.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple

from content_analyzer import ContentAnalyzer, ContentProfile, get_content_analyzer
from visual_style_matcher import VisualStyleMatcher, VisualStyle, get_style_matcher
from user_preferences import UserPreferenceTracker, UserPreferences, get_preference_tracker
from auth import AuthDB, get_auth_db


@dataclass
class SelectionResult:
    """Result of template/style selection."""
    template_type: str
    template_id: Optional[str] = None
    visual_style: VisualStyle = None
    content_profile: ContentProfile = None
    confidence: float = 0.5
    alternatives: List[Tuple[str, float]] = field(default_factory=list)
    selection_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "template_type": self.template_type,
            "template_id": self.template_id,
            "visual_style": self.visual_style.to_dict() if self.visual_style else None,
            "content_profile": self.content_profile.to_dict() if self.content_profile else None,
            "confidence": self.confidence,
            "alternatives": self.alternatives,
            "selection_metadata": self.selection_metadata
        }


class SelectionEngine:
    """
    Unified template and style selection engine.

    Combines three systems:
    1. Content Analyzer - Understands content structure
    2. Visual Style Matcher - Matches visual style to content tone
    3. User Preferences - Learns from user behavior
    """

    def __init__(
        self,
        content_analyzer: ContentAnalyzer = None,
        style_matcher: VisualStyleMatcher = None,
        preference_tracker: UserPreferenceTracker = None,
        template_registry: Any = None  # TemplateRegistry
    ):
        self.content_analyzer = content_analyzer or get_content_analyzer()
        self.style_matcher = style_matcher or get_style_matcher()
        self.preference_tracker = preference_tracker or get_preference_tracker()
        self.registry = template_registry

    def select(
        self,
        prompt: str,
        title: str,
        items: List[str],
        descriptions: List[str] = None,
        user_id: int = None,
        explicit_template: str = None,
        explicit_style: str = None
    ) -> SelectionResult:
        """
        Main selection method combining all three systems.

        Args:
            prompt: Original user prompt
            title: Slide title
            items: Item labels
            descriptions: Item descriptions
            user_id: Optional user ID for preferences
            explicit_template: Override template type
            explicit_style: Override color scheme

        Returns:
            SelectionResult with template, style, and metadata
        """
        # 1. Analyze content
        content_profile = self.content_analyzer.analyze(title, items, descriptions)

        # 2. Get user preferences (if available)
        user_prefs = None
        pref_confidence = 0.0
        if user_id:
            pref_confidence = self.preference_tracker.get_preference_confidence(user_id)
            if pref_confidence > 0.3:
                user_prefs = self.preference_tracker.get_user_preferences(user_id)

        # 3. Determine visual style
        user_style_prefs = user_prefs.preferred_styles if user_prefs else None
        visual_style = self.style_matcher.match_style_to_content(
            content_profile,
            user_style_prefs
        )

        # Override color scheme if explicit
        if explicit_style:
            visual_style.color_scheme = explicit_style

        # 4. Determine template type
        if explicit_template:
            template_type = explicit_template
            alternatives = []
        else:
            template_type, alternatives = self._select_template(
                content_profile,
                visual_style,
                user_prefs,
                pref_confidence
            )

        # 5. Select specific template from registry (if available)
        template_id = None
        if self.registry and not explicit_template:
            template_id = self._select_from_registry(
                template_type,
                content_profile,
                visual_style,
                user_id
            )

        # 6. Calculate overall confidence
        confidence = self._calculate_confidence(
            content_profile,
            pref_confidence,
            explicit_template is not None
        )

        return SelectionResult(
            template_type=template_type,
            template_id=template_id,
            visual_style=visual_style,
            content_profile=content_profile,
            confidence=confidence,
            alternatives=alternatives,
            selection_metadata={
                "user_id": user_id,
                "pref_confidence": pref_confidence,
                "content_confidence": content_profile.confidence,
                "was_explicit": explicit_template is not None
            }
        )

    def _select_template(
        self,
        content_profile: ContentProfile,
        visual_style: VisualStyle,
        user_prefs: UserPreferences,
        pref_confidence: float
    ) -> Tuple[str, List[Tuple[str, float]]]:
        """
        Select best template type based on all factors.

        Returns:
            (best_template, alternatives_with_scores)
        """
        # Get suitable templates from content analysis
        suitable = self.content_analyzer.get_suitable_templates(content_profile)

        if not suitable:
            return "bullet_list", []

        # Get dynamic weights
        if user_prefs:
            weights = self.preference_tracker.get_weights_for_user(user_prefs.user_id)
        else:
            weights = {'content': 0.50, 'visual': 0.50, 'user': 0.0}

        # Score each template
        scored = []
        for template_type, content_score in suitable:
            # Content score (already normalized 0-1)
            final_score = content_score * weights['content']

            # Visual style score
            # (would need template visual metadata for full scoring)
            visual_score = 0.7  # Default reasonable score
            final_score += visual_score * weights['visual']

            # User preference score
            if user_prefs and weights['user'] > 0:
                pref_score = user_prefs.get_template_score(template_type)
                final_score += pref_score * weights['user']

            scored.append((template_type, final_score))

        # Sort by final score
        scored.sort(key=lambda x: x[1], reverse=True)

        best_template = scored[0][0]
        alternatives = scored[1:4]  # Top 3 alternatives

        return best_template, alternatives

    def _select_from_registry(
        self,
        template_type: str,
        content_profile: ContentProfile,
        visual_style: VisualStyle,
        user_id: int
    ) -> Optional[str]:
        """
        Select specific template from registry.

        Returns:
            Template ID or None
        """
        if not self.registry:
            return None

        try:
            template = self.registry.select_template(
                template_type=template_type,
                title=content_profile.topic_keywords[0] if content_profile.topic_keywords else "",
                items=[],  # Don't need items for registry selection
                selection_mode="semantic"
            )
            return template.id if template else None
        except Exception:
            return None

    def _calculate_confidence(
        self,
        content_profile: ContentProfile,
        pref_confidence: float,
        was_explicit: bool
    ) -> float:
        """Calculate overall selection confidence."""
        if was_explicit:
            return 0.95  # High confidence for explicit selections

        # Combine content and preference confidence
        content_conf = content_profile.confidence

        if pref_confidence > 0:
            # Weighted average favoring content analysis
            return content_conf * 0.7 + pref_confidence * 0.3
        else:
            return content_conf

    def score_template(
        self,
        template_type: str,
        template_id: str,
        content_profile: ContentProfile,
        visual_style: VisualStyle,
        user_id: int = None
    ) -> float:
        """
        Score a specific template for selection.

        Args:
            template_type: Template type
            template_id: Specific template ID
            content_profile: Content analysis
            visual_style: Target visual style
            user_id: Optional user for preferences

        Returns:
            Score 0-1
        """
        # Get weights
        if user_id:
            pref_confidence = self.preference_tracker.get_preference_confidence(user_id)
            if pref_confidence > 0.7:
                weights = {'content': 0.35, 'visual': 0.25, 'user': 0.40}
            elif pref_confidence > 0.3:
                weights = {'content': 0.40, 'visual': 0.30, 'user': 0.30}
            else:
                weights = {'content': 0.50, 'visual': 0.50, 'user': 0.0}
        else:
            weights = {'content': 0.50, 'visual': 0.50, 'user': 0.0}

        score = 0.0

        # Content score
        suitable = self.content_analyzer.get_suitable_templates(content_profile)
        content_score = 0.5  # Default
        for t_type, t_score in suitable:
            if t_type == template_type:
                content_score = t_score
                break
        score += content_score * weights['content']

        # Visual score (simplified)
        score += 0.7 * weights['visual']

        # User preference score
        if user_id and weights['user'] > 0:
            pref_score = self.preference_tracker.get_template_preference_score(
                user_id, template_type, template_id
            )
            score += pref_score * weights['user']

        return score

    def record_selection_feedback(
        self,
        user_id: int,
        generation_id: int,
        action: str,
        selection_result: SelectionResult
    ):
        """
        Record feedback for learning.

        Args:
            user_id: User ID
            generation_id: Generated slide ID
            action: 'accept', 'regenerate', 'download'
            selection_result: The selection that was made
        """
        self.preference_tracker.record_interaction(
            user_id=user_id,
            generation_id=generation_id,
            action=action,
            template_type=selection_result.template_type,
            template_id=selection_result.template_id
        )


# Singleton instance
_selection_engine: Optional[SelectionEngine] = None


def get_selection_engine(
    template_registry: Any = None
) -> SelectionEngine:
    """Get global selection engine instance."""
    global _selection_engine
    if _selection_engine is None:
        _selection_engine = SelectionEngine(template_registry=template_registry)
    return _selection_engine
