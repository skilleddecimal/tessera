#!/usr/bin/env python3
"""
Unified Learning Pipeline

A single pipeline that can:
1. Learn from any PPTX template (extract geometry, colors, layout)
2. Generate new PPTX with different stage counts, colors, labels
3. Clone templates directly via XML copy

Commands:
    python unified_pipeline.py learn <template.pptx> --style NAME
    python unified_pipeline.py generate <style_id> --stages 5 --output out.pptx
    python unified_pipeline.py clone <source.pptx> <output.pptx> --stages 4
    python unified_pipeline.py list [--type funnel]
"""

import argparse
import json
import os
import sys
import uuid
from copy import deepcopy
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE
from lxml import etree

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from db_interface import get_db, ShapeDB


# =============================================================================
# XML Namespaces
# =============================================================================

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}

EMU_PER_INCH = 914400


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class StageGeometry:
    """Geometry for a single stage (supports hollow shapes)."""
    outer_width: float  # inches
    inner_width: float  # inches (for hollow shapes)
    height: float
    y_position: float
    ratio: float  # inner/outer ratio
    source_index: int  # which source stage this came from


@dataclass
class LearnedTemplate:
    """A learned template with all information needed for generation."""
    id: str
    name: str
    template_type: str  # funnel, pyramid, process, etc.
    source_pptx: str
    source_slide: int

    # Stage information
    stage_count: int
    stage_geometries: List[Dict]  # List of StageGeometry as dicts

    # Layout
    center_x: float  # Center X position
    start_y: float  # Y position of first stage
    stage_gap: float  # Gap between stages

    # Colors
    color_palette: List[str]  # Extracted colors

    # Metadata
    learned_at: str
    confidence: float = 1.0


# =============================================================================
# SimpleColorApplicator - Direct XML color manipulation
# =============================================================================

class SimpleColorApplicator:
    """Apply colors directly via XML manipulation (no color_language dependency)."""

    SKIP_COLORS = {'000000', 'FFFFFF', 'F0F0F0', 'E8E8E8', 'EEEEEE'}

    def extract_colors(self, element) -> List[str]:
        """Extract all non-skip colors from an XML element."""
        colors = []

        # Solid fills
        for solid_fill in element.findall('.//a:solidFill', NS):
            srgb = solid_fill.find('a:srgbClr', NS)
            if srgb is not None:
                color = srgb.get('val', '').upper()
                if color and color not in self.SKIP_COLORS and not color.startswith('D'):
                    colors.append(color)

        # Gradient stops
        for gs in element.findall('.//a:gsLst/a:gs', NS):
            srgb = gs.find('a:srgbClr', NS)
            if srgb is not None:
                color = srgb.get('val', '').upper()
                if color and color not in self.SKIP_COLORS and not color.startswith('D'):
                    colors.append(color)

        return list(dict.fromkeys(colors))  # Dedupe while preserving order

    def apply_color(self, element, new_color: str) -> None:
        """Apply a new fill color to shapes in an element."""
        new_color = new_color.upper().lstrip('#')

        # Update solid fills
        for solid_fill in element.findall('.//a:solidFill', NS):
            srgb = solid_fill.find('a:srgbClr', NS)
            if srgb is not None:
                current = srgb.get('val', '').upper()
                if current not in self.SKIP_COLORS and not current.startswith('D'):
                    srgb.set('val', new_color)

        # Update gradient stops
        for gs in element.findall('.//a:gsLst/a:gs', NS):
            srgb = gs.find('a:srgbClr', NS)
            if srgb is not None:
                current = srgb.get('val', '').upper()
                if current not in self.SKIP_COLORS and not current.startswith('D'):
                    srgb.set('val', new_color)


# =============================================================================
# HollowShapeHandler - Geometric chaining for nested shapes
# =============================================================================

