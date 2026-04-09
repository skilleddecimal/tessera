"""Generate phase — produce modified PPTX from learned template + user prompt.

The generate phase is the final leg of the pipeline:
  detect -> learn -> generate

Three entry points (from lowest to highest level):
    generate_slide(spec, contract, source_pptx) -> bytes
    generate_from_learned(spec, contract, source_pptx) -> GenerationResult
    generate_from_prompt(pptx_bytes, prompt) -> GenerationResult  [Sprint 3]

The prompt-level entry runs the full pipeline:
    detect -> learn -> route -> plan -> generate
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from learn.types import TemplateSpec

from .contract import GenerationContract, validate_contract
from .engine import generate_elements
from .assembler import build_sp_tree, replace_slide_sp_tree, extract_original_sp_tree
from .xml_ops import extract_theme_color_map


@dataclass
class GenerationResult:
    """Complete generation output."""
    pptx_bytes: bytes                # final PPTX file
    contract: GenerationContract     # the contract that was executed
    report: Dict[str, Any] = field(default_factory=dict)
    # {stage_count_delta, content_changes, property_changes,
    #  validation_issues, corrected, confidence}


def generate_slide(
    spec: TemplateSpec,
    contract: GenerationContract,
    source_pptx_bytes: bytes,
    slide_index: int = 0,
) -> bytes:
    """Generate a modified PPTX from template spec + contract.

    This is the main entry point for generation. It:
    1. Validates the contract
    2. Generates all elements (stages, companions, connectors, fixed)
    3. Assembles into spTree
    4. Injects into a copy of the source PPTX

    Args:
        spec: Learned TemplateSpec with XML blobs, progressions, relationships.
        contract: Generation contract specifying what to produce.
        source_pptx_bytes: Original PPTX file (used as container template).
        slide_index: Which slide to replace.

    Returns:
        Modified PPTX as bytes.

    Raises:
        ValueError: If the contract is invalid.
    """
    # Validate contract
    errors = validate_contract(contract)
    if errors:
        raise ValueError(f"Invalid generation contract: {'; '.join(errors)}")

    # Extract theme color map from source PPTX for theme-aware fill application
    theme_map = extract_theme_color_map(source_pptx_bytes)

    # Generate elements
    stage_groups, companions, connectors, fixed, companion_group_ids = generate_elements(
        spec, contract, theme_map=theme_map)

    # Get original spTree for structure reference
    original_sp_tree = extract_original_sp_tree(
        source_pptx_bytes, slide_index)

    # Assemble spTree (pass spec for z-order-aware interleaving)
    sp_tree = build_sp_tree(
        stage_groups, companions, connectors, fixed,
        original_sp_tree=original_sp_tree,
        spec=spec,
        companion_group_ids=companion_group_ids,
    )

    # Inject into PPTX copy
    return replace_slide_sp_tree(
        source_pptx_bytes, sp_tree, slide_index)


def generate_from_learned(
    spec: TemplateSpec,
    contract: GenerationContract,
    source_pptx_bytes: bytes,
    slide_index: int = 0,
) -> GenerationResult:
    """Generate with full reporting.

    Wraps generate_slide with a report of what was changed.
    """
    pptx_bytes = generate_slide(
        spec, contract, source_pptx_bytes, slide_index)

    report = _build_report(spec, contract)

    return GenerationResult(
        pptx_bytes=pptx_bytes,
        contract=contract,
        report=report,
    )


def _build_report(
    spec: TemplateSpec,
    contract: GenerationContract,
) -> Dict[str, Any]:
    """Build a generation report."""
    stage_delta = contract.stage_count - spec.source_stage_count

    content_changes = []
    for sc in contract.stages:
        changes = {}
        if sc.label is not None:
            changes["label"] = sc.label
        if sc.description is not None:
            changes["description"] = sc.description
        if sc.icon_prompt is not None:
            changes["icon_prompt"] = sc.icon_prompt
        if sc.color_override is not None:
            changes["color_override"] = sc.color_override
        if changes:
            content_changes.append({"stage": sc.index, **changes})

    return {
        "source_stage_count": spec.source_stage_count,
        "target_stage_count": contract.stage_count,
        "stage_count_delta": stage_delta,
        "content_changes": content_changes,
        "property_overrides": dict(contract.property_overrides),
        "companion_overrides": dict(contract.companion_overrides),
        "asset_requests": len(contract.asset_requests),
    }


# ---------------------------------------------------------------------------
#  Sprint 3: Full prompt-to-PPTX pipeline
# ---------------------------------------------------------------------------

def generate_from_prompt(
    pptx_bytes: bytes,
    user_prompt: str,
    slide_index: int = 0,
    pptx_path: Optional[str] = None,
    router_provider: str = 'auto',
    planner_provider: str = 'auto',
) -> GenerationResult:
    """Full pipeline: detect (vision) -> learn -> route -> plan -> generate.

    This is the highest-level entry point. Give it a PPTX file and a
    natural language prompt, and it returns a modified PPTX.

    Uses the full vision-enriched genome detection pipeline
    (detect_slide_genome) for accurate stage identification, role
    classification, and generation hints.

    Args:
        pptx_bytes: Source PPTX file as bytes.
        user_prompt: Natural language request (e.g., "Add a stage called
            Qualification between Planning and Design").
        slide_index: Which slide to process (0-based).
        pptx_path: Path to the PPTX file on disk. If None, writes
            pptx_bytes to a temp file for vision rendering.
        router_provider: 'auto' or force a specific router provider.
        planner_provider: 'auto' or force a specific planner provider.

    Returns:
        GenerationResult with modified PPTX bytes, contract, and report.

    Raises:
        PipelineError: If any phase fails.
    """
    import io
    import tempfile
    from pathlib import Path

    from pptx import Presentation

    from detect import detect_slide_genome
    from learn import learn_template
    from .router import route_prompt, RouterError
    from .planner import plan_contract, PlannerError

    # Vision needs a file path to render the slide image.
    # If no path provided, write bytes to a temp file.
    tmp_file = None
    try:
        if pptx_path is None:
            tmp_file = tempfile.NamedTemporaryFile(
                suffix='.pptx', delete=False)
            tmp_file.write(pptx_bytes)
            tmp_file.close()
            pptx_path = tmp_file.name

        # --- Phase 1: Detect (vision-enriched) ---
        prs = Presentation(io.BytesIO(pptx_bytes))
        slide = prs.slides[slide_index]
        sp_tree = slide.shapes._spTree
        slide_w = prs.slide_width
        slide_h = prs.slide_height

        enriched = detect_slide_genome(
            sp_tree, slide_w, slide_h,
            pptx_path=Path(pptx_path),
            slide_num=slide_index + 1,
            slide=slide,
        )
        det = enriched.detection

        if len(det.stages) < 1:
            raise PipelineError(
                "Detection failed: no stages found in the slide. "
                f"Confidence: {enriched.adjusted_confidence:.2f}")

        # --- Phase 2: Learn (with vision hints) ---
        spec = learn_template(
            det, det.all_elements, slide_w, slide_h, enriched=enriched)

        # --- Phase 3: Route ---
        route = route_prompt(user_prompt, spec, provider=router_provider)

        # --- Phase 4: Plan ---
        contract = plan_contract(
            user_prompt, spec, route, provider=planner_provider)

        # --- Phase 5: Generate ---
        result = generate_from_learned(
            spec, contract, pptx_bytes, slide_index)

        # Enrich report with pipeline metadata
        result.report['pipeline'] = {
            'detection_stages': len(det.stages),
            'detection_confidence': enriched.adjusted_confidence,
            'detection_agreements': enriched.agreements,
            'router_complexity': route.get('complexity'),
            'router_operations': route.get('operations'),
            'router_summary': route.get('summary'),
        }

        return result

    except (RouterError, PlannerError) as e:
        raise PipelineError(f"AI planning failed: {e}") from e
    except ValueError as e:
        raise PipelineError(f"Validation failed: {e}") from e
    except PipelineError:
        raise
    except Exception as e:
        raise PipelineError(f"Pipeline error: {e}") from e
    finally:
        # Clean up temp file
        if tmp_file is not None:
            try:
                Path(tmp_file.name).unlink(missing_ok=True)
            except OSError:
                pass


class PipelineError(Exception):
    """Full pipeline execution failed."""
    pass
