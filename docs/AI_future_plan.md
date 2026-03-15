# AI-Driven Presentation Generation Plan

> **Hybrid Architecture: Python Learns, PptxGenJS Generates, AI Orchestrates**
>
> Last updated: 2026-03-13 — Added descriptor-first classification + PowerPoint background rendering status

---

## Executive Summary

The current system learns infographic templates by deepcopying XML blobs and transforming positions/sizes. This works for simple scaling but cannot create shapes from scratch, handle curves programmatically, or give AI full control over geometry.

This plan introduces a **compositional hybrid architecture** built on three independent layers:

1. **Layout Engines** (WHERE) — 9 code-based engines that handle all direction/spacing variants
2. **Shape Kits** (WHAT) — Multi-element grouped compositions extracted from real templates, preserving full bezier fidelity
3. **Treatment + Style System** (HOW) — 7 visual treatment types (flat, outline, gradient, glass, neon, 3D, duotone) combined with color palettes, typography, and theme integration

The AI **composes** from these layers rather than memorizing templates. A single layout engine handles horizontal, vertical, diagonal, and zigzag variants through parameters. A single shape kit works with any engine. A single treatment applies to any kit. This makes the system combinatorially powerful — 9 engines × 15-30 kits × 7 treatments × unlimited palettes = thousands of unique slides from a manageable number of learned components.

**The pipeline:**
- **Python** (python-pptx) reads annotated PPTX templates → extracts shape kits + calibrates proportions
- **JSON recipes** capture the semantic structure (layout engine + shape kit + treatment + content)
- **AI** (LLM) composes recipes from a catalog, guided by a design language reference
- **PptxGenJS** (Node.js) renders recipes into production PPTX files

