# End-to-End Template Learning & Generation System

> **Master technical documentation for InfographAI.**
> Last updated: 2026-03-12

---

## IMPLEMENTATION PROGRESS (Last updated: 2026-03-13)

> **READ THIS FIRST if starting a new session.** This section is the ground truth for what's built, what works, and what's next.

### Overall Status

| Phase | Name | Status | Notes |
|-------|------|--------|-------|
| Pre-impl | Decoupled geometry engine | ✅ COMPLETE | `layout_descriptor.py` — shape-agnostic learn/generate |
| Pre-impl | Auto-scaler orchestrator | ✅ COMPLETE | `auto_scaler.py` — CLI for learn+generate from any PPTX |
| Pre-impl | Repeat family detector | ✅ COMPLETE | `repeat_family_detector.py` — multi-family detection + companion scaling |
| Pre-impl | Radial engine | ✅ COMPLETE | `radial_engine.py` — circular/radial layout detection + deepcopy preservation |
| Pre-impl | Grid layout detection | ✅ COMPLETE | 2D grid detection (2×2, 3×3 etc.) integrated into layout_descriptor |
| Phase 1 | Core Storage & Name Parsing | ✅ COMPLETE | `db_schema_v2.py`, `name_parser.py`, `template_learner.py` |
| Phase 2 | Spatial Auto-Classification | ✅ COMPLETE | No annotation needed — spatial proximity classifies elements |
| Phase 2b | Slide Analyzer | ✅ COMPLETE | `slide_analyzer.py` — semantic role classification, layout type detection |
| Phase 3 | Content Role Mapping | ✅ COMPLETE | Heuristic role inference with SA fallback + name-based heuristics |
| Phase 3b | Rich Text Extraction | ✅ COMPLETE | text_runs, paragraph_count, line_spacing, bold/italic, text_inset, auto_fit, max_chars, content_hint |
| Intake | Auto-Annotator | ✅ COMPLETE | `auto_annotator.py` — auto-classification + semantic name generation + SVG export |
| Intake | Intake UI | ✅ COMPLETE | `intake_ui.py` — FastAPI web UI for upload, annotate, edit, learn |
| Intake | Descriptor-First Classification | ✅ COMPLETE | Run LayoutDescriptor BEFORE slide_analyzer — authoritative stage/layout detection |
| Intake | PowerPoint Background Rendering | 🟡 IN PROGRESS | COM-rendered slide PNG as SVG background + shape position extraction |
| Refactor | Pipeline Refactor Phase 1: Fix Duplication | 🟡 IN PROGRESS | Remove dual-handling of internal companions; single handler per element |
| Refactor | Pipeline Refactor Phase 2: Element Registry | ❌ NOT STARTED | Add `element_role` column; role-based dispatch at generation time |
| Refactor | Pipeline Refactor Phase 3: Axis-Neutral | ❌ NOT STARTED | Replace axis conditionals with parametric primary/cross axis abstraction |
| Refactor | Pipeline Refactor Phase 4: Complex Slides | ❌ NOT STARTED | Multi-family primary, hierarchical companions, constraint-based positioning |
| Phase 4 | Semantic Search (ChromaDB) | ❌ NOT STARTED | Vector embeddings for template discovery |
| Phase 5 | LLM Content Extraction | 🟡 PARTIAL | Claude integration exists in `slide_generator.py` but not wired to new pipeline |
| Phase 6 | End-to-End Integration | 🟡 PARTIAL | `template_generator.py` generates from DB but needs Phase 4+5 |

### What's Built — File Map

