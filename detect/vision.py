"""Vision AI layer for independent semantic analysis.

Uses Gemini 2.5 to provide semantic context that geometric rules cannot:
- Stage ordering / reading direction
- Flow direction (clockwise, L→R, top→down)
- Element role classification (stage vs callout vs decorative vs title)
- Pattern type identification
- Max/min stage capacity estimation
- Composite stage identification (3D constructions)

True fusion architecture: vision runs INDEPENDENTLY (no rules context),
then its outputs feed into the standard pipeline:
1. Vision candidate injection (candidates.py)
2. Vision corroboration signal (scoring.py)
3. Vision-informed role classification (roles.py)
4. Vision generation hints (vision_reconcile.py)
"""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .types import DetectionResult, EnrichedDetectionResult, VisionHints


# ---------------------------------------------------------------------------
#  PPTX → Image conversion
# ---------------------------------------------------------------------------

_SOFFICE = r'C:\Program Files\LibreOffice\program\soffice.exe'


def pptx_slide_to_image(pptx_path: str, slide_index: int = 0) -> Optional[bytes]:
    """Convert a PPTX slide to a PNG image via LibreOffice headless.

    Args:
        pptx_path: Path to the PPTX file.
        slide_index: 0-based slide index (only 0 supported for direct PNG export).

    Returns:
        PNG bytes, or None if conversion failed.
    """
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            pptx_abs = str(Path(pptx_path).resolve())

            subprocess.run([
                _SOFFICE, '--headless',
                '--convert-to', 'png',
                '--outdir', tmp_dir,
                pptx_abs,
            ], check=True, capture_output=True, timeout=30)

            png_name = Path(pptx_path).stem + '.png'
            png_path = os.path.join(tmp_dir, png_name)

            if not os.path.exists(png_path):
                return None

            with open(png_path, 'rb') as f:
                return f.read()

    except Exception as e:
        print(f'LibreOffice conversion failed: {e}')
        return None


# ---------------------------------------------------------------------------
#  Vision analysis schema
# ---------------------------------------------------------------------------

# Lean detection schema — minimal state count for Gemini constraint limits.
# Generation hints (scale_rules, icon_catalog, style_variables, etc.) live in
# VISION_SCHEMA_GENERATION, requested in a separate call when needed.
VISION_SCHEMA = {
    "type": "object",
    "properties": {
        # --- Creator message (answered first) ---
        "creator_intent": {
            "type": "string",
            "description": "What is the creator trying to communicate with this slide? Describe the purpose in your own words."
        },
        "slide_message": {
            "type": "string",
            "description": "In one sentence, what message does this slide convey to the audience? What are the distinct ideas, steps, items, or concepts being presented?"
        },
        "slide_topic": {
            "type": "string",
            "description": "Subject/topic of the slide"
        },
        "slide_domain": {
            "type": "string",
            "description": "Domain: business, technology, education, marketing, science, or generic"
        },
        "slide_content_type": {
            "type": "string",
            "description": "Information type: process_flow, cycle, hierarchy, comparison, timeline, relationship, data_display, or generic_placeholder"
        },
        "has_real_content": {
            "type": "boolean",
            "description": "True if the slide has real meaningful text, False if placeholder/lorem ipsum"
        },

        # --- Core detection (derived from message) ---
        "infographic_detected": {
            "type": "boolean",
            "description": "Is there a recognizable infographic/diagram on this slide?"
        },
        "layout_description": {
            "type": "string",
            "description": "Brief description of the visual layout (1-2 sentences)"
        },
        "stage_count": {
            "type": "integer",
            "description": "How many distinct ideas, steps, or items is the creator presenting? Each one is a stage."
        },
        "pattern_type": {
            "type": "string",
            "enum": ["linear_horizontal", "linear_vertical", "radial",
                     "grid", "freeform", "unknown"],
            "description": "Spatial arrangement of the stages"
        },
        "flow_direction": {
            "type": "string",
            "enum": ["left_to_right", "right_to_left", "top_to_bottom",
                     "bottom_to_top", "clockwise", "counterclockwise",
                     "center_outward", "unknown"],
            "description": "Reading/flow direction of the stages"
        },
        "visual_hierarchy": {
            "type": "string",
            "description": "Stage size variation: equal, tapering, growing, emphasized_first, or emphasized_last"
        },
        "construction_technique": {
            "type": "string",
            "description": "How stages are visually constructed: flat_2d, layered_3d, gradient_3d, shadow_3d, isometric, nested, stacked, or unknown"
        },
        "shapes_per_stage": {
            "type": "integer",
            "description": "Distinct shapes/polygons making up ONE stage (1=simple, 2+=composite)"
        },
        "min_stages": {
            "type": "integer",
            "description": "Minimum stages this layout could spatially support"
        },
        "max_stages": {
            "type": "integer",
            "description": "Maximum stages before layout becomes too crowded"
        },
        "pattern_confidence": {
            "type": "integer",
            "description": "1-10: confidence in the pattern type"
        },
        "detection_quality_score": {
            "type": "integer",
            "description": "1-10: overall detection quality"
        },

        # --- Stage spatial mapping ---
        "stage_regions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer"},
                    "x_pct": {"type": "number"},
                    "y_pct": {"type": "number"},
                    "w_pct": {"type": "number"},
                    "h_pct": {"type": "number"}
                },
                "required": ["stage_n", "x_pct", "y_pct", "w_pct", "h_pct"]
            },
            "description": "Bounding box of each stage as % of slide (x_pct=left edge, y_pct=top edge, w_pct=width, h_pct=height). The box should encompass all visual elements that form that stage."
        },

        # --- Stage text content ---
        "stage_text_content": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer"},
                    "visible_text": {"type": "string"},
                    "stage_indicator": {"type": "string"},
                    "stage_role": {"type": "string"}
                },
                "required": ["stage_n", "visible_text"]
            },
            "description": "Text visible on or associated with each stage. stage_role = what this stage represents in the creator's message."
        },

        # --- Element map ---
        "companion_map": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "element_description": {"type": "string"},
                    "role": {"type": "string"},
                    "anchor_stage_n": {"type": "integer"},
                    "spatial_relation": {"type": "string"},
                    "criticality": {"type": "string"}
                },
                "required": ["element_description", "role", "anchor_stage_n"]
            },
            "description": "Every visual element that is NOT a stage. Describe each element's purpose in your own words (role). anchor_stage_n: 1-based stage number it relates to, 0 if it relates to the slide as a whole. spatial_relation: where it sits relative to its anchor (inside/above/below/left/right/overlapping/between/surrounding). criticality: essential (removing breaks comprehension), important (enhances understanding), decorative (purely visual)."
        },

        # --- Semantic ordering ---
        "semantic_stage_order": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Stage numbers (1-based) in correct LOGICAL order based on the creator's intended reading sequence"
        },
        "semantic_order_reasoning": {
            "type": "string",
            "description": "Why this is the correct logical order"
        },
        "semantic_order_confidence": {
            "type": "integer",
            "description": "1-10: confidence in semantic ordering"
        },
        "semantic_order_source": {
            "type": "string",
            "description": "What determined ordering: domain_knowledge, explicit_numbering, temporal_sequence, causal_chain, spatial_only, or indeterminate"
        },

        # --- Validation signals ---
        "semantic_min_stages": {
            "type": "integer",
            "description": "Minimum stages where the CONTENT still makes sense. Think meaning, not space."
        },
        "semantic_max_stages": {
            "type": "integer",
            "description": "Maximum stages before content becomes incoherent or diluted. Think meaning, not space."
        },
        "axis_validation": {
            "type": "string",
            "description": "Your independent assessment of the layout axis: horizontal, vertical, radial, grid, or freeform"
        },
        "grouping_quality": {
            "type": "integer",
            "description": "1-10: how clearly can a viewer distinguish the individual stages? 10=perfectly clear, 1=ambiguous"
        },
        "companion_consistency": {
            "type": "integer",
            "description": "1-10: do all stages have a consistent visual pattern? 10=every stage looks the same structurally, 1=stages are visually inconsistent"
        },

        # --- Generation hints ---
        "anchor_point": {
            "type": "string",
            "description": "What stays fixed during scaling (e.g. top_center, center, left_edge)"
        },
        "growth_direction": {
            "type": "string",
            "description": "Where new stages would be added: append_right, append_left, append_bottom, append_top, append_clockwise, append_counterclockwise, or extend_outward"
        }
    },
    "required": [
        "creator_intent", "slide_message",
        "infographic_detected", "layout_description", "stage_count",
        "pattern_type", "flow_direction", "shapes_per_stage",
        "min_stages", "max_stages", "pattern_confidence",
        "stage_regions", "stage_text_content",
        "slide_topic", "has_real_content",
        "semantic_stage_order", "semantic_order_confidence",
        "semantic_min_stages", "semantic_max_stages",
        "grouping_quality", "creator_intent"
    ]
}


