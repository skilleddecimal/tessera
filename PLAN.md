# Detection Build Plan — V2

## Overview

Build detection from scratch. The output is a `List[EnrichedElement]` where every element on the slide carries its full XML properties, its role, its relationships to other elements, and its validated spatial measurements.

Detection is complete when:
- Every element on every test slide is assigned the correct role
- Repeat unit counts match ground truth for all test slides
- Confidence is reported honestly for ambiguous slides
- Enriched elements contain everything learn/generate will need downstream

---

## Phase 1: Ingest

**Goal**: Read a PPTX slide and extract raw data.

**Input**: PPTX bytes + slide index

**Output**: `SlideData`
- `sp_tree`: raw XML element
- `slide_w`, `slide_h`: slide dimensions (EMU)
- `theme_map`: {scheme_color_name → hex} from theme XML
- `media_map`: {rId → bytes} for every embedded image/media in the slide
- `animation_tree`: `p:timing` XML element (or None)
- `transition`: `p:transition` XML element (or None)

**Files**:
- `ingest.py` — `ingest_slide(pptx_bytes, slide_index) -> SlideData`

**What it does**:
1. Open PPTX zip, parse slide XML
2. Extract spTree
3. Parse theme XML for color scheme mapping
4. Walk slide .rels to build media_map (image/audio/video binaries)
5. Extract animation timing tree and transition element
6. Read slide dimensions from presentation.xml

**Test**: Load each of the 9 single-slide test files. Verify element counts, slide dimensions, media extraction.

---

## Phase 2: Flatten

**Goal**: Resolve every element to a flat list with slide-space bounding boxes.

**Input**: `SlideData`

**Output**: `List[FlatElement]`
- `index`: int (0-based, assignment order)
- `xml_element`: lxml Element (original, untouched)
- `tag`: str ("sp", "grpSp", "cxnSp", "pic", "graphicFrame")
- `bbox`: (x, y, cx, cy) in slide-space EMU
- `rotation`: float degrees (normalized 0-360)
- `flip_h`, `flip_v`: bool
- `group_chain`: List[lxml Element] — parent group elements from outermost to immediate parent
- `nesting_depth`: int
- `z_order`: int — position in spTree draw order

**Files**:
- `flatten.py` — `flatten_slide(sp_tree, slide_w, slide_h) -> List[FlatElement]`

**What it does**:
1. Walk spTree recursively
2. For each leaf element (sp, cxnSp, pic, graphicFrame): extract local xfrm
3. Compose group transforms through nesting chain (offset + scale + rotation + flip at each level)
4. Compute slide-space bounding box
5. Record group chain and z-order

**Critical**: Group transform composition must handle rotation correctly — rotated groups require affine transform, not just offset addition.

**Test**: For each test file, verify element count matches manual inspection. Verify bounding boxes are in slide-space.

---

## Phase 3: Genome

**Goal**: Catalog every OOXML property on every element.

**Input**: `List[FlatElement]` + `SlideData`

**Output**: `List[GenomeElement]` (extends FlatElement with property catalog)
- All FlatElement fields, plus:
- `preset`: str or None (e.g., "rect", "trapezoid", "chevron")
- `adj_values`: Dict[int, int] — adjustment handle values
- `custom_geometry`: bool — has custom path data
- `path_signature`: str — hash of custom geometry commands (for similarity)
- `fill`: {type, color, gradient_stops, pattern, image_rId, ...}
- `outline`: {color, width, dash, ...}
- `effects`: {shadow, glow, reflection, soft_edge, ...}
- `three_d`: {camera, shape_3d, ...}
- `text`: {body_props, paragraphs: [{alignment, spacing, runs: [{text, font, size, bold, color, ...}]}]}
- `media_rId`: optional str — relationship ID for embedded media
- `animation_effects`: List[AnimationEffect] — parsed from animation_tree
- `size_class`: str — "tiny", "small", "medium", "large" based on area relative to slide

**Files**:
- `genome.py` — `build_genome(elements: List[FlatElement], slide_data: SlideData) -> List[GenomeElement]`
- `genome_text.py` — `genome_to_text(elements: List[GenomeElement]) -> str` (for vision prompt)

**What it does**:
1. For each element, parse spPr for fill, outline, effects, 3D
2. Parse preset geometry and adjustment values
3. Hash custom geometry paths for similarity comparison
4. Parse txBody for text content and formatting
5. Match animation targets (spTgt) to element shape IDs
6. Classify size relative to slide area