```
scripts/
├── layout_descriptor.py      # Core geometry engine (learn + generate). ~2232 lines.
│                              # Learns LayoutDescriptor from any PPTX group, generates
│                              # scaled versions for any target stage count.
│                              # Handles: overlap, region stretch, lid detection,
│                              # geometric/constant/two-class width functions,
│                              # cross-axis patterns, adaptive sub-group scaling,
│                              # preset geometry adj parameter scaling,
│                              # grid layout detection (2D), z-order preservation.
│
├── auto_scaler.py             # CLI orchestrator. ~1292 lines.
│                              # Uses layout_descriptor + pattern_detector
│                              # + geometry_analyzer + rule_inferencer + shape_transformer
│                              # + radial_engine + repeat_family_detector.
│                              # Commands: analyze, scale, scale_by_descriptor, scale_by_cloning
│
├── template_learner.py        # PPTX → DB learning pipeline. ~2499 lines.
│                              # Phase 1: Parse shapes, extract XML blobs, store in SQLite
│                              # Phase 2: Spatial auto-classification (structural/decorative/contextual)
│                              # Phase 2b: Slide analyzer integration (SA role override)
│                              # Phase 3: Content role inference (label/value/description/icon)
│                              # Phase 3b: Rich text extraction (runs, spacing, insets, auto-fit)
│                              # Entry: learn_template(pptx_path, template_name, template_type, verbose)
│
├── template_generator.py      # DB → PPTX generation. ~709 lines.
│                              # Loads elements from DB, computes stage positions spatially,
│                              # prunes/clones groups, applies content.
│                              # Entry: generate_from_db(template_id, target_stages, ...)
│
├── db_schema_v2.py            # SQLite schema + ORM. ~726 lines.
│                              # Tables: templates, shape_elements, element_relationships
│                              # Stores: xml_blob, geometry, parsed names, spatial metadata,
│                              # content roles, element categories, rich text properties
│                              # (51 columns on shape_elements including 10 rich text fields).
│
├── name_parser.py             # Annotation naming convention parser (FALLBACK only). ~301 lines.
│                              # Pattern: [Item N] [ElementType] [SubType?] [Modifier?]
│                              # Phase 2 spatial classification takes priority.
│                              # Handles zone_type mappings for Description, Date, Title, Callout.
│
├── repeat_family_detector.py  # Multi-family detection + companion scaling. ~927 lines.
│                              # Detects coupled element sets, clusters by structural similarity,
│                              # tags repeat/companion families. Stage-anchored companions
│                              # compute offset from closest source stage.
│
├── radial_engine.py           # Radial layout detection + preservation. ~1667 lines.
│                              # Detects circular/radial infographics (pie, donut, circular steps).
│                              # Preserves freeform (custGeom) shapes via deepcopy.
│                              # Stages = card groups, not freeform shapes.
│
├── auto_annotator.py          # Auto-annotation engine. ~593 lines.
│                              # Classifies shapes, generates semantic names, exports interactive SVG.
│                              # Icon detection from original shape names, connector rendering,
│                              # size filtering for zero-width connectors.
│
├── intake_ui.py               # Template intake web UI (FastAPI). ~1542 lines.
│                              # Upload PPTX → auto-annotate → interactive SVG with selection
│                              # highlighting → edit names → apply annotations → learn.
│                              # Disk-persistent sessions (_sessions.json), auto-commit before learn.
│                              # Runs on http://localhost:8100
│
├── slide_analyzer.py          # Semantic element classifier. ~1776 lines.
│                              # Classifies elements into roles (structural, content, decorative,
│                              # contextual), detects layout type/direction, computes metadata.
│                              # Exports annotated SVG.
│
├── pattern_detector.py        # Repeating group detector. ~918 lines.
│                              # Finds repeating element groups without naming convention.
│                              # Uses structural similarity, aspect ratio, path analysis.
│
├── geometry_analyzer.py       # Geometric relationship analyzer. ~682 lines.
│                              # Extracts: axis, spacing, tapering, edge alignment, vertex positions.
│
├── rule_inferencer.py         # Scaling rule inference. ~701 lines.
│                              # Determines scaling rules from geometry analysis.
│
├── shape_transformer.py       # Shape transformation engine. ~1476 lines.
│                              # Clones XML preserving styles, transforms path vertices.
│
├── geometry_models.py         # Layout geometry calculators. ~642 lines.
│                              # Funnel, Pyramid, Chevron, Timeline, Comparison.
│
├── freeform_generator.py      # OOXML freeform path generator. ~895 lines.
│                              # Generates trapezoid, rectangle, chevron paths from geometry.
│
├── draw_contours.py           # SVG contour visualization. ~182 lines.
├── render_svg_debug.py        # Side-by-side SVG debug renderer. ~231 lines.
│
├── audit_before_after.py      # Audit helper: compare before/after shapes
├── audit_fit.py               # Audit helper: check fit quality
├── deep_fit_analysis.py       # Deep geometric fit analysis
├── diagnose_cap_coverage.py   # Diagnose cap coverage issues
├── diagnose_caps.py           # Diagnose cap/lid issues
├── debug_geometry.py          # Geometry debugging utilities
├── generate_hollow_funnel.py  # Hollow funnel generation helper

docs/
├── learning_pipeline_plan.md  # This file — master technical documentation
├── AI_future_plan.md          # Roadmap for AI-powered compositional generation

data/
├── templates_v2.db            # SQLite database (generated by learning pipeline)
├── intake/                    # Upload directory for intake UI
│   ├── <hash>_<name>.pptx     # Uploaded templates
│   ├── <hash>_<name>.annotated.pptx  # After annotation applied
│   ├── <hash>_<name>.learned.svg     # Diagnostic SVG from learning
│   └── _sessions.json         # Persistent annotation sessions
├── upload*.pptx               # Source template files
└── test_*.pptx                # Generated test outputs
```

