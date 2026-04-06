"""AI Planner — produces a GenerationContract from user prompt + template.

The planner is the second AI call in the generation pipeline. It receives:
1. The user's prompt
2. The router's classification (complexity, operations, stage_delta)
3. A detailed template summary (from TemplateSpec)

And returns a complete GenerationContract that the generation engine can
execute deterministically.

Model selection based on router complexity:
  low    → Gemini Flash (fast, ~200ms — add/remove/relabel)
  medium → Claude Sonnet (nuanced — multi-op, recolor, content)
  high   → Claude Opus (complex — restructure, theme, redesign)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from learn.types import TemplateSpec

from .contract import (
    GenerationContract, StageContent, AssetRequest,
    contract_from_dict, validate_contract,
)
from .router import summarize_template, _load_api_keys


# ---------------------------------------------------------------------------
#  Contract schema — what we ask the planner AI to return
# ---------------------------------------------------------------------------

CONTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "stage_count": {
            "type": "integer",
            "description": "Total number of stages in the output.",
        },
        "stages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {
                        "type": "integer",
                        "description": "0-based position in output.",
                    },
                    "label": {
                        "type": "string",
                        "description": (
                            "Stage label text. null to keep from source/progression."
                        ),
                    },
                    "description": {
                        "type": "string",
                        "description": (
                            "Stage description text. null to keep from source."
                        ),
                    },
                    "icon_prompt": {
                        "type": "string",
                        "description": (
                            "Prompt for generating an icon for this stage. "
                            "null to keep existing icon."
                        ),
                    },
                    "color_override": {
                        "type": "string",
                        "description": (
                            "Hex color for this stage (e.g. '#FF6600'). "
                            "null to use learned progression."
                        ),
                    },
                },
                "required": ["index"],
            },
            "description": "Content for each stage, ordered by index.",
        },
        "companion_overrides": {
            "type": "object",
            "description": (
                "Overrides for companion/fixed elements by purpose. "
                "Keys: 'title', 'subtitle', etc. Values: new text or null."
            ),
        },
        "property_overrides": {
            "type": "object",
            "description": (
                "Property overrides for all stages. "
                "e.g. {'fill_color': '#0066CC'} or "
                "{'fill_color': ['#FF0000', '#00FF00', ...]} for per-stage."
            ),
        },
        "asset_requests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "asset_type": {"type": "string", "enum": ["icon", "image"]},
                    "prompt": {"type": "string"},
                    "target_stage": {"type": "integer"},
                },
            },
            "description": "Assets to generate (icons, images).",
        },
    },
    "required": ["stage_count", "stages"],
}


# ---------------------------------------------------------------------------
#  Planner prompt construction
# ---------------------------------------------------------------------------

def _build_planner_prompt(
    user_prompt: str,
    spec: TemplateSpec,
    route: Dict[str, Any],
) -> str:
    """Build the detailed planning prompt."""
    template_summary = summarize_template(spec)

    # Build existing content summary
    existing_stages = []
    for i in range(spec.source_stage_count):
        stage_info = {"index": i}
        for v in spec.variables:
            if v.stage_index == i and v.element_role == "stage_label":
                stage_info["label"] = str(v.current_value)[:60]
            if v.stage_index == i and v.element_role == "stage_description":
                stage_info["description"] = str(v.current_value)[:80]
        existing_stages.append(stage_info)

    existing_json = json.dumps(existing_stages, indent=2)

    # Build companion info
    companion_info = []
    for c in spec.companions:
        info = {"purpose": c.purpose, "per_stage": c.per_stage}
        if c.text:
            info["text"] = str(c.text)[:40]
        companion_info.append(info)

    fixed_info = []
    for f in spec.fixed:
        info = {"purpose": f.purpose}
        if f.text:
            info["text"] = str(f.text)[:80]
        fixed_info.append(info)

    return (
        "You are a generation planner for an infographic system. "
        "Given the user's request and the source template, produce a "
        "complete GenerationContract specifying what to generate.\n\n"
        "IMPORTANT RULES:\n"
        "- stage_count must be a positive integer\n"
        "- stages array must have exactly stage_count entries\n"
        "- stage indices must be sequential: 0, 1, 2, ..., stage_count-1\n"
        "- Set label/description to null to keep from source progression\n"
        "- For new stages (beyond source count), provide label and description\n"
        "- Infer insertion position from semantic context (e.g., 'Qualification' "
        "goes between 'Planning' and 'Design' in a sales process)\n"
        "- When adding stages, reorder existing stages as needed to maintain "
        "logical flow\n"
        "- When removing stages, maintain sequential indices for remaining stages\n"
        "- For icon_prompt, describe the icon in 3-5 words if the user "
        "requests icon generation\n"
        "- For color_override, use hex colors like '#FF6600'\n"
        "- When the stage count changes, update the title text in companion_overrides "
        "to reflect the new count. For example if the title contains '5' and you're "
        "adding a stage, set companion_overrides.title to the title with the updated count.\n\n"
        f"USER REQUEST:\n{user_prompt}\n\n"
        f"ROUTER CLASSIFICATION:\n"
        f"  Complexity: {route.get('complexity', 'medium')}\n"
        f"  Operations: {route.get('operations', [])}\n"
        f"  Stage delta: {route.get('stage_delta', 0)}\n"
        f"  Target stages: {route.get('target_stage_count', 0)}\n\n"
        f"SOURCE TEMPLATE:\n{template_summary}\n\n"
        f"EXISTING STAGES:\n{existing_json}\n\n"
        f"COMPANIONS: {json.dumps(companion_info)}\n\n"
        f"FIXED ELEMENTS: {json.dumps(fixed_info)}\n\n"
        "Return a complete GenerationContract as JSON."
    )


# ---------------------------------------------------------------------------
#  Model tier selection
# ---------------------------------------------------------------------------

_MODEL_TIERS = {
    'low': {
        'providers': [
            ('gemini', 'gemini-2.5-flash', 'GOOGLE_API_KEY'),
            ('claude', 'claude-haiku-4-5-20251001', 'ANTHROPIC_API_KEY'),
        ],
    },
    'medium': {
        'providers': [
            ('claude', 'claude-sonnet-4-6', 'ANTHROPIC_API_KEY'),
            ('gemini', 'gemini-2.5-flash', 'GOOGLE_API_KEY'),
        ],
    },
    'high': {
        'providers': [
            ('claude', 'claude-opus-4-6', 'ANTHROPIC_API_KEY'),
            ('claude', 'claude-sonnet-4-6', 'ANTHROPIC_API_KEY'),
        ],
    },
}


# ---------------------------------------------------------------------------
#  Planner AI calls
# ---------------------------------------------------------------------------

def plan_contract(
    user_prompt: str,
    spec: TemplateSpec,
    route: Dict[str, Any],
    provider: str = 'auto',
) -> GenerationContract:
    """Produce a GenerationContract from user prompt + template + route.

    Args:
        user_prompt: The user's natural language request.
        spec: Learned TemplateSpec from the source slide.
        route: Router output (complexity, operations, stage_delta).
        provider: 'auto' for tiered selection, or force a provider.

    Returns:
        Validated GenerationContract.

    Raises:
        PlannerError: If all providers fail or contract is invalid.
    """
    prompt = _build_planner_prompt(user_prompt, spec, route)
    keys = _load_api_keys()
    complexity = route.get('complexity', 'medium')

    # Select model tier
    tier = _MODEL_TIERS.get(complexity, _MODEL_TIERS['medium'])

    errors: List[str] = []
    for prov_type, model_name, key_env in tier['providers']:
        if key_env not in keys:
            errors.append(f"{model_name}: API key {key_env} not configured")
            continue

        try:
            if prov_type == 'gemini':
                raw = _call_gemini_planner(prompt, keys, model_name)
            else:
                raw = _call_claude_planner(prompt, keys, model_name)

            contract = contract_from_dict(raw)

            # Validate
            validation_errors = validate_contract(contract)
            if validation_errors:
                # Try to fix common issues
                contract = _repair_contract(contract, spec, route)
                validation_errors = validate_contract(contract)
                if validation_errors:
                    errors.append(
                        f"{model_name}: invalid contract — "
                        f"{'; '.join(validation_errors)}")
                    continue

            return contract

        except Exception as e:
            errors.append(f"{model_name}: {e}")
            continue

    raise PlannerError(
        f"All planning providers failed: {'; '.join(errors)}")


def _call_gemini_planner(
    prompt: str,
    keys: Dict[str, str],
    model: str = 'gemini-2.5-flash',
) -> dict:
    """Call Gemini for contract planning."""
    from google import genai
    from google.genai.types import GenerateContentConfig

    client = genai.Client(api_key=keys['GOOGLE_API_KEY'])

    response = client.models.generate_content(
        model=model,
        contents=[prompt],
        config=GenerateContentConfig(
            response_mime_type='application/json',
            response_schema=CONTRACT_SCHEMA,
            temperature=0.2,
        ),
    )

    return json.loads(response.text)


def _call_claude_planner(
    prompt: str,
    keys: Dict[str, str],
    model: str = 'claude-sonnet-4-6',
) -> dict:
    """Call Claude for contract planning."""
    import anthropic

    client = anthropic.Anthropic(api_key=keys['ANTHROPIC_API_KEY'])
    schema_text = json.dumps(CONTRACT_SCHEMA, indent=2)

    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=(
            "You are a generation planner for an infographic system. "
            "Return ONLY valid JSON matching the schema provided. "
            "No markdown, no explanation, no code fences. Just the JSON."
        ),
        messages=[{
            "role": "user",
            "content": (
                f"{prompt}\n\n"
                f"Return JSON matching this schema:\n{schema_text}"
            ),
        }],
        temperature=0.2,
    )

    text = response.content[0].text.strip()
    if text.startswith('```'):
        lines = text.split('\n')
        lines = [l for l in lines if not l.strip().startswith('```')]
        text = '\n'.join(lines).strip()

    return json.loads(text)


# ---------------------------------------------------------------------------
#  Contract repair
# ---------------------------------------------------------------------------

def _repair_contract(
    contract: GenerationContract,
    spec: TemplateSpec,
    route: Dict[str, Any],
) -> GenerationContract:
    """Attempt to fix common AI output issues in a contract.

    Common fixes:
    - stage_count doesn't match stages list length
    - Non-sequential indices
    - Missing stages for added count
    """
    # Fix: stage_count vs stages list mismatch
    if contract.stage_count != len(contract.stages):
        if contract.stages:
            contract.stage_count = len(contract.stages)
        elif contract.stage_count > 0:
            # Build default stages
            contract.stages = [
                StageContent(index=i) for i in range(contract.stage_count)
            ]

    # Fix: non-sequential indices
    for i, stage in enumerate(contract.stages):
        stage.index = i

    # Fix: stage_count of 0
    if contract.stage_count < 1:
        target = route.get('target_stage_count', 0)
        if target < 1:
            target = spec.source_stage_count
        contract.stage_count = target
        contract.stages = [
            StageContent(index=i) for i in range(target)
        ]

    return contract


class PlannerError(Exception):
    """All planning providers failed."""
    pass
