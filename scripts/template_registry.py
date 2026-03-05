"""
Template Registry - Manages learned templates and selection.

Connects slide_generator.py to the learned template system.
Provides:
- Template caching by type (from unified template_styles table)
- Multiple selection modes (semantic, random, newest, intent)
- Scoring based on content context and design language
- Intent-based selection using design language analysis
- Fallback handling

Usage:
    from template_registry import TemplateRegistry

    registry = TemplateRegistry()
    template = registry.select_template(
        template_type="funnel",
        title="Sales Pipeline",
        items=["Leads", "Qualified", "Proposal", "Close"],
        selection_mode="semantic"
    )

    # Or use intent-based selection
    template = registry.select_template_by_intent(
        template_type="funnel",
        user_prompt="Create a professional sales funnel",
        content=slide_content
    )
"""

import json
import random
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from dataclasses import asdict

# Import from local modules
try:
    from db_interface import ShapeDB
except ImportError:
    ShapeDB = None

try:
    from design_language_extractor import DesignLanguage
except ImportError:
    DesignLanguage = None

# Import LearnedTemplate and related classes
# These will be imported lazily to avoid circular imports
LearnedTemplate = None
LayoutRules = None
DetectedComponent = None
build_template_constraints = None
TemplateConstraints = None


def _lazy_import_pipeline():
    """Lazily import auto_learn_pipeline to avoid circular imports."""
    global LearnedTemplate, LayoutRules, DetectedComponent, build_template_constraints, TemplateConstraints
    if LearnedTemplate is None:
        from auto_learn_pipeline import (
            LearnedTemplate as LT,
            LayoutRules as LR,
            DetectedComponent as DC,
            build_template_constraints as btc,
            TemplateConstraints as TC
        )
        LearnedTemplate = LT
        LayoutRules = LR
        DetectedComponent = DC
        build_template_constraints = btc
        TemplateConstraints = TC