**Total codebase: ~19,991 lines across 19 core scripts.**

### How the Pipeline Works (Current State)

```
INTAKE (intake_ui.py → auto_annotator.py):
  Upload PPTX → auto-annotate shapes → display interactive SVG
  → user edits names → apply annotations → save annotated PPTX → trigger learn

LEARNING (template_learner.py):
  Annotated PPTX → find_parent_group → layout_descriptor.learn() → LayoutDescriptor

  Phase 1: Parse shapes, extract XML blobs
  Phase 2: Spatial auto-classification
    1. Find stage groups (repeating pattern via layout_descriptor)
    2. Compute stage-band bounding box
    3. For each non-stage element:
       - Overlap with stage band → structural
       - Near stage band → contextual
       - Far from stage band → decorative
    4. Detect repeating clusters (same-size elements with regular offsets)
    5. Assign elements to nearest stage by spatial proximity

  Phase 2b: Slide analyzer integration
    - slide_analyzer.py classifies elements into semantic roles
    - SA results can override Phase 2 spatial results
    - _ROLE_TO_CATEGORY maps SA roles to (element_category, zone_type) pairs
    - sa_by_name_pos dict keys are (name, x, y) tuples for merge

  Phase 3: Content role inference
    1. Check annotation name first (if meaningful via name_parser)
    2. Font size heuristics: large = label/heading, small = description
    3. Regex patterns: numbers/currency = value, dates = date
    4. Spatial position within stage: top = label, bottom = description
    5. Shape type: picture = icon, textbox with short text = label
    6. Text length threshold: >= 40 chars → description (not label)

  Phase 3b: Rich text extraction
    - _get_rich_text_info(): per-run font properties, paragraph spacing,
      text inset (margins), wrap mode, auto-fit behavior
    - Searches both p:txBody and a:txBody namespaces (top-level vs nested)
    - _estimate_max_chars(): character capacity from box dimensions
    - _infer_content_hint(): maps zone + font to semantic hint

  Classification chain (priority order):
    Phase 2 spatial → Phase 2b slide_analyzer (SA) → Phase 3 heuristic → name_parser annotation
    SA results can override heuristic results.
    Final fallback: name-based heuristics (decorat→decorative, icon→visual, etc.)

  Stage group filtering:
    - unit_xml_order from descriptor identifies actual stage XML indices
    - If parent group has more grpSp children than source_unit_count,
      only descriptor-identified indices are used as stages
    - Prevents non-stage groups from being stored as repeatable stages

  Store in SQLite DB (51 columns per shape_element)

GENERATION (auto_scaler.py → layout_descriptor.py):
  LayoutDescriptor + target_count → new XML group

  1. Learn descriptor from source group (width functions, overlap, region, axis)
  2. Compute target positions and sizes for N stages
  3. Clone source units, remap coordinates with (sx, sy) scale factors
  4. Adaptive sub-group scaling: >40% of parent = structural, ≤40% = decorative
  5. Preset geometry adj parameter scaling (chevron arrow depth etc.)
  6. Region stretch if units don't fill learned region
  7. Companion family scaling (repeat_family_detector)
  8. Radial preservation for circular templates (radial_engine)
  9. Theme + relationship copying for file portability

DB-BASED GENERATION (template_generator.py):
  template_id + target_stages → new PPTX (no source file needed)

  1. Load LayoutDescriptor from DB
  2. Load parent_group_xml from DB
  3. Generate new group via layout_descriptor.generate()
  4. Insert into fresh slide with correct theme + relationships
```

### Templates Tested

| Template | Source File | Type | Source Stages | Tested Outputs | Status |
|----------|-----------|------|---------------|----------------|--------|
| Chevron (horizontal) | `uploadchevron.pptx` | chevron | 8 | 3, 4, 5, 6, 7, 8(rt), 9, 10, 11, 12 | ✅ Working |
| Hollow Funnel (vertical) | `uploadfunnel.pptx` | funnel | 4 | 3, 4(rt), 5, 6, 7 | ✅ Working |
| Funnel1 (opaque mode) | `uploadfunnel1.pptx` | funnel | 4 | 5, 6 | ✅ Working (opaque unit mode) |
| Circular (2×2 grid) | `upload_circular.pptx` | circular | 4 | 4(rt) | ✅ Working (deepcopy preservation) |
| Circular1 (3-stage) | `upload_circular1.pptx` | circular | 3 | 3(rt) | ✅ Working (freeform preservation) |
| Circular2 (2-stage asymm) | `upload_circular2.pptx` | circular | 2 | 2(rt) | ✅ Working (companion scaling) |
| Process Circular (8-step) | `intake/7df5643e1a00_process.annotated.pptx` | circular | 8 | 8 (learned) | ✅ Learned (86 elements, 0 category=other) |

