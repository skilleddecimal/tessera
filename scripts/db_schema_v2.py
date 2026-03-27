#!/usr/bin/env python3
"""
Database Schema V2 - Full XML Storage

This schema stores complete shape XML blobs so generation
doesn't require the source PPTX file.
"""

import sqlite3
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict


DB_PATH = Path(__file__).parent.parent / "data" / "templates_v2.db"


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class Template:
    """A learned template."""
    id: str
    name: str
    template_type: str  # funnel, timeline, comparison, etc.

    # Searchability
    tags: List[str]
    use_cases: List[str]
    industry: List[str]
    description: str

    # Layout
    slide_width: int  # EMU
    slide_height: int  # EMU
    stage_count: int
    min_stages: int
    max_stages: int
    orientation: str  # vertical, horizontal

    # Colors
    color_palette: List[str]
    accent_colors: List[str]

    # Typography
    title_font: str
    title_size: int
    body_font: str
    body_size: int

    # Layout Descriptor (learned by layout_descriptor.learn())
    layout_descriptor_json: str = ""
    parent_group_xml: str = ""

    # Semantic Search
    search_description: str = ""
    embedding_blob: bytes = b""
    embedding_model: str = ""
    embedding_dim: int = 0

    # Metadata
    confidence_score: float = 1.0
    created_at: str = ""
    updated_at: str = ""
    template_origin_id: Optional[str] = None  # source template ID for lineage tracking

    # Genome library fields (for prompt-to-slide matching)
    feature_vector: str = ""        # 90-feature JSON from ML classifier
    usage_count: int = 0            # how many times this genome was used for generation
    last_used_at: str = ""          # ISO timestamp of last generation
    theme_blob: bytes = b""         # theme XML blob for scheme color fidelity
    resource_map: str = ""          # JSON: {rId: {reltype, content_type, base64_blob}}

    # Phase 1: Element coverage reporting
    element_coverage: str = ""      # JSON: {total, processed, fixed, dropped, by_type}

    # Phase 9: Color progression
    color_progression_type: str = ""   # "fixed", "darkening", "lightening", "hue_rotation", "palette_cycle", "custom"
    color_progression_params: str = "" # JSON: {ratio, hue_step, colors, etc.}
    color_sequence: str = ""           # JSON: raw per-stage color list

    # Phase 11: Animation preservation
    animations_json: str = ""          # JSON: animation tree serialized


@dataclass
class ShapeElement:
    """A shape element with full XML storage."""
    id: str
    template_id: str

    # Semantic identity (from annotation)
    semantic_name: str  # "Stage 1 Shape"
    semantic_pattern: str  # "Stage {N} Shape"
    element_category: str  # content, visual, structural, decorative
    zone_type: str  # label, value, description, shape, etc.

    # Scaling behavior
    is_repeatable: bool
    stage_index: Optional[int]  # None for "Stage N", 1 for "Stage 1"
    repeat_axis: str  # vertical, horizontal

    # Geometry (absolute EMU)
    x: int
    y: int
    width: int
    height: int
    rotation: float

    # Geometry (relative ratios)
    x_ratio: float
    y_ratio: float
    width_ratio: float
    height_ratio: float

    # Stage progression
    progression_x_delta: float
    progression_y_delta: float
    progression_width_scale: float
    progression_height_scale: float

    # Visual properties
    fill_type: str  # solid, gradient, none
    fill_colors: List[str]
    fill_angle: float
    stroke_color: str
    stroke_width: float
    opacity: float

    # THE ACTUAL SHAPE DATA
    shape_type: str  # freeform, auto_shape, text_box, group
    xml_blob: str  # Complete XML
    path_data: str  # SVG path for freeforms

    # Text properties
    has_text: bool
    placeholder_text: str
    text_anchor: str
    text_valign: str
    font_name: str
    font_size: int
    font_color: str

    # Rich text properties
    text_runs: str  # JSON array of {text, font_name, font_size, font_color, bold, italic, underline}
    paragraph_count: int
    line_spacing: float  # in points (0 = default)
    space_before: float  # paragraph spacing before, in points
    space_after: float   # paragraph spacing after, in points
    text_inset: str  # JSON: {left, top, right, bottom} in EMU
    text_wrap: str  # "wrap", "none", "square"
    auto_fit: str  # "normal", "shrink", "none"
    max_chars: int  # estimated from box size + font size
    content_hint: str  # "title", "subtitle", "heading", "body", "label", "date", "number", "description"

    # Hierarchy
    parent_id: Optional[str]
    z_order: int

    # Element role (Phase 2: unified element registry)
    element_role: Optional[str] = None  # stage_unit, stage_internal, stage_companion, external_companion, fixed, structural_decoration

    # Multi-family support (Phase 4)
    family_index: int = 0  # 0 = primary family, 1+ = additional families

    # Companion family assignment (Phase 13b)
    companion_family_id: Optional[int] = None  # ID of detected companion family
    companion_member_idx: Optional[int] = None  # Index within the companion family

    # Phase 17: Demote names from logic to metadata
    scope: Optional[str] = None  # "slide" | "local" | "global"
    attachment_target_id: Optional[str] = None  # element_id of attached stage unit
    role_confidence: float = 1.0  # confidence of element_role assignment
    stage_confidence: float = 1.0  # confidence of stage_index assignment
    source_name: Optional[str] = None  # original PPTX shape name (preserved)
    normalized_name: Optional[str] = None  # canonical name: family.subtype.role.scope.stage.index.variant

    # Phase 20: Infographic membership scoring
    membership_score: float = 0.0  # 0.0-1.0, composite score of 5 components

    # Phase 22: 7-part normalized name support
    subtype: Optional[str] = None  # layout sub-type (chevron, funnel, petal, etc.)
    variant_index: int = 0  # counter for duplicates within same stage

    # DLM Layer 1: Shape Genome
    size_class_id: Optional[int] = None  # cluster index from _detect_size_classes
    size_class_label: Optional[str] = None  # "body", "accent", "tertiary", etc.
    geometry_identity: Optional[str] = None  # "identical", "flip_variant", "unique_per_instance", "preset:X", "mixed"
    geometry_hash: Optional[str] = None  # SHA256 prefix of normalized path commands
    area_ratio: Optional[float] = None  # area relative to primary size class
    anchor_points_json: Optional[str] = None  # JSON dict of named anchor points

    # Phase 2: Connector topology
    connector_start_ref: Optional[str] = None  # element_id of start shape
    connector_end_ref: Optional[str] = None  # element_id of end shape
    connector_start_site: Optional[int] = None  # connection site index on start shape
    connector_end_site: Optional[int] = None  # connection site index on end shape
    connector_type: Optional[str] = None  # prstGeom preset (straight, bent, curved)

    # Phase 3: Text scaling
    font_to_area_ratio: Optional[float] = None  # source_font_size / sqrt(source_box_area)
    source_font_size: Optional[int] = None  # max font size in half-points
    autofit_type: Optional[str] = None  # "spAutoFit", "normAutofit", "none"

    # Phase 4: graphicFrame support
    graphicframe_type: Optional[str] = None  # "smartart", "chart", "table", "other"
    smartart_node_count: Optional[int] = None  # number of diagram nodes
    smartart_flattened: bool = False  # whether flatten path was used

    created_at: str = ""


