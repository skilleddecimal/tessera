"""
Slide Quality Validation System

Validates slides on 4 dimensions:
- Context (25%): Content-template alignment, topic coherence
- Text (25%): Readability, clarity, length compliance
- Design (25%): Visual balance, spacing, no overlaps
- Holistic (25%): Overall professional quality

Only slides scoring 95%+ are shipped; others are regenerated with feedback.
"""

import json
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional, Any
from pptx.util import Inches, Emu

# Template content expectations
TEMPLATE_CONTENT_RULES = {
    "funnel": {"min_items": 3, "max_items": 6, "requires_descriptions": True},
    "pyramid": {"min_items": 3, "max_items": 5, "requires_descriptions": True},
    "process_flow_horizontal": {"min_items": 3, "max_items": 6, "requires_descriptions": True},
    "timeline": {"min_items": 3, "max_items": 6, "requires_descriptions": True},
    "cycle_diagram": {"min_items": 3, "max_items": 6, "requires_descriptions": False},
    "bullet_list": {"min_items": 3, "max_items": 7, "requires_descriptions": True},
    "stats": {"min_items": 2, "max_items": 4, "requires_descriptions": True},
    "comparison": {"min_items": 6, "max_items": 8, "requires_descriptions": True},  # 3 per side (header + 2 items)
    "hierarchy": {"min_items": 3, "max_items": 7, "requires_descriptions": False},
    "title": {"min_items": 0, "max_items": 3, "requires_descriptions": False},
}

# Generic placeholder patterns to detect
GENERIC_PATTERNS = [
    'point 1', 'point 2', 'point 3', 'point 4',
    'step a', 'step b', 'step c',
    'item 1', 'item 2', 'item 3',
    'todo', 'lorem', 'ipsum', 'placeholder',
    'example 1', 'example 2',
    'tbd', 'n/a', 'xxx'
]


@dataclass
class OverlapInfo:
    """Detailed information about an overlap between two shapes."""
    shape1_id: int
    shape1_type: str
    shape1_content: str  # First 30 chars of text content
    shape2_id: int
    shape2_type: str
    shape2_content: str
    overlap_area: float  # In square inches
    overlap_percentage: float  # Percentage of smaller shape that overlaps
    severity: str  # 'minor' (< 5%), 'moderate' (5-15%), 'severe' (> 15%)
    suggestion: str  # Suggested fix

    def to_dict(self) -> Dict[str, Any]:
        return {
            "shape1": {"id": self.shape1_id, "type": self.shape1_type, "content": self.shape1_content},
            "shape2": {"id": self.shape2_id, "type": self.shape2_type, "content": self.shape2_content},
            "overlap_area_sq_in": round(self.overlap_area, 3),
            "overlap_percentage": round(self.overlap_percentage, 1),
            "severity": self.severity,
            "suggestion": self.suggestion
        }


@dataclass
class ValidationResult:
    """Result of slide quality validation."""
    context_score: float = 0.0       # 0-100
    text_score: float = 0.0          # 0-100
    design_score: float = 0.0        # 0-100
    holistic_score: float = 0.0      # 0-100
    overall_score: float = 0.0       # 0-100 (weighted average)
    issues: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    passed: bool = False             # overall_score >= threshold
    overlap_details: List[OverlapInfo] = field(default_factory=list)  # Detailed overlap info

    def to_dict(self) -> Dict[str, Any]:
        return {
            "context_score": round(self.context_score, 1),
            "text_score": round(self.text_score, 1),
            "design_score": round(self.design_score, 1),
            "holistic_score": round(self.holistic_score, 1),
            "overall_score": round(self.overall_score, 1),
            "issues": self.issues,
            "suggestions": self.suggestions,
            "passed": self.passed
        }


