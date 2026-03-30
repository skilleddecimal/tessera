"""Single source of truth — SQLite database for the full pipeline.

Stores detection results, vision enrichment, and the complete element genome.
One DB per project. The learn and generate phases read from here — they never
re-run detection or call vision.

Tables:
    slides          — one row per ingested slide
    elements        — one row per element (full genome: 6 layers)
    stages          — stage membership (which elements form which stage)
    companions      — companion relationships (element → stage anchor)
    connectors      — connector relationships (element → stage pair)
    vision          — vision hints and enrichment (one row per slide)

Follows Rule 7: the DB is a self-sufficient learned model.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .types import (BBox, CompanionRecord, ConnectorRecord, DetectionResult,
                    ElementRecord, EnrichedDetectionResult, VisionHints)


# ---------------------------------------------------------------------------
#  Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
-- Slides table: one row per ingested slide
CREATE TABLE IF NOT EXISTS slides (
    slide_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    pptx_path       TEXT NOT NULL,
    slide_index     INTEGER NOT NULL DEFAULT 0,
    slide_w         INTEGER NOT NULL,
    slide_h         INTEGER NOT NULL,

    -- Detection summary
    stage_count     INTEGER,
    pattern_type    TEXT,
    rules_confidence REAL,
    adjusted_confidence REAL,

    -- Metadata
    element_count   INTEGER,
    companion_count INTEGER,
    connector_count INTEGER,
    fixed_count     INTEGER,
    stage_order     TEXT,           -- JSON list of stage indices in vision-corrected order

    -- Timestamps
    detected_at     TEXT DEFAULT (datetime('now')),
    learned_at      TEXT,
    generated_at    TEXT,

    UNIQUE(pptx_path, slide_index)
);

-- Elements table: full genome per element (6 layers from CLAUDE.md)
CREATE TABLE IF NOT EXISTS elements (
    element_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    slide_id        INTEGER NOT NULL REFERENCES slides(slide_id),
    element_index   INTEGER NOT NULL,       -- position in flat list

    -- Layer 1: Geometry
    bbox_x          INTEGER NOT NULL,
    bbox_y          INTEGER NOT NULL,
    bbox_cx         INTEGER NOT NULL,
    bbox_cy         INTEGER NOT NULL,
    rotation        REAL DEFAULT 0.0,
    flip_h          BOOLEAN DEFAULT 0,
    flip_v          BOOLEAN DEFAULT 0,
    nesting_depth   INTEGER DEFAULT 0,      -- 0 = top-level

    -- Layer 2: Shape Definition
    tag             TEXT NOT NULL,           -- sp, cxnSp, pic, graphicFrame
    preset_geom     TEXT DEFAULT '',         -- prstGeom val (rect, chevron, etc.)
    has_custgeom    BOOLEAN DEFAULT 0,
    path_signature  TEXT DEFAULT '',         -- md5 hash of custGeom path commands
    adj_params      TEXT DEFAULT '{}',       -- JSON: adj guide values
    frame_type      TEXT DEFAULT '',         -- for graphicFrame: table/chart/smartart

    -- Layer 3: Visual Properties
    fill_type       TEXT DEFAULT 'unknown',  -- solid/gradient/pattern/image/none
    fill_color      TEXT DEFAULT '',         -- primary fill color (#RRGGBB)
    fill_details    TEXT DEFAULT '{}',       -- JSON: gradient stops, pattern, etc.
    outline_color   TEXT DEFAULT '',
    outline_width   INTEGER DEFAULT 0,       -- EMU
    effect_shadow   BOOLEAN DEFAULT 0,
    effect_glow     BOOLEAN DEFAULT 0,
    effect_reflection BOOLEAN DEFAULT 0,
    effect_3d       BOOLEAN DEFAULT 0,
    effects_json    TEXT DEFAULT '{}',       -- JSON: full effect details
    opacity         REAL DEFAULT 1.0,

    -- Layer 4: Text
    has_text        BOOLEAN DEFAULT 0,
    text_content    TEXT DEFAULT '',         -- concatenated plain text
    text_runs       TEXT DEFAULT '[]',       -- JSON: [{text, font, size, bold, italic, color}]
    text_body_props TEXT DEFAULT '{}',       -- JSON: anchor, vertical, wrap, autofit, insets
    text_para_props TEXT DEFAULT '[]',       -- JSON: [{align, spacing, indent, bullet}]

    -- Layer 5: Relationships (filled by detection)
    role            TEXT DEFAULT 'unknown',  -- stage/companion/connector/fixed
    stage_index     INTEGER,                -- which stage this belongs to (NULL if fixed)
    anchor_stage    INTEGER,                -- for companions: stage index
    offset_x        REAL,                   -- for companions: normalized offset from anchor
    offset_y        REAL,
    from_stage      INTEGER,                -- for connectors: source stage
    to_stage        INTEGER,                -- for connectors: target stage
    cxn_start_id    INTEGER,                -- for cxnSp: start shape ID
    cxn_end_id      INTEGER,                -- for cxnSp: end shape ID
    cxn_start_site  INTEGER,
    cxn_end_site    INTEGER,
    similarity_group TEXT DEFAULT '',        -- which similarity cluster this belongs to

    -- Layer 6: Slide-Level (reference to slide + element-specific)
    xml_tag_path    TEXT DEFAULT '',         -- full tag path from spTree root
    z_order         INTEGER DEFAULT 0,      -- XML document order
    shape_name      TEXT DEFAULT '',         -- cNvPr name (stored, never used for decisions)
    shape_id        INTEGER,                -- OOXML shape id
    group_chain     TEXT DEFAULT '[]',       -- JSON: list of parent group shape IDs

    -- Raw XML (for clone-and-transform generation)
    xml_blob        TEXT,                    -- serialized XML of this element

    UNIQUE(slide_id, element_index)
);

-- Stages table: maps stages to their member elements
CREATE TABLE IF NOT EXISTS stages (
    slide_id        INTEGER NOT NULL REFERENCES slides(slide_id),
    stage_index     INTEGER NOT NULL,       -- 0-based stage position
    element_index   INTEGER NOT NULL,       -- references elements.element_index
    is_primary      BOOLEAN DEFAULT 1,      -- primary shape vs. promoted companion

    PRIMARY KEY (slide_id, stage_index, element_index)
);

-- Vision table: all vision hints for a slide (one row per slide)
CREATE TABLE IF NOT EXISTS vision (
    slide_id                    INTEGER PRIMARY KEY REFERENCES slides(slide_id),

    -- Raw response
    vision_raw                  TEXT,           -- full Gemini JSON response

    -- Capacity
    min_stages                  INTEGER,
    max_stages                  INTEGER,

    -- Layout structure
    envelope                    TEXT,           -- JSON: {left_pct, top_pct, width_pct, height_pct}
    whitespace_zones            TEXT,           -- JSON: [{position, purpose}]
    design_zones                TEXT,           -- JSON: [{zone, content_type, bounds_pct}]

    -- Stage design
    visual_hierarchy            TEXT,           -- equal/tapering/growing/emphasized_first/last
    stage_composition           TEXT,           -- JSON: [{stage_n, components}]
    stage_visual_weight         TEXT,           -- JSON: {distribution, emphasis_position}

    -- Spacing & alignment
    spacing_intent              TEXT,           -- tight/balanced/generous
    alignment_rules             TEXT,           -- JSON: [{elements, axis, type}]
    symmetry                    TEXT,           -- JSON: {type, axis}

    -- Content & color
    sequential_content          TEXT,           -- JSON: {type, start_value, pattern}
    color_progression           TEXT,           -- JSON: {type, description}
    reading_path_cues           TEXT,           -- JSON: [{cue_type, description}]

    -- Element behavior
    decorative_behavior         TEXT,           -- JSON: [{description, behavior}]
    overlap_intent              TEXT,           -- none/slight_cascade/layered/nested

    -- Visual characteristics
    visual_characteristics      TEXT,           -- JSON: {has_3d, has_gradients, ...}

    -- Validation
    detection_quality_score     INTEGER,
    pattern_confidence          INTEGER,
    missed_elements             TEXT,           -- JSON list
    misclassified_elements      TEXT,           -- JSON list
    agreements                  TEXT,           -- JSON list of strings
    disagreements               TEXT            -- JSON list of strings
);

-- Learned patterns table: fitted spatial functions (filled by learn phase)
CREATE TABLE IF NOT EXISTS patterns (
    slide_id        INTEGER NOT NULL REFERENCES slides(slide_id),
    axis            TEXT NOT NULL,           -- x/y/cx/cy/rotation
    fit_type        TEXT NOT NULL,           -- linear/geometric/piecewise/identity
    coefficients    TEXT NOT NULL,           -- JSON: fit parameters
    r_squared       REAL,
    source_values   TEXT,                    -- JSON: raw values for piecewise fallback

    PRIMARY KEY (slide_id, axis)
);

-- Property progressions: per-property learned functions (Rule 5)
CREATE TABLE IF NOT EXISTS progressions (
    progression_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    slide_id        INTEGER NOT NULL REFERENCES slides(slide_id),
    property_name   TEXT NOT NULL,           -- e.g., fill_color, font_size, opacity
    scope           TEXT NOT NULL,           -- stage/companion/all
    kind            TEXT NOT NULL,           -- constant/monotonic/repeating/irregular
    value_json      TEXT NOT NULL,           -- JSON: {value} or {function} or {cycle} or {points}

    UNIQUE(slide_id, property_name, scope)
);

CREATE INDEX IF NOT EXISTS idx_elements_slide ON elements(slide_id);
CREATE INDEX IF NOT EXISTS idx_elements_role ON elements(slide_id, role);
CREATE INDEX IF NOT EXISTS idx_stages_slide ON stages(slide_id);
"""