# ---------------------------------------------------------------------------
#  Gemini vision call
# ---------------------------------------------------------------------------

def _load_api_key() -> str:
    """Load Gemini API key from .env file."""
    # Check environment first
    key = os.environ.get('GOOGLE_API_KEY', '')
    if key:
        return key

    # Try .env files
    for env_path in [
        Path(__file__).parent.parent / '.env',
        Path(__file__).parent.parent.parent / '.env',
    ]:
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if line.startswith('GOOGLE_API_KEY='):
                    return line.split('=', 1)[1].strip()

    raise RuntimeError('GOOGLE_API_KEY not found in environment or .env file')


_ANALYSIS_PROMPT = """Look at this PowerPoint slide image.

STEP 1 — UNDERSTAND THE MESSAGE (do this first):
What is the creator trying to communicate? What is the purpose of this slide?
List the distinct ideas, steps, items, or concepts being presented.
Each distinct idea the creator is communicating IS a stage — regardless of what
visual form it takes (it could be a shape, an arrow, a text label, a section
of a diagram, a row in a table, or any other visual element).

STEP 2 — COUNT THE STAGES:
Based on the distinct ideas you identified in Step 1, how many stages are there?
Do NOT count based on which shapes look the most prominent or which elements
are the largest. Count based on how many separate ideas/steps/items the
creator is presenting. If a shape or text labels an idea, that idea is a stage.

STEP 3 — MAP THE LAYOUT:
For each stage, identify WHERE it is on the slide (stage_regions as % of slide).
Determine the spatial pattern and flow direction.
If a 3D shape is built from multiple overlapping polygons, that is ONE stage.

STEP 4 — READ THE TEXT:
For each stage, read the exact text visible on or near it (stage_text_content).
Describe each stage's role in the creator's message (stage_role).

STEP 5 — MAP NON-STAGE ELEMENTS:
For every visual element that is NOT a stage, describe what it is and what
purpose it serves in the creator's message (companion_map). Use your own words
for the role — describe the element's purpose, not a category.
Identify which stage it relates to (anchor_stage_n, 1-based, 0 if global).
Rate criticality: essential (removing breaks comprehension), important
(enhances understanding), or decorative (purely visual).

STEP 6 — SEMANTIC ORDERING:
Determine the correct reading order of the stages based on the creator's
intended message flow. Use domain knowledge for natural sequences.
If placeholder text, set semantic_order_confidence low.

STEP 7 — VALIDATION:
Rate grouping_quality (1-10): how clearly can a viewer distinguish individual stages?
Rate companion_consistency (1-10): do stages have a consistent visual pattern?
Estimate min/max stages the layout could spatially support.
Estimate semantic min/max (how many stages make sense for this content).
Assess the layout axis independently (axis_validation).
Determine construction technique (flat_2d, layered_3d, etc.) and shapes per stage.

Return structured JSON matching the schema."""


