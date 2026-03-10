#!/usr/bin/env python3
"""
Learn Template V2 - Full XML Storage

Extracts everything from an annotated PPTX and stores it in the database
so generation can happen without the source file.
"""

import argparse
import re
import sys
import uuid
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import (
    get_db, TemplateDB, Template, ShapeElement, ElementRelationship
)


# =============================================================================
# Constants
# =============================================================================

EMU_PER_INCH = 914400

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}

# Element categories based on naming spec
ELEMENT_CATEGORIES = {
    'content': ['Title', 'Subtitle', 'Header', 'Footer', 'Caption', 'Quote',
                'Label', 'Value', 'Description', 'Metric', 'Date', 'Status'],
    'visual': ['Icon', 'Avatar', 'Thumbnail', 'Arrow', 'Symbol'],
    'structural': ['Shape', 'Body', 'Container', 'Card', 'Panel', 'Row',
                   'Column', 'Cell', 'Connector'],
    'decorative': ['Decorative', 'Border', 'Divider', 'Background']
}

# Zone types from naming spec
ZONE_TYPES = {
    'title': 'title',
    'subtitle': 'subtitle',
    'header': 'header',
    'footer': 'footer',
    'label': 'label',
    'value': 'value',
    'description': 'description',
    'metric': 'metric',
    'shape': 'shape',
    'icon': 'icon',
    'connector': 'connector',
    'callout': 'callout',
}


# =============================================================================
# Extraction Helpers
# =============================================================================

def extract_semantic_pattern(name: str) -> str:
    """Convert 'Stage 1 Shape' to 'Stage {N} Shape'."""
    return re.sub(r'Stage \d+', 'Stage {N}', name)


def extract_stage_index(name: str) -> Optional[int]:
    """Extract stage number from name like 'Stage 1 Shape'."""
    match = re.search(r'Stage (\d+)', name)
    if match:
        return int(match.group(1))
    return None


def classify_element_category(name: str) -> str:
    """Classify element into category based on name."""
    name_lower = name.lower()

    for category, keywords in ELEMENT_CATEGORIES.items():
        for keyword in keywords:
            if keyword.lower() in name_lower:
                return category

    return 'content'  # Default


def extract_zone_type(name: str) -> str:
    """Extract zone type from element name."""
    name_lower = name.lower()

    for keyword, zone in ZONE_TYPES.items():
        if keyword in name_lower:
            return zone

    return ''


def is_repeatable(name: str) -> bool:
    """Check if element should be cloned for each stage."""
    return 'Stage' in name


def extract_fill_info(element) -> Tuple[str, List[str], float]:
    """Extract fill type and colors from shape XML."""
    fill_type = 'none'
    colors = []
    angle = 0

    # Check for solid fill
    solid_fills = element.findall('.//a:solidFill', NS)
    for sf in solid_fills:
        srgb = sf.find('a:srgbClr', NS)
        if srgb is not None:
            color = srgb.get('val', '')
            if color and color not in ['000000', 'FFFFFF']:
                fill_type = 'solid'
                colors.append(color)

    # Check for gradient fill
    grad_fills = element.findall('.//a:gradFill', NS)
    for gf in grad_fills:
        fill_type = 'gradient'
        # Get angle
        lin = gf.find('a:lin', NS)
        if lin is not None:
            angle = int(lin.get('ang', 0)) / 60000  # Convert from 1/60000 degrees

        # Get gradient stops
        for gs in gf.findall('.//a:gs', NS):
            srgb = gs.find('a:srgbClr', NS)
            if srgb is not None:
                color = srgb.get('val', '')
                if color and color not in ['000000', 'FFFFFF']:
                    colors.append(color)

    return fill_type, list(dict.fromkeys(colors)), angle


def extract_text_info(shape) -> Tuple[bool, str, str, str]:
    """Extract text properties from shape."""
    has_text = False
    placeholder_text = ''
    text_anchor = 'center'
    text_valign = 'middle'

    if hasattr(shape, 'text_frame'):
        tf = shape.text_frame
        if tf.text.strip():
            has_text = True
            placeholder_text = tf.text.strip()

        # Get alignment from XML
        body_pr = shape._element.find('.//a:bodyPr', NS)
        if body_pr is not None:
            anchor = body_pr.get('anchor', 'ctr')
            text_valign = {'t': 'top', 'ctr': 'middle', 'b': 'bottom'}.get(anchor, 'middle')

    return has_text, placeholder_text, text_anchor, text_valign


