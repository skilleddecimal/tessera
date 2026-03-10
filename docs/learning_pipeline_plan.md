# End-to-End Template Learning & Generation System

> **Note:** On approval, this plan will be copied to `docs/learning_pipeline_plan.md` in the project.

---

## 🔴 IMPLEMENTATION PROGRESS (Last updated: 2026-03-09)

> **READ THIS FIRST if starting a new session.** This section is the ground truth for what's built, what works, and what's next.

### Overall Status

| Phase | Name | Status | Notes |
|-------|------|--------|-------|
| Pre-impl | Decoupled geometry engine | ✅ COMPLETE | `layout_descriptor.py` — shape-agnostic learn/generate |
| Pre-impl | Auto-scaler orchestrator | ✅ COMPLETE | `auto_scaler.py` — CLI for learn+generate from any PPTX |
| Phase 1 | Core Storage & Name Parsing | ✅ COMPLETE | `db_schema_v2.py`, `name_parser.py`, `template_learner.py` |
| Phase 2 | Spatial Auto-Classification | ✅ COMPLETE | No annotation needed — spatial proximity classifies elements |
| Phase 3 | Content Role Mapping | ✅ COMPLETE | Heuristic role inference (label/value/description/icon) with LLM fallback stub |
| Phase 4 | Semantic Search (ChromaDB) | ❌ NOT STARTED | Vector embeddings for template discovery |
| Phase 5 | LLM Content Extraction | 🟡 PARTIAL | Claude integration exists in `slide_generator.py` but not wired to new pipeline |
| Phase 6 | End-to-End Integration | 🟡 PARTIAL | `template_generator.py` generates from DB but needs Phase 4+5 |

### What's Built — File Map

```
scripts/
├── layout_descriptor.py    # Core geometry engine (learn + generate). ~1462 lines.
│                           # Learns LayoutDescriptor from any PPTX group, generates
│                           # scaled versions for any target stage count.
│                           # Handles: overlap, region stretch, lid detection,
│                           # geometric/constant/two-class width functions,
│                           # cross-axis patterns, adaptive sub-group scaling,
│                           # preset geometry adj parameter scaling.
│
├── auto_scaler.py          # CLI orchestrator. Uses layout_descriptor + pattern_detector
│                           # + geometry_analyzer + rule_inferencer + shape_transformer.
│                           # Commands: analyze, scale, scale_by_descriptor, scale_by_cloning
│
├── template_learner.py     # PPTX → DB learning pipeline. ~1040 lines.
│                           # Phase 1: Parse shapes, extract XML blobs, store in SQLite
│                           # Phase 2: Spatial auto-classification (structural/decorative/contextual)
│                           # Phase 3: Content role inference (label/value/description/icon)
│                           # Entry: learn_template(pptx_path, style_name, slide_index, verbose)
│
├── template_generator.py   # DB → PPTX generation. ~660 lines.
│                           # Loads elements from DB, computes stage positions spatially,
│                           # prunes/clones groups, applies content.
│                           # Entry: generate_from_db(template_id, target_stages, ...)
│
├── db_schema_v2.py         # SQLite schema + ORM. Tables: templates, elements
│                           # Stores: xml_blob, geometry, parsed names, spatial metadata,
│                           # content roles, element categories.
│
├── name_parser.py          # Annotation naming convention parser (now FALLBACK only).
│                           # Pattern: [Item N] [ElementType] [SubType?] [Modifier?]
│                           # Phase 2 spatial classification takes priority.
│
├── pattern_detector.py     # Detects repeating shape groups in PPTX slides
├── geometry_analyzer.py    # Analyzes geometric relationships (taper, spacing, etc.)
├── rule_inferencer.py      # Infers scaling rules from detected patterns
├── shape_transformer.py    # Transforms shapes (translate, scale, clone)
├── geometry_models.py      # Geometry calculators (Funnel, Pyramid, Chevron, etc.)
├── freeform_generator.py   # Generates OOXML freeform paths programmatically
│
├── auto_scaler.py          # CLI entry point for learn+generate
│   Usage:
│     python auto_scaler.py <template.pptx> --stages N --output out.pptx --descriptor
│     python auto_scaler.py <template.pptx> --stages N --output out.pptx --clone
│     python auto_scaler.py <template.pptx> --analyze-only
```

### How the Pipeline Works (Current State)

```
LEARNING (template_learner.py):
  PPTX → parse shapes → Phase 2 spatial classify → Phase 3 content roles → store in DB

  Spatial classification:
    1. Find stage groups (the repeating pattern)
    2. Compute stage-band bounding box
    3. For each non-stage element:
       - Overlap with stage band → structural
       - Near stage band → contextual
       - Far from stage band → decorative
    4. Detect repeating clusters (same-size elements with regular offsets)
    5. Assign elements to nearest stage by spatial proximity

  Content role inference:
    1. Check annotation name first (if meaningful)
    2. Font size heuristics: large = label, small = description
    3. Regex patterns: numbers/currency = value, dates = date
    4. Spatial position within stage: top = label, bottom = description
    5. Shape type: picture = icon, textbox with short text = label

GENERATION (auto_scaler.py → layout_descriptor.py):
  LayoutDescriptor + target_count → new XML group

  1. Learn descriptor from source group (width functions, overlap, region, axis)
  2. Compute target positions and sizes for N stages
  3. Clone source units, remap coordinates with (sx, sy) scale factors
  4. Adaptive sub-group scaling: >40% of parent = structural (full scale), ≤40% = decorative (reposition)
  5. Preset geometry adj parameter scaling (chevron arrow depth etc.)
  6. Region stretch if units don't fill learned region
```

### Templates Tested

| Template | Source File | Source Stages | Tested Outputs | Status |
|----------|-----------|---------------|----------------|--------|
| Chevron (horizontal) | `data/uploadchevron.pptx` | 8 | 3, 4, 5, 6, 7, 8(rt), 9, 10, 11, 12 | ✅ Working |
| Funnel (vertical) | `data/uploadfunnel.pptx` | 4 | 3, 4(rt), 5, 6, 7 | ✅ Working |

### Key Technical Decisions

1. **EMU coordinate system**: 914400 EMU = 1 inch. Slide = 12,192,000 × 6,858,000 EMU.

2. **lxml proxy `id()` is NOT stable** across iterations. Never use `id(element)` as a dict key. Use `(name, x, y)` tuples instead.

3. **Adaptive sub-group scaling** (in `_rescale_grp()` in layout_descriptor.py):
   - Size ratio >40% of parent in either axis → structural → full scaling with recursive child rescaling
   - Size ratio ≤40% → decorative → reposition only, preserve original dimensions

4. **Preset geometry adj scaling** (in `_rescale_sp()` in layout_descriptor.py):
   - `prstGeom` shapes (like `chevron`) have `adj` parameters controlling arrow notch depth
   - When width changes, scale adj values inversely: `new_val = old_val * (old_cx / new_cx)`
   - This keeps arrow proportions visually correct when stages get wider/narrower

5. **Region stretch** uses `desc.overlap_ratio` (not adaptive — adaptive overlap was tried and reverted because it fights region stretch, making stages wider not narrower).

6. **Spatial classification priority**: Phase 2 spatial results override name-parser results. Name parser is fallback only for elements where spatial classification has no opinion.

7. **Python executable**: `/c/Python314/python.exe -X utf8` (Windows, Python 3.14)

### Known Issues / Bugs

- None currently open. All previously identified bugs have been fixed.

### What to Do Next

**Option A: Add more templates (RECOMMENDED before Phase 4)**
- Upload 2-3 more PPTX templates to `data/` — NO annotation needed
- Good candidates: horizontal process/arrows, vertical pyramid/list, matrix/grid
- Run: `python auto_scaler.py data/<template>.pptx --stages N --output data/test_<name>.pptx --descriptor --verbose`
- This stress-tests the spatial classifier on new layout patterns before building search on top

**Option B: Phase 4 — Semantic Search (ChromaDB)**
- Set up ChromaDB vector database
- Generate embeddings for learned templates using OpenAI `text-embedding-3-small`
- Implement search: user prompt → embedding → nearest template match
- Files to create: `scripts/semantic_search.py`, `scripts/embedding_generator.py`

**Option C: Phase 5 — LLM Content Extraction**
- Wire Claude API to extract structured content from natural language prompts
- Map extracted content (labels, values, descriptions) to template content zones
- Already partially exists in `slide_generator.py` / `claude_integration.py`

**Recommended order: A → B → C** (more templates first, then search, then content)

---

## Plan Coverage Checklist

| Requirement | Status | Section |
|-------------|--------|---------|
| Store all elements in DB (not just source path) | ✅ Addressed | Database Schema → `elements` table with `xml_blob` |
| Parse naming convention | ✅ Addressed | Database Schema → parsed fields (item_keyword, item_index, etc.) |
| Preserve geometry during scaling | ✅ Addressed | Infographic Geometry & Alignment → alignment rules |
| Semantic search (thousands of templates) | ✅ Addressed | Semantic Search with ChromaDB |
| LLM content extraction from prompts | ✅ Addressed | LLM Content Extraction |
| Scale stage count (3→5, 4→3, etc.) | ✅ Addressed | Stage Scaling: How 3→5 Works |
| Maintain element alignment when scaling | ✅ Addressed | Infographic Geometry → Alignment Rules |
| Callout alternation (odd=right, even=left) | ✅ Addressed | Infographic Geometry → alternate_sides rule |
| Testing after each phase | ✅ Addressed | Implementation Phases → Phase Tests |

---

## Pre-Implementation: Remove Old Pipelines

Before starting, remove all existing pipeline code:

### Files to DELETE
```
scripts/unified_pipeline.py          # Old pipeline (stores path, not elements)
scripts/auto_learn_pipeline.py       # Broken (missing color_language dependency)
scripts/pptx_to_template.py          # Old learning approach
scripts/learn_template.py            # Old template learning
scripts/recreate_pptx.py             # Old recreation
scripts/generate_hollow_funnel.py    # Simple copier (no DB storage)
generate-hollow-funnel.mjs           # JavaScript version
scripts/test_gradient_fixes.py       # Old test
test_geometry_preservation.py        # Old test
```

### Files to KEEP
```
scripts/db_interface.py              # Database interface (will be extended)
scripts/init_db.py                   # Database initialization (will be updated)
scripts/debug_geometry.py            # Useful for validation
data/uploadfunnel.pptx               # Source template (annotated)
data/Template_Annotation_Naming_Spec_v2.xlsx  # Naming spec reference
```

### Database to RESET
```bash
rm data/shapes.db                    # Remove old schema
rm -rf data/chroma_db                # Remove old vector DB (if exists)
```

---

## Validation Strategy: Match Original Design

After each phase, we validate that generated output **matches the original infographic**:

### Validation Script: `scripts/validate_output.py`

