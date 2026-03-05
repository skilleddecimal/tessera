"""
FastAPI Backend for InfographAI

Provides REST API endpoints for:
- Template learning with manual type override
- User authentication and tier management
- Slide generation from natural language prompts
- Statistics and analytics
- Shape and template management
- PPTX upload and extraction
- Learning history
- Data type constraints for shape classification

Run with: uvicorn api:app --reload --port 8000
"""

import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

# Load environment variables from .env file
from dotenv import load_dotenv
env_path = Path(__file__).parent.parent.parent / ".env"  # D:\Infotrain\.env
if env_path.exists():
    load_dotenv(env_path)
    print(f"[Config] Loaded environment from {env_path}")
else:
    # Try scripts directory
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        print(f"[Config] Loaded environment from {env_path}")

from fastapi import FastAPI, File, UploadFile, HTTPException, Query, Request, Depends, Cookie, Header, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from pydantic import BaseModel, EmailStr

# Import our modules
from db_interface import ShapeDB, get_db, ShapeFingerprint

# Import template registry for learned templates
try:
    from template_registry import TemplateRegistry, get_registry
    REGISTRY_AVAILABLE = True
except ImportError:
    REGISTRY_AVAILABLE = False
    TemplateRegistry = None
    get_registry = None

from enhanced_extraction import (
    extract_pptx_extended,
    store_learned_shapes,
    match_shapes_to_registry,
    apply_semantic_naming,
    ShapeApplicability,
    detect_shape_applicability,
    get_compatible_shapes_for_template,
    UNIVERSAL_SHAPES,
    TEMPLATE_SHAPE_MAPPING,
)
from auth import get_auth_db, AuthDB, User, UserTier, TIER_LIMITS
from slide_generator import SlideGenerator, generate_slide

# ═══════════════════════════════════════════════════════════════════════════════
# App Setup
# ═══════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="InfographAI",
    description="AI-powered infographic and slide generation platform",
    version="2.0.0"
)

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve static files (dashboard and frontend)
DASHBOARD_DIR = Path(__file__).parent / "dashboard"
FRONTEND_DIR = Path(__file__).parent / "frontend"

if DASHBOARD_DIR.exists():
    app.mount("/admin-static", StaticFiles(directory=str(DASHBOARD_DIR)), name="admin-static")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

# Note: Uploaded files are processed using temporary files and deleted after use
# No permanent storage of uploaded PPTX files

# Output directory for generated slides
OUTPUT_DIR = Path(__file__).parent.parent / "output" / "generated"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════════
# Pydantic Models
# ═══════════════════════════════════════════════════════════════════════════════

class StatsResponse(BaseModel):
    total_shapes: int
    shapes_by_type: Dict[str, int]
    shapes_by_category: Dict[str, int]
    total_templates: int
    total_styles: int
    recent_extractions: int
    learning_sessions: int


class ShapeResponse(BaseModel):
    id: str
    name: str
    type: str
    category: str
    aspect_ratio: Optional[float]
    point_count: Optional[int]
    has_svg_path: bool
    created_at: Optional[str]
    points: Optional[List[List[float]]] = None  # Actual polygon points for rendering
    auto_shape_type: Optional[str] = None  # e.g., "CHEVRON", "TRAPEZOID"
    applicability: Optional[Dict[str, Any]] = None  # Saved applicability classification


class TemplateResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    category: str
    is_builtin: bool
    style_count: int
    styles: List[Dict[str, Any]]


class LearnedTemplateResponse(BaseModel):
    """Response model for styles from unified template_styles table."""
    id: str
    name: str
    template_type: str
    confidence: float
    source_pptx: Optional[str]
    source_slide: Optional[int]
    stage_count: Optional[int]
    orientation: Optional[str]
    learned_at: Optional[str]
    is_builtin: bool = False


class StyleCountDetail(BaseModel):
    """Detailed count for a template type."""
    total: int
    builtin: int
    learned: int


class LearnedTemplateCountsResponse(BaseModel):
    """Response model for template counts by type."""
    counts: Dict[str, StyleCountDetail]
    total: int
    builtin_total: int
    learned_total: int


class ExtractionRequest(BaseModel):
    slide_indices: Optional[List[int]] = None
    store_shapes: bool = True
    match_threshold: float = 0.6


class ColorThemeData(BaseModel):
    """Color theme data for a slide."""
    dominant_colors: List[str] = []
    color_palette: List[str] = []
    color_harmony: Optional[str] = None
    color_temperature: Optional[str] = None
    contrast_ratio: Optional[float] = None
    accent_colors: List[str] = []
    theme_name: Optional[str] = None


class ExtractionResponse(BaseModel):
    success: bool
    pptx_name: str
    slide_count: int
    total_shapes: int
    custom_shapes: int
    new_shapes_learned: int
    match_summary: Dict[str, int]
    slides: List[Dict[str, Any]]
    # Template detection fields
    detected_category: Optional[str] = None
    detected_confidence: Optional[float] = None
    final_template_type: Optional[str] = None
    template_name: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[List[str]] = None
    # NEW: Color theme data
    color_theme: Optional[ColorThemeData] = None
    # Template learning fields
    template_learned: bool = False
    learned_template_id: Optional[str] = None
    learned_components: Optional[int] = None
    learned_layout_rules: Optional[Dict[str, Any]] = None


class TemplateTypeInfo(BaseModel):
    id: str
    name: str
    description: str
    category: str


class TemplateTypesResponse(BaseModel):
    categories: List[Dict[str, Any]]


class LearningHistoryResponse(BaseModel):
    id: int
    pptx_path: str
    slide_index: int
    suggested_template: str
    suggested_confidence: float
    user_choice: str
    was_new_template: bool
    shapes_extracted: int
    learned_at: str


class ShapeApplicabilityResponse(BaseModel):
    """Shape applicability information for template compatibility."""
    tier: int                                 # 1=universal, 2=template-specific, 3=unique
    tier_name: str                            # 'Universal', 'Template-Specific', 'Unique'
    allowed_templates: List[str]              # Templates where shape can be used
    disallowed_templates: List[str]           # Templates where shape should not be used
    preferred_templates: List[str]            # Templates where shape looks best
    orientation: str                          # 'horizontal', 'vertical', 'any'
    min_count: int
    max_count: int
    source_template: str                      # Original template (for tier 3)
    user_classified: bool                     # True if user manually classified
    auto_confidence: float                    # Confidence of auto-detection (0-1)
    # Data type fields (NEW)
    data_types: List[str] = ["free_text"]     # Allowed data types for this shape
    suggested_data_type: str = ""             # Auto-detected data type suggestion
    data_type_confidence: float = 0.0         # Confidence of data type detection


class ShapeApplicabilityUpdate(BaseModel):
    """Request model for updating shape applicability."""
    tier: Optional[int] = None
    allowed_templates: Optional[List[str]] = None
    disallowed_templates: Optional[List[str]] = None
    preferred_templates: Optional[List[str]] = None
    orientation: Optional[str] = None
    min_count: Optional[int] = None
    max_count: Optional[int] = None
    data_types: Optional[List[str]] = None    # Allowed data types for this shape


