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
    """Template style record from database."""
    id: str
    template_id: str
    style_name: str
    function_name: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    source_pptx: Optional[str] = None
    source_slide: Optional[int] = None
    confidence_score: float = 0.0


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

    def get_template_styles(self, template_id: str) -> List[TemplateStyleRecord]:
        """Get all styles for a template."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM template_styles WHERE template_id = ?
            """, (template_id,))
            return [self._row_to_style(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def _row_to_style(self, row: sqlite3.Row) -> TemplateStyleRecord:
        """Convert database row to TemplateStyleRecord."""
        config = None
        if row['config_json']:
            config = json.loads(row['config_json'])

        return TemplateStyleRecord(
            id=row['id'],
            template_id=row['template_id'],
            style_name=row['style_name'],
            function_name=row['function_name'],
            config=config,
            source_pptx=row['source_pptx'],
            source_slide=row['source_slide'],
            confidence_score=row['confidence_score'] or 0.0
        )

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

    def save_learned_template(self, template: 'LearnedTemplate') -> bool:
        """
        Save a learned template with all its components.

        Args:
            template: LearnedTemplate object to persist

        Returns:
            True if successful, False otherwise
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()

            # First, ensure the template entry exists in templates table
            cursor.execute("""
                INSERT OR REPLACE INTO templates (
                    id, name, description, category, is_builtin, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                template.id,
                template.name,
                f"Learned from {template.source_pptx}",
                template.template_type,
                False,
                datetime.now().isoformat()
            ))

            # Save full config to template_configs
            config_json = json.dumps(template.to_dict())

            stage_count = None
            orientation = None
            if template.layout_rules:
                stage_count = template.layout_rules.stage_count
                orientation = template.layout_rules.orientation

            cursor.execute("""
                INSERT OR REPLACE INTO template_configs (
                    template_id, template_type, config_json, source_pptx,
                    source_slide, confidence_score, stage_count, orientation, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                template.id,
                template.template_type,
                config_json,
                template.source_pptx,
                template.source_slide,
                template.confidence,
                stage_count,
                orientation,
                datetime.now().isoformat()
            ))

            conn.commit()
            print(f"[ShapeDB] Saved learned template: {template.name} ({template.template_type})")
            return True

        except Exception as e:
            print(f"[ShapeDB] Failed to save template: {e}")
            return False
        finally:
            conn.close()

    def load_learned_template(self, template_id: str) -> Optional[Dict[str, Any]]:
        """
        Load a learned template config from database.

        Args:
            template_id: The template ID to load

        Returns:
            Dict containing the template config, or None if not found
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT config_json FROM template_configs WHERE template_id = ?",
                (template_id,)
            )
            row = cursor.fetchone()
            if row:
                return json.loads(row['config_json'])
            return None
        except Exception as e:
            print(f"[ShapeDB] Failed to load template: {e}")
            return None
        finally:
            conn.close()

    def get_templates_by_type(self, template_type: str) -> List[Dict[str, Any]]:
        """
        Get all learned templates of a specific type.

        Args:
            template_type: Type to filter by (funnel, pyramid, process, etc.)

        Returns:
            List of template config dicts
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT template_id, template_type, config_json, source_pptx,
                       source_slide, confidence_score, stage_count, orientation
                FROM template_configs
                WHERE template_type = ?
                ORDER BY confidence_score DESC
            """, (template_type,))

            templates = []
            for row in cursor.fetchall():
                try:
                    config = json.loads(row['config_json'])
                    templates.append(config)
                except json.JSONDecodeError:
                    continue
            return templates

        except Exception as e:
            print(f"[ShapeDB] Failed to get templates: {e}")
            return []
        finally:
            conn.close()

    def get_all_learned_templates(self) -> List[Dict[str, Any]]:
        """Get all learned templates from database."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT template_id, template_type, config_json, source_pptx,
                       source_slide, confidence_score, stage_count, orientation
                FROM template_configs
                ORDER BY template_type, confidence_score DESC
            """)

            templates = []
            for row in cursor.fetchall():
                try:
                    config = json.loads(row['config_json'])
                    templates.append(config)
                except json.JSONDecodeError:
                    continue
            return templates

        except Exception as e:
            print(f"[ShapeDB] Failed to get all templates: {e}")
            return []
        finally:
            conn.close()

    def count_learned_templates(self, template_type: str = None) -> Dict[str, int]:
        """
        Count learned templates by type.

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
                    SELECT template_type, COUNT(*) as count
                    FROM template_configs
                    WHERE template_type = ?
                    GROUP BY template_type
                """, (template_type,))
            else:
                cursor.execute("""
                    SELECT template_type, COUNT(*) as count
                    FROM template_configs
                    GROUP BY template_type
                """)

            return {row['template_type']: row['count'] for row in cursor.fetchall()}

        except Exception as e:
            print(f"[ShapeDB] Count query failed: {e}")
            return {}
        finally:
            conn.close()

    def delete_learned_template(self, template_id: str) -> bool:
        """Delete a learned template from database."""
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM template_configs WHERE template_id = ?", (template_id,))
            cursor.execute("DELETE FROM templates WHERE id = ? AND is_builtin = 0", (template_id,))
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"[ShapeDB] Failed to delete template: {e}")
            return False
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