```python
"""
Validates generated PPTX matches original design language.
Run after each phase to ensure fidelity.
"""

from pptx import Presentation
from lxml import etree
import json

def validate_geometry(original_pptx: str, generated_pptx: str, tolerance: float = 0.05) -> dict:
    """
    Compare geometry between original and generated PPTX.
    Returns validation report.
    """
    orig = Presentation(original_pptx)
    gen = Presentation(generated_pptx)

    report = {'passed': True, 'errors': [], 'warnings': []}

    # 1. Slide dimensions must match
    if orig.slide_width != gen.slide_width or orig.slide_height != gen.slide_height:
        report['passed'] = False
        report['errors'].append(f"Slide dimensions mismatch: {orig.slide_width}x{orig.slide_height} vs {gen.slide_width}x{gen.slide_height}")

    # 2. Shape count comparison (may differ if scaling)
    orig_shapes = list(orig.slides[0].shapes)
    gen_shapes = list(gen.slides[0].shapes)

    # 3. For same-stage-count generation, shapes should match exactly
    for orig_shape in orig_shapes:
        gen_shape = find_matching_shape(gen_shapes, orig_shape.name)
        if gen_shape:
            # Position check
            x_diff = abs(orig_shape.left - gen_shape.left) / 914400  # EMU to inches
            y_diff = abs(orig_shape.top - gen_shape.top) / 914400

            if x_diff > tolerance or y_diff > tolerance:
                report['errors'].append(
                    f"{orig_shape.name}: Position off by ({x_diff:.3f}\", {y_diff:.3f}\")"
                )
                report['passed'] = False

            # Size check
            w_diff = abs(orig_shape.width - gen_shape.width) / 914400
            h_diff = abs(orig_shape.height - gen_shape.height) / 914400

            if w_diff > tolerance or h_diff > tolerance:
                report['errors'].append(
                    f"{orig_shape.name}: Size off by ({w_diff:.3f}\", {h_diff:.3f}\")"
                )
                report['passed'] = False

    return report

def validate_alignment(generated_pptx: str) -> dict:
    """
    Validate alignment rules are followed in generated output.
    """
    prs = Presentation(generated_pptx)
    slide = prs.slides[0]
    slide_center = prs.slide_width / 2 / 914400

    report = {'passed': True, 'errors': []}

    stages = group_shapes_by_stage(slide.shapes)

    for stage_num, elements in stages.items():
        shape = elements.get('Shape')
        icon = elements.get('Icon')
        callout = elements.get('Callout')

        # Rule 1: Shapes must be centered
        if shape:
            shape_center = (shape.left + shape.width/2) / 914400
            if abs(shape_center - slide_center) > 0.1:
                report['errors'].append(f"Stage {stage_num} Shape not centered: {shape_center:.2f}\" vs {slide_center:.2f}\"")
                report['passed'] = False

        # Rule 2: Icons must be centered on shapes
        if shape and icon:
            icon_center = (icon.left + icon.width/2) / 914400
            shape_center = (shape.left + shape.width/2) / 914400
            if abs(icon_center - shape_center) > 0.1:
                report['errors'].append(f"Stage {stage_num} Icon not centered on shape")
                report['passed'] = False

        # Rule 3: Callouts must alternate sides
        if callout:
            callout_x = callout.left / 914400
            expected_side = 'right' if stage_num % 2 == 1 else 'left'
            actual_side = 'right' if callout_x > slide_center else 'left'
            if expected_side != actual_side:
                report['errors'].append(f"Stage {stage_num} Callout on wrong side: expected {expected_side}, got {actual_side}")
                report['passed'] = False

    return report

def validate_colors(original_pptx: str, generated_pptx: str) -> dict:
    """
    Validate colors match between original and generated.
    """
    # Compare fill colors, gradients, etc.
    ...

def validate_xml_integrity(generated_pptx: str) -> dict:
    """
    Validate XML structure is valid and IDENTITY transforms maintained.
    """
    prs = Presentation(generated_pptx)
    slide = prs.slides[0]

    report = {'passed': True, 'errors': []}

    for shape in slide.shapes:
        if hasattr(shape, 'shapes'):  # Group
            grp_xfrm = shape._element.find('.//p:grpSpPr/a:xfrm', NS)
            if grp_xfrm is not None:
                off = grp_xfrm.find('a:off', NS)
                ch_off = grp_xfrm.find('a:chOff', NS)

                if off is not None and ch_off is not None:
                    if off.get('x') != ch_off.get('x') or off.get('y') != ch_off.get('y'):
                        report['errors'].append(f"{shape.name}: Non-IDENTITY transform (off != chOff)")
                        report['passed'] = False

    return report

def full_validation(original_pptx: str, generated_pptx: str) -> dict:
    """
    Run all validations and return combined report.
    """
    reports = {
        'geometry': validate_geometry(original_pptx, generated_pptx),
        'alignment': validate_alignment(generated_pptx),
        'xml_integrity': validate_xml_integrity(generated_pptx),
    }

    all_passed = all(r['passed'] for r in reports.values())

    return {
        'overall_passed': all_passed,
        'reports': reports
    }
```

### Phase Validation Commands

After each phase, run:

```bash
# Phase 1: Learning validation
python scripts/validate_output.py validate-learning \
  --original data/uploadfunnel.pptx \
  --database data/shapes.db

# Phase 2: Generation validation (same stage count)
python scripts/template_generator.py generate <template_id> --stages 4 --output output/test_4stage.pptx
python scripts/validate_output.py validate-full \
  --original data/uploadfunnel.pptx \
  --generated output/test_4stage.pptx

# Expected output:
# ✅ Geometry: PASSED (all shapes within 0.05" tolerance)
# ✅ Alignment: PASSED (shapes centered, callouts alternating)
# ✅ XML Integrity: PASSED (all IDENTITY transforms)
# ✅ OVERALL: PASSED

# Phase 2: Scaled generation validation (different stage count)
python scripts/template_generator.py generate <template_id> --stages 3 --output output/test_3stage.pptx
python scripts/validate_output.py validate-scaled \
  --original data/uploadfunnel.pptx \
  --generated output/test_3stage.pptx \
  --target-stages 3

# Phase 3: Search validation
python scripts/validate_output.py validate-search \
  --queries "sales funnel,conversion pipeline,marketing flow" \
  --expected-template hollow_funnel

# Phase 4: Content validation
python scripts/validate_output.py validate-content \
  --generated output/test_with_content.pptx \
  --expected-content '{"stages": [{"label": "Leads", "value": "10K"}]}'
```

---

## User Use Cases

### Primary Use Case: Natural Language → Presentation

**User says:**
> "Create a 4-stage sales funnel showing our Q4 pipeline: 10K leads, 2.5K qualified, 500 proposals, 100 closed"

**System delivers:**
- Professional PPTX with exact content
- Correctly scaled funnel with 4 stages
- All labels and values populated
- Visual design preserved from template

---

### Use Case 1: Generate from Prompt
```
User: "Create a sales funnel for enterprise SaaS:
       visitors 50K, trials 10K, paid 2K, enterprise 500"

System:
1. Semantic search → finds "hollow_funnel" template
2. LLM extracts → 4 stages with labels and values
3. Generates → 4-stage funnel with user's exact content
```

### Use Case 2: Scale Stage Count
```
User: "Create a 6-stage marketing funnel:
       awareness, interest, consideration, intent, evaluation, purchase"

System:
1. Finds 4-stage template
2. Scales to 6 stages (calculates positions, clones elements)
3. Applies all 6 labels correctly positioned
```

### Use Case 3: Different Template Types
```
User: "Create a project timeline with 5 milestones"
→ Selects timeline template, generates 5 events

User: "Compare Basic, Pro, and Enterprise plans"
→ Selects comparison template, generates 3 columns

User: "Show our org chart: CEO → 3 VPs → 9 directors"
→ Selects org chart template, generates hierarchy
```

### Use Case 4: Partial Information
```
User: "Create a funnel for lead generation"

System:
1. Matches funnel template
2. LLM generates reasonable stage names:
   Awareness → Interest → Decision → Action
3. Values left blank or with placeholders
```

### Use Case 5: Rich Context
```
User: "We're a B2B software company. Our funnel starts with
       website visitors (100K/month), then demo requests (5K),
       qualified opportunities (1.2K), and closed deals (300).
       Show conversion rates."

System:
1. Extracts: 4 stages with values
2. Calculates: 5%, 24%, 25% conversion rates
3. Generates: funnel with values AND percentages
```

### Use Case 6: Quick Variations
```
User: "Same funnel but with 3 stages"
→ Regenerates with 3 stages

User: "Same funnel for EMEA region"
→ Regenerates with updated title
```

### Use Case 7: Template Discovery
```
User: "What templates do you have for process flows?"

System:
→ Returns: funnel, timeline, process_flow, journey_map
→ Shows descriptions and capabilities
```

### Use Case 8: Learn New Templates
```
Admin: "Learn this template: comparison_table.pptx"

System:
1. Parses annotated PPTX
2. Extracts all elements + XML blobs
3. Detects scaling patterns
4. Indexes for semantic search
→ Template available for generation
```

---

### Real-World User Journeys

**Sales Leader:**
> "I need a board deck showing our Q4 pipeline: 500 leads, 120 opportunities, 45 proposals, 12 closed"
>
> → Gets: Professional funnel in ~10 seconds

**Marketing Manager:**
> "Create a 6-stage customer journey: Ad → Visit → Download → Demo → Trial → Paid"
>
> → Gets: Scaled journey visualization in ~10 seconds

**Product Manager:**
> "Compare pricing: Starter $9/5 users, Pro $29/25 users, Enterprise $99/unlimited"
>
> → Gets: Comparison table in ~10 seconds

---

### Key Benefits

| Benefit | Description |
|---------|-------------|
| **No design skills** | Natural language → professional output |
| **Instant results** | Seconds instead of hours |
| **Consistent branding** | All outputs from vetted templates |
| **Flexible scaling** | Any stage count from any template |
| **Accurate content** | LLM extracts exactly what user specified |
| **No file dependency** | Everything stored in database |

---

## Vision

A system where users provide a natural language prompt (e.g., "Create a sales funnel for our Q4 pipeline") and the system:
1. Searches thousands of learned templates
2. Selects the best match based on semantic understanding
3. Generates a complete deck with user's content

## Current State vs Target State

| Aspect | Current | Target |
|--------|---------|--------|
| Storage | Metadata + source PPTX path | Full element storage in DB |
| Retrieval | Re-opens source PPTX file | Reconstructs from DB |
| Search | By style name only | Semantic search via embeddings |
| Scaling | Works but reopens source | Works from stored elements |

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           USER FLOW                                     │
├─────────────────────────────────────────────────────────────────────────┤
│  User Prompt ──► Semantic Search ──► Template Selection ──► Generation │
│  "Q4 sales      Vector DB match    Best funnel template   3-stage deck │
│   funnel"       + content analysis  with callouts          with content│
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│                         LEARNING PIPELINE                               │
├─────────────────────────────────────────────────────────────────────────┤
│  Annotated    Parse Naming    Extract        Store in      Generate    │
│  PPTX     ──► Convention  ──► Elements  ──►  Database  ──► Embeddings  │
│               (Stage N X)     + XML blobs    (SQLite)      (Vector DB) │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│                        GENERATION PIPELINE                              │
├─────────────────────────────────────────────────────────────────────────┤
│  Template    Load Elements   Calculate    Assemble    Apply      Save  │
│  Match   ──► from DB      ──► Positions ──► Slide  ──► Content ──► PPTX│
│              (XML blobs)     (N stages)    (groups)   (from prompt)    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Database Schema

### Core Tables

```sql
-- Templates (one per annotated PPTX)
CREATE TABLE templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    template_type TEXT,           -- funnel, timeline, comparison, etc.
    description TEXT,             -- AI-generated description for search
    slide_width INTEGER,          -- EMU
    slide_height INTEGER,         -- EMU
    stage_count INTEGER,
    layout_orientation TEXT,      -- vertical, horizontal, circular
    created_at TIMESTAMP,
    embedding BLOB                -- Vector embedding for semantic search
);

-- Elements (all shapes from template, parsed by naming convention)
CREATE TABLE elements (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),

    -- Naming convention parsed fields
    item_keyword TEXT,            -- Stage, Step, Card, etc.
    item_index INTEGER,           -- 1, 2, 3, etc.
    element_type TEXT,            -- Shape, Label, Value, Icon, etc.
    sub_type TEXT,                -- Title, Description, Icon, etc.
    modifier TEXT,                -- Decorative, Primary, Featured, etc.
    full_name TEXT,               -- Original shape name

    -- Element classification
    category TEXT,                -- content, visual, structural, decorative, contextual
    zone_type TEXT,               -- title, label, value, description, etc.
    content_type TEXT,            -- text, number, image, shape
    is_repeating BOOLEAN,         -- True if part of Stage N pattern

    -- Geometry
    x INTEGER,                    -- EMU
    y INTEGER,                    -- EMU
    width INTEGER,                -- EMU
    height INTEGER,               -- EMU
    rotation REAL,

    -- Visual properties
    fill_color TEXT,              -- Hex color or gradient spec
    stroke_color TEXT,
    stroke_width REAL,
    opacity REAL,

    -- Raw XML (for perfect reconstruction)
    xml_blob TEXT,                -- Full OOXML element as string

    -- Hierarchy
    parent_element_id TEXT,       -- For grouped elements
    z_order INTEGER,              -- Stacking order

    -- Text content (for content elements)
    placeholder_text TEXT,        -- Original text (e.g., "Awareness")
    font_family TEXT,
    font_size REAL,
    font_color TEXT,
    text_align TEXT
);

-- Stage patterns (learned relationships between stages)
CREATE TABLE stage_patterns (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),
    pattern_type TEXT,            -- geometry_progression, color_sequence, connector_style

    -- Geometry progression (for scaling)
    width_ratio REAL,             -- Each stage width relative to previous
    height_ratio REAL,
    x_delta REAL,                 -- Horizontal shift per stage
    y_delta REAL,                 -- Vertical shift per stage

    -- Spacing
    gap_between_stages REAL,

    -- Color progression
    color_palette TEXT,           -- JSON array of colors

    -- Connector info
    connector_element_ids TEXT    -- JSON array of connector element IDs
);

-- Content zones (where user content goes)
CREATE TABLE content_zones (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),
    element_id TEXT REFERENCES elements(id),

    zone_name TEXT,               -- title, stage_1_label, stage_1_value, etc.
    zone_type TEXT,               -- text, number, image, date
    is_required BOOLEAN,
    default_content TEXT,         -- Placeholder content

    -- Constraints
    max_length INTEGER,           -- For text
    format_hint TEXT              -- e.g., "$X.XM", "XX%"
);

-- Template tags (for search/filtering)
CREATE TABLE template_tags (
    template_id TEXT REFERENCES templates(id),
    tag TEXT,                     -- sales, funnel, timeline, comparison, etc.
    confidence REAL,              -- How confident we are in this tag
    PRIMARY KEY (template_id, tag)
);
```