class ShapeWithApplicability(BaseModel):
    """Shape data including applicability info for UI preview."""
    id: str
    name: str
    type: str
    category: str
    auto_shape_type: Optional[str]
    aspect_ratio: Optional[float]
    point_count: Optional[int]
    has_svg_path: bool
    fill_color: Optional[str]
    applicability: ShapeApplicabilityResponse
    compatibility_score: Optional[float] = None  # When filtering by template


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Statistics
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/stats", response_model=StatsResponse)
async def get_stats():
    """Get overall statistics."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()

        # Total shapes
        cursor.execute("SELECT COUNT(*) FROM shapes")
        total_shapes = cursor.fetchone()[0]

        # Shapes by type
        cursor.execute("SELECT type, COUNT(*) FROM shapes GROUP BY type")
        shapes_by_type = dict(cursor.fetchall())

        # Shapes by category
        cursor.execute("SELECT category, COUNT(*) FROM shapes GROUP BY category")
        shapes_by_category = dict(cursor.fetchall())

        # Total templates
        cursor.execute("SELECT COUNT(*) FROM templates")
        total_templates = cursor.fetchone()[0]

        # Total styles
        cursor.execute("SELECT COUNT(*) FROM template_styles")
        total_styles = cursor.fetchone()[0]

        # Recent extractions (last 7 days)
        cursor.execute("""
            SELECT COUNT(DISTINCT pptx_hash) FROM extraction_cache
            WHERE extracted_at > datetime('now', '-7 days')
        """)
        recent_extractions = cursor.fetchone()[0]

        # Learning sessions
        cursor.execute("SELECT COUNT(*) FROM learning_history")
        learning_sessions = cursor.fetchone()[0]

        return StatsResponse(
            total_shapes=total_shapes,
            shapes_by_type=shapes_by_type,
            shapes_by_category=shapes_by_category,
            total_templates=total_templates,
            total_styles=total_styles,
            recent_extractions=recent_extractions,
            learning_sessions=learning_sessions
        )
    finally:
        conn.close()


@app.get("/api/stats/timeline")
async def get_timeline_stats(days: int = 30):
    """Get extraction timeline for charts."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT DATE(learned_at) as date, COUNT(*) as count
            FROM learning_history
            WHERE learned_at > datetime('now', '-{days} days')
            GROUP BY DATE(learned_at)
            ORDER BY date
        """)

        return [{"date": row[0], "count": row[1]} for row in cursor.fetchall()]
    finally:
        conn.close()


@app.get("/api/stats/categories")
async def get_category_breakdown():
    """Get detailed category breakdown with examples."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()

        categories = {}
        cursor.execute("""
            SELECT category, type, COUNT(*)
            FROM shapes
            GROUP BY category, type
        """)

        for row in cursor.fetchall():
            cat, stype, count = row
            if cat not in categories:
                categories[cat] = {"total": 0, "by_type": {}}
            categories[cat]["total"] += count
            categories[cat]["by_type"][stype] = count

        return categories
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Data Types
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/data-types")
async def get_data_types():
    """Get available data types and their constraints for shape classification."""
    from enhanced_extraction import ShapeDataType, DATA_TYPE_CONSTRAINTS

    return {
        "data_types": [
            {
                "id": dt.value,
                "name": dt.value.replace("_", " ").title(),
                "max_chars": DATA_TYPE_CONSTRAINTS[dt]["max_chars"],
                "max_words": DATA_TYPE_CONSTRAINTS[dt]["max_words"],
                "description": DATA_TYPE_CONSTRAINTS[dt]["description"],
            }
            for dt in ShapeDataType
        ]
    }


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Shapes
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/shapes", response_model=List[ShapeResponse])
async def list_shapes(
    type: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = Query(100, le=500),
    offset: int = 0
):
    """List shapes with optional filtering."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()

        query = "SELECT * FROM shapes WHERE 1=1"
        params = []

        if type:
            query += " AND type = ?"
            params.append(type)
        if category:
            query += " AND category = ?"
            params.append(category)

        query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor.execute(query, params)

        shapes = []
        for row in cursor.fetchall():
            # Parse points from JSON (column is 'points_json')
            points = None
            auto_shape_type = None
            applicability = None
            if row['points_json']:
                try:
                    points = json.loads(row['points_json'])
                except:
                    pass

            # Get auto_shape_type and applicability from builder_config (column is 'builder_config_json')
            if row['builder_config_json']:
                try:
                    config = json.loads(row['builder_config_json'])
                    auto_shape_type = config.get('auto_shape_type')
                    # Get saved applicability if user has classified this shape
                    if 'applicability' in config:
                        app_data = config['applicability']
                        applicability = {
                            'tier': app_data.get('tier', 1),
                            'tier_name': {1: 'Universal', 2: 'Template-Specific', 3: 'Unique'}.get(app_data.get('tier', 1), 'Universal'),
                            'allowed_templates': app_data.get('allowed_templates', []),
                            'preferred_templates': app_data.get('preferred_templates', []),
                            'disallowed_templates': app_data.get('disallowed_templates', []),
                            'orientation': app_data.get('orientation', 'any'),
                            'user_classified': app_data.get('user_classified', False),
                            'auto_confidence': app_data.get('auto_confidence', 0.5),
                            'data_types': app_data.get('data_types', ['free_text']),
                        }
                except:
                    pass

            shapes.append(ShapeResponse(
                id=row['id'],
                name=row['name'],
                type=row['type'],
                category=row['category'] or 'geometric',
                aspect_ratio=row['aspect_ratio'],
                point_count=row['point_count'],
                has_svg_path=bool(row['svg_path']),
                created_at=row['created_at'],
                points=points,
                auto_shape_type=auto_shape_type,
                applicability=applicability
            ))

        return shapes
    finally:
        conn.close()


@app.get("/api/shapes/{shape_id}")
async def get_shape(shape_id: str):
    """Get detailed shape information."""
    db = get_db()
    shape = db.get_shape(shape_id)

    if not shape:
        raise HTTPException(status_code=404, detail="Shape not found")

    return {
        "id": shape.id,
        "name": shape.name,
        "type": shape.type,
        "category": shape.category,
        "fingerprint": {
            "aspect_ratio": shape.fingerprint.aspect_ratio if shape.fingerprint else None,
            "point_count": shape.fingerprint.point_count if shape.fingerprint else None,
            "has_gradient": shape.fingerprint.has_gradient if shape.fingerprint else False,
            "has_text": shape.fingerprint.has_text if shape.fingerprint else False,
            "child_count": shape.fingerprint.child_count if shape.fingerprint else 0,
        } if shape.fingerprint else None,
        "svg_path": shape.svg_path,
        "points": shape.points,
        "builder_config": shape.builder_config,
        "created_at": shape.created_at,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Templates
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/templates", response_model=List[TemplateResponse])
async def list_templates():
    """List all templates with their styles."""
    db = get_db()
    templates = db.get_all_templates()

    return [
        TemplateResponse(
            id=t.id,
            name=t.name,
            description=t.description,
            category=t.category,
            is_builtin=t.is_builtin,
            style_count=len(t.styles or []),
            styles=[
                {
                    "id": s.id,
                    "style_name": s.style_name,
                    "function_name": s.function_name,
                    "confidence_score": s.confidence_score,
                    "source_pptx": s.source_pptx,
                }
                for s in (t.styles or [])
            ]
        )
        for t in templates
    ]


@app.get("/api/templates/{template_name}")
async def get_template(template_name: str):
    """Get detailed template information."""
    db = get_db()
    template = db.get_template(template_name)

    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "file_path": template.file_path,
        "category": template.category,
        "is_builtin": template.is_builtin,
        "styles": [
            {
                "id": s.id,
                "style_name": s.style_name,
                "function_name": s.function_name,
                "config": s.config,
                "source_pptx": s.source_pptx,
                "source_slide": s.source_slide,
                "confidence_score": s.confidence_score,
            }
            for s in (template.styles or [])
        ]
    }


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Learned Templates
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/learned-templates", response_model=List[LearnedTemplateResponse])
async def list_learned_templates(
    template_type: Optional[str] = None,
    limit: int = Query(100, le=500),
    offset: int = 0
):
    """
    List styles from the unified template_styles table.

    Returns both builtin styles and learned styles from uploaded PPTX files
    that can be used to generate new slides with similar layouts.
    """
    if not REGISTRY_AVAILABLE:
        return []

    registry = get_registry()

    if template_type:
        # Get templates for specific type
        templates = registry.get_templates_for_type(template_type)
    else:
        # Get all template types and combine
        all_types = registry.get_all_template_types()
        templates = []
        for t_type in all_types:
            templates.extend(registry.get_templates_for_type(t_type))

    # Apply pagination
    paginated = templates[offset:offset + limit]

    result = []
    for t in paginated:
        result.append(LearnedTemplateResponse(
            id=t.id,
            name=t.name,
            template_type=t.template_type,
            confidence=t.confidence,
            source_pptx=t.source_pptx,
            source_slide=t.source_slide,
            stage_count=t.layout_rules.stage_count if t.layout_rules else None,
            orientation=t.layout_rules.orientation if t.layout_rules else None,
            learned_at=t.learned_at,
            is_builtin=getattr(t, 'is_builtin', False)
        ))

    return result


@app.get("/api/learned-templates/counts", response_model=LearnedTemplateCountsResponse)
async def get_learned_template_counts():
    """
    Get count of styles by type from unified template_styles table.

    Returns counts split by builtin vs learned styles.
    Useful for showing template availability in the UI.
    """
    if not REGISTRY_AVAILABLE:
        return LearnedTemplateCountsResponse(
            counts={}, total=0, builtin_total=0, learned_total=0
        )

    registry = get_registry()
    counts = registry.count_templates()

    # Calculate totals
    total = sum(c.get('total', 0) if isinstance(c, dict) else c for c in counts.values())
    builtin_total = sum(c.get('builtin', 0) if isinstance(c, dict) else 0 for c in counts.values())
    learned_total = sum(c.get('learned', 0) if isinstance(c, dict) else c for c in counts.values())

    return LearnedTemplateCountsResponse(
        counts=counts,
        total=total,
        builtin_total=builtin_total,
        learned_total=learned_total
    )


@app.get("/api/learned-templates/types")
async def get_learned_template_types():
    """
    Get list of template types that have learned templates.

    Only returns types where at least one template has been learned.
    """
    if not REGISTRY_AVAILABLE:
        return {"types": []}

    registry = get_registry()
    types = registry.get_all_template_types()

    return {"types": types}


@app.get("/api/learned-templates/{template_id}")
async def get_learned_template(template_id: str):
    """Get detailed info for a specific learned template."""
    if not REGISTRY_AVAILABLE:
        raise HTTPException(status_code=503, detail="Template registry not available")

    db = get_db()
    config = db.load_learned_template(template_id)

    if not config:
        raise HTTPException(status_code=404, detail="Learned template not found")

    return config


@app.delete("/api/learned-templates/{template_id}")
async def delete_learned_template(
    template_id: str
):
    """Delete a learned template (requires manual auth check - TODO: add proper auth)."""
    if not REGISTRY_AVAILABLE:
        raise HTTPException(status_code=503, detail="Template registry not available")

    db = get_db()
    success = db.delete_learned_template(template_id)

    if not success:
        raise HTTPException(status_code=404, detail="Template not found")

    # Invalidate registry cache
    registry = get_registry()
    registry.invalidate_cache()

    return {"success": True, "deleted": template_id}


@app.post("/api/learned-templates/{template_type}/generate-style")
async def generate_template_style(template_type: str):
    """
    Generate TypeScript style JSON for a template type.

    This reads shapes and template configs from the database and generates
    a JSON file that the TypeScript composer can use.
    """
    try:
        # Import the generator
        from generate_ts_style import generate_style_json, save_style_json

        # Generate the style JSON
        data = generate_style_json(template_type)

        # Save to file
        output_path = save_style_json(template_type, data)

        return {
            "success": True,
            "template_type": template_type,
            "styles_count": len(data.get('styles', [])),
            "shapes_count": len(data.get('compatibleShapes', [])),
            "output_path": str(output_path),
            "generated_at": data.get('generatedAt'),
        }

    except ImportError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Style generator not available: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate style: {str(e)}"
        )


@app.get("/api/learned-templates/{template_type}/styles")
async def get_template_styles(template_type: str):
    """
    Get learned styles for a template type.

    Returns the JSON style data that the TypeScript composer uses for rendering.
    First checks for a pre-generated JSON file, then falls back to DB query.
    """
    # Try to load from pre-generated JSON file
    json_path = Path(__file__).parent.parent / "src" / "composer" / "templates" / "learned" / f"{template_type}-styles.json"

    if json_path.exists():
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass  # Fall through to generate on-the-fly

    # Generate on-the-fly from database
    try:
        from generate_ts_style import generate_style_json
        return generate_style_json(template_type)
    except ImportError:
        # Return empty structure if generator not available
        return {
            "templateType": template_type,
            "generatedAt": None,
            "styles": [],
            "compatibleShapes": [],
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get styles: {str(e)}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Template Types
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/template-types", response_model=TemplateTypesResponse)
async def get_template_types():
    """Get all available template types organized by category for UI dropdown."""
    categories = [
        {
            "label": "Auto-Detect",
            "templates": [
                {"id": "auto", "name": "Auto-Detect", "description": "Let the system detect template type"}
            ]
        },
        {
            "label": "Funnel & Pyramid",
            "templates": [
                {"id": "funnel", "name": "Funnel", "description": "Narrowing stages from top to bottom"},
                {"id": "pyramid", "name": "Pyramid", "description": "Expanding stages from top to bottom"}
            ]
        },
        {
            "label": "Process & Flow",
            "templates": [
                {"id": "process_flow_horizontal", "name": "Process Flow (Horizontal)", "description": "Left-to-right step flow"},
                {"id": "process_flow_vertical", "name": "Process Flow (Vertical)", "description": "Top-to-bottom step flow"},
                {"id": "chevron_process", "name": "Chevron Process", "description": "Arrow-shaped process steps"},
                {"id": "staircase", "name": "Staircase", "description": "Ascending step diagram"},
                {"id": "customer_journey", "name": "Customer Journey", "description": "Stages with touchpoints"}
            ]
        },
        {
            "label": "Timeline",
            "templates": [
                {"id": "timeline", "name": "Timeline", "description": "Horizontal timeline with events"},
                {"id": "roadmap", "name": "Roadmap", "description": "Phased timeline with milestones"},
                {"id": "gantt_chart", "name": "Gantt Chart", "description": "Project timeline with bars"}
            ]
        },
        {
            "label": "Circular & Radial",
            "templates": [
                {"id": "cycle_diagram", "name": "Cycle Diagram", "description": "Circular repeating process"},
                {"id": "hub_and_spoke", "name": "Hub and Spoke", "description": "Central node with radiating elements"},
                {"id": "target_rings", "name": "Target Rings", "description": "Concentric circles"},
                {"id": "onion_diagram", "name": "Onion Diagram", "description": "Nested layer rings"},
                {"id": "venn_2circle", "name": "Venn (2 Circle)", "description": "Two overlapping circles"},
                {"id": "venn_3circle", "name": "Venn (3 Circle)", "description": "Three overlapping circles"}
            ]
        },
        {
            "label": "Hierarchy & Organization",
            "templates": [
                {"id": "org_chart", "name": "Org Chart", "description": "Organizational hierarchy"},
                {"id": "hierarchy_vertical", "name": "Hierarchy (Vertical)", "description": "Top-down tree structure"},
                {"id": "hierarchy_horizontal", "name": "Hierarchy (Horizontal)", "description": "Left-to-right tree"}
            ]
        },
        {
            "label": "Matrix & Frameworks",
            "templates": [
                {"id": "swot_analysis", "name": "SWOT Analysis", "description": "Strengths, Weaknesses, Opportunities, Threats"},
                {"id": "quadrant_matrix", "name": "Quadrant Matrix", "description": "2x2 matrix with axes"},
                {"id": "bcg_matrix", "name": "BCG Matrix", "description": "Growth-share matrix"},
                {"id": "ansoff_matrix", "name": "Ansoff Matrix", "description": "Market-product matrix"},
                {"id": "risk_matrix", "name": "Risk Matrix", "description": "Impact-probability grid"},
                {"id": "priority_matrix", "name": "Priority Matrix", "description": "Urgency-importance grid"},
                {"id": "porter_five_forces", "name": "Porter's Five Forces", "description": "Competitive analysis framework"},
                {"id": "pestel", "name": "PESTEL", "description": "Macro-environment analysis"}
            ]
        },
        {
            "label": "Comparison",
            "templates": [
                {"id": "comparison_split", "name": "Comparison Split", "description": "Side-by-side comparison"},
                {"id": "pros_cons", "name": "Pros & Cons", "description": "Advantages vs disadvantages"},
                {"id": "before_after", "name": "Before & After", "description": "State transformation"},
                {"id": "feature_comparison", "name": "Feature Comparison", "description": "Multi-column feature table"}
            ]
        },
        {
            "label": "Lists",
            "templates": [
                {"id": "bullet_list", "name": "Bullet List", "description": "Vertical bullet points"},
                {"id": "numbered_list", "name": "Numbered List", "description": "Sequenced items"},
                {"id": "checklist", "name": "Checklist", "description": "Checkable task items"},
                {"id": "agenda_list", "name": "Agenda List", "description": "Meeting agenda items"}
            ]
        },
        {
            "label": "Cards & Grids",
            "templates": [
                {"id": "card_stack", "name": "Card Stack", "description": "Vertical card layout"},
                {"id": "card_row", "name": "Card Row", "description": "Horizontal card layout"},
                {"id": "icon_grid_2x2", "name": "Icon Grid (2x2)", "description": "4 icons in 2x2 grid"},
                {"id": "icon_grid_2x3", "name": "Icon Grid (2x3)", "description": "6 icons in 2x3 grid"},
                {"id": "team_grid", "name": "Team Grid", "description": "Team member cards"}
            ]
        },
        {
            "label": "Stats & KPIs",
            "templates": [
                {"id": "stat_callout_single", "name": "Stat Callout (Single)", "description": "Single large metric"},
                {"id": "stat_callout_triple", "name": "Stat Callout (Triple)", "description": "Three metrics in row"},
                {"id": "stat_callout_quad", "name": "Stat Callout (Quad)", "description": "Four metrics"},
                {"id": "kpi_dashboard", "name": "KPI Dashboard", "description": "Multiple KPI widgets"},
                {"id": "progress_bars", "name": "Progress Bars", "description": "Horizontal progress indicators"}
            ]
        },
        {
            "label": "Charts",
            "templates": [
                {"id": "bar_chart", "name": "Bar Chart", "description": "Vertical or horizontal bars"},
                {"id": "pie_chart", "name": "Pie Chart", "description": "Circular proportional chart"},
                {"id": "line_chart", "name": "Line Chart", "description": "Trend line graph"},
                {"id": "donut_chart", "name": "Donut Chart", "description": "Ring chart"},
                {"id": "gauge_chart", "name": "Gauge Chart", "description": "Semi-circular meter"}
            ]
        },
        {
            "label": "Tables",
            "templates": [
                {"id": "data_table", "name": "Data Table", "description": "Grid with headers"},
                {"id": "pricing_table", "name": "Pricing Table", "description": "Price comparison columns"}
            ]
        },
        {
            "label": "Content Slides",
            "templates": [
                {"id": "title_slide", "name": "Title Slide", "description": "Opening slide with title"},
                {"id": "closing_slide", "name": "Closing Slide", "description": "Ending slide"},
                {"id": "section_divider", "name": "Section Divider", "description": "Section break slide"},
                {"id": "quote_slide", "name": "Quote Slide", "description": "Featured quotation"},
                {"id": "testimonial", "name": "Testimonial", "description": "Customer quote with attribution"},
                {"id": "thank_you", "name": "Thank You", "description": "Thank you message"},
                {"id": "contact_slide", "name": "Contact Slide", "description": "Contact information"},
                {"id": "two_column", "name": "Two Column", "description": "Two-column text layout"}
            ]
        },
        {
            "label": "Media & Diagrams",
            "templates": [
                {"id": "image_fullbleed", "name": "Image (Full Bleed)", "description": "Full-slide image"},
                {"id": "screenshot_annotated", "name": "Screenshot (Annotated)", "description": "Image with callouts"},
                {"id": "mockup_device", "name": "Device Mockup", "description": "Device frame with screen"},
                {"id": "diagram_full", "name": "Diagram (Full)", "description": "Full-slide diagram"},
                {"id": "diagram_with_context", "name": "Diagram (With Context)", "description": "Diagram with explanation"}
            ]
        }
    ]

    return TemplateTypesResponse(categories=categories)


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Extraction
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/extract", response_model=ExtractionResponse)
async def extract_pptx(
    file: UploadFile = File(...),
    slide_indices: Optional[str] = Form(None),
    store_shapes: str = Form("true"),
    match_threshold: float = Form(0.6),
    # Template metadata parameters
    template_type: Optional[str] = Form(None),
    template_name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    use_manual_type: str = Form("false"),
    # Template learning parameter
    learn_template: str = Form("true")
):
    """Upload and extract a PPTX file with optional template metadata."""
    # Convert string booleans to actual booleans (form data sends strings)
    store_shapes_bool = store_shapes.lower() == 'true' if store_shapes else True
    use_manual_type_bool = use_manual_type.lower() == 'true' if use_manual_type else False
    learn_template_bool = learn_template.lower() == 'true' if learn_template else True

    print(f"[API DEBUG] Received: use_manual_type={use_manual_type_bool} (raw={use_manual_type}), template_type={template_type}, learn_template={learn_template_bool}")
    if not file.filename.endswith(('.pptx', '.PPTX')):
        raise HTTPException(status_code=400, detail="File must be a .pptx file")

    # Use temporary file - don't store permanently
    import tempfile
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.pptx')
    upload_path = Path(temp_file.name)
    temp_file.close()

    try:
        with open(upload_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        # Parse slide indices
        indices = None
        if slide_indices:
            indices = [int(x.strip()) for x in slide_indices.split(",")]

        # Extract
        slides = extract_pptx_extended(str(upload_path), indices)

        # Detect template type
        detected_category = None
        detected_confidence = 0.0

        if slides and slides[0].shapes:
            from auto_learn_pipeline import TemplateTypeDetector, ComponentIdentifier
            detector = TemplateTypeDetector()
            detected_category, detected_confidence = detector.detect(slides[0].shapes)

        # Determine final template type
        final_template_type = detected_category
        if use_manual_type_bool and template_type and template_type != 'auto':
            final_template_type = template_type
            detected_confidence = 1.0  # Manual selection = full confidence

        # Apply semantic naming based on detected/selected template type
        if final_template_type and slides:
            # Map template type to category
            category_map = {
                'funnel': 'diagram', 'pyramid': 'diagram',
                'process_horizontal': 'process', 'process_vertical': 'process',
                'timeline': 'diagram', 'cycle': 'diagram', 'venn': 'diagram',
                'hierarchy': 'diagram', 'matrix_2x2': 'chart', 'matrix_grid': 'chart',
                'comparison': 'comparison', 'list': 'layout', 'cards': 'layout',
                'stats': 'chart', 'chart': 'chart', 'content': 'layout', 'media': 'media',
            }
            template_category = category_map.get(final_template_type, 'infographic')

            # Identify components for context-aware naming
            identifier = ComponentIdentifier()
            components = identifier.identify(slides[0].shapes, final_template_type)

            # Apply semantic names and meta tags
            slides = apply_semantic_naming(
                slides=slides,
                template_type=final_template_type,
                template_category=template_category,
                components=components
            )

        # Parse tags
        tag_list = []
        if tags:
            tag_list = [t.strip() for t in tags.split(',') if t.strip()]

        # Match shapes
        db = get_db()
        match_results = match_shapes_to_registry(slides, db, match_threshold)

        # Count match types
        match_summary = {}
        for r in match_results:
            s = r.get('suggestion', 'unknown')
            match_summary[s] = match_summary.get(s, 0) + 1

        # Store shapes if requested (now with semantic names and meta tags)
        store_stats = {"new_shapes": 0}
        if store_shapes_bool:
            store_stats = store_learned_shapes(slides, str(upload_path), db, final_template_type or 'generic')

        # Learn template layout if requested
        template_learned = False
        learned_template_id = None
        learned_components_count = None
        learned_layout_rules_dict = None

        if learn_template_bool and final_template_type:
            try:
                from auto_learn_pipeline import AutoLearnPipeline
                pipeline = AutoLearnPipeline(db)

                # Determine slide index (use first specified or 1)
                learn_slide_idx = indices[0] if indices else 1

                # Learn the template - this extracts layout rules and saves to template_configs
                # Pass the user-selected template type to override auto-detection
                override_type = final_template_type if use_manual_type_bool else None
                print(f"[API] Learning template: use_manual_type={use_manual_type_bool}, final_template_type={final_template_type}, override={override_type}")
                learned = pipeline.learn_from_pptx(
                    pptx_path=str(upload_path),
                    template_name=template_name or f"{final_template_type}_learned",
                    slide_index=learn_slide_idx,
                    template_type_override=override_type
                )

                template_learned = True
                learned_template_id = learned.id
                learned_components_count = len(learned.components)

                # Convert layout rules to dict for response
                if learned.layout_rules:
                    learned_layout_rules_dict = {
                        "orientation": learned.layout_rules.orientation,
                        "width_progression": learned.layout_rules.width_progression,
                        "height_progression": learned.layout_rules.height_progression,
                        "stage_spacing_x": learned.layout_rules.stage_spacing_x,
                        "stage_spacing_y": learned.layout_rules.stage_spacing_y,
                        "start_x": learned.layout_rules.start_x,
                        "start_y": learned.layout_rules.start_y,
                        "label_position": learned.layout_rules.label_position,
                        "color_palette": learned.layout_rules.color_palette,
                        "stage_count": learned.layout_rules.stage_count,
                    }

                print(f"[API] Template learned: {learned_template_id} with {learned_components_count} components")
            except Exception as learn_error:
                print(f"[API] Template learning failed: {learn_error}")
                import traceback
                traceback.print_exc()
                # Don't fail the whole request, just skip learning

        # Build response with shape details
        total_shapes = sum(s.total_shape_count for s in slides)
        custom_shapes = sum(s.custom_shape_count for s in slides)

        # Include shape details with semantic names
        slides_data = []
        for s in slides:
            slide_info = {
                "index": s.index,
                "total_shapes": s.total_shape_count,
                "custom_shapes": s.custom_shape_count,
                "unique_geometries": len(s.unique_geometry_hashes),
                "shapes": []
            }
            # Add shape details with enhanced color/theme info
            for shape in s.shapes:
                shape_info = {
                    "semantic_name": shape.semantic_name,
                    "shape_type": shape.shape_type,
                    "auto_shape_type": shape.auto_shape_type,
                    "position": {"x": shape.x, "y": shape.y},
                    "size": {"w": shape.w, "h": shape.h},
                    "text": shape.text[:100] if shape.text else "",
                    "fill_color": shape.fill_color,
                    "geometry_hash": shape.geometry_hash,
                    "is_custom": shape.is_custom,
                    "path_points": shape.path_points if shape.path_points else None,
                    "svg_path": shape.svg_path if shape.svg_path else None,
                }
                # Include meta tags if available
                if shape.meta_tags:
                    shape_info["meta_tags"] = {
                        "role": shape.meta_tags.role,
                        "purpose": shape.meta_tags.purpose,
                        "template_type": shape.meta_tags.template_type,
                        "stage_index": shape.meta_tags.stage_index,
                        "visual_style": shape.meta_tags.visual_style,
                        "shape_pattern": shape.meta_tags.shape_pattern,
                        "position_role": shape.meta_tags.position_role,
                        "relative_size": shape.meta_tags.relative_size,
                        "content_type": shape.meta_tags.content_type,
                        "keywords": shape.meta_tags.keywords,
                    }

                # Include enhanced gradient info
                if shape.gradient_info:
                    shape_info["gradient"] = {
                        "type": shape.gradient_info.type,
                        "angle": shape.gradient_info.angle,
                        "direction": shape.gradient_info.direction,
                        "stops": shape.gradient_info.stops,
                        "center": {"x": shape.gradient_info.center_x, "y": shape.gradient_info.center_y}
                    }

                # Include typography info
                if shape.typography:
                    shape_info["typography"] = {
                        "font_family": shape.typography.font_family,
                        "font_size": shape.typography.font_size,
                        "font_weight": shape.typography.font_weight,
                        "font_style": shape.typography.font_style,
                        "text_decoration": shape.typography.text_decoration,
                        "text_align": shape.typography.text_align,
                        "vertical_align": shape.typography.vertical_align,
                        "line_spacing": shape.typography.line_spacing,
                        "letter_spacing": shape.typography.letter_spacing,
                        "margins": shape.typography.margins,
                    }

                # Include effects info
                if shape.effects:
                    effects_data = {}
                    if shape.effects.shadow and shape.effects.shadow.enabled:
                        effects_data["shadow"] = {
                            "type": shape.effects.shadow.type,
                            "color": shape.effects.shadow.color,
                            "alpha": shape.effects.shadow.alpha,
                            "blur": shape.effects.shadow.blur_radius,
                            "distance": shape.effects.shadow.distance,
                            "angle": shape.effects.shadow.angle,
                        }
                    if shape.effects.glow and shape.effects.glow.enabled:
                        effects_data["glow"] = {
                            "color": shape.effects.glow.color,
                            "alpha": shape.effects.glow.alpha,
                            "radius": shape.effects.glow.radius,
                        }
                    if shape.effects.effect_3d and shape.effects.effect_3d.enabled:
                        effects_data["3d"] = {
                            "bevel_type": shape.effects.effect_3d.bevel_type,
                            "bevel_width": shape.effects.effect_3d.bevel_width,
                            "depth": shape.effects.effect_3d.depth,
                            "material": shape.effects.effect_3d.material,
                            "lighting": shape.effects.effect_3d.lighting,
                        }
                    if shape.effects.reflection and shape.effects.reflection.enabled:
                        effects_data["reflection"] = {
                            "blur": shape.effects.reflection.blur_radius,
                            "distance": shape.effects.reflection.distance,
                            "size": shape.effects.reflection.size,
                        }
                    if shape.effects.soft_edges > 0:
                        effects_data["soft_edges"] = shape.effects.soft_edges
                    if effects_data:
                        shape_info["effects"] = effects_data

                # Include border/line style info
                if shape.border:
                    shape_info["border"] = {
                        "color": shape.border.color,
                        "width": shape.border.width,
                        "style": shape.border.style,
                        "cap_type": shape.border.cap_type,
                        "join_type": shape.border.join_type,
                        "corner_radius": shape.border.corner_radius,
                    }
                    if shape.border.dash_pattern:
                        shape_info["border"]["dash_pattern"] = shape.border.dash_pattern

                # Include shape applicability for template compatibility
                if shape.applicability:
                    app = shape.applicability
                    shape_info["applicability"] = {
                        "tier": app.tier,
                        "tier_name": {1: "Universal", 2: "Template-Specific", 3: "Unique"}.get(app.tier, "Unknown"),
                        "allowed_templates": app.allowed_templates,
                        "disallowed_templates": app.disallowed_templates,
                        "preferred_templates": app.preferred_templates,
                        "orientation": app.orientation,
                        "auto_confidence": app.auto_confidence,
                        "user_classified": app.user_classified,
                    }

                slide_info["shapes"].append(shape_info)

            # Add slide-level color theme info
            if s.color_theme:
                slide_info["color_theme"] = {
                    "dominant_colors": s.color_theme.dominant_colors,
                    "color_palette": s.color_theme.color_palette[:10],  # Limit palette size
                    "color_harmony": s.color_theme.color_harmony,
                    "color_temperature": s.color_theme.color_temperature,
                    "contrast_ratio": round(s.color_theme.contrast_ratio, 2) if s.color_theme.contrast_ratio else None,
                    "accent_colors": s.color_theme.accent_colors,
                    "theme_name": s.color_theme.theme_name,
                }

            slides_data.append(slide_info)

        # Build overall color theme from first slide
        overall_color_theme = None
        if slides and slides[0].color_theme:
            ct = slides[0].color_theme
            overall_color_theme = ColorThemeData(
                dominant_colors=ct.dominant_colors,
                color_palette=ct.color_palette[:10],
                color_harmony=ct.color_harmony,
                color_temperature=ct.color_temperature,
                contrast_ratio=round(ct.contrast_ratio, 2) if ct.contrast_ratio else None,
                accent_colors=ct.accent_colors,
                theme_name=ct.theme_name,
            )

        return ExtractionResponse(
            success=True,
            pptx_name=file.filename,
            slide_count=len(slides),
            total_shapes=total_shapes,
            custom_shapes=custom_shapes,
            new_shapes_learned=store_stats.get('new_shapes', 0),
            match_summary=match_summary,
            slides=slides_data,
            # Template detection info
            detected_category=detected_category,
            detected_confidence=detected_confidence,
            final_template_type=final_template_type,
            template_name=template_name,
            description=description,
            tags=tag_list,
            # Color theme info
            color_theme=overall_color_theme,
            # Template learning info
            template_learned=template_learned,
            learned_template_id=learned_template_id,
            learned_components=learned_components_count,
            learned_layout_rules=learned_layout_rules_dict
        )

    except Exception as e:
        import traceback
        traceback.print_exc()  # Print full traceback to console
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        # Clean up temporary file - never store uploaded files
        try:
            if upload_path.exists():
                upload_path.unlink()
                print(f"[API] Cleaned up temp file: {upload_path.name}")
        except Exception as cleanup_error:
            print(f"[API] Warning: Could not delete temp file: {cleanup_error}")


@app.get("/api/extractions")
async def list_extractions(limit: int = 20):
    """List recent extraction results from cache."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT pptx_path, pptx_hash, slide_index, extracted_at
            FROM extraction_cache
            ORDER BY extracted_at DESC
            LIMIT ?
        """, (limit,))

        extractions = {}
        for row in cursor.fetchall():
            path = row['pptx_path']
            if path not in extractions:
                extractions[path] = {
                    "pptx_path": path,
                    "pptx_hash": row['pptx_hash'],
                    "slides": [],
                    "extracted_at": row['extracted_at']
                }
            extractions[path]["slides"].append(row['slide_index'])

        return list(extractions.values())
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Learning History
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/history", response_model=List[LearningHistoryResponse])
async def get_learning_history(limit: int = 50):
    """Get learning history."""
    db = get_db()
    history = db.get_learning_history(limit)

    return [
        LearningHistoryResponse(
            id=h['id'],
            pptx_path=h['pptx_path'],
            slide_index=h['slide_index'],
            suggested_template=h['suggested_template'] or '',
            suggested_confidence=h['suggested_confidence'] or 0,
            user_choice=h['user_choice'] or '',
            was_new_template=bool(h['was_new_template']),
            shapes_extracted=h['shapes_extracted'] or 0,
            learned_at=h['learned_at']
        )
        for h in history
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Search
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/search/shapes")
async def search_similar_shapes(
    aspect_ratio: float,
    category: str = "geometric",
    point_count: Optional[int] = None,
    threshold: float = 0.6,
    limit: int = 5
):
    """Search for similar shapes by fingerprint."""
    db = get_db()

    fingerprint = ShapeFingerprint(
        aspect_ratio=aspect_ratio,
        point_count=point_count,
        category=category
    )

    matches = db.find_similar_shapes(fingerprint, threshold, limit)

    return [
        {
            "shape_id": m.shape.id,
            "shape_name": m.shape.name,
            "similarity": round(m.similarity, 3),
            "match_details": m.match_details
        }
        for m in matches
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# API Endpoints - Shape Applicability
# ═══════════════════════════════════════════════════════════════════════════════

def _tier_to_name(tier: int) -> str:
    """Convert tier number to display name."""
    return {1: "Universal", 2: "Template-Specific", 3: "Unique"}.get(tier, "Unknown")


def _get_applicability_from_builder_config(builder_config: dict, shape_name: str = "", shape_id: str = "") -> ShapeApplicability:
    """Extract or auto-detect applicability from builder config."""
    if builder_config and 'applicability' in builder_config:
        return ShapeApplicability.from_dict(builder_config['applicability'])

    # Auto-detect based on shape info in builder config
    auto_shape_type = builder_config.get('auto_shape_type', '') if builder_config else ''
    source_template = builder_config.get('source_template', '') if builder_config else ''

    # If no auto_shape_type in config, try to infer from shape name or ID
    if not auto_shape_type:
        # Try shape name first (e.g., "Chevron" -> "CHEVRON")
        if shape_name:
            auto_shape_type = shape_name.upper().replace(' ', '_')
        # Or try shape ID (e.g., "builtin_chevron" -> "CHEVRON")
        elif shape_id and shape_id.startswith('builtin_'):
            auto_shape_type = shape_id.replace('builtin_', '').upper()

    return detect_shape_applicability(
        shape_type=builder_config.get('shape_type', '') if builder_config else '',
        auto_shape_type=auto_shape_type,
        source_template=source_template,
        is_custom=builder_config.get('is_custom', False) if builder_config else False
    )


@app.get("/api/shapes/{shape_id}/applicability", response_model=ShapeApplicabilityResponse)
async def get_shape_applicability(shape_id: str):
    """Get applicability information for a shape."""
    db = get_db()
    shape = db.get_shape(shape_id)

    if shape:
        # Get applicability from builder_config or auto-detect
        applicability = _get_applicability_from_builder_config(
            shape.builder_config,
            shape_name=shape.name or "",
            shape_id=shape_id
        )
    else:
        # Shape not in database - infer applicability from shape_id name
        applicability = _infer_applicability_from_id(shape_id)

    return ShapeApplicabilityResponse(
        tier=applicability.tier,
        tier_name=_tier_to_name(applicability.tier),
        allowed_templates=applicability.allowed_templates,
        disallowed_templates=applicability.disallowed_templates,
        preferred_templates=applicability.preferred_templates,
        orientation=applicability.orientation,
        min_count=applicability.min_count,
        max_count=applicability.max_count,
        source_template=applicability.source_template,
        user_classified=applicability.user_classified,
        auto_confidence=applicability.auto_confidence,
        data_types=getattr(applicability, 'data_types', ["free_text"]),
        suggested_data_type=getattr(applicability, 'suggested_data_type', ""),
        data_type_confidence=getattr(applicability, 'data_type_confidence', 0.0)
    )


def _infer_applicability_from_id(shape_id: str) -> ShapeApplicability:
    """Infer applicability from shape ID when shape isn't in database."""
    shape_id_lower = shape_id.lower()

    # Check for builtin shapes - these are typically universal
    if shape_id.startswith('builtin_'):
        shape_name = shape_id.replace('builtin_', '').upper()

        # Check if it's in the template mapping
        if shape_name in TEMPLATE_SHAPE_MAPPING:
            preferred, disallowed, orientation = TEMPLATE_SHAPE_MAPPING[shape_name]
            return ShapeApplicability(
                tier=2,
                preferred_templates=preferred.copy(),
                allowed_templates=preferred.copy(),
                disallowed_templates=disallowed.copy(),
                orientation=orientation,
                auto_confidence=0.85
            )

        # Check for arrow/chevron patterns
        if 'arrow' in shape_id_lower or 'chevron' in shape_id_lower:
            return ShapeApplicability(
                tier=2,
                preferred_templates=['process_horizontal', 'timeline'],
                allowed_templates=['process_horizontal', 'process_vertical', 'timeline', 'flowchart'],
                disallowed_templates=['funnel', 'pyramid'] if 'chevron' in shape_id_lower else [],
                orientation='horizontal' if 'right' in shape_id_lower or 'left' in shape_id_lower else 'any',
                auto_confidence=0.75
            )

        # Default builtin shapes are universal
        return ShapeApplicability(tier=1, auto_confidence=0.9)

    # Learned shapes - check name patterns
    if 'chevron' in shape_id_lower:
        return ShapeApplicability(
            tier=2,
            preferred_templates=['process_horizontal', 'chevron_process'],
            disallowed_templates=['funnel', 'pyramid'],
            orientation='horizontal',
            auto_confidence=0.8
        )

    if 'trapezoid' in shape_id_lower or 'funnel' in shape_id_lower:
        return ShapeApplicability(
            tier=2,
            preferred_templates=['funnel', 'pyramid'],
            disallowed_templates=['process_horizontal'],
            orientation='vertical',
            auto_confidence=0.8
        )

    # Default for learned shapes - tier 3 unique
    return ShapeApplicability(tier=3, auto_confidence=0.5)


