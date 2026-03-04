"""
Pre-Generation Validator for InfographAI Slide Generation

This module provides pre-generation validation to prevent layout issues
BEFORE slide generation occurs. It's part of the Three-Layer Quality System:

- Layer 1 (Pre-Generation): THIS MODULE - Validate layout feasibility
- Layer 2 (Generation): LayoutManager - Dynamic positioning
- Layer 3 (Post-Generation): SlideQualityValidator - Validation with feedback

Key capabilities:
1. Check if content fits within template capacity
2. Validate text lengths against zone constraints
3. Simulate layout to detect potential overlaps
4. Suggest adjustments when layout won't work
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple
from enum import Enum

from layout_manager import (
    LayoutManager,
    LayoutZone,
    ZoneType,
    create_layout_manager_for_template,
    get_template_capacity,
)


class ValidationSeverity(Enum):
    """Severity levels for validation issues"""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class CheckResult:
    """Result of a single validation check"""
    valid: bool
    severity: ValidationSeverity = ValidationSeverity.INFO
    issue: str = ""
    suggestion: str = ""
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationResult:
    """Aggregated result of all validation checks"""
    valid: bool
    checks: List[CheckResult] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    adjusted_content: Optional[Any] = None

    @property
    def error_count(self) -> int:
        return sum(1 for c in self.checks if c.severity == ValidationSeverity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for c in self.checks if c.severity == ValidationSeverity.WARNING)


@dataclass
class SlideContent:
    """Represents content to be placed on a slide"""
    title: str = ""
    subtitle: str = ""
    items: List[str] = field(default_factory=list)
    item_descriptions: List[str] = field(default_factory=list)
    template_type: str = ""


# Template-specific limits
TEMPLATE_LIMITS = {
    'funnel': {
        'max_items': 6,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 30,
        'max_description_chars': 80,
    },
    'pyramid': {
        'max_items': 5,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 30,
        'max_description_chars': 80,
    },
    'process_horizontal': {
        'max_items': 7,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 20,
        'max_description_chars': 60,
    },
    'process_vertical': {
        'max_items': 6,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 25,
        'max_description_chars': 60,
    },
    'list': {
        'max_items': 8,
        'min_items': 1,
        'max_title_chars': 60,
        'max_item_chars': 80,
        'max_description_chars': 100,
    },
    'cards': {
        'max_items': 6,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 25,
        'max_description_chars': 60,
    },
    'timeline': {
        'max_items': 6,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 20,
        'max_description_chars': 50,
    },
    'cycle': {
        'max_items': 8,
        'min_items': 3,
        'max_title_chars': 60,
        'max_item_chars': 20,
        'max_description_chars': 50,
    },
    'stats': {
        'max_items': 4,
        'min_items': 1,
        'max_title_chars': 60,
        'max_item_chars': 30,
        'max_description_chars': 40,
    },
    'comparison': {
        'max_items': 8,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 40,
        'max_description_chars': 60,
    },
    'hierarchy': {
        'max_items': 12,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 25,
        'max_description_chars': 50,
    },
    'venn': {
        'max_items': 3,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 25,
        'max_description_chars': 50,
    },
    'matrix_2x2': {
        'max_items': 4,
        'min_items': 4,
        'max_title_chars': 60,
        'max_item_chars': 30,
        'max_description_chars': 60,
    },
    'matrix_grid': {
        'max_items': 9,
        'min_items': 4,
        'max_title_chars': 60,
        'max_item_chars': 25,
        'max_description_chars': 50,
    },
    'chart': {
        'max_items': 8,
        'min_items': 2,
        'max_title_chars': 60,
        'max_item_chars': 20,
        'max_description_chars': 40,
    },
    'content': {
        'max_items': 10,
        'min_items': 1,
        'max_title_chars': 60,
        'max_item_chars': 100,
        'max_description_chars': 150,
    },
    'media': {
        'max_items': 4,
        'min_items': 1,
        'max_title_chars': 60,
        'max_item_chars': 40,
        'max_description_chars': 60,
    },
    'generic': {
        'max_items': 6,
        'min_items': 1,
        'max_title_chars': 60,
        'max_item_chars': 50,
        'max_description_chars': 80,
    },
}


class PreValidator:
    """
    Validates layout feasibility before slide generation.

    This class performs pre-flight checks to ensure content can be
    successfully rendered in the chosen template without overlaps
    or content going off-slide.
    """

    def __init__(self, slide_width: float = 13.333, slide_height: float = 7.5):
        self.slide_width = slide_width
        self.slide_height = slide_height

    def validate(self,
                 template_type: str,
                 content: SlideContent,
                 text_zones: List[Dict] = None) -> ValidationResult:
        """
        Validate if content can fit in template.

        Args:
            template_type: Type of template (funnel, process, list, etc.)
            content: SlideContent object with items to place
            text_zones: List of text zone dictionaries from template

        Returns:
            ValidationResult with validation status and suggestions
        """
        checks = [
            self._check_item_count(template_type, content),
            self._check_text_lengths(template_type, content),
            self._check_layout_capacity(template_type, content, text_zones),
            self._check_title_length(template_type, content),
        ]

        # Aggregate results
        all_valid = all(c.valid for c in checks)
        issues = [c.issue for c in checks if not c.valid and c.issue]
        suggestions = [c.suggestion for c in checks if c.suggestion]

        result = ValidationResult(
            valid=all_valid,
            checks=checks,
            issues=issues,
            suggestions=suggestions
        )

        # If not valid, try to adjust content
        if not all_valid:
            result.adjusted_content = self._suggest_adjustments(
                template_type, content, checks
            )

        return result

    def _check_item_count(self, template_type: str, content: SlideContent) -> CheckResult:
        """Ensure item count fits template capacity"""
        limits = TEMPLATE_LIMITS.get(template_type, TEMPLATE_LIMITS['generic'])
        item_count = len(content.items) if content.items else 0

        if item_count < limits['min_items']:
            return CheckResult(
                valid=False,
                severity=ValidationSeverity.WARNING,
                issue=f"Too few items ({item_count}) for {template_type} (min {limits['min_items']})",
                suggestion=f"Add at least {limits['min_items'] - item_count} more items",
                details={'item_count': item_count, 'min': limits['min_items']}
            )

        if item_count > limits['max_items']:
            return CheckResult(
                valid=False,
                severity=ValidationSeverity.ERROR,
                issue=f"Too many items ({item_count}) for {template_type} (max {limits['max_items']})",
                suggestion=f"Reduce to top {limits['max_items']} items or split across multiple slides",
                details={'item_count': item_count, 'max': limits['max_items']}
            )

        return CheckResult(valid=True)

    def _check_text_lengths(self, template_type: str, content: SlideContent) -> CheckResult:
        """Check if text lengths fit within template constraints"""
        limits = TEMPLATE_LIMITS.get(template_type, TEMPLATE_LIMITS['generic'])
        max_item_chars = limits.get('max_item_chars', 50)
        max_desc_chars = limits.get('max_description_chars', 80)

        long_items = []
        long_descriptions = []

        # Handle None or missing items
        items = content.items or []
        descriptions = content.item_descriptions or []

        for i, item in enumerate(items):
            if item and len(item) > max_item_chars:
                long_items.append((i, len(item), item[:30] + '...'))

        for i, desc in enumerate(descriptions):
            if desc and len(desc) > max_desc_chars:
                long_descriptions.append((i, len(desc), desc[:30] + '...'))

        if long_items or long_descriptions:
            issues = []
            suggestions = []

            if long_items:
                issues.append(f"{len(long_items)} items exceed max length ({max_item_chars} chars)")
                suggestions.append(f"Shorten items to {max_item_chars} characters or less")

            if long_descriptions:
                issues.append(f"{len(long_descriptions)} descriptions exceed max length ({max_desc_chars} chars)")
                suggestions.append(f"Shorten descriptions to {max_desc_chars} characters or less")

            return CheckResult(
                valid=False,
                severity=ValidationSeverity.WARNING,
                issue="; ".join(issues),
                suggestion="; ".join(suggestions),
                details={
                    'long_items': long_items,
                    'long_descriptions': long_descriptions,
                    'max_item_chars': max_item_chars,
                    'max_desc_chars': max_desc_chars
                }
            )

        return CheckResult(valid=True)

    def _check_layout_capacity(self,
                               template_type: str,
                               content: SlideContent,
                               text_zones: List[Dict] = None) -> CheckResult:
        """Simulate layout to detect potential overlaps or overflow"""
        layout = create_layout_manager_for_template(text_zones)

        # Get available content area
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Estimate required space based on template type and item count
        item_count = len(content.items) if content.items else 0
        required = self._estimate_required_space(template_type, item_count, content)

        issues = []
        suggestions = []

        # Check vertical space
        if required['height'] > avail_h:
            overflow = required['height'] - avail_h
            issues.append(f"Content needs {required['height']:.1f}\" but only {avail_h:.1f}\" available")

            max_items = self._estimate_max_items(template_type, avail_h)
            if max_items < item_count:
                suggestions.append(f"Reduce items from {item_count} to {max_items}")

        # Check horizontal space
        if required['width'] > avail_w:
            issues.append(f"Content needs {required['width']:.1f}\" wide but only {avail_w:.1f}\" available")
            suggestions.append("Use a template with more horizontal space or reduce item text length")

        if issues:
            return CheckResult(
                valid=False,
                severity=ValidationSeverity.ERROR,
                issue="; ".join(issues),
                suggestion="; ".join(suggestions),
                details={
                    'required_height': required['height'],
                    'available_height': avail_h,
                    'required_width': required['width'],
                    'available_width': avail_w
                }
            )

        return CheckResult(valid=True)

    def _check_title_length(self, template_type: str, content: SlideContent) -> CheckResult:
        """Check if title fits within constraints"""
        limits = TEMPLATE_LIMITS.get(template_type, TEMPLATE_LIMITS['generic'])
        max_title_chars = limits.get('max_title_chars', 60)

        if content.title and len(content.title) > max_title_chars:
            return CheckResult(
                valid=False,
                severity=ValidationSeverity.WARNING,
                issue=f"Title ({len(content.title)} chars) exceeds max length ({max_title_chars} chars)",
                suggestion=f"Shorten title to {max_title_chars} characters or less",
                details={
                    'title_length': len(content.title),
                    'max_chars': max_title_chars
                }
            )

        return CheckResult(valid=True)

    def _estimate_required_space(self,
                                  template_type: str,
                                  item_count: int,
                                  content: SlideContent) -> Dict[str, float]:
        """Estimate space required for content"""
        # Base estimates per template type
        space_estimates = {
            'funnel': {'item_height': 1.0, 'spacing': 0.1, 'base_width': 5.5},
            'pyramid': {'item_height': 1.0, 'spacing': 0.1, 'base_width': 5.5},
            'process_horizontal': {'item_height': 1.2, 'spacing': 0.8, 'item_width': 1.8},
            'process_vertical': {'item_height': 0.9, 'spacing': 0.5, 'base_width': 2.5},
            'list': {'item_height': 0.7, 'spacing': 0.2, 'base_width': 8.5},
            'cards': {'item_height': 2.0, 'spacing': 0.4, 'item_width': 2.8},
            'timeline': {'item_height': 1.2, 'spacing': 0.0, 'base_width': 10.0},
            'cycle': {'item_height': 1.0, 'spacing': 0.0, 'base_width': 5.0},
            'stats': {'item_height': 1.8, 'spacing': 0.5, 'item_width': 2.8},
            'comparison': {'item_height': 0.8, 'spacing': 0.3, 'base_width': 10.5},
            'hierarchy': {'item_height': 0.7, 'spacing': 1.0, 'base_width': 10.0},
            'venn': {'item_height': 3.5, 'spacing': 0.0, 'base_width': 7.0},
            'matrix_2x2': {'item_height': 2.5, 'spacing': 0.1, 'base_width': 9.0},
            'matrix_grid': {'item_height': 1.0, 'spacing': 0.1, 'base_width': 10.0},
            'chart': {'item_height': 4.0, 'spacing': 0.4, 'item_width': 0.8},
            'content': {'item_height': 0.6, 'spacing': 0.2, 'base_width': 11.0},
            'media': {'item_height': 5.0, 'spacing': 0.2, 'base_width': 10.0},
            'generic': {'item_height': 0.8, 'spacing': 0.3, 'base_width': 9.0},
        }

        estimate = space_estimates.get(template_type, space_estimates['generic'])

        # Calculate based on orientation
        if template_type in ('process_horizontal', 'stats', 'cards', 'chart'):
            # Horizontal layouts
            total_width = item_count * estimate.get('item_width', 2.0) + (item_count - 1) * estimate['spacing']
            total_height = estimate['item_height']
        elif template_type in ('cycle', 'venn'):
            # Radial/special layouts
            total_width = estimate['base_width']
            total_height = estimate['item_height']
        elif template_type == 'hierarchy':
            # Multi-level layout
            num_levels = min(3, 1 + (item_count - 1) // 2)
            total_height = num_levels * estimate['item_height'] + (num_levels - 1) * estimate['spacing']
            total_width = estimate['base_width']
        else:
            # Vertical layouts
            total_height = item_count * estimate['item_height'] + (item_count - 1) * estimate['spacing']
            total_width = estimate['base_width']

        return {
            'width': total_width,
            'height': total_height
        }

    def _estimate_max_items(self, template_type: str, available_height: float) -> int:
        """Estimate maximum items that can fit in available height"""
        space_estimates = {
            'funnel': {'item_height': 1.0, 'spacing': 0.1},
            'pyramid': {'item_height': 1.0, 'spacing': 0.1},
            'process_vertical': {'item_height': 0.9, 'spacing': 0.5},
            'list': {'item_height': 0.7, 'spacing': 0.2},
            'comparison': {'item_height': 0.8, 'spacing': 0.3},
            'generic': {'item_height': 0.8, 'spacing': 0.3},
        }

        estimate = space_estimates.get(template_type, space_estimates['generic'])
        item_total = estimate['item_height'] + estimate['spacing']

        if item_total > 0:
            return max(1, int(available_height / item_total))
        return 6  # Default

    def _suggest_adjustments(self,
                             template_type: str,
                             content: SlideContent,
                             checks: List[CheckResult]) -> SlideContent:
        """Suggest adjusted content based on validation failures"""
        adjusted = SlideContent(
            title=content.title or "",
            subtitle=content.subtitle or "",
            items=list(content.items) if content.items else [],
            item_descriptions=list(content.item_descriptions) if content.item_descriptions else [],
            template_type=template_type
        )

        limits = TEMPLATE_LIMITS.get(template_type, TEMPLATE_LIMITS['generic'])

        # Apply adjustments based on check results
        for check in checks:
            if not check.valid:
                if 'item_count' in check.details:
                    # Too many items - truncate
                    if len(adjusted.items) > limits['max_items']:
                        adjusted.items = adjusted.items[:limits['max_items']]
                        if adjusted.item_descriptions:
                            adjusted.item_descriptions = adjusted.item_descriptions[:limits['max_items']]

                if 'long_items' in check.details:
                    # Truncate long items
                    max_chars = check.details.get('max_item_chars', 50)
                    adjusted.items = [
                        item[:max_chars-3] + '...' if len(item) > max_chars else item
                        for item in adjusted.items
                    ]

                if 'long_descriptions' in check.details:
                    # Truncate long descriptions
                    max_chars = check.details.get('max_desc_chars', 80)
                    adjusted.item_descriptions = [
                        desc[:max_chars-3] + '...' if len(desc) > max_chars else desc
                        for desc in adjusted.item_descriptions
                    ]

                if 'title_length' in check.details:
                    # Truncate title
                    max_chars = check.details.get('max_chars', 60)
                    if len(adjusted.title) > max_chars:
                        adjusted.title = adjusted.title[:max_chars-3] + '...'

        return adjusted


def validate_slide_content(template_type: str,
                           items: List[str],
                           title: str = "",
                           subtitle: str = "",
                           descriptions: List[str] = None,
                           text_zones: List[Dict] = None) -> ValidationResult:
    """
    Convenience function to validate slide content before generation.

    Args:
        template_type: Type of template
        items: List of item labels
        title: Slide title
        subtitle: Slide subtitle
        descriptions: Item descriptions
        text_zones: Text zones from template

    Returns:
        ValidationResult with status and suggestions
    """
    content = SlideContent(
        title=title,
        subtitle=subtitle,
        items=items,
        item_descriptions=descriptions or [],
        template_type=template_type
    )

    validator = PreValidator()
    return validator.validate(template_type, content, text_zones)


def get_recommended_item_count(template_type: str,
                                text_zones: List[Dict] = None) -> Dict[str, int]:
    """
    Get recommended item count for a template type.

    Args:
        template_type: Type of template
        text_zones: Text zones that reduce available space

    Returns:
        Dictionary with min, max, and optimal item counts
    """
    limits = TEMPLATE_LIMITS.get(template_type, TEMPLATE_LIMITS['generic'])

    result = {
        'min': limits['min_items'],
        'max': limits['max_items'],
        'optimal': (limits['min_items'] + limits['max_items']) // 2
    }

    # Adjust for text zones if provided
    if text_zones:
        layout = create_layout_manager_for_template(text_zones)
        avail_x, avail_y, avail_w, avail_h = layout.get_available_content_area()

        # Reduce max based on available space
        validator = PreValidator()
        adjusted_max = validator._estimate_max_items(template_type, avail_h)

        if adjusted_max < result['max']:
            result['max'] = adjusted_max
            result['optimal'] = min(result['optimal'], adjusted_max)

    return result
