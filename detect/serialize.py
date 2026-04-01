"""Serialization for detection results — Phase V2 storage layer.

Converts EnrichedDetectionResult to/from JSON-serializable dicts.
This is the bridge between detection and the learn/generate pipeline:
- Detection produces an EnrichedDetectionResult
- serialize_enriched() converts it to a dict storable as JSON
- The learn phase reads this JSON and stores vision_hints in the DB
- The generate phase reads vision_hints from the DB (never calls vision)

Follows Rule 7: the serialized output is self-sufficient for learning.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from .types import (BBox, CompanionRecord, ConnectorRecord, DetectionResult,
                    ElementRecord, EnrichedDetectionResult, VisionHints)


def serialize_enriched(enriched: EnrichedDetectionResult) -> Dict[str, Any]:
    """Convert an EnrichedDetectionResult to a JSON-serializable dict.

    Strips non-serializable fields (lxml elements, group chains) and
    preserves everything the learn phase needs.
    """
    det = enriched.detection

    return {
        'detection': {
            'stages': [
                [_serialize_element(el) for el in stage]
                for stage in det.stages
            ],
            'companions': [_serialize_companion(c) for c in det.companions],
            'connectors': [_serialize_connector(c) for c in det.connectors],
            'fixed': [_serialize_element(el) for el in det.fixed],
            'pattern_type': det.pattern_type,
            'pattern_params': det.pattern_params,
            'confidence': det.confidence,
            'element_count': len(det.all_elements),
        },
        'stage_order': enriched.stage_order,
        'adjusted_confidence': enriched.adjusted_confidence,
        'agreements': enriched.agreements,
        'disagreements': enriched.disagreements,
        'vision_hints': _serialize_hints(enriched.vision_hints),
        'role_changes': enriched.role_changes,
    }


def serialize_hints(hints: VisionHints) -> Dict[str, Any]:
    """Serialize just the VisionHints — for DB column storage."""
    return _serialize_hints(hints)


def save_enriched(enriched: EnrichedDetectionResult, path: str) -> None:
    """Save EnrichedDetectionResult as JSON file."""
    data = serialize_enriched(enriched)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False),
                          encoding='utf-8')


def load_hints(path: str) -> VisionHints:
    """Load VisionHints from a saved JSON file."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return _deserialize_hints(data.get('vision_hints', {}))


def deserialize_hints(data: Dict[str, Any]) -> VisionHints:
    """Reconstruct VisionHints from a dict (e.g., from DB JSON column)."""
    return _deserialize_hints(data)


# ---------------------------------------------------------------------------
#  DB column helpers — for template_learner / db_schema integration
# ---------------------------------------------------------------------------

# Column definitions for the templates table.
# Each is (column_name, sql_type, json_key_in_vision_hints).
# The learn phase should call add_vision_columns() once, then
# store_vision_hints() per template.

VISION_COLUMNS = [
    ('vision_min_stages', 'INTEGER', 'min_stages'),
    ('vision_max_stages', 'INTEGER', 'max_stages'),
    ('vision_envelope', 'TEXT', 'envelope'),
    ('vision_whitespace_zones', 'TEXT', 'whitespace_zones'),
    ('vision_design_zones', 'TEXT', 'design_zones'),
    ('vision_visual_hierarchy', 'TEXT', 'visual_hierarchy'),
    ('vision_stage_composition', 'TEXT', 'stage_composition'),
    ('vision_stage_visual_weight', 'TEXT', 'stage_visual_weight'),
    ('vision_spacing_intent', 'TEXT', 'spacing_intent'),
    ('vision_alignment_rules', 'TEXT', 'alignment_rules'),
    ('vision_symmetry', 'TEXT', 'symmetry'),
    ('vision_sequential_content', 'TEXT', 'sequential_content'),
    ('vision_color_progression', 'TEXT', 'color_progression'),
    ('vision_reading_path_cues', 'TEXT', 'reading_path_cues'),
    ('vision_decorative_behavior', 'TEXT', 'decorative_behavior'),
    ('vision_overlap_intent', 'TEXT', 'overlap_intent'),
    ('vision_visual_characteristics', 'TEXT', 'visual_characteristics'),
    ('vision_stage_order', 'TEXT', 'stage_order'),
    ('vision_adjusted_confidence', 'REAL', 'adjusted_confidence'),
]


def add_vision_columns(cursor) -> List[str]:
    """Add vision_* columns to the templates table if they don't exist.

    Safe to call multiple times — uses ALTER TABLE IF NOT EXISTS pattern.
    Returns list of columns added.
    """
    added = []
    for col_name, sql_type, _ in VISION_COLUMNS:
        try:
            cursor.execute(
                f'ALTER TABLE templates ADD COLUMN {col_name} {sql_type}')
            added.append(col_name)
        except Exception:
            pass  # Column already exists
    return added


