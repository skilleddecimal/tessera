"""Complexity Router — classifies user prompts into operation tiers.

The router is the first AI call in the generation pipeline. It takes the
user's natural language prompt + a summary of the detected template and
returns a structured classification:

- complexity: low / medium / high
- operations: list of what needs to happen (add_stages, remove_stages,
  recolor, relabel, restyle, restructure, generate_assets)
- stage_delta: how many stages to add/remove (0 if not applicable)
- summary: one-line restatement of intent

This classification drives model selection in the planner:
  low    → Gemini Flash (fast, cheap — simple add/remove/relabel)
  medium → Claude Sonnet (nuanced planning — multi-operation, recolor)
  high   → Claude Opus (complex redesign — restructure, theme changes)

Uses the same provider infrastructure as detect/vision_providers.py.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from learn.types import TemplateSpec


# ---------------------------------------------------------------------------
#  Router schema — what we ask the AI to return
# ---------------------------------------------------------------------------

ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "complexity": {
            "type": "string",
            "enum": ["low", "medium", "high"],
            "description": (
                "low: single operation like add/remove 1 stage or relabel. "
                "medium: multiple operations or color changes. "
                "high: full redesign, theme change, or structural overhaul."
            ),
        },
        "operations": {
            "type": "array",
            "items": {
                "type": "string",
                "enum": [
                    "add_stages", "remove_stages", "relabel",
                    "recolor", "restyle", "restructure",
                    "generate_assets", "change_theme",
                ],
            },
            "description": "List of operations the prompt requires.",
        },
        "stage_delta": {
            "type": "integer",
            "description": (
                "Net change in stage count. Positive = add, negative = remove, "
                "0 = same count. If the user says 'add 2 stages', this is +2."
            ),
        },
        "target_stage_count": {
            "type": "integer",
            "description": (
                "Total stages in the output. If source has 4 and user says "
                "'add 2', this is 6. If unclear, use 0 and let planner decide."
            ),
        },
        "summary": {
            "type": "string",
            "description": "One-line restatement of the user's intent.",
        },
    },
    "required": ["complexity", "operations", "stage_delta", "summary"],
}


# ---------------------------------------------------------------------------
#  Template summary for the router prompt
# ---------------------------------------------------------------------------

def summarize_template(spec: TemplateSpec) -> str:
    """Build a concise text summary of the template for the router prompt."""
    lines = [
        f"Source slide: {spec.source_stage_count} stages",
        f"Pattern: {spec.pattern_type}",
        f"Elements per stage: {spec.stage_element_count}",
        f"Companions: {len(spec.companions)}",
        f"Connectors: {len(spec.connectors)}",
        f"Fixed elements: {len(spec.fixed)}",
        f"Detection confidence: {spec.detection_confidence:.2f}",
    ]

    # Add companion purposes
    purposes = set()
    for c in spec.companions:
        if c.purpose:
            purposes.add(c.purpose)
    if purposes:
        lines.append(f"Companion roles: {', '.join(sorted(purposes))}")

    # Add variable properties summary
    var_roles = set()
    for v in spec.variables:
        var_roles.add(v.element_role)
    if var_roles:
        lines.append(f"Addressable variables: {', '.join(sorted(var_roles))}")

    # Add current stage labels
    stage_labels = []
    for v in spec.variables:
        if v.element_role == "stage_label" and v.current_value:
            stage_labels.append(
                f"S{v.stage_index}: {str(v.current_value)[:40]}")
    if stage_labels:
        lines.append(f"Stage labels: {'; '.join(stage_labels)}")

    # Add progression info
    prog_names = list(spec.progressions.keys())
    if prog_names:
        lines.append(f"Property progressions: {', '.join(prog_names[:8])}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
#  API key loading (reuse from vision_providers)
# ---------------------------------------------------------------------------

def _load_api_keys() -> Dict[str, str]:
    """Load API keys from environment and .env files."""
    keys: Dict[str, str] = {}
    key_names = ('GOOGLE_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY')

    for name in key_names:
        val = os.environ.get(name, '')
        if val:
            keys[name] = val

    for env_path in [
        Path(__file__).parent.parent / '.env',
        Path(__file__).parent.parent.parent / '.env',
    ]:
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                for name in key_names:
                    if line.startswith(f'{name}=') and name not in keys:
                        keys[name] = (
                            line.split('=', 1)[1].strip().strip('"').strip("'")
                        )

    return keys


# ---------------------------------------------------------------------------
#  Router AI call
# ---------------------------------------------------------------------------

def _build_router_prompt(user_prompt: str, template_summary: str) -> str:
    """Build the prompt sent to the routing model."""
    return (
        "You are a complexity router for an infographic generation system. "
        "Given the user's request and a summary of the source template, "
        "classify the request.\n\n"
        f"USER REQUEST:\n{user_prompt}\n\n"
        f"SOURCE TEMPLATE:\n{template_summary}\n\n"
        "Classify this request. Return JSON matching the schema provided."
    )


def route_prompt(
    user_prompt: str,
    spec: TemplateSpec,
    provider: str = 'auto',
) -> Dict[str, Any]:
    """Route a user prompt through the complexity classifier.

    Args:
        user_prompt: The user's natural language request.
        spec: Learned TemplateSpec from the source slide.
        provider: 'auto' for Gemini Flash, or force a specific provider.

    Returns:
        Dict with complexity, operations, stage_delta, summary.

    Raises:
        RouterError: If all providers fail.
    """
    template_summary = summarize_template(spec)
    prompt = _build_router_prompt(user_prompt, template_summary)
    keys = _load_api_keys()
    schema = ROUTER_SCHEMA

    # Try providers in order: Gemini Flash (fast) → Claude Haiku → Claude Sonnet
    providers = _build_provider_chain(provider, keys)
    errors: List[str] = []

    for prov in providers:
        try:
            raw = prov['call'](prompt, schema, keys)
            return _normalize_router_response(raw, spec)
        except Exception as e:
            errors.append(f"{prov['name']}: {e}")
            continue

    raise RouterError(
        f"All routing providers failed: {'; '.join(errors)}")


def _build_provider_chain(
    preferred: str,
    keys: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Build ordered list of providers to try."""
    chain = [
        {
            'name': 'gemini_flash',
            'call': _call_gemini_text,
            'key': 'GOOGLE_API_KEY',
        },
        {
            'name': 'claude_haiku',
            'call': _call_claude_text,
            'key': 'ANTHROPIC_API_KEY',
        },
    ]

    if preferred != 'auto':
        chain = [p for p in chain if preferred in p['name']] or chain

    # Filter to providers with keys available
    return [p for p in chain if p['key'] in keys]