class HollowShapeHandler:
    """Handle hollow/nested shapes with proper geometric chaining."""

    def find_stage_groups(self, slide) -> List:
        """Find funnel stage GROUP shapes in slide, sorted by Y position."""
        groups = []
        for shape in slide.shapes:
            if not hasattr(shape, 'shapes'):
                continue

            x = shape.left / EMU_PER_INCH
            y = shape.top / EMU_PER_INCH
            w = shape.width / EMU_PER_INCH

            # Stage groups are wide shapes in the funnel area
            if w > 2 and y > 0.5:
                groups.append(shape)

        return sorted(groups, key=lambda s: s.top)

    def extract_geometry(self, stage_groups: List) -> List[Dict]:
        """Extract inner/outer geometry from stage groups."""
        geometry = []

        for group in stage_groups:
            outer_w = group.width / EMU_PER_INCH
            outer_h = group.height / EMU_PER_INCH
            y = group.top / EMU_PER_INCH

            # Find narrowest child (the inner opening for hollow shapes)
            child_widths = []
            for child in group._element.findall('.//p:sp', NS):
                ext = child.find('.//a:ext', NS)
                if ext is not None:
                    w = int(ext.get('cx', 0)) / EMU_PER_INCH
                    if w > 0.5:  # Skip tiny elements
                        child_widths.append(w)

            # Also check nested groups
            for child in group._element.findall('.//p:grpSp', NS):
                ext = child.find('.//a:ext', NS)
                if ext is not None:
                    w = int(ext.get('cx', 0)) / EMU_PER_INCH
                    if w > 0.5:
                        child_widths.append(w)

            inner_w = min(child_widths) if child_widths else outer_w
            ratio = inner_w / outer_w if outer_w > 0 else 1.0

            geometry.append({
                'outer': outer_w,
                'inner': inner_w,
                'height': outer_h,
                'y': y,
                'ratio': ratio
            })

        return geometry

    def calculate_positions(
        self,
        source_geometry: List[Dict],
        target_stages: int,
        center_x: float = 6.667
    ) -> List[Dict]:
        """Calculate positions for target stage count.

        For standard funnels (ratio ~1.0): use source geometries directly
        For hollow funnels (ratio < 0.95): use geometric chaining
        """
        if not source_geometry:
            return []

        positions = []
        src_count = len(source_geometry)

        # Check if this is a hollow funnel (ratio significantly < 1)
        avg_ratio = sum(g['ratio'] for g in source_geometry) / len(source_geometry)
        use_chaining = avg_ratio < 0.95

        # Calculate base gap from source
        if src_count > 1:
            base_gap = source_geometry[1]['y'] - source_geometry[0]['y'] - source_geometry[0]['height']
        else:
            base_gap = 0.2

        current_y = source_geometry[0]['y']
        prev_inner = None

        for i in range(target_stages):
            # Select source stage
            src_idx = self._select_source(i, target_stages, src_count)
            src = source_geometry[src_idx]

            if use_chaining and prev_inner is not None:
                # Geometric chaining for hollow funnels
                outer_w = prev_inner
                inner_w = outer_w * src['ratio']
                scale = outer_w / src['outer'] if src['outer'] > 0 else 1.0
                height = src['height'] * scale
            else:
                # Direct mapping for standard funnels
                outer_w = src['outer']
                inner_w = src['inner']
                height = src['height']

            # Position (centered)
            x = center_x - outer_w / 2

            positions.append({
                'x': x,
                'y': current_y,
                'outer': outer_w,
                'inner': inner_w,
                'height': height,
                'source_idx': src_idx
            })

            prev_inner = inner_w
            current_y += height + base_gap

        return positions

    def _select_source(self, out_idx: int, out_count: int, src_count: int) -> int:
        """Select which source stage to use for an output stage.

        For funnels: first output uses first source, last uses last,
        middle stages are interpolated to maintain visual progression.
        """
        if out_count == src_count:
            return out_idx

        # Always use first source for first output (keeps widest stage)
        if out_idx == 0:
            return 0

        # Always use last source for last output
        if out_idx == out_count - 1:
            return src_count - 1

        # Interpolate for middle stages
        if out_count > 1:
            t = out_idx / (out_count - 1)
            return int(round(t * (src_count - 1)))
        return 0


# =============================================================================
# ShapeCloner - XML-based shape cloning with scaling
# =============================================================================