def analyze_slide_independent(
    image_bytes: bytes,
    model: str = 'gemini-2.5-flash',
    provider: str = 'auto',
) -> Dict[str, Any]:
    """Analyze slide image INDEPENDENTLY — no rules context.

    This is the true fusion entry point. Vision sees ONLY the image and
    forms its own conclusions about stages, pattern, roles, and structure.
    No rules summary is provided — eliminating confirmation bias.

    Uses the multi-provider fallback chain (Gemini → Claude → GPT-4o)
    to ensure vision never fails due to a single provider's outage or
    rate limit.

    The output feeds into three pipeline integration points:
    1. stage_regions → inject_vision_candidate() in candidates.py
    2. stage_count + pattern_type → corroboration signal in scoring.py
    3. companion_map → vision_companion_map in roles.py classify_roles()

    Args:
        image_bytes: PNG image of the slide.
        model: Model to use (provider-specific, used when provider forced).
        provider: 'auto' for fallback chain, or force 'gemini'/'claude'/'gpt4o'.

    Returns:
        Parsed JSON response from the vision model. Includes '_provider'
        key indicating which provider succeeded.
    """
    from .vision_providers import analyze_with_fallback

    result, provider_name = analyze_with_fallback(
        image_bytes=image_bytes,
        schema=VISION_SCHEMA,
        prompt=_ANALYSIS_PROMPT,
        preferred_provider=provider,
    )

    # Tag which provider responded (for audit trail)
    result['_provider'] = provider_name
    return result


# ---------------------------------------------------------------------------
#  Layer 3: Generation hints — separate optional call
# ---------------------------------------------------------------------------

VISION_SCHEMA_GENERATION = {
    "type": "object",
    "properties": {
        "stage_dependencies": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer"},
                    "is_atomic": {"type": "boolean"},
                    "split_into": {"type": "string"},
                    "merge_with": {"type": "string"}
                },
                "required": ["stage_n", "is_atomic"]
            },
            "description": "Per-stage: is this stage atomic (can't be split) or can it be split/merged?"
        },
        "optimal_add_positions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "after_stage_n": {"type": "integer"},
                    "suggested_content": {"type": "string"},
                    "reasoning": {"type": "string"}
                },
                "required": ["after_stage_n"]
            },
            "description": "Best places to insert new stages (by priority)"
        },
        "optimal_remove_positions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer"},
                    "expendability": {"type": "integer"},
                    "reasoning": {"type": "string"}
                },
                "required": ["stage_n", "expendability"]
            },
            "description": "Most expendable stages for removal (expendability 1-10, 10=most expendable)"
        },
        "companion_scale_behavior": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "element_description": {"type": "string"},
                    "behavior": {"type": "string"},
                    "priority": {"type": "integer"}
                },
                "required": ["element_description", "behavior"]
            },
            "description": "Per-companion: behavior=replicate_per_stage/preserve_once/omit_if_crowded. priority=1-10 (10=keep at all costs)"
        },
        "spatial_density": {
            "type": "integer",
            "description": "1-10: how tightly packed is the current layout? 10=very dense, 1=lots of empty space"
        },
        "whitespace_available": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "position": {"type": "string"},
                    "x_pct": {"type": "number"},
                    "y_pct": {"type": "number"},
                    "w_pct": {"type": "number"},
                    "h_pct": {"type": "number"}
                },
                "required": ["position"]
            },
            "description": "Usable empty regions on the slide"
        },
        "layout_restructure_threshold": {
            "type": "integer",
            "description": "Stage count at which the layout would need to restructure (e.g. switch from 1 row to 2 rows)"
        },
        "envelope": {
            "type": "object",
            "properties": {
                "x_pct": {"type": "number"},
                "y_pct": {"type": "number"},
                "w_pct": {"type": "number"},
                "h_pct": {"type": "number"}
            },
            "description": "Bounding region where stages live (% of slide). Excludes title/footer areas."
        },
        "spacing_intent": {
            "type": "string",
            "description": "tight, balanced, or generous — how the creator spaced elements"
        },
        "sequential_content": {
            "type": "object",
            "properties": {
                "type": {"type": "string"},
                "start_value": {"type": "string"},
                "pattern": {"type": "string"}
            },
            "description": "Numbering/lettering: type=numbers/letters/roman/none, start_value='01'/'A', pattern='01,02,03'"
        },
        "color_progression": {
            "type": "object",
            "properties": {
                "type": {"type": "string"},
                "description": {"type": "string"}
            },
            "description": "Color pattern: type=fixed/darkening/lightening/hue_rotation/palette_cycle, description of the progression"
        },
        "decorative_behavior": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "element_description": {"type": "string"},
                    "behavior": {"type": "string"}
                },
                "required": ["element_description", "behavior"]
            },
            "description": "Per decorative element: behavior=preserve_once/replicate_between_stages/scale_with_group/omit_if_crowded"
        },
        "alignment_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "elements": {"type": "string"},
                    "axis": {"type": "string"},
                    "type": {"type": "string"}
                },
                "required": ["elements", "axis", "type"]
            },
            "description": "Alignment patterns: e.g. all icons center-aligned horizontally, all labels left-aligned"
        }
    },
    "required": [
        "stage_dependencies", "optimal_add_positions",
        "optimal_remove_positions", "companion_scale_behavior",
        "spatial_density", "envelope", "spacing_intent"
    ]
}


_GENERATION_HINTS_PROMPT = """Analyze this PowerPoint slide image for SCALING INTELLIGENCE.

A detection system has already identified {stage_count} stages in a {pattern_type} pattern.
Detection summary: {detection_summary}

Your job is to answer: HOW should this slide change when stages are added or removed?

STAGE DEPENDENCIES:
1. For each stage, is it atomic (can't be meaningfully split) or composite (could be split into sub-stages)?
2. Which stages could be merged when reducing count?

OPTIMAL SCALING POSITIONS:
3. Where is the best place to INSERT a new stage? (after which existing stage?)
4. Which stage is most EXPENDABLE if we need to remove one?

COMPANION BEHAVIOR:
5. For each non-stage element (icons, labels, connectors), should it: replicate_per_stage, preserve_once, or omit_if_crowded?

LAYOUT INTELLIGENCE:
6. How tightly packed is the current layout? (spatial_density 1-10)
7. Where is usable whitespace?
8. At what stage count would the layout need restructuring (e.g. 1 row → 2 rows)?
9. What is the stage envelope (bounding region excluding title/footer)?

DESIGN PATTERNS:
10. Spacing intent: tight, balanced, or generous?
11. Sequential content pattern (numbering/lettering)?
12. Color progression across stages?
13. Decorative element behavior on scaling?
14. Alignment rules (what's snapped to what)?

Return structured JSON matching the schema."""


