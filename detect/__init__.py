"""Detection pipeline — understand slide structure.

Public API:
    ingest_slide(pptx_bytes, slide_index) -> SlideData
    flatten_slide(slide_data) -> List[FlatElement]
    extract_genome(elements, slide_data) -> List[GenomeElement]
"""

from .types import (
    SlideData, ThemeData, FlatElement, GenomeElement, EnrichedElement,
    DetectionResult, BBox, VisionResult, ColorRef, FillInfo, OutlineInfo,
    TextInfo, TextParagraph, TextRun, EffectsInfo, AnimationEffect,
    VisualPath, PathSegment, BulletInfo,
)
from .ingest import ingest_slide
from .flatten import flatten_slide
from .genome import extract_genome
