"""
User Preferences Tracker for InfographAI

Tracks and learns user preferences for templates and styles
based on their accept/reject behavior.
"""

import json
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple

from auth import AuthDB, get_auth_db


@dataclass
class UserPreferences:
    """User's learned preferences."""
    user_id: int
    preferred_templates: List[Dict[str, Any]] = field(default_factory=list)
    avoided_templates: List[Dict[str, Any]] = field(default_factory=list)
    preferred_styles: Dict[str, Any] = field(default_factory=dict)
    interaction_count: int = 0
    confidence: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self.user_id,
            "preferred_templates": self.preferred_templates,
            "avoided_templates": self.avoided_templates,
            "preferred_styles": self.preferred_styles,
            "interaction_count": self.interaction_count,
            "confidence": self.confidence
        }

    def get_template_score(self, template_type: str, template_id: str = None) -> float:
        """Get preference score for a specific template."""
        # Check preferred templates
        for pref in self.preferred_templates:
            if pref["template_type"] == template_type:
                if template_id is None or pref.get("template_id") == template_id:
                    return pref["preference_score"]

        # Check avoided templates
        for avoid in self.avoided_templates:
            if avoid["template_type"] == template_type:
                if template_id is None or avoid.get("template_id") == template_id:
                    return avoid["preference_score"]

        # Default neutral score
        return 0.5