class ShapeCloner:
    """Clone shapes via XML deep copy with position/scale adjustment."""

    def clone_group(
        self,
        target_slide,
        source_shape,
        target_x: float,
        target_y: float,
        target_width: float = None,
        target_height: float = None
    ):
        """Clone a group shape with position and optional size adjustment.

        To preserve geometry while moving:
        1. Calculate translation delta from original position
        2. Update group off/chOff to new position (keeps IDENTITY transform)
        3. Translate ALL child shape positions by the same delta
        4. Update ext/chExt if resizing

        This ensures children move with the group while preserving freeform paths.
        """
        src_element = source_shape._element
        cloned = deepcopy(src_element)

        # Get original position from source
        orig_x_emu = source_shape.left
        orig_y_emu = source_shape.top

        # Convert target to EMU
        new_x_emu = int(target_x * EMU_PER_INCH)
        new_y_emu = int(target_y * EMU_PER_INCH)
        new_w_emu = int(target_width * EMU_PER_INCH) if target_width else None
        new_h_emu = int(target_height * EMU_PER_INCH) if target_height else None

        # Calculate translation delta
        delta_x = new_x_emu - orig_x_emu
        delta_y = new_y_emu - orig_y_emu

        # Find group transform (direct child, not descendant)
        grp_sp_pr = cloned.find('p:grpSpPr', NS)
        if grp_sp_pr is not None:
            grp_xfrm = grp_sp_pr.find('a:xfrm', NS)
            if grp_xfrm is not None:
                # Update off to new position
                off = grp_xfrm.find('a:off', NS)
                if off is not None:
                    off.set('x', str(new_x_emu))
                    off.set('y', str(new_y_emu))

                # Update chOff to new position (keeps IDENTITY)
                ch_off = grp_xfrm.find('a:chOff', NS)
                if ch_off is not None:
                    ch_off.set('x', str(new_x_emu))
                    ch_off.set('y', str(new_y_emu))

                # Update size if specified
                if new_w_emu is not None and new_h_emu is not None:
                    ext = grp_xfrm.find('a:ext', NS)
                    if ext is not None:
                        ext.set('cx', str(new_w_emu))
                        ext.set('cy', str(new_h_emu))

                    ch_ext = grp_xfrm.find('a:chExt', NS)
                    if ch_ext is not None:
                        ch_ext.set('cx', str(new_w_emu))
                        ch_ext.set('cy', str(new_h_emu))

        # Translate all child shapes by the delta
        # This moves children with the group while preserving their relative positions
        for child_sp in cloned.findall('.//p:sp', NS):
            child_xfrm = child_sp.find('.//a:xfrm', NS)
            if child_xfrm is not None:
                child_off = child_xfrm.find('a:off', NS)
                if child_off is not None:
                    old_x = int(child_off.get('x', 0))
                    old_y = int(child_off.get('y', 0))
                    child_off.set('x', str(old_x + delta_x))
                    child_off.set('y', str(old_y + delta_y))

        # Also translate nested groups
        for child_grp in cloned.findall('.//p:grpSp', NS):
            child_xfrm = child_grp.find('p:grpSpPr/a:xfrm', NS)
            if child_xfrm is not None:
                # Update off
                child_off = child_xfrm.find('a:off', NS)
                if child_off is not None:
                    old_x = int(child_off.get('x', 0))
                    old_y = int(child_off.get('y', 0))
                    child_off.set('x', str(old_x + delta_x))
                    child_off.set('y', str(old_y + delta_y))
                # Update chOff to match
                child_ch_off = child_xfrm.find('a:chOff', NS)
                if child_ch_off is not None:
                    old_x = int(child_ch_off.get('x', 0))
                    old_y = int(child_ch_off.get('y', 0))
                    child_ch_off.set('x', str(old_x + delta_x))
                    child_ch_off.set('y', str(old_y + delta_y))

        # Add to slide
        spTree = target_slide.shapes._spTree
        spTree.append(cloned)

        return cloned

    def clone_slide_shapes(self, source_slide, target_slide) -> None:
        """Clone all shapes from source slide to target slide."""
        for shape in source_slide.shapes:
            cloned = deepcopy(shape._element)
            target_slide.shapes._spTree.insert_element_before(cloned, 'p:extLst')


