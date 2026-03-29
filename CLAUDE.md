# InfographAI — Universal Infographic Pipeline

## Goal

Automatically detect the infographic regardless of how it is built (opaque, 3D, etc), how it is grouped, how it is named, how it is companioned. Then learn it correctly and finally render it with all the original shapes and groups, alignment, rotation — only scaling all to accommodate addition or removal of stages. This needs to be universal across any type, even ones unseen.

---

## The 13 Rules

### DETECT

#### Rule 1: Unified Element Space

Every element on the slide — sp, grpSp, cxnSp, pic, graphicFrame, regardless of nesting depth — is resolved to a single flat list with slide-space bounding boxes. Group transforms are composed through the full nesting chain (matrix multiplication of offset, scale, rotation, flip at each level). The XML tree is preserved as metadata but all geometric decisions operate on this flat, unified space.

#### Rule 2: Stages are the Grouping that Maximizes Pattern Quality

The system generates candidate groupings by trying multiple similarity measures — structural fingerprint, area ratio, aspect ratio, child count, preset geometry, custom path signature. For each similarity measure, it clusters elements and scores the resulting spatial pattern (linear fit R², radial fit R², grid fit R², spacing regularity). The grouping with the highest combined similarity × pattern score wins. "Similar" is not predefined — it is whatever produces the strongest spatial pattern on this specific slide.

#### Rule 3: Role Classification by Spatial Relationship

Once stages are identified, every remaining element is classified by its geometric relationship to the stage set:

- **Stage-anchored**: Consistent offset from one specific stage across all instances — companion (label, icon, callout)
- **Inter-stage**: Positioned between two adjacent stages with consistent relative placement — connector or bridge element
- **Global**: Positioned relative to the bounding box of all stages as a group — fixed (title, background, frame)
- **Unrelated**: No consistent geometric relationship to any stage — fixed/decorative

Classification uses spatial statistics (offset vectors, overlap ratios, containment), never names, tags, or XML position.

#### Rule 4: Score, Don't Branch

Detection runs one selection algorithm that evaluates all candidate groupings against all pattern models (linear, radial, grid, freeform). Every combination is scored. The highest score wins. There are no if/else strategy chains. There are no fallback paths. If a new pattern type needs support, it is added as a new pattern model to score against — never as a new branch in the selection logic.

### LEARN

#### Rule 5: Learn Every Varying Property

For every property across the ordered stage set, measure how it changes:

- **Constant**: Same value across all stages — store value once
- **Monotonic progression**: Increases or decreases systematically — store as fitted function (linear, geometric, piecewise)
- **Repeating pattern**: Cycles (e.g., alternating colors, alternating offsets) — store cycle values and period
- **Irregular**: No detectable pattern — store raw per-stage values as control points for interpolation

This applies to position, size, color, rotation, gradient angle, effect intensity, font size, opacity — any measurable property.

#### Rule 6: Relationships as Relative Offsets

Companion positions are stored as offset vectors from their anchor stage's center, normalized by stage size. Connector endpoints are stored as stage index references plus connection site. Inter-stage elements store fractional position between their two anchor stages. Global elements store position relative to the stage group's bounding box. All relationships survive scaling because they are relative, not absolute.

#### Rule 7: Self-Sufficient Learned Model

The output of learning is a complete, serializable specification that contains everything needed to generate at any stage count. It includes: stage template (cloneable element tree), spatial pattern (fitted functions for position/size per axis), relationship map (companion/connector/fixed with relative offsets), property progressions (per Rule 5), source stage count, and slide dimensions. No re-reading the source slide. No re-running detection.

### GENERATE

#### Rule 8: Clone and Transform

New stages are created by deepcopy of source stage elements. Position and size are set by evaluating the learned spatial pattern at the target stage index. Custom geometry vertices scale proportionally with the bounding box — no vertices are added, removed, or repositioned beyond proportional scaling. For properties with learned progressions (Rule 5), the value is interpolated/extrapolated for the new stage index. No property is invented — every value traces back to source data.

#### Rule 9: Preserve Everything Except Position and Size

Original geometry (preset type, custom paths, adj params), fills, gradients, effects, shadows, 3D properties, text content, text formatting, rotation, z-order, and group hierarchy are preserved exactly as cloned. Group bounds update as a consequence of child repositioning. Text may scale as a consequence of shape resizing. But no visual property is altered, added, or removed independent of the position/size change.

#### Rule 10: Complete Categorical Output

Every element category present in the source appears in the output at the correct count for the target. Stages scale to target count. Each stage's companions appear with it. Connectors exist between each adjacent stage pair. Fixed/global elements appear once, unchanged. At the source stage count (roundtrip), the output is element-for-element identical to the source within floating-point precision.

### PROCESS

#### Rule 11: No Type Knowledge in Code

No infographic type name — "pyramid", "funnel", "chevron", "radial", "timeline", "cycle", "hierarchy", "matrix", "venn", "gauge", "flowchart" — appears in detection, learning, or generation code. Not in variable names, function names, comments, or string literals. The system discovers patterns, it does not recognize types.

#### Rule 12: All Decisions from the Slide's Own Data

Every decision boundary is derived from the current slide's measurements — relative ratios, statistical distributions, optimization scores. No numeric constant appears in detection logic unless it is a mathematical identity (pi, sqrt(2), >=2 elements required for a pattern, >=3 points required for curve fitting). If a number was chosen because "it worked for template X," it violates this rule.

#### Rule 13: Honest Confidence Reporting

The system reports a confidence score for every detection. When multiple candidate groupings score within a close margin, the system presents the alternatives rather than silently picking one. Learning never proceeds on uncertain detection without confirmation. The system would rather say "I'm not sure" than silently learn the wrong structure.

---

## Genome System (Parallel)

The genome is an independent enrichment layer that catalogues every OOXML property on every element across 6 layers:

1. **Geometry**: position, size, rotation, flip, coordinate space transforms, nesting depth
2. **Shape Definition**: preset geometry + adj params, custom geometry paths, custom connection sites
3. **Visual Properties**: fills (solid, gradient, pattern, blip, tile), outline, effects (shadow, glow, reflection, softEdge, effectDag), 3D camera (preset, fov, rotation), 3D shape (extrusion, bevel, contour, material, lighting)
4. **Text**: body properties (anchor, vertical, wrap, autofit, insets, warp), per-paragraph (alignment, spacing, indent, bullet), per-run (font, size, bold, italic, color, underline, kerning)
5. **Relationships**: role, stage membership, connectivity, similarity group, spatial anchoring
6. **Slide-Level**: slide size, background, spTree root xfrm, animations (per-element timing), transitions, placeholders, rare types (AlternateContent, OLE, ink, SVG as opaque blobs)

The genome runs alongside the core system but never gates detection, learning, or generation. The core system can operate fully without the genome. The genome feeds future capabilities (style transfer, animation remapping, theme extraction) without introducing dependencies into the core pipeline.

---

## Development Constraints

- Every fix must be generic. If a new template fails, the fix must improve the algorithm itself, never add a template-specific branch.
- No hardcoded thresholds derived from specific templates. All decision boundaries come from the slide's own data.
- Grep the codebase for infographic type names before every commit. Any match is a violation.
- Roundtrip test (N stages in, generate N stages out) must produce identical output for every template. This is the fundamental correctness test.
- The system must report what it detected, what it learned, and what confidence it has. Silent failures are bugs.
