"""Template extractor — pick representative stage and serialize XML.

Selects one stage as the clone template, serializes its XML elements,
and computes a structural hash for roundtrip validation.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Tuple

from detect.types import ElementRecord


def extract_stage_template(
    stages: List[List[ElementRecord]],
) -> Tuple[List[str], str]:
    """Extract the clone-ready XML blobs from the representative stage.

    Picks the stage with the most elements (or the first if tied) as
    the template. Serializes each element's XML to a string.

    Args:
        stages: Ordered stage list from detection.

    Returns:
        (xml_blobs, structural_hash) where xml_blobs is one serialized
        XML string per element in the template stage, and structural_hash
        is a fingerprint for roundtrip validation.
    """
    if not stages:
        return [], ""

    # Pick the stage with the median element count (most representative)
    # If all equal, pick stage 0 (the "first" in order)
    counts = [len(s) for s in stages]
    median_count = sorted(counts)[len(counts) // 2]

    template_idx = 0
    for i, s in enumerate(stages):
        if len(s) == median_count:
            template_idx = i
            break

    template_stage = stages[template_idx]
    xml_blobs = []
    hash_parts = []

    for el in template_stage:
        blob = _serialize_element_xml(el)
        xml_blobs.append(blob)
        hash_parts.append(blob)

    structural_hash = hashlib.sha256(
        "|".join(hash_parts).encode("utf-8")
    ).hexdigest()[:16]

    return xml_blobs, structural_hash


def extract_element_xml(el: ElementRecord) -> str:
    """Serialize a single element's XML to string."""
    return _serialize_element_xml(el)


def _serialize_element_xml(el: ElementRecord) -> str:
    """Serialize an element's XML to a UTF-8 string.

    Handles both lxml elements and the case where xml_element is None
    (e.g., SmartArt synthetic elements).
    """
    xml_el = el.xml_element
    if xml_el is None:
        return ""

    try:
        from lxml import etree
        return etree.tostring(xml_el, encoding="unicode")
    except Exception:
        return ""
