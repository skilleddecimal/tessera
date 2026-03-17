# End-to-End Template Learning & Generation System

> **Master technical documentation for InfographAI.**
> Last updated: 2026-03-15

---

## IMPLEMENTATION PROGRESS (Last updated: 2026-03-15)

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
| Refactor 1 | Fix Duplication | ✅ COMPLETE | Remove dual-handling of internal companions; single handler per element |
| Refactor 2 | Element Registry | ✅ COMPLETE | `element_role` column; role-based dispatch at generation time |
| Refactor 3 | Axis-Neutral | ✅ COMPLETE | Replace axis conditionals with parametric primary/cross axis abstraction |
| Refactor 4 | Multi-Family | ✅ COMPLETE | Multi-family primary, hierarchical companions, constraint-based positioning |
| Genome 5 | Geometry Normalization | ✅ COMPLETE | `canonical_geometry`: width_ratios, height_ratios, taper, centering, envelope |
| Genome 6 | Mandatory Field Gate | ✅ COMPLETE | `check_genome_completeness`, UI genome status endpoint |
| Genome 7 | Companion Normalization | ✅ COMPLETE | gap_ratio_a/b, width_ratio, height_ratio for companions |
| Genome 8 | Size Standardization | ✅ COMPLETE | Stage-relative ratios for children, stage_anchor for companions |
| Genome 9A | Opaque Axis Detection | ✅ COMPLETE | Taper-based axis detection for opaque templates (funnel1 fix) |
| Genome 9B | Opaque Transform Metadata | ✅ COMPLETE | structural_core_ratios, cross_center_offsets, transform_scales |
| Genome 9C | Canonical for All Templates | ✅ COMPLETE | Remove opaque bypass; monotonic clone source selection |
| Genome 9D | Dead Code Cleanup | ✅ COMPLETE | Remove `_compute_opaque_geometry`; canonical is only path |
| Genome 9E | Structural Core Centering | ✅ COMPLETE | Ring centers at visual_center with 0% deviation |
| Genome 10A | Visual Taper Ratios | ✅ COMPLETE | structural_core_visual_ratios, structural_core_fractions for opaque templates |
| Genome 10B | Type-Specific Detectors | ✅ COMPLETE | 56 detectors (Cat 38-93), funnel/chevron/cycle have full geometry capture |
| Shape-First A | Type Inference Infrastructure | ✅ COMPLETE | `infer_fine_type_early()`, TypeInference, 5 signal priorities |
| Shape-First B | Type Drives Axis | ✅ COMPLETE | Axis set from fine_type when confidence ≥ 0.7, circular→radial fix |
| Shape-First C | Governance-Tactical Generation | ✅ COMPLETE | Field-driven generation: wall angles for funnels, radial math for circulars |
| Shape-First D2 | Rotation/Flip + Radial Retirement | ✅ COMPLETE | rot/flipH/flipV capture, dual-orientation radial, radial engine retired |
| Phase 12 | Layered Constraint Resolution | ✅ COMPLETE | Zero-code generation architecture. 4-layer engine + Layer 5 post-assembly |
| Phase 13 | Companion Family System | ✅ COMPLETE | Structural clustering + transform inference for callouts/decoratives |
| Phase 13a | Structural Family Detection | ✅ COMPLETE | ElementSignature clustering, count alignment, spatial proximity assignment |
| Phase 13b | Genome Population | ✅ COMPLETE | companion_families in canonical_geometry, DB columns added |
| Phase 13c | Family-Based Generation | ✅ COMPLETE | Transform-based positioning (alternating/constant/progressive/rotational/per_instance) |
| Phase 13d | Radial Shape Fix | ✅ COMPLETE | custGeom vertex remap + non-custGeom child repositioning |
| Phase 14 | Universal Companion Placement | 🔨 IN PROGRESS | Cross-axis pattern detection, opaque internal companions, per_instance→rule inference |
| Phase 14a | Cross-Axis Aware Detection | ❌ NOT STARTED | Pass axis to detector, check cross-axis for alternating (not just dx) |
| Phase 14b | Opaque Internal Companions | ❌ NOT STARTED | Detect callout sub-groups inside opaque stages, post-process after cloning |
| Phase 14c | per_instance Rule Inference | ❌ NOT STARTED | Re-analyze per_instance as cross-axis alternating / radial-outward / edge-anchored |
| Phase 14d | Slide Boundary Awareness | ❌ NOT STARTED | Prevent companions from overlapping title/footer regions |
| Phase 13d | Radial Shape Fix | ❌ NOT STARTED | Reposition non-custGeom children after vertex remap |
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

> **Note**: Phase 12 (Layered Constraint Resolution) will replace the internal compute/assembly paths below with a unified constraint-driven pipeline. See the Phase 12 spec for the target architecture.

