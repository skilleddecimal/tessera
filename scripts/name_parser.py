#!/usr/bin/env python3
"""
Name Parser for Template Annotation Naming Convention

Parses shape names following the annotation spec:
  [Item N] [ElementType] [SubType?] [Modifier?]

Examples:
  - "Stage 1 Shape" → {item_keyword: "Stage", item_index: 1, element_type: "Shape"}
  - "Stage 2 Label Icon" → {item_keyword: "Stage", item_index: 2, element_type: "Label", sub_type: "Icon"}
  - "Stage 3 Decorative Connector" → {item_keyword: "Stage", item_index: 3, modifier: "Decorative", element_type: "Connector"}
  - "Title" → {element_type: "Title", category: "content", is_repeating: False}
"""

import re
from typing import Dict, Optional, Any

# Item keywords that indicate repeating elements
ITEM_KEYWORDS = {
    'Stage', 'Step', 'Phase', 'Level', 'Item', 'Event', 'Point',
    'Card', 'Column', 'Row', 'Node', 'Slice', 'Bar', 'Metric',
    'Option', 'Tab', 'Tier', 'Category', 'Quadrant', 'Section'
}

# Element types
ELEMENT_TYPES = {
    'Shape', 'Label', 'Value', 'Icon', 'Callout', 'Container',
    'Connector', 'Decorative', 'Body', 'Card', 'Panel', 'Row',
    'Column', 'Cell', 'Bracket', 'Divider', 'Frame', 'Photo',
    'Screenshot', 'Logo', 'Avatar', 'Thumbnail',
    'Description', 'Date',
}

# Sub-types
SUB_TYPES = {
    'Text', 'Title', 'Description', 'Icon', 'Primary', 'Secondary',
    'Top', 'Bottom', 'In', 'Out', 'Shape', 'Pointer', 'Glow',
    'Shadow', 'Highlight', 'Border', 'Pattern', 'Line', 'Dot', 'Accent'
}

# Modifiers
MODIFIERS = {
    'Decorative', 'Primary', 'Secondary', 'Featured', 'Active',
    'Inactive', 'Hover', 'Selected', 'Expanded', 'Collapsed',
    'Optional', 'Required', 'Placeholder', 'Template', 'Alt',
    'Mobile', 'Desktop'
}

# Standalone content elements
STANDALONE_ELEMENTS = {
    'Title', 'Subtitle', 'Header', 'Footer', 'Caption', 'Quote',
    'Author', 'Source', 'Note', 'Legend', 'Badge', 'Ribbon', 'Tag'
}

# Category classification
def classify_category(element_type: Optional[str], modifier: Optional[str]) -> str:
    """Classify element into category based on type and modifier."""
    if modifier == 'Decorative':
        return 'decorative'
    if element_type in {'Shape', 'Body', 'Container', 'Card', 'Panel', 'Frame',
                        'Group', 'Connector', 'Bracket', 'Divider'}:
        return 'structural'
    if element_type in {'Icon', 'Avatar', 'Thumbnail', 'Photo', 'Screenshot',
                        'Logo', 'Image'}:
        return 'visual'
    if element_type in {'Label', 'Value', 'Title', 'Description', 'Date', 'Text'}:
        return 'content'
    if element_type in {'Decorative', 'Background'}:
        return 'decorative'
    if element_type == 'Callout':
        return 'contextual'
    return 'other'


# Main pattern for repeating elements: [Item N] [ElementType] [SubType?] [Modifier?]
REPEATING_PATTERN = re.compile(
    r'^(?P<item>' + '|'.join(ITEM_KEYWORDS) + r')\s+'
    r'(?P<index>\d+)\s+'
    r'(?P<rest>.*)$',
    re.IGNORECASE
)

# Pattern for the rest: [ElementType] [SubType?] [Modifier?]
REST_PATTERN = re.compile(
    r'^(?P<element_type>\w+)?'
    r'(?:\s+(?P<sub_type>\w+))?'
    r'(?:\s+(?P<modifier>\w+))?$',
    re.IGNORECASE
)