def analyze_slide_generation_hints(
    image_bytes: bytes,
    detection_summary: str,
    stage_count: int = 0,
    pattern_type: str = 'unknown',
    provider: str = 'auto',
) -> Dict[str, Any]:
    """Second-pass vision call for generation intelligence.

    Called during LEARNING, not detection. Provides scaling guidance
    that the generation engine consumes. Uses the same multi-provider
    fallback as the detection call.

    Args:
        image_bytes: PNG image of the slide.
        detection_summary: Brief text summary of what detection found.
        stage_count: Number of detected stages.
        pattern_type: Detected pattern type.
        provider: 'auto' for fallback chain, or force a provider.

    Returns:
        Parsed JSON response with generation hints.
    """
    from .vision_providers import analyze_with_fallback

    prompt = _GENERATION_HINTS_PROMPT.format(
        stage_count=stage_count,
        pattern_type=pattern_type,
        detection_summary=detection_summary,
    )

    result, provider_name = analyze_with_fallback(
        image_bytes=image_bytes,
        schema=VISION_SCHEMA_GENERATION,
        prompt=prompt,
        preferred_provider=provider,
    )

    result['_provider'] = provider_name
    return result


def analyze_slide_with_vision(
    image_bytes: bytes,
    rules_result: DetectionResult,
    model: str = 'gemini-2.5-flash',
) -> Dict[str, Any]:
    """Send slide image + rules detection to Gemini for cross-validation.

    DEPRECATED for fusion pipeline — use analyze_slide_independent() instead.
    Retained for the --vision (post-hoc reconciliation) mode.

    Args:
        image_bytes: PNG image of the slide.
        rules_result: Detection result from the rules engine.
        model: Gemini model to use.

    Returns:
        Parsed JSON response from the vision model.
    """
    from google import genai
    from google.genai.types import GenerateContentConfig, Part

    api_key = _load_api_key()
    client = genai.Client(api_key=api_key)

    # Build the rules summary for cross-validation
    rules_summary = _build_rules_summary(rules_result)

    prompt = f"""Analyze this PowerPoint slide image. It may contain an infographic, diagram, or chart.

RULES ENGINE DETECTION (to cross-validate against):
{rules_summary}

INSTRUCTIONS:
1. DESCRIBE what you see on the slide (layout_description)
2. COUNT the repeating stages/steps (stage_count) — count VISUAL stages, not individual shapes. If a 3D-looking shape is built from 2+ overlapping polygons (front face + shadow, front + side face), that is ONE stage, not two.
3. DETERMINE the spatial pattern (linear/radial/grid) and flow direction
4. DESCRIBE where stage 1 starts and how stages progress (stage_order_description)
5. LIST all visible elements with their roles and stage associations (main_elements)
6. For EACH stage, list the visual components that form it — the primary shape plus any icons, numbers, text labels, or accents that belong to that stage (stage_composition). This is critical for composite stages.
7. ASSESS visual hierarchy — are stages equal size, tapering, growing? (visual_hierarchy)
8. IDENTIFY the envelope — what percentage of the slide do the stages occupy? Where is title/footer/legend space? (envelope, design_zones, whitespace_zones)
9. DETECT alignment patterns — are elements snapped to invisible grid lines? (alignment_rules)
10. DESCRIBE color and content patterns — sequential numbering, color progression across stages (sequential_content, color_progression)
11. NOTE any decorative elements and whether they should be preserved once or replicated between stages (decorative_behavior)
12. IDENTIFY symmetry, overlap intent, spacing density, reading path cues, visual weight distribution
13. ESTIMATE min/max stages this layout could support (min_stages, max_stages)
14. CROSS-VALIDATE against the rules engine output — rate detection quality 1-10, note any missed or misclassified elements
15. Rate your own confidence in the pattern type 1-10 (pattern_confidence)

CRITICAL — 3D CONSTRUCTION:
16. DETERMINE the construction technique — is each stage a single flat shape (flat_2d), or built from multiple overlapping shapes to create a 3D appearance (layered_3d, shadow_3d)? Count how many distinct shapes/polygons make up ONE visual stage (shapes_per_stage). This is essential: if the rules engine reports 10 stages but you see 5 visual tiers each built from 2 overlapping shapes, shapes_per_stage=2 and stage_count=5.

CRITICAL — TEXT CONTENT:
17. READ the actual text/numbers visible ON each stage shape (stage_text_content). Report the exact text for every stage — numbers like "01", "02", labels like "Step 1", titles, descriptions. Also identify what visual cue marks where stage 1 begins (stage_start_cue) — a number, an arrow, position, size, color emphasis.

CRITICAL — STAGE REGIONS:
18. For each visual stage, provide a bounding box as percentage of slide dimensions (stage_regions). This box should encompass ALL shapes forming that stage — front face, back face, shadow, icon, label. This is used to spatially match rules engine elements to visual stages.

CRITICAL — COMPANION MAP:
19. For every NON-stage element visible (icons, labels, connectors, description boxes, number indicators, decorative accents, separators, frames, backgrounds), identify which stage it belongs to and its spatial relation (companion_map). If it sits between two stages, note both stage numbers. Global elements (title, background frame) get anchor_stage_n=0.

CRITICAL — SCALE BEHAVIOR:
20. For each element type present on the slide, determine how it should behave when stages are added or removed (scale_rules):
    - stage_shape: replicate_per_stage
    - stage_label/icon/number: replicate_per_stage
    - connector/separator between stages: replicate_between_stages
    - title/subtitle/background: preserve_once
    - decorative frame: scale_with_group or preserve_once
    - anything optional at high counts: omit_if_crowded

CRITICAL — ANCHOR & GROWTH:
21. Identify the anchor point — what stays fixed when stages scale (anchor_point). For a left-to-right chevron, anchor is top_left. For a radial, anchor is center. For a top-down pyramid, anchor is top_center.
22. Determine the growth direction — where new stages are added (growth_direction). For L→R flow, append_right. For clockwise radial, append_clockwise. For pyramid, append_bottom.
23. Determine how to remove stages when scaling down (scale_down_strategy).

CRITICAL — VISUAL ASSET CATALOG:
24. Catalog all icons visible on the slide (icon_catalog) — for each icon note which stage it belongs to, what it depicts, its visual style (flat, outlined, gradient, etc.), its position relative to the stage, approximate size, and colors.
25. Catalog all pictures/images (picture_catalog) — type, position, size.
26. Describe the overall style variables (style_variables) — primary colors, whether icons are consistent, shape styling, text formatting, corner radius. These are template variables for generating matching elements on new stages.

Be precise about stage_composition — this tells us what shapes form each stage unit.
Be specific about the envelope — use percentage of slide dimensions.
Be exact about stage_text_content — read every number and label you can see.
Be precise about stage_regions — tight bounding boxes around each visual stage.
Be thorough about companion_map — every non-stage element must be accounted for.

Return your analysis as structured JSON matching the provided schema."""

    image_part = Part.from_bytes(data=image_bytes, mime_type='image/png')

    response = client.models.generate_content(
        model=model,
        contents=[prompt, image_part],
        config=GenerateContentConfig(
            response_mime_type='application/json',
            response_schema=VISION_SCHEMA,
            temperature=0.1,
        ),
    )

    return json.loads(response.text)


