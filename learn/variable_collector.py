"""Variable collector — identify prompt-addressable properties.

Scans detection results for properties that generation can modify
based on prompt context: titles, subtitles, stage labels, descriptions,
colors, icons. Uses vision_purpose metadata to classify each property.
"""

from __future__ import annotations

from typing import Any, Dict, List

from detect.types import (
    CompanionRecord, DetectionResult, ElementRecord,
)
from .types import VariableProperty


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def collect_variables(
    result: DetectionResult,
) -> List[VariableProperty]:
    """Identify all prompt-addressable variable properties.

    Scans fixed elements, companions, and stage elements for properties
    that generation should be able to modify:
    - Title text and formatting
    - Subtitle text
    - Per-stage label text
    - Per-stage description text
    - Stage fill colors
    - Icon references

    Args:
        result: DetectionResult with vision_purpose stamped on elements.

    Returns:
        List of VariableProperty, sorted by role priority.
    """
    variables: List[VariableProperty] = []

    # Fixed elements: titles, subtitles, descriptions
    for el in result.fixed:
        purpose = el.metadata.get("vision_purpose", "").lower()
        text = el.metadata.get("text_content", "")

        if "title" in purpose and "sub" not in purpose:
            variables.append(VariableProperty(
                element_role="title",
                element_index=el.index,
                property_path="text_content",
                current_value=text,
            ))
            # Also expose font properties for title
            _add_font_variables(variables, el, "title")

        elif "subtitle" in purpose or "category" in purpose:
            variables.append(VariableProperty(
                element_role="subtitle",
                element_index=el.index,
                property_path="text_content",
                current_value=text,
            ))

        elif "description" in purpose and text:
            variables.append(VariableProperty(
                element_role="description",
                element_index=el.index,
                property_path="text_content",
                current_value=text,
            ))

    # Stage elements: labels, colors
    for si, stage_els in enumerate(result.stages):
        for el in stage_els:
            text = el.metadata.get("text_content", "")
            color = el.metadata.get("fill_color", "")
            purpose = el.metadata.get("vision_purpose", "").lower()

            # Stage fill color
            if color and len(color) == 6:
                variables.append(VariableProperty(
                    element_role="stage_color",
                    element_index=el.index,
                    property_path="fill_color",
                    current_value=color,
                    stage_index=si,
                ))

            # Stage text (label within the shape)
            if text:
                variables.append(VariableProperty(
                    element_role="stage_label",
                    element_index=el.index,
                    property_path="text_content",
                    current_value=text,
                    stage_index=si,
                ))

    # Companions: stage labels, descriptions, icons
    for comp in result.companions:
        el = comp.element
        purpose = el.metadata.get("vision_purpose", "").lower()
        text = el.metadata.get("text_content", "")

        if ("label" in purpose or "title" in purpose
                or "identifier" in purpose) and text:
            variables.append(VariableProperty(
                element_role="stage_label",
                element_index=el.index,
                property_path="text_content",
                current_value=text,
                stage_index=comp.anchor_stage,
            ))

        elif "description" in purpose and text:
            variables.append(VariableProperty(
                element_role="stage_description",
                element_index=el.index,
                property_path="text_content",
                current_value=text,
                stage_index=comp.anchor_stage,
            ))

        elif "icon" in purpose:
            variables.append(VariableProperty(
                element_role="icon",
                element_index=el.index,
                property_path="icon_reference",
                current_value=el.metadata.get("preset_geom", ""),
                stage_index=comp.anchor_stage,
            ))

        # Companion color if it varies per stage
        color = el.metadata.get("fill_color", "")
        if color and len(color) == 6:
            variables.append(VariableProperty(
                element_role="companion_color",
                element_index=el.index,
                property_path="fill_color",
                current_value=color,
                stage_index=comp.anchor_stage,
            ))

    # Sort: title first, then subtitle, then stage properties
    role_priority = {
        "title": 0, "subtitle": 1, "description": 2,
        "stage_color": 3, "stage_label": 4, "stage_description": 5,
        "icon": 6, "companion_color": 7, "title_font": 8,
    }
    variables.sort(key=lambda v: (
        role_priority.get(v.element_role, 99),
        v.stage_index if v.stage_index is not None else -1,
    ))

    return variables


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

def _add_font_variables(
    variables: List[VariableProperty],
    el: ElementRecord,
    base_role: str,
) -> None:
    """Add font-related variable properties for a text element."""
    runs = el.metadata.get("text_runs", [])
    if not runs:
        return

    # Use the first run's properties as representative
    run = runs[0]

    font_family = run.get("font_family", "")
    if font_family:
        variables.append(VariableProperty(
            element_role=f"{base_role}_font",
            element_index=el.index,
            property_path="font_family",
            current_value=font_family,
        ))

    font_size = run.get("font_size_pt")
    if font_size:
        variables.append(VariableProperty(
            element_role=f"{base_role}_font",
            element_index=el.index,
            property_path="font_size_pt",
            current_value=font_size,
        ))

    color = run.get("color", "")
    if color:
        variables.append(VariableProperty(
            element_role=f"{base_role}_font",
            element_index=el.index,
            property_path="font_color",
            current_value=color,
        ))
