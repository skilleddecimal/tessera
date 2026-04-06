"""Generation Contract — the structured specification for what to generate.

The Generation Contract is the bridge between the AI planner (which interprets
the user's prompt) and the generation engine (which produces the PPTX). It
contains exactly the decisions the engine needs:

1. How many stages?
2. What content per stage?
3. What property overrides?
4. What assets to generate?
5. What to preserve from source?

Everything not in the contract comes from the learned TemplateSpec.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class StageContent:
    """Content specification for one stage in the output."""
    index: int                              # position in output (0-based)
    label: Optional[str] = None             # None = keep from progression
    description: Optional[str] = None       # None = keep from progression
    icon_prompt: Optional[str] = None       # None = keep existing / interpolate
    color_override: Optional[str] = None    # hex color; None = use progression


@dataclass
class AssetRequest:
    """A request to generate an icon or image."""
    asset_type: str          # "icon" or "image"
    prompt: str              # generation prompt
    target_stage: int        # which stage to apply to
    target_element: str = "" # element role within stage (e.g., "icon", "picture")
    width: int = 0           # desired width in EMU (0 = match source)
    height: int = 0          # desired height in EMU (0 = match source)


@dataclass
class GenerationContract:
    """Complete specification for generating a modified slide.

    The AI planner fills this out; the engine executes it.
    Fields set to None mean "use the learned progression value."
    """
    stage_count: int = 0
    stages: List[StageContent] = field(default_factory=list)

    # Companion/fixed element content overrides
    # Keys are variable names from TemplateSpec.variables
    # (e.g., "title", "subtitle", "stage_description")
    companion_overrides: Dict[str, Optional[str]] = field(default_factory=dict)

    # Property overrides — applied to ALL stages unless per-stage list provided
    # e.g., {"fill_color": "#0066CC"} or {"fill_color": ["#FF0000", "#00FF00", ...]}
    property_overrides: Dict[str, Any] = field(default_factory=dict)

    # What NOT to change (informational — engine preserves by default)
    preserve_from_source: List[str] = field(default_factory=list)

    # Assets to generate (icons, images)
    asset_requests: List[AssetRequest] = field(default_factory=list)


def validate_contract(contract: GenerationContract) -> List[str]:
    """Validate a generation contract for consistency.

    Returns list of error messages (empty = valid).
    """
    errors = []

    if contract.stage_count < 1:
        errors.append("stage_count must be >= 1")

    if len(contract.stages) != contract.stage_count:
        errors.append(
            f"stages list length ({len(contract.stages)}) != "
            f"stage_count ({contract.stage_count})")

    # Check indices are sequential
    indices = [s.index for s in contract.stages]
    expected = list(range(contract.stage_count))
    if indices != expected:
        errors.append(
            f"stage indices must be sequential 0..{contract.stage_count-1}, "
            f"got {indices}")

    # Check per-stage property overrides have correct length
    for key, val in contract.property_overrides.items():
        if isinstance(val, list) and len(val) != contract.stage_count:
            errors.append(
                f"property_override '{key}' has {len(val)} values "
                f"but stage_count is {contract.stage_count}")

    # Check asset requests reference valid stages
    for req in contract.asset_requests:
        if req.target_stage < 0 or req.target_stage >= contract.stage_count:
            errors.append(
                f"asset request targets stage {req.target_stage} "
                f"but only {contract.stage_count} stages exist")

    return errors


def _clean_null(value: Any) -> Any:
    """Convert literal 'null' strings from AI output to None."""
    if isinstance(value, str) and value.strip().lower() == 'null':
        return None
    return value


def contract_from_dict(data: Dict[str, Any]) -> GenerationContract:
    """Parse a generation contract from a dictionary (e.g., AI output).

    Tolerant of missing fields — uses defaults for anything not specified.
    Converts literal "null" strings (common Gemini quirk) to None.
    """
    contract = GenerationContract()
    contract.stage_count = data.get("stage_count", 0)

    for s in data.get("stages", []):
        contract.stages.append(StageContent(
            index=s.get("index", len(contract.stages)),
            label=_clean_null(s.get("label")),
            description=_clean_null(s.get("description")),
            icon_prompt=_clean_null(s.get("icon_prompt")),
            color_override=_clean_null(s.get("color_override")),
        ))

    contract.companion_overrides = data.get("companion_overrides", {})
    contract.property_overrides = data.get("property_overrides", {})
    contract.preserve_from_source = data.get("preserve_from_source", [])

    for a in data.get("asset_requests", []):
        contract.asset_requests.append(AssetRequest(
            asset_type=a.get("asset_type", "icon"),
            prompt=a.get("prompt", ""),
            target_stage=a.get("target_stage", 0),
            target_element=a.get("target_element", ""),
            width=a.get("width", 0),
            height=a.get("height", 0),
        ))

    return contract