# ---------------------------------------------------------------------------
#  Database connection
# ---------------------------------------------------------------------------

_DEFAULT_DB = 'infographai.db'


def get_db(path: str = _DEFAULT_DB) -> sqlite3.Connection:
    """Open or create the database and ensure schema exists."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.executescript(_SCHEMA)
    return conn


# ---------------------------------------------------------------------------
#  Store detection results
# ---------------------------------------------------------------------------

def store_detection(
    conn: sqlite3.Connection,
    pptx_path: str,
    slide_index: int,
    slide_w: int,
    slide_h: int,
    enriched: EnrichedDetectionResult,
) -> int:
    """Store a complete detection result (rules + vision) in the DB.

    Returns the slide_id.
    """
    det = enriched.detection
    cur = conn.cursor()

    # Upsert slide row
    cur.execute("""
        INSERT INTO slides (pptx_path, slide_index, slide_w, slide_h,
                            stage_count, pattern_type, rules_confidence,
                            adjusted_confidence, element_count,
                            companion_count, connector_count, fixed_count,
                            stage_order)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(pptx_path, slide_index) DO UPDATE SET
            slide_w=excluded.slide_w, slide_h=excluded.slide_h,
            stage_count=excluded.stage_count, pattern_type=excluded.pattern_type,
            rules_confidence=excluded.rules_confidence,
            adjusted_confidence=excluded.adjusted_confidence,
            element_count=excluded.element_count,
            companion_count=excluded.companion_count,
            connector_count=excluded.connector_count,
            fixed_count=excluded.fixed_count,
            stage_order=excluded.stage_order,
            detected_at=datetime('now')
    """, (
        pptx_path, slide_index, slide_w, slide_h,
        len(det.stages), det.pattern_type, det.confidence,
        enriched.adjusted_confidence, len(det.all_elements),
        len(det.companions), len(det.connectors), len(det.fixed),
        json.dumps(enriched.stage_order),
    ))
    slide_id = cur.execute(
        'SELECT slide_id FROM slides WHERE pptx_path=? AND slide_index=?',
        (pptx_path, slide_index)
    ).fetchone()[0]

    # Clear previous element/stage data for this slide
    cur.execute('DELETE FROM elements WHERE slide_id=?', (slide_id,))
    cur.execute('DELETE FROM stages WHERE slide_id=?', (slide_id,))

    # Build role lookup: element index → (role, stage_idx, companion/connector info)
    role_map = _build_role_map(det)

    # Store all elements (full genome)
    for el in det.all_elements:
        info = role_map.get(el.index, {})
        _store_element(cur, slide_id, el, info)

    # Store stage membership
    for stage_idx, stage_els in enumerate(det.stages):
        for el in stage_els:
            cur.execute("""
                INSERT OR REPLACE INTO stages (slide_id, stage_index, element_index, is_primary)
                VALUES (?, ?, ?, 1)
            """, (slide_id, stage_idx, el.index))

    # Store vision data
    _store_vision(cur, slide_id, enriched)

    conn.commit()
    return slide_id


def _build_role_map(det: DetectionResult) -> Dict[int, Dict[str, Any]]:
    """Build element index → role info map from detection result."""
    rm: Dict[int, Dict[str, Any]] = {}

    for stage_idx, stage_els in enumerate(det.stages):
        for el in stage_els:
            rm[el.index] = {'role': 'stage', 'stage_index': stage_idx}

    for comp in det.companions:
        rm[comp.element.index] = {
            'role': 'companion',
            'anchor_stage': comp.anchor_stage,
            'offset_x': comp.offset_x,
            'offset_y': comp.offset_y,
        }

    for conn in det.connectors:
        rm[conn.element.index] = {
            'role': 'connector',
            'from_stage': conn.from_stage,
            'to_stage': conn.to_stage,
            'cxn_start_id': conn.element.metadata.get('cxn_start_id'),
            'cxn_end_id': conn.element.metadata.get('cxn_end_id'),
            'cxn_start_site': conn.element.metadata.get('cxn_start_site'),
            'cxn_end_site': conn.element.metadata.get('cxn_end_site'),
        }

    for el in det.fixed:
        if el.index not in rm:
            rm[el.index] = {'role': 'fixed'}

    return rm


def _store_element(
    cur: sqlite3.Cursor,
    slide_id: int,
    el: ElementRecord,
    role_info: Dict[str, Any],
) -> None:
    """Store one element with full genome data."""
    from lxml import etree

    # Serialize XML blob for clone-and-transform
    xml_blob = None
    if el.xml_element is not None:
        try:
            xml_blob = etree.tostring(el.xml_element, encoding='unicode')
        except Exception:
            pass

    meta = el.metadata

    cur.execute("""
        INSERT INTO elements (
            slide_id, element_index,
            bbox_x, bbox_y, bbox_cx, bbox_cy,
            rotation, flip_h, flip_v,
            nesting_depth, tag, preset_geom,
            has_custgeom, path_signature,
            frame_type, fill_type,
            has_text, text_content,
            role, stage_index, anchor_stage,
            offset_x, offset_y,
            from_stage, to_stage,
            cxn_start_id, cxn_end_id,
            cxn_start_site, cxn_end_site,
            z_order, shape_name, shape_id,
            group_chain, xml_blob
        ) VALUES (
            ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?,
            ?, ?, ?,
            ?, ?,
            ?, ?,
            ?, ?,
            ?, ?, ?,
            ?, ?,
            ?, ?,
            ?, ?,
            ?, ?,
            ?, ?, ?,
            ?, ?
        )
    """, (
        slide_id, el.index,
        el.bbox.x, el.bbox.y, el.bbox.cx, el.bbox.cy,
        el.rotation, el.flip_h, el.flip_v,
        len(el.group_chain), el.tag, meta.get('preset_geom', ''),
        meta.get('has_custgeom', False), meta.get('path_signature', ''),
        meta.get('frame_type', ''), meta.get('fill_type', 'unknown'),
        meta.get('has_text', False), meta.get('text_content', ''),
        role_info.get('role', 'unknown'),
        role_info.get('stage_index'),
        role_info.get('anchor_stage'),
        role_info.get('offset_x'),
        role_info.get('offset_y'),
        role_info.get('from_stage'),
        role_info.get('to_stage'),
        role_info.get('cxn_start_id', meta.get('cxn_start_id')),
        role_info.get('cxn_end_id', meta.get('cxn_end_id')),
        role_info.get('cxn_start_site', meta.get('cxn_start_site')),
        role_info.get('cxn_end_site', meta.get('cxn_end_site')),
        el.index,  # z_order = document order
        meta.get('name', ''),
        meta.get('shape_id'),
        json.dumps([]),  # group_chain IDs — TODO: extract shape IDs from chain
        xml_blob,
    ))


def _store_vision(
    cur: sqlite3.Cursor,
    slide_id: int,
    enriched: EnrichedDetectionResult,
) -> None:
    """Store vision hints and validation data."""
    v = enriched.vision_raw
    h = enriched.vision_hints

    cur.execute('DELETE FROM vision WHERE slide_id=?', (slide_id,))
    cur.execute("""
        INSERT INTO vision (
            slide_id, vision_raw,
            min_stages, max_stages,
            envelope, whitespace_zones, design_zones,
            visual_hierarchy, stage_composition, stage_visual_weight,
            spacing_intent, alignment_rules, symmetry,
            sequential_content, color_progression, reading_path_cues,
            decorative_behavior, overlap_intent, visual_characteristics,
            detection_quality_score, pattern_confidence,
            missed_elements, misclassified_elements,
            agreements, disagreements
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        slide_id,
        json.dumps(v, ensure_ascii=False) if v else None,
        h.min_stages, h.max_stages,
        json.dumps(h.envelope) if h.envelope else None,
        json.dumps(h.whitespace_zones) if h.whitespace_zones else None,
        json.dumps(h.design_zones) if h.design_zones else None,
        h.visual_hierarchy or None,
        json.dumps(h.stage_composition) if h.stage_composition else None,
        json.dumps(h.stage_visual_weight) if h.stage_visual_weight else None,
        h.spacing_intent or None,
        json.dumps(h.alignment_rules) if h.alignment_rules else None,
        json.dumps(h.symmetry) if h.symmetry else None,
        json.dumps(h.sequential_content) if h.sequential_content else None,
        json.dumps(h.color_progression) if h.color_progression else None,
        json.dumps(h.reading_path_cues) if h.reading_path_cues else None,
        json.dumps(h.decorative_behavior) if h.decorative_behavior else None,
        h.overlap_intent or None,
        json.dumps(h.visual_characteristics) if h.visual_characteristics else None,
        v.get('detection_quality_score') if v else None,
        v.get('pattern_confidence') if v else None,
        json.dumps(v.get('missed_elements', [])) if v else None,
        json.dumps(v.get('misclassified_elements', [])) if v else None,
        json.dumps(enriched.agreements),
        json.dumps(enriched.disagreements),
    ))


