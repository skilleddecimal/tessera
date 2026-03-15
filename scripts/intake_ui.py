#!/usr/bin/env python3
"""
Template Intake UI — Upload PPTX, auto-annotate, edit names, learn.

Usage:
    python intake_ui.py
    # Then open http://localhost:8100

Provides:
    - Upload PPTX template
    - Auto-annotate shapes with semantic names
    - Interactive SVG editor for reviewing/editing names
    - Apply annotations and run learning pipeline
    - View/download annotated SVG showing learned elements
    - View extraction summary (path ops, treatments, gradients, etc.)
"""

import io
import json
import os
import shutil
import sys
import tempfile
import traceback
import uuid
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).parent))

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

app = FastAPI(title="InfographAI Template Intake", version="2.0")

# Working directory for uploads
UPLOAD_DIR = Path(__file__).parent.parent / "data" / "intake"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Persistent store for annotation sessions (survives server restarts)
# Maps pptx_id -> { 'pptx_path': str, 'annotations': list, 'metadata': dict }
_SESSION_FILE = UPLOAD_DIR / "_sessions.json"

def _load_sessions():
    if _SESSION_FILE.exists():
        try:
            return json.loads(_SESSION_FILE.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}

def _save_sessions(sessions):
    _SESSION_FILE.write_text(json.dumps(sessions, ensure_ascii=False), encoding='utf-8')

_annotation_sessions = _load_sessions()


@app.get("/", response_class=HTMLResponse)
async def home():
    """Serve the intake UI."""
    return INTAKE_HTML


# =========================================================================
# Auto-Annotation Endpoints
# =========================================================================

@app.post("/api/annotate")
async def annotate_endpoint(
    file: UploadFile = File(...),
    template_type: str = Form("auto"),
):
    """Upload PPTX, return auto-annotations + interactive SVG."""
    if not file.filename.endswith('.pptx'):
        raise HTTPException(400, "File must be a .pptx file")

    # Save uploaded file
    pptx_id = uuid.uuid4().hex[:12]
    safe_name = file.filename.replace(" ", "_")
    pptx_path = UPLOAD_DIR / f"{pptx_id}_{safe_name}"
    with open(pptx_path, "wb") as f:
        content = await file.read()
        f.write(content)

    try:
        from auto_annotator import auto_annotate, export_interactive_svg, render_slide_to_png

        # Run auto-annotation
        result = auto_annotate(str(pptx_path), template_type)

        # Render slide to PNG for background image + extract shape positions
        png_path = UPLOAD_DIR / f"{pptx_id}_preview.png"
        has_bg, shape_positions = render_slide_to_png(str(pptx_path), str(png_path))
        bg_url = f"/api/slide-image/{pptx_id}" if has_bg else None

        # Generate interactive SVG
        svg_html = export_interactive_svg(
            str(pptx_path), result['annotations'], result,
            bg_image_url=bg_url, shape_positions=shape_positions)

        # Store session (persist shape_positions for SVG regeneration)
        _annotation_sessions[pptx_id] = {
            'pptx_path': str(pptx_path),
            'annotations': result['annotations'],
            'shape_positions': shape_positions,
            'metadata': {
                'template_type': result['template_type'],
                'stage_count': result['stage_count'],
                'layout_type': result['layout_type'],
                'item_keyword': result['item_keyword'],
            },
            'original_filename': safe_name,
        }
        _save_sessions(_annotation_sessions)

        return JSONResponse({
            "status": "ok",
            "pptx_id": pptx_id,
            "annotations": result['annotations'],
            "svg_html": svg_html,
            "template_type": result['template_type'],
            "stage_count": result['stage_count'],
            "layout_type": result['layout_type'],
            "item_keyword": result['item_keyword'],
        })

    except Exception as e:
        traceback.print_exc()
        return JSONResponse({
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        }, status_code=500)


@app.post("/api/annotate/update")
async def update_annotations(
    pptx_id: str = Form(...),
    annotations: str = Form(...),
):
    """Update annotation names (user edited in UI), return refreshed SVG."""
    if pptx_id not in _annotation_sessions:
        raise HTTPException(404, "Annotation session not found")

    try:
        from auto_annotator import export_interactive_svg

        session = _annotation_sessions[pptx_id]
        updated = json.loads(annotations)

        # Update session annotations
        session['annotations'] = updated
        _save_sessions(_annotation_sessions)

        # Check for existing background image + shape positions
        png_path = UPLOAD_DIR / f"{pptx_id}_preview.png"
        bg_url = f"/api/slide-image/{pptx_id}" if png_path.exists() else None
        sp = session.get('shape_positions', None)

        # Regenerate SVG
        svg_html = export_interactive_svg(
            session['pptx_path'], updated, session['metadata'],
            bg_image_url=bg_url, shape_positions=sp)

        return JSONResponse({
            "status": "ok",
            "svg_html": svg_html,
            "annotations": updated,
        })

    except Exception as e:
        traceback.print_exc()
        return JSONResponse({
            "status": "error",
            "error": str(e),
        }, status_code=500)


