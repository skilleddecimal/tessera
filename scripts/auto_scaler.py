#!/usr/bin/env python3
"""
Auto Scaler - Fully Automatic Template Scaling System

Main orchestrator that:
1. Analyzes any PPTX template to detect repeating patterns
2. Understands geometric relationships
3. Infers scaling rules
4. Generates scaled versions with perfect visual fidelity
"""

import argparse
import math
import sys
from copy import deepcopy
from pathlib import Path
from typing import List, Dict, Optional, Tuple

from pptx import Presentation
from pptx.util import Emu
from lxml import etree

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from pattern_detector import PatternDetector, ShapeGroup
from geometry_analyzer import GeometryAnalyzer, GeometryAnalysis
from rule_inferencer import RuleInferencer, ScalingRules, ScalingMethod
from shape_transformer import ShapeTransformer
from layout_descriptor import (
    LayoutDescriptor, learn as ld_learn, generate as ld_generate,
    find_parent_group, find_repeating_structure, detect_unit_tag
)
from repeat_family_detector import (
    detect_families, compute_family_target_count, scale_companion_family,
    extract_stage_positions
)
from radial_engine import find_radial_infographic, generate_radial

# OOXML namespaces
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}


def _extract_one_pos(el):
    """Extract position {x, y, cx, cy, midx, midy} from a single element."""
    A = NS['a']
    P = NS['p']
    for tag_prefix in ('{%s}grpSpPr' % P, '{%s}spPr' % P, '{%s}spPr' % A):
        xfrm = el.find('%s/{%s}xfrm' % (tag_prefix, A))
        if xfrm is not None:
            off = xfrm.find('{%s}off' % A)
            ext = xfrm.find('{%s}ext' % A)
            if off is not None and ext is not None:
                x = int(off.get('x', 0))
                y = int(off.get('y', 0))
                cx = int(ext.get('cx', 0))
                cy = int(ext.get('cy', 0))
                return {
                    'x': x, 'y': y, 'cx': cx, 'cy': cy,
                    'midx': x + cx // 2, 'midy': y + cy // 2,
                }
    return None


