"""
Content Analyzer for InfographAI

Analyzes content structure, relationships, and characteristics
to enable intelligent template selection.
"""

import re
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any


@dataclass
class ContentProfile:
    """Analysis results for slide content."""
    structure_type: str = "list"           # 'hierarchical', 'sequential', 'comparative', 'radial', 'list'
    relationship_type: str = "independent" # 'cause_effect', 'chronological', 'parent_child', 'dependency', 'independent'
    item_count: int = 0
    avg_item_length: float = 0.0           # Characters per item
    has_descriptions: bool = False
    has_numbers: bool = False              # Contains metrics/percentages
    information_density: str = "medium"    # 'sparse', 'medium', 'dense'
    emphasis_pattern: str = "uniform"      # 'uniform', 'decreasing', 'increasing', 'centered'
    topic_keywords: List[str] = field(default_factory=list)
    detected_domain: str = "general"       # 'business', 'technical', 'educational', 'creative'
    confidence: float = 0.5

    def to_dict(self) -> Dict[str, Any]:
        return {
            "structure_type": self.structure_type,
            "relationship_type": self.relationship_type,
            "item_count": self.item_count,
            "avg_item_length": self.avg_item_length,
            "has_descriptions": self.has_descriptions,
            "has_numbers": self.has_numbers,
            "information_density": self.information_density,
            "emphasis_pattern": self.emphasis_pattern,
            "topic_keywords": self.topic_keywords,
            "detected_domain": self.detected_domain,
            "confidence": self.confidence
        }


# Domain keyword mappings
DOMAIN_KEYWORDS = {
    "business": [
        "sales", "revenue", "profit", "market", "customer", "client", "roi", "kpi",
        "strategy", "growth", "pipeline", "conversion", "leads", "deals", "quarter",
        "budget", "forecast", "stakeholder", "investor", "enterprise", "b2b", "b2c"
    ],
    "technical": [
        "api", "database", "server", "cloud", "code", "deploy", "architecture",
        "infrastructure", "security", "encryption", "authentication", "protocol",
        "algorithm", "performance", "scalability", "integration", "migration"
    ],
    "educational": [
        "learn", "teach", "student", "course", "lesson", "module", "curriculum",
        "training", "workshop", "skill", "knowledge", "understand", "concept",
        "example", "practice", "assessment", "certification"
    ],
    "creative": [
        "design", "brand", "visual", "color", "style", "aesthetic", "creative",
        "innovative", "artistic", "inspiration", "concept", "story", "narrative"
    ]
}

# Structure detection patterns
STRUCTURE_PATTERNS = {
    "sequential": [
        r"^\d+[\.\)]\s",           # Numbered list: "1. Item"
        r"^step\s*\d",             # "Step 1"
        r"^phase\s*\d",            # "Phase 1"
        r"^stage\s*\d",            # "Stage 1"
        r"first|second|third|then|next|finally|lastly",
    ],
    "hierarchical": [
        r"^\d+\.\d+",              # Sub-numbering: "1.1"
        r"^[a-z][\.\)]\s",         # Letter list: "a. Item"
        r"level|tier|layer|rank|parent|child|sub-",
    ],
    "comparative": [
        r"\bvs\.?\b",              # "vs" or "vs."
        r"\bversus\b",
        r"compare|comparison|differ|contrast|advantage|disadvantage",
        r"pros?\s*(and|&|vs)\s*cons?",
        r"before\s*(and|&|vs)\s*after",
        r"old\s*(and|&|vs)\s*new",
    ],
    "radial": [
        r"\bcycle\b",
        r"\bcircular\b",
        r"\bloop\b",
        r"\bcontinuous\b",
        r"\brepeating\b",
        r"\bpdca\b",
        r"\biterative\b",
    ]
}

# Relationship detection patterns
RELATIONSHIP_PATTERNS = {
    "cause_effect": [
        r"leads?\s*to",
        r"results?\s*in",
        r"causes?",
        r"because",
        r"therefore",
        r"consequently",
        r"as\s*a\s*result",
        r"impact",
        r"effect",
    ],
    "chronological": [
        r"\b\d{4}\b",              # Years
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*",
        r"(q1|q2|q3|q4)\b",
        r"(week|month|year|day)\s*\d",
        r"timeline",
        r"history",
        r"evolution",
        r"milestone",
        r"roadmap",
    ],
    "parent_child": [
        r"includes?",
        r"contains?",
        r"consists?\s*of",
        r"comprises?",
        r"category",
        r"type\s*of",
        r"kind\s*of",
    ],
    "dependency": [
        r"requires?",
        r"depends?\s*on",
        r"needs?",
        r"prerequisite",
        r"builds?\s*on",
        r"after\s*completing",
    ]
}