def _call_gemini_text(
    prompt: str,
    schema: dict,
    keys: Dict[str, str],
) -> dict:
    """Call Gemini Flash for text-only routing (no image needed)."""
    from google import genai
    from google.genai.types import GenerateContentConfig

    client = genai.Client(api_key=keys['GOOGLE_API_KEY'])

    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=[prompt],
        config=GenerateContentConfig(
            response_mime_type='application/json',
            response_schema=schema,
            temperature=0.1,
        ),
    )

    return json.loads(response.text)


def _call_claude_text(
    prompt: str,
    schema: dict,
    keys: Dict[str, str],
) -> dict:
    """Call Claude Haiku as fallback router."""
    import anthropic

    client = anthropic.Anthropic(api_key=keys['ANTHROPIC_API_KEY'])
    schema_text = json.dumps(schema, indent=2)

    response = client.messages.create(
        model='claude-haiku-4-5-20251001',
        max_tokens=1024,
        system=(
            "You are a complexity router. Return ONLY valid JSON "
            "matching the schema provided. No other text."
        ),
        messages=[{
            "role": "user",
            "content": (
                f"{prompt}\n\n"
                f"Return JSON matching this schema:\n{schema_text}"
            ),
        }],
        temperature=0.1,
    )

    text = response.content[0].text.strip()
    if text.startswith('```'):
        lines = text.split('\n')
        lines = [l for l in lines if not l.strip().startswith('```')]
        text = '\n'.join(lines).strip()

    return json.loads(text)


def _normalize_router_response(
    raw: dict,
    spec: TemplateSpec,
) -> Dict[str, Any]:
    """Normalize and validate the router response."""
    result = dict(raw)

    # Ensure complexity is valid
    if result.get('complexity') not in ('low', 'medium', 'high'):
        result['complexity'] = 'medium'

    # Ensure operations is a list
    if not isinstance(result.get('operations'), list):
        result['operations'] = []

    valid_ops = {
        'add_stages', 'remove_stages', 'relabel', 'recolor',
        'restyle', 'restructure', 'generate_assets', 'change_theme',
    }
    result['operations'] = [
        op for op in result['operations'] if op in valid_ops
    ]

    # Ensure stage_delta is int
    try:
        result['stage_delta'] = int(result.get('stage_delta', 0))
    except (ValueError, TypeError):
        result['stage_delta'] = 0

    # Compute target_stage_count if not provided
    if not result.get('target_stage_count'):
        result['target_stage_count'] = max(
            1, spec.source_stage_count + result['stage_delta'])

    # Ensure summary
    if not result.get('summary'):
        result['summary'] = 'Unknown operation'

    return result


class RouterError(Exception):
    """All routing providers failed."""
    pass