---

## Learning Pipeline (Detailed)

### Step 1: Parse Annotated PPTX

```python
def learn_template(pptx_path: str) -> str:
    """
    Learn a template from an annotated PPTX.
    Returns template_id.
    """
    prs = Presentation(pptx_path)
    slide = prs.slides[0]

    # 1. Create template record
    template_id = generate_id()
    template = {
        'id': template_id,
        'name': extract_title(slide),
        'template_type': detect_template_type(slide),  # funnel, timeline, etc.
        'slide_width': prs.slide_width,
        'slide_height': prs.slide_height,
    }

    # 2. Parse all shapes using naming convention
    elements = []
    for shape in slide.shapes:
        element = parse_shape(shape, template_id)
        elements.append(element)

    # 3. Detect stage patterns
    stage_patterns = analyze_stage_progression(elements)

    # 4. Identify content zones
    content_zones = extract_content_zones(elements)

    # 5. Generate description and embedding
    description = generate_template_description(template, elements)
    embedding = generate_embedding(description)

    # 6. Store everything
    db.save_template(template)
    db.save_elements(elements)
    db.save_stage_patterns(stage_patterns)
    db.save_content_zones(content_zones)
    db.save_embedding(template_id, embedding)

    return template_id
```

### Step 2: Parse Shape Names (Naming Convention)

```python
import re

NAMING_PATTERN = re.compile(
    r'^(?P<item>Stage|Step|Card|Event|Node|Level|Item|Metric|Column|Row)\s*'
    r'(?P<index>\d+)\s*'
    r'(?P<element_type>Shape|Label|Value|Icon|Callout|Container|Connector|Decorative)?\s*'
    r'(?P<sub_type>Text|Title|Description|Icon|Primary|Secondary)?\s*'
    r'(?P<modifier>Decorative|Featured|Active|Primary)?$',
    re.IGNORECASE
)

def parse_shape_name(name: str) -> dict:
    """
    Parse shape name following the annotation spec.

    Examples:
    - "Stage 1 Shape" → {item: "Stage", index: 1, element_type: "Shape"}
    - "Stage 2 Label Icon" → {item: "Stage", index: 2, element_type: "Label", sub_type: "Icon"}
    - "Stage 3 Decorative Connector" → {item: "Stage", index: 3, modifier: "Decorative", element_type: "Connector"}
    - "Title" → {element_type: "Title", category: "content"}
    """
    # Try repeating pattern first
    match = NAMING_PATTERN.match(name)
    if match:
        return {
            'item_keyword': match.group('item'),
            'item_index': int(match.group('index')),
            'element_type': match.group('element_type'),
            'sub_type': match.group('sub_type'),
            'modifier': match.group('modifier'),
            'is_repeating': True,
            'category': classify_element(match.group('element_type'), match.group('modifier'))
        }

    # Check for standalone elements
    if name in ['Title', 'Subtitle', 'Header', 'Footer']:
        return {
            'element_type': name,
            'category': 'content',
            'is_repeating': False
        }

    return {'full_name': name, 'is_repeating': False}
```

### Step 3: Store XML Blobs

```python
from lxml import etree

def extract_element_xml(shape) -> str:
    """
    Extract the complete OOXML for a shape.
    This allows perfect reconstruction without the source file.
    """
    element = shape._element
    # Serialize to string
    xml_string = etree.tostring(element, encoding='unicode')
    return xml_string

def store_element(shape, template_id: str) -> dict:
    parsed = parse_shape_name(shape.name)

    return {
        'id': generate_id(),
        'template_id': template_id,
        'full_name': shape.name,
        **parsed,

        # Geometry
        'x': shape.left,
        'y': shape.top,
        'width': shape.width,
        'height': shape.height,

        # XML blob for reconstruction
        'xml_blob': extract_element_xml(shape),

        # Extract visual properties
        'fill_color': extract_fill_color(shape),
        'stroke_color': extract_stroke_color(shape),
    }
```

---

## Generation Pipeline (Detailed)

### Step 1: Semantic Search

```python
def find_best_template(user_prompt: str, content: dict) -> str:
    """
    Find the best template for the user's request.

    Args:
        user_prompt: "Create a sales funnel showing our Q4 pipeline"
        content: {
            'stages': ['Awareness', 'Interest', 'Decision', 'Action'],
            'values': ['10,000', '2,500', '500', '100'],
            ...
        }

    Returns:
        template_id of best match
    """
    # 1. Generate embedding for user prompt
    prompt_embedding = generate_embedding(user_prompt)

    # 2. Vector similarity search
    candidates = vector_db.search(prompt_embedding, top_k=10)

    # 3. Filter by requirements
    #    - Stage count compatibility
    #    - Content zone availability
    filtered = []
    for template_id, score in candidates:
        template = db.get_template(template_id)
        if is_compatible(template, content):
            filtered.append((template_id, score))

    # 4. Re-rank by content fit
    best = rerank_by_content_fit(filtered, content)

    return best[0]
```

### Step 2: Generate from Database

```python
def generate_from_db(template_id: str, target_stages: int, content: dict) -> str:
    """
    Generate a PPTX purely from database, no source file needed.
    """
    # 1. Load template metadata
    template = db.get_template(template_id)

    # 2. Load all elements
    elements = db.get_elements(template_id)

    # 3. Load stage patterns
    patterns = db.get_stage_patterns(template_id)

    # 4. Create new presentation
    prs = Presentation()
    prs.slide_width = template['slide_width']
    prs.slide_height = template['slide_height']
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    # 5. Calculate positions for target stage count
    stage_positions = calculate_stage_positions(
        patterns,
        source_stages=template['stage_count'],
        target_stages=target_stages
    )

    # 6. Reconstruct elements
    for element in elements:
        if element['is_repeating']:
            # Repeating elements: clone for each target stage
            for stage_idx, pos in enumerate(stage_positions):
                if should_include_element(element, stage_idx, target_stages):
                    cloned_xml = clone_and_transform_xml(
                        element['xml_blob'],
                        element,
                        pos,
                        stage_idx
                    )
                    insert_xml_to_slide(slide, cloned_xml)
        else:
            # Non-repeating elements: insert as-is
            insert_xml_to_slide(slide, element['xml_blob'])

    # 7. Apply user content
    apply_content(slide, content)

    # 8. Save
    output_path = f"output/generated_{template_id}.pptx"
    prs.save(output_path)
    return output_path

def clone_and_transform_xml(xml_blob: str, element: dict, target_pos: dict, stage_idx: int) -> str:
    """
    Clone an XML element and transform its position.
    Preserves geometry by translating all coordinates.
    """
    root = etree.fromstring(xml_blob)

    # Calculate delta from original position
    delta_x = target_pos['x'] - element['x']
    delta_y = target_pos['y'] - element['y']

    # Apply translation to all position attributes
    translate_element(root, delta_x, delta_y)

    return etree.tostring(root, encoding='unicode')
```

---

## What Gets Stored Per Element

| Field | Example | Purpose |
|-------|---------|---------|
| `full_name` | "Stage 1 Shape" | Original PowerPoint name |
| `item_keyword` | "Stage" | Identifies repeating pattern |
| `item_index` | 1 | Which stage/item |
| `element_type` | "Shape" | Primary classification |
| `category` | "structural" | How to handle during generation |
| `x, y, width, height` | EMU values | Position/size |
| `xml_blob` | Full OOXML | Perfect reconstruction |
| `fill_color` | "#93C5FC" | For color manipulation |
| `placeholder_text` | "Awareness" | For content replacement |

---

## Technology Choices

| Component | Choice | Rationale |
|-----------|--------|-----------|
| **Embeddings** | OpenAI `text-embedding-3-small` | Best quality, cost-effective |
| **Vector DB** | ChromaDB | Dedicated vector DB, good for scale |
| **Content Extraction** | LLM (Claude/GPT) | Parse user prompt → structured content |

---

## Semantic Search with ChromaDB

### Setup

```python
import chromadb
from chromadb.config import Settings

# Initialize ChromaDB
client = chromadb.PersistentClient(path="data/chroma_db")
collection = client.get_or_create_collection(
    name="templates",
    metadata={"hnsw:space": "cosine"}
)
```

### Embedding Generation (OpenAI)

```python
import openai

def generate_embedding(text: str) -> list[float]:
    """Generate embedding using OpenAI."""
    response = openai.embeddings.create(
        model="text-embedding-3-small",
        input=text
    )
    return response.data[0].embedding

def generate_template_description(template: dict, elements: list) -> str:
    """Generate rich description for semantic search."""
    stage_elements = [e for e in elements if e.get('item_keyword') == 'Stage']
    stage_count = max([e['item_index'] for e in stage_elements], default=0)

    has_callouts = any('Callout' in e['full_name'] for e in elements)
    has_icons = any('Icon' in e['full_name'] for e in elements)

    return f"""
    Template: {template['template_type']} with {stage_count} stages
    Features: {'callouts, ' if has_callouts else ''}{'icons, ' if has_icons else ''}visual connectors
    Use cases: sales funnels, conversion pipelines, marketing flows, process visualization
    """
```

### Index Template

```python
def index_template(template_id: str, description: str):
    """Add template to ChromaDB for semantic search."""
    embedding = generate_embedding(description)

    collection.add(
        ids=[template_id],
        embeddings=[embedding],
        metadatas=[{
            "template_type": template['template_type'],
            "stage_count": template['stage_count']
        }],
        documents=[description]
    )
```

### Search Templates

```python
def search_templates(query: str, n_results: int = 5) -> list[dict]:
    """Search for templates matching user query."""
    query_embedding = generate_embedding(query)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results
    )

    return [
        {
            'template_id': results['ids'][0][i],
            'score': 1 - results['distances'][0][i],  # Convert distance to similarity
            'description': results['documents'][0][i]
        }
        for i in range(len(results['ids'][0]))
    ]
```

---

## LLM Content Extraction

### Overview

User provides natural language prompt → LLM extracts structured content → System maps to content zones.

### Content Extraction Prompt

```python
EXTRACTION_PROMPT = """
You are extracting content for a presentation template.

Template type: {template_type}
Available content zones:
{content_zones}

User request:
{user_prompt}

Extract content for each zone. If the user didn't specify a value, generate an appropriate one.
Return JSON matching this schema:

{
  "title": "string",
  "subtitle": "string (optional)",
  "stages": [
    {
      "label": "string",
      "value": "string (optional)",
      "description": "string (optional)"
    }
  ]
}
"""

async def extract_content(user_prompt: str, template: dict, zones: list) -> dict:
    """Use LLM to extract/generate content from user prompt."""

    zone_descriptions = "\n".join([
        f"- {z['zone_name']}: {z['zone_type']} ({'required' if z['is_required'] else 'optional'})"
        for z in zones
    ])

    response = await anthropic.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{
            "role": "user",
            "content": EXTRACTION_PROMPT.format(
                template_type=template['template_type'],
                content_zones=zone_descriptions,
                user_prompt=user_prompt
            )
        }]
    )

    return json.loads(response.content[0].text)
```

### Example Flow

**User prompt:**
> "Create a sales funnel for our SaaS product. We get 10,000 visitors, 2,000 sign up for trial, 500 become paying customers, and 100 upgrade to enterprise."

**LLM extracts:**
```json
{
  "title": "SaaS Sales Funnel",
  "stages": [
    {"label": "Website Visitors", "value": "10,000"},
    {"label": "Trial Signups", "value": "2,000"},
    {"label": "Paying Customers", "value": "500"},
    {"label": "Enterprise Upgrades", "value": "100"}
  ]
}
```