# =============================================================================
# UnifiedPipeline - Main orchestrator
# =============================================================================

class UnifiedPipeline:
    """Unified pipeline for learning and generating PPTX templates."""

    def __init__(self):
        self.db = get_db()
        self.color_applicator = SimpleColorApplicator()
        self.hollow_handler = HollowShapeHandler()
        self.cloner = ShapeCloner()

    def learn(
        self,
        pptx_path: str,
        style_name: str,
        template_type: str = "funnel",
        slide_index: int = 0
    ) -> LearnedTemplate:
        """Learn a template from a PPTX file."""
        pptx_path = str(Path(pptx_path).absolute())

        print(f"Learning from: {pptx_path}")
        print(f"  Style name: {style_name}")
        print(f"  Template type: {template_type}")

        # Load PPTX
        prs = Presentation(pptx_path)
        slide = prs.slides[slide_index]

        # Find stage groups
        stage_groups = self.hollow_handler.find_stage_groups(slide)
        print(f"  Found {len(stage_groups)} stage groups")

        if not stage_groups:
            raise ValueError("No stage groups found in slide")

        # Extract geometry
        geometries = self.hollow_handler.extract_geometry(stage_groups)

        # Extract colors
        colors = []
        for group in stage_groups:
            group_colors = self.color_applicator.extract_colors(group._element)
            if group_colors:
                colors.append(group_colors[0])

        # Calculate layout parameters
        center_x = sum(g['outer'] / 2 + (stage_groups[i].left / EMU_PER_INCH)
                       for i, g in enumerate(geometries)) / len(geometries)
        start_y = geometries[0]['y']

        if len(geometries) > 1:
            stage_gap = geometries[1]['y'] - geometries[0]['y'] - geometries[0]['height']
        else:
            stage_gap = 0.2

        # Create template
        template = LearnedTemplate(
            id=f"{style_name}_{uuid.uuid4().hex[:8]}",
            name=style_name,
            template_type=template_type,
            source_pptx=pptx_path,
            source_slide=slide_index,
            stage_count=len(geometries),
            stage_geometries=geometries,
            center_x=center_x,
            start_y=start_y,
            stage_gap=stage_gap,
            color_palette=colors if colors else ['4472C4', 'ED7D31', 'A5A5A5'],
            learned_at=datetime.now().isoformat(),
            confidence=1.0
        )

        # Save to database
        self._save_template(template)

        print(f"  Learned template: {template.id}")
        print(f"  Stages: {template.stage_count}")
        print(f"  Colors: {template.color_palette}")

        return template

    def generate(
        self,
        style_id: str,
        stages: int,
        labels: List[str] = None,
        colors: List[str] = None,
        output_path: str = "output/generated.pptx"
    ) -> str:
        """Generate a PPTX from a learned template."""
        # Load template
        template = self._load_template(style_id)
        if not template:
            raise ValueError(f"Template not found: {style_id}")

        print(f"Generating from template: {template.name}")
        print(f"  Target stages: {stages}")

        # Load source PPTX
        source_prs = Presentation(template.source_pptx)
        source_slide = source_prs.slides[template.source_slide]

        # Find source stage groups
        source_groups = self.hollow_handler.find_stage_groups(source_slide)
        source_geometry = self.hollow_handler.extract_geometry(source_groups)

        # Calculate target positions
        positions = self.hollow_handler.calculate_positions(
            source_geometry,
            stages,
            template.center_x
        )

        # Create target presentation
        target_prs = Presentation()
        target_prs.slide_width = source_prs.slide_width
        target_prs.slide_height = source_prs.slide_height

        # Add blank slide
        blank_layout = target_prs.slide_layouts[6]
        target_slide = target_prs.slides.add_slide(blank_layout)

        # Determine colors
        if colors:
            stage_colors = self._interpolate_colors(colors, stages)
        else:
            stage_colors = self._interpolate_colors(template.color_palette, stages)

        # Get the set of stage group shape names for identification
        stage_group_ids = set(id(g._element) for g in source_groups)

        # First, copy all non-stage shapes (textboxes, connectors, etc.)
        for shape in source_slide.shapes:
            if id(shape._element) not in stage_group_ids:
                cloned = deepcopy(shape._element)
                target_slide.shapes._spTree.insert_element_before(cloned, 'p:extLst')

        # Clone and position stages
        for i, pos in enumerate(positions):
            src_idx = pos['source_idx']
            source_group = source_groups[src_idx]

            # Clone the group
            cloned = self.cloner.clone_group(
                target_slide,
                source_group,
                target_x=pos['x'],
                target_y=pos['y'],
                target_width=pos['outer'],
                target_height=pos['height']
            )

            # Apply color
            if i < len(stage_colors):
                self.color_applicator.apply_color(cloned, stage_colors[i])

        # Save
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        target_prs.save(str(output_path))

        print(f"Generated: {output_path}")
        return str(output_path)

    def clone(
        self,
        source_pptx: str,
        output_pptx: str,
        stages: int = None,
        colors: List[str] = None
    ) -> str:
        """Clone a PPTX with optional stage count and color changes."""
        print(f"Cloning: {source_pptx}")

        source_prs = Presentation(source_pptx)
        source_slide = source_prs.slides[0]

        # Create target
        target_prs = Presentation()
        target_prs.slide_width = source_prs.slide_width
        target_prs.slide_height = source_prs.slide_height

        blank_layout = target_prs.slide_layouts[6]
        target_slide = target_prs.slides.add_slide(blank_layout)

        if stages is None:
            # Direct copy
            self.cloner.clone_slide_shapes(source_slide, target_slide)
        else:
            # Find and rescale stages
            source_groups = self.hollow_handler.find_stage_groups(source_slide)
            source_geometry = self.hollow_handler.extract_geometry(source_groups)

            # Calculate center
            if source_groups:
                center_x = (source_groups[0].left / EMU_PER_INCH +
                           source_groups[0].width / EMU_PER_INCH / 2)
            else:
                center_x = 6.667

            positions = self.hollow_handler.calculate_positions(
                source_geometry, stages, center_x
            )

            # Determine colors
            if colors:
                stage_colors = self._interpolate_colors(colors, stages)
            else:
                stage_colors = None

            # Clone stages
            for i, pos in enumerate(positions):
                src_idx = pos['source_idx']
                if src_idx < len(source_groups):
                    cloned = self.cloner.clone_group(
                        target_slide,
                        source_groups[src_idx],
                        target_x=pos['x'],
                        target_y=pos['y'],
                        target_width=pos['outer'],
                        target_height=pos['height']
                    )

                    if stage_colors and i < len(stage_colors):
                        self.color_applicator.apply_color(cloned, stage_colors[i])

        # Save
        output_path = Path(output_pptx)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        target_prs.save(str(output_path))

        print(f"Cloned: {output_path}")
        return str(output_path)

    def list_templates(self, template_type: str = None) -> List[Dict]:
        """List all learned templates."""
        styles = self.db.get_styles_by_type(template_type) if template_type else []

        # Also check for any templates via get_all
        try:
            all_templates = self.db.get_all_learned_templates()
            if template_type:
                all_templates = [t for t in all_templates
                               if t.get('template_type') == template_type]
            return all_templates
        except:
            return styles

    def _save_template(self, template: LearnedTemplate) -> None:
        """Save a learned template to the database."""
        config = asdict(template)
        self.db.save_style(
            style_id=template.id,
            template_type=template.template_type,
            style_name=template.name,
            config=config,
            source_pptx=template.source_pptx,
            source_slide=template.source_slide,
            confidence_score=template.confidence,
            stage_count=template.stage_count,
            orientation='vertical'
        )

    def _load_template(self, style_id: str) -> Optional[LearnedTemplate]:
        """Load a template from the database."""
        style = self.db.get_style(style_id)
        if not style:
            # Try partial match
            all_templates = self.list_templates()
            for t in all_templates:
                if style_id in t.get('id', '') or style_id in t.get('name', ''):
                    style = t
                    break

        if not style:
            return None

        config = style.get('config') or style
        return LearnedTemplate(
            id=config.get('id', style_id),
            name=config.get('name', 'unknown'),
            template_type=config.get('template_type', 'funnel'),
            source_pptx=config.get('source_pptx', ''),
            source_slide=config.get('source_slide', 0),
            stage_count=config.get('stage_count', 4),
            stage_geometries=config.get('stage_geometries', []),
            center_x=config.get('center_x', 6.667),
            start_y=config.get('start_y', 2.0),
            stage_gap=config.get('stage_gap', 0.2),
            color_palette=config.get('color_palette', ['4472C4']),
            learned_at=config.get('learned_at', ''),
            confidence=config.get('confidence', 1.0)
        )

    def _interpolate_colors(self, colors: List[str], count: int) -> List[str]:
        """Interpolate colors to match count."""
        if not colors:
            return ['4472C4'] * count

        if len(colors) >= count:
            return colors[:count]

        # Cycle through colors
        result = []
        for i in range(count):
            result.append(colors[i % len(colors)])
        return result


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Unified Learning Pipeline for PPTX Templates",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Learn a template:
    python unified_pipeline.py learn template.pptx --style my_funnel

  Generate with different stages:
    python unified_pipeline.py generate my_funnel --stages 5 --output out.pptx

  Clone directly:
    python unified_pipeline.py clone source.pptx output.pptx --stages 4

  List templates:
    python unified_pipeline.py list --type funnel
        """
    )

    subparsers = parser.add_subparsers(dest='command', help='Command to run')

    # Learn command
    learn_parser = subparsers.add_parser('learn', help='Learn from a PPTX template')
    learn_parser.add_argument('pptx', help='Path to PPTX file')
    learn_parser.add_argument('--style', required=True, help='Style name')
    learn_parser.add_argument('--type', default='funnel', help='Template type')
    learn_parser.add_argument('--slide', type=int, default=0, help='Slide index')

    # Generate command
    gen_parser = subparsers.add_parser('generate', help='Generate from a learned template')
    gen_parser.add_argument('style_id', help='Style ID or name')
    gen_parser.add_argument('--stages', type=int, required=True, help='Number of stages')
    gen_parser.add_argument('--labels', help='Comma-separated labels')
    gen_parser.add_argument('--colors', help='Comma-separated hex colors')
    gen_parser.add_argument('--output', default='output/generated.pptx', help='Output path')

    # Clone command
    clone_parser = subparsers.add_parser('clone', help='Clone a PPTX directly')
    clone_parser.add_argument('source', help='Source PPTX')
    clone_parser.add_argument('output', help='Output PPTX')
    clone_parser.add_argument('--stages', type=int, help='Number of stages')
    clone_parser.add_argument('--colors', help='Comma-separated hex colors')

    # List command
    list_parser = subparsers.add_parser('list', help='List learned templates')
    list_parser.add_argument('--type', help='Filter by template type')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    pipeline = UnifiedPipeline()

    if args.command == 'learn':
        template = pipeline.learn(
            args.pptx,
            style_name=args.style,
            template_type=args.type,
            slide_index=args.slide
        )
        print(f"\nTemplate ID: {template.id}")

    elif args.command == 'generate':
        labels = args.labels.split(',') if args.labels else None
        colors = args.colors.split(',') if args.colors else None

        output = pipeline.generate(
            args.style_id,
            stages=args.stages,
            labels=labels,
            colors=colors,
            output_path=args.output
        )
        print(f"\nOutput: {output}")

    elif args.command == 'clone':
        colors = args.colors.split(',') if args.colors else None

        output = pipeline.clone(
            args.source,
            args.output,
            stages=args.stages,
            colors=colors
        )
        print(f"\nOutput: {output}")

    elif args.command == 'list':
        templates = pipeline.list_templates(args.type)

        if not templates:
            print("No templates found")
        else:
            print(f"\nFound {len(templates)} template(s):")
            for t in templates:
                name = t.get('name') or t.get('style_name', 'unknown')
                tid = t.get('id', 'unknown')
                ttype = t.get('template_type', 'unknown')
                stages = t.get('stage_count', '?')
                print(f"  {tid}: {name} ({ttype}, {stages} stages)")


if __name__ == "__main__":
    main()