**Templates needed for intake learning: 13-16 annotated PPTX files** (see [Template Intake List](#template-intake-list) for the exact list).

---

## Current State

### What Works
- `template_learner.py` — reads annotated PPTX, stores XML blobs + metadata in SQLite
- `layout_descriptor.py` — learns geometric progression rules, scales stages up/down
- `template_generator.py` — reconstructs PPTX from DB using deepcopy + transform
- `slide_analyzer.py` — classifies elements, detects layout type/direction, generates diagnostic SVG
- `name_parser.py` — parses annotation naming convention (`Stage N ElementType SubType`)
- **Descriptor-first classification** (2026-03-13) — `layout_descriptor.learn()` runs before `classify_elements()`, providing authoritative stage count, axis, taper, and layout type. Eliminates brittle heuristic guessing. All 4 dependent files updated (`slide_analyzer.py`, `auto_annotator.py`, `template_learner.py`, `intake_ui.py`).
- **PowerPoint background rendering** (2026-03-13, in progress) — Intake UI renders actual slide via PowerPoint COM as PNG background, with transparent interactive SVG overlays. Shape positions extracted from COM for pixel-perfect alignment.
- **Opaque mode piecewise interpolation** (2026-03-13) — For non-identity transform groups, geometry is interpolated in XML/depth order using piecewise linear interpolation across the source envelope. Replaces broken extrapolation approach. Z-order preserved via sequential append in depth order.
- **Pipeline refactor in progress** (2026-03-13) — 4-phase refactor to fix element duplication, add role-based dispatch, axis-neutral geometry, and complex slide support. See `docs/learning_pipeline_plan.md` for details.

### What Doesn't Work
- Cannot create shapes from scratch (all geometry comes from deepcopied XML)
- Cannot modify curves, arcs, or bezier paths programmatically
- Circular templates cannot be rescaled (freeform geometry is opaque)
- AI has no control point — no structured format to read/write
- No way to generate a template the system hasn't seen before
- No understanding of visual treatments (glass, glow, shadow, outline styles)
- **Element duplication** — Three independent systems (internal_companions, detect_families, reposition_callout_elements) handle the same elements, causing duplicate icons. Being fixed in pipeline refactor Phase 1.
- **No element role registry** — Classification relies on heuristic combos of `is_repeatable` + `parent_id` + `element_category`. Being fixed in Phase 2.
- **Axis-specific conditionals** — Hardcoded `if axis == "vertical"` blocks prevent scaling to diagonal or complex layouts. Being fixed in Phase 3.

### Templates Currently Learned
| Template | Type | Stages | Layout | Status |
|----------|------|--------|--------|--------|
| uploadfunnel.pptx | Funnel (vertical, tapered) | 4 | linear_v | Fully annotated, learns + generates |
| uploadfunnel1.pptx | Funnel (opaque, non-identity transforms) | 4 | linear_v | Learns + generates (opaque mode) |
| upload_circular.pptx | Comparison (2×2 grid) | 4 | grid | Learns, generation limited (freeform preservation) |
| uploadchevron.pptx | Timeline (horizontal) | 8 | linear_h | Partially annotated, learns + generates |
| uploadfunnel2.pptx | Funnel (3D horizontal, opaque) | 4 | linear_h | Learns + generates (opaque mode, piecewise interpolation) |
| upload_circular1.pptx | Circular (3-stage) | 3 | circular | Learns, preserved (no rescaling) |
| upload_circular2.pptx | Circular (2-stage asymmetric) | 2 | circular | Learns, companion scaling |
| process_circular.pptx | Process (8-step circular) | 8 | circular | Learns, 86 elements classified |

---

## Architecture Overview

```
                LEARN SIDE (Python)                         GENERATE SIDE (Node.js)
                ==================                          =====================

  Annotated PPTX ──→ template_learner.py                     recipe.json
        │               │                                       │
        │          python-pptx reads                       PptxGenJS renders
        │               │                                       │
        │          recipe_extractor.py ─────────→          shape_builder.js
        │          (extract kits + rules)        │              │
        │               │                        │         layout engines
        │          kit_extractor.py              │         (9 code engines)
        │          (shape kit → kit.json)        │              │
        │               │                        │         treatment renderer
        │               ▼                        │         (7 treatment types)
        ▼                                        │              │
  ┌─────────────────────────┐                    │              ▼
  │     SQLite DB            │                    │         output.pptx
  │  - template metadata     │                    │
  │  - shape kits (JSON)     │                    │
  │  - scaling rules         │                    │
  │  - treatment examples    │                    │
  └─────────┬───────────────┘                    │
            │                                    │
            ▼                                    │
  ┌─────────────────────────┐                    │
  │     AI (LLM)             │                    │
  │  Reads:                  │────────────────────┘
  │  - kit catalog           │
  │  - layout engine docs    │
  │  - treatment reference   │
  │  - design language guide │
  │                          │
  │  Outputs:                │
  │  - composed recipe JSON  │
  └──────────────────────────┘
```

---

## The Three Composition Layers

An infographic is composed from 3 independent layers. The AI picks one option from each layer and combines them. This is the core insight that makes the system scalable.

### Layer 1: Layout Engines (WHERE)

9 code-based JavaScript functions. Each takes `(stage_count, slide_bounds, params)` and returns `{positions, sizes, rotations}`. **Direction is a parameter, not a separate engine.**

| Engine | Direction Variants | Parameters |
|--------|-------------------|------------|
| `linear` | horizontal, vertical, diagonal(angle) | spacing, alignment, taper_ratio |
| `radial` | CW, CCW, from any start angle | radius, start_angle, direction |
| `grid` | L2R+T2B, T2B+L2R, snake | columns, rows, row_gap, col_gap |
| `zigzag` | horizontal, vertical | amplitude, period, direction |
| `hub_spoke` | CW, CCW | hub_size, spoke_length, ring_count |
| `tree` | top-down, left-right, radial | branch_angle, level_gap, balance |
| `spiral` | CW inward, CW outward, CCW | growth_rate, turns, start_radius |
| `stacked` | vertical, horizontal | overlap_ratio, taper |
| `freeform_path` | any SVG path as spine | path, distribution (even/weighted) |

**Direction is solved here.** A vertical timeline and horizontal timeline use the same `linear` engine with `axis: 'v'` vs `axis: 'h'`. A diagonal timeline uses `axis: 'diagonal', angle: 30`. This is code, not templates.

### Layer 2: Shape Kits (WHAT)

A "shape" in a professional infographic is NOT a single preset — it's a **group of 2-5 elements** with bezier curves, layering, and relative positioning. Shape kits capture these compositions parametrically.

| Template | What it looks like | What it actually is |
|----------|-------------------|-------------------|
| Funnel stage | Smooth curved trapezoid | **3 freeforms** in a group: 84 cubic bezier ops for body, same shape as shadow, 10-op elliptical lid |
| Chevron event | Chevron with depth effect | **5 elements** nested 3 levels: separator polygon + background polygon + accent polygon + preset chevron with gradient + text box |
| Circular step | Pie slice with icon | **4 elements** in group: 24-op mixed bezier/line arc + embedded image + 2 text boxes |

**Shape kits come from two sources:**
1. **Extracted from annotated templates** — for complex, designer-quality shapes (funnels, organic curves, 3D effects). These CANNOT be generated by code or AI.
2. **Generated by code** — for simple geometric shapes (hexagons, arrows, diamonds, basic arcs). Pure math, no templates needed.

A shape kit defines:
- **Sub-shapes**: list of shapes in the group, each with its own geometry (path_ops)
- **Relative positioning**: how sub-shapes relate to each other within the group
- **Fill relationships**: "shadow = body color darkened 30%", "accent = scheme:accent1"
- **Parametric paths**: path ops in normalized coordinates (0-10000) that scale with bounds
- **Text zones**: where text goes within the group
- **Z-order**: rendering order of sub-shapes

### Layer 3: Treatment + Style System (HOW)

This is the visual language layer — it controls how shapes LOOK independent of what they ARE or where they're placed.

#### 7 Treatment Types

Every infographic shape has a visual treatment. The treatment is a parametric JSON object that the renderer applies on top of the shape kit geometry.

| Treatment | Key Properties | When to Use | Example |
|-----------|---------------|-------------|---------|
| **Flat** | `{ fill: "solid", stroke: "none" }` | Clean modern designs, icon-heavy slides, data-heavy layouts | Flat colored rectangles with no borders |
| **Outline / Line** | `{ fill: "none", stroke: { weight, color, dash } }` | Minimalist slides, technical diagrams, when you want breathing room | Hollow shapes with visible borders |
| **Gradient** | `{ fill: { type: "linear"\|"radial", stops: [...] } }` | Corporate polish, depth without 3D, progressive flows | Top-light gradient on each funnel stage |
| **Glass / Glossy** | `{ fill: "gradient", overlay: "highlight_band", opacity: 0.3 }` | Premium decks, product launches, hero slides | Translucent shapes with specular highlight strip |
| **Neon / Glow** | `{ fill: "solid_dark", stroke: { color: "bright", glow: { radius, color } } }` | Dark-theme presentations, tech/innovation, event slides | Bright outlines on dark backgrounds with soft glow |
| **3D / Depth** | `{ shadow_layer: { offset, color_darken }, highlight_layer: { offset, color_lighten } }` | Executive presentations, process diagrams, when you want weight | Layered sub-shapes creating shadow/highlight illusion |
| **Duotone** | `{ primary: "dark_color", secondary: "light_color", contrast_ratio: N }` | Bold statements, comparison slides, high-impact layouts | Two-color scheme applied to alternating elements |

#### Treatment JSON Schema

```json
{
  "treatment": {
    "type": "glass",
    "params": {
      "base_fill": { "type": "linear_gradient", "angle": 90, "stops": [
        { "pos": 0, "color": "{{stage_color}}", "opacity": 0.9 },
        { "pos": 100, "color": "{{stage_color_dark}}", "opacity": 0.95 }
      ]},
      "highlight_band": {
        "type": "linear_gradient", "angle": 90,
        "stops": [
          { "pos": 0, "color": "#FFFFFF", "opacity": 0.4 },
          { "pos": 50, "color": "#FFFFFF", "opacity": 0.1 },
          { "pos": 100, "color": "#FFFFFF", "opacity": 0.0 }
        ],
        "height_ratio": 0.45
      },
      "border": { "color": "#FFFFFF", "opacity": 0.2, "weight": 0.5 }
    }
  }
}
```

#### Style System Components

| Component | Source | What It Controls |
|-----------|--------|-----------------|
| Color palettes | Code (color theory algorithms) | Sequential, diverging, categorical, monochrome, analogous, triadic |
| Treatment selection | AI + design language | Which of the 7 treatments to apply |
| Fill strategies | Code + treatment params | How the treatment maps to shape fills |
| Depth effects | Template extraction + treatment | Shadow/overlay sub-shapes with darkened/lightened colors |
| Text styles | Code | Font family, size, weight, alignment, color |
| Connector styles | Code | Line, dotted, arrow, elbow, curved |
| Theme integration | Template extraction | scheme:accent1-6, tx1, tx2 mapping |

---

## Design Language Reference

This section becomes the AI's system prompt for making design decisions. It encodes the rules that a human designer follows intuitively.

### Treatment Selection Rules

| Content Signal | Recommended Treatment | Avoid |
|---------------|----------------------|-------|
| Data-heavy / many numbers | Flat, Outline | Glass, 3D |
| Corporate / formal | Gradient, Flat | Neon |
| Tech / innovation | Neon, Outline | Duotone |
| Premium / product launch | Glass, 3D | Flat |
| Comparison / versus | Duotone, Flat | Glass |
| Process / workflow | Gradient, Flat, 3D | Neon |
| Creative / event | Neon, Glass | Flat |
| Minimalist / clean | Outline, Flat | 3D, Glass |

### Layout Selection Rules

| Content Signal | Layout Engine | Parameters |
|---------------|--------------|------------|
| Sequential process | `linear` | axis based on stage count: ≤6 horizontal, >6 vertical or zigzag |
| Recurring cycle | `radial` | direction CW, stages determine arc sweep |
| Narrowing/filtering | `linear` | taper_ratio < 1, vertical preferred |
| Comparison | `grid` | columns = number of items being compared |
| Hierarchy | `tree` | top-down for org charts, radial for mind maps |
| Hub with spokes | `hub_spoke` | hub_size scales with importance |
| Many steps (>6) | `zigzag` | amplitude provides visual variety |

### Shape Kit Selection Rules

| Content Signal | Preferred Kit Family | Why |
|---------------|---------------------|-----|
| Process/flow | Chevron, arrow | Directional shapes imply movement |
| Cycle/recurring | Arc segment, circle | Continuous shapes imply repetition |
| Filtering/narrowing | Funnel, trapezoid | Tapered shapes imply reduction |
| Comparison | Card, rectangle | Equal shapes imply equivalence |
| Hierarchy | Pyramid, tree node | Stacked shapes imply levels |
| Features/grid | Hexagon, card | Tessellating shapes imply completeness |

### Color Psychology

| Color Family | Association | Best For |
|-------------|-------------|----------|
| Blue | Trust, corporate, technology | Business, finance, tech |
| Green | Growth, eco, health | Sustainability, health, progress |
| Red/Orange | Urgency, energy, action | Sales, marketing, CTAs |
| Purple | Innovation, premium, creative | Product launches, creative briefs |
| Neutral (gray/navy) | Professional, serious | Data-heavy, formal reports |
| Multi-color (categorical) | Diversity, variety | Comparisons, multi-topic |

### Composition Rules

1. **Maximum 3 levels of visual hierarchy** per slide: title → stage shapes → companion elements
2. **Consistent treatment across all stage shapes** — never mix glass and flat in same infographic
3. **Companions (callouts, connectors) are always simpler** than the stage shape — if stage is 3D, callout is flat
4. **Color palette progression**: sequential for stages (light→dark), categorical only for comparisons
5. **White space rule**: stage shapes occupy 40-60% of slide area; rest is breathing room + companions
6. **Text contrast**: always check that text color has ≥4.5:1 contrast ratio against fill

---

## Recipe Schema

The recipe is the **contract between learning, AI, and generation**. It uses the compositional model: layout engine + shape kit + treatment + content.

### Recipe Structure

```json
{
  "meta": {
    "name": "sales_funnel_5stage",
    "version": "2.0",
    "source_kit": "funnel_3d_curved",
    "layout_engine": "linear",
    "treatment_type": "gradient",
    "source_stage_count": 4,
    "target_stage_count": 5,
    "slide_width": 12192000,
    "slide_height": 6858000
  },

  "layout": {
    "engine": "linear",
    "params": {
      "axis": "v",
      "taper_ratio": 0.837,
      "spacing": "overlap",
      "overlap_ratio": 0.231,
      "alignment": "center",
      "region": { "start_y": 1821734, "end_y": 5974634 }
    }
  },

  "stage_shape": {
    "kit": "funnel_3d_curved",
    "fill_mapping": {
      "body": "{{stage_color}}",
      "shadow": "{{stage_color_dark}}",
      "lid": "{{stage_color_dark}}"
    },
    "text_zones": {
      "label": { "content": "{{stage_label}}", "font": "stage_label_font" }
    }
  },

  "treatment": {
    "type": "gradient",
    "params": {
      "base_fill": { "type": "linear_gradient", "angle": 0, "stops": [
        { "pos": 0, "color": "{{stage_color}}", "opacity": 1.0 },
        { "pos": 100, "color": "{{stage_color_dark}}", "opacity": 1.0 }
      ]},
      "shadow_fill": { "type": "solid", "color": "{{stage_color_dark}}" }
    }
  },

  "companions": [
    {
      "role": "callout",
      "kit": "simple_rounded_card",
      "anchor": {
        "relative_to": "stage",
        "side": "alternating_lr",
        "offset": { "x": 500000, "y": 0 }
      },
      "text_zones": {
        "title": "{{callout_title}}",
        "body": "{{callout_body}}"
      }
    },
    {
      "role": "connector",
      "type": "elbow",
      "between": "stage_and_callout",
      "stroke": { "color": "#999999", "width": 1, "dash": "solid" }
    }
  ],

  "style": {
    "color_palette": ["#E8F4FD", "#93C5FD", "#3B82F6", "#1D4ED8", "#1E3A5F"],
    "title_font": { "family": "Arial", "size": 44, "color": "#333333" },
    "body_font": { "family": "Arial", "size": 14, "color": "#666666" },
    "stage_label_font": { "family": "Arial", "size": 16, "color": "#FFFFFF", "bold": true }
  },

  "content": {
    "title": "Sales Pipeline",
    "stages": [
      { "label": "Leads", "callout_title": "Top of Funnel", "callout_body": "Inbound and outbound lead generation" },
      { "label": "Qualified", "callout_title": "Screening", "callout_body": "Budget, authority, need, timeline checks" },
      { "label": "Proposal", "callout_title": "Solution Design", "callout_body": "Custom proposal and pricing" },
      { "label": "Negotiation", "callout_title": "Terms", "callout_body": "Contract and pricing negotiation" },
      { "label": "Closed Won", "callout_title": "Revenue", "callout_body": "Deal closed, onboarding begins" }
    ]
  }
}
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| `layout.engine` + `layout.params` | Separates positioning from shape — same kit works with any engine |
| `stage_shape.kit` references kit by ID | AI picks from catalog, doesn't generate geometry |
| `treatment` as separate object | Same kit can have flat, glass, neon treatments without modifying kit |
| `fill_mapping` with placeholders | Treatment + palette resolve colors at render time |
| `companions` as array | Flexible: 0 callouts, or callouts + connectors + icons |
| `content` separate from structure | AI fills content independently from layout/shape decisions |

---

## Shape Kit Schema

Each shape kit is a standalone JSON file extracted from a template or generated by code.

```json
{
  "kit_name": "funnel_3d_curved",
  "description": "Professional 3D funnel stage with smooth curved edges and depth shadow",
  "visual_style": "3D, professional, polished",
  "complexity": "high",
  "source_template": "uploadfunnel.pptx",
  "sub_shapes": [
    {
      "id": "body",
      "type": "freeform",
      "path_ops": [
        { "op": "moveTo", "x": 10000, "y": 0 },
        { "op": "cubicBezTo", "cp1": [10000, 2800], "cp2": [10000, 2800], "end": [10000, 2800] },
        { "op": "cubicBezTo", "cp1": [9880, 6940], "cp2": [7690, 10000], "end": [5000, 10000] },
        { "op": "cubicBezTo", "cp1": [2310, 10000], "cp2": [110, 6940], "end": [10, 3110] },
        "... (84 operations total)"
      ],
      "fill_key": "body",
      "z_order": 0
    },
    {
      "id": "shadow",
      "type": "ref",
      "ref_shape": "body",
      "fill_key": "shadow",
      "offset": { "x": 0, "y": 0 },
      "z_order": -1
    },
    {
      "id": "lid",
      "type": "freeform",
      "path_ops": ["... 10 cubic bezier ops for elliptical cap ..."],
      "fill_key": "lid",
      "anchor": "top_of_body",
      "z_order": 1
    }
  ],
  "text_zones": [
    { "id": "label", "anchor": "center_of_body", "font_key": "stage_label_font" }
  ],
  "scaling": {
    "width_affects": ["body", "shadow", "lid"],
    "height_affects": ["body", "shadow"],
    "aspect_ratio": "flexible"
  },
  "supports_rotation": false,
  "best_with_engines": ["linear_tapered", "stacked"],
  "best_with_treatments": ["gradient", "3d", "glass"],
  "ops_total": 178,
  "example_use": "Sales funnel, conversion funnel, filtering process"
}
```

---

## Implementation Phases

### Phase 1: Recipe Extractor (Python)
**Goal:** Convert existing learned templates into JSON recipes using the compositional schema.

**What to build:**
- `scripts/recipe_extractor.py` — reads from SQLite DB, outputs recipe JSON
- Extracts path operations from custGeom XML (moveTo/lnTo/arcTo/cubicBezTo/close)
- Normalizes path coordinates to 0-10000 grid
- Extracts preset shape parameters (type + adj guides)
- Computes anchor relationships from spatial positions
- Maps annotation names to recipe roles
- Identifies treatment type from fill/effect analysis
- Outputs both recipe JSON and shape kit JSON

**Input:** Annotated PPTX (already learned into DB)
**Output:** `data/recipes/{template_name}.recipe.json` + `data/kits/{kit_name}.kit.json`

**Effort:** ~3-4 sessions
**Dependencies:** None (builds on existing DB data)

**Testing checkpoint:**
- [ ] Open the recipe JSON — is it human-readable?
- [ ] Does it contain all the information needed to recreate the slide?
- [ ] Can you manually edit a field (e.g., change a color) and understand the impact?
- [ ] Kit JSON contains all sub-shapes with correct path ops?

---

### Phase 2: Shape Builder + Layout Engines (Node.js / PptxGenJS)
**Goal:** Render a recipe JSON into a PPTX file using layout engines and shape kits.

**What to build:**

**2a: Core Renderer** (`renderer/shape_builder.js`)
- Reads recipe JSON
- Instantiates shape kits from kit JSON files
- Scales path ops from normalized (0-10000) to actual EMU bounds
- Creates each sub-shape using PptxGenJS's `points` API
- Groups sub-shapes
- Applies treatment parameters to fills/strokes
- Handles text zone placement

**2b: Layout Engines** (`renderer/engines/`)
- 9 layout engine functions (linear, radial, grid, zigzag, hub_spoke, tree, spiral, stacked, freeform_path)
- Each engine returns `[{x, y, width, height, rotation}, ...]` for N stages
- Direction is always a parameter, never a separate engine
- Start with `linear` (covers horizontal, vertical, diagonal, tapered)
- Then `radial` and `grid` (covers circular and comparison layouts)

**2c: Treatment Renderer** (`renderer/treatments.js`)
- Applies treatment JSON to shape fills
- 7 treatment type handlers: flat, outline, gradient, glass, neon, 3d, duotone
- Each handler takes kit sub-shapes + treatment params → resolved fills/strokes/effects

**2d: Anchor Resolver** (`renderer/anchors.js`)
- Computes absolute positions for companions from relative anchors
- Handles: `relative_to: "stage"`, `side: "alternating_lr"`, `offset: {x, y}`

**Input:** `recipe.json` + kit JSON files
**Output:** `output.pptx`

**Effort:** ~7-9 sessions (renderer: 3-4, engines: 2-3, treatments: 2)
**Dependencies:** Phase 1 (needs recipes and kits to test against)

**Testing checkpoint:**
- [ ] Generate a 4-stage funnel from recipe — open in PowerPoint
- [ ] Compare side-by-side with original template
- [ ] Generate a 6-stage version — does scaling work?
- [ ] Apply gradient treatment vs flat treatment — both render correctly?
- [ ] Linear horizontal + linear vertical use same engine, different params?

---

### Phase 3: Round-Trip Validation
**Goal:** Prove the recipe captures everything by comparing original vs. regenerated.

**What to build:**
- `scripts/validate_recipe.py` — generates PPTX from recipe, compares with original
- Comparison metrics:
  - Shape count match
  - Bounding box positions (within 1% tolerance)
  - Color palette match
  - Text content preserved
  - Visual diff (render both to PNG, pixel comparison)

**Input:** Original PPTX + recipe JSON + kit JSON
**Output:** Validation report (pass/fail per element)

**Effort:** ~2 sessions
**Dependencies:** Phase 1 + Phase 2

**Testing checkpoint:**
- [ ] All 3 existing templates (funnel, circular, chevron) pass round-trip validation
- [ ] Regenerated PPTX opens cleanly in PowerPoint with no corruption
- [ ] Visual diff shows <5% pixel difference

---

### Phase 4: AI Recipe Modification
**Goal:** LLM takes an existing recipe + user content and outputs a modified recipe.

**What to build:**
- `scripts/ai_recipe_builder.py` — sends recipe + user prompt to Claude API
- System prompt includes:
  - Recipe schema documentation
  - 3-5 example recipes (few-shot)
  - Design language reference (treatment selection, layout rules, color psychology)
  - Rules: "modify content/colors/stage_count/treatment, don't invent new path_ops"
- User prompt: "Create a 5-stage funnel about customer onboarding"
- AI outputs: Modified recipe JSON with content filled in and appropriate treatment selected
- JSON Schema validation of AI output before rendering

**Input:** Base recipe + user prompt
**Output:** Modified recipe JSON (validated against schema)

**Effort:** ~2-3 sessions
**Dependencies:** Phase 1 (needs recipe examples for few-shot prompting)

**Testing checkpoint:**
- [ ] AI correctly fills in stage labels and callout text
- [ ] AI adjusts stage count and color palette
- [ ] AI selects appropriate treatment for the content type
- [ ] AI does NOT break path_ops or scaling_rules
- [ ] Invalid recipes are caught by JSON schema validation

---

### Phase 5: Kit Library Expansion + Parametric Kits
**Goal:** Build the full shape kit catalog from templates and code.

**What to build:**

**5a: Kit Extractor** (`scripts/kit_extractor.py`)
- Reads annotated template from DB
- For each stage group, extracts all sub-shapes with path ops
- Normalizes coordinates to 0-10000 grid
- Records fill relationships (solid, gradient, scheme-relative, "darken body by 30%")
- Records z-order, relative positioning, text zones
- Detects treatment type from the template's visual style
- Outputs: `data/kits/{kit_name}.kit.json`

**5b: Parametric Kit Generators** (`renderer/shapes/`)
- Code-generated kits for simple geometric shapes
- `generate_hexagon(sides)` → kit.json
- `generate_arrow(head_ratio)` → kit.json
- `generate_diamond()` → kit.json
- `generate_arc_segment(inner_r, outer_r, sweep)` → kit.json
- `generate_polygon(sides, corner_radius)` → kit.json
- Same kit.json format as extracted kits — renderer treats them identically

**5c: Kit Catalog** (`renderer/catalog.json`)
- Machine-readable list of all available shape kits
- For each kit: name, description, visual_style, complexity, sub_shape_count, supported_layouts, supported_treatments
- This is what the AI's system prompt references when composing recipes

**Input:** Annotated templates (for extraction) + geometry math (for parametric)
**Output:** Kit catalog with 15-20 kits

**Effort:** ~4-5 sessions (extraction: 2, parametric: 1-2, catalog: 1)
**Dependencies:** Phase 1 (recipe format), Phase 2 (renderer must support kits)

**Testing checkpoint:**
- [ ] Kit catalog contains all extracted kits + 5 parametric kits
- [ ] Same kit works with linear_h AND linear_v (rotation test)
- [ ] Same engine works with simple kit AND complex kit
- [ ] Treatment renderer applies all 7 treatments to a simple kit

---

### Phase 6: AI Composition Engine
**Goal:** LLM composes layout + kit + treatment + style into recipes from a text prompt.

**What to build:**
- `scripts/ai_composer.py` — sends user prompt + full catalog to Claude API
- System prompt includes:
  - `catalog.json` — all kits with descriptions
  - Layout engine docs — what each engine does, parameter ranges
  - Treatment reference — the 7 types with selection rules
  - Design language reference — full decision rules (see [Design Language Reference](#design-language-reference))
  - 3-5 example composed recipes (few-shot)
  - Composition rules: "pick 1 engine + 1 kit + 1 treatment + style params + companions"
- Content analysis: extract stage labels, descriptions from user text
- Layout recommendation: "comparison" → grid, "process" → linear/zigzag, "narrowing" → linear_tapered
- Kit recommendation: "professional" → complex extracted kit, "minimal" → simple parametric kit
- Treatment recommendation: based on content signal → treatment mapping
- JSON Schema validation of AI output before rendering

**Important constraint:** The AI picks from EXISTING kits, engines, and treatments. It does NOT generate new path_ops or invent new treatment types. If a user wants a shape style that doesn't exist as a kit, the answer is "add a new template" — not "ask AI to draw bezier curves."

**Input:** User prompt ("Create a 5-stage funnel about sales pipeline")
**Output:** Complete recipe JSON ready for shape_builder.js

**Effort:** ~4-5 sessions
**Dependencies:** Phase 5 (kit library + layout engines) + Phase 4 (AI patterns) + treatments

---

## Template Intake List

### Why These Templates

Templates serve 3 purposes:
1. **Extract shape kits** — Professional-quality grouped shapes with bezier curves, layering, gradients. Things code CANNOT generate from scratch.
2. **Calibrate proportions** — Real-world spacing, font sizes, margins that look professional.
3. **Few-shot examples for AI** — Show the AI what a good recipe looks like.

### What Does NOT Need a Template

| Variation | How It's Handled |
|-----------|-----------------|
| Horizontal vs vertical vs diagonal | Layout engine `axis` parameter |
| CW vs CCW for circular | Layout engine `direction` parameter |
| 3 stages vs 8 stages | Layout engine `stage_count` parameter |
| Blue palette vs red palette | Style system color mapping |
| Gradient vs solid vs outline fill | Treatment system |
| Glass vs neon vs flat | Treatment system |
| With/without callouts | Recipe includes/excludes companion elements |
| Octagonal vs circular shape | Different shape kit, same radial engine |

### The Full List: 13-16 Templates

**Already Learned (3):**

| # | Template | Kit Extracted | Treatment Learned |
|---|----------|--------------|-------------------|
| 1 | uploadfunnel.pptx | `funnel_3d_curved` (84-bezier body + shadow + lid) | 3D/Depth |
| 2 | uploadchevron.pptx | `chevron_layered` (5-element nested group) | Gradient |
| 3 | upload_circular.pptx | `circular_arc_slice` (24-op arc + icon + text) | Flat |

**Priority 0 — Must Have (5 more, total 8):**

| # | Template to Source | Kit to Extract | Treatment | Why Essential |
|---|-------------------|---------------|-----------|---------------|
| 4 | Flat/minimal funnel | `funnel_flat_stage` | Flat | Proves funnel ≠ always bezier; contrasts with 3D funnel |
| 5 | Vertical timeline with circles | `circle_node_with_line` | Outline | Very common infographic style, different from chevron |
| 6 | Hub-and-spoke diagram | `spoke_ellipse_card` | Flat/Gradient | Validates hub_spoke engine + new kit |
| 7 | Pyramid (stacked triangles) | `pyramid_trapezoid_3d` | 3D/Depth | Funnel variant going upward; validates stacked engine |
| 8 | Process with block arrows | `arrow_block_stage` | Gradient | Directional flow, common business template |

**Priority 1 — Should Have (3-4 more, total 11-12):**

| # | Template to Source | Kit to Extract | Treatment | Why Important |
|---|-------------------|---------------|-----------|---------------|
| 9 | Donut/ring chart | `donut_arc_segment` | Gradient | Radial variant different from pie; validates arc kit |
| 10 | Comparison (2-column cards) | `comparison_card` | Flat | Validates grid engine + card kit |
| 11 | Zigzag with rounded cards | `rounded_card_with_icon` | Glass | Validates zigzag engine + modern treatment |
| 12 | Glass/glossy modern slide | `glossy_stage_card` | Glass | Teaches the glass treatment parameters |

**Priority 2 — Nice to Have (2-4 more, total 13-16):**

| # | Template to Source | Kit to Extract | Treatment | Why Useful |
|---|-------------------|---------------|-----------|------------|
| 13 | Org chart / tree | `tree_node_box` | Flat | Validates tree engine |
| 14 | Icon grid (4×3) | `icon_text_cell` | Flat | Validates grid engine + minimal cell kit |
| 15 | Neon/dark-theme slide | `neon_outline_stage` | Neon | Teaches neon/glow treatment |
| 16 | Infographic with duotone | `duotone_block` | Duotone | Teaches duotone treatment |

### Diminishing Returns

- **3 kits** (now): AI can build funnels, timelines, cycles — but all in one visual style
- **8 kits** (P0 done): AI has enough variety to offer "pick a style" for most layout types
- **12 kits** (P1 done): AI covers most common infographic aesthetics + 4 treatment types
- **16 kits** (P2 done): AI covers all 7 treatments + all layout engines validated
- **20+ kits**: Diminishing returns — most new kits are minor variations

**Recommendation: Complete P0 (8 templates total) before starting Phase 4 (AI modification). Complete P1 (12 templates) before Phase 6 (AI composition).**

---

## How Direction Variants Are Handled

```
SAME shape kit "chevron_layered" + DIFFERENT layout engines:

Horizontal timeline:
  linear(axis='h', spacing=1400000) → 8 positions left-to-right
  Each position gets one "chevron_layered" kit instance

Vertical timeline:
  linear(axis='v', spacing=1400000) → 8 positions top-to-bottom
  Each kit instance is ROTATED 90° by the renderer

Diagonal timeline:
  linear(axis='diagonal', angle=30) → 8 positions along 30° line
  Each kit instance is ROTATED 30° by the renderer

Zigzag timeline:
  zigzag(axis='h', amplitude=1200000) → 8 alternating positions
  Each kit instance is placed at alternating Y positions

Curved/spiral timeline:
  freeform_path(path='M 0,50 Q 25,0 50,50 Q 75,100 100,50')
  → 8 positions along the bezier spine
  Each kit instance is rotated tangent to the curve
```

**The shape kit itself never changes.** Only position and rotation change. The layout engine computes those.

## How Shape Variants Are Handled

```
SAME layout engine "radial" + DIFFERENT shape kits:

Circular with smooth arcs:
  radial(stages=4, direction='CW')
  + kit: "circular_arc_slice" (24 bezier ops, curved outer edge)

Circular with octagonal segments:
  radial(stages=8, direction='CW')
  + kit: "polygon_segment" (straight edges, 45° per segment)

Circular with rounded cards:
  radial(stages=6, direction='CW')
  + kit: "simple_rounded_card" (roundRect, no custom geometry)
```

---

## Annotation Requirements

Every template added to the system MUST follow this naming convention in the PowerPoint Selection Pane:

```
[ItemKeyword N] [ElementType] [SubType?] [Modifier?]
```

### Required Annotations

| Element | Naming Pattern | Example |
|---------|---------------|---------|
| Container group | `Full Infographic` | `Full Infographic` |
| Stage shape group | `Stage N Shape` | `Stage 1 Shape` |
| Stage label | `Stage N Label Icon` | `Stage 3 Label Icon` |
| Callout group | `Stage N Callout Text` | `Stage 2 Callout Text` |
| Callout title | `Stage N Callout Title` | `Stage 1 Callout Title` |
| Callout body | `Stage N Callout Description` | `Stage 1 Callout Description` |
| Connector | `Stage N Decorative Connector` | `Stage 3 Decorative Connector` |
| Icon | `Stage N Icon` | `Event 5 Icon` |
| Slide title | `Title` | `Title` |
| Slide subtitle | `Subtitle` | `Subtitle` |

### Annotation Process (per template, ~10-15 minutes)

1. Open PPTX in PowerPoint
2. Open Selection Pane (Alt+F10)
3. Rename each shape following the convention above
4. Ensure all stage shapes are inside a group named `Full Infographic`
5. Save
6. Run: `python template_learner.py learn <file.pptx> --name <name> --verbose`
7. Verify: Open the generated `.learned.svg` to confirm correct classification

---

## Technology Stack

### Learn Side (Python)
| Component | Technology | Purpose |
|-----------|-----------|---------|
| PPTX reading | python-pptx 1.0.0 | Parse annotated templates |
| Database | SQLite + db_schema_v2.py | Store templates, elements, recipes, kits |
| Analysis | slide_analyzer.py | Validate annotations, generate diagnostic SVG |
| Recipe extraction | recipe_extractor.py (new) | Convert DB records to recipe JSON |
| Kit extraction | kit_extractor.py (new) | Convert stage groups to parametric kit JSON |

### Generate Side (Node.js)
| Component | Technology | Purpose |
|-----------|-----------|---------|
| PPTX creation | PptxGenJS | Render recipes into PPTX files |
| Shape building | shape_builder.js (new) | Kit instantiation + path scaling |
| Layout engines | engines/*.js (new) | 9 engines for position/rotation |
| Treatment renderer | treatments.js (new) | 7 treatment type handlers |
| Anchor resolver | anchors.js (new) | Relative → absolute position for companions |

### AI Layer
| Component | Technology | Purpose |
|-----------|-----------|---------|
| Recipe modification | Claude API | Modify existing recipes with user content |
| Recipe composition | Claude API | Compose layout + kit + treatment from prompt |
| Content intelligence | Claude API | Recommend layouts, generate text, pick colors, select treatments |

### PptxGenJS Path Operations

| Operation | PptxGenJS Syntax | Used For |
|-----------|-----------------|----------|
| `moveTo` | `{ x, y, moveTo: true }` | Start of contour |
| `lnTo` | `{ x, y }` | Straight line (polygons, arrows) |
| `cubicBezTo` | `{ x, y, curve: { type: 'cubic', x1, y1, x2, y2 } }` | Smooth curves (funnels, organic shapes) |
| `arcTo` | `{ x, y, curve: { type: 'arc', hR, wR, stAng, swAng } }` | Circular arcs (donut segments) |
| `quadBezTo` | `{ x, y, curve: { type: 'quadratic', x1, y1 } }` | Simple curves |
| `close` | `{ close: true }` | Close contour |

---

## Project Timeline

```
Phase 1: Recipe + Kit Extractor       ████████░░░░░░░░░░░░  3-4 sessions
  └─ Test: recipes readable, kits contain all path ops?

Phase 2: Shape Builder + Engines      ██████████████████░░  7-9 sessions
  └─ 2a: Core renderer (kit → PptxGenJS)
  └─ 2b: Layout engines (linear, radial, grid first)
  └─ 2c: Treatment renderer (flat, gradient, 3D first)
  └─ 2d: Anchor resolver
  └─ Test: round-trip funnel from recipe?

Phase 3: Round-Trip Validation        ████░░░░░░░░░░░░░░░░  2 sessions
  └─ Test: all 3 templates pass visual diff?

--- MILESTONE: Recipe pipeline works end-to-end ---

Template Expansion P0 (parallel)      ██████░░░░░░░░░░░░░░  3-4 sessions
  └─ Annotate + learn 5 more templates (total 8)
  └─ Extract shape kits from each

Phase 4: AI Recipe Modification       ██████░░░░░░░░░░░░░░  2-3 sessions
  └─ Test: AI fills content, changes stage count, selects treatment?

--- MILESTONE: AI can customize existing templates ---

Template Expansion P1 (parallel)      ██████░░░░░░░░░░░░░░  3-4 sessions
  └─ Annotate + learn 4 more templates (total 12)
  └─ Extract shape kits, build full catalog

Phase 5: Kit Library + Parametric     ████████░░░░░░░░░░░░  4-5 sessions
  └─ 5a: Kit extractor for all templates
  └─ 5b: 5 parametric kits (hexagon, diamond, arrow, arc, polygon)
  └─ 5c: Kit catalog for AI
  └─ Test: engine + kit combos render correctly?

Phase 6: AI Composition Engine        ████████████░░░░░░░░  4-5 sessions
  └─ System prompt with design language reference
  └─ Kit catalog + layout engine docs + treatment reference
  └─ Test: AI picks right engine + kit + treatment?
  └─ Test: AI composes valid recipes from text prompts?

--- MILESTONE: AI generates any infographic from text prompts ---
```

**Total estimated effort: ~28-35 sessions**

### Critical Path

```
Phase 1 → Phase 2 → Phase 3 (sequential: each depends on previous)
  │
  ├──→ Phase 4 (can start after Phase 2)
  │
  ├──→ Phase 5a-5c (needs Phase 1 format + Phase 2 renderer)
  │     │
  │     └──→ Phase 6 (needs Phase 5 kits + Phase 4 AI patterns)
  │
  └──→ Template expansion (parallel throughout, feeds Phase 5)
```

---

## Risk Register

| Risk | Impact | Mitigation |
|------|--------|------------|
| Recipe schema doesn't capture all template nuances | Can't round-trip complex templates | Start with simplest template (funnel), iterate schema |
| PptxGenJS rendering doesn't match PowerPoint exactly | Visual quality degradation | Pixel-diff testing in Phase 3; fallback to XML injection for edge cases |
| AI hallucinates invalid recipes | Broken PPTX files | JSON Schema validation + render-then-verify loop |
| Treatment renderer can't reproduce glass/neon effects | Limited visual variety | Start with flat/gradient/3D; add glass/neon once basics work |
| Annotation is too tedious for users | Slow template expansion | Build annotation helper (slide_analyzer suggests names) |
| Complex shapes (gradients, layered groups) unsupported by PptxGenJS | Some templates can't be reproduced | Catalog unsupported features; use preset shapes where possible |
| Node.js dependency adds complexity | Deployment/maintenance burden | Keep renderer self-contained; `npm install` + `node render.js recipe.json` |
| AI picks wrong treatment for content type | Aesthetically poor output | Design language reference in system prompt; user can override |

---

## Success Criteria

### Phase 1-3 (Recipe Pipeline)
- [ ] All 3 existing templates produce valid recipes + kits
- [ ] Recipes round-trip with <5% visual difference
- [ ] Recipe JSON is under 500 lines per template (readable)
- [ ] Kit JSON preserves all bezier operations from source

### Phase 4 (AI Modification)
- [ ] AI correctly modifies stage count, content, colors, and treatment
- [ ] 90%+ of AI-modified recipes render without errors
- [ ] Generated PPTX opens in PowerPoint without corruption warnings

### Phase 5-6 (AI Composition)
- [ ] AI generates valid recipes for all 9 layout types
- [ ] AI selects appropriate treatment for content type 80%+ of the time
- [ ] Generated presentations are visually professional (peer review)
- [ ] End-to-end from text prompt to PPTX in under 30 seconds
- [ ] Kit catalog contains 15+ kits (10 extracted + 5 parametric)

---

## Appendix A: Example AI Interactions

### Example 1: Recipe Modification (Phase 4)
```
USER: Create a 5-stage funnel about our sales pipeline:
      Leads, Qualified, Proposal, Negotiation, Closed Won

AI: Loads existing funnel recipe as base, modifies:
  - stage_count: 5
  - treatment: "gradient" (process flow → gradient recommended)
  - palette: ["#E8F4FD", "#93C5FD", "#3B82F6", "#1D4ED8", "#1E3A5F"]
  - stage labels: ["Leads", "Qualified", "Proposal", "Negotiation", "Closed Won"]
  - callout text: [generated descriptions per stage]

RENDERER: shape_builder.js renders from modified recipe
  1. linear engine (axis='v', taper_ratio=0.837) → 5 positions
  2. Instantiate "funnel_3d_curved" kit at each position
  3. Apply gradient treatment to fills
  4. Place callouts with alternating L/R anchors
OUTPUT: sales_funnel_5stage.pptx
```

### Example 2: AI Composition (Phase 6)
```
USER: Show our 8-step software release process with alternating milestones

AI REASONS (using kit catalog + design language):
  1. "8-step process" + "alternating" → layout: zigzag (too many for single row)
  2. "milestones" → kit: "diamond_milestone" (milestone marker convention)
  3. "software" → treatment: flat (tech, clean)
  4. 8 stages → zigzag params: { amplitude: 1200000, columns: 4 }
  5. Needs: connectors between stages, description callouts
  6. Color: blue sequential (tech/corporate)

AI OUTPUTS RECIPE:
{
  "layout": { "engine": "zigzag", "params": { "axis": "h", "amplitude": 1200000 } },
  "stage_shape": { "kit": "diamond_milestone", "fill_mapping": { "body": "{{stage_color}}" } },
  "treatment": { "type": "flat", "params": { "base_fill": { "type": "solid" } } },
  "companions": [
    { "role": "callout", "kit": "simple_rounded_card", "anchor": { "side": "alternating_tb" } },
    { "role": "connector", "type": "dotted_arrow", "between": "consecutive_stages" }
  ],
  "style": { "palette": ["#E8F4FD", "#93C5FD", "#3B82F6", "#1D4ED8", ...] }
}

NOTE: No "zigzag diamond" template existed. AI composed zigzag engine +
diamond kit + flat treatment from the catalog.

RENDERER: shape_builder.js
  1. zigzag_engine(8, slide_bounds) → 8 positions
  2. Instantiate "diamond_milestone" kit at each position
  3. Apply flat treatment
  4. Place callout cards at alternating top/bottom
  5. Draw dotted arrows between consecutive stages
OUTPUT: release_process_8step.pptx
```

### Example 3: Glass Treatment (Phase 6)
```
USER: Premium product launch slide — 4 key features in a modern layout

AI REASONS:
  1. "4 features" + "modern" → layout: grid (2×2)
  2. "premium" + "modern" → kit: "rounded_card_with_icon"
  3. "premium" + "product launch" → treatment: glass (glossy, polished)
  4. Color: purple (innovation, premium)

AI OUTPUTS RECIPE:
{
  "layout": { "engine": "grid", "params": { "columns": 2, "rows": 2 } },
  "stage_shape": { "kit": "rounded_card_with_icon" },
  "treatment": {
    "type": "glass",
    "params": {
      "base_fill": { "type": "linear_gradient", "stops": [...] },
      "highlight_band": { "height_ratio": 0.45, "opacity": 0.3 },
      "border": { "color": "#FFFFFF", "opacity": 0.2, "weight": 0.5 }
    }
  },
  "style": { "palette": ["#E8D5F5", "#C084FC", "#9333EA", "#6B21A8"] }
}
```

---

## Next Steps: Complete Layout Engine Coverage

> Added: 2026-03-12 — Brainstorming analysis of full infographic taxonomy

### The Insight: 6 Coordinate Systems Cover Everything

Every infographic layout in existence maps to one of 6 mathematical coordinate systems. The 9 engines already planned in this document are parameterized variants of these 6 primitives:

| Coordinate System | Engines (from plan) | Math |
|---|---|---|
| **Cartesian 1D** | `linear`, `zigzag`, `stacked` | `pos[i] = start + i * step` along one axis |
| **Cartesian 2D** | `grid` | `pos[i] = (col * cell_w, row * cell_h)` |
| **Polar (angle)** | `radial`, `hub_spoke` | `pos[i] = center + R * (cos θᵢ, sin θᵢ)` |
| **Polar (radius)** | `spiral` (≈ concentric) | `pos[i] = center + rᵢ * (cos θ, sin θ)` varying radius |
| **Hierarchical** | `tree` | `pos[i] = (level * gap, fan_offset[i])` parent-child |
| **Parametric** | `freeform_path` | `pos[i] = bezier(tᵢ)` sampled along curve |

### Full Taxonomy Mapping (70+ types → 6 coordinate systems)

Every infographic type from the comprehensive taxonomy maps to an engine:

#### Cartesian 1D → `linear` / `zigzag` / `stacked` (WORKING in Python pipeline)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Linear / Sequential / Step-by-step | `linear(axis='h')` or `linear(axis='v')` | spacing, alignment |
| Chevron process | `linear(axis='h')` + chevron kit | overlap for arrow continuation |
| Timeline | `linear(axis='h')` + date_marker companions | connector companions |
| Milestone | `linear(axis='h')` + diamond_milestone kit | sparse positioning |
| Funnel / Inverted funnel | `linear(axis='v', taper<1)` | taper_ratio, overlap_ratio |
| Pyramid / Inverted pyramid | `stacked(taper, center_align)` | taper + center alignment |
| Waterfall / Cascade | `linear` + stepped Y offset | cumulative positioning |
| Stage-gate | `linear` + gate companions between stages | gate markers |
| Ranked list / Ladder / Staircase | `linear` + diagonal step offset | step_x, step_y per unit |
| Maturity model | `stacked` or `linear` | level-based sizing |
| Spectrum / Continuum | `linear(axis='h')` + gradient fill | continuous color mapping |
| Value chain / Supply chain | `linear(axis='h')` + arrow connectors | directional companions |
| Layered / Stack | `stacked(overlap_ratio)` | vertical overlap |
| IPO (Input-Process-Output) | `linear(axis='h', stages=3)` | fixed 3-block |
| Iceberg | `stacked(stages=2)` + divider line | waterline companion |
| Zigzag (many steps) | `zigzag(amplitude, period)` | alternating Y offset |
| Journey map (linear variant) | `zigzag` or `linear` with decorative path | path companion |

#### Cartesian 2D → `grid` (WORKING in Python pipeline)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Grid | `grid(cols, rows)` | uniform cells |
| Matrix | `grid(cols, rows)` + header row/col | labeled axes |
| 2×2 Quadrant | `grid(2, 2)` + axis labels | axis companions |
| Multi-axis matrix | `grid(3+, 3+)` | larger grid |
| Table | `grid` + header styling | alternating row colors |
| Comparison / A vs B | `grid(2, N)` | 2-column |
| Pros-and-cons | `grid(2, N)` + green/red palette | side-by-side |
| Before-and-after | `grid(2, 1)` | 2 columns, arrow between |
| Swimlane | `grid(cols=stages, rows=lanes)` + lane headers | row = owner |
| Dashboard | `grid` with mixed cell spans | irregular cells |
| Cluster | `grid` with semantic grouping | grouped cells |
| Scorecard | `grid` + rating indicators | metric cells |
| Heatmap | `grid` + intensity-mapped colors | color = value |

#### Polar (angle) → `radial` / `hub_spoke` (PLANNED — needs building)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Cycle / Circular flow | `radial(direction='CW')` | full 360° sweep |
| Loop / Feedback loop | `radial(sweep=360)` + return arrow | arrow companion |
| Radial (central idea) | `hub_spoke(spokes=N)` | center + radial spokes |
| Hub-and-spoke | `hub_spoke(hub_size, spoke_length)` | explicit hub element |

#### Polar (radius) → `concentric` / `spiral` (PLANNED — needs building)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Concentric circles | `concentric(rings=N)` | increasing radii |
| Nested layers | `concentric` + containment | rings as containers |
| Spiral | `spiral(growth_rate, turns)` | radius increases per step |

#### Hierarchical → `tree` (PLANNED — needs building)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Hierarchical / Org chart | `tree(direction='top-down')` | level_gap, fan_out |
| Tree (branching) | `tree(direction='left-right')` | branch_angle |
| Decision tree | `tree` + yes/no branch labels | binary branching |
| Logic tree / Issue tree | `tree` + MECE grouping | structured decomposition |
| Fishbone / Cause-effect | `tree(direction='left-right', spine='horizontal')` | angled branches off spine |
| Dependency map | `tree` with cross-links | DAG, not pure tree |

#### Parametric → `freeform_path` (PLANNED — needs building)

| Infographic Type | Engine Variant | Key Parameters |
|---|---|---|
| Journey map (curved) | `freeform_path(path=bezier_curve)` | S-curve or custom path |
| Curved timeline | `freeform_path` + date companions | path as spine |
| Storyboard | `freeform_path(path=zigzag)` | scene sequence |

#### Cannot Be Templated (out of scope)

| Infographic Type | Why |
|---|---|
| Network / Web | Arbitrary many-to-many connections — no repeating unit to scale |
| Venn diagram | Fixed 2-3 circle geometry with computed overlap — better as a special-case kit than an engine |
| Charts (bar, line, pie, radar, etc.) | Data-driven visualization, not layout engines — use charting libraries |

### What the Current Python Pipeline Handles vs. What Needs PptxGenJS

The current Python pipeline (`layout_descriptor.py` + `template_generator.py`) handles **Cartesian 1D and 2D** completely. These are the "learn from XML, deepcopy + transform" engines.

The PptxGenJS pipeline (this plan's Phases 1-6) is needed for everything else because:
1. **Radial** needs parametric arc generation (Bezier curves computed from angles)
2. **Tree** needs dynamic branching (variable fan-out per level)
3. **Freeform path** needs curve sampling (Bezier evaluation at arbitrary t)
4. **All engines** benefit from shape kit composition (kit + engine + treatment)

### Implementation Priority for New Engines

Based on frequency in commercial PPTX template packs and user demand:

| Priority | Engine | Coverage Added | Cumulative | Effort |
|---|---|---|---|---|
| **P0** (now) | Radial fix in Python pipeline | Cycle, circular flow | ~80% | Done (radial detection false-positive fixed) |
| **P1** | `radial` in PptxGenJS | + hub-spoke, loop | ~85% | 2-3 sessions |
| **P2** | `tree` in PptxGenJS | + org chart, hierarchy, decision tree | ~92% | 3-4 sessions |
| **P3** | `concentric` in PptxGenJS | + layered, nested, onion | ~96% | 1-2 sessions |
| **P4** | `freeform_path` in PptxGenJS | + curved journey, spiral | ~98% | 2-3 sessions |
| — | Venn (special kit) | + Venn, intersection | ~99% | 1 session |
| — | Network | would need graph layout algo | ~100% | Out of scope |

### Radial Engine: Bridging Python → PptxGenJS

The radial engine has a unique situation: `radial_engine.py` already exists in Python and works for detection + preservation, but the PptxGenJS side needs to generate arcs from scratch.

**Short-term (Python pipeline):** The fix applied today (skip radial detection when descriptor says linear) keeps existing templates working. For actual circular templates, the Python pipeline does deepcopy preservation for roundtrips only — it cannot rescale to different stage counts.

**Long-term (PptxGenJS pipeline):** The `radial` layout engine in Phase 2b will compute positions + rotations. The `arc_segment` parametric kit (Phase 5b) will generate the actual arc geometry from `(inner_radius, outer_radius, start_angle, sweep_angle)`. This is the path to true radial rescaling.

### Venn Diagram: Kit, Not Engine

Venn diagrams are an exception — they don't follow the "N units positioned by an engine" pattern. A 3-circle Venn is always 3 circles with mathematically constrained overlaps. This is better modeled as:

- A **special shape kit** (`venn_2circle`, `venn_3circle`) with pre-computed overlap positions
- The "engine" is trivial: place 2-3 circles at fixed relative positions
- Treatment controls fill opacity (must be semi-transparent for overlap to work)
- Stage count is fixed (2 or 3) — no scaling needed

### Summary: Can We Cover All Types?

**Yes.** With the 9 engines already planned (which reduce to 6 coordinate system primitives), plus Venn as a special kit, the system covers every infographic type in the taxonomy except:
- **Network/Web** diagrams (arbitrary graph layout — out of scope, needs force-directed algorithms)
- **Charts** (data visualization — separate domain, use charting libraries)

The 9 engines are the right design. The implementation order should follow the priority table above: radial first (highest demand), then tree (org charts are everywhere), then concentric and freeform path.