def parse_shape_name(name: str) -> Dict[str, Any]:
    """
    Parse a shape name following the annotation naming convention.

    Args:
        name: The shape name from PowerPoint

    Returns:
        Dictionary with parsed fields:
        - item_keyword: Stage, Step, Card, etc. (if repeating)
        - item_index: 1, 2, 3, etc. (if repeating)
        - element_type: Shape, Label, Value, Icon, etc.
        - sub_type: Text, Title, Description, etc.
        - modifier: Decorative, Primary, Featured, etc.
        - full_name: Original name
        - is_repeating: True if part of Stage N pattern
        - category: content, visual, structural, decorative, contextual
    """
    result = {
        'full_name': name,
        'item_keyword': None,
        'item_index': None,
        'element_type': None,
        'sub_type': None,
        'modifier': None,
        'is_repeating': False,
        'category': 'other',
        'zone_type': None,
        'content_type': None
    }

    if not name or not name.strip():
        return result

    name = name.strip()

    # Try repeating pattern first: "Stage 1 Shape", "Step 2 Label Text"
    match = REPEATING_PATTERN.match(name)
    if match:
        result['item_keyword'] = match.group('item').capitalize()
        result['item_index'] = int(match.group('index'))
        result['is_repeating'] = True

        rest = match.group('rest').strip()
        if rest:
            # Parse the rest of the name
            rest_parts = rest.split()

            # First part is usually element_type
            if rest_parts:
                first = rest_parts[0]
                # Check if it's a known element type
                if first.capitalize() in ELEMENT_TYPES:
                    result['element_type'] = first.capitalize()
                    rest_parts = rest_parts[1:]
                elif first.capitalize() in MODIFIERS:
                    result['modifier'] = first.capitalize()
                    rest_parts = rest_parts[1:]

            # Second part could be sub_type or modifier
            if rest_parts:
                second = rest_parts[0]
                if second.capitalize() in SUB_TYPES:
                    result['sub_type'] = second.capitalize()
                    rest_parts = rest_parts[1:]
                elif second.capitalize() in ELEMENT_TYPES:
                    # "Stage 1 Decorative Connector" - Decorative is modifier, Connector is type
                    if result['modifier'] and not result['element_type']:
                        result['element_type'] = second.capitalize()
                        rest_parts = rest_parts[1:]
                elif second.capitalize() in MODIFIERS:
                    result['modifier'] = second.capitalize()
                    rest_parts = rest_parts[1:]

            # Third part is usually modifier
            if rest_parts:
                third = rest_parts[0]
                if third.capitalize() in MODIFIERS and not result['modifier']:
                    result['modifier'] = third.capitalize()

        # Determine category
        result['category'] = classify_category(result['element_type'], result['modifier'])

        # Determine zone_type and content_type for content elements
        if result['element_type'] == 'Label':
            result['zone_type'] = 'label'
            result['content_type'] = 'text'
        elif result['element_type'] == 'Value':
            result['zone_type'] = 'value'
            result['content_type'] = 'number'
        elif result['element_type'] == 'Description':
            result['zone_type'] = 'description'
            result['content_type'] = 'text'
        elif result['element_type'] == 'Date':
            result['zone_type'] = 'date'
            result['content_type'] = 'date'
        elif result['element_type'] == 'Title':
            result['zone_type'] = 'label'  # stage-level title = label
            result['content_type'] = 'text'
        elif result['element_type'] == 'Callout':
            if result['sub_type'] == 'Title':
                result['zone_type'] = 'callout_title'
                result['content_type'] = 'text'
            elif result['sub_type'] == 'Description':
                result['zone_type'] = 'callout_description'
                result['content_type'] = 'text'
            else:
                result['zone_type'] = 'callout'
                result['content_type'] = 'text'

        return result

    # Check for standalone elements: "Title", "Subtitle", "Legend", etc.
    if name in STANDALONE_ELEMENTS or name.split()[0] in STANDALONE_ELEMENTS:
        result['element_type'] = name.split()[0]
        result['category'] = 'content'
        result['is_repeating'] = False
        result['zone_type'] = name.lower().replace(' ', '_')
        result['content_type'] = 'text'
        return result

    # Check for Legend Item N pattern
    legend_match = re.match(r'^Legend\s+Item\s+(\d+)\s+(.*)$', name, re.IGNORECASE)
    if legend_match:
        result['item_keyword'] = 'Legend Item'
        result['item_index'] = int(legend_match.group(1))
        result['element_type'] = legend_match.group(2).strip().capitalize()
        result['is_repeating'] = True
        result['category'] = 'contextual'
        return result

    # Check for Badge/Ribbon/Tag patterns
    badge_match = re.match(r'^(Badge|Ribbon|Tag)\s+(.*)$', name, re.IGNORECASE)
    if badge_match:
        result['element_type'] = badge_match.group(1).capitalize()
        result['sub_type'] = badge_match.group(2).strip()
        result['category'] = 'contextual'
        result['is_repeating'] = False
        return result

    # Unknown pattern - just store the full name
    result['element_type'] = name
    return result


