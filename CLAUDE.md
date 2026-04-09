# InfographAI — Universal Slide Understanding & Generation

## Goal

Given any PowerPoint slide, automatically understand its structure — what repeats, what's anchored, what links, what's independent — then allow a user to modify any aspect of it (add/remove repeat units, change text, colors, layout, animations) and produce pixel-perfect output. The system is slide-agnostic: it works on infographics, diagrams, photo layouts, text-heavy slides, and anything else.

---

## The Rules

### UNDERSTAND

#### Rule 1: Unified Element Space

Every element on the slide — sp, grpSp, cxnSp, pic, graphicFrame, regardless of nesting depth — is resolved to a single flat list with slide-space bounding boxes. Group transforms are composed through the full nesting chain (matrix multiplication of offset, scale, rotation, flip at each level). The XML tree is preserved as metadata but all geometric decisions operate on this flat, unified space.

#### Rule 2: Relationships, Not Types

The system discovers spatial relationships between elements:
- **similar_to**: Elements that share structural properties (shape, size, style)
- **anchored_to**: Elements with consistent spatial offset from another element
- **links**: Elements positioned between two other elements
- **contains / contained_by**: Spatial containment relationships
- **scales_with**: Elements whose properties track another element's bounds
- **independent**: No spatial relationship to any other element

These relationships are discovered from measurement, not assumed from content.

#### Rule 3: Geometry Proposes, Vision Selects

Geometry exhaustively generates all valid candidate groupings from structural similarity. Vision evaluates which grouping best represents the slide's repeating pattern. This is constrained selection (multiple-choice), not open-ended generation. Vision cannot hallucinate a grouping that is geometrically impossible.

#### Rule 4: Score, Don't Branch

All candidate groupings are evaluated against all pattern models (linear, radial, grid, tree, freeform). Every combination is scored. The highest score wins. There are no if/else strategy chains. There are no fallback paths. If a new pattern type needs support, it is added as a new pattern model to score against.

#### Rule 5: Four Layers of Confidence

1. **Pre-Constrained Vision**: Selects from geometrically valid candidates
2. **Structural Invariants**: Hard constraints validate the selection — reject and re-query on failure
3. **Multi-Model Consensus**: Second vision model only when confidence is low or constraints conflict
4. **Ambiguity Declaration**: When multiple valid interpretations exist, report all options with confidence — never silently guess

### ROLES

Every element is classified into exactly one role:

- **repeat_unit**: Part of a repeating set with a spatial rule. Scalable.
- **anchor**: Positioned relative to a specific repeat unit (label, icon, description). Per-unit or specific-unit.
- **link**: Bridges two repeat units (arrow, connector, line).
- **dependent**: Exists once but adapts when the pattern scales (container, bracket, progress bar).
- **independent**: Fixed position, doesn't change regardless of pattern (title, subtitle, background, logo, decorator).

A slide with no repeating pattern has zero repeat_units — everything is independent. The system still works for text/color/property modifications.

### LEARN

#### Rule 6: Learn Every Varying Property

For every property across the ordered repeat units, measure how it changes:
- **Constant**: Same value across all units — store value once
- **Monotonic progression**: Increases/decreases systematically — store as fitted function
- **Repeating pattern**: Cycles — store cycle values and period
- **Irregular**: No detectable pattern — store raw values as control points for interpolation

This applies to position, size, color, rotation, gradient angle, effect intensity, font size, opacity, animation delay — any measurable property.

#### Rule 7: Relationships as Relative Offsets

Anchor positions are stored as offset vectors from their repeat unit's center, normalized by unit size. Link endpoints are stored as unit index references plus connection site. Dependent elements store their tracking relationship to the pattern's bounding box. Independent elements store absolute or slide-relative position. All relationships survive scaling because they are relative.

#### Rule 8: Self-Sufficient Learned Model

The output of learning is a complete, serializable specification containing everything needed to generate at any repeat count. It includes: unit template (cloneable element tree), spatial pattern (fitted functions), relationship map (anchors/links/dependents with relative offsets), property progressions, animation sequence template, media registry, source repeat count, and slide dimensions. No re-reading the source slide. No re-running detection.

### GENERATE

#### Rule 9: Clone and Transform

New repeat units are created by deepcopy of source unit elements. Position and size are set by evaluating the learned spatial pattern at the target index. Custom geometry vertices scale proportionally. For properties with learned progressions, the value is interpolated/extrapolated. No property is invented — every value traces back to source data.

#### Rule 10: Preserve Everything Except What's Explicitly Changed

Original geometry, fills, gradients, effects, shadows, 3D properties, text content, text formatting, rotation, z-order, group hierarchy, media, and animations are preserved exactly as cloned. Only position, size, and user-requested overrides are modified. At the source repeat count (roundtrip), the output is element-for-element identical to the source.

#### Rule 11: Complete Output

Every element present in the source appears in the output:
- Repeat units scale to target count
- Anchors appear with their unit (per-unit anchors scale, specific-unit anchors stay)
- Links exist between each adjacent unit pair
- Dependents adapt to the new pattern bounds
- Independents appear once, unchanged (unless user-modified)
- Animations regenerate with correct timing for the new count
- Media relationships are duplicated for cloned elements

### PROCESS

#### Rule 12: No Type Knowledge in Code

No infographic type name — "pyramid", "funnel", "chevron", "radial", "timeline", "cycle", "hierarchy", "matrix", "venn", "gauge", "flowchart" — appears in detection, learning, or generation code. Not in variable names, function names, comments, or string literals. The system discovers patterns, it does not recognize types.

#### Rule 13: All Decisions from the Slide's Own Data

Every decision boundary is derived from the current slide's measurements — relative ratios, statistical distributions, optimization scores. No numeric constant appears in detection logic unless it is a mathematical identity (pi, sqrt(2), >=2 elements required for a pattern, >=3 points required for curve fitting).

#### Rule 14: Honest Confidence Reporting

The system reports confidence for every detection. When multiple valid interpretations exist, the system presents alternatives rather than silently picking one. Learning never proceeds on uncertain detection without confirmation. The system says "I'm not sure" rather than silently learning the wrong structure.

---

## Enriched Element Model

The core data structure is the **EnrichedElement** — a single object per element carrying everything:

1. **From XML**: Full OOXML blob, bounding box, tag, preset, fills, outline, effects, 3D, text, media, animation, z-order, group chain
2. **From Similarity Analysis**: Similarity group membership, structural fingerprint
3. **From Vision**: Role, purpose, pattern membership, unit index, relationships to other elements
4. **From Geometry Validation**: Verified spatial position, measured offsets, fitted pattern index

One data structure flows through the entire pipeline. Each phase enriches it. None discards information from previous phases.

---

## Pipeline

```
Ingest → Genome → Similarity → Vision (selects) → Constraints → Consensus → Enriched Elements → Learn → Generate
```

---

## Development Constraints

- Every fix must be generic. Never add a template-specific branch.
- No hardcoded thresholds derived from specific templates.
- Grep the codebase for infographic type names before every commit.
- Roundtrip test (source count in, generate source count out) must produce identical output.
- The system must report what it detected, what it learned, and what confidence it has. Silent failures are bugs.
- Build detection fully before learn. Build learn fully before generate.

---

## Test Files

Single-slide: f1, f2, f3, t1, t3, t4, circular_test, Pyramid1, Pyramid2 (D:/Infotrain/Upload/)
Multi-slide: Corporate Strategies Infographic, SWOT Analysis (D:/Infotrain/Upload/Fortest/)
