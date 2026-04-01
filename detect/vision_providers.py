"""Multi-provider vision fallback: Gemini → Claude → GPT-4o.

Automatic fallback chain ensures vision never fails due to a single
provider outage or rate limit. All providers return identical JSON
structure via response normalization.

Architecture:
    Gemini (primary)  — schema-enforced structured output
    Claude (fallback) — prompt-based JSON, Anthropic SDK
    GPT-4o (tertiary) — JSON mode, OpenAI SDK

Each provider has its own _call_* method. The router tries them in
order, catching rate limits, auth failures, timeouts, and parse errors.
Response normalization fills missing fields and coerces types so the
pipeline receives the same dict structure regardless of provider.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
#  API key loading
# ---------------------------------------------------------------------------

_cached_keys: Optional[Dict[str, str]] = None


def _load_api_keys() -> Dict[str, str]:
    """Load all vision API keys from environment and .env files."""
    global _cached_keys
    if _cached_keys is not None:
        return _cached_keys

    keys: Dict[str, str] = {}
    key_names = ('GOOGLE_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY')

    # Check environment variables first
    for name in key_names:
        val = os.environ.get(name, '')
        if val:
            keys[name] = val

    # Fill from .env files (project and parent)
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
                        keys[name] = line.split('=', 1)[1].strip().strip('"').strip("'")

    _cached_keys = keys
    return keys


# ---------------------------------------------------------------------------
#  Provider implementations
# ---------------------------------------------------------------------------

def _call_gemini(
    image_bytes: bytes,
    schema: dict,
    prompt: str,
    model: str = 'gemini-2.5-flash',
) -> dict:
    """Call Gemini with schema-enforced structured output."""
    from google import genai
    from google.genai.types import GenerateContentConfig, Part

    keys = _load_api_keys()
    api_key = keys.get('GOOGLE_API_KEY', '')
    if not api_key:
        raise AuthError('GOOGLE_API_KEY not available')

    client = genai.Client(api_key=api_key)
    image_part = Part.from_bytes(data=image_bytes, mime_type='image/png')

    response = client.models.generate_content(
        model=model,
        contents=[prompt, image_part],
        config=GenerateContentConfig(
            response_mime_type='application/json',
            response_schema=schema,
            temperature=0.1,
        ),
    )

    return json.loads(response.text)


def _call_claude(
    image_bytes: bytes,
    schema: dict,
    prompt: str,
    model: str = 'claude-sonnet-4-20250514',
) -> dict:
    """Call Claude with prompt-based JSON output."""
    import anthropic

    keys = _load_api_keys()
    api_key = keys.get('ANTHROPIC_API_KEY', '')
    if not api_key:
        raise AuthError('ANTHROPIC_API_KEY not available')

    client = anthropic.Anthropic(api_key=api_key)

    # Build schema description for Claude (no native schema enforcement)
    schema_text = json.dumps(schema, indent=2)
    system_msg = (
        "You are a vision analysis system for PowerPoint slides. "
        "You MUST return ONLY valid JSON matching the exact schema provided. "
        "No markdown, no explanation, no code fences. Just the JSON object."
    )

    b64_image = base64.standard_b64encode(image_bytes).decode('utf-8')

    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=system_msg,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": b64_image,
                    },
                },
                {
                    "type": "text",
                    "text": (
                        f"{prompt}\n\n"
                        f"Return your analysis as a single JSON object matching "
                        f"this EXACT schema:\n{schema_text}\n\n"
                        f"CRITICAL: Return ONLY the JSON. No other text."
                    ),
                },
            ],
        }],
        temperature=0.1,
    )

    # Extract text from response
    text = response.content[0].text.strip()

    # Strip markdown fences if present
    if text.startswith('```'):
        lines = text.split('\n')
        # Remove first line (```json) and last line (```)
        lines = [l for l in lines if not l.strip().startswith('```')]
        text = '\n'.join(lines).strip()

    return json.loads(text)


def _call_gpt4o(
    image_bytes: bytes,
    schema: dict,
    prompt: str,
    model: str = 'gpt-4o',
) -> dict:
    """Call GPT-4o with JSON mode."""
    from openai import OpenAI

    keys = _load_api_keys()
    api_key = keys.get('OPENAI_API_KEY', '')
    if not api_key:
        raise AuthError('OPENAI_API_KEY not available')

    client = OpenAI(api_key=api_key)

    b64_image = base64.standard_b64encode(image_bytes).decode('utf-8')
    schema_text = json.dumps(schema, indent=2)

    system_msg = (
        "You are a vision analysis system for PowerPoint slides. "
        "Return ONLY valid JSON matching the provided schema. "
        "No markdown, no explanation."
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_msg},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"{prompt}\n\n"
                            f"Return JSON matching this schema:\n{schema_text}"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{b64_image}",
                        },
                    },
                ],
            },
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
        max_tokens=4096,
    )

    text = response.choices[0].message.content.strip()
    return json.loads(text)


# ---------------------------------------------------------------------------
#  Error types
# ---------------------------------------------------------------------------

class AuthError(Exception):
    """API key missing or invalid."""
    pass


class AllProvidersFailedError(Exception):
    """All vision providers failed."""
    def __init__(self, errors: List[str]):
        self.errors = errors
        super().__init__(f"All vision providers failed: {'; '.join(errors)}")


# ---------------------------------------------------------------------------
#  Response normalization
# ---------------------------------------------------------------------------

def _normalize_response(raw: dict, schema: dict) -> dict:
    """Ensure response matches expected structure regardless of provider.

    - Fill missing optional fields with sensible defaults
    - Coerce types (string "5" → int 5 for integer fields)
    - Clamp ranges (pattern_confidence to 1-10)
    - Normalize stage_regions format
    """
    result = dict(raw)

    # Type coercion for integer fields
    int_fields = [
        'stage_count', 'shapes_per_stage', 'min_stages', 'max_stages',
        'pattern_confidence', 'detection_quality_score',
        'semantic_order_confidence', 'semantic_min_stages', 'semantic_max_stages',
        'grouping_quality', 'companion_consistency',
    ]
    for field in int_fields:
        if field in result:
            try:
                result[field] = int(result[field])
            except (ValueError, TypeError):
                result[field] = 0

    # Clamp 1-10 range fields
    range_fields = [
        'pattern_confidence', 'detection_quality_score',
        'semantic_order_confidence', 'grouping_quality',
        'companion_consistency',
    ]
    for field in range_fields:
        if field in result:
            result[field] = max(1, min(10, result[field]))

    # Boolean coercion
    for field in ['infographic_detected', 'has_real_content']:
        if field in result and not isinstance(result[field], bool):
            val = result[field]
            if isinstance(val, str):
                result[field] = val.lower() in ('true', '1', 'yes')
            else:
                result[field] = bool(val)

    # Ensure arrays exist
    for field in ['stage_regions', 'stage_text_content', 'companion_map',
                  'semantic_stage_order']:
        if field not in result or not isinstance(result[field], list):
            result[field] = []

    # Ensure strings exist
    str_defaults = {
        'layout_description': '',
        'pattern_type': 'unknown',
        'flow_direction': 'unknown',
        'visual_hierarchy': '',
        'construction_technique': '',
        'slide_topic': '',
        'slide_domain': '',
        'slide_content_type': '',
        'semantic_order_reasoning': '',
        'semantic_order_source': 'indeterminate',
        'anchor_point': '',
        'growth_direction': '',
        'axis_validation': '',
        'creator_intent': 'unknown',
    }
    for field, default in str_defaults.items():
        if field not in result or not isinstance(result[field], str):
            result[field] = result.get(field, default) or default

    # Validate pattern_type enum
    valid_patterns = {
        'linear_horizontal', 'linear_vertical', 'radial',
        'grid', 'freeform', 'unknown',
    }
    if result.get('pattern_type', '') not in valid_patterns:
        result['pattern_type'] = 'unknown'

    # Validate flow_direction enum
    valid_flows = {
        'left_to_right', 'right_to_left', 'top_to_bottom',
        'bottom_to_top', 'clockwise', 'counterclockwise',
        'center_outward', 'unknown',
    }
    if result.get('flow_direction', '') not in valid_flows:
        result['flow_direction'] = 'unknown'

    # Normalize stage_regions: ensure each has x_pct/y_pct/w_pct/h_pct
    normalized_regions = []
    for region in result.get('stage_regions', []):
        if isinstance(region, dict):
            if 'x_pct' in region:
                normalized_regions.append(region)
            elif 'bbox_pct' in region:
                bp = region.get('bbox_pct', {})
                normalized_regions.append({
                    'stage_n': region.get('stage_n', 0),
                    'x_pct': bp.get('x', 0),
                    'y_pct': bp.get('y', 0),
                    'w_pct': bp.get('w', 0),
                    'h_pct': bp.get('h', 0),
                })
            else:
                normalized_regions.append(region)
    result['stage_regions'] = normalized_regions

    # Fill integer defaults
    int_defaults = {
        'stage_count': 0,
        'shapes_per_stage': 1,
        'min_stages': 0,
        'max_stages': 0,
        'pattern_confidence': 5,
        'detection_quality_score': 5,
        'semantic_order_confidence': 0,
        'semantic_min_stages': 0,
        'semantic_max_stages': 0,
        'grouping_quality': 0,
        'companion_consistency': 0,
    }
    for field, default in int_defaults.items():
        if field not in result:
            result[field] = default

    return result


def _validate_required_fields(response: dict, schema: dict) -> None:
    """Check that required fields are present. Raises ValueError if not."""
    required = schema.get('required', [])
    missing = [f for f in required if f not in response]
    if missing:
        raise ValueError(f"Missing required fields: {missing}")


# ---------------------------------------------------------------------------
#  Provider router
# ---------------------------------------------------------------------------

# Ordered fallback chain
_PROVIDERS = [
    {
        'name': 'gemini',
        'call': _call_gemini,
        'api_key_env': 'GOOGLE_API_KEY',
    },
    {
        'name': 'claude',
        'call': _call_claude,
        'api_key_env': 'ANTHROPIC_API_KEY',
    },
    {
        'name': 'gpt4o',
        'call': _call_gpt4o,
        'api_key_env': 'OPENAI_API_KEY',
    },
]


def analyze_with_fallback(
    image_bytes: bytes,
    schema: dict,
    prompt: str,
    preferred_provider: str = 'auto',
) -> Tuple[dict, str]:
    """Call vision providers with automatic fallback.

    Tries providers in order: gemini → claude → gpt4o.
    Each provider's response is normalized and validated.

    Args:
        image_bytes: PNG image bytes.
        schema: JSON schema for the expected response.
        prompt: Analysis prompt text.
        preferred_provider: 'auto' for fallback chain, or force
            a specific provider ('gemini', 'claude', 'gpt4o').

    Returns:
        (parsed_normalized_response, provider_name)

    Raises:
        AllProvidersFailedError: All providers failed.
    """
    keys = _load_api_keys()

    # Build provider order
    if preferred_provider != 'auto':
        providers = [p for p in _PROVIDERS if p['name'] == preferred_provider]
        if not providers:
            providers = list(_PROVIDERS)
    else:
        providers = list(_PROVIDERS)

    errors: List[str] = []
    for provider in providers:
        # Skip if API key not available
        if provider['api_key_env'] not in keys:
            errors.append(f"{provider['name']}: API key not configured")
            continue

        try:
            raw = provider['call'](image_bytes, schema, prompt)
            normalized = _normalize_response(raw, schema)
            _validate_required_fields(normalized, schema)
            return normalized, provider['name']

        except AuthError as e:
            errors.append(f"{provider['name']}: auth error — {e}")
            continue

        except json.JSONDecodeError as e:
            errors.append(f"{provider['name']}: JSON parse error — {e}")
            continue

        except ValueError as e:
            errors.append(f"{provider['name']}: validation error — {e}")
            continue

        except Exception as e:
            err_str = str(e).lower()
            # Catch rate limits, quotas, and transient errors
            if any(kw in err_str for kw in (
                'rate', 'quota', 'resource_exhausted', '429', '503',
                'overloaded', 'capacity', 'too many',
            )):
                errors.append(f"{provider['name']}: rate limited — {e}")
            else:
                errors.append(f"{provider['name']}: {type(e).__name__} — {e}")
            continue

    raise AllProvidersFailedError(errors)
