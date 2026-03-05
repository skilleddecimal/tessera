"""
Database interface for Shape Recognition & Auto-Learning System.

Provides functions for:
- Shape CRUD operations
- Template management
- Template style operations
- Learning history tracking
- Shape matching/similarity queries

Usage:
    from db_interface import ShapeDB

    db = ShapeDB()
    db.insert_shape(shape_data)
    matches = db.find_similar_shapes(fingerprint)
"""

import sqlite3
import json
import hashlib
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime

# Database path
DB_PATH = Path(__file__).parent.parent / "data" / "shapes.db"


@dataclass
class ShapeFingerprint:
    """Shape fingerprint for matching."""
    aspect_ratio: float
    point_count: Optional[int] = None
    has_gradient: bool = False
    has_text: bool = False
    child_count: int = 0
    category: str = "geometric"

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, json_str: str) -> 'ShapeFingerprint':
        data = json.loads(json_str)
        return cls(**data)


@dataclass
class ShapeRecord:
    """Complete shape record from database."""
    id: str
    name: str
    type: str  # 'builtin' | 'composite' | 'freeform'
    fingerprint: Optional[ShapeFingerprint] = None
    svg_path: Optional[str] = None
    points: Optional[List[List[float]]] = None
    builder_config: Optional[Dict[str, Any]] = None
    category: str = "geometric"
    created_at: Optional[str] = None


@dataclass
class TemplateRecord:
    """Template record from database."""
    id: str
    name: str
    description: Optional[str] = None
    file_path: Optional[str] = None
    category: str = "diagram"
    is_builtin: bool = False
    styles: Optional[List['TemplateStyleRecord']] = None


@dataclass
class TemplateStyleRecord:
    """Template style record from database (legacy - for backward compatibility)."""
    id: str
    template_id: str
    style_name: str
    function_name: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    source_pptx: Optional[str] = None
    source_slide: Optional[int] = None
    confidence_score: float = 0.0


@dataclass
class UnifiedStyleRecord:
    """Unified template style record from the new schema."""
    id: str
    template_type: str
    style_name: str
    config: Dict[str, Any]
    design_language: Optional[Dict[str, Any]] = None
    source_pptx: Optional[str] = None
    source_slide: Optional[int] = None
    confidence_score: float = 0.0
    stage_count: Optional[int] = None
    orientation: Optional[str] = None
    is_builtin: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


@dataclass
class MatchResult:
    """Result of shape matching."""
    shape: ShapeRecord
    similarity: float
    match_details: Dict[str, float]