### Key Technical Decisions

1. **EMU coordinate system**: 914400 EMU = 1 inch. Slide = 12,192,000 × 6,858,000 EMU.

2. **lxml proxy `id()` is NOT stable** across iterations. Never use `id(element)` as a dict key for identity comparison. Use `el is other_el` for identity checks. Use `(name, x, y)` tuples for dict keys.

3. **Adaptive sub-group scaling** (in `_rescale_grp()` in layout_descriptor.py):
   - Size ratio >40% of parent in either axis → structural → full scaling with recursive child rescaling
   - Size ratio ≤40% → decorative → reposition only, preserve original dimensions

4. **Preset geometry adj scaling** (in `_rescale_sp()` in layout_descriptor.py):
   - `prstGeom` shapes (like `chevron`) have `adj` parameters controlling arrow notch depth
   - When width changes, scale adj values inversely: `new_val = old_val * (old_cx / new_cx)`

5. **Region stretch** uses `desc.overlap_ratio` (not adaptive — adaptive overlap was tried and reverted).

6. **Classification priority chain**: Phase 2 spatial → Phase 2b slide_analyzer → Phase 3 heuristic → name_parser. Each can override the previous. Final fallback is name-based heuristics.

7. **Python executable**: `/c/Python314/python.exe -X utf8` (Windows, Python 3.14)

8. **OOXML namespace difference**: `txBody` is in `p:` (presentationml) namespace for top-level shapes, `a:` (drawingml) for nested elements. Rich text extraction searches both.

9. **Stage group filtering**: `unit_xml_order` from the layout descriptor identifies which XML indices are actual stages. When parent_grp has more grpSp children than `source_unit_count`, only those indices are used as stages.

10. **Circular infographic preservation**: Freeform (custGeom) shapes cannot be programmatically rescaled. Radial engine detects them; `_check_radial()` deepcopies faithfully. Stages = card groups, not freeform shapes.

11. **Stage detection filters**: `find_parent_group()` Strategy 2 skips groups with >50% custGeom sp children AND mixed-child groups (grpSp+sp = composite elements, not stage containers). Strategy 3 prefers clusters with largest average area.

12. **Grid layout detection**: `_detect_grid()` checks center-X clustering to avoid false grid detection on tapered/centered layouts (funnels). 4×4=16 cell grid can represent 8 stages in a circular template.

13. **python-pptx `relate_to()` does NOT accept rId param**: Must inject `_Relationship` objects directly into `Part._rels._rels` dict to preserve rId values matching deepcopied XML refs.

14. **Opaque Unit mode**: Non-identity transforms (chExt != ext): only change off/ext, never touch children.

15. **Virtual Wrapper**: Top-level sibling stages (no wrapper group) → synthetic grpSp container.

16. **Consensus Count**: Cluster by structural similarity, score = freq × size, largest wins ties.

### Intake UI Features (intake_ui.py)

The intake UI runs on `http://localhost:8100` via FastAPI/Uvicorn.

**Upload Tab:**
- Upload PPTX file → auto-annotated with semantic names
- Auto-annotator classifies shapes using slide_analyzer + layout detection
- Generates interactive SVG showing all shapes

**Annotate Tab:**
- Interactive SVG with bidirectional selection highlighting
- Click shape in list → SVG highlights with pulse animation, non-selected shapes dim to 25%
- Click shape in SVG → list scrolls to match
- Inline name editing with Enter/Escape/blur commit
- "Apply & Learn" button: auto-commits in-progress edits, applies annotations to PPTX, runs learn_template

**SVG Selection Highlighting:**
- `.anno-shape.selected`: blue stroke, drop-shadow glow, 3-pulse animation
- `.anno-svg-wrap.has-selection .anno-shape:not(.selected)`: 25% opacity dimming
- Auto-scrolls both SVG and list to selected element

**Session Persistence:**
- Annotation sessions stored in `data/intake/_sessions.json` (disk-based)
- Survives server restarts
- Sessions include: annotations, auto-annotator results, file paths

**Learned Output:**
- Diagnostic SVG: `<filename>.learned.svg` showing classified elements
- Database: `data/templates_v2.db` with full element hierarchy

### Database Schema (db_schema_v2.py)

**Templates table**: id, name, type, tags, use_cases, industry, description, slide dimensions, stage_count, min/max_stages, orientation, color_palette, accent_colors, title/body font+size, layout_descriptor_json, parent_group_xml