# Template suitability mappings
TEMPLATE_SUITABILITY = {
    "hierarchical": ["pyramid", "hierarchy", "funnel"],
    "sequential": ["process_flow_horizontal", "timeline", "funnel"],
    "comparative": ["comparison"],
    "radial": ["cycle_diagram"],
    "list": ["bullet_list", "stats"]
}


class ContentAnalyzer:
    """Analyzes content to determine optimal template selection."""

    def analyze(
        self,
        title: str,
        items: List[str],
        descriptions: List[str] = None
    ) -> ContentProfile:
        """
        Analyze content and return a comprehensive profile.

        Args:
            title: Slide title
            items: List of item labels/text
            descriptions: Optional list of item descriptions

        Returns:
            ContentProfile with analysis results
        """
        if not items:
            items = []
        if not descriptions:
            descriptions = []

        # Combine all text for analysis
        all_text = f"{title} {' '.join(items)} {' '.join(descriptions)}".lower()

        # Detect structure
        structure_type, structure_confidence = self._detect_structure(items, all_text)

        # Detect relationships
        relationship_type, rel_confidence = self._detect_relationships(items, all_text)

        # Detect domain
        domain, domain_confidence = self._detect_domain(all_text)

        # Calculate metrics
        item_count = len(items)
        avg_item_length = sum(len(item) for item in items) / max(len(items), 1)
        has_descriptions = bool(descriptions and any(d.strip() for d in descriptions))
        has_numbers = bool(re.search(r'\d+%|\$\d+|\d+\.\d+[kmb]?|\b\d{2,}\b', all_text, re.I))

        # Calculate information density
        total_chars = sum(len(item) for item in items) + sum(len(d) for d in descriptions)
        density = self._calculate_density(item_count, total_chars, has_descriptions)

        # Detect emphasis pattern
        emphasis = self._detect_emphasis_pattern(items)

        # Extract keywords
        keywords = self._extract_keywords(title, items)

        # Calculate overall confidence
        confidence = (structure_confidence + rel_confidence + domain_confidence) / 3

        return ContentProfile(
            structure_type=structure_type,
            relationship_type=relationship_type,
            item_count=item_count,
            avg_item_length=avg_item_length,
            has_descriptions=has_descriptions,
            has_numbers=has_numbers,
            information_density=density,
            emphasis_pattern=emphasis,
            topic_keywords=keywords,
            detected_domain=domain,
            confidence=confidence
        )

    def _detect_structure(self, items: List[str], all_text: str) -> Tuple[str, float]:
        """Detect content structure type."""
        scores = {"sequential": 0, "hierarchical": 0, "comparative": 0, "radial": 0, "list": 0}

        # Check each item for structural patterns
        for item in items:
            item_lower = item.lower()
            for structure, patterns in STRUCTURE_PATTERNS.items():
                for pattern in patterns:
                    if re.search(pattern, item_lower, re.I):
                        scores[structure] += 2

        # Check full text for patterns
        for structure, patterns in STRUCTURE_PATTERNS.items():
            for pattern in patterns:
                matches = len(re.findall(pattern, all_text, re.I))
                scores[structure] += matches

        # Default to list if no strong signal
        scores["list"] = max(1, scores["list"])

        # Find best match
        best_structure = max(scores, key=scores.get)
        max_score = scores[best_structure]
        total_score = sum(scores.values())

        confidence = max_score / total_score if total_score > 0 else 0.5

        return best_structure, min(confidence, 1.0)

    def _detect_relationships(self, items: List[str], all_text: str) -> Tuple[str, float]:
        """Detect relationships between items."""
        scores = {"cause_effect": 0, "chronological": 0, "parent_child": 0, "dependency": 0, "independent": 0}

        for relationship, patterns in RELATIONSHIP_PATTERNS.items():
            for pattern in patterns:
                matches = len(re.findall(pattern, all_text, re.I))
                scores[relationship] += matches

        # Default to independent
        scores["independent"] = max(1, scores["independent"])

        best_relationship = max(scores, key=scores.get)
        max_score = scores[best_relationship]
        total_score = sum(scores.values())

        confidence = max_score / total_score if total_score > 0 else 0.5

        return best_relationship, min(confidence, 1.0)

    def _detect_domain(self, all_text: str) -> Tuple[str, float]:
        """Detect content domain."""
        scores = {domain: 0 for domain in DOMAIN_KEYWORDS}

        for domain, keywords in DOMAIN_KEYWORDS.items():
            for keyword in keywords:
                if re.search(rf'\b{keyword}\b', all_text, re.I):
                    scores[domain] += 1

        total_matches = sum(scores.values())
        if total_matches == 0:
            return "general", 0.5

        best_domain = max(scores, key=scores.get)
        confidence = scores[best_domain] / total_matches

        return best_domain, min(confidence, 1.0)

    def _calculate_density(self, item_count: int, total_chars: int, has_descriptions: bool) -> str:
        """Calculate information density."""
        if item_count == 0:
            return "sparse"

        avg_chars = total_chars / item_count

        if item_count <= 2 and avg_chars < 50:
            return "sparse"
        elif item_count >= 6 or avg_chars > 100 or has_descriptions:
            return "dense"
        else:
            return "medium"

    def _detect_emphasis_pattern(self, items: List[str]) -> str:
        """Detect emphasis pattern based on item lengths."""
        if len(items) < 2:
            return "uniform"

        lengths = [len(item) for item in items]

        # Check if lengths are relatively uniform
        avg_len = sum(lengths) / len(lengths)
        variance = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)

        if variance < avg_len * 0.3:  # Low variance
            return "uniform"

        # Check direction
        first_half_avg = sum(lengths[:len(lengths)//2]) / max(len(lengths)//2, 1)
        second_half_avg = sum(lengths[len(lengths)//2:]) / max(len(lengths) - len(lengths)//2, 1)

        if first_half_avg > second_half_avg * 1.3:
            return "decreasing"
        elif second_half_avg > first_half_avg * 1.3:
            return "increasing"

        # Check if middle items are longest
        if len(lengths) >= 3:
            middle_avg = sum(lengths[1:-1]) / max(len(lengths) - 2, 1)
            edge_avg = (lengths[0] + lengths[-1]) / 2
            if middle_avg > edge_avg * 1.3:
                return "centered"

        return "uniform"

    def _extract_keywords(self, title: str, items: List[str]) -> List[str]:
        """Extract meaningful keywords from content."""
        # Common stop words to filter
        stop_words = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'is', 'are', 'was', 'were', 'be', 'been',
            'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
            'should', 'may', 'might', 'must', 'shall', 'can', 'this', 'that',
            'these', 'those', 'it', 'its', 'your', 'our', 'their', 'my', 'his', 'her'
        }

        all_text = f"{title} {' '.join(items)}"
        words = re.findall(r'\b[a-zA-Z]{3,}\b', all_text.lower())

        # Count word frequency
        word_counts = {}
        for word in words:
            if word not in stop_words:
                word_counts[word] = word_counts.get(word, 0) + 1

        # Return top keywords
        sorted_words = sorted(word_counts.items(), key=lambda x: x[1], reverse=True)
        return [word for word, count in sorted_words[:10]]

    def get_suitable_templates(self, profile: ContentProfile) -> List[Tuple[str, float]]:
        """
        Get list of suitable templates for the content profile.

        Returns:
            List of (template_type, suitability_score) tuples
        """
        scores = {}

        # Base scores from structure
        for template in TEMPLATE_SUITABILITY.get(profile.structure_type, ["bullet_list"]):
            scores[template] = scores.get(template, 0) + 40

        # Adjust for item count
        if profile.item_count <= 4:
            scores["stats"] = scores.get("stats", 0) + 20
            scores["comparison"] = scores.get("comparison", 0) + 15
        elif profile.item_count >= 5:
            scores["bullet_list"] = scores.get("bullet_list", 0) + 15
            scores["process_flow_horizontal"] = scores.get("process_flow_horizontal", 0) + 10

        # Adjust for numbers/metrics
        if profile.has_numbers:
            scores["stats"] = scores.get("stats", 0) + 25
            scores["funnel"] = scores.get("funnel", 0) + 10

        # Adjust for relationships
        if profile.relationship_type == "chronological":
            scores["timeline"] = scores.get("timeline", 0) + 35

        if profile.relationship_type == "cause_effect":
            scores["process_flow_horizontal"] = scores.get("process_flow_horizontal", 0) + 20
            scores["funnel"] = scores.get("funnel", 0) + 15

        # Sort by score
        sorted_templates = sorted(scores.items(), key=lambda x: x[1], reverse=True)

        # Normalize scores
        max_score = sorted_templates[0][1] if sorted_templates else 1
        normalized = [(t, s / max_score) for t, s in sorted_templates]

        return normalized


# Singleton instance
_content_analyzer: Optional[ContentAnalyzer] = None


def get_content_analyzer() -> ContentAnalyzer:
    """Get global content analyzer instance."""
    global _content_analyzer
    if _content_analyzer is None:
        _content_analyzer = ContentAnalyzer()
    return _content_analyzer