@app.patch("/api/shapes/{shape_id}/applicability", response_model=ShapeApplicabilityResponse)
async def update_shape_applicability(shape_id: str, update: ShapeApplicabilityUpdate):
    """Update applicability classification for a shape (user override)."""
    db = get_db()
    shape = db.get_shape(shape_id)

    if not shape:
        raise HTTPException(status_code=404, detail="Shape not found")

    # Get current builder_config
    builder_config = shape.builder_config or {}

    # Get current applicability or create new
    if 'applicability' in builder_config:
        current = ShapeApplicability.from_dict(builder_config['applicability'])
    else:
        current = _get_applicability_from_builder_config(
            builder_config,
            shape_name=shape.name or "",
            shape_id=shape_id
        )

    # Apply updates
    if update.tier is not None:
        current.tier = update.tier
    if update.allowed_templates is not None:
        current.allowed_templates = update.allowed_templates
    if update.disallowed_templates is not None:
        current.disallowed_templates = update.disallowed_templates
    if update.preferred_templates is not None:
        current.preferred_templates = update.preferred_templates
    if update.orientation is not None:
        current.orientation = update.orientation
    if update.min_count is not None:
        current.min_count = update.min_count
    if update.max_count is not None:
        current.max_count = update.max_count
    if update.data_types is not None:
        current.data_types = update.data_types

    # Mark as user classified
    current.user_classified = True
    current.auto_confidence = 1.0

    # Save back to builder_config
    builder_config['applicability'] = current.to_dict()

    # Update in database
    conn = db._get_conn()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE shapes SET builder_config_json = ? WHERE id = ?",
            (json.dumps(builder_config), shape_id)
        )
        conn.commit()
    finally:
        conn.close()

    return ShapeApplicabilityResponse(
        tier=current.tier,
        tier_name=_tier_to_name(current.tier),
        allowed_templates=current.allowed_templates,
        disallowed_templates=current.disallowed_templates,
        preferred_templates=current.preferred_templates,
        orientation=current.orientation,
        min_count=current.min_count,
        max_count=current.max_count,
        source_template=current.source_template,
        user_classified=current.user_classified,
        auto_confidence=current.auto_confidence,
        data_types=getattr(current, 'data_types', ["free_text"]),
        suggested_data_type=getattr(current, 'suggested_data_type', ""),
        data_type_confidence=getattr(current, 'data_type_confidence', 0.0)
    )