@dataclass
class ElementRelationship:
    """Relationship between elements."""
    id: str
    template_id: str
    source_element_id: str
    target_element_id: str
    relationship_type: str  # belongs_to, connects_to, decorates
    metadata: Dict[str, Any]


# =============================================================================
# Database Class
# =============================================================================

class TemplateDB:
    """Database interface for template storage."""

    def __init__(self, db_path: Path = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """Initialize database schema."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Templates table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS templates (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                template_type TEXT NOT NULL,

                -- Searchability
                tags JSON,
                use_cases JSON,
                industry JSON,
                description TEXT,

                -- Layout
                slide_width INTEGER NOT NULL,
                slide_height INTEGER NOT NULL,
                stage_count INTEGER,
                min_stages INTEGER DEFAULT 2,
                max_stages INTEGER DEFAULT 10,
                orientation TEXT,

                -- Colors
                color_palette JSON,
                accent_colors JSON,

                -- Typography
                title_font TEXT,
                title_size INTEGER,
                body_font TEXT,
                body_size INTEGER,

                -- Layout Descriptor (learned by layout_descriptor.learn())
                layout_descriptor_json TEXT,
                parent_group_xml TEXT,

                -- Semantic Search
                search_description TEXT DEFAULT '',
                embedding_blob BLOB,
                embedding_model TEXT DEFAULT '',
                embedding_dim INTEGER DEFAULT 0,

                -- Metadata
                confidence_score REAL DEFAULT 1.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                template_origin_id TEXT DEFAULT NULL,

                -- Genome library (prompt-to-slide matching)
                feature_vector TEXT DEFAULT '',
                usage_count INTEGER DEFAULT 0,
                last_used_at TEXT DEFAULT '',
                theme_blob BLOB,
                resource_map TEXT DEFAULT '',

                -- Phase 1: Element coverage
                element_coverage TEXT DEFAULT '',

                -- Phase 9: Color progression
                color_progression_type TEXT DEFAULT '',
                color_progression_params TEXT DEFAULT '',
                color_sequence TEXT DEFAULT '',

                -- Phase 11: Animations
                animations_json TEXT DEFAULT ''
            )
        """)

        # Migrate existing DBs: add genome columns if missing
        try:
            cursor.execute("SELECT feature_vector FROM templates LIMIT 1")
        except sqlite3.OperationalError:
            for col, typ, default in [
                ("feature_vector", "TEXT", "''"),
                ("usage_count", "INTEGER", "0"),
                ("last_used_at", "TEXT", "''"),
                ("theme_blob", "BLOB", "NULL"),
                ("resource_map", "TEXT", "''"),
            ]:
                try:
                    cursor.execute(
                        f"ALTER TABLE templates ADD COLUMN {col} {typ} DEFAULT {default}")
                except sqlite3.OperationalError:
                    pass

        # Shape elements table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS shape_elements (
                id TEXT PRIMARY KEY,
                template_id TEXT REFERENCES templates(id),

                -- Semantic identity
                semantic_name TEXT NOT NULL,
                semantic_pattern TEXT,
                element_category TEXT NOT NULL,
                zone_type TEXT,

                -- Scaling behavior
                is_repeatable BOOLEAN DEFAULT FALSE,
                stage_index INTEGER,
                repeat_axis TEXT,

                -- Geometry (absolute EMU)
                x INTEGER NOT NULL,
                y INTEGER NOT NULL,
                width INTEGER NOT NULL,
                height INTEGER NOT NULL,
                rotation REAL DEFAULT 0,

                -- Geometry (relative ratios)
                x_ratio REAL,
                y_ratio REAL,
                width_ratio REAL,
                height_ratio REAL,

                -- Stage progression
                progression_x_delta REAL,
                progression_y_delta REAL,
                progression_width_scale REAL,
                progression_height_scale REAL,

                -- Visual properties
                fill_type TEXT,
                fill_colors JSON,
                fill_angle REAL,
                stroke_color TEXT,
                stroke_width REAL,
                opacity REAL DEFAULT 1.0,

                -- THE ACTUAL SHAPE DATA
                shape_type TEXT,
                xml_blob TEXT NOT NULL,
                path_data TEXT,

                -- Text properties
                has_text BOOLEAN DEFAULT FALSE,
                placeholder_text TEXT,
                text_anchor TEXT,
                text_valign TEXT,
                font_name TEXT,
                font_size INTEGER,
                font_color TEXT,

                -- Rich text properties
                text_runs JSON,
                paragraph_count INTEGER DEFAULT 0,
                line_spacing REAL DEFAULT 0,
                space_before REAL DEFAULT 0,
                space_after REAL DEFAULT 0,
                text_inset JSON,
                text_wrap TEXT DEFAULT 'wrap',
                auto_fit TEXT DEFAULT 'normal',
                max_chars INTEGER DEFAULT 0,
                content_hint TEXT DEFAULT '',

                -- Hierarchy
                parent_id TEXT REFERENCES shape_elements(id),
                z_order INTEGER,

                -- Element role (Phase 2)
                element_role TEXT,

                -- Multi-family support (Phase 4)
                family_index INTEGER DEFAULT 0,

                -- Companion family assignment (Phase 13b)
                companion_family_id INTEGER DEFAULT NULL,
                companion_member_idx INTEGER DEFAULT NULL,

                -- Phase 17: Demote names from logic to metadata
                scope TEXT DEFAULT NULL,
                attachment_target_id TEXT DEFAULT NULL,
                role_confidence REAL DEFAULT 1.0,
                stage_confidence REAL DEFAULT 1.0,
                source_name TEXT DEFAULT NULL,
                normalized_name TEXT DEFAULT NULL,
                membership_score REAL DEFAULT 0.0,
                subtype TEXT DEFAULT NULL,
                variant_index INTEGER DEFAULT 0,

                -- DLM Layer 1: Shape Genome
                size_class_id INTEGER DEFAULT NULL,
                size_class_label TEXT DEFAULT NULL,
                geometry_identity TEXT DEFAULT NULL,
                geometry_hash TEXT DEFAULT NULL,
                area_ratio REAL DEFAULT NULL,
                anchor_points_json JSON DEFAULT NULL,

                -- Phase 2: Connector topology
                connector_start_ref TEXT DEFAULT NULL,
                connector_end_ref TEXT DEFAULT NULL,
                connector_start_site INTEGER DEFAULT NULL,
                connector_end_site INTEGER DEFAULT NULL,
                connector_type TEXT DEFAULT NULL,

                -- Phase 3: Text scaling
                font_to_area_ratio REAL DEFAULT NULL,
                source_font_size INTEGER DEFAULT NULL,
                autofit_type TEXT DEFAULT NULL,

                -- Phase 4: graphicFrame support
                graphicframe_type TEXT DEFAULT NULL,
                smartart_node_count INTEGER DEFAULT NULL,
                smartart_flattened BOOLEAN DEFAULT FALSE,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Element relationships
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS element_relationships (
                id TEXT PRIMARY KEY,
                template_id TEXT REFERENCES templates(id),
                source_element_id TEXT REFERENCES shape_elements(id),
                target_element_id TEXT REFERENCES shape_elements(id),
                relationship_type TEXT,
                metadata JSON,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Indexes
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_elements_template
            ON shape_elements(template_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_elements_semantic
            ON shape_elements(semantic_pattern)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_templates_type
            ON templates(template_type)
        """)

        self._alter_table_if_needed(conn)
        conn.commit()
        conn.close()

    def _alter_table_if_needed(self, conn):
        """Add new columns to existing databases."""
        cursor = conn.cursor()
        existing = {row[1] for row in cursor.execute("PRAGMA table_info(shape_elements)").fetchall()}
        new_cols = [
            ("text_runs", "JSON"),
            ("paragraph_count", "INTEGER DEFAULT 0"),
            ("line_spacing", "REAL DEFAULT 0"),
            ("space_before", "REAL DEFAULT 0"),
            ("space_after", "REAL DEFAULT 0"),
            ("text_inset", "JSON"),
            ("text_wrap", "TEXT DEFAULT 'wrap'"),
            ("auto_fit", "TEXT DEFAULT 'normal'"),
            ("max_chars", "INTEGER DEFAULT 0"),
            ("content_hint", "TEXT DEFAULT ''"),
            ("element_role", "TEXT"),
            ("family_index", "INTEGER DEFAULT 0"),
            ("companion_family_id", "INTEGER DEFAULT NULL"),
            ("companion_member_idx", "INTEGER DEFAULT NULL"),
            # Phase 17
            ("scope", "TEXT DEFAULT NULL"),
            ("attachment_target_id", "TEXT DEFAULT NULL"),
            ("role_confidence", "REAL DEFAULT 1.0"),
            ("stage_confidence", "REAL DEFAULT 1.0"),
            ("source_name", "TEXT DEFAULT NULL"),
            ("normalized_name", "TEXT DEFAULT NULL"),
            # Phase 20
            ("membership_score", "REAL DEFAULT 0.0"),
            # Phase 22
            ("subtype", "TEXT DEFAULT NULL"),
            ("variant_index", "INTEGER DEFAULT 0"),
            # DLM Layer 1: Shape Genome
            ("size_class_id", "INTEGER DEFAULT NULL"),
            ("size_class_label", "TEXT DEFAULT NULL"),
            ("geometry_identity", "TEXT DEFAULT NULL"),
            ("geometry_hash", "TEXT DEFAULT NULL"),
            ("area_ratio", "REAL DEFAULT NULL"),
            ("anchor_points_json", "JSON DEFAULT NULL"),
            # Phase 2: Connector topology
            ("connector_start_ref", "TEXT DEFAULT NULL"),
            ("connector_end_ref", "TEXT DEFAULT NULL"),
            ("connector_start_site", "INTEGER DEFAULT NULL"),
            ("connector_end_site", "INTEGER DEFAULT NULL"),
            ("connector_type", "TEXT DEFAULT NULL"),
            # Phase 3: Text scaling
            ("font_to_area_ratio", "REAL DEFAULT NULL"),
            ("source_font_size", "INTEGER DEFAULT NULL"),
            ("autofit_type", "TEXT DEFAULT NULL"),
            # Phase 4: graphicFrame support
            ("graphicframe_type", "TEXT DEFAULT NULL"),
            ("smartart_node_count", "INTEGER DEFAULT NULL"),
            ("smartart_flattened", "BOOLEAN DEFAULT FALSE"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing:
                cursor.execute(f"ALTER TABLE shape_elements ADD COLUMN {col_name} {col_type}")

        # Templates table migrations
        t_existing = {row[1] for row in cursor.execute("PRAGMA table_info(templates)").fetchall()}
        t_new_cols = [
            ("template_origin_id", "TEXT DEFAULT NULL"),
            # Phase 1
            ("element_coverage", "TEXT DEFAULT ''"),
            # Phase 9
            ("color_progression_type", "TEXT DEFAULT ''"),
            ("color_progression_params", "TEXT DEFAULT ''"),
            ("color_sequence", "TEXT DEFAULT ''"),
            # Phase 11
            ("animations_json", "TEXT DEFAULT ''"),
        ]
        for col_name, col_type in t_new_cols:
            if col_name not in t_existing:
                cursor.execute(f"ALTER TABLE templates ADD COLUMN {col_name} {col_type}")

    # -------------------------------------------------------------------------
    # Template Operations
    # -------------------------------------------------------------------------

    def save_template(self, template: Template) -> None:
        """Save a template (replaces existing, including its elements)."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Clear old elements when re-learning a template
        cursor.execute("DELETE FROM shape_elements WHERE template_id = ?",
                       (template.id,))

        now = datetime.now().isoformat()

        cursor.execute("""
            INSERT OR REPLACE INTO templates (
                id, name, template_type,
                tags, use_cases, industry, description,
                slide_width, slide_height, stage_count, min_stages, max_stages, orientation,
                color_palette, accent_colors,
                title_font, title_size, body_font, body_size,
                layout_descriptor_json, parent_group_xml,
                search_description, embedding_blob, embedding_model, embedding_dim,
                confidence_score, created_at, updated_at,
                template_origin_id,
                feature_vector, usage_count, last_used_at, theme_blob, resource_map,
                element_coverage,
                color_progression_type, color_progression_params, color_sequence,
                animations_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            template.id, template.name, template.template_type,
            json.dumps(template.tags), json.dumps(template.use_cases),
            json.dumps(template.industry), template.description,
            template.slide_width, template.slide_height, template.stage_count,
            template.min_stages, template.max_stages, template.orientation,
            json.dumps(template.color_palette), json.dumps(template.accent_colors),
            template.title_font, template.title_size, template.body_font, template.body_size,
            template.layout_descriptor_json, template.parent_group_xml,
            template.search_description,
            template.embedding_blob if template.embedding_blob else None,
            template.embedding_model, template.embedding_dim,
            template.confidence_score, template.created_at or now, now,
            template.template_origin_id,
            template.feature_vector, template.usage_count, template.last_used_at,
            template.theme_blob if template.theme_blob else None,
            template.resource_map,
            template.element_coverage,
            template.color_progression_type, template.color_progression_params,
            template.color_sequence,
            template.animations_json,
        ))

        conn.commit()
        conn.close()

    def get_template(self, template_id: str) -> Optional[Template]:
        """Get a template by ID."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM templates WHERE id = ?", (template_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        return Template(
            id=row['id'],
            name=row['name'],
            template_type=row['template_type'],
            tags=json.loads(row['tags'] or '[]'),
            use_cases=json.loads(row['use_cases'] or '[]'),
            industry=json.loads(row['industry'] or '[]'),
            description=row['description'] or '',
            slide_width=row['slide_width'],
            slide_height=row['slide_height'],
            stage_count=row['stage_count'],
            min_stages=row['min_stages'],
            max_stages=row['max_stages'],
            orientation=row['orientation'] or 'vertical',
            color_palette=json.loads(row['color_palette'] or '[]'),
            accent_colors=json.loads(row['accent_colors'] or '[]'),
            title_font=row['title_font'] or 'Arial',
            title_size=row['title_size'] or 44,
            body_font=row['body_font'] or 'Arial',
            body_size=row['body_size'] or 14,
            layout_descriptor_json=row['layout_descriptor_json'] or '',
            parent_group_xml=row['parent_group_xml'] or '',
            search_description=row['search_description'] or '',
            embedding_blob=row['embedding_blob'] or b'',
            embedding_model=row['embedding_model'] or '',
            embedding_dim=row['embedding_dim'] or 0,
            confidence_score=row['confidence_score'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            template_origin_id=row['template_origin_id'] if 'template_origin_id' in row.keys() else None,
            feature_vector=row['feature_vector'] if 'feature_vector' in row.keys() else '',
            usage_count=row['usage_count'] if 'usage_count' in row.keys() else 0,
            last_used_at=row['last_used_at'] if 'last_used_at' in row.keys() else '',
            theme_blob=row['theme_blob'] if 'theme_blob' in row.keys() else b'',
            resource_map=row['resource_map'] if 'resource_map' in row.keys() else '',
            element_coverage=row['element_coverage'] if 'element_coverage' in row.keys() else '',
            color_progression_type=row['color_progression_type'] if 'color_progression_type' in row.keys() else '',
            color_progression_params=row['color_progression_params'] if 'color_progression_params' in row.keys() else '',
            color_sequence=row['color_sequence'] if 'color_sequence' in row.keys() else '',
            animations_json=row['animations_json'] if 'animations_json' in row.keys() else '',
        )

    def get_template_by_name(self, name: str) -> Optional[Template]:
        """Get a template by name (exact match preferred, then partial)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Prefer exact match first
        cursor.execute("SELECT * FROM templates WHERE name = ? LIMIT 1", (name,))
        row = cursor.fetchone()
        if row:
            conn.close()
            return self.get_template(row['id'])

        cursor.execute(
            "SELECT * FROM templates WHERE name LIKE ? LIMIT 1",
            (f"%{name}%",)
        )
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        return self.get_template(row['id'])

    def update_embedding(self, template_id: str, search_description: str,
                         embedding_blob: bytes, model: str, dim: int) -> None:
        """Update only the embedding fields for a template."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE templates
            SET search_description = ?, embedding_blob = ?,
                embedding_model = ?, embedding_dim = ?,
                updated_at = ?
            WHERE id = ?
        """, (search_description, embedding_blob, model, dim,
              datetime.now().isoformat(), template_id))
        conn.commit()
        conn.close()

    def query_by_family(self, family: str, fine_type: str = ""
                        ) -> List[Template]:
        """Query templates by family/type for genome matching.

        Args:
            family:    Family name (radial, funnel, chevron, etc.)
            fine_type: Optional fine type for tighter match.

        Returns:
            List of matching Templates ordered by confidence_score desc.
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Match template_type against family or fine_type
        cursor.execute("""
            SELECT id FROM templates
            WHERE template_type = ? OR template_type = ?
               OR template_type LIKE ? OR template_type LIKE ?
            ORDER BY confidence_score DESC
        """, (family, fine_type, f"%{family}%", f"%{fine_type}%" if fine_type else f"%{family}%"))

        rows = cursor.fetchall()
        conn.close()
        return [self.get_template(row['id']) for row in rows]

    def record_usage(self, template_id: str) -> None:
        """Increment usage_count and update last_used_at for a template."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE templates
            SET usage_count = usage_count + 1,
                last_used_at = ?,
                updated_at = ?
            WHERE id = ?
        """, (datetime.now().isoformat(), datetime.now().isoformat(), template_id))
        conn.commit()
        conn.close()

    def get_all_embeddings(self) -> List[dict]:
        """Get all templates with their embeddings for search."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, name, template_type, tags, use_cases, industry,
                   description, stage_count, min_stages, max_stages,
                   orientation, search_description,
                   embedding_blob, embedding_model, embedding_dim
            FROM templates
            WHERE embedding_blob IS NOT NULL AND embedding_dim > 0
        """)
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def list_templates(self, template_type: str = None) -> List[Template]:
        """List all templates."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if template_type:
            cursor.execute(
                "SELECT id FROM templates WHERE template_type = ?",
                (template_type,)
            )
        else:
            cursor.execute("SELECT id FROM templates")

        rows = cursor.fetchall()
        conn.close()

        return [self.get_template(row['id']) for row in rows]

    def delete_template(self, template_id: str) -> bool:
        """Delete a template and all its associated data."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM element_relationships WHERE template_id = ?",
                           (template_id,))
            cursor.execute("DELETE FROM shape_elements WHERE template_id = ?",
                           (template_id,))
            cursor.execute("DELETE FROM templates WHERE id = ?", (template_id,))
            deleted = cursor.rowcount > 0
            conn.commit()
            return deleted
        finally:
            conn.close()

    # -------------------------------------------------------------------------
    # Shape Element Operations
    # -------------------------------------------------------------------------

    def save_element(self, element: ShapeElement) -> None:
        """Save a shape element."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        now = datetime.now().isoformat()

        cursor.execute("""
            INSERT OR REPLACE INTO shape_elements (
                id, template_id,
                semantic_name, semantic_pattern, element_category, zone_type,
                is_repeatable, stage_index, repeat_axis,
                x, y, width, height, rotation,
                x_ratio, y_ratio, width_ratio, height_ratio,
                progression_x_delta, progression_y_delta,
                progression_width_scale, progression_height_scale,
                fill_type, fill_colors, fill_angle, stroke_color, stroke_width, opacity,
                shape_type, xml_blob, path_data,
                has_text, placeholder_text, text_anchor, text_valign,
                font_name, font_size, font_color,
                text_runs, paragraph_count, line_spacing,
                space_before, space_after, text_inset,
                text_wrap, auto_fit, max_chars, content_hint,
                parent_id, z_order, element_role, family_index,
                companion_family_id, companion_member_idx,
                scope, attachment_target_id, role_confidence, stage_confidence,
                source_name, normalized_name, membership_score,
                subtype, variant_index,
                size_class_id, size_class_label, geometry_identity,
                geometry_hash, area_ratio, anchor_points_json,
                connector_start_ref, connector_end_ref,
                connector_start_site, connector_end_site, connector_type,
                font_to_area_ratio, source_font_size, autofit_type,
                graphicframe_type, smartart_node_count, smartart_flattened,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            element.id, element.template_id,
            element.semantic_name, element.semantic_pattern,
            element.element_category, element.zone_type,
            element.is_repeatable, element.stage_index, element.repeat_axis,
            element.x, element.y, element.width, element.height, element.rotation,
            element.x_ratio, element.y_ratio, element.width_ratio, element.height_ratio,
            element.progression_x_delta, element.progression_y_delta,
            element.progression_width_scale, element.progression_height_scale,
            element.fill_type, json.dumps(element.fill_colors), element.fill_angle,
            element.stroke_color, element.stroke_width, element.opacity,
            element.shape_type, element.xml_blob, element.path_data,
            element.has_text, element.placeholder_text, element.text_anchor, element.text_valign,
            element.font_name, element.font_size, element.font_color,
            element.text_runs, element.paragraph_count, element.line_spacing,
            element.space_before, element.space_after, element.text_inset,
            element.text_wrap, element.auto_fit, element.max_chars, element.content_hint,
            element.parent_id, element.z_order, element.element_role,
            element.family_index,
            element.companion_family_id, element.companion_member_idx,
            element.scope, element.attachment_target_id,
            element.role_confidence, element.stage_confidence,
            element.source_name, element.normalized_name,
            element.membership_score,
            element.subtype, element.variant_index,
            element.size_class_id, element.size_class_label,
            element.geometry_identity, element.geometry_hash,
            element.area_ratio, element.anchor_points_json,
            element.connector_start_ref, element.connector_end_ref,
            element.connector_start_site, element.connector_end_site,
            element.connector_type,
            element.font_to_area_ratio, element.source_font_size,
            element.autofit_type,
            element.graphicframe_type, element.smartart_node_count,
            element.smartart_flattened,
            element.created_at or now
        ))

        conn.commit()
        conn.close()

    def get_elements(self, template_id: str) -> List[ShapeElement]:
        """Get all elements for a template."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM shape_elements WHERE template_id = ? ORDER BY z_order",
            (template_id,)
        )
        rows = cursor.fetchall()
        conn.close()

        elements = []
        for row in rows:
            elements.append(ShapeElement(
                id=row['id'],
                template_id=row['template_id'],
                semantic_name=row['semantic_name'],
                semantic_pattern=row['semantic_pattern'] or '',
                element_category=row['element_category'],
                zone_type=row['zone_type'] or '',
                is_repeatable=bool(row['is_repeatable']),
                stage_index=row['stage_index'],
                repeat_axis=row['repeat_axis'] or 'vertical',
                x=row['x'],
                y=row['y'],
                width=row['width'],
                height=row['height'],
                rotation=row['rotation'] or 0,
                x_ratio=row['x_ratio'] or 0,
                y_ratio=row['y_ratio'] or 0,
                width_ratio=row['width_ratio'] or 0,
                height_ratio=row['height_ratio'] or 0,
                progression_x_delta=row['progression_x_delta'] or 0,
                progression_y_delta=row['progression_y_delta'] or 0,
                progression_width_scale=row['progression_width_scale'] or 1.0,
                progression_height_scale=row['progression_height_scale'] or 1.0,
                fill_type=row['fill_type'] or '',
                fill_colors=json.loads(row['fill_colors'] or '[]'),
                fill_angle=row['fill_angle'] or 0,
                stroke_color=row['stroke_color'] or '',
                stroke_width=row['stroke_width'] or 0,
                opacity=row['opacity'] or 1.0,
                shape_type=row['shape_type'] or '',
                xml_blob=row['xml_blob'],
                path_data=row['path_data'] or '',
                has_text=bool(row['has_text']),
                placeholder_text=row['placeholder_text'] or '',
                text_anchor=row['text_anchor'] or '',
                text_valign=row['text_valign'] or '',
                font_name=row['font_name'] or '',
                font_size=row['font_size'] or 0,
                font_color=row['font_color'] or '',
                text_runs=row['text_runs'] or '[]',
                paragraph_count=row['paragraph_count'] or 0,
                line_spacing=row['line_spacing'] or 0.0,
                space_before=row['space_before'] or 0.0,
                space_after=row['space_after'] or 0.0,
                text_inset=row['text_inset'] or '{}',
                text_wrap=row['text_wrap'] or 'wrap',
                auto_fit=row['auto_fit'] or 'normal',
                max_chars=row['max_chars'] or 0,
                content_hint=row['content_hint'] or '',
                parent_id=row['parent_id'],
                z_order=row['z_order'] or 0,
                element_role=row['element_role'] if 'element_role' in row.keys() else None,
                family_index=row['family_index'] if 'family_index' in row.keys() else 0,
                companion_family_id=row['companion_family_id'] if 'companion_family_id' in row.keys() else None,
                companion_member_idx=row['companion_member_idx'] if 'companion_member_idx' in row.keys() else None,
                scope=row['scope'] if 'scope' in row.keys() else None,
                attachment_target_id=row['attachment_target_id'] if 'attachment_target_id' in row.keys() else None,
                role_confidence=row['role_confidence'] if 'role_confidence' in row.keys() else 1.0,
                stage_confidence=row['stage_confidence'] if 'stage_confidence' in row.keys() else 1.0,
                source_name=row['source_name'] if 'source_name' in row.keys() else None,
                normalized_name=row['normalized_name'] if 'normalized_name' in row.keys() else None,
                membership_score=row['membership_score'] if 'membership_score' in row.keys() else 0.0,
                subtype=row['subtype'] if 'subtype' in row.keys() else None,
                variant_index=row['variant_index'] if 'variant_index' in row.keys() else 0,
                size_class_id=row['size_class_id'] if 'size_class_id' in row.keys() else None,
                size_class_label=row['size_class_label'] if 'size_class_label' in row.keys() else None,
                geometry_identity=row['geometry_identity'] if 'geometry_identity' in row.keys() else None,
                geometry_hash=row['geometry_hash'] if 'geometry_hash' in row.keys() else None,
                area_ratio=row['area_ratio'] if 'area_ratio' in row.keys() else None,
                anchor_points_json=row['anchor_points_json'] if 'anchor_points_json' in row.keys() else None,
                connector_start_ref=row['connector_start_ref'] if 'connector_start_ref' in row.keys() else None,
                connector_end_ref=row['connector_end_ref'] if 'connector_end_ref' in row.keys() else None,
                connector_start_site=row['connector_start_site'] if 'connector_start_site' in row.keys() else None,
                connector_end_site=row['connector_end_site'] if 'connector_end_site' in row.keys() else None,
                connector_type=row['connector_type'] if 'connector_type' in row.keys() else None,
                font_to_area_ratio=row['font_to_area_ratio'] if 'font_to_area_ratio' in row.keys() else None,
                source_font_size=row['source_font_size'] if 'source_font_size' in row.keys() else None,
                autofit_type=row['autofit_type'] if 'autofit_type' in row.keys() else None,
                graphicframe_type=row['graphicframe_type'] if 'graphicframe_type' in row.keys() else None,
                smartart_node_count=row['smartart_node_count'] if 'smartart_node_count' in row.keys() else None,
                smartart_flattened=bool(row['smartart_flattened']) if 'smartart_flattened' in row.keys() else False,
                created_at=row['created_at']
            ))

        return elements

    def get_repeatable_elements(self, template_id: str) -> List[ShapeElement]:
        """Get only repeatable elements."""
        elements = self.get_elements(template_id)
        return [e for e in elements if e.is_repeatable]

    def get_fixed_elements(self, template_id: str) -> List[ShapeElement]:
        """Get only fixed (non-repeatable) elements."""
        elements = self.get_elements(template_id)
        return [e for e in elements if not e.is_repeatable]

    def update_element_field(self, element_id: str, field: str, value) -> None:
        """Update a single field on a shape element."""
        # Whitelist of allowed fields to prevent SQL injection
        allowed = {
            'companion_family_id', 'companion_member_idx',
            'element_role', 'family_index', 'stage_index',
            'semantic_name', 'semantic_pattern', 'element_category',
            'zone_type', 'is_repeatable',
            'scope', 'attachment_target_id', 'role_confidence',
            'stage_confidence', 'source_name', 'normalized_name',
            'membership_score', 'subtype', 'variant_index',
            'size_class_id', 'size_class_label', 'geometry_identity',
            'geometry_hash', 'area_ratio', 'anchor_points_json',
            'connector_start_ref', 'connector_end_ref',
            'connector_start_site', 'connector_end_site', 'connector_type',
            'font_to_area_ratio', 'source_font_size', 'autofit_type',
            'graphicframe_type', 'smartart_node_count', 'smartart_flattened',
        }
        if field not in allowed:
            raise ValueError(f"Field '{field}' not in allowed update fields")
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            f"UPDATE shape_elements SET {field} = ? WHERE id = ?",
            (value, element_id)
        )
        conn.commit()
        conn.close()

    def update_template_descriptor(self, template_id: str,
                                    layout_descriptor_json: str) -> None:
        """Update only the layout_descriptor_json for a template."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE templates SET layout_descriptor_json = ?, updated_at = ? WHERE id = ?",
            (layout_descriptor_json, datetime.now().isoformat(), template_id)
        )
        conn.commit()
        conn.close()

    # -------------------------------------------------------------------------
    # Relationship Operations
    # -------------------------------------------------------------------------

    def save_relationship(self, rel: ElementRelationship) -> None:
        """Save an element relationship."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO element_relationships (
                id, template_id, source_element_id, target_element_id,
                relationship_type, metadata
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            rel.id, rel.template_id, rel.source_element_id, rel.target_element_id,
            rel.relationship_type, json.dumps(rel.metadata)
        ))

        conn.commit()
        conn.close()

    def save_relationships_batch(self, rels: List[ElementRelationship]) -> None:
        """Save multiple relationships in a single transaction."""
        if not rels:
            return
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        for rel in rels:
            cursor.execute("""
                INSERT OR REPLACE INTO element_relationships (
                    id, template_id, source_element_id, target_element_id,
                    relationship_type, metadata
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                rel.id, rel.template_id, rel.source_element_id,
                rel.target_element_id, rel.relationship_type,
                json.dumps(rel.metadata)
            ))
        conn.commit()
        conn.close()

    def clear_relationships(self, template_id: str) -> None:
        """Delete all relationships for a template."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM element_relationships WHERE template_id = ?",
            (template_id,))
        conn.commit()
        conn.close()

    def get_relationships(self, template_id: str) -> List[ElementRelationship]:
        """Get all relationships for a template."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM element_relationships WHERE template_id = ?",
            (template_id,)
        )
        rows = cursor.fetchall()
        conn.close()

        return [
            ElementRelationship(
                id=row['id'],
                template_id=row['template_id'],
                source_element_id=row['source_element_id'],
                target_element_id=row['target_element_id'],
                relationship_type=row['relationship_type'],
                metadata=json.loads(row['metadata'] or '{}')
            )
            for row in rows
        ]


# =============================================================================
# Module-level access
# =============================================================================

_db_instance = None

def get_db() -> TemplateDB:
    """Get the database instance."""
    global _db_instance
    if _db_instance is None:
        _db_instance = TemplateDB()
    return _db_instance


if __name__ == "__main__":
    # Initialize the database
    db = get_db()
    print(f"Database initialized at: {db.db_path}")
    print("Tables created: templates, shape_elements, element_relationships")