def _build_rules_summary(result: DetectionResult) -> str:
    """Build a text summary of rules engine detection for the vision prompt."""
    lines = [
        f'Stages detected: {len(result.stages)}',
        f'Pattern type: {result.pattern_type}',
        f'Confidence: {result.confidence:.1%}',
        f'Companions: {len(result.companions)}',
        f'Connectors: {len(result.connectors)}',
        f'Fixed elements: {len(result.fixed)}',
    ]

    if result.stages:
        lines.append('Stage elements:')
        for i, stage_els in enumerate(result.stages):
            el_desc = ', '.join(
                f'{el.metadata.get("preset_geom", "custom")}' +
                (f'({el.metadata.get("name", "")})' if el.metadata.get('name') else '')
                for el in stage_els
            )
            lines.append(f'  Stage {i+1}: [{el_desc}]')

    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  Confidence adjustment
# ---------------------------------------------------------------------------

def validate_with_vision(
    pptx_path: str,
    rules_result: DetectionResult,
    slide_index: int = 0,
    model: str = 'gemini-2.5-flash',
) -> EnrichedDetectionResult:
    """Run vision validation and reconciliation on a detection result.

    Option C integration:
    1. Convert slide to image
    2. Send to Gemini with rules summary
    3. Compare, adjust confidence, extract generation hints
    4. Reconcile stage ordering and role corrections

    Vision never silently overrides rules — it adjusts confidence and
    provides advisory corrections with full transparency.

    Returns:
        EnrichedDetectionResult with adjusted confidence, corrected ordering,
        generation hints, and audit trail.
    """
    # Step 1: Get slide image
    image_bytes = pptx_slide_to_image(pptx_path, slide_index)
    if image_bytes is None:
        result = EnrichedDetectionResult.without_vision(rules_result)
        result.disagreements = ['Image conversion failed']
        result.vision_raw = {'error': 'Could not convert slide to image'}
        return result

    # Step 2: Call vision model
    vision = analyze_slide_with_vision(image_bytes, rules_result, model)

    # Step 3: Reconcile
    from .vision_reconcile import reconcile
    return reconcile(rules_result, vision)


# ---------------------------------------------------------------------------
#  Text report for vision results
# ---------------------------------------------------------------------------