@app.get("/api/shapes/compatible/{template_type}", response_model=List[ShapeWithApplicability])
async def get_compatible_shapes(
    template_type: str,
    min_compatibility: float = Query(0.5, ge=0, le=1),
    limit: int = Query(50, le=200)
):
    """Get shapes compatible with a specific template type."""
    db = get_db()
    conn = db._get_conn()

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM shapes ORDER BY created_at DESC LIMIT ?", (limit * 2,))

        shapes = []
        for row in cursor.fetchall():
            builder_config = json.loads(row['builder_config_json']) if row['builder_config_json'] else {}

            # Get applicability
            applicability = _get_applicability_from_builder_config(
                builder_config,
                shape_name=row['name'] or "",
                shape_id=row['id'] or ""
            )

            # Calculate compatibility score
            score = applicability.get_compatibility_score(template_type)

            if score >= min_compatibility:
                shapes.append(ShapeWithApplicability(
                    id=row['id'],
                    name=row['name'],
                    type=row['type'],
                    category=row['category'] or 'geometric',
                    auto_shape_type=builder_config.get('auto_shape_type'),
                    aspect_ratio=row['aspect_ratio'],
                    point_count=row['point_count'],
                    has_svg_path=bool(row['svg_path']),
                    fill_color=builder_config.get('fill_color'),
                    applicability=ShapeApplicabilityResponse(
                        tier=applicability.tier,
                        tier_name=_tier_to_name(applicability.tier),
                        allowed_templates=applicability.allowed_templates,
                        disallowed_templates=applicability.disallowed_templates,
                        preferred_templates=applicability.preferred_templates,
                        orientation=applicability.orientation,
                        min_count=applicability.min_count,
                        max_count=applicability.max_count,
                        source_template=applicability.source_template,
                        user_classified=applicability.user_classified,
                        auto_confidence=applicability.auto_confidence
                    ),
                    compatibility_score=score
                ))

        # Sort by compatibility score
        shapes.sort(key=lambda x: x.compatibility_score or 0, reverse=True)

        return shapes[:limit]

    finally:
        conn.close()