class SlideQualityValidator:
    """
    Validates slide quality across 4 dimensions.

    Usage:
        validator = SlideQualityValidator(claude_client=claude)
        result = validator.validate(slide_content, rendered_slide, constraints)
        if not result.passed:
            # Regenerate with result.issues and result.suggestions
    """

    def __init__(self, claude_client=None, quality_threshold: float = 95.0):
        """
        Initialize validator.

        Args:
            claude_client: Optional ClaudeSlideGenerator for holistic scoring
            quality_threshold: Minimum score to pass (default 95)
        """
        self.claude = claude_client
        self.quality_threshold = quality_threshold

        # Dimension weights (must sum to 1.0)
        self.weights = {
            "context": 0.25,
            "text": 0.25,
            "design": 0.25,
            "holistic": 0.25
        }

    def validate(
        self,
        slide_content: Any,  # SlideContent from claude_integration
        rendered_slide: Any = None,  # pptx.Slide
        constraints: Dict[str, Any] = None,
        template_constraints: Any = None  # TemplateConstraints for shape-specific validation
    ) -> ValidationResult:
        """
        Validate a slide and return comprehensive score.

        Args:
            slide_content: SlideContent object with title, items, etc.
            rendered_slide: Optional rendered pptx.Slide for design analysis
            constraints: Optional template constraints for validation
            template_constraints: TemplateConstraints with per-shape limits (preferred)

        Returns:
            ValidationResult with scores and feedback
        """
        all_issues = []
        all_suggestions = []

        # Score each dimension
        context_score, context_issues = self._score_context(slide_content)
        all_issues.extend(context_issues)

        text_score, text_issues = self._score_text(slide_content, constraints, template_constraints)
        all_issues.extend(text_issues)

        design_score, design_issues, overlap_details = self._score_design_with_details(rendered_slide, slide_content)
        all_issues.extend(design_issues)

        holistic_score, holistic_issues, suggestions = self._score_holistic(slide_content, rendered_slide)
        all_issues.extend(holistic_issues)
        all_suggestions.extend(suggestions)

        # Calculate weighted overall score
        overall_score = (
            context_score * self.weights["context"] +
            text_score * self.weights["text"] +
            design_score * self.weights["design"] +
            holistic_score * self.weights["holistic"]
        )

        # Add overlap suggestions to overall suggestions
        for overlap in overlap_details:
            if overlap.severity in ('moderate', 'severe') and overlap.suggestion not in all_suggestions:
                all_suggestions.append(overlap.suggestion)

        # Generate suggestions if none from holistic
        if not all_suggestions:
            all_suggestions = self._generate_suggestions(all_issues)

        return ValidationResult(
            context_score=context_score,
            text_score=text_score,
            design_score=design_score,
            holistic_score=holistic_score,
            overall_score=overall_score,
            issues=all_issues,
            suggestions=all_suggestions,
            passed=overall_score >= self.quality_threshold,
            overlap_details=overlap_details
        )

    def _score_context(self, content: Any) -> Tuple[float, List[str]]:
        """
        Score content-template alignment and topic coherence.

        Checks:
        - Item count meets template requirements
        - Items relate to title
        - No generic placeholders
        - Appropriate content for template type
        """
        score = 100.0
        issues = []

        # Get template rules
        template_type = getattr(content, 'template_type', 'bullet_list')
        rules = TEMPLATE_CONTENT_RULES.get(template_type, TEMPLATE_CONTENT_RULES['bullet_list'])

        items = getattr(content, 'items', []) or []
        title = getattr(content, 'title', '') or ''

        # Check item count
        if len(items) < rules['min_items']:
            penalty = 20
            score -= penalty
            issues.append(f"Too few items: {len(items)}/{rules['min_items']} minimum")

        if len(items) > rules['max_items']:
            penalty = 10
            score -= penalty
            issues.append(f"Too many items: {len(items)}/{rules['max_items']} maximum")

        # Check for generic placeholders
        for i, item in enumerate(items):
            item_lower = item.lower().strip()
            for pattern in GENERIC_PATTERNS:
                if pattern in item_lower:
                    score -= 25
                    issues.append(f"Generic placeholder in item {i+1}: '{item}'")
                    break

        # Check title quality
        if len(title) < 5:
            score -= 15
            issues.append("Title too short (less than 5 characters)")

        title_lower = title.lower()
        for pattern in GENERIC_PATTERNS:
            if pattern in title_lower:
                score -= 20
                issues.append(f"Generic placeholder in title: '{title}'")
                break

        # Check if items/descriptions relate to title (keyword overlap)
        # Include descriptions in the check since they often contain title keywords
        if title and items:
            title_words = set(title.lower().split())
            # Remove common words
            common_words = {'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'for', 'on', 'with', 'is', 'are', 'vs', 'versus'}
            title_words -= common_words

            if title_words and len(title_words) >= 3:  # Only check titles with 3+ meaningful words
                # Combine items and descriptions for matching
                descriptions = getattr(content, 'item_descriptions', []) or []
                all_content = ' '.join(items + descriptions).lower()
                # Also check for partial matches (e.g., "testament" matches "testament")
                matching_words = sum(1 for w in title_words if w in all_content or any(w in item.lower() for item in items))
                # Only penalize if NO title words appear in content
                # Minimal penalty since semantic relation is hard to detect
                if matching_words == 0:
                    score -= 2  # Further reduced since this check has false positives
                    issues.append("Items may not relate to slide title")

        return max(0, score), issues

    def _score_text(
        self,
        content: Any,
        constraints: Dict = None,
        template_constraints: Any = None
    ) -> Tuple[float, List[str]]:
        """
        Score text quality, readability, and constraint compliance.

        Checks:
        - No truncation artifacts (ending in ...)
        - Appropriate text lengths
        - Descriptions provided where required
        - Multi-word items (not too brief)
        - Shape-specific constraints (when template_constraints provided)
        """
        score = 100.0
        issues = []

        title = getattr(content, 'title', '') or ''
        items = getattr(content, 'items', []) or []
        descriptions = getattr(content, 'item_descriptions', None) or []
        template_type = getattr(content, 'template_type', 'bullet_list')

        # Check for truncation artifacts
        if title.endswith('…') or title.endswith('...'):
            score -= 15
            issues.append("Title was truncated (ends with ...)")

        truncated_items = []
        for i, item in enumerate(items):
            if item.endswith('…') or item.endswith('...'):
                truncated_items.append(i + 1)

        if truncated_items:
            # Cap penalty at 20 points max for item truncation
            penalty = min(len(truncated_items) * 5, 20)
            score -= penalty
            issues.append(f"Items {truncated_items} were truncated")

        # Check item word count (too brief)
        # Skip for templates where single-word items are appropriate:
        # - stats: values like "$4.45M" or "95%"
        # - cycle_diagram: stages like "Conviction", "Repentance"
        # - process_flow_horizontal: steps like "Assessment", "Strategy"
        # - hierarchy: roles like "Manager", "Director"
        # - comparison: categories like "Prophet", "Priest", "King"
        # - pyramid: levels like "Salvation", "Reconciliation"
        # - timeline: events like "Birth", "Ministry"
        brief_exempt_templates = {'stats', 'cycle_diagram', 'process_flow_horizontal', 'hierarchy', 'comparison', 'pyramid', 'timeline'}
        if template_type not in brief_exempt_templates:
            brief_items = []
            for i, item in enumerate(items):
                words = item.split()
                if len(words) < 2:
                    brief_items.append(i + 1)
                    score -= 5

            if brief_items:
                issues.append(f"Items {brief_items} are too brief (single word)")

        # Check descriptions
        rules = TEMPLATE_CONTENT_RULES.get(template_type, {})
        requires_descriptions = rules.get('requires_descriptions', True)

        if requires_descriptions:
            if not descriptions or len(descriptions) == 0:
                score -= 25
                issues.append("No descriptions provided (required for this template)")
            else:
                empty_count = sum(1 for d in descriptions if not d or not d.strip())
                if empty_count > 0:
                    score -= (empty_count * 8)
                    issues.append(f"{empty_count} items missing descriptions")

                # Check for truncated descriptions
                truncated_descs = []
                for i, desc in enumerate(descriptions):
                    if desc and (desc.endswith('…') or desc.endswith('...')):
                        truncated_descs.append(i + 1)

                if truncated_descs:
                    # Cap penalty at 15 points max for description truncation
                    penalty = min(len(truncated_descs) * 4, 15)
                    score -= penalty
                    issues.append(f"Descriptions {truncated_descs} were truncated")

        # Check against shape-specific constraints (preferred)
        if template_constraints:
            shape_score, shape_issues = self._validate_against_shape_constraints(
                content, template_constraints
            )
            # Apply shape constraint penalties
            score = min(score, score - (100 - shape_score))
            issues.extend(shape_issues)
        # Fall back to legacy aggregated constraints
        elif constraints:
            label_max = constraints.get('label_max_chars', 50)
            for i, item in enumerate(items):
                if len(item) > label_max:
                    score -= 5
                    issues.append(f"Item {i+1} exceeds {label_max} char limit")

        return max(0, score), issues

    def _validate_against_shape_constraints(
        self,
        content: Any,
        template_constraints: Any
    ) -> Tuple[float, List[str]]:
        """
        Validate content against shape-specific constraints.

        Args:
            content: SlideContent with title, items, item_descriptions
            template_constraints: TemplateConstraints with per-shape limits

        Returns:
            (score, issues) where score is 0-100
        """
        score = 100.0
        issues = []

        title = getattr(content, 'title', '') or ''
        items = getattr(content, 'items', []) or []
        descriptions = getattr(content, 'item_descriptions', None) or []

        # Validate title against its shape constraint
        if template_constraints.title_constraint:
            tc = template_constraints.title_constraint
            if len(title) > tc.total_max_chars:
                score -= 10
                issues.append(
                    f"Title exceeds shape limit: {len(title)}/{tc.total_max_chars} chars"
                )

        # Validate each item against its specific shape constraint
        label_constraints = template_constraints.label_constraints
        for i, item in enumerate(items):
            if i < len(label_constraints):
                lc = label_constraints[i]
                if len(item) > lc.total_max_chars:
                    score -= 6
                    issues.append(
                        f"Item {i+1} exceeds stage_{i+1}_label limit: "
                        f"{len(item)}/{lc.total_max_chars} chars"
                    )
                # Check line wrapping for single-line shapes
                if lc.max_lines == 1 and len(item) > lc.max_chars_per_line:
                    score -= 3
                    issues.append(
                        f"Item {i+1} would wrap but shape only allows 1 line"
                    )

        # Validate descriptions against their shape constraints
        desc_constraints = template_constraints.description_constraints
        if descriptions:
            for i, desc in enumerate(descriptions):
                if desc and i < len(desc_constraints):
                    dc = desc_constraints[i]
                    if len(desc) > dc.total_max_chars:
                        score -= 4
                        issues.append(
                            f"Description {i+1} exceeds limit: "
                            f"{len(desc)}/{dc.total_max_chars} chars"
                        )

        return max(0, score), issues

    def _score_design(self, slide: Any, content: Any) -> Tuple[float, List[str]]:
        """
        Score visual design quality.

        Checks:
        - No overlapping shapes
        - Text doesn't overflow shapes
        - Proper margins from edges
        - No tiny/broken shapes
        - Content distribution (not clumped to corner)
        - Space utilization (content fills available area)
        """
        score = 100.0
        issues = []

        if slide is None:
            # Can't analyze design without rendered slide, give neutral score
            return 75.0, ["Design scoring requires rendered slide"]

        try:
            shapes = list(slide.shapes)
        except Exception:
            return 70.0, ["Could not analyze slide shapes"]

        # Get template type for context-aware scoring
        template_type = getattr(content, 'template_type', 'bullet_list') if content else 'bullet_list'

        # Templates that intentionally use text-on-box overlaps (text boxes on colored rectangles)
        # Stats: stat value + label text boxes on colored rectangle backgrounds
        # Timeline: alternating above/below labels with markers and connectors
        # Hierarchy: text on organizational boxes
        # Comparison: text on column backgrounds
        skip_overlap_templates = {'stats', 'timeline'}  # Skip entirely - ALL overlaps are intentional
        reduced_overlap_templates = {'hierarchy', 'comparison'}  # Reduce penalty

        # Check for overlapping shapes
        overlaps = self._detect_overlaps(shapes)
        if overlaps > 0:
            if template_type in skip_overlap_templates:
                # Skip overlap penalty entirely - all overlaps are by design
                pass  # No penalty, no issue reported
            elif template_type in reduced_overlap_templates:
                # Reduce penalty for templates with intentional text-on-box design
                penalty = min(overlaps * 3, 15)
                score -= penalty
                issues.append(f"{overlaps} overlapping elements detected")
            else:
                penalty = min(overlaps * 12, 40)  # Cap at 40
                score -= penalty
                issues.append(f"{overlaps} overlapping elements detected")

        # Check text overflow
        overflows = self._detect_text_overflow(shapes)
        if overflows > 0:
            penalty = min(overflows * 15, 45)  # Cap at 45
            score -= penalty
            issues.append(f"{overflows} potential text overflow issues")

        # Check edge margins
        edge_violations = self._check_edge_margins(shapes)
        if edge_violations > 0:
            score -= min(edge_violations * 5, 15)
            issues.append(f"{edge_violations} elements too close to slide edges")

        # Check for very small shapes (might be errors)
        tiny_shapes = self._detect_tiny_shapes(shapes)
        if tiny_shapes > 0:
            score -= min(tiny_shapes * 5, 10)
            issues.append(f"{tiny_shapes} very small shapes detected")

        # Templates where spatial checks should be relaxed or skipped
        # Title slides are intentionally minimal (centered title + subtitle)
        # Comparison slides have specific column layouts
        minimal_templates = {'title'}  # Skip spatial checks entirely
        flexible_layout_templates = {'comparison', 'hierarchy'}  # Reduce penalties

        # Check content distribution (not clumped to corner)
        if template_type not in minimal_templates:
            distribution = self._check_content_distribution(shapes)
            if distribution['is_clumped']:
                if template_type in flexible_layout_templates:
                    score -= 5  # Reduced penalty
                else:
                    score -= 15
                issues.append(f"Content clumped to {distribution['clump_area']}")

        # Check space utilization
        if template_type not in minimal_templates:
            utilization = self._check_space_utilization(shapes)
            if template_type in flexible_layout_templates:
                # More lenient thresholds for flexible layouts
                if utilization < 0.15:
                    score -= 10
                    issues.append(f"Very poor space utilization ({utilization*100:.0f}% of slide area)")
            else:
                if utilization < 0.2:
                    score -= 20
                    issues.append(f"Very poor space utilization ({utilization*100:.0f}% of slide area)")
                elif utilization < 0.3:
                    score -= 10
                    issues.append(f"Low space utilization ({utilization*100:.0f}% of slide area)")

        # TEXT MANAGEMENT CHECKS
        text_analysis = self._analyze_text_management(shapes)
        score -= text_analysis["score_penalty"]
        issues.extend(text_analysis["issues"])

        # Check text hierarchy (title vs body sizing)
        hierarchy_check = self._check_text_hierarchy(shapes)
        score -= hierarchy_check["score_penalty"]
        issues.extend(hierarchy_check["issues"])

        # CONTENT DENSITY CHECK - ensure shapes have adequate content
        density_check = self._check_content_density(shapes, template_type)
        score -= density_check["score_penalty"]
        issues.extend(density_check["issues"])

        # CONNECTOR VALIDATION - check connectors are properly aligned
        # Only validate for templates that use connectors
        connector_templates = {'timeline', 'hierarchy', 'cycle_diagram', 'process_flow_horizontal'}
        if template_type in connector_templates:
            connector_check = self._validate_connectors(shapes, template_type)
            score -= connector_check["score_penalty"]
            issues.extend(connector_check["issues"])

        return max(0, score), issues

    def _score_design_with_details(self, slide: Any, content: Any) -> Tuple[float, List[str], List[OverlapInfo]]:
        """
        Score visual design quality with detailed overlap information.

        Returns:
            Tuple of (score, issues, overlap_details)
        """
        if slide is None:
            return 75.0, ["Design scoring requires rendered slide"], []

        try:
            shapes = list(slide.shapes)
        except Exception:
            return 70.0, ["Could not analyze slide shapes"], []

        # Get detailed overlaps first
        overlap_details = self._detect_overlaps_detailed(shapes)

        # Call original _score_design for scoring
        score, issues = self._score_design(slide, content)

        # Add detailed overlap info to issues
        for overlap in overlap_details:
            if overlap.severity == 'severe':
                detail_msg = f"SEVERE overlap: '{overlap.shape1_content}' overlaps '{overlap.shape2_content}' ({overlap.overlap_percentage:.0f}%)"
                if detail_msg not in issues:
                    issues.append(detail_msg)

        return score, issues, overlap_details

    def _detect_overlaps(self, shapes: List) -> int:
        """Detect number of overlapping shape pairs."""
        overlaps = self._detect_overlaps_detailed(shapes)
        return len(overlaps)

    def _detect_overlaps_detailed(self, shapes: List) -> List[OverlapInfo]:
        """
        Detect overlaps with specific shape identification.

        Returns detailed information about each overlap including:
        - Which shapes are overlapping
        - The overlap area
        - Severity classification
        - Suggested fix
        """
        overlaps = []
        shape_info = []

        for idx, shape in enumerate(shapes):
            try:
                # Get shape bounds in EMUs
                left = shape.left
                top = shape.top
                right = left + shape.width
                bottom = top + shape.height

                # Skip very small shapes (decorative elements)
                if shape.width < Inches(0.1) or shape.height < Inches(0.1):
                    continue

                # Get shape type
                shape_type = self._get_shape_type(shape)

                # Get text content (first 30 chars)
                content = self._get_shape_text(shape)[:30] if self._get_shape_text(shape) else shape_type

                # Calculate area in square inches
                area = (shape.width / Inches(1)) * (shape.height / Inches(1))

                shape_info.append({
                    'id': idx,
                    'bounds': (left, top, right, bottom),
                    'type': shape_type,
                    'content': content,
                    'area': area,
                    'shape': shape
                })
            except Exception:
                continue

        # Check all pairs for overlap
        for i in range(len(shape_info)):
            for j in range(i + 1, len(shape_info)):
                s1 = shape_info[i]
                s2 = shape_info[j]

                if self._rectangles_overlap(s1['bounds'], s2['bounds']):
                    # Calculate overlap area
                    overlap_area = self._calculate_overlap_area(s1['bounds'], s2['bounds'])

                    # Calculate overlap percentage (relative to smaller shape)
                    smaller_area = min(s1['area'], s2['area'])
                    overlap_pct = (overlap_area / smaller_area * 100) if smaller_area > 0 else 0

                    # Determine severity
                    if overlap_pct < 5:
                        severity = 'minor'
                    elif overlap_pct < 15:
                        severity = 'moderate'
                    else:
                        severity = 'severe'

                    # Generate suggestion
                    suggestion = self._suggest_overlap_fix(s1, s2, overlap_pct)

                    overlaps.append(OverlapInfo(
                        shape1_id=s1['id'],
                        shape1_type=s1['type'],
                        shape1_content=s1['content'],
                        shape2_id=s2['id'],
                        shape2_type=s2['type'],
                        shape2_content=s2['content'],
                        overlap_area=overlap_area,
                        overlap_percentage=overlap_pct,
                        severity=severity,
                        suggestion=suggestion
                    ))

        return overlaps

    def _get_shape_type(self, shape) -> str:
        """Identify shape type for reporting."""
        try:
            if hasattr(shape, 'shape_type'):
                type_name = str(shape.shape_type).replace('MSO_SHAPE_TYPE.', '').lower()
                if 'auto' in type_name or 'free' in type_name:
                    return 'freeform'
                return type_name
        except:
            pass
        return 'shape'

    def _get_shape_text(self, shape) -> str:
        """Get text content from shape."""
        try:
            if hasattr(shape, 'text_frame'):
                text = ''
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        text += run.text
                return text.strip()
            if hasattr(shape, 'text'):
                return shape.text.strip()
        except:
            pass
        return ''

    def _calculate_overlap_area(self, r1: Tuple, r2: Tuple) -> float:
        """Calculate overlap area in square inches."""
        # Find overlap rectangle
        x_overlap = max(0, min(r1[2], r2[2]) - max(r1[0], r2[0]))
        y_overlap = max(0, min(r1[3], r2[3]) - max(r1[1], r2[1]))

        # Convert from EMU to inches
        x_overlap_inches = x_overlap / Inches(1)
        y_overlap_inches = y_overlap / Inches(1)

        return x_overlap_inches * y_overlap_inches

    def _suggest_overlap_fix(self, s1: Dict, s2: Dict, overlap_pct: float) -> str:
        """Generate specific fix suggestion based on shape types and overlap."""
        type1 = s1['type'].lower()
        type2 = s2['type'].lower()

        # Title/header overlapping content
        if 'title' in s1['content'].lower() or 'title' in type1:
            return "Move content shapes down or reduce title height"
        if 'title' in s2['content'].lower() or 'title' in type2:
            return "Move content shapes down or reduce title height"

        # Subtitle overlapping content
        if 'subtitle' in s1['content'].lower() or 'subtitle' in s2['content'].lower():
            return "Increase spacing between subtitle and content area"

        # Sidebar overlapping main content
        if s1['bounds'][0] > Inches(9) or s2['bounds'][0] > Inches(9):
            return "Reduce main content width to avoid sidebar overlap"

        # General overlaps
        if overlap_pct > 25:
            return "Reduce item count or scale down shapes significantly"
        elif overlap_pct > 10:
            return "Increase spacing between shapes or reduce shape sizes"
        else:
            return "Minor adjustment needed - increase margins slightly"

    def _rectangles_overlap(self, r1: Tuple, r2: Tuple) -> bool:
        """Check if two rectangles overlap (with small tolerance)."""
        tolerance = Inches(0.05)  # Allow small overlaps
        return not (
            r1[2] <= r2[0] + tolerance or  # r1 right <= r2 left
            r1[0] >= r2[2] - tolerance or  # r1 left >= r2 right
            r1[3] <= r2[1] + tolerance or  # r1 bottom <= r2 top
            r1[1] >= r2[3] - tolerance     # r1 top >= r2 bottom
        )

    def _detect_text_overflow(self, shapes: List) -> int:
        """Detect shapes where text might overflow."""
        overflow_count = 0

        for shape in shapes:
            try:
                if not hasattr(shape, 'text_frame'):
                    continue

                tf = shape.text_frame
                if not hasattr(tf, 'paragraphs'):
                    continue

                # Get shape dimensions
                width_inches = shape.width / Inches(1)
                height_inches = shape.height / Inches(1)

                # Estimate text length
                total_text = ''
                for para in tf.paragraphs:
                    for run in para.runs:
                        total_text += run.text

                if not total_text.strip():
                    continue

                # Simple heuristic: if text is very long relative to shape size
                chars_per_inch = 8  # Rough estimate
                max_chars = width_inches * chars_per_inch * (height_inches / 0.3)

                if len(total_text) > max_chars * 1.5:
                    overflow_count += 1

            except Exception:
                continue

        return overflow_count

    def _check_edge_margins(self, shapes: List) -> int:
        """Check how many shapes are too close to slide edges."""
        violations = 0
        min_margin = Inches(0.3)

        # Standard slide dimensions
        slide_width = Inches(13.333)
        slide_height = Inches(7.5)

        for shape in shapes:
            try:
                if shape.left < min_margin:
                    violations += 1
                elif shape.left + shape.width > slide_width - min_margin:
                    violations += 1
                elif shape.top < min_margin:
                    violations += 1
                elif shape.top + shape.height > slide_height - min_margin:
                    violations += 1
            except Exception:
                continue

        return violations

    def _detect_tiny_shapes(self, shapes: List) -> int:
        """Detect shapes that are unusually small (might be errors)."""
        tiny_count = 0
        min_size = Inches(0.15)

        for shape in shapes:
            try:
                if shape.width < min_size and shape.height < min_size:
                    tiny_count += 1
            except Exception:
                continue

        return tiny_count

    def _validate_connectors(self, shapes: List, template_type: str) -> Dict[str, Any]:
        """
        Validate connector alignment with connected shapes.

        Connectors are thin rectangles that connect visual elements (markers, labels, boxes).
        A disconnected connector is one that doesn't align with any nearby shape.

        Args:
            shapes: List of slide shapes
            template_type: Template type for context-aware validation

        Returns:
            {"issues": List[str], "score_penalty": float, "disconnected": int}
        """
        issues = []
        penalty = 0.0
        disconnected_count = 0

        # Identify connectors (thin rectangles)
        connectors = []
        other_shapes = []

        for shape in shapes:
            try:
                width_in = shape.width / Inches(1)
                height_in = shape.height / Inches(1)

                # Connector detection criteria:
                # - Very thin in one dimension (< 0.15 inches)
                # - Not tiny in both dimensions
                # - Aspect ratio > 3:1 or < 1:3
                is_thin_vertical = width_in < 0.15 and height_in > 0.2
                is_thin_horizontal = height_in < 0.15 and width_in > 0.2

                if is_thin_vertical or is_thin_horizontal:
                    connectors.append({
                        'shape': shape,
                        'left': shape.left,
                        'top': shape.top,
                        'right': shape.left + shape.width,
                        'bottom': shape.top + shape.height,
                        'center_x': shape.left + shape.width / 2,
                        'center_y': shape.top + shape.height / 2,
                        'is_vertical': is_thin_vertical
                    })
                else:
                    # Non-connector shape
                    other_shapes.append({
                        'shape': shape,
                        'left': shape.left,
                        'top': shape.top,
                        'right': shape.left + shape.width,
                        'bottom': shape.top + shape.height,
                        'center_x': shape.left + shape.width / 2,
                        'center_y': shape.top + shape.height / 2,
                    })
            except Exception:
                continue

        if not connectors:
            # No connectors found, nothing to validate
            return {"issues": [], "score_penalty": 0.0, "disconnected": 0}

        # Alignment tolerance (how close connector must be to a shape to be considered "connected")
        tolerance = Inches(0.25)

        # Check each connector for alignment with other shapes
        for conn in connectors:
            connected_top = False
            connected_bottom = False
            connected_left = False
            connected_right = False

            for other in other_shapes:
                # For vertical connectors, check if top/bottom aligns with a shape
                if conn['is_vertical']:
                    # Check horizontal alignment (connector center_x near shape center_x or edges)
                    x_aligned = (
                        abs(conn['center_x'] - other['center_x']) < tolerance or
                        abs(conn['center_x'] - other['left']) < tolerance or
                        abs(conn['center_x'] - other['right']) < tolerance
                    )

                    if x_aligned:
                        # Check if connector top connects to shape bottom
                        if abs(conn['top'] - other['bottom']) < tolerance:
                            connected_top = True
                        # Check if connector bottom connects to shape top
                        if abs(conn['bottom'] - other['top']) < tolerance:
                            connected_bottom = True
                        # Check if connector overlaps vertically with shape (embedded connector)
                        if conn['top'] >= other['top'] - tolerance and conn['bottom'] <= other['bottom'] + tolerance:
                            connected_top = True
                            connected_bottom = True
                else:
                    # Horizontal connector
                    # Check vertical alignment
                    y_aligned = (
                        abs(conn['center_y'] - other['center_y']) < tolerance or
                        abs(conn['center_y'] - other['top']) < tolerance or
                        abs(conn['center_y'] - other['bottom']) < tolerance
                    )

                    if y_aligned:
                        # Check if connector left connects to shape right
                        if abs(conn['left'] - other['right']) < tolerance:
                            connected_left = True
                        # Check if connector right connects to shape left
                        if abs(conn['right'] - other['left']) < tolerance:
                            connected_right = True

            # Determine if connector is properly connected
            if conn['is_vertical']:
                is_connected = connected_top or connected_bottom
            else:
                is_connected = connected_left or connected_right

            if not is_connected:
                disconnected_count += 1

        # Apply penalties for disconnected connectors
        if disconnected_count > 0:
            # Penalty scales with number of disconnected connectors
            penalty = min(disconnected_count * 8, 25)  # Cap at 25 points
            issues.append(f"{disconnected_count} connector(s) not aligned with shapes")

        return {
            "issues": issues,
            "score_penalty": penalty,
            "disconnected": disconnected_count,
            "total_connectors": len(connectors)
        }

    def _check_content_distribution(self, shapes: List) -> Dict[str, Any]:
        """
        Check if content is clumped to one area of the slide.

        Returns:
            {"is_clumped": bool, "clump_area": str, "center_of_mass": (x, y)}
        """
        # Slide dimensions
        slide_width = Inches(13.333)
        slide_height = Inches(7.5)

        # Calculate center of mass of all shapes
        total_area = 0
        weighted_x = 0
        weighted_y = 0

        for shape in shapes:
            try:
                # Skip tiny shapes
                if shape.width < Inches(0.2) or shape.height < Inches(0.2):
                    continue

                area = shape.width * shape.height
                center_x = shape.left + shape.width / 2
                center_y = shape.top + shape.height / 2

                total_area += area
                weighted_x += center_x * area
                weighted_y += center_y * area
            except Exception:
                continue

        if total_area == 0:
            return {"is_clumped": False, "clump_area": None, "center_of_mass": None}

        # Center of mass
        com_x = weighted_x / total_area
        com_y = weighted_y / total_area

        # Slide center
        center_x = slide_width / 2
        center_y = slide_height / 2

        # Calculate deviation from center (normalized 0-1)
        x_deviation = abs(com_x - center_x) / (slide_width / 2)
        y_deviation = abs(com_y - center_y) / (slide_height / 2)

        # Content is clumped if center of mass is >60% away from center
        is_clumped = x_deviation > 0.6 or y_deviation > 0.6

        # Determine which area
        clump_area = None
        if is_clumped:
            h_pos = "left" if com_x < center_x else "right"
            v_pos = "top" if com_y < center_y else "bottom"
            clump_area = f"{v_pos}-{h_pos} corner"

        return {
            "is_clumped": is_clumped,
            "clump_area": clump_area,
            "center_of_mass": (com_x, com_y),
            "x_deviation": x_deviation,
            "y_deviation": y_deviation
        }

    def _check_space_utilization(self, shapes: List) -> float:
        """
        Calculate what percentage of the slide area is utilized by content.

        Returns:
            Float 0-1 representing utilization ratio
        """
        slide_width = Inches(13.333)
        slide_height = Inches(7.5)
        slide_area = slide_width * slide_height

        # Calculate bounding box of all content
        min_x = float('inf')
        min_y = float('inf')
        max_x = 0
        max_y = 0

        valid_shapes = 0
        for shape in shapes:
            try:
                # Skip tiny shapes
                if shape.width < Inches(0.2) or shape.height < Inches(0.2):
                    continue

                min_x = min(min_x, shape.left)
                min_y = min(min_y, shape.top)
                max_x = max(max_x, shape.left + shape.width)
                max_y = max(max_y, shape.top + shape.height)
                valid_shapes += 1
            except Exception:
                continue

        if valid_shapes == 0 or min_x == float('inf'):
            return 0.0

        # Calculate content bounding box area
        content_width = max_x - min_x
        content_height = max_y - min_y
        content_area = content_width * content_height

        # Calculate utilization ratio
        utilization = content_area / slide_area

        return min(1.0, utilization)

    def _check_quadrant_balance(self, shapes: List) -> Dict[str, int]:
        """
        Count shapes in each quadrant of the slide.

        Returns:
            {"top_left": n, "top_right": n, "bottom_left": n, "bottom_right": n}
        """
        slide_width = Inches(13.333)
        slide_height = Inches(7.5)
        mid_x = slide_width / 2
        mid_y = slide_height / 2

        quadrants = {"top_left": 0, "top_right": 0, "bottom_left": 0, "bottom_right": 0}

        for shape in shapes:
            try:
                center_x = shape.left + shape.width / 2
                center_y = shape.top + shape.height / 2

                if center_x < mid_x:
                    if center_y < mid_y:
                        quadrants["top_left"] += 1
                    else:
                        quadrants["bottom_left"] += 1
                else:
                    if center_y < mid_y:
                        quadrants["top_right"] += 1
                    else:
                        quadrants["bottom_right"] += 1
            except Exception:
                continue

        return quadrants

    # ═══════════════════════════════════════════════════════════════════════════════
    # TEXT MANAGEMENT VALIDATION
    # ═══════════════════════════════════════════════════════════════════════════════

    def _analyze_text_management(self, shapes: List) -> Dict[str, Any]:
        """
        Comprehensive text management analysis.

        Returns:
            {
                "issues": List[str],
                "score_penalty": float,
                "details": {
                    "unreadable_fonts": int,
                    "missing_word_wrap": int,
                    "text_overflow": int,
                    "encoding_issues": int,
                    "cramped_text": int
                }
            }
        """
        issues = []
        penalty = 0.0
        details = {
            "unreadable_fonts": 0,
            "missing_word_wrap": 0,
            "text_overflow": 0,
            "encoding_issues": 0,
            "cramped_text": 0
        }

        for shape in shapes:
            try:
                if not hasattr(shape, 'text_frame'):
                    continue

                tf = shape.text_frame
                if not hasattr(tf, 'paragraphs'):
                    continue

                # Get all text from shape
                total_text = ''
                min_font_size = float('inf')
                for para in tf.paragraphs:
                    for run in para.runs:
                        total_text += run.text
                        if run.font.size:
                            min_font_size = min(min_font_size, run.font.size.pt)

                if not total_text.strip():
                    continue

                # Get shape dimensions in inches
                width_in = shape.width / Inches(1)
                height_in = shape.height / Inches(1)

                # Check 1: Font readability (minimum 8pt for readability)
                if min_font_size != float('inf') and min_font_size < 8:
                    details["unreadable_fonts"] += 1

                # Check 2: Word wrap consistency
                if tf.word_wrap is None or tf.word_wrap is False:
                    # Only flag if text is long enough to need wrapping
                    if len(total_text) > width_in * 10:  # ~10 chars per inch
                        details["missing_word_wrap"] += 1

                # Check 3: Text-to-shape ratio (cramped text)
                # Calculate if text can reasonably fit
                if min_font_size != float('inf'):
                    chars_per_line = int(width_in * (72 / min_font_size) * 1.8)
                    lines_needed = len(total_text) / max(chars_per_line, 1)
                    line_height = min_font_size / 72 * 1.3  # 1.3 line spacing
                    height_needed = lines_needed * line_height

                    if height_needed > height_in * 1.2:  # 20% tolerance
                        details["text_overflow"] += 1
                    elif height_needed > height_in * 0.9 and len(total_text) > 20:
                        details["cramped_text"] += 1

                # Check 4: Encoding issues (non-printable or replacement characters)
                for char in total_text:
                    if ord(char) > 65535 or char in '�□▯':
                        details["encoding_issues"] += 1
                        break  # Count once per shape

            except Exception:
                continue

        # Calculate penalties and issues
        if details["unreadable_fonts"] > 0:
            penalty += min(details["unreadable_fonts"] * 8, 20)
            issues.append(f"{details['unreadable_fonts']} shapes have unreadable font sizes (<8pt)")

        if details["missing_word_wrap"] > 0:
            penalty += min(details["missing_word_wrap"] * 5, 15)
            issues.append(f"{details['missing_word_wrap']} shapes missing word wrap for long text")

        if details["text_overflow"] > 0:
            penalty += min(details["text_overflow"] * 10, 25)
            issues.append(f"{details['text_overflow']} shapes have text overflow")

        if details["cramped_text"] > 0:
            penalty += min(details["cramped_text"] * 5, 15)
            issues.append(f"{details['cramped_text']} shapes have cramped text")

        if details["encoding_issues"] > 0:
            penalty += min(details["encoding_issues"] * 8, 20)
            issues.append(f"{details['encoding_issues']} shapes have encoding/character issues")

        return {
            "issues": issues,
            "score_penalty": penalty,
            "details": details
        }

    def _check_text_hierarchy(self, shapes: List) -> Dict[str, Any]:
        """
        Check text hierarchy (title larger than body, consistent sizing).

        Returns:
            {"issues": List[str], "score_penalty": float}
        """
        issues = []
        penalty = 0.0

        font_sizes = []
        title_sizes = []
        body_sizes = []

        for shape in shapes:
            try:
                if not hasattr(shape, 'text_frame'):
                    continue

                tf = shape.text_frame
                for para in tf.paragraphs:
                    for run in para.runs:
                        if run.font.size:
                            size = run.font.size.pt
                            font_sizes.append(size)

                            # Heuristic: larger shapes near top are likely titles
                            top_in = shape.top / Inches(1)
                            height_in = shape.height / Inches(1)

                            if top_in < 1.5 and height_in > 0.5:
                                title_sizes.append(size)
                            else:
                                body_sizes.append(size)
            except Exception:
                continue

        # Check hierarchy
        if title_sizes and body_sizes:
            avg_title = sum(title_sizes) / len(title_sizes)
            avg_body = sum(body_sizes) / len(body_sizes)

            if avg_title <= avg_body:
                penalty += 10
                issues.append("Title text not larger than body text")

        # Check font size variance (too many different sizes)
        if font_sizes:
            unique_sizes = set(round(s) for s in font_sizes)
            if len(unique_sizes) > 5:
                penalty += 5
                issues.append(f"Too many font sizes ({len(unique_sizes)}) - reduces visual consistency")

        return {"issues": issues, "score_penalty": penalty}

    def _estimate_text_fit(self, text: str, width_in: float, height_in: float,
                           font_pt: float = 14, word_wrap: bool = True) -> Dict[str, Any]:
        """
        Estimate if text fits within given dimensions.

        Args:
            text: The text content
            width_in: Shape width in inches
            height_in: Shape height in inches
            font_pt: Font size in points
            word_wrap: Whether word wrap is enabled

        Returns:
            {
                "fits": bool,
                "utilization": float (0-1+),
                "lines_needed": float,
                "suggested_font": float
            }
        """
        if not text or width_in <= 0 or height_in <= 0:
            return {"fits": True, "utilization": 0, "lines_needed": 0, "suggested_font": font_pt}

        # Estimate characters per line based on font size
        # Average character width is roughly 0.6 * font height
        char_width_in = (font_pt / 72) * 0.55
        chars_per_line = max(1, int(width_in / char_width_in))

        if word_wrap:
            # Calculate lines needed with wrapping
            words = text.split()
            lines = 1
            current_line_chars = 0

            for word in words:
                word_chars = len(word) + 1  # +1 for space
                if current_line_chars + word_chars > chars_per_line:
                    lines += 1
                    current_line_chars = len(word)
                else:
                    current_line_chars += word_chars

            lines_needed = lines
        else:
            # Without wrapping, single line
            lines_needed = 1

        # Calculate height needed
        line_height_in = (font_pt / 72) * 1.3  # 1.3 line spacing
        height_needed = lines_needed * line_height_in

        utilization = height_needed / height_in if height_in > 0 else 0
        fits = utilization <= 1.1  # 10% tolerance

        # Suggest smaller font if doesn't fit
        suggested_font = font_pt
        if not fits:
            # Calculate font that would fit
            target_line_height = height_in / lines_needed / 1.3
            suggested_font = max(8, target_line_height * 72)

        return {
            "fits": fits,
            "utilization": utilization,
            "lines_needed": lines_needed,
            "suggested_font": round(suggested_font, 1)
        }

    def _check_content_density(self, shapes: List, template_type: str = None) -> Dict[str, Any]:
        """
        Check if shapes have adequate content for their size.

        Large shapes with minimal text indicate poor space utilization.

        Args:
            shapes: List of slide shapes
            template_type: Template type for context-aware thresholds

        Returns:
            {"issues": List[str], "score_penalty": float, "sparse_shapes": int}
        """
        issues = []
        penalty = 0.0
        sparse_shapes = 0

        # Minimum characters per square inch of shape area
        # Smaller shapes can have less text, larger shapes need more
        MIN_CHARS_PER_SQ_INCH = 3.0

        # Templates where sparse content is acceptable
        sparse_ok_templates = {'title', 'stats'}

        # Templates that need denser content
        dense_content_templates = {'bullet_list'}

        # Templates with structured short items (e.g., "X vs Y")
        structured_templates = {'comparison', 'cycle_diagram', 'process_flow_horizontal'}

        content_shapes = []  # Track shapes with text for overall density
        total_shape_area = 0
        total_text_length = 0

        for shape in shapes:
            try:
                if not hasattr(shape, 'text_frame'):
                    continue

                tf = shape.text_frame
                text = ''
                for para in tf.paragraphs:
                    for run in para.runs:
                        text += run.text

                text = text.strip()
                if not text:
                    continue

                # Get shape dimensions
                width_in = shape.width / Inches(1)
                height_in = shape.height / Inches(1)
                area = width_in * height_in

                # Skip tiny shapes
                if area < 0.25:
                    continue

                content_shapes.append({
                    'area': area,
                    'text_len': len(text),
                    'text': text[:50]
                })

                total_shape_area += area
                total_text_length += len(text)

                # Check individual shape density (for larger shapes)
                if area >= 1.0:  # Only check shapes >= 1 sq inch
                    chars_per_sq_inch = len(text) / area

                    # Adjust threshold based on template
                    threshold = MIN_CHARS_PER_SQ_INCH
                    if template_type in dense_content_templates:
                        threshold = MIN_CHARS_PER_SQ_INCH * 1.5
                    elif template_type in structured_templates:
                        threshold = MIN_CHARS_PER_SQ_INCH * 0.8  # Lower threshold for structured items

                    if chars_per_sq_inch < threshold:
                        sparse_shapes += 1

            except Exception:
                continue

        # Calculate overall content density
        if total_shape_area > 0:
            overall_density = total_text_length / total_shape_area

            # Template-specific density requirements
            if template_type in dense_content_templates:
                # High density required (bullet_list needs detailed descriptions)
                if overall_density < 4.0:
                    penalty += 15
                    issues.append(f"Content too sparse for {template_type} template")
                elif overall_density < 6.0:
                    penalty += 8
                    issues.append(f"Low content density ({overall_density:.1f} chars/sq inch)")
            elif template_type in structured_templates:
                # Structured templates have inherently shorter items, lower thresholds
                if overall_density < 2.5:
                    penalty += 10
                    issues.append(f"Content too sparse for {template_type} template")
                elif overall_density < 4.0:
                    penalty += 5
                    issues.append(f"Low content density ({overall_density:.1f} chars/sq inch)")
            elif template_type not in sparse_ok_templates:
                if overall_density < 2.0:
                    penalty += 10
                    issues.append(f"Very sparse content ({overall_density:.1f} chars/sq inch)")

        # Penalize individual sparse shapes
        if sparse_shapes > 0 and template_type not in sparse_ok_templates:
            penalty += min(sparse_shapes * 5, 15)
            if sparse_shapes > 2:
                issues.append(f"{sparse_shapes} shapes have sparse content")

        return {
            "issues": issues,
            "score_penalty": penalty,
            "sparse_shapes": sparse_shapes,
            "overall_density": total_text_length / total_shape_area if total_shape_area > 0 else 0
        }

    def _score_holistic(self, content: Any, slide: Any = None) -> Tuple[float, List[str], List[str]]:
        """
        Score overall presentation quality.
        Uses Claude if available, otherwise falls back to rule-based scoring.

        Returns:
            Tuple of (score, issues, suggestions)
        """
        if self.claude:
            return self._claude_holistic_score(content)
        else:
            return self._rule_based_holistic(content)

    def _claude_holistic_score(self, content: Any) -> Tuple[float, List[str], List[str]]:
        """Use Claude to evaluate overall slide quality."""
        try:
            title = getattr(content, 'title', '')
            items = getattr(content, 'items', [])
            descriptions = getattr(content, 'item_descriptions', [])
            template_type = getattr(content, 'template_type', 'bullet_list')

            prompt = f"""Evaluate this slide content for presentation quality. Return ONLY a JSON object.

Slide:
- Title: {title}
- Template: {template_type}
- Items: {json.dumps(items)}
- Descriptions: {json.dumps(descriptions)}

Score based on (0-100):
1. Professional tone and clarity
2. Logical flow of information
3. Appropriate level of detail
4. Completeness (no placeholders or missing content)
5. Audience engagement potential

Return JSON only:
{{"score": <0-100>, "issues": ["issue1", "issue2"], "suggestions": ["suggestion1", "suggestion2"]}}"""

            response = self.claude.client.messages.create(
                model=self.claude.model,
                max_tokens=512,
                messages=[{"role": "user", "content": prompt}]
            )

            response_text = response.content[0].text.strip()

            # Parse JSON from response
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()

            data = json.loads(response_text)

            score = float(data.get('score', 75))
            issues = data.get('issues', [])
            suggestions = data.get('suggestions', [])

            return score, issues, suggestions

        except Exception as e:
            print(f"[Validator] Claude holistic scoring failed: {e}")
            return self._rule_based_holistic(content)

    def _rule_based_holistic(self, content: Any) -> Tuple[float, List[str], List[str]]:
        """Fallback rule-based holistic scoring."""
        score = 85.0  # Start with decent score
        issues = []
        suggestions = []

        title = getattr(content, 'title', '') or ''
        items = getattr(content, 'items', []) or []
        descriptions = getattr(content, 'item_descriptions', []) or []

        # Check overall completeness
        if not title:
            score -= 20
            issues.append("Missing slide title")
            suggestions.append("Add a clear, descriptive title")

        if not items:
            score -= 30
            issues.append("No content items")
            suggestions.append("Add substantive content items")
        elif len(items) < 3:
            score -= 10
            issues.append("Very few content items")
            suggestions.append("Consider adding more detail")

        # Check content quality
        avg_item_length = sum(len(item) for item in items) / len(items) if items else 0
        if avg_item_length < 10:
            score -= 10
            issues.append("Items are very brief")
            suggestions.append("Expand items with more descriptive text")

        # Check description completeness
        if descriptions:
            filled_descs = sum(1 for d in descriptions if d and d.strip())
            fill_rate = filled_descs / len(items) if items else 0
            if fill_rate < 0.5:
                score -= 15
                issues.append("Many items lack descriptions")
                suggestions.append("Add descriptions to all items")

        # Check for professional language indicators
        all_text = title + ' ' + ' '.join(items) + ' ' + ' '.join(descriptions or [])
        all_text_lower = all_text.lower()

        unprofessional_patterns = ['lol', 'omg', 'btw', '!!!', '???', 'stuff', 'things']
        for pattern in unprofessional_patterns:
            if pattern in all_text_lower:
                score -= 5
                issues.append(f"Informal language detected: '{pattern}'")
                suggestions.append("Use more professional language")
                break

        return max(0, score), issues, suggestions

    def _generate_suggestions(self, issues: List[str]) -> List[str]:
        """Generate improvement suggestions based on issues found."""
        suggestions = []

        for issue in issues:
            issue_lower = issue.lower()

            if 'too few items' in issue_lower:
                suggestions.append("Add more content items to fully explain the topic")
            elif 'generic placeholder' in issue_lower:
                suggestions.append("Replace placeholder text with specific, meaningful content")
            elif 'truncated' in issue_lower:
                suggestions.append("Shorten text to fit within shape constraints")
            elif 'brief' in issue_lower or 'short' in issue_lower:
                suggestions.append("Expand content with more descriptive language")
            elif 'description' in issue_lower:
                suggestions.append("Add detailed descriptions for each item")
            elif 'overflow' in issue_lower:
                suggestions.append("Reduce text length or use smaller font")
            elif 'overlap' in issue_lower:
                suggestions.append("Adjust element positioning to prevent overlaps")
            elif 'edge' in issue_lower or 'margin' in issue_lower:
                suggestions.append("Move elements away from slide edges")
            elif 'clumped' in issue_lower or 'corner' in issue_lower:
                suggestions.append("Redistribute content across the full slide area")
            elif 'space utilization' in issue_lower or 'utilization' in issue_lower:
                suggestions.append("Expand content to use more of the available slide space")
            # Text management suggestions
            elif 'unreadable' in issue_lower or 'font size' in issue_lower:
                suggestions.append("Increase font size to at least 10pt for readability")
            elif 'word wrap' in issue_lower:
                suggestions.append("Enable word wrap on shapes with long text")
            elif 'cramped' in issue_lower:
                suggestions.append("Reduce text length or increase shape size")
            elif 'encoding' in issue_lower or 'character' in issue_lower:
                suggestions.append("Use standard ASCII characters instead of special symbols")
            elif 'hierarchy' in issue_lower or 'title text' in issue_lower:
                suggestions.append("Ensure title text is larger than body text")
            elif 'font sizes' in issue_lower:
                suggestions.append("Use consistent font sizes throughout the slide")
            # Content density suggestions
            elif 'sparse' in issue_lower or 'density' in issue_lower:
                suggestions.append("Add more descriptive text content to fill the available space")
            elif 'content too sparse' in issue_lower:
                suggestions.append("Expand each item with more detailed descriptions or explanations")
            elif 'connector' in issue_lower and 'aligned' in issue_lower:
                suggestions.append("Ensure connectors are positioned to visually link related elements")

        # Remove duplicates while preserving order
        seen = set()
        unique_suggestions = []
        for s in suggestions:
            if s not in seen:
                seen.add(s)
                unique_suggestions.append(s)

        return unique_suggestions[:5]  # Limit to top 5 suggestions