def vision_report(enriched: EnrichedDetectionResult) -> str:
    """Generate a text report of vision validation results."""
    v = enriched.vision_raw
    if not v:
        return 'No vision data available.'

    lines = [
        '=' * 60,
        'VISION VALIDATION REPORT',
        '=' * 60,
        '',
        f'Layout: {v.get("layout_description", "N/A")}',
        f'Infographic detected: {v.get("infographic_detected", "N/A")}',
        f'Vision provider: {v.get("_provider", "N/A")}',
        f'Stage count (vision): {v.get("stage_count", "N/A")}',
        f'Pattern (vision): {v.get("pattern_type", "N/A")}',
        f'Flow direction: {v.get("flow_direction", "N/A")}',
        f'Axis validation: {v.get("axis_validation", "N/A")}',
        f'Stage order: {v.get("stage_order_description", "N/A")}',
        f'Min stages (spatial): {v.get("min_stages", "N/A")}',
        f'Max stages (spatial): {v.get("max_stages", "N/A")}',
        f'Semantic min stages: {v.get("semantic_min_stages", "N/A")}',
        f'Semantic max stages: {v.get("semantic_max_stages", "N/A")}',
        f'Grouping quality: {v.get("grouping_quality", "N/A")}/10',
        f'Companion consistency: {v.get("companion_consistency", "N/A")}/10',
        f'Creator intent: {v.get("creator_intent", "N/A")}',
        '',
        f'Detection quality (vision): {v.get("detection_quality_score", "N/A")}/10',
        f'Pattern confidence (vision): {v.get("pattern_confidence", "N/A")}/10',
        f'Construction: {v.get("construction_technique", "N/A")}',
        f'Shapes per stage: {v.get("shapes_per_stage", "N/A")}',
        f'Stage start cue: {v.get("stage_start_cue", "N/A")}',
        f'Visual hierarchy: {v.get("visual_hierarchy", "N/A")}',
        f'Spacing intent: {v.get("spacing_intent", "N/A")}',
        f'Overlap intent: {v.get("overlap_intent", "N/A")}',
        '',
        f'Rules confidence: {enriched.detection.confidence:.1%}',
        f'Adjusted confidence: {enriched.adjusted_confidence:.1%}',
        '',
    ]

    # Stage ordering
    lines.append(f'Stage order (vision-corrected): {enriched.stage_order}')
    lines.append('')

    # Agreements
    if enriched.agreements:
        lines.append('AGREEMENTS:')
        for a in enriched.agreements:
            lines.append(f'  + {a}')
        lines.append('')

    # Disagreements
    if enriched.disagreements:
        lines.append('DISAGREEMENTS:')
        for d in enriched.disagreements:
            lines.append(f'  - {d}')
        lines.append('')

    # Role corrections
    if enriched.role_changes:
        lines.append('ROLE CORRECTIONS:')
        for rc in enriched.role_changes:
            lines.append(
                f'  {rc["element_desc"]}: {rc["from_role"]} -> {rc["to_role"]}'
                f' ({rc["reason"]})')
        lines.append('')

    # Stage composition
    sc = v.get('stage_composition', [])
    if sc:
        lines.append('Stage composition (vision):')
        for stage in sc:
            sn = stage.get('stage_n', '?')
            comps = stage.get('components', [])
            comp_str = ', '.join(
                f'{c.get("role", "?")}({c.get("relative_position", "?")})'
                for c in comps)
            lines.append(f'  Stage {sn}: [{comp_str}]')
        lines.append('')

    # Stage text content
    stc = v.get('stage_text_content', [])
    if stc:
        lines.append('Stage text content (vision):')
        for st in stc:
            sn = st.get('stage_n', '?')
            txt = st.get('visible_text', '')
            ind = st.get('stage_indicator', '')
            ind_str = f' [{ind}]' if ind else ''
            lines.append(f'  Stage {sn}: "{txt}"{ind_str}')
        lines.append('')

    # Slide context & semantic ordering (flattened fields)
    topic = v.get('slide_topic', '')
    if topic:
        lines.append('Slide context:')
        lines.append(f'  Topic: {topic}')
        lines.append(f'  Domain: {v.get("slide_domain", "?")}')
        lines.append(f'  Content type: {v.get("slide_content_type", "?")}')
        lines.append(f'  Real content: {v.get("has_real_content", "?")}')
        lines.append('')

    sem_order = v.get('semantic_stage_order', [])
    if sem_order:
        lines.append('Semantic stage order:')
        lines.append(f'  Order: {sem_order}')
        lines.append(f'  Source: {v.get("semantic_order_source", "?")}')
        lines.append(f'  Confidence: {v.get("semantic_order_confidence", 0)}/10')
        reasoning = v.get('semantic_order_reasoning', '')
        if reasoning:
            lines.append(f'  Reasoning: {reasoning}')
        lines.append('')

    # Envelope & design zones
    env = v.get('envelope', {})
    if env:
        lines.append(
            f'Envelope: left={env.get("left_pct", 0):.0f}% '
            f'top={env.get("top_pct", 0):.0f}% '
            f'w={env.get("width_pct", 100):.0f}% '
            f'h={env.get("height_pct", 100):.0f}%')

    dz = v.get('design_zones', [])
    if dz:
        lines.append('Design zones:')
        for z in dz:
            lines.append(f'  {z.get("zone", "?")}: {z.get("content_type", "?")}')
        lines.append('')

    # Sequential content
    seq = v.get('sequential_content', {})
    if seq and seq.get('type', 'none') != 'none':
        lines.append(f'Sequential: {seq.get("type")} — {seq.get("pattern", "")}')

    # Color progression
    cp = v.get('color_progression', {})
    if cp and cp.get('type', 'fixed') != 'fixed':
        lines.append(f'Color: {cp.get("type")} — {cp.get("description", "")}')

    # Symmetry
    sym = v.get('symmetry', {})
    if sym and sym.get('type', 'none') != 'none':
        lines.append(f'Symmetry: {sym.get("type")} on {sym.get("axis", "?")} axis')

    # Alignment rules
    ar = v.get('alignment_rules', [])
    if ar:
        lines.append('Alignment rules:')
        for rule in ar:
            lines.append(
                f'  {rule.get("elements", "?")}: '
                f'{rule.get("type", "?")} on {rule.get("axis", "?")}')
        lines.append('')

    # Visual characteristics
    vc = v.get('visual_characteristics', {})
    if vc:
        lines.append('Visual characteristics:')
        for k, val in vc.items():
            lines.append(f'  {k}: {val}')
        lines.append('')

    # Elements identified
    elements = v.get('main_elements', [])
    if elements:
        lines.append(f'Elements identified ({len(elements)}):')
        for el in elements:
            assoc = el.get('stage_association', 0)
            assoc_str = f' -> Stage {assoc}' if assoc else ''
            lines.append(
                f'  [{el.get("role", "?")}] {el.get("description", "")}'
                f' @ {el.get("approximate_position", "?")}{assoc_str}')
        lines.append('')

    # Missed / misclassified
    missed = v.get('missed_elements', [])
    if missed:
        lines.append(f'Missed elements ({len(missed)}):')
        for m in missed:
            lines.append(f'  [{m.get("role", "?")}] {m.get("description", "")}')
        lines.append('')

    misclass = v.get('misclassified_elements', [])
    if misclass:
        lines.append(f'Misclassified elements ({len(misclass)}):')
        for m in misclass:
            lines.append(
                f'  {m.get("description", "?")}: '
                f'{m.get("rules_classification", "?")} -> '
                f'{m.get("correct_classification", "?")}')
        lines.append('')

    # Stage regions (Section F)
    sr = v.get('stage_regions', [])
    if sr:
        lines.append(f'Stage regions ({len(sr)}):')
        for region in sr:
            sn = region.get('stage_n', '?')
            if 'x_pct' in region:
                lines.append(
                    f'  Stage {sn}: x={region.get("x_pct", 0):.0f}% y={region.get("y_pct", 0):.0f}% '
                    f'w={region.get("w_pct", 0):.0f}% h={region.get("h_pct", 0):.0f}%')
            else:
                bp = region.get('bbox_pct', {})
                lines.append(
                    f'  Stage {sn}: x={bp.get("x", 0):.0f}% y={bp.get("y", 0):.0f}% '
                    f'w={bp.get("w", 0):.0f}% h={bp.get("h", 0):.0f}%')
        lines.append('')

    # Companion map (Section G)
    cm = v.get('companion_map', [])
    if cm:
        lines.append(f'Companion map ({len(cm)}):')
        for comp in cm:
            anchor = comp.get('anchor_stage_n', 0)
            anchor_str = f'Stage {anchor}' if anchor else 'Global'
            desc = comp.get('element_description', comp.get('description', ''))
            lines.append(
                f'  [{comp.get("role", "?")}] {desc}'
                f' -> {anchor_str} ({comp.get("spatial_relation", "?")})')
        lines.append('')

    # Scale rules (Section H)
    scr = v.get('scale_rules', [])
    if scr:
        lines.append(f'Scale rules ({len(scr)}):')
        for rule in scr:
            lines.append(
                f'  {rule.get("element_type", "?")}: '
                f'{rule.get("behavior", "?")} — {rule.get("example", "")}')
        lines.append('')

    # Anchor & growth (Section I)
    ap = v.get('anchor_point', '')
    if ap:
        if isinstance(ap, dict):
            lines.append(f'Anchor point: {ap.get("position", "?")} — {ap.get("description", "")}')
        else:
            lines.append(f'Anchor point: {ap}')
    gd = v.get('growth_direction', '')
    if gd:
        lines.append(f'Growth direction: {gd}')
    sds = v.get('scale_down_strategy', '')
    if sds:
        lines.append(f'Scale down strategy: {sds}')
    if ap or gd or sds:
        lines.append('')

    # Icon catalog (Section J)
    ic = v.get('icon_catalog', [])
    if ic:
        lines.append(f'Icon catalog ({len(ic)}):')
        for icon in ic:
            sn = icon.get('stage_n', 0)
            sn_str = f'Stage {sn}' if sn else 'Global'
            lines.append(
                f'  {icon.get("icon_description", icon.get("description", "?"))}'
                f' — {icon.get("style_and_position", "")} -> {sn_str}')
        lines.append('')

    # Picture catalog
    pc = v.get('picture_catalog', [])
    if pc:
        lines.append(f'Picture catalog ({len(pc)}):')
        for pic in pc:
            sn = pic.get('stage_n', 0)
            sn_str = f'Stage {sn}' if sn else 'Global'
            lines.append(
                f'  {pic.get("picture_description", pic.get("description", "?"))}'
                f' — {pic.get("type_and_position", "")} -> {sn_str}')
        lines.append('')

    # Style variables
    sv = v.get('style_variables', {})
    if sv:
        lines.append('Style variables:')
        colors = sv.get('primary_colors', [])
        if colors:
            lines.append(f'  Primary colors: {", ".join(str(c) for c in colors)}')
        lines.append(f'  Icon style consistent: {sv.get("icon_style_consistent", "N/A")}')
        lines.append(f'  Icon size pattern: {sv.get("icon_size_pattern", "N/A")}')
        lines.append(f'  Shape style: {sv.get("shape_style", "N/A")}')
        lines.append(f'  Text style: {sv.get("text_style", "N/A")}')
        lines.append(f'  Corner radius: {sv.get("corner_radius", "N/A")}')
        lines.append('')

    # Rules validation
    rv = v.get('rules_validation', {})
    if rv:
        lines.append('Rules cross-validation:')
        lines.append(f'  Stage count matches: {rv.get("stage_count_matches", "N/A")}')
        lines.append(f'  Pattern matches: {rv.get("pattern_type_matches", "N/A")}')
        lines.append(f'  Stages correct: {rv.get("stage_identification_correct", "N/A")}')
        concerns = rv.get('concerns', 'none')
        if concerns and concerns != 'none':
            lines.append(f'  Concerns: {concerns}')

    lines.append('=' * 60)
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  Genome-enriched vision: schema, prompt, and entry point
# ---------------------------------------------------------------------------