**Shape Elements table** (51 columns):
- Identity: id, template_id, semantic_name, semantic_pattern
- Classification: element_category, zone_type, is_repeatable, stage_index, repeat_axis
- Geometry: x, y, width, height, rotation, x_ratio, y_ratio, width_ratio, height_ratio
- Progression: progression_x_delta, progression_y_delta, progression_width_scale, progression_height_scale
- Style: fill_type, fill_colors, fill_angle, stroke_color, stroke_width, opacity
- Shape: shape_type, xml_blob, path_data
- Text: has_text, placeholder_text, text_anchor, text_valign, font_name, font_size, font_color
- **Rich Text** (added 2026-03-12):
  - text_runs: JSON array of {text, font_name, font_size, font_color, bold, italic, underline}
  - paragraph_count: int
  - line_spacing: float (in points)
  - space_before: float (in points)
  - space_after: float (in points)
  - text_inset: JSON {left, top, right, bottom} in EMU
  - text_wrap: "wrap", "none", "square"
  - auto_fit: "normal", "shrink", "none"
  - max_chars: estimated character capacity from box dimensions
  - content_hint: "title", "subtitle", "heading", "body", "label", "date", "number", "description", "icon", "image", "decorative", "callout_title"
- Hierarchy: parent_id, z_order

### Classification Categories

| Category | Description | Examples |
|----------|-------------|---------|
| structural | Layout skeleton — cloned when scaling | Shape, Body, Container, Card, Panel, Frame, Group, Connector, Bracket, Divider |
| content | User-editable text zones | Label, Value, Title, Description, Date, Text |
| visual | Images and icons | Icon, Avatar, Thumbnail, Photo, Screenshot, Logo, Image, Picture |
| decorative | Style-only elements — preserved but not edited | Decorative modifier, Background |
| contextual | Supporting elements with semantic meaning | Callout, Legend, Badge, Ribbon, Tag |

### Name Parser Convention

Pattern: `[Item N] [ElementType] [SubType?] [Modifier?]`

- Item keywords: Stage, Step, Phase, Level, Item, Event, Point, Card, Column, Row, Node, Slice, Bar, Metric, Option, Tab, Tier, Category, Quadrant, Section
- Element types: Shape, Label, Value, Icon, Callout, Container, Connector, Decorative, Body, Card, Panel, Row, Column, Cell, Bracket, Divider, Frame, Photo, Screenshot, Logo, Avatar, Thumbnail, Description, Date
- Sub-types: Text, Title, Description, Icon, Primary, Secondary, Top, Bottom, In, Out, Shape, Pointer, Glow, Shadow, Highlight, Border, Pattern, Line, Dot, Accent
- Modifiers: Decorative, Primary, Secondary, Featured, Active, Inactive, etc.

Zone type mappings:
- Label → zone=label, content_type=text
- Value → zone=value, content_type=number
- Description → zone=description, content_type=text
- Date → zone=date, content_type=date
- Title (within stage) → zone=label, content_type=text
- Callout Title → zone=callout_title
- Callout Description → zone=callout_description

### Known Issues / Current State

1. **Circular template rescaling**: Freeform (custGeom) shapes cannot be programmatically rescaled. Circular templates are preserved via deepcopy but cannot change stage count. The `AI_future_plan.md` documents the compositional architecture needed to solve this.

2. **"Full Infographic" annotation names**: The Process Circular template (8-step) has 4 stage groups user-annotated as "Full Infographic" instead of proper step names. This is an annotation quality issue — the pipeline handles them correctly as structural stages, but the names should be "Step N Icon Group" for clarity. The UI should ideally warn about names that don't follow the naming convention.

3. **Grid detection on circular templates**: The 8-step Process Circular template is detected as a 4×4=16 cell grid with 8 occupied cells. This works but the grid detection may need refinement for asymmetric circular layouts.

4. **~~Slide analyzer stage count mismatch~~**: FIXED (2026-03-13). Descriptor-first classification now feeds authoritative stage count/axis/taper from LayoutDescriptor into slide_analyzer. SA no longer independently guesses these — it only classifies element roles.

5. **SVG overlay alignment for deep-nested shapes (in progress)**: PowerPoint COM extracts absolute positions for 48/72 shapes on funnel1. The remaining 24 (sub-elements within shapes, e.g. custGeom pieces inside a group) fall back to `_local_to_absolute()` coordinates which may not align perfectly with the background image on opaque templates. These are typically decorative sub-shapes and don't affect user interaction.

### What to Do Next

**Immediate — Pipeline Refactor (4 phases):**

The generation pipeline has three independent systems fighting over the same elements (icons, labels, decorations), causing duplication and misalignment. The refactor unifies element handling under a single authority.

**Phase 1: Fix Icon Duplication (in progress)**
- Remove `_internal_companions` system from `layout_descriptor.py` — icons inside the parent group are already stored in the DB with `parent_id=None` and handled by `_reposition_callout_elements()` in `template_generator.py`
- Keep the `sp` removal from the parent clone (prevents wrong-position artifacts)
- Single handler per element eliminates duplication
- Test: generate Funnel1/Funnel2 at 3/4/5 stages, verify zero duplicate icons