**System applies to template:**
- Stage 1 Label Text → "Website Visitors"
- Stage 1 Value → "10,000"
- Stage 2 Label Text → "Trial Signups"
- etc.

---

## Full User Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ 1. USER PROMPT                                                              │
│    "Create a 4-stage sales funnel showing our Q4 pipeline:                  │
│     10K leads → 2.5K qualified → 500 proposals → 100 closed"                │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 2. SEMANTIC SEARCH (ChromaDB)                                               │
│    Query: "4-stage sales funnel"                                            │
│    Results:                                                                 │
│    - hollow_funnel (score: 0.92) ← BEST MATCH                              │
│    - simple_funnel (score: 0.85)                                           │
│    - timeline_4step (score: 0.71)                                          │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 3. LLM CONTENT EXTRACTION (Claude)                                          │
│    Input: User prompt + template zones                                      │
│    Output:                                                                  │
│    {                                                                        │
│      "title": "Q4 Sales Pipeline",                                         │
│      "stages": [                                                            │
│        {"label": "Leads", "value": "10,000"},                              │
│        {"label": "Qualified", "value": "2,500"},                           │
│        {"label": "Proposals", "value": "500"},                             │
│        {"label": "Closed", "value": "100"}                                 │
│      ]                                                                      │
│    }                                                                        │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 4. GENERATION (From DB)                                                     │
│    - Load elements from SQLite (XML blobs)                                 │
│    - Calculate positions for 4 stages                                      │
│    - Clone repeating elements                                              │
│    - Apply content to zones                                                │
│    - Save PPTX                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 5. OUTPUT                                                                   │
│    output/q4_sales_pipeline.pptx                                           │
│    - Professional funnel with user's exact content                         │
│    - No source file needed                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Dependencies

```bash
pip install chromadb openai anthropic python-pptx lxml
```

---

## Infographic Geometry & Alignment

### The Problem
Individual element positions aren't enough. We need to understand how elements **relate to each other** and to the slide:

```
Example relationships in uploadfunnel.pptx:
- Stage shapes: ALL centered at slide center (X=6.67")
- Icons: centered on their stage shape
- Callouts: alternate LEFT/RIGHT (Stage 1=right, Stage 2=left, etc.)
- Connectors: link stage shape edge to callout
```

### What We Store: Layout Zones

```sql
-- Layout zones define WHERE element types should be placed
CREATE TABLE layout_zones (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),

    zone_name TEXT,              -- 'stage_shapes', 'callouts_left', 'callouts_right', 'icons'
    zone_type TEXT,              -- 'center', 'left', 'right', 'relative'

    -- Absolute positioning (for 'center', 'left', 'right')
    anchor_x TEXT,               -- 'slide_center', 'slide_left', 'slide_right', 'percentage'
    anchor_x_value REAL,         -- 6.67" or percentage like 0.5

    -- Bounds
    min_x REAL,
    max_x REAL,
    min_y REAL,
    max_y REAL
);

-- Example data for uploadfunnel.pptx:
-- zone: 'stage_shapes', anchor='slide_center', anchor_x_value=6.67
-- zone: 'callouts_right', min_x=9.0, max_x=12.0
-- zone: 'callouts_left', min_x=1.5, max_x=4.5
-- zone: 'icons', anchor='stage_center' (relative to stage)
```

### What We Store: Alignment Rules

```sql
-- Alignment rules define HOW elements relate to each other
CREATE TABLE alignment_rules (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),

    rule_type TEXT,              -- 'center_on', 'align_to_edge', 'offset_from', 'alternate_sides'

    source_element_pattern TEXT, -- Regex: 'Stage \d+ Icon'
    target_element_pattern TEXT, -- Regex: 'Stage \d+ Shape'

    -- For 'center_on': center source on target
    -- For 'align_to_edge': which edge
    alignment_axis TEXT,         -- 'x', 'y', 'both'
    edge TEXT,                   -- 'left', 'right', 'top', 'bottom', 'center'

    -- For 'offset_from': distance from target
    offset_x REAL,
    offset_y REAL,

    -- For 'alternate_sides': pattern
    alternation_pattern TEXT     -- 'odd_right_even_left'
);

-- Example rules for uploadfunnel.pptx:
-- rule: Icons center_on Stage Shapes (X axis)
-- rule: Callouts alternate_sides 'odd_right_even_left'
-- rule: Connectors align_to_edge of Stage Shape (right/left based on callout side)
```

### What We Store: Element Relationships

```sql
-- Direct relationships between specific elements
CREATE TABLE element_relationships (
    id TEXT PRIMARY KEY,
    template_id TEXT REFERENCES templates(id),

    source_element_id TEXT REFERENCES elements(id),
    target_element_id TEXT REFERENCES elements(id),

    relationship_type TEXT,      -- 'centered_on', 'left_of', 'right_of', 'connected_to'

    -- Offsets (how far source is from target)
    offset_x REAL,
    offset_y REAL,

    -- For connectors: which edges connect
    source_anchor TEXT,          -- 'center', 'left', 'right'
    target_anchor TEXT
);

-- Example: Stage 1 Icon centered_on Stage 1 Shape, offset_x=0.002"
-- Example: Stage 1 Callout right_of Stage 1 Shape, offset_x=3.31"
-- Example: Stage 1 Connector connected_to Stage 1 Callout
```

### Learning Alignment

```python
def learn_alignment_rules(template_id: str, elements: list) -> list:
    """
    Analyze elements to detect alignment rules.
    """
    rules = []
    slide_center = 6.67

    # Group elements by stage
    stages = group_by_stage(elements)

    for stage_num, stage_elements in stages.items():
        shape = get_element_by_type(stage_elements, 'Shape')
        icon = get_element_by_type(stage_elements, 'Icon')
        callout = get_element_by_type(stage_elements, 'Callout')

        if shape and icon:
            # Check if icon is centered on shape
            offset = icon['cx'] - shape['cx']
            if abs(offset) < 0.1:  # Within 0.1"
                rules.append({
                    'type': 'center_on',
                    'source': f'Stage {stage_num} Icon',
                    'target': f'Stage {stage_num} Shape',
                    'axis': 'x'
                })

        if shape and callout:
            # Check callout side
            side = 'right' if callout['x'] > slide_center else 'left'
            rules.append({
                'type': 'positioned',
                'element': f'Stage {stage_num} Callout',
                'side': side,
                'offset_from_shape': callout['x'] - shape['right'] if side == 'right' else shape['x'] - callout['right']
            })

    # Detect alternation pattern
    callout_sides = [(stage_num, 'right' if stages[stage_num]['callout']['x'] > slide_center else 'left')
                     for stage_num in sorted(stages.keys())
                     if 'callout' in stages[stage_num]]

    if is_alternating(callout_sides):
        rules.append({
            'type': 'alternate_sides',
            'pattern': 'odd_right_even_left',
            'applies_to': 'Callout'
        })

    return rules
```

### Applying Alignment During Generation

```python
def position_element(element: dict, stage_idx: int, rules: list, stage_positions: list) -> dict:
    """
    Position an element using alignment rules, not just stored coordinates.
    """
    stage_pos = stage_positions[stage_idx]
    new_pos = {}

    for rule in rules:
        if matches_element(element, rule['source']):
            if rule['type'] == 'center_on':
                # Center this element on its stage shape
                new_pos['cx'] = stage_pos['cx']  # Stage center X
                new_pos['cy'] = stage_pos['cy'] + rule.get('offset_y', 0)

            elif rule['type'] == 'alternate_sides':
                # Determine side based on stage index
                if rule['pattern'] == 'odd_right_even_left':
                    side = 'right' if (stage_idx + 1) % 2 == 1 else 'left'

                if side == 'right':
                    new_pos['x'] = stage_pos['right'] + rule['offset']
                else:
                    new_pos['right'] = stage_pos['x'] - rule['offset']

    return new_pos
```

### Example: Scaling 4 → 5 Stages with Alignment

```
Source (4 stages):
  Stage 1: Shape=center, Callout=RIGHT, Icon=center
  Stage 2: Shape=center, Callout=LEFT,  Icon=center
  Stage 3: Shape=center, Callout=RIGHT, Icon=center
  Stage 4: Shape=center, Callout=LEFT,  Icon=center

Target (5 stages - applying rules):
  Stage 1: Shape=center, Callout=RIGHT, Icon=center  (odd=right)
  Stage 2: Shape=center, Callout=LEFT,  Icon=center  (even=left)
  Stage 3: Shape=center, Callout=RIGHT, Icon=center  (odd=right)
  Stage 4: Shape=center, Callout=LEFT,  Icon=center  (even=left)
  Stage 5: Shape=center, Callout=RIGHT, Icon=center  (odd=right) ← NEW
```

The 5th stage callout goes on the RIGHT because the rule says "odd stages = right".

---

## Stage Scaling: How 3→5 Works

### What We Store

```sql
-- Stage patterns (learned from source)
stage_patterns:
  template_id: "hollow_funnel"
  base_x: 4.30"          -- First stage X position
  base_y: 2.19"          -- First stage Y position
  base_width: 4.73"      -- First stage width
  base_height: 1.75"     -- First stage height
  x_delta: 0.35"         -- X shift per stage
  y_delta: 1.20"         -- Y shift per stage (includes gap)
  width_ratio: 0.85      -- Each stage is 85% of previous
  gap: 0.55"             -- Gap between stages
```

### Position Calculation

```python
def calculate_stage_positions(pattern: dict, target_count: int) -> list:
    positions = []
    for i in range(target_count):
        positions.append({
            'x': pattern['base_x'] + i * pattern['x_delta'],
            'y': pattern['base_y'] + i * pattern['y_delta'],
            'width': pattern['base_width'] * (pattern['width_ratio'] ** i),
            'height': pattern['base_height']
        })
    return positions

# For 5 stages:
# Stage 1: (4.30", 2.19") width=4.73"
# Stage 2: (4.65", 3.39") width=4.02"
# Stage 3: (5.00", 4.59") width=3.42"
# Stage 4: (5.35", 5.79") width=2.91"
# Stage 5: (5.70", 6.99") width=2.47"
```

### Source Stage Selection

```python
def select_source_stage(target_idx: int, target_count: int, source_count: int) -> int:
    """
    Map target stage index to source stage index.
    First→First, Last→Last, Middle→Interpolate
    """
    if target_idx == 0:
        return 0
    if target_idx == target_count - 1:
        return source_count - 1

    t = target_idx / (target_count - 1)
    return round(t * (source_count - 1))

# 3 source → 5 target:
# Target 1 → Source 1 (first)
# Target 2 → Source 1 (t=0.25 → 0.5 → round to 1)
# Target 3 → Source 2 (t=0.5 → 1.0 → round to 1 or 2)
# Target 4 → Source 2 (t=0.75 → 1.5 → round to 2)
# Target 5 → Source 3 (last)
```

### What Gets Cloned Per Stage

For each target stage, we clone ALL elements from the source stage:

| Element Type | Example | Action |
|--------------|---------|--------|
| Shape | `Stage 1 Shape` | Clone, transform position, scale width |
| Label Icon | `Stage 1 Label Icon` | Clone, transform position |
| Callout | `Stage 1 Callout Text` | Clone group + children, transform |
| Connector | `Stage 1 Decorative Connector` | Clone, transform position |

### Geometry Preservation

```python
def transform_xml(xml: str, source_pos: dict, target_pos: dict) -> str:
    """
    Transform XML blob to new position while preserving geometry.
    """
    root = etree.fromstring(xml)

    # Calculate deltas
    delta_x = target_pos['x'] - source_pos['x']
    delta_y = target_pos['y'] - source_pos['y']
    scale = target_pos['width'] / source_pos['width']

    # CRITICAL: Update ALL coordinate pairs together
    for xfrm in root.findall('.//a:xfrm', NS):
        off = xfrm.find('a:off', NS)
        ch_off = xfrm.find('a:chOff', NS)

        # Translate
        new_x = int(off.get('x')) + int(delta_x * EMU)
        new_y = int(off.get('y')) + int(delta_y * EMU)

        off.set('x', str(new_x))
        off.set('y', str(new_y))

        # IDENTITY: chOff matches off
        if ch_off is not None:
            ch_off.set('x', str(new_x))
            ch_off.set('y', str(new_y))

        # Scale width if needed
        if scale != 1.0:
            ext = xfrm.find('a:ext', NS)
            ch_ext = xfrm.find('a:chExt', NS)
            new_cx = int(int(ext.get('cx')) * scale)
            ext.set('cx', str(new_cx))
            if ch_ext is not None:
                ch_ext.set('cx', str(new_cx))

    return etree.tostring(root, encoding='unicode')
```