class ShapeDB:
    """Database interface for shape registry."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self._ensure_db_exists()

    def _ensure_db_exists(self) -> None:
        """Ensure database exists, create if not."""
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"Database not found at {self.db_path}. "
                "Run init_db.py first."
            )

    def _get_conn(self) -> sqlite3.Connection:
        """Get a database connection."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    # ========== Shape Operations ==========

    def insert_shape(
        self,
        shape_id: str,
        name: str,
        shape_type: str,
        fingerprint: Optional[ShapeFingerprint] = None,
        svg_path: Optional[str] = None,
        points: Optional[List[List[float]]] = None,
        builder_config: Optional[Dict[str, Any]] = None,
        category: str = "custom"
    ) -> bool:
        """Insert a new shape into the database."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO shapes (
                    id, name, type, fingerprint_json, svg_path, points_json,
                    builder_config_json, aspect_ratio, point_count, has_gradient,
                    has_text, child_count, category, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                shape_id,
                name,
                shape_type,
                fingerprint.to_json() if fingerprint else None,
                svg_path,
                json.dumps(points) if points else None,
                json.dumps(builder_config) if builder_config else None,
                fingerprint.aspect_ratio if fingerprint else None,
                fingerprint.point_count if fingerprint else None,
                fingerprint.has_gradient if fingerprint else False,
                fingerprint.has_text if fingerprint else False,
                fingerprint.child_count if fingerprint else 0,
                category,
                datetime.now().isoformat()
            ))
            conn.commit()
            return True
        finally:
            conn.close()

    def get_shape(self, shape_id: str) -> Optional[ShapeRecord]:
        """Get a shape by ID."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shapes WHERE id = ?", (shape_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_shape(row)
            return None
        finally:
            conn.close()

    def get_all_shapes(self, shape_type: Optional[str] = None) -> List[ShapeRecord]:
        """Get all shapes, optionally filtered by type."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            if shape_type:
                cursor.execute("SELECT * FROM shapes WHERE type = ?", (shape_type,))
            else:
                cursor.execute("SELECT * FROM shapes")
            return [self._row_to_shape(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def find_similar_shapes(
        self,
        fingerprint: ShapeFingerprint,
        threshold: float = 0.6,
        limit: int = 5
    ) -> List[MatchResult]:
        """Find shapes similar to the given fingerprint."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shapes WHERE category = ?", (fingerprint.category,))
            shapes = [self._row_to_shape(row) for row in cursor.fetchall()]

            results = []
            for shape in shapes:
                if shape.fingerprint:
                    similarity, details = self._calculate_similarity(fingerprint, shape.fingerprint)
                    if similarity >= threshold:
                        results.append(MatchResult(
                            shape=shape,
                            similarity=similarity,
                            match_details=details
                        ))

            # Sort by similarity descending
            results.sort(key=lambda r: r.similarity, reverse=True)
            return results[:limit]
        finally:
            conn.close()

    def _calculate_similarity(
        self,
        a: ShapeFingerprint,
        b: ShapeFingerprint
    ) -> Tuple[float, Dict[str, float]]:
        """Calculate similarity between two fingerprints."""
        details = {}

        # Aspect ratio (weight: 0.30)
        aspect_diff = abs(a.aspect_ratio - b.aspect_ratio)
        aspect_score = max(0, 1 - aspect_diff)
        details['aspect_ratio'] = aspect_score * 0.30

        # Point count match (weight: 0.25)
        if a.point_count is not None and b.point_count is not None:
            if a.point_count == b.point_count:
                details['point_count'] = 0.25
            else:
                diff = abs(a.point_count - b.point_count) / max(a.point_count, b.point_count)
                details['point_count'] = max(0, 1 - diff) * 0.25
        else:
            details['point_count'] = 0.125  # Partial credit if one is unknown

        # Category match (weight: 0.25)
        details['category'] = 0.25 if a.category == b.category else 0

        # Structure match - child count (weight: 0.10)
        if a.child_count == b.child_count:
            details['child_count'] = 0.10
        else:
            diff = abs(a.child_count - b.child_count) / max(a.child_count, b.child_count, 1)
            details['child_count'] = max(0, 1 - diff) * 0.10

        # Feature matches (weight: 0.10)
        feature_score = 0
        if a.has_gradient == b.has_gradient:
            feature_score += 0.5
        if a.has_text == b.has_text:
            feature_score += 0.5
        details['features'] = feature_score * 0.10

        total = sum(details.values())
        return total, details

    def _row_to_shape(self, row: sqlite3.Row) -> ShapeRecord:
        """Convert database row to ShapeRecord."""
        fingerprint = None
        if row['fingerprint_json']:
            fingerprint = ShapeFingerprint.from_json(row['fingerprint_json'])

        points = None
        if row['points_json']:
            points = json.loads(row['points_json'])

        builder_config = None
        if row['builder_config_json']:
            builder_config = json.loads(row['builder_config_json'])

        return ShapeRecord(
            id=row['id'],
            name=row['name'],
            type=row['type'],
            fingerprint=fingerprint,
            svg_path=row['svg_path'],
            points=points,
            builder_config=builder_config,
            category=row['category'],
            created_at=row['created_at']
        )

    # ========== Template Operations ==========

    def insert_template(
        self,
        template_id: str,
        name: str,
        description: Optional[str] = None,
        file_path: Optional[str] = None,
        category: str = "diagram",
        is_builtin: bool = False
    ) -> bool:
        """Insert a new template."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO templates (
                    id, name, description, file_path, category, is_builtin, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                template_id, name, description, file_path, category, is_builtin,
                datetime.now().isoformat()
            ))
            conn.commit()
            return True
        finally:
            conn.close()

    def get_template(self, name: str) -> Optional[TemplateRecord]:
        """Get a template by name."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM templates WHERE name = ?", (name,))
            row = cursor.fetchone()
            if row:
                return self._row_to_template(row)
            return None
        finally:
            conn.close()

    def get_all_templates(self) -> List[TemplateRecord]:
        """Get all templates with their styles."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM templates ORDER BY name")
            templates = []
            for row in cursor.fetchall():
                template = self._row_to_template(row)
                # Load styles for this template
                cursor.execute("""
                    SELECT * FROM template_styles WHERE template_id = ?
                """, (template.id,))
                template.styles = [
                    self._row_to_style(style_row)
                    for style_row in cursor.fetchall()
                ]
                templates.append(template)
            return templates
        finally:
            conn.close()

    def _row_to_template(self, row: sqlite3.Row) -> TemplateRecord:
        """Convert database row to TemplateRecord."""
        return TemplateRecord(
            id=row['id'],
            name=row['name'],
            description=row['description'],
            file_path=row['file_path'],
            category=row['category'],
            is_builtin=bool(row['is_builtin'])
        )

    # ========== Template Style Operations ==========

    def insert_template_style(
        self,
        style_id: str,
        template_id: str,
        style_name: str,
        function_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        source_pptx: Optional[str] = None,
        source_slide: Optional[int] = None,
        confidence_score: float = 0.0
    ) -> bool:
        """Insert a new template style."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO template_styles (
                    id, template_id, style_name, function_name, config_json,
                    source_pptx, source_slide, confidence_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                style_id, template_id, style_name, function_name,
                json.dumps(config) if config else None,
                source_pptx, source_slide, confidence_score
            ))
            conn.commit()
            return True
        finally:
            conn.close()

    def get_template_styles(self, template_type: str) -> List[TemplateStyleRecord]:
        """Get all styles for a template type (e.g., 'funnel', 'timeline')."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM template_styles WHERE template_type = ?
            """, (template_type,))
            return [self._row_to_style(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def _row_to_style(self, row: sqlite3.Row) -> TemplateStyleRecord:
        """Convert database row to TemplateStyleRecord (legacy)."""
        config = None
        if row['config_json']:
            config = json.loads(row['config_json'])

        # Handle both old and new schema - use template_type as the identifier
        row_keys = row.keys() if hasattr(row, 'keys') else []
        template_id = ''
        if 'template_id' in row_keys:
            template_id = row['template_id'] or ''
        elif 'template_type' in row_keys:
            template_id = row['template_type'] or ''
        function_name = row['function_name'] if 'function_name' in row_keys else None

        return TemplateStyleRecord(
            id=row['id'],
            template_id=template_id,
            style_name=row['style_name'],
            function_name=function_name,
            config=config,
            source_pptx=row['source_pptx'],
            source_slide=row['source_slide'],
            confidence_score=row['confidence_score'] or 0.0
        )

    # ========== UNIFIED Style Operations (New Schema) ==========

    def save_style(
        self,
        style_id: str,
        template_type: str,
        style_name: str,
        config: Dict[str, Any],
        design_language: Optional[Dict[str, Any]] = None,
        source_pptx: Optional[str] = None,
        source_slide: Optional[int] = None,
        confidence_score: float = 0.0,
        stage_count: Optional[int] = None,
        orientation: Optional[str] = None,
        is_builtin: bool = False
    ) -> bool:
        """
        Save a style to the unified template_styles table.

        Args:
            style_id: Unique ID for the style
            template_type: Type of template (funnel, pyramid, etc.)
            style_name: Human-readable name
            config: Full configuration JSON (LearnedTemplate dict)
            design_language: Optional design language analysis
            source_pptx: Source PPTX file path
            source_slide: Source slide index
            confidence_score: Confidence from learning (0-1)
            stage_count: Number of stages
            orientation: vertical/horizontal
            is_builtin: Whether this is a built-in style

        Returns:
            True if successful
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO template_styles (
                    id, template_type, style_name, config_json, design_language_json,
                    source_pptx, source_slide, confidence_score,
                    stage_count, orientation, is_builtin, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                style_id,
                template_type,
                style_name,
                json.dumps(config),
                json.dumps(design_language) if design_language else None,
                source_pptx,
                source_slide,
                confidence_score,
                stage_count,
                orientation,
                1 if is_builtin else 0,
                datetime.now().isoformat()
            ))
            conn.commit()
            print(f"[ShapeDB] Saved style: {style_name} ({template_type})")
            return True
        except Exception as e:
            print(f"[ShapeDB] Failed to save style: {e}")
            return False
        finally:
            conn.close()

    def get_style(self, style_id: str) -> Optional[UnifiedStyleRecord]:
        """Get a style by ID."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM template_styles WHERE id = ?", (style_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_unified_style(row)
            return None
        finally:
            conn.close()

    def get_styles_by_type(
        self,
        template_type: str,
        include_builtin: bool = True,
        limit: int = 100
    ) -> List[UnifiedStyleRecord]:
        """
        Get all styles for a template type, sorted by confidence.

        Args:
            template_type: Type to filter by (funnel, pyramid, etc.)
            include_builtin: Whether to include built-in styles
            limit: Maximum number of styles to return

        Returns:
            List of UnifiedStyleRecord sorted by confidence descending
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            if include_builtin:
                cursor.execute("""
                    SELECT * FROM template_styles
                    WHERE template_type = ?
                    ORDER BY confidence_score DESC
                    LIMIT ?
                """, (template_type, limit))
            else:
                cursor.execute("""
                    SELECT * FROM template_styles
                    WHERE template_type = ? AND is_builtin = 0
                    ORDER BY confidence_score DESC
                    LIMIT ?
                """, (template_type, limit))

            return [self._row_to_unified_style(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_all_styles(
        self,
        include_builtin: bool = True,
        limit: int = 1000
    ) -> List[UnifiedStyleRecord]:
        """Get all styles across all template types."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            if include_builtin:
                cursor.execute("""
                    SELECT * FROM template_styles
                    ORDER BY template_type, confidence_score DESC
                    LIMIT ?
                """, (limit,))
            else:
                cursor.execute("""
                    SELECT * FROM template_styles
                    WHERE is_builtin = 0
                    ORDER BY template_type, confidence_score DESC
                    LIMIT ?
                """, (limit,))

            return [self._row_to_unified_style(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def delete_style(self, style_id: str) -> bool:
        """Delete a style by ID."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM template_styles WHERE id = ?", (style_id,))
            conn.commit()
            deleted = cursor.rowcount > 0
            if deleted:
                print(f"[ShapeDB] Deleted style: {style_id}")
            return deleted
        except Exception as e:
            print(f"[ShapeDB] Failed to delete style: {e}")
            return False
        finally:
            conn.close()

    def count_styles(self, template_type: Optional[str] = None) -> Dict[str, int]:
        """
        Count styles by template type.

        Args:
            template_type: Optional filter

        Returns:
            Dict mapping template_type to count
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            if template_type:
                cursor.execute("""
                    SELECT template_type, COUNT(*) as count,
                           SUM(CASE WHEN is_builtin = 1 THEN 1 ELSE 0 END) as builtin_count
                    FROM template_styles
                    WHERE template_type = ?
                    GROUP BY template_type
                """, (template_type,))
            else:
                cursor.execute("""
                    SELECT template_type, COUNT(*) as count,
                           SUM(CASE WHEN is_builtin = 1 THEN 1 ELSE 0 END) as builtin_count
                    FROM template_styles
                    GROUP BY template_type
                """)

            result = {}
            for row in cursor.fetchall():
                result[row['template_type']] = {
                    'total': row['count'],
                    'builtin': row['builtin_count'] or 0,
                    'learned': row['count'] - (row['builtin_count'] or 0)
                }
            return result

        except Exception as e:
            print(f"[ShapeDB] Count styles query failed: {e}")
            return {}
        finally:
            conn.close()

    def get_style_types(self) -> List[str]:
        """Get list of all template types that have styles."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT template_type FROM template_styles ORDER BY template_type
            """)
            return [row['template_type'] for row in cursor.fetchall()]
        finally:
            conn.close()

    def update_design_language(
        self,
        style_id: str,
        design_language: Dict[str, Any]
    ) -> bool:
        """Update the design language for an existing style."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE template_styles
                SET design_language_json = ?, updated_at = ?
                WHERE id = ?
            """, (
                json.dumps(design_language),
                datetime.now().isoformat(),
                style_id
            ))
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"[ShapeDB] Failed to update design language: {e}")
            return False
        finally:
            conn.close()

    def _row_to_unified_style(self, row: sqlite3.Row) -> UnifiedStyleRecord:
        """Convert database row to UnifiedStyleRecord."""
        config = {}
        if row['config_json']:
            try:
                config = json.loads(row['config_json'])
            except json.JSONDecodeError:
                pass

        design_language = None
        if row['design_language_json']:
            try:
                design_language = json.loads(row['design_language_json'])
            except json.JSONDecodeError:
                pass

        return UnifiedStyleRecord(
            id=row['id'],
            template_type=row['template_type'],
            style_name=row['style_name'],
            config=config,
            design_language=design_language,
            source_pptx=row['source_pptx'],
            source_slide=row['source_slide'],
            confidence_score=row['confidence_score'] or 0.0,
            stage_count=row['stage_count'],
            orientation=row['orientation'],
            is_builtin=bool(row['is_builtin']),
            created_at=row['created_at'],
            updated_at=row['updated_at']
        )

    def generate_style_id(self, template_type: str, prefix: str = "style") -> str:
        """Generate a unique style ID for a template type."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM template_styles
                WHERE id LIKE ?
            """, (f"{prefix}_{template_type}_%",))
            count = cursor.fetchone()[0]
            return f"{prefix}_{template_type}_{count + 1:03d}"
        finally:
            conn.close()

    # ========== Learning History ==========

    def log_learning(
        self,
        pptx_path: str,
        slide_index: int,
        suggested_template: str,
        suggested_confidence: float,
        alternatives: List[Dict[str, Any]],
        user_choice: str,
        was_new_template: bool,
        shapes_extracted: int
    ) -> int:
        """Log a learning interaction."""
        conn = self._get_conn()
        try:
            pptx_hash = self._compute_file_hash(pptx_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO learning_history (
                    pptx_path, pptx_hash, slide_index, suggested_template,
                    suggested_confidence, alternatives_json, user_choice,
                    was_new_template, shapes_extracted
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                pptx_path, pptx_hash, slide_index, suggested_template,
                suggested_confidence, json.dumps(alternatives),
                user_choice, was_new_template, shapes_extracted
            ))
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    def get_learning_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get recent learning history."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM learning_history
                ORDER BY learned_at DESC LIMIT ?
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    # ========== Extraction Cache ==========

    def cache_extraction(
        self,
        pptx_path: str,
        slide_index: int,
        extraction_data: Dict[str, Any]
    ) -> bool:
        """Cache extraction results to avoid re-processing."""
        conn = self._get_conn()
        try:
            pptx_hash = self._compute_file_hash(pptx_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO extraction_cache (
                    pptx_path, pptx_hash, slide_index, extraction_json
                ) VALUES (?, ?, ?, ?)
            """, (
                pptx_path, pptx_hash, slide_index,
                json.dumps(extraction_data)
            ))
            conn.commit()
            return True
        finally:
            conn.close()

    def get_cached_extraction(
        self,
        pptx_path: str,
        slide_index: int
    ) -> Optional[Dict[str, Any]]:
        """Get cached extraction if available."""
        conn = self._get_conn()
        try:
            pptx_hash = self._compute_file_hash(pptx_path)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT extraction_json FROM extraction_cache
                WHERE pptx_hash = ? AND slide_index = ?
            """, (pptx_hash, slide_index))
            row = cursor.fetchone()
            if row:
                return json.loads(row['extraction_json'])
            return None
        finally:
            conn.close()

    # ========== Template Suggestion ==========

    def suggest_templates(
        self,
        layout_type: str,
        shape_count: int,
        has_gradient: bool = False,
        has_icons: bool = False
    ) -> List[Tuple[TemplateRecord, float]]:
        """Suggest templates based on extracted layout characteristics."""
        templates = self.get_all_templates()
        suggestions = []

        for template in templates:
            score = 0.0

            # Layout type matching
            if template.name == layout_type:
                score += 0.5
            elif layout_type in (template.description or ""):
                score += 0.3

            # Style matching
            if template.styles:
                for style in template.styles:
                    if style.style_name == layout_type:
                        score += 0.3
                        break
                    elif layout_type in style.style_name:
                        score += 0.15

            # Category matching
            if layout_type in ['horizontal_bars', 'trapezoid_funnel', 'numbered_bars']:
                if template.category == 'diagram':
                    score += 0.1
            elif layout_type in ['pipeline', 'process']:
                if template.category == 'process':
                    score += 0.1

            if score > 0:
                suggestions.append((template, min(score, 1.0)))

        # Sort by score descending
        suggestions.sort(key=lambda x: x[1], reverse=True)
        return suggestions[:5]

    # ========== Utility ==========

    def _compute_file_hash(self, file_path: str) -> str:
        """Compute MD5 hash of a file."""
        path = Path(file_path)
        if not path.exists():
            return hashlib.md5(file_path.encode()).hexdigest()

        hash_md5 = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()

    def generate_shape_id(self, prefix: str = "custom") -> str:
        """Generate a unique shape ID."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM shapes WHERE id LIKE ?
            """, (f"{prefix}_%",))
            count = cursor.fetchone()[0]
            return f"{prefix}_{count + 1:04d}"
        finally:
            conn.close()

    def generate_style_id(self, template_name: str) -> str:
        """Generate a unique style ID for a template."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM template_styles
                WHERE id LIKE ?
            """, (f"style_{template_name}_%",))
            count = cursor.fetchone()[0]
            return f"style_{template_name}_{count + 1:03d}"
        finally:
            conn.close()

    # ========== Learned Template Operations ==========

    def save_learned_template(
        self,
        template: 'LearnedTemplate',
        design_language: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Save a learned template to the unified template_styles table.

        Args:
            template: LearnedTemplate object to persist
            design_language: Optional design language analysis

        Returns:
            True if successful, False otherwise
        """
        stage_count = None
        orientation = None
        if template.layout_rules:
            stage_count = template.layout_rules.stage_count
            orientation = template.layout_rules.orientation

        # Use the unified save_style method
        return self.save_style(
            style_id=template.id,
            template_type=template.template_type,
            style_name=template.name,
            config=template.to_dict(),
            design_language=design_language,
            source_pptx=template.source_pptx,
            source_slide=template.source_slide,
            confidence_score=template.confidence,
            stage_count=stage_count,
            orientation=orientation,
            is_builtin=False
        )

    def load_learned_template(self, template_id: str) -> Optional[Dict[str, Any]]:
        """
        Load a learned template config from database.

        Args:
            template_id: The template ID to load

        Returns:
            Dict containing the template config, or None if not found
        """
        style = self.get_style(template_id)
        if style:
            return style.config
        return None

    def get_templates_by_type(self, template_type: str) -> List[Dict[str, Any]]:
        """
        Get all learned templates of a specific type (excludes builtin).

        Args:
            template_type: Type to filter by (funnel, pyramid, process, etc.)

        Returns:
            List of template config dicts
        """
        styles = self.get_styles_by_type(template_type, include_builtin=False)
        return [s.config for s in styles]

    def get_all_learned_templates(self) -> List[Dict[str, Any]]:
        """Get all learned templates from database (excludes builtin)."""
        styles = self.get_all_styles(include_builtin=False)
        return [s.config for s in styles]

    def count_learned_templates(self, template_type: str = None) -> Dict[str, int]:
        """
        Count learned templates by type (excludes builtin).

        Args:
            template_type: Optional filter

        Returns:
            Dict mapping template_type to count
        """
        counts = self.count_styles(template_type)
        # Return only learned counts
        return {t: c['learned'] for t, c in counts.items()}

    def delete_learned_template(self, template_id: str) -> bool:
        """Delete a learned template from database."""
        return self.delete_style(template_id)

    # ========== Text Zone Operations ==========

    def store_text_zones(self, template_id: str, zones: List[Dict[str, Any]]) -> int:
        """
        Store text zones for a template.

        Args:
            template_id: The template ID to associate zones with
            zones: List of TextZone dictionaries

        Returns:
            Number of zones stored
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()

            # Delete existing zones for this template
            cursor.execute("DELETE FROM text_zones WHERE template_id = ?", (template_id,))

            stored = 0
            for zone in zones:
                # Build style_config JSON
                style_config = json.dumps({
                    'font_family': zone.get('font_family'),
                    'font_color': zone.get('font_color'),
                    'font_weight': zone.get('font_weight'),
                })

                cursor.execute("""
                    INSERT INTO text_zones (
                        template_id, zone_id, zone_type,
                        x, y, width, height,
                        rel_x, rel_y, rel_width, rel_height,
                        stage_index, shape_id,
                        max_chars, min_font_size, max_font_size, alignment,
                        style_config, priority, source, original_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    template_id,
                    zone.get('zone_id', f'zone_{stored}'),
                    zone.get('zone_type', 'freeform'),
                    zone.get('x', 0),
                    zone.get('y', 0),
                    zone.get('width', 1),
                    zone.get('height', 0.5),
                    zone.get('rel_x', 0),
                    zone.get('rel_y', 0),
                    zone.get('rel_width', 0.1),
                    zone.get('rel_height', 0.05),
                    zone.get('stage_index'),
                    zone.get('shape_id'),
                    zone.get('max_chars', 100),
                    zone.get('min_font_size', 10),
                    zone.get('max_font_size', 24),
                    zone.get('alignment', 'left'),
                    style_config,
                    zone.get('priority', 5),
                    zone.get('source', 'learned'),
                    zone.get('original_text', ''),
                ))
                stored += 1

            conn.commit()
            print(f"[ShapeDB] Stored {stored} text zones for template {template_id}")
            return stored

        except Exception as e:
            print(f"[ShapeDB] Failed to store text zones: {e}")
            return 0
        finally:
            conn.close()

    def get_text_zones(self, template_id: str) -> List[Dict[str, Any]]:
        """
        Get text zones for a template.

        Args:
            template_id: The template ID to get zones for

        Returns:
            List of TextZone dictionaries
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM text_zones
                WHERE template_id = ?
                ORDER BY priority DESC
            """, (template_id,))

            zones = []
            for row in cursor.fetchall():
                # Parse style_config
                style_config = {}
                if row['style_config']:
                    try:
                        style_config = json.loads(row['style_config'])
                    except json.JSONDecodeError:
                        pass

                zone = {
                    'zone_id': row['zone_id'],
                    'zone_type': row['zone_type'],
                    'x': row['x'],
                    'y': row['y'],
                    'width': row['width'],
                    'height': row['height'],
                    'rel_x': row['rel_x'],
                    'rel_y': row['rel_y'],
                    'rel_width': row['rel_width'],
                    'rel_height': row['rel_height'],
                    'stage_index': row['stage_index'],
                    'shape_id': row['shape_id'],
                    'max_chars': row['max_chars'],
                    'min_font_size': row['min_font_size'],
                    'max_font_size': row['max_font_size'],
                    'alignment': row['alignment'],
                    'font_family': style_config.get('font_family'),
                    'font_color': style_config.get('font_color'),
                    'font_weight': style_config.get('font_weight'),
                    'priority': row['priority'],
                    'source': row['source'],
                    'original_text': row['original_text'],
                }
                zones.append(zone)

            return zones

        except Exception as e:
            print(f"[ShapeDB] Failed to get text zones: {e}")
            return []
        finally:
            conn.close()

    def get_text_zones_by_type(self, template_id: str, zone_type: str) -> List[Dict[str, Any]]:
        """
        Get text zones of a specific type for a template.

        Args:
            template_id: The template ID
            zone_type: Zone type to filter ('title', 'subtitle', 'label', 'description', 'freeform')

        Returns:
            List of TextZone dictionaries
        """
        all_zones = self.get_text_zones(template_id)
        return [z for z in all_zones if z['zone_type'] == zone_type]

    def delete_text_zones(self, template_id: str) -> bool:
        """Delete all text zones for a template."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM text_zones WHERE template_id = ?", (template_id,))
            conn.commit()
            return True
        except Exception as e:
            print(f"[ShapeDB] Failed to delete text zones: {e}")
            return False
        finally:
            conn.close()

    def count_text_zones(self, template_id: str = None) -> Dict[str, int]:
        """
        Count text zones, optionally by template.

        Args:
            template_id: Optional template ID to filter

        Returns:
            Dict mapping zone_type to count
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            if template_id:
                cursor.execute("""
                    SELECT zone_type, COUNT(*) as count
                    FROM text_zones
                    WHERE template_id = ?
                    GROUP BY zone_type
                """, (template_id,))
            else:
                cursor.execute("""
                    SELECT zone_type, COUNT(*) as count
                    FROM text_zones
                    GROUP BY zone_type
                """)

            return {row['zone_type']: row['count'] for row in cursor.fetchall()}

        except Exception as e:
            print(f"[ShapeDB] Count zones query failed: {e}")
            return {}
        finally:
            conn.close()


# Convenience function for quick access
def get_db() -> ShapeDB:
    """Get a ShapeDB instance."""
    return ShapeDB()


if __name__ == "__main__":
    # Quick test
    db = ShapeDB()
    print("Templates:")
    for t in db.get_all_templates():
        print(f"  - {t.name}: {len(t.styles or [])} styles")

    print("\nShapes by type:")
    for shape_type in ['builtin', 'composite', 'freeform']:
        shapes = db.get_all_shapes(shape_type)
        print(f"  - {shape_type}: {len(shapes)}")

    print("\nSimilarity test:")
    test_fp = ShapeFingerprint(
        aspect_ratio=1.5,
        point_count=6,
        category='arrow'
    )
    matches = db.find_similar_shapes(test_fp, threshold=0.3)
    for m in matches:
        print(f"  - {m.shape.name}: {m.similarity:.2f}")