def hints_to_db_row(hints: VisionHints, stage_order: List[int],
                    adjusted_confidence: float) -> Dict[str, Any]:
    """Convert VisionHints to a dict of DB column values.

    Returns {column_name: value} ready for UPDATE/INSERT.
    """
    h = _serialize_hints(hints)
    row = {}
    for col_name, sql_type, json_key in VISION_COLUMNS:
        if json_key == 'stage_order':
            val = stage_order
        elif json_key == 'adjusted_confidence':
            val = adjusted_confidence
        elif json_key in h:
            val = h[json_key]
        else:
            val = None

        # TEXT columns store JSON for complex types
        if sql_type == 'TEXT' and isinstance(val, (dict, list)):
            row[col_name] = json.dumps(val, ensure_ascii=False)
        elif sql_type == 'INTEGER' and isinstance(val, (int, float)):
            row[col_name] = int(val)
        elif sql_type == 'REAL' and isinstance(val, (int, float)):
            row[col_name] = float(val)
        elif sql_type == 'TEXT' and isinstance(val, str):
            row[col_name] = val
        else:
            row[col_name] = json.dumps(val) if val is not None else None

    return row


def db_row_to_hints(row: Dict[str, Any]) -> VisionHints:
    """Reconstruct VisionHints from DB row dict.

    Parses JSON TEXT columns back into Python objects.
    """
    data = {}
    for col_name, sql_type, json_key in VISION_COLUMNS:
        val = row.get(col_name)
        if val is None:
            continue
        if sql_type == 'TEXT' and isinstance(val, str):
            try:
                data[json_key] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                data[json_key] = val
        else:
            data[json_key] = val

    return _deserialize_hints(data)


# ---------------------------------------------------------------------------
#  Internal serialization helpers
# ---------------------------------------------------------------------------

def _serialize_element(el: ElementRecord) -> Dict[str, Any]:
    """Serialize an ElementRecord, stripping lxml references."""
    return {
        'index': el.index,
        'bbox': {'x': el.bbox.x, 'y': el.bbox.y,
                 'cx': el.bbox.cx, 'cy': el.bbox.cy},
        'rotation': el.rotation,
        'flip_h': el.flip_h,
        'flip_v': el.flip_v,
        'tag': el.tag,
        'metadata': {k: v for k, v in el.metadata.items()
                     if isinstance(v, (str, int, float, bool,
                                       dict, list, type(None)))},
    }


def _serialize_companion(comp: CompanionRecord) -> Dict[str, Any]:
    return {
        'element': _serialize_element(comp.element),
        'anchor_stage': comp.anchor_stage,
        'offset_x': comp.offset_x,
        'offset_y': comp.offset_y,
    }


def _serialize_connector(conn: ConnectorRecord) -> Dict[str, Any]:
    return {
        'element': _serialize_element(conn.element),
        'from_stage': conn.from_stage,
        'to_stage': conn.to_stage,
        'from_site': conn.from_site,
        'to_site': conn.to_site,
    }


def _serialize_hints(hints: VisionHints) -> Dict[str, Any]:
    """Convert VisionHints to plain dict."""
    return {
        'min_stages': hints.min_stages,
        'max_stages': hints.max_stages,
        'envelope': hints.envelope,
        'whitespace_zones': hints.whitespace_zones,
        'design_zones': hints.design_zones,
        'visual_hierarchy': hints.visual_hierarchy,
        'stage_composition': hints.stage_composition,
        'stage_visual_weight': hints.stage_visual_weight,
        'spacing_intent': hints.spacing_intent,
        'alignment_rules': hints.alignment_rules,
        'symmetry': hints.symmetry,
        'sequential_content': hints.sequential_content,
        'color_progression': hints.color_progression,
        'reading_path_cues': hints.reading_path_cues,
        'decorative_behavior': hints.decorative_behavior,
        'overlap_intent': hints.overlap_intent,
        'visual_characteristics': hints.visual_characteristics,
    }


def _deserialize_hints(data: Dict[str, Any]) -> VisionHints:
    """Reconstruct VisionHints from plain dict."""
    return VisionHints(
        min_stages=data.get('min_stages', 0),
        max_stages=data.get('max_stages', 0),
        envelope=data.get('envelope', {}),
        whitespace_zones=data.get('whitespace_zones', []),
        design_zones=data.get('design_zones', []),
        visual_hierarchy=data.get('visual_hierarchy', ''),
        stage_composition=data.get('stage_composition', []),
        stage_visual_weight=data.get('stage_visual_weight', {}),
        spacing_intent=data.get('spacing_intent', ''),
        alignment_rules=data.get('alignment_rules', []),
        symmetry=data.get('symmetry', {}),
        sequential_content=data.get('sequential_content', {}),
        color_progression=data.get('color_progression', {}),
        reading_path_cues=data.get('reading_path_cues', []),
        decorative_behavior=data.get('decorative_behavior', []),
        overlap_intent=data.get('overlap_intent', ''),
        visual_characteristics=data.get('visual_characteristics', {}),
    )