### Content Zones for New Stages

When scaling from 3 to 5 stages, we dynamically create content zones:

```python
# Source has zones for stages 1, 2, 3
# Target needs zones for stages 1, 2, 3, 4, 5

for stage_idx in range(1, target_count + 1):
    zones.append({
        'zone_name': f'stage_{stage_idx}_label',
        'zone_type': 'text',
        'default': f'Stage {stage_idx}'
    })
    zones.append({
        'zone_name': f'stage_{stage_idx}_value',
        'zone_type': 'number',
        'default': ''
    })
```

The LLM will extract content for all 5 stages:
```json
{
  "stages": [
    {"label": "Awareness", "value": "10,000"},
    {"label": "Interest", "value": "5,000"},
    {"label": "Consideration", "value": "2,000"},
    {"label": "Intent", "value": "500"},
    {"label": "Purchase", "value": "100"}
  ]
}
```

---

## Files to Create/Modify

| File | Action | Purpose |
|------|--------|---------|
| `scripts/schema.sql` | CREATE | Database schema |
| `scripts/db_interface.py` | MODIFY | Add new tables/queries |
| `scripts/name_parser.py` | CREATE | Parse naming convention |
| `scripts/template_learner.py` | CREATE | Learn from annotated PPTX |
| `scripts/template_generator.py` | CREATE | Generate from DB |
| `scripts/semantic_search.py` | CREATE | ChromaDB + OpenAI embeddings |
| `scripts/content_extractor.py` | CREATE | LLM content extraction |
| `scripts/unified_pipeline.py` | MODIFY | Integrate new system |
| `scripts/api.py` | CREATE | User-facing API/CLI |

---

## Verification Plan

### 1. Learning Verification
```bash
# Learn template
python scripts/template_learner.py learn data/uploadfunnel.pptx

# Verify SQLite storage
sqlite3 data/shapes.db "SELECT COUNT(*) FROM elements WHERE template_id='...'"
# Should show 20+ elements

# Verify XML blobs stored
sqlite3 data/shapes.db "SELECT full_name, LENGTH(xml_blob) FROM elements LIMIT 5"

# Verify ChromaDB indexing
python -c "import chromadb; c=chromadb.PersistentClient('data/chroma_db'); print(c.get_collection('templates').count())"
```

### 2. Generation Verification (DB-Only)
```bash
# CRITICAL TEST: Generate WITHOUT source file
mv data/uploadfunnel.pptx data/uploadfunnel.pptx.bak

# Generate from DB only
python scripts/template_generator.py generate <template_id> --stages 3 --output test.pptx

# Restore and compare visually
mv data/uploadfunnel.pptx.bak data/uploadfunnel.pptx
start test.pptx  # Open in PowerPoint
```

### 3. Semantic Search Verification
```bash
# Test various queries
python scripts/semantic_search.py search "sales funnel"
python scripts/semantic_search.py search "4-stage pipeline"
python scripts/semantic_search.py search "conversion visualization"
# All should return funnel template with high scores
```

### 4. End-to-End Test
```bash
# Full user flow
python scripts/api.py generate \
  --prompt "Create a sales funnel for our SaaS: 10K visitors, 2K trials, 500 paid, 100 enterprise" \
  --output output/saas_funnel.pptx

# Verify output
start output/saas_funnel.pptx
```

---

## Implementation Phases (Detailed)

---

### Phase 1: Core Storage & Name Parsing

**Goal:** Store all elements from annotated PPTX in database with parsed naming convention.

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/schema.sql` | Database schema for all tables |
| `scripts/name_parser.py` | Parse annotation naming convention |
| `scripts/template_learner.py` | Extract and store from PPTX |

**Tasks:**
1. [ ] Create database schema
   ```sql
   -- templates, elements, stage_patterns, content_zones tables
   ```
2. [ ] Implement `name_parser.py`
   - Parse patterns: `Stage N ElementType SubType Modifier`
   - Handle standalone elements: `Title`, `Subtitle`
   - Return structured dict with all parsed fields

3. [ ] Implement `template_learner.py`
   - Open PPTX, iterate all shapes
   - Parse each shape name
   - Extract XML blob: `etree.tostring(shape._element)`
   - Store geometry: x, y, width, height
   - Extract fill/stroke colors
   - Detect stage patterns (position/size progression)
   - Identify content zones

**Phase 1 Tests:**
```bash
# Test 1: Name parsing
python -c "
from name_parser import parse_shape_name
assert parse_shape_name('Stage 1 Shape') == {'item_keyword': 'Stage', 'item_index': 1, 'element_type': 'Shape', ...}
assert parse_shape_name('Stage 2 Label Icon') == {'item_keyword': 'Stage', 'item_index': 2, 'element_type': 'Label', 'sub_type': 'Icon', ...}
assert parse_shape_name('Title') == {'element_type': 'Title', 'is_repeating': False, ...}
print('Name parsing: PASSED')
"

# Test 2: Learning
python scripts/template_learner.py learn data/uploadfunnel.pptx --verbose

# Test 3: Verify storage
sqlite3 data/shapes.db "
SELECT COUNT(*) as element_count FROM elements;
SELECT full_name, item_keyword, item_index, element_type FROM elements LIMIT 10;
SELECT full_name, LENGTH(xml_blob) as xml_size FROM elements WHERE xml_blob IS NOT NULL LIMIT 5;
"
# Expected: 20+ elements, all with xml_blob stored

# Test 4: Verify stage patterns
sqlite3 data/shapes.db "
SELECT * FROM stage_patterns;
"
# Expected: width_ratio ~0.85, y_delta ~1.2"

# Test 5: Verify content zones
sqlite3 data/shapes.db "
SELECT zone_name, zone_type, is_required FROM content_zones;
"
# Expected: stage_1_label, stage_1_value, title, etc.
```

**Handover Artifacts:**
- [ ] Database with populated tables
- [ ] Test script: `tests/test_phase1.py`
- [ ] Sample query outputs documented

---

### Phase 2: DB-Only Generation

**Goal:** Generate PPTX purely from database, no source file required.

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/template_generator.py` | Reconstruct PPTX from DB |
| `scripts/xml_transformer.py` | Transform XML with position deltas |

**Tasks:**
1. [ ] Implement XML transformation
   - Translate all coordinates by delta
   - Scale widths if needed
   - Maintain IDENTITY transforms (off = chOff)

2. [ ] Implement stage position calculator
   - Use stored stage patterns
   - Calculate positions for N target stages
   - Handle interpolation for stage count changes

3. [ ] Implement element cloning
   - Select source stage for each target stage
   - Clone all elements (Shape, Label, Callout, Connector)
   - Apply transformation

4. [ ] Implement slide assembly
   - Create blank presentation
   - Insert transformed XML elements
   - Maintain z-order

**Phase 2 Tests:**
```bash
# Test 1: Same stage count (4→4) - should match source exactly
python scripts/template_generator.py generate <template_id> --stages 4 --output output/test_4stage.pptx

# Verify geometry matches
python -c "
from pptx import Presentation
src = Presentation('data/uploadfunnel.pptx')
gen = Presentation('output/test_4stage.pptx')

for src_shape, gen_shape in zip(src.slides[0].shapes, gen.slides[0].shapes):
    assert abs(src_shape.left - gen_shape.left) < 100, f'{src_shape.name} left mismatch'
    assert abs(src_shape.top - gen_shape.top) < 100, f'{src_shape.name} top mismatch'
print('4-stage geometry: PASSED')
"

# Test 2: Fewer stages (4→3)
python scripts/template_generator.py generate <template_id> --stages 3 --output output/test_3stage.pptx

# Verify 3 stage groups
python -c "
from pptx import Presentation
prs = Presentation('output/test_3stage.pptx')
stage_shapes = [s for s in prs.slides[0].shapes if 'Stage' in s.name and 'Shape' in s.name]
assert len(stage_shapes) == 3, f'Expected 3 stages, got {len(stage_shapes)}'
print('3-stage count: PASSED')
"

# Test 3: More stages (4→5)
python scripts/template_generator.py generate <template_id> --stages 5 --output output/test_5stage.pptx

# Verify 5 stage groups with proper spacing
python -c "
from pptx import Presentation
prs = Presentation('output/test_5stage.pptx')
stage_shapes = sorted([s for s in prs.slides[0].shapes if 'Stage' in s.name and 'Shape' in s.name], key=lambda s: s.top)
assert len(stage_shapes) == 5, f'Expected 5 stages, got {len(stage_shapes)}'

# Verify stages are evenly spaced
gaps = [stage_shapes[i+1].top - stage_shapes[i].top for i in range(4)]
avg_gap = sum(gaps) / len(gaps)
for gap in gaps:
    assert abs(gap - avg_gap) < 100000, 'Stages not evenly spaced'
print('5-stage spacing: PASSED')
"

# Test 4: CRITICAL - Generate WITHOUT source file
mv data/uploadfunnel.pptx data/uploadfunnel.pptx.bak
python scripts/template_generator.py generate <template_id> --stages 4 --output output/test_no_source.pptx
mv data/uploadfunnel.pptx.bak data/uploadfunnel.pptx

# Verify file was created and is valid
python -c "
from pptx import Presentation
prs = Presentation('output/test_no_source.pptx')
assert len(prs.slides) == 1
assert len(prs.slides[0].shapes) > 15
print('DB-only generation: PASSED')
"

# Test 5: Visual verification
start output/test_3stage.pptx
start output/test_5stage.pptx
# Manual check: shapes render correctly, no broken geometry
```

**Handover Artifacts:**
- [ ] Generator working without source file
- [ ] Test script: `tests/test_phase2.py`
- [ ] Generated samples: 3, 4, 5 stage variants

---

### Phase 3: Semantic Search

**Goal:** Search templates by natural language query using embeddings.

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/semantic_search.py` | ChromaDB + OpenAI embeddings |
| `scripts/embedding_generator.py` | Generate template descriptions |

**Tasks:**
1. [ ] Set up ChromaDB
   - Initialize persistent client
   - Create templates collection

2. [ ] Implement description generator
   - Analyze template elements
   - Generate rich text description
   - Include use cases, features

3. [ ] Implement embedding + indexing
   - Generate OpenAI embedding
   - Store in ChromaDB with metadata

4. [ ] Implement search
   - Query embedding
   - Return ranked results with scores

**Phase 3 Tests:**
```bash
# Test 1: Index template
python scripts/semantic_search.py index <template_id>

# Verify indexed
python -c "
import chromadb
client = chromadb.PersistentClient('data/chroma_db')
collection = client.get_collection('templates')
assert collection.count() >= 1
print('Template indexed: PASSED')
"

# Test 2: Search - exact match
python scripts/semantic_search.py search "sales funnel"
# Expected: hollow_funnel with score > 0.8

# Test 3: Search - semantic match
python scripts/semantic_search.py search "conversion pipeline visualization"
# Expected: hollow_funnel (semantically similar)

# Test 4: Search - stage count match
python scripts/semantic_search.py search "4-stage process"
# Expected: templates with 4 stages ranked higher

# Test 5: Multiple templates (after learning more)
python scripts/semantic_search.py search "timeline with milestones"
# Expected: timeline templates ranked high, funnel ranked low
```

**Handover Artifacts:**
- [ ] ChromaDB populated with embeddings
- [ ] Test script: `tests/test_phase3.py`
- [ ] Search quality metrics documented

---

### Phase 3.5: Programmatic Freeform Path Generation

**Goal:** Generate accurate freeform shapes programmatically instead of cloning/transforming source shapes. This guarantees perfect geometry alignment for any stage count across all template types.

**Problem Statement:**
Source templates contain freeform shapes (`p:sp` with `a:custGeom`) with hardcoded path vertices. These shapes are designed to connect seamlessly with adjacent stages at specific positions. When we clone/scale for different stage counts:
- Edge vertices don't align (funnel edges become jagged)
- Overlapping regions don't match (stages don't stack cleanly)
- The visual integrity breaks

**Solution:** Instead of transforming source XML, we:
1. Extract geometry PARAMETERS from source (bounds, progression ratios)
2. Generate fresh freeform paths mathematically for target stage count
3. Apply learned styling (colors, gradients, effects) to generated shapes

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/geometry_models.py` | Geometry calculators for each template type |
| `scripts/freeform_generator.py` | Generate OOXML paths from geometry |
| `scripts/shape_builder.py` | Build complete shapes with styling |