**Phase 2: Unified Element Registry**
- Add `element_role` column to `shape_elements` table: `stage_unit`, `stage_internal`, `stage_companion`, `external_companion`, `fixed`, `structural_decoration`
- Set role at learn time (template_learner.py), use at generation time (template_generator.py)
- Replace heuristic filters (`is_repeatable` + `parent_id` + `element_category` combos) with single role-based dispatch
- Re-learn all templates after schema change

**Phase 3: Axis-Neutral Geometry**
- Replace all `if axis == "vertical"` / `if axis == "horizontal"` conditionals with parametric axis handling
- Companion positioning uses primary-axis ratio + cross-axis offset (works for any axis)
- Store axis-neutral offsets in DB during learning
- Funnels can be vertical, horizontal, diagonal — same code path handles all

**Phase 4: Complex Slide Handling**
- Multi-family primary support (slides with multiple independent infographic groups)
- Hierarchical companions (companion families with their own sub-structure)
- Constraint-based companion positioning (replace fixed offsets with relational constraints)

**After refactor — resume intake work:**

1. **Add more templates** — upload 3-5 more PPTX templates covering diverse layout types (horizontal process, pyramid, hub-spoke). The axis-neutral pipeline should handle them without code changes.

2. **Verify PowerPoint background rendering** — Upload templates through intake UI, verify background image + overlay alignment + delete functionality.

**Next phases:**

4. **Phase 4: Semantic Search (ChromaDB)** — vector embeddings for template discovery from user prompts. Files to create: `scripts/semantic_search.py`, `scripts/embedding_generator.py`.

5. **Phase 5: LLM Content Extraction** — wire Claude API to extract structured content from natural language prompts and map to template content zones.

6. **Phase 6: End-to-End Integration** — connect intake → learn → search → content → generate into a single flow.

**Long-term (see AI_future_plan.md):**

7. **Compositional architecture** — layout engines + shape kits + treatment system for AI-controlled shape generation. Needed for circular template rescaling and creative template generation.

---

## Architecture Deep-Dive

### Learning Pipeline (template_learner.py)

```
learn_template(pptx_path, template_name, template_type, verbose)
  │
  ├── Open PPTX, get slide, sp_tree
  ├── find_parent_group(sp_tree) → parent_grp (or virtual wrapper)
  ├── layout_descriptor.learn(parent_grp) → LayoutDescriptor (desc)
  │
  ├── Phase 2: Spatial auto-classification
  │   ├── _run_spatial_classification(sp_tree, parent_grp, desc)
  │   │   Computes stage-band bounding box, classifies by overlap/proximity
  │   └── Returns: spatial_results dict {name: {category, zone_type, ...}}
  │
  ├── Phase 2b: Slide analyzer
  │   ├── slide_analyzer.classify_elements(slide)
  │   │   Classifies into semantic roles, detects layout type
  │   └── Returns: sa_results list, merged into sa_by_name_pos dict
  │
  ├── Phase 3: Content role inference
  │   ├── _infer_content_role(element) → role, confidence
  │   ├── _run_semantic_classification(elements, desc)
  │   │   Refines zone based on text length (>=40 chars → description)
  │   │   and date/value regex patterns
  │   └── _infer_stage_child_roles(stage_el, stage_idx, desc)
  │
  ├── Phase 3b: Rich text extraction
  │   ├── _get_rich_text_info(el) → {text_runs, paragraph_count, line_spacing, ...}
  │   ├── _estimate_max_chars(width, height, font_size, line_spacing)
  │   └── _infer_content_hint(zone_type, font_size, text, width, height, stage_idx)
  │
  ├── Treatment classification
  │   └── Dominant treatment: flat, 3d, gradient, etc. (from area weights)
  │
  ├── Store template record in DB
  │
  ├── Store elements in DB (3 loops):
  │   ├── 1. Top-level shapes (outside parent_grp)
  │   │   └── For grpSp: _store_grpsp_children() recursive
  │   ├── 2. Stage groups (inside parent_grp, filtered by unit_xml_order)
  │   │   └── For each stage: store stage + all children with parent_offset
  │   │       └── For grpSp children: _store_grpsp_children() recursive
  │   └── 3. Non-stage siblings (inside parent_grp, not stages)
  │       └── Anchor to nearest stage, store with anchor offset
  │           └── For grpSp: _store_grpsp_children() recursive
  │
  └── Return template_id
```

### Category Classification Chain

For each element, category is resolved in this order (first non-"other" wins):

