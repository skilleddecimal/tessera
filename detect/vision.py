"""Vision AI validation layer for detection results.

Uses Gemini 2.5 to provide semantic context that geometric rules cannot:
- Stage ordering / reading direction
- Flow direction (clockwise, L→R, top→down)
- Element role validation (stage vs callout vs decorative vs title)
- Pattern type confirmation
- Max/min stage capacity estimation
- Confidence adjustment (agree → boost, disagree → lower)

The vision layer enriches and validates — it does not replace the rules engine.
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

VISION_SCHEMA = {
    "type": "object",
    "properties": {
        # --- Section A: Core detection validation (existing) ---
        "infographic_detected": {
            "type": "boolean",
            "description": "Is there a recognizable infographic/diagram on this slide?"
        },
        "layout_description": {
            "type": "string",
            "description": "Brief description of what you see (1-2 sentences)"
        },
        "stage_count": {
            "type": "integer",
            "description": "Number of repeating stages/steps visible"
        },
        "pattern_type": {
            "type": "string",
            "enum": ["linear_horizontal", "linear_vertical", "radial",
                     "grid", "freeform", "unknown"],
            "description": "Spatial arrangement pattern of the stages"
        },
        "flow_direction": {
            "type": "string",
            "enum": ["left_to_right", "right_to_left", "top_to_bottom",
                     "bottom_to_top", "clockwise", "counterclockwise",
                     "center_outward", "unknown"],
            "description": "Reading/flow direction of the stages"
        },
        "stage_order_description": {
            "type": "string",
            "description": "Describe where stage 1 starts and how stages progress"
        },
        "main_elements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "role": {
                        "type": "string",
                        "enum": ["stage", "title", "subtitle", "callout",
                                 "connector", "icon", "number_indicator",
                                 "decorative", "background", "description_box",
                                 "separator", "label"]
                    },
                    "description": {"type": "string"},
                    "approximate_position": {
                        "type": "string",
                        "enum": ["top_left", "top_center", "top_right",
                                 "center_left", "center", "center_right",
                                 "bottom_left", "bottom_center", "bottom_right"]
                    },
                    "stage_association": {
                        "type": "integer",
                        "description": "Which stage (1-based) this is associated with, 0 if global/none"
                    }
                },
                "required": ["role", "description", "approximate_position"]
            },
            "description": "All visible elements and their roles"
        },
        "min_stages": {
            "type": "integer",
            "description": "Minimum stages this layout could support while remaining visually coherent"
        },
        "max_stages": {
            "type": "integer",
            "description": "Maximum stages before the layout becomes too crowded"
        },
        "visual_characteristics": {
            "type": "object",
            "properties": {
                "has_3d_effects": {"type": "boolean"},
                "has_gradients": {"type": "boolean"},
                "has_shadows": {"type": "boolean"},
                "has_icons": {"type": "boolean"},
                "has_numbers": {"type": "boolean"},
                "has_connectors": {"type": "boolean"},
                "color_scheme": {
                    "type": "string",
                    "description": "Brief description of color usage"
                }
            }
        },
        "rules_validation": {
            "type": "object",
            "properties": {
                "stage_count_matches": {"type": "boolean"},
                "pattern_type_matches": {"type": "boolean"},
                "stage_identification_correct": {"type": "boolean"},
                "concerns": {
                    "type": "string",
                    "description": "Any disagreements with the rules engine output, or 'none'"
                }
            },
            "description": "Cross-validation against the rules engine detection"
        },

        # --- Section B: Detection-critical fields (NEW) ---
        "stage_composition": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {
                        "type": "integer",
                        "description": "Stage number (1-based)"
                    },
                    "components": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "role": {
                                    "type": "string",
                                    "enum": ["primary_shape", "icon", "number",
                                             "title_text", "body_text",
                                             "connector_arrow", "decorative_accent"]
                                },
                                "shape_description": {
                                    "type": "string",
                                    "description": "Visual description of this component"
                                },
                                "relative_position": {
                                    "type": "string",
                                    "enum": ["inside", "above", "below", "left",
                                             "right", "overlapping"]
                                }
                            },
                            "required": ["role", "shape_description", "relative_position"]
                        }
                    }
                },
                "required": ["stage_n", "components"]
            },
            "description": "What visual components make up each stage (helps identify composite stages)"
        },
        "visual_hierarchy": {
            "type": "string",
            "enum": ["equal", "tapering", "growing",
                     "emphasized_first", "emphasized_last"],
            "description": "Are stages equal size or is there intentional size variation?"
        },
        "symmetry": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["bilateral", "rotational", "none"]
                },
                "axis": {
                    "type": "string",
                    "enum": ["vertical", "horizontal", "diagonal", "center", "none"]
                }
            },
            "description": "Symmetry of the layout"
        },
        "overlap_intent": {
            "type": "string",
            "enum": ["none", "slight_cascade", "layered", "nested"],
            "description": "Are overlapping elements intentional design or accidental?"
        },

        # --- Section C: Generation-critical hints (NEW) ---
        "envelope": {
            "type": "object",
            "properties": {
                "left_pct": {"type": "number"},
                "top_pct": {"type": "number"},
                "width_pct": {"type": "number"},
                "height_pct": {"type": "number"}
            },
            "description": "Bounding region where stages live, as percentage of slide (e.g., left_pct=5, top_pct=15, width_pct=55, height_pct=75 means stages occupy the left 55% starting 5% from left edge)"
        },
        "whitespace_zones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "position": {"type": "string"},
                    "purpose": {"type": "string"}
                },
                "required": ["position", "purpose"]
            },
            "description": "Intentionally empty areas (e.g., 'center is empty in radial layout', 'right margin for descriptions')"
        },
        "design_zones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string"},
                    "content_type": {
                        "type": "string",
                        "enum": ["diagram", "legend", "title_area",
                                 "footer", "description_list", "other"]
                    },
                    "bounds_pct": {
                        "type": "object",
                        "properties": {
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "w": {"type": "number"},
                            "h": {"type": "number"}
                        }
                    }
                },
                "required": ["zone", "content_type"]
            },
            "description": "Distinct functional zones on the slide (e.g., 'left half is diagram, right half is description list')"
        },
        "spacing_intent": {
            "type": "string",
            "enum": ["tight", "balanced", "generous"],
            "description": "How much breathing room between stages — tight (minimal gaps), balanced (moderate), generous (lots of whitespace)"
        },
        "alignment_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "elements": {
                        "type": "string",
                        "description": "Which elements share this alignment (e.g., 'all stage icons', 'description text boxes')"
                    },
                    "axis": {
                        "type": "string",
                        "enum": ["x", "y"]
                    },
                    "type": {
                        "type": "string",
                        "enum": ["left_edge", "center", "right_edge",
                                 "top_edge", "bottom_edge"]
                    }
                },
                "required": ["elements", "axis", "type"]
            },
            "description": "Visible alignment patterns (e.g., 'all icons are horizontally centered within their stage')"
        },
        "sequential_content": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["numbers", "letters", "roman", "none"]
                },
                "start_value": {"type": "string"},
                "pattern": {
                    "type": "string",
                    "description": "Format pattern (e.g., '01, 02, 03', 'Step 1, Step 2', 'A, B, C')"
                }
            },
            "description": "Sequential numbering/lettering visible on stages"
        },
        "color_progression": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["fixed", "darkening", "lightening",
                             "hue_rotation", "palette_cycle", "gradient_blend"]
                },
                "description": {
                    "type": "string",
                    "description": "Describe the color pattern (e.g., 'rainbow from red to purple', 'all stages same blue')"
                }
            },
            "description": "How colors change across stages"
        },
        "decorative_behavior": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "behavior": {
                        "type": "string",
                        "enum": ["preserve_once", "replicate_between_stages",
                                 "scale_with_group"]
                    }
                },
                "required": ["description", "behavior"]
            },
            "description": "How decorative elements should behave when scaling (e.g., background ring = preserve_once, dots between stages = replicate_between_stages)"
        },
        "reading_path_cues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "cue_type": {
                        "type": "string",
                        "enum": ["arrow", "number", "color_gradient",
                                 "connecting_line", "size_progression"]
                    },
                    "description": {"type": "string"}
                },
                "required": ["cue_type", "description"]
            },
            "description": "Visual cues that guide the reader through the stages"
        },
        "stage_visual_weight": {
            "type": "object",
            "properties": {
                "distribution": {
                    "type": "string",
                    "enum": ["equal", "progressive", "emphasized"]
                },
                "emphasis_position": {
                    "type": "string",
                    "enum": ["first", "last", "center", "none"]
                }
            },
            "description": "Visual weight/importance distribution across stages"
        },

        # --- Section D: Enhanced confidence validation (NEW) ---
        "detection_quality_score": {
            "type": "integer",
            "description": "1-10: How well did the rules engine detect the infographic? 10=perfect, 1=completely wrong"
        },
        "missed_elements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "role": {
                        "type": "string",
                        "enum": ["stage", "companion", "connector", "decorative"]
                    },
                    "approximate_position": {"type": "string"},
                    "stage_association": {
                        "type": "integer",
                        "description": "Stage number (1-based), 0 if none"
                    }
                },
                "required": ["description", "role"]
            },
            "description": "Elements visible in the image that the rules engine appears to have missed or misclassified"
        },
        "misclassified_elements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "rules_classification": {
                        "type": "string",
                        "description": "What the rules engine classified it as"
                    },
                    "correct_classification": {
                        "type": "string",
                        "description": "What it should be classified as"
                    }
                },
                "required": ["description", "rules_classification", "correct_classification"]
            },
            "description": "Elements the rules engine classified incorrectly"
        },
        "pattern_confidence": {
            "type": "integer",
            "description": "1-10: How confident are you about the pattern type? 10=certain, 1=unclear"
        },

        # --- Section E: Construction technique & text content (NEW) ---
        "construction_technique": {
            "type": "string",
            "enum": ["flat_2d", "layered_3d", "gradient_3d", "shadow_3d",
                     "isometric", "nested", "stacked", "unknown"],
            "description": "How are the stage shapes constructed? flat_2d=single flat shape, layered_3d=multiple overlapping shapes creating 3D look, gradient_3d=3D via gradients only, shadow_3d=3D via shadow shapes behind main shape, isometric=isometric projection, nested=shapes inside other shapes, stacked=shapes stacked on top"
        },
        "shapes_per_stage": {
            "type": "integer",
            "description": "How many distinct shapes/polygons make up ONE visual stage? 1=simple, 2+=composite (e.g., 2 for a 3D shape with front and side face)"
        },
        "stage_text_content": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {
                        "type": "integer",
                        "description": "Stage number (1-based)"
                    },
                    "visible_text": {
                        "type": "string",
                        "description": "ALL text visible on/in this stage shape (numbers, labels, descriptions)"
                    },
                    "stage_indicator": {
                        "type": "string",
                        "description": "Any numbering or ordering indicator (e.g., '01', 'Step 1', 'A')"
                    }
                },
                "required": ["stage_n", "visible_text"]
            },
            "description": "The actual text content visible on each stage — critical for ordering and semantic understanding"
        },
        "stage_start_cue": {
            "type": "string",
            "description": "What visual cue marks where stage 1 begins? (e.g., 'Number 01 label at top-left', 'Arrow pointing to first shape', 'Largest shape at top')"
        },

        # --- Section F: Element-to-stage spatial mapping (NEW) ---
        "stage_regions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer"},
                    "x_pct": {"type": "number", "description": "Left edge as % of slide width"},
                    "y_pct": {"type": "number", "description": "Top edge as % of slide height"},
                    "w_pct": {"type": "number", "description": "Width as % of slide width"},
                    "h_pct": {"type": "number", "description": "Height as % of slide height"}
                },
                "required": ["stage_n", "x_pct", "y_pct", "w_pct", "h_pct"]
            },
            "description": "Bounding box of each VISUAL stage as percentage of slide. Include ALL shapes forming the stage."
        },

        # --- Section G: Companion relationship map (NEW) ---
        "companion_map": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "element_description": {"type": "string"},
                    "role": {"type": "string", "description": "label, icon, connector_arrow, description_box, number_indicator, decorative_accent, separator, background_shape, or frame"},
                    "anchor_stage_n": {"type": "integer", "description": "Stage number (1-based), 0 if global"},
                    "spatial_relation": {"type": "string", "description": "inside, above, below, left, right, overlapping, between, or surrounding"}
                },
                "required": ["element_description", "role", "anchor_stage_n", "spatial_relation"]
            },
            "description": "Map every non-stage element to its anchor stage and spatial relationship."
        },

        # --- Section H: Scale behavior (NEW) ---
        "scale_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "element_type": {"type": "string", "description": "e.g. stage_shape, stage_label, stage_icon, connector, title, background, separator"},
                    "behavior": {"type": "string", "description": "replicate_per_stage, replicate_between_stages, preserve_once, scale_with_group, or omit_if_crowded"},
                    "example": {"type": "string"}
                },
                "required": ["element_type", "behavior", "example"]
            },
            "description": "How each element type behaves when stage count changes."
        },

        # --- Section I: Anchor & growth direction (NEW) ---
        "anchor_point": {
            "type": "string",
            "description": "Position that stays fixed during scaling + explanation. Format: 'position: explanation' (e.g., 'top_center: top of layout stays fixed, new stages added below')"
        },
        "growth_direction": {
            "type": "string",
            "description": "Where new stages are added: append_right, append_left, append_bottom, append_top, append_clockwise, append_counterclockwise, insert_between, extend_outward, or extend_inward"
        },
        "scale_down_strategy": {
            "type": "string",
            "description": "How to remove stages: remove_last, remove_first, remove_from_end, remove_from_middle, or shrink_evenly"
        },

        # --- Section J: Visual asset catalog (NEW) ---
        "icon_catalog": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer", "description": "Stage (1-based), 0 if global"},
                    "icon_description": {"type": "string", "description": "What the icon depicts"},
                    "style_and_position": {"type": "string", "description": "Style (flat_solid/outlined/gradient/3d/line_art), position relative to stage (inside/above/below/left/right), approximate size (tiny/small/medium/large), colors"}
                },
                "required": ["stage_n", "icon_description", "style_and_position"]
            },
            "description": "Catalog of all icons visible — template for generating matching icons on new stages"
        },
        "picture_catalog": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "stage_n": {"type": "integer", "description": "Stage (1-based), 0 if global"},
                    "picture_description": {"type": "string"},
                    "type_and_position": {"type": "string", "description": "Content type (photo/illustration/logo/decorative), position, approximate size"}
                },
                "required": ["stage_n", "picture_description", "type_and_position"]
            },
            "description": "Catalog of all pictures/images — template for future image generation"
        },
        "style_variables": {
            "type": "object",
            "properties": {
                "primary_colors": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Main colors used (hex or descriptive)"
                },
                "icon_style_consistent": {"type": "boolean"},
                "shape_style": {"type": "string", "description": "Describe stage shape styling"},
                "text_style": {"type": "string", "description": "Describe text formatting"},
                "corner_radius": {"type": "string", "description": "none, slight, medium, or fully_rounded"}
            },
            "description": "Style variables defining the visual language"
        }
    },
    "required": [
        "infographic_detected", "layout_description", "stage_count",
        "pattern_type", "flow_direction", "main_elements",
        "min_stages", "max_stages", "rules_validation",
        "stage_composition", "visual_hierarchy", "detection_quality_score",
        "pattern_confidence", "construction_technique", "shapes_per_stage",
        "stage_text_content", "stage_start_cue",
        "stage_regions", "companion_map", "scale_rules",
        "anchor_point", "growth_direction", "scale_down_strategy",
        "icon_catalog", "style_variables"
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


def analyze_slide_with_vision(
    image_bytes: bytes,
    rules_result: DetectionResult,
    model: str = 'gemini-2.5-flash',
) -> Dict[str, Any]:
    """Send slide image + rules detection to Gemini for semantic validation.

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
        f'Stage count (vision): {v.get("stage_count", "N/A")}',
        f'Pattern (vision): {v.get("pattern_type", "N/A")}',
        f'Flow direction: {v.get("flow_direction", "N/A")}',
        f'Stage order: {v.get("stage_order_description", "N/A")}',
        f'Min stages: {v.get("min_stages", "N/A")}',
        f'Max stages: {v.get("max_stages", "N/A")}',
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