class TemplateRegistry:
    """Central registry for all learned templates."""

    def __init__(self, db_path: Path = None):
        """Initialize the registry with optional custom database path."""
        self._cache: Dict[str, List[Any]] = {}  # template_type -> List[LearnedTemplate]
        self._db = None
        self._db_path = db_path

    @property
    def db(self):
        """Lazy-load database connection."""
        if self._db is None and ShapeDB is not None:
            try:
                self._db = ShapeDB(self._db_path) if self._db_path else ShapeDB()
            except Exception as e:
                print(f"[TemplateRegistry] Database connection failed: {e}")
        return self._db

    def get_templates_for_type(self, template_type: str) -> List[Any]:
        """Get all learned templates matching a type."""
        if template_type not in self._cache:
            self._cache[template_type] = self._load_templates(template_type)
        return self._cache[template_type]

    def _load_templates(self, template_type: str) -> List[Any]:
        """Load templates of a specific type from unified template_styles table."""
        _lazy_import_pipeline()

        if self.db is None:
            print(f"[TemplateRegistry] No database connection, returning empty list")
            return []

        templates = []
        conn = self.db._get_conn()
        try:
            cursor = conn.cursor()
            # Query unified template_styles table
            cursor.execute("""
                SELECT id, template_type, style_name, config_json, design_language_json,
                       source_pptx, source_slide, confidence_score, stage_count,
                       orientation, is_builtin, created_at
                FROM template_styles
                WHERE template_type = ?
                ORDER BY confidence_score DESC
            """, (template_type,))

            for row in cursor.fetchall():
                try:
                    config = json.loads(row['config_json'])

                    # Parse design language if available
                    design_language = None
                    if row['design_language_json'] and DesignLanguage is not None:
                        try:
                            dl_data = json.loads(row['design_language_json'])
                            design_language = DesignLanguage.from_dict(dl_data)
                        except Exception:
                            pass

                    template = self._reconstruct_template(config, design_language)
                    if template:
                        # Add metadata from row
                        template.is_builtin = bool(row['is_builtin'])
                        templates.append(template)
                except Exception as e:
                    print(f"[TemplateRegistry] Failed to reconstruct template {row['id']}: {e}")

        except Exception as e:
            print(f"[TemplateRegistry] Database query failed: {e}")
        finally:
            conn.close()

        print(f"[TemplateRegistry] Loaded {len(templates)} styles for type '{template_type}'")
        return templates

    def _reconstruct_template(
        self,
        config: Dict[str, Any],
        design_language: Any = None
    ) -> Optional[Any]:
        """Reconstruct a LearnedTemplate from JSON config."""
        _lazy_import_pipeline()

        try:
            # Reconstruct components
            components = []
            for c in config.get('components', []):
                components.append(DetectedComponent(
                    role=c.get('role', ''),
                    shape_type=c.get('shape_type', ''),
                    position=tuple(c.get('position', (0, 0))),
                    size=tuple(c.get('size', (1, 1))),
                    text=c.get('text', ''),
                    fill_color=c.get('fill_color', ''),
                    fill_gradient=c.get('fill_gradient', []),
                    stage_index=c.get('stage_index', -1),
                    geometry_hash=c.get('geometry_hash', ''),
                    svg_path=c.get('svg_path', ''),
                    points=c.get('points', []),
                    max_chars_per_line=c.get('max_chars_per_line', -1),
                    max_lines=c.get('max_lines', -1),
                    font_size_pt=c.get('font_size_pt', 12.0),
                    font_family=c.get('font_family', 'Arial'),
                    builder_config=c.get('builder_config', {}),
                ))

            # Reconstruct layout rules
            layout_rules = None
            lr = config.get('layout_rules')
            if lr:
                layout_rules = LayoutRules(
                    stage_count=lr.get('stage_count', 0),
                    orientation=lr.get('orientation', 'vertical'),
                    stage_spacing_x=lr.get('stage_spacing_x', 0.0),
                    stage_spacing_y=lr.get('stage_spacing_y', 0.0),
                    width_progression=lr.get('width_progression', 1.0),
                    height_progression=lr.get('height_progression', 1.0),
                    start_x=lr.get('start_x', 0.0),
                    start_y=lr.get('start_y', 0.0),
                    alignment=lr.get('alignment', 'center'),
                    color_palette=lr.get('color_palette', []),
                    color_progression=lr.get('color_progression', 'fixed'),
                    label_position=lr.get('label_position', 'right'),
                    label_offset_x=lr.get('label_offset_x', 0.0),
                    label_offset_y=lr.get('label_offset_y', 0.0)
                )

            template = LearnedTemplate(
                id=config.get('id', ''),
                name=config.get('name', ''),
                template_type=config.get('template_type', ''),
                confidence=config.get('confidence', 0.0),
                components=components,
                layout_rules=layout_rules,
                source_pptx=config.get('source_pptx', ''),
                source_slide=config.get('source_slide', 1),
                learned_at=config.get('learned_at', '')
            )

            # Attach design language if available
            if design_language:
                template.design_language = design_language

            # Generate shape-specific constraints from component geometry
            if components and layout_rules:
                try:
                    layout_rules.shape_constraints = build_template_constraints(
                        components,
                        template.id,
                        template.template_type
                    )
                except Exception as e:
                    print(f"[TemplateRegistry] Could not build shape constraints: {e}")

            return template
        except Exception as e:
            print(f"[TemplateRegistry] Reconstruction error: {e}")
            return None

    def select_template(
        self,
        template_type: str,
        title: str = "",
        items: List[str] = None,
        selection_mode: str = "semantic",  # 'semantic', 'random', 'newest', 'first'
        template_id: str = None  # Specific template override
    ) -> Optional[Any]:
        """
        Select the best template for the given context.

        Args:
            template_type: Type of template (funnel, pyramid, process, etc.)
            title: Slide title for semantic matching
            items: List of stage/item labels
            selection_mode: How to select - semantic, random, newest, or first
            template_id: Specific template ID to use (overrides selection_mode)

        Returns:
            LearnedTemplate or None if no templates available
        """
        templates = self.get_templates_for_type(template_type)

        if not templates:
            print(f"[TemplateRegistry] No templates found for type '{template_type}'")
            return None

        # Specific template override
        if template_id:
            for t in templates:
                if t.id == template_id:
                    print(f"[TemplateRegistry] Selected specific template: {t.name}")
                    return t
            print(f"[TemplateRegistry] Template ID '{template_id}' not found")

        items = items or []

        if selection_mode == "random":
            selected = random.choice(templates)
            print(f"[TemplateRegistry] Random selection: {selected.name}")
            return selected

        elif selection_mode == "newest":
            selected = max(templates, key=lambda t: t.learned_at or '')
            print(f"[TemplateRegistry] Newest selection: {selected.name}")
            return selected

        elif selection_mode == "first":
            selected = templates[0]
            print(f"[TemplateRegistry] First selection: {selected.name}")
            return selected

        elif selection_mode == "semantic":
            selected = self._semantic_select(templates, title, items)
            print(f"[TemplateRegistry] Semantic selection: {selected.name}")
            return selected

        # Default fallback
        return templates[0] if templates else None

    def _semantic_select(
        self,
        templates: List[Any],
        title: str,
        items: List[str]
    ) -> Any:
        """
        Select template based on semantic matching.

        Scoring factors:
        1. Confidence score from learning (higher = better)
        2. Stage count match (closer = better)
        3. Source context similarity (keyword matching)
        """
        scores = []

        for template in templates:
            score = 0.0

            # Factor 1: Confidence score (0-100 points)
            score += template.confidence * 100

            # Factor 2: Stage count match (0-20 points)
            if template.layout_rules and items:
                stage_diff = abs(len(items) - template.layout_rules.stage_count)
                # Closer match = higher score
                score += max(0, 20 - stage_diff * 5)

            # Factor 3: Source context similarity (0-15 points)
            # Check if source PPTX name contains relevant keywords
            if template.source_pptx:
                source_lower = template.source_pptx.lower()
                title_words = title.lower().split()
                for word in title_words:
                    if len(word) > 3 and word in source_lower:
                        score += 5

            scores.append((template, score))

        # Sort by score descending
        scores.sort(key=lambda x: x[1], reverse=True)

        # Add randomness among top candidates (top 3)
        top_n = min(3, len(scores))
        if top_n > 1:
            # Weight towards higher scores but allow some variety
            weights = [s[1] + 10 for s in scores[:top_n]]  # Add base weight
            total = sum(weights)
            weights = [w / total for w in weights]

            # Weighted random selection
            r = random.random()
            cumulative = 0
            for i, w in enumerate(weights):
                cumulative += w
                if r <= cumulative:
                    return scores[i][0]

        return scores[0][0] if scores else templates[0]

    def count_templates(self, template_type: str = None) -> Dict[str, Any]:
        """
        Count available templates/styles by type.

        Args:
            template_type: Optional filter by type

        Returns:
            Dict mapping template_type to counts (total, builtin, learned)
        """
        if self.db is None:
            return {}

        counts = {}
        conn = self.db._get_conn()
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

            for row in cursor.fetchall():
                builtin = row['builtin_count'] or 0
                counts[row['template_type']] = {
                    'total': row['count'],
                    'builtin': builtin,
                    'learned': row['count'] - builtin
                }

        except Exception as e:
            print(f"[TemplateRegistry] Count query failed: {e}")
        finally:
            conn.close()

        return counts

    def get_all_template_types(self) -> List[str]:
        """Get list of all template types that have styles."""
        if self.db is None:
            return []

        types = []
        conn = self.db._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT template_type FROM template_styles ORDER BY template_type
            """)
            types = [row['template_type'] for row in cursor.fetchall()]
        except Exception as e:
            print(f"[TemplateRegistry] Query failed: {e}")
        finally:
            conn.close()

        return types

    def invalidate_cache(self, template_type: str = None):
        """
        Clear cache when new templates are learned.

        Args:
            template_type: Clear specific type, or None for all
        """
        if template_type:
            self._cache.pop(template_type, None)
            print(f"[TemplateRegistry] Invalidated cache for '{template_type}'")
        else:
            self._cache.clear()
            print("[TemplateRegistry] Invalidated all cache")

    def select_template_by_intent(
        self,
        template_type: str,
        user_prompt: str,
        content: Any = None  # SlideContent
    ) -> Optional[Any]:
        """
        Select template based on design language matching with user intent.

        Uses design language analysis to find the best style for the
        user's prompt and content.

        Args:
            template_type: Type of template (funnel, pyramid, etc.)
            user_prompt: User's natural language prompt
            content: Optional SlideContent with items

        Returns:
            LearnedTemplate or None if no templates available
        """
        templates = self.get_templates_for_type(template_type)

        if not templates:
            print(f"[TemplateRegistry] No templates found for type '{template_type}'")
            return None

        # Analyze user intent from prompt
        intent = self._analyze_prompt_intent(user_prompt)

        # Get item count from content
        item_count = 0
        if content and hasattr(content, 'items'):
            item_count = len(content.items)

        # Score each template against intent
        scored = []
        for template in templates:
            score = 0.0

            # Check if template has design language
            dl = getattr(template, 'design_language', None)
            if dl:
                # Tone match (30 points)
                if hasattr(dl, 'tone') and dl.tone == intent.get('tone'):
                    score += 30

                # Density match (20 points)
                if hasattr(dl, 'density') and dl.density == intent.get('density'):
                    score += 20

                # Capacity match (25 points)
                if hasattr(dl, 'optimal_item_count') and item_count > 0:
                    if item_count <= dl.optimal_item_count:
                        score += 25
                    elif hasattr(dl, 'max_item_count') and item_count <= dl.max_item_count:
                        score += 10

                # Formality match (15 points)
                if hasattr(dl, 'formality') and dl.formality == intent.get('formality'):
                    score += 15

            # Base confidence score (10 points max)
            score += template.confidence * 10

            scored.append((template, score))

        # Sort by score descending
        scored.sort(key=lambda x: x[1], reverse=True)

        if scored:
            selected = scored[0][0]
            print(f"[TemplateRegistry] Intent-based selection: {selected.name} (score: {scored[0][1]:.1f})")
            return selected

        return templates[0] if templates else None

    def _analyze_prompt_intent(self, prompt: str) -> Dict[str, str]:
        """
        Analyze user prompt to extract intent signals.

        This is a lightweight heuristic analysis - for full semantic
        analysis, use Claude API.
        """
        prompt_lower = prompt.lower()

        intent = {
            'tone': 'professional',
            'density': 'moderate',
            'formality': 'formal'
        }

        # Tone detection
        if any(word in prompt_lower for word in ['professional', 'corporate', 'business', 'executive']):
            intent['tone'] = 'professional'
        elif any(word in prompt_lower for word in ['playful', 'fun', 'creative', 'colorful']):
            intent['tone'] = 'playful'
        elif any(word in prompt_lower for word in ['urgent', 'critical', 'important', 'action']):
            intent['tone'] = 'urgent'
        elif any(word in prompt_lower for word in ['calm', 'simple', 'clean', 'minimal']):
            intent['tone'] = 'calm'
        elif any(word in prompt_lower for word in ['technical', 'detailed', 'complex', 'data']):
            intent['tone'] = 'technical'

        # Density detection
        if any(word in prompt_lower for word in ['minimal', 'simple', 'clean', 'sparse']):
            intent['density'] = 'minimal'
        elif any(word in prompt_lower for word in ['detailed', 'comprehensive', 'full', 'rich']):
            intent['density'] = 'dense'
        else:
            intent['density'] = 'moderate'

        # Formality detection
        if any(word in prompt_lower for word in ['formal', 'professional', 'corporate', 'official']):
            intent['formality'] = 'formal'
        elif any(word in prompt_lower for word in ['casual', 'informal', 'friendly', 'relaxed']):
            intent['formality'] = 'casual'

        return intent


# Singleton instance for convenience
_registry_instance: Optional[TemplateRegistry] = None


def get_registry() -> TemplateRegistry:
    """Get the singleton registry instance."""
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = TemplateRegistry()
    return _registry_instance


# Convenience function
def select_template(
    template_type: str,
    title: str = "",
    items: List[str] = None,
    selection_mode: str = "semantic"
) -> Optional[Any]:
    """Select a template using the global registry."""
    return get_registry().select_template(
        template_type=template_type,
        title=title,
        items=items,
        selection_mode=selection_mode
    )
