"""Detection pipeline — understand slide structure.

Public API:
    detect_slide(pptx_bytes, slide_index) -> DetectionResult
"""

from .types import (
    SlideData, FlatElement, GenomeElement, EnrichedElement,
    DetectionResult, BBox, VisionResult,
)
from .ingest import ingest_slide