def get_shape_type_str(shape) -> str:
    """Get shape type as string."""
    if hasattr(shape, 'shapes'):
        return 'group'
    shape_type = shape.shape_type
    if shape_type == MSO_SHAPE_TYPE.FREEFORM:
        return 'freeform'
    elif shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
        return 'auto_shape'
    elif shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
        return 'text_box'
    elif shape_type == MSO_SHAPE_TYPE.LINE:
        return 'line'
    else:
        return str(shape_type).replace('MSO_SHAPE_TYPE.', '').lower()


# =============================================================================
# Main Learning Functions
# =============================================================================

def learn_shape(
    shape,
    template_id: str,
    slide_width: int,
    slide_height: int,
    z_order: int,
    parent_id: str = None
) -> ShapeElement:
    """Extract all information from a shape and create ShapeElement."""

    # Get XML blob
    xml_blob = etree.tostring(shape._element, encoding='unicode')

    # Semantic info from name
    semantic_name = shape.name
    semantic_pattern = extract_semantic_pattern(semantic_name)
    element_category = classify_element_category(semantic_name)
    zone_type = extract_zone_type(semantic_name)
    stage_index = extract_stage_index(semantic_name)
    repeatable = is_repeatable(semantic_name)

    # Geometry
    x = shape.left
    y = shape.top
    width = shape.width
    height = shape.height
    rotation = 0  # TODO: extract if needed

    # Relative ratios
    x_ratio = x / slide_width
    y_ratio = y / slide_height
    width_ratio = width / slide_width
    height_ratio = height / slide_height

    # Fill info
    fill_type, fill_colors, fill_angle = extract_fill_info(shape._element)

    # Text info
    has_text, placeholder_text, text_anchor, text_valign = extract_text_info(shape)

    # Shape type
    shape_type = get_shape_type_str(shape)

    # Path data for freeforms (TODO: implement SVG path extraction)
    path_data = ''

    return ShapeElement(
        id=str(uuid.uuid4()),
        template_id=template_id,
        semantic_name=semantic_name,
        semantic_pattern=semantic_pattern,
        element_category=element_category,
        zone_type=zone_type,
        is_repeatable=repeatable,
        stage_index=stage_index,
        repeat_axis='vertical',
        x=x,
        y=y,
        width=width,
        height=height,
        rotation=rotation,
        x_ratio=x_ratio,
        y_ratio=y_ratio,
        width_ratio=width_ratio,
        height_ratio=height_ratio,
        progression_x_delta=0,
        progression_y_delta=0,
        progression_width_scale=1.0,
        progression_height_scale=1.0,
        fill_type=fill_type,
        fill_colors=fill_colors,
        fill_angle=fill_angle,
        stroke_color='',
        stroke_width=0,
        opacity=1.0,
        shape_type=shape_type,
        xml_blob=xml_blob,
        path_data=path_data,
        has_text=has_text,
        placeholder_text=placeholder_text,
        text_anchor=text_anchor,
        text_valign=text_valign,
        font_name='',
        font_size=0,
        font_color='',
        parent_id=parent_id,
        z_order=z_order,
        created_at=datetime.now().isoformat()
    )


def calculate_stage_progression(elements: List[ShapeElement]) -> Dict[str, Dict]:
    """Calculate progression deltas between stages."""

    # Group elements by semantic pattern
    patterns = {}
    for elem in elements:
        if elem.is_repeatable and elem.stage_index is not None:
            pattern = elem.semantic_pattern
            if pattern not in patterns:
                patterns[pattern] = []
            patterns[pattern].append(elem)

    # Calculate deltas for each pattern
    progressions = {}
    for pattern, elems in patterns.items():
        # Sort by stage index
        elems.sort(key=lambda e: e.stage_index)

        if len(elems) >= 2:
            # Calculate average delta between consecutive stages
            x_deltas = []
            y_deltas = []
            width_scales = []
            height_scales = []

            for i in range(1, len(elems)):
                prev = elems[i-1]
                curr = elems[i]

                x_deltas.append(curr.x - prev.x)
                y_deltas.append(curr.y - prev.y)

                if prev.width > 0:
                    width_scales.append(curr.width / prev.width)
                if prev.height > 0:
                    height_scales.append(curr.height / prev.height)

            progressions[pattern] = {
                'x_delta': sum(x_deltas) / len(x_deltas) if x_deltas else 0,
                'y_delta': sum(y_deltas) / len(y_deltas) if y_deltas else 0,
                'width_scale': sum(width_scales) / len(width_scales) if width_scales else 1.0,
                'height_scale': sum(height_scales) / len(height_scales) if height_scales else 1.0,
            }

    return progressions