# ---------------------------------------------------------------------------
#  Read back
# ---------------------------------------------------------------------------

def load_slide_summary(conn: sqlite3.Connection, slide_id: int) -> Optional[Dict]:
    """Load slide summary from DB."""
    row = conn.execute(
        'SELECT * FROM slides WHERE slide_id=?', (slide_id,)
    ).fetchone()
    return dict(row) if row else None


def load_elements(conn: sqlite3.Connection, slide_id: int,
                  role: Optional[str] = None) -> List[Dict]:
    """Load elements for a slide, optionally filtered by role."""
    if role:
        rows = conn.execute(
            'SELECT * FROM elements WHERE slide_id=? AND role=? ORDER BY z_order',
            (slide_id, role)
        ).fetchall()
    else:
        rows = conn.execute(
            'SELECT * FROM elements WHERE slide_id=? ORDER BY z_order',
            (slide_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def load_stages(conn: sqlite3.Connection, slide_id: int) -> List[List[Dict]]:
    """Load stage membership as list of element lists."""
    rows = conn.execute(
        'SELECT s.stage_index, e.* FROM stages s '
        'JOIN elements e ON s.slide_id=e.slide_id AND s.element_index=e.element_index '
        'WHERE s.slide_id=? ORDER BY s.stage_index, e.z_order',
        (slide_id,)
    ).fetchall()

    stages: Dict[int, List[Dict]] = {}
    for r in rows:
        d = dict(r)
        si = d['stage_index']
        stages.setdefault(si, []).append(d)
    return [stages.get(i, []) for i in range(max(stages.keys()) + 1)] if stages else []


def load_vision_hints(conn: sqlite3.Connection, slide_id: int) -> Optional[VisionHints]:
    """Load VisionHints from the vision table."""
    row = conn.execute(
        'SELECT * FROM vision WHERE slide_id=?', (slide_id,)
    ).fetchone()
    if not row:
        return None
    d = dict(row)

    def _j(key):
        val = d.get(key)
        if val and isinstance(val, str):
            try:
                return json.loads(val)
            except (json.JSONDecodeError, TypeError):
                return val
        return val or {}

    return VisionHints(
        min_stages=d.get('min_stages', 0) or 0,
        max_stages=d.get('max_stages', 0) or 0,
        envelope=_j('envelope'),
        whitespace_zones=_j('whitespace_zones') or [],
        design_zones=_j('design_zones') or [],
        visual_hierarchy=d.get('visual_hierarchy', '') or '',
        stage_composition=_j('stage_composition') or [],
        stage_visual_weight=_j('stage_visual_weight') or {},
        spacing_intent=d.get('spacing_intent', '') or '',
        alignment_rules=_j('alignment_rules') or [],
        symmetry=_j('symmetry') or {},
        sequential_content=_j('sequential_content') or {},
        color_progression=_j('color_progression') or {},
        reading_path_cues=_j('reading_path_cues') or [],
        decorative_behavior=_j('decorative_behavior') or [],
        overlap_intent=d.get('overlap_intent', '') or '',
        visual_characteristics=_j('visual_characteristics') or {},
    )


def load_xml_blob(conn: sqlite3.Connection, slide_id: int,
                  element_index: int) -> Optional[str]:
    """Load raw XML for a specific element (for clone-and-transform)."""
    row = conn.execute(
        'SELECT xml_blob FROM elements WHERE slide_id=? AND element_index=?',
        (slide_id, element_index)
    ).fetchone()
    return row['xml_blob'] if row else None


def db_summary(conn: sqlite3.Connection) -> str:
    """Generate a text summary of the database contents."""
    slides = conn.execute('SELECT COUNT(*) FROM slides').fetchone()[0]
    elements = conn.execute('SELECT COUNT(*) FROM elements').fetchone()[0]
    with_vision = conn.execute(
        'SELECT COUNT(*) FROM vision WHERE vision_raw IS NOT NULL'
    ).fetchone()[0]

    lines = [
        f'Database: {slides} slides, {elements} elements, {with_vision} with vision',
    ]

    for row in conn.execute(
        'SELECT slide_id, pptx_path, stage_count, pattern_type, '
        'rules_confidence, adjusted_confidence FROM slides ORDER BY slide_id'
    ).fetchall():
        r = dict(row)
        name = Path(r['pptx_path']).stem
        lines.append(
            f'  [{r["slide_id"]}] {name}: {r["stage_count"]} stages, '
            f'{r["pattern_type"]}, '
            f'conf={r["rules_confidence"]:.1%}->{r["adjusted_confidence"]:.1%}')

    return '\n'.join(lines)