@app.get("/api/applicability/mappings")
async def get_applicability_mappings():
    """Get the shape applicability mappings for reference."""
    return {
        "universal_shapes": UNIVERSAL_SHAPES,
        "template_mappings": {
            shape: {
                "preferred_templates": mapping[0],
                "disallowed_templates": mapping[1],
                "orientation": mapping[2]
            }
            for shape, mapping in TEMPLATE_SHAPE_MAPPING.items()
        },
        "tiers": {
            1: {"name": "Universal", "description": "Works well on any infographic"},
            2: {"name": "Template-Specific", "description": "Works well on certain template categories"},
            3: {"name": "Unique", "description": "Learned from one specific design, only works there"}
        }
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Authentication Models
# ═══════════════════════════════════════════════════════════════════════════════

class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    id: int
    email: str
    name: str
    tier: str
    created_at: str
    slides_used_this_month: int
    tier_limits: Dict[str, Any]


class GenerateRequest(BaseModel):
    prompt: str
    color_palette: Optional[str] = "professional"
    template_type: Optional[str] = None
    # Learned template selection options
    template_id: Optional[str] = None  # Specific learned template ID to use
    selection_mode: Optional[str] = "semantic"  # 'semantic', 'random', 'newest', 'first'


class SlideInfo(BaseModel):
    """Info about a single slide in a deck."""
    index: int
    title: str
    template_type: str
    items: List[str]


class SlideValidationResult(BaseModel):
    """Validation result for a single slide."""
    slide_index: int
    final_score: float
    passed: bool
    attempts: int
    issues: Optional[List[str]] = None


class GenerateResponse(BaseModel):
    success: bool
    file_hash: str
    filename: str
    template_type: str
    title: str
    items: List[str]
    item_descriptions: Optional[List[str]] = None
    download_url: str
    slide_count: int
    usage: Dict[str, Any]
    ai_generated: bool = False
    is_deck: bool = False  # True if multi-slide deck
    slides: Optional[List[SlideInfo]] = None  # Slide details for decks
    # Quality validation results
    validation_results: Optional[List[SlideValidationResult]] = None
    overall_quality: Optional[float] = None
    all_slides_passed: Optional[bool] = None


# ═══════════════════════════════════════════════════════════════════════════════
# Authentication Helper
# ═══════════════════════════════════════════════════════════════════════════════

async def get_current_user(
    authorization: Optional[str] = Header(None),
    session_token: Optional[str] = Cookie(None)
) -> Optional[User]:
    """Get current user from session token."""
    token = None

    # Check Authorization header first
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    # Fall back to cookie
    elif session_token:
        token = session_token

    if not token:
        return None

    auth_db = get_auth_db()
    return auth_db.validate_session(token)


async def require_auth(
    authorization: Optional[str] = Header(None),
    session_token: Optional[str] = Cookie(None)
) -> User:
    """Require authentication."""
    user = await get_current_user(authorization, session_token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


async def require_admin(
    authorization: Optional[str] = Header(None),
    session_token: Optional[str] = Cookie(None)
) -> User:
    """Require admin authentication."""
    user = await require_auth(authorization, session_token)
    if user.tier != UserTier.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# ═══════════════════════════════════════════════════════════════════════════════
# Frontend Routes
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/")
async def root():
    """Serve the main frontend."""
    frontend_path = FRONTEND_DIR / "index.html"
    if frontend_path.exists():
        return FileResponse(str(frontend_path))
    # Fall back to dashboard
    index_path = DASHBOARD_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "InfographAI API", "docs": "/docs"}


@app.get("/admin")
async def admin_dashboard():
    """Serve the admin dashboard."""
    index_path = DASHBOARD_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    raise HTTPException(status_code=404, detail="Admin dashboard not found")


# ═══════════════════════════════════════════════════════════════════════════════
# Authentication Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/auth/register")
async def register(request: RegisterRequest):
    """Register a new user."""
    auth_db = get_auth_db()

    # Check if email already exists
    existing = auth_db.get_user_by_email(request.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    # Validate password
    if len(request.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    # Register user
    user = auth_db.register_user(
        email=request.email,
        password=request.password,
        name=request.name,
        tier=UserTier.FREE
    )

    if not user:
        raise HTTPException(status_code=500, detail="Registration failed")

    # Create session
    token = auth_db.create_session(user.id)

    response = JSONResponse({
        "success": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "tier": user.tier.value
        },
        "token": token
    })

    # Set cookie
    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        max_age=7 * 24 * 60 * 60,  # 7 days
        samesite="lax"
    )

    return response


@app.post("/api/auth/login")
async def login(request: LoginRequest):
    """Login user."""
    auth_db = get_auth_db()

    user = auth_db.authenticate(request.email, request.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Create session
    token = auth_db.create_session(user.id)

    # Get tier limits
    limits = TIER_LIMITS.get(user.tier, TIER_LIMITS[UserTier.FREE])

    response = JSONResponse({
        "success": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "tier": user.tier.value,
            "slides_used": user.slides_used_this_month,
            "tier_limits": limits
        },
        "token": token
    })

    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        max_age=7 * 24 * 60 * 60,
        samesite="lax"
    )

    return response