@app.post("/api/annotate/learn")
async def annotate_and_learn(
    pptx_id: str = Form(...),
    annotations: str = Form(...),
    pending_ops: str = Form("[]"),
    name: str = Form(""),
    template_type: str = Form("auto"),
):
    """Apply final annotations, execute pending ops (delete/group/ungroup), and run learning pipeline."""
    if pptx_id not in _annotation_sessions:
        raise HTTPException(404, "Annotation session not found")

    session = _annotation_sessions[pptx_id]
    pptx_path = session['pptx_path']

    try:
        from auto_annotator import apply_annotations, apply_shape_modifications
        from template_learner import learn_template
        from db_schema_v2 import get_db
        from slide_analyzer import (
            classify_elements as sa_classify,
            compute_metadata as sa_metadata,
            extract_theme_colors, export_svg,
        )
        from layout_descriptor import NS
        from pptx import Presentation

        updated_annotations = json.loads(annotations)
        ops = json.loads(pending_ops) if pending_ops else []

        # Apply annotations to a copy of the PPTX
        annotated_path = str(Path(pptx_path).with_suffix('.annotated.pptx'))
        apply_annotations(pptx_path, updated_annotations, annotated_path)

        # Apply pending shape modifications (delete/group/ungroup) to the annotated PPTX
        if ops:
            mod_count = apply_shape_modifications(annotated_path, ops, annotated_path)
            print(f"  Applied {mod_count} shape modifications")

        # Derive template name
        if not name:
            name = Path(session['original_filename']).stem.replace(" ", "_")

        # Resolve type
        resolved_type = template_type
        if resolved_type == 'auto':
            resolved_type = session['metadata'].get('template_type', 'funnel')

        # Run learning on the annotated copy
        template_id = learn_template(
            annotated_path,
            template_name=name,
            template_type=resolved_type,
            verbose=True,
        )

        # Generate SVG
        svg_path = Path(annotated_path).with_suffix('.learned.svg')
        prs = Presentation(annotated_path)
        slide = prs.slides[0]
        sp_tree = slide._element.find(
            '{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))
        theme_colors = extract_theme_colors(prs)

        # Reconstruct descriptor from just-learned template for authoritative classification
        db = get_db()
        elements = db.get_elements(template_id)
        template = db.get_template(template_id)
        _desc = None
        if template and template.layout_descriptor_json:
            try:
                from layout_descriptor import LayoutDescriptor
                _desc = LayoutDescriptor.from_dict(
                    json.loads(template.layout_descriptor_json))
            except Exception:
                pass

        sa_elements = sa_classify(sp_tree, theme_colors, verbose=False,
                                  descriptor=_desc)
        sa_meta = sa_metadata(sa_elements, descriptor=_desc)
        export_svg(sa_elements, sa_meta, theme_colors,
                   annotated_path, str(svg_path))

        # Build extraction summary
        summary = _build_summary(template, elements, sa_meta)

        # Check genome completeness (Phase 6)
        from template_learner import check_genome_completeness
        genome_status = check_genome_completeness(name)
        summary["genome"] = genome_status

        # Copy SVG to intake dir for serving
        svg_filename = f"{name}.learned.svg"
        svg_serve_path = UPLOAD_DIR / svg_filename
        shutil.copy2(str(svg_path), str(svg_serve_path))

        # Clean up session
        del _annotation_sessions[pptx_id]
        _save_sessions(_annotation_sessions)

        return JSONResponse({
            "status": "ok",
            "template_id": template_id,
            "svg_url": f"/api/svg/{svg_filename}",
            "summary": summary,
            "genome_status": genome_status,
        })

    except Exception as e:
        traceback.print_exc()
        return JSONResponse({
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        }, status_code=500)


# =========================================================================
# Genome Status Endpoint (Phase 6)
# =========================================================================

@app.get("/api/genome-status/{template_name}")
async def genome_status(template_name: str):
    """Check genome completeness for a learned template."""
    from template_learner import check_genome_completeness
    status = check_genome_completeness(template_name)
    return JSONResponse(status)


# =========================================================================
# Existing Endpoints (Learn Template, SVG, Templates list)
# =========================================================================

@app.post("/api/learn")
async def learn_template_endpoint(
    file: UploadFile = File(...),
    name: str = Form(""),
    template_type: str = Form("auto"),
):
    """Upload a PPTX, run the learning pipeline, return results."""
    if not file.filename.endswith('.pptx'):
        raise HTTPException(400, "File must be a .pptx file")

    # Save uploaded file
    safe_name = file.filename.replace(" ", "_")
    pptx_path = UPLOAD_DIR / safe_name
    with open(pptx_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # Derive template name
    if not name:
        name = pptx_path.stem.replace(" ", "_")

    # Run learning pipeline
    try:
        from template_learner import learn_template
        from db_schema_v2 import get_db
        from slide_analyzer import (
            classify_elements as sa_classify,
            compute_metadata as sa_metadata,
            extract_theme_colors, export_svg,
        )
        from layout_descriptor import find_parent_group, NS
        from pptx import Presentation
        from lxml import etree

        # Run learning
        template_id = learn_template(
            str(pptx_path),
            template_name=name,
            template_type=template_type if template_type != 'auto' else 'funnel',
            verbose=True,
        )

        # Generate SVG (may already exist from learning, but regenerate to be sure)
        svg_path = pptx_path.with_suffix('.learned.svg')
        prs = Presentation(str(pptx_path))
        slide = prs.slides[0]
        sp_tree = slide._element.find(
            '{%s}cSld/{%s}spTree' % (NS['p'], NS['p']))
        theme_colors = extract_theme_colors(prs)

        # Reconstruct descriptor from learned template for authoritative classification
        db = get_db()
        template = db.get_template(template_id)
        _desc = None
        if template and template.layout_descriptor_json:
            try:
                from layout_descriptor import LayoutDescriptor
                _desc = LayoutDescriptor.from_dict(
                    json.loads(template.layout_descriptor_json))
            except Exception:
                pass

        sa_elements = sa_classify(sp_tree, theme_colors, verbose=False,
                                  descriptor=_desc)
        sa_meta = sa_metadata(sa_elements, descriptor=_desc)
        export_svg(sa_elements, sa_meta, theme_colors,
                   str(pptx_path), str(svg_path))

        # Build extraction summary
        elements = db.get_elements(template_id)

        summary = _build_summary(template, elements, sa_meta)

        return JSONResponse({
            "status": "ok",
            "template_id": template_id,
            "svg_url": f"/api/svg/{safe_name.replace('.pptx', '.learned.svg')}",
            "summary": summary,
        })

    except Exception as e:
        traceback.print_exc()
        return JSONResponse({
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        }, status_code=500)


@app.get("/api/slide-image/{pptx_id}")
async def get_slide_image(pptx_id: str):
    """Serve a rendered slide PNG for SVG background."""
    png_path = UPLOAD_DIR / f"{pptx_id}_preview.png"
    if not png_path.exists():
        raise HTTPException(404, "Slide image not found")
    return FileResponse(png_path, media_type="image/png")


@app.get("/api/svg/{filename}")
async def get_svg(filename: str):
    """Serve a generated SVG file for inline viewing."""
    svg_path = UPLOAD_DIR / filename
    if not svg_path.exists():
        # Also check the data/ directory (learning writes SVGs next to the PPTX)
        alt_path = Path(__file__).parent.parent / "data" / filename
        if alt_path.exists():
            svg_path = alt_path
        else:
            raise HTTPException(404, "SVG not found")
    return FileResponse(svg_path, media_type="image/svg+xml")


@app.get("/api/svg/download/{filename}")
async def download_svg(filename: str):
    """Download a generated SVG file."""
    svg_path = UPLOAD_DIR / filename
    if not svg_path.exists():
        alt_path = Path(__file__).parent.parent / "data" / filename
        if alt_path.exists():
            svg_path = alt_path
        else:
            raise HTTPException(404, "SVG not found")
    return FileResponse(svg_path, media_type="image/svg+xml",
                        headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.get("/api/templates")
async def list_templates():
    """List all learned templates with summary."""
    from db_schema_v2 import get_db
    db = get_db()
    templates = db.list_templates()
    result = []
    for t in templates:
        elems = db.get_elements(t.id)
        result.append({
            "id": t.id,
            "name": t.name,
            "type": t.template_type,
            "stages": t.stage_count,
            "orientation": t.orientation,
            "elements": len(elems),
            "colors": t.color_palette[:5] if t.color_palette else [],
            "tags": t.tags or [],
        })
    return result


@app.delete("/api/templates/{template_id}")
async def delete_template_endpoint(template_id: str):
    """Delete a template and all associated data (DB records, PPTX, SVG)."""
    from db_schema_v2 import get_db
    db = get_db()

    # Get template info before deleting (for file cleanup)
    template = db.get_template(template_id)
    if template is None:
        raise HTTPException(404, f"Template '{template_id}' not found")

    # Delete from DB
    db.delete_template(template_id)

    # Clean up files: PPTX and SVG in intake directory
    deleted_files = []
    for f in UPLOAD_DIR.iterdir():
        stem = f.stem.replace('.learned', '')
        if stem == template.name or f.stem == template.name:
            f.unlink()
            deleted_files.append(f.name)
    # Also check data directory
    data_dir = Path(__file__).parent.parent / "data"
    for f in data_dir.iterdir():
        if not f.is_file():
            continue
        stem = f.stem.replace('.learned', '')
        if stem == template.name:
            f.unlink()
            deleted_files.append(f.name)

    return {"status": "deleted", "template_id": template_id,
            "name": template.name, "files_removed": deleted_files}


def _build_summary(template, elements, sa_meta):
    """Build a human-readable extraction summary."""
    summary = {
        "template": {
            "name": template.name,
            "type": template.template_type,
            "stages": template.stage_count,
            "orientation": template.orientation,
            "slide_size": f"{template.slide_width}x{template.slide_height} EMU",
            "colors": template.color_palette,
            "tags": template.tags,
        },
        "layout": {
            "type": sa_meta.layout_type if sa_meta else "unknown",
            "direction": sa_meta.flow_direction if sa_meta else "unknown",
            "class": sa_meta.template_class if sa_meta else "unknown",
        },
        "elements": {
            "total": len(elements),
            "by_category": {},
            "by_shape_type": {},
        },
        "enhanced_extraction": {
            "path_ops_extracted": 0,
            "total_ops": 0,
            "gradients_found": 0,
            "effects_found": 0,
            "borders_found": 0,
            "treatments": {},
            "presets_found": [],
            "offsets_computed": 0,
        },
        "elements_detail": [],
    }

    for e in elements:
        # Category counts
        cat = e.element_category or 'other'
        summary["elements"]["by_category"][cat] = \
            summary["elements"]["by_category"].get(cat, 0) + 1

        # Shape type counts
        st = e.shape_type or 'unknown'
        summary["elements"]["by_shape_type"][st] = \
            summary["elements"]["by_shape_type"].get(st, 0) + 1

        # Enhanced data analysis
        detail = {
            "name": e.semantic_name,
            "type": e.shape_type,
            "category": e.element_category,
            "stage": e.stage_index,
            "has_parent": e.parent_id is not None,
            "enhanced": {},
        }

        if e.path_data:
            try:
                pd = json.loads(e.path_data)

                if 'path_ops' in pd:
                    ops = sum(len(p.get('ops', [])) for p in pd['path_ops'])
                    summary["enhanced_extraction"]["path_ops_extracted"] += 1
                    summary["enhanced_extraction"]["total_ops"] += ops
                    detail["enhanced"]["path_ops"] = ops

                if 'gradient' in pd:
                    summary["enhanced_extraction"]["gradients_found"] += 1
                    g = pd['gradient']
                    detail["enhanced"]["gradient"] = {
                        "type": g.get("type"),
                        "stops": len(g.get("stops", [])),
                    }

                if 'effects' in pd:
                    summary["enhanced_extraction"]["effects_found"] += 1
                    detail["enhanced"]["effects"] = list(pd['effects'].keys())

                if 'border' in pd:
                    summary["enhanced_extraction"]["borders_found"] += 1
                    detail["enhanced"]["border"] = pd['border']

                if 'treatment_type' in pd:
                    tt = pd['treatment_type']
                    summary["enhanced_extraction"]["treatments"][tt] = \
                        summary["enhanced_extraction"]["treatments"].get(tt, 0) + 1
                    detail["enhanced"]["treatment"] = tt

                if 'preset_geom' in pd:
                    prst = pd['preset_geom']
                    if prst not in summary["enhanced_extraction"]["presets_found"]:
                        summary["enhanced_extraction"]["presets_found"].append(prst)
                    detail["enhanced"]["preset"] = prst

                if 'parent_offset' in pd:
                    summary["enhanced_extraction"]["offsets_computed"] += 1
                    detail["enhanced"]["offset"] = {
                        "x_ratio": round(pd['parent_offset']['x_ratio'], 3),
                        "y_ratio": round(pd['parent_offset']['y_ratio'], 3),
                    }

            except (json.JSONDecodeError, TypeError):
                pass

        if e.fill_angle:
            detail["enhanced"]["fill_angle"] = e.fill_angle
        if e.stroke_color or e.stroke_width:
            detail["enhanced"]["stroke"] = f"{e.stroke_color} / {e.stroke_width}pt"
        if e.rotation:
            detail["enhanced"]["rotation"] = e.rotation

        summary["elements_detail"].append(detail)

    return summary


# =============================================================================
# HTML UI
# =============================================================================

INTAKE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>InfographAI - Template Intake</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #f5f7fa; color: #333; }
  .header { background: #1a1a2e; color: #fff; padding: 20px 40px;
            display: flex; align-items: center; gap: 16px; }
  .header h1 { font-size: 22px; font-weight: 600; }
  .header span { color: #8b8ba3; font-size: 14px; }
  .main { max-width: 1400px; margin: 0 auto; padding: 24px 40px; }

  /* Tabs */
  .tab-bar { display: flex; gap: 0; margin-bottom: 24px; }
  .tab-btn { padding: 12px 28px; border: none; background: #e2e8f0; color: #475569;
             font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s;
             border-bottom: 3px solid transparent; }
  .tab-btn:first-child { border-radius: 8px 0 0 0; }
  .tab-btn:last-child { border-radius: 0 8px 0 0; }
  .tab-btn.active { background: #fff; color: #1a1a2e; border-bottom-color: #3b82f6; }
  .tab-btn:hover:not(.active) { background: #f1f5f9; }
  .tab-content { display: none; }
  .tab-content.active { display: block; }

  /* Upload Section */
  .upload-card { background: #fff; border-radius: 12px; padding: 32px;
                 box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 24px; }
  .upload-card h2 { font-size: 18px; margin-bottom: 16px; color: #1a1a2e; }
  .form-row { display: flex; gap: 16px; align-items: end; margin-bottom: 16px; flex-wrap: wrap; }
  .form-group { display: flex; flex-direction: column; gap: 6px; }
  .form-group label { font-size: 13px; font-weight: 500; color: #666; }
  .form-group input, .form-group select {
    padding: 8px 12px; border: 1px solid #ddd; border-radius: 6px;
    font-size: 14px; min-width: 200px; }
  .form-group input[type="file"] { padding: 6px; }
  .btn { padding: 10px 24px; border: none; border-radius: 6px; font-size: 14px;
         font-weight: 600; cursor: pointer; transition: all 0.2s; }
  .btn-primary { background: #3b82f6; color: #fff; }
  .btn-primary:hover { background: #2563eb; }
  .btn-primary:disabled { background: #93c5fd; cursor: not-allowed; }
  .btn-success { background: #10b981; color: #fff; }
  .btn-success:hover { background: #059669; }
  .btn-success:disabled { background: #6ee7b7; cursor: not-allowed; }
  .btn-download { background: #10b981; color: #fff; }
  .btn-download:hover { background: #059669; }
  .btn-secondary { background: #64748b; color: #fff; }
  .btn-secondary:hover { background: #475569; }
  .btn-sm { padding: 5px 12px; font-size: 12px; }

  /* Status */
  .status { padding: 12px 16px; border-radius: 8px; margin-top: 12px;
            font-size: 14px; display: none; }
  .status.loading { display: block; background: #eff6ff; color: #1d4ed8;
                    border: 1px solid #bfdbfe; }
  .status.success { display: block; background: #ecfdf5; color: #065f46;
                    border: 1px solid #a7f3d0; }
  .status.error { display: block; background: #fef2f2; color: #991b1b;
                  border: 1px solid #fecaca; }

  /* Results Layout */
  .results { display: grid; grid-template-columns: 1fr 1fr; gap: 24px;
             margin-top: 24px; }
  @media (max-width: 1000px) { .results { grid-template-columns: 1fr; } }

  /* SVG Preview */
  .svg-panel { background: #fff; border-radius: 12px; padding: 24px;
               box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
  .svg-panel h3 { font-size: 16px; margin-bottom: 12px; color: #1a1a2e;
                  display: flex; justify-content: space-between; align-items: center; }
  .svg-container { border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden;
                   background: #fafafa; }
  .svg-container iframe { width: 100%; height: 550px; border: none; }

  /* Summary Panel */
  .summary-panel { background: #fff; border-radius: 12px; padding: 24px;
                   box-shadow: 0 1px 3px rgba(0,0,0,0.1); overflow-y: auto; max-height: 700px; }
  .summary-panel h3 { font-size: 16px; margin-bottom: 12px; color: #1a1a2e; }
  .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 20px; }
  .stat-box { background: #f8fafc; border-radius: 8px; padding: 12px; text-align: center; }
  .stat-box .value { font-size: 28px; font-weight: 700; color: #1a1a2e; }
  .stat-box .label { font-size: 12px; color: #64748b; margin-top: 4px; }

  .section { margin-bottom: 16px; }
  .section h4 { font-size: 14px; font-weight: 600; color: #475569; margin-bottom: 8px;
                border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }
  .tag { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px;
         margin: 2px; font-weight: 500; }
  .tag-blue { background: #dbeafe; color: #1e40af; }
  .tag-green { background: #dcfce7; color: #166534; }
  .tag-purple { background: #f3e8ff; color: #6b21a8; }
  .tag-amber { background: #fef3c7; color: #92400e; }
  .tag-red { background: #fee2e2; color: #991b1b; }
  .tag-teal { background: #ccfbf1; color: #115e59; }

  table.detail { width: 100%; border-collapse: collapse; font-size: 12px; }
  table.detail th { text-align: left; padding: 6px 8px; background: #f1f5f9;
                    color: #475569; font-weight: 600; }
  table.detail td { padding: 5px 8px; border-bottom: 1px solid #f1f5f9; }
  table.detail tr:hover { background: #f8fafc; }

  .color-swatch { display: inline-block; width: 16px; height: 16px; border-radius: 3px;
                  border: 1px solid #ddd; vertical-align: middle; margin-right: 4px; }

  /* Templates list */
  .templates-card { background: #fff; border-radius: 12px; padding: 24px;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-top: 24px; }
  .templates-card h2 { font-size: 18px; margin-bottom: 16px; color: #1a1a2e; }
  .tpl-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
              gap: 12px; }
  .tpl-item { border: 1px solid #e5e7eb; border-radius: 8px; padding: 14px;
              transition: border-color 0.2s; }
  .tpl-item:hover { border-color: #3b82f6; }
  .tpl-item .tpl-name { font-weight: 600; font-size: 14px; }
  .tpl-item .tpl-meta { font-size: 12px; color: #64748b; margin-top: 4px; }

  .spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid #bfdbfe;
             border-top-color: #3b82f6; border-radius: 50%;
             animation: spin 0.8s linear infinite; margin-right: 8px; vertical-align: middle; }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* ========== Annotation Editor Styles ========== */
  .anno-editor { display: none; margin-top: 24px; }
  .anno-editor.active { display: grid; grid-template-columns: 1fr 420px; gap: 24px; }
  @media (max-width: 1100px) { .anno-editor.active { grid-template-columns: 1fr; } }

  .anno-svg-panel { background: #1a1a2e; border-radius: 12px; padding: 16px;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1); position: relative; }
  .anno-svg-panel h3 { font-size: 14px; color: #8b8ba3; margin-bottom: 8px;
                       display: flex; justify-content: space-between; align-items: center; }
  .anno-svg-wrap { border-radius: 8px; overflow: hidden; background: #1a1a2e;
                   position: relative; }
  .anno-svg-wrap svg { width: 100%; height: auto; display: block; }

  /* SVG shape hover/selection */
  .anno-shape { transition: opacity 0.15s, stroke-width 0.15s; }
  .anno-shape:hover { opacity: 1 !important; stroke-width: 3px !important;
                      filter: brightness(1.2); cursor: pointer; }
  .anno-shape.selected { opacity: 1 !important; stroke-width: 3px !important;
                         stroke: #3b82f6 !important; fill: rgba(59,130,246,0.2) !important;
                         stroke-dasharray: none !important;
                         filter: drop-shadow(0 0 8px rgba(59,130,246,0.9));
                         animation: pulse-shape 1s ease-in-out 3; }
  .anno-svg-wrap.has-selection .anno-shape:not(.selected) { opacity: 0.25 !important; }
  .anno-svg-wrap.has-selection .anno-shape:not(.selected):hover { opacity: 0.7 !important; }
  @keyframes pulse-shape {
    0%, 100% { filter: drop-shadow(0 0 8px rgba(59,130,246,0.9)); }
    50% { filter: drop-shadow(0 0 18px rgba(59,130,246,1)) drop-shadow(0 0 30px rgba(59,130,246,0.5)); }
  }

  /* Tooltip */
  .anno-tooltip { position: absolute; background: #1e293b; color: #e2e8f0;
                  padding: 8px 12px; border-radius: 6px; font-size: 12px;
                  pointer-events: none; z-index: 100; max-width: 280px;
                  box-shadow: 0 4px 12px rgba(0,0,0,0.3); display: none;
                  line-height: 1.5; }
  .anno-tooltip .tt-label { font-weight: 600; color: #fff; }
  .anno-tooltip .tt-current { color: #94a3b8; font-size: 11px; }
  .anno-tooltip .tt-cat { font-size: 10px; margin-top: 2px; }

  /* Shape list panel */
  .anno-list-panel { background: #fff; border-radius: 12px; padding: 20px;
                     box-shadow: 0 1px 3px rgba(0,0,0,0.1);
                     max-height: 700px; overflow-y: auto; display: flex;
                     flex-direction: column; }
  .anno-list-panel h3 { font-size: 16px; margin-bottom: 4px; color: #1a1a2e; }
  .anno-list-header { display: flex; justify-content: space-between; align-items: center;
                      margin-bottom: 12px; flex-wrap: wrap; gap: 8px; }
  .anno-list-header .counts { font-size: 12px; color: #64748b; }

  /* Category filter pills */
  .cat-filters { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 12px; }
  .cat-pill { padding: 3px 10px; border-radius: 12px; font-size: 11px; font-weight: 600;
              border: 1px solid #e2e8f0; cursor: pointer; transition: all 0.15s; }
  .cat-pill.active { color: #fff; }
  .cat-pill[data-cat="structural"] { --cat-color: #E74C3C; }
  .cat-pill[data-cat="content"] { --cat-color: #3498DB; }
  .cat-pill[data-cat="visual"] { --cat-color: #27AE60; }
  .cat-pill[data-cat="decorative"] { --cat-color: #95A5A6; }
  .cat-pill[data-cat="contextual"] { --cat-color: #1ABC9C; }
  .cat-pill[data-cat="other"] { --cat-color: #8E44AD; }
  .cat-pill[data-cat="all"] { --cat-color: #64748b; }
  .cat-pill.active { background: var(--cat-color); border-color: var(--cat-color); }
  .cat-pill:not(.active) { color: var(--cat-color); }
  .cat-pill:hover:not(.active) { background: #f8fafc; }

  .anno-list { flex: 1; overflow-y: auto; }

  .anno-item { display: flex; align-items: center; gap: 8px; padding: 8px 10px;
               border: 1px solid #f1f5f9; border-radius: 6px; margin-bottom: 4px;
               transition: all 0.15s; cursor: pointer; }
  .anno-item:hover { border-color: #bfdbfe; background: #f8fafc; }
  .anno-item.selected { border-color: #3b82f6; background: #eff6ff;
                        box-shadow: 0 0 0 2px rgba(59,130,246,0.3);
                        font-weight: 600; }
  .anno-item.editing { border-color: #f59e0b; background: #fffbeb; }
  .anno-item .cat-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
  .anno-item .cat-dot[data-cat="structural"] { background: #E74C3C; }
  .anno-item .cat-dot[data-cat="content"] { background: #3498DB; }
  .anno-item .cat-dot[data-cat="visual"] { background: #27AE60; }
  .anno-item .cat-dot[data-cat="decorative"] { background: #95A5A6; }
  .anno-item .cat-dot[data-cat="contextual"] { background: #1ABC9C; }
  .anno-item .cat-dot[data-cat="other"] { background: #8E44AD; }
  .anno-item .anno-name { flex: 1; font-size: 13px; font-weight: 500; }
  .anno-item .anno-name input { width: 100%; padding: 3px 6px; border: 1px solid #fbbf24;
                                 border-radius: 4px; font-size: 13px; font-weight: 500;
                                 outline: none; }
  .anno-item .anno-name input:focus { border-color: #3b82f6; box-shadow: 0 0 0 2px rgba(59,130,246,0.2); }
  .anno-item .anno-conf { font-size: 10px; color: #94a3b8; width: 32px; text-align: right; }
  .anno-item .anno-stage { font-size: 10px; color: #64748b; background: #f1f5f9;
                           padding: 1px 6px; border-radius: 8px; }
  .anno-item .anno-edit-btn { background: none; border: none; cursor: pointer;
                              font-size: 14px; color: #94a3b8; padding: 2px; }
  .anno-item .anno-edit-btn:hover { color: #3b82f6; }

  /* Multi-select checkbox */
  .anno-item .anno-check { width: 14px; height: 14px; flex-shrink: 0; accent-color: #3b82f6;
                           cursor: pointer; margin: 0; }
  .anno-item.multi-selected { border-color: #f59e0b; background: #fffbeb; }

  /* Shape toolbar */
  .anno-toolbar { display: flex; gap: 6px; margin-bottom: 10px; flex-wrap: wrap;
                  align-items: center; }
  .anno-toolbar .toolbar-btn { padding: 4px 12px; border: 1px solid #e2e8f0; border-radius: 5px;
                                font-size: 12px; font-weight: 600; cursor: pointer;
                                background: #fff; transition: all 0.15s; display: flex;
                                align-items: center; gap: 4px; }
  .anno-toolbar .toolbar-btn:hover:not(:disabled) { border-color: #3b82f6; background: #eff6ff; }
  .anno-toolbar .toolbar-btn:disabled { opacity: 0.4; cursor: not-allowed; }
  .anno-toolbar .toolbar-btn.danger { color: #dc2626; }
  .anno-toolbar .toolbar-btn.danger:hover:not(:disabled) { border-color: #dc2626; background: #fef2f2; }
  .anno-toolbar .toolbar-sep { width: 1px; height: 20px; background: #e2e8f0; }
  .anno-toolbar .select-count { font-size: 11px; color: #64748b; margin-left: 4px; }

  /* Learn button row */
  .anno-actions { margin-top: 16px; padding-top: 12px; border-top: 1px solid #e2e8f0;
                  display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
  .anno-actions .form-group { min-width: 140px; }
  .anno-actions .form-group input, .anno-actions .form-group select {
    min-width: 140px; padding: 6px 10px; font-size: 13px; }

  /* Category legend in SVG panel */
  .cat-legend { display: flex; gap: 12px; flex-wrap: wrap; margin-top: 8px; }
  .cat-legend-item { display: flex; align-items: center; gap: 4px; font-size: 11px; color: #8b8ba3; }
  .cat-legend-dot { width: 10px; height: 10px; border-radius: 2px; }
</style>
</head>
<body>

<div class="header">
  <h1>InfographAI Template Intake</h1>
  <span>Upload PPTX &rarr; Auto-Annotate &rarr; Edit &rarr; Learn</span>
</div>

<div class="main">
  <!-- Tab Navigation -->
  <div class="tab-bar">
    <button class="tab-btn active" data-tab="annotate">Auto-Annotate</button>
    <button class="tab-btn" data-tab="learn">Direct Learn</button>
  </div>

  <!-- ==================== TAB 1: Auto-Annotate ==================== -->
  <div class="tab-content active" id="tab-annotate">
    <div class="upload-card">
      <h2>Auto-Annotate Template</h2>
      <p style="font-size:13px; color:#64748b; margin-bottom:14px;">
        Upload a PPTX file. The system will auto-detect shapes and suggest semantic names.
        You can edit any name before learning.
      </p>
      <form id="annotateForm">
        <div class="form-row">
          <div class="form-group">
            <label>PPTX File</label>
            <input type="file" id="annoFileInput" accept=".pptx" required>
          </div>
          <div class="form-group">
            <label>Template Type</label>
            <select id="annoTypeInput">
              <option value="auto">Auto-detect</option>
              <option value="funnel">Funnel</option>
              <option value="timeline">Timeline</option>
              <option value="cycle">Cycle</option>
              <option value="process">Process</option>
              <option value="comparison">Comparison</option>
              <option value="hierarchy">Hierarchy</option>
              <option value="grid">Grid</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary" id="annoSubmitBtn">
            Auto-Annotate
          </button>
        </div>
      </form>
      <div class="status" id="annoStatusBar"></div>
    </div>

    <!-- Annotation Editor (hidden until annotation completes) -->
    <div class="anno-editor" id="annoEditor">
      <!-- Left: Interactive SVG -->
      <div class="anno-svg-panel">
        <h3>
          <span>Interactive Shape Map</span>
          <span id="annoDetectedInfo" style="font-size:12px;"></span>
        </h3>
        <div class="anno-svg-wrap" id="annoSvgWrap">
          <!-- SVG injected here -->
        </div>
        <div class="anno-tooltip" id="annoTooltip"></div>
        <div class="cat-legend">
          <div class="cat-legend-item"><div class="cat-legend-dot" style="background:#E74C3C"></div>Structural</div>
          <div class="cat-legend-item"><div class="cat-legend-dot" style="background:#3498DB"></div>Content</div>
          <div class="cat-legend-item"><div class="cat-legend-dot" style="background:#27AE60"></div>Visual</div>
          <div class="cat-legend-item"><div class="cat-legend-dot" style="background:#95A5A6"></div>Decorative</div>
          <div class="cat-legend-item"><div class="cat-legend-dot" style="background:#1ABC9C"></div>Contextual</div>
        </div>
      </div>

      <!-- Right: Shape list -->
      <div class="anno-list-panel">
        <div class="anno-list-header">
          <div>
            <h3>Shape Annotations</h3>
            <div class="counts" id="annoCounts"></div>
          </div>
        </div>
        <div class="cat-filters" id="annoCatFilters">
          <span class="cat-pill active" data-cat="all">All</span>
          <span class="cat-pill" data-cat="structural">Structural</span>
          <span class="cat-pill" data-cat="content">Content</span>
          <span class="cat-pill" data-cat="visual">Visual</span>
          <span class="cat-pill" data-cat="decorative">Decorative</span>
          <span class="cat-pill" data-cat="contextual">Contextual</span>
        </div>
        <div class="anno-toolbar" id="annoToolbar">
          <button class="toolbar-btn" id="tbSelectAll" onclick="toggleSelectAll()" title="Select/deselect all visible">
            <input type="checkbox" style="pointer-events:none; margin:0;" id="tbSelectAllCb"> All
          </button>
          <div class="toolbar-sep"></div>
          <button class="toolbar-btn danger" id="tbDelete" disabled onclick="deleteSelected()" title="Delete selected shapes">
            &#128465; Delete
          </button>
          <button class="toolbar-btn" id="tbGroup" disabled onclick="groupSelected()" title="Group selected shapes into one group">
            &#128193; Group
          </button>
          <button class="toolbar-btn" id="tbUngroup" disabled onclick="ungroupSelected()" title="Ungroup selected group into children">
            &#128194; Ungroup
          </button>
          <span class="select-count" id="tbSelectCount"></span>
        </div>
        <div class="anno-list" id="annoList">
          <!-- Items rendered by JS -->
        </div>
        <div class="anno-actions">
          <div class="form-group">
            <label>Template Name</label>
            <input type="text" id="annoNameInput" placeholder="auto from filename">
          </div>
          <div class="form-group">
            <label>Type</label>
            <select id="annoLearnTypeInput">
              <option value="auto">Auto</option>
              <option value="funnel">Funnel</option>
              <option value="timeline">Timeline</option>
              <option value="cycle">Cycle</option>
              <option value="process">Process</option>
              <option value="comparison">Comparison</option>
              <option value="hierarchy">Hierarchy</option>
              <option value="grid">Grid</option>
            </select>
          </div>
          <button class="btn btn-success" id="annoLearnBtn" disabled>
            Apply &amp; Learn
          </button>
        </div>
      </div>
    </div>

    <!-- Learn Results (shown after Apply & Learn) -->
    <div class="results" id="annoResults" style="display:none;">
      <div class="svg-panel">
        <h3>
          <span>Learned SVG Preview</span>
          <a id="annoDownloadBtn" class="btn btn-download" style="display:none;text-decoration:none;">
            Download SVG
          </a>
        </h3>
        <div class="svg-container" id="annoSvgContainer"></div>
      </div>
      <div class="summary-panel" id="annoSummaryPanel"></div>
    </div>
  </div>

  <!-- ==================== TAB 2: Direct Learn ==================== -->
  <div class="tab-content" id="tab-learn">
    <div class="upload-card">
      <h2>Direct Learn Template</h2>
      <p style="font-size:13px; color:#64748b; margin-bottom:14px;">
        Upload a pre-annotated PPTX (shapes already named) and learn directly.
      </p>
      <form id="uploadForm">
        <div class="form-row">
          <div class="form-group">
            <label>PPTX File</label>
            <input type="file" id="fileInput" accept=".pptx" required>
          </div>
          <div class="form-group">
            <label>Template Name (optional)</label>
            <input type="text" id="nameInput" placeholder="auto-detected from filename">
          </div>
          <div class="form-group">
            <label>Template Type</label>
            <select id="typeInput">
              <option value="auto">Auto-detect</option>
              <option value="funnel">Funnel</option>
              <option value="timeline">Timeline</option>
              <option value="cycle">Cycle</option>
              <option value="process">Process</option>
              <option value="comparison">Comparison</option>
              <option value="hierarchy">Hierarchy</option>
              <option value="grid">Grid</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary" id="submitBtn">
            Learn Template
          </button>
        </div>
      </form>
      <div class="status" id="statusBar"></div>
    </div>

    <!-- Results -->
    <div class="results" id="results" style="display:none;">
      <div class="svg-panel">
        <h3>
          <span>Annotated SVG Preview</span>
          <a id="downloadBtn" class="btn btn-download" style="display:none; text-decoration:none;">
            Download SVG
          </a>
        </h3>
        <div class="svg-container" id="svgContainer"></div>
      </div>
      <div class="summary-panel" id="summaryPanel"></div>
    </div>
  </div>

  <!-- Existing Templates (shown in both tabs) -->
  <div class="templates-card">
    <h2>Learned Templates <span id="tplCount" style="font-size:14px;color:#64748b;font-weight:400;"></span></h2>
    <div id="tplTypeBreakdown" style="margin-bottom:14px;"></div>
    <div class="tpl-grid" id="templatesList">
      <div style="color: #94a3b8; font-style: italic;">Loading...</div>
    </div>
  </div>
</div>

<script>
// =============================================================================
// Tab switching
// =============================================================================
document.querySelectorAll('.tab-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  });
});

// =============================================================================
// State for annotation editor
// =============================================================================
let annoState = {
  pptxId: null,
  annotations: [],
  selectedShapeId: null,
  editingShapeId: null,
  filterCat: 'all',
  multiSelected: new Set(),       // shape_id strings for multi-select
  pendingOps: [],                 // {op: 'delete'|'group'|'ungroup', shape_ids: [...], group_name: ''}
};

// =============================================================================
// Auto-Annotate Form
// =============================================================================
const annoForm = document.getElementById('annotateForm');
const annoStatusBar = document.getElementById('annoStatusBar');
const annoSubmitBtn = document.getElementById('annoSubmitBtn');
const annoEditor = document.getElementById('annoEditor');
const annoSvgWrap = document.getElementById('annoSvgWrap');
const annoTooltip = document.getElementById('annoTooltip');
const annoList = document.getElementById('annoList');
const annoLearnBtn = document.getElementById('annoLearnBtn');

annoForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const file = document.getElementById('annoFileInput').files[0];
  if (!file) return;

  const type = document.getElementById('annoTypeInput').value;

  annoStatusBar.className = 'status loading';
  annoStatusBar.innerHTML = '<span class="spinner"></span> Analyzing shapes...';
  annoSubmitBtn.disabled = true;
  annoEditor.classList.remove('active');
  document.getElementById('annoResults').style.display = 'none';

  const formData = new FormData();
  formData.append('file', file);
  formData.append('template_type', type);

  try {
    const resp = await fetch('/api/annotate', { method: 'POST', body: formData });
    const data = await resp.json();

    if (data.status === 'ok') {
      annoStatusBar.className = 'status success';
      annoStatusBar.textContent = `Found ${data.annotations.length} shapes, ${data.stage_count} stages (${data.layout_type}, ${data.template_type})`;

      annoState.pptxId = data.pptx_id;
      annoState.annotations = data.annotations;
      annoState.selectedShapeId = null;
      annoState.multiSelected = new Set();
      annoState.pendingOps = [];

      // Set detected info
      document.getElementById('annoDetectedInfo').textContent =
        `${data.stage_count} stages | ${data.layout_type} | ${data.item_keyword}`;

      // Inject SVG
      annoSvgWrap.innerHTML = data.svg_html;

      // Set up SVG interactivity
      setupSvgInteractivity();

      // Render annotation list
      renderAnnoList();

      // Show the editor
      annoEditor.classList.add('active');
      annoLearnBtn.disabled = false;

      // Set type in learn dropdown
      document.getElementById('annoLearnTypeInput').value = data.template_type || 'auto';
    } else {
      annoStatusBar.className = 'status error';
      annoStatusBar.innerHTML = `<strong>Error:</strong> ${data.error}<br><pre style="font-size:11px;margin-top:8px;max-height:200px;overflow:auto;">${data.traceback || ''}</pre>`;
    }
  } catch (err) {
    annoStatusBar.className = 'status error';
    annoStatusBar.textContent = `Network error: ${err.message}`;
  } finally {
    annoSubmitBtn.disabled = false;
  }
});

// =============================================================================
// SVG Interactivity
// =============================================================================
function setupSvgInteractivity() {
  const shapes = annoSvgWrap.querySelectorAll('.anno-shape');
  shapes.forEach(shape => {
    shape.addEventListener('click', (e) => {
      e.stopPropagation();
      const sid = shape.getAttribute('data-shape-id');
      selectShape(sid);
    });

    shape.addEventListener('mouseenter', (e) => {
      const sid = shape.getAttribute('data-shape-id');
      const ann = annoState.annotations.find(a => String(a.shape_id) === sid);
      if (!ann) return;

      const catColors = {
        structural: '#E74C3C', content: '#3498DB', visual: '#27AE60',
        decorative: '#95A5A6', contextual: '#1ABC9C', other: '#8E44AD'
      };
      annoTooltip.innerHTML =
        `<div class="tt-label">${escapeHtml(ann.suggested_name)}</div>` +
        (ann.current_name ? `<div class="tt-current">was: ${escapeHtml(ann.current_name)}</div>` : '') +
        `<div class="tt-cat"><span style="color:${catColors[ann.category] || '#888'}">${ann.category}</span>` +
        ` | conf: ${Math.round(ann.confidence * 100)}%` +
        (ann.stage_index >= 0 ? ` | stage ${ann.stage_index + 1}` : '') +
        `</div>`;
      annoTooltip.style.display = 'block';
    });

    shape.addEventListener('mousemove', (e) => {
      const rect = annoSvgWrap.getBoundingClientRect();
      let tx = e.clientX - rect.left + 12;
      let ty = e.clientY - rect.top - 10;
      // Keep tooltip in bounds
      if (tx + 260 > rect.width) tx = e.clientX - rect.left - 270;
      if (ty < 0) ty = 10;
      annoTooltip.style.left = tx + 'px';
      annoTooltip.style.top = ty + 'px';
    });

    shape.addEventListener('mouseleave', () => {
      annoTooltip.style.display = 'none';
    });
  });

  // Click on SVG background deselects
  annoSvgWrap.addEventListener('click', (e) => {
    if (e.target === annoSvgWrap || e.target.tagName === 'svg' || e.target.tagName === 'image' || (e.target.tagName === 'rect' && !e.target.classList.contains('anno-shape'))) {
      selectShape(null);
    }
  });
}

function selectShape(shapeId) {
  annoState.selectedShapeId = shapeId;

  // Toggle dim-others mode on SVG wrapper
  annoSvgWrap.classList.toggle('has-selection', !!shapeId);

  // Update SVG highlights
  annoSvgWrap.querySelectorAll('.anno-shape').forEach(s => {
    const match = s.getAttribute('data-shape-id') === shapeId;
    s.classList.toggle('selected', match);
    // Re-trigger pulse animation by cloning
    if (match) {
      s.style.animation = 'none';
      s.offsetHeight; // force reflow
      s.style.animation = '';
    }
  });

  // Update list highlights and scroll
  annoList.querySelectorAll('.anno-item').forEach(item => {
    const isSel = item.dataset.shapeId === shapeId;
    item.classList.toggle('selected', isSel);
    if (isSel) item.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  });

  // Scroll SVG shape into view in the SVG panel
  if (shapeId) {
    const svgEl = annoSvgWrap.querySelector(`.anno-shape[data-shape-id="${shapeId}"]`);
    if (svgEl) svgEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
}

// =============================================================================
// Annotation List Rendering
// =============================================================================
function renderAnnoList() {
  const filter = annoState.filterCat;
  const anns = annoState.annotations.filter(a =>
    filter === 'all' || a.category === filter);

  // Update counts
  const cats = {};
  annoState.annotations.forEach(a => { cats[a.category] = (cats[a.category] || 0) + 1; });
  document.getElementById('annoCounts').textContent =
    `${annoState.annotations.length} shapes total`;

  // Render items
  annoList.innerHTML = anns.map(ann => {
    const sid = String(ann.shape_id);
    const isEditing = annoState.editingShapeId === sid;
    const isSelected = annoState.selectedShapeId === sid;
    const isMulti = annoState.multiSelected.has(sid);
    const depthPad = (ann.depth || 0) * 12;
    const isGroup = ann.xml_tag === 'grpSp';
    return `
      <div class="anno-item ${isSelected ? 'selected' : ''} ${isEditing ? 'editing' : ''} ${isMulti ? 'multi-selected' : ''}"
           data-shape-id="${sid}" style="padding-left:${10 + depthPad}px">
        <input type="checkbox" class="anno-check" ${isMulti ? 'checked' : ''}
               onclick="event.stopPropagation(); toggleMultiSelect('${sid}')"
               data-shape-id="${sid}">
        <div class="cat-dot" data-cat="${ann.category}"></div>
        ${isGroup ? '<span style="font-size:10px;color:#94a3b8;margin-right:2px;" title="Group">&#128193;</span>' : ''}
        <div class="anno-name">
          ${isEditing
            ? `<input type="text" value="${escapeHtml(ann.suggested_name)}"
                      data-shape-id="${sid}"
                      onkeydown="handleNameKeydown(event, '${sid}')"
                      onblur="commitNameEdit('${sid}', this.value)">`
            : escapeHtml(ann.suggested_name)}
        </div>
        ${ann.stage_index >= 0 ? `<span class="anno-stage">S${ann.stage_index + 1}</span>` : ''}
        <span class="anno-conf">${Math.round(ann.confidence * 100)}%</span>
        <button class="anno-edit-btn" onclick="event.stopPropagation(); startEditing('${sid}')"
                title="Edit name">&#9998;</button>
      </div>
    `;
  }).join('');

  // Item click handlers
  annoList.querySelectorAll('.anno-item').forEach(item => {
    item.addEventListener('click', (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'BUTTON') return;
      selectShape(item.dataset.shapeId);
    });
  });

  // Focus the editing input if any
  if (annoState.editingShapeId) {
    const input = annoList.querySelector(`input[data-shape-id="${annoState.editingShapeId}"]`);
    if (input) { input.focus(); input.select(); }
  }
}

function startEditing(shapeId) {
  annoState.editingShapeId = String(shapeId);
  selectShape(String(shapeId));
  renderAnnoList();
}

function handleNameKeydown(e, shapeId) {
  if (e.key === 'Enter') {
    commitNameEdit(shapeId, e.target.value);
  } else if (e.key === 'Escape') {
    annoState.editingShapeId = null;
    renderAnnoList();
  }
}

function commitNameEdit(shapeId, newName) {
  const ann = annoState.annotations.find(a => String(a.shape_id) === String(shapeId));
  if (ann && newName.trim()) {
    ann.suggested_name = newName.trim();
    // Update SVG data attribute
    const svgEl = annoSvgWrap.querySelector(`[data-shape-id="${shapeId}"]`);
    if (svgEl) svgEl.setAttribute('data-name', newName.trim());
  }
  annoState.editingShapeId = null;
  renderAnnoList();
}

// =============================================================================
// Multi-select & Toolbar (Delete / Group / Ungroup)
// =============================================================================
function toggleMultiSelect(shapeId) {
  if (annoState.multiSelected.has(shapeId)) {
    annoState.multiSelected.delete(shapeId);
  } else {
    annoState.multiSelected.add(shapeId);
  }
  updateToolbar();
  renderAnnoList();
}

function toggleSelectAll() {
  const filter = annoState.filterCat;
  const visible = annoState.annotations.filter(a =>
    filter === 'all' || a.category === filter);
  const allChecked = visible.every(a => annoState.multiSelected.has(String(a.shape_id)));
  if (allChecked) {
    visible.forEach(a => annoState.multiSelected.delete(String(a.shape_id)));
  } else {
    visible.forEach(a => annoState.multiSelected.add(String(a.shape_id)));
  }
  updateToolbar();
  renderAnnoList();
}

function updateToolbar() {
  const count = annoState.multiSelected.size;
  document.getElementById('tbSelectCount').textContent =
    count > 0 ? `${count} selected` : '';
  document.getElementById('tbDelete').disabled = count === 0;
  document.getElementById('tbGroup').disabled = count < 2;
  // Ungroup: enabled only if exactly 1 grpSp is selected
  const sel = [...annoState.multiSelected];
  const singleGroup = sel.length === 1 &&
    annoState.annotations.find(a => String(a.shape_id) === sel[0] && a.xml_tag === 'grpSp');
  document.getElementById('tbUngroup').disabled = !singleGroup;
  // Update select-all checkbox
  const filter = annoState.filterCat;
  const visible = annoState.annotations.filter(a =>
    filter === 'all' || a.category === filter);
  const cb = document.getElementById('tbSelectAllCb');
  cb.checked = visible.length > 0 && visible.every(a => annoState.multiSelected.has(String(a.shape_id)));
  cb.indeterminate = !cb.checked && visible.some(a => annoState.multiSelected.has(String(a.shape_id)));
}

async function deleteSelected() {
  const ids = [...annoState.multiSelected];
  if (ids.length === 0) return;
  if (!confirm(`Delete ${ids.length} shape(s)? They will be removed from the PPTX and excluded from learning.`)) return;

  // Add pending delete op
  annoState.pendingOps.push({ op: 'delete', shape_ids: ids });

  // Remove from annotations list
  annoState.annotations = annoState.annotations.filter(a => !ids.includes(String(a.shape_id)));
  annoState.multiSelected.clear();

  // Remove from SVG
  ids.forEach(sid => {
    const svgEl = annoSvgWrap.querySelector(`.anno-shape[data-shape-id="${sid}"]`);
    if (svgEl) svgEl.remove();
    // Also remove associated text labels
    const textEls = annoSvgWrap.querySelectorAll(`text`);
    // Text elements don't have shape-id, just visually disappear with the shape
  });

  updateToolbar();
  renderAnnoList();
  annoStatusBar.className = 'status success';
  annoStatusBar.textContent = `Deleted ${ids.length} shape(s). Changes will apply when you click "Apply & Learn".`;
}

async function groupSelected() {
  const ids = [...annoState.multiSelected];
  if (ids.length < 2) return;
  const groupName = prompt('Enter a name for the new group:', 'New Group');
  if (!groupName) return;

  // Add pending group op
  annoState.pendingOps.push({ op: 'group', shape_ids: ids, group_name: groupName });

  // In the annotations, compute bounding box of selected shapes
  const selected = annoState.annotations.filter(a => ids.includes(String(a.shape_id)));
  const minX = Math.min(...selected.map(a => a.x));
  const minY = Math.min(...selected.map(a => a.y));
  const maxX = Math.max(...selected.map(a => a.x + a.cx));
  const maxY = Math.max(...selected.map(a => a.y + a.cy));

  // Create a synthetic group annotation
  const groupId = 'grp_' + Date.now();
  const groupAnn = {
    shape_id: groupId,
    current_name: groupName,
    suggested_name: groupName,
    confidence: 1.0,
    category: 'structural',
    x: minX, y: minY, cx: maxX - minX, cy: maxY - minY,
    depth: Math.min(...selected.map(a => a.depth || 0)),
    stage_index: selected[0].stage_index,
    role: 'group',
    xml_tag: 'grpSp',
    fill_color: '',
    has_text: false,
    text_preview: '',
    _children: ids,  // track children for the backend
  };

  // Increase depth of grouped children
  selected.forEach(a => { a.depth = (a.depth || 0) + 1; });

  // Insert group annotation before its first child, then move children after it
  const firstIdx = Math.min(...ids.map(id =>
    annoState.annotations.findIndex(a => String(a.shape_id) === id)));
  // Remove selected from current positions
  annoState.annotations = annoState.annotations.filter(a => !ids.includes(String(a.shape_id)));
  // Insert group + children at the first position
  annoState.annotations.splice(firstIdx, 0, groupAnn, ...selected);

  annoState.multiSelected.clear();
  updateToolbar();
  renderAnnoList();
  // Refresh SVG via server
  await refreshSvg();
  annoStatusBar.className = 'status success';
  annoStatusBar.textContent = `Grouped ${ids.length} shapes into "${groupName}". Changes apply on "Apply & Learn".`;
}

async function ungroupSelected() {
  const ids = [...annoState.multiSelected];
  if (ids.length !== 1) return;
  const groupId = ids[0];
  const groupAnn = annoState.annotations.find(a => String(a.shape_id) === groupId);
  if (!groupAnn || groupAnn.xml_tag !== 'grpSp') {
    alert('Please select exactly one group to ungroup.');
    return;
  }
  if (!confirm(`Ungroup "${groupAnn.suggested_name}"? Its children will be promoted to the parent level.`)) return;

  // Add pending ungroup op
  annoState.pendingOps.push({ op: 'ungroup', shape_ids: [groupId] });

  // Find children (annotations right after the group with higher depth)
  const groupIdx = annoState.annotations.indexOf(groupAnn);
  const groupDepth = groupAnn.depth || 0;
  const children = [];
  for (let i = groupIdx + 1; i < annoState.annotations.length; i++) {
    if ((annoState.annotations[i].depth || 0) > groupDepth) {
      children.push(annoState.annotations[i]);
    } else {
      break;
    }
  }

  // Decrease depth of children
  children.forEach(a => { a.depth = Math.max(0, (a.depth || 0) - 1); });

  // Remove the group annotation itself (keep children in place)
  annoState.annotations = annoState.annotations.filter(a => String(a.shape_id) !== groupId);

  annoState.multiSelected.clear();
  updateToolbar();
  renderAnnoList();
  await refreshSvg();
  annoStatusBar.className = 'status success';
  annoStatusBar.textContent = `Ungrouped "${groupAnn.suggested_name}". ${children.length} children promoted. Changes apply on "Apply & Learn".`;
}

async function refreshSvg() {
  if (!annoState.pptxId) return;
  try {
    const formData = new FormData();
    formData.append('pptx_id', annoState.pptxId);
    formData.append('annotations', JSON.stringify(annoState.annotations));
    const resp = await fetch('/api/annotate/update', { method: 'POST', body: formData });
    const data = await resp.json();
    if (data.status === 'ok') {
      annoSvgWrap.innerHTML = data.svg_html;
      setupSvgInteractivity();
    }
  } catch (err) { /* ignore refresh errors */ }
}

// Category filter
document.getElementById('annoCatFilters').addEventListener('click', (e) => {
  const pill = e.target.closest('.cat-pill');
  if (!pill) return;
  document.querySelectorAll('#annoCatFilters .cat-pill').forEach(p => p.classList.remove('active'));
  pill.classList.add('active');
  annoState.filterCat = pill.dataset.cat;
  renderAnnoList();
  updateToolbar();
});

// =============================================================================
// Apply & Learn
// =============================================================================
annoLearnBtn.addEventListener('click', async () => {
  if (!annoState.pptxId) return;

  // Commit any in-progress edit before learning
  if (annoState.editingShapeId) {
    const input = annoList.querySelector(`input[data-shape-id="${annoState.editingShapeId}"]`);
    if (input) commitNameEdit(annoState.editingShapeId, input.value);
  }

  const name = document.getElementById('annoNameInput').value;
  const type = document.getElementById('annoLearnTypeInput').value;

  annoStatusBar.className = 'status loading';
  annoStatusBar.innerHTML = '<span class="spinner"></span> Applying annotations and learning... This may take 10-20 seconds.';
  annoLearnBtn.disabled = true;

  const formData = new FormData();
  formData.append('pptx_id', annoState.pptxId);
  formData.append('annotations', JSON.stringify(annoState.annotations));
  formData.append('pending_ops', JSON.stringify(annoState.pendingOps));
  formData.append('name', name);
  formData.append('template_type', type);

  try {
    const resp = await fetch('/api/annotate/learn', { method: 'POST', body: formData });
    const data = await resp.json();

    if (data.status === 'ok') {
      annoStatusBar.className = 'status success';
      annoStatusBar.textContent = `Template "${data.template_id}" learned successfully!`;
      annoState.pendingOps = [];
      annoState.multiSelected.clear();

      // Show learn results
      const svgFilename = data.svg_url.split('/').pop();
      document.getElementById('annoSvgContainer').innerHTML = `<iframe src="${data.svg_url}"></iframe>`;
      const dlBtn = document.getElementById('annoDownloadBtn');
      dlBtn.href = `/api/svg/download/${svgFilename}`;
      dlBtn.style.display = 'inline-block';
      dlBtn.download = svgFilename;

      renderSummary(data.summary, document.getElementById('annoSummaryPanel'));
      document.getElementById('annoResults').style.display = 'grid';

      loadTemplates();
    } else {
      annoStatusBar.className = 'status error';
      annoStatusBar.innerHTML = `<strong>Error:</strong> ${data.error}<br><pre style="font-size:11px;margin-top:8px;max-height:200px;overflow:auto;">${data.traceback || ''}</pre>`;
    }
  } catch (err) {
    annoStatusBar.className = 'status error';
    annoStatusBar.textContent = `Network error: ${err.message}`;
  } finally {
    annoLearnBtn.disabled = false;
  }
});

// =============================================================================
// Direct Learn Form (Tab 2 - unchanged logic)
// =============================================================================
const form = document.getElementById('uploadForm');
const statusBar = document.getElementById('statusBar');
const results = document.getElementById('results');
const svgContainer = document.getElementById('svgContainer');
const summaryPanel = document.getElementById('summaryPanel');
const downloadBtn = document.getElementById('downloadBtn');
const submitBtn = document.getElementById('submitBtn');

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const file = document.getElementById('fileInput').files[0];
  if (!file) return;

  const name = document.getElementById('nameInput').value;
  const type = document.getElementById('typeInput').value;

  statusBar.className = 'status loading';
  statusBar.innerHTML = '<span class="spinner"></span> Learning template... This may take 10-20 seconds.';
  submitBtn.disabled = true;
  results.style.display = 'none';

  const formData = new FormData();
  formData.append('file', file);
  formData.append('name', name);
  formData.append('template_type', type);

  try {
    const resp = await fetch('/api/learn', { method: 'POST', body: formData });
    const data = await resp.json();

    if (data.status === 'ok') {
      statusBar.className = 'status success';
      statusBar.textContent = `Template "${data.template_id}" learned successfully!`;

      const svgFilename = data.svg_url.split('/').pop();
      svgContainer.innerHTML = `<iframe src="${data.svg_url}"></iframe>`;
      downloadBtn.href = `/api/svg/download/${svgFilename}`;
      downloadBtn.style.display = 'inline-block';
      downloadBtn.download = svgFilename;

      renderSummary(data.summary, summaryPanel);
      results.style.display = 'grid';

      loadTemplates();
    } else {
      statusBar.className = 'status error';
      statusBar.innerHTML = `<strong>Error:</strong> ${data.error}<br><pre style="font-size:11px;margin-top:8px;max-height:200px;overflow:auto;">${data.traceback || ''}</pre>`;
    }
  } catch (err) {
    statusBar.className = 'status error';
    statusBar.textContent = `Network error: ${err.message}`;
  } finally {
    submitBtn.disabled = false;
  }
});

// =============================================================================
// Shared: Render summary into a target panel
// =============================================================================
function renderSummary(s, panel) {
  const t = s.template;
  const enh = s.enhanced_extraction;
  const el = s.elements;

  let html = `<h3>Extraction Summary</h3>`;

  html += `<div class="stat-grid">
    <div class="stat-box"><div class="value">${el.total}</div><div class="label">Elements</div></div>
    <div class="stat-box"><div class="value">${t.stages}</div><div class="label">Stages</div></div>
    <div class="stat-box"><div class="value">${enh.path_ops_extracted}</div><div class="label">Path Ops Extracted</div></div>
    <div class="stat-box"><div class="value">${enh.total_ops}</div><div class="label">Total Ops</div></div>
  </div>`;

  html += `<div class="section"><h4>Template</h4>
    <div>
      <span class="tag tag-blue">${t.type}</span>
      <span class="tag tag-purple">${t.orientation}</span>
      <span class="tag tag-green">${s.layout.direction}</span>
      ${(t.tags||[]).filter(x=>x!==t.type&&x!=='infographic').map(x=>`<span class="tag tag-amber">${x}</span>`).join('')}
    </div>
    <div style="margin-top:8px;">
      ${(t.colors||[]).map(c=>`<span class="color-swatch" style="background:${c.startsWith('#')?c:'#'+c}"></span>`).join('')}
    </div>
  </div>`;

  html += `<div class="section"><h4>Enhanced Extraction</h4>
    <table class="detail">
      <tr><td>Gradients found</td><td><strong>${enh.gradients_found}</strong></td></tr>
      <tr><td>Effects found</td><td><strong>${enh.effects_found}</strong></td></tr>
      <tr><td>Borders found</td><td><strong>${enh.borders_found}</strong></td></tr>
      <tr><td>Offsets computed</td><td><strong>${enh.offsets_computed}</strong></td></tr>
      <tr><td>Presets</td><td>${(enh.presets_found||[]).map(p=>`<span class="tag tag-blue">${p}</span>`).join(' ') || 'none'}</td></tr>
      <tr><td>Treatments</td><td>${Object.entries(enh.treatments||{}).map(([k,v])=>`<span class="tag tag-green">${k} (${v})</span>`).join(' ') || 'none'}</td></tr>
    </table>
  </div>`;

  html += `<div class="section"><h4>Elements by Category</h4>
    <table class="detail">
      <tr><th>Category</th><th>Count</th></tr>
      ${Object.entries(el.by_category).sort((a,b)=>b[1]-a[1]).map(([k,v])=>
        `<tr><td>${k}</td><td>${v}</td></tr>`).join('')}
    </table>
  </div>`;

  html += `<div class="section"><h4>Elements by Shape Type</h4>
    <table class="detail">
      <tr><th>Type</th><th>Count</th></tr>
      ${Object.entries(el.by_shape_type).sort((a,b)=>b[1]-a[1]).map(([k,v])=>
        `<tr><td>${k}</td><td>${v}</td></tr>`).join('')}
    </table>
  </div>`;

  // Genome completeness (Phase 6)
  const genome = s.genome;
  if (genome) {
    const pct = Math.round(genome.score * 100);
    const statusColor = genome.complete ? '#22c55e' : (pct >= 70 ? '#f59e0b' : '#ef4444');
    const statusText = genome.complete ? 'COMPLETE' : `${genome.missing.length} MISSING`;
    html += `<div class="section"><h4>Template Genome</h4>
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:8px;">
        <div style="width:48px;height:48px;border-radius:50%;background:${statusColor};
             display:flex;align-items:center;justify-content:center;color:white;font-weight:bold;font-size:14px;">
          ${pct}%
        </div>
        <div>
          <div style="font-weight:600;color:${statusColor}">${statusText}</div>
          <div style="font-size:12px;color:#94a3b8">${genome.populated.length} of ${genome.populated.length + genome.missing.length} mandatory fields</div>
        </div>
      </div>`;
    if (genome.missing.length > 0) {
      html += `<table class="detail">
        <tr><th>Missing Field</th><th>Category</th></tr>
        ${genome.missing.map(m => `<tr><td style="color:#ef4444">${m.field}</td><td>${m.category}</td></tr>`).join('')}
      </table>`;
    }
    html += `<table class="detail" style="margin-top:8px;">
      <tr><th>Populated Field</th><th>Value</th></tr>
      ${genome.populated.map(p => {
        const val = typeof p.value === 'object' ? JSON.stringify(p.value) : String(p.value);
        const short = val.length > 40 ? val.substring(0,37) + '...' : val;
        return `<tr><td style="color:#22c55e">${p.field}</td><td title="${val.replace(/"/g,'&quot;')}">${short}</td></tr>`;
      }).join('')}
    </table>
    </div>`;
  }

  html += `<div class="section"><h4>All Elements</h4>
    <table class="detail">
      <tr><th>Name</th><th>Type</th><th>Stage</th><th>Enhanced</th></tr>
      ${s.elements_detail.map(d => {
        const enhKeys = Object.keys(d.enhanced);
        const enhStr = enhKeys.length > 0
          ? enhKeys.map(k => {
              if (k === 'path_ops') return `<span class="tag tag-purple">${d.enhanced[k]} ops</span>`;
              if (k === 'treatment') return `<span class="tag tag-green">${d.enhanced[k]}</span>`;
              if (k === 'gradient') return `<span class="tag tag-blue">grad:${d.enhanced[k].type}</span>`;
              if (k === 'preset') return `<span class="tag tag-amber">${d.enhanced[k]}</span>`;
              if (k === 'offset') return `<span class="tag tag-red">offset</span>`;
              return `<span class="tag tag-blue">${k}</span>`;
            }).join(' ')
          : '<span style="color:#94a3b8">-</span>';
        return `<tr>
          <td>${d.name}</td>
          <td>${d.type}</td>
          <td>${d.stage || '-'}</td>
          <td>${enhStr}</td>
        </tr>`;
      }).join('')}
    </table>
  </div>`;

  panel.innerHTML = html;
}

// =============================================================================
// Shared: Templates list
// =============================================================================
async function deleteTemplate(templateId, templateName) {
  if (!confirm(`Delete template "${templateName}"? This removes all DB records and files.`)) return;
  try {
    const resp = await fetch(`/api/templates/${templateId}`, { method: 'DELETE' });
    if (!resp.ok) {
      const err = await resp.json();
      alert(`Delete failed: ${err.detail || resp.statusText}`);
      return;
    }
    loadTemplates();
  } catch (err) {
    alert(`Delete error: ${err.message}`);
  }
}

async function loadTemplates() {
  try {
    const resp = await fetch('/api/templates');
    const templates = await resp.json();
    const grid = document.getElementById('templatesList');
    const countEl = document.getElementById('tplCount');
    const breakdownEl = document.getElementById('tplTypeBreakdown');

    countEl.textContent = `(${templates.length} total)`;

    if (templates.length === 0) {
      grid.innerHTML = '<div style="color:#94a3b8;font-style:italic;">No templates learned yet. Upload your first PPTX above.</div>';
      breakdownEl.innerHTML = '';
      return;
    }

    const byType = {};
    const byTreatment = {};
    templates.forEach(t => {
      byType[t.type] = (byType[t.type] || 0) + 1;
      (t.tags || []).forEach(tag => {
        if (['flat','gradient','glass','neon','3d','outline','duotone'].includes(tag)) {
          byTreatment[tag] = (byTreatment[tag] || 0) + 1;
        }
      });
    });
    breakdownEl.innerHTML = `
      <div style="font-size:12px; color:#64748b;">
        <strong>By type:</strong>
        ${Object.entries(byType).map(([k,v])=>`<span class="tag tag-blue">${k} (${v})</span>`).join(' ')}
        &nbsp;&nbsp;
        <strong>By treatment:</strong>
        ${Object.entries(byTreatment).map(([k,v])=>`<span class="tag tag-green">${k} (${v})</span>`).join(' ') || '<span style="color:#94a3b8">none detected</span>'}
      </div>
    `;

    grid.innerHTML = templates.map(t => {
      const treatmentTag = (t.tags||[]).find(tag =>
        ['flat','gradient','glass','neon','3d','outline','duotone'].includes(tag));
      return `
      <div class="tpl-item" style="position:relative;">
        <button onclick="deleteTemplate('${t.id}','${t.name}')" title="Delete template"
          style="position:absolute;top:8px;right:8px;background:#ef4444;color:#fff;border:none;
          border-radius:4px;padding:2px 8px;font-size:11px;cursor:pointer;opacity:0.7;"
          onmouseover="this.style.opacity=1" onmouseout="this.style.opacity=0.7">Delete</button>
        <div class="tpl-name">${t.name}</div>
        <div class="tpl-meta">
          <span class="tag tag-blue">${t.type}</span>
          <span class="tag tag-purple">${t.orientation || '?'}</span>
          ${treatmentTag ? `<span class="tag tag-green">${treatmentTag}</span>` : ''}
          ${t.stages} stages &middot; ${t.elements} elements
        </div>
        <div style="margin-top:6px;">
          ${(t.colors||[]).map(c=>`<span class="color-swatch" style="background:${c.startsWith('#')?c:'#'+c}"></span>`).join('')}
        </div>
      </div>
    `}).join('');
  } catch (err) {
    document.getElementById('templatesList').innerHTML =
      `<div style="color:#ef4444;">Error loading templates: ${err.message}</div>`;
  }
}

// =============================================================================
// Utility
// =============================================================================
function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Load templates on page load
loadTemplates();
</script>

</body>
</html>
"""

if __name__ == "__main__":
    print("Starting InfographAI Template Intake UI v2...")
    print("Open http://localhost:8100 in your browser")
    uvicorn.run(app, host="0.0.0.0", port=8100)