class AutoScaler:
    """
    Fully automatic template scaling system.

    Takes any PPTX template and scales repeating elements to a target count
    while preserving all visual styling.
    """

    def __init__(self, pptx_path: str, verbose: bool = False):
        """
        Initialize with a template PPTX file.

        Args:
            pptx_path: Path to the source PPTX template
            verbose: Print detailed progress information
        """
        self.pptx_path = Path(pptx_path)
        self.verbose = verbose

        # Load presentation
        self.prs = Presentation(str(self.pptx_path))
        self.slide_width = self.prs.slide_width
        self.slide_height = self.prs.slide_height

        # Initialize components
        self.detector = PatternDetector(presentation=self.prs)
        self.geo_analyzer = GeometryAnalyzer(
            slide_width=self.slide_width,
            slide_height=self.slide_height
        )
        self.inferencer = RuleInferencer(
            slide_width=self.slide_width,
            slide_height=self.slide_height
        )
        self.transformer = ShapeTransformer(
            slide_width=self.slide_width,
            slide_height=self.slide_height
        )

        # Analysis results
        self.groups: List[ShapeGroup] = []
        self.analyses: List[GeometryAnalysis] = []
        self.rules_list: List[ScalingRules] = []

    def analyze(self, slide_index: int = 0) -> Dict:
        """
        Analyze the template to understand its structure.

        Args:
            slide_index: Which slide to analyze (default: first)

        Returns:
            Analysis summary dictionary
        """
        if self.verbose:
            print(f"Analyzing template: {self.pptx_path}")
            print(f"  Slide size: {self.slide_width} x {self.slide_height} EMU")

        # Detect patterns (this also detects envelope if available)
        self.groups = self.detector.detect_patterns(slide_index)
        envelope = self.detector.envelope

        if self.verbose:
            print(f"  Found {len(self.groups)} pattern group(s)")
            if envelope:
                print(f"  Found envelope: \"{envelope.name}\"")
                print(f"    First width: {envelope.first_stage_width:,}")
                print(f"    Last width: {envelope.last_stage_width:,}")
                print(f"    Taper ratio: {envelope.taper_ratio:.3f}")
                if envelope.outer_contour:
                    print(f"    Using BOUNDING BOX contour (correct geometry)")
                    print(f"    True top width: {envelope.outer_contour.top_width:,}")
                    print(f"    True bottom width: {envelope.outer_contour.bottom_width:,}")
                if envelope.main_shells:
                    print(f"    Found {len(envelope.main_shells)} main shell shapes")

        # Update geometry analyzer with envelope
        self.geo_analyzer.envelope = envelope

        # Analyze each group
        self.analyses = []
        self.rules_list = []

        for i, group in enumerate(self.groups):
            if self.verbose:
                print(f"\n  Group {i + 1}: {group.pattern_type}")
                print(f"    Shapes: {len(group.shapes)}")
                print(f"    Axis: {group.axis}")

            analysis = self.geo_analyzer.analyze_group(group)
            self.analyses.append(analysis)

            rules = self.inferencer.infer_rules(analysis)
            self.rules_list.append(rules)

            if self.verbose:
                print(f"    Method: {rules.method.value}")
                print(f"    Taper: {rules.taper_mode.value}")
                if analysis.progression.is_tapered:
                    print(f"    Width scale: {analysis.progression.width_scale:.3f}")
                if getattr(rules, 'uses_bounding_box_contour', False):
                    print(f"    Using bounding box contour: Yes")
                    print(f"    Geometry preservation mode: {getattr(rules, 'transform_bounds_only', True)}")

        return self._get_analysis_summary()

    def scale(
        self,
        target_count: int,
        output_path: str,
        slide_index: int = 0,
        labels: List[str] = None,
        colors: List[str] = None,
        group_index: int = 0
    ) -> str:
        """
        Scale the template to target count and save.

        Args:
            target_count: Number of elements to generate
            output_path: Path for output PPTX file
            slide_index: Which slide to scale
            labels: Optional labels for each element
            colors: Optional colors (hex codes without #)
            group_index: Which pattern group to scale (if multiple)

        Returns:
            Path to the generated file
        """
        # Analyze if not already done
        if not self.groups:
            self.analyze(slide_index)

        if not self.groups:
            raise ValueError("No repeating patterns found in template")

        if group_index >= len(self.groups):
            raise ValueError(f"Group index {group_index} out of range (found {len(self.groups)} groups)")

        if self.verbose:
            print(f"\nScaling group {group_index} to {target_count} elements...")

        # Get the rules for this group
        rules = self.rules_list[group_index]
        analysis = self.analyses[group_index]

        # Calculate dimensions
        dimensions = self.inferencer.calculate_target_dimensions(rules, target_count)

        # Generate stage names
        stage_names = labels if labels else [f'Stage {i + 1}' for i in range(target_count)]

        # Transform shapes
        xml_outputs = self.transformer.transform(rules, dimensions, stage_names)

        if self.verbose:
            print(f"  Generated {len(xml_outputs)} shape XML blobs")

        # Build the output PPTX
        output_prs = self._build_pptx(
            xml_outputs,
            dimensions,
            rules,
            slide_index,
            colors
        )

        # Save
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_prs.save(str(output_path))

        if self.verbose:
            print(f"\nSaved to: {output_path}")

        return str(output_path)

    def scale_by_cloning(
        self,
        target_count: int,
        output_path: str,
        slide_index: int = 0,
        labels: List[str] = None,
        colors: List[str] = None,
    ) -> str:
        """
        Scale the funnel by cloning/removing stage sub-groups within the parent group.

        Instead of transforming path vertices, this method:
        1. Clones the entire parent group (preserving nested structure)
        2. Adds or removes stage sub-groups
        3. Repositions each stage (off/ext only)
        4. Lets PowerPoint handle path rendering via coordinate transforms

        No path vertices are modified — only group-level transforms.
        """
        # Ensure analysis is done
        if not self.groups:
            self.analyze(slide_index)

        source_slide = self.prs.slides[slide_index]
        sp_tree = source_slide._element.find(
            '{%s}cSld/{%s}spTree' % (NS['p'], NS['p'])
        )

        # Find the parent funnel group (the one with sub-groups)
        parent_grp = None
        parent_grp_idx = None
        for idx, top_el in enumerate(sp_tree):
            tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
            if tag != 'grpSp':
                continue
            sub_groups = top_el.findall('{%s}grpSp' % NS['p'])
            if sub_groups and len(sub_groups) >= 2:
                parent_grp = top_el
                parent_grp_idx = idx
                break

        if parent_grp is None:
            raise ValueError("No nested group structure found in template")

        # Extract source stage sub-groups and their geometry
        source_stages = parent_grp.findall('{%s}grpSp' % NS['p'])
        source_count = len(source_stages)

        # Get parent group transform
        p_xfrm = parent_grp.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        p_off = p_xfrm.find('{%s}off' % NS['a'])
        p_ext = p_xfrm.find('{%s}ext' % NS['a'])
        p_ch_off = p_xfrm.find('{%s}chOff' % NS['a'])
        p_ch_ext = p_xfrm.find('{%s}chExt' % NS['a'])

        parent_x = int(p_off.get('x'))
        parent_y = int(p_off.get('y'))
        parent_cx = int(p_ext.get('cx'))
        parent_cy = int(p_ext.get('cy'))

        # Extract source stage info
        stage_info = []
        for sg in source_stages:
            sg_xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
            sg_off = sg_xfrm.find('{%s}off' % NS['a'])
            sg_ext = sg_xfrm.find('{%s}ext' % NS['a'])
            sg_ch_off = sg_xfrm.find('{%s}chOff' % NS['a'])
            sg_ch_ext = sg_xfrm.find('{%s}chExt' % NS['a'])
            stage_info.append({
                'x': int(sg_off.get('x')), 'y': int(sg_off.get('y')),
                'cx': int(sg_ext.get('cx')), 'cy': int(sg_ext.get('cy')),
                'ch_x': int(sg_ch_off.get('x')), 'ch_y': int(sg_ch_off.get('y')),
                'ch_cx': int(sg_ch_ext.get('cx')), 'ch_cy': int(sg_ch_ext.get('cy')),
            })

        if self.verbose:
            print(f"\nClone-based scaling: {source_count} stages -> {target_count} stages")
            for i, si in enumerate(stage_info):
                print(f"  Source stage {i+1}: pos=({si['x']:,}, {si['y']:,}) size=({si['cx']:,} x {si['cy']:,})")

        # Calculate target stage geometry
        first_width = stage_info[0]['cx']

        # Use the outer contour's true bottom width if available
        last_width = stage_info[-1]['cx']  # fallback
        envelope = getattr(self.detector, 'envelope', None)
        if envelope and envelope.outer_contour and envelope.outer_contour.bottom_width > 0:
            last_width = envelope.outer_contour.bottom_width
            if self.verbose:
                print(f"  Using outer contour bottom width: {last_width:,}")

        # Analyze source stage structure to replicate height pattern
        # Source has a thin "lid" (stage 1) followed by taller body stages
        # Detect the lid: stage 1 is typically much shorter than others
        source_heights = [si['cy'] for si in stage_info]
        avg_body_height = sum(source_heights[1:]) / len(source_heights[1:]) if len(source_heights) > 1 else source_heights[0]
        lid_ratio = source_heights[0] / avg_body_height  # e.g. 0.6 if lid is 60% of body height

        # Detect width taper pattern: source may have N leading full-width stages
        # before taper begins (e.g. stages 1&2 are same width)
        full_width_count = 1
        for i in range(1, source_count):
            if abs(stage_info[i]['cx'] - first_width) < first_width * 0.02:  # within 2%
                full_width_count += 1
            else:
                break

        # Scale the full-width-leading pattern to target count
        # Keep the same proportion of full-width stages
        full_width_fraction = full_width_count / source_count
        target_full_width = max(1, round(full_width_fraction * target_count))
        target_taper_count = target_count - target_full_width  # stages that taper

        if self.verbose:
            print(f"  Source: {full_width_count} full-width stages, lid_ratio={lid_ratio:.2f}")
            print(f"  Target: {target_full_width} full-width + {target_taper_count} tapering")

        # Build target widths: full-width stages then geometric taper
        target_widths = [first_width] * target_full_width
        if target_taper_count > 0:
            if target_taper_count > 1:
                taper_ratio = (last_width / first_width) ** (1 / target_taper_count)
            else:
                taper_ratio = last_width / first_width
            for j in range(1, target_taper_count + 1):
                target_widths.append(int(first_width * (taper_ratio ** j)))

        # Center X for all stages (same as source)
        center_x = stage_info[0]['x'] + stage_info[0]['cx'] // 2

        # Y distribution: keep same top and bottom, redistribute
        top_y = stage_info[0]['y']
        bottom_y = stage_info[-1]['y'] + stage_info[-1]['cy']
        total_height = bottom_y - top_y

        # Source stages overlap — measure the overlap pattern
        source_overlaps = []
        for i in range(len(stage_info) - 1):
            curr_bottom = stage_info[i]['y'] + stage_info[i]['cy']
            next_top = stage_info[i + 1]['y']
            source_overlaps.append(curr_bottom - next_top)

        # Average overlap ratio (overlap / body_stage_height)
        # Use body stages (not lid) for overlap ratio
        avg_overlap_ratio = 0
        if source_overlaps:
            ratios = [o / stage_info[i + 1]['cy'] for i, o in enumerate(source_overlaps)]
            avg_overlap_ratio = sum(ratios) / len(ratios)

        # Calculate body stage height, accounting for the lid being shorter
        # total_height = lid_h + (N-1)*body_h - (N-1)*overlap
        # total_height = lid_ratio*body_h + (N-1)*body_h - (N-1)*overlap_ratio*body_h
        # total_height = body_h * (lid_ratio + (N-1) - (N-1)*overlap_ratio)
        # total_height = body_h * (lid_ratio + (N-1)*(1 - overlap_ratio))
        body_stages = target_count - 1
        if body_stages > 0:
            denominator = lid_ratio + body_stages * (1 - avg_overlap_ratio)
        else:
            denominator = 1
        body_height = int(total_height / denominator)
        lid_height = int(body_height * lid_ratio)
        overlap = int(body_height * avg_overlap_ratio)

        # Calculate Y positions for each target stage
        target_stages = []
        for i in range(target_count):
            w = target_widths[i]
            x = center_x - w // 2
            if i == 0:
                y = top_y
                h = lid_height
            else:
                y = top_y + lid_height + (i - 1) * (body_height - overlap) - overlap
                h = body_height
            target_stages.append({'x': x, 'y': y, 'cx': w, 'cy': h})

        if self.verbose:
            print(f"\n  Target stages (overlap={overlap:,}, lid_h={lid_height:,}, body_h={body_height:,}):")
            for i, ts in enumerate(target_stages):
                print(f"    Stage {i+1}: pos=({ts['x']:,}, {ts['y']:,}) size=({ts['cx']:,} x {ts['cy']:,})")

        # Now build the output
        # Clone the entire parent group
        new_parent = deepcopy(parent_grp)

        # Remove all existing stage sub-groups from clone
        old_stages = new_parent.findall('{%s}grpSp' % NS['p'])
        for old_sg in old_stages:
            new_parent.remove(old_sg)

        # Remove old label shapes (direct sp children)
        old_labels = new_parent.findall('{%s}sp' % NS['p'])
        for old_lbl in old_labels:
            new_parent.remove(old_lbl)

        # Add target stages by cloning from source
        # Stage 0 is always the lid (clone from source stage 0)
        # Body stages (1+) pick best match from source body stages (1+)
        for i in range(target_count):
            ts = target_stages[i]

            if i == 0:
                # Lid: always clone from source stage 0
                best_src = 0
            else:
                # Body stages: match against source body stages only (index 1+)
                best_src = min(range(1, source_count),
                               key=lambda j: abs(stage_info[j]['cx'] - ts['cx']))

            # Clone the source stage sub-group
            new_stage = deepcopy(source_stages[best_src])

            # Update the sub-group's transform
            sg_xfrm = new_stage.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
            sg_off = sg_xfrm.find('{%s}off' % NS['a'])
            sg_ext = sg_xfrm.find('{%s}ext' % NS['a'])

            sg_off.set('x', str(ts['x']))
            sg_off.set('y', str(ts['y']))
            sg_ext.set('cx', str(ts['cx']))
            sg_ext.set('cy', str(ts['cy']))

            # chOff/chExt stay as-is — PowerPoint will scale
            # the paths via the ext/chExt ratio automatically

            new_parent.append(new_stage)

        # Update parent group extent to encompass all stages
        new_bottom = target_stages[-1]['y'] + target_stages[-1]['cy']
        new_parent_cy = new_bottom - parent_y

        np_xfrm = new_parent.find('{%s}grpSpPr/{%s}xfrm' % (NS['p'], NS['a']))
        np_ext = np_xfrm.find('{%s}ext' % NS['a'])
        np_ch_ext = np_xfrm.find('{%s}chExt' % NS['a'])
        np_ext.set('cy', str(new_parent_cy))
        np_ch_ext.set('cy', str(new_parent_cy))

        # Build output PPTX
        output_prs = Presentation()
        output_prs.slide_width = self.slide_width
        output_prs.slide_height = self.slide_height
        blank_layout = output_prs.slide_layouts[6]
        out_slide = output_prs.slides.add_slide(blank_layout)
        out_sp_tree = out_slide.shapes._spTree

        # Copy ALL elements from source slide, replacing the parent group
        for top_el in sp_tree:
            tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
            if tag in ('nvGrpSpPr', 'grpSpPr'):
                continue  # Skip spTree's own properties (already in output)

            if top_el is parent_grp:
                # Replace with our modified version
                out_sp_tree.append(new_parent)
            else:
                # Copy as-is
                out_sp_tree.append(deepcopy(top_el))

        # Save
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_prs.save(str(output_path))

        if self.verbose:
            print(f"\nSaved to: {output_path}")

        return str(output_path)

    def scale_by_descriptor(
        self,
        target_count: int,
        output_path: str,
        slide_index: int = 0,
        save_descriptor: str = None,
        load_descriptor: str = None,
    ) -> str:
        """
        Scale using the shape-agnostic LayoutDescriptor system.

        This is the generalized replacement for scale_by_cloning().
        It learns layout rules from the template, then generates any count.
        """
        # Ensure analysis is done (for envelope detection)
        if not self.groups:
            self.analyze(slide_index)

        source_slide = self.prs.slides[slide_index]
        sp_tree = source_slide._element.find(
            '{%s}cSld/{%s}spTree' % (NS['p'], NS['p'])
        )

        # Find repeating structure (supports both real wrapper groups and
        # top-level sibling groups via virtual wrapper)
        parent_grp, is_virtual, original_elements = find_repeating_structure(sp_tree)

        if load_descriptor:
            # Load pre-computed descriptor
            desc = LayoutDescriptor.from_json(load_descriptor)
            if self.verbose:
                print(f"Loaded descriptor from {load_descriptor}")
        else:
            if parent_grp is None:
                raise ValueError("No repeating group structure found in template")

            # Get envelope bottom width if available
            envelope_bottom = 0
            envelope = getattr(self.detector, 'envelope', None)
            if envelope and envelope.outer_contour and envelope.outer_contour.bottom_width > 0:
                envelope_bottom = envelope.outer_contour.bottom_width

            # Learn the descriptor
            desc = ld_learn(
                parent_grp,
                source_template=str(self.pptx_path),
                source_slide=slide_index,
                envelope_bottom_width=envelope_bottom,
                verbose=self.verbose,
            )

        if save_descriptor:
            desc.to_json(save_descriptor)
            if self.verbose:
                print(f"Saved descriptor to {save_descriptor}")

        # Get source units for generation
        if desc.unit_tag == "grpSp":
            source_units = parent_grp.findall('{%s}grpSp' % NS['p'])
        else:
            source_units = parent_grp.findall('{%s}sp' % NS['p'])

        if self.verbose:
            print(f"\nDescriptor-based scaling: {desc.source_unit_count} -> {target_count} units")
            if is_virtual:
                print(f"  Virtual wrapper: {len(original_elements)} top-level stage groups")
            if desc.is_opaque:
                print(f"  Opaque mode: non-identity transforms detected")

        # Generate
        new_parent = ld_generate(
            desc, target_count, source_units, parent_grp,
            verbose=self.verbose,
        )

        # --- Extract stage positions for companion anchoring ---
        # Use the actual source units (the elements that were learned/generated),
        # not all wrapper children (which may include icons, labels, etc.)
        source_stage_pos = [
            _extract_one_pos(u) for u in source_units
        ]
        source_stage_pos = [p for p in source_stage_pos if p is not None]

        # Extract generated unit positions from new_parent
        gen_tag = '{%s}%s' % (NS['p'], desc.unit_tag) if desc.unit_tag else None
        target_stage_pos = []
        if new_parent is not None and gen_tag:
            for child in new_parent:
                if child.tag == gen_tag:
                    p = _extract_one_pos(child)
                    if p:
                        target_stage_pos.append(p)

        if self.verbose and source_stage_pos:
            print(f"\n  Stage positions: {len(source_stage_pos)} source -> "
                  f"{len(target_stage_pos)} target")

        # --- Radial infographic detection and generation ---
        # Circular infographics use custom Bezier freeform geometry arranged
        # in a ring. Detect BEFORE companion families so radial elements can
        # be excluded from companion processing.
        radial_result = None
        if desc.axis not in ('vertical', 'horizontal'):
            radial_result = find_radial_infographic(sp_tree, verbose=self.verbose)
        elif self.verbose:
            print(f"\n  Skipping radial detection: descriptor axis={desc.axis}")
        radial_container = None
        radial_source_els = []
        radial_generated_els = []

        if radial_result is not None:
            radial_layout, radial_container = radial_result
            pattern_label = getattr(radial_layout, 'pattern', 'B')
            if self.verbose:
                print(f"\n  Radial infographic detected: {radial_layout.n_sectors} sectors, "
                      f"pattern {pattern_label}, "
                      f"{'in group' if radial_layout.is_group else 'top-level'}")
            radial_source_els = [s.element for s in radial_layout.shapes]
            # For Pattern A, also include step groups as source elements
            if pattern_label == 'A':
                radial_source_els.extend(radial_layout.step_groups)
            # Generate transformed radial shapes for target count
            radial_generated_els = generate_radial(
                radial_layout, target_count, verbose=self.verbose
            )

        # --- Multi-family detection and scaling ---
        # Detect all repeat families (companions to the primary family).
        # Pass the layout descriptor's unit count as override_n so the
        # family detector classifies relationships correctly (e.g., a family
        # of 2 in a 4-stage template is N/2, not 1:1).
        source_n = len(desc.units)
        family_analysis = detect_families(
            sp_tree, verbose=self.verbose, override_n=source_n
        )

        # Build companion replacement list (checked via `is` identity, not id())
        companion_replacements = []  # list of {first, rest, generated, inserted}

        if family_analysis.consensus_n > 0 and len(family_analysis.families) > 1:
            # Build list of elements that belong to the primary structure
            # (handled by find_repeating_structure + learn/generate).
            # IMPORTANT: Use `is` identity checks, NOT id() — lxml proxy
            # objects reuse id() values across different elements.
            primary_structure_els = []
            if is_virtual:
                primary_structure_els = list(original_elements)
            elif parent_grp is not None:
                primary_structure_els = list(parent_grp)

            # Scale each companion family
            for fam in family_analysis.families:
                # Skip families whose elements are inside the primary structure
                overlaps_primary = any(
                    any(el is prim for prim in primary_structure_els)
                    for el in fam.elements
                )
                if overlaps_primary:
                    if self.verbose:
                        print(f"  Skipping family {fam.family_id} "
                              f"({fam.signature.tag} x{fam.count}): "
                              f"overlaps primary structure")
                    continue

                # Skip families whose elements are part of the radial infographic
                # (these are handled by the radial engine, not companion scaling).
                # Check both the individual freeform shapes AND the container group.
                overlaps_radial = False
                if radial_source_els or radial_container is not None:
                    for el in fam.elements:
                        if any(el is rad for rad in radial_source_els):
                            overlaps_radial = True
                            break
                        if radial_container is not None and el is radial_container:
                            overlaps_radial = True
                            break
                if overlaps_radial:
                    if self.verbose:
                        print(f"  Skipping family {fam.family_id} "
                              f"({fam.signature.tag} x{fam.count}): "
                              f"part of radial infographic")
                    continue

                fam_target = compute_family_target_count(fam, target_count)
                if self.verbose:
                    print(f"  Companion family: {fam.signature.tag} x{fam.count} "
                          f"({fam.relationship}) -> {fam_target}")

                generated = scale_companion_family(
                    fam, fam_target,
                    source_stage_pos=source_stage_pos,
                    target_stage_pos=target_stage_pos,
                    verbose=self.verbose,
                )

                # Store replacement: first element gets the generated set,
                # rest are marked for skip. Using element references directly
                # (checked via `is`) instead of id() due to lxml proxy issues.
                companion_replacements.append({
                    'first': fam.elements[0],
                    'rest': fam.elements[1:],
                    'generated': generated,
                    'inserted': False,
                })

        # Build output PPTX
        output_prs = Presentation()
        output_prs.slide_width = self.slide_width
        output_prs.slide_height = self.slide_height

        # Copy theme from source so scheme colors (accent1, accent2, etc.)
        # resolve to the correct actual colors.
        self._copy_theme(self.prs, output_prs)

        blank_layout = output_prs.slide_layouts[6]
        out_slide = output_prs.slides.add_slide(blank_layout)
        out_sp_tree = out_slide.shapes._spTree

        # Copy slide relationships (images, embedded objects) from source
        source_slide_obj = self.prs.slides[slide_index]
        self._copy_slide_rels(source_slide_obj, out_slide)

        # Helper: check if element is a companion family member (using `is`)
        def _check_companion(el):
            """Returns ('first', replacement) or ('skip',) or None."""
            for rep in companion_replacements:
                if el is rep['first']:
                    return 'first', rep
                if any(el is r for r in rep['rest']):
                    return 'skip', rep
            return None

        def _recompute_group_bounds(grp_el):
            """Recompute a group's chOff/chExt and off/ext to encompass all sp children."""
            A = NS['a']
            P = NS['p']
            min_x, min_y = float('inf'), float('inf')
            max_x, max_y = float('-inf'), float('-inf')
            found = False
            for c in grp_el:
                ctag = c.tag.split('}')[-1] if '}' in c.tag else c.tag
                if ctag != 'sp':
                    continue
                for prefix in ('{%s}spPr' % P, '{%s}spPr' % A):
                    xfrm = c.find('%s/{%s}xfrm' % (prefix, A))
                    if xfrm is not None:
                        off = xfrm.find('{%s}off' % A)
                        ext = xfrm.find('{%s}ext' % A)
                        if off is not None and ext is not None:
                            cx = int(off.get('x', 0))
                            cy = int(off.get('y', 0))
                            cw = int(ext.get('cx', 0))
                            ch = int(ext.get('cy', 0))
                            min_x = min(min_x, cx)
                            min_y = min(min_y, cy)
                            max_x = max(max_x, cx + cw)
                            max_y = max(max_y, cy + ch)
                            found = True
                        break
            if not found:
                return
            child_w = max_x - min_x
            child_h = max_y - min_y
            # Update grpSpPr xfrm
            grpSpPr = grp_el.find('{%s}grpSpPr' % P)
            if grpSpPr is None:
                return
            xfrm = grpSpPr.find('{%s}xfrm' % A)
            if xfrm is None:
                return
            ch_off = xfrm.find('{%s}chOff' % A)
            ch_ext = xfrm.find('{%s}chExt' % A)
            off_el = xfrm.find('{%s}off' % A)
            ext_el = xfrm.find('{%s}ext' % A)
            if all(e is not None for e in [ch_off, ch_ext, off_el, ext_el]):
                # Get original off/chOff relationship to preserve scaling
                old_ch_off_x = int(ch_off.get('x', 0))
                old_ch_off_y = int(ch_off.get('y', 0))
                old_ch_ext_cx = int(ch_ext.get('cx', 1))
                old_ch_ext_cy = int(ch_ext.get('cy', 1))
                old_off_x = int(off_el.get('x', 0))
                old_off_y = int(off_el.get('y', 0))
                old_ext_cx = int(ext_el.get('cx', 1))
                old_ext_cy = int(ext_el.get('cy', 1))
                # Compute scale factor between child and outer space
                sx = old_ext_cx / old_ch_ext_cx if old_ch_ext_cx else 1.0
                sy = old_ext_cy / old_ch_ext_cy if old_ch_ext_cy else 1.0
                # Update child offset/extent
                ch_off.set('x', str(min_x))
                ch_off.set('y', str(min_y))
                ch_ext.set('cx', str(child_w))
                ch_ext.set('cy', str(child_h))
                # Update outer offset/extent proportionally
                new_ext_cx = int(child_w * sx)
                new_ext_cy = int(child_h * sy)
                # Shift outer position to keep the center stable
                old_center_x = old_off_x + old_ext_cx // 2
                old_center_y = old_off_y + old_ext_cy // 2
                off_el.set('x', str(old_center_x - new_ext_cx // 2))
                off_el.set('y', str(old_center_y - new_ext_cy // 2))
                ext_el.set('cx', str(new_ext_cx))
                ext_el.set('cy', str(new_ext_cy))

        # Helper: check if element is part of the radial infographic
        radial_inserted = False

        def _check_radial(el):
            """If el is a radial element, insert generated radial shapes. Returns True if handled."""
            nonlocal radial_inserted
            if radial_container is None:
                return False

            if radial_layout.is_group and el is radial_container:
                if not radial_inserted:
                    radial_inserted = True
                    if radial_generated_els:
                        # Pattern A: generated elements are step grpSp — wrap in container
                        # Pattern B: generated elements are sp — wrap in container
                        is_pattern_a = getattr(radial_layout, 'pattern', 'B') == 'A'

                        # Build a new group with the same wrapper as the original
                        new_grp = deepcopy(radial_container)
                        # Remove content children (sp AND grpSp) but keep nvGrpSpPr/grpSpPr
                        to_remove = [c for c in new_grp
                                     if (c.tag.split('}')[-1] if '}' in c.tag else c.tag)
                                     in ('sp', 'grpSp', 'pic', 'cxnSp')]
                        for c in to_remove:
                            new_grp.remove(c)
                        # Add the generated shapes/groups
                        for gen_el in radial_generated_els:
                            new_grp.append(gen_el)
                        # Recompute group bounds to encompass all children
                        _recompute_group_bounds(new_grp)
                        out_sp_tree.append(new_grp)
                    else:
                        out_sp_tree.append(deepcopy(radial_container))
                return True

            if not radial_layout.is_group:
                # Top-level radial shapes
                if any(el is src for src in radial_source_els):
                    if not radial_inserted:
                        radial_inserted = True
                        if radial_generated_els:
                            for gen_el in radial_generated_els:
                                out_sp_tree.append(gen_el)
                        else:
                            for src in radial_source_els:
                                out_sp_tree.append(deepcopy(src))
                    return True

            return False

        if is_virtual:
            # Virtual wrapper: extract generated units and insert them
            # directly into sp_tree, replacing the original stage groups.
            generated_units = [
                u for u in new_parent
                if (u.tag.split('}')[-1] if '}' in u.tag else u.tag)
                not in ('nvGrpSpPr', 'grpSpPr')
            ]
            inserted = False

            for top_el in sp_tree:
                tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
                if tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue

                # Check if this is a radial infographic element
                if _check_radial(top_el):
                    continue

                # Check if this is a companion family element
                comp = _check_companion(top_el)
                if comp is not None:
                    action = comp[0]
                    if action == 'first':
                        rep = comp[1]
                        if not rep['inserted']:
                            rep['inserted'] = True
                            for gen_el in rep['generated']:
                                out_sp_tree.append(gen_el)
                    # 'skip' or already-inserted 'first': skip the original
                    continue

                # Check if this is one of the original stage groups
                is_stage = any(top_el is orig for orig in original_elements)
                if is_stage:
                    if not inserted:
                        inserted = True
                        for gu in generated_units:
                            out_sp_tree.append(gu)
                    continue
                else:
                    out_sp_tree.append(deepcopy(top_el))
        else:
            # Real parent group: replace it in the output
            for top_el in sp_tree:
                tag = top_el.tag.split('}')[-1] if '}' in top_el.tag else top_el.tag
                if tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue

                # Check if this is a radial infographic element
                if _check_radial(top_el):
                    continue

                # Check if this is a companion family element
                comp = _check_companion(top_el)
                if comp is not None:
                    action = comp[0]
                    if action == 'first':
                        rep = comp[1]
                        if not rep['inserted']:
                            rep['inserted'] = True
                            for gen_el in rep['generated']:
                                out_sp_tree.append(gen_el)
                    continue

                if top_el is parent_grp:
                    out_sp_tree.append(new_parent)
                else:
                    out_sp_tree.append(deepcopy(top_el))

        # Save
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_prs.save(str(output_path))

        if self.verbose:
            print(f"\nSaved to: {output_path}")

        return str(output_path)

    def _build_pptx(
        self,
        xml_outputs: List[str],
        dimensions: List[Dict],
        rules: ScalingRules,
        slide_index: int,
        colors: List[str] = None
    ) -> Presentation:
        """Build the output PPTX from transformed shapes."""

        # Create new presentation with same dimensions
        output_prs = Presentation()
        output_prs.slide_width = self.slide_width
        output_prs.slide_height = self.slide_height
        self._copy_theme(self.prs, output_prs)

        # Add blank slide
        blank_layout = output_prs.slide_layouts[6]  # Blank layout
        slide = output_prs.slides.add_slide(blank_layout)

        # Get the spTree (shape tree)
        sp_tree = slide.shapes._spTree

        # Copy non-repeating elements from source slide
        source_slide = self.prs.slides[slide_index]
        self._copy_fixed_elements(source_slide, sp_tree, rules)

        # Add transformed shapes
        for i, xml_str in enumerate(xml_outputs):
            shape_xml = etree.fromstring(xml_str)

            # Update colors if provided
            if colors:
                color_for_stage = colors[i % len(colors)] if colors else None
                if color_for_stage:
                    self.transformer.update_colors(shape_xml, [color_for_stage])

            # Ensure unique shape ID
            self._update_shape_id(shape_xml, 1000 + i)

            # Add to slide
            sp_tree.append(shape_xml)

        return output_prs

    def _copy_fixed_elements(
        self,
        source_slide,
        target_sp_tree,
        rules: ScalingRules
    ):
        """Copy non-repeating elements (title, decorative, etc.) from source."""

        # Get IDs of shapes in the repeating group
        repeating_ids = set()
        for shape in rules.source_shapes:
            repeating_ids.add(shape.shape_id)

        # Also exclude the envelope parent group if we have one
        envelope_id = None
        if self.detector.envelope:
            envelope_id = self.detector.envelope.parent_group.shape_id

        # Copy other shapes
        used_id = 100

        for shape in source_slide.shapes:
            # Skip shapes that are part of repeating pattern
            if shape.shape_id in repeating_ids:
                continue

            # Skip the envelope parent group (we're replacing its contents)
            if envelope_id and shape.shape_id == envelope_id:
                continue

            # Clone this shape
            shape_xml = etree.fromstring(
                etree.tostring(shape._element, encoding='unicode')
            )

            # Update ID
            self._update_shape_id(shape_xml, used_id)
            used_id += 1

            target_sp_tree.append(shape_xml)

    @staticmethod
    def _copy_slide_rels(src_slide, dst_slide):
        """Copy all relationships (images, etc.) from source slide to destination.

        When we deepcopy XML elements that contain r:embed references (images,
        embedded objects), the relationship parts must also be copied to the
        destination slide, otherwise PowerPoint reports a content error.

        IMPORTANT: We inject relationships directly into the internal _rels dict
        with the EXACT same rIds as the source, because deepcopied XML elements
        have hardcoded rId references (r:embed="rId3") that must match.
        python-pptx's relate_to() auto-generates new rIds which would mismatch.
        """
        from pptx.opc.package import _Relationship
        from pptx.opc.constants import RELATIONSHIP_TARGET_MODE as RTM

        src_part = src_slide.part
        dst_part = dst_slide.part

        # Access the internal _rels dict (lazyproperty-cached dict)
        dst_rels_dict = dst_part._rels._rels

        for rel in src_part.rels.values():
            # Skip the slideLayout relationship (already set up by python-pptx)
            if 'slideLayout' in rel.reltype:
                continue
            # Skip if this rId already exists in destination
            if rel.rId in dst_rels_dict:
                continue
            try:
                if rel.is_external:
                    # External relationship (hyperlink, etc.)
                    target = rel.target_ref
                    target_mode = RTM.EXTERNAL
                else:
                    # Internal relationship (image, SVG, etc.)
                    target = rel.target_part
                    target_mode = RTM.INTERNAL
                # Inject with the EXACT same rId to match deepcopied XML refs
                dst_rels_dict[rel.rId] = _Relationship(
                    dst_part._partname.baseURI,
                    rel.rId,
                    rel.reltype,
                    target_mode,
                    target,
                )
            except Exception:
                pass

    @staticmethod
    def _copy_theme(src_prs, dst_prs):
        """Copy the theme from source presentation to destination.

        This ensures scheme colors (accent1, accent2, etc.) resolve to
        the same actual colors as the original template.
        """
        src_theme = None
        dst_theme = None
        for rel in src_prs.slide_masters[0].part.rels.values():
            if 'theme' in rel.reltype:
                src_theme = rel.target_part
                break
        for rel in dst_prs.slide_masters[0].part.rels.values():
            if 'theme' in rel.reltype:
                dst_theme = rel.target_part
                break
        if src_theme is not None and dst_theme is not None:
            dst_theme._blob = src_theme.blob

    def _update_shape_id(self, shape_xml: etree._Element, new_id: int):
        """Update the shape ID to avoid conflicts."""

        # Single shape
        nv_sp_pr = shape_xml.find('p:nvSpPr', NS)
        if nv_sp_pr is not None:
            c_nv_pr = nv_sp_pr.find('p:cNvPr', NS)
            if c_nv_pr is not None:
                c_nv_pr.set('id', str(new_id))
            return

        # Group
        nv_grp_sp_pr = shape_xml.find('p:nvGrpSpPr', NS)
        if nv_grp_sp_pr is not None:
            c_nv_pr = nv_grp_sp_pr.find('p:cNvPr', NS)
            if c_nv_pr is not None:
                c_nv_pr.set('id', str(new_id))

    def _get_analysis_summary(self) -> Dict:
        """Get a summary of the analysis results."""

        summary = {
            'template': str(self.pptx_path),
            'slide_width': self.slide_width,
            'slide_height': self.slide_height,
            'groups': []
        }

        for i, (group, analysis, rules) in enumerate(zip(
            self.groups, self.analyses, self.rules_list
        )):
            group_summary = {
                'index': i,
                'pattern_type': group.pattern_type,
                'shape_count': len(group.shapes),
                'axis': group.axis,
                'is_tapered': group.is_tapered,
                'scaling_method': rules.method.value,
                'taper_mode': rules.taper_mode.value,
                'shape_names': [s.name for s in group.shapes],
                'progression': {
                    'width_scale': analysis.progression.width_scale,
                    'gap': analysis.progression.gap,
                    'is_continuous': analysis.is_continuous
                }
            }
            summary['groups'].append(group_summary)

        return summary


def main():
    """CLI entry point."""

    parser = argparse.ArgumentParser(
        description="Fully automatic template scaling system"
    )
    parser.add_argument(
        'template',
        help='Path to source PPTX template'
    )
    parser.add_argument(
        '--stages', '-n',
        type=int,
        default=5,
        help='Target number of stages/elements (default: 5)'
    )
    parser.add_argument(
        '--output', '-o',
        help='Output file path (default: output/<template>_<stages>stage.pptx)'
    )
    parser.add_argument(
        '--slide',
        type=int,
        default=0,
        help='Slide index to process (default: 0)'
    )
    parser.add_argument(
        '--labels',
        help='Comma-separated labels for each stage'
    )
    parser.add_argument(
        '--colors',
        help='Comma-separated hex colors (without #)'
    )
    parser.add_argument(
        '--group',
        type=int,
        default=0,
        help='Pattern group index to scale (default: 0)'
    )
    parser.add_argument(
        '--clone',
        action='store_true',
        help='Use clone-based scaling (preserves all path geometry, no vertex transforms)'
    )
    parser.add_argument(
        '--descriptor',
        action='store_true',
        help='Use shape-agnostic LayoutDescriptor scaling (recommended)'
    )
    parser.add_argument(
        '--save-descriptor',
        help='Save learned descriptor to JSON file'
    )
    parser.add_argument(
        '--load-descriptor',
        help='Load pre-computed descriptor from JSON file'
    )
    parser.add_argument(
        '--analyze-only',
        action='store_true',
        help='Only analyze, do not generate output'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Print detailed progress'
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Output analysis as JSON'
    )

    args = parser.parse_args()

    # Parse labels and colors
    labels = args.labels.split(',') if args.labels else None
    colors = args.colors.split(',') if args.colors else None

    # Create auto scaler
    scaler = AutoScaler(args.template, verbose=args.verbose)

    # Analyze
    analysis = scaler.analyze(args.slide)

    if args.json:
        import json
        print(json.dumps(analysis, indent=2))
        return

    if args.analyze_only:
        print("\nAnalysis complete:")
        for group in analysis['groups']:
            print(f"\n  Group {group['index']}: {group['pattern_type']}")
            print(f"    Shapes: {group['shape_count']}")
            print(f"    Method: {group['scaling_method']}")
            print(f"    Continuous: {group['progression']['is_continuous']}")
        return

    # Generate output path if not specified
    if not args.output:
        template_name = Path(args.template).stem
        args.output = f"output/{template_name}_{args.stages}stage.pptx"

    # Scale and save
    try:
        if args.descriptor or args.load_descriptor:
            output_path = scaler.scale_by_descriptor(
                target_count=args.stages,
                output_path=args.output,
                slide_index=args.slide,
                save_descriptor=args.save_descriptor,
                load_descriptor=args.load_descriptor,
            )
        elif args.clone:
            output_path = scaler.scale_by_cloning(
                target_count=args.stages,
                output_path=args.output,
                slide_index=args.slide,
                labels=labels,
                colors=colors,
            )
        else:
            output_path = scaler.scale(
                target_count=args.stages,
                output_path=args.output,
                slide_index=args.slide,
                labels=labels,
                colors=colors,
                group_index=args.group
            )
        print(f"\nGenerated: {output_path}")

    except Exception as e:
        print(f"Error: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
