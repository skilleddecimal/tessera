#!/usr/bin/env python3
"""
learn_template.py - Interactive Template Learning CLI

Analyzes PPTX files and helps you:
1. Get template suggestions with confidence scores
2. Confirm or create new templates
3. Store learned shapes in SQLite
4. Auto-generate or append to <template>.ts files

Usage:
    python learn_template.py design.pptx
    python learn_template.py design.pptx --auto
    python learn_template.py design.pptx --slides 2,4,5
    python learn_template.py design.pptx --new "my-custom-template"
    python learn_template.py --list
    python learn_template.py --export funnel
"""

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from collections import Counter

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from db_interface import ShapeDB, get_db, TemplateRecord, TemplateStyleRecord
from enhanced_extraction import (
    extract_pptx_extended,
    store_learned_shapes,
    match_shapes_to_registry,
    ExtractedSlideExtended,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Layout Detection (from pptx_to_template.py)
# ═══════════════════════════════════════════════════════════════════════════════

def cluster_into_rows(shapes: list, tolerance: float = 0.5) -> list:
    """Group shapes into horizontal rows based on y-position proximity."""
    if not shapes:
        return []

    sorted_shapes = sorted(shapes, key=lambda s: s.y + s.h / 2)

    rows = []
    current_row = {'y_center': sorted_shapes[0].y + sorted_shapes[0].h / 2, 'shapes': [sorted_shapes[0]]}

    for s in sorted_shapes[1:]:
        cy = s.y + s.h / 2
        if abs(cy - current_row['y_center']) <= tolerance:
            current_row['shapes'].append(s)
            n = len(current_row['shapes'])
            current_row['y_center'] = sum(sh.y + sh.h / 2 for sh in current_row['shapes']) / n
        else:
            rows.append(current_row)
            current_row = {'y_center': cy, 'shapes': [s]}
    rows.append(current_row)

    # Analyze each row
    for row in rows:
        row['has_bar'] = False
        row['bar_width'] = 0.0
        row['dominant_color'] = ""

        colors = []
        for s in row['shapes']:
            is_bar = (
                s.w > 1.0 and s.h < 1.5 and s.h > 0.1
                and s.shape_type in ("auto_shape", "freeform", "image", "unknown", "placeholder")
                and s.w / max(s.h, 0.01) > 1.5
            )
            if is_bar and s.w > row['bar_width']:
                row['has_bar'] = True
                row['bar_width'] = s.w

            if s.fill_color and s.fill_color not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
                colors.append(s.fill_color)
            for gc in s.fill_gradient:
                if gc not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
                    colors.append(gc)

        if colors:
            row['dominant_color'] = Counter(colors).most_common(1)[0][0]

    return rows


def detect_layout_type_with_confidence(rows: list, slide) -> Tuple[str, float]:
    """
    Detect layout type with confidence score.
    Returns (layout_type, confidence).
    """
    if not rows:
        return "generic", 0.3

    bar_rows = [r for r in rows if r.get('has_bar', False)]
    if not bar_rows:
        # Check for wide shapes that could be bars
        for r in rows:
            wide_shapes = [s for s in r['shapes'] if s.w > 1.5 and s.h > 0.1 and s.h < 2.0]
            if wide_shapes:
                best = max(wide_shapes, key=lambda s: s.w)
                r['has_bar'] = True
                r['bar_width'] = best.w
                bar_rows.append(r)

    if len(bar_rows) < 2:
        return "generic", 0.4

    # Check narrowing pattern
    widths = [r['bar_width'] for r in bar_rows]
    narrowing = all(widths[i] >= widths[i + 1] - 0.5 for i in range(len(widths) - 1))

    if not narrowing:
        sorted_w = sorted(widths, reverse=True)
        narrowing = sorted_w[0] > sorted_w[-1] * 1.3

    if not narrowing:
        return "generic", 0.5

    # Calculate base confidence based on narrowing clarity
    taper_ratio = max(widths) / max(min(widths), 0.1)
    base_confidence = min(0.5 + (taper_ratio - 1) * 0.1, 0.9)

    # Check for paired bars
    bars_per_row = []
    for row in bar_rows:
        wide_count = sum(1 for s in row['shapes'] if s.w > 1.0 and s.h < 1.5 and s.h > 0.1)
        bars_per_row.append(wide_count)

    if all(b >= 2 for b in bars_per_row):
        has_white_bar = any(
            any(s.fill_color in ("FFFFFF", "") and s.w > 1.0 for s in row['shapes'])
            for row in bar_rows
        )
        if has_white_bar:
            return "split_bars", base_confidence + 0.05
        return "paired_bars", base_confidence + 0.05

    # Check for trapezoid shapes
    freeform_count = sum(
        1 for row in bar_rows
        for s in row['shapes'] if s.shape_type == "freeform" and s.w > 1.5
    )
    if freeform_count >= len(bar_rows) * 0.5:
        return "trapezoid_funnel", base_confidence + 0.1

    # Check for numbered bars (via pattern detection)
    has_numbers = any(
        any(hasattr(s, 'text') and s.text and any(c.isdigit() for c in s.text[:3])
            for s in row['shapes'])
        for row in bar_rows
    )

    if has_numbers:
        return "numbered_bars", base_confidence

    # Default to horizontal bars
    return "horizontal_bars", base_confidence


def analyze_slide(slide: ExtractedSlideExtended) -> Dict[str, Any]:
    """Analyze a single slide and return layout information."""
    visible = [s for s in slide.shapes if s.w > 0.05 and s.h > 0.05]
    rows = cluster_into_rows(visible)
    layout_type, confidence = detect_layout_type_with_confidence(rows, slide)

    # Extract color palette
    colors = []
    for s in slide.shapes:
        if s.fill_color and s.fill_color not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
            colors.append(s.fill_color)
        for gc in s.fill_gradient:
            if gc not in ("FFFFFF", "F0F0F0", "E8E8E8", "000000"):
                colors.append(gc)

    palette = [c for c, _ in Counter(colors).most_common(5)]

    return {
        'slide_index': slide.index,
        'layout_type': layout_type,
        'confidence': confidence,
        'row_count': len(rows),
        'bar_row_count': len([r for r in rows if r.get('has_bar', False)]),
        'shape_count': len(slide.shapes),
        'custom_shape_count': slide.custom_shape_count,
        'palette': palette,
        'has_gradient': any(len(s.fill_gradient) > 0 for s in slide.shapes),
        'has_icons': any(
            (s.shape_type == "image" and s.w < 0.8 and s.h < 0.8) or
            (s.shape_type == "auto_shape" and "OVAL" in s.auto_shape_type and s.w < 0.8)
            for s in slide.shapes
        ),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Template Suggestion
# ═══════════════════════════════════════════════════════════════════════════════

def suggest_templates(
    analysis: Dict[str, Any],
    db: ShapeDB
) -> List[Tuple[TemplateRecord, float, str]]:
    """
    Suggest templates based on slide analysis.
    Returns list of (template, score, reason).
    """
    templates = db.get_all_templates()
    suggestions = []

    layout_type = analysis['layout_type']
    confidence = analysis['confidence']

    for template in templates:
        score = 0.0
        reasons = []

        # Direct layout match
        if template.name == "funnel" and layout_type in [
            'horizontal_bars', 'trapezoid_funnel', 'numbered_bars', 'paired_bars', 'split_bars'
        ]:
            score += confidence * 0.6
            reasons.append(f"Layout matches funnel style ({layout_type})")

        # Style matching
        if template.styles:
            for style in template.styles:
                if style.style_name == layout_type:
                    score += 0.3
                    reasons.append(f"Exact style match: {style.style_name}")
                    break
                elif layout_type in style.style_name:
                    score += 0.15
                    reasons.append(f"Partial style match: {style.style_name}")

        # Category matching
        if layout_type in ['horizontal_bars', 'trapezoid_funnel'] and template.category == 'diagram':
            score += 0.1
            reasons.append("Category: diagram")

        if score > 0:
            reason = "; ".join(reasons)
            suggestions.append((template, min(score, 1.0), reason))

    # Sort by score
    suggestions.sort(key=lambda x: x[1], reverse=True)
    return suggestions[:5]


# ═══════════════════════════════════════════════════════════════════════════════
# Interactive CLI
# ═══════════════════════════════════════════════════════════════════════════════

def print_header(text: str):
    """Print a header."""
    print("\n" + "=" * 60)
    print(f"  {text}")
    print("=" * 60)


def print_analysis(analysis: Dict[str, Any]):
    """Print slide analysis."""
    print(f"\n  Slide {analysis['slide_index']}:")
    print(f"    Layout: {analysis['layout_type']} ({analysis['confidence']:.0%} confidence)")
    print(f"    Rows: {analysis['row_count']} ({analysis['bar_row_count']} with bars)")
    print(f"    Shapes: {analysis['shape_count']} ({analysis['custom_shape_count']} custom)")
    if analysis['palette']:
        print(f"    Palette: {', '.join(analysis['palette'][:5])}")
    features = []
    if analysis['has_gradient']:
        features.append("gradients")
    if analysis['has_icons']:
        features.append("icons")
    if features:
        print(f"    Features: {', '.join(features)}")


def prompt_template_choice(
    suggestions: List[Tuple[TemplateRecord, float, str]],
    analysis: Dict[str, Any]
) -> Tuple[Optional[str], bool]:
    """
    Interactive prompt for template selection.
    Returns (template_name, is_new).
    """
    print("\n  Template Suggestions:")
    print("  " + "-" * 40)

    for i, (template, score, reason) in enumerate(suggestions, 1):
        print(f"    {i}. {template.name} ({score:.0%})")
        print(f"       {reason}")

    print(f"    {len(suggestions) + 1}. [NEW] Create new template")
    print(f"    {len(suggestions) + 2}. [SKIP] Skip this slide")

    print()
    while True:
        try:
            choice = input(f"  Select template [1-{len(suggestions) + 2}] or type name: ").strip()

            if not choice:
                continue

            # Check for number
            if choice.isdigit():
                idx = int(choice)
                if 1 <= idx <= len(suggestions):
                    return suggestions[idx - 1][0].name, False
                elif idx == len(suggestions) + 1:
                    # New template
                    name = input("  Enter new template name: ").strip()
                    if name:
                        return name, True
                elif idx == len(suggestions) + 2:
                    return None, False
            else:
                # Direct name entry
                return choice, True

        except (ValueError, KeyboardInterrupt):
            print("\n  Cancelled.")
            return None, False


def generate_typescript_template(
    template_name: str,
    style_name: str,
    analysis: Dict[str, Any],
    output_dir: str
) -> str:
    """
    Generate or append to a TypeScript template file.
    Returns the path to the generated file.
    """
    template_dir = Path(output_dir) / "src" / "composer" / "templates"
    template_dir.mkdir(parents=True, exist_ok=True)

    file_path = template_dir / f"{template_name}.ts"
    function_name = f"render{style_name.replace('_', ' ').title().replace(' ', '')}"

    # Generate function based on layout type
    layout = analysis['layout_type']
    palette = analysis['palette'] or ['F5A623', 'D4A017', '6E7B4D', '4E8B6E', '3A7D8C']

    function_code = f'''
// Auto-generated from PPTX analysis
// Layout: {layout}, Confidence: {analysis['confidence']:.0%}

export async function {function_name}(
  pres: pptxgen,
  config: BaseConfig
): Promise<pptxgen.Slide> {{
  const {{
    title = "{template_name.replace('_', ' ').title()}",
    stages = [],
    colors = ["{palette[0]}", "{palette[1] if len(palette) > 1 else palette[0]}"],
    bgColor = "E8E8E8",
    footerTitle = "{template_name.upper()}",
    pageNum = 1,
  }} = config;

  const slide: pptxgen.Slide = pres.addSlide();
  slide.background = {{ color: bgColor }};

  // TODO: Implement {layout} layout
  // Row count: {analysis['row_count']}
  // Bar rows: {analysis['bar_row_count']}
  // Custom shapes: {analysis['custom_shape_count']}

  slide.addText(title, {{
    x: 0.5, y: 0.3, w: 9, h: 0.8,
    fontSize: 32, fontFace: "Arial", bold: true,
    color: "222222", align: "center", margin: 0,
  }});

  return slide;
}}
'''

    # Check if file exists
    if file_path.exists():
        # Append to existing file
        with open(file_path, 'a') as f:
            f.write(function_code)
        print(f"  [OK] Appended {function_name} to {file_path}")
    else:
        # Create new file with header
        header = f'''// {template_name}.ts - Auto-generated template
// Generated by learn_template.py

import pptxgen from "pptxgenjs";

interface BaseConfig {{
  title?: string;
  subtitle?: string;
  stages?: any[];
  colors?: string[];
  bgColor?: string;
  footerTitle?: string;
  pageNum?: number;
}}
'''
        with open(file_path, 'w') as f:
            f.write(header)
            f.write(function_code)
        print(f"  [OK] Created {file_path}")

    return str(file_path)


# ═══════════════════════════════════════════════════════════════════════════════
# Main Commands
# ═══════════════════════════════════════════════════════════════════════════════

def cmd_learn(
    pptx_path: str,
    slide_indices: Optional[List[int]] = None,
    auto_mode: bool = False,
    new_template: Optional[str] = None,
    output_dir: str = "."
):
    """Main learning command."""
    print_header(f"LEARNING: {Path(pptx_path).name}")

    if not Path(pptx_path).exists():
        print(f"  [ERROR] File not found: {pptx_path}")
        return

    # Extract slides
    print("\n  Phase 1: Extracting shapes...")
    slides = extract_pptx_extended(pptx_path, slide_indices)
    print(f"  Found {len(slides)} slide(s)")

    # Initialize database
    db = get_db()

    # Analyze each slide
    print("\n  Phase 2: Analyzing layouts...")
    analyses = []
    for slide in slides:
        analysis = analyze_slide(slide)
        analyses.append(analysis)
        print_analysis(analysis)

    # Process each slide
    print_header("TEMPLATE SELECTION")

    for i, (slide, analysis) in enumerate(zip(slides, analyses)):
        print(f"\n  --- Slide {slide.index} ---")

        # Get suggestions
        suggestions = suggest_templates(analysis, db)

        if new_template:
            # Force new template
            template_name = new_template
            is_new = True
            print(f"  Using specified template: {template_name}")
        elif auto_mode and suggestions:
            # Auto mode: use best suggestion
            template_name = suggestions[0][0].name
            is_new = False
            print(f"  Auto-selected: {template_name} ({suggestions[0][1]:.0%})")
        elif not auto_mode:
            # Interactive mode
            template_name, is_new = prompt_template_choice(suggestions, analysis)
        else:
            template_name = None
            is_new = False

        if template_name is None:
            print("  Skipped.")
            continue

        # Create/update template
        style_name = analysis['layout_type']

        if is_new:
            # Create new template in database
            template_id = f"template_{template_name}"
            db.insert_template(
                template_id=template_id,
                name=template_name,
                description=f"Auto-learned from {Path(pptx_path).name}",
                file_path=f"src/composer/templates/{template_name}.ts",
                category="diagram",
                is_builtin=False
            )
            print(f"  [OK] Created template: {template_name}")

        # Create style
        template = db.get_template(template_name)
        if template:
            style_id = db.generate_style_id(template_name)
            db.insert_template_style(
                style_id=style_id,
                template_id=template.id,
                style_name=style_name,
                function_name=f"render{style_name.replace('_', ' ').title().replace(' ', '')}",
                config={
                    'layout': analysis['layout_type'],
                    'confidence': analysis['confidence'],
                    'palette': analysis['palette'],
                },
                source_pptx=pptx_path,
                source_slide=slide.index,
                confidence_score=analysis['confidence']
            )
            print(f"  [OK] Added style: {style_name}")

        # Generate TypeScript
        ts_path = generate_typescript_template(
            template_name, style_name, analysis, output_dir
        )

    # Store learned shapes
    print_header("SHAPE LEARNING")
    print("\n  Storing custom shapes...")
    stats = store_learned_shapes(slides, pptx_path, db)
    print(f"  Total shapes: {stats['total_shapes']}")
    print(f"  Custom shapes: {stats['custom_shapes']}")
    print(f"  New shapes learned: {stats['new_shapes']}")
    print(f"  Duplicates skipped: {stats['duplicate_shapes']}")

    # Log to history
    for analysis in analyses:
        best_suggestion = suggestions[0] if suggestions else None
        db.log_learning(
            pptx_path=pptx_path,
            slide_index=analysis['slide_index'],
            suggested_template=best_suggestion[0].name if best_suggestion else "",
            suggested_confidence=best_suggestion[1] if best_suggestion else 0,
            alternatives=[
                {'name': t.name, 'score': s, 'reason': r}
                for t, s, r in suggestions[1:4]
            ] if len(suggestions) > 1 else [],
            user_choice=template_name or "skipped",
            was_new_template=is_new,
            shapes_extracted=analysis['shape_count']
        )

    print_header("COMPLETE")
    print(f"\n  Template files generated in: {output_dir}")
    print(f"  Database updated: {db.db_path}")


def cmd_list(db: ShapeDB):
    """List all templates and shapes."""
    print_header("REGISTERED TEMPLATES")

    templates = db.get_all_templates()
    for t in templates:
        builtin = " (builtin)" if t.is_builtin else ""
        print(f"\n  {t.name}{builtin}")
        print(f"    Category: {t.category}")
        print(f"    File: {t.file_path}")
        if t.styles:
            print(f"    Styles ({len(t.styles)}):")
            for s in t.styles:
                conf = f" ({s.confidence_score:.0%})" if s.confidence_score else ""
                print(f"      - {s.style_name}{conf}")

    print_header("LEARNED SHAPES")
    shapes = db.get_all_shapes()
    by_type = {}
    for s in shapes:
        by_type[s.type] = by_type.get(s.type, 0) + 1

    for stype, count in by_type.items():
        print(f"  {stype}: {count}")


def cmd_export(template_name: str, db: ShapeDB, output_dir: str = "."):
    """Export a template to TypeScript."""
    template = db.get_template(template_name)
    if not template:
        print(f"Template not found: {template_name}")
        return

    print_header(f"EXPORTING: {template_name}")

    styles = db.get_template_styles(template.id)
    for style in styles:
        analysis = {
            'layout_type': style.style_name,
            'confidence': style.confidence_score or 0.8,
            'row_count': 5,
            'bar_row_count': 5,
            'custom_shape_count': 0,
            'palette': style.config.get('palette', []) if style.config else [],
        }
        generate_typescript_template(template_name, style.style_name, analysis, output_dir)

    print(f"\n  Exported {len(styles)} style(s)")


# ═══════════════════════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Interactive Template Learning CLI"
    )
    parser.add_argument("pptx", nargs="?", help="Path to PPTX file")
    parser.add_argument("--auto", action="store_true",
                        help="Auto mode (non-interactive)")
    parser.add_argument("--slides", default=None,
                        help="Comma-separated slide numbers")
    parser.add_argument("--new", default=None,
                        help="Force create new template with this name")
    parser.add_argument("--list", action="store_true",
                        help="List all templates and shapes")
    parser.add_argument("--export", default=None,
                        help="Export a template to TypeScript")
    parser.add_argument("--output", default=".",
                        help="Output directory for generated files")

    args = parser.parse_args()

    db = get_db()

    if args.list:
        cmd_list(db)
    elif args.export:
        cmd_export(args.export, db, args.output)
    elif args.pptx:
        slide_indices = None
        if args.slides:
            slide_indices = [int(x.strip()) for x in args.slides.split(",")]

        cmd_learn(
            args.pptx,
            slide_indices=slide_indices,
            auto_mode=args.auto,
            new_template=args.new,
            output_dir=args.output
        )
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
