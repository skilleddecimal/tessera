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
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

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
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing:
                cursor.execute(f"ALTER TABLE shape_elements ADD COLUMN {col_name} {col_type}")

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
                confidence_score, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            template.confidence_score, template.created_at or now, now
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
            updated_at=row['updated_at']
        )

    def get_template_by_name(self, name: str) -> Optional[Template]:
        """Get a template by name (partial match)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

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
                companion_family_id, companion_member_idx, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