@app.post("/api/auth/logout")
async def logout(
    authorization: Optional[str] = Header(None),
    session_token: Optional[str] = Cookie(None)
):
    """Logout user."""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif session_token:
        token = session_token

    if token:
        auth_db = get_auth_db()
        auth_db.invalidate_session(token)

    response = JSONResponse({"success": True})
    response.delete_cookie("session_token")
    return response


@app.get("/api/auth/me", response_model=UserResponse)
async def get_me(user: User = Depends(require_auth)):
    """Get current user info."""
    limits = TIER_LIMITS.get(user.tier, TIER_LIMITS[UserTier.FREE])

    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        tier=user.tier.value,
        created_at=user.created_at,
        slides_used_this_month=user.slides_used_this_month,
        tier_limits=limits
    )


@app.get("/api/auth/usage")
async def get_usage(user: User = Depends(require_auth)):
    """Get user's usage statistics."""
    auth_db = get_auth_db()
    usage = auth_db.check_usage_limit(user.id)
    slides = auth_db.get_user_slides(user.id, limit=20)

    return {
        "usage": usage,
        "recent_slides": slides
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Slide Generation Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/generate", response_model=GenerateResponse)
async def generate_slides(request: GenerateRequest, user: User = Depends(require_auth)):
    """Generate slides from a prompt."""
    auth_db = get_auth_db()

    # Check usage limits
    usage = auth_db.check_usage_limit(user.id)
    if not usage["allowed"]:
        raise HTTPException(
            status_code=429,
            detail=f"Monthly slide limit reached ({usage['limit']} slides). Upgrade your plan for more."
        )

    # Generate slide (uses Claude AI if ANTHROPIC_API_KEY is set)
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    generator = SlideGenerator(str(OUTPUT_DIR), api_key=api_key)

    try:
        result = generator.generate(
            prompt=request.prompt,
            color_palette=request.color_palette or "professional",
            template_id=request.template_id,  # Specific template override
            selection_mode=request.selection_mode or "semantic",  # Template selection mode
            user_id=user.id  # For preference-based selection
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

    # Save to database
    slide_id = auth_db.save_generated_slide(
        user_id=user.id,
        prompt=request.prompt,
        template_type=result["template_type"],
        file_path=result["file_path"],
        slide_count=result["slide_count"]
    )

    # Get file hash for download URL
    slide_record = auth_db.get_user_slides(user.id, limit=1)[0]
    file_hash = slide_record["file_hash"]

    # Increment usage
    new_count = auth_db.increment_slide_usage(user.id, result["slide_count"])

    # Log usage
    auth_db.log_usage(user.id, "generate_slide", {
        "prompt": request.prompt,
        "template_type": result["template_type"],
        "slide_count": result["slide_count"]
    })

    # Get updated usage
    updated_usage = auth_db.check_usage_limit(user.id)

    # Build slide info for decks
    slides_info = None
    is_deck = result["slide_count"] > 1
    if is_deck and "slides" in result:
        slides_info = [
            SlideInfo(
                index=s["index"],
                title=s["title"],
                template_type=s["template_type"],
                items=s["items"]
            )
            for s in result["slides"]
        ]

    # Build validation results if present
    validation_results = None
    if "validation_results" in result and result["validation_results"]:
        validation_results = [
            SlideValidationResult(
                slide_index=v["slide_index"],
                final_score=v["final_score"],
                passed=v["passed"],
                attempts=v["attempts"],
                issues=v.get("issues")
            )
            for v in result["validation_results"]
        ]

    return GenerateResponse(
        success=True,
        file_hash=file_hash,
        filename=result["filename"],
        template_type=result["template_type"],
        title=result["title"],
        items=result["items"],
        item_descriptions=result.get("item_descriptions"),
        download_url=f"/api/download/{file_hash}",
        slide_count=result["slide_count"],
        usage=updated_usage,
        ai_generated=result.get("ai_generated", False),
        is_deck=is_deck,
        slides=slides_info,
        validation_results=validation_results,
        overall_quality=result.get("overall_quality"),
        all_slides_passed=result.get("all_slides_passed")
    )


@app.get("/api/download/{file_hash}")
async def download_slide(
    file_hash: str,
    user: User = Depends(require_auth)
):
    """Download a generated slide."""
    auth_db = get_auth_db()

    # Get slide record
    slide = auth_db.get_slide_by_hash(file_hash, user.id)
    if not slide:
        raise HTTPException(status_code=404, detail="Slide not found")

    file_path = Path(slide["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    # Log download
    auth_db.log_usage(user.id, "download_slide", {"file_hash": file_hash})

    return FileResponse(
        path=str(file_path),
        filename=file_path.name,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )


@app.get("/api/my-slides")
async def get_my_slides(
    limit: int = Query(50, le=100),
    user: User = Depends(require_auth)
):
    """Get user's generated slides."""
    auth_db = get_auth_db()
    slides = auth_db.get_user_slides(user.id, limit)

    return {"slides": slides}


# ═══════════════════════════════════════════════════════════════════════════════
# Preference Learning Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

class InteractionRequest(BaseModel):
    """Request to record a user interaction."""
    generation_id: int
    action: str  # 'accept', 'regenerate', 'download', 'modify'
    template_type: Optional[str] = None
    action_data: Optional[Dict[str, Any]] = None


class UserPreferencesResponse(BaseModel):
    """Response with user preferences."""
    user_id: int
    preferred_templates: List[Dict[str, Any]]
    avoided_templates: List[Dict[str, Any]]
    interaction_count: int
    confidence: float


@app.post("/api/interactions")
async def record_interaction(
    request: InteractionRequest,
    user: User = Depends(require_auth)
):
    """Record user interaction with generated content for preference learning."""
    auth_db = get_auth_db()

    # Validate action
    valid_actions = {'accept', 'regenerate', 'download', 'modify'}
    if request.action not in valid_actions:
        raise HTTPException(400, f"Invalid action. Must be one of: {valid_actions}")

    # Record the interaction
    auth_db.record_generation_interaction(
        user_id=user.id,
        generation_id=request.generation_id,
        action=request.action,
        template_type=request.template_type,
        action_data=json.dumps(request.action_data) if request.action_data else None
    )

    # Log for analytics
    auth_db.log_usage(user.id, f"interaction_{request.action}", {
        "generation_id": request.generation_id,
        "template_type": request.template_type
    })

    return {"success": True, "action": request.action}


@app.get("/api/preferences", response_model=UserPreferencesResponse)
async def get_user_preferences(
    user: User = Depends(require_auth)
):
    """Get current user's learned preferences."""
    auth_db = get_auth_db()

    # Get preference data
    preferred = auth_db.get_preferred_templates(user.id, min_score=0.6, limit=5)
    avoided = auth_db.get_avoided_templates(user.id, max_score=0.4, limit=5)
    interaction_count = auth_db.get_user_interaction_count(user.id)

    # Calculate confidence
    min_interactions = 5
    max_confidence_interactions = 25

    if interaction_count < min_interactions:
        confidence = 0.0
    else:
        progress = (interaction_count - min_interactions) / (max_confidence_interactions - min_interactions)
        confidence = min(1.0, 0.3 + progress * 0.7)

    return UserPreferencesResponse(
        user_id=user.id,
        preferred_templates=preferred,
        avoided_templates=avoided,
        interaction_count=interaction_count,
        confidence=confidence
    )


@app.get("/api/preferences/{user_id}", response_model=UserPreferencesResponse)
async def get_user_preferences_by_id(
    user_id: int,
    user: User = Depends(require_auth)
):
    """Get specific user's preferences (admin only or own preferences)."""
    if user.id != user_id and user.tier != UserTier.ADMIN:
        raise HTTPException(403, "Not authorized to view other users' preferences")

    auth_db = get_auth_db()

    preferred = auth_db.get_preferred_templates(user_id, min_score=0.6, limit=5)
    avoided = auth_db.get_avoided_templates(user_id, max_score=0.4, limit=5)
    interaction_count = auth_db.get_user_interaction_count(user_id)

    min_interactions = 5
    max_confidence_interactions = 25

    if interaction_count < min_interactions:
        confidence = 0.0
    else:
        progress = (interaction_count - min_interactions) / (max_confidence_interactions - min_interactions)
        confidence = min(1.0, 0.3 + progress * 0.7)

    return UserPreferencesResponse(
        user_id=user_id,
        preferred_templates=preferred,
        avoided_templates=avoided,
        interaction_count=interaction_count,
        confidence=confidence
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Admin Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/admin/users")
async def admin_list_users(
    limit: int = Query(100, le=500),
    offset: int = 0,
    user: User = Depends(require_admin)
):
    """List all users (admin only)."""
    auth_db = get_auth_db()
    users = auth_db.get_all_users(limit, offset)

    return {
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "name": u.name,
                "tier": u.tier.value,
                "created_at": u.created_at,
                "last_login": u.last_login,
                "slides_used": u.slides_used_this_month,
                "is_active": u.is_active
            }
            for u in users
        ]
    }


@app.patch("/api/admin/users/{user_id}/tier")
async def admin_update_tier(
    user_id: int,
    tier: str,
    admin: User = Depends(require_admin)
):
    """Update user tier (admin only)."""
    try:
        new_tier = UserTier(tier)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid tier: {tier}")

    auth_db = get_auth_db()
    success = auth_db.update_user_tier(user_id, new_tier)

    if not success:
        raise HTTPException(status_code=404, detail="User not found")

    return {"success": True, "new_tier": tier}


@app.get("/api/admin/stats")
async def admin_stats(user: User = Depends(require_admin)):
    """Get admin statistics."""
    auth_db = get_auth_db()
    conn = auth_db._get_conn()
    cursor = conn.cursor()

    # User counts by tier
    cursor.execute("""
        SELECT tier, COUNT(*) FROM users GROUP BY tier
    """)
    users_by_tier = dict(cursor.fetchall())

    # Total slides generated
    cursor.execute("SELECT COUNT(*), SUM(slide_count) FROM generated_slides")
    row = cursor.fetchone()
    total_generations = row[0] or 0
    total_slides = row[1] or 0

    # Recent activity
    cursor.execute("""
        SELECT COUNT(*) FROM users WHERE last_login > datetime('now', '-7 days')
    """)
    active_users_week = cursor.fetchone()[0]

    # Slides generated today
    cursor.execute("""
        SELECT COUNT(*) FROM generated_slides WHERE DATE(created_at) = DATE('now')
    """)
    slides_today = cursor.fetchone()[0]

    conn.close()

    return {
        "users_by_tier": users_by_tier,
        "total_users": sum(users_by_tier.values()),
        "total_generations": total_generations,
        "total_slides": total_slides,
        "active_users_week": active_users_week,
        "slides_today": slides_today
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Health Check
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    try:
        db = get_db()
        conn = db._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        conn.close()
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# Run Server
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