GENOME_NESTING_SCHEMA = {
    'type': 'object',
    'properties': {
        'creator_intent': {
            'type': 'string',
            'description': 'What is the creator trying to communicate?',
        },
        'slide_message': {
            'type': 'string',
            'description': 'The message flow in one sentence',
        },
        'confidence': {
            'type': 'integer',
            'description': '1-100 confidence in the analysis',
        },
        'patterns': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'name': {
                        'type': 'string',
                        'description': 'Descriptive name for this pattern',
                    },
                    'type': {
                        'type': 'string',
                        'description': (
                            'linear_horizontal, linear_vertical, '
                            'radial, grid, freeform'
                        ),
                    },
                    'stage_count': {'type': 'integer'},
                    'nested_inside': {
                        'type': 'string',
                        'description': (
                            'Pattern name and stage number this is '
                            'nested inside, or "top-level"'
                        ),
                    },
                    'reading_order': {
                        'type': 'array',
                        'items': {'type': 'integer'},
                        'description': (
                            'Stage numbers in creator intended reading order'
                        ),
                    },
                    'stages': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'stage_n': {'type': 'integer'},
                                'element_indices': {
                                    'type': 'array',
                                    'items': {'type': 'integer'},
                                    'description': (
                                        'ONLY structural shape indices that '
                                        'form this stage body — not text '
                                        'labels, icons, or descriptions'
                                    ),
                                },
                                'label': {'type': 'string'},
                            },
                            'required': [
                                'stage_n', 'element_indices', 'label',
                            ],
                        },
                    },
                },
                'required': [
                    'name', 'type', 'stage_count', 'stages', 'nested_inside',
                ],
            },
        },
        'element_roles': {
            'type': 'object',
            'additionalProperties': {
                'type': 'object',
                'properties': {
                    'role': {
                        'type': 'string',
                        'description': (
                            'stage (structural shape), companion (text/icon '
                            'anchored to a stage), connector (between stages), '
                            'or fixed (global/unanchored)'
                        ),
                    },
                    'pattern': {
                        'type': 'string',
                        'description': 'Which pattern this belongs to',
                    },
                    'stage_n': {
                        'type': 'integer',
                        'description': 'Stage number (for stage/companion)',
                    },
                    'purpose': {
                        'type': 'string',
                        'description': 'Brief description of element purpose',
                    },
                },
                'required': ['role', 'purpose'],
            },
        },
    },
    'required': [
        'creator_intent', 'slide_message', 'confidence',
        'patterns', 'element_roles',
    ],
}