**Architecture:**

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    PROGRAMMATIC SHAPE GENERATION                            │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────┐    ┌─────────────────┐    ┌─────────────────────────┐ │
│  │ Geometry Model  │───►│ Freeform Path   │───►│ Element Positioning     │ │
│  │ Calculator      │    │ Generator       │    │ (Callouts, Connectors)  │ │
│  └─────────────────┘    └─────────────────┘    └─────────────────────────┘ │
│         │                       │                         │                 │
│         ▼                       ▼                         ▼                 │
│  ┌─────────────────┐    ┌─────────────────┐    ┌─────────────────────────┐ │
│  │ Stage Bounds    │    │ OOXML Paths     │    │ Complete Element XMLs   │ │
│  │ (top, left,     │    │ (<a:custGeom>)  │    │ with Transforms         │ │
│  │  width, height) │    │                 │    │                         │ │
│  └─────────────────┘    └─────────────────┘    └─────────────────────────┘ │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Geometry Models:**

```python
# scripts/geometry_models.py

from dataclasses import dataclass
from typing import List, Tuple
from abc import ABC, abstractmethod

EMU_PER_INCH = 914400

@dataclass
class StageBounds:
    """Bounds for a single stage shape."""
    stage_index: int
    top: int          # EMU
    left: int         # EMU
    width: int        # EMU
    height: int       # EMU

    # Derived for trapezoid/funnel shapes
    top_left_x: int = 0
    top_right_x: int = 0
    bottom_left_x: int = 0
    bottom_right_x: int = 0


class GeometryModel(ABC):
    """Base class for template geometry calculators."""

    def __init__(self, slide_width: int, slide_height: int):
        self.slide_width = slide_width
        self.slide_height = slide_height
        self.slide_center_x = slide_width // 2

    @abstractmethod
    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        """Calculate bounds for all stages."""
        pass

    @abstractmethod
    def get_template_type(self) -> str:
        """Return template type identifier."""
        pass


class FunnelGeometry(GeometryModel):
    """
    Funnel geometry: trapezoid stages that narrow from top to bottom.
    Stages overlap slightly to create continuous funnel appearance.
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        top_width: int,           # Width of widest (top) stage
        bottom_width: int,        # Width of narrowest (bottom) stage
        stage_height: int,        # Height of each stage
        overlap: int,             # Vertical overlap between stages
        top_margin: int,          # Top margin from slide edge
    ):
        super().__init__(slide_width, slide_height)
        self.top_width = top_width
        self.bottom_width = bottom_width
        self.stage_height = stage_height
        self.overlap = overlap
        self.top_margin = top_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        """
        Calculate trapezoid bounds for funnel stages.

        Each stage is a trapezoid where:
        - Top edge = bottom edge of previous stage
        - Bottom edge = narrower than top edge
        - All stages centered on slide
        """
        bounds = []

        # Calculate width reduction per stage
        if stage_count > 1:
            width_step = (self.top_width - self.bottom_width) / (stage_count - 1)
        else:
            width_step = 0

        # Calculate effective height (accounting for overlap)
        effective_height = self.stage_height - self.overlap

        for i in range(stage_count):
            # Stage dimensions
            stage_top_width = self.top_width - (width_step * i)
            stage_bottom_width = self.top_width - (width_step * (i + 1))

            if i == stage_count - 1:
                stage_bottom_width = self.bottom_width

            # Position (centered, stacked vertically)
            top = self.top_margin + (i * effective_height)
            left = self.slide_center_x - int(stage_top_width / 2)

            # Calculate corner points for trapezoid
            top_left_x = self.slide_center_x - int(stage_top_width / 2)
            top_right_x = self.slide_center_x + int(stage_top_width / 2)
            bottom_left_x = self.slide_center_x - int(stage_bottom_width / 2)
            bottom_right_x = self.slide_center_x + int(stage_bottom_width / 2)

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=top,
                left=left,
                width=int(stage_top_width),
                height=self.stage_height,
                top_left_x=top_left_x,
                top_right_x=top_right_x,
                bottom_left_x=bottom_left_x,
                bottom_right_x=bottom_right_x,
            ))

        return bounds

    def get_template_type(self) -> str:
        return "funnel"


class PyramidGeometry(GeometryModel):
    """
    Pyramid geometry: triangular segments that widen from top to bottom.
    Inverse of funnel - narrow at top, wide at bottom.
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        top_width: int,
        bottom_width: int,
        stage_height: int,
        gap: int,
        top_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.top_width = top_width
        self.bottom_width = bottom_width
        self.stage_height = stage_height
        self.gap = gap
        self.top_margin = top_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []

        if stage_count > 1:
            width_step = (self.bottom_width - self.top_width) / (stage_count - 1)
        else:
            width_step = 0

        for i in range(stage_count):
            stage_top_width = self.top_width + (width_step * i)
            stage_bottom_width = self.top_width + (width_step * (i + 1))

            if i == stage_count - 1:
                stage_bottom_width = self.bottom_width

            top = self.top_margin + (i * (self.stage_height + self.gap))

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=top,
                left=self.slide_center_x - int(stage_top_width / 2),
                width=int(stage_top_width),
                height=self.stage_height,
                top_left_x=self.slide_center_x - int(stage_top_width / 2),
                top_right_x=self.slide_center_x + int(stage_top_width / 2),
                bottom_left_x=self.slide_center_x - int(stage_bottom_width / 2),
                bottom_right_x=self.slide_center_x + int(stage_bottom_width / 2),
            ))

        return bounds

    def get_template_type(self) -> str:
        return "pyramid"


class ChevronGeometry(GeometryModel):
    """
    Chevron/arrow geometry: horizontal arrow shapes pointing right.
    Each chevron has a pointed right edge and notched left edge.
    """

    def __init__(
        self,
        slide_width: int,
        slide_height: int,
        chevron_width: int,
        chevron_height: int,
        point_depth: int,      # How deep the arrow point extends
        gap: int,
        left_margin: int,
    ):
        super().__init__(slide_width, slide_height)
        self.chevron_width = chevron_width
        self.chevron_height = chevron_height
        self.point_depth = point_depth
        self.gap = gap
        self.left_margin = left_margin

    def calculate_stage_bounds(self, stage_count: int) -> List[StageBounds]:
        bounds = []
        center_y = self.slide_height // 2

        for i in range(stage_count):
            left = self.left_margin + (i * (self.chevron_width + self.gap - self.point_depth))

            bounds.append(StageBounds(
                stage_index=i + 1,
                top=center_y - self.chevron_height // 2,
                left=left,
                width=self.chevron_width,
                height=self.chevron_height,
            ))

        return bounds

    def get_template_type(self) -> str:
        return "chevron"
```

**Freeform Path Generator:**

```python
# scripts/freeform_generator.py

from lxml import etree
from typing import List
from geometry_models import StageBounds

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
}


def generate_trapezoid_path(bounds: StageBounds) -> str:
    """
    Generate OOXML path for a trapezoid shape.

    Path goes: top-left → top-right → bottom-right → bottom-left → close

    Returns: a:path XML element as string
    """
    # Convert absolute coordinates to path-relative (starting from 0,0)
    # The shape's spPr/xfrm will position it on the slide

    width = bounds.top_right_x - bounds.top_left_x
    height = bounds.height

    # Calculate the inset for the bottom edge
    top_width = bounds.top_right_x - bounds.top_left_x
    bottom_width = bounds.bottom_right_x - bounds.bottom_left_x
    left_inset = (top_width - bottom_width) // 2
    right_inset = top_width - left_inset - bottom_width

    path_xml = f'''
    <a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
        <a:moveTo>
            <a:pt x="0" y="0"/>
        </a:moveTo>
        <a:lnTo>
            <a:pt x="{width}" y="0"/>
        </a:lnTo>
        <a:lnTo>
            <a:pt x="{width - right_inset}" y="{height}"/>
        </a:lnTo>
        <a:lnTo>
            <a:pt x="{left_inset}" y="{height}"/>
        </a:lnTo>
        <a:close/>
    </a:path>
    '''

    return path_xml


def generate_chevron_path(bounds: StageBounds, point_depth: int, is_first: bool = False) -> str:
    """
    Generate OOXML path for a chevron/arrow shape.

    First chevron has flat left edge, others have notched left edge.
    All chevrons have pointed right edge.
    """
    width = bounds.width
    height = bounds.height
    mid_y = height // 2

    if is_first:
        # Flat left edge, pointed right
        path_xml = f'''
        <a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
            <a:moveTo><a:pt x="0" y="0"/></a:moveTo>
            <a:lnTo><a:pt x="{width - point_depth}" y="0"/></a:lnTo>
            <a:lnTo><a:pt x="{width}" y="{mid_y}"/></a:lnTo>
            <a:lnTo><a:pt x="{width - point_depth}" y="{height}"/></a:lnTo>
            <a:lnTo><a:pt x="0" y="{height}"/></a:lnTo>
            <a:close/>
        </a:path>
        '''
    else:
        # Notched left edge, pointed right
        path_xml = f'''
        <a:path w="{width}" h="{height}" xmlns:a="{NS['a']}">
            <a:moveTo><a:pt x="0" y="0"/></a:moveTo>
            <a:lnTo><a:pt x="{width - point_depth}" y="0"/></a:lnTo>
            <a:lnTo><a:pt x="{width}" y="{mid_y}"/></a:lnTo>
            <a:lnTo><a:pt x="{width - point_depth}" y="{height}"/></a:lnTo>
            <a:lnTo><a:pt x="0" y="{height}"/></a:lnTo>
            <a:lnTo><a:pt x="{point_depth}" y="{mid_y}"/></a:lnTo>
            <a:close/>
        </a:path>
        '''

    return path_xml


def generate_freeform_shape_xml(
    bounds: StageBounds,
    path_xml: str,
    fill_colors: List[str],
    fill_type: str = 'gradient',
    fill_angle: float = 90,
    shape_name: str = '',
) -> str:
    """
    Generate complete p:sp element for a freeform shape.

    Includes:
    - nvSpPr (non-visual properties with name)
    - spPr (shape properties with geometry and fill)
    """

    # Generate fill XML based on type
    if fill_type == 'gradient' and len(fill_colors) >= 2:
        fill_xml = generate_gradient_fill(fill_colors, fill_angle)
    elif fill_type == 'solid' and fill_colors:
        fill_xml = f'''
        <a:solidFill>
            <a:srgbClr val="{fill_colors[0]}"/>
        </a:solidFill>
        '''
    else:
        fill_xml = '<a:noFill/>'

    shape_xml = f'''
    <p:sp xmlns:p="{NS['p']}" xmlns:a="{NS['a']}" xmlns:r="{NS['r']}">
        <p:nvSpPr>
            <p:cNvPr id="0" name="{shape_name}"/>
            <p:cNvSpPr/>
            <p:nvPr/>
        </p:nvSpPr>
        <p:spPr>
            <a:xfrm>
                <a:off x="{bounds.left}" y="{bounds.top}"/>
                <a:ext cx="{bounds.width}" cy="{bounds.height}"/>
            </a:xfrm>
            <a:custGeom>
                <a:avLst/>
                <a:gdLst/>
                <a:ahLst/>
                <a:cxnLst/>
                <a:rect l="0" t="0" r="0" b="0"/>
                <a:pathLst>
                    {path_xml}
                </a:pathLst>
            </a:custGeom>
            {fill_xml}
        </p:spPr>
    </p:sp>
    '''

    return shape_xml


def generate_gradient_fill(colors: List[str], angle: float = 90) -> str:
    """Generate gradient fill XML with multiple stops."""

    angle_emu = int(angle * 60000)  # Convert to EMU angle

    # Distribute colors evenly across gradient
    stop_count = len(colors)
    stops_xml = ''

    for i, color in enumerate(colors):
        position = int((i / (stop_count - 1)) * 100000) if stop_count > 1 else 0
        stops_xml += f'''
            <a:gs pos="{position}">
                <a:srgbClr val="{color}"/>
            </a:gs>
        '''

    return f'''
    <a:gradFill>
        <a:gsLst>
            {stops_xml}
        </a:gsLst>
        <a:lin ang="{angle_emu}" scaled="1"/>
    </a:gradFill>
    '''
```

**Learning Geometry Parameters:**

During template learning (Phase 1), we now also extract geometry parameters:

```python
# Added to scripts/learn_template_v2.py

def extract_geometry_params(elements: List[ShapeElement], template_type: str) -> dict:
    """
    Extract geometry parameters from learned elements.

    These parameters will be used to regenerate shapes for any stage count.
    """
    stage_shapes = [e for e in elements if 'Shape' in e.semantic_name and e.stage_index]
    stage_shapes.sort(key=lambda e: e.stage_index)

    if not stage_shapes:
        return {}

    if template_type == 'funnel':
        # Extract funnel parameters
        first_stage = stage_shapes[0]
        last_stage = stage_shapes[-1]

        # Calculate overlap from consecutive stages
        overlap = 0
        if len(stage_shapes) >= 2:
            gap = stage_shapes[1].y - (stage_shapes[0].y + stage_shapes[0].height)
            overlap = -gap if gap < 0 else 0

        return {
            'type': 'funnel',
            'top_width': first_stage.width,
            'bottom_width': last_stage.width,
            'stage_height': first_stage.height,
            'overlap': overlap,
            'top_margin': first_stage.y,
            'color_palette': [e.fill_colors[0] for e in stage_shapes if e.fill_colors],
        }

    elif template_type == 'pyramid':
        first_stage = stage_shapes[0]
        last_stage = stage_shapes[-1]

        gap = 0
        if len(stage_shapes) >= 2:
            gap = stage_shapes[1].y - (stage_shapes[0].y + stage_shapes[0].height)

        return {
            'type': 'pyramid',
            'top_width': first_stage.width,
            'bottom_width': last_stage.width,
            'stage_height': first_stage.height,
            'gap': max(0, gap),
            'top_margin': first_stage.y,
            'color_palette': [e.fill_colors[0] for e in stage_shapes if e.fill_colors],
        }

    # Add more template types...

    return {}
```

**Updated Generation Pipeline:**

```python
# Updated scripts/generate_from_db.py

def generate_with_programmatic_shapes(
    template_id: str,
    target_stages: int,
    output_path: str
) -> str:
    """
    Generate PPTX using programmatic shape generation.

    1. Load template metadata and geometry params
    2. Create geometry model for template type
    3. Generate stage bounds for target count
    4. Generate freeform shapes programmatically
    5. Position callouts, connectors, icons using alignment rules
    6. Assemble slide and save
    """
    db = get_db()
    template = db.get_template(template_id)
    geometry_params = db.get_geometry_params(template_id)
    elements = db.get_elements(template_id)

    # 1. Create geometry model
    if geometry_params['type'] == 'funnel':
        geometry = FunnelGeometry(
            slide_width=template.slide_width,
            slide_height=template.slide_height,
            top_width=geometry_params['top_width'],
            bottom_width=geometry_params['bottom_width'],
            stage_height=geometry_params['stage_height'],
            overlap=geometry_params['overlap'],
            top_margin=geometry_params['top_margin'],
        )
    elif geometry_params['type'] == 'pyramid':
        geometry = PyramidGeometry(...)
    # ... other types

    # 2. Calculate bounds for target stage count
    stage_bounds = geometry.calculate_stage_bounds(target_stages)

    # 3. Create presentation
    prs = Presentation()
    prs.slide_width = template.slide_width
    prs.slide_height = template.slide_height
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    sp_tree = slide.shapes._spTree

    # 4. Generate and add stage shapes
    color_palette = geometry_params.get('color_palette', [])

    for bounds in stage_bounds:
        # Generate freeform path
        path_xml = generate_trapezoid_path(bounds)

        # Get color for this stage (cycle if needed)
        stage_color = color_palette[(bounds.stage_index - 1) % len(color_palette)] if color_palette else 'CCCCCC'

        # Generate complete shape XML
        shape_xml = generate_freeform_shape_xml(
            bounds=bounds,
            path_xml=path_xml,
            fill_colors=[stage_color],
            fill_type='solid',
            shape_name=f'Stage {bounds.stage_index} Shape',
        )

        # Add to slide
        shape_elem = etree.fromstring(shape_xml)
        sp_tree.append(shape_elem)

    # 5. Position supporting elements (callouts, icons, connectors)
    position_supporting_elements(slide, stage_bounds, elements, template)

    # 6. Save
    prs.save(output_path)
    return output_path


def position_supporting_elements(slide, stage_bounds, source_elements, template):
    """
    Position callouts, icons, and connectors based on generated stage bounds.

    Uses alignment rules from template to determine:
    - Callout alternation (odd=right, even=left)
    - Icon centering on stage
    - Connector positioning
    """
    slide_center = template.slide_width // 2

    for bounds in stage_bounds:
        stage_idx = bounds.stage_index

        # Get source elements for styling reference
        source_stage = min(stage_idx, len([e for e in source_elements if e.stage_index]))

        # Position callout
        callout_elements = [e for e in source_elements
                          if 'Callout' in e.semantic_name and e.stage_index == source_stage]

        if callout_elements:
            callout = callout_elements[0]
            # Determine side based on odd/even rule
            if stage_idx % 2 == 1:  # Odd = right
                callout_x = bounds.top_right_x + int(0.5 * EMU_PER_INCH)
            else:  # Even = left
                callout_x = bounds.top_left_x - callout.width - int(0.5 * EMU_PER_INCH)

            callout_y = bounds.top + (bounds.height - callout.height) // 2

            # Clone and position callout
            add_positioned_element(slide, callout, callout_x, callout_y, stage_idx)

        # Position icon (centered on stage)
        icon_elements = [e for e in source_elements
                        if 'Icon' in e.semantic_name and e.stage_index == source_stage]

        if icon_elements:
            icon = icon_elements[0]
            icon_x = slide_center - icon.width // 2
            icon_y = bounds.top + (bounds.height - icon.height) // 2

            add_positioned_element(slide, icon, icon_x, icon_y, stage_idx)

        # Position connectors
        connector_elements = [e for e in source_elements
                             if 'Connector' in e.semantic_name and e.stage_index == source_stage]

        for conn in connector_elements:
            # Determine connector side based on callout position
            if stage_idx % 2 == 1:  # Right side
                conn_x = bounds.top_right_x
            else:  # Left side
                conn_x = bounds.top_left_x - conn.width

            conn_y = bounds.top + (bounds.height - conn.height) // 2
            add_positioned_element(slide, conn, conn_x, conn_y, stage_idx)
```

**Phase 3.5 Tests:**

```bash
# Test 1: Funnel geometry calculation
python -c "
from geometry_models import FunnelGeometry

geo = FunnelGeometry(
    slide_width=12192000,
    slide_height=6858000,
    top_width=4318000,
    bottom_width=2159000,
    stage_height=1600000,
    overlap=400000,
    top_margin=2000000
)

# Test with different stage counts
for n in [3, 4, 5, 6, 7]:
    bounds = geo.calculate_stage_bounds(n)
    print(f'{n} stages:')
    for b in bounds:
        print(f'  Stage {b.stage_index}: top={b.top} width={b.width}')

    # Verify stages are properly stacked
    for i in range(1, len(bounds)):
        assert bounds[i].top > bounds[i-1].top, 'Stages must stack top to bottom'

    # Verify widths narrow
    for i in range(1, len(bounds)):
        assert bounds[i].width <= bounds[i-1].width, 'Funnel must narrow'

print('Funnel geometry: PASSED')
"

# Test 2: Freeform path generation
python -c "
from geometry_models import StageBounds
from freeform_generator import generate_trapezoid_path, generate_freeform_shape_xml

bounds = StageBounds(
    stage_index=1,
    top=2000000,
    left=3937000,
    width=4318000,
    height=1600000,
    top_left_x=3937000,
    top_right_x=8255000,
    bottom_left_x=4397000,
    bottom_right_x=7795000,
)

path = generate_trapezoid_path(bounds)
assert '<a:moveTo>' in path
assert '<a:lnTo>' in path
assert '<a:close/>' in path

shape = generate_freeform_shape_xml(
    bounds=bounds,
    path_xml=path,
    fill_colors=['93C5FC'],
    shape_name='Stage 1 Shape'
)
assert '<p:sp' in shape
assert 'Stage 1 Shape' in shape
assert '<a:custGeom>' in shape

print('Path generation: PASSED')
"

# Test 3: Generate funnel with programmatic shapes
python scripts/generate_from_db.py \
  --template <template_id> \
  --stages 5 \
  --mode programmatic \
  --output output/test_programmatic_5stage.pptx

# Visual verification - edges should be perfectly smooth
start output/test_programmatic_5stage.pptx

# Test 4: Compare with different stage counts
for stages in 3 4 5 6 7; do
    python scripts/generate_from_db.py \
      --template <template_id> \
      --stages $stages \
      --mode programmatic \
      --output output/test_prog_${stages}stage.pptx
done

# Test 5: Verify alignment
python -c "
from pptx import Presentation

for n in [3, 4, 5, 6, 7]:
    prs = Presentation(f'output/test_prog_{n}stage.pptx')
    slide_center = prs.slide_width / 2

    for shape in prs.slides[0].shapes:
        if 'Shape' in shape.name and 'Stage' in shape.name:
            shape_center = shape.left + shape.width / 2
            offset = abs(shape_center - slide_center) / 914400
            assert offset < 0.01, f'{shape.name} not centered (offset={offset:.4f}\")'

    print(f'{n} stages: alignment PASSED')
"
```

**Handover Artifacts:**
- [ ] `scripts/geometry_models.py` with FunnelGeometry, PyramidGeometry, ChevronGeometry
- [ ] `scripts/freeform_generator.py` with path and shape generation
- [ ] Updated `scripts/learn_template_v2.py` with geometry parameter extraction
- [ ] Updated `scripts/generate_from_db.py` with programmatic generation mode
- [ ] Test script: `tests/test_phase3_5.py`
- [ ] Generated samples: 3, 5, 7 stage funnels with smooth edges

---

### Phase 4: Content Extraction

**Goal:** Extract structured content from natural language prompts using LLM.

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/content_extractor.py` | LLM-based content extraction |
| `scripts/prompts/extraction.txt` | Prompt templates |

**Tasks:**
1. [ ] Define content schema per template type
   - Funnel: title, stages[label, value, description]
   - Timeline: title, events[date, title, description]

2. [ ] Implement extraction prompts
   - Include template zones
   - Request JSON output
   - Handle missing/optional fields

3. [ ] Implement LLM integration
   - Call Claude/GPT API
   - Parse JSON response
   - Validate against schema

4. [ ] Implement content application
   - Map extracted content to element IDs
   - Replace placeholder text

**Phase 4 Tests:**
```bash
# Test 1: Basic extraction
python scripts/content_extractor.py extract \
  --prompt "Sales funnel: 10K leads, 2.5K qualified, 500 deals" \
  --template-type funnel

# Expected output:
# {
#   "title": "Sales Funnel",
#   "stages": [
#     {"label": "Leads", "value": "10,000"},
#     {"label": "Qualified", "value": "2,500"},
#     {"label": "Deals", "value": "500"}
#   ]
# }

# Test 2: With explicit title
python scripts/content_extractor.py extract \
  --prompt "Q4 Pipeline Analysis: awareness 50K, interest 10K, decision 2K, action 500" \
  --template-type funnel

# Test 3: Generate with extracted content
python scripts/content_extractor.py extract-and-preview \
  --prompt "SaaS conversion: visitors 100K, signups 20K, trials 5K, paid 1K, enterprise 200" \
  --template-id <template_id>

# Verify stage count matches
python -c "
import json
result = json.load(open('output/extracted_content.json'))
assert len(result['stages']) == 5
print('Stage count extraction: PASSED')
"

# Test 4: Content application
python scripts/template_generator.py generate <template_id> \
  --stages 4 \
  --content output/extracted_content.json \
  --output output/test_with_content.pptx

# Verify text replaced
python -c "
from pptx import Presentation
prs = Presentation('output/test_with_content.pptx')
texts = [shape.text for shape in prs.slides[0].shapes if hasattr(shape, 'text')]
assert 'Leads' in str(texts) or 'leads' in str(texts).lower()
print('Content applied: PASSED')
"
```

**Handover Artifacts:**
- [ ] Extraction prompts documented
- [ ] Content schemas per template type
- [ ] Test script: `tests/test_phase4.py`

---

### Phase 5: User API

**Goal:** End-to-end API for prompt → PPTX generation.

**Files to Create:**
| File | Purpose |
|------|---------|
| `scripts/api.py` | CLI and REST API |
| `scripts/pipeline.py` | Orchestrate full flow |

**Tasks:**
1. [ ] Implement pipeline orchestrator
   - Search → Select → Extract → Generate
   - Handle errors at each step

2. [ ] Implement CLI
   - `generate --prompt "..." --output file.pptx`
   - `learn --pptx file.pptx`
   - `search --query "..."`
   - `list-templates`

3. [ ] Implement REST API (optional)
   - POST /generate
   - GET /templates
   - GET /search

4. [ ] Add validation and error handling
   - Validate user input
   - Handle API failures
   - Provide helpful error messages

**Phase 5 Tests:**
```bash
# Test 1: End-to-end generation
python scripts/api.py generate \
  --prompt "Create a 4-stage sales funnel showing our Q4 pipeline: 10K leads → 2.5K qualified → 500 proposals → 100 closed" \
  --output output/e2e_test.pptx

