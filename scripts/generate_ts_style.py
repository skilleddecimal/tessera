"""
Generate TypeScript-compatible style JSON from learned templates.

This script:
1. Reads learned templates from the database
2. Extracts shapes with applicability info
3. Generates JSON config files for TypeScript composer consumption

Usage:
    python generate_ts_style.py [template_type]
    python generate_ts_style.py funnel
    python generate_ts_style.py --all

Output:
    src/composer/templates/learned/{template_type}-styles.json
"""

import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime
import argparse


# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
DB_PATH = PROJECT_ROOT / "data" / "shapes.db"
OUTPUT_DIR = PROJECT_ROOT / "src" / "composer" / "templates" / "learned"


def get_db_connection() -> sqlite3.Connection:
    """Get database connection."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def get_shapes_for_template(conn: sqlite3.Connection, template_type: str) -> List[Dict[str, Any]]:
    """
    Get shapes that are compatible with a template type.

    Shapes are filtered by:
    - Tier 2 (template-specific) shapes for this template
    - Tier 3 (unique) shapes from this template's source
    """
    cursor = conn.cursor()

    # Get all shapes with applicability info
    cursor.execute("""
        SELECT id, name, type, svg_path, points_json,
               builder_config_json, category, aspect_ratio
        FROM shapes
        WHERE builder_config_json IS NOT NULL
    """)

    compatible_shapes = []

    for row in cursor.fetchall():
        try:
            config = json.loads(row['builder_config_json'])
            applicability = config.get('applicability', {})

            # Skip if no applicability defined
            if not applicability:
                continue

            tier = applicability.get('tier', 1)
            allowed = applicability.get('allowed_templates', [])
            preferred = applicability.get('preferred_templates', [])
            disallowed = applicability.get('disallowed_templates', [])
            source_template = applicability.get('source_template', '')

            # Check if compatible with this template type
            is_compatible = False
            compatibility_score = 0.3  # Default neutral

            # Check disallowed first
            if template_type in disallowed:
                continue

            # Tier 3: Only matches if source template matches
            if tier == 3:
                if source_template == template_type:
                    is_compatible = True
                    compatibility_score = 1.0
                # Skip tier 3 shapes from other templates
                else:
                    continue

            # Tier 2: Template-specific
            elif tier == 2:
                if template_type in preferred:
                    is_compatible = True
                    compatibility_score = 1.0
                elif template_type in allowed or len(allowed) == 0:
                    is_compatible = True
                    compatibility_score = 0.8

            # Tier 1: Universal (always compatible, lower priority)
            elif tier == 1:
                is_compatible = True
                compatibility_score = 0.5

            if is_compatible:
                # Parse points if available
                points = None
                if row['points_json']:
                    try:
                        points = json.loads(row['points_json'])
                    except json.JSONDecodeError:
                        pass

                shape_data = {
                    'id': row['id'],
                    'name': row['name'],
                    'type': row['type'],
                    'svgPath': row['svg_path'],
                    'points': points,
                    'autoShapeType': config.get('auto_shape_type'),
                    'aspectRatio': row['aspect_ratio'],
                    'applicability': {
                        'tier': tier,
                        'tierName': get_tier_name(tier),
                        'allowedTemplates': allowed,
                        'disallowedTemplates': disallowed,
                        'preferredTemplates': preferred,
                        'orientation': applicability.get('orientation', 'any'),
                        'minCount': applicability.get('min_count', 1),
                        'maxCount': applicability.get('max_count', 10),
                        'sourceTemplate': source_template,
                        'userClassified': applicability.get('user_classified', False),
                        'autoConfidence': applicability.get('auto_confidence', 0.5),
                        'dataTypes': applicability.get('data_types', []),
                    },
                    'compatibilityScore': compatibility_score,
                }

                # Add styling info if available
                if config.get('fill_color'):
                    shape_data['fillColor'] = config['fill_color']
                if config.get('stroke_color'):
                    shape_data['strokeColor'] = config['stroke_color']
                if config.get('stroke_width'):
                    shape_data['strokeWidth'] = config['stroke_width']
                if config.get('gradient_stops'):
                    shape_data['gradientStops'] = config['gradient_stops']

                compatible_shapes.append(shape_data)

        except json.JSONDecodeError:
            continue

    # Sort by tier (3 > 2 > 1) and then by compatibility score
    compatible_shapes.sort(
        key=lambda s: (-s['applicability']['tier'], -s['compatibilityScore'])
    )

    return compatible_shapes


def get_tier_name(tier: int) -> str:
    """Get human-readable tier name."""
    return {1: 'Universal', 2: 'Template-Specific', 3: 'Unique'}.get(tier, 'Unknown')


def get_template_configs(conn: sqlite3.Connection, template_type: str) -> List[Dict[str, Any]]:
    """Get template configs for a template type from unified template_styles table."""
    cursor = conn.cursor()

    # Query from unified template_styles table
    cursor.execute("""
        SELECT id, style_name, config_json, design_language_json,
               source_pptx, source_slide, confidence_score,
               stage_count, orientation, is_builtin
        FROM template_styles
        WHERE template_type = ?
        ORDER BY confidence_score DESC
    """, (template_type,))

    configs = []
    for row in cursor.fetchall():
        try:
            config = json.loads(row['config_json'])

            # Add design language if available
            if row['design_language_json']:
                try:
                    config['design_language'] = json.loads(row['design_language_json'])
                except json.JSONDecodeError:
                    pass

            # Add metadata
            config['is_builtin'] = bool(row['is_builtin'])
            configs.append(config)
        except json.JSONDecodeError:
            continue

    return configs


def generate_default_layout(template_type: str) -> Dict[str, Any]:
    """Generate default layout rules for a template type."""
    defaults = {
        'funnel': {
            'stageCount': 5,
            'orientation': 'vertical',
            'stageSpacingX': 0,
            'stageSpacingY': 0.12,
            'widthProgression': 0.85,
            'heightProgression': 1.0,
            'startX': 1.0,
            'startY': 1.4,
            'alignment': 'center',
            'verticalAlignment': 'top',
            'colorPalette': [],
            'colorProgression': 'gradient',
            'labelPosition': 'inside',
            'labelOffsetX': 0,
            'labelOffsetY': 0,
            'textConstraints': {
                'maxCharsPerLine': 25,
                'maxLines': 2,
                'minFontSize': 8,
                'maxFontSize': 14,
            },
        },
        'pyramid': {
            'stageCount': 4,
            'orientation': 'vertical',
            'stageSpacingX': 0,
            'stageSpacingY': 0.12,
            'widthProgression': 1.2,  # Inverted - gets wider at top
            'heightProgression': 1.0,
            'startX': 1.0,
            'startY': 4.5,  # Start from bottom
            'alignment': 'center',
            'verticalAlignment': 'bottom',
            'colorPalette': [],
            'colorProgression': 'gradient',
            'labelPosition': 'inside',
            'labelOffsetX': 0,
            'labelOffsetY': 0,
            'textConstraints': {
                'maxCharsPerLine': 25,
                'maxLines': 2,
                'minFontSize': 8,
                'maxFontSize': 14,
            },
        },
        'process_horizontal': {
            'stageCount': 5,
            'orientation': 'horizontal',
            'stageSpacingX': 0.15,
            'stageSpacingY': 0,
            'widthProgression': 1.0,
            'heightProgression': 1.0,
            'startX': 0.5,
            'startY': 2.0,
            'alignment': 'left',
            'verticalAlignment': 'middle',
            'colorPalette': [],
            'colorProgression': 'gradient',
            'labelPosition': 'inside',
            'labelOffsetX': 0,
            'labelOffsetY': 0,
            'textConstraints': {
                'maxCharsPerLine': 15,
                'maxLines': 2,
                'minFontSize': 8,
                'maxFontSize': 12,
            },
        },
        'timeline': {
            'stageCount': 5,
            'orientation': 'horizontal',
            'stageSpacingX': 0.8,
            'stageSpacingY': 0,
            'widthProgression': 1.0,
            'heightProgression': 1.0,
            'startX': 1.0,
            'startY': 2.5,
            'alignment': 'center',
            'verticalAlignment': 'middle',
            'colorPalette': [],
            'colorProgression': 'alternating',
            'labelPosition': 'below',
            'labelOffsetX': 0,
            'labelOffsetY': 0.15,
            'textConstraints': {
                'maxCharsPerLine': 20,
                'maxLines': 3,
                'minFontSize': 8,
                'maxFontSize': 11,
            },
        },
        'cycle_diagram': {
            'stageCount': 4,
            'orientation': 'any',
            'stageSpacingX': 0,
            'stageSpacingY': 0,
            'widthProgression': 1.0,
            'heightProgression': 1.0,
            'startX': 5.0,
            'startY': 2.5,
            'alignment': 'center',
            'verticalAlignment': 'middle',
            'colorPalette': [],
            'colorProgression': 'gradient',
            'labelPosition': 'inside',
            'labelOffsetX': 0,
            'labelOffsetY': 0,
            'textConstraints': {
                'maxCharsPerLine': 15,
                'maxLines': 2,
                'minFontSize': 9,
                'maxFontSize': 12,
            },
        },
    }

    return defaults.get(template_type, defaults['funnel'])


def convert_to_ts_style(config: Dict[str, Any], shapes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Convert a learned template config to TypeScript-compatible format.

    Maps Python naming conventions to TypeScript:
    - snake_case -> camelCase
    - Ensures required fields exist
    """
    template_type = config.get('template_type', 'funnel')

    # Extract layout rules
    layout_config = config.get('layout', config.get('layout_rules', {}))
    default_layout = generate_default_layout(template_type)

    layout = {
        'stageCount': layout_config.get('stage_count', default_layout['stageCount']),
        'orientation': layout_config.get('orientation', default_layout['orientation']),
        'stageSpacingX': layout_config.get('stage_spacing_x', layout_config.get('spacing_x', default_layout['stageSpacingX'])),
        'stageSpacingY': layout_config.get('stage_spacing_y', layout_config.get('spacing_y', default_layout['stageSpacingY'])),
        'widthProgression': layout_config.get('width_progression', layout_config.get('narrowing_factor', default_layout['widthProgression'])),
        'heightProgression': layout_config.get('height_progression', default_layout['heightProgression']),
        'startX': layout_config.get('start_x', default_layout['startX']),
        'startY': layout_config.get('start_y', default_layout['startY']),
        'alignment': layout_config.get('alignment', default_layout['alignment']),
        'verticalAlignment': layout_config.get('vertical_alignment', default_layout['verticalAlignment']),
        'colorPalette': layout_config.get('color_palette', layout_config.get('colors', [])),
        'colorProgression': layout_config.get('color_progression', default_layout['colorProgression']),
        'labelPosition': layout_config.get('label_position', default_layout['labelPosition']),
        'labelOffsetX': layout_config.get('label_offset_x', default_layout['labelOffsetX']),
        'labelOffsetY': layout_config.get('label_offset_y', default_layout['labelOffsetY']),
        'textConstraints': {
            'maxCharsPerLine': layout_config.get('max_chars', default_layout['textConstraints']['maxCharsPerLine']),
            'maxLines': layout_config.get('max_lines', default_layout['textConstraints']['maxLines']),
            'minFontSize': layout_config.get('min_font_size', default_layout['textConstraints']['minFontSize']),
            'maxFontSize': layout_config.get('max_font_size', default_layout['textConstraints']['maxFontSize']),
        },
    }

    # Extract components
    raw_components = config.get('components', config.get('elements', []))
    components = []

    for comp in raw_components:
        ts_comp = convert_component(comp)
        if ts_comp:
            components.append(ts_comp)

    # Generate default components if none extracted
    if not components:
        components = generate_default_components(template_type, layout)

    # Build the style object
    ts_style = {
        'id': config.get('id', f"learned_{template_type}_{datetime.now().strftime('%Y%m%d%H%M%S')}"),
        'name': config.get('name', f"Learned {template_type.replace('_', ' ').title()}"),
        'templateType': template_type,
        'description': config.get('description', f"Learned {template_type} template"),
        'keywords': config.get('keywords', get_default_keywords(template_type)),
        'idealStages': {
            'min': config.get('min_stages', 3),
            'max': config.get('max_stages', 8),
        },
        'prefersPercentages': config.get('prefers_percentages', template_type in ['funnel', 'pyramid']),
        'layout': layout,
        'components': components,
        'sourceInfo': {
            'pptx': config.get('source_pptx', ''),
            'slide': config.get('source_slide', 0),
            'learnedAt': config.get('learned_at', datetime.now().isoformat()),
            'confidence': config.get('confidence', 0.5),
        },
    }

    # Add funnel-specific layout if applicable
    if template_type == 'funnel':
        ts_style['funnelLayout'] = {
            'direction': 'top_to_bottom' if layout['orientation'] == 'vertical' else 'left_to_right',
            'narrowingFactor': layout['widthProgression'],
            'gapBetweenStages': layout['stageSpacingY'] if layout['orientation'] == 'vertical' else layout['stageSpacingX'],
            'showPercentages': config.get('show_percentages', False),
            'showLabels': True,
            'labelInside': layout['labelPosition'] == 'inside',
        }

    # Add design language if available
    if config.get('design_language'):
        dl = config['design_language']
        ts_style['designLanguage'] = {
            'flowDirection': dl.get('flow_direction', 'top_to_bottom'),
            'emphasisPattern': dl.get('emphasis_pattern', 'first_largest'),
            'density': dl.get('density', 'moderate'),
            'tone': dl.get('tone', 'professional'),
            'colorMood': dl.get('color_mood', 'neutral'),
            'formality': dl.get('formality', 'formal'),
            'optimalItemCount': dl.get('optimal_item_count', 4),
            'maxItemCount': dl.get('max_item_count', 6),
            'communicationIntent': dl.get('communication_intent', ''),
            'audienceType': dl.get('audience_type', 'general'),
        }

    # Add builtin flag
    ts_style['isBuiltin'] = config.get('is_builtin', False)

    return ts_style