def _build_genome_nesting_prompt(genome_text: str) -> str:
    """Build the genome-enriched nesting analysis prompt."""
    return f"""Look at this PowerPoint slide image. Here is the complete element genome:

{genome_text}

QUESTION 1 — PRIMARY PATTERN:
Identify the ONE primary infographic pattern on this slide. This is the main visual
structure the creator built — the repeated set of visually similar structural shapes
(chevrons, funnel segments, circles, rectangles, pyramids, etc.) arranged in a
recognizable spatial layout.

Report it as a SINGLE pattern with its type, stage count, and which elements form
each stage's structural body.

CRITICAL RULE — DO NOT split companion elements into separate patterns:
  - Text labels next to each stage are COMPANIONS, not a second pattern
  - Number badges, icons, or description boxes that repeat per stage are COMPANIONS
  - Navigation buttons, callout boxes, or legend items are COMPANIONS or FIXED
  - If you see N structural shapes AND N text labels, that is ONE pattern with N stages
    plus N companion text elements — NOT two patterns of N stages each

Only report MULTIPLE patterns when there are genuinely INDEPENDENT infographics on the
same slide (e.g., a chart nested inside one stage of a larger diagram), or when the
slide truly contains two separate visual structures that serve different purposes.

In the stages array, ONLY include the structural shape elements that define the stage's
visual body — NOT the text labels, icons, descriptions, or decorative elements that
accompany it. Those go in element_roles as companions.

QUESTION 2 — ELEMENT MAPPING:
For each numbered element, assign its role. Be precise about the distinction:

  - "stage" — The STRUCTURAL SHAPE that forms the stage's visual body. This is the
    primary colored shape (e.g., a chevron, funnel segment, circle, rectangle) that
    would exist even without any text or icons. Each stage typically has 1-3 structural
    shapes. Look at fill_type=solid with significant area.

  - "companion" — An element ANCHORED TO a specific stage but not part of its structure.
    This includes: text labels (fill_type=none with text), description text boxes, icons
    (pic elements or tiny custGeom shapes), bullet points, number badges, callout boxes,
    navigation buttons, numbered indicators.
    Set stage_n to the stage number this companion belongs to.

  - "connector" — An element positioned BETWEEN two stages that visually links them:
    arrows, lines, bridges. Often cxnSp elements.

  - "fixed" — Global elements not anchored to any specific stage: slide title, subtitle,
    background shapes, logos, decorative borders.

HINTS for distinguishing stage vs companion:
  - fill_type=none + text → almost always a companion (text label/callout)
  - [tiny] elements → almost always companions (bullet dots, icons) or decorators
  - pic elements → companions (icons/images anchored to a stage)
  - Large solid-filled shapes with no text → likely stage structural shapes
  - Repeated small shapes at consistent offsets from stages → companions
  - Text boxes listing "Choice 01", "Step 1", etc. → companions, NOT separate stages

QUESTION 3 — READING ORDER:
For each pattern, list its stages in the creator's intended reading order.

CRITICAL: Use ONLY the element indices from the genome. Do NOT invent new elements."""


def analyze_slide_with_genome(
    image_bytes: bytes,
    genome_text: str,
) -> Tuple[dict, str]:
    """Analyze a slide using genome-enriched vision.

    Sends the slide image alongside the full element genome inventory.
    Vision returns element indices (not bounding-box percentages),
    eliminating spatial overlap matching.

    Args:
        image_bytes: PNG bytes of the rendered slide.
        genome_text: Element genome text from build_genome_text().

    Returns:
        (vision_result, provider_name)

    Raises:
        AllProvidersFailedError if all providers fail.
    """
    from .vision_providers import analyze_with_fallback

    prompt = _build_genome_nesting_prompt(genome_text)
    result, provider = analyze_with_fallback(
        image_bytes, GENOME_NESTING_SCHEMA, prompt)
    result['_provider'] = provider
    return result, provider


# ---------------------------------------------------------------------------
#  Revalidation — targeted Pass 2 for flagged anomalies
# ---------------------------------------------------------------------------

_REVALIDATION_SCHEMA = {
    'type': 'object',
    'properties': {
        'corrections': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'anomaly_index': {
                        'type': 'integer',
                        'description': '1-based index of the anomaly being addressed',
                    },
                    'action': {
                        'type': 'string',
                        'description': '"confirm" (original is correct) or "correct" (change needed)',
                    },
                    'justification': {
                        'type': 'string',
                        'description': 'Brief explanation',
                    },
                    'corrected_role': {
                        'type': 'object',
                        'description': 'Only if action=correct. Updated role info.',
                        'properties': {
                            'role': {'type': 'string'},
                            'element_index': {'type': 'integer'},
                            'stage_n': {'type': 'integer'},
                        },
                    },
                },
                'required': ['anomaly_index', 'action', 'justification'],
            },
        },
    },
    'required': ['corrections'],
}


def revalidate_with_vision(
    image_bytes: bytes,
    revalidation_prompt: str,
) -> List[Dict[str, Any]]:
    """Send targeted revalidation questions to vision.

    Uses the same provider chain as the initial analysis but with a
    focused prompt that only asks about flagged anomalies.

    Args:
        image_bytes: PNG bytes of the rendered slide (same as Pass 1).
        revalidation_prompt: Targeted prompt from build_revalidation_prompt().

    Returns:
        List of correction dicts from vision's response.
        Empty list if revalidation fails or returns no corrections.
    """
    from .vision_providers import analyze_with_fallback

    try:
        result, provider = analyze_with_fallback(
            image_bytes, _REVALIDATION_SCHEMA, revalidation_prompt)
        corrections = result.get('corrections', [])
        print(f'Revalidation via {provider}: {len(corrections)} responses')
        return corrections
    except Exception as exc:
        print(f'Revalidation failed: {exc}')
        return []