def extract_template_colors(elements: List[ShapeElement]) -> Tuple[List[str], List[str]]:
    """Extract color palette from elements."""
    primary_colors = []
    accent_colors = []

    # Get colors from stage shapes (primary)
    stage_shapes = [e for e in elements if 'Shape' in e.semantic_name and e.stage_index]
    stage_shapes.sort(key=lambda e: e.stage_index or 0)

    for elem in stage_shapes:
        if elem.fill_colors:
            primary_colors.append(elem.fill_colors[0])

    # Get accent colors from other elements
    for elem in elements:
        if 'Shape' not in elem.semantic_name:
            for color in elem.fill_colors:
                if color not in primary_colors and color not in accent_colors:
                    accent_colors.append(color)

    return list(dict.fromkeys(primary_colors)), list(dict.fromkeys(accent_colors))[:5]


def learn_template(
    pptx_path: str,
    name: str,
    template_type: str = 'funnel',
    tags: List[str] = None,
    use_cases: List[str] = None,
    industry: List[str] = None,
    description: str = ''
) -> Template:
    """Learn a template from an annotated PPTX file."""

    db = get_db()
    pptx_path = Path(pptx_path)

    print(f"Learning template from: {pptx_path}")
    print(f"  Name: {name}")
    print(f"  Type: {template_type}")

    # Load presentation
    prs = Presentation(str(pptx_path))
    slide = prs.slides[0]

    # Create template ID
    template_id = str(uuid.uuid4())

    # Extract all shapes
    elements = []
    for z_order, shape in enumerate(slide.shapes):
        # Process main shape
        elem = learn_shape(
            shape, template_id,
            prs.slide_width, prs.slide_height,
            z_order
        )
        elements.append(elem)

        # Process children if group
        if hasattr(shape, 'shapes'):
            for child_z, child in enumerate(shape.shapes):
                child_elem = learn_shape(
                    child, template_id,
                    prs.slide_width, prs.slide_height,
                    z_order * 100 + child_z,
                    parent_id=elem.id
                )
                elements.append(child_elem)

    print(f"  Extracted {len(elements)} elements")

    # Calculate stage progression
    progressions = calculate_stage_progression(elements)

    # Apply progressions to elements
    for elem in elements:
        if elem.semantic_pattern in progressions:
            prog = progressions[elem.semantic_pattern]
            elem.progression_x_delta = prog['x_delta']
            elem.progression_y_delta = prog['y_delta']
            elem.progression_width_scale = prog['width_scale']
            elem.progression_height_scale = prog['height_scale']

    # Extract colors
    primary_colors, accent_colors = extract_template_colors(elements)

    # Count stages
    stage_indices = [e.stage_index for e in elements if e.stage_index is not None]
    stage_count = max(stage_indices) if stage_indices else 1

    print(f"  Stage count: {stage_count}")
    print(f"  Primary colors: {primary_colors}")
    print(f"  Progressions calculated for: {list(progressions.keys())}")

    # Create template
    template = Template(
        id=template_id,
        name=name,
        template_type=template_type,
        tags=tags or [template_type],
        use_cases=use_cases or [],
        industry=industry or [],
        description=description,
        slide_width=prs.slide_width,
        slide_height=prs.slide_height,
        stage_count=stage_count,
        min_stages=2,
        max_stages=10,
        orientation='vertical',
        color_palette=primary_colors,
        accent_colors=accent_colors,
        title_font='Arial',
        title_size=44,
        body_font='Arial',
        body_size=14,
        confidence_score=1.0,
        created_at=datetime.now().isoformat(),
        updated_at=datetime.now().isoformat()
    )

    # Save to database
    db.save_template(template)

    for elem in elements:
        db.save_element(elem)

    print(f"\nTemplate saved with ID: {template_id}")
    print(f"Database: {db.db_path}")

    return template


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Learn a template from an annotated PPTX file"
    )
    parser.add_argument('pptx', help='Path to annotated PPTX file')
    parser.add_argument('--name', required=True, help='Template name')
    parser.add_argument('--type', default='funnel', help='Template type')
    parser.add_argument('--tags', help='Comma-separated tags')
    parser.add_argument('--use-cases', help='Comma-separated use cases')
    parser.add_argument('--industry', help='Comma-separated industries')
    parser.add_argument('--description', default='', help='Template description')

    args = parser.parse_args()

    tags = args.tags.split(',') if args.tags else None
    use_cases = args.use_cases.split(',') if args.use_cases else None
    industry = args.industry.split(',') if args.industry else None

    template = learn_template(
        args.pptx,
        name=args.name,
        template_type=args.type,
        tags=tags,
        use_cases=use_cases,
        industry=industry,
        description=args.description
    )

    print(f"\nDone! Template ID: {template.id}")


if __name__ == "__main__":
    main()