class UserPreferenceTracker:
    """Tracks and learns user preferences."""

    # Minimum interactions before using preferences
    MIN_INTERACTIONS = 5

    # Maximum confidence (at this many interactions)
    MAX_CONFIDENCE_INTERACTIONS = 25

    def __init__(self, auth_db: AuthDB = None):
        self.db = auth_db or get_auth_db()

    def record_generation(
        self,
        user_id: int,
        generation_id: int,
        template_type: str,
        template_id: str = None,
        visual_style: Dict[str, Any] = None,
        content_profile: Dict[str, Any] = None
    ):
        """
        Record a generation event.

        Args:
            user_id: User ID
            generation_id: Generated slide ID
            template_type: Type of template used
            template_id: Specific template ID (if using learned template)
            visual_style: Visual style configuration
            content_profile: Content analysis profile
        """
        self.db.record_generation_interaction(
            user_id=user_id,
            generation_id=generation_id,
            action="generate",
            template_type=template_type,
            template_id=template_id,
            visual_style=json.dumps(visual_style) if visual_style else None,
            content_profile=json.dumps(content_profile) if content_profile else None
        )

    def record_interaction(
        self,
        user_id: int,
        generation_id: int,
        action: str,
        template_type: str = None,
        template_id: str = None,
        action_data: Dict[str, Any] = None
    ):
        """
        Record user interaction with generated content.

        Args:
            user_id: User ID
            generation_id: Generated slide ID
            action: 'accept', 'regenerate', 'download', 'modify'
            template_type: Template type (optional, will lookup if not provided)
            template_id: Template ID (optional)
            action_data: Additional action data
        """
        self.db.record_generation_interaction(
            user_id=user_id,
            generation_id=generation_id,
            action=action,
            template_type=template_type,
            template_id=template_id,
            action_data=json.dumps(action_data) if action_data else None
        )

    def get_user_preferences(self, user_id: int) -> UserPreferences:
        """
        Get computed user preferences.

        Args:
            user_id: User ID

        Returns:
            UserPreferences object
        """
        interaction_count = self.db.get_user_interaction_count(user_id)
        confidence = self.get_preference_confidence(user_id)

        preferred = self.db.get_preferred_templates(user_id, min_score=0.6, limit=5)
        avoided = self.db.get_avoided_templates(user_id, max_score=0.4, limit=5)

        # Get style preferences (aggregate from interactions)
        style_prefs = self._aggregate_style_preferences(user_id)

        return UserPreferences(
            user_id=user_id,
            preferred_templates=preferred,
            avoided_templates=avoided,
            preferred_styles=style_prefs,
            interaction_count=interaction_count,
            confidence=confidence
        )

    def get_preference_confidence(self, user_id: int) -> float:
        """
        Calculate confidence in user preferences.

        Confidence scales from 0 to 1 based on interaction count:
        - 0 interactions = 0.0 confidence
        - MIN_INTERACTIONS = 0.3 confidence
        - MAX_CONFIDENCE_INTERACTIONS = 1.0 confidence

        Args:
            user_id: User ID

        Returns:
            Confidence value 0-1
        """
        count = self.db.get_user_interaction_count(user_id)

        if count < self.MIN_INTERACTIONS:
            return 0.0

        # Linear scale from MIN to MAX
        progress = (count - self.MIN_INTERACTIONS) / (
            self.MAX_CONFIDENCE_INTERACTIONS - self.MIN_INTERACTIONS
        )

        return min(1.0, 0.3 + progress * 0.7)

    def should_use_preferences(self, user_id: int) -> bool:
        """
        Check if we have enough data to use preferences.

        Args:
            user_id: User ID

        Returns:
            True if preferences should be used
        """
        return self.get_preference_confidence(user_id) >= 0.3

    def get_template_preference_score(
        self,
        user_id: int,
        template_type: str,
        template_id: str = None
    ) -> float:
        """
        Get preference score for a specific template.

        Args:
            user_id: User ID
            template_type: Template type
            template_id: Optional specific template ID

        Returns:
            Preference score 0-1 (0.5 is neutral)
        """
        return self.db.get_template_preference_score(user_id, template_type, template_id)

    def suggest_templates(
        self,
        user_id: int,
        suitable_templates: List[Tuple[str, float]],
        limit: int = 3
    ) -> List[Tuple[str, float]]:
        """
        Re-rank templates based on user preferences.

        Args:
            user_id: User ID
            suitable_templates: List of (template_type, suitability_score) from content analysis
            limit: Maximum templates to return

        Returns:
            Re-ranked list of (template_type, combined_score)
        """
        if not self.should_use_preferences(user_id):
            return suitable_templates[:limit]

        confidence = self.get_preference_confidence(user_id)
        reranked = []

        for template_type, content_score in suitable_templates:
            pref_score = self.get_template_preference_score(user_id, template_type)

            # Combine scores with confidence-based weighting
            # More user data = more preference influence
            content_weight = 1.0 - (confidence * 0.4)  # 60-100% content weight
            pref_weight = confidence * 0.4  # 0-40% preference weight

            combined = content_score * content_weight + pref_score * pref_weight
            reranked.append((template_type, combined))

        # Sort by combined score
        reranked.sort(key=lambda x: x[1], reverse=True)

        return reranked[:limit]

    def _aggregate_style_preferences(self, user_id: int) -> Dict[str, Any]:
        """
        Aggregate style preferences from user's accepted generations.

        Args:
            user_id: User ID

        Returns:
            Aggregated style preferences
        """
        # This would query generation_interactions for accepted styles
        # For now, return empty dict as styles aren't fully tracked yet
        return {}

    def get_weights_for_user(self, user_id: int) -> Dict[str, float]:
        """
        Get dynamic weights for selection scoring based on user data.

        Args:
            user_id: User ID

        Returns:
            Dict with 'content', 'visual', 'user' weights
        """
        confidence = self.get_preference_confidence(user_id)

        if confidence > 0.7:
            # High confidence: preference has significant weight
            return {'content': 0.35, 'visual': 0.25, 'user': 0.40}
        elif confidence > 0.3:
            # Medium confidence: balanced
            return {'content': 0.40, 'visual': 0.30, 'user': 0.30}
        else:
            # Low/no confidence: ignore preferences
            return {'content': 0.50, 'visual': 0.50, 'user': 0.0}


# Singleton instance
_preference_tracker: Optional[UserPreferenceTracker] = None


def get_preference_tracker(auth_db: AuthDB = None) -> UserPreferenceTracker:
    """Get global preference tracker instance."""
    global _preference_tracker
    if _preference_tracker is None:
        _preference_tracker = UserPreferenceTracker(auth_db)
    return _preference_tracker