def convert_component(comp: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert a component from Python format to TypeScript format."""
    if not comp:
        return None

    # Map role names
    role_map = {
        'stage': 'stage_shape',
        'shape': 'stage_shape',
        'stage_shape': 'stage_shape',
        'label': 'stage_label',
        'stage_label': 'stage_label',
        'text': 'stage_label',
        'title': 'title',
        'subtitle': 'subtitle',
        'connector': 'connector',
        'arrow': 'connector',
        'icon': 'icon',
        'background': 'background',
        'bg': 'background',
    }

    raw_role = comp.get('role', comp.get('type', 'stage_shape'))
    role = role_map.get(raw_role.lower(), 'stage_shape')

    # Extract position data
    ts_comp = {
        'id': comp.get('id', f"comp_{id(comp)}"),
        'role': role,
        'stageIndex': comp.get('stage_index', comp.get('stageIndex', -1)),

        # Relative positions (normalized 0-1)
        'relativeX': comp.get('relative_x', comp.get('relativeX', 0)),
        'relativeY': comp.get('relative_y', comp.get('relativeY', 0)),
        'relativeW': comp.get('relative_w', comp.get('relativeW', 0)),
        'relativeH': comp.get('relative_h', comp.get('relativeH', 0)),

        # Absolute positions (inches)
        'absoluteX': comp.get('absolute_x', comp.get('absoluteX', comp.get('x', 0))),
        'absoluteY': comp.get('absolute_y', comp.get('absoluteY', comp.get('y', 0))),
        'absoluteW': comp.get('absolute_w', comp.get('absoluteW', comp.get('w', comp.get('width', 1)))),
        'absoluteH': comp.get('absolute_h', comp.get('absoluteH', comp.get('h', comp.get('height', 0.5)))),

        # Shape rendering
        'shapeType': comp.get('shape_type', comp.get('shapeType', 'auto_shape')),
    }

    # Optional shape properties
    if comp.get('auto_shape_type') or comp.get('autoShapeType'):
        ts_comp['autoShapeType'] = comp.get('auto_shape_type', comp.get('autoShapeType'))

    if comp.get('svg_path') or comp.get('svgPath'):
        ts_comp['svgPath'] = comp.get('svg_path', comp.get('svgPath'))

    if comp.get('points'):
        ts_comp['points'] = comp.get('points')

    # Styling
    if comp.get('fill_color') or comp.get('fillColor'):
        ts_comp['fillColor'] = (comp.get('fill_color', comp.get('fillColor', '')) or '').replace('#', '')

    if comp.get('gradient_stops') or comp.get('gradientStops'):
        ts_comp['gradientStops'] = comp.get('gradient_stops', comp.get('gradientStops'))

    if comp.get('stroke_color') or comp.get('strokeColor'):
        ts_comp['strokeColor'] = (comp.get('stroke_color', comp.get('strokeColor', '')) or '').replace('#', '')

    if comp.get('stroke_width') or comp.get('strokeWidth'):
        ts_comp['strokeWidth'] = comp.get('stroke_width', comp.get('strokeWidth'))

    if comp.get('opacity') is not None:
        ts_comp['opacity'] = comp.get('opacity')

    # Text properties
    if comp.get('text'):
        ts_comp['text'] = comp.get('text')

    if comp.get('font_size') or comp.get('fontSize'):
        ts_comp['fontSize'] = comp.get('font_size', comp.get('fontSize'))

    if comp.get('font_family') or comp.get('fontFamily'):
        ts_comp['fontFamily'] = comp.get('font_family', comp.get('fontFamily'))

    if comp.get('font_color') or comp.get('fontColor'):
        ts_comp['fontColor'] = (comp.get('font_color', comp.get('fontColor', '')) or '').replace('#', '')

    if comp.get('text_align') or comp.get('textAlign'):
        ts_comp['textAlign'] = comp.get('text_align', comp.get('textAlign'))

    if comp.get('text_valign') or comp.get('textValign'):
        ts_comp['textValign'] = comp.get('text_valign', comp.get('textValign'))

    if comp.get('bold') is not None:
        ts_comp['bold'] = comp.get('bold')

    if comp.get('italic') is not None:
        ts_comp['italic'] = comp.get('italic')

    return ts_comp


def generate_default_components(template_type: str, layout: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generate default components for a template type."""
    components = []
    stage_count = layout.get('stageCount', 5)

    # Title component
    components.append({
        'id': 'title_001',
        'role': 'title',
        'stageIndex': -1,
        'relativeX': 0.05,
        'relativeY': 0.06,
        'relativeW': 0.9,
        'relativeH': 0.08,
        'absoluteX': 0.5,
        'absoluteY': 0.35,
        'absoluteW': 9.0,
        'absoluteH': 0.5,
        'shapeType': 'text_box',
        'fontSize': 22,
        'textAlign': 'center',
        'textValign': 'middle',
        'bold': True,
    })

    # Subtitle component
    components.append({
        'id': 'subtitle_001',
        'role': 'subtitle',
        'stageIndex': -1,
        'relativeX': 0.05,
        'relativeY': 0.15,
        'relativeW': 0.9,
        'relativeH': 0.06,
        'absoluteX': 0.5,
        'absoluteY': 0.9,
        'absoluteW': 9.0,
        'absoluteH': 0.35,
        'shapeType': 'text_box',
        'fontSize': 11,
        'textAlign': 'center',
        'textValign': 'middle',
    })

    # Stage shapes and labels
    shape_type = get_default_stage_shape(template_type)

    for i in range(stage_count):
        # Stage shape
        components.append({
            'id': f'stage_shape_{i:03d}',
            'role': 'stage_shape',
            'stageIndex': i,
            'relativeX': 0,
            'relativeY': 0,
            'relativeW': 0,
            'relativeH': 0,
            'absoluteX': layout.get('startX', 1.0),
            'absoluteY': layout.get('startY', 1.4) + i * (0.6 + layout.get('stageSpacingY', 0.12)),
            'absoluteW': 6.5 * (layout.get('widthProgression', 0.85) ** i),
            'absoluteH': 0.5,
            'shapeType': 'auto_shape',
            'autoShapeType': shape_type,
        })

        # Stage label
        components.append({
            'id': f'stage_label_{i:03d}',
            'role': 'stage_label',
            'stageIndex': i,
            'relativeX': 0,
            'relativeY': 0,
            'relativeW': 0,
            'relativeH': 0,
            'absoluteX': layout.get('startX', 1.0) + 0.15,
            'absoluteY': layout.get('startY', 1.4) + i * (0.6 + layout.get('stageSpacingY', 0.12)) + 0.1,
            'absoluteW': 3.0,
            'absoluteH': 0.3,
            'shapeType': 'text_box',
            'fontSize': 10,
            'textAlign': 'left',
            'textValign': 'middle',
            'bold': True,
        })

    return components


def get_default_stage_shape(template_type: str) -> str:
    """Get default shape type for a template."""
    return {
        'funnel': 'ROUNDED_RECTANGLE',
        'pyramid': 'TRAPEZOID',
        'process_horizontal': 'CHEVRON',
        'process_vertical': 'ROUNDED_RECTANGLE',
        'timeline': 'OVAL',
        'cycle_diagram': 'HEXAGON',
        'flowchart': 'FLOWCHART_PROCESS',
        'hub_and_spoke': 'OVAL',
    }.get(template_type, 'ROUNDED_RECTANGLE')


def get_default_keywords(template_type: str) -> List[str]:
    """Get default keywords for semantic matching."""
    return {
        'funnel': ['sales', 'pipeline', 'conversion', 'funnel', 'leads', 'prospects', 'journey'],
        'pyramid': ['hierarchy', 'pyramid', 'levels', 'structure', 'tiers', 'maslow'],
        'process_horizontal': ['process', 'workflow', 'steps', 'sequence', 'flow', 'procedure'],
        'process_vertical': ['process', 'steps', 'vertical', 'timeline', 'stages'],
        'timeline': ['timeline', 'history', 'events', 'chronology', 'milestones', 'dates'],
        'cycle_diagram': ['cycle', 'circular', 'continuous', 'loop', 'recurring'],
        'flowchart': ['flowchart', 'decision', 'process', 'logic', 'algorithm'],
        'hub_and_spoke': ['hub', 'spoke', 'central', 'radial', 'connected'],
    }.get(template_type, ['diagram', 'chart', 'visual'])


def generate_style_json(template_type: str) -> Dict[str, Any]:
    """
    Generate style JSON for a template type.

    Returns:
        Dict with 'styles' list and 'shapes' list
    """
    conn = get_db_connection()

    try:
        # Get compatible shapes
        shapes = get_shapes_for_template(conn, template_type)

        # Get template configs
        configs = get_template_configs(conn, template_type)

        # Convert to TypeScript format
        styles = []
        for config in configs:
            ts_style = convert_to_ts_style(config, shapes)
            styles.append(ts_style)

        # If no learned configs, generate a default
        if not styles:
            default_config = {
                'id': f'default_{template_type}',
                'name': f'Default {template_type.replace("_", " ").title()}',
                'template_type': template_type,
                'description': f'Default {template_type} template',
            }
            styles.append(convert_to_ts_style(default_config, shapes))

        return {
            'templateType': template_type,
            'generatedAt': datetime.now().isoformat(),
            'styles': styles,
            'compatibleShapes': shapes,
        }

    finally:
        conn.close()


def save_style_json(template_type: str, data: Dict[str, Any]) -> Path:
    """Save style JSON to file."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output_path = OUTPUT_DIR / f"{template_type}-styles.json"

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    return output_path


def generate_all_templates() -> Dict[str, Path]:
    """Generate style JSON for all known template types."""
    template_types = [
        'funnel',
        'pyramid',
        'process_horizontal',
        'process_vertical',
        'timeline',
        'cycle_diagram',
        'flowchart',
        'hub_and_spoke',
    ]

    results = {}
    for template_type in template_types:
        print(f"[StyleGenerator] Generating {template_type}...")
        data = generate_style_json(template_type)
        path = save_style_json(template_type, data)
        results[template_type] = path
        print(f"  → {len(data['styles'])} styles, {len(data['compatibleShapes'])} shapes")

    return results


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Generate TypeScript style JSON from learned templates'
    )
    parser.add_argument(
        'template_type',
        nargs='?',
        help='Template type to generate (funnel, pyramid, etc.)'
    )
    parser.add_argument(
        '--all',
        action='store_true',
        help='Generate for all template types'
    )

    args = parser.parse_args()

    if args.all:
        results = generate_all_templates()
        print(f"\n[StyleGenerator] Generated {len(results)} template style files:")
        for template_type, path in results.items():
            print(f"  - {template_type}: {path}")
    elif args.template_type:
        print(f"[StyleGenerator] Generating {args.template_type}...")
        data = generate_style_json(args.template_type)
        path = save_style_json(args.template_type, data)
        print(f"[StyleGenerator] Saved to {path}")
        print(f"  → {len(data['styles'])} styles")
        print(f"  → {len(data['compatibleShapes'])} compatible shapes")
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