```
auto_scaler.py:
  PPTX + target_stages → new PPTX
  │
  ├── find_parent_group() → parent_grp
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

---

## Template Genome — Type-Specific Geometry (Phase 10)

> **Reference**: `docs/template_genome.xlsx` — Complete genome specification (1,167 fields, 93 categories)
>
> **Generator**: `scripts/generate_genome_excel.py` — Run to regenerate the Excel after field changes

### Overview

The Template Genome has two tiers:

**Tier 1: Universal (Categories 1-36)** — Captured for every shape on every template. Covers OOXML fidelity, slide layout, geometry, fills, text, effects, connectors, groups, tables, charts, SmartArt, and roundtrip safety. 36 categories, ~600 fields.

**Tier 2: Type-Specific (Categories 37-93)** — Additional fields captured when the infographic type is recognized. Each type gets its own category with fields specific to that visual structure. 57 categories, ~530 fields.

### Why Type-Specific Geometry Matters

The current taper bug in funnel1 exists because we capture **bounding box** width_ratios `[1.0, 0.90, 0.83, 0.73]` but the **visual ring** taper is much steeper: `[1.0, 0.83, 0.59, 0.43]`. Different clone sources have different internal ring-to-group proportions, so bounding box interpolation produces uneven visual steps at clone-group boundaries.

For funnels specifically, we need: per-stage visual width (not bbox), wall angles, center spine, separator style. These fields let us interpolate the **visual silhouette** rather than just the container.

### Type-Specific Categories (37-93)

| # | Type | Key Fields |
|---|------|-----------|
| 37 | Baseline (all types) | Object frame, path model, adjustment handles, topology, symmetry, visual taper |
| 38 | List / stacked cards | Block count, spacing, corner radii, alignment spine, alternating offsets |
| 39 | Horizontal process | Stage order, step gaps, separator type, progression direction |
| 40 | Chevron process | Head angle, tail angle, notch depth, overlap, seam positions |
| 41 | Arrow process | Head/shaft dimensions, direction, segment boundaries |
| 42 | Ribbon / banner | Fold lines, depth, front/back faces, tail cut angle |
| 43 | Timeline (linear) | Axis endpoints, milestone positions, marker shapes, placement pattern |
| 44 | Timeline (curved) | Spline path, curvature, tangent angles, direction reversals |
| 45 | Roadmap / Gantt | Lanes, phase bands, bar positions, dependency connectors |
| 46 | Step / staircase | Riser height, tread width, slope direction, cumulative profile |
| 47 | Funnel | **Top/bottom width, wall angles, per-stage widths, visual taper ratios, 3D faces** |
| 48 | Frustum / cone | Taper angle, arc depths, horizon line, wall curvature |
| 49 | Pyramid | Base width, apex point, edge angles, tier boundaries, tier widths |
| 50 | Triangle / wedge | Corner coords, apex angle, internal splits |
| 51 | Hourglass / bow-tie | Left/right geometry, waist position, crossing angle |
| 52 | Cycle (circular arrows) | Radii, segment sweeps, gap angles, arrowhead geometry, flow direction |
| 53 | Donut / ring | Radii, segment sweeps, nested rings, radial dividers |
| 54 | Pie / wedge | Center, radius, per-wedge angles, explode offsets |
| 55 | Radial hub-and-spoke | Hub center/radius, spoke angles/lengths, angle distribution |
| 56 | Wheel / orbit | Ring radii, node angular positions, satellite spacing |
| 57 | Target / bullseye | Ring radii, ring thickness uniformity, marker positions |
| 58 | Venn / Euler | Circle centers, radii, overlap regions, intersection contours |
| 59 | Petal / flower | Petal count, angle spacing, rotation, symmetry order |
| 60 | Matrix (NxM) | Row/col counts, cell sizes, gutters, central axes |
| 61 | Quadrant / perceptual map | Axis intercepts, plot points, background bands |
| 62 | Grid / heatmap | Cell positions, banding, merged cells, conditional markers |
| 63 | Hierarchy / org chart | Node bboxes per level, parent-child links, branch routing |
| 64 | Decision tree | Branch splits, label anchors, connector paths |
| 65 | Flowchart | Node symbols, connector routing, directionality, swimlane assignment |
| 66 | Swimlane | Lane boundaries, cross-lane connectors, node ordering |
| 67 | Sankey / alluvial | Node heights, link thickness, bezier controls, split/merge ratios |
| 68 | Network / graph | Node positions/sizes, edge list, cluster hulls, layout type |
| 69 | Fishbone / Ishikawa | Spine path, rib angles/lengths, side alternation |
| 70 | Bridge / continuum | Baseline path, stage blocks, deck curvature |
| 71 | Mountain / peak | Path points, peak positions, terrain polygon |
| 72 | Wave / sine | Amplitude, wavelength, crest/trough positions |
| 73 | Spiral | Center, start/end radius, turn count, growth rate |
| 74 | Infinity loop | Left/right radii, crossover coordinates, node positions |
| 75 | Comparison | Panel widths, divider, mirrored geometry, internal spacing |
| 76 | Table infographic | Row/col dimensions, merged cells, icon/text slots |
| 77 | KPI cards | Card size, internal zones, progress bar, mini-chart |
| 78 | Gauge / speedometer | Radii, sweep angle, needle, threshold bands |
| 79 | Thermometer | Tube bbox, bulb radius, fill height, scale ticks |
| 80 | Battery / progress | Shell bbox, segment count, fill index, direction |
| 81 | Layer cake / stacked | Layer heights/widths, centerline, 3D depth offset |
| 82 | Nested containers | Container tree, inset per level, containment depth |
| 83 | Callout cluster | Primary bbox, leader paths, collision offsets |
| 84 | Photo / picture | Frame geometry, crop mask, aspect treatment |
| 85 | Device mockup | Frame path, screen inset, bezel thickness |
| 86 | Map infographic | Region paths, pin coordinates, legend geometry |
| 87 | Calendar | Cell grid, header bands, event spans |
| 88 | Pyramid list / hybrid | Background shape, tier boundaries, overlay cards |
| 89 | SmartArt-native | Layout type, node hierarchy, rendered geometry |
| 90 | Grouped composite | Group bbox, child transforms, normalized positions |
| 91 | Connector-driven | Rendered paths, site indices, elbow/spline controls |
| 92 | Custom / freeform | Full path commands, guide formulas, handle ranges |
| 93 | Stacked blocks | Block dimensions, stagger pattern, seam lines |

### Implementation Status

**Phase 10A — Visual Taper Ratios** ✅ COMPLETE
Added `structural_core_visual_ratios` and `structural_core_fractions` to opaque_transforms in `canonical_geometry`. Back-computes ext from visual taper curve during generation. Fixed funnel taper bug.

**Phase 10B — Type-Specific Detectors** ✅ COMPLETE
Implemented 56 type-specific detectors (categories 38-93). Fields populated at learn time based on `infographic_type`. Funnel, chevron, and cycle types capture full geometry (wall angles, taper direction, radii, gap angles, flow direction).

**Shape-First A — Type Inference Infrastructure** ✅ COMPLETE
- `TypeInference` dataclass: `fine_type`, `confidence`, `candidates`, `source` signal
- `infer_fine_type_early()` in `type_geometry.py` — runs BEFORE axis detection
- 5 signal priorities: preset (0.95), radial (0.85), grid (0.80), taper (0.75), spread (0.50)
- `_TYPE_AXIS_MAP` — 29 fine types → axis mappings (vertical/horizontal/radial/grid)
- Anti-taper guard on radial signal to prevent funnels from misdetecting as radial

**Shape-First B — Type Drives Axis** ✅ COMPLETE
- When confidence ≥ 0.7 and type in `_TYPE_AXIS_MAP` → axis set from type (no spread fallback)
- Grid detection only runs if type says grid or no confident result
- Circular template correctly gets `axis=radial` instead of grid

**Shape-First C — Governance-Tactical Generation** ✅ COMPLETE
- **Governance layer**: Full geometric constraints from `type_specific` + `canonical_geometry` — envelope, wall angles, radii, centers, taper, flow direction, gap angles
- **Tactical layer**: One unified `_compute_canonical_targets()` reads governance fields, computes stage positions/sizes for any N
- Field-driven dispatch (no type name checks):
  - `outer_radius + center` present → `_compute_radial_targets()` (angular distribution)
  - `wall_angle + taper_direction` present → `_compute_governed_cross_sizes()` (taper from angles)
  - Neither → ratio interpolation fallback (chevrons, lists, timelines)
- Removed per-type `GENERATOR_REGISTRY` and all 7 pass-through generators
- Wall angle governance: `width = top_width - y_offset × tan(left_angle) - y_offset × tan(right_angle)`
- Radial governance: equal angular distribution with gap angles, avg radius positioning

**Shape-First D2 — Rotation/Flip Pipeline + Genome Wiring** ✅ COMPLETE
- **Rotation/flip capture**: `_read_xfrm()` reads `rot`, `flipH`, `flipV`. `UnitInfo` stores them. `raw_positions` includes them. `_apply_rotation()` sets them on generated groups.
- **Radial engine retired**: Removed from `auto_scaler.py` assembly loop. All types use governance-tactical path.
- **Dual-orientation radial**: Detects portrait vs landscape card classes, picks correct orientation per angular position.
- **Spacing ratios wired**: `spacing_ratios` (previously dead) now drives non-uniform gap interpolation in `_compute_canonical_targets()`.
- **Z-order rule wired**: `z_order_rule` from canonical_geometry now overrides XML-based z-order detection.
- **Symmetry-driven centering**: `symmetry_vertical`/`symmetry_horizontal` (previously dead) now upgrade centering_rule when it's "none".
- **Visual taper fallback**: `funnel_visual_taper_ratios` (previously dead) now used as mid-priority cross-size source between wall angles and ratio interpolation.
- **Chevron overlap**: `chevron_overlap` (previously dead) now forces uniform cross-sizes for chevron types.
- **Genome fields**: 10 canonical + 4-9 type-specific fields now flow through to generation per template type.
- **Genome Excel**: 1,167 fields, 93 categories. 17 new fields for rotation governance, connectors, fill/text/effect progression.

### Remaining Work

**Phase E — User Confirmation in Intake UI** (PLANNED)
When `needs_type_confirmation=True` (confidence < 0.7), show candidate types in intake UI for user selection. `/api/confirm_type` endpoint, override parameter on `learn()`.

**Phase F — Grid as a Type** (PLANNED)
Grid detection through type inference instead of `_detect_grid()` early return. Already registered in `_TYPE_AXIS_MAP`.

---

## Phase 12: Layered Constraint Resolution — Generation Architecture v2

> **Status**: ARCHITECTURE SPEC — Approved for implementation
> **Goal**: Zero-code template addition at 5M+ template scale
> **Replaces**: The 4 separate compute paths + 3 assembly paths in `layout_descriptor.py`

### Problem Statement

The current generation code has **4 geometry compute paths** (`_compute_canonical_targets`, `_compute_radial_targets`, `_compute_grid_geometry`, `_compute_geometry_unified`) and **3 assembly paths** (opaque, identity, grid). Each path re-derives the same concepts (sizing, spacing, centering) independently. Adding a new geometric pattern requires touching multiple functions. At 5M templates, we need generation that:

1. **Never requires new code** for a new template
2. **Standardizes** the algorithm across ALL types (funnel, radial, grid, staircase, anything)
3. **Uses all genome data** — every field captured during learning influences output
4. **Preserves visual integrity** while scaling X stages → Y stages

### Core Insight: Geometry-Implied Generation

Type names are labels; geometry is the instruction set. A "funnel" is not generated because we know it's a funnel — it's generated because the genome contains `wall_angle=7.18°` and `centering_rule=center_x`. At 5M templates, type becomes noise. The genome fields present on a template determine which math runs, period.

The fields themselves are **mutually exclusive by construction**: a template's stages are physically either arranged in a ring (`outer_radius` present) or along a line (not present) or in a grid (`grid_rows` present). Learning captures what exists. Generation applies what was captured.

### Architecture: Layered Constraint Resolution

Every template's generation is: **start with N target slots, apply all genome-driven constraints in layer order, stretch to fill envelope.**

Constraints are organized into 4 layers that execute sequentially. Conflicts are impossible because:
- Layers execute in strict order (1→2→3→4), each building on the previous
- Within Layers 1-2, categories are **exclusive** (first matching constraint wins)
- Within Layer 3, categories are **additive** (orthogonal refinements that touch different fields)
- Layer 4 is **mandatory** (always runs, final authority)

```
LAYER 1: TOPOLOGY        How stages relate to each other
                          Sets the COORDINATE SYSTEM for subsequent layers
                          Exclusive: only ONE topology per template