```
1. name_parser.parse_shape_name() → classify_category(element_type, modifier)
   Catches: Shape→structural, Label→content, Icon→visual, Decorative→decorative, etc.

2. SA lookup: sa_by_name_pos[(name, x, y)] → element_category
   Catches: slide_analyzer role-based classification

3. Name-based fallback heuristics:
   - 'decorat' or 'background' in name → decorative
   - 'icon' or 'image' in name → visual
   - 'connector' in name → structural
   - has_text → content
   - shape_type == 'picture' → visual
   - shape_type == 'freeform' and no text → structural
   - else → decorative

4. Non-stage siblings: default to 'structural' (line 2337-2339)
```

### Generation Pipeline

```
auto_scaler.py:
  PPTX + target_stages → new PPTX
  │
  ├── find_parent_group() → parent_grp
  ├── _check_radial() → if circular, deepcopy faithfully
  ├── detect_families() → primary + companion families
  ├── layout_descriptor.learn(primary_family) → desc
  ├── layout_descriptor.generate(desc, target_count) → new_group_xml
  ├── For each companion: scale_companion_family()
  ├── _copy_theme(), _copy_slide_rels()
  └── Save PPTX

template_generator.py:
  template_id + target_stages → new PPTX (no source file)
  │
  ├── Load template from DB
  ├── Deserialize LayoutDescriptor from JSON
  ├── Parse parent_group_xml
  ├── generate() → new group
  └── Build slide + save PPTX
```

### Intake UI Architecture (intake_ui.py)

```
FastAPI Server (port 8100)
  │
  ├── GET /                           → HTML page with Upload + Annotate + Summary tabs
  ├── POST /api/upload                → Save PPTX, run auto_annotator, return annotations + SVG
  ├── POST /api/annotate/update       → Update individual annotation name
  ├── POST /api/annotate/learn        → Apply annotations to PPTX, run learn_template
  ├── GET /api/templates              → List learned templates
  └── GET /api/templates/{id}         → Template details + elements

Session persistence:
  _annotation_sessions stored in data/intake/_sessions.json
  Load on startup, save after create/update/delete

SVG interaction:
  - Each shape rendered as SVG path/rect/ellipse with data-shape-id attribute
  - Click list item → selectShape(id) → add .selected class, dim others, pulse animation
  - Click SVG shape → find matching list item, trigger selectShape
  - Auto-scroll both containers to selected element
```

### Rich Text Schema (added 2026-03-12)

The 10 rich text fields added to `shape_elements`:

| Field | Type | Description |
|-------|------|-------------|
| text_runs | TEXT (JSON) | Array of {text, font_name, font_size, font_color, bold, italic, underline} per text run |
| paragraph_count | INTEGER | Number of paragraphs in the text body |
| line_spacing | REAL | Line spacing in points (from lnSpc element) |
| space_before | REAL | Space before paragraph in points |
| space_after | REAL | Space after paragraph in points |
| text_inset | TEXT (JSON) | {left, top, right, bottom} margins in EMU |
| text_wrap | TEXT | "wrap", "none", or "square" |
| auto_fit | TEXT | "normal" (auto-fit enabled), "shrink" (shrink on overflow), "none" (no auto-fit) |
| max_chars | INTEGER | Estimated character capacity based on box dimensions and font size |
| content_hint | TEXT | Semantic hint: title, subtitle, heading, body, label, date, number, description, icon, image, decorative, callout_title |

### Backward Compatibility

`db_schema_v2.py` includes `_alter_table_if_needed()` which adds the 10 new columns to existing databases that don't have them. New databases get the full schema from the start.

---

## Bugs Fixed (Changelog)

### 2026-03-13: Descriptor-First Classification + PowerPoint Background Rendering

**Descriptor-first refactor (4 files):**
- **Problem**: Every new template triggered false classifications — slide_analyzer independently guessed layout type, stage count, and stage boundaries using brittle heuristics. Funnel1 showed "2 stages | linear_h" instead of "4 stages | linear_v".
- **Solution**: Run `layout_descriptor.learn()` FIRST, pass descriptor as optional parameter to `classify_elements()` and `compute_metadata()`. When descriptor is provided, stage detection uses the descriptor's authoritative unit positions; layout type, taper, and template class derived from descriptor geometry.
- Files modified: `slide_analyzer.py` (new `_assign_stages_from_descriptor()`, `_verify_axis_from_descriptor()`, `_is_tapered_from_descriptor()`, `_layout_type_from_descriptor()`, `_template_class_from_descriptor()`), `auto_annotator.py`, `template_learner.py`, `intake_ui.py`
- All existing callers continue working unchanged (descriptor param is optional, falls back to heuristic path)