def get_stage_number(parsed: Dict[str, Any]) -> Optional[int]:
    """Extract stage number from parsed name if it's a repeating element."""
    if parsed.get('is_repeating') and parsed.get('item_index'):
        return parsed['item_index']
    return None


def is_stage_element(parsed: Dict[str, Any]) -> bool:
    """Check if this is a stage-related element (any item keyword with index)."""
    return parsed.get('is_repeating', False) and parsed.get('item_index') is not None


def is_content_element(parsed: Dict[str, Any]) -> bool:
    """Check if this element should have user content applied."""
    return parsed.get('category') == 'content' or parsed.get('zone_type') is not None


def is_decorative(parsed: Dict[str, Any]) -> bool:
    """Check if this is a decorative element (should not be modified)."""
    return parsed.get('modifier') == 'Decorative' or parsed.get('category') == 'decorative'


def is_structural(parsed: Dict[str, Any]) -> bool:
    """Check if this is a structural element (cloned when scaling)."""
    return parsed.get('category') == 'structural'


# Test function
def test_parser():
    """Run tests on the parser."""
    test_cases = [
        ("Stage 1 Shape", {'item_keyword': 'Stage', 'item_index': 1, 'element_type': 'Shape', 'is_repeating': True}),
        ("Stage 2 Label Icon", {'item_keyword': 'Stage', 'item_index': 2, 'element_type': 'Label', 'sub_type': 'Icon', 'is_repeating': True}),
        ("Stage 3 Decorative Connector", {'item_keyword': 'Stage', 'item_index': 3, 'modifier': 'Decorative', 'element_type': 'Connector', 'is_repeating': True}),
        ("Stage 1 Callout Text", {'item_keyword': 'Stage', 'item_index': 1, 'element_type': 'Callout', 'sub_type': 'Text', 'is_repeating': True}),
        ("Stage 1 Callout Title", {'item_keyword': 'Stage', 'item_index': 1, 'element_type': 'Callout', 'sub_type': 'Title', 'is_repeating': True}),
        ("Title", {'element_type': 'Title', 'is_repeating': False, 'category': 'content'}),
        ("Legend Item 1 Color", {'item_keyword': 'Legend Item', 'item_index': 1, 'element_type': 'Color', 'is_repeating': True}),
        ("Badge Featured", {'element_type': 'Badge', 'sub_type': 'Featured', 'is_repeating': False}),
    ]

    passed = 0
    failed = 0

    for name, expected in test_cases:
        result = parse_shape_name(name)
        match = True
        for key, value in expected.items():
            if result.get(key) != value:
                print(f"FAIL: '{name}'")
                print(f"  Expected {key}={value}, got {result.get(key)}")
                match = False

        if match:
            print(f"PASS: '{name}' -> {result}")
            passed += 1
        else:
            failed += 1

    print(f"\n{passed} passed, {failed} failed")
    return failed == 0


if __name__ == "__main__":
    test_parser()