**Test**: For each test file, verify genome text is complete and readable. Spot-check specific elements' properties.

---

## Phase 4: Similarity Analysis

**Goal**: Pre-compute which elements are structurally similar, before vision runs.

**Input**: `List[GenomeElement]`

**Output**: `List[GenomeElement]` enriched with similarity data + `List[CandidateGrouping]`
- Each element gets: `similarity_group`: str (e.g., "A", "B", "C")
- `CandidateGrouping`: {group_id, member_indices: List[int], similarity_score: float, similarity_type: str}

**Files**:
- `similarity.py` — `compute_similarity_groups(elements) -> (List[GenomeElement], List[SimilarityGroup])`
- `candidates.py` — `generate_candidates(elements, groups) -> List[CandidateGrouping]`
- `patterns.py` — `score_pattern(grouping, elements, slide_w, slide_h) -> PatternScore`

**What it does**:
1. Compute pairwise similarity across multiple measures:
   - Structural fingerprint (preset + child count + adj params)
   - Area ratio
   - Aspect ratio
   - Path signature (for custom geometry)
   - Fill type
2. Cluster into similarity groups
3. For each group with ≥2 members, generate candidate groupings
4. Score each candidate against pattern models (linear, radial, grid, freeform)
5. Rank candidates by pattern quality

**Output for vision**: Top 5 candidate groupings formatted as options for vision to evaluate.

**Test**: For each test file, verify the correct grouping appears in the candidate list. It doesn't have to be #1 — just present.

---

## Phase 5: Vision (Constrained Selection)

**Goal**: Vision selects the best candidate grouping and assigns roles to all elements.

**Input**: Rendered slide image + genome text (with similarity groups) + top candidates

**Output**: `VisionResult`
- `selected_candidate`: int (which candidate was chosen)
- `element_roles`: {idx: {role, purpose, unit_n, pattern, anchored_to, links, contains, scales_with}}
- `creator_intent`: str
- `confidence`: int (1-100)
- `reasoning`: str (why this candidate was selected)

**Files**:
- `vision.py` — `analyze_slide(image_bytes, genome_text, candidates) -> VisionResult`
- `vision_providers.py` — Provider abstraction (Gemini, Claude, GPT-4V) with fallback
- `render.py` — `render_slide(pptx_bytes, slide_index) -> bytes` (PNG via LibreOffice)

**Prompt structure**:
```
Here is a PowerPoint slide image with {N} elements.

Element genome:
{genome_text with similarity groups}

I found these candidate groupings from geometric analysis:
  A: {description of candidate A}
  B: {description of candidate B}
  ...

QUESTION 1: Which candidate best represents the primary repeating
pattern on this slide? If none are correct, describe what you see.

QUESTION 2: For each element, assign its role:
  repeat_unit, anchor, link, dependent, independent

QUESTION 3: For dependent elements, how do they track the pattern?
  (scales with bbox height, contains all units, etc.)
```

**Fallback**: If no image available (render failure), vision runs on genome text alone with lower confidence.

**Test**: For each test file, verify vision selects a candidate that matches ground truth repeat count. Verify element role assignments.

---

## Phase 6: Validation (Structural Invariants)

**Goal**: Verify vision's selection satisfies hard constraints. Re-query on failure.

**Input**: `VisionResult` + `List[GenomeElement]`

**Output**: `ValidatedResult` (corrected VisionResult)

**Constraints**:
1. Every element assigned to exactly one role
2. All repeat_unit elements belong to the same similarity group (or very close)
3. Element count per repeat unit is consistent (within ±1)
4. Anchor elements are spatially near their claimed repeat unit
5. Link elements are spatially between their claimed pair
6. Dependent elements spatially contain or span the repeat units
7. No element is orphaned

**On failure**: Re-query vision with the specific violation as context.

**Files**:
- `validate.py` — `validate_detection(vision_result, elements) -> ValidatedResult`

**Test**: Deliberately inject bad assignments (swap a repeat_unit and anchor), verify validator catches it.

---

## Phase 7: Enrichment (Assembly)

**Goal**: Merge everything into final `List[EnrichedElement]`.

**Input**: `List[GenomeElement]` + `ValidatedResult`

**Output**: `List[EnrichedElement]` — the complete, final data structure.