**Axis verification for opaque templates:**
- **Problem**: Funnel1 (opaque, non-identity transforms) had X-spread > Y-spread in child coordinate space → descriptor detected horizontal axis. But visual layout is vertical (monotonically decreasing widths top-to-bottom).
- **Solution**: `_verify_axis_from_descriptor()` checks which sort order (by-X vs by-Y) gives monotonic size progression. Requires ≥2 strict changes to avoid false positives from step functions (e.g. two-row chevron pattern).

**Chevron false funnel fix:**
- **Problem**: Chevron's alternating cy pattern (ABABAB) was fitted as geometric (ratio=1.02) → `_is_tapered_from_descriptor()` returned True → classified as "funnel" instead of "timeline".
- **Solution**: `_is_tapered_from_descriptor()` checks actual unit sizes for ≥20% range AND ≥75% monotonicity across both sort orders, instead of trusting progression function kind.

**PowerPoint background rendering (in progress):**
- **Problem**: Hand-drawn SVG shapes don't match PowerPoint's actual rendering, especially for opaque templates with non-identity transforms.
- **Solution**: `render_slide_to_png()` uses PowerPoint COM (win32com) to export slide as PNG + extract absolute shape positions. Background image shown in SVG with transparent interactive overlays. Shape positions from COM are pixel-perfect.
- Added `pointer-events="none"` on background image so clicks pass through to overlays
- Added `fill: rgba(59,130,246,0.2)` on `.selected` CSS for visible selection highlight
- Shape positions stored in session for SVG regeneration on annotation edits
- 48/72 shapes get COM positions; remaining 24 (deep sub-elements) fall back to `_local_to_absolute()`

**Radial false positive in auto_scaler.py:**
- Skip radial detection when descriptor identifies linear axis (`desc.axis not in ('vertical', 'horizontal')`)

### 2026-03-12: Classification + Rich Text + Intake UI

**category=other elimination:**
- Fixed `classify_category()` in name_parser.py: added Group, Connector, Divider, Bracket to structural; Image to visual; Decorative, Background to decorative
- Added SA results lookup + name-based fallback heuristics in `_store_grpsp_children()` and stage children loop
- Added `sa_by_name_pos` parameter threading through all call sites
- Result: 0 elements with category=other on Process Circular template (was 19)

**Stage group filtering:**
- Added `unit_xml_order`-based filtering to prevent non-stage grpSp children from being treated as stages
- Prevents "Full Infographic" wrapper groups or companion groups from appearing as repeatable stages

**Rich text extraction:**
- Added `_get_rich_text_info()` searching both `p:txBody` (top-level) and `a:txBody` (nested) namespaces
- Added `_estimate_max_chars()` for character capacity estimation
- Added `_infer_content_hint()` for semantic content type mapping
- Fixed `_run_semantic_classification()` to refine STAGE_LABEL zone based on text length (>=40 → description)
- Added zone_type mappings in name_parser for Description, Date, Title element types

**Intake UI:**
- SVG selection highlighting with pulse animation and dimming
- Disk-persistent annotation sessions (`_sessions.json`)
- Auto-commit in-progress edits before "Apply & Learn"
- Icon-named shapes: name-based icon detection before FIXED fallback in auto_annotator
- Connector rendering: detect vertical (cx<1000) vs horizontal (cy<1000) connectors
- Zero-width connector size filter fix

### Pre-2026-03-12: Core Pipeline

- `id()` on lxml elements NOT stable → replaced with `is` identity
- Grid layout detection and generation for 2D templates
- Companion families that overlap primary structure → skipped
- Repeat Family Detector for multi-family template scaling
- Opaque unit architecture, virtual wrapper, and theme preservation
- Complete Phase 1-3 annotation-free template pipeline
- Seam repair with shell-bottom-derived cap widths
- Phase 6 visual fidelity fixes
- Native PptxGenJS chart integration

---

## Running the System

### Start Intake UI
```bash
/c/Python314/python.exe -X utf8 scripts/intake_ui.py
# Server runs on http://localhost:8100
```

### Learn a Template (CLI)
```bash
/c/Python314/python.exe -X utf8 scripts/template_learner.py data/intake/<file>.annotated.pptx --verbose
```

### Scale a Template (CLI)
```bash
/c/Python314/python.exe -X utf8 scripts/auto_scaler.py data/<template>.pptx --stages N --output data/test_<name>.pptx --descriptor --verbose
```

### Generate from DB (CLI)
```bash
/c/Python314/python.exe -X utf8 scripts/template_generator.py --template-id <id> --stages N --output data/test.pptx
```

### List Learned Templates
```bash
/c/Python314/python.exe -X utf8 scripts/template_learner.py --list
```

### Port Conflicts
If port 8100 is in use:
```bash
netstat -ano | grep :8100
taskkill //F //PID <pid>
```