LAYER 2: DISTRIBUTION    Where within that topology stages are placed
                          Sets RELATIVE positions and sizes
                          Exclusive per category (one sizing strategy, one spacing strategy)

LAYER 3: REFINEMENT      Adjustments to individual stage properties
                          Modifies positions/orientations in-place
                          Additive: all matching refinements run (they're orthogonal)

LAYER 4: ENVELOPE        Absolute bounds enforcement
                          Scales/clips everything to fit learned envelope
                          Mandatory: always runs as final step
```

### Layer 1: Topology (Exclusive — first match wins)

Determines the coordinate system. Only ONE topology per template.

| Constraint | Required Fields | What It Does |
|---|---|---|
| `topology_radial` | `outer_radius` | Distribute N stages on circle at learned radius, compute angles |
| `topology_grid` | `grid_rows`, `grid_cols` | Distribute N stages in R×C arrangement |
| `topology_curve` | `curve_path_lengths`, `curve_curvature_ratio` | Distribute N stages along learned curved path |
| `topology_tree` | `tree_levels`, `tree_stages_per_level` | Distribute N stages across hierarchy levels |
| `topology_linear` | *(default, no fields required)* | Distribute N stages along progress axis (vertical or horizontal) |

**Output**: Initial `{x, y}` positions for all N stages + coordinate context for Layer 2.

**Why no conflicts**: A template's stages are physically in one arrangement. Learning captures what exists. Only one topology constraint's fields will be present.

### Layer 2: Distribution (Exclusive per category)

Refines sizes and spacing within the topology set in Layer 1. Three independent categories, each with exclusive alternatives:

**Category: cross_size** — How wide/tall each stage is on the cross-axis

| Constraint | Required Fields | What It Does |
|---|---|---|
| `cross_wall_taper` | `wall_angle` | Width decreases by `tan(angle)` per unit of progress |
| `cross_visual_taper` | `visual_taper_ratios` | Width follows learned visual silhouette curve |
| `cross_uniform` | `cross_uniform: true` or `chevron_overlap` | All stages same cross-axis size |
| `cross_ratio` | *(default)* | Interpolate `width_ratios` to target count |

**Category: progress_size** — How tall/wide each stage is on the progress-axis

| Constraint | Required Fields | What It Does |
|---|---|---|
| `progress_ratio` | *(always, uses `height_ratios`)* | Interpolate learned height distribution to target count |

**Category: spacing** — Gaps/overlaps between adjacent stages

| Constraint | Required Fields | What It Does |
|---|---|---|
| `spacing_proportional` | `spacing_ratios` (with `spacing_mode=proportional`) | Non-uniform gaps interpolated from learned pattern |
| `spacing_overlap` | *(default, uses `overlap_ratio`)* | Uniform overlap between adjacent stages |

**Category: clone_source** — Which source stage to clone for each target

| Constraint | Required Fields | What It Does |
|---|---|---|
| `clone_opaque` | `opaque_transforms` | Width-ratio-matched clone source with visual taper correction |
| `clone_role` | *(default)* | Role-based (lid) + closest cross-axis size match |

### Layer 3: Refinement (Additive — all matching run)

Each refinement modifies a specific property. They're orthogonal by design.

| Constraint | Required Fields | What It Does |
|---|---|---|
| `refine_centering` | `centering_rule` | Center stages on cross-axis using visual_center |
| `refine_symmetry` | `symmetry_vertical` or `symmetry_horizontal` | Upgrade centering_rule when it's "none" |
| `refine_rotation` | `rotation_rule` | Apply tangential/constant/none rotation to each stage |
| `refine_z_order` | `z_order_rule` | Set XML append order (front_to_back / back_to_front) |
| `refine_dual_orient` | `dual_orientation: true` | Pick portrait vs landscape card class per angular position |
| `refine_opaque_center` | `structural_core_ratios` | Center opaque stages using core position, not bbox center |

### Layer 4: Envelope (Mandatory — always runs)

| Constraint | Required Fields | What It Does |
|---|---|---|
| `enforce_envelope` | `envelope` *(always present)* | Scale all positions/sizes so stages fill the learned bounding box |
| `enforce_slide_bounds` | *(always)* | Clamp to slide dimensions (12192000 × 6858000 EMU) |

### Data Flow: GenerationContext

```python
@dataclass
class GenerationContext:
    """Flows through all constraint layers, accumulating results."""
    # Immutable inputs (set once at start)
    desc: LayoutDescriptor
    target_count: int
    genome: dict              # Flattened: canonical_geometry + type_specific merged
    envelope: dict            # {x, y, cx, cy}
    source_count: int
    is_vertical: bool
    is_opaque: bool

    # Populated by Layer 1 (Topology)
    positions: List[dict]     # {x, y} per target stage
    topology: str             # "linear" / "radial" / "grid" / "curve" / "tree"

    # Populated by Layer 2 (Distribution)
    sizes: List[dict]         # {cx, cy} per target stage
    clone_sources: List[int]  # Which source stage to clone per target

    # Populated by Layer 3 (Refinement)
    orientations: List[dict]  # {rot, flipH, flipV} per target stage
    z_reverse: bool           # Whether to reverse XML append order

    # Populated by Layer 4 (Envelope)
    targets: List[dict]       # Final merged {x, y, cx, cy, rot, ...} per target
```

### Genome Flattening

Currently, genome data is split across two levels:
- `canonical_geometry` (envelope, ratios, spacing, visual_center, opaque_transforms)
- `canonical_geometry.type_specific` (wall_angle, outer_radius, symmetry, etc.)

For constraint resolution, these are **flattened into a single dict** at the start of generation:

```python
def _flatten_genome(desc):
    """Merge canonical_geometry + type_specific into one flat dict."""
    genome = dict(desc.canonical_geometry)
    ts = genome.pop("type_specific", {})
    genome.update(ts)
    # Promote nested fields
    ot = genome.get("opaque_transforms", {})
    if ot:
        genome["structural_core_ratios"] = ot.get("structural_core_ratios")
        genome["structural_core_fractions"] = ot.get("structural_core_fractions")
        genome["visual_taper_ratios"] = ot.get("visual_taper_ratios")
        genome["cross_center_offsets"] = ot.get("cross_center_offsets")
    return genome
```

After flattening, constraint solvers read fields directly: `ctx.genome["wall_angle"]` — no nested lookups, no `ts.get()` vs `cg.get()` ambiguity.

### Constraint Registry & Resolution Engine

```python
@dataclass
class Constraint:
    layer: int              # 1=topology, 2=distribution, 3=refinement, 4=envelope
    category: str           # Groups mutually exclusive constraints
    required_fields: List[str]  # ALL must be present and non-None to activate
    priority: int           # Within same layer+category, higher priority wins (default 0)
    solver: Callable        # function(ctx: GenerationContext) -> None (mutates ctx)

CONSTRAINT_REGISTRY: List[Constraint] = []

def constraint(layer, category, fields=None, priority=0):
    """Decorator: register a constraint solver."""
    def wrapper(fn):
        CONSTRAINT_REGISTRY.append(Constraint(
            layer=layer, category=category,
            required_fields=fields or [],
            priority=priority, solver=fn,
        ))
        return fn
    return wrapper


def resolve_constraints(ctx: GenerationContext):
    """Execute all applicable constraints in layer order."""
    by_layer = sorted(CONSTRAINT_REGISTRY, key=lambda c: (c.layer, -c.priority))

    for layer_num in [1, 2, 3, 4]:
        layer_constraints = [c for c in by_layer if c.layer == layer_num]

        # Group by category
        categories = {}
        for c in layer_constraints:
            categories.setdefault(c.category, []).append(c)

        for category, candidates in categories.items():
            if layer_num in (1, 2):
                # EXCLUSIVE: first constraint whose required fields are ALL present
                for c in candidates:
                    if _fields_present(ctx.genome, c.required_fields):
                        c.solver(ctx)
                        break
                else:
                    # No specific fields matched — run the default (empty fields list)
                    defaults = [c for c in candidates if not c.required_fields]
                    if defaults:
                        defaults[0].solver(ctx)

            elif layer_num == 3:
                # ADDITIVE: all matching constraints run
                for c in candidates:
                    if _fields_present(ctx.genome, c.required_fields):
                        c.solver(ctx)

            elif layer_num == 4:
                # MANDATORY: always runs
                for c in candidates:
                    c.solver(ctx)


def _fields_present(genome, fields):
    """Check if all required fields are present and non-None."""
    return all(
        f in genome and genome[f] is not None
        for f in fields
    )
```

### Unified Assembly

The 3 current assembly paths (opaque, identity, grid) collapse into ONE:

```python
def assemble(ctx, source_units, parent_grp):
    """Clone source XML, apply geometry from ctx.targets. ONE path for all types."""
    new_parent = deepcopy(parent_grp)
    _remove_old_units(new_parent, ctx.desc)

    for i in range(ctx.target_count):
        target = ctx.targets[i]
        src_idx = ctx.clone_sources[i]
        new_unit = deepcopy(source_units[src_idx])

        xfrm = _find_xfrm(new_unit, ctx.desc.unit_tag)
        if xfrm is None:
            continue

        # Position and size — always applied
        _set_off(xfrm, target["x"], target["y"])
        _set_ext(xfrm, target["cx"], target["cy"])

        # Rotation/flip — always applied (no-ops if values are 0/False)
        _apply_rotation(xfrm, target)

        # Child coordinate space — depends on opaque flag
        if ctx.is_opaque:
            # Opaque: leave chOff/chExt untouched (PowerPoint auto-scales)
            pass
        else:
            # Identity: set chOff=off, chExt=ext, rescale children explicitly
            _set_identity_transform(xfrm, target)
            if ctx.desc.unit_tag == "grpSp":
                old_ch = _read_old_child_space(xfrm, ctx.desc.units[src_idx])
                _rescale_children(new_unit, *old_ch,
                                  target["x"], target["y"],
                                  target["cx"], target["cy"])

        built_units.append(new_unit)

    # Append in correct z-order
    _append_in_z_order(new_parent, built_units, ctx.z_reverse)

    # Update parent bounds
    _update_parent_bounds(new_parent, ctx)

    return new_parent
```

The opaque/identity distinction is now a single `if` inside one loop — not separate code paths.

### Post-Assembly Refinement

Shell taper, cap alignment, adj scaling, and future Phase 11 features (connectors, fills, text) become registered post-assembly constraints:

```python
@constraint(layer=5, category="shell_taper", fields=["cap_transition_ratio"])
def refine_shell_taper(ctx, new_parent):
    """Adjust freeform path vertices for funnel shell shapes."""
    ...

@constraint(layer=5, category="fill_progression", fields=["fill_color_sequence"])
def refine_fill_progression(ctx, new_parent):
    """Apply progressive color darkening across stages."""
    ...

@constraint(layer=5, category="connector_reposition", fields=["connector_endpoints"])
def refine_connectors(ctx, new_parent):
    """Reposition connectors to match new stage positions."""
    ...
```

Layer 5 runs after XML assembly and operates on the built XML tree, not on geometry.

### Migration Path

The refactor touches `layout_descriptor.py` only. All other files are unchanged.

**Step 1**: Add `GenerationContext`, `Constraint`, `CONSTRAINT_REGISTRY`, `resolve_constraints` as new code. No changes to existing functions yet.

**Step 2**: Implement all constraint solvers by extracting logic from:
- `_compute_canonical_targets()` → Layers 1-2 solvers
- `_compute_radial_targets()` → `topology_radial` + `refine_dual_orient`
- `_compute_grid_geometry()` → `topology_grid`
- `_compute_governed_cross_sizes()` → `cross_*` solvers
- `_compute_geometry_unified()` → fallback solvers

**Step 3**: Implement `_flatten_genome()` and new `compute_target_geometry_v2()` that uses `resolve_constraints`.

**Step 4**: Wire `compute_target_geometry()` to call v2 (with v1 as fallback for safety):
```python
def compute_target_geometry(desc, target_count):
    targets_v2 = compute_target_geometry_v2(desc, target_count)
    if targets_v2 is not None:
        return targets_v2
    return _compute_geometry_legacy(desc, target_count)  # old code, renamed
```

**Step 5**: Unify `generate()` assembly paths into single `assemble()`.

**Step 6**: Validate all 4 templates × 3 stage counts (12 PPTX files). Compare output to current generation. When identical, remove legacy code.

### Constraint Solver Reference (Initial Set)

| Layer | Category | Solver | Fields | Current Code Location |
|---|---|---|---|---|
| 1 | placement | `topology_radial` | `outer_radius` | `_compute_radial_targets()` L2232-2350 |
| 1 | placement | `topology_grid` | `grid_rows`, `grid_cols` | `_compute_grid_geometry()` |
| 1 | placement | `topology_linear` | *(default)* | `_compute_canonical_targets()` L2025-2032 |
| 2 | cross_size | `cross_wall_taper` | `funnel_left_wall_angle` | `_compute_governed_cross_sizes()` L2160-2175 |
| 2 | cross_size | `cross_visual_taper` | `funnel_visual_taper_ratios` | `_compute_governed_cross_sizes()` L2180-2183 |
| 2 | cross_size | `cross_uniform` | `chevron_overlap` | `_compute_governed_cross_sizes()` L2187-2190 |
| 2 | cross_size | `cross_ratio` | *(default)* | `_compute_governed_cross_sizes()` L2193-2194 |
| 2 | progress_size | `progress_ratio` | *(always)* | `_compute_canonical_targets()` L1994-1995 |
| 2 | spacing | `spacing_proportional` | `spacing_ratios` | `_compute_canonical_targets()` L2013-2017 |
| 2 | spacing | `spacing_overlap` | *(default)* | `_compute_canonical_targets()` L2019-2023 |
| 2 | clone_source | `clone_opaque` | `opaque_transforms` | `_compute_canonical_targets()` L2053-2078 |
| 2 | clone_source | `clone_role` | *(default)* | `generate()` L3165-3178 |
| 3 | centering | `refine_centering` | `centering_rule` | `_compute_canonical_targets()` L2081-2120 |
| 3 | symmetry | `refine_symmetry` | `symmetry_vertical` | `_compute_canonical_targets()` L2086-2092 |
| 3 | rotation | `refine_rotation` | `rotation_rule` | `_compute_radial_targets()` rotation section |
| 3 | dual_orient | `refine_dual_orient` | `dual_orientation` | `_compute_radial_targets()` orientation section |
| 3 | z_order | `refine_z_order` | `z_order_rule` | `generate()` L2917-2925 |
| 4 | envelope | `enforce_envelope` | `envelope` | `_compute_canonical_targets()` L2035-2049 |
| 5 | shell_taper | `refine_shell_taper` | `cap_transition_ratio` | `_adjust_shell_taper()` |
| 5 | cap_align | `refine_cap_align` | `cap_transition_ratio` | `_adjust_caps_to_next_stage()` |

### Future Constraint Solvers (Phase 11+)

| Layer | Category | Solver | Fields | Purpose |
|---|---|---|---|---|
| 2 | curve_path | `distribute_curve` | `curve_path_lengths` | Stages along curved path |
| 2 | tree_layout | `distribute_tree` | `tree_stages_per_level` | Stages across hierarchy levels |
| 3 | aspect_lock | `refine_aspect` | `aspect_ratio_locked` | Preserve stage aspect ratio |
| 5 | fill | `refine_fill` | `fill_color_sequence` | Progressive color darkening |
| 5 | text | `refine_text` | `text_size_sequence` | Per-stage font size scaling |
| 5 | connector | `refine_connector` | `connector_endpoints` | Reposition stage connectors |
| 5 | shadow | `refine_shadow` | `shadow_progression` | Progressive shadow intensity |
| 5 | adj_params | `refine_adj` | `adj_parameter_sequence` | Per-stage preset shape params |

### Key Design Decisions

1. **Genome flattening**: All fields in one flat dict. No nested lookups during resolution. Learning can store however it wants; generation reads from flat namespace.

2. **Exclusive vs additive layers**: Layers 1-2 are exclusive (one winner per category) because two topology/sizing strategies can't coexist. Layer 3 is additive because refinements are orthogonal (centering and rotation touch different properties). Layer 4 is mandatory.

3. **Priority within exclusive categories**: When multiple constraints match (shouldn't happen with clean genome, but safety net), higher `priority` value wins. Wall angle taper (priority=2) beats visual taper (priority=1) beats ratio fallback (priority=0).

4. **Layer 5 (post-assembly)**: Separate from geometry layers because it operates on XML, not coordinates. Solvers receive `(ctx, new_parent_xml)` instead of just `(ctx)`.

5. **No type name checks**: Zero references to "funnel", "chevron", "radial" etc. in the constraint solvers. Field presence is the only dispatch mechanism.

6. **Backward compatibility**: During migration, v1 code stays as `_compute_geometry_legacy()` fallback. Only removed after all 12 test files match.

### Success Criteria

- [ ] All 4 existing templates (chevron, hollow_funnel, funnel1, circular) generate identical PPTX at 3/5/7 stages compared to current output
- [ ] Adding a new template requires ZERO code changes — just upload + learn
- [ ] All genome fields captured during learning influence generation output
- [ ] One `resolve_constraints()` call replaces all 4 compute paths + 3 assembly paths
- [ ] Each constraint solver is independently unit-testable

---

## Phase 13: Companion Family System — Callout & Decorative Architecture

> **Status**: ARCHITECTURE SPEC — Ready for implementation
> **Goal**: Universal callout/connector/decorator handling at 5M+ template scale
> **Replaces**: Name-based `semantic_pattern` grouping and axis-specific callout positioning

### Problem Statement

The current companion element system has 3 failure modes:

1. **Intake**: Elements with generic PowerPoint names ("Group 49", "Straight Connector 31") get unique `semantic_pattern` values instead of being grouped as structurally identical families → callout duplication in generation (circular template: 9 callouts instead of 4)

2. **Learning**: Position offsets are computed in axis-specific coordinates (progression-axis ratio + cross-axis gap) → breaks for radial and grid topologies. Alternation detection depends on cross-axis side classification → fails when stage numbering direction doesn't match spatial order (chevron)

3. **Generation**: Clone source selection uses width-ratio matching without alternation awareness → breaks alternating L-R patterns (funnel1). Transform logic hardcodes "linear alternates, radial rotates" → can't handle progressive fan-out, legend-style clustering, or arbitrary designer patterns

### Core Insight: Structure > Names, Data > Assumptions

Every companion element shares one invariant: **spatial relationship to a stage.** The system should:
1. **Detect** companion families by structural similarity (not names)
2. **Learn** placement transforms by measuring actual (dx, dy) vectors (not assuming patterns)
3. **Generate** by applying the inferred transform (not hardcoding per-topology rules)

### Architecture: Two Independent Axes

```
AXIS 1: What Repeats        → Structural Family Detection
                               (ElementSignature clustering + count alignment)

AXIS 2: How It's Placed     → Transform Pattern Inference
                               (measured from source data, overridable by user)
```

These are independent concerns. You can swap the transform without re-learning the family. You can detect new families without changing generation code.

### Phase 13a: Structural Family Detection

**File**: `repeat_family_detector.py`

**New function**: `detect_companion_families(all_elements, stage_elements, stage_positions, visual_center=None)`

**Algorithm**:
1. Pool = all top-level elements MINUS identified stage elements
2. Compute `ElementSignature` for each pooled element
3. Cluster by signature equality → groups of structurally identical elements
4. For each cluster, run **Count Alignment Test**:

| Family size | Stage count | Relationship | Treatment |
|---|---|---|---|
| == N | N | `1:1` | Per-stage companion family |
| == 2N | N | `2:1` | Dual companion (two per stage, e.g., icon + label) |
| == N-1 | N | `partial` | Partial companion (not every stage has one) |
| == 1 | any | `singleton` | Fixed element (title, background, decoration) |
| other | N | `no_alignment` | Non-stage group (pass through as-is) |

5. For aligned families, assign each member to nearest stage by spatial proximity
6. Compute `(dx, dy)` from stage center to member center
7. Normalize: `dx_ratio = dx / avg_stage_cx`, `dy_ratio = dy / avg_stage_cy`

**Also handles**:
- **Companion containers**: If a top-level group contains children that all share a signature AND count aligns → unwrap and treat children as a family
- **Elements inside groups**: Check one level deep for "Group 34"-style containers that wrap callout lines/connectors

**ElementSignature extension** (additive — existing fields unchanged):

```python
@dataclass
class ElementSignature:
    # Existing fields (unchanged)
    tag: str              # 'sp', 'grpSp', 'cxnSp', 'pic'
    n_children_grp: int
    n_children_sp: int
    n_children_cxn: int
    n_children_pic: int
    approx_cx: int        # width // 50000
    approx_cy: int        # height // 50000
    prst_geom: str

    # New fields (Phase 13a)
    has_text: bool = False       # contains txBody with content
    has_image: bool = False      # contains blipFill
    child_tag_sequence: tuple = ()  # sorted child tags for deeper structural matching
```

### Phase 13b: Genome Population

**Additive genome fields** — no existing fields changed or removed.

**New section in `canonical_geometry`**:

```python
"companion_families": [
    {
        "family_id": 0,
        "signature_hash": "grpSp_3c_50x20",      # compact fingerprint
        "source_count": 4,                          # members in source template
        "count_relationship": "1:1",                 # relationship to stage count
        "transform_pattern": "alternating",          # inferred from data
        "transform_params": {                        # pattern-specific parameters
            "first_side_a": true,                    # which side stage 1 starts on
            "offset_a": {"dx_ratio": 0.858, "dy_ratio": 0.183},
            "offset_b": {"dx_ratio": -0.821, "dy_ratio": 0.198}
        },
        "members": [
            {
                "element_id": "uuid-...",
                "stage_index": 1,
                "dx": 150000,
                "dy": -80000,
                "dx_ratio": 0.858,
                "dy_ratio": 0.183
            },
            ...
        ]
    }
]
```

**New DB columns on `shape_elements`** (additive, DEFAULT NULL):

```sql
ALTER TABLE shape_elements ADD COLUMN companion_family_id INTEGER DEFAULT NULL;
ALTER TABLE shape_elements ADD COLUMN companion_member_idx INTEGER DEFAULT NULL;
```

**No changes to existing columns**: `element_role`, `is_repeatable`, `semantic_pattern`, `element_category`, `zone_type`, `content_hint` all remain as-is.

### Phase 13c: Transform Pattern Inference & Generation

**Transform patterns** (detected from data, not assumed per topology):

| Pattern | Detection Signal | Generation Behavior |
|---|---|---|
| `constant` | All (dx,dy) vectors ~equal (σ < 10% of mean) | Same offset for every target stage |
| `alternating` | dx signs alternate across stage sequence | Flip offset sign by stage parity |
| `progressive` | dx or dy changes monotonically with stage index | Interpolate offset as f(i/N) |
| `rotational` | Offset vectors rotate proportionally to stage angles | Rotate offset vector by angular difference |
| `mirrored` | Symmetric pairs about visual center axis | Mirror offset about center axis |
| `clustered` | All members cluster far from stages (> 2× avg stage size away) | Place as a group (legend-style), scale count |
| `per_instance` | No clear pattern (σ > 50% of mean) | Store each offset individually, interpolate |

**Detection algorithm**:

```python
def _detect_transform_pattern(members, stage_positions, visual_center=None):
    """Infer placement pattern from observed (dx, dy) vectors."""
    dxs = [m['dx'] for m in members]
    dys = [m['dy'] for m in members]

    # Check alternating: dx signs alternate
    signs = [1 if dx >= 0 else -1 for dx in dxs]
    if len(signs) >= 2 and all(signs[i] != signs[i-1] for i in range(1, len(signs))):
        return "alternating", {compute alternating params}

    # Check constant: low variance
    if _coefficient_of_variation(dxs) < 0.10 and _coefficient_of_variation(dys) < 0.10:
        return "constant", {compute constant params}

    # Check progressive: monotonic trend
    if _is_monotonic(dxs) or _is_monotonic(dys):
        return "progressive", {compute progressive params}

    # Check rotational: consistent angular offset from stage angles
    if visual_center and all('angle_deg' in s for s in stage_positions):
        angular_offsets = [compute angular offset for each member]
        if _coefficient_of_variation(angular_offsets) < 0.15:
            return "rotational", {compute rotational params}

    # Check clustered: all members far from all stages
    avg_stage_dist = mean distance from all members to all stages
    if min_member_to_stage_dist > 2 * avg_stage_size:
        return "clustered", {compute cluster params}

    # Default: per_instance
    return "per_instance", {store all individual offsets}
```

**Generation function** (new in `template_generator.py`):

```python
def _generate_companion_families(companion_families, source_stage_positions,
                                  target_stage_positions, target_count,
                                  elements_by_id, visual_center=None):
    """Generate companion elements using family-based transform inference."""
    output = []
    for family in companion_families:
        if family['count_relationship'] not in ('1:1', '2:1', 'partial'):
            continue

        pattern = family['transform_pattern']
        params = family['transform_params']

        for target_idx in range(target_count):
            # Pick source member by proportional index mapping
            src_member_idx = round(target_idx * (family['source_count'] - 1) / max(1, target_count - 1))
            member = family['members'][src_member_idx]
            element = elements_by_id[member['element_id']]

            # Compute target position using inferred transform
            target_stage = target_stage_positions[target_idx]
            dx, dy = _apply_transform(pattern, params, member, target_idx, target_count,
                                       source_stage_positions, target_stage_positions,
                                       visual_center)

            new_x = round(target_stage['center_x'] + dx - element.width / 2)
            new_y = round(target_stage['center_y'] + dy - element.height / 2)

            # Clone and position
            el_xml = etree.fromstring(element.xml_blob)
            _update_group_position(el_xml, new_x, new_y)
            _update_shape_name_stage(el_xml, target_idx + 1)
            output.append(el_xml)
    return output
```

### Phase 13d: Radial Shape Fix (Independent)

**File**: `layout_descriptor.py`

**Problem**: `_radial_vertex_remap()` transforms custGeom vertices to new angular positions, changing the freeform shape's bounding box. Non-custGeom children (text boxes, icons, pictures) inside the stage group are NOT repositioned → they stay at original coordinates while the shape moves.

**Fix**: After vertex remap + `_recompute_group_bounds()`, translate non-custGeom children to maintain their position relative to the custGeom shape's center:

```python
# After _radial_vertex_remap completes and _recompute_group_bounds runs:
# For each stage group:
#   1. Find the custGeom shape's OLD center and NEW center
#   2. For each non-custGeom child (text, icon, pic):
#      child.x += (new_center_x - old_center_x)
#      child.y += (new_center_y - old_center_y)
```

**What this doesn't change**: Vertex remap math, group bounds computation, any other generation code.

### Contradiction Analysis

| Existing Field | New Field | Contradiction? | Resolution |
|---|---|---|---|
| `semantic_pattern` | `companion_family_id` | **YES**: pattern groups by name, family groups by structure | Family-based grouping takes priority in generation. `semantic_pattern` kept for UI display. Fallback: if no families detected, use semantic_pattern (backward compat). |
| `is_repeatable` | `count_relationship` | **PARTIAL**: name-based detection may disagree with structural clustering | Add check: if element is in a `1:1` or `2:1` family, treat as repeatable regardless of `is_repeatable` flag. Never overwrite `is_repeatable`. |
| `element_role` | Family membership | **PARTIAL**: a `fixed` element by name might be in a companion family | Don't change `element_role`. Generation checks `companion_family_id` first, falls back to `element_role`. |
| `cross_center_offsets` | Family `dx/dy` offsets | **NONE**: cross_center_offsets stores STAGE offsets (opaque transforms), not companion offsets | Different data for different purposes. Both coexist. |
| Existing `_learn_callout_patterns()` | `_generate_companion_families()` | **REPLACED in new path**: old function still exists as fallback | Old code untouched. `generate_from_db()` checks if `companion_families` exists in genome → new path. If absent → old path. |

### Downstream Impact

| System | Impact | Action Required |
|---|---|---|
| `template_learner.py` | Must call `detect_companion_families()` and store results | Add call after stage learning, before DB save |
| `template_generator.py` | New generation path alongside existing | Add `_generate_companion_families()`, conditional on genome data |
| `db_schema_v2.py` | 2 new nullable columns | `ALTER TABLE` migration (backward compatible) |
| `intake_ui.py` | Can show family grouping in UI | Optional enhancement — works without changes |
| `auto_annotator.py` | Can use family info for naming | Optional enhancement — works without changes |
| `repeat_family_detector.py` | New function + signature extension | Additive changes only |
| `layout_descriptor.py` | Phase 13d radial fix only | Independent of companion system |
| `radial_engine.py` | No changes | Not affected |
| Existing learned templates | `companion_families` absent → old path | Zero regression |
| Re-learned templates | `companion_families` populated → new path | Better callout quality |

### Data Flow

```
UPLOAD PPTX
  │
  ├─→ find_repeating_structure() → stage_elements, stage_positions     [UNCHANGED]
  │
  ├─→ detect_companion_families(                                        [NEW - Phase 13a]
  │       all_elements, stage_elements,
  │       stage_positions, visual_center)
  │     │
  │     ├─→ ElementSignature clustering
  │     ├─→ Count alignment test
  │     ├─→ Stage proximity assignment
  │     ├─→ (dx, dy) computation
  │     └─→ Transform pattern inference
  │
  ├─→ Store in canonical_geometry["companion_families"]                  [NEW - Phase 13b]
  │    + companion_family_id on shape_elements
  │
  └─→ GENERATION
      │
      ├─→ companion_families in genome? ──YES──→ _generate_companion_families()  [NEW - Phase 13c]
      │                                           │
      │                                           ├─→ For each family:
      │                                           │     For each target stage:
      │                                           │       Pick source member (proportional)
      │                                           │       Apply inferred transform
      │                                           │       Clone + position XML
      │                                           │
      │                                           └─→ Output: positioned XML elements
      │
      └─→ companion_families absent? ──YES──→ _reposition_callout_elements()     [EXISTING - fallback]
```

### Success Criteria (Phase 13 — partially met)

- [x] Circular template: exactly 1 callout group per target stage (not 9 duplicates)
- [ ] Chevron template: callouts above/below stages (not overlapping on shapes) → **Phase 14a**
- [ ] Funnel1 template: alternating L-R pattern preserved at any stage count → **Phase 14b**
- [x] Hollow funnel: no regression (already works — alternating detected correctly)
- [x] New template with "Group N" named callouts: detected and generated correctly without code changes
- [x] Radial templates: shapes not distorted after vertex remap (Phase 13d)
- [x] All 12 PPTX test files generate successfully
- [x] Backward compatibility: templates learned before Phase 13 still generate correctly via fallback path

---

## Phase 14: Universal Companion Placement — Type-Agnostic Rule Inference

> **Status**: ARCHITECTURE SPEC — Ready for implementation
> **Goal**: Companion placement that works for ANY infographic topology without type-name checks
> **Extends**: Phase 13 companion family system (detection correct, placement rules incomplete)
> **Principle**: All decisions based on geometric properties (axis, offset sign, slide bounds) — NEVER on template type names

### Problem Statement

Phase 13 successfully detects companion families (structural clustering) and assigns members to stages. However, **three placement failures** remain:

| Template | Axis | Problem | Root Cause |
|---|---|---|---|
| **Chevron** | horizontal | `per_instance` instead of alternating above/below | Detector only checks dx signs for alternating; for horizontal templates, the meaningful alternation is on dy (cross-axis) |
| **Funnel1** | vertical | Callouts inside opaque groups, no alternation | Companion system only sees top-level siblings. Opaque cloning preserves internal layout but monotonic clone source selection kills alternation |
| **Circular** | radial | Callouts placed over title/footer when N changes | `per_instance` offsets are raw coordinates from 4-stage source; can't extrapolate to 5/7 stages. No slide boundary awareness |

**Key insight from brainstorming**: The system learns **positions** but not **placement rules**. `alternating` works (hollow_funnel) because it IS a rule. `per_instance` fails because it's raw data that can't generalize.

### Design Principle: "Pattern Blindness by Axis"

The current alternating detector checks dx signs. This works for vertical templates (left/right alternation = dx alternation) but fails for horizontal templates (above/below alternation = dy alternation).

**Fix**: The detector must know the template's **axis** and check the **cross-axis** for alternating patterns:

| Template Axis | Cross-Axis | Alternation Check |
|---|---|---|
| vertical | horizontal (dx) | dx signs alternate ← current behavior, works |
| horizontal | vertical (dy) | dy signs alternate ← **missing, causes chevron failure** |
| radial | angular | angular offset alternates between CW/CCW ← use rotational pattern |

This is type-agnostic: it uses the axis (a geometric field already in the genome), not a template type name.

### Phase 14a: Cross-Axis Aware Pattern Detection

**File**: `repeat_family_detector.py` → `_detect_transform_pattern()`

**Change**: Accept `axis` parameter. Check the **cross-axis** for alternating, not always dx.

**Algorithm**:

```python
def _detect_transform_pattern(members, stage_positions, visual_center=None, axis='vertical'):
    """Infer placement pattern from observed (dx, dy) vectors.

    Key change: alternating check uses the CROSS-AXIS based on template axis.
    - vertical template → cross-axis is x → check dx signs
    - horizontal template → cross-axis is y → check dy signs
    - radial template → check angular offsets
    """
    sorted_members = sorted(members, key=lambda m: m.stage_index)

    # Determine which axis is the cross-axis
    if axis == 'horizontal':
        cross_vals = [m.dy for m in sorted_members]
        cross_ratios = [m.dy_ratio for m in sorted_members]
        prog_vals = [m.dx for m in sorted_members]
    else:  # vertical or default
        cross_vals = [m.dx for m in sorted_members]
        cross_ratios = [m.dx_ratio for m in sorted_members]
        prog_vals = [m.dy for m in sorted_members]

    # Check ALTERNATING on cross-axis
    if len(cross_vals) >= 3:
        signs = [0 if abs(v) < 1000 else (1 if v > 0 else -1) for v in cross_vals]
        non_zero = [s for s in signs if s != 0]
        if len(non_zero) >= 3 and all(non_zero[i] != non_zero[i+1]
                                       for i in range(len(non_zero) - 1)):
            # Split into side_a (first non-zero sign) and side_b
            first_positive = non_zero[0] > 0
            side_a = [m for m in sorted_members
                      if _cross_val(m, axis) > 0 == first_positive and abs(_cross_val(m, axis)) >= 1000]
            side_b = [m for m in sorted_members
                      if _cross_val(m, axis) > 0 != first_positive and abs(_cross_val(m, axis)) >= 1000]
            offset_a = _avg_offsets(side_a)
            offset_b = _avg_offsets(side_b)
            return "alternating", {
                "first_side_a": True,
                "offset_a": offset_a,
                "offset_b": offset_b,
                "alternation_axis": "cross",  # NEW: documents which axis alternates
            }

    # ... rest of pattern checks unchanged
```

**Also needs**: Pass `axis` from `detect_companion_families()` which needs to receive it from `_detect_and_store_companion_families()` in `template_learner.py` where `desc.axis` is available.

**Impact on chevron**: dy values `[-1.086, -1.086, -1.086, -1.086, +1.067, +1.067, +1.067, +1.067]` sorted by stage index become `[-1.086, +1.067, -1.086, +1.067, -1.086, +1.067, -1.086, +1.067]` → alternating signs detected → `alternating` pattern with above/below offsets.

### Phase 14b: Opaque Internal Companion Detection

**Files**: `template_learner.py`, `layout_descriptor.py`

**Problem**: Funnel1's callouts are children of the stage groups. The companion family system only processes top-level siblings, so these callouts are invisible. When opaque cloning happens, the monotonic clone source selection ([0,0,1,2,3] for 5 stages) prevents alternation.

**Approach**: Detect internal companion sub-groups during learning, store their cross-stage pattern, and apply it as a post-processing step after opaque assembly.

#### Learning (template_learner.py)

**New function**: `_detect_opaque_internal_companions(stage_groups, desc)`

**Algorithm**:
1. For each stage group, enumerate direct child sub-groups
2. Compare child structures across stages using ElementSignature
3. A child is an "internal companion" if:
   - A structurally similar child appears in ALL (or nearly all) stages
   - Its position within the stage group varies across stages (not the main structural core)
4. For identified internal companions:
   - Compute their position as ratio within the parent group's `chExt` coordinate space
   - Detect cross-stage placement pattern (alternating, constant, etc.)
   - Store as `opaque_internal_companions` in canonical_geometry

```python
"opaque_internal_companions": [
    {
        "family_id": 0,
        "child_index_in_stage": 1,          # 2nd child of each stage group
        "signature_hash": "grpSp_3c_130x106",
        "placement_pattern": "alternating",
        "placement_params": {
            "alternation_axis": "cross",     # x for vertical, y for horizontal
            "offset_a_x_ratio": 0.85,        # position within chExt when on side A
            "offset_b_x_ratio": -0.15,       # position within chExt when on side B
            "y_ratio": 0.60,                 # y position (constant across stages)
        },
        "source_positions": [               # raw data for fallback
            {"stage_index": 1, "x_ratio": 0.85, "y_ratio": 0.60},
            {"stage_index": 2, "x_ratio": -0.15, "y_ratio": 0.55},
            {"stage_index": 3, "x_ratio": 0.85, "y_ratio": 0.62},
            {"stage_index": 4, "x_ratio": -0.15, "y_ratio": 0.58},
        ]
    }
]
```

#### Generation (layout_descriptor.py → opaque assembly path)

**Post-processing step** after opaque unit cloning (line ~4058 in `generate()`):

```python
# After opaque assembly, reposition internal companions
if desc.canonical_geometry.get('opaque_internal_companions'):
    for target_idx, built_unit in enumerate(built_units):
        for comp in desc.canonical_geometry['opaque_internal_companions']:
            _reposition_internal_companion(
                built_unit, comp, target_idx,
                target_count=len(targets))
```

**`_reposition_internal_companion`**: Finds the companion child by signature matching, computes the correct position for this target_idx based on the placement pattern, and updates the child's `off` within the parent's `chExt` coordinate space.

**Coordinate system note**: Opaque groups use `chOff/chExt` for their internal coordinate space. Internal companions must be positioned in this space, NOT in slide coordinates. The function reads `chOff.x, chOff.y, chExt.cx, chExt.cy` from the parent group's `grpSpPr/xfrm` and computes child position as:
```
child.x = chOff.x + x_ratio * chExt.cx
child.y = chOff.y + y_ratio * chExt.cy
```

### Phase 14c: per_instance → Rule Inference

**File**: `repeat_family_detector.py` → `_detect_transform_pattern()`

**Problem**: When the alternating check fails (because it's checking the wrong axis, or because values have noise), the cascade falls through to `per_instance`. This is a "bucket of last resort" that can't generalize.

**Fix**: Before returning `per_instance`, attempt higher-level rule inference:

```python
    # Before per_instance fallback, try cross-axis sign grouping
    # (catches cases where alternation has noise or gaps)
    cross_vals = [_cross_val(m, axis) for m in sorted_members]
    positive = [m for m in sorted_members if _cross_val(m, axis) > 0]
    negative = [m for m in sorted_members if _cross_val(m, axis) < 0]

    if positive and negative and abs(len(positive) - len(negative)) <= 1:
        # Near-equal split by cross-axis sign → likely alternating with noise
        # Check if stage indices separate cleanly
        pos_stages = set(m.stage_index for m in positive)
        neg_stages = set(m.stage_index for m in negative)
        if not pos_stages & neg_stages:  # no stage appears in both groups
            offset_a = _avg_offsets(positive)
            offset_b = _avg_offsets(negative)
            # Determine parity: are positive stages odd or even?
            pos_parities = [s % 2 for s in pos_stages]
            first_side_a = (pos_parities[0] == 1) if pos_parities else True
            return "alternating", {
                "first_side_a": first_side_a,
                "offset_a": offset_a,
                "offset_b": offset_b,
                "alternation_axis": "cross",
                "detection_method": "sign_grouping",  # audit trail
            }

    # For radial templates: check if offsets point outward from center
    if visual_center:
        vc_x = visual_center.get('x', 0)
        vc_y = visual_center.get('y', 0)
        outward_count = 0
        for m in sorted_members:
            si = m.stage_index - 1
            if si < len(stage_positions):
                sp = stage_positions[si]
                stage_to_center_x = sp.get('center_x', 0) - vc_x
                stage_to_center_y = sp.get('center_y', 0) - vc_y
                # Does the offset vector roughly align with stage-to-center?
                dot = m.dx * stage_to_center_x + m.dy * stage_to_center_y
                if dot > 0:
                    outward_count += 1
        if outward_count >= len(sorted_members) * 0.8:
            avg_radial_ratio = sum(
                math.hypot(m.dx_ratio, m.dy_ratio) for m in sorted_members
            ) / len(sorted_members)
            return "radial_outward", {
                "radial_distance_ratio": avg_radial_ratio,
                "detection_method": "dot_product",
            }

    # True per_instance: store individual offsets for interpolation
    return "per_instance", {
        "offsets": [{"stage_index": m.stage_index,
                     "dx_ratio": m.dx_ratio,
                     "dy_ratio": m.dy_ratio} for m in sorted_members]
    }
```

**New pattern: `radial_outward`**: Offset vector points away from visual center. Generation computes the outward direction for each target stage's angle and places the companion at `radial_distance_ratio` times the average stage size.

**Generation for `radial_outward`** (in `template_generator.py`):

```python
elif pattern == 'radial_outward':
    # Compute outward direction from center for this target stage
    vc_x = visual_center.get('x', 0)
    vc_y = visual_center.get('y', 0)
    dir_x = target_stage['center_x'] - vc_x
    dir_y = target_stage['center_y'] - vc_y
    dist = math.hypot(dir_x, dir_y) or 1
    unit_x = dir_x / dist
    unit_y = dir_y / dist
    radial_r = params.get('radial_distance_ratio', 1.0)
    dx = unit_x * radial_r * avg_tgt_cx
    dy = unit_y * radial_r * avg_tgt_cy
```

**Improved per_instance generation**: When `per_instance` with stored offsets, use **proportional index mapping** to interpolate:

```python
elif pattern == 'per_instance':
    offsets = params.get('offsets', [])
    if offsets:
        # Map target_idx to source offset by proportional position
        t = target_idx / max(1, target_count - 1)
        src_t = t * (len(offsets) - 1)
        lo = int(src_t)
        hi = min(lo + 1, len(offsets) - 1)
        frac = src_t - lo
        dx = ((1 - frac) * offsets[lo]['dx_ratio'] + frac * offsets[hi]['dx_ratio']) * avg_tgt_cx
        dy = ((1 - frac) * offsets[lo]['dy_ratio'] + frac * offsets[hi]['dy_ratio']) * avg_tgt_cy
    else:
        dx = dx_ratio * avg_tgt_cx
        dy = dy_ratio * avg_tgt_cy
```

### Phase 14d: Slide Boundary Awareness

**File**: `template_generator.py` → `_generate_companion_families()`

**Problem**: Circular callouts placed over title text and footer when stage count changes.

**Fix**: After computing companion position, check against protected regions and shift if needed.

```python
# Protected regions (EMU coordinates on 12192000 x 6858000 slide)
TITLE_REGION_BOTTOM = 1200000   # ~1.3 inches from top
FOOTER_REGION_TOP = 6200000     # ~0.7 inches from bottom
LEFT_MARGIN = 300000            # ~0.33 inches
RIGHT_MARGIN = 11892000         # slide width - 0.33 inches

def _clamp_to_safe_region(x, y, width, height):
    """Shift companion position to avoid title/footer overlap."""
    # Don't let top edge go above title region
    if y < TITLE_REGION_BOTTOM:
        y = TITLE_REGION_BOTTOM
    # Don't let bottom edge go below footer region
    if y + height > FOOTER_REGION_TOP:
        y = FOOTER_REGION_TOP - height
    # Keep within horizontal margins
    if x < LEFT_MARGIN:
        x = LEFT_MARGIN
    if x + width > RIGHT_MARGIN:
        x = RIGHT_MARGIN - width
    return x, y
```

**Smart region detection** (preferred over hardcoded values): During learning, identify title/footer elements by their `element_role` or `content_role` → compute their bounding boxes → store as `protected_regions` in the genome. Generation reads these regions instead of using hardcoded margins.

```python
"protected_regions": [
    {"role": "title", "y_max": 1100000},      # bottom edge of title
    {"role": "subtitle", "y_max": 1200000},    # bottom edge of subtitle
    {"role": "footer", "y_min": 6400000},      # top edge of footer
]
```

### Genome Additions (Category 94 extensions)

| Field | Type | Class | Description | Storage | Phase |
|---|---|---|---|---|---|
| `cf_alternation_axis` | str | A | Which axis alternates: "cross" (dx for vertical, dy for horizontal) | companion_families[].transform_params | 14a |
| `cf_detection_method` | str | A | How pattern was detected: "sign_alternation", "sign_grouping", "dot_product" | companion_families[].transform_params | 14c |
| `opaque_internal_companions` | List[Dict] | A | Internal companion sub-groups within opaque stage groups | canonical_geometry | 14b |
| `oic_child_index` | int | A | Index of companion child within stage group | opaque_internal_companions[] | 14b |
| `oic_signature_hash` | str | A | Structural fingerprint of internal companion | opaque_internal_companions[] | 14b |
| `oic_placement_pattern` | str | A | Pattern: alternating, constant, progressive | opaque_internal_companions[] | 14b |
| `oic_placement_params` | Dict | A | Pattern-specific offsets in chExt coordinate space | opaque_internal_companions[] | 14b |
| `oic_source_positions` | List[Dict] | A | Raw per-stage positions as ratios for fallback | opaque_internal_companions[] | 14b |
| `tp_radial_outward_distance` | float | A | Radial-outward pattern: distance ratio from center to companion | companion_families[].transform_params | 14c |
| `protected_regions` | List[Dict] | A | Title/footer/margin bounding boxes to avoid | canonical_geometry | 14d |

### Contradiction Analysis

| Existing Field | New Field | Contradiction? | Resolution |
|---|---|---|---|
| `cf_transform_pattern` values | new "radial_outward" pattern | **NO**: additive — new pattern type, generation handles via elif | Add `radial_outward` handler in `_generate_companion_families` |
| `_detect_transform_pattern` API | new `axis` parameter | **PARTIAL**: callers must pass axis | Default axis='vertical' preserves backward compat. Update callers. |
| `opaque_transforms` | `opaque_internal_companions` | **NONE**: opaque_transforms stores stage-level ext:chExt ratios, internal_companions stores child placement patterns | Different data for different purposes. Both coexist. |
| Monotonic clone source in `_clone_opaque` | Internal companion repositioning | **NONE**: monotonic selection preserved for taper. Post-processing fixes callout position independently | Clone selection stays unchanged. Only child positions adjusted. |
| Slide boundary clamp (existing line ~758-760) | `protected_regions` | **EXTENDS**: existing clamp uses slide edges (0, 12192000, 6858000). New clamp uses tighter content-aware regions | Replace hard clamp with protected_region check. Fall back to edge clamp if no regions defined. |

### Downstream Impact

| System | Impact | Action Required |
|---|---|---|
| `repeat_family_detector.py` | Add `axis` param to `_detect_transform_pattern`, cross-axis alternating check, `radial_outward` pattern, improved per_instance | Core changes — Phase 14a + 14c |
| `template_learner.py` | Pass `desc.axis` through to companion detection, add `_detect_opaque_internal_companions` | Phase 14a + 14b |
| `template_generator.py` | Add `radial_outward` handler, improve per_instance interpolation, protected region clamping | Phase 14c + 14d |
| `layout_descriptor.py` | Post-process opaque units for internal companion repositioning | Phase 14b |
| `generate_genome_excel.py` | Add new genome fields (10 fields) | After implementation |
| `db_schema_v2.py` | No schema changes — all new data stored in canonical_geometry JSON | None |
| Existing learned templates | No regression — axis defaults to 'vertical', detection cascade unchanged for existing patterns | None |

### Implementation Order

```
Phase 14a (Cross-axis detection)     → Fixes chevron immediately
    │                                   Requires: pass axis through call chain
    │                                   Risk: LOW (additive check, default preserves behavior)
    │
Phase 14c (per_instance → rules)     → Fixes circular radial-outward
    │                                   Requires: 14a for cross-axis awareness
    │                                   Risk: LOW (new elif branches, fallback unchanged)
    │
Phase 14d (Slide boundary awareness) → Prevents title/footer overlap
    │                                   Requires: 14c for better circular placement
    │                                   Risk: LOW (post-position clamp, no structural changes)
    │
Phase 14b (Opaque internal companions) → Fixes funnel1
                                        Requires: independent of 14a/c/d
                                        Risk: MEDIUM (touches opaque assembly path)
```

**Recommended**: Implement 14a first (biggest impact, lowest risk), then 14c+14d together, then 14b last.

### Success Criteria

- [ ] Chevron: callouts alternate above/below stages at any N (3, 5, 7, 10)
- [ ] Funnel1: callouts alternate left/right at any N (3, 5, 7)
- [ ] Circular: callouts positioned near their stages, not over title/footer
- [ ] Hollow funnel: no regression (still alternating correctly)
- [ ] Unknown template with horizontal axis + above/below callouts: auto-detected as alternating
- [ ] Unknown template with radial layout + outward callouts: auto-detected as radial_outward
- [ ] All generated PPTX files pass visual inspection in PowerPoint
- [ ] No type-name checks (`if funnel`, `if chevron`, etc.) in any new code