Each EnrichedElement has:
- Everything from GenomeElement (XML, bbox, properties, similarity)
- Everything from ValidatedResult (role, purpose, relationships)
- Computed spatial measurements (offsets, distances, pattern position)

**Files**:
- `enrich.py` — `enrich_elements(elements, validated) -> List[EnrichedElement]`
- `types.py` — All data class definitions (FlatElement, GenomeElement, EnrichedElement, etc.)

**Test**: For each test file, dump enriched elements and verify completeness.

---

## Phase 8: Test Harness

**Goal**: Automated accuracy testing across all test files.

**Files**:
- `test_detection.py` — Run full pipeline on all test files, compare to ground truth
- `ground_truth.json` — Manual annotations for each test slide:
  ```json
  {
    "f1.pptx": {
      "slide_1": {
        "repeat_count": 4,
        "pattern_type": "linear_vertical",
        "repeat_unit_elements": [[9,10,11], [6,7,8], [3,4,5], [0,1,2]],
        "anchors": [13, 14, 15, ...],
        "dependents": [12],
        "independents": [21, 22]
      }
    }
  }
  ```

**Metrics**:
- Repeat count accuracy (must be 100% on unambiguous slides)
- Element role accuracy (% of elements correctly classified)
- Per-slide confidence calibration (high confidence = correct, low confidence = ambiguous)

---

## File Structure

```
infographai/
  CLAUDE.md
  PLAN.md
  detect/
    __init__.py      — public API: detect_slide(pptx_bytes, slide_index) -> List[EnrichedElement]
    types.py         — FlatElement, GenomeElement, EnrichedElement, VisionResult, etc.
    ingest.py        — Phase 1: PPTX parsing
    flatten.py       — Phase 2: Element flattening with transform composition
    genome.py        — Phase 3: OOXML property extraction
    genome_text.py   — Phase 3: Human-readable genome text for vision
    similarity.py    — Phase 4: Similarity group computation
    candidates.py    — Phase 4: Candidate grouping generation
    patterns.py      — Phase 4: Pattern scoring (linear, radial, grid, freeform)
    vision.py        — Phase 5: Vision prompt + response parsing
    vision_providers.py — Phase 5: Multi-provider abstraction
    render.py        — Phase 5: Slide rendering via LibreOffice
    validate.py      — Phase 6: Structural invariant enforcement
    enrich.py        — Phase 7: Final enrichment assembly
  tests/
    test_detection.py
    ground_truth.json
```

---

## Build Order

| Phase | What | Depends On | Test Criteria |
|-------|------|-----------|---------------|
| 1 | ingest.py + types.py | Nothing | All test files load, media extracted |
| 2 | flatten.py | Phase 1 | Element counts correct, bboxes in slide-space |
| 3 | genome.py + genome_text.py | Phase 2 | Properties complete, text readable |
| 4 | similarity.py + candidates.py + patterns.py | Phase 3 | Correct grouping in candidate list for all test files |
| 5 | render.py + vision_providers.py + vision.py | Phase 4 | Vision selects correct candidate for all test files |
| 6 | validate.py | Phase 5 | Catches injected bad assignments |
| 7 | enrich.py | Phase 6 | Complete enriched elements for all test files |
| 8 | test_detection.py + ground_truth.json | Phase 7 | Automated accuracy reporting |

Each phase is tested before moving to the next. No phase is "done" until its tests pass on all test files.

---

## Ground Truth (Known Answers)

| File | Repeat Count | Pattern | Notes |
|------|-------------|---------|-------|
| f1 | 4 | linear_vertical | 4 funnel levels, each is 3 trapezoid pieces. Container funnel body = dependent. |
| f2 | 3 | linear_vertical | 3 funnel levels |
| f3 | 4 | linear_vertical | 4 funnel levels with choice labels as anchors |
| t1 | nested | linear + radial | Linear outer with radial center — nested pattern |
| t3 | 3 | radial | 3 stages, expansion plaques are anchors not stages |
| t4 | 4 | linear_horizontal | 4 elements (Fire/Water/Wind/Earth) |
| circular_test | 6 | radial | 6 cycle stages with description box anchors |
| Pyramid1 | 5 | linear_vertical | 5 pyramid levels |
| Pyramid2 | 3 | linear_vertical | 3 pyramid levels, nav buttons are anchors |
| SWOT (slides 2-19) | 4 | grid/radial | Every content slide is 4-quadrant SWOT |
| Corporate Strategies | varies | varies | 20 diverse slides |