# Verify complete output
python -c "
from pptx import Presentation
prs = Presentation('output/e2e_test.pptx')
texts = ' '.join([s.text for s in prs.slides[0].shapes if hasattr(s, 'text')])
assert '10' in texts or '10,000' in texts or '10K' in texts
assert 'Q4' in texts or 'Pipeline' in texts or 'Sales' in texts
print('E2E generation: PASSED')
"

# Test 2: Different stage counts
python scripts/api.py generate \
  --prompt "3-stage funnel: awareness, consideration, purchase" \
  --output output/e2e_3stage.pptx

python scripts/api.py generate \
  --prompt "5-stage pipeline: lead, MQL, SQL, opportunity, closed-won" \
  --output output/e2e_5stage.pptx

# Test 3: Error handling
python scripts/api.py generate --prompt "" --output test.pptx
# Expected: Error message about empty prompt

python scripts/api.py generate --prompt "timeline with events" --output test.pptx
# Expected: Either timeline template selected, or message about no matching template

# Test 4: List and search
python scripts/api.py list-templates
python scripts/api.py search --query "funnel"
```

**Handover Artifacts:**
- [ ] CLI documentation
- [ ] API documentation (if REST implemented)
- [ ] Test script: `tests/test_phase5.py`
- [ ] User guide with examples

---

### Phase 6: Scale & Polish

**Goal:** Learn more templates, optimize performance, improve quality.

**Tasks:**
1. [ ] Annotate additional templates
   - Timelines
   - Comparisons
   - Org charts
   - Dashboards

2. [ ] Learn each new template
   - Verify naming convention followed
   - Test generation at various stage counts

3. [ ] Optimize search quality
   - Analyze search misses
   - Improve descriptions
   - Add tags for filtering

4. [ ] Performance optimization
   - Cache embeddings
   - Optimize DB queries
   - Profile generation time

**Phase 6 Tests:**
```bash
# Test each new template type
for template in timeline comparison org_chart dashboard; do
  python scripts/api.py generate \
    --prompt "Create a $template" \
    --output output/test_$template.pptx
done

# Search quality test
python scripts/semantic_search.py evaluate \
  --queries queries.txt \
  --expected expected_results.txt
# Expected: >90% correct first result
```

---

## SESSION PROGRESS LOG

### Session: March 8, 2026 - Funnel Geometry Scaling

#### Problem Statement
When scaling a 4-stage funnel to 5 stages, the generated funnel has geometry issues:
1. Jagged/stepped edges instead of smooth taper
2. Missing top lid (funnel opening)
3. Width discontinuities at stage boundaries

#### Root Cause Analysis

**Finding 1: Internal Shell Taper**
Each source shell shape has INTERNAL taper (top wider than bottom):
- Stage 2 shell: top=4,327,525, bottom=3,691,044 EMU
- Stage 3 shell: top=3,673,475, bottom=3,045,367 EMU
- Stage 4 shell: top=3,030,538, bottom=2,402,123 EMU

The shells are designed to CONNECT seamlessly:
- Stage N bottom edge ≈ Stage N+1 top edge

**Finding 2: Source Selection Bug**
Stage 1 was using Stage 2 as source due to `prefer_taller=True` in `_select_source_by_width()`.
This caused the top lid (Freeform 13) to be missing - only Stage 1 source has the funnel opening.

**Finding 3: Geometry Preservation Mode**
`preserve_path_geometry=True` was preventing path vertex transformation, causing uniform-width boxes instead of tapered shells.

#### Fixes Applied

**Fix 1: Force Stage 1 Source Selection**
File: `scripts/rule_inferencer.py:355-360`
```python
# CRITICAL: First target stage MUST use first source stage
# because Stage 1 has the TOP LID (funnel opening) that other stages lack
if i == 0:
    source_idx = 0  # Always use Stage 1 Shape for first target
else:
    source_idx = self._select_source_by_width(target_width, sorted_shapes)
```

**Fix 2: Enable Edge-Aware Path Transformation**
File: `scripts/rule_inferencer.py:176-184`
```python
# Use PATH_VERTEX_TRANSFORM method with edge-aware scaling
# This transforms shell paths to have proper internal taper:
# - Shell top width = stage width
# - Shell bottom width = next stage width
rules.method = ScalingMethod.PATH_VERTEX_TRANSFORM
rules.preserve_path_geometry = False  # Transform path vertices for proper taper
rules.transform_x_coordinates = True   # Scale X coordinates for width taper
rules.transform_y_coordinates = False  # Keep Y coordinates unchanged
rules.preserve_bezier_curves = True    # Maintain curve smoothness
rules.transform_bounds_only = False    # Transform paths, not just bounds
```

#### Generated Versions

| Version | Description | Issues |
|---------|-------------|--------|
| v3 | `preserve_path_geometry=True` | No path transformation, uniform-width boxes, 592k EMU jumps |
| v4 | Scaled path w/h without vertices | Path/ext ratio mismatch, distorted curves |
| v5 | Edge-aware path transformation | <0.25% edge discontinuity, beziers preserved |

#### V5 Results (Current Best)

**Internal Shell Taper:**
- Stage 1: 4,327,525 → 3,737,284 EMU (matches Stage 2 top)
- Stage 2: 3,735,234 → 3,226,502 EMU (matches Stage 3 top)
- Stage 3: 3,224,008 → 2,785,978 EMU (matches Stage 4 top)
- Stage 4: 2,782,751 → 2,406,997 EMU (matches Stage 5 top)
- Stage 5: 2,401,888 → 2,401,888 EMU (bottom)

**Edge Continuity:**
- All transitions <0.25% difference (SMOOTH)
- Bezier curves preserved (8-10 cubic beziers per shell)

**Structure:**
- Stage 1: 3 freeforms with Freeform 13 (top lid) ✓
- Stages 2-5: 4 freeforms each ✓

#### Current Issue (Needs Resolution)

Despite the numerical improvements, the visual output still shows the funnel is "not well shaped". Potential remaining issues:

1. **Path Vertex Transformation Quality** - The edge-aware scaling in `_transform_path_edge_aware()` may not correctly preserve Bezier curve smoothness when transforming control points

2. **Coordinate Space Mismatch** - Source shells have different path coordinate spaces (w/h), and transforming between them may distort curves

3. **Shell Geometry Incompatibility** - Source Stage 4 shell (used for Stages 3-5) has different curve geometry than Stage 3 shell, causing visual discontinuities

4. **EMU/Path Multiplier Handling** - The ~2720 EMU/path unit constant may need to be preserved during transformation

---

### NEXT STEPS

#### Immediate Next Step: Investigate Path Transformation Quality

1. **Visual Comparison** - Open source `data/uploadfunnel.pptx` and generated `output/funnel_5stage_v5.pptx` side by side to identify specific visual issues

2. **Bezier Control Point Analysis** - Check if Bezier control points are being transformed correctly in `_transform_path_edge_aware()`

3. **Consider Alternative Approach** - Instead of transforming path vertices, generate new shell geometry mathematically:
   - Extract the funnel outer contour (smooth curve)
   - Generate shell paths that follow this contour
   - Preserve the elliptical band structure within each shell

#### Files to Review

| File | Purpose |
|------|---------|
| `scripts/shape_transformer.py:375-481` | `_transform_path_edge_aware()` - main path transformation logic |
| `scripts/geometry_analyzer.py` | Edge detection and contour extraction |
| `scripts/pattern_detector.py` | `_extract_outer_contour()` - funnel contour detection |

#### Key Code Locations

**Path Transformation:**
```
scripts/shape_transformer.py:
  - _transform_path_edge_aware() : lines 375-481
  - _transform_child_edge_aware() : lines 286-337
  - _calculate_edge_widths() : lines 161-222
```

**Source Selection:**
```
scripts/rule_inferencer.py:
  - calculate_target_dimensions() : lines 280-400
  - _select_source_by_width() : lines 488-522
```

**Contour Extraction:**
```
scripts/pattern_detector.py:
  - _extract_outer_contour() : method that builds OuterContour
  - Uses narrowest freeform in last stage for true bottom width
```

#### Potential Solution Approaches

**Approach A: Fix Bezier Transformation**
- Ensure control points scale with same interpolation as anchor points
- Preserve tangent directions at curve endpoints
- May require separate handling for cubic vs quadratic beziers

**Approach B: Clone Without Transformation**
- Use `preserve_path_geometry=True` but fix the stepping issue differently
- Add "transition shapes" between stages to smooth the visual discontinuity
- Keep original shell geometry, adjust overlap

**Approach C: Generate Mathematical Shells**
- Define funnel contour as a parametric curve
- Generate shell paths programmatically
- Ensure smooth curve continuity between stages
- Most complex but highest fidelity

---

### Session Artifacts

**Generated Files:**
- `output/funnel_5stage_v3.pptx` - preserve_path_geometry mode
- `output/funnel_5stage_v4.pptx` - path w/h scaling (bad)
- `output/funnel_5stage_v5.pptx` - edge-aware transformation (current best)

**Modified Files:**
- `scripts/rule_inferencer.py` - source selection, path transformation flags
- `scripts/shape_transformer.py` - reverted v4 changes

**Plan File:**
- `C:\Users\raymo\.claude\plans\clever-foraging-bonbon.md` - detailed analysis

---

### Session: March 9, 2026 - Phase 1, 2, 3 Implementation

#### What Was Implemented

**Phase 1: Core Storage & Name Parsing** -- COMPLETE
- `scripts/template_learner.py` — learns annotated PPTX, parses shape names, stores 32 elements + layout descriptor + parent group XML in SQLite
- `scripts/name_parser.py` — parses annotation naming convention (Stage N ElementType SubType)
- `scripts/db_schema_v2.py` — SQLite storage layer with Template and ShapeElement dataclasses
- `scripts/schema.sql` — schema definition

**Phase 2: DB-Only Generation** -- COMPLETE
- `scripts/template_generator.py` — generates scaled PPTX variants (3/4/5/7 stages) purely from database, no source file required
- Callout/connector repositioning with learned L/R alternation, Y ratios, X gap offsets
- Roundtrip (4->4) matches source exactly; scaled variants produce correct shape counts

**Phase 3: Semantic Search** -- COMPLETE
- `scripts/embedding_generator.py` — generates rich text descriptions from template metadata + creates vector embeddings
- `scripts/semantic_search.py` — searches templates by natural language query with cosine similarity ranking
- Three-tier search: OpenAI text-embedding-3-small -> sentence-transformers local -> keyword fallback
- Embeddings stored as BLOB in SQLite (no ChromaDB dependency — simpler than planned)
- 9/9 search quality tests pass (funnel queries score high, unrelated queries score low)

**Bugs Fixed:**
- `save_template()` now clears old elements on re-learn (was accumulating duplicates)
- Duplicate Title and callout elements in output resolved

#### What Comes Next

**Phase 3.5: Programmatic Freeform Path Generation**
- Generate mathematically correct shell geometry instead of cloning/transforming source shapes
- Guarantees perfect alignment for any stage count

**Phase 4: Content Extraction**
- LLM-based parsing of user prompts into stage labels/values
- e.g. "5-stage sales funnel: Awareness, Interest, Decision, Action, Loyalty" -> structured content

**Phase 5: User API**
- CLI/REST endpoint: user prompt -> search template -> extract content -> generate PPTX
- End-to-end flow without manual intervention

**Phase 6: Scale & Polish**
- Additional template types (timeline, pyramid, comparison, cycle)
- Search quality optimization with more templates

#### Key Requirement: Template Annotation
New templates MUST follow the naming convention for the learner to parse them:
- Parent group: any descriptive name (e.g. "Full Infographic")
- Stage sub-groups: "Stage N Shape" (or similar with Stage + number)
- Callouts: "Stage N Callout Text"
- Connectors: "Stage N Decorative Connector"
- Fixed elements: "Title", "Subtitle"
The learner uses `find_parent_group()` which looks for a top-level grpSp containing nested grpSp children.
